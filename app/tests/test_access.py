"""Tenant and environment isolation, cursors, permissions and evidence redaction."""
from __future__ import annotations

import json
import re

import pytest
from fastapi.testclient import TestClient

from deputyguard import synthetic as syn
from deputyguard.errors import Forbidden, InvalidCursor, InvalidRequest, NotFound
from deputyguard.rest import create_app

from conftest import World, agent_by_key, edge_to, only, seeded_world

ID_PATTERN = re.compile(r"\b(?:agt|dep|res|edg|ev|scp|rev)_[0-9a-f]{20}\b")
NO_AGENT = "agt_" + "0" * 20
NO_EVIDENCE = "ev_" + "0" * 20


def auth(principal: str) -> dict:
    return {"Authorization": f"Bearer {syn.fixture_token(principal)}"}


@pytest.fixture(scope="module")
def client(demo) -> TestClient:
    return TestClient(create_app(demo.store, demo.service))


def everything(world: World, principal: str) -> str:
    """Every response this principal can obtain, as one text blob."""
    chunks, agent_ids, cursor = [], [], None
    while True:
        page = world.agents(principal, limit=2, cursor=cursor)
        chunks.append(json.dumps(page))
        agent_ids += [a["id"] for a in page["agents"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    for agent_id in agent_ids:
        chunks.append(json.dumps(world.deps(principal, agent_id)))
    for evidence_id in sorted(set(re.findall(r"\bev_[0-9a-f]{20}\b", "\n".join(chunks)))):
        chunks.append(json.dumps(world.evidence(principal, evidence_id)))
    return "\n".join(chunks)


# --- authentication -----------------------------------------------------------

def test_unauthenticated_requests_are_refused(client):
    expected = {"error": {"code": "unauthenticated", "message": "Authentication required."}}
    for path in ("/v1/agents", f"/v1/agents/{NO_AGENT}/dependencies", f"/v1/evidence/{NO_EVIDENCE}"):
        missing = client.get(path)
        wrong = client.get(path, headers={"Authorization": "Bearer not-a-fixture-token"})
        assert missing.status_code == wrong.status_code == 401
        assert missing.json() == wrong.json() == expected


# --- tenant isolation -----------------------------------------------------------

def test_colliding_external_ids_resolve_to_separate_records(demo):
    ours = agent_by_key(demo.agents("t1-operator"), "CA-17")
    theirs = agent_by_key(demo.agents("t2-operator"), "CA-17")
    native_ids = lambda agent: {d["runtime"]["native"]["id"] for d in agent["deployments"]}

    assert "bot-0001" in native_ids(ours) and native_ids(theirs) == {"bot-0001"}
    assert ours["id"] != theirs["id"]
    assert {d["id"] for d in ours["deployments"]}.isdisjoint(d["id"] for d in theirs["deployments"])
    assert (ours["owners"]["business"], theirs["owners"]["business"]) == ("Maya Chen", "Ravi Menon")
    # Identical run and event identifiers in the two tenants were never treated as duplicates.
    assert all(r.duplicates == 0 for reports in demo.reports.values() for r in reports)


def test_importing_another_tenant_never_changes_this_one():
    tenants = {t["id"]: t for t in syn.demo_tenants()}
    runs = syn.demo_runs()
    alone = World().add_tenant(tenants["t1"])
    alone.load("t1", *runs["t1"])
    together = World().add_tenant(tenants["t2"]).add_tenant(tenants["t1"])
    together.load("t2", *runs["t2"])
    together.load("t1", *runs["t1"])

    assert alone.digest("t1") == together.digest("t1")
    assert alone.agents("t1-operator") == together.agents("t1-operator")


def test_cross_tenant_lookup_is_indistinguishable_from_missing(demo, client):
    agent = agent_by_key(demo.agents("t1-operator"), "CA-17")
    evidence_id = agent["evidence"][0]

    with pytest.raises(NotFound):
        demo.service.agent_dependencies(demo.ctx("t2-operator"), agent["id"])
    with pytest.raises(NotFound):
        demo.service.evidence_get(demo.ctx("t2-operator"), evidence_id)

    probes = [
        (f"/v1/agents/{agent['id']}/dependencies", f"/v1/agents/{NO_AGENT}/dependencies",
         "/v1/agents/not-an-id/dependencies"),
        (f"/v1/evidence/{evidence_id}", f"/v1/evidence/{NO_EVIDENCE}", "/v1/evidence/not-an-id"),
    ]
    for real, never_existed, malformed in probes:
        responses = [client.get(p, headers=auth("t2-operator")) for p in (real, never_existed, malformed)]
        assert {r.status_code for r in responses} == {404}
        assert len({r.content for r in responses}) == 1
        assert client.get(real, headers=auth("t1-operator")).status_code == 200


def test_tenant_b_responses_contain_nothing_from_tenant_a(demo):
    a_text, b_text = everything(demo, "t1-auditor"), everything(demo, "t2-operator")
    a_ids, b_ids = set(ID_PATTERN.findall(a_text)), set(ID_PATTERN.findall(b_text))

    assert len(a_ids) > 50 and len(b_ids) > 5
    assert a_ids.isdisjoint(b_ids)
    for marker in ("Reporting Bot", "Fraud Investigator", "Maya Chen", "Priya Nair", "mi-fraud",
                   "idx-claims-shared", "job-daily", "Legacy Intake", "device-7", "Unmanaged devices"):
        assert marker in a_text
        assert marker not in b_text


# --- cursors --------------------------------------------------------------------

def test_cursor_is_bound_to_tenant_caller_query_and_snapshot():
    world = seeded_world()
    client = TestClient(create_app(world.store, world.service))
    first = world.agents("t1-operator", limit=2)
    cursor = first["next_cursor"]
    second = world.agents("t1-operator", limit=2, cursor=cursor)

    assert cursor and {a["id"] for a in first["agents"]}.isdisjoint(a["id"] for a in second["agents"])

    misuse = [("t2-operator", {}), ("t1-auditor", {}), ("t1-operator", {"environment_id": "prod"})]
    forged = [cursor[:-4] + "AAAA", cursor + "A", "not-a-cursor", ""]
    bodies = set()
    for principal, extra in misuse + [("t1-operator", {"cursor": c}) for c in forged]:
        params = {"cursor": cursor, "limit": 2, **extra}
        with pytest.raises(InvalidCursor):
            world.service.agents_list(world.ctx(principal), **params)
        response = client.get("/v1/agents", headers=auth(principal), params=params)
        assert response.status_code == 400
        bodies.add(response.content)
    assert len(bodies) == 1  # every reason looks the same from outside

    # New evidence moves the snapshot; a listing started before it must restart.
    world.load("t1", syn.run("audit-2", "audit", "2026-12-28T13:00:00Z", []))
    with pytest.raises(InvalidCursor):
        world.service.agents_list(world.ctx("t1-operator"), cursor=cursor, limit=2)


def test_pagination_returns_every_agent_exactly_once(demo):
    whole = demo.agents("t1-operator", limit=200)
    walked, cursor = [], None
    while True:
        page = demo.agents("t1-operator", limit=2, cursor=cursor)
        walked += [a["id"] for a in page["agents"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break

    assert walked == [a["id"] for a in whole["agents"]] == sorted(walked)
    assert whole["next_cursor"] is None
    assert whole["total"]["matching"] == len(walked) == 6


@pytest.mark.parametrize("limit", [0, -1, 201, 10_000])
def test_limit_is_bounded(demo, limit):
    with pytest.raises(InvalidRequest):
        demo.service.agents_list(demo.ctx("t1-operator"), limit=limit)


# --- permissions and environment scope ------------------------------------------------

def test_missing_permission_is_forbidden_before_any_lookup(demo, client):
    real = agent_by_key(demo.agents("t1-operator"), "CA-17")["evidence"][0]
    responses = [client.get(f"/v1/evidence/{e}", headers=auth("t1-maker")) for e in (real, NO_EVIDENCE, "garbage")]

    assert {r.status_code for r in responses} == {403}
    assert len({r.content for r in responses}) == 1  # nothing about existence leaks
    with pytest.raises(Forbidden):
        demo.service.evidence_get(demo.ctx("t1-maker"), real)


def test_environment_scope_hides_other_environments_and_counts_what_it_hides(demo):
    page = demo.agents("t1-maker")
    agent = only(page["agents"])
    deps = demo.deps("t1-maker", agent["id"])
    identity = edge_to(deps, "RUNS_AS", "mi-claims-shared")["resource"]
    text = json.dumps([page, deps])

    assert agent["key"] == "CA-17"
    assert [d["environment"] for d in agent["deployments"]] == ["test"]
    assert agent["restricted_deployments_omitted"] == 2
    assert agent["deployment_counts"] == {"observed": 1, "not_observed": 0, "unknown": 0, "disputed": 0}
    assert agent["open_reviews"] == 0
    # The shared identity is still flagged as shared, without naming who else uses it.
    assert identity["ownership_mode"] == "shared"
    assert [c["environment"] for c in identity["consumers"]] == ["test"]
    assert identity["consumers_omitted"] == 2
    assert deps["omitted_restricted"] == {"deployments": 2, "edges": 0, "consumers": 2, "reviews": 3}
    assert deps["unresolved"] == []
    assert page["coverage"]["restricted_scopes_omitted"] == 6
    assert page["total"]["estate"] == "unknown"
    for hidden in ("Reporting Bot", "bot-0001", "bot-0020", "org-prod", "job-daily", "idx-claims-shared"):
        assert hidden not in text
    assert '"environment": "prod"' not in text

    reporting = agent_by_key(demo.agents("t1-operator"), "RB-02")
    with pytest.raises(NotFound):
        demo.service.agent_dependencies(demo.ctx("t1-maker"), reporting["id"])
    with pytest.raises(NotFound):
        demo.service.agents_list(demo.ctx("t1-maker"), environment_id="prod")
    with pytest.raises(NotFound):
        demo.service.agents_list(demo.ctx("t1-operator"), environment_id="staging")


def test_environment_filter_selects_agents_deployed_there(demo):
    in_test = demo.agents("t1-operator", environment_id="test")
    in_prod = demo.agents("t1-operator", environment_id="prod")

    assert [a["key"] for a in in_test["agents"]] == ["CA-17"]
    assert {d["environment"] for d in in_test["agents"][0]["deployments"]} == {"prod", "test"}
    assert in_test["total"]["matching"] == 1
    assert in_prod["total"]["matching"] == 6


# --- evidence ---------------------------------------------------------------------

def test_evidence_lookup_rechecks_environment(demo):
    agent = agent_by_key(demo.agents("t1-operator"), "CA-17")
    established = {d["environment"]: d for d in agent["deployments"] if d["attribution"]["status"] == "established"}
    prod_evidence = established["prod"]["runtime"]["evidence"][0]
    test_evidence = established["test"]["runtime"]["evidence"][0]

    assert demo.evidence("t1-test-reviewer", test_evidence)["id"] == test_evidence
    assert demo.evidence("t1-operator", prod_evidence)["id"] == prod_evidence
    with pytest.raises(NotFound):
        demo.service.evidence_get(demo.ctx("t1-test-reviewer"), prod_evidence)


def test_evidence_is_redacted_metadata_with_a_separately_checked_source_reference(demo):
    agent = agent_by_key(demo.agents("t1-operator"), "CA-17")
    evidence_id = only(d for d in agent["deployments"] if d["environment"] == "test")["runtime"]["evidence"][0]
    operator = demo.evidence("t1-operator", evidence_id)
    auditor = demo.evidence("t1-auditor", evidence_id)

    assert set(operator) == {
        "id", "kind", "basis", "source", "occurred_at", "occurred_at_source", "observed_at", "received_at",
        "subject", "object", "action", "result", "details", "freshness", "superseded_by",
        "conflict_reported", "payload_digest", "redaction", "source_reference",
        "provenance", "known"}               # gap G-047: which extract it came from, and how firmly it is known
    assert operator["source_reference"] == {
        "status": "withheld", "requires": "evidence.source", "run_id": None, "event_id": None,
        "event_version": None}
    assert auditor["source_reference"] == {
        "status": "available", "requires": "evidence.source", "run_id": "dv-test-1",
        "event_id": "dv-test-1:dataverse.bot:bot-0002:1", "event_version": 1}
    assert {k: v for k, v in operator.items() if k != "source_reference"} == {
        k: v for k, v in auditor.items() if k != "source_reference"}
    assert operator["redaction"]["policy"] == "metadata_only"
    assert operator["payload_digest"].startswith("sha256:")
    assert operator["freshness"]["status"] == "current"
    assert operator["kind"] == "object_seen" and operator["subject"]["display_name"] == "Claims Assistant"
