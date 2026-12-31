"""DG-05 acceptance: retirement, what remains, scope-aware receipts, holds, checks on the services that
share a resource, and reopening.

Exit condition: the lab's seven snapshots and the retirement design's twelve failure cases are reproduced
at the product's own surface, with a history that persists.

Everything is synthetic. DeputyGuard retires nothing here: a case is an approved plan, proposed hand-offs
for named administrators, and receipts a member imports from the system that governs each check. The lab
is the oracle for the seven decisions and is never edited; its 72-hour wait is illustrative, so the product
derives the wait from how long access already handed out can last and how far the resource's report reaches.
"""
from __future__ import annotations

import csv
import importlib.util
import io
import re
from datetime import timedelta
from pathlib import Path

import pytest

from deputyguard import accounts
from deputyguard.operations import CASE_TOOLS, MCP_TOOLS, OPERATIONS

from conftest import NOW, FixedClock, only, parse
from test_dg02 import (OP, OP2, PEOPLE, _demo, asset_id, auth, create, events, mcp, ok, person_id, plan, read, send,
                       today)
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)
from test_dg03 import REV, W1, accept, err, propose, register, roster, submit
from test_dg04 import SYSTEMS, at, build, contract, t
from test_dg04 import case as q_case, opened as q_opened, readings as q_readings

ROOT = Path(__file__).resolve().parents[2]
OWNED = [f"K-{n:03d}" for n in range(1, 121)]            # the assistant's own entries in the shared index
SURVIVORS = [f"S-{n:03d}" for n in range(1, 901)]        # everybody else's, which have to stay
LABELS = ["Its schedule removed", "Removed from the place it runs", "Work in flight settled",
          "Its use of Finance Automation removed", "Access to Invoices folder removed",
          "Access to Outside recipients removed", "Payroll runner still working",
          "Credential reference Dedicated API key revoked", "Its entries in Finance index removed",
          "Assistant memory decided", "Runner on FIN-14 removed"]
# The lab's seven obligations, and the check of this case that stands for each.
LAB_CHECK = {"bot:claims-v7": "Removed from the place it runs", "job:daily": "Its schedule removed",
             "grant:claims": "Access to Invoices folder removed",
             "keyref:dedicated": "Credential reference Dedicated API key revoked",
             "binding:shared-index": "Its entries in Finance index removed", "memory:claims": "Assistant memory decided",
             "run:local-copy": "Runner on FIN-14 removed"}
LAB_DECISION = {"incomplete": "BLOCKED", "observing": "OBSERVING",
                "retired_with_obligations": "CONTAINED_WITH_RETENTION",
                "retired_verified_in_scope": "VERIFIED_IN_SCOPE", "reopened": "REOPENED"}
RETIRED = ("retired_verified_in_scope", "retired_with_obligations")


def lab():
    spec = importlib.util.spec_from_file_location("lab_engine", ROOT / "lab" / "engine.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stamp(world) -> str:
    return world.clock().strftime("%Y-%m-%dT%H:%M:%SZ")


def things(when: str) -> list[dict]:
    """What the assistant leaves behind that no connected source lists: declared before the plan is approved."""
    return [
        {"kind": "item", "item": "Dedicated API key", "result": "credential", "source": "Vault", "occurred_at": when},
        {"kind": "item", "item": "Finance index", "result": "entries", "source": "Search index", "owned": OWNED,
         "survivors": SURVIVORS, "occurred_at": when},
        {"kind": "item", "item": "Assistant memory", "result": "memory", "source": "Storage", "occurred_at": when},
        {"kind": "item", "item": "Runner on FIN-14", "result": "local_copy", "source": "Endpoint management",
         "generation": "task-1", "occurred_at": when},
    ]


@pytest.fixture
def r(w):  # noqa: F811
    return build(w)


def draft(world, key: str = "r1", who: str = OP, **over):
    body = {"operation_key": key, "asset_id": world.a1, "reason": "Replaced by the finance system's own matching",
            "decision_owner_id": world.ana}
    body.update(over)
    return send(world, "/v1/retirements", {k: v for k, v in body.items() if v is not None}, who)


def case(world, case_id: str, who: str = OP) -> dict:
    return read(world, f"/v1/retirements/{case_id}", who)


def receipts(world, case_id: str, rows: list[dict], who: str = OP, collected: str | None = None):
    return send(world, f"/v1/retirements/{case_id}/readings", {"collected_at": collected or stamp(world), "rows": rows}, who)


def approve(world, case_id: str, who: str = REV, decision: str = "approve", **over):
    body = {"expected_digest": case(world, case_id, who)["plan"]["digest"], "decision": decision, **over}
    return send(world, f"/v1/retirements/{case_id}/approval", body, who)


def revise(world, case_id: str, who: str = OP, **over):
    body = {"expected_digest": case(world, case_id, who)["plan"]["current_digest"], **over}
    return send(world, f"/v1/retirements/{case_id}/revision", body, who)


def approved(world, key: str = "r1", declared: bool = True, **over) -> str:
    made = ok(draft(world, key, **over))
    if declared:
        assert ok(receipts(world, made["id"], things(stamp(world))))["rejected"] == []
    assert ok(approve(world, made["id"]))["plan"]["approval"]["state"] == "current"
    return made["id"]


def by(view: dict, label: str) -> dict:
    return only(c for c in view["checks"] if c["label"] == label)


def task(world, case_id: str, label: str, key: str, state: str | None = None, who: str = OP):
    body = {"control": by(case(world, case_id), label)["ref"], "operation_key": key}
    return send(world, f"/v1/retirements/{case_id}/tasks", {**body, **({"state": state} if state else {})}, who)


def change_role(world, who: str, role: str) -> None:
    accounts.revoke(world.store, world.ws, who, actor="fixture", now=world.clock())
    accounts.grant(world.store, world.ws, who, role, actor="fixture", now=world.clock())


def minutes_before(now: str, minutes: float) -> str:
    return (parse(now) - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def rows_for(c: dict, now: str, covered: bool = True, data: str = "removed") -> list[dict]:
    """What the system that governs one check would report once the work is done."""
    base = {"control": c["ref"], "source": c["authority"], "occurred_at": now}
    if c["manifest"]:
        return [{**base, "kind": "inventory", "result": "complete", "items": SURVIVORS}]
    if c["residual_minutes"]:
        stopped = minutes_before(now, c["residual_minutes"] + 5) if covered else now
        return [{"control": c["ref"], "source": c["change_source"], "kind": "change", "result": "issuance stopped",
                 "occurred_at": stopped},
                {**base, "result": c["desired"], **({"covers_through": now} if covered else {})}]
    return [{**base, "result": data if c["path"] == "data" else c["desired"]}]


def settle(world, case_id: str, skip: tuple[str, ...] = (), covered: bool = True, data: str = "removed") -> dict:
    """Every system reports its own check as it should be. Old access is covered to the end of its lifetime."""
    view = case(world, case_id)
    rows = [row for c in view["checks"] if c["label"] not in skip
            for row in rows_for(c, view["as_of"], covered, data)]
    assert ok(receipts(world, case_id, rows))["rejected"] == []
    return case(world, case_id)


def retired(world, key: str = "r1") -> str:
    case_id = approved(world, key)
    at(world, 120)
    assert settle(world, case_id)["decision"] == "retired_verified_in_scope"
    return case_id


def held(world, case_id: str, label: str = "Assistant memory decided", **more) -> dict:
    view = case(world, case_id)
    return {"control": by(view, label)["ref"], "kind": "hold", "source": "Legal", "custodian": "Records Lead",
            "basis": "HOLD-7", "until": "2027-01-27", "result": "Dispute with a supplier",
            "occurred_at": view["as_of"], **more}


# --- the preview, the draft and the approval ---------------------------------------------------------------

def test_dg05_the_preview_says_what_ends_for_good_what_is_left_behind_and_who_else_is_affected(r):
    plan(r, r.ws, "Free")
    before = len(events(r, r.ws))
    page = read(r, f"/v1/assets/{r.a1}/retirement-preview")

    assert [c["label"] for c in page["required_checks"]] == LABELS[:7]
    for step in page["end_for_good"]:
        assert step["native_action"] and step["who_can_change_it"] and step["confirmed_by"], step
        assert step["permanent"] is True                           # retirement is not a pause: nothing here is undone
    # Payroll shares the account. It is named, it gets its own check, and no step touches the account itself.
    affected = only(page["other_services_affected"])
    assert affected["name"] == "Payroll runner" and "Finance Automation" in affected["because"]
    assert not [s for s in page["end_for_good"]
                if re.search(r"(disable|delete|remove|turn off) (the account )?finance automation", s["native_action"], re.I)]
    # No connected source lists what it leaves behind, and the preview says so instead of assuming nothing.
    assert any("leaves behind" in c["why"] for c in page["cannot_verify_yet"])
    assert any("Invoices folder" in text for text in page["preserve"])
    assert page["never_done_here"] and page["plan_digest"].startswith("sha256:")
    assert page["changes_nothing"] is True and page["simulation"]
    assert len(events(r, r.ws)) == before and read(r, "/v1/retirements")["cases"] == []

    # A sample sign-in reads the same preview of its own sample and can request nothing.
    sample = only(a["id"] for a in read(r, "/v1/agents", "acct-tech", limit=200)["agents"] if a["key"] == "INV-02")
    shown = read(r, f"/v1/assets/{sample}/retirement-preview", "acct-tech")
    assert shown["can_request"] is False and shown["required_checks"]
    assert [s for s in shown["other_services_affected"] if s["name"] == "Payroll Runner"]


def test_dg05_a_request_is_a_draft_until_someone_else_approves_the_exact_plan(r):
    made = ok(draft(r))
    assert (made["decision"], made["number"], made["generation"]) == ("draft", "DG-1042", 1)
    assert made["plan"]["approval"]["state"] == "none" and made["handoffs"] == []
    assert made["decision_owner"]["name"] == "Ana Ruiz" and made["requested_by"] == OP
    assert ok(draft(r))["id"] == made["id"]                            # the same request again is the same draft
    assert err(draft(r, reason="Something else")) == (409, "key_conflict")
    assert err(draft(r, "r2")) == (409, "case_open")                   # one case for one asset at a time
    assert err(draft(r, "r3", asset_id=r.a2, reason="token sk-live-0123456789abcdef0123")) == (400, "invalid_request")
    assert len(events(r, r.ws, "retirement_requested")) == 1

    # Nothing can be handed off on a plan nobody else has approved.
    assert err(task(r, made["id"], "Its schedule removed", "t1")) == (409, "not_approved")
    assert err(approve(r, made["id"], OP)) == (403, "forbidden")       # a technician drafts; a reviewer decides
    stale = send(r, f"/v1/retirements/{made['id']}/approval", {"expected_digest": "sha256:" + "0" * 64,
                                                               "decision": "approve"}, REV)
    assert err(stale) == (409, "stale_revision")
    # Declaring something it leaves behind changes the plan, so the digest that is approved covers it.
    assert ok(receipts(r, made["id"], things(stamp(r))))["rejected"] == []
    declared = case(r, made["id"])
    assert [c["label"] for c in declared["checks"]] == LABELS and declared["plan"]["digest"] != made["plan"]["digest"]
    done = ok(approve(r, made["id"]))
    assert done["decision"] == "incomplete" and done["plan"]["approval"]["by"] == REV
    assert done["plan"]["approval"]["expires_at"] > done["as_of"]
    assert ok(task(r, made["id"], "Its schedule removed", "t1"))["handoffs"][0]["sent"] is False

    # The person who drafted it can never approve it, whatever role they hold by then.
    other = ok(draft(r, "r4", asset_id=r.a2, decision_owner_id=r.cy))
    change_role(r, OP, "reviewer")
    assert err(approve(r, other["id"], OP)) == (403, "self_approval")
    # An approval does not last for ever: after it lapses nothing more is handed off until it is given again.
    at(r, 60 * 24 * 8)
    lapsed = case(r, made["id"], REV)
    assert lapsed["plan"]["approval"]["state"] == "expired"
    change_role(r, OP, "technician")
    assert err(task(r, made["id"], "Removed from the place it runs", "t2")) == (409, "approval_expired")


def test_dg05_execution_access_data_and_coverage_are_four_separate_verdicts(r):
    case_id = approved(r)
    at(r, 120)
    view = case(r, case_id)
    assert {k: v["state"] for k, v in view["verdicts"].items()} == {
        "execution": "unknown", "access": "unknown", "data": "action_required", "coverage": "incomplete"}
    execution = [c for c in view["checks"] if c["path"] == "execution"]
    rows = [row for c in execution for row in rows_for(c, view["as_of"])]
    assert ok(receipts(r, case_id, rows))["rejected"] == []
    view = case(r, case_id)
    assert view["verdicts"]["execution"]["state"] == "stopped_in_scope"
    assert view["verdicts"]["access"]["state"] == "unknown" and view["decision"] == "incomplete"
    assert "Retired" not in view["headline"] and view["records"] == []
    # Coverage names who has reported and who has not. Silence is not a result.
    coverage = view["verdicts"]["coverage"]
    assert "Scheduler" in coverage["reporting"] and "Search index" in coverage["silent"]
    assert "excludes" in coverage["scope"]                             # and what the checked scope leaves out
    done = settle(r, case_id)
    assert {k: v["state"] for k, v in done["verdicts"].items()} == {
        "execution": "stopped_in_scope", "access": "blocked_in_scope", "data": "disposition_verified",
        "coverage": "complete_in_scope"}
    assert done["verdicts"]["data"]["counts"] == {"disposition_verified": 2}


# --- the lab's seven snapshots -------------------------------------------------------------------------------

def feed(world, case_id: str, snap: dict, targets: dict) -> None:
    """Carry one lab snapshot into the case: each lab row becomes what that system reports for its check."""
    view = case(world, case_id)
    now, rows = view["as_of"], []
    lab_rows = {row["ref"]: row for row in snap["rows"]}
    for c in view["checks"]:
        ref = next((k for k, label in LAB_CHECK.items() if label == c["label"]), None)
        state = lab_rows[ref]["state"] if ref else None
        if ref is None or state == targets[ref]:
            rows += rows_for(c, now, covered=snap["hours"] >= 72)
        elif state == "held":
            hold = snap["retention"]
            rows.append({"control": c["ref"], "source": c["authority"], "result": "held", "occurred_at": now})
            rows.append({"control": c["ref"], "kind": "hold", "source": "Legal", "custodian": hold["custodian"],
                         "basis": hold["basis"], "result": "Kept for a dispute", "occurred_at": now,
                         "until": (parse(now) + timedelta(days=hold["review_day"])).date().isoformat()})
        elif state == "unknown":
            rows.append({"control": c["ref"], "source": c["authority"], "kind": "unobservable",
                         "result": "The device has not reported", "occurred_at": now})
        else:
            rows.append({"control": c["ref"], "source": c["authority"], "result": state, "occurred_at": now})
    assert ok(receipts(world, case_id, rows))["rejected"] == []
    if snap["complete"] is not True:
        gap = by(view, "Runner on FIN-14 removed")
        ok(receipts(world, case_id, [{"control": gap["ref"], "source": gap["authority"], "kind": "unobservable",
                                      "result": "Endpoint telemetry stopped reporting", "occurred_at": now}]))
    if snap["recurrence"]:
        at(world, 150)
        ok(receipts(world, case_id, [{"kind": "succeeded", "source": "Audit log", "result": "Posted an invoice",
                                      "attributed": "yes", "occurred_at": stamp(world)}]))


def test_dg05_the_seven_lab_snapshots_are_reproduced_and_their_history_survives_a_restart(tmp_path, monkeypatch):
    engine = lab()
    targets = {a[0]: a[2] for a in engine.ASSETS}
    seen = {}
    for stage in engine.SCENARIOS:
        (tmp_path / stage).mkdir()
        world = _demo(tmp_path / stage, monkeypatch)
        world.clock = world.service.clock = FixedClock(NOW)
        build(world)
        case_id = approved(world)
        at(world, 120)
        feed(world, case_id, engine.snapshot(stage), targets)
        view = case(world, case_id)
        expected = engine.evaluate(engine.snapshot(stage))["decision"]
        assert LAB_DECISION[view["decision"]] == expected, (stage, view["decision"], view["blocked_by"])
        seen[stage] = view["decision"]

        again = _demo(tmp_path / stage, monkeypatch)                   # a new process on the same file
        again.clock = again.service.clock = world.clock
        after = case(again, case_id)
        for key in ("number", "decision", "headline", "generation", "checks", "obligations", "records", "readings",
                    "history"):
            assert after[key] == view[key], (stage, key)
        with pytest.raises(Exception):
            with again.store.workspaces.engine.begin() as conn:
                conn.exec_driver_sql("DELETE FROM workspace_events")
    assert list(seen.values()) == ["incomplete", "incomplete", "observing", "retired_with_obligations",
                                   "retired_verified_in_scope", "incomplete", "reopened"]


def test_dg05_every_check_needs_a_current_reading_from_its_own_system(r):
    case_id = approved(r)
    at(r, 120)
    view = settle(r, case_id, skip=("Its schedule removed",))
    schedule = by(view, "Its schedule removed")
    assert view["decision"] == "incomplete" and schedule["state"] == "open"
    base = {"control": schedule["ref"], "occurred_at": view["as_of"]}
    # Somebody else's word, a flag, an acknowledgment and "could not look" are none of them a reading.
    assert err(receipts(r, case_id, [{**base, "source": "Scheduler", "result": "removed", "verified": True}])) == (
        400, "invalid_request")
    out = ok(receipts(r, case_id, [{**base, "source": "Help desk", "result": "removed"},
                                   {**base, "source": "Scheduler", "kind": "acknowledgment", "result": "Ticket closed"}]))
    assert [(x["counted"], bool(x["why"])) for x in out["case"]["readings"][-2:]] == [(False, True), (False, True)]
    assert out["case"]["decision"] == "incomplete"
    ok(receipts(r, case_id, [{**base, "source": "Scheduler", "kind": "unobservable", "result": "403 from the scheduler"}]))
    unknown = by(case(r, case_id), "Its schedule removed")
    assert unknown["state"] == "unknown" and "403" in unknown["reason"]
    # The scheduler still lists it: that is a reading, and it says the work is not done.
    ok(receipts(r, case_id, [{**base, "source": "Scheduler", "result": "enabled"}]))
    assert "enabled" in by(case(r, case_id), "Its schedule removed")["reason"]
    done = ok(receipts(r, case_id, [{**base, "source": "Scheduler", "result": "deleted"}]))["case"]
    assert done["decision"] == "retired_verified_in_scope"
    # Each receipt says what it shows and what it does not.
    receipt = done["readings"][-1]
    assert receipt["evidence"] == "observation" and "Scheduler" in receipt["proves"]
    assert "no other" in receipt["does_not_prove"].lower()
    record = only(done["records"])
    assert (record["kind"], record["validity"], record["generation"]) == ("retirement_evidence_record", "current", 1)
    assert record["checks"] == 11 and "checked scope" in record["statement"]
    assert done["certificate_issued"] is False and done["destruction"]["available"] is False


# --- the twelve failure cases ---------------------------------------------------------------------------------

def test_dg05_f01_two_clicks_and_no_answer_are_one_task_and_a_reading_comes_before_any_retry(r):
    case_id = approved(r)
    first = ok(task(r, case_id, "Its schedule removed", "click-1"))
    again = ok(task(r, case_id, "Its schedule removed", "click-1"))
    assert again["handoffs"] == first["handoffs"] and len(first["handoffs"]) == 1
    assert len(events(r, r.ws, "retirement_task")) == 1
    ok(task(r, case_id, "Its schedule removed", "click-1", "no_response"))
    assert by(case(r, case_id), "Its schedule removed")["task"] == "outcome_unknown"
    # The outcome is unknown. Nothing goes out again until the scheduler has been read.
    assert err(task(r, case_id, "Its schedule removed", "click-2")) == (409, "reconcile_first")
    view = case(r, case_id)
    assert [h["kind"] for h in view["handoffs"]] == ["change_request", "evidence_request"]
    assert all(h["sent"] is False for h in view["handoffs"])
    schedule = by(view, "Its schedule removed")
    ok(receipts(r, case_id, [{"control": schedule["ref"], "source": "Scheduler", "result": "removed",
                              "occurred_at": view["as_of"]}]))
    applied = ok(task(r, case_id, "Its schedule removed", "click-2"))
    assert [h["kind"] for h in applied["handoffs"]].count("change_request") == 1     # it had been applied: no second one
    assert by(applied, "Its schedule removed")["state"] == "verified"


def test_dg05_f02_a_second_user_of_a_once_exclusive_account_changes_the_plan_and_voids_the_approval(w):  # noqa: F811
    world = build(w)
    contract(world, world.a2, runs_as="Payroll Service")              # for now only the assistant runs as Finance Automation
    case_id = approved(world)
    before = case(world, case_id)
    use = by(before, "Its use of Finance Automation removed")
    assert before["plan"]["changed"] is False and "Payroll runner" not in use["native_action"]
    assert "not evidence that nobody" in use["native_action"]         # nobody else recorded is not the same as nobody

    contract(world, world.a2, runs_as="Finance Automation")
    after = case(world, case_id)
    assert after["plan"]["changed"] is True and after["plan"]["approval"]["state"] == "stale"
    assert any("Payroll runner" in change for change in after["plan"]["changes"])
    assert after["plan"]["current_digest"] != after["plan"]["digest"]
    assert err(task(world, case_id, "Its use of Finance Automation removed", "t1")) == (409, "plan_changed")
    assert err(approve(world, case_id)) == (409, "plan_changed")      # the old plan cannot be approved again either
    revised = ok(revise(world, case_id))
    assert revised["plan"]["changed"] is False and revised["plan"]["revision"] == 2
    assert "Payroll runner still working" in [c["label"] for c in revised["checks"]]
    assert err(task(world, case_id, "Its use of Finance Automation removed", "t1")) == (409, "not_approved")
    ok(approve(world, case_id))
    done = ok(task(world, case_id, "Its use of Finance Automation removed", "t1"))
    # Before and after, the account itself is never a target.
    for view in (before, done):
        assert not [c for c in view["checks"]
                    if re.search(r"(disable|delete|turn off) (the account )?finance automation", c["native_action"], re.I)]
    assert "Leave the account itself in place" in by(done, "Its use of Finance Automation removed")["native_action"]


def test_dg05_f03_a_recreated_object_or_another_workspaces_namesake_blocks_the_hand_off(r):
    case_id = approved(r)
    at(r, 120)
    view = case(r, case_id)
    runner = by(view, "Runner on FIN-14 removed")
    assert runner["generation"] == "task-1"
    # The device now reports a task with the same name and a different incarnation. It is not the approved target.
    out = ok(receipts(r, case_id, [{"control": runner["ref"], "source": "Endpoint management", "result": "present",
                                    "generation": "task-2", "occurred_at": view["as_of"]}]))
    changed = by(out["case"], "Runner on FIN-14 removed")
    assert changed["state"] == "changed" and "task-2" in changed["reason"]
    assert err(task(r, case_id, "Runner on FIN-14 removed", "t1")) == (409, "target_changed")
    assert ok(task(r, case_id, "Its schedule removed", "t2"))["handoffs"]      # the rest of the plan is not held up
    removed = ok(receipts(r, case_id, [{"control": runner["ref"], "source": "Endpoint management", "result": "removed",
                                        "generation": "task-2", "occurred_at": view["as_of"]}]))
    assert by(removed["case"], "Runner on FIN-14 removed")["state"] == "changed"   # a reading of another object settles nothing

    # The same name and register key in another workspace are another asset. Nothing crosses.
    other = create(r, OP2, "Other & Co")
    plan(r, other, "Professional")
    roster(r, PEOPLE, W1, OP2)
    assert register(r, SYSTEMS, W1, OP2).status_code == 200
    twin = asset_id(r, "A-1", OP2)
    assert twin != r.a1 and read(r, "/v1/retirements", OP2)["cases"] == []
    assert r.client.get(f"/v1/retirements/{case_id}", headers=auth(OP2)).status_code == 404
    assert err(send(r, f"/v1/retirements/{case_id}/tasks", {"control": "R1", "operation_key": "x"}, OP2))[0] == 404
    assert err(draft(r, "o1", OP2, asset_id=r.a1, decision_owner_id=None))[0] == 404
    assert not events(r, other, "retirement_task")


def test_dg05_f04_a_forbidden_answer_a_partial_page_or_a_stale_reading_claims_no_absence(r):
    case_id = approved(r)
    at(r, 120)
    view = settle(r, case_id, skip=("Its entries in Finance index removed", "Access to Invoices folder removed"))
    index, folder = by(view, "Its entries in Finance index removed"), by(view, "Access to Invoices folder removed")
    now = view["as_of"]
    ok(receipts(r, case_id, [
        {"control": index["ref"], "source": "Search index", "kind": "inventory", "result": "partial",
         "items": SURVIVORS[:300], "occurred_at": now},
        {"control": folder["ref"], "source": folder["authority"], "kind": "unobservable",
         "result": "403 forbidden", "occurred_at": now}]))
    view = case(r, case_id)
    index, folder = by(view, "Its entries in Finance index removed"), by(view, "Access to Invoices folder removed")
    assert index["state"] == "unknown" and "partial" in index["reason"]
    assert index["manifest"]["remaining"] is None                      # nothing is concluded about any entry
    assert folder["state"] == "unknown" and view["decision"] == "incomplete"
    assert view["verdicts"]["coverage"]["state"] == "incomplete"
    assert {"Search index", folder["authority"]} <= set(view["verdicts"]["coverage"]["silent"])
    assert not view["records"]
    # A day later nothing new has come in. What was confirmed is old, and old is not current.
    at(r, 120 + 60 * 25)
    aged = case(r, case_id)
    assert by(aged, "Its schedule removed")["state"] == "stale" and aged["decision"] == "incomplete"


def test_dg05_f05_a_hold_that_arrives_after_approval_stops_that_item_and_nothing_else(r):
    case_id = approved(r)
    ok(task(r, case_id, "Assistant memory decided", "m1"))
    at(r, 30)
    out = ok(receipts(r, case_id, [held(r, case_id), held(r, case_id, "Its entries in Finance index removed")]))
    memory = by(out["case"], "Assistant memory decided")
    assert memory["held"] is True and [h["basis"] for h in out["case"]["holds"]] == ["HOLD-7", "HOLD-7"]
    # The item that was already handed off gets a stop notice. Nothing is sent, and nothing is retried.
    stop = only(n for n in out["case"]["notices"] if n["kind"] == "stop")
    assert "Assistant memory" in stop["text"] and stop["sent"] is False
    assert err(task(r, case_id, "Assistant memory decided", "m2")) == (409, "held")
    assert err(task(r, case_id, "Its entries in Finance index removed", "i1")) == (409, "held")
    ok(task(r, case_id, "Assistant memory decided", "m1", "no_response"))
    assert err(task(r, case_id, "Assistant memory decided", "m3")) == (409, "held")      # a retry is still a dispatch
    # Everything that the hold does not cover goes on, and the asset is not put back in service.
    assert ok(task(r, case_id, "Its schedule removed", "s1"))["handoffs"][-1]["kind"] == "change_request"
    at(r, 120)
    view = case(r, case_id)
    rows = [row for c in view["checks"] if not c["held"] for row in rows_for(c, view["as_of"])]
    rows += [{"control": c["ref"], "source": c["authority"], "result": "held", "occurred_at": view["as_of"]}
             for c in view["checks"] if c["held"]]
    assert ok(receipts(r, case_id, rows))["rejected"] == []
    done = case(r, case_id)
    assert done["decision"] == "retired_with_obligations"
    assert done["verdicts"]["execution"]["state"] == "stopped_in_scope"
    assert done["verdicts"]["data"]["state"] == "retained_under_policy"
    assert [(o["kind"], o["custodian"], o["basis"], o["review_on"]) for o in done["obligations"]] == [
        ("hold", "Records Lead", "HOLD-7", "2027-01-27")] * 2
    # A report that a held item was removed is a problem to raise, never a disposition.
    broken = ok(receipts(r, case_id, [{"control": memory["ref"], "source": "Storage", "result": "removed",
                                       "occurred_at": stamp(r)}]))["case"]
    assert by(broken, "Assistant memory decided")["state"] == "conflict"
    assert broken["decision"] == "reopened" and "hold" in by(broken, "Assistant memory decided")["reason"]


def test_dg05_f06_a_grant_that_is_gone_stays_fenced_until_the_resource_reports_past_the_bound(r):
    case_id = approved(r)
    at(r, 120)
    view = settle(r, case_id, covered=False)
    use = by(view, "Its use of Finance Automation removed")
    assert view["decision"] == "observing" and use["state"] == "waiting"
    assert view["verdicts"]["access"]["state"] == "fenced_pending_verification"
    assert use["waiting_until"] == t(120 + use["residual_minutes"]) and view["records"] == []
    # Time passing proves nothing. Past the bound, with no new reading, it is still not retired.
    at(r, 120 + use["residual_minutes"] + 30)
    later = case(r, case_id)
    assert later["decision"] == "observing" and "Retired" not in later["headline"]
    ok(receipts(r, case_id, [{"control": use["ref"], "source": use["authority"], "result": "detached",
                              "occurred_at": later["as_of"], "covers_through": later["as_of"]}]))
    assert case(r, case_id)["decision"] == "retired_verified_in_scope"


def test_dg05_f07_one_entry_left_of_120_keeps_one_task_open_and_names_only_that_entry(r):
    case_id = approved(r)
    at(r, 120)
    view = settle(r, case_id, skip=("Its entries in Finance index removed",))
    index = by(view, "Its entries in Finance index removed")
    assert index["manifest"]["owned"] == 120 and index["manifest"]["survivors"] == 900
    base = {"control": index["ref"], "source": "Search index", "kind": "inventory", "result": "complete",
            "occurred_at": view["as_of"]}
    out = ok(receipts(r, case_id, [{**base, "items": SURVIVORS + ["K-044"]}]))["case"]
    index = by(out, "Its entries in Finance index removed")
    assert index["state"] == "open" and "119 of 120" in index["reason"]
    assert index["manifest"]["remaining"] == ["K-044"] and index["manifest"]["missing_survivors"] == []
    assert index["manifest"]["survivors_intact"] == 900               # by identifier, not by count
    assert [c["label"] for c in out["checks"] if c["state"] != "verified"] == ["Its entries in Finance index removed"]
    assert out["decision"] == "incomplete" and out["collateral_impact"] == []
    # A status or a count is not a comparison.
    said = ok(receipts(r, case_id, [{"control": index["ref"], "source": "Search index", "result": "removed",
                                     "occurred_at": view["as_of"]}]))
    assert said["case"]["readings"][-1]["counted"] is False
    at(r, 130)
    done = ok(receipts(r, case_id, [{**base, "items": SURVIVORS, "occurred_at": stamp(r)}]))["case"]
    assert done["decision"] == "retired_verified_in_scope"


def test_dg05_f08_a_swap_that_keeps_the_count_fails_the_comparison_and_stops_the_case(r):
    case_id = approved(r)
    at(r, 120)
    view = settle(r, case_id, skip=("Its entries in Finance index removed",))
    index = by(view, "Its entries in Finance index removed")
    swapped = [i for i in SURVIVORS if i != "S-007"] + ["K-044"]
    assert len(swapped) == len(SURVIVORS)
    out = ok(receipts(r, case_id, [{"control": index["ref"], "source": "Search index", "kind": "inventory",
                                    "result": "complete", "items": swapped, "occurred_at": view["as_of"]}]))["case"]
    index = by(out, "Its entries in Finance index removed")
    assert index["state"] == "collateral"
    assert index["manifest"]["missing_survivors"] == ["S-007"] and index["manifest"]["remaining"] == ["K-044"]
    harm = only(out["collateral_impact"])
    assert "Finance index" in harm["text"] and "S-007" in harm["text"]
    assert out["decision"] == "incomplete" and "Stopped" in out["headline"]
    assert [n for n in out["notices"] if n["kind"] == "escalation" and n["sent"] is False]
    # Everything stops until someone has looked: no further change is handed off anywhere in the case.
    assert err(task(r, case_id, "Its schedule removed", "t1")) == (409, "collateral_impact")
    # Payroll failing its own check after a change is the same kind of stop.
    payroll = by(out, "Payroll runner still working")
    failed = ok(receipts(r, case_id, [{"control": payroll["ref"], "source": payroll["authority"], "result": "failed",
                                       "occurred_at": view["as_of"]}]))["case"]
    assert {s["name"]: s["status"] for s in failed["survivors"]} == {"Payroll runner": "failed"}
    assert len(failed["collateral_impact"]) == 2


def test_dg05_f09_an_owner_who_leaves_and_a_device_that_stays_offline_escalate_and_claim_nothing(r):
    ok(accept(r, r.a1, r.cy, "backup"))
    case_id = approved(r)
    at(r, 120)
    view = settle(r, case_id, skip=("Runner on FIN-14 removed",))
    runner = by(view, "Runner on FIN-14 removed")
    ok(receipts(r, case_id, [{"control": runner["ref"], "source": "Endpoint management", "kind": "unobservable",
                              "result": "FIN-14 has not reported since 20 December", "occurred_at": view["as_of"]}]))
    gone = [dict(p, status="departed", end_date="2026-12-27") if p["person_id"] == "P-1" else p for p in PEOPLE]
    roster(r, gone, "2026-12-28T13:00:00Z")
    view = case(r, case_id)
    assert view["decision_owner"]["status"] == "departed" and view["escalated_to"]["name"] == "Cy Okoro"
    assert by(view, "Runner on FIN-14 removed")["state"] == "unknown"
    assert view["decision"] == "incomplete" and view["records"] == []
    assert view["headline"] == "Known paths ended · Runner on FIN-14 removed unknown"
    assert any("Ana Ruiz" in b["reason"] and b["resolver"] == "Cy Okoro" for b in view["blocked_by"])
    assert [n for n in view["notices"] if n["to"] == "Cy Okoro" and n["sent"] is False]
    # With nobody who decides, nothing new is approved. Naming someone on the roster is a revision of the plan.
    ok(receipts(r, case_id, [{"kind": "item", "item": "Export in a mailbox", "result": "export", "source": "Mail",
                              "occurred_at": view["as_of"]}]))
    assert err(approve(r, case_id)) == (409, "no_decision_owner")
    named = ok(revise(r, case_id, decision_owner_id=r.cy))
    assert named["decision_owner"]["name"] == "Cy Okoro" and named["escalated_to"] is None
    assert ok(approve(r, case_id))["plan"]["approval"]["state"] == "current"


def test_dg05_f10_a_restored_entry_reopens_the_case_keeps_the_old_record_and_needs_new_evidence(r):
    case_id = retired(r)
    first = only(case(r, case_id)["records"])
    at(r, 300)
    index = by(case(r, case_id), "Its entries in Finance index removed")
    out = ok(receipts(r, case_id, [{"control": index["ref"], "kind": "restored", "source": "Backup system",
                                    "result": "Restored from last week's backup", "items": ["K-044"],
                                    "occurred_at": stamp(r)}]))["case"]
    assert (out["decision"], out["generation"], out["previous_generations"]) == ("reopened", 2, [1])
    kept = only(out["records"])
    assert kept["validity"] == "superseded" and kept["as_of"] == first["as_of"] and kept["generation"] == 1
    # The restored copy is kept apart, and the list of what was already removed is what gets applied to it.
    suppression = out["suppression"]
    assert suppression["entries"] == 120 and suppression["digest"].startswith("sha256:") and "K-044" in suppression["back"]
    assert "apart" in suppression["text"]
    assert all(c["state"] != "verified" for c in out["checks"])        # earlier readings belong to the earlier record
    assert out["plan"]["approval"]["state"] == "stale"
    assert err(task(r, case_id, "Its entries in Finance index removed", "again")) == (409, "not_approved")
    ok(approve(r, case_id))
    at(r, 330)
    again = settle(r, case_id)
    assert (again["decision"], again["generation"]) == ("retired_verified_in_scope", 2)
    assert [(x["generation"], x["validity"]) for x in again["records"]] == [(1, "superseded"), (2, "current")]


def test_dg05_f11_an_attestation_names_what_it_excludes_and_never_stands_in_for_a_machine_reading(r):
    case_id = approved(r)
    at(r, 120)
    view = settle(r, case_id, skip=("Its schedule removed", "Assistant memory decided"))
    schedule, memory = by(view, "Its schedule removed"), by(view, "Assistant memory decided")
    now = view["as_of"]
    sworn = {"evidence": "attestation", "attested_by": "Cy Okoro, IT lead", "occurred_at": now}
    out = ok(receipts(r, case_id, [
        {**sworn, "control": memory["ref"], "source": "Records Lead", "result": "transferred"},
        {**sworn, "control": schedule["ref"], "source": "Scheduler", "result": "removed",
         "excludes": "Schedules on the old server"}]))
    assert out["rejected"] == [{"row": 1, "reason": "incomplete_attestation"}]
    # A complete attestation is kept and shown. A check that needs a machine reading is not satisfied by it.
    counted = out["case"]["readings"][-1]
    assert counted["counted"] is False and "attestation" in counted["why"]
    assert by(out["case"], "Its schedule removed")["state"] == "open" and schedule["evidence_policy"] == "machine"
    # For what happens to its data, policy accepts a complete attestation, and the result says that is what it is.
    assert memory["evidence_policy"] == "machine_or_attestation"
    done = ok(receipts(r, case_id, [
        {**sworn, "control": memory["ref"], "source": "Records Lead", "result": "transferred",
         "excludes": "Copies in backups"},
        {"control": memory["ref"], "kind": "transfer", "source": "Records Lead", "custodian": "Records Lead",
         "basis": "Finance records policy 4", "until": "2027-03-01", "result": "Custody accepted", "occurred_at": now},
        {"control": schedule["ref"], "source": "Scheduler", "result": "removed", "occurred_at": now}]))["case"]
    memory = by(done, "Assistant memory decided")
    assert (memory["state"], memory["disposition"], memory["evidence_class"]) == ("verified", "transferred", "attestation")
    receipt = only(x for x in done["readings"] if x["evidence"] == "attestation" and x["counted"])
    assert "Copies in backups" in receipt["proves"] and "independent" in receipt["does_not_prove"].lower()
    assert done["decision"] == "retired_with_obligations"
    assert only(done["obligations"])["kind"] == "transfer"
    assert only(done["records"])["attested_checks"] == 1               # the record says how much of it is attested


def test_dg05_f12_new_activity_after_sign_off_opens_a_linked_generation_and_keeps_the_signed_record(r):
    case_id = retired(r)
    signed = ok(send(r, f"/v1/retirements/{case_id}/closure",
                     {"expected_revision": case(r, case_id, REV)["revision"], "note": "Checked with finance"}, REV))
    assert signed["decision"] == "closed" and only(signed["records"])["signed_by"] == REV
    # An old event that arrives late is judged by when it happened: before retirement, it reopens nothing.
    at(r, 400)
    late = ok(receipts(r, case_id, [
        {"kind": "succeeded", "source": "Audit log", "result": "Posted an invoice", "attributed": "yes",
         "occurred_at": t(60)},
        {"kind": "succeeded", "source": "Audit log", "result": "Sign-in as Finance Automation", "attributed": "no",
         "occurred_at": t(390)},
        {"kind": "denied", "source": "Audit log", "result": "Sign-in refused", "attributed": "yes",
         "occurred_at": t(395)}]))["case"]
    assert late["decision"] == "closed" and late["generation"] == 1
    assert len(late["activity"]["before_retirement"]) == 1 and len(late["activity"]["denied"]) == 1
    assert any("cannot be tied to this system" in line for line in late["investigate"])  # the shared account is not the assistant

    out = ok(receipts(r, case_id, [{"kind": "succeeded", "source": "Audit log", "result": "Posted an invoice",
                                    "attributed": "yes", "occurred_at": t(399)}]))["case"]
    assert (out["decision"], out["generation"], out["previous_generations"]) == ("reopened", 2, [1])
    assert out["headline"] == "Activity returned after retirement. We reopened DG-1042 and preserved the earlier record."
    kept = only(out["records"])
    assert kept["validity"] == "superseded" and kept["signed_by"] == REV and kept["generation"] == 1
    alert = only(n for n in out["notices"] if n["kind"] == "alert")
    assert alert["to"] == "Ana Ruiz" and alert["sent"] is False
    assert out["plan"]["approval"]["state"] == "stale" and len(out["activity"]["after_retirement"]) == 1
    note = only(n for n in today(r)["retirements"] if n["id"] == case_id)
    assert note["state"] == "reopened" and "DG-1042" in note["title"]


# --- holds, what remains, and how a case ends ------------------------------------------------------------------

def test_dg05_two_holds_on_one_item_and_what_is_known_about_each(r):
    case_id = approved(r)
    memory = by(case(r, case_id), "Assistant memory decided")
    second = held(r, case_id, source="Records", custodian="Records Lead", basis="RET-2", until="2027-02-10")
    out = ok(receipts(r, case_id, [held(r, case_id), second]))["case"]
    assert [(h["basis"], h["applied"]) for h in out["holds"]] == [("HOLD-7", "requested"), ("RET-2", "requested")]
    at(r, 120)
    view = settle(r, case_id, data="held")
    assert view["decision"] == "retired_with_obligations"
    assert {h["applied"] for h in view["holds"]} == {"confirmed"}      # the store itself reports it held
    release = {"control": memory["ref"], "kind": "hold_released", "result": "Matter closed", "occurred_at": view["as_of"]}
    # Only whoever placed a hold can lift it, and lifting one leaves the other in place.
    wrong = ok(receipts(r, case_id, [{**release, "source": "Help desk", "basis": "HOLD-7"}]))
    assert wrong["case"]["readings"][-1]["counted"] is False and len(wrong["case"]["holds"]) == 2
    one = ok(receipts(r, case_id, [{**release, "source": "Legal", "basis": "HOLD-7"}]))["case"]
    assert [h["basis"] for h in one["holds"]] == ["RET-2"] and one["decision"] == "retired_with_obligations"
    assert by(one, "Assistant memory decided")["held"] is True
    assert err(task(r, case_id, "Assistant memory decided", "m1")) == (409, "held")
    # With the last hold lifted the item needs a fresh decision. Nothing is removed because a hold ended.
    none = ok(receipts(r, case_id, [{**release, "source": "Records", "basis": "RET-2"}]))["case"]
    memory = by(none, "Assistant memory decided")
    assert none["holds"] == [] and memory["held"] is False and memory["state"] == "open"
    assert "decision" in memory["reason"] and none["handoffs"] == view["handoffs"]
    # A hold with no review date still protects the item. It just is not a settled obligation.
    bare = ok(receipts(r, case_id, [held(r, case_id, basis=None, until=None)]))["case"]
    assert by(bare, "Assistant memory decided")["held"] is True and bare["holds"][0]["complete"] is False
    assert by(bare, "Assistant memory decided")["state"] == "open"


def test_dg05_what_remains_has_a_custodian_and_a_date_and_a_missed_date_escalates(r):
    case_id = approved(r)
    ok(receipts(r, case_id, [{"kind": "item", "item": "Backup of its memory", "result": "backup",
                              "source": "Backup system", "occurred_at": stamp(r)}]))
    ok(approve(r, case_id))
    at(r, 120)
    view = settle(r, case_id, skip=("Backup of its memory decided",))
    backup = by(view, "Backup of its memory decided")
    base = {"control": backup["ref"], "source": "Backup system", "occurred_at": view["as_of"]}
    ok(receipts(r, case_id, [{**base, "result": "recoverable"}]))
    assert case(r, case_id)["decision"] == "incomplete"               # recoverable, with nobody named and no date
    out = ok(receipts(r, case_id, [{**base, "kind": "residual", "custodian": "Backup administrator",
                                    "until": "2027-01-16", "result": "Ages out of the backup set"}]))["case"]
    assert out["decision"] == "retired_with_obligations"
    assert out["summary"] == "The agent can no longer operate within the checked scope. One recoverable backup remains."
    assert out["headline"] == "Retired · confirmed for the checks in its plan · 1 item remains"
    left = only(out["obligations"])
    assert (left["kind"], left["custodian"], left["review_on"], left["overdue"]) == (
        "recoverable", "Backup administrator", "2027-01-16", False)
    record = only(out["records"])
    assert record["obligations"] == 1 and "not erasure" in record["statement"]
    # It cannot be signed off as finished while something remains.
    refused = send(r, f"/v1/retirements/{case_id}/closure",
                   {"expected_revision": case(r, case_id, REV)["revision"], "note": "Done"}, REV)
    assert err(refused) == (409, "obligations_open")
    # The date passes. Nothing is assumed gone and nothing is accepted by default: it is escalated.
    at(r, 60 * 24 * 21)
    overdue = case(r, case_id)
    left = only(overdue["obligations"])
    assert left["overdue"] is True and left["escalated_to"] == "Ana Ruiz"
    assert overdue["decision"] == "retired_with_obligations" and by(overdue, "Backup of its memory decided")["disposition"] == "recoverable"
    note = only(n for n in today(r)["retirements"] if n["id"] == case_id)
    assert note["state"] == "obligation_overdue"


def test_dg05_sign_off_is_someone_elses_and_a_case_that_was_handed_off_cannot_just_be_cancelled(r):
    case_id = retired(r)
    view = case(r, case_id)
    body = {"expected_revision": view["revision"], "note": "Checked with finance"}
    assert err(send(r, f"/v1/retirements/{case_id}/closure", body)) == (403, "forbidden")
    closed = ok(send(r, f"/v1/retirements/{case_id}/closure", body, REV))
    assert closed["decision"] == "closed" and closed["headline"].startswith("Closed")
    assert "sign" not in closed["offers"] and closed["certificate_issued"] is False
    # A second asset: cancelled before anything was handed off, and not after.
    other = ok(draft(r, "r2", asset_id=r.a2, decision_owner_id=r.cy))
    gone = ok(send(r, f"/v1/retirements/{other['id']}/cancellation",
                   {"expected_revision": other["revision"], "note": "Keeping it after all"}))
    assert gone["decision"] == "cancelled"
    again = approved(r, "r3", declared=False, asset_id=r.a2, decision_owner_id=r.cy)
    ok(task(r, again, "Its use of Finance Automation removed", "t1"))
    stop = send(r, f"/v1/retirements/{again}/cancellation",
                {"expected_revision": case(r, again)["revision"], "note": "Changed our mind"})
    assert err(stop) == (409, "changes_made")                          # nothing is put back automatically


def test_dg05_an_open_retirement_freezes_new_access_for_that_asset(r):
    request = ok(propose(r, "k1"))
    ok(submit(r, request["id"]))
    case_id = approved(r)
    body = {"expected_revision": read(r, f"/v1/access-requests/{request['id']}", REV)["revision"], "decision": "approve"}
    assert err(send(r, f"/v1/access-requests/{request['id']}/decision", body, REV)) == (409, "retiring")
    frozen = only(case(r, case_id)["frozen_requests"])
    assert frozen["id"] == request["id"] and "cancel" in frozen["next_step"].lower()


# --- plans, interfaces, isolation ---------------------------------------------------------------------------------

def test_dg05_manual_evidence_below_professional_is_never_called_verified(r):
    plan(r, r.ws, "Essentials")
    case_id = approved(r)
    at(r, 120)
    view = settle(r, case_id)
    assert view["decision"] == "checklist_complete" and view["records"] == []
    assert view["headline"] == "Retirement checklist · 11 of 11 reported · not independently verified"
    assert {c["state"] for c in view["checks"]} == {"reported"} and view["verification"]["in_plan"] is False
    assert "Professional" in view["verification"]["note"]
    # What is wrong and what remains is shown on every plan.
    payroll = by(view, "Payroll runner still working")
    failed = ok(receipts(r, case_id, [{"control": payroll["ref"], "source": payroll["authority"], "result": "failed",
                                       "occurred_at": view["as_of"]}]))["case"]
    assert failed["collateral_impact"] and "Stopped" in failed["headline"]

    # Free keeps one retirement checklist at a time. The second is refused and the first stays readable.
    plan(r, r.ws, "Free")
    refused = draft(r, "r2", asset_id=r.a2, decision_owner_id=r.cy)
    assert err(refused) == (409, "limit_exceeded")
    assert refused.json()["limit"]["name"] == "open_cases"
    assert case(r, case_id)["checks"] and read(r, f"/v1/assets/{r.a2}/retirement-preview")["required_checks"]


def test_dg05_a_plan_change_keeps_the_record_and_what_remains(r):
    case_id = approved(r)
    at(r, 120)
    ok(receipts(r, case_id, [held(r, case_id)]))
    view = settle(r, case_id, data="held")
    assert view["decision"] == "retired_with_obligations" and only(view["records"])["validity"] == "current"
    plan(r, r.ws, "Free")
    down = case(r, case_id)
    assert down["records"] == view["records"] and down["obligations"] == view["obligations"]
    assert down["holds"] == view["holds"] and down["decision"] == "retired_with_obligations"
    assert down["verification"]["in_plan"] is False and "Professional" in down["verification"]["note"]
    assert err(task(r, case_id, "Assistant memory decided", "m1")) == (409, "held")   # the hold still holds
    # Activity that returns is reported on any plan, and the earlier record is superseded, not removed.
    at(r, 200)
    back = ok(receipts(r, case_id, [{"kind": "succeeded", "source": "Audit log", "result": "Posted an invoice",
                                     "attributed": "yes", "occurred_at": stamp(r)}]))["case"]
    assert back["decision"] == "reopened" and only(back["records"])["validity"] == "superseded"


def test_dg05_the_preview_and_the_case_read_the_same_over_mcp_and_nothing_there_writes(r):
    case_id = approved(r)
    at(r, 120)
    settle(r, case_id, skip=("Runner on FIN-14 removed", "Its entries in Finance index removed"))
    listed, results = mcp(r, OP, [("retirement_preview", {"asset_id": r.a1}), ("case_status", {"case_id": case_id})])
    assert {"retirement_preview", "case_status"} <= set(listed)
    assert not [name for name in listed if name.startswith("retirement_") and name != "retirement_preview"]
    assert all(not result.isError for result in results)
    over_rest, over_mcp = case(r, case_id), results[1].structuredContent
    for key in ("decision", "headline", "summary", "generation", "verdicts", "checks", "blocked_by", "obligations",
                "plan", "status_report"):
        assert over_mcp[key] == over_rest[key], key
    assert results[0].structuredContent["plan_digest"] == read(r, f"/v1/assets/{r.a1}/retirement-preview")["plan_digest"]
    assert over_rest["summary"] == ("9 of 11 checks confirmed. Its entries in Finance index removed and Runner on "
                                    "FIN-14 removed still need a current report.")
    report = over_rest["status_report"]
    for part in ("CONFIRMED", "STILL OPEN", "WHAT REMAINS", "NEXT: ", "Execution:", "Access:", "Data:", "Coverage:"):
        assert part in report, part
    # The tools exist on Professional and not below it, and no MCP tool drafts, approves or signs a retirement.
    names = {o.name: o for o in OPERATIONS}
    assert names["retirement_preview"].method == names["case_status"].method == "GET"
    assert {"retirement_preview", "case_status"} <= set(CASE_TOOLS) <= set(MCP_TOOLS)
    assert not [n for n in MCP_TOOLS if re.search(r"retirement_(request|decide|task|readings|sign|cancel|revise)", n)]
    plan(r, r.ws, "Essentials")
    below, _ = mcp(r, OP, [])
    assert "retirement_preview" not in below and "case_status" not in below
    assert case(r, case_id)["checks"]                                  # still readable in the console and over REST


def test_dg05_another_workspace_and_another_role_reach_none_of_it(r):
    case_id = approved(r)
    create(r, OP2, "Other & Co")
    assert r.client.get(f"/v1/assets/{r.a1}/retirement-preview", headers=auth(OP2)).status_code == 404
    for path in ("revision", "approval", "tasks", "readings", "closure", "cancellation"):
        assert err(send(r, f"/v1/retirements/{case_id}/{path}", {}, OP2))[0] in (400, 403, 404)
        assert r.client.post(f"/v1/retirements/{case_id}/{path}", json={}, headers=auth(OP2)).status_code != 200
    # A reviewer reads, approves and signs. Only a technician drafts, hands off and imports.
    assert err(receipts(r, case_id, [], REV)) == (403, "forbidden")
    assert err(draft(r, "x1", REV, asset_id=r.a2)) == (403, "forbidden")
    assert err(send(r, f"/v1/retirements/{case_id}/tasks", {"control": "R1", "operation_key": "t"}, REV)) == (403, "forbidden")
    for sample in ("acct-tech", "north-tech"):
        assert err(draft(r, "s1", sample))[0] == 403
    assert read(r, "/v1/retirements", REV)["cases"][0]["id"] == case_id


def test_dg05_reads_write_nothing_and_the_card_and_today_point_at_the_case(r):
    card = read(r, f"/v1/assets/{r.a1}")
    retire = only(a for a in card["actions"] if a["action"] == "retire")
    assert retire["status"] == "available" and card["retirement"] is None
    case_id = retired(r)
    before = len(events(r, r.ws))
    for path in ("/v1/retirements", f"/v1/retirements/{case_id}", f"/v1/assets/{r.a1}/retirement-preview",
                 "/v1/findings", f"/v1/assets/{r.a1}"):
        read(r, path)
    assert len(events(r, r.ws)) == before
    card = read(r, f"/v1/assets/{r.a1}")
    assert card["retirement"]["id"] == case_id and card["retirement"]["headline"].startswith("Retired")
    row = only(read(r, "/v1/retirements")["cases"])
    assert (row["number"], row["decision"], row["console"]) == ("DG-1042", "retired_verified_in_scope",
                                                               f"/#/retirement/{case_id}")
    note = only(n for n in today(r)["retirements"] if n["id"] == case_id)
    assert note["state"] == "retired" and note["next_step"]
    assert read(r, f"/v1/assets/{r.a1}", REV)["retirement"]["id"] == case_id
    # Destroy is named with its reason. On this plan it is not offered: planning one is Premium (DG-06).
    destroy = only(a for a in card["actions"] if a["action"] == "destroy")
    assert destroy["status"] == "plan_required" and destroy["available"] is False


def test_dg05_a_providers_confirmation_says_what_it_did_and_is_not_a_reading_of_the_result(r):
    # Three classes of evidence, kept apart. A provider's confirmation settles nothing that takes a reading of the
    # result. Where it is accepted, the receipt says what it shows and what it does not.
    case_id = approved(r)
    view = case(r, case_id)
    schedule, memory = by(view, "Its schedule removed"), by(view, "Assistant memory decided")
    now = view["as_of"]
    assert ok(receipts(r, case_id, [
        {"control": schedule["ref"], "source": schedule["authority"], "result": "removed", "occurred_at": now,
         "evidence": "confirmation", "operation": "op-41"},
        {"control": memory["ref"], "source": memory["authority"], "result": "removed", "occurred_at": now,
         "evidence": "confirmation", "operation": "op-77"}]))["rejected"] == []
    view = case(r, case_id)
    assert by(view, "Its schedule removed")["state"] == "open"
    refused = only(x for x in view["readings"] if x["check"] == schedule["ref"])
    assert refused["counted"] is False and "report of the result" in refused["why"]
    settled = by(view, "Assistant memory decided")
    assert settled["state"] == "verified" and settled["evidence_class"] == "confirmation"
    taken = only(x for x in view["readings"] if x["check"] == memory["ref"] and x["kind"] == "state")
    assert "op-77" in taken["proves"] and "backups" in taken["does_not_prove"]
    bad = receipts(r, case_id, [{"control": schedule["ref"], "source": schedule["authority"], "result": "removed",
                                 "occurred_at": now, "evidence": "hearsay"}])
    assert ok(bad)["rejected"] == [{"row": 1, "reason": "unknown_evidence_class"}]


def test_dg05_a_case_and_a_receipt_never_carry_a_credential_and_no_event_holds_one(r):
    canary = "ZQ-CANARY-1234567890"
    assert err(draft(r, reason=f"password={canary}")) == (400, "invalid_request")
    case_id = approved(r)
    schedule = by(case(r, case_id), "Its schedule removed")
    before = len(events(r, r.ws))
    leaked = receipts(r, case_id, [{"control": schedule["ref"], "source": schedule["authority"],
                                    "result": f"removed, password={canary}", "occurred_at": stamp(r)}])
    assert err(leaked) == (400, "invalid_request")
    assert len(events(r, r.ws)) == before                         # nothing of it was kept
    assert canary not in str([e.payload for e in events(r, r.ws)])
    assert canary not in case(r, case_id)["status_report"]


SAMPLES = Path(__file__).resolve().parents[1] / "samples"
COLUMNS = {"check": "control", "source": "source", "kind": "kind", "result": "result", "occurred at": "occurred_at",
           "covers through": "covers_through", "until": "until", "item": "item", "attributed": "attributed",
           "custodian": "custodian", "basis": "basis"}


def sample(name: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO((SAMPLES / name).read_text(encoding="utf-8"))))


def from_file(name: str) -> tuple[str, list[dict]]:
    """A sample file as the console sends it: its named columns, empty cells left out, the latest collection time."""
    rows = sample(name)
    sent = [{COLUMNS[k.lower()]: v for k, v in row.items() if k.lower() in COLUMNS and v != ""} for row in rows]
    return max(row["Collected at"] for row in rows), sent


def test_dg05_the_readme_walkthrough_runs_on_the_sample_files_from_quarantine_to_a_recurrence(w):
    # The workspace the README builds: the staff roster, the register and the third access export, the
    # Professional sample plan, a reviewer, and the contract answers for Invoice matcher.
    w.ws = create(w)
    plan(w, w.ws, "Professional")
    accounts.grant(w.store, w.ws, REV, "reviewer", actor="fixture", now=w.clock())
    people = [{"person_id": p["Employee ID"], "name": p["Name"], "status": p["Status"], "team": p["Department"],
               **({"end_date": p["Last day"]} if p["Last day"] else {})} for p in sample("workspace-4-staff-roster.csv")]
    assets = [{"asset_key": a["Asset key"], "name": a["Name"], "type": a["Type"], "purpose": a["Purpose"],
               "status": a["Status"], **({"owner_id": a["Owner ID"], "owner": a["Owner"]} if a["Owner ID"] else {})}
              for a in sample("workspace-5-asset-register.csv")]
    grants = [{"asset_key": g["Asset key"], "resource": g["Resource"], "operation": g["Operation"],
               "resource_name": g["Resource name"], "resource_type": g["Resource type"]}
              for g in sample("workspace-9-access-week-3.csv")]
    for source, layout, when, rows in (("roster", "roster", "2026-12-27T00:00:00Z", people),
                                       ("register", "asset_register", "2026-12-28T12:00:00Z", assets),
                                       ("access", "access_grants", "2026-12-26T00:00:00Z", grants)):
        ok(send(w, "/v1/imports", {"source": source, "format": layout, "collected_at": when, "rows": rows}))
    w.a1, w.ana = asset_id(w, "A-1"), person_id(w, "P-1")
    contract(w, w.a1, starts="schedule", runs_as="Finance Automation", verifier_id=person_id(w, "P-3"))

    # Quarantine first, with the two readings files (DG-04).
    quarantine = q_opened(w, "q1", review_on=None)
    collected, rows = from_file("workspace-10-quarantine-readings-1.csv")
    assert ok(q_readings(w, quarantine, rows, collected=collected))["rejected"] == []
    assert q_case(w, quarantine)["headline"].startswith("Partly out of service · 5 of 7")
    at(w, 70)                                                    # the server started again at 15:10
    collected, rows = from_file("workspace-11-quarantine-readings-2.csv")
    assert ok(q_readings(w, quarantine, rows, collected=collected))["rejected"] == []
    assert q_case(w, quarantine)["headline"].startswith("Out of service · confirmed for the checks in its plan")

    # The retirement preview says what the quarantine case keeps. The first file declares exactly that.
    preview = read(w, f"/v1/assets/{w.a1}/retirement-preview")
    assert len(preview["required_checks"]) == 7
    assert [k["item"] for k in preview["recorded_in_quarantine"]] == [
        "Invoice run history", "Backup copy of its configuration"]
    made = ok(draft(w))
    assert made["number"] == "DG-1043"
    collected, rows = from_file("workspace-12-retirement-declared.csv")
    assert ok(receipts(w, made["id"], rows, collected=collected))["rejected"] == []
    declared = case(w, made["id"])
    assert [c["label"] for c in declared["checks"]][7:] == [
        "Invoice run history decided", "Backup copy of its configuration decided"]
    assert made["recorded_in_quarantine"] and declared["recorded_in_quarantine"] == []     # declared, so no longer a reminder
    ok(approve(w, made["id"]))
    collected, rows = from_file("workspace-13-retirement-receipts-1.csv")
    assert ok(receipts(w, made["id"], rows, collected=collected))["rejected"] == []
    assert case(w, made["id"])["headline"] == "Retirement incomplete · 5 of 9 confirmed"

    at(w, 150)                                                   # started again at 16:30
    collected, rows = from_file("workspace-14-retirement-receipts-2.csv")
    assert ok(receipts(w, made["id"], rows, collected=collected))["rejected"] == []
    view = case(w, made["id"])
    assert view["headline"] == "Retired · confirmed for the checks in its plan · 2 items remain"
    assert view["summary"] == ("The agent can no longer operate within the checked scope. One held item and one "
                               "recoverable backup remain.")
    assert [(o["item"], o["kind"], o["custodian"], o["review_on"]) for o in view["obligations"]] == [
        ("Invoice run history", "hold", "Records authority", "2027-03-15"),
        ("Backup copy of its configuration", "recoverable", "Backup administrator", "2027-01-16")]
    assert only(view["records"])["kind"] == "retirement_evidence_record" and view["certificate_issued"] is False

    at(w, 240)                                                   # started again at 18:00
    collected, rows = from_file("workspace-15-retirement-activity.csv")
    assert ok(receipts(w, made["id"], rows, collected=collected))["rejected"] == []
    view = case(w, made["id"])
    assert view["decision"] == "reopened" and view["generation"] == 2
    assert view["headline"] == ("Activity returned after retirement. We reopened DG-1043 and preserved the earlier "
                                "record.")
    assert only(view["records"])["validity"] == "superseded"


def test_dg05_what_a_quarantine_case_keeps_is_shown_before_retirement_so_it_is_declared_not_forgotten(r):
    # Quarantine comes first in the kit. A hold or a recoverable copy recorded there is not a retirement check
    # until someone declares it on the retirement case, so the preview and the case say what is on record.
    assert read(r, f"/v1/assets/{r.a1}/retirement-preview")["recorded_in_quarantine"] == []
    quarantine = q_opened(r, "q1")
    ok(q_readings(r, quarantine, [
        {"source": "Records custodian", "kind": "hold", "item": "Agent memory and transcripts",
         "result": "Kept for the year-end review", "occurred_at": stamp(r), "until": "2027-03-31"},
        {"source": "Backup system", "kind": "residual", "item": "Backup copy of its configuration",
         "result": "recoverable until the backup expires", "occurred_at": stamp(r), "until": "2027-01-16"}]))
    number = q_case(r, quarantine)["number"]
    preview = read(r, f"/v1/assets/{r.a1}/retirement-preview")
    assert preview["quarantine"]["number"] == number
    assert [(k["case"], k["item"], k["kind"]) for k in preview["recorded_in_quarantine"]] == [
        (number, "Agent memory and transcripts", "hold"), (number, "Backup copy of its configuration", "recoverable")]
    made = ok(draft(r))
    assert made["number"] != number                              # one sequence of case numbers, never reused
    assert [k["item"] for k in made["recorded_in_quarantine"]] == [
        "Agent memory and transcripts", "Backup copy of its configuration"]
    # Seeing it is not declaring it: the plan has no check for either until a person adds one.
    assert not [c for c in made["checks"] if "transcripts" in c["label"] or "Backup copy" in c["label"]]
    _, (over_mcp,) = mcp(r, OP, [("retirement_preview", {"asset_id": r.a1})])
    assert over_mcp.structuredContent["recorded_in_quarantine"] == preview["recorded_in_quarantine"]


# --- the console ---------------------------------------------------------------------------------------------------

def test_dg05_console_a_retirement_is_previewed_approved_by_someone_else_and_read_from_receipts(browser):
    seen = browser["dg05"]
    assert seen["console_errors"] == [] and seen["dead_controls"] == []
    assert seen["primary_actions"] and not [a for a in seen["primary_actions"] if re.search("destroy", a, re.I)]
    assert seen["preview"]["panels"] == ["Ends for good", "Left behind, to decide", "Other services affected",
                                         "Cannot verify yet"]
    assert seen["draft"]["decision"] == "Draft" and seen["draft"]["task_controls"] == 0
    assert seen["technician_cannot_approve"] is True
    assert seen["reviewer"]["approve_offered"] is True and seen["reviewer"]["task_controls"] == 0
    assert seen["approved"]["task_controls"] == seen["approved"]["checks"] > 0
    assert seen["handoff"]["headline"].startswith("Retirement incomplete")
    partial = seen["partial"]
    assert partial["headline"].startswith("Retirement incomplete") and partial["still_open"]
    assert [v.split(":")[0] for v in partial["verdicts"]] == ["Execution", "Access", "Data", "Coverage"]
    assert not [b for b in partial["badges"] if re.fullmatch("Retired|Verified", b)]
    done = seen["retired"]
    assert done["headline"].startswith("Retired · confirmed for the checks in its plan") and done["record"] is True
    assert done["remains"] and "recoverable" in done["remains"][0].lower()
    assert seen["hostile"] == {"injected_elements": 0, "script_ran": False}
    assert seen["today"] and seen["passport"] and seen["requests"]
    assert seen["requests_elsewhere"] == []
    assert sorted(set(seen["writes"])) == sorted(set(seen["allowed_writes"]) & set(seen["writes"]))


def test_dg05_console_a_sample_sign_in_reads_the_preview_and_is_offered_no_control(browser):
    seen = browser["dg05"]["sample"]
    assert seen["panels"] == 4 and seen["buttons"] == [] and seen["posts"] == 0
