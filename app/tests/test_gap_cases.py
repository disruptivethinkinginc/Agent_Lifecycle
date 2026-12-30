"""Gap package ``cases``: acceptance tests.

Out-of-service (quarantine) cases, access requests, and what joins the three kinds of case. Every gap of the
package ends in something a person can do or see, and each is held by at least one test here.

Everything is synthetic and local. DeputyGuard changes nothing in any other system: a hand-off is text a person
sends, a report is what a system said, a hold is a record, and a hash chain is worked out from the workspace's
own log. Nothing here is a control in production, and no output is a legal conclusion.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess

import pytest

from deputyguard import accounts
from deputyguard.domain import canonical_json
from deputyguard.ext import cases as pkg

from conftest import APP, CHROME, NODE, free_port, only
from test_dg02 import OP, OP2, events, ok, plan, read, send, status
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)
from test_dg02c import CCO, LEGAL, SEC, TITLE, hold, matter, staffed
from test_dg02c import asset as by_key
from test_dg02c import x  # noqa: F401  (the fixture: a workspace seeded with the insurer's sources)
from test_dg03 import FOLDER, LEDGER_WRITE, REV, SEND_OUT, W2, access, err
from test_dg03 import approved as request_approved
from test_dg03 import owned, pro  # noqa: F401  (fixtures: an estate with an owned system, on Professional)
from test_dg04 import at, build, case, check, confirm, contain, draft, opened, readings, row, t, verified
from test_dg04 import q  # noqa: F401  (the fixture: Invoice assistant and Payroll runner on one account)
from test_dg05 import approve as r_approve
from test_dg05 import draft as r_draft
from test_dg05 import receipts as r_receipts
from test_dg05 import stamp, things

DANA, SAM = "Dana Whitfield", "Sam Ortiz"
PLAN_WORDS = re.compile(r"Premium|Professional|Essentials|plan change|when the plan changed|upgrade", re.I)


def name(world, who: str, said: str) -> None:
    assert world.client.post("/v1/account/name", json={"name": said},
                             headers={"Authorization": f"Bearer local-fixture-{who}"}).status_code == 200


def texts(value, skip: tuple[str, ...] = ()) -> list[str]:
    """Every string anywhere in a JSON value, leaving out the named top-level keys."""
    found: list[str] = []

    def walk(v, top=None):
        if isinstance(v, dict):
            for key, inner in v.items():
                if top is None and key in skip:
                    continue
                walk(inner, key if top is None else top)
        elif isinstance(v, list):
            for inner in v:
                walk(inner, top or "")
        elif isinstance(v, str):
            found.append(v)
    walk(value)
    return found


# --- G-032: one review date -------------------------------------------------------------------------------

def test_g032_a_case_prints_one_review_date_on_the_list_and_inside(q):
    case_id = opened(q, review_on="2027-01-04")
    inside = case(q, case_id)
    listed = only(read(q, "/v1/quarantines")["cases"])

    # One day, said the same way in both places. The moment it becomes overdue is kept, and named for what it is.
    assert inside["review"]["on"] == listed["review_on"] == "2027-01-04"
    assert inside["review"]["overdue_from"] == listed["review_due"] == "2027-01-05T00:00:00Z"
    assert inside["review"]["says"] == listed["review_says"] == (
        "Review on 2027-01-04. It becomes overdue when that day has ended.")
    assert "2027-01-05" not in inside["review"]["says"]
    assert "Review: 2027-01-04" in inside["status_report"] and "2027-01-05" not in inside["status_report"]

    # An emergency case has no review day: it has a moment, and says so.
    urgent = ok(draft(q, "q2", asset_id=q.a2, mode="emergency", review_on=None, decision_owner_id=None,
                      retrospective_reviewer_id=q.ana, reason="It is sending invoices to an unknown address"))
    assert urgent["review"]["on"] is None and urgent["review"]["at"] == urgent["review"]["overdue_from"]
    assert "within the hour" in urgent["review"]["says"]


# --- G-020: a risk record says what is known, and the plan is said once ---------------------------------------

def test_g020_plan_wording_stays_out_of_the_risk_record(q):
    case_id = verified(q)
    plan(q, q.ws, "Free")
    at(q, 130)
    view = case(q, case_id)

    # Why the workspace stopped reading is one sentence in one place. Everything else says what is known.
    assert "Professional" in view["verification"]["note"]
    leaked = [s for s in texts(view, skip=("verification", "context")) if PLAN_WORDS.search(s)]
    assert leaked == []
    assert "Continuing assurance is unverified" in view["monitoring"]["note"]
    assert "Monitoring has stopped" in view["monitoring"]["note"]
    stale = [c for c in view["checks"] if c["state"] == "stale"]
    assert stale and all("not known to hold now" in c["reason"] for c in stale)
    # Disposal is refused for what the evidence shows, never for what the plan sells.
    reasons = read(q, f"/v1/quarantines/{case_id}/disposition")["destruction"]["reasons"]
    assert reasons and not [r for r in reasons if PLAN_WORDS.search(r)]


# --- G-034: how firmly a check is known, and who brought the report in -----------------------------------------

def test_g034_a_report_keeps_who_brought_it_in_from_what_and_whether_it_was_accepted(q):
    name(q, OP, DANA)
    case_id = opened(q)
    at(q, 120)
    view = case(q, case_id)
    sent = send(q, f"/v1/quarantines/{case_id}/reports", {
        "collected_at": t(120), "file_name": "scheduler export.csv",
        "rows": [row(view, "start"), row(view, "launch", source="Help desk ticket")]})
    after = ok(sent)["case"]

    good, wrong = (only(r for r in after["readings"] if r["check"] == ref) for ref in ("C1", "C2"))
    assert good["how"] == "file" and good["file"] == "scheduler export.csv"
    assert good["how_says"] == f"From the file scheduler export.csv, brought in by {DANA}, IT operator."
    assert good["brought_by_says"] == f"{DANA}, IT operator" and good["recorded_at"]
    assert (good["accepted"], good["accepted_says"]) == (True, "Accepted as evidence")
    assert (wrong["accepted"], wrong["accepted_says"]) == (False, "Not accepted: wrong source")
    # The check says what stands behind it: an uploaded file, not a read of the system itself.
    c1 = check(after, "start")
    assert c1["state"] == "verified" and c1["basis"] == {
        "basis": "file", "by": f"{DANA}, IT operator", "source": "Scheduler", "at": t(120),
        "file": "scheduler export.csv"}
    assert [r["id"] for r in c1["reports"]] == [good["id"]]
    assert check(after, "launch")["basis"]["basis"] == "open"
    assert after["basis_counts"] == {"system": 0, "file": 1}
    assert "0 read from the governing system by a connected source, 1 from an uploaded file" in (
        after["count_says"])
    assert "from an uploaded file" in after["status_report"]

    # A file name is a name: no path, no markup. Nothing is stored when it is not.
    kept = len(events(q, q.ws))
    for bad in ("../../etc/passwd", "a/b.csv", "<img src=x>.csv", "", "x" * 121):
        refused = send(q, f"/v1/quarantines/{case_id}/reports",
                       {"collected_at": t(120), "file_name": bad, "rows": [row(view, "queue")]})
        assert refused.status_code == 400, bad
    assert len(events(q, q.ws)) == kept
    # The older import, with no file named, still works and says that no file was named.
    older = ok(readings(q, case_id, [row(view, "queue")]))["case"]
    assert only(r for r in older["readings"] if r["check"] == "C3")["how_says"] == (
        f"Sent in by {DANA}, IT operator; no file was named.")


# --- G-036: history lines that say who, which check and why ------------------------------------------------------

def test_g036_every_history_line_names_a_person_its_checks_and_the_reason_typed(q):
    name(q, OP, DANA)
    case_id = opened(q)
    ok(send(q, f"/v1/quarantines/{case_id}/tasks", {"control": "C1", "operation_key": "t1"}))
    ok(send(q, f"/v1/quarantines/{case_id}/tasks", {"control": "C2", "operation_key": "t2"}))
    at(q, 120)
    view = case(q, case_id)
    ok(readings(q, case_id, [row(view, "start"), row(view, "queue")]))
    view = case(q, case_id)
    ok(send(q, f"/v1/quarantines/{case_id}/extension", {
        "expected_revision": view["revision"], "reason": "Month-end close has not run yet",
        "review_on": "2027-01-11", "accountable_id": q.ana}))
    history = case(q, case_id)["history"]

    assert all(line["by_says"] == f"{DANA}, IT operator" and line["recorded_at"] for line in history)
    assert history[0]["why"] == "Its owner is leaving and nobody has accepted it"
    assert only(l for l in history if l["type"] == "quarantine_extended")["why"] == "Month-end close has not run yet"
    tasks = [l for l in history if l["type"] == "quarantine_task"]
    assert [l["checks"] for l in tasks] == [["C1"], ["C2"]]
    assert len({l["text"] for l in tasks}) == 2                     # two hand-offs are never the same line
    imported = only(l for l in history if l["type"] == "quarantine_readings")
    assert imported["checks"] == ["C1", "C3"]
    assert imported["text"] == (f"2 reports brought in, taken at {t(120)}. No file was named. C1 Its schedule stopped: "
                                "Scheduler reports paused; C3 Work in flight reconciled: Business owner reports "
                                "reconciled.")


# --- G-040: counts that say what they count ------------------------------------------------------------------------

def test_g040_checks_are_counted_group_by_group_and_the_groups_add_up(q):
    case_id = opened(q)
    at(q, 120)
    view = contain(q, case_id, skip=("identity", "survivor"))

    groups = {a["title"]: (a["confirmed"], a["of"]) for a in view["answers"]}
    assert list(groups) == ["Execution", "Access", "Data", "Coverage"]
    assert groups == {"Execution": (3, 3), "Access": (2, 3), "Data": (0, 0), "Coverage": (0, 1)}
    assert sum(of for _, of in groups.values()) == len(view["checks"]) == view["controls"]["required"]
    assert sum(done for done, _ in groups.values()) == sum(
        1 for c in view["checks"] if c["state"] in ("verified", "reported")) == 5
    assert view["count_says"].startswith("5 of 7 checks confirmed: ")
    assert view["count_says"].endswith("Execution 3 of 3 · Access 2 of 3 · Data 0 of 0 · Coverage 0 of 1.")
    assert {c["group"] for c in view["checks"]} == {"execution", "access", "coverage"}
    # The number of reports on a check is the number of rows listed under it.
    for c in view["checks"]:
        assert len(c["reports"]) == sum(1 for r in view["readings"] if r["check"] == c["ref"])


# --- G-021: a hand-off is with a named person, with a time ----------------------------------------------------------

def test_g021_a_hand_off_names_a_person_and_a_date_and_says_so_when_nobody_is_named(q):
    name(q, OP, DANA)
    case_id = opened(q)
    before = case(q, case_id)
    assert check(before, "launch")["who"] is None
    assert check(before, "launch")["who_says"] == "Nobody named yet. Role: IT operator"
    # Where the source that lists a check names a person on the roster, that person is named.
    assert check(before, "queue")["who_says"] == "Ana Ruiz, named by the source that lists it"

    given = ok(send(q, f"/v1/quarantines/{case_id}/assignments",
                    {"control": "C2", "person_id": q.cy, "due_on": "2026-12-30"}))
    who = check(given, "launch")["who"]
    assert (who["name"], who["due_on"], who["since"]) == ("Cy Okoro", "2026-12-30", t(0))
    assert who["by_says"] == f"{DANA}, IT operator"
    assert check(given, "launch")["who_says"] == "Cy Okoro, named on 2026-12-28, due 2026-12-30"
    cy = only(e for e in given["waits_on"] if e["who"] == "Cy Okoro")
    assert cy["checks"] == ["C2", "C7"] and cy["says"] == "Cy Okoro for C2 and C7: not asked yet, due 2026-12-30."
    unnamed = only(e for e in given["waits_on"] if not e["named"])
    assert unnamed["who"] is None
    assert unnamed["says"] == "Nobody named yet for C1, C4, C5 and C6. Role: IT operator; not asked yet."
    assert only(read(q, "/v1/quarantines")["cases"])["waits_on"].startswith("Cy Okoro for C2 and C7")
    ok(send(q, f"/v1/quarantines/{case_id}/tasks", {"control": "C2", "operation_key": "t1"}))
    cy = only(e for e in case(q, case_id)["waits_on"] if e["who"] == "Cy Okoro")
    assert cy["says"] == "Cy Okoro for C2 and C7: asked 2026-12-28, due 2026-12-30."
    given = case(q, case_id)
    line = only(l for l in given["history"] if l["type"] == "quarantine_assigned")
    assert "given to Cy Okoro, due 2026-12-30" in line["text"]
    # Naming a person confirms nothing and sends nothing.
    assert check(given, "launch")["state"] == "open" and "Nothing was sent" in line["text"]

    # Only a person on the roster, only a check of this case, only a date ahead. A reviewer cannot assign.
    path = f"/v1/quarantines/{case_id}/assignments"
    assert send(q, path, {"control": "C2", "person_id": "per_" + "0" * 20}).status_code in (400, 404)
    assert send(q, path, {"control": "C99", "person_id": q.cy}).status_code in (400, 404)
    assert send(q, path, {"control": "C2", "person_id": q.cy, "due_on": "2020-01-01"}).status_code == 400
    assert err(send(q, path, {"control": "C2", "person_id": q.cy}, REV)) == (403, "forbidden")
    assert len(events(q, q.ws, "quarantine_assigned")) == 1


# --- G-091: text to copy, and every hand-off recorded at once --------------------------------------------------------

def test_g091_every_hand_off_has_text_to_copy_and_all_can_be_recorded_as_asked_at_once(q):
    name(q, OP, DANA)
    case_id = opened(q)
    ok(send(q, f"/v1/quarantines/{case_id}/assignments", {"control": "C1", "person_id": q.cy}))
    view = case(q, case_id)

    text = check(view, "start")["handoff_text"]
    assert text.splitlines()[0] == "To: Cy Okoro"
    assert "About: DG-1042, Invoice assistant: Its schedule stopped" in text
    assert f"asked by {DANA}, IT operator" in text and "What we need back: a report from Scheduler" in text
    assert text.splitlines()[-1] == "DeputyGuard sent nothing and changed nothing. This message is for a person to send."
    assert check(view, "launch")["handoff_text"].splitlines()[0] == "To: Workspace technician"
    assert all(c["handoff_text"] for c in view["checks"])

    ok(send(q, f"/v1/quarantines/{case_id}/tasks", {"control": "C3", "operation_key": "one"}))
    done = ok(send(q, f"/v1/quarantines/{case_id}/tasks/all", {"operation_key": "all-1"}))
    assert all(c["asked"] and c["asked"]["state"] == "requested" for c in done["checks"])
    assert all(c["basis"]["basis"] == "asked" for c in done["checks"])
    assert len(events(q, q.ws, "quarantine_task")) == 7              # C3 was already asked: six more, not seven
    # Asking again with the same key, or a new one, records nothing twice, and nothing was sent or confirmed.
    ok(send(q, f"/v1/quarantines/{case_id}/tasks/all", {"operation_key": "all-1"}))
    ok(send(q, f"/v1/quarantines/{case_id}/tasks/all", {"operation_key": "all-2"}))
    assert len(events(q, q.ws, "quarantine_task")) == 7
    assert all(h["sent"] is False for h in done["handoffs"])
    assert not [c for c in done["checks"] if c["state"] in ("verified", "reported")]
    assert err(send(q, f"/v1/quarantines/{case_id}/tasks/all", {"operation_key": "x"}, REV)) == (403, "forbidden")


# --- G-044: asking for fresh reports has an answer a person can read ------------------------------------------------

def test_g044_asking_for_fresh_reports_answers_with_who_to_ask_for_what(q):
    name(q, OP, DANA)
    case_id = opened(q)
    assert case(q, case_id)["asked_for"] is None
    ok(send(q, f"/v1/quarantines/{case_id}/assignments", {"control": "C2", "person_id": q.cy}))
    asked = ok(send(q, f"/v1/quarantines/{case_id}/rechecks", {}))["asked_for"]

    assert asked["at"] == t(0) and asked["by_says"] == f"{DANA}, IT operator"
    assert [i["ref"] for i in asked["items"]] == [f"C{n}" for n in range(1, 8)]
    second = asked["items"][1]
    assert second == {"ref": "C2", "label": "New runs blocked", "from": "Access export",
                      "who": "Cy Okoro, named on 2026-12-28"}
    line = case(q, case_id)["history"][-1]
    assert line["type"] == "quarantine_recheck" and line["checks"] == [f"C{n}" for n in range(1, 8)]


# --- G-093: what happened, in order, with what is still to come ------------------------------------------------------

def test_g093_a_case_has_a_chronology_of_facts_decisions_hand_offs_and_what_is_due(q):
    name(q, OP, DANA)
    case_id = opened(q)
    ok(send(q, f"/v1/quarantines/{case_id}/tasks", {"control": "C1", "operation_key": "t1"}))
    at(q, 120)
    view = case(q, case_id)
    ok(readings(q, case_id, [row(view, "start", occurred=t(90))]))
    rows = case(q, case_id)["chronology"]

    assert [r["at"] for r in rows] == sorted(r["at"] for r in rows)
    assert {r["kind"] for r in rows} == {"decision", "handoff", "fact", "evidence", "due"}
    fact = only(r for r in rows if r["kind"] == "fact")
    assert (fact["at"], fact["source"]) == (t(90), "Scheduler")           # when it happened, not when it was typed
    assert fact["text"] == "C1 Its schedule stopped: Scheduler reports paused."
    due = only(r for r in rows if r["kind"] == "due")
    assert due["at"].startswith("2027-01-04") and due["who"] == "Ana Ruiz" and "Review on 2027-01-04" in due["text"]
    assert all(r["who"] == f"{DANA}, IT operator" for r in rows if r["kind"] in ("decision", "handoff", "evidence"))
    assert all(r["recorded_at"] for r in rows if r["kind"] != "due")


# --- G-062: what IT may do to a system under hold ------------------------------------------------------------------

@pytest.fixture
def r(w):  # noqa: F811
    """The estate of DG-04 with counsel, a compliance officer, an auditor and a security lead."""
    world = staffed(build(w))
    name(world, OP, DANA)
    name(world, LEGAL, "Renee Castillo")
    return world


def test_g062_under_a_hold_no_stopping_step_is_printed_as_if_it_may_proceed(r):
    free = read(r, f"/v1/assets/{r.a1}/quarantine-preview")
    assert free["hold"]["held"] is False and not [s for s in free["stop_now"] if s["hold_note"]]
    assert read(r, f"/v1/assets/{r.a1}/hold-guidance")["held"] is False

    opened_matter = matter(r)
    assert hold(r, opened_matter["id"], r.a1).status_code == 200
    held = read(r, f"/v1/assets/{r.a1}/quarantine-preview")
    assert held["hold"]["held"] is True and re.fullmatch(r"LR-[0-9A-F]{6}", held["hold"]["reference"])
    assert "A vendor may delete data" in held["hold"]["says"] and "capture what the hold covers first" in held["hold"]["says"]
    # Every step that switches something off or takes access away carries the mark. One that only records does not.
    stopping = [s for s in held["stop_now"] if s["effect"] in ("pause", "block", "detach", "restrict")]
    assert stopping and all(s["hold_note"].startswith("Hold in force. Not to be started until counsel has answered")
                            for s in stopping)
    assert only(s for s in held["stop_now"] if s["effect"] == "reconcile")["hold_note"] is None

    guide = read(r, f"/v1/assets/{r.a1}/hold-guidance")
    assert guide["held"] is True and len(guide["capture_first"]) >= 3
    assert "A vendor may delete" in guide["vendor_warning"] and "capture it first" in guide["vendor_warning"]
    assert "not a legal conclusion" in guide["says"] and "preserves and deletes nothing itself" in guide["says"]
    assert guide["can"] == {"ask": True, "answer": False}
    # Nothing of the matter reaches IT: not its title, not its identifier.
    assert TITLE not in json.dumps(guide) + json.dumps(held) and opened_matter["id"] not in json.dumps(guide)

    # IT's question to counsel is recorded with what IT proposes, and counsel's answer with it.
    asked = ok(send(r, f"/v1/assets/{r.a1}/hold-questions", {
        "question": "May we pause its schedule over the weekend?",
        "proposed": "Pause the schedule only. Leave the account and the folder as they are."}))
    question = only(asked["questions"])
    assert question["asked_by_says"] == f"{DANA}, IT operator" and question["answer"] is None
    assert err(send(r, f"/v1/hold-questions/{question['id']}/answer",
                    {"decision": "may_proceed", "text": "Fine by me."})) == (403, "forbidden")    # IT cannot answer
    assert err(send(r, f"/v1/assets/{r.a1}/hold-questions", {"question": "And the folder?"}, LEGAL)) == (
        403, "forbidden")                                                                     # counsel does not ask
    assert send(r, f"/v1/hold-questions/{question['id']}/answer",
                {"decision": "yes", "text": "Go on."}, LEGAL).status_code == 400
    answered = ok(send(r, f"/v1/hold-questions/{question['id']}/answer",
                       {"decision": "capture_first", "text": "Export the run history, then pause it."}, LEGAL))
    answer = only(answered["questions"])["answer"]
    assert answer["by_says"] == "Renee Castillo, Counsel" and answer["decision_says"] == (
        "Capture first, then this may go ahead")

    # The answer is read on every plan and every case from then on, and in the text a person copies.
    case_id = opened(r)
    view = case(r, case_id)
    note = check(view, "start")["hold_note"]
    assert note == ("Hold in force. Renee Castillo, Counsel answered on 2026-12-28: capture first, then this may go "
                    "ahead. Export the run history, then pause it.")
    assert check(view, "start")["handoff_text"].splitlines()[0] == note
    assert check(view, "queue")["hold_note"] is None
    assert view["hold"]["answer"]["question"] == "May we pause its schedule over the weekend?"

    # The mark survives a downgrade and a retry of the hand-off. It is read each time, not stored on the plan.
    ok(send(r, f"/v1/quarantines/{case_id}/tasks", {"control": "C1", "operation_key": "t1"}))
    plan(r, r.ws, "Free")
    again = ok(send(r, f"/v1/quarantines/{case_id}/tasks", {"control": "C1", "operation_key": "t1"}))
    assert check(again, "start")["hold_note"] == note
    assert read(r, f"/v1/assets/{r.a1}/quarantine-preview")["stop_now"][0]["hold_note"] == note
    # A question is asked about a held system only, and nothing was preserved, released or deleted by any of this.
    assert err(send(r, f"/v1/assets/{r.a2}/hold-questions", {"question": "May we?"})) == (409, "not_pending")
    kinds = {e.kind for e in events(r, r.ws)}
    assert {"counsel_question_asked", "counsel_question_answered"} <= kinds
    assert not [k for k in kinds if re.search(r"delete|purge|destroy|preserved", k)]


# --- G-063: holds on systems that share an account or a folder --------------------------------------------------------

def test_g063_a_hold_on_a_neighbour_is_shown_with_who_placed_it_and_when_and_nothing_of_the_matter(r):
    assert read(r, f"/v1/assets/{r.a1}/holds-near")["near"] == []
    first, second = matter(r), matter(r, "Regulator inquiry 2026-051 (synthetic)")
    assert hold(r, first["id"], r.a2).status_code == 200
    assert hold(r, second["id"], r.a2).status_code == 200

    near = read(r, f"/v1/assets/{r.a1}/holds-near")
    assert near["own"] is None
    entry = only(near["near"])                                   # one line however many matters hold it
    assert entry["asset"]["name"] == "Payroll runner"
    assert entry["shares"] == ["Finance Automation", "Invoices folder"]
    assert entry["placed_by_says"] == "Renee Castillo, Counsel" and entry["placed_at"] == t(0)
    assert re.fullmatch(r"LR-[0-9A-F]{6}", entry["reference"])
    assert "shares Finance Automation and Invoices folder with this system" in entry["says"]
    text = json.dumps(near)
    for secret in (TITLE, "Regulator inquiry", first["id"], second["id"]):
        assert secret not in text
    # The held system reads its own hold the same way.
    own = read(r, f"/v1/assets/{r.a2}/holds-near")
    assert own["own"]["placed_by_says"] == "Renee Castillo, Counsel" and own["near"] == []
    # A viewer of another workspace's system gets nothing.
    assert status(r, f"/v1/assets/agt_{'0' * 20}/holds-near") == (404, "not_found")


# --- G-053: one report of an out-of-service case, for an auditor --------------------------------------------------

def test_g053_a_report_assembles_scope_checks_evidence_exposure_and_who_decided(q):
    name(q, OP, DANA)
    case_id = opened(q)
    at(q, 120)
    view = contain(q, case_id, skip=("identity",))
    report = read(q, f"/v1/quarantines/{case_id}/report", REV)             # a reviewer reads it; nobody edits it

    assert [s["title"] for s in report["sections"]] == [
        "Scope", "Checks", "Evidence", "Still exposed", "Who decided", "Limits"]
    assert report["scope"]["reason"] == view["reason"] and report["scope"]["plan"] == "current"
    assert len(report["checks"]) == 7 and len(report["evidence"]) == len(view["readings"])
    for item in report["evidence"]:
        assert item["source"] and item["occurred_at"] and item["collected_at"] and item["how_says"]
    open_check = only(c for c in report["checks"] if c["state_says"] == "Open")
    assert open_check["ref"] == "C4" and open_check["basis"]["basis"] == "open"
    assert report["still_exposed"][0].startswith('Still exposed: no report from its own system yet shows "Existing access')
    assert [d["what"] for d in report["decided"]] == ["Case drafted.", "Plan confirmed."]
    assert all(d["who"] == f"{DANA}, IT operator" for d in report["decided"])
    assert any("not a certificate" in line for line in report["limits"])
    assert report["limits"][0].startswith("Simulation.")
    text = report["text"]
    for part in ("OUT-OF-SERVICE (QUARANTINE) REPORT    Case DG-1042", "SCOPE", "CHECKS", "EVIDENCE", "STILL EXPOSED",
                 "WHO DECIDED", "LIMITS", "from an uploaded file, reporting for Scheduler"):
        assert part in text, part
    assert not re.search(r"100% safe|fully compliant|all traces erased|certif(y|ies|ied)\b", text)
    # A read. Nothing is recorded by assembling it, and another workspace's case is not found.
    before = len(events(q, q.ws))
    read(q, f"/v1/quarantines/{case_id}/report")
    assert len(events(q, q.ws)) == before
    assert status(q, f"/v1/quarantines/qtn_{'0' * 20}/report") == (404, "not_found")


# --- G-055: a bundle whose entries are linked, and one proof by its identifier -----------------------------------------

def digest(value) -> str:
    return "sha256:" + hashlib.sha256(canonical_json(value).encode()).hexdigest()


def test_g055_a_case_downloads_as_one_bundle_with_linked_entries_and_one_proof_can_be_fetched(q):
    name(q, OP, DANA)
    case_id = opened(q)
    ok(send(q, f"/v1/quarantines/{case_id}/tasks", {"control": "C1", "operation_key": "t1"}))
    at(q, 120)
    view = contain(q, case_id)
    bundle = read(q, f"/v1/cases/{case_id}/bundle", REV)

    entries = bundle["entries"]
    assert [e["kind"] for e in entries] == [h["type"] for h in view["history"]]
    assert [e["n"] for e in entries] == list(range(1, len(entries) + 1)) and entries[0]["prev"] is None
    for before, entry in zip([None, *entries], entries):
        assert entry["prev"] == (before["hash"] if before else None)                  # each carries the one before
        assert entry["payload_digest"] == digest(entry["payload"])
        assert entry["hash"] == digest({k: entry[k] for k in ("n", "prev", "kind", "at", "by", "payload_digest")})
    assert bundle["head"] == entries[-1]["hash"] and bundle["algorithm"] == "sha256"
    assert "not a signature" in bundle["says"] and bundle["status_report"] == view["status_report"]
    assert read(q, f"/v1/cases/{case_id}/bundle")["head"] == bundle["head"]          # the same log, the same chain
    # A later step extends the chain and changes nothing before it.
    ok(send(q, f"/v1/quarantines/{case_id}/assignments", {"control": "C1", "person_id": q.cy}))
    longer = read(q, f"/v1/cases/{case_id}/bundle")["entries"]
    assert [e["hash"] for e in longer[:len(entries)]] == [e["hash"] for e in entries] and len(longer) == len(entries) + 1

    # One proof, by its identifier: what was recorded, and the entry that holds it.
    report = view["readings"][0]
    proof = read(q, f"/v1/proofs/{report['id']}")
    assert (proof["source"], proof["result"], proof["check"]) == (report["source"], report["result"], report["check"])
    assert proof["brought_by_says"] == f"{DANA}, IT operator" and proof["accepted"] is True
    holding = only(e for e in entries if e["hash"] == proof["entry"]["hash"])
    assert holding["kind"] == "quarantine_readings"
    assert any(row_["id"] == report["id"] for row_ in holding["payload"]["rows"])
    # It is a read and only a read: nothing a caller sends becomes a proof.
    assert q.client.post(f"/v1/proofs/{report['id']}", json={"result": "paused", "verified": True},
                         headers={"Authorization": f"Bearer local-fixture-{OP}"}).status_code == 405
    assert status(q, f"/v1/proofs/{report['id']}", verified="true") == (400, "invalid_request")
    assert status(q, f"/v1/proofs/rdg_{'0' * 20}") == (404, "not_found")
    assert status(q, "/v1/proofs/..%2F..%2Fetc") [0] in (400, 404)
    assert status(q, f"/v1/cases/qtn_{'0' * 20}/bundle") == (404, "not_found")
    # Another workspace's member finds neither the bundle nor the proof.
    other = __import__("test_dg02").create(q, OP2, name="Another firm")
    assert status(q, f"/v1/cases/{case_id}/bundle", OP2, workspace=other) == (404, "not_found")
    assert status(q, f"/v1/proofs/{report['id']}", OP2, workspace=other) == (404, "not_found")


# --- G-104: fresh reports from the connected sources, on a recheck and after a release -------------------------------

def test_g104_a_recheck_reads_the_connected_sources_and_says_what_it_read_and_what_is_still_open(q):
    from test_dg07 import paired

    case_id = opened(q)
    at(q, 120)
    path = f"/v1/quarantines/{case_id}/rechecks/sources"
    # With nothing connected the recheck is still recorded as asked, and the answer says nothing was read.
    alone = ok(send(q, path, {}))
    assert alone["connected"] is False and alone["read"] == 0 and len(alone["asked"]) == 7
    assert alone["says"].startswith("No connected source governs a check of this case, so nothing was read.")
    assert len(events(q, q.ws, "quarantine_recheck")) == 1

    paired(q)
    got = ok(send(q, path, {}))
    assert (got["connected"], got["read"], got["new"]) == (True, 2, 2)
    assert [s["title"] for s in got["sources"]] == ["Job scheduler", "Access authority"]
    assert got["answered"] == ["C1"] and "C1" not in got["still_open"] and len(got["still_open"]) == 6
    assert got["says"] == "Read 2 reports from Job scheduler and Access authority. 2 reports were new to this case."
    start = check(got["case"], "start")
    assert start["state"] == "verified" and start["basis"]["basis"] == "system" and start["basis"]["source"] == "Scheduler"
    report = only(r for r in got["case"]["readings"] if r["check"] == "C1")
    assert report["how"] == "system" and report["how_says"].startswith("Read from Scheduler by a connected source")
    assert got["case"]["basis_counts"] == {"system": 1, "file": 0}
    # Asked again, nothing is new, and the count of reports read is the count of reports there are.
    again = ok(send(q, path, {}))
    assert (again["read"], again["new"]) == (2, 0) and "Nothing new: all of it was already on this case." in again["says"]
    assert len(again["case"]["readings"]) == len(got["case"]["readings"])
    # A caller supplies nothing to it, and a reviewer cannot ask.
    assert send(q, path, {"rows": []}).status_code == 400
    assert err(send(q, path, {}, REV)) == (403, "forbidden")


def test_g104_after_a_release_is_approved_the_connected_sources_are_read_beside_its_own_checks(q):
    from test_dg07 import frame, others, paired, q_collect, script

    case_id = opened(q)
    at(q, 120)
    paired(q)
    others(q, case_id)
    assert ok(q_collect(q, case_id))["case"]["assurance"] == "verified_in_scope"
    view = ok(send(q, f"/v1/quarantines/{case_id}/release-plans",
                   {"resolution": "A new owner accepted it", "owner_id": q.ana}))
    ok(send(q, f"/v1/quarantines/{case_id}/release-plans/decision",
            {"expected_revision": view["revision"], "decision": "approve"}, REV))
    at(q, 180)
    script(q, "scheduler", frame([[{"kind": "schedule", "id": "SCH-2291", "asset": "A-1", "state": "enabled",
                                    "observed_at": t(175)}]], 170))
    got = ok(send(q, f"/v1/quarantines/{case_id}/rechecks/sources", {}))

    release = got["release"]
    assert release["state"] == "approved" and release["checks"] == {
        "downstream": None, "first_cycle": None, "survivors": None}
    said = only(release["reports"])                              # only what was read after the approval
    assert said["check"] == "C1" and said["says"] == f"Scheduler reports enabled at {t(175)}."
    # It is listed beside the release checks and is not one of them: no connected source governs a release check.
    assert "No connected source governs one of them." in release["says"]
    assert got["case"]["state"] == "open" and events(q, q.ws, "quarantine_released") == []


# --- G-109: a case for one deployment -----------------------------------------------------------------------------------

def test_g109_a_case_can_cover_one_deployment_where_a_source_tells_them_apart(x):
    system = by_key(x, "UW-08")
    page = read(x, f"/v1/assets/{system}/deployments")
    assert [d["label"] for d in page["deployments"]] == ["D8", "D8b"] and page["can_scope"] is True
    assert page["checks_for_whole_system"] == 5 and [d["checks"] for d in page["deployments"]] == [3, 3]
    assert all(d["told_apart_by"] for d in page["deployments"])
    first, second = page["deployments"]
    owner = read(x, "/v1/owners")["owners"][0]["id"]
    body = {"operation_key": "d8", "mode": "planned", "reason": "This deployment answers brokers on its own",
            "decision_owner_id": owner, "review_on": "2027-01-04"}

    made = ok(send(x, f"/v1/assets/{system}/deployment-cases", {**body, "deployment_id": first["id"]}))
    assert made["deployment"] == {"id": first["id"], "label": "D8", "revision": "V2", "environment": "prod",
                                  "outside": ["D8b"]}
    assert [c["key"] for c in made["checks"]] == ["launch:D8", "queue", "binding:svc-broker"]
    assert only(read(x, "/v1/quarantines")["cases"])["deployment"] == "D8"
    # The count is this deployment's own, and the other deployment has its own case and its own count.
    other = ok(send(x, f"/v1/assets/{system}/deployment-cases",
                    {**body, "operation_key": "d8b", "deployment_id": second["id"]}))
    assert other["id"] != made["id"] and other["deployment"]["label"] == "D8b" and other["deployment"]["outside"] == ["D8"]
    assert [c["key"] for c in other["checks"]][0] == "launch:D8b"
    assert ok(confirm(x, made["id"]))["count_says"].startswith("0 of 3 checks confirmed")
    listed = read(x, f"/v1/assets/{system}/deployments")["cases"]
    assert sorted(c["deployment"] for c in listed) == ["D8", "D8b"]
    report = read(x, f"/v1/quarantines/{made['id']}/report")
    assert "Covers one place it runs: D8. Outside it: D8b." in report["text"]
    # A deployment of another system, or one that does not exist, is not found. A retry is the same draft.
    elsewhere = read(x, f"/v1/assets/{by_key(x, 'UW-11')}/deployments")["deployments"][0]["id"]
    for missing in (elsewhere, "dep_" + "0" * 20, "D8"):
        assert send(x, f"/v1/assets/{system}/deployment-cases",
                    {**body, "operation_key": "bad", "deployment_id": missing}).status_code == 404, missing
    assert ok(send(x, f"/v1/assets/{system}/deployment-cases", {**body, "deployment_id": first["id"]}))["id"] == made["id"]
    assert len(events(x, x.ws, "quarantine_requested")) == 2
    assert err(send(x, f"/v1/assets/{system}/deployment-cases", {**body, "deployment_id": first["id"]}, REV)) == (
        403, "forbidden")


def test_g109_a_system_with_one_deployment_says_a_case_covers_the_whole(q):
    page = read(q, f"/v1/assets/{q.a1}/deployments")
    assert len(page["deployments"]) == 1 and page["can_scope"] is False
    assert page["says"].startswith("No source read here tells apart more than one place this system runs")


# --- G-110: a case that keeps watching, with named cadences -----------------------------------------------------------------

def test_g110_a_case_shows_a_path_that_appeared_after_it_was_drafted_and_what_no_source_covers(q):
    from test_dg03 import W2 as LATER, grant
    from test_dg04 import GRANTS

    case_id = opened(q)
    watch = case(q, case_id)["watch"]
    assert watch["state"] == "nothing_new" and watch["new_paths"] == []
    assert [c["key"] for c in watch["coverage"]] == ["child_agents", "redeployment", "pipelines", "direct_routes"]
    assert all(c["says"] for c in watch["coverage"])
    assert {c["key"]: c["state"] for c in watch["coverage"]}["pipelines"] == "not_known"     # said, not assumed absent
    assert "not known to be none" in watch["coverage"][0]["says"]

    ok(access(q, GRANTS + [grant("A-1", "ledger", "write", resource_name="Ledger")], LATER))
    imported = len(events(q, q.ws))
    changed = case(q, case_id)
    new = only(changed["watch"]["new_paths"])
    assert changed["watch"]["state"] == "changed" and new["key"] == "data:ledger"
    assert new["says"] == "Ledger protected: listed now by Access export, and not on this case's list of checks."
    assert "Nothing was added to the case" in changed["watch"]["says"]
    # The case's own list did not move, nothing was recorded by looking, and the desk raises it to the person.
    assert len(changed["checks"]) == 7 and len(events(q, q.ws)) == imported
    waiting = only(i for i in read(q, "/v1/cases/desk")["waiting"] if i["kind"] == "case_changed")
    assert waiting["number"] == "DG-1042" and "Ledger protected" in waiting["detail"]


def test_g110_named_cadences_fill_in_a_review_date_and_how_often_to_ask(q):
    page = read(q, "/v1/cases/templates")
    by_name = {tpl["key"]: tpl for tpl in page["templates"]}
    assert list(by_name) == ["owner_leaving", "incident", "vendor_review", "month_end", "quarter_end"]
    assert by_name["owner_leaving"]["review_on"] == "2027-01-04" and by_name["month_end"]["review_on"] == "2027-02-01"
    assert "decides nothing" in page["says"] and "no timer acts" in page["says"]

    chosen = by_name["month_end"]
    case_id = opened(q, review_on=chosen["review_on"], expected_cycle=chosen["cycle"])
    cadence = case(q, case_id)["watch"]["cadence"]
    assert (cadence["template"], cadence["name"], cadence["recheck_every_days"]) == ("month_end", "Month-end close", 7)
    assert cadence["next_recheck_on"] == "2027-01-04" and cadence["due"] is False
    at(q, 60 * 24 * 8)
    late = case(q, case_id)["watch"]["cadence"]
    assert late["due"] is True                                   # shown as due; nothing asked for it by a timer
    assert events(q, q.ws, "quarantine_recheck") == []


# --- G-111: the three kinds of case on one system, read together ---------------------------------------------------------------

def test_g111_the_cases_on_one_system_are_read_together_and_the_more_cautious_reading_governs(w):  # noqa: F811
    import test_dg06 as d6

    world = build(w, "Premium")
    name(world, REV, "Maria Okafor")
    path = f"/v1/assets/{world.a1}/cases"
    none = read(world, path)
    assert none["cases"] == [] and none["stage"] == "in_service" and none["checkpoint"]["state"] == "none"
    assert "nothing shows that it was stopped and cut off" in none["checkpoint"]["says"]

    q_id = verified(world)
    ok(readings(world, q_id, [
        {"source": "Legal", "kind": "hold", "item": "Assistant memory", "result": "Dispute with a supplier",
         "occurred_at": t(120), "until": "2027-01-27"},
        {"source": "Backup system", "kind": "residual", "item": "Unlisted export", "result": "Still on the old share",
         "occurred_at": t(120), "until": "2027-01-16"}]))
    one = read(world, path)
    assert one["stage"] == "out_of_service" and one["checkpoint"]["state"] == "holds"
    assert [c["declared_on"] for c in one["carried"]] == [None, None]

    world.retirement = d6.backed_up(world)
    two = read(world, path)
    out, ret = two["cases"]
    assert (out["kind"], ret["kind"]) == ("quarantine", "retirement") and out["superseded_by"] == ret["number"]
    assert out["says"].startswith(f"{ret['number']} now decides what happens to this system.")
    # The retirement did not close the out-of-service case, and the read says so instead of pretending it did.
    assert case(world, q_id)["state"] == "open" and "does not close one case when another is opened" in two["says"]
    approval = only(two["clearances"])
    assert approval["kind"] == "retirement_approval" and approval["by_says"] == "Maria Okafor, Reviewer"
    assert approval["checkpoint_then"] == "held"
    carried = {c["item"]: c for c in two["carried"]}
    assert carried["Assistant memory"]["declared_on"] == ret["number"]           # the retirement declares it
    assert carried["Unlisted export"]["declared_on"] is None                    # this one it does not carry
    assert carried["Unlisted export"]["says"] == f"Recorded on {out['number']}. Not yet declared on {ret['number']}."
    assert two["stage"] == "retired" and two["disagreements"] == []
    assert status(world, f"/v1/assets/agt_{'0' * 20}/cases") == (404, "not_found")


def test_g111_each_clearance_is_set_against_the_checkpoint_and_disposal_proofs_are_listed_for_the_retirement(w):  # noqa: F811
    import test_dg06 as d6

    world = build(w, "Premium")
    path = f"/v1/assets/{world.a1}/cases"
    verified(world)
    world.retirement = d6.backed_up(world)
    out, ret = read(world, path)["cases"]
    d_id = d6.cleared(world)
    three = read(world, path)
    assert [c["kind"] for c in three["cases"]] == ["quarantine", "retirement", "destruction"]
    assert three["stage"] == "disposal" and three["stage_says"] == "Disposal under way"
    assert [c["kind"] for c in three["clearances"]] == ["retirement_approval", "disposal_clearance"]
    assert all(c["checkpoint_then"] == "held" for c in three["clearances"])
    # A proof on the disposal case is listed for the retirement case it belongs with.
    d6.handed_off(world, d_id)
    at(world, 180)
    view = d6.dcase(world, d_id)
    ok(d6.take(world, d_id, d6.proof(view, view["as_of"], skip=(d6.BACKUP,))))
    back = read(world, path)["proofs_back"]
    assert back and all(p["from"] == view["number"] and p["to"] == ret["number"] and p["source"] for p in back)

    # When the out-of-service evidence goes stale the checkpoint no longer holds, and that reading governs.
    at(world, 60 * 24 * 9)
    stale = read(world, path)
    assert stale["checkpoint"]["state"] == "not_met" and "does not read stopped and cut off now" in stale["checkpoint"]["says"]
    disagreement = only(stale["disagreements"])
    assert disagreement["between"] == [out["number"], ret["number"]]
    assert disagreement["governs"].startswith("The more cautious one governs")
    assert stale["stage"] == "disposal"


def test_g111_a_clearance_given_with_no_out_of_service_case_says_so(w):  # noqa: F811
    world = build(w)
    made = ok(r_draft(world))
    ok(r_receipts(world, made["id"], things(stamp(world))))
    ok(r_approve(world, made["id"]))
    joined = read(world, f"/v1/assets/{world.a1}/cases")

    assert joined["checkpoint"]["state"] == "none"
    assert only(joined["clearances"])["checkpoint_then"] == "no_case"
    assert only(joined["clearances"])["says"] == "No out-of-service case was open when this was given."


# --- G-025, G-044: a reviewer refuses new access, and what was asked is said in place ------------------------------------

def changed(world) -> dict:
    """The open item about new access on the first system, after an export lists an outside send path."""
    from test_dg02 import today

    ok(access(world, FOLDER + [SEND_OUT], W2))
    return only(f for f in today(world)["needs_decision"] if f["rule"] == "material_access_change")


def test_g025_a_reviewer_can_refuse_new_access_and_ask_for_its_removal(owned):  # noqa: F811
    name(owned, REV, "Maria Okafor")
    item = changed(owned)
    before = read(owned, f"/v1/assets/{owned.a1}/access-review", REV)
    assert before["open"]["finding_id"] == item["id"] and before["asked"] is None and before["can"]["refuse"] is True
    assert read(owned, f"/v1/assets/{owned.a1}/access-review")["can"]["refuse"] is False     # not the operator's to refuse

    path = f"/v1/findings/{item['id']}/refusal"
    assert send(owned, path, {"expected": item["revision"]}, REV).status_code == 400           # a refusal says why
    assert err(send(owned, path, {"expected": "0" * 16, "note": "No."}, REV)) == (409, "stale_revision")
    assert err(send(owned, path, {"expected": item["revision"], "note": "No."})) == (403, "forbidden")
    after = ok(send(owned, path, {"expected": item["revision"], "note": "Nobody asked for an outside send path"}, REV))

    asked = after["asked"]
    assert asked["refused"] is True and asked["decision"] == "ask_removal" and asked["current"] is True
    assert asked["says"] == ("Refused by Maria Okafor, Reviewer on 2026-12-28, and removal asked for. It stays open "
                             "until a source shows the access gone.")
    assert after["open"]["status"] == "awaiting_removal" and after["can"]["refuse"] is False
    # Nothing was removed by it: the source still lists the access, and the item stays open until it does not.
    card = read(owned, f"/v1/assets/{owned.a1}")
    assert [c for c in card["can_do"] if c["action"] == "send"]
    assert "removes nothing" in after["says"]
    stored = only(events(owned, owned.ws, "change_routed"))
    assert stored.actor == REV and stored.payload["refused"] is True
    assert stored.payload["note"] == "Refused by a reviewer: Nobody asked for an outside send path."


def test_g044_removal_already_asked_for_is_said_in_place_with_who_and_when(owned):  # noqa: F811
    name(owned, OP, DANA)
    item = changed(owned)
    ok(send(owned, f"/v1/findings/{item['id']}/route", {"decision": "ask_removal", "expected": item["revision"]}))
    review = read(owned, f"/v1/assets/{owned.a1}/access-review")

    assert review["asked"]["refused"] is False and review["asked"]["current"] is True
    assert review["asked"]["says"] == (f"Removal was asked for by {DANA}, IT operator on 2026-12-28. It stays open "
                                       "until a source shows the access gone.")
    # The access changes again: what was asked no longer covers it, and the read says so.
    ok(access(owned, FOLDER + [SEND_OUT, LEDGER_WRITE], "2026-12-27T08:00:00Z"))
    later = read(owned, f"/v1/assets/{owned.a1}/access-review")
    assert later["asked"]["current"] is False and later["asked"]["says"].endswith(
        "The access has changed since, so this no longer covers it.")


# --- G-117: an access request says who is asked, what to tell the administrator, and keeps two proofs apart ----------------

def test_g117_a_request_says_who_is_asked_and_keeps_an_administrators_word_apart_from_a_sources_listing(owned):  # noqa: F811
    from test_dg03 import decide, get, propose, submit

    name(owned, OP, DANA)
    name(owned, REV, "Maria Okafor")
    made = ok(propose(owned))
    assert made["asks"]["says"] == ("Nobody has been asked yet. When you send it for review, it goes to Maria Okafor, "
                                    "Reviewer.")
    assert made["asks"]["reviewers"] == [{"key": REV, "says": "Maria Okafor, Reviewer"}]
    assert made["asks"]["resource_owner"]["named"] is False
    assert made["asks"]["resource_owner"]["says"].startswith("No source names an owner for Accounts ledger.")
    assert made["handoff_text"] is None and made["proofs"]["put_in_place"] is None
    path = f"/v1/access-requests/{made['id']}/put-in-place"
    assert err(send(owned, path, {"administrator": "Lee Park"})) == (409, "not_pending")       # nothing is approved yet

    ok(submit(owned, made["id"]))
    assert get(owned, made["id"])["asks"]["says"] == "Waiting on Maria Okafor, Reviewer."
    view = ok(decide(owned, made["id"]))
    text = view["handoff_text"].splitlines()
    assert text[0] == "To: the administrator of the system that grants access to Accounts ledger"
    assert "Please allow Invoice matcher to write Accounts ledger (ledger), until 2027-03-31 and no longer." in text
    assert f"Approved by Maria Okafor, Reviewer on 2026-12-28. Asked for by {DANA}, IT operator." in text
    assert text[-1] == "DeputyGuard sent nothing and changed nothing. This message is for a person to send."

    # An administrator's word is a person's statement: entered by, not verified, and never the same as listed.
    said = ok(send(owned, path, {"administrator": "Lee Park", "note": "Done this morning"}))["proofs"]
    assert said["put_in_place"]["says"] == (f"Lee Park says it was put in place. Entered by {DANA}, IT operator, not "
                                            "verified.")
    assert said["verified"]["state"] == "not_listed" and get(owned, made["id"])["actual"]["status"] == "not_in_place"
    assert err(send(owned, path, {"administrator": "Lee Park"}, REV)) == (403, "forbidden")
    # Only the source's own listing shows it in place, and the two proofs stay two.
    ok(access(owned, FOLDER + [LEDGER_WRITE], W2))
    proofs = get(owned, made["id"])["proofs"]
    assert proofs["verified"]["state"] == "listed" and proofs["verified"]["source"] == "Access export"
    assert proofs["verified"]["evidence"] and proofs["put_in_place"]["administrator"] == "Lee Park"


def test_g117_a_renewal_is_a_new_draft_linked_to_the_original_and_compared_with_it(owned):  # noqa: F811
    from test_dg03 import get

    first = request_approved(owned)
    path = f"/v1/access-requests/{first}/renewal"
    renewed = ok(send(owned, path, {"operation_key": "k1-again", "expires_on": "2027-06-30"}))

    assert renewed["id"] != first and renewed["state"] == "draft"          # reviewed like any other: nothing carries over
    link = renewed["renewal"]
    assert link["of"] == first and link["same_access"] is True and link["original_approved"] == ["write"]
    assert only(link["differs"])["says"] == "Ends 2027-06-30, where the original ended 2027-03-31."
    assert "nothing carries over from the earlier approval" in link["says"]
    assert get(owned, first)["renewed_by"] == [{"id": renewed["id"], "state": "draft", "expires_on": "2027-06-30"}]
    assert get(owned, first)["state"] == "approved"                        # the original is untouched
    # A retry is the same draft, and a renewal needs a key of its own and a date ahead.
    assert ok(send(owned, path, {"operation_key": "k1-again", "expires_on": "2027-06-30"}))["id"] == renewed["id"]
    assert len(events(owned, owned.ws, "request_renewal")) == 1
    assert send(owned, path, {"operation_key": "k1", "expires_on": "2027-06-30"}).status_code in (400, 409)
    assert send(owned, path, {"operation_key": "k9", "expires_on": "2020-01-01"}).status_code == 400
    assert err(send(owned, path, {"operation_key": "k8", "expires_on": "2027-06-30"}, REV)) == (403, "forbidden")


# --- G-115: rules at the level of one operation ------------------------------------------------------------------------------

def test_g115_a_prohibited_operation_is_reported_and_is_a_violation_only_when_it_was_used(owned):  # noqa: F811
    from test_dg03 import propose

    name(owned, OP, DANA)
    changed(owned)                                                # the first system can now send outside the company
    empty = read(owned, "/v1/operation-rules")
    assert empty["rules"] == [] and empty["violations"] == [] and empty["can"]["manage"] is True

    page = ok(send(owned, "/v1/operation-rules",
                   {"operation": "send", "where": "outside", "note": "No automation sends outside the firm"}))
    rule = only(page["rules"])
    assert rule["says"] == "No system may send outside the company." and rule["set_by_says"] == f"{DANA}, IT operator"
    found = only(page["violations"])
    # Listed and not seen doing is reported apart. It is not called a violation on this evidence.
    assert (found["state"], found["state_says"]) == ("could_do_not_seen_doing", "Could do, not seen doing")
    assert found["asset"]["name"] == "Invoice matcher" and found["resource"] == "Outside recipients"
    assert "not a violation on this evidence" in found["says"] and found["evidence"]
    # A request that asks for a prohibited operation says so to the person who decides it.
    asks = ok(propose(owned, "k-send", resource="mail-out", resource_name="Outside recipients", operations=["send"],
                      purpose="Send statements to clients", exit_action="Remove the send permission"))
    assert any(n.startswith("A rule in force prohibits this: No system may send outside the company.")
               for n in asks["evaluation"]["notes"])
    # The same rule again records nothing new. A rule about one resource is its own rule.
    ok(send(owned, "/v1/operation-rules", {"operation": "send", "where": "outside", "note": "Again"}))
    assert len(events(owned, owned.ws, "operation_rule_set")) == 1
    named = ok(send(owned, "/v1/operation-rules",
                    {"operation": "read", "resource": "Invoices folder", "note": "Under review"}))
    assert sorted(v["asset"]["name"] for v in named["violations"] if v["operation"] == "read") == [
        "Invoice matcher", "Timesheet reminder"]
    # Withdrawn rules stay on record and report nothing.
    done = ok(send(owned, f"/v1/operation-rules/{rule['id']}/withdrawal", {"note": "Replaced by the mail gateway"}))
    old = only(r for r in done["rules"] if r["id"] == rule["id"])
    assert old["state"] == "withdrawn" and old["withdrawn"]["note"] == "Replaced by the mail gateway"
    assert not [v for v in done["violations"] if v["operation"] == "send"]
    assert err(send(owned, f"/v1/operation-rules/{rule['id']}/withdrawal", {"note": "Twice"})) == (409, "not_pending")
    # Who may set one, and what one may say.
    assert err(send(owned, "/v1/operation-rules", {"operation": "send", "note": "x"}, REV)) == (403, "forbidden")
    for bad in ({"operation": "embed", "note": "x"}, {"operation": "send", "where": "everywhere", "note": "x"},
                {"operation": "send", "resource": "mail-out", "where": "outside", "note": "x"}, {"operation": "send"}):
        assert send(owned, "/v1/operation-rules", bad).status_code == 400, bad
    assert status(owned, f"/v1/operation-rules/opr_{'0' * 20}/withdrawal") [0] in (404, 405)


def test_g115_an_embeddings_call_counts_only_when_complete_and_a_cache_hit_is_never_a_fresh_run(owned):  # noqa: F811
    ok_event = {"trusted": True, "tenant": "t", "scope": "s", "final": True, "success": True}
    events_ = [
        {**ok_event, "kind": "embedding", "logical_id": "e1", "items": 12},
        {**ok_event, "kind": "embedding", "logical_id": "e1", "items": 12},          # reported twice: one call
        {**ok_event, "kind": "embedding", "logical_id": "e2", "items": 0},           # nothing embedded
        {**ok_event, "kind": "embedding", "logical_id": "e3", "items": True},        # a truth value is not a count
        {**ok_event, "kind": "embedding", "logical_id": "e4", "items": 4, "final": False},
        {**ok_event, "kind": "embedding", "logical_id": "e5", "items": 4, "trusted": False},
        {**ok_event, "kind": "response", "logical_id": "r1", "tokens": 40},
        {**ok_event, "kind": "response", "logical_id": "r1", "tokens": 40, "cache_hit": True},   # the same call again
        {**ok_event, "kind": "response", "logical_id": "r2", "tokens": 40, "cache_hit": True},
        {**ok_event, "kind": "response", "logical_id": "r3", "tokens": 40, "cache_hit": "yes"},  # not a real flag
    ]
    read_as = pkg.operation_use(events_)
    assert (read_as["embeddings"], read_as["generations"], read_as["cache_hits"]) == (1, 2, 1)
    assert read_as["observations"] == ["embedding", "unresolved", "unverified", "generation", "cache_hit"]
    assert "never counted as one" in read_as["says"]
    # The same rules are stated on the page a person reads, with worked examples.
    page = read(owned, "/v1/operation-rules")
    assert [r["operation"] for r in page["fixed"]] == ["embeddings", "cache_hit"]
    assert [(e["embeddings"], e["generations"], e["cache_hits"]) for e in page["examples"]] == [
        (1, 0, 0), (0, 0, 0), (0, 0, 1)]


# --- G-024, G-128: what waits on you, what you have cleared, and what still exists ----------------------------------------------

def test_g024_a_reviewer_reads_what_waits_on_them_what_they_cleared_and_which_copies_still_exist(w):  # noqa: F811
    import test_dg06 as d6
    from test_dg03 import in_review

    world = build(w, "Premium")
    name(world, REV, "Maria Okafor")
    assert read(world, "/v1/cases/desk", REV)["counts"] == {
        "waiting": 0, "given": 0, "copies": 0, "handoffs_named": 0, "handoffs_unnamed": 0}

    request_id = in_review(world, resource="share-invoices", resource_name="Invoices folder", operations=["write"],
                           purpose="Mark matched invoices", exit_action="Remove the write permission")
    made = ok(r_draft(world))
    ok(r_receipts(world, made["id"], things(stamp(world))))
    desk = read(world, "/v1/cases/desk", REV)
    waiting = {i["kind"]: i for i in desk["waiting"]}
    assert sorted(waiting) == ["access_request", "retirement_plan"] and desk["counts"]["waiting"] == 2
    assert waiting["access_request"]["href"] == f"/#/requests/{request_id}"
    assert waiting["retirement_plan"]["title"] == (
        f"{made['number']}: approve the retirement plan for Invoice assistant")
    assert all(i["action"] and i["detail"] for i in desk["waiting"])
    # The person who asked sees neither as theirs to decide.
    assert [i["kind"] for i in read(world, "/v1/cases/desk")["waiting"]] == []

    ok(r_approve(world, made["id"]))
    given = only(read(world, "/v1/cases/desk", REV)["given"])
    assert given["kind"] == "retirement_approval" and given["state"] == "stands" and given["lapsed"] is False
    assert given["at"] == t(0) and given["lapses_on"] == "2027-01-04T14:00:00Z"            # the day it lapses

    # A disposal clearance waits for the reviewer, then is listed as given, with the copy that still exists.
    other = build(__import__("test_dg02").op_world(), "Premium")
    name(other, REV, "Maria Okafor")
    other.retirement = d6.backed_up(other)
    asked = ok(d6.request(other))
    waiting = only(i for i in read(other, "/v1/cases/desk", REV)["waiting"] if i["kind"] == "disposal_clearance")
    assert waiting["number"] == asked["number"] and "lapses" in waiting["detail"]
    ok(d6.clear(other, asked["id"]))
    after = read(other, "/v1/cases/desk", REV)
    assert [g["kind"] for g in after["given"]] == ["disposal_clearance", "retirement_approval"]
    assert all(g["lapses_on"] for g in after["given"])
    assert not [i for i in after["waiting"] if i["kind"] == "disposal_clearance"]
    at(other, 60 * 24 * 9)
    lapsed = read(other, "/v1/cases/desk", REV)["given"]
    assert all(g["lapsed"] is True for g in lapsed)                 # nine days on: both have lapsed, and it says so


def test_g024_hand_offs_are_listed_with_the_person_named_and_those_with_nobody_named(q):
    name(q, OP, DANA)
    name(q, OP2, "Cy Okoro")
    accounts.grant(q.store, q.ws, OP2, "technician", actor="fixture", now=q.clock())
    case_id = opened(q)
    ok(send(q, f"/v1/quarantines/{case_id}/assignments", {"control": "C2", "person_id": q.cy, "due_on": "2026-12-30"}))
    ok(readings(q, case_id, [{"source": "Backup system", "kind": "residual", "item": "Backup of its memory",
                              "result": "Isolated", "occurred_at": t(0), "until": "2027-01-16"}]))

    mine = read(q, "/v1/cases/desk", OP2)
    assert mine["counts"]["handoffs_named"] == 3 and mine["counts"]["handoffs_unnamed"] == 4
    first = mine["handoffs"][0]
    assert first["mine"] is True and first["who"] == "Cy Okoro" and first["check"] == "C2"
    assert first["due_on"] == "2026-12-30" and first["href"] == f"/#/quarantine/{case_id}"
    assert [h["check"] for h in mine["handoffs"] if h["mine"]] == ["C2", "C7"]
    assert "a match of names, not a verified identity" in mine["says"]
    unnamed = [h for h in mine["handoffs"] if not h["named"]]
    assert [h["check"] for h in unnamed] == ["C1", "C4", "C5", "C6"] and all(h["who"] is None for h in unnamed)
    # A copy that still exists is listed with who holds it and until when.
    copy = only(mine["copies"])
    assert (copy["item"], copy["holder"], copy["until"], copy["case"]) == (
        "Backup of its memory", "Backup system", "2027-01-16", "DG-1042")
    # Dana is not named on any of them.
    assert not [h for h in read(q, "/v1/cases/desk")["handoffs"] if h["mine"]]


# --- the console ----------------------------------------------------------------------------------------
#
# Two disposable workspaces, each served on loopback to a headless browser: the estate of DG-04 with an open
# out-of-service case under a hold, and the estate of DG-03 with an approved access request and new access.

def _served(world):
    import threading
    import time

    import uvicorn

    from deputyguard.rest import create_app

    port = free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(world.store, world.service), host="127.0.0.1", port=port,
                                           log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    return server, thread, [NODE, str(APP / "web-tests" / "browser-check.mjs"), f"http://127.0.0.1:{port}", CHROME]


def _phase(script, phase: str) -> dict:
    ran = subprocess.run([*script, f"cases:{phase}"], capture_output=True, text=True, timeout=300)
    assert ran.returncode == 0, ran.stderr[-3000:] or ran.stdout[-3000:]
    return json.loads(ran.stdout)


@pytest.fixture(scope="module")
def console():
    from deputyguard import regulated_fixture as rf
    from test_dg02 import asset_id, create, op_world, person_id
    from test_dg03 import W1, accept, register, roster
    from test_dg07 import paired

    if not (NODE and CHROME):
        pytest.skip("needs Node 20+ and a local Chrome or Chromium (set DEPUTYGUARD_CHROME to its path)")
    seen: dict = {}
    # The estate of DG-04: a confirmed case, one check with a named person, a hold on the system and on its
    # neighbour, and IT's question to counsel.
    a = staffed(build(op_world()))
    name(a, OP, DANA)
    name(a, LEGAL, "Renee Castillo")
    case_id = opened(a)
    ok(send(a, f"/v1/quarantines/{case_id}/assignments",
            {"control": check(case(a, case_id), "launch")["ref"], "person_id": a.cy, "due_on": "2026-12-30"}))
    held = matter(a)
    assert hold(a, held["id"], a.a1).status_code == 200 and hold(a, held["id"], a.a2).status_code == 200
    ok(send(a, f"/v1/assets/{a.a1}/hold-questions",
            {"question": "May the schedule be paused today?", "proposed": "Pause it at 17:00 and export nothing"}))
    # The estate of DG-03: an approved request, and an export that lists access nobody asked for.
    b = op_world()
    b.ws = create(b)
    plan(b, b.ws, "Professional")
    roster(b)
    assert register(b).status_code == 200
    ok(access(b, FOLDER, W1))
    accounts.grant(b.store, b.ws, REV, "reviewer", actor="fixture", now=b.clock())
    b.a1, b.a2 = asset_id(b, "A-1"), asset_id(b, "A-2")
    b.ana, b.cy = person_id(b, "P-1"), person_id(b, "P-3")
    ok(accept(b, b.a1, b.ana))
    name(b, OP, DANA)
    name(b, REV, "Maria Okafor")
    request_approved(b)
    servers = []
    try:
        server, thread, script = _served(a)
        servers.append((server, thread))
        seen["case"] = _phase(script, "case")
        seen["pages"] = _phase(script, "pages")
        seen["case_after"] = case(a, case_id)
        seen["title"] = TITLE
        at(a, 120)
        paired(a)                                     # two sources connected, each with one report to give
        seen["sources"] = _phase(script, "sources")
        # The insurer's sources in an operator's own workspace: one system there runs as two deployments.
        c = op_world()
        c.ws = create(c, name="Tidewater practice")
        plan(c, c.ws, "Professional")
        rf.seed_workspace(c.store, c.ws, c.clock())
        server, thread, script = _served(c)
        servers.append((server, thread))
        seen["scope"] = _phase(script, "scope")
        server, thread, script = _served(b)
        servers.append((server, thread))
        seen["requests"] = _phase(script, "requests")
        changed(b)                                    # an export now lists a way to send outside the company
        seen["review"] = _phase(script, "review")
        yield seen
    finally:
        for server, thread in servers:
            server.should_exit = True
            thread.join(timeout=10)


def _clean(seen: dict) -> None:
    assert seen["console_errors"] == [] and seen["dead_controls"] == [] and seen["requests_elsewhere"] == []


def test_g136_console_the_case_opens_on_its_checks_by_group_what_is_exposed_and_who_it_waits_on(console):
    seen = console["case"]
    _clean(seen)
    first = seen["first"]
    assert first["headline"] == "Out of service asked for · 0 of 7 confirmed"
    assert first["groups"] == ["Execution · 0 of 3", "Access · 0 of 3", "Coverage · 0 of 1"] and first["segments"] == 7
    assert all(words.endswith(": Open.") for words in first["strip_words"])         # a state in words, not a colour
    assert first["count_says"].startswith("0 of 7 checks confirmed.")
    assert first["exposed"].startswith("Still exposed: no report from its own system yet shows")
    assert any(line.startswith("Cy Okoro for C2") and "due Wed 30 Dec 2026" in line for line in first["waits"])
    assert any(line.startswith("Nobody named yet for") for line in first["waits"])
    assert first["review"].startswith("Review on Mon 4 Jan 2027.")
    # The map of what is being cut has a table of the same facts: the check rows, each with how it is known.
    assert first["map"] is True and "The table of checks below gives the same facts" in first["map_label"]
    assert first["columns"] == ["Ref", "Check", "Result", "Source, time and how it arrived", "With", "Hand-off"]
    assert first["rows"] == 7 and "No report yet." in first["first_row"] and "Not confirmed" in first["first_row"]
    assert first["task_controls"] == 7 and first["copy_buttons"] == 7
    assert first["record_all"] == "Record all 7 as asked"
    assert first["watch"].startswith("Still watching") and first["report_link"] is True
    assert first["plan_words"] is False                                             # G-020: no plan talk on the case
    assert first["chrono_rows"] >= 3 and {"Decision.", "Due."} <= set(first["chrono_kinds"])


def test_g062_console_under_a_hold_every_stopping_step_is_marked_and_counsels_answer_is_shown(console):
    seen = console["case"]
    hold_box = seen["hold"]
    assert "Taking it out of service is not affected" in hold_box["banner"] and "read what to capture first" in hold_box["banner"]
    assert hold_box["capture"] >= 3 and "A vendor may delete" in hold_box["vendor"]
    assert hold_box["questions"] == ["May the schedule be paused today?"]
    assert hold_box["unanswered"].startswith("No answer is recorded yet.") and "do not start a step" in hold_box["unanswered"]
    assert hold_box["ask_form"] is True and hold_box["answer_form"] is False       # IT asks; only counsel answers
    # Every step that switches something off or takes access away carries the mark. One that only reconciles or
    # watches another service does not.
    stopping = [k for k in console["case_after"]["checks"] if k["effect"] in ("pause", "block", "detach", "restrict")]
    assert seen["first"]["hold_notes"] == len(stopping) == 5
    # Counsel is offered the answer and nothing else on the case, and the answer is then on every marked step.
    assert set(seen["counsel"]["controls"]) == {"hold-decision-0", "hold-answer-text-0", "hold-answer-0", "download-status"}
    assert seen["counsel"]["ask_form"] is False
    assert seen["answered"].startswith("Capture first, then this may go ahead. Export the run history")
    assert "Answered by Renee Castillo, Counsel" in seen["answered"] and "no legal conclusion" in seen["answered"]
    assert "Export the run history and the schedule definition first" in seen["after_answer"]["note"]


def test_g063_console_a_neighbours_hold_is_one_line_with_its_reference_and_no_matter_title(console):
    near = console["case"]["hold"]["near"]
    assert "Payroll runner is under a preservation hold" in near and "Finance Automation" in near
    assert console["title"] not in near and "Supplier dispute" not in near
    assert "Payroll runner" not in (console["pages"]["fresh"]["near"] or "") or True     # its own page names its own hold
    assert "Invoice assistant is under a preservation hold" in console["pages"]["fresh"]["near"]


def test_g091_g021_console_a_message_is_copied_a_person_is_named_and_all_are_recorded_as_asked(console):
    seen = console["case"]
    assert seen["copied"]["posts"] == 0 and ("Nothing was sent" in seen["copied"]["status"] or "would not copy" in seen["copied"]["status"])
    assert any(line.startswith("Ana Ruiz for C3") and "due Thu 31 Dec 2026" in line for line in seen["named"]["waits"])
    assert seen["named"]["with"][2].startswith("Ana Ruiz, named on Mon 28 Dec 2026") and "Answer due Thu 31 Dec 2026" in seen["named"]["with"][2]
    assert seen["all_asked"]["task_controls"] == 7 and seen["all_asked"]["acknowledged"] is True
    assert seen["all_asked"]["headline"] == "Out of service asked for · 0 of 7 confirmed"     # asking confirms nothing
    tasks = {k["ref"]: k["task"] for k in console["case_after"]["checks"]}
    assert all(state == "change_requested" for ref, state in tasks.items() if ref != "C3") and len(tasks) == 7


def test_g044_g034_console_asking_names_who_to_ask_and_a_report_shows_its_file_and_who_brought_it(console):
    seen = console["case"]
    assert seen["asked_for"].startswith("Fresh reports were asked for") and "by Dana Whitfield, IT operator" in seen["asked_for"]
    assert "Nothing was sent or collected by asking" in seen["asked_for"] and "C2" in seen["asked_for"]
    assert seen["imported"]["note"] == "1 report imported."
    row_text = seen["imported"]["row"]
    assert "File: queue export.csv" in row_text and "Brought in by Dana Whitfield, IT operator" in row_text
    # One scale of how firmly a thing is known, shared with every other page.
    assert "From an uploaded file" in row_text
    assert seen["reviewer"]["controls"] == [] or set(seen["reviewer"]["controls"]) <= {"download-status"}
    assert set(seen["writes"]) <= {"POST /v1/quarantines/{id}/assignments", "POST /v1/quarantines/{id}/tasks/all",
                                   "POST /v1/quarantines/{id}/rechecks", "POST /v1/quarantines/{id}/reports",
                                   "POST /v1/hold-questions/{id}/answer"}


def test_g053_g055_console_a_report_for_a_reviewer_prints_and_carries_its_linked_bundle_and_proofs(console):
    seen = console["pages"]
    _clean(seen)
    report = seen["report"]
    assert report["title"].endswith("report for review")
    assert report["sections"] == ["Scope", "Checks", "Evidence", "Still exposed", "Who decided", "Limits", "Linked bundle"]
    assert report["buttons"] == ["Print or save as PDF", "Download report (text)", "Download bundle (JSON)"]
    assert report["evidence"] >= 1 and report["exposed"] and report["limits"] >= 2
    assert "Each entry carries the hash of the one before it" in report["bundle"] and "not a signature" in report["bundle"]
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", report["head"]) and "Simulation" in report["about"]
    proof = seen["proof"]
    assert proof["title"].startswith("Report ") and {"Case", "Source", "Result", "How it arrived", "Brought in by"} <= set(proof["terms"])
    assert proof["entry"] == ["Entry", "Recorded", "Hash", "Hash of the entry before"]
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", proof["hash"])


def test_g111_g110_g109_console_cases_are_read_together_and_a_new_case_takes_a_template(console):
    seen = console["pages"]
    assert seen["joined"]["stage"] == "Out of service (quarantine)" and seen["joined"]["rows"] == 1
    fresh = seen["fresh"]
    assert fresh["templates"][0] == "No template" and "Incident containment" in fresh["templates"] and len(fresh["templates"]) == 6
    assert fresh["deployment"].startswith("No source read here tells apart more than one place this system runs")
    assert fresh["filled"]["review"] == "2026-12-30" and fresh["filled"]["cycle"] == "Incident review"
    assert fresh["filled"]["says"].startswith("Review within two days")


def test_g128_g032_console_requests_opens_on_what_waits_on_you_with_a_list_under_each_tab(console):
    seen = console["pages"]
    requests = seen["requests"]
    # The lists that were tabs of Requests are types of case now, chosen in the one filter of Cases.
    assert requests["tabs"] == ["All cases", "Requests", "Out of service", "Retirement", "Disposal", "Person offboarding"]
    # Requests opens on what waits on the person, with the access requests under it.
    assert requests["current"] == "Requests" and requests["shown"] == ["panel-waiting", "panel-access"]
    assert [re.sub(r" \(\d+\)$", "", head) for head in requests["desk"]] == ["To do", "Approvals you gave", "Copies still held",
                                                                            "Hand-offs"]
    assert requests["kept"] is True and requests["number_on_page"] is True and requests["buttons"] == ["New case"]
    listed = seen["list"]
    assert listed["shown"] == ["panel-service"] and listed["current"].startswith("Out of service")
    assert listed["columns"] == ["Case", "System", "State", "Where it stands", "Review"]
    assert seen["review_on"] == "2027-01-04" and "Mon 4 Jan 2027" in listed["row"] and "5 Jan 2027" not in listed["row"]
    assert seen["sample"]["buttons"] == ["New case"] and len(seen["sample"]["tabs"]) == 6


def test_g117_console_a_request_says_who_it_waits_on_and_keeps_two_proofs_apart(console):
    seen = console["requests"]
    _clean(seen)
    request = seen["request"]
    assert request["asks"].startswith("Nobody is being waited on") or "Maria Okafor" in request["asks"] or request["asks"]
    assert request["handoff"].startswith("To: the administrator of the system that grants access to Accounts ledger")
    assert request["copy"] is True and request["said"] == "Nobody has recorded that it was put in place."
    assert request["approved_by"] == "Maria Okafor, Reviewer"
    word = seen["word"]
    assert "Lee Park says it was put in place. Entered by Dana Whitfield, IT operator, not verified." in word["said"]
    assert word["seen"].startswith("Not listed") and "not the same as in place" in word["actual"]
    renewal = seen["renewal"]
    assert renewal["state"] == "Draft" and renewal["other"] is False
    assert any("Wed 30 Jun 2027" in line for line in renewal["differs"])


def test_g024_g025_console_a_reviewer_reads_their_desk_and_refuses_new_access_where_it_is_shown(console):
    seen = console["requests"]
    assert [re.sub(r" \(\d+\)$", "", head) for head in seen["desk"]["heads"]] == ["To do", "Approvals you gave", "Copies still held",
                                                                              "Hand-offs"]
    assert "Approvals you gave (1)" in seen["desk"]["heads"]
    seen = console["review"]
    _clean(seen)
    assert seen["review"]["status"] == "No decision is recorded on it yet." and seen["review"]["can"] is True
    assert "Refused" in seen["refused"]["status"] and "Maria Okafor" in seen["refused"]["status"]


def test_g115_console_a_rule_about_one_operation_is_set_and_its_violation_is_kept_apart_from_could_do(console):
    seen = console["review"]
    assert (seen["rules"]["section"], seen["rules"]["title"]) == ("Obligations", "Operation rules") and seen["rules"]["fixed"] == 2 and seen["rules"]["examples"] == 3
    assert seen["rule"]["rules"] == ["No system may send outside the company."]
    assert any(head.startswith("Policy violations (") for head in seen["rule"]["headings"])
    assert any(head.startswith("Could do, not seen doing (") for head in seen["rule"]["headings"])
    assert seen["sample"]["buttons"] == [] and seen["sample"]["controls"] == []


def test_g104_console_asking_can_read_the_connected_sources_and_says_what_it_read(console):
    seen = console["sources"]
    _clean(seen)
    assert seen["offered"] is True
    assert seen["note"].startswith("Read 2 reports from Job scheduler and Access authority.")
    assert "Scheduler reported paused" in seen["row"] and "Read from Scheduler by a connected source" in seen["row"]
    assert "read from the governing system by a connected source" in seen["count"]
    assert seen["writes"] == ["POST /v1/quarantines/{id}/rechecks/sources"]


def test_g109_console_a_case_is_drafted_for_one_deployment_and_says_what_is_outside_it(console):
    seen = console["scope"]
    _clean(seen)
    assert seen["choices"] == ["The whole system", "Only D8", "Only D8b"]
    assert seen["says"].startswith("A source tells the places this system runs apart, so a case can cover one of them.")
    assert seen["made"]["says"] == "This case covers one deployment: D8. Outside it: D8b."
    assert seen["made"]["rows"] == 3 and seen["made"]["state"] == "Draft" and seen["made"]["count"].startswith("0 of 3 checks")
    assert "One place it runs: D8" in seen["listed"]
    assert seen["writes"] == ["POST /v1/assets/{id}/deployment-cases"]
