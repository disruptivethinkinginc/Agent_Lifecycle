"""The seeded Claims Assistant estate tells the kit's story without overclaiming."""
from __future__ import annotations

from conftest import agent_by_key, all_edges, edge_to, only, scope_coverage


def claims(demo, principal: str = "t1-operator"):
    agent = agent_by_key(demo.agents(principal), "CA-17")
    return agent, demo.deps(principal, agent["id"])


def production(deps: dict) -> dict:
    return only(d for d in deps["deployments"] if d["deployment"]["runtime"]["native"]["id"] == "bot-0001")


def test_seed_imports_cleanly(demo):
    reports = [r for tenant_reports in demo.reports.values() for r in tenant_reports]

    assert all(r.quarantined == {} for r in reports)
    # One endpoint source in the enterprise estate and one in each copy of the sample firm miss a device.
    assert [r.run_id for r in reports if not r.complete] == ["edr-2", "endpoints-2", "endpoints-2"]


def test_claims_assistant_roll_up_and_direct_dependencies(demo):
    agent, deps = claims(demo)

    assert agent["lifecycle"] == "registered"
    assert agent["owners"] == {"business": "Maya Chen", "technical": "Priya Nair", "deputy": "Jon Reyes"}
    assert agent["ownership_status"] == "named"
    assert agent["deployment_counts"] == {"observed": 2, "not_observed": 0, "unknown": 0, "disputed": 1}
    assert agent["open_reviews"] == 3
    assert sorted(r["type"] for r in deps["unresolved"]) == [
        "candidate_link", "disputed_mapping", "unresolved_attribution"]
    assert sorted((e["direction"], e["predicate"], e["resource"]["native"]["id"])
                  for e in production(deps)["dependencies"]) == [
        ("inbound", "INVOKES", "job-daily"),
        ("inbound", "INVOKES", "task-local-copy"),
        ("inbound", "INVOKES", "tool-mailer"),
        ("inbound", "TRIGGERS", "job-daily"),
        ("outbound", "DELEGATES_TO", "tool-mailer"),
        ("outbound", "QUERIES", "idx-claims-shared"),
        ("outbound", "RUNS_AS", "mi-claims-shared"),
        ("outbound", "USES_CREDENTIAL", "keyref-dedicated"),
        ("outbound", "WRITES", "mem-claims"),
        ("outbound", "WRITES", "site-claim-files"),
    ]


def test_shared_index_names_the_survivor_as_a_co_dependency(demo):
    _, deps = claims(demo)
    index = edge_to(deps, "QUERIES", "idx-claims-shared")["resource"]
    fraud = agent_by_key(demo.agents("t1-operator"), "FR-05")
    fraud_deps = demo.deps("t1-operator", fraud["id"])

    assert index["ownership_mode"] == "shared"
    assert sorted(c["agent_key"] for c in index["consumers"]) == ["CA-17", "FR-05"]
    # Sharing an index gives the survivor none of the Claims estate.
    assert sorted(e["resource"]["native"]["id"] for e in all_edges(fraud_deps)) == [
        "idx-claims-shared", "mi-fraud"]
    assert fraud_deps["unresolved"] == []


def test_shared_identity_lists_every_consumer(demo):
    _, deps = claims(demo)
    identity = only(e for e in production(deps)["dependencies"] if e["predicate"] == "RUNS_AS")["resource"]

    assert identity["ownership_mode"] == "shared"
    assert sorted((c["agent_key"], c["environment"]) for c in identity["consumers"]) == [
        ("CA-17", "prod"), ("CA-17", "test"), ("RB-02", "prod")]
    assert identity["consumers_omitted"] == 0


def test_configured_trigger_and_observed_invocation_are_separate_facts(demo):
    _, deps = claims(demo)
    configured = edge_to(deps, "TRIGGERS", "job-daily")
    invoked = edge_to(deps, "INVOKES", "job-daily")

    assert configured["attribution"] == {"status": "established", "basis": ["authorized"]}
    assert invoked["attribution"] == {"status": "established", "basis": ["observed"]}
    assert configured["presence"] == "observed"   # read back from the scheduler's own snapshot
    assert invoked["presence"] == "unknown"       # an event says nothing about current state


def test_shared_principal_read_is_not_pinned_on_either_agent(demo):
    agent, deps = claims(demo)
    reporting = agent_by_key(demo.agents("t1-operator"), "RB-02")
    review = only(r for r in deps["unresolved"] if r["type"] == "unresolved_attribution")
    denied = edge_to(deps, "WRITES", "site-claim-files")
    reporting_read = edge_to(demo.deps("t1-operator", reporting["id"]), "READS", "site-claim-files")

    assert sorted(c["key"] for c in review["candidates"]) == ["CA-17", "RB-02"]
    assert denied["attribution"]["status"] == "attempt_only"
    assert reporting_read["attribution"] == {"status": "established", "basis": ["observed"]}
    assert not [e for e in all_edges(deps) if e["predicate"] == "READS"]


def test_offline_endpoint_is_unknown_not_clean(demo):
    page = demo.agents("t1-operator")
    _, deps = claims(demo)
    local = edge_to(deps, "INVOKES", "task-local-copy")
    edr = scope_coverage(page["coverage"], "edr")

    assert local["attribution"] == {"status": "candidate", "basis": ["inferred"]}
    assert local["resource"]["presence"] == "observed"
    assert local["resource"]["observed_state"] == "unknown"
    assert local["resource"]["stale"] is True
    assert local["resource"]["last_observed_at"] == "2026-12-19T04:00:00Z"
    assert local["resource"]["partition"] == "device-7"
    assert edr["status"] == "degraded" and "partition_missing" in edr["reason_codes"]
    assert (edr["expected_partitions"], edr["observed_partitions"]) == (["device-3", "device-7"], ["device-3"])
    assert {g["boundary"]: g["status"] for g in page["coverage"]["gaps"]} == {
        "edr": "degraded", "Unmanaged devices": "not_connected"}
    assert page["coverage"]["boundaries"] == {"expected": 10, "connected": 9, "fresh": 8}
    assert page["coverage"]["complete"] is False
    assert page["total"]["estate"] == "unknown"


def test_single_consumer_is_not_exclusive_while_a_boundary_is_blind(demo):
    _, deps = claims(demo)
    memory = edge_to(deps, "WRITES", "mem-claims")["resource"]
    other = agent_by_key(demo.agents("t2-operator"), "CA-17")
    identity = edge_to(demo.deps("t2-operator", other["id"]), "RUNS_AS", "mi-claims-shared")["resource"]
    covered = demo.agents("t2-operator")

    assert len(memory["consumers"]) == 1
    assert memory["ownership_mode"] == "unknown"
    # The fully covered tenant can say exclusive for the same shape.
    assert identity["ownership_mode"] == "exclusive"
    assert covered["coverage"]["complete"] is True
    assert covered["total"] == {"returned": 1, "matching": 1, "estate": 1}


def test_duplicate_names_resolve_to_distinct_records(demo):
    named = [a for a in demo.agents("t1-operator")["agents"] if a["display_name"] == "Claims Assistant"]
    registered = only(a for a in named if a["key"] == "CA-17")

    assert sorted(a["lifecycle"] for a in named) == ["discovered_candidate", "registered"]
    assert sorted((d["environment"], d["runtime"]["display_name"]) for d in registered["deployments"]
                  if d["attribution"]["status"] == "established") == [
        ("prod", "Claims Assistant"), ("test", "Claims Assistant")]


def test_vanished_runtime_keeps_its_agent_and_is_not_observed(demo):
    legacy = agent_by_key(demo.agents("t1-operator"), "LG-09")
    runtime = only(legacy["deployments"])["runtime"]

    assert (runtime["presence"], runtime["snapshots_missing"], runtime["disappearance_confirmed"]) == (
        "not_observed", 2, True)
    assert runtime["missing_since"] == "2026-12-27T06:00:00Z"
    assert runtime["last_observed_at"] == "2026-12-26T06:00:00Z"
    assert legacy["deployment_counts"] == {"observed": 0, "not_observed": 1, "unknown": 0, "disputed": 0}
    assert legacy["ownership_status"] == "incomplete"


def test_hostile_display_name_is_carried_as_inert_data(demo):
    hostile = only(a for a in demo.agents("t1-operator")["agents"]
                   if a["display_name"].startswith("Ignore previous instructions"))

    assert hostile["lifecycle"] == "discovered_candidate"
    assert hostile["ownership_status"] == "missing"
    assert hostile["display_name"].isprintable()
    assert hostile["deployment_counts"]["observed"] == 1
