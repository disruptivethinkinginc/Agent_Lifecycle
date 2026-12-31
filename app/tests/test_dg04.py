"""DG-04 acceptance: planned and emergency quarantine as a simulation inside the product, with technical
and business clocks, guided release and evidence review.

Exit condition: Q01 to Q20 of the quarantine specification pass at the product's own surface, and nothing
is ever purged or put back in service by a timer.

Everything is synthetic. DeputyGuard contains nothing here: a case is a frozen list of checks, proposed
hand-offs for named administrators, and readings a member imports from the system that governs each check.
A check counts as confirmed only from a current reading by that system. Q13 to Q16 and Q20 turn on
destruction work, which the product does not offer before DG-06: those tests hold what the product shows
at this slice, and ``test_quarantine.py`` holds the full rule in the decision model.
"""
from __future__ import annotations

import re
from datetime import timedelta

import pytest

from deputyguard import accounts
from deputyguard.operations import CASE_TOOLS, MCP_TOOLS, OPERATIONS

from conftest import NOW, FixedClock, only, parse
from test_dg02 import OP, OP2, _demo, asset, asset_id, auth, create, events, mcp, ok, person_id, plan, read, send, today
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)
from test_dg03 import REV, W1, access, err, grant, register, roster

SYSTEMS = [asset("A-1", "Invoice assistant", owner_id="P-1", owner="Ana Ruiz", purpose="Matches invoices"),
           asset("A-2", "Payroll runner", owner_id="P-3", owner="Cy Okoro")]
GRANTS = [grant("A-1", "share-invoices", "read", resource_name="Invoices folder"),
          grant("A-2", "share-invoices", "read", resource_name="Invoices folder"),
          grant("A-1", "mail-out", "send", resource_name="Outside recipients", resource_type="external")]
PROTECTIVE = {"pause", "block", "restrict", "detach", "protect", "reconcile", "check"}


def t(minutes: float = 0) -> str:
    """Minutes after the fixed clock: Monday 28 December 2026, 14:00 UTC."""
    return (parse(NOW) + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def at(world, minutes: float) -> None:
    world.clock.set(t(minutes))


def contract(world, asset_ref: str, **answers):
    current = read(world, f"/v1/assets/{asset_ref}/contract")
    return ok(send(world, f"/v1/assets/{asset_ref}/contract", {"expected_revision": current["revision"], **answers}))


def build(world, edition: str = "Professional"):
    """Invoice assistant and Payroll runner both run as Finance Automation; the assistant starts on a schedule."""
    world.ws = create(world)
    plan(world, world.ws, edition)
    roster(world)
    assert register(world, SYSTEMS).status_code == 200
    ok(access(world, GRANTS, W1))
    accounts.grant(world.store, world.ws, REV, "reviewer", actor="fixture", now=world.clock())
    world.a1, world.a2 = asset_id(world, "A-1"), asset_id(world, "A-2")
    world.ana, world.cy = person_id(world, "P-1"), person_id(world, "P-3")
    contract(world, world.a1, starts="schedule", runs_as="Finance Automation", verifier_id=world.cy)
    contract(world, world.a2, runs_as="Finance Automation")
    return world


@pytest.fixture
def q(w):  # noqa: F811
    return build(w)


def draft(world, key: str = "q1", who: str = OP, **over):
    body = {"operation_key": key, "asset_id": world.a1, "mode": "planned",
            "reason": "Its owner is leaving and nobody has accepted it", "decision_owner_id": world.ana,
            "review_on": "2027-01-04"}
    body.update(over)
    return send(world, "/v1/quarantines", {k: v for k, v in body.items() if v is not None}, who)


def case(world, case_id: str, who: str = OP) -> dict:
    return read(world, f"/v1/quarantines/{case_id}", who)


def confirm(world, case_id: str, who: str = OP):
    revision = case(world, case_id, who)["scope"]["revision"]
    return send(world, f"/v1/quarantines/{case_id}/confirmation", {"expected_scope_revision": revision}, who)


def opened(world, key: str = "q1", **over) -> str:
    made = ok(draft(world, key, **over))
    assert ok(confirm(world, made["id"]))["state"] == "open"
    return made["id"]


def check(view: dict, key: str) -> dict:
    return only(c for c in view["checks"] if c["key"] == key or c["key"].startswith(key + ":"))


def row(view: dict, key: str, result: str | None = None, occurred: str | None = None, **more) -> dict:
    """One reading, addressed to a check by its reference and named for the system that governs it."""
    c = check(view, key)
    return {"control": c["ref"], "source": more.pop("source", c["authority"]), "result": result or c["desired"],
            "occurred_at": occurred or view["as_of"], **more}


def readings(world, case_id: str, rows: list[dict], who: str = OP, collected: str | None = None):
    return send(world, f"/v1/quarantines/{case_id}/readings",
                {"collected_at": collected or world.clock().strftime("%Y-%m-%dT%H:%M:%SZ"), "rows": rows}, who)


def contain(world, case_id: str, skip: tuple[str, ...] = ()) -> dict:
    """Every system reports its own check as it should be. Old access is covered to the end of its lifetime."""
    view = case(world, case_id)
    now = view["as_of"]
    rows = []
    for c in view["checks"]:
        if c["key"] in skip or c["key"].split(":")[0] in skip:
            continue
        if c["residual_minutes"]:
            stopped = (parse(now) - timedelta(minutes=c["residual_minutes"] + 5)).strftime("%Y-%m-%dT%H:%M:%SZ")
            rows.append({"control": c["ref"], "source": c["change_source"], "kind": "change",
                         "result": "issuance stopped", "occurred_at": stopped})
            rows.append({"control": c["ref"], "source": c["authority"], "result": c["desired"], "occurred_at": now,
                         "covers_through": now})
        else:
            rows.append({"control": c["ref"], "source": c["authority"], "result": c["desired"], "occurred_at": now})
    assert ok(readings(world, case_id, rows))["rejected"] == []
    return case(world, case_id)


def verified(world, key: str = "q1", **over) -> str:
    case_id = opened(world, key, **over)
    at(world, 120)
    assert contain(world, case_id)["assurance"] == "verified_in_scope"
    return case_id


def kinds(view: dict, kind: str) -> list[dict]:
    return [h for h in view["handoffs"] if h["kind"] == kind]


# --- the preview ----------------------------------------------------------------------------------------

def test_dg04_the_preview_has_four_panels_names_who_else_is_affected_and_changes_nothing(q):
    sample = only(a["id"] for a in read(q, "/v1/agents", "acct-tech", limit=200)["agents"] if a["key"] == "INV-02")
    firm = read(q, "/v1/workspace", "acct-tech")["workspace"]["id"]
    before = len(events(q, firm))
    page = read(q, f"/v1/assets/{sample}/quarantine-preview", "acct-tech")

    assert {"stop_now", "preserve", "other_services_affected", "cannot_verify_yet"} <= set(page)
    for step in page["stop_now"]:
        assert step["native_control"] and step["who_can_change_it"] and step["confirmed_by"], step
        assert step["how_to_reverse"], step                       # reversal is said, never left to be assumed
        assert step["effect"] in PROTECTIVE and step["reversible"] is True
    # Payroll shares the account. It is named as affected, and no step turns the account itself off.
    affected = only(s for s in page["other_services_affected"] if s["name"] == "Payroll Runner")
    assert "Finance Automation" in affected["because"] and "both" in affected["because"]
    assert not [s for s in page["stop_now"] if re.search(r"(disable|delete|turn off) (the identity )?finance automation",
                                                         s["native_control"], re.I)]
    assert [c for c in page["required_checks"] if c["label"] == "Payroll Runner still working"]
    # What a source that is not current would have to show is said, not assumed.
    cannot = " ".join(c["why"] for c in page["cannot_verify_yet"])
    assert "Endpoint task inventory" in cannot and "Delegated access export" in cannot
    assert any("Original invoice files" in text for text in page["preserve"])
    assert page["changes_nothing"] is True and page["simulation"]
    assert len(events(q, firm)) == before

    # The same read on the operator's own workspace, on any plan, with no case opened by it.
    plan(q, q.ws, "Free")
    own = read(q, f"/v1/assets/{q.a1}/quarantine-preview")
    assert [c["label"] for c in own["required_checks"]] == [
        "Its schedule stopped", "New runs blocked", "Work in flight reconciled",
        "Existing access through Finance Automation", "Access to Invoices folder contained",
        "Access to Outside recipients contained", "Payroll runner still working"]
    assert only(own["other_services_affected"])["name"] == "Payroll runner"
    assert read(q, "/v1/quarantines")["cases"] == []
    assert not events(q, q.ws, "quarantine_requested")


def test_dg04_a_request_is_a_draft_until_a_person_confirms_the_frozen_scope(q):
    made = ok(draft(q))
    assert re.fullmatch(r"qtn_[0-9a-f]{20}", made["id"]) and made["number"] == "DG-1042"
    assert (made["state"], made["operating_state"], made["assurance"]) == ("draft", "active", "unknown")
    assert made["scope"] == {**made["scope"], "revision": 1, "approval": "not_confirmed"}
    assert [c["ref"] for c in made["checks"]] == [f"C{n}" for n in range(1, 8)]
    for target in made["plan_snapshot"]["targets"]:
        assert target["key"] and "native_id" in target and "generation" in target
    assert made["handoffs"] == [] and "draft" in made["headline"].lower()

    # A retry with the same key is the same draft; the same key for something else is refused.
    assert ok(draft(q))["id"] == made["id"] and len(events(q, q.ws, "quarantine_requested")) == 1
    assert err(draft(q, reason="Something else entirely")) == (409, "key_conflict")
    # Nothing can be handed off from a draft.
    first = made["checks"][0]["ref"]
    assert err(send(q, f"/v1/quarantines/{made['id']}/tasks", {"control": first, "operation_key": "t1"})) == (
        409, "not_confirmed")
    # Confirmation names the scope revision that was read.
    assert err(send(q, f"/v1/quarantines/{made['id']}/confirmation", {"expected_scope_revision": 4})) == (
        409, "stale_revision")
    assert ok(confirm(q, made["id"]))["scope"]["approval"] == "current"

    # Malformed, unbounded and secret-bearing drafts leave nothing behind.
    for bad in ({"mode": "immediate"}, {"reason": ""}, {"review_on": "2026-12-01"}, {"review_on": "2029-01-01"},
                {"asset_id": "agt_" + "0" * 20}, {"decision_owner_id": "per_" + "0" * 20},
                {"reason": "password=ZQ-CANARY-1234567890"}, {"plan": "Premium"}):
        response = draft(q, "bad", **bad)
        assert response.status_code in (400, 404), (bad, response.text)
    assert len(events(q, q.ws, "quarantine_requested")) == 1
    # A second case number follows the first.
    assert ok(draft(q, "q2", asset_id=q.a2, decision_owner_id=q.cy))["number"] == "DG-1043"


# --- Q01 to Q20 -----------------------------------------------------------------------------------------

def test_dg04_q01_front_end_blocked_and_scheduler_enabled_is_partial_with_no_verified_claim(q):
    case_id = opened(q)
    at(q, 10)
    view = case(q, case_id)
    ok(readings(q, case_id, [row(view, "launch", occurred=t(5))]))
    view = case(q, case_id)
    assert (view["operating_state"], view["assurance"]) == ("restricted", "partial")
    assert view["headline"] == "Partly out of service · 1 of 7 confirmed"
    assert view["verified_as_of"] is None and view["records"] == []
    assert check(view, "start")["state"] == "open" and "No confirmation from Scheduler" in check(view, "start")["reason"]

    ok(readings(q, case_id, [row(view, "start", "enabled")]))
    view = case(q, case_id)
    assert check(view, "start")["reason"] == "Scheduler reports enabled"
    assert view["controls"] == {"required": 7, "verified": 1} and "verified" not in view["headline"].lower()


def test_dg04_q02_stopping_new_issuance_leaves_the_access_path_open_until_the_resource_covers_it(q):
    case_id = opened(q)
    at(q, 20)
    view = contain(q, case_id, skip=("identity",))
    identity = check(view, "identity")
    ok(readings(q, case_id, [{"control": identity["ref"], "source": identity["change_source"], "kind": "change",
                              "result": "issuance stopped", "occurred_at": t(15)}]))
    view = case(q, case_id)
    identity = check(view, "identity")
    assert identity["state"] == "open" and "may remain effective until 15:15 UTC" in identity["reason"]
    assert view["assurance"] == "partial" and view["controls"] == {"required": 7, "verified": 6}

    # The resource says "contained", but its report stops before the old access could have run out.
    at(q, 45)
    ok(readings(q, case_id, [row(view, "identity", covers_through=t(40))]))
    assert check(case(q, case_id), "identity")["state"] == "open"

    at(q, 95)
    view = contain(q, case_id, skip=("identity",))
    ok(readings(q, case_id, [row(view, "identity", covers_through=t(75))]))
    view = case(q, case_id)
    assert check(view, "identity")["state"] == "verified" and view["assurance"] == "verified_in_scope"


def test_dg04_q03_a_shared_account_is_never_turned_off_and_payroll_gets_its_own_check(q):
    case_id = opened(q)
    view = case(q, case_id)
    affected = only(view["other_services_affected"])
    assert affected["name"] == "Payroll runner" and "Finance Automation" in affected["because"]
    assert "shared account" in " ".join(view["not_authorized_here"]).lower()
    for c in view["checks"]:
        assert c["effect"] in PROTECTIVE
        assert not re.search(r"(disable|delete|turn off) finance automation", c["native_control"], re.I)
    # Only something in the frozen scope can be handed off.
    assert err(send(q, f"/v1/quarantines/{case_id}/tasks",
                    {"control": "identity/finance-automation", "operation_key": "t1"}))[0] in (400, 404)

    at(q, 120)
    view = contain(q, case_id, skip=("survivor",))
    assert view["assurance"] != "verified_in_scope"
    assert only(view["survivors"]) == {"name": "Payroll runner", "status": "unverified"}
    assert any("Payroll runner still working" in b for b in view["blockers"])


def test_dg04_q04_an_offline_endpoint_or_a_lost_permission_is_unknown_or_stale_never_clean(q):
    case_id = opened(q)
    at(q, 30)
    view = case(q, case_id)
    ok(readings(q, case_id, [row(view, "start", "Connector lost permission", kind="unobservable")]))
    view = case(q, case_id)
    assert (check(view, "start")["state"], check(view, "start")["reason"]) == ("unknown", "Connector lost permission")
    assert view["assurance"] in ("unknown", "partial")

    at(q, 120)
    view = contain(q, case_id)
    assert view["assurance"] == "verified_in_scope"
    at(q, 130)
    ok(readings(q, case_id, [row(view, "start", "Device offline; last seen Tuesday", kind="unobservable")]))
    view = case(q, case_id)
    start = check(view, "start")
    assert start["state"] == "stale" and start["last_confirmed_at"] == t(120) and start["evidence"]
    assert view["assurance"] == "stale" and view["operating_state"] == "quarantined"
    assert "out of date" in view["headline"].lower()


def test_dg04_q05_an_emergency_case_carries_protective_authority_only(q):
    emergency = {"mode": "emergency", "reason": "An unexpected send to an outside address", "review_on": None,
                 "decision_owner_id": None, "retrospective_reviewer_id": q.cy}
    assert err(draft(q, "e1", REV, **emergency)) == (403, "forbidden")
    assert err(draft(q, "e1", **{**emergency, "retrospective_reviewer_id": None})) == (400, "invalid_request")
    case_id = ok(draft(q, "e1", **emergency))["id"]
    view = ok(confirm(q, case_id))
    assert view["mode"] == "emergency" and view["retrospective_reviewer"]["name"] == "Cy Okoro"
    assert view["clocks"]["business"]["review_due"] == t(60)          # a first human review within the hour

    for c in view["checks"]:
        ok(send(q, f"/v1/quarantines/{case_id}/tasks", {"control": c["ref"], "operation_key": "t-" + c["ref"]}))
    view = case(q, case_id)
    assert {h["effect"] for h in kinds(view, "change_request")} <= PROTECTIVE
    never = " ".join(view["not_authorized_here"]).lower()
    for word in ("disposing of or deleting", "release", "hold", "private content"):
        assert word in never, word
    # Nothing is released because an hour went by, and nothing here purges.
    at(q, 200)
    view = case(q, case_id)
    assert view["state"] == "open" and view["release"] is None and view["clocks"]["business"]["state"] == "overdue"
    assert not [op.name for op in OPERATIONS if re.search(r"purge|destroy|dispose|delete", op.name)]


def test_dg04_q06_a_denied_attempt_is_kept_as_a_denial_and_points_at_the_trigger(q):
    case_id = verified(q)
    view = case(q, case_id)
    grant_check = check(view, "access:mail-out")
    ok(readings(q, case_id, [{"control": grant_check["ref"], "source": grant_check["authority"], "kind": "denied",
                              "result": "send to Outside recipients", "occurred_at": t(118), "attributed": "yes"}]))
    view = case(q, case_id)
    denied = only(view["attempts_denied"])
    assert denied["what"] == "send to Outside recipients" and denied["evidence"]
    assert view["successful_actions"] == [] and view["assurance"] == "verified_in_scope" and view["generation"] == 1
    assert any("trigger is still firing" in line for line in view["investigate"])


def test_dg04_q07_an_attributed_success_after_containment_contradicts_it_and_opens_a_linked_generation(q):
    case_id = verified(q)
    record = only(case(q, case_id)["records"])
    assert (record["kind"], record["validity"]) == ("quarantine_verification", "current")
    at(q, 150)
    view = case(q, case_id)
    grant_check = check(view, "access:mail-out")
    ok(readings(q, case_id, [{"control": grant_check["ref"], "source": grant_check["authority"], "kind": "succeeded",
                              "result": "send to Outside recipients", "occurred_at": t(140), "attributed": "yes"}]))
    view = case(q, case_id)
    assert view["assurance"] == "contradicted" and (view["generation"], view["previous_generations"]) == (2, [1])
    assert "contradicted" in view["headline"].lower() and only(view["successful_actions"])["at"] == t(140)
    # The earlier record is kept and marked, not removed.
    assert [(r["kind"], r["generation"], r["validity"]) for r in view["records"]] == [
        ("quarantine_verification", 1, "contradicted")]
    assert [n for n in view["notices"] if n["kind"] == "alert" and n["to"] == "Ana Ruiz"]
    note = only(n for n in today(q)["quarantines"] if n["id"] == case_id)
    assert note["state"] == "contradicted"

    # Containment is re-established only by readings taken after the contradiction.
    at(q, 180)
    assert contain(q, case_id)["assurance"] == "verified_in_scope"
    assert [(r["generation"], r["validity"]) for r in case(q, case_id)["records"]] == [(1, "contradicted"), (2, "current")]


def test_dg04_q08_a_late_event_that_predates_the_control_is_history_and_reopens_nothing(q):
    case_id = verified(q)
    at(q, 150)
    view = case(q, case_id)
    grant_check = check(view, "access:mail-out")
    ok(readings(q, case_id, [{"control": grant_check["ref"], "source": grant_check["authority"], "kind": "succeeded",
                              "result": "send to Outside recipients", "occurred_at": t(-60), "attributed": "yes"}]))
    view = case(q, case_id)
    assert only(view["historical_activity"])["at"] == t(-60) and view["successful_actions"] == []
    assert view["assurance"] == "verified_in_scope" and view["generation"] == 1


def test_dg04_q09_a_missed_review_date_escalates_and_releases_retires_or_deletes_nothing(q):
    case_id = verified(q)
    before = len(events(q, q.ws))
    at(q, 60 * 24 * 9)                                           # nine days on; the review was due on 4 January
    view = case(q, case_id)
    review = view["clocks"]["business"]
    assert (review["state"], review["escalated_to"]) == ("overdue", "Ana Ruiz")
    assert view["state"] == "open" and view["operating_state"] == "quarantined" and view["release"] is None
    assert view["assurance"] == "stale"                          # old readings are not fresh ones
    assert [r["kind"] for r in view["records"]] == ["quarantine_verification"]
    note = only(n for n in today(q)["quarantines"] if n["id"] == case_id)
    assert note["state"] == "overdue" and "Nothing was released or removed" in note["detail"]
    assert len(events(q, q.ws)) == before                        # reading wrote nothing: no timer acted


def test_dg04_q10_a_duplicate_delivery_or_an_unknown_outcome_is_reconciled_before_anything_is_sent_again(q):
    case_id = opened(q)
    view = case(q, case_id)
    start = check(view, "start")
    task = {"control": start["ref"], "operation_key": "t1"}
    ok(send(q, f"/v1/quarantines/{case_id}/tasks", task))
    view = ok(send(q, f"/v1/quarantines/{case_id}/tasks", task))            # delivered twice
    assert len([h for h in kinds(view, "change_request") if h["control"] == start["ref"]]) == 1
    assert check(view, "start")["task"] == "change_requested"

    ok(send(q, f"/v1/quarantines/{case_id}/tasks", {**task, "state": "no_response"}))
    assert check(case(q, case_id), "start")["task"] == "uncertain"
    again = send(q, f"/v1/quarantines/{case_id}/tasks", {"control": start["ref"], "operation_key": "t2"})
    assert err(again) == (409, "reconcile_first")
    view = case(q, case_id)
    assert len([h for h in kinds(view, "change_request") if h["control"] == start["ref"]]) == 1
    assert [h for h in kinds(view, "evidence_refresh") if h["control"] == start["ref"]]

    # The scheduler's own reading shows the first request had been applied. Nothing goes out again.
    at(q, 10)
    ok(readings(q, case_id, [row(view, "start")]))
    view = ok(send(q, f"/v1/quarantines/{case_id}/tasks", {"control": start["ref"], "operation_key": "t2"}))
    assert len([h for h in kinds(view, "change_request") if h["control"] == start["ref"]]) == 1
    assert check(view, "start")["state"] == "verified"


def test_dg04_q11_release_needs_every_queued_item_decided_and_replays_nothing_by_default(q):
    case_id = verified(q)
    view = case(q, case_id)
    queue = check(view, "queue")
    ok(readings(q, case_id, [{"control": queue["ref"], "source": queue["authority"], "kind": "queued",
                              "item": "INV-2207", "result": "Approved by the assistant; payment outcome unknown",
                              "occurred_at": t(-5)}]))
    assert only(case(q, case_id)["work_in_flight"]) == {
        "id": "INV-2207", "note": "Approved by the assistant; payment outcome unknown", "outcome": None}
    plan_body = {"resolution": "The owner question is settled", "owner_id": q.ana}
    assert err(send(q, f"/v1/quarantines/{case_id}/release-plans", plan_body)) == (409, "queue_undecided")

    assert err(send(q, f"/v1/quarantines/{case_id}/outcomes", {"item": "INV-2207", "outcome": "retried"}))[0] == 400
    ok(send(q, f"/v1/quarantines/{case_id}/outcomes", {"item": "INV-2207", "outcome": "completed_reconciled"}))
    assert err(send(q, f"/v1/quarantines/{case_id}/release-plans", {**plan_body, "replay": ["INV-2207"]})) == (
        409, "duplicate_risk")
    view = ok(send(q, f"/v1/quarantines/{case_id}/release-plans", plan_body))
    assert view["release"]["state"] == "draft" and view["release"]["replay"] == []
    assert view["disposition"] == "release_proposed" and view["operating_state"] == "quarantined"


def test_dg04_q12_a_new_copy_after_confirmation_makes_the_plan_stale_until_it_is_reviewed_again(q):
    case_id = verified(q)
    at(q, 130)
    ok(readings(q, case_id, [{"source": "Device management", "kind": "copy", "item": "device/FIN-14/invoice-runner",
                              "result": "A second runner with the same workload identifier", "occurred_at": t(125),
                              "attributed": "yes"}]))
    view = case(q, case_id)
    assert view["scope"] == {**view["scope"], "revision": 2, "approved_revision": 1, "approval": "stale"}
    copy = only(c for c in view["checks"] if c["key"].startswith("copy:"))
    assert copy["label"] == "Copy found at device/FIN-14/invoice-runner" and copy["state"] == "open"
    assert view["assurance"] != "verified_in_scope" and view["controls"]["required"] == 8
    assert [h for h in kinds(view, "evidence_refresh") if h["control"] == copy["ref"]]

    task = {"control": copy["ref"], "operation_key": "t-copy"}
    assert err(send(q, f"/v1/quarantines/{case_id}/tasks", task)) == (409, "approval_stale")
    assert ok(confirm(q, case_id))["scope"]["approval"] == "current"
    ok(send(q, f"/v1/quarantines/{case_id}/tasks", task))

    # A name alone is a lead. It blocks until a person says whether it is the same workload.
    ok(readings(q, case_id, [{"source": "Device management", "kind": "possible_copy", "item": "invoice-helper.py",
                              "result": "Same name on another laptop", "occurred_at": t(126)}]))
    match = only(case(q, case_id)["uncertain_matches"])
    assert match["name"] == "invoice-helper.py"
    view = ok(send(q, f"/v1/quarantines/{case_id}/matches", {"match_id": match["id"], "decision": "not_related"}))
    assert view["uncertain_matches"] == [] and view["controls"]["required"] == 8


def test_dg04_q13_a_hold_lets_containment_complete_and_keeps_that_item_from_any_later_disposal(q):
    case_id = verified(q)
    ok(readings(q, case_id, [{"source": "Records custodian", "kind": "hold", "item": "Agent memory and transcripts",
                              "result": "Preserve until the review", "occurred_at": t(100), "until": "2027-03-01"}]))
    view = case(q, case_id)
    assert view["assurance"] == "verified_in_scope" and view["disposition"] == "retention_required"
    assert only(view["holds"]) == {"item": "Agent memory and transcripts", "custodian": "Records custodian",
                                   "review_on": "2027-03-01", "note": "Preserve until the review"}
    preview = read(q, f"/v1/quarantines/{case_id}/disposition")
    assert preview["destruction"]["available"] is False
    assert any("Agent memory and transcripts" in reason and "hold" in reason.lower()
               for reason in preview["destruction"]["reasons"])


def test_dg04_q14_a_recoverable_backup_sits_beside_verified_quarantine_and_no_certificate_exists(q):
    case_id = verified(q)
    ok(readings(q, case_id, [{"source": "Backup administrator", "kind": "residual", "item": "Backup copy",
                              "result": "Isolated; recoverable", "occurred_at": t(100), "until": "2027-01-16"}]))
    view = case(q, case_id)
    assert view["assurance"] == "verified_in_scope" and view["certificate_issued"] is False
    assert only(view["residuals"]) == {"item": "Backup copy", "custodian": "Backup administrator", "recoverable": True,
                                       "state": "Isolated; recoverable", "next_recheck": "2027-01-16"}
    preview = read(q, f"/v1/quarantines/{case_id}/disposition")
    assert preview["residuals"] == view["residuals"] and preview["destruction"]["available"] is False
    assert any("Backup copy" in reason for reason in preview["destruction"]["reasons"])


def test_dg04_q15_on_premium_with_every_check_green_nothing_irreversible_can_be_started(w):  # noqa: F811
    q = build(w, "Premium")
    case_id = verified(q)
    preview = read(q, f"/v1/quarantines/{case_id}/disposition")
    assert preview["destruction"] == {**preview["destruction"], "available": False, "in_plan": True}
    assert any("independent" in reason.lower() for reason in preview["destruction"]["reasons"])
    assert "request_destruction" not in case(q, case_id)["next_actions"]
    for path in ("destruction", "disposal", "certificate"):
        assert send(q, f"/v1/quarantines/{case_id}/{path}", {}).status_code in (404, 405)


def test_dg04_q16_professional_cannot_start_destruction_over_rest_or_mcp_and_keeps_everything_it_had(q):
    case_id = verified(q)
    ok(readings(q, case_id, [{"source": "Backup administrator", "kind": "residual", "item": "Backup copy",
                              "result": "Isolated; recoverable", "occurred_at": t(100), "until": "2027-01-16"}]))
    listed, (result,) = mcp(q, OP, [("quarantine_disposition_preview", {"case_id": case_id})])
    assert not [name for name in listed if re.search(r"destroy|destruction_request|dispose|certificate", name)]
    over_mcp = result.structuredContent
    over_rest = read(q, f"/v1/quarantines/{case_id}/disposition")
    assert over_mcp["destruction"] == over_rest["destruction"] and over_rest["route"] == "premium_required"
    assert over_rest["destruction"]["in_plan"] is False and over_rest["residuals"]      # known residuals stay visible
    assert send(q, f"/v1/quarantines/{case_id}/destruction", {}).status_code in (404, 405)
    view = case(q, case_id)
    assert view["assurance"] == "verified_in_scope" and only(view["records"])["validity"] == "current"


def test_dg04_q17_a_plan_change_keeps_every_protection_and_says_that_monitoring_stopped(q):
    case_id = verified(q)
    handed = len(case(q, case_id)["handoffs"])
    at(q, 125)
    plan(q, q.ws, "Essentials")
    view = case(q, case_id)
    assert view["operating_state"] == "quarantined" and view["assurance"] == "stale"
    assert view["monitoring"]["active"] is False and view["monitoring"]["last_observation_at"] == t(120)
    assert "Continuing assurance is unverified" in view["monitoring"]["note"]
    assert [n for n in view["notices"] if n["kind"] == "follow_up" and n["to"] == "Ana Ruiz"]
    assert len(view["handoffs"]) == handed and not kinds(view, "release_step")       # nothing was lifted
    assert only(view["records"])["kind"] == "quarantine_verification"                # the earlier record is kept
    assert view["verification"]["in_plan"] is False and "Professional" in view["verification"]["note"]


def test_dg04_q18_an_asset_already_retired_is_checked_from_current_evidence_without_being_restarted(q):
    retired = [{**SYSTEMS[0], "status": "retired"}, SYSTEMS[1]]
    assert register(q, retired, "2026-12-27T08:00:00Z").status_code == 200
    case_id = opened(q, reason="Retired in November; confirming it is contained before anything else")
    view = case(q, case_id)
    month_ago = "2026-11-28T09:00:00Z"
    rows = []
    for c in view["checks"]:
        if c["residual_minutes"]:
            rows.append({"control": c["ref"], "source": c["change_source"], "kind": "change",
                         "result": "issuance stopped", "occurred_at": month_ago})
        rows.append({"control": c["ref"], "source": c["authority"], "result": c["desired"], "occurred_at": month_ago,
                     "covers_through": view["as_of"]})
    ok(readings(q, case_id, rows))
    view = case(q, case_id)
    assert view["assurance"] == "verified_in_scope"
    assert view["handoffs"] == []                                 # no change was asked for, and nothing was started
    assert "release" not in " ".join(view["next_actions"]) or view["release"] is None


def test_dg04_q19_a_failed_survivor_is_collateral_impact_and_blocks_a_clean_result(q):
    case_id = opened(q)
    at(q, 120)
    view = contain(q, case_id, skip=("survivor",))
    ok(readings(q, case_id, [row(view, "survivor", "failed")]))
    view = case(q, case_id)
    assert view["headline"] == "Contained with collateral impact · Payroll runner check failed"
    assert only(view["collateral_impact"])["name"] == "Payroll runner" and view["assurance"] != "verified_in_scope"
    assert view["records"] == []
    assert [n for n in view["notices"] if n["kind"] == "escalation" and n["to"] == "Cy Okoro"]
    preview = read(q, f"/v1/quarantines/{case_id}/disposition")
    assert preview["destruction"]["available"] is False
    assert any("Payroll runner" in reason for reason in preview["destruction"]["reasons"])


def test_dg04_q20_nothing_irreversible_can_start_here_so_no_partial_disposal_can_be_left_behind(q):
    case_id = verified(q)
    view = case(q, case_id)
    assert view["disposition"] in ("undecided", "release_proposed", "retention_required")
    assert all(c["reversible"] for c in view["checks"])
    case_routes = [op for op in OPERATIONS if op.path.startswith("/v1/quarantines")]
    assert case_routes and not [op.name for op in case_routes
                                if re.search(r"dispos(e|al)|destroy|purge|delete|restore|certif", op.name)
                                and op.name != "quarantine_disposition_preview"]
    assert "restore_agent" not in view["next_actions"] and "draft_release" in view["next_actions"]


# --- the two clocks -------------------------------------------------------------------------------------

def test_dg04_the_technical_clock_and_the_business_clock_are_separate(q):
    """The specification's example, five hours later in the day: paused at 14:00, issuance stopped at 14:15,
    old access good until 15:15, and the resource's report reaching 15:15 only at 15:35."""
    case_id = opened(q)
    at(q, 20)
    view = case(q, case_id)
    identity = check(view, "identity")
    rows = [row(view, c["key"], occurred=t(0)) for c in view["checks"] if not c["residual_minutes"]]
    rows.append({"control": identity["ref"], "source": identity["change_source"], "kind": "change",
                 "result": "issuance stopped", "occurred_at": t(15)})
    ok(readings(q, case_id, rows))
    view = case(q, case_id)
    technical = view["clocks"]["technical"]
    assert (technical["state"], technical["waiting_until"]) == ("waiting", t(75))
    assert view["assurance"] == "partial"

    # Nothing can be claimed for a time the server has not reached, whatever a file says.
    early = readings(q, case_id, [row(view, "identity", occurred=t(75), covers_through=t(75))], collected=t(95))
    assert err(early) == (400, "invalid_request")
    at(q, 95)
    view = contain(q, case_id, skip=("identity",))
    ok(readings(q, case_id, [row(view, "identity", occurred=t(75), covers_through=t(75))]))
    view = case(q, case_id)
    assert view["assurance"] == "verified_in_scope" and view["verified_as_of"] == t(95)
    assert view["clocks"]["technical"]["state"] == "verified"
    # The business review is still ahead, and one clock never stands in for the other.
    business = view["clocks"]["business"]
    assert (business["state"], business["review_due"][:10]) == ("pending", "2027-01-05")
    assert view["business_review"] == "pending" and "draft_release" in view["next_actions"]


# --- guided release -------------------------------------------------------------------------------------

def test_dg04_release_is_a_reviewed_change_that_restores_schedules_last_and_fails_back_to_review(q):
    case_id = verified(q)
    body = {"resolution": "A new owner accepted it and the send path was explained", "owner_id": q.ana}
    assert err(send(q, f"/v1/quarantines/{case_id}/release-plans", {**body, "owner_id": None}))[0] == 400
    view = ok(send(q, f"/v1/quarantines/{case_id}/release-plans", body))
    release = view["release"]
    assert release["state"] == "draft" and release["replay"] == [] and "do not restore old credential" in release["access"]
    assert release["steps"][-1]["control"] == check(view, "start")["ref"]                 # the schedule comes back last
    assert release["steps"][0]["control"] == check(view, "identity")["ref"]
    assert view["operating_state"] == "quarantined" and not kinds(view, "release_step")   # a draft lifts nothing

    # Whoever drafted it cannot approve it, whatever role they hold; a reviewer who did not draft it can.
    decide = {"expected_revision": view["revision"], "decision": "approve"}
    assert err(send(q, f"/v1/quarantines/{case_id}/release-plans/decision", decide)) == (403, "forbidden")
    accounts.revoke(q.store, q.ws, OP, actor="fixture", now=q.clock())
    accounts.grant(q.store, q.ws, OP, "reviewer", actor="fixture", now=q.clock())
    assert err(send(q, f"/v1/quarantines/{case_id}/release-plans/decision", decide)) == (403, "self_approval")
    view = ok(send(q, f"/v1/quarantines/{case_id}/release-plans/decision", decide, REV))
    assert view["release"]["state"] == "approved" and view["release"]["approver"] == REV
    assert [h["control"] for h in kinds(view, "release_step")] == [s["control"] for s in release["steps"]]
    assert view["state"] == "open"                               # approved is not released

    # A failed check after the change returns the case to containment review. Nothing is reported as released.
    accounts.revoke(q.store, q.ws, OP, actor="fixture", now=q.clock())
    accounts.grant(q.store, q.ws, OP, "technician", actor="fixture", now=q.clock())
    at(q, 200)
    ok(readings(q, case_id, [{"source": "Business owner", "kind": "release_check", "item": "first_cycle",
                              "result": "failed", "occurred_at": t(195)}]))
    view = case(q, case_id)
    assert view["release"]["state"] == "failed" and view["state"] == "open"
    assert not [r for r in view["records"] if r["kind"] == "release"]


def test_dg04_a_release_is_recorded_only_when_every_check_after_the_change_has_passed(q):
    case_id = verified(q)
    view = ok(send(q, f"/v1/quarantines/{case_id}/release-plans",
                   {"resolution": "Settled with the owner", "owner_id": q.ana}))
    ok(send(q, f"/v1/quarantines/{case_id}/release-plans/decision",
            {"expected_revision": view["revision"], "decision": "approve"}, REV))
    at(q, 200)
    survivor = check(view, "survivor")
    ok(readings(q, case_id, [
        {"source": "Business owner", "kind": "release_check", "item": "downstream", "result": "passed", "occurred_at": t(190)},
        {"source": "Business owner", "kind": "release_check", "item": "first_cycle", "result": "passed", "occurred_at": t(195)}]))
    assert case(q, case_id)["state"] == "open"                   # payroll has not been checked since the change
    ok(readings(q, case_id, [{"control": survivor["ref"], "source": survivor["authority"], "result": "healthy",
                              "occurred_at": t(198)}]))
    view = case(q, case_id)
    assert (view["state"], view["operating_state"]) == ("released", "active")
    assert view["headline"] == "Released · reinstated after checks"
    release = only(r for r in view["records"] if r["kind"] == "release")
    assert release["approved_by"] == REV and release["replayed"] == [] and release["validity"] == "current"
    # Accepting ownership and releasing are different things: nothing else was granted by either.
    assert not [e for e in events(q, q.ws) if e.kind.startswith("request_")]


def test_dg04_extending_or_closing_a_case_is_a_recorded_decision_that_lifts_nothing(q):
    case_id = verified(q)
    view = case(q, case_id)
    extend = {"expected_revision": view["revision"], "reason": "Month-end has not run yet",
              "review_on": "2027-02-05", "accountable_id": q.cy}
    assert err(send(q, f"/v1/quarantines/{case_id}/extension", {**extend, "review_on": "2026-12-20"}))[0] == 400
    view = ok(send(q, f"/v1/quarantines/{case_id}/extension", extend))
    assert view["clocks"]["business"]["review_due"][:10] == "2027-02-06" and view["decision_owner"]["name"] == "Cy Okoro"
    assert kinds(view, "evidence_refresh") and view["operating_state"] == "quarantined"

    close = {"expected_revision": view["revision"], "note": "Handing the remaining controls to finance IT",
             "handover_id": q.cy}
    assert err(send(q, f"/v1/quarantines/{case_id}/closure", {**close, "handover_id": None}))[0] == 400
    view = ok(send(q, f"/v1/quarantines/{case_id}/closure", close))
    assert view["state"] == "closed" and "closed" in view["headline"].lower()
    assert "Nothing was released" in view["closure"]["statement"] and view["closure"]["handover"]["name"] == "Cy Okoro"
    assert not kinds(view, "release_step")
    assert err(send(q, f"/v1/quarantines/{case_id}/tasks",
                    {"control": view["checks"][0]["ref"], "operation_key": "late"})) == (409, "not_pending")


# --- plans ----------------------------------------------------------------------------------------------

def test_dg04_manual_evidence_below_professional_is_never_called_verified(w):  # noqa: F811
    q = build(w, "Essentials")
    case_id = opened(q)
    at(q, 120)
    view = contain(q, case_id)
    assert view["assurance"] == "not_verified" and view["verified_as_of"] is None and view["records"] == []
    assert view["headline"] == "Out-of-service checklist · 7 of 7 reported · not independently verified"
    assert {c["state"] for c in view["checks"]} == {"reported"}
    assert view["verification"]["in_plan"] is False and "Professional" in view["verification"]["note"]
    # Known problems are never held back by a plan.
    ok(readings(q, case_id, [row(view, "survivor", "failed")]))
    assert only(case(q, case_id)["collateral_impact"])["name"] == "Payroll runner"

    plan(q, q.ws, "Professional")                               # the same evidence, and now it is weighed
    at(q, 125)
    view = contain(q, case_id)
    assert view["assurance"] == "verified_in_scope" and only(view["records"])["kind"] == "quarantine_verification"


def test_dg04_free_keeps_one_case_at_a_time_and_every_plan_sees_the_preview_and_what_is_known(w):  # noqa: F811
    q = build(w, "Free")
    first = opened(q)
    second = draft(q, "q2", asset_id=q.a2, decision_owner_id=q.cy)
    assert err(second) == (409, "limit_exceeded") and second.json()["limit"]["name"] == "open_cases"
    assert read(q, f"/v1/assets/{q.a2}/quarantine-preview")["required_checks"]
    view = case(q, first)
    close = {"expected_revision": view["revision"], "note": "Done by hand", "handover_id": q.ana}
    ok(send(q, f"/v1/quarantines/{first}/closure", close))
    assert ok(draft(q, "q2", asset_id=q.a2, decision_owner_id=q.cy))["number"] == "DG-1043"
    # A downgrade freezes nothing that is already open.
    plan(q, q.ws, "Essentials")
    third = opened(q, "q3")
    plan(q, q.ws, "Free")
    assert case(q, third)["state"] == "open" and len(read(q, "/v1/quarantines")["cases"]) == 3


def test_dg04_case_tools_over_mcp_need_professional_and_only_ever_draft_or_ask_for_readings(q):
    # DG-05 adds two retirement reads to the same plan gate; the quarantine tools are these six, as before.
    assert set(CASE_TOOLS) - {"retirement_preview", "case_status"} == {
        "quarantine_preview", "quarantine_request", "quarantine_status", "quarantine_recheck",
        "quarantine_release_draft", "quarantine_disposition_preview"}
    assert set(CASE_TOOLS) <= set(MCP_TOOLS)
    listed, results = mcp(q, OP, [
        ("quarantine_preview", {"asset_id": q.a1}),
        ("quarantine_request", {"operation_key": "m1", "asset_id": q.a1, "mode": "planned", "reason": "Owner leaving",
                                "decision_owner_id": q.ana, "review_on": "2027-01-04"})])
    assert set(CASE_TOOLS) <= set(listed)
    made = results[1].structuredContent
    assert made["state"] == "draft" and made["requested_through"] == "mcp"
    # No tool confirms a plan, records a reading, decides a release or closes a case.
    writes = {op.name for op in OPERATIONS if op.method == "POST" and op.path.startswith("/v1/quarantines")}
    assert writes & set(MCP_TOOLS) == {"quarantine_request", "quarantine_recheck", "quarantine_release_draft"}
    assert not [n for n in MCP_TOOLS if re.search(r"confirm|decide|approve|close|readings|outcome|task|match|extend", n)]
    _, (refused,) = mcp(q, OP, [("quarantine_confirm", {"case_id": made["id"], "expected_scope_revision": 1})])
    assert refused.isError and case(q, made["id"])["state"] == "draft"

    plan(q, q.ws, "Essentials")
    listed, (refused,) = mcp(q, OP, [("quarantine_status", {"case_id": made["id"]})])
    assert not set(CASE_TOOLS) & set(listed)
    assert refused.isError and refused.structuredContent["error"]["code"] == "plan_required"
    assert case(q, made["id"])["id"] == made["id"]               # still readable in the console and over REST


# --- one answer everywhere, kept, and nobody else's ------------------------------------------------------

def test_dg04_partial_containment_reads_the_same_over_rest_and_mcp_with_the_same_evidence(q):
    case_id = opened(q)
    at(q, 30)
    view = contain(q, case_id, skip=("identity", "survivor"))
    _, (result,) = mcp(q, OP, [("quarantine_status", {"case_id": case_id})])
    over_mcp = result.structuredContent
    for key in ("operating_state", "assurance", "disposition", "headline", "controls", "blockers", "checks",
                "survivors", "clocks", "scope", "residuals", "next_actions", "as_of"):
        assert over_mcp[key] == view[key], key
    assert view["headline"] == "Partly out of service · 5 of 7 confirmed"
    assert over_mcp["context"]["console"] == f"/#/quarantine/{case_id}"
    # A reader with no part in the case sees the same state and is offered nothing to do.
    as_reviewer = case(q, case_id, REV)
    assert as_reviewer["headline"] == view["headline"] and as_reviewer["can"] == {"manage": False, "review": True}
    assert "5 of 7 confirmed" in view["status_report"] and "Simulation" in view["status_report"]
    # The approved form of the sentence, and a status export laid out like the specification's example.
    assert view["summary"] == over_mcp["summary"] == (
        "5 of 7 checks confirmed. Existing access through Finance Automation and Payroll runner still working "
        "still need a current report.")
    for part in ("CONFIRMED", "STILL OPEN", "NEXT: ", "Disposal unavailable: 2 required checks remain unresolved."):
        assert part in view["status_report"], part
    # Every reading can be reviewed, with whether it counted and why not.
    wrong = ok(readings(q, case_id, [row(view, "identity", source="Somebody's spreadsheet", covers_through=t(30)),
                                     {"control": "C99", "source": "Scheduler", "result": "paused", "occurred_at": t(1)}]))
    assert wrong["accepted"] == 1 and only(wrong["rejected"])["reason"] == "unknown_control"
    listed = only(r for r in case(q, case_id)["readings"] if r["source"] == "Somebody's spreadsheet")
    assert listed["counted"] is False and "does not govern" in listed["why"]


def test_dg04_a_case_and_its_history_survive_a_restart(tmp_path, monkeypatch):
    def start(clock=None):
        world = _demo(tmp_path, monkeypatch)
        world.clock = world.service.clock = clock or FixedClock(NOW)
        return world

    first = build(start())
    case_id = verified(first)
    before = case(first, case_id)
    second = start(first.clock)
    after = case(second, case_id)
    for key in ("number", "state", "headline", "assurance", "checks", "records", "handoffs", "readings", "history"):
        assert after[key] == before[key], key
    assert [h["type"] for h in after["history"]][:2] == ["quarantine_requested", "quarantine_confirmed"]
    with pytest.raises(Exception):
        with second.store.workspaces.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE workspace_events SET kind = 'x'")


def test_dg04_another_workspace_and_another_role_reach_none_of_it(q):
    case_id = opened(q)
    other = create(q, OP2, "Other & Co")
    assert read(q, "/v1/quarantines", OP2)["cases"] == []
    assert q.client.get(f"/v1/quarantines/{case_id}", headers=auth(OP2)).status_code == 404
    assert err(send(q, f"/v1/quarantines/{case_id}/readings", {"collected_at": t(0), "rows": []}, OP2))[0] == 404
    assert q.client.get(f"/v1/assets/{q.a1}/quarantine-preview", headers=auth(OP2)).status_code == 404
    # A reviewer reads and reviews; only a technician opens, hands off or records.
    assert err(send(q, f"/v1/quarantines/{case_id}/readings", {"collected_at": t(0), "rows": []}, REV)) == (403, "forbidden")
    assert err(draft(q, "r1", REV)) == (403, "forbidden")
    for sample in ("acct-tech", "north-tech"):
        assert err(draft(q, "s1", sample))[0] == 403
    assert not events(q, other, "quarantine_requested")


def test_dg04_reads_write_nothing_and_no_reading_is_taken_on_a_callers_word(q):
    case_id = verified(q)
    before = len(events(q, q.ws))
    for path in ("/v1/quarantines", f"/v1/quarantines/{case_id}", f"/v1/quarantines/{case_id}/disposition",
                 f"/v1/assets/{q.a1}/quarantine-preview", "/v1/findings", f"/v1/assets/{q.a1}"):
        read(q, path)
    assert len(events(q, q.ws)) == before
    view = case(q, case_id)
    start = check(view, "start")
    # A flag in the request is not a reading, a reading needs its source, and an acknowledgment proves nothing.
    assert err(readings(q, case_id, [{**row(view, "start"), "verified": True}])) == (400, "invalid_request")
    assert err(send(q, f"/v1/quarantines/{case_id}/tasks",
                    {"control": start["ref"], "operation_key": "t9", "state": "verified"}))[0] == 400
    at(q, 60 * 30)                                               # the next day: yesterday's readings have aged out
    assert check(case(q, case_id), "start")["state"] == "stale"
    ok(readings(q, case_id, [row(view, "start", kind="acknowledgment")]))
    assert check(case(q, case_id), "start")["state"] == "stale"
    # The asset card and Today point at the case; neither offers Destroy on this plan.
    card = read(q, f"/v1/assets/{q.a1}")
    assert card["quarantine"]["id"] == case_id and card["quarantine"]["console"] == f"/#/quarantine/{case_id}"
    by_action = {a["action"]: a for a in card["actions"]}
    assert by_action["quarantine"]["status"] == "available" and by_action["destroy"]["status"] == "plan_required"
    assert [n["id"] for n in today(q)["quarantines"]] == [case_id]


# --- the console ----------------------------------------------------------------------------------------

def test_dg04_console_a_case_is_previewed_confirmed_and_read_from_imported_readings(browser):
    seen = browser["dg04"]
    assert seen["console_errors"] == [] and seen["dead_controls"] == []
    assert set(seen["preview"]["panels"]) == {"Stop now", "Preserve", "Other services affected", "Cannot verify yet"}
    assert "Payroll runner" in seen["preview"]["affected"]
    assert seen["draft"]["state"] == "Draft" and seen["draft"]["task_controls"] == 0
    assert seen["open"]["state"] == "Open" and seen["open"]["task_controls"] == 7
    assert seen["partial"]["headline"] == "Partly out of service · 5 of 7 confirmed"
    assert seen["partial"]["still_open"] == ["Existing access through Finance Automation", "Payroll runner still working"]
    assert "Verified" not in seen["partial"]["badges"]
    assert seen["today"]["listed"] is True and seen["passport"]["case_link"] is True
    assert seen["primary_actions"] and "Dispose of" not in " ".join(seen["primary_actions"])
    assert seen["reviewer"]["controls"] == [] or set(seen["reviewer"]["controls"]) <= {"Download status (text)"}
    assert seen["reviewer"]["headline"] == seen["partial"]["headline"]
    assert set(seen["writes"]) <= set(seen["allowed_writes"]) and seen["requests_elsewhere"] == []
    # A hand-off confirmed nothing, and a reading from a source that governs nothing counted for nothing and
    # stayed text.
    assert seen["handoff"]["headline"] == "Out of service asked for · 0 of 7 confirmed"
    assert seen["partial"]["not_counted"] == 1 and seen["partial"]["note"] == "6 reports imported."
    assert seen["hostile"] == {"injected_elements": 0, "script_ran": False}
    assert seen["requests"]["listed"] is True


def test_dg04_console_a_sample_sign_in_reads_the_preview_and_is_offered_no_control(browser):
    seen = browser["dg04"]["sample"]
    assert seen["panels"] == ["Stop now", "Preserve", "Other services affected", "Cannot verify yet"]
    assert seen["buttons"] == [] and seen["posts"] == 0
