"""The asset card and the bounded reach behind it: possible, observed and unknown stay separate."""
from __future__ import annotations

import importlib.util
import itertools
from pathlib import Path

import pytest

from deputyguard import smb_fixture as fx
from deputyguard import synthetic as syn
from deputyguard.errors import NotFound
from deputyguard.exposure import reach
from deputyguard.findings import USAGE_LABELS, classify_signals

from conftest import D28, World, mini_tenant, only
from smbkit import D3, TECH, W, card, declare, dump, mapped, platform_run, register, runtime_run, smb_world

LAB = Path(__file__).resolve().parents[2] / "lab"


def lab_engine():
    spec = importlib.util.spec_from_file_location("lab_engine", LAB / "engine.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def capability(page: dict, action: str, native_id: str) -> dict:
    return only(c for c in page["can_do"] if c["action"] == action and c["resource"]["native"]["id"] == native_id)


# --- the seeded invoice agent ------------------------------------------------------------------------

@pytest.fixture(scope="module")
def invoice(demo) -> dict:
    return card(demo, "INV-02", "acct-tech")


def test_identity_says_who_owns_it_and_whether_it_is_permitted(invoice):
    identity = invoice["identity"]
    owners = {o["role"]: o for o in identity["owners"]}

    assert (identity["name"], identity["asset_type"], identity["approval"]) == ("Invoice Assistant", "agent", "approved")
    assert (identity["declared_lifecycle"], identity["lifecycle_since"]) == ("removed", fx.T_REMOVED)
    assert (owners["business"]["name"], owners["business"]["roster_status"], owners["business"]["end_date"]) == (
        "Morgan Ellis", "leaving", "2027-01-01")
    assert owners["technical"]["roster_status"] == "active"
    assert (owners["backup"]["name"], owners["backup"]["roster_status"]) == (None, "unassigned")
    assert identity["usage"]["code"] == "agent_candidate"
    assert invoice["context"]["console"] == f"/#/asset/{invoice['asset']['id']}"


def test_runs_here_names_the_trigger_and_the_identity(invoice):
    runs = only(invoice["runs_here"])

    assert runs["deployment"]["runtime"]["native"]["id"] == "agent-invoice"
    assert sorted((t["resource"]["native"]["id"], t["state"], t["certainty"], t["current"])
                  for t in runs["triggers"]) == [
        # FIN-14 has not reported since the last complete inventory: a last known trigger, not a current one.
        ("FIN-14.invoice-runner", "enabled", "confirmed", False),
        ("task-invoice-external", "enabled", "confirmed", True)]
    assert [(i["resource"]["native"]["id"], i["resource"]["display_name"], i["shared"]) for i in runs["identities"]] == [
        ("svc-finance-automation", "Finance Automation", True)]
    assert runs["deployment"]["revision_label"] == "v7" and runs["deployment"]["environment"] == "prod"


def test_can_do_separates_confirmed_new_and_not_current(invoice):
    listed = {(c["action"], c["resource"]["native"]["id"]) for c in invoice["can_do"]}
    send = capability(invoice, "send", "ext-any-recipient")
    read = capability(invoice, "read", "fs-invoices")
    mailbox = capability(invoice, "read", "mbx-accounts-payable")

    assert listed == {
        ("read", "fs-invoices"), ("read", "hr-timesheets"), ("write", "fs-payroll-export"),
        ("read", "mbx-accounts-payable"), ("query", "idx-finance"), ("write", "mem-invoice"),
        ("delegate", "tool-mail"), ("send", "ext-any-recipient")}
    assert (send["certainty"], send["external"], send["new_since_baseline"], send["observed"]) == (
        "confirmed", True, True, False)
    assert [v["native"]["id"] for v in send["via"]] == ["tool-mail"]
    assert (read["via_shared"], read["observed"], read["new_since_baseline"]) == (True, True, False)
    assert [v["native"]["id"] for v in read["via"]] == ["svc-finance-automation"]
    # The delegated access export is nine days old: the grant is the last known state, not a current fact.
    assert (mailbox["certainty"], mailbox["current"], mailbox["via"]) == ("confirmed", False, [])
    assert capability(invoice, "write", "mem-invoice")["via"] == []


def test_has_done_lists_only_what_was_attributed_to_this_workload(invoice):
    done = invoice["has_done"]
    read = only(done["operations"])

    assert (read["action"], read["resource"]["native"]["id"], read["count"]) == ("read", "fs-invoices", 2)
    assert read["window"] == {"first": "2026-12-23T09:01:00Z", "last": "2026-12-24T09:02:00Z"}
    assert len(read["evidence"]) == 2
    # The timesheet read happened on the shared identity. It is shown as unattributed, not as this agent's.
    unattributed = only(done["unattributed"])
    assert sorted(c["key"] for c in unattributed["candidates"]) == ["INV-02", "PAY-01"]
    assert not [o for o in done["operations"] if o["resource"]["native"]["id"] == "hr-timesheets"]
    assert not [o for o in done["operations"] if o["action"] == "send"]


def test_if_turned_off_protects_the_shared_identity(invoice):
    turned_off = invoice["if_turned_off"]
    shared = only(s for s in turned_off["shared"] if s["resource"]["native"]["id"] == "svc-finance-automation")

    assert sorted(t["resource"]["native"]["id"] for t in turned_off["starts_it"]) == [
        "FIN-14.invoice-runner", "task-invoice-external"]
    assert sorted(c["agent_key"] for c in shared["consumers"]) == ["INV-02", "PAY-01"]
    assert shared["broad_removal"]["allowed"] is False
    assert shared["safe_action"] == "detach_binding_only"
    assert [d["resource"]["native"]["id"] for d in turned_off["data_remaining"]] == ["mem-invoice"]
    assert turned_off["verification"] == "open"
    assert sorted(turned_off["blocked_by"]) == ["Delegated access export", "Endpoint task inventory"]
    # Business records it only reads, and anything payroll also depends on, are listed as things to keep.
    keep = {p["resource"]["display_name"]: p["reason"] for p in turned_off["preserve"]}
    assert keep["Original invoice files"] == "business_record"
    assert keep["Shared finance index"] == keep["Finance Automation"] == "shared_resource"
    assert "Invoice Assistant memory" not in keep
    index = only(s for s in turned_off["steps"] if "Shared finance index" in s["text"])
    assert index["kind"] == "remove_access" and index["text"].startswith("Remove Invoice Assistant's ability to query")
    assert turned_off["scope_limits"] == ["Personal and unmanaged devices"]


def test_summary_statements_carry_their_evidence(demo, invoice):
    topics = {s["topic"]: s for s in invoice["summary"]}

    assert set(topics) == {"register", "schedule", "capability", "owner", "shared", "usage"}
    assert "1 other" in topics["shared"]["text"] and "Finance Automation" in topics["shared"]["text"]
    assert "outside the company" in topics["capability"]["text"]
    assert "Morgan Ellis" in topics["owner"]["text"] and "2027-01-01" in topics["owner"]["text"]
    for statement in invoice["summary"]:
        assert statement["evidence"], statement["topic"]
        for evidence_id in statement["evidence"]:
            assert demo.evidence("acct-tech", evidence_id)["id"] == evidence_id


def test_history_and_actions_do_not_overstate_this_build(invoice):
    history = [(h["type"], h["at"]) for h in invoice["history"]]
    actions = {a["action"]: a for a in invoice["actions"]}

    assert ("enrolled", fx.T_ENROL) in history
    assert ("lifecycle_changed", fx.T_REMOVED) in history
    assert ("access_added", "2026-12-28T07:00:00Z") in history
    assert [h["at"] for h in invoice["history"]] == sorted((h["at"] for h in invoice["history"]), reverse=True)
    assert list(actions) == ["keep", "transfer", "quarantine", "retire", "destroy"]
    # Keep and transfer are recorded by a member of an operator workspace (DG-03), a quarantine case is opened
    # by one (DG-04) and a retirement case drafted by one (DG-05); a sample sign-in is offered none of them.
    # A destruction case is drafted by one on Premium (DG-06); a sample sign-in is offered none of them.
    assert all(a["available"] is False and a["reason"] for a in actions.values())
    assert {name: a["status"] for name, a in actions.items()} == {
        "keep": "not_permitted", "transfer": "not_permitted", "quarantine": "not_permitted",
        "retire": "not_permitted", "destroy": "not_permitted"}
    assert "simulation" in actions["quarantine"]["reason"].lower()
    assert "simulation" in actions["retire"]["reason"].lower() and "changes" in actions["retire"]["reason"]
    # Gap G-020: a system's own record carries no sentence about what the workspace pays for.
    assert "Premium" not in actions["destroy"]["reason"] and "simulation" in actions["destroy"]["reason"].lower()


def test_other_seeded_cards(demo):
    payroll, expense, script = (card(demo, key, "acct-tech") for key in ("PAY-01", "EXP-03", "REC-04"))
    # An obligation can have several checks (a binding that is gone, a grant that is not): take the worst.
    rank = {"met": 0, "unverified": 1, "open": 2}
    checks: dict[str, str] = {}
    for c in expense["if_turned_off"]["exit_checks"]:
        if rank[c["status"]] >= rank[checks.get(c["obligation"], "met")]:
            checks[c["obligation"]] = c["status"]

    done = only(payroll["has_done"]["operations"])
    assert (done["action"], done["resource"]["native"]["id"], done["count"]) == ("write", "fs-payroll-export", 1)
    assert {s["resource"]["display_name"]: sorted(c["agent_key"] for c in s["consumers"])
            for s in payroll["if_turned_off"]["shared"]} == {
        "Finance Automation": ["INV-02", "PAY-01"], "Shared finance index": ["INV-02", "PAY-01"]}
    assert only(payroll["if_turned_off"]["survivors"])["asset"]["key"] == "INV-02"
    assert payroll["identity"]["usage"]["code"] == "unknown"

    assert (checks["runtime"], checks["execution"], checks["access"]) == ("met", "open", "open")
    assert expense["if_turned_off"]["verification"] == "open"

    assert script["identity"]["usage"]["code"] == "ai_capable"
    assert only(script["runs_here"])["deployment"]["runtime"]["observed_state"] == "unknown"
    assert {o["role"]: o["roster_status"] for o in script["identity"]["owners"]} == {
        "business": "unassigned", "technical": "leaving", "backup": "unassigned"}


def test_card_lookup_is_tenant_scoped(demo):
    asset = card(demo, "INV-02", "acct-tech")["asset"]["id"]
    for principal, target in (("t1-operator", asset), ("acct-tech", "agt_" + "0" * 20), ("acct-tech", "nope")):
        with pytest.raises(NotFound):
            demo.service.workspace.asset_get(demo.ctx(principal), target)


# --- evidence levels (workflow 3) ------------------------------------------------------------------------

def test_sdk_reference_inference_and_autonomous_run_get_distinct_labels():
    world = smb_world()
    signals = {"A": ["sdk"], "B": ["attributed_inference"], "C": ["attributed_inference", "tool_loop"], "D": [],
               "E": ["ci_callsite"]}
    world.load(W, register(*[declare(k, f"System {k}") for k in signals], *[mapped(k, fx.runtime("script", f"s-{k}"))
                                                                         for k in signals]),
               runtime_run("rt-1", D3, *[syn.usage_signal(f"rt-1:{k}:{s}", D3, fx.runtime("script", f"s-{k}"), s)
                                         for k, values in signals.items() for s in values]))
    usage = {k: card(world, k)["identity"]["usage"] for k in signals}

    assert {k: u["code"] for k, u in usage.items()} == {
        "A": "ai_capable", "B": "ai_use_observed", "C": "agent_candidate", "D": "unknown", "E": "potential_ai_use"}
    assert len({u["label"] for u in usage.values()}) == 5
    assert usage["A"]["safe_decision"] == "Inventory only"
    # No signal is not a clean result.
    assert usage["D"]["label"] == "Unknown" and "do not mark clean" in usage["D"]["safe_decision"]
    assert usage["C"]["evidence"] and not usage["D"]["evidence"]


def test_usage_labels_agree_with_the_lab_triage_tool():
    lab = lab_engine()
    same = {"agent candidate: review authorization": "agent_candidate",
            "AI use observed, autonomy unknown": "ai_use_observed", "capability only": "ai_capable",
            "insufficient evidence": "unknown"}
    vocabulary = ["sdk", "mcp_config", "attributed_inference", "tool_loop"]
    for size in range(len(vocabulary) + 1):
        for subset in itertools.combinations(vocabulary, size):
            assert classify_signals(subset) == same[lab.classify(list(subset))], subset
    # A declared call site ranks above a package reference and below an observed response.
    assert classify_signals(["sdk", "ci_callsite"]) == "potential_ai_use"
    assert classify_signals(["ci_callsite", "attributed_inference"]) == "ai_use_observed"
    assert set(USAGE_LABELS) == {"agent_candidate", "ai_use_observed", "potential_ai_use", "ai_capable", "unknown"}


# --- reach rules ---------------------------------------------------------------------------------------------

def graph_world(*rows: dict, activity=()):
    world = smb_world()
    world.load(W, register(declare("A", "System A", asset_type="agent"), declare("B", "System B", asset_type="agent"),
                           mapped("A", fx.runtime("agent", "a")), mapped("B", fx.runtime("agent", "b"))),
               platform_run("plat-1", D3, *rows), runtime_run("rt-1", D3, *activity))
    return world


A, B = fx.runtime("agent", "a"), fx.runtime("agent", "b")
TOOL = syn.ref("automation.connector", "tool", instance="automation-platform", environment="prod")
INDEX = syn.ref("search.index", "index", instance="automation-platform", environment="prod")
VAULT = syn.ref("files.folder", "vault", instance="automation-platform", environment="prod")


def test_a_cycle_terminates_and_never_leads_back_to_the_start():
    world = graph_world(syn.relation("r1", D3, A, "DELEGATES_TO", TOOL), syn.relation("r2", D3, TOOL, "INVOKES", A),
                        syn.relation("r3", D3, TOOL, "SENDS_TO", fx.EXTERNAL))
    page = card(world, "A")

    assert {(c["action"], c["resource"]["native"]["id"]) for c in page["can_do"]} == {
        ("delegate", "tool"), ("send", "ext-any-recipient")}
    assert all(c["resource"]["native"]["id"] != "a" for c in page["can_do"])


def test_a_shared_service_is_not_a_path_to_its_other_consumers():
    world = graph_world(syn.relation("r1", D3, A, "QUERIES", INDEX), syn.relation("r2", D3, B, "QUERIES", INDEX),
                        syn.relation("r3", D3, B, "WRITES", VAULT), syn.relation("r4", D3, INDEX, "READS", VAULT))
    page = card(world, "A")

    assert [(c["action"], c["resource"]["native"]["id"]) for c in page["can_do"]] == [("query", "index")]
    shared = only(page["if_turned_off"]["shared"])
    assert sorted(c["agent_key"] for c in shared["consumers"]) == ["A", "B"]


def test_inferred_links_and_denied_attempts_never_become_capability_or_history():
    world = graph_world(
        syn.relation("r1", D3, A, "READS", VAULT, attribution="inferred"),
        activity=[syn.activity("a1", D3, A, "delete", INDEX, result="denied")])
    page = card(world, "A")
    guess = only(page["can_do"])

    assert (guess["action"], guess["certainty"], guess["basis"], guess["observed"]) == ("read", "unknown", ["inferred"], False)
    assert page["has_done"]["operations"] == []
    attempt = only(page["has_done"]["attempts"])
    assert (attempt["action"], attempt["denied"]) == ("delete", 1)


def test_reach_reproduces_the_lab_exposure_fixture():
    lab = lab_engine()
    verbs = {"wakes": "TRIGGERS", "invokes": "INVOKES", "assumes": "RUNS_AS", "reads": "READS", "writes": "WRITES",
             "queries": "QUERIES", "delegates": "DELEGATES_TO", "sends": "SENDS_TO", "calls": "INVOKES"}

    def node(name: str) -> dict:
        return syn.ref("lab.node", name, instance="org-prod", environment="prod")

    world = World().add_tenant(mini_tenant("tx"))
    world.load("tx", syn.run("inv-1", "inv", D28, [
        syn.relation(f"e{i}", D28, node(src), verbs[verb], node(dst)) for i, (src, verb, dst) in enumerate(lab.EDGES)]))
    projection = world.service.projection("tx")
    ids = {n.native.id: n.id for n in projection.nodes.values()}
    names = {v: k for k, v in ids.items()}
    ours = reach(projection, ids["claims"])
    expected = lab.exposure()

    def flat(path) -> list[str]:
        out = ["claims"]
        for hop in path.hops:
            out += [hop.edge.predicate.value, names[hop.node_id]]
        return out

    lab_paths = [[verbs.get(part, part) for part in path] for path in expected["baseline_possible_paths"]]
    assert sorted(flat(p) for p in ours.paths) == sorted(lab_paths)
    assert expected["other_consumer_not_reachable"] not in {names[p.hops[-1].node_id] for p in ours.paths}
    assert sorted(names[n] for n in ours.started_by) == sorted(expected["inbound_triggers"])
    assert ours.truncated is False
