"""Identity resolution and attribution: nothing uncertain is promoted to a fact."""
from __future__ import annotations

from deputyguard import synthetic as syn

from conftest import (D28, MI, SITE, T_REG, agent_by_key, all_edges, bot, declare, edge_to, mapping,
                      mini_tenant, only, registry, seen, snapshot, World)


def two_agents_on_one_identity(world, *activity_rows, audit_scope: str = "audit"):
    world.load(
        "tx",
        registry(declare("CA-1", "Claims Assistant"), declare("RB-2", "Reporting Bot"),
                 mapping("CA-1", bot(1)), mapping("RB-2", bot(2))),
        snapshot("inv-1", D28, seen("inv-1", D28, bot(1), display_name="Claims Assistant"),
                 seen("inv-1", D28, bot(2), display_name="Reporting Bot")),
        snapshot("dir-1", D28,
                 seen("dir-1", D28, MI, "service_principal", display_name="mi-claims-shared"),
                 syn.relation("dir-1:runs-as:1", D28, bot(1), "RUNS_AS", MI),
                 syn.relation("dir-1:runs-as:2", D28, bot(2), "RUNS_AS", MI),
                 scope="dir"),
        syn.run("aud-1", audit_scope, D28, list(activity_rows)),
    )
    page = world.agents("tx-op")
    return agent_by_key(page, "CA-1"), agent_by_key(page, "RB-2")


# --- identity -----------------------------------------------------------------

def test_display_name_is_never_a_join_key(world):
    world.load(
        "tx",
        registry(declare("CA-1", "Claims Assistant"), mapping("CA-1", bot(1))),
        snapshot("inv-1", D28,
                 seen("inv-1", D28, bot(1), display_name="Claims Assistant"),
                 seen("inv-1", D28, bot(7), display_name="Claims Assistant",
                      owner_ref={"type": "system_user", "id": "0f8c-owner-guid"})),
    )
    page = world.agents("tx-op")
    registered = agent_by_key(page, "CA-1")
    candidate = only(a for a in page["agents"] if a["key"] is None)

    assert len(page["agents"]) == 2
    assert [d["runtime"]["native"]["id"] for d in registered["deployments"]] == ["bot-1"]
    assert candidate["lifecycle"] == "discovered_candidate"
    assert candidate["display_name"] == registered["display_name"] == "Claims Assistant"
    assert candidate["id"] != registered["id"]
    # A platform owner GUID is not a business owner.
    assert candidate["owners"] == {"business": None, "technical": None, "deputy": None}
    assert candidate["ownership_status"] == "missing"
    assert only(candidate["deployments"])["runtime"]["source_owner_ref"] == {
        "type": "system_user", "id": "0f8c-owner-guid"}
    assert only(candidate["deployments"])["attribution"]["status"] == "unmapped"
    # The matching name proposes a link for review. It does not merge anything.
    review = only(r for r in world.deps("tx-op", candidate["id"])["unresolved"] if r["type"] == "candidate_link")
    assert [c["key"] for c in review["candidates"]] == ["CA-1"]
    assert registered["open_reviews"] == candidate["open_reviews"] == 1


def test_recreated_native_id_with_a_new_generation_is_a_distinct_deployment(world):
    world.load(
        "tx",
        registry(declare("CA-1", "Claims Assistant"), mapping("CA-1", bot(1))),
        snapshot("inv-1", D28, seen("inv-1", D28, bot(1)), seen("inv-1", D28, bot(1, generation="2"))),
    )
    page = world.agents("tx-op")
    registered = agent_by_key(page, "CA-1")
    recreated = only(a for a in page["agents"] if a["key"] is None)

    assert [d["runtime"]["native"]["generation"] for d in registered["deployments"]] == ["1"]
    assert [d["runtime"]["native"]["generation"] for d in recreated["deployments"]] == ["2"]
    assert registered["deployments"][0]["id"] != recreated["deployments"][0]["id"]


def test_the_same_native_id_in_two_environments_is_two_deployments(world):
    test_bot = bot(1, instance="org-test", environment="test")
    world.load(
        "tx",
        registry(declare("CA-1", "Claims Assistant"), mapping("CA-1", bot(1)), mapping("CA-1", test_bot)),
        snapshot("inv-1", D28, seen("inv-1", D28, bot(1))),
        snapshot("it-1", D28, seen("it-1", D28, test_bot), scope="inv-test"),
    )
    deployments = agent_by_key(world.agents("tx-op"), "CA-1")["deployments"]

    assert sorted(d["environment"] for d in deployments) == ["prod", "test"]
    assert len({d["id"] for d in deployments}) == 2
    assert len({d["runtime"]["id"] for d in deployments}) == 2


def test_mapping_to_an_undeclared_agent_has_no_owner(world):
    world.load("tx", registry(mapping("GH-0", bot(1))), snapshot("inv-1", D28, seen("inv-1", D28, bot(1))))

    agent = agent_by_key(world.agents("tx-op"), "GH-0")

    assert agent["lifecycle"] == "unregistered"
    assert agent["ownership_status"] == "missing"


def test_incomplete_ownership_is_reported_not_assumed(world):
    world.load("tx", registry(declare("CA-1", "Claims Assistant", deputy=None), mapping("CA-1", bot(1))),
               snapshot("inv-1", D28, seen("inv-1", D28, bot(1))))

    agent = agent_by_key(world.agents("tx-op"), "CA-1")

    assert agent["owners"] == {"business": "Maya Chen", "technical": "Priya Nair", "deputy": None}
    assert agent["ownership_status"] == "incomplete"


# --- conflicting attribution -------------------------------------------------------

def test_conflicting_mappings_are_disputed_and_never_merged(world):
    world.load(
        "tx",
        registry(declare("CA-1", "Claims Assistant"), declare("RB-2", "Reporting Bot"),
                 mapping("CA-1", bot(9)), mapping("RB-2", bot(9))),
        snapshot("inv-1", D28, seen("inv-1", D28, bot(9), display_name="Export Helper")),
    )
    page = world.agents("tx-op")
    claims, reporting = agent_by_key(page, "CA-1"), agent_by_key(page, "RB-2")
    disputed = only(claims["deployments"])

    assert len(page["agents"]) == 2  # no third agent, no merge
    assert disputed["id"] == only(reporting["deployments"])["id"]
    assert disputed["attribution"]["status"] == "disputed"
    assert sorted(disputed["attribution"]["candidate_agent_ids"]) == sorted([claims["id"], reporting["id"]])
    for agent in (claims, reporting):
        assert agent["deployment_counts"] == {"observed": 0, "not_observed": 0, "unknown": 0, "disputed": 1}
    review = only(r for r in world.deps("tx-op", claims["id"])["unresolved"] if r["type"] == "disputed_mapping")
    assert sorted(c["key"] for c in review["candidates"]) == ["CA-1", "RB-2"]
    assert len(review["evidence"]) == 2


def test_shared_principal_activity_stays_on_the_principal(world):
    claims, reporting = two_agents_on_one_identity(
        world, syn.activity("aud-1:read", D28, MI, "read", SITE))
    deps = world.deps("tx-op", claims["id"])

    # The deployment's own dependencies stop at the identity it runs as.
    assert [(e["predicate"], e["resource"]["native"]["id"]) for e in all_edges(deps)] == [("RUNS_AS", "mi-1")]
    review = only(r for r in deps["unresolved"] if r["type"] == "unresolved_attribution")
    assert sorted(c["key"] for c in review["candidates"]) == ["CA-1", "RB-2"]
    assert review["evidence"] == [world.evidence_id("tx", "aud-1:read")]
    assert only(r for r in world.deps("tx-op", reporting["id"])["unresolved"])["id"] == review["id"]
    # The read itself is recorded against the principal, as observed.
    edges = world.service.projection("tx").edges.values()
    reads = only(e for e in edges if e.predicate == "READS")
    assert [a.basis for a in reads.assertions] == ["observed"]
    assert world.service.projection("tx").nodes[reads.from_id].native.id == "mi-1"


def test_bridged_activity_is_observed_only_on_the_named_runtime(world):
    claims, reporting = two_agents_on_one_identity(
        world, syn.activity("aud-1:read", D28, MI, "read", SITE, bridge=syn.bridge("run_id", bot(2))))

    reporting_edge = edge_to(world.deps("tx-op", reporting["id"]), "READS", "site-1")
    claims_deps = world.deps("tx-op", claims["id"])

    assert reporting_edge["attribution"] == {"status": "established", "basis": ["observed"]}
    assert only(reporting_edge["assertions"])["bridge"] == "run_id"
    assert [e["predicate"] for e in all_edges(claims_deps)] == ["RUNS_AS"]
    assert claims_deps["unresolved"] == []


def test_a_bridge_from_a_source_without_attribution_capability_is_ignored():
    weak = syn.scope("audit-weak", "audit.log", "audit-prod", "prod", ["activity"], mode="incremental")
    world = World().add_tenant(mini_tenant("tx", extra_scopes=[weak]))
    claims, reporting = two_agents_on_one_identity(
        world, syn.activity("aud-1:read", D28, MI, "read", SITE, bridge=syn.bridge("run_id", bot(2))),
        audit_scope="audit-weak")

    deps = world.deps("tx-op", reporting["id"])

    assert [e["predicate"] for e in all_edges(deps)] == ["RUNS_AS"]
    assert only(deps["unresolved"])["type"] == "unresolved_attribution"


def test_a_denied_attempt_is_never_access(world):
    claims, _ = two_agents_on_one_identity(
        world, syn.activity("aud-1:write", D28, MI, "write", SITE, result="denied",
                            bridge=syn.bridge("trace_id", bot(1))))

    edge = edge_to(world.deps("tx-op", claims["id"]), "WRITES", "site-1")

    assert edge["attribution"] == {"status": "attempt_only", "basis": []}
    assert edge["assertions"] == []
    assert edge["attempts"] == {"denied": 1, "error": 0, "unknown": 0}
    assert edge["attempt_evidence"] == [world.evidence_id("tx", "aud-1:write")]


def test_an_inferred_link_stays_a_candidate_however_many_sources_agree(world):
    task = syn.ref("endpoint.scheduled_task", "task-9", instance="fleet", environment="prod")
    world.load(
        "tx",
        registry(declare("CA-1", "Claims Assistant"), mapping("CA-1", bot(1)),
                 syn.relation("reg:guess", T_REG, task, "INVOKES", bot(1), attribution="inferred")),
        snapshot("inv-1", D28, seen("inv-1", D28, bot(1)),
                 syn.relation("inv-1:guess", D28, task, "INVOKES", bot(1), attribution="inferred")),
    )
    edge = edge_to(world.deps("tx-op", agent_by_key(world.agents("tx-op"), "CA-1")["id"]), "INVOKES", "task-9")

    assert edge["direction"] == "inbound"
    assert edge["attribution"] == {"status": "candidate", "basis": ["inferred"]}
    assert len(edge["assertions"]) == 2
    assert edge["resource"]["referenced_only"] is True
    assert edge["resource"]["observed_state"] == "unknown"


def test_agreement_lists_each_class_and_promotes_none(world):
    world.load(
        "tx",
        registry(declare("CA-1", "Claims Assistant"), mapping("CA-1", bot(1)),
                 syn.relation("reg:runs-as", T_REG, bot(1), "RUNS_AS", MI, attribution="declared")),
        snapshot("inv-1", D28, seen("inv-1", D28, bot(1))),
        snapshot("dir-1", D28, seen("dir-1", D28, MI, "service_principal"),
                 syn.relation("dir-1:runs-as", D28, bot(1), "RUNS_AS", MI, grant_ref="grant-21",
                              rights=["read"], conditions={"recipient_domain": "example.test"}),
                 scope="dir"),
    )
    edge = edge_to(world.deps("tx-op", agent_by_key(world.agents("tx-op"), "CA-1")["id"]), "RUNS_AS", "mi-1")

    assert edge["attribution"] == {"status": "established", "basis": ["authorized", "declared"]}
    assert sorted(a["basis"] for a in edge["assertions"]) == ["authorized", "declared"]
    authorized = only(a for a in edge["assertions"] if a["basis"] == "authorized")
    assert (authorized["grant_ref"], authorized["rights"]) == ("grant-21", ["read"])
    assert authorized["conditions"] == {"recipient_domain": "example.test"}
    assert edge["observation_window"] == {"first": T_REG, "last": D28}
    assert edge["presence"] == "observed"
