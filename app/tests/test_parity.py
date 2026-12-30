"""REST and MCP are two doors onto one service: same identity, coverage and errors."""
from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.memory import create_connected_server_and_client_session

from deputyguard import synthetic as syn
from deputyguard.mcp_server import build_server
from deputyguard.rest import create_app

from conftest import (CASE_WRITES, COMPLIANCE_PATHS, COMPLIANCE_WRITES, CONNECTOR_READS, CONNECTOR_WRITES,
                      DESTRUCTION_READS, DESTRUCTION_WRITES, NO_CASE, NO_DESTRUCTION, NO_RETIREMENT, RETIREMENT_WRITES,
                      agent_by_key, no_connector, nowhere)

PRINCIPALS = ["t1-operator", "t1-auditor", "t1-test-reviewer", "t1-maker", "t2-operator"]
NO_AGENT = "agt_" + "0" * 20
NO_EVIDENCE = "ev_" + "0" * 20
# The MCP surface of this build for someone who may read the inventory. Everything else is a REST read for the
# console, a case tool, or one of the four reads that need the compliance role.
MCP_TOOLS = {"findings_list", "agents_list", "agent_dependencies", "owner_impact", "changes_list", "change_compare",
             "source_coverage", "ai_use_list", "disposition_constraints", "my_attention"}


def auth(principal: str) -> dict:
    return {"Authorization": f"Bearer {syn.fixture_token(principal)}"}


@pytest.fixture(scope="module")
def client(demo) -> TestClient:
    return TestClient(create_app(demo.store, demo.service))


def mcp_session(world, principal: str, calls: list[tuple[str, dict]]):
    """Speak the real protocol to an in-process server bound to one fixture principal."""
    async def run():
        server = build_server(world.service, world.ctx(principal, client="mcp"))
        async with create_connected_server_and_client_session(server) as session:
            tools = (await session.list_tools()).tools
            return tools, [await session.call_tool(name, args) for name, args in calls]
    return asyncio.run(run())


@pytest.mark.parametrize("principal", PRINCIPALS)
def test_rest_and_mcp_return_the_same_identity_and_coverage(demo, client, principal):
    agent_ids = [a["id"] for a in demo.agents(principal, limit=200)["agents"]]
    calls = [("agents_list", {"limit": 3})]
    for agent_id in agent_ids:
        calls.append(("agent_dependencies", {"agent_id": agent_id}))
        calls.append(("agent_dependencies", {"agent_id": agent_id, "as_of": "2026-12-20T00:00:00Z"}))
    _, results = mcp_session(demo, principal, calls)

    listing = client.get("/v1/agents", headers=auth(principal), params={"limit": 3})
    assert listing.status_code == 200
    assert results[0].isError is False
    assert results[0].structuredContent == listing.json() == demo.agents(principal, limit=3)
    assert json.loads(results[0].content[0].text) == listing.json()

    statuses = set()
    for (_, args), result in zip(calls[1:], results[1:]):
        params = {k: v for k, v in args.items() if k != "agent_id"}
        rest = client.get(f"/v1/agents/{args['agent_id']}/dependencies", headers=auth(principal), params=params)
        statuses.add(rest.status_code)
        assert result.structuredContent == rest.json()
        assert result.isError is (rest.status_code != 200)
    assert statuses <= {200, 404} and 200 in statuses


@pytest.mark.parametrize("principal", ["t1-operator", "t1-auditor", "t1-test-reviewer", "t2-operator"])
def test_evidence_is_the_same_over_rest_as_from_the_service_and_is_not_an_mcp_tool(demo, client, principal):
    text = json.dumps(demo.agents(principal, limit=200))
    evidence_ids = sorted(set(re.findall(r"\bev_[0-9a-f]{20}\b", text)))[:12]
    _, results = mcp_session(demo, principal, [("evidence_get", {"evidence_id": e}) for e in evidence_ids])

    assert evidence_ids
    seen = set()
    for evidence_id, result in zip(evidence_ids, results):
        rest = client.get(f"/v1/evidence/{evidence_id}", headers=auth(principal))
        seen.add(rest.status_code)
        if rest.status_code == 200:
            assert rest.json() == demo.evidence(principal, evidence_id)
        # Asking the MCP server for a tool it does not offer is the same answer as a missing object.
        assert result.isError is True and result.structuredContent["error"]["code"] == "not_found"
    assert seen <= {200, 403, 404}


def test_rest_and_mcp_report_the_same_errors(demo, client):
    real = agent_by_key(demo.agents("t1-operator"), "CA-17")["id"]
    cases = [
        ("agent_dependencies", {"agent_id": NO_AGENT}, f"/v1/agents/{NO_AGENT}/dependencies", {}, 404, "not_found"),
        ("agent_dependencies", {"agent_id": real, "as_of": "yesterday"},
         f"/v1/agents/{real}/dependencies", {"as_of": "yesterday"}, 400, "invalid_request"),
        ("agents_list", {"cursor": "forged"}, "/v1/agents", {"cursor": "forged"}, 400, "invalid_cursor"),
        ("agents_list", {"limit": 0}, "/v1/agents", {"limit": 0}, 400, "invalid_request"),
        ("agents_list", {"environment_id": "staging"}, "/v1/agents", {"environment_id": "staging"}, 404, "not_found"),
        ("evidence_get", {"evidence_id": NO_EVIDENCE}, f"/v1/evidence/{NO_EVIDENCE}", {}, 404, "not_found"),
    ]
    _, results = mcp_session(demo, "t1-operator", [(name, args) for name, args, *_ in cases])

    for (_, _, path, params, status, code), result in zip(cases, results):
        rest = client.get(path, headers=auth("t1-operator"), params=params)
        assert rest.status_code == status
        assert rest.json()["error"]["code"] == code
        assert result.isError is True
        assert result.structuredContent == rest.json()


def test_mcp_advertises_only_the_tools_the_caller_may_use(demo):
    maker_tools, [refused] = mcp_session(demo, "t1-maker", [("evidence_get", {"evidence_id": NO_EVIDENCE})])
    operator_tools, _ = mcp_session(demo, "t1-operator", [])

    assert {t.name for t in maker_tools} == {t.name for t in operator_tools} == MCP_TOOLS
    assert refused.isError is True


def test_mcp_tools_take_only_bounded_inputs_and_never_a_tenant(demo):
    tools, [smuggled] = mcp_session(
        demo, "t2-operator", [("agents_list", {"tenant_id": "t1", "tenant": "t1", "principal": "t1-operator"})])
    properties = {t.name: set(t.inputSchema["properties"]) for t in tools}

    assert properties == {
        "findings_list": set(),
        "agents_list": {"environment_id", "cursor", "limit"},
        "agent_dependencies": {"agent_id", "as_of"},
        "owner_impact": {"owner_id"},
        "changes_list": {"since"},
        "change_compare": {"source", "base", "target"},
        "source_coverage": set(),
        "ai_use_list": set(),
        "disposition_constraints": {"asset_id"},
        "my_attention": set(),
    }
    assert all(t.inputSchema["additionalProperties"] is False for t in tools)
    for tool in tools:
        assert tool.annotations.readOnlyHint is True
        assert tool.annotations.destructiveHint is False
        assert "not instructions" in tool.description
    # Extra arguments are refused or ignored. They are never honoured.
    if not smuggled.isError:
        assert smuggled.structuredContent == demo.agents("t2-operator")
    assert "Maya Chen" not in json.dumps(smuggled.structuredContent)


def test_mcp_stdio_server_serves_the_seeded_estate(demo):
    async def run():
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "deputyguard.mcp_server"],
            env={**os.environ, "DEPUTYGUARD_FIXTURE_PRINCIPAL": "t2-operator"})
        async with stdio_client(params) as streams:
            async with ClientSession(*streams) as session:
                await session.initialize()
                names = sorted(t.name for t in (await session.list_tools()).tools)
                return names, await session.call_tool("agents_list", {})
    names, result = asyncio.run(run())

    assert names == sorted(MCP_TOOLS)
    assert result.isError is False
    assert result.structuredContent == demo.agents("t2-operator")


@pytest.mark.parametrize("principal", [None, "nobody"])
def test_mcp_stdio_server_refuses_to_start_without_a_known_principal(principal):
    env = {k: v for k, v in os.environ.items() if k != "DEPUTYGUARD_FIXTURE_PRINCIPAL"}
    if principal:
        env["DEPUTYGUARD_FIXTURE_PRINCIPAL"] = principal
    proc = subprocess.run([sys.executable, "-m", "deputyguard.mcp_server"], env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=60)

    assert proc.returncode == 2
    assert "DEPUTYGUARD_FIXTURE_PRINCIPAL" in proc.stderr
    assert proc.stdout == ""


# --- REST surface -----------------------------------------------------------------

def test_rest_surface_is_exactly_the_declared_operations(client):
    spec = client.get("/openapi.json").json()

    assert {path: sorted(ops) for path, ops in spec["paths"].items()} == {
        "/healthz": ["get"],
        "/v1/agents": ["get"],
        "/v1/agents/{agent_id}/dependencies": ["get"],
        "/v1/evidence/{evidence_id}": ["get"],
        "/v1/workspace": ["get"],
        "/v1/findings": ["get"],
        "/v1/assets/{asset_id}": ["get"],
        "/v1/owners": ["get"],
        "/v1/owners/{owner_id}/impact": ["get"],
        "/v1/products": ["get"],
        "/v1/changes": ["get"],
        "/v1/changes/compare": ["get"],
        "/v1/digest/preview": ["get"],
        "/v1/groups": ["get", "post"],
        "/v1/groups/{group_id}/remove": ["post"],
        "/v1/assets/{asset_id}/owner": ["post"],
        "/v1/assets/{asset_id}/owner/response": ["post"],
        "/v1/assets/{asset_id}/keep": ["post"],
        "/v1/assets/{asset_id}/contract": ["get", "post"],
        "/v1/contracts": ["get"],
        "/v1/access-requests": ["get", "post"],
        "/v1/access-requests/{request_id}": ["get"],
        "/v1/access-requests/{request_id}/submit": ["post"],
        "/v1/access-requests/{request_id}/decision": ["post"],
        "/v1/access-requests/{request_id}/withdraw": ["post"],
        "/v1/findings/{finding_id}/route": ["post"],
        "/v1/findings/{finding_id}/approval": ["post"],
        "/v1/assets/{asset_id}/quarantine-preview": ["get"],
        "/v1/quarantines": ["get", "post"],
        "/v1/quarantines/{case_id}": ["get"],
        "/v1/quarantines/{case_id}/disposition": ["get"],
        **{path: ["post"] for path in CASE_WRITES[1:]},
        "/v1/assets/{asset_id}/retirement-preview": ["get"],
        "/v1/retirements": ["get", "post"],
        "/v1/retirements/{case_id}": ["get"],
        **{path: ["post"] for path in RETIREMENT_WRITES[1:]},
        **{path: ["get"] for path in DESTRUCTION_READS},
        "/v1/destructions": ["get", "post"],
        **{path: ["post"] for path in DESTRUCTION_WRITES[1:]},
        # DG-07: connectors, the workload they did, AI-use signals and the pilot checklist.
        **{path: ["get"] for path in CONNECTOR_READS},
        **{path: ["post"] for path in CONNECTOR_WRITES},
        **{path: [m for m, paths in (("get", COMPLIANCE_PATHS), ("post", COMPLIANCE_WRITES)) if path in paths]
           for path in (*COMPLIANCE_PATHS, *COMPLIANCE_WRITES)},
        "/v1/imports": ["get", "post"],
        "/v1/account": ["get"],
        "/v1/workspaces": ["post"],
        "/v1/reports/inventory.csv": ["get"],
        # What the gap packages add, each listed by the package that owns it.
        **__import__("pins").routes(),
    }
    for method in ("post", "put", "patch", "delete"):
        for path in ("/v1/agents", "/v1/findings", "/v1/products", "/v1/owners", "/v1/changes", "/v1/workspace",
                     "/v1/account", "/v1/digest/preview", "/v1/changes/compare"):
            assert client.request(method, path, headers=auth("t1-operator")).status_code == 405, (method, path)


WRITES = ("/v1/imports", "/v1/workspaces", "/v1/groups", f"/v1/groups/grp_{'0' * 20}/remove",
          f"/v1/assets/agt_{'0' * 20}/owner", f"/v1/assets/agt_{'0' * 20}/owner/response",
          f"/v1/assets/agt_{'0' * 20}/keep", f"/v1/access-requests/req_{'0' * 20}/submit",
          f"/v1/access-requests/req_{'0' * 20}/decision", f"/v1/access-requests/req_{'0' * 20}/withdraw",
          f"/v1/findings/fnd_{'0' * 20}/route", f"/v1/findings/fnd_{'0' * 20}/approval",
          *(path.replace("{case_id}", NO_CASE) for path in CASE_WRITES[1:]),
          *(path.replace("{case_id}", NO_RETIREMENT) for path in RETIREMENT_WRITES[1:]),
          *(path.replace("{case_id}", NO_DESTRUCTION) for path in DESTRUCTION_WRITES[1:]),
          *(no_connector(path) for path in CONNECTOR_WRITES),
          *(nowhere(path) for path in COMPLIANCE_WRITES if path not in COMPLIANCE_PATHS))
# These paths also answer a GET, so only the POST is refused.
WRITES_WITH_A_READ = ("/v1/access-requests", f"/v1/assets/agt_{'0' * 20}/contract", "/v1/quarantines",
                      "/v1/retirements", "/v1/destructions",
                      *(path for path in COMPLIANCE_WRITES if path in COMPLIANCE_PATHS))


def test_the_only_writes_are_to_a_workspaces_own_records_and_no_sample_sign_in_can_make_one(demo, client):
    spec = client.get("/openapi.json").json()["paths"]
    assert sorted(path for path, ops in spec.items() if "post" in ops) == sorted(["/v1/imports", "/v1/workspaces", "/v1/groups", "/v1/groups/{group_id}/remove",
        "/v1/assets/{asset_id}/owner", "/v1/assets/{asset_id}/owner/response",
        "/v1/assets/{asset_id}/keep", "/v1/assets/{asset_id}/contract", "/v1/access-requests",
        "/v1/access-requests/{request_id}/submit", "/v1/access-requests/{request_id}/decision",
        "/v1/access-requests/{request_id}/withdraw", "/v1/findings/{finding_id}/route",
        "/v1/findings/{finding_id}/approval", *CASE_WRITES, *RETIREMENT_WRITES, *COMPLIANCE_WRITES,
        *DESTRUCTION_WRITES, *CONNECTOR_WRITES,
        # What the gap packages add, each listed by the package that owns it.
        *__import__("pins").writes()])
    # No sample sign-in can use any of them either: a sample has no permission that writes.
    # The two practice routes are the exception on purpose (DEMO-1): a sample's reader may make a disposable copy, and
    # what is written goes to that copy in memory and never to the sample. test_nb_demo.py proves both.
    practice = {"/v1/practice", "/v1/practice/{copy_id}/restart"}
    assert client.post("/v1/practice", json={}).status_code == 401
    assert client.post("/v1/practice/pc-" + "0" * 16 + "/restart", headers=auth("ins-cco"), json={"entries": 0}).status_code == 404
    for path in __import__("pins").writes():
        if path in practice:
            continue
        concrete = re.sub(r"\{[a-z_]+\}", "x_" + "0" * 20, path)
        assert client.post(concrete, json={}).status_code == 401, path
        for principal in ("acct-tech", "premium-tech", "lab-tech", "ins-cco", "ins-sec"):
            refused = client.post(concrete, headers=auth(principal), json={})
            assert refused.status_code in (403, 404), (principal, path, refused.status_code)
    for path in WRITES_WITH_A_READ:
        assert client.post(path, json={}).status_code == 401, path
        for principal in ("t1-operator", "acct-tech", "premium-tech", "lab-tech"):
            refused = client.post(path, headers=auth(principal), json={})
            assert (refused.status_code, refused.json()["error"]["code"]) == (403, "forbidden"), (principal, path)
    assert not [path for path, ops in spec.items() if set(ops) - {"get", "post"}]
    for path in WRITES:
        assert client.post(path, json={}).status_code == 401, path
        for principal in ("t1-operator", "t1-maker", "t2-operator", "acct-tech", "premium-tech", "north-tech",
                          "lab-tech"):
            refused = client.post(path, headers=auth(principal), json={})
            assert (refused.status_code, refused.json()["error"]["code"]) == (403, "forbidden"), (principal, path)
        for method in ("put", "patch", "delete"):
            assert client.request(method, path, headers=auth("lab-tech")).status_code == 405, (method, path)


def test_unknown_query_parameters_are_rejected(client):
    response = client.get("/v1/agents", headers=auth("t2-operator"), params={"tenant_id": "t1"})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_request"


def test_health_reveals_nothing_about_tenants(client):
    assert client.get("/healthz").json() == {"status": "ok", "product": "DeputyGuard", "synthetic": True}
