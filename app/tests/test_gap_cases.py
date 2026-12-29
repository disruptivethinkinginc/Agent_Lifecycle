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
    # The check says what stands behind it: a file a person brought in, not a read of the system itself.
    c1 = check(after, "start")
    assert c1["state"] == "verified" and c1["basis"] == {
        "basis": "file", "by": f"{DANA}, IT operator", "source": "Scheduler", "at": t(120),
        "file": "scheduler export.csv"}
    assert [r["id"] for r in c1["reports"]] == [good["id"]]
    assert check(after, "launch")["basis"]["basis"] == "open"
    assert after["basis_counts"] == {"system": 0, "file": 1}
    assert "0 read from the governing system by a connected source, 1 from a file a person brought in" in (
        after["count_says"])
    assert "from a file a person brought in" in after["status_report"]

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
