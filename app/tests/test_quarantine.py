"""Quarantine before destruction: the simulation slice.

One test for each of Q01 to Q20 in the quarantine design, then the demonstrations it asks for
(partial containment, verified quarantine, controlled release, retention, destruction handoff,
recurrence). Everything runs on a fixture store with an injected clock. Nothing is called,
collected, contained or deleted.
"""
from __future__ import annotations

import dataclasses
import importlib.util
import inspect
import sys
from datetime import timedelta
from pathlib import Path

import pytest

from deputyguard import quarantine as q

T = q.T0                                    # Monday 28 December 2026, 09:00 UTC
MIN, HOUR, DAY = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)
D = q.DEPLOYMENT
LAB = Path(__file__).resolve().parents[2] / "lab"


def world(edition: str = "Professional", estate: q.Estate | None = None):
    clock = q.Clock(T)
    return q.Simulation(estate or q.invoice_assistant(), clock, edition=edition), clock


def open_case(sim, **kw):
    kw.setdefault("reason", "Owner left; a replacement is in service")
    kw.setdefault("actor", "it-lead")
    kw.setdefault("decision_owner", "it-lead")
    kw.setdefault("review_at", T + 7 * DAY)
    return sim.request(**kw)


def contained(edition: str = "Professional", **kw):
    sim, clock = world(edition)
    case = open_case(sim, **kw)
    q.contain(sim, case)
    return sim, clock, case


def retired(edition: str = "Premium"):
    sim, clock, case = contained(edition)
    sim.set_outcome(case, "INV-2207", "completed_reconciled", by="finance-reviewer")
    sim.retire(case, by="it-lead", continuity="replacement_confirmed")
    return sim, clock, case


def open_control(status, key):
    return next(c for c in status["still_open"] if c["key"] == key)


def kinds(sim, *wanted):
    return [h for h in sim.handoffs if h["kind"] in wanted]


def all_disposed(sim, case, skip=()):
    for artifact in q.invoice_assistant().artifacts:
        if artifact.key not in skip:
            sim.receipt(case, artifact.key, authority=artifact.authority, result="disposed", ref=f"demo/{artifact.authority}/007")


# --- Q01 to Q20 --------------------------------------------------------------------------


def test_q01_front_end_blocked_but_scheduler_enabled_is_partial_with_no_verified_badge():
    sim, clock = world()
    case = open_case(sim)
    clock.set(T + 30 * MIN)
    sim.ingest(case, q.obs("platform", "launch", "blocked", T + 5 * MIN), q.obs("scheduler", "schedule", "enabled", T + 10 * MIN))

    s = sim.status(case)

    assert (s["operating_state"], s["assurance"]) == ("restricted", "partial")
    assert s["controls"] == {"required": 7, "verified": 1}
    assert s["headline"] == "Partly out of service · 1 of 7 confirmed"
    assert "scheduler reports enabled" in open_control(s, "schedule")["reason"]
    assert sim.issue_verification_record(case) is None


def test_q02_stopping_new_issuance_leaves_the_access_path_open_until_the_resource_confirms():
    sim, clock = world()
    case = open_case(sim)
    clock.set(T + 20 * MIN)
    sim.ingest(case, q.obs("issuer", "access", "issuance_stopped", T + 15 * MIN))

    access = open_control(sim.status(case), "access")
    assert access["state"] == "open"
    assert "10:15" in access["reason"] and "resource" in access["reason"]

    # A resource reading that does not reach the end of the old authorization's life changes nothing.
    clock.set(T + 40 * MIN)
    sim.ingest(case, q.obs("resource", "access", "contained", T + 30 * MIN, through=T + 30 * MIN))
    assert open_control(sim.status(case), "access")["state"] == "open"

    clock.set(T + 95 * MIN)
    sim.ingest(case, q.obs("resource", "access", "contained", T + 75 * MIN, ingested=T + 95 * MIN, through=T + 75 * MIN))
    confirmed = {c["key"]: c for c in sim.status(case)["confirmed"]}
    assert confirmed["access"]["verified_at"] == q.stamp(T + 95 * MIN)


def test_q03_a_shared_identity_is_never_disabled_and_payroll_needs_its_own_check():
    sim, clock = world()
    preview = sim.preview()

    affected = preview["other_services_affected"]
    assert [a["name"] for a in affected] == ["Payroll"]
    assert "Finance Automation" in affected[0]["because"] and "would stop both" in affected[0]["because"]
    assert all(step["effect"] != "disable" for step in preview["stop_now"])
    assert all(step["target"] != "identity/finance-automation" for step in preview["stop_now"])
    assert "survivor:payroll" in [c["key"] for c in preview["required_checks"]]

    case = open_case(sim)
    verdict = sim.permitted(case, "it-lead", "disable", target="identity/finance-automation")
    assert verdict["allowed"] is False and "Payroll" in verdict["reason"]

    q.contain(sim, case, skip=("survivor:payroll",))
    s = sim.status(case)
    assert s["assurance"] == "partial"
    assert s["survivors"] == [{"name": "Payroll", "status": "unverified"}]


def test_q04_offline_endpoint_is_unknown_and_lost_permission_is_stale_with_exposure_still_shown():
    sim, clock = world()
    case = open_case(sim)
    q.contain(sim, case, skip=("local_runner",))
    sim.ingest(case, q.obs("device-mgmt", "local_runner", "Device offline; last seen Tuesday", clock.now(), kind="unobservable"))

    s = sim.status(case)
    runner = open_control(s, "local_runner")
    assert runner["state"] == "unknown" and runner["reason"] == "Device offline; last seen Tuesday"
    assert (s["operating_state"], s["assurance"]) == ("restricted", "partial")
    assert s["headline"] == "Partly out of service · 6 of 7 confirmed"
    assert s["destruction"] == {"available": False, "reason": "1 required check remains unresolved."}

    sim, clock, case = contained()
    assert sim.status(case)["assurance"] == "verified_in_scope"
    clock.advance(hours=2)
    sim.ingest(case, q.obs("resource", "access", "Connector permission revoked", clock.now(), kind="unobservable"))

    s = sim.status(case)
    access = open_control(s, "access")
    assert (s["operating_state"], s["assurance"]) == ("quarantined", "stale")     # stale is not "back in service"
    assert s["controls"] == {"required": 7, "verified": 6}                        # the scope did not shrink
    assert access["state"] == "stale" and access["last_confirmed_at"] == q.stamp(T + 95 * MIN)
    assert access["evidence"], "the last good evidence stays on the record"
    assert not kinds(sim, "release_step")


def test_q05_emergency_responder_gets_protective_actions_only():
    sim, clock = world()
    case = sim.request(reason="Unexpected external payment instruction", actor="it-lead", mode="emergency",
                       retrospective_reviewer="ops-manager")

    assert sim.permitted(case, "it-lead", "pause", target="schedule")["allowed"] is True
    sim.dispatch(case, "schedule", key="e-1")                                     # no change meeting first
    assert len(kinds(sim, "change_request")) == 1
    for effect in ("dispose", "release", "lift_hold", "expose_content"):
        assert sim.permitted(case, "it-lead", effect)["allowed"] is False, effect
    assert sim.permitted(case, "it-lead", "disable", target="identity/finance-automation")["allowed"] is False
    assert sim.status(case)["review"]["due"] == q.stamp(T + HOUR)                 # first human review within the hour
    assert sim.status(case)["review"]["retrospective_reviewer"] == "ops-manager"

    with pytest.raises(q.Refused) as not_a_responder:
        sim.request(reason="x", actor="intern", mode="emergency", retrospective_reviewer="ops-manager")
    with pytest.raises(q.Refused) as no_reviewer:
        sim.request(reason="x", actor="it-lead", mode="emergency")
    assert (not_a_responder.value.code, no_reviewer.value.code) == ("not_authorized", "incomplete_request")
    assert [d["code"] for d in sim.denied] == ["not_authorized", "incomplete_request"]


def test_q06_a_denied_attempt_is_kept_and_investigated_but_is_not_a_successful_action():
    sim, clock, case = contained()
    clock.advance(hours=3)
    sim.ingest(case, q.obs("gateway", D, "tool call denied", clock.now(), kind="attempt_denied", attributed=D))

    s = sim.status(case)

    assert (s["assurance"], s["generation"]) == ("verified_in_scope", 1)
    assert len(s["attempts_denied"]) == 1 and s["attempts_denied"][0]["evidence"]
    assert s["successful_actions"] == []
    assert any("trigger" in item for item in s["investigate"])


def test_q07_attributed_success_after_containment_contradicts_and_reopens_a_linked_generation():
    sim, clock, case = contained()
    record = sim.issue_verification_record(case)
    clock.advance(hours=3)
    sim.ingest(case, q.obs("finance", D, "payment instruction accepted", clock.now(), kind="action_succeeded", attributed=D))

    s = sim.status(case)

    assert (s["assurance"], s["generation"], s["previous_generations"]) == ("contradicted", 2, [1])
    assert s["headline"].startswith("Out of service, contradicted")
    assert [n["kind"] for n in sim.notices if n["to"] == "it-lead"] == ["alert"]
    kept = sim.records(case)[0]
    assert (kept["generation"], kept["as_of"], kept["evidence"]) == (1, record["as_of"], record["evidence"])
    assert kept["validity"] == "contradicted"

    # Reassessing containment means new evidence, not the old evidence read again.
    clock.advance(hours=2)
    q.reconfirm(sim, case)
    s = sim.status(case)
    assert (s["assurance"], s["generation"]) == ("verified_in_scope", 2)
    assert s["historical_activity"], "the contradicting event stays in the history"


def test_q08_a_late_event_from_before_the_control_is_history_not_a_reopen():
    sim, clock, case = contained()
    clock.advance(hours=4)
    before_any_control = q.obs("finance", D, "invoice approved", T - HOUR, ingested=clock.now(), kind="action_succeeded", attributed=D)
    inside_the_old_window = q.obs("finance", D, "invoice read", T + 50 * MIN, ingested=clock.now(), kind="action_succeeded", attributed=D)
    sim.ingest(case, before_any_control, inside_the_old_window)

    s = sim.status(case)

    assert (s["assurance"], s["generation"]) == ("verified_in_scope", 1)
    assert len(s["historical_activity"]) == 2 and s["successful_actions"] == []
    assert not sim.notices


def test_q09_an_overdue_review_escalates_and_changes_nothing_else():
    sim, clock, case = contained()
    handoffs_before = list(sim.handoffs)
    clock.set(T + 7 * DAY + HOUR)

    sim.run_due(case)
    sim.run_due(case)                                                             # a second tick does not escalate twice

    s = sim.status(case)
    assert (s["review"]["state"], s["review"]["escalated_to"]) == ("overdue", "ops-manager")
    assert [n["kind"] for n in sim.notices] == ["escalation"]
    assert (s["operating_state"], s["disposition"], s["retirement"]) == ("quarantined", "undecided", "not_approved")
    assert s["assurance"] == "stale"                                              # week-old evidence, still contained
    added = sim.handoffs[len(handoffs_before):]
    assert all(h["kind"] == "evidence_refresh" for h in added)                    # reads only; nothing lifted or removed


def test_q10_duplicate_delivery_and_uncertain_responses_cause_no_second_side_effect():
    sim, clock = world()
    case = open_case(sim)

    first = sim.dispatch(case, "schedule", key="k-1")
    again = sim.dispatch(case, "schedule", key="k-1")
    assert first == again and len(kinds(sim, "change_request")) == 1

    sim.provider_response(case, "schedule", "timeout")
    assert open_control(sim.status(case), "schedule")["task"] == "uncertain"
    with pytest.raises(q.Refused) as blind_retry:
        sim.dispatch(case, "schedule", key="k-2")
    assert blind_retry.value.code == "reconcile_first"

    assert sim.retry(case, "schedule", key="k-2")["action"] == "reconcile"        # read the state before acting
    assert len(kinds(sim, "change_request")) == 1 and len(kinds(sim, "evidence_refresh")) == 1

    clock.advance(minutes=10)
    sim.ingest(case, q.obs("scheduler", "schedule", "paused", T + 2 * MIN, ingested=clock.now()))
    assert sim.retry(case, "schedule", key="k-2")["action"] == "none"             # it had been applied
    assert len(kinds(sim, "change_request")) == 1


def test_q11_release_needs_every_queued_invoice_decided_and_replays_nothing_by_default():
    sim, clock, case = contained()

    with pytest.raises(q.Refused) as undecided:
        sim.draft_release(case, by="it-lead", issue_resolved=True, owner="finance-lead")
    assert undecided.value.code == "queue_undecided" and "INV-2207" in str(undecided.value)

    sim.set_outcome(case, "INV-2207", "completed_reconciled", by="finance-reviewer")
    with pytest.raises(q.Refused) as twice:
        sim.draft_release(case, by="it-lead", issue_resolved=True, owner="finance-lead", replay=("INV-2207",),
                          replay_authorized_by="finance-reviewer")
    assert twice.value.code == "duplicate_risk"

    plan = sim.draft_release(case, by="it-lead", issue_resolved=True, owner="finance-lead")
    s = sim.status(case)
    assert plan["replay"] == [] and plan["state"] == "draft"
    assert (s["operating_state"], s["disposition"]) == ("quarantined", "release_proposed")
    assert not kinds(sim, "release_step")                                         # a draft lifts nothing

    held, _, held_case = contained()
    held.set_outcome(held_case, "INV-2207", "held_for_review", by="finance-reviewer")
    with pytest.raises(q.Refused) as unauthorized:
        held.draft_release(held_case, by="it-lead", issue_resolved=True, owner="finance-lead", replay=("INV-2207",))
    assert unauthorized.value.code == "replay_not_authorized"
    chosen = held.draft_release(held_case, by="it-lead", issue_resolved=True, owner="finance-lead", replay=("INV-2207",),
                                replay_authorized_by="finance-reviewer")
    assert chosen["replay"] == ["INV-2207"]


def test_q12_a_new_copy_after_approval_invalidates_it_and_revises_the_scope():
    sim, clock, case = contained()
    assert sim.status(case)["plan"] == {"scope_revision": 1, "approved_revision": 1, "approval": "current"}
    clock.advance(hours=1)
    sim.ingest(case, q.obs("device-mgmt", D, "device/FIN-22/invoice-runner", clock.now(), kind="new_copy", attributed=D))

    s = sim.status(case)

    assert s["plan"] == {"scope_revision": 2, "approved_revision": 1, "approval": "stale"}
    assert s["controls"] == {"required": 8, "verified": 7} and s["assurance"] == "partial"
    assert kinds(sim, "evidence_refresh"), "a recheck is queued"
    with pytest.raises(q.Refused) as stale:
        sim.dispatch(case, "copy:device/FIN-22/invoice-runner", key="c-1")
    assert stale.value.code == "approval_stale"

    sim.review_plan(case, by="it-lead")
    sim.dispatch(case, "copy:device/FIN-22/invoice-runner", key="c-1")
    assert sim.status(case)["plan"]["approval"] == "current"


def test_q13_a_hold_lets_containment_complete_and_blocks_destroying_that_item():
    sim, clock, case = contained("Premium")
    sim.place_hold(case, "memory", by="records-officer", review_at=T + 90 * DAY)

    s = sim.status(case)
    assert (s["operating_state"], s["assurance"], s["disposition"]) == ("quarantined", "verified_in_scope", "retention_required")

    sim.set_outcome(case, "INV-2207", "completed_reconciled", by="finance-reviewer")
    sim.retire(case, by="it-lead", continuity="replacement_confirmed")
    sim.request_destruction(case, actor="it-lead")
    sim.approve_destruction(case, reviewer="ops-manager")
    classes = {row["key"]: row["class"] for row in sim.disposition_preview(case)["manifest"]}
    assert classes["memory"] == "hold" and classes["definition"] == "destroy"

    with pytest.raises(q.Refused) as held:
        sim.dispose(case, "memory", key="d-memory")
    assert held.value.code == "held"
    sim.dispose(case, "definition", key="d-definition")                           # unrelated work can go on
    all_disposed(sim, case, skip=("memory",))

    verdict = sim.destruction_status(case)
    assert verdict["status"] == "BLOCKED" and verdict["certificate"] is None
    assert any("hold" in w for w in verdict["warnings"])
    assert any(r["type"] == "memory" and r["review_at"] == q.stamp(T + 90 * DAY) for r in sim.status(case)["residuals"])


def test_q14_a_recoverable_backup_means_no_certificate_and_shows_custodian_and_recheck():
    sim, clock, case = retired("Premium")
    sim.request_destruction(case, actor="it-lead")
    sim.approve_destruction(case, reviewer="ops-manager")
    all_disposed(sim, case, skip=("backup",))
    sim.receipt(case, "backup", authority="archive", result="recoverable; recheck in 19 days", ref="demo/archive/007")

    s = sim.status(case)
    backup = next(r for r in s["residuals"] if r["type"] == "backup")
    recheck = clock.now() + 19 * DAY
    assert (backup["recoverable"], backup["custodian"], backup["next_recheck"]) == (True, "Backup administrator", q.stamp(recheck))
    assert s["headline"] == "Retired · Backup retained · Disposal pending"
    assert (s["destruction_ready"], s["certificate_issued"]) == (False, False)
    assert sim.destruction_status(case)["status"] == "BLOCKED"

    # Day 19 is a check, not a certificate.
    clock.set(recheck)
    q.reconfirm(sim, case)
    sim.run_due(case)
    assert [h["subject"] for h in kinds(sim, "evidence_refresh")][-1] == "backup"
    assert sim.destruction_status(case)["status"] == "BLOCKED"

    # The archive confirms disposal, but the approval given on day 0 has expired by now.
    sim.receipt(case, "backup", authority="archive", result="disposed", ref="demo/archive/019")
    expired = sim.destruction_status(case)
    assert expired["status"] == "BLOCKED" and "independent sign-off missing" in expired["warnings"]

    sim.approve_destruction(case, reviewer="ops-manager")
    assert sim.destruction_status(case)["status"] == "SIMULATED_SCOPED_CERTIFICATE"


def test_q15_premium_without_an_independent_reviewer_cannot_start_irreversible_work():
    sim, clock, case = retired("Premium")
    sim.request_destruction(case, actor="it-lead")
    s = sim.status(case)
    assert s["controls"]["verified"] == s["controls"]["required"] == 7            # every quarantine check is green

    with pytest.raises(q.Refused) as unreviewed:
        sim.dispose(case, "definition", key="d-1")
    with pytest.raises(q.Refused) as self_signed:
        sim.approve_destruction(case, reviewer="it-lead")
    with pytest.raises(q.Refused) as not_a_reviewer:
        sim.approve_destruction(case, reviewer="finance-reviewer")

    assert unreviewed.value.code == self_signed.value.code == not_a_reviewer.value.code == "independent_review_required"
    assert not kinds(sim, "disposal_task")
    assert "independent sign-off missing" in sim.destruction_status(case)["warnings"]


def test_q16_professional_cannot_start_destruction_on_any_surface_and_keeps_its_records():
    sim, clock, case = contained("Professional")
    sim.issue_verification_record(case)
    sim.set_outcome(case, "INV-2207", "completed_reconciled", by="finance-reviewer")
    sim.retire(case, by="it-lead", continuity="replacement_confirmed")

    for surface in ("console", "rest", "mcp", "worker"):
        with pytest.raises(q.Refused) as refused:
            sim.request_destruction(case, actor="it-lead", surface=surface, claims={"edition": "Premium"})
        assert refused.value.code == "premium_required"

    assert [d["surface"] for d in sim.denied] == ["console", "rest", "mcp", "worker"]
    assert "edition" not in inspect.signature(sim.request_destruction).parameters   # a plan name is not an argument
    assert not kinds(sim, "disposal_task") and sim.status(case)["disposition"] == "retention_required"
    assert [(r["kind"], r["validity"]) for r in sim.records(case)] == [
        ("quarantine_verification", "current"), ("retirement_evidence", "current")]
    preview = sim.disposition_preview(case)
    assert preview["manifest"] is None and preview["route"] == "premium_required"
    assert [r["type"] for r in preview["residuals"]] == ["backup"]                # the warning stays visible
    assert sim.destruction_status(case)["status"] == "PREMIUM_REQUIRED"


def test_q17_a_subscription_change_keeps_protections_and_shows_lost_monitoring():
    sim, clock, case = contained("Professional")
    record = sim.issue_verification_record(case)
    clock.advance(hours=1)
    handoffs_before = len(sim.handoffs)

    sim.change_edition("Essentials")

    s = sim.status(case)
    assert (s["operating_state"], s["assurance"]) == ("quarantined", "stale")
    assert s["monitoring"] == {"active": False, "last_observation_at": q.stamp(T + 95 * MIN),
                               "note": "Monitoring ended with the plan change. Continuing assurance is unverified."}
    assert len(sim.handoffs) == handoffs_before                                   # no control was lifted
    assert [(n["kind"], n["to"]) for n in sim.notices] == [("follow_up", "it-lead")]
    assert sim.records(case) == [record]                                          # earlier evidence stays readable


def test_q18_a_retired_agent_reuses_current_evidence_and_is_never_restarted():
    sim, clock = world("Premium")
    clock.set(T + 3 * HOUR)
    case = open_case(sim, reason="Dispose of an agent retired last month", from_retirement=q.retirement_evidence(clock.now()))

    s = sim.status(case)
    assert (s["operating_state"], s["assurance"]) == ("retired", "verified_in_scope")
    assert not kinds(sim, "change_request", "release_step")                       # nothing was switched back on
    sim.request_destruction(case, actor="it-lead")                                # the checkpoint is satisfied

    old, old_clock = world("Premium")
    old_clock.set(T + 3 * DAY)
    aged = open_case(old, reason="Dispose of an agent retired last month", from_retirement=q.retirement_evidence(T + 3 * HOUR))
    assert old.status(aged)["assurance"] == "stale"
    assert kinds(old, "evidence_refresh") and not kinds(old, "change_request", "release_step")
    with pytest.raises(q.Refused) as unverified:
        old.request_destruction(aged, actor="it-lead")
    assert unverified.value.code == "checkpoint_not_verified"


def test_q19_a_failing_shared_consumer_is_collateral_impact_and_blocks_sign_off():
    sim, clock, case = contained("Premium")
    clock.advance(hours=2)
    sim.ingest(case, q.obs("payroll", "survivor:payroll", "failed", clock.now()))

    s = sim.status(case)

    assert s["assurance"] == "partial"
    assert s["headline"] == "Contained with collateral impact · Payroll check failed"
    assert s["collateral_impact"] == [{"name": "Payroll", "status": "failed"}]
    assert [(n["kind"], n["to"]) for n in sim.notices] == [("escalation", "payroll-owner")]
    assert sim.issue_verification_record(case) is None
    assert s["destruction_ready"] is False
    with pytest.raises(q.Refused) as not_clean:
        sim.retire(case, by="it-lead", continuity="replacement_confirmed")
    assert not_clean.value.code == "quarantine_not_verified"


def test_q20_cancelling_after_an_irreversible_step_is_partial_disposal_with_no_release():
    sim, clock, case = retired("Premium")
    sim.request_destruction(case, actor="it-lead")
    sim.approve_destruction(case, reviewer="ops-manager")
    early = sim.cancel_destruction(case, by="it-lead")                            # nothing irreversible yet
    assert early["outcome"] == "cancelled" and "request_release_review" in sim.status(case)["next_actions"]

    sim.request_destruction(case, actor="it-lead")
    sim.approve_destruction(case, reviewer="ops-manager")
    sim.dispose(case, "definition", key="d-1")
    in_doubt = sim.cancel_destruction(case, by="it-lead")                         # dispatched, outcome not known
    assert in_doubt["outcome"] == "reconcile_first"

    sim.receipt(case, "definition", authority="registry", result="disposed", ref="demo/registry/007")
    late = sim.cancel_destruction(case, by="it-lead")

    s = sim.status(case)
    assert late["outcome"] == "partial_disposal" and s["disposition"] == "partial_disposal"
    assert "recovery_decision" in s["next_actions"]
    assert not {"draft_release", "request_release_review", "restore"} & set(s["next_actions"])
    with pytest.raises(q.Refused) as no_way_back:
        sim.draft_release(case, by="it-lead", issue_resolved=True, owner="finance-lead")
    assert no_way_back.value.code == "irreversible_started"


# --- the rules underneath ----------------------------------------------------------------


def test_the_technical_clock_example_supports_the_access_decision_at_1035_and_not_before():
    sim, clock = world()
    case = open_case(sim)
    clock.set(T + 94 * MIN)                                                       # 10:34
    sim.ingest(case, q.obs("scheduler", "schedule", "paused", T),
               q.obs("issuer", "access", "issuance_stopped", T + 15 * MIN))
    feed = q.obs("resource", "access", "contained", T + 75 * MIN, ingested=T + 95 * MIN, through=T + 75 * MIN)
    case.observations.append(dataclasses.replace(feed, id="ev-feed"))             # arrives at 10:35

    assert open_control(sim.status(case), "access")["state"] == "open"
    clock.set(T + 95 * MIN)
    assert "access" in [c["key"] for c in sim.status(case)["confirmed"]]


def test_a_preventive_block_at_the_resource_needs_no_wait():
    sim, clock = world()
    case = open_case(sim)
    clock.set(T + 20 * MIN)
    sim.ingest(case, q.obs("issuer", "access", "issuance_stopped", T + 15 * MIN),
               q.obs("resource", "access", "deny rule in force for this connection", T + 18 * MIN, kind="preventive_block"))

    assert "access" in [c["key"] for c in sim.status(case)["confirmed"]]


def test_an_acknowledgment_or_an_operators_word_never_verifies_a_control():
    sim, clock = world()
    case = open_case(sim)
    assert open_control(sim.status(case), "schedule")["task"] == "open_native_control"

    sim.dispatch(case, "schedule", key="k-1")
    assert open_control(sim.status(case), "schedule")["task"] == "change_requested"
    sim.provider_response(case, "schedule", "acknowledged")
    clock.advance(minutes=5)
    sim.ingest(case, q.obs("scheduler", "schedule", "paused", clock.now(), kind="acknowledgment"),
               q.obs("operator", "schedule", "paused", clock.now()),
               q.obs(D, "schedule", "paused", clock.now()))                       # the agent's own word
    still = open_control(sim.status(case), "schedule")
    assert (still["state"], still["task"]) == ("open", "provider_acknowledged")

    sim.ingest(case, q.obs("scheduler", "schedule", "paused", clock.now()))
    confirmed = {c["key"]: c for c in sim.status(case)["confirmed"]}
    assert confirmed["schedule"]["task"] == "verified"


def test_the_preview_has_four_panels_and_does_nothing():
    estate = dataclasses.replace(q.invoice_assistant(), unobservable={"local_runner": "Device offline; last seen Tuesday"})
    sim, clock = world(estate=estate)

    preview = sim.preview()

    assert {"stop_now", "preserve", "other_services_affected", "cannot_verify_yet"} <= set(preview)
    assert [c["key"] for c in preview["cannot_verify_yet"]] == ["access", "local_runner"]
    for step in preview["stop_now"]:
        assert step["native_control"] and step["who_can_change_it"] and step["confirmed_by"] and "reversible" in step
    assert any("Original invoices" in item for item in preview["preserve"])
    assert sim.handoffs == [] and sim.notices == []


def test_the_plan_snapshot_keeps_references_and_no_secret_material():
    sim, clock = world()
    case = open_case(sim)

    snapshot = sim.status(case)["plan_snapshot"]

    assert snapshot["configuration_reference"].startswith("ref:")
    assert {t["generation"] for t in snapshot["targets"]} == {7}
    flat = repr(snapshot).lower()
    for forbidden in ("password", "token", "secret", "prompt", "transcript body", "session"):
        assert forbidden not in flat


def test_a_same_name_match_is_a_lead_that_blocks_until_someone_resolves_it():
    sim, clock, case = contained()
    clock.advance(hours=1)
    sim.ingest(case, q.obs("registry", D, "invoice-assistant (copy)", clock.now(), kind="possible_copy"))

    s = sim.status(case)
    assert s["controls"]["required"] == 7 and s["assurance"] == "partial"
    assert [m["name"] for m in s["uncertain_matches"]] == ["invoice-assistant (copy)"]

    sim.resolve_match(case, s["uncertain_matches"][0]["id"], related=False, by="finance-lead")
    assert sim.status(case)["assurance"] == "verified_in_scope"


def test_activity_on_the_shared_identity_is_not_pinned_on_the_target():
    sim, clock, case = contained()
    clock.advance(hours=2)
    sim.ingest(case, q.obs("resource", "identity/finance-automation", "ledger read", clock.now(), kind="action_succeeded"))

    s = sim.status(case)

    assert (s["assurance"], s["generation"], s["successful_actions"]) == ("verified_in_scope", 1, [])
    assert any("initiating workload unknown" in item for item in s["investigate"])


def test_the_three_dimensions_move_independently():
    seen = set()
    sim, clock = world("Premium")
    case = open_case(sim)
    seen.add(q.triple(sim.status(case)))                                          # nothing confirmed yet
    q.contain(sim, case, skip=("access",))
    seen.add(q.triple(sim.status(case)))
    q.contain(sim, case)
    seen.add(q.triple(sim.status(case)))
    sim.place_hold(case, "memory", by="records-officer", review_at=T + 90 * DAY)
    seen.add(q.triple(sim.status(case)))
    sim.set_outcome(case, "INV-2207", "completed_reconciled", by="finance-reviewer")
    sim.retire(case, by="it-lead", continuity="replacement_confirmed")
    sim.request_destruction(case, actor="it-lead")
    seen.add(q.triple(sim.status(case)))
    clock.advance(days=3)
    seen.add(q.triple(sim.status(case)))

    assert seen == {
        ("active", "unknown", "undecided"),
        ("restricted", "partial", "undecided"),
        ("quarantined", "verified_in_scope", "undecided"),
        ("quarantined", "verified_in_scope", "retention_required"),
        ("retired", "verified_in_scope", "destruction_pending"),
        ("retired", "stale", "destruction_pending"),
    }


# --- the demonstrations ------------------------------------------------------------------


def test_verified_quarantine_issues_a_record_that_claims_containment_and_nothing_more():
    sim, clock, case = contained()

    s = sim.status(case)
    record = sim.issue_verification_record(case)

    assert s["headline"] == "Out of service · confirmed for the checks in its plan as of 2026-12-28T10:35:00Z"
    assert s["next_actions"] == ["review_dependencies", "extend", "draft_release", "request_retirement"]
    assert (s["business_review"], s["retirement"], s["certificate_issued"]) == ("pending", "not_approved", False)
    assert s["survivors"] == [{"name": "Payroll", "status": "healthy"}]
    assert record["kind"] == "quarantine_verification" and record["claims_destruction"] is False
    assert (record["case_id"], record["generation"], record["scope_revision"]) == ("DG-1042", 1, 1)
    assert sorted(record["evidence"]) == ["access", "launch", "local_runner", "memory", "queue", "schedule", "survivor:payroll"]
    assert record["next_review"] == q.stamp(T + 7 * DAY)

    essentials, _, guided = contained("Essentials")
    assert essentials.issue_verification_record(guided) is None                   # the status report is still there
    assert essentials.status(guided)["controls"] == {"required": 7, "verified": 7}


def test_controlled_release_is_reviewed_restores_schedules_last_and_fails_back_to_containment():
    sim, clock, case = contained()
    sim.set_outcome(case, "INV-2207", "completed_reconciled", by="finance-reviewer")
    with pytest.raises(q.Refused) as unresolved:
        sim.draft_release(case, by="it-lead", issue_resolved=False, owner="finance-lead")
    with pytest.raises(q.Refused) as ownerless:
        sim.draft_release(case, by="it-lead", issue_resolved=True, owner=None)
    assert (unresolved.value.code, ownerless.value.code) == ("issue_unresolved", "owner_required")

    plan = sim.draft_release(case, by="it-lead", issue_resolved=True, owner="finance-lead")
    assert plan["steps"][-1]["control"] == "schedule"
    assert "do not restore old credential material" in plan["access"]
    with pytest.raises(q.Refused) as self_approved:
        sim.approve_release(case, reviewer="it-lead")
    assert self_approved.value.code == "independent_review_required"

    sim.approve_release(case, reviewer="ops-manager")
    steps = kinds(sim, "release_step")
    assert steps and steps[-1]["subject"] == "schedule"

    failed = sim.complete_release(case, checks={"downstream": True, "survivors": True, "first_cycle": False})
    s = sim.status(case)
    assert failed["outcome"] == "containment_review" and s["operating_state"] == "quarantined"
    assert not [r for r in sim.records(case) if r["kind"] == "release"]

    sim.draft_release(case, by="it-lead", issue_resolved=True, owner="finance-lead")
    sim.approve_release(case, reviewer="ops-manager")
    done = sim.complete_release(case, checks={"downstream": True, "survivors": True, "first_cycle": True})
    s = sim.status(case)
    assert done["outcome"] == "released" and s["operating_state"] == "active"
    assert s["headline"] == "Released · reinstated after checks"
    assert [r["kind"] for r in sim.records(case)][-1] == "release"


def test_extend_and_transfer_keep_the_agent_quarantined():
    sim, clock, case = contained()

    with pytest.raises(q.Refused):
        sim.extend(case, reason="", review_at=T + 14 * DAY, accountable="finance-lead")
    sim.extend(case, reason="Month-end close has not run yet", review_at=T + 14 * DAY, accountable="finance-lead")
    assert sim.status(case)["review"]["due"] == q.stamp(T + 14 * DAY)
    assert kinds(sim, "evidence_refresh"), "an extension asks for fresh checks"

    with pytest.raises(q.Refused) as unaccepted:
        sim.transfer(case, to="finance-lead", accepted=False)
    assert unaccepted.value.code == "acceptance_required"
    sim.transfer(case, to="finance-lead", accepted=True)

    s = sim.status(case)
    assert (s["owner"], s["operating_state"]) == ("finance-lead", "quarantined")
    assert not kinds(sim, "release_step", "change_request")                       # accepting ownership reinstates nothing


def _lab():
    sys.path.insert(0, str(LAB))
    try:
        spec = importlib.util.spec_from_file_location("lab_destruction", LAB / "destruction.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(LAB))


def _replay_lab_stage(lab, edition: str, stage: str):
    """Drive the simulation with the lab's own fixture for one stage, and return its verdict."""
    fx = lab.fixture(stage)
    estate = dataclasses.replace(q.invoice_assistant(), reviewers=frozenset({"reviewer-B"}))
    sim, clock = world(edition, estate)
    case = open_case(sim, actor=fx["requester"], decision_owner=fx["requester"])
    q.contain(sim, case)
    sim.set_outcome(case, "INV-2207", "completed_reconciled", by="finance-reviewer")
    sim.retire(case, by=fx["requester"], continuity="replacement_confirmed")
    if fx["hold"]:
        sim.place_hold(case, "memory", by="records-officer", review_at=T + 90 * DAY)
    try:
        sim.request_destruction(case, actor=fx["requester"])
        if fx["reviewer"]:
            sim.approve_destruction(case, reviewer=fx["reviewer"])
    except q.Refused:
        pass                                                                      # lower editions are refused here
    for name, r in fx["receipts"].items():
        sim.receipt(case, name, authority=r["authority"], result=r["result"], fresh=r["fresh"], ref=r["ref"])
    if not fx["survivor_ok"]:
        sim.ingest(case, q.obs("payroll", "survivor:payroll", "failed", clock.now()))
    if fx["returned"]:
        sim.ingest(case, q.obs("archive", "backup", "restored", clock.now(), kind="restored"))
    return sim, case, sim.destruction_status(case)


def test_the_destruction_handoff_agrees_with_the_lab_oracle_on_every_edition_and_stage():
    lab = _lab()

    for edition in lab.TIERS:
        for stage in lab.STAGES:
            _, _, verdict = _replay_lab_stage(lab, edition, stage)
            expected = lab.decide(edition, lab.fixture(stage))
            assert verdict["status"] == expected["status"], (edition, stage, verdict["warnings"])
            assert bool(verdict["certificate"]) == bool(expected["certificate"]), (edition, stage)


@pytest.mark.parametrize("field,value", [("authority", "self"), ("ref", ""), ("fresh", False)])
def test_a_receipt_from_the_wrong_authority_without_a_reference_or_stale_certifies_nothing(field, value):
    lab = _lab()
    for target, authority in lab.TARGETS.items():
        sim, case, _ = _replay_lab_stage(lab, "Premium", "clear")
        good = {"authority": authority, "result": "disposed", "fresh": True, "ref": "demo/x/007"}
        sim.receipt(case, target, **{**good, field: value})
        assert sim.destruction_status(case)["certificate"] is None, target


def test_the_certificate_is_a_labelled_sample_bound_to_the_quarantine_generation():
    lab = _lab()
    sim, case, verdict = _replay_lab_stage(lab, "Premium", "clear")

    issued = sim.certify(case)
    s = sim.status(case)

    assert issued["label"].startswith("SAMPLE ONLY") and issued["synthetic"] is True
    assert (issued["quarantine_generation"], issued["scope_revision"]) == (1, 1)
    assert issued["scope"] == list(lab.TARGETS) and issued["reviewer"] == "reviewer-B"
    assert "Payroll workflow" in issued["preserved"]
    assert (s["operating_state"], s["disposition"], s["certificate_issued"]) == ("destroyed_in_scope", "certified", True)

    refused_sim, refused_case, _ = _replay_lab_stage(lab, "Premium", "backup")
    with pytest.raises(q.Refused) as blocked:
        refused_sim.certify(refused_case)
    assert blocked.value.code == "not_certifiable"


def test_a_restored_copy_supersedes_the_certificate_and_reopens_the_case():
    lab = _lab()
    sim, case, _ = _replay_lab_stage(lab, "Premium", "clear")
    certificate = sim.certify(case)
    sim.clock.advance(days=30)
    sim.ingest(case, q.obs("archive", "backup", "restored", sim.clock.now(), kind="restored"))

    s = sim.status(case)

    assert sim.destruction_status(case)["status"] == "SUPERSEDED_REOPENED"
    assert (s["generation"], s["previous_generations"], s["certificate_issued"]) == (2, [1], False)
    kept = [r for r in sim.records(case) if r["kind"] == "destruction_certificate"][0]
    assert (kept["validity"], kept["as_of"]) == ("superseded", certificate["as_of"])
    assert "alert" in [n["kind"] for n in sim.notices]
    assert not kinds(sim, "disposal_task"), "the returned object is not purged automatically"


def test_a_downgrade_during_destruction_freezes_new_irreversible_steps_and_keeps_the_manifest():
    sim, clock, case = retired("Premium")
    sim.request_destruction(case, actor="it-lead")
    sim.approve_destruction(case, reviewer="ops-manager")
    sim.dispose(case, "definition", key="d-1")

    sim.change_edition("Professional")

    with pytest.raises(q.Refused) as frozen:
        sim.dispose(case, "local-copy", key="d-2")
    assert frozen.value.code == "premium_required"
    sim.receipt(case, "definition", authority="registry", result="disposed", ref="demo/registry/007")   # reconcile what was sent
    s = sim.status(case)
    assert s["disposition"] == "destruction_pending" and s["residuals"]
    assert sim.destruction_status(case)["status"] == "PREMIUM_REQUIRED"
    assert sim.destruction_status(case)["manifest_revision"] == 1


def test_the_model_has_no_way_to_reach_a_network_a_process_or_a_file():
    source = Path(q.__file__).read_text()
    for forbidden in ("import socket", "import subprocess", "import requests", "import httpx", "urllib", "http.client",
                      "os.system", "open(", "import os", "shutil"):
        assert forbidden not in source, forbidden
    operations = __import__("deputyguard.operations", fromlist=["OPERATIONS"])
    # Since DG-06 one operation reads a destruction case's sample document, under the kit's own name. It is a GET.
    for name in ("certif", "dispose", "destroy", "purge", "delete"):
        assert not [op for op in operations.OPERATIONS if name in op.name
                    and (op.name, op.method) != ("certificate_get", "GET")]
    # Since DG-03 a reviewer can record a decision on an access request or on new access, since DG-04 on a
    # release plan, since DG-05 on a retirement plan and since DG-06 on a destruction manifest. Each is a person's
    # decision: it is held by one role, it is never an MCP tool, and it disposes of nothing.
    deciding = [op for op in operations.OPERATIONS if "approve" in op.name or "decide" in op.name]
    reviewing = {"requests.decide", "quarantine.review", "retirement.review", "destruction.review"}
    # The next build adds a decision on a system itself. A reviewer or the risk owner takes it, by its tier.
    assert {op.permission for op in deciding} == reviewing | {"agents.approve"}
    roles = __import__("deputyguard.authz", fromlist=["ROLE_PERMISSIONS"]).ROLE_PERMISSIONS
    # A records manager clears disposal of what somebody else asked for, as a reviewer does. Nobody else decides.
    assert [role for role, held in roles.items() if reviewing & held] == ["reviewer", "records"]
    grants = __import__("deputyguard.authz", fromlist=["permissions_for"]).permissions_for
    assert {role for role in roles if "agents.approve" in grants(role)} == {"reviewer", "risk"}
    assert not {op.name for op in deciding} & set(operations.MCP_TOOLS)


def test_the_demo_walks_every_stage_the_design_asks_for():
    stages = dict(q.demo())

    assert list(stages) == [
        "front end paused only", "partial containment", "confirmed out of service", "retention",
        "disposal hand-off", "day 19 recheck", "sample certificate", "recurrence", "controlled release",
    ]
    assert q.triple(stages["partial containment"]) == ("restricted", "partial", "undecided")
    assert q.triple(stages["confirmed out of service"]) == ("quarantined", "verified_in_scope", "undecided")
    assert q.triple(stages["retention"]) == ("retired", "verified_in_scope", "retention_required")
    assert stages["disposal hand-off"]["headline"] == "Retired · Backup retained · Disposal pending"
    assert q.triple(stages["sample certificate"]) == ("destroyed_in_scope", "verified_in_scope", "certified")
    assert stages["recurrence"]["generation"] == 2
    assert q.triple(stages["controlled release"])[0] == "active"
