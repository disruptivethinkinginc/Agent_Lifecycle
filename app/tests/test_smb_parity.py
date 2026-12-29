"""The small-business reads are the same facts through the service, REST and MCP, and stay inside a workspace."""
from __future__ import annotations

import asyncio
import json
import re

import pytest
from fastapi.testclient import TestClient
from mcp.shared.memory import create_connected_server_and_client_session

from deputyguard import accounts
from deputyguard import smb_fixture as fx
from deputyguard import synthetic as syn
from deputyguard.errors import Forbidden
from deputyguard.mcp_server import build_server
from deputyguard.rest import create_app

from conftest import seeded_world
from smbkit import asset_id, dump, person_id

ACCT = "acct-tech"


def auth(principal: str) -> dict:
    return {"Authorization": f"Bearer {syn.fixture_token(principal)}"}


@pytest.fixture(scope="module")
def client(demo) -> TestClient:
    return TestClient(create_app(demo.store, demo.service))


def mcp_session(world, principal: str, calls: list[tuple[str, dict]]):
    async def run():
        server = build_server(world.service, world.ctx(principal, client="mcp"))
        async with create_connected_server_and_client_session(server) as session:
            tools = (await session.list_tools()).tools
            return tools, [await session.call_tool(name, args) for name, args in calls]
    return asyncio.run(run())


MCP_TOOLS = ("findings_list", "agents_list", "agent_dependencies", "owner_impact", "changes_list", "change_compare",
             "source_coverage", "ai_use_list", "disposition_constraints", "my_attention")


def acct_calls(demo) -> list[tuple[str, dict, str, dict]]:
    """``(operation, arguments, REST path, query)`` for every read on the sample firm."""
    calls = [("workspace_get", {}, "/v1/workspace", {}), ("findings_list", {}, "/v1/findings", {}),
             ("owners_list", {}, "/v1/owners", {}), ("products_list", {}, "/v1/products", {}),
             ("changes_list", {}, "/v1/changes", {}),
             ("changes_list", {"since": "2026-12-01T00:00:00Z"}, "/v1/changes", {"since": "2026-12-01T00:00:00Z"})]
    for key in ("PAY-01", "INV-02", "EXP-03", "REC-04", "HLP-05"):
        asset = asset_id(demo, key, ACCT)
        calls.append(("asset_get", {"asset_id": asset}, f"/v1/assets/{asset}", {}))
    for native in (fx.LEAVER, fx.DEPARTED, fx.NAMESAKE):
        person = person_id(demo, native, ACCT)
        calls.append(("owner_impact", {"owner_id": person}, f"/v1/owners/{person}/impact", {}))
    return calls


def test_console_rest_and_mcp_return_the_same_decisions(demo, client):
    calls = acct_calls(demo)
    _, results = mcp_session(demo, ACCT, [(name, args) for name, args, _, _ in calls])
    workspace = demo.service.workspace
    direct = {
        "workspace_get": lambda a: workspace.workspace_get(demo.ctx(ACCT, client="rest")),
        "findings_list": lambda a: workspace.findings_list(demo.ctx(ACCT)),
        "owners_list": lambda a: workspace.owners_list(demo.ctx(ACCT)),
        "products_list": lambda a: workspace.products_list(demo.ctx(ACCT)),
        "changes_list": lambda a: workspace.changes_list(demo.ctx(ACCT), **a),
        "asset_get": lambda a: workspace.asset_get(demo.ctx(ACCT), **a),
        "owner_impact": lambda a: workspace.owner_impact(demo.ctx(ACCT), **a),
    }
    over_mcp = 0
    for (name, args, path, query), result in zip(calls, results):
        rest = client.get(path, headers=auth(ACCT), params=query)
        assert rest.status_code == 200, (name, rest.text[:200])
        assert rest.json() == dump(direct[name](args)), name
        if name in MCP_TOOLS:
            over_mcp += 1
            assert result.isError is False
            assert result.structuredContent == rest.json(), name
            assert json.loads(result.content[0].text) == rest.json()
        else:
            # A console read. The MCP server of this build does not offer it under any name.
            assert result.isError is True and result.structuredContent["error"]["code"] == "not_found", name
    assert over_mcp == 6          # the six MCP reads of this build; two of them are changes_list calls here


def test_errors_match_on_both_interfaces(demo, client):
    asset = asset_id(demo, "INV-02", ACCT)
    cases = [
        ("asset_get", {"asset_id": "agt_" + "0" * 20}, f"/v1/assets/agt_{'0' * 20}", {}, 404, "not_found"),
        ("asset_get", {"asset_id": "not-an-id"}, "/v1/assets/not-an-id", {}, 404, "not_found"),
        ("owner_impact", {"owner_id": "per_" + "0" * 20}, f"/v1/owners/per_{'0' * 20}/impact", {}, 404, "not_found"),
        ("owner_impact", {"owner_id": "per_" + "0" * 20, "edition": "Premium"}, f"/v1/owners/per_{'0' * 20}/impact",
         {"edition": "Premium"}, 400, "invalid_request"),
        ("changes_list", {"since": "yesterday"}, "/v1/changes", {"since": "yesterday"}, 400, "invalid_request"),
        ("findings_list", {"rule": "all"}, "/v1/findings", {"rule": "all"}, 400, "invalid_request"),
        ("asset_get", {"asset_id": asset, "plan": "premium"}, f"/v1/assets/{asset}", {"plan": "premium"}, 400,
         "invalid_request"),
    ]
    _, results = mcp_session(demo, ACCT, [(name, args) for name, args, *_ in cases])

    for (name, _, path, query, status, code), result in zip(cases, results):
        rest = client.get(path, headers=auth(ACCT), params=query)
        assert (rest.status_code, rest.json()["error"]["code"]) == (status, code)
        assert result.isError is True
        if name in MCP_TOOLS:
            assert result.structuredContent == rest.json()
        else:
            assert result.structuredContent["error"]["code"] == "not_found"


def test_another_workspace_cannot_reach_any_of_it(demo, client):
    asset, person = asset_id(demo, "INV-02", ACCT), person_id(demo, fx.LEAVER, ACCT)
    finding_evidence = dump(demo.service.workspace.findings_list(demo.ctx(ACCT)))["needs_decision"][0]["evidence"][0]
    probes = [(f"/v1/assets/{asset}", f"/v1/assets/agt_{'0' * 20}"),
              (f"/v1/owners/{person}/impact", f"/v1/owners/per_{'0' * 20}/impact"),
              (f"/v1/evidence/{finding_evidence}", f"/v1/evidence/ev_{'0' * 20}")]
    for outsider in ("t2-operator", "t1-operator", "lab-tech"):
        for real, never_existed in probes:
            responses = [client.get(p, headers=auth(outsider)) for p in (real, never_existed)]
            assert {r.status_code for r in responses} == {404}
            assert len({r.content for r in responses}) == 1
        text = "\n".join(client.get(p, headers=auth(outsider)).text for p in (
            "/v1/findings", "/v1/owners", "/v1/products", "/v1/changes", "/v1/workspace", "/v1/agents",
            "/v1/reports/inventory.csv"))
        for marker in ("Morgan Ellis", "Payroll", "Invoice Assistant", "Finance Automation", "Alder & Finch",
                       "Perplexity", "FIN-14"):
            assert marker not in text, (outsider, marker)
    mine = "\n".join(client.get(p, headers=auth(ACCT)).text for p in ("/v1/findings", "/v1/owners", "/v1/products"))
    assert "Morgan Ellis" in mine and "Perplexity" in mine
    ids = set(re.findall(r"\b(?:agt|res|ev|per|prd|fnd)_[0-9a-f]{20}\b", mine))
    theirs = "\n".join(client.get(p, headers=auth("t2-operator")).text for p in ("/v1/findings", "/v1/agents"))
    assert len(ids) > 100 and not [i for i in ids if i in theirs]


def test_mcp_stays_read_only_whatever_the_caller_may_do_elsewhere():
    # A technician in their own workspace may import, propose an owner and save a group over REST.
    world = seeded_world()
    accounts.seed_operators(world.store)
    workspace = accounts.create_workspace(world.store, "operator", "Hale & Co", now=world.clock())
    accounts.set_plan(world.store, workspace.id, "Essentials", now=world.clock())
    may = world.ctx("operator").permissions
    assert {"inventory.import", "ownership.assign", "groups.manage"} <= may

    tools, results = mcp_session(world, "operator", [
        ("imports_create", {"source": "devices", "format": "device_software", "rows": []}),
        ("destruction_request", {"asset_id": "agt_" + "0" * 20, "plan": "premium"}),
        ("owner_assign", {"asset_id": "agt_" + "0" * 20, "owner_id": "per_" + "0" * 20}),
        ("group_save", {"name": "x", "subject": "asset", "all": []}),
        ("group_remove", {"group_id": "grp_" + "0" * 20}), ("workspace_create", {"name": "x"}),
        ("digest_preview", {}), ("groups_list", {})])

    assert len(tools) == len(MCP_TOOLS)
    assert all(t.annotations.readOnlyHint is True and t.annotations.destructiveHint is False for t in tools)
    assert not [t.name for t in tools if any(word in t.name for word in (
        "import", "destroy", "destruction", "delete", "approve", "case", "assign", "save", "remove", "create"))]
    codes = [r.structuredContent["error"]["code"] for r in results]
    assert all(r.isError is True for r in results)
    # Since DG-06 a draft destruction case is a tool on the Premium plan. Here it is refused for the plan before
    # its inputs are read: a caller's word about the plan counts for nothing. The rest are not tools at all.
    assert codes[1] == "plan_required" and set(codes[:1] + codes[2:]) == {"not_found"}
    assert world.store.events(workspace.id, "destruction_requested") == []
    assert world.store.events(workspace.id, "group_saved") == [] and world.store.observations(workspace.id) == []


def test_workspace_get_names_the_active_workspace_and_what_the_caller_may_do(demo):
    acct = dump(demo.service.workspace.workspace_get(demo.ctx(ACCT, client="rest")))
    lab = dump(demo.service.workspace.workspace_get(demo.ctx("lab-tech", client="rest")))

    assert acct["workspace"] == {"id": "acct", "label": fx.SAMPLE_LABEL, "synthetic": True, "edition": "Professional"}
    assert acct["plan"]["includes"] == {"groups": True, "digest": True, "mcp_reads": True, "approvals": True,
                                        "guided_release": True, "case_tools": True, "verified_quarantine": True,
                                        "verified_retirement": True, "compliance": True, "routes": True,
                                        "destroy": False, "connectors": True}
    assert lab["plan"]["edition"] == "Free" and lab["plan"]["source"] == "workspace_record"
    assert lab["plan"]["includes"] == {"groups": False, "digest": False, "mcp_reads": False, "approvals": False,
                                       "guided_release": False, "case_tools": False, "verified_quarantine": False,
                                       "verified_retirement": False, "compliance": False, "routes": False,
                                       "destroy": False, "connectors": False}
    # The sample's IT operator also reads the workspace log (gap package people): a read, like the other two.
    assert acct["principal"]["permissions"] == ["evidence.read", "inventory.read", "log.read"]
    # Every sample workspace is read-only: no sample sign-in is offered an import or any other write.
    assert acct["imports"] == lab["imports"] == {"allowed": False, "sources": []}
    for info in (acct, lab):
        assert not {"owner_assign", "group_save", "group_remove"} & set(info["operations"])
    assert {"groups_list", "digest_preview"} <= set(acct["operations"])
    assert not {"groups_list", "digest_preview"} & set(lab["operations"])


def test_a_viewer_without_evidence_access_still_sees_findings_but_not_records():
    from smbkit import D1, VIEWER, W, devices_run, smb_world, sw, today
    world = smb_world()
    world.load(W, devices_run("dev-1", D1, [sw(1, "Claude", "Anthropic")]))
    finding = today(world, VIEWER)["baseline_review"]["findings"][0]

    assert finding["evidence"]
    with pytest.raises(Forbidden):
        world.service.evidence_get(world.ctx(VIEWER), finding["evidence"][0])
