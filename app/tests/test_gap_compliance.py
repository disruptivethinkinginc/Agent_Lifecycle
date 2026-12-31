"""Gap package ``compliance``: reviews, samples, evidence gaps and what is handed to an examiner.

Acceptance tests for the gaps this package closes. Everything is synthetic and local. Nothing here is a control
in production: no sample is a finding, no register row is met by default, a preview is never a filing, nothing
is sent to anyone, and no output is a legal conclusion.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

from deputyguard import accounts
from deputyguard import regulated_fixture as rf
from deputyguard.authz import AuthContext, context_for_principal
from deputyguard.errors import SelfApproval

from conftest import only
from test_dg02 import OP, events, ok, read, send, status
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)
from test_dg02c import AUD, CCO, LEGAL, exam, frozen
from test_dg02c import x  # noqa: F401  (an operator's own workspace holding the synthetic insurer's sources)
from test_dg03 import err
from test_dg04 import at

WEB = Path(__file__).resolve().parents[1] / "deputyguard" / "web"
INS = "ins"                                   # the regulated sample workspace
SAMPLE = {"cco": "ins-cco", "audit": "ins-audit", "counsel": "ins-counsel", "it": "ins-it"}
AUDITOR_NAME, OFFICER_NAME = "Ines Carver", "Paulo Reyes"
TWELVE = [row[0] for row in rf.SAMPLED]


@pytest.fixture
def named(x):  # noqa: F811
    """The practice workspace, where the auditor and the compliance officer have said who they are."""
    accounts.name_person(x.store, AUD, AUDITOR_NAME)
    accounts.name_person(x.store, CCO, OFFICER_NAME)
    return x


def judgment(world, exam_id: str, who: str = AUD, **over):
    return frozen(world, exam_id, who=who, method="judgment", size=None, seed=None, selected=TWELVE,
                  rationale="The examiner's twelve", **over)


def gaps(world, exam_id: str, who: str = CCO) -> dict:
    return read(world, f"/v1/exams/{exam_id}/gaps", who)


def revisions(world, exam_id: str, who: str = CCO) -> dict:
    return read(world, f"/v1/exams/{exam_id}/sample-revisions", who)


def row_of(world, exam_id: str, who: str = CCO) -> dict:
    return only(e for e in read(world, "/v1/exams", who)["exams"] if e["id"] == exam_id)


def person(world, name: str, who: str = CCO) -> str:
    return only(p["id"] for p in read(world, "/v1/owners", who)["owners"] if p["display_name"] == name)


def system(world, key: str, who: str = CCO) -> str:
    return only(a["id"] for a in read(world, "/v1/agents", who, limit=200)["agents"] if a["key"] == key)


# --- G-069: every sample is kept, one is relied on, and a working sample is private ---------------------------

def test_g069_a_new_sample_replaces_nothing_and_every_revision_is_listed_with_who_drew_it(named):
    x = named  # noqa: F811
    made = ok(exam(x))
    first = ok(frozen(x, made["id"]))
    before, row = gaps(x, made["id"]), row_of(x, made["id"])
    assert (row["snapshot"], row["sample_id"], row["revisions"], row["relied_how"]) == (
        "EX-21:r1", first["id"], 1, "first_frozen")

    second = ok(frozen(x, made["id"], seed="another-label"))
    assert second["snapshot"] == "EX-21:r2" and second["selected"] != first["selected"]
    # The review's headline, its page and the Reports row are what they were.
    assert gaps(x, made["id"]) == before
    row = row_of(x, made["id"])
    assert (row["snapshot"], row["sample_id"], row["revisions"]) == ("EX-21:r1", first["id"], 2)
    assert read(x, f"/v1/exams/{made['id']}/population", AUD)["snapshot"] == "EX-21:r1"

    listed = revisions(x, made["id"])
    assert [(r["snapshot"], r["relied"], r["method"], r["seed"]) for r in listed["revisions"]] == [
        ("EX-21:r1", True, "random", "EX-21-seed-7"), ("EX-21:r2", False, "random", "another-label")]
    for revision in listed["revisions"]:
        assert revision["frozen_by_says"].startswith(AUDITOR_NAME) and revision["frozen_at"]
        assert revision["recorded_at"] and revision["result"]["sampled"] == 12
        assert set(revision["result"]) == {"sampled", "supported", "with_gaps", "not_found"}
    assert listed["relied"]["how"] == "first_frozen" and listed["relied"]["snapshot"] == "EX-21:r1"
    assert listed["marks"] == [] and "replaces nothing" in listed["says"]
    # The earlier sample is still there to open, and each page says whether the review relies on it.
    assert read(x, f"/v1/samples/{first['id']}", AUD)["relied"] is True
    assert read(x, f"/v1/samples/{second['id']}", AUD)["relied"] is False


def test_g069_the_review_follows_the_mark_of_a_person_with_the_right_to_and_nothing_else(named):
    x = named  # noqa: F811
    made = ok(exam(x))
    first, second = ok(frozen(x, made["id"])), ok(judgment(x, made["id"]))
    path = f"/v1/exams/{made['id']}/relied-sample"
    why = "The examiner's letter names these twelve"
    # An auditor draws samples and does not choose which one the review reports.
    assert err(send(x, path, {"sample_id": second["id"], "reason": why}, AUD)) == (403, "forbidden")
    assert err(send(x, path, {"sample_id": second["id"]}, CCO)) == (400, "invalid_request")
    assert err(send(x, path, {"sample_id": "smp_" + "0" * 20, "reason": why}, CCO)) == (404, "not_found")
    assert gaps(x, made["id"])["snapshot"] == "EX-21:r1"

    marked = ok(send(x, path, {"sample_id": second["id"], "reason": why}, CCO))
    assert [r["relied"] for r in marked["revisions"]] == [False, True]
    assert (marked["relied"]["how"], marked["relied"]["snapshot"], marked["relied"]["reason"]) == (
        "marked", "EX-21:r2", why)
    assert marked["relied"]["by_says"].startswith(OFFICER_NAME)
    assert only(marked["marks"])["snapshot"] == "EX-21:r2"
    # Headline, page and Reports row follow the mark.
    after, row = gaps(x, made["id"]), row_of(x, made["id"])
    assert (after["snapshot"], after["sampled"], after["supported"]) == ("EX-21:r2", 12, 9)
    assert (row["snapshot"], row["sample_id"], row["relied_how"]) == ("EX-21:r2", second["id"], "marked")
    assert read(x, f"/v1/samples/{second['id']}", AUD)["relied_mark"]["reason"] == why
    assert err(send(x, path, {"sample_id": second["id"], "reason": why}, CCO)) == (409, "already_relied")

    # Freezing a third changes nothing, and nobody marks a sample they drew themselves.
    third = ok(frozen(x, made["id"], who=CCO, seed="drawn-by-the-officer"))
    assert third["snapshot"] == "EX-21:r3" and gaps(x, made["id"]) == after
    assert err(send(x, path, {"sample_id": third["id"], "reason": why}, CCO)) == (403, "self_approval")
    # Marking the first again is a new mark. The earlier one stays in the record.
    back = ok(send(x, path, {"sample_id": first["id"], "reason": "Back to the drawn sample"}, CCO))
    assert [m["snapshot"] for m in back["marks"]] == ["EX-21:r2", "EX-21:r1"]
    assert gaps(x, made["id"])["snapshot"] == "EX-21:r1" and len(events(x, x.ws, "sample_relied")) == 2


def test_g069_a_working_sample_is_private_to_its_drawer_and_changes_nothing_anyone_else_sees(named):
    x = named  # noqa: F811
    made = ok(exam(x))
    first = ok(frozen(x, made["id"]))
    before, listed_before = gaps(x, made["id"]), revisions(x, made["id"])

    mine = ok(send(x, f"/v1/exams/{made['id']}/working-samples",
                   {"method": "random", "size": 5, "seed": "my-own-look"}, AUD))
    assert (mine["snapshot"], mine["private"], mine["relied"], len(mine["selected"])) == ("EX-21:w1", True, False, 5)
    assert "Only the person who drew it" in mine["says"]
    # Nobody else can see it, open it, mark it or hand it over. Nothing they read has changed.
    assert status(x, f"/v1/samples/{mine['id']}", CCO) == (404, "not_found")
    assert read(x, f"/v1/samples/{mine['id']}", AUD)["selected"] == mine["selected"]
    assert revisions(x, made["id"]) == listed_before and gaps(x, made["id"]) == before
    assert row_of(x, made["id"])["revisions"] == 1 and row_of(x, made["id"])["sample_id"] == first["id"]
    own = revisions(x, made["id"], AUD)
    assert [r["snapshot"] for r in own["working"]] == ["EX-21:w1"] and len(own["revisions"]) == 1
    assert err(send(x, f"/v1/exams/{made['id']}/relied-sample",
                    {"sample_id": mine["id"], "reason": "Prefer this one"}, CCO)) == (404, "not_found")
    assert err(send(x, "/v1/releases", {"kind": "sample", "subject_id": mine["id"], "recipient": "Examiner",
                                        "format": "csv"}, CCO)) == (404, "not_found")
    # The next shared sample still takes the next revision number.
    assert ok(frozen(x, made["id"], seed="shared-again"))["snapshot"] == "EX-21:r2"
    assert err(send(x, f"/v1/exams/{made['id']}/working-samples",
                    {"method": "random", "size": 5, "seed": "x"}, OP)) == (403, "forbidden")


def test_g069_a_preview_shows_what_would_be_drawn_and_stores_nothing(named):
    x = named  # noqa: F811
    made = ok(exam(x))
    path, stored = f"/v1/exams/{made['id']}/sample-previews", len(events(x, x.ws))
    shown = ok(send(x, path, {"method": "random", "size": 12, "seed": "EX-21-seed-7", "keep": "shared"}, AUD))
    assert (shown["recorded"], shown["would_be"], shown["private"], shown["changes_headline"]) == (
        False, "EX-21:r1", False, True)
    assert shown["population"] == {"count": 20} and "Nothing has been stored yet" in shown["says"]
    assert len(events(x, x.ws)) == stored and revisions(x, made["id"])["revisions"] == []
    # Freezing with the same choices gives exactly what the preview showed.
    assert ok(frozen(x, made["id"]))["selected"] == shown["would_select"]
    again = ok(send(x, path, {"method": "random", "size": 12, "seed": "second", "keep": "shared"}, AUD))
    assert (again["would_be"], again["changes_headline"]) == ("EX-21:r2", False)
    assert "would not change" in again["says"]
    own = ok(send(x, path, {"method": "judgment", "selected": TWELVE[:3], "rationale": "Three to look at",
                            "keep": "working"}, AUD))
    assert (own["would_be"], own["private"], own["would_select"]) == ("EX-21:w1", True, sorted(TWELVE[:3]))
    assert err(send(x, path, {"method": "random", "size": 500, "seed": "s"}, AUD)) == (400, "invalid_request")
    assert err(send(x, path, {"method": "random", "size": 5, "seed": "s", "keep": "public"}, AUD)) == (400, "invalid_request")
    assert err(send(x, path, {"method": "random", "size": 5, "seed": "s"}, OP)) == (403, "forbidden")


# --- G-070: the method is published, and a hand-picked sample is never "drawn again" ---------------------------

def redraw(label: str, population: list[str], size: int) -> list[str]:
    """The published steps, written out with nothing of the product's."""
    value = {ref: hashlib.sha256(f"{label}\x1f{ref}".encode("utf-8")).hexdigest() for ref in sorted(population)}
    return sorted(sorted(sorted(population), key=lambda ref: value[ref])[:size])


def test_g070_a_random_sample_can_be_drawn_again_outside_the_product_from_the_published_steps(named):
    x = named  # noqa: F811
    method = read(x, "/v1/sampling-method", AUD)
    assert method["name"] and len(method["steps"]) == 5
    text = " ".join(method["steps"])
    assert "SHA-256" in text and "U+001F" in text and "ascending" in text and "first N" in text
    assert set(method["notes"]) == {"label", "stratification", "judgment"}
    check = method["check"]
    assert redraw(check["label"], check["population"], check["size"]) == check["sample"]
    assert check["values"] == {ref: hashlib.sha256(f"{check['label']}\x1f{ref}".encode()).hexdigest()
                               for ref in check["population"]}

    made = ok(exam(x))
    drawn = ok(frozen(x, made["id"], exclusions=[{"ref": "UWD-0433", "reason": "Withdrawn by the applicant"}]))
    assert redraw(drawn["seed"], drawn["population"]["refs"], drawn["size"]) == drawn["selected"]
    assert (drawn["method_name"], drawn["how_to_redraw"]) == (method["name"], method["steps"])
    assert drawn["redraw"]["applies"] is True and drawn["redraw"]["matches"] is True
    assert drawn["frozen_by_says"].startswith(AUDITOR_NAME) and re.fullmatch(r"sha256:[0-9a-f]{64}", drawn["digest"])
    assert "Left out one by one" in drawn["inclusion"]["excluded_rule"]


def test_g070_a_hand_picked_sample_says_there_is_nothing_to_redraw(named):
    x = named  # noqa: F811
    made = ok(exam(x))
    picked = ok(judgment(x, made["id"]))
    assert picked["redraw"]["applies"] is False and picked["redraw"]["matches"] is None
    assert "nothing to redraw" in picked["redraw"]["says"]
    for words in (picked["says"], picked["redraw"]["says"], " ".join(picked["how_to_redraw"])):
        assert "same decisions" not in words and "Drawn again" not in words and "Drawing it again" not in words
    assert picked["method_name"] == "Chosen by judgment" and picked["frozen_by_says"].startswith(AUDITOR_NAME)
    # A sign-in that has not said who it is is a role with no person recorded, never a bare key.
    other = ok(frozen(x, made["id"], who=CCO.replace("compliance", "compliance"), seed="by-the-officer"))
    assert other["frozen_by_says"].startswith(OFFICER_NAME)


def test_g070_the_drawer_is_a_role_with_no_person_recorded_until_they_say_who_they_are(x):  # noqa: F811
    made = ok(exam(x))
    drawn = ok(frozen(x, made["id"]))
    assert drawn["frozen_by_says"] == "the internal audit role, no person recorded"
    assert drawn["frozen_by"] == AUD


# --- G-071: where the population comes from, and what is outside it --------------------------------------------

def test_g071_the_population_states_its_rule_its_sources_and_what_cannot_be_in_it(named):
    x = named  # noqa: F811
    made = ok(exam(x))
    ok(judgment(x, made["id"]))
    seen = read(x, f"/v1/exams/{made['id']}/decision-population", AUD)
    assert (seen["in_source"], seen["in_period"], seen["outside_period"], seen["sampled"], seen["not_sampled"]) == (
        20, 20, 0, 12, 8)
    assert seen["period"] == ["2026-01-01", "2026-12-31"] and "2026-01-01 to 2026-12-31" in seen["rule"]
    assert seen["sources"] and all(s["last_complete_at"] and s["status"] for s in seen["sources"])
    assert seen["sources"][0]["label"] in seen["rule"]
    assert sum(seen["by_activity"].values()) == 20 and set(seen["by_activity"]) == {"pricing", "underwriting"}
    assert sum(seen["by_outcome"].values()) == 20 and sum(s["decisions"] for s in seen["by_system"]) == 20
    outside = " ".join(seen["outside"])
    assert "pricing, underwriting" in outside and "Any other kind of business has no decision source" in outside
    assert "not known to DeputyGuard" in outside
    # Systems in the register that issued nothing the source lists are named, as what the source shows.
    assert seen["silent_systems"] and "not proof that they issued none" in outside
    assert seen["stated"] is None and seen["reconciliation"]["state"] == "not_recorded"
    assert "not a count of the book of business" in seen["says"]


def test_g071_a_person_states_what_is_outside_and_reconciles_to_the_business_systems_own_count(named):
    x = named  # noqa: F811
    made = ok(exam(x))
    path = f"/v1/exams/{made['id']}/scope"
    body = {"covers": "Underwriting and pricing decisions issued in 2026",
            "outside": [{"what": "Claims", "why": "No decision source is connected for claims"}],
            "control_total": 23, "control_source": "Underwriting system"}
    assert err(send(x, path, body, AUD)) == (403, "forbidden")
    assert err(send(x, path, {**body, "control_source": None}, CCO)) == (400, "invalid_request")
    assert err(send(x, path, {**body, "outside": [{"what": "Claims"}]}, CCO)) == (400, "invalid_request")

    stated = ok(send(x, path, body, CCO))
    assert stated["stated"]["covers"] == body["covers"] and stated["stated"]["outside"] == body["outside"]
    assert stated["stated"]["basis"] == f"Entered by {OFFICER_NAME}, Compliance officer, not verified"
    rec = stated["reconciliation"]
    assert (rec["state"], rec["entered"], rec["counted"], rec["difference"]) == ("differs", 23, 20, 3)
    assert "differ by 3" in rec["says"] and rec["basis"].endswith("not verified")
    matched = ok(send(x, path, {**body, "control_total": 20}, CCO))
    assert matched["reconciliation"]["state"] == "matches" and matched["stated"]["revisions"] == 2
    assert read(x, f"/v1/exams/{made['id']}/decision-population", AUD)["stated"]["outside"][0]["what"] == "Claims"


# --- G-021: an evidence gap names the person it is with ----------------------------------------------------------

def open_case(world, exam_id: str, ref: str = rf.DECLINED_NO_REVISION, gap: str = "vendor_revision") -> dict:
    decision = only(d for d in gaps(world, exam_id)["decisions"] if d["ref"] == ref)
    return ok(send(world, "/v1/exceptions", {
        "exam_id": exam_id, "decision_id": decision["id"], "gap": gap,
        "owner_id": person(world, "Soren Halvorsen"),
        "interim_protection": "Decisions that use this score are reviewed by a second underwriter",
        "due": "2027-01-11"}, CCO))


def test_g021_a_gap_with_a_case_names_a_person_a_date_and_a_case_and_one_without_says_nobody(named):
    x = named  # noqa: F811
    made = ok(exam(x))
    ok(judgment(x, made["id"]))
    opened = open_case(x, made["id"])
    seen = {d["ref"]: d for d in gaps(x, made["id"])["decisions"]}
    with_case = seen[rf.DECLINED_NO_REVISION]
    assert with_case["assigned"] == {
        "name": "Soren Halvorsen", "since": opened["opened_at"], "due": "2027-01-11", "case": opened["number"],
        "case_id": opened["id"], "state": "open"}
    # A gap nobody was given keeps the role that usually answers it, and says no person has it.
    assert seen["UWD-0981"]["assigned"] is None and seen["UWD-0981"]["responsible"] == "Vendor manager"
    assert seen[rf.DECLINED_COMPLETE]["assigned"] is None and seen[rf.DECLINED_COMPLETE]["supported"] is True
    # Every row carries every reference, so the table can be handed over as it stands.
    assert with_case["references"]["vendor_revision"] == "missing"
    assert seen["UWD-0519"]["references"]["vendor_revision"] == "does not apply"
    assert seen[rf.DECLINED_COMPLETE]["references"]["human_review"] == "HR-0412"
    assert opened["opened_by_says"].startswith(OFFICER_NAME) and opened["recorded_at"]


# --- G-073: retesting after a fix --------------------------------------------------------------------------------

def closed_case(world, exam_id: str) -> dict:
    opened = open_case(world, exam_id)
    # The business system's later export carries the revision that was missing.
    rf.add_decisions(world.store, world.ws, [(rf.DECLINED_NO_REVISION, "declined", "UW-15")], world.clock())
    return ok(send(world, f"/v1/exceptions/{opened['id']}/closure",
                   {"expected_revision": opened["revision"], "note": "The provider sent the revision"}, CCO))


def test_g073_a_closed_case_is_retested_by_someone_independent_and_a_failed_retest_reopens_it(named):
    x = named  # noqa: F811
    made = ok(exam(x))
    ok(judgment(x, made["id"]))
    opened = open_case(x, made["id"])
    path = f"/v1/exceptions/{opened['id']}"
    retest = {"expected_revision": opened["revision"], "result": "passed", "note": "Checked the revision"}
    assert err(send(x, path + "/retests", retest, AUD)) == (409, "not_closed")
    assert opened["can"]["retest"] is False and opened["criteria"] is None and opened["retests"] == []

    with_criteria = ok(send(x, path + "/criteria", {
        "expected_revision": opened["revision"], "retest_due": "2027-02-15",
        "criteria": "The score's revision is on record for this decision and for the next ten that use it"}, CCO))
    assert with_criteria["criteria"].startswith("The score's revision") and with_criteria["retest_due"] == "2027-02-15"
    assert err(send(x, path + "/criteria", {"expected_revision": 1, "criteria": "x"}, AUD)) == (403, "forbidden")

    rf.add_decisions(x.store, x.ws, [(rf.DECLINED_NO_REVISION, "declined", "UW-15")], x.clock())
    closed = ok(send(x, path + "/closure", {"expected_revision": with_criteria["revision"],
                                            "note": "The provider sent the revision"}, CCO))
    assert closed["state"] == "closed" and closed["closed"]["by_says"].startswith(OFFICER_NAME)
    assert "No independent retest has been recorded" in closed["says"]
    # The officer who closed it cannot sign its retest. The auditor can.
    assert read(x, path, CCO)["can"]["retest"] is False and read(x, path, AUD)["can"]["retest"] is True
    body = {"expected_revision": closed["revision"], "result": "failed",
            "note": "Two of the next ten decisions still lack the revision"}
    assert err(send(x, path + "/retests", body, CCO)) == (403, "forbidden")
    assert err(send(x, path + "/retests", {**body, "result": "fine"}, AUD)) == (400, "invalid_request")
    assert err(send(x, path + "/retests", {**body, "expected_revision": 1}, AUD)) == (409, "stale_revision")

    failed = ok(send(x, path + "/retests", body, AUD))
    assert (failed["state"], failed["closed"], failed["reopened"]["result"]) == ("open", None, "failed")
    assert failed["reopened"]["by_says"].startswith(AUDITOR_NAME) and "Open again" in failed["says"]
    history = [h["text"] for h in failed["history"]]
    assert "Closed: the evidence is on record" in history and history[-1].startswith("Retested: failed")
    assert all(h["by_says"] and h["recorded_at"] for h in failed["history"])

    again = ok(send(x, path + "/closure", {"expected_revision": failed["revision"], "note": "Fixed at source"}, CCO))
    passed = ok(send(x, path + "/retests", {"expected_revision": again["revision"], "result": "passed",
                                            "note": "All ten carry the revision"}, AUD))
    assert passed["state"] == "closed" and passed["reopened"] is None
    assert [r["result"] for r in passed["retests"]] == ["failed", "passed"]
    assert "an independent retest passed" in passed["says"]


def test_g073_nobody_who_opened_decided_or_closed_a_case_signs_its_retest(named):
    x = named  # noqa: F811
    made = ok(exam(x))
    ok(judgment(x, made["id"]))
    closed = closed_case(x, made["id"])
    officer = context_for_principal(x.store, CCO, client="rest", workspace=x.ws)
    both = AuthContext(tenant_id=officer.tenant_id, principal=CCO, client="rest", environments=officer.environments,
                       all_environments=officer.all_environments,
                       permissions=officer.permissions | {"audit.retest"})
    with pytest.raises(SelfApproval):
        x.service.workspace.examinations.exception_retest(both, closed["id"], closed["revision"], "passed", "Fine")
    assert events(x, x.ws, "exception_retested") == []


# --- G-076: what stands behind a decision --------------------------------------------------------------------------

def test_g076_a_trace_says_where_each_record_is_kept_what_went_in_and_what_a_person_looked_up(named):
    x = named  # noqa: F811
    made = ok(exam(x))
    ok(judgment(x, made["id"]))
    decision = only(d for d in gaps(x, made["id"])["decisions"] if d["ref"] == rf.DECLINED_NO_REVISION)
    path = f"/v1/decisions/{decision['id']}"
    seen = read(x, path + "/trace", CCO)
    links = {link["link"]: link for link in seen["chain"]}
    assert links["human_review"]["state"] == "on_record" and "business system" in links["human_review"]["kept_in"]
    assert links["vendor_revision"]["state"] == "missing" and "credit-score-vendor" in links["vendor_revision"]["kept_in"]
    assert all(link["lookup"] is None for link in seen["chain"])
    assert [(i["name"].split(" (")[0], i["state"]) for i in seen["inputs"]] == [
        ("The model that issued it", "on_record"), ("A score from outside the company", "missing"),
        ("The application or record the decision was about", "not_held")]
    assert seen["system"]["key"] == "UW-15" and only(seen["reviews"])["ref"] == "EX-21"
    assert seen["sheet"][0] == f"Decision {rf.DECLINED_NO_REVISION} was declined on {seen['decided_at'][:10]}."
    assert seen["sheet"][-1].endswith("it has filled nothing in.") and re.fullmatch(r"sha256:[0-9a-f]{64}", seen["digest"])

    review = {"link": "human_review", "found": "Reviewed and overridden: the file shows a second quote",
              "kept_in": "Underwriting system", "reviewer": "M. Ortega", "outcome": "overrode", "dated": "2026-06-02"}
    assert err(send(x, path + "/lookups", review, AUD)) == (403, "forbidden")
    assert err(send(x, path + "/lookups", {**review, "link": "reason"}, CCO)) == (400, "invalid_request")
    assert err(send(x, path + "/lookups", {**review, "outcome": "liked"}, CCO)) == (400, "invalid_request")
    assert err(send(x, path + "/lookups", {**review, "dated": "2031-01-01"}, CCO)) == (400, "invalid_request")
    after = ok(send(x, path + "/lookups", review, CCO))
    looked = {link["link"]: link for link in after["chain"]}["human_review"]["lookup"]
    assert (looked["reviewer"], looked["outcome"], looked["outcome_says"]) == ("M. Ortega", "overrode", "overrode the system")
    assert looked["basis"] == f"Entered by {OFFICER_NAME}, Compliance officer, not verified"
    assert any("typed in by" in line and "not verified" in line for line in after["sheet"])

    # What a person typed about a missing link is shown beside it. The link is still missing and still a gap.
    typed = ok(send(x, path + "/lookups", {"link": "vendor_revision", "found": "The provider says 2026.2 by phone"}, CCO))
    vendor = {link["link"]: link for link in typed["chain"]}["vendor_revision"]
    assert vendor["state"] == "missing" and vendor["lookup"]["found"].startswith("The provider says")
    assert typed["reconstruction"] == "cannot_reconstruct" and gaps(x, made["id"])["supported"] == 9


def test_g076_decisions_are_searched_from_the_systems_own_page(named):
    x = named  # noqa: F811
    asset = system(x, "UW-07")
    every = read(x, f"/v1/assets/{asset}/decisions", CCO)
    assert every["readable"] is True and every["total"] == every["matching"] and every["total"] >= 8
    found = read(x, f"/v1/assets/{asset}/decisions", CCO, q="uwd-100")
    assert found["matching"] == 8 and all(d["ref"].startswith("UWD-100") for d in found["decisions"])
    assert read(x, f"/v1/assets/{asset}/decisions", CCO, q="UWD-0981")["decisions"][0]["missing"] == ["vendor_revision"]
    assert read(x, f"/v1/assets/{asset}/decisions", CCO, q="nothing-like-this")["decisions"] == []
    # An IT operator reads the system and is told plainly that decisions are not theirs to read.
    for_it = read(x, f"/v1/assets/{asset}/decisions", OP)
    assert for_it["readable"] is False and for_it["decisions"] == [] and for_it["total"] == 0


# --- G-079, G-086: evidence of testing and of oversight, and who owes it ----------------------------------------

def test_g079_nothing_is_on_record_by_default_and_each_missing_piece_gets_a_person_and_a_date(named):
    x = named  # noqa: F811
    page = read(x, "/v1/assurance-evidence", AUD)
    assert page["testing"] and {row["state"] for row in (*page["testing"], *page["oversight"])} == {"not_on_record"}
    assert page["summary"]["testing"]["on_record"] == 0 and page["summary"]["oversight"]["on_record"] == 0
    assert len(page["owed"]) == len(page["testing"]) + len(page["oversight"])
    assert all(row["who"] is None and row["due"] is None for row in page["owed"])
    assert "not requirements" in page["says"] and "No rule set is active" in page["scope_says"]

    asset = system(x, "UW-07")
    record = {"kind": "validation", "reference": "DOC-7781 in the document system", "dated": "2026-03-18",
              "asset_id": asset, "covers": "Version V7"}
    assert err(send(x, "/v1/assurance-evidence", record, AUD)) == (403, "forbidden")
    assert err(send(x, "/v1/assurance-evidence", {**record, "asset_id": None}, CCO)) == (400, "invalid_request")
    assert err(send(x, "/v1/assurance-evidence", {**record, "dated": "2031-01-01"}, CCO)) == (400, "invalid_request")
    assert err(send(x, "/v1/assurance-evidence", {**record, "kind": "magic"}, CCO)) == (400, "invalid_request")
    after = ok(send(x, "/v1/assurance-evidence", record, CCO))
    row = only(r for r in after["testing"] if r["kind"] == "validation" and r["asset"]["id"] == asset)
    assert (row["state"], row["reference"], row["dated"]) == ("on_record", "DOC-7781 in the document system", "2026-03-18")
    assert row["entered"]["basis"] == f"Entered by {OFFICER_NAME}, Compliance officer, not verified"

    asked = ok(send(x, "/v1/assurance-evidence/requests", {
        "kind": "drift_monitoring", "owner_id": person(x, "Dana Okafor"), "due": "2027-01-15", "asset_id": asset}, CCO))
    row = only(r for r in asked["testing"] if r["kind"] == "drift_monitoring" and r["asset"]["id"] == asset)
    assert (row["state"], row["asked"]["of"], row["asked"]["due"], row["asked"]["overdue"]) == (
        "asked", "Dana Okafor", "2027-01-15", False)
    owed = only(o for o in asked["owed"] if o["kind"] == "drift_monitoring" and o["asset"]["id"] == asset)
    assert (owed["who"], owed["due"]) == ("Dana Okafor", "2027-01-15")
    assert asked["summary"]["testing"]["on_record"] == 1 and asked["summary"]["testing"]["asked"] == 1
    at(x, 60 * 24 * 30)                                     # past the date, and still nothing on record
    late = only(o for o in read(x, "/v1/assurance-evidence", AUD)["owed"]
                if o["kind"] == "drift_monitoring" and o["asset"]["id"] == asset)
    assert late["overdue"] is True


def test_g086_evidence_of_oversight_is_a_reference_a_person_typed_and_never_a_met_requirement(named):
    x = named  # noqa: F811
    record = {"kind": "policy_approval", "reference": "Board minutes 2026-02, item 6", "dated": "2026-02-24"}
    assert err(send(x, "/v1/assurance-evidence", {**record, "asset_id": system(x, "UW-07")}, CCO)) == (400, "invalid_request")
    page = ok(send(x, "/v1/assurance-evidence", record, CCO))
    states = {row["kind"]: row["state"] for row in page["oversight"]}
    assert states == {"policy_approval": "on_record", "annual_report": "not_on_record", "training": "not_on_record"}
    approval = only(row for row in page["oversight"] if row["kind"] == "policy_approval")
    assert "not verified" in approval["says"] and approval["asset"] is None
    text = str(page).lower()
    assert "compliant" not in text and "requirement met" not in text and "satisfied" not in text
    asked = ok(send(x, "/v1/assurance-evidence/requests", {
        "kind": "training", "owner_id": person(x, "Dana Okafor"), "due": "2027-02-01"}, CCO))
    assert only(o for o in asked["owed"] if o["kind"] == "training")["who"] == "Dana Okafor"


# --- G-080: a service-provider view ---------------------------------------------------------------------------------

def test_g080_one_row_per_provider_with_its_systems_contract_notice_terms_and_due_diligence(named):
    x = named  # noqa: F811
    page = read(x, "/v1/providers", AUD)
    assert page["providers"] == []
    named_by = {row["name"]: row for row in page["named_by_sources"]}
    assert named_by["credit-score-vendor"]["count"] == 18          # the decisions that used its score

    body = {"name": "credit-score-vendor", "provides": "The outside credit score used in underwriting",
            "asset_ids": [system(x, "UW-15")]}
    assert err(send(x, "/v1/providers", body, AUD)) == (403, "forbidden")
    assert err(send(x, "/v1/providers", {**body, "asset_ids": ["agt_" + "0" * 20]}, CCO)) == (404, "not_found")
    first = only(ok(send(x, "/v1/providers", body, CCO))["providers"])
    assert first["missing"] == ["where the contract is kept", "its incident-notice terms",
                                "the date of the last due diligence"]
    assert only(first["systems"])["key"] == "UW-15" and first["basis"].endswith("not verified")
    full = ok(send(x, "/v1/providers", {
        **body, "contract_ref": "Contract CT-2025-031 in the contract register",
        "notice_terms": "Tells us within 72 hours (clause 14.2)", "diligence_date": "2026-05-12",
        "diligence_ref": "Vendor review VR-2026-07"}, CCO))
    row = only(full["providers"])
    assert (row["missing"], row["revisions"], row["diligence_date"]) == ([], 2, "2026-05-12")
    assert row["by_says"].startswith(OFFICER_NAME) and full["named_by_sources"] == [
        r for r in full["named_by_sources"] if r["name"] != "credit-score-vendor"]
    assert "contacts no provider" in full["says"]


# --- G-084: an audit room that ends on a date and is scoped to one review --------------------------------------

def test_g084_an_audit_room_lets_an_auditor_read_one_review_until_a_date(named):
    x = named  # noqa: F811
    one = ok(exam(x))
    two = ok(exam(x, ref="EX-22", title="Claims handling review"))
    ok(judgment(x, one["id"]))
    case = open_case(x, one["id"])
    decision = gaps(x, one["id"])["decisions"][0]
    # With no room, an auditor of the workspace reads every review.
    assert {e["ref"] for e in read(x, "/v1/exams", AUD)["exams"]} == {"EX-21", "EX-22"}

    body = {"member": AUD, "exam_id": one["id"], "ends_on": "2027-01-10"}
    assert err(send(x, "/v1/audit-rooms", body, AUD)) == (403, "forbidden")
    assert err(send(x, "/v1/audit-rooms", {**body, "member": CCO}, CCO)) == (400, "invalid_request")
    assert err(send(x, "/v1/audit-rooms", {**body, "ends_on": "2026-01-01"}, CCO)) == (400, "invalid_request")
    opened = ok(send(x, "/v1/audit-rooms", body, CCO))
    room = only(opened["rooms"])
    assert (room["number"], room["state"], room["ends_on"], room["exam"]["ref"]) == ("AR-001", "open", "2027-01-10", "EX-21")
    assert room["member_says"].startswith(AUDITOR_NAME) and room["opened"]["by_says"].startswith(OFFICER_NAME)
    assert only(opened["auditors"])["key"] == AUD

    # Inside the room: that review and what hangs off it. The other review does not exist for this sign-in.
    assert [e["ref"] for e in read(x, "/v1/exams", AUD)["exams"]] == ["EX-21"]
    assert gaps(x, one["id"], AUD)["sampled"] == 12
    assert read(x, f"/v1/decisions/{decision['id']}/trace", AUD)["ref"] == decision["ref"]
    assert [c["id"] for c in read(x, "/v1/exceptions", AUD)["cases"]] == [case["id"]]
    for path in (f"/v1/exams/{two['id']}/gaps", f"/v1/exams/{two['id']}/population",
                 f"/v1/exams/{two['id']}/sample-revisions", f"/v1/exams/{two['id']}/decision-population"):
        assert status(x, path, AUD) == (404, "not_found"), path
    mine = read(x, "/v1/audit-rooms", AUD)
    assert mine["mine"]["reviews"] == ["EX-21"] and mine["mine"]["until"] == "2027-01-10" and mine["auditors"] == []
    # The officer is not limited by somebody else's room.
    assert {e["ref"] for e in read(x, "/v1/exams", CCO)["exams"]} == {"EX-21", "EX-22"}

    at(x, 60 * 24 * 14)                                     # 11 January 2027: the day after it ended
    assert read(x, "/v1/exams", AUD)["exams"] == []
    refused = x.client.get(f"/v1/exams/{one['id']}/gaps", headers={
        "Authorization": f"Bearer local-fixture-{AUD}", "X-DeputyGuard-Workspace": x.ws})
    assert refused.status_code == 403 and "ended on 2027-01-10" in refused.json()["error"]["message"]
    assert status(x, f"/v1/decisions/{decision['id']}/trace", AUD) == (404, "not_found")
    assert read(x, "/v1/exceptions", AUD)["cases"] == []
    assert read(x, "/v1/agents", AUD, limit=5)["agents"]          # the inventory stays readable
    assert only(read(x, "/v1/audit-rooms", CCO)["rooms"])["state"] == "ended"
    assert "has ended" in read(x, "/v1/audit-rooms", AUD)["mine"]["says"]


def test_g084_a_room_can_be_closed_early_and_another_opened(named):
    x = named  # noqa: F811
    one = ok(exam(x))
    opened = ok(send(x, "/v1/audit-rooms", {"member": AUD, "exam_id": one["id"], "ends_on": "2027-01-10"}, CCO))
    room = only(opened["rooms"])
    assert err(send(x, f"/v1/audit-rooms/{room['id']}/closure", {}, AUD)) == (403, "forbidden")
    closed = ok(send(x, f"/v1/audit-rooms/{room['id']}/closure", {}, CCO))
    assert only(closed["rooms"])["state"] == "closed" and only(closed["rooms"])["closed"]["by_says"].startswith(OFFICER_NAME)
    assert err(send(x, f"/v1/audit-rooms/{room['id']}/closure", {}, CCO)) == (409, "not_open")
    assert status(x, f"/v1/exams/{one['id']}/gaps", AUD) == (403, "forbidden")
    again = ok(send(x, "/v1/audit-rooms", {"member": AUD, "exam_id": one["id"], "ends_on": "2027-02-01"}, CCO))
    assert [r["state"] for r in again["rooms"]] == ["open", "closed"]
    assert status(x, f"/v1/exams/{one['id']}/gaps", AUD) == (200, None)


# --- G-056: a release record for anything handed over -------------------------------------------------------------

def test_g056_a_release_record_names_who_handed_what_to_whom_and_sends_nothing(named):
    x = named  # noqa: F811
    made = ok(exam(x))
    sample = ok(judgment(x, made["id"]))
    assert read(x, "/v1/releases", AUD)["releases"] == []
    body = {"kind": "sample", "subject_id": sample["id"], "recipient": "Examiner (synthetic)", "format": "csv",
            "note": "Sent with the first set"}
    assert err(send(x, "/v1/releases", body, AUD)) == (403, "forbidden")
    assert err(send(x, "/v1/releases", {**body, "kind": "everything"}, CCO)) == (400, "invalid_request")
    assert err(send(x, "/v1/releases", {**body, "format": "fax"}, CCO)) == (400, "invalid_request")
    assert err(send(x, "/v1/releases", {**body, "subject_id": "smp_" + "0" * 20}, CCO)) == (404, "not_found")
    page = ok(send(x, "/v1/releases", body, CCO))
    row = only(page["releases"])
    assert (row["number"], row["kind_says"], row["recipient"], row["format_says"]) == (
        "RL-0001", "Frozen sample", "Examiner (synthetic)", "Spreadsheet (CSV)")
    assert row["fingerprint"] == sample["digest"] and row["title"] == "Frozen sample EX-21:r1"
    assert row["by_says"].startswith(OFFICER_NAME) and row["recorded_at"] and row["sent_by_deputyguard"] is False
    assert "sent nothing and filed nothing" in page["says"]
    decision = gaps(x, made["id"])["decisions"][0]
    more = ok(send(x, "/v1/releases", {"kind": "decision", "subject_id": decision["id"], "recipient": "Examiner",
                                       "format": "print"}, CCO))
    assert [r["number"] for r in more["releases"]] == ["RL-0002", "RL-0001"]
    assert more["releases"][0]["fingerprint"] == read(x, f"/v1/decisions/{decision['id']}/trace", CCO)["digest"]
    whole = ok(send(x, "/v1/releases", {"kind": "review", "subject_id": made["id"], "recipient": "Examiner",
                                        "format": "pdf"}, CCO))
    assert whole["releases"][0]["title"].startswith("EX-21") and len(events(x, x.ws, "release_recorded")) == 3


# --- reports: assembled from what is on record, and each says what is missing -----------------------------------

def preview(world, kind: str, who: str = CCO, **over):
    body = {"kind": kind, "reviewer_id": person(world, "Imani Castellanos"), **over}
    return send(world, "/v1/reports/previews", body, who)


def sections_of(report: dict) -> dict:
    return {s["key"]: s for s in report["sections"]}


@pytest.fixture
def reviewed(named):
    """The practice workspace with a review, the examiner's twelve frozen, and one gap given to a person."""
    x = named  # noqa: F811
    made = ok(exam(x))
    sample = ok(judgment(x, made["id"]))
    case = open_case(x, made["id"])
    x.exam, x.sample, x.case = made, sample, case
    return x


def test_g041_a_preview_is_never_drawn_before_one_of_its_own_sources_was_last_complete(reviewed):
    x = reviewed  # noqa: F811
    x.clock.set("2026-12-27T16:00:00Z")                      # the day before the sources were last complete
    refused = preview(x, "ai_governance_appendix", exam_id=x.exam["id"])
    assert err(refused) == (409, "sources_newer")
    message = refused.json()["error"]["message"]
    assert "2026-12-27T16:00:00Z" in message and "2026-12-28T06:00:00Z" in message
    assert events(x, x.ws, "report_previewed") == []
    x.clock.set("2026-12-28T14:00:00Z")
    assert ok(preview(x, "ai_governance_appendix", exam_id=x.exam["id"]))["generated_at"] == "2026-12-28T14:00:00Z"


def test_g041_the_sample_insurers_previews_are_drawn_after_its_sources(w):  # noqa: F811
    sources = read(w, "/v1/sources/coverage", SAMPLE["cco"])["sources"]
    newest = max(s["last_complete_at"] for s in sources if s["last_complete_at"])
    drawn = read(w, "/v1/reports/previews", SAMPLE["cco"])["reports"]
    assert drawn and all(row["generated_at"] >= newest for row in drawn)


def test_g082_the_appendix_lists_the_systems_every_sampled_decision_and_every_clock_it_counts(reviewed):
    x = reviewed  # noqa: F811
    first = ok(preview(x, "ai_governance_appendix", exam_id=x.exam["id"]))
    parts = sections_of(first)
    systems = parts["inventory"]["table"]
    assert systems["columns"] == ["Key", "System", "State in the inventory", "What the systems list calls it",
                                  "Signs of AI use seen", "Accountable person"]
    assert len(systems["rows"]) == 17 and all(len(row) == 6 for row in systems["rows"])
    decisions = parts["decisions"]["table"]
    assert decisions["columns"][:3] == ["Decision", "Outcome", "Decided"] and len(decisions["rows"]) == 12
    by_ref = {row[0]: dict(zip(decisions["columns"], row)) for row in decisions["rows"]}
    gap = by_ref[rf.DECLINED_NO_REVISION]
    assert (gap["Outside score revision"], gap["Support"], gap["Gap is with"], gap["Due"]) == (
        "missing", "Incomplete", "Soren Halvorsen", "2027-01-11")
    assert by_ref["UWD-0981"]["Gap is with"] == "Nobody named"
    assert by_ref[rf.DECLINED_COMPLETE]["Review record"] == "HR-0412" and by_ref["UWD-0519"]["Outside score revision"] == "does not apply"
    # Nothing reads "Held" or "Not held": those words were taken for legal holds.
    text = str(first)
    assert "Not held" not in text and "not held" not in text and "Held in part" not in text
    # The board copy keeps the counts and drops the table of decisions and the people.
    board = ok(preview(x, "ai_governance_appendix", exam_id=x.exam["id"], redaction="board"))
    cut = sections_of(board)
    assert cut["decisions"]["table"] is None and "Accountable person" not in cut["inventory"]["table"]["columns"]
    assert "Asked of" not in cut["testing"]["table"]["columns"] and "UWD-" not in str(board)


def test_g082_every_clock_the_appendix_counts_is_listed(w):  # noqa: F811
    listed = read(w, "/v1/reports/previews", SAMPLE["cco"])["reports"]
    appendix = only(p for p in listed if p["kind"] == "ai_governance_appendix")
    whole = read(w, f"/v1/reports/previews/{appendix['id']}", SAMPLE["audit"])
    lines = sections_of(whole)["deadlines"]["lines"]
    counted = sum(int(n) for n in re.findall(r"(\d+) (?:met|running|overdue|late|precautionary|no notice)", lines[0]))
    assert counted == len(lines) - 1 == 3
    assert any("INC-0001" in line for line in lines) and sum("covering" in line for line in lines) == 2


def test_g079_the_appendix_reads_the_register_and_says_who_owes_what_instead_of_a_flat_not_held(reviewed):
    x = reviewed  # noqa: F811
    bare = sections_of(ok(preview(x, "ai_governance_appendix", exam_id=x.exam["id"])))
    assert bare["testing"]["state"] == "unsupported" and bare["oversight"]["state"] == "unsupported"
    assert any("actuarial" in line for line in bare["testing"]["lines"]) and bare["testing"]["missing"]
    asset = system(x, "UW-07")
    ok(send(x, "/v1/assurance-evidence", {"kind": "validation", "reference": "DOC-7781 in the document system",
                                          "dated": "2026-03-18", "asset_id": asset}, CCO))
    ok(send(x, "/v1/assurance-evidence/requests", {"kind": "drift_monitoring", "owner_id": person(x, "Dana Okafor"),
                                                   "due": "2027-01-15", "asset_id": asset}, CCO))
    ok(send(x, "/v1/assurance-evidence", {"kind": "policy_approval", "reference": "Board minutes 2026-02, item 6",
                                          "dated": "2026-02-24"}, CCO))
    x.clock.set("2026-12-28T15:00:00Z")
    after = ok(preview(x, "ai_governance_appendix", exam_id=x.exam["id"]))
    parts = sections_of(after)
    assert parts["testing"]["state"] == "partial" and parts["oversight"]["state"] == "partial"
    rows = [dict(zip(parts["testing"]["table"]["columns"], row)) for row in parts["testing"]["table"]["rows"]]
    on = only(r for r in rows if r["On record"] == "On record")
    assert (on["Kind of evidence"], on["Where it is kept"], on["Dated"]) == (
        "Validation before release", "DOC-7781 in the document system", "2026-03-18")
    owed = only(r for r in rows if r["Asked of"])
    assert (owed["Asked of"], owed["Due"], owed["On record"]) == ("Dana Okafor", "2027-01-15", "Not on record: asked")
    assert any("1 asked of a named person" in line for line in after["unresolved"])
    assert "1 of 3 pieces of evidence of oversight asked about is on record" in parts["oversight"]["lines"][0]
    # Nothing here is marked as met: a reference is on record, typed by a person, and that is all it says.
    assert "not verified" in " ".join(parts["oversight"]["lines"]) and "compliant" not in str(after).lower()


def test_g083_the_examiner_package_is_assembled_from_what_is_on_record_and_says_what_is_missing(reviewed):
    x = reviewed  # noqa: F811
    assert err(preview(x, "examiner_package", AUD, exam_id=x.exam["id"])) == (403, "forbidden")
    assert err(preview(x, "examiner_package")) == (400, "invalid_request")
    assert err(preview(x, "examiner_package", exam_id=x.exam["id"], redaction="board")) == (400, "invalid_request")
    made = ok(preview(x, "examiner_package", exam_id=x.exam["id"]))
    parts = sections_of(made)
    assert list(parts) == ["scope", "systems", "not_covered", "population", "sample", "decisions", "gaps", "sources",
                           "handed_over"]
    assert made["title"] == "Examiner package" and made["subject_kind"] == "exam" and made["final"] is False
    # Scope: nobody has stated it and nothing is reconciled, and the package says so.
    assert parts["scope"]["state"] == "unsupported" and len(parts["scope"]["missing"]) == 2
    assert len(parts["systems"]["table"]["rows"]) == 17 and "Accountable person" in parts["systems"]["table"]["columns"]
    assert any("Any other kind of business has no decision source" in line for line in parts["not_covered"]["lines"])
    sample_lines = " ".join(parts["sample"]["lines"])
    assert "EX-21:r1: 12 of 20 decisions" in sample_lines and "Chosen by judgment" in sample_lines
    assert AUDITOR_NAME in sample_lines and x.sample["digest"] in sample_lines
    assert len(parts["sample"]["table"]["rows"]) == 20
    assert sum(row[1] == "Yes" for row in parts["sample"]["table"]["rows"]) == 12
    assert len(parts["decisions"]["table"]["rows"]) == 12 and "9 of 12" in parts["decisions"]["lines"][0]
    gap_rows = {row[0]: row for row in parts["gaps"]["table"]["rows"]}
    assert gap_rows[rf.DECLINED_NO_REVISION][2:5] == ["Soren Halvorsen", "2027-01-11", x.case["number"]]
    assert gap_rows["UWD-0981"][2] == "Nobody named" and parts["gaps"]["state"] == "partial"
    assert parts["gaps"]["missing"] == ["2 gaps have nobody named."]
    assert all(row[2] for row in parts["sources"]["table"]["rows"])           # every source carries its date
    assert parts["handed_over"]["state"] == "unsupported"
    assert made["unresolved"] == [line for s in made["sections"] for line in s["missing"]]
    assert made["signatories"] == [] and "not a filing" in made["says"].lower()

    # Once the scope is stated and reconciled, and something was handed over, the next package says that.
    ok(send(x, f"/v1/exams/{x.exam['id']}/scope", {
        "covers": "Underwriting and pricing decisions issued in 2026",
        "outside": [{"what": "Claims", "why": "No decision source is connected for claims"}],
        "control_total": 20, "control_source": "Underwriting system"}, CCO))
    ok(send(x, "/v1/releases", {"kind": "sample", "subject_id": x.sample["id"], "recipient": "Examiner (synthetic)",
                                "format": "csv"}, CCO))
    x.clock.set("2026-12-28T15:00:00Z")
    second = ok(preview(x, "examiner_package", exam_id=x.exam["id"]))
    later = sections_of(second)
    assert second["supersedes"] == made["number"] and later["scope"]["state"] == "supported"
    assert any("Outside the examination, as stated: Claims" in line for line in later["scope"]["lines"])
    assert any("RL-0001" in line and "Examiner (synthetic)" in line for line in later["handed_over"]["lines"])
    assert "DeputyGuard sent nothing" in later["handed_over"]["lines"][-1]


def test_g078_the_annual_review_has_scope_population_sample_test_result_exceptions_and_an_open_sign_off(reviewed):
    x = reviewed  # noqa: F811
    made = ok(preview(x, "annual_review", exam_id=x.exam["id"]))
    parts = sections_of(made)
    assert list(parts) == ["scope", "population", "sample", "test", "result", "exceptions", "sign_off"]
    assert "What was not tested" in parts["test"]["lines"][1]
    assert "9 of 12 sampled decisions" in parts["result"]["lines"][0] and parts["result"]["state"] == "partial"
    assert len(parts["result"]["table"]["rows"]) == 12
    assert x.case["number"] in " ".join(parts["exceptions"]["lines"]) and "No retest recorded" in " ".join(parts["exceptions"]["lines"])
    assert parts["sign_off"]["state"] == "unsupported" and parts["sign_off"]["missing"]
    assert len(made["signatories"]) == 3 and {item["state"] for item in made["signatories"]} == {"open"}
    assert any("adequate and effective" in item["what"] for item in made["signatories"])
    text = str(made).lower()
    for banned in ("fully compliant", "100%", "certified", "effective." ):
        assert banned not in text, banned
    assert made["final"] is False and made["signed"] is False and made["submitted"] is False


def test_g059_the_four_linked_reports_each_open_and_each_lists_the_others(reviewed):
    x = reviewed  # noqa: F811
    page = read(x, "/v1/reports/previews", CCO)
    assert [k["kind"] for k in page["kinds"]] == [
        "ai_governance_appendix", "deadline_record", "examiner_package", "annual_review", "provider_accountability",
        "records_disposition"]
    assert {k["kind"]: k["subject"] for k in page["kinds"]}["records_disposition"] == "workspace"
    assert [(row["kind"], row["latest"]) for row in page["linked"]] == [
        ("annual_review", None), ("provider_accountability", None), ("deadline_record", None),
        ("records_disposition", None)]
    assert err(preview(x, "provider_accountability", exam_id=x.exam["id"])) == (400, "invalid_request")

    providers = ok(preview(x, "provider_accountability"))
    parts = sections_of(providers)
    assert parts["providers"]["state"] == "unsupported" and parts["providers"]["lines"] == ["No provider is on record."]
    assert parts["not_recorded"]["state"] == "unsupported"
    assert any("credit-score-vendor is named by a source and has no provider record" in line
               for line in providers["unresolved"])
    ok(send(x, "/v1/providers", {"name": "credit-score-vendor", "provides": "The outside credit score",
                                 "asset_ids": [system(x, "UW-15")]}, CCO))
    x.clock.set("2026-12-28T15:00:00Z")
    again = ok(preview(x, "provider_accountability"))
    row = dict(zip(sections_of(again)["providers"]["table"]["columns"], only(sections_of(again)["providers"]["table"]["rows"])))
    assert row["Provider"] == "credit-score-vendor" and row["Contract kept in"] == "" and row["Entered by"].startswith(OFFICER_NAME)
    assert sections_of(again)["providers"]["state"] == "partial" and again["supersedes"] == providers["number"]

    manifest = ok(preview(x, "records_disposition"))
    kept = sections_of(manifest)
    assert list(kept) == ["preservation", "cases", "disposition", "certificates"]
    assert kept["cases"]["lines"] == ["No retirement or disposal case is recorded in this workspace."]
    assert "no certificate of disposal is ever issued from here" in kept["certificates"]["lines"][0]
    ok(preview(x, "annual_review", exam_id=x.exam["id"]))
    linked = read(x, f"/v1/reports/previews/{manifest['id']}", AUD)["linked"]
    assert [(row["kind"], bool(row["latest"])) for row in linked] == [
        ("annual_review", True), ("provider_accountability", True), ("deadline_record", False),
        ("records_disposition", True)]
    assert linked[1]["latest"]["number"] == again["number"]


def test_g056_a_preview_shows_who_handed_it_over_and_is_still_never_released_by_deputyguard(reviewed):
    x = reviewed  # noqa: F811
    made = ok(preview(x, "examiner_package", exam_id=x.exam["id"]))
    assert made["handed_over"] == [] and made["prepared_by_says"].startswith(OFFICER_NAME) and made["recorded_at"]
    page = ok(send(x, "/v1/releases", {"kind": "report", "subject_id": made["id"], "recipient": "Examiner (synthetic)",
                                       "format": "pdf"}, CCO))
    row = only(page["releases"])
    assert (row["fingerprint"], row["same_person"], row["named_reviewer"]) == (made["digest"], True, "Imani Castellanos")
    seen = read(x, f"/v1/reports/previews/{made['id']}", AUD)
    handed = only(seen["handed_over"])
    assert (handed["recipient"], handed["format_says"]) == ("Examiner (synthetic)", "Saved as PDF from the browser")
    assert handed["by_says"].startswith(OFFICER_NAME) and handed["sent_by_deputyguard"] is False
    assert seen["released"] is False and seen["final"] is False and seen["submitted"] is False


def test_g084_an_audit_room_also_limits_previews_and_releases_to_its_review(reviewed):
    x = reviewed  # noqa: F811
    other = ok(exam(x, ref="EX-22", title="Claims handling review"))
    mine = ok(preview(x, "examiner_package", exam_id=x.exam["id"]))
    theirs = ok(preview(x, "examiner_package", exam_id=other["id"]))
    wide = ok(preview(x, "records_disposition"))
    ok(send(x, "/v1/audit-rooms", {"member": AUD, "exam_id": x.exam["id"], "ends_on": "2027-01-10"}, CCO))
    listed = read(x, "/v1/reports/previews", AUD)["reports"]
    assert [row["number"] for row in listed] == [mine["number"]]
    assert status(x, f"/v1/reports/previews/{theirs['id']}", AUD) == (404, "not_found")
    assert status(x, f"/v1/reports/previews/{wide['id']}", AUD) == (404, "not_found")
    assert read(x, f"/v1/reports/previews/{mine['id']}", AUD)["number"] == mine["number"]


# --- the regulated sample: what a first visitor reads ------------------------------------------------------------

def test_the_sample_insurer_shows_a_marked_sample_a_stated_scope_evidence_owed_and_a_provider(w):  # noqa: F811
    cco, audit = SAMPLE["cco"], SAMPLE["audit"]
    review = only(read(w, "/v1/exams", cco)["exams"])
    assert (review["ref"], review["snapshot"], review["relied_how"], review["revisions"]) == ("EX-17", "EX-17:r1", "marked", 1)
    listed = read(w, f"/v1/exams/{review['id']}/sample-revisions", audit)
    assert listed["relied"]["by_says"].startswith("Priya Nair") and only(listed["revisions"])["frozen_by_says"].startswith("Noah Brandt")
    assert listed["can"] == {"freeze": False, "working": False, "rely": False}          # a sample is read-only
    population = read(w, f"/v1/exams/{review['id']}/decision-population", cco)
    assert only(population["stated"]["outside"])["what"] == "Claims" and population["reconciliation"]["state"] == "matches"
    assert population["can"] == {"state_scope": False}
    evidence = read(w, "/v1/assurance-evidence", cco)
    assert evidence["summary"]["testing"]["on_record"] == 1 and evidence["summary"]["testing"]["asked"] == 1
    assert evidence["summary"]["oversight"]["on_record"] == 1 and "brought under an active rule set" in evidence["scope_says"]
    provider = only(read(w, "/v1/providers", cco)["providers"])
    assert provider["name"] == "credit-score-vendor" and only(provider["incidents"])["number"] == "INC-0001"
    assert {s["key"] for s in provider["systems"]} == {"UW-07", "UW-15"}
    decisions = read(w, f"/v1/exams/{review['id']}/gaps", cco)["decisions"]
    complete = only(d for d in decisions if d["ref"] == rf.DECLINED_COMPLETE)
    trace = read(w, f"/v1/decisions/{complete['id']}/trace", audit)
    looked = {link["link"]: link for link in trace["chain"]}["human_review"]["lookup"]
    assert looked["outcome"] == "agreed" and looked["basis"].startswith("Entered by Priya Nair")
    with_case = only(d for d in decisions if d["ref"] == rf.DECLINED_NO_REVISION)
    assert with_case["assigned"]["name"] == "Soren Halvorsen"
    # Nothing in the sample can be written: every one of these is refused for a sample sign-in.
    for path, body in ((f"/v1/exams/{review['id']}/relied-sample", {"sample_id": review["sample_id"], "reason": "x"}),
                       (f"/v1/exams/{review['id']}/working-samples", {"method": "random", "size": 3, "seed": "s"}),
                       ("/v1/releases", {"kind": "review", "subject_id": review["id"], "recipient": "x", "format": "pdf"}),
                       ("/v1/audit-rooms", {"member": audit, "exam_id": review["id"], "ends_on": "2027-01-10"})):
        assert err(send(w, path, body, cco)) == (403, "forbidden"), path
        assert err(send(w, path, body, audit)) == (403, "forbidden"), path


# --- the console, in a real browser ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def console():
    """The package's screens in headless Chrome: the read-only insurer, then a local practice workspace.

    The server is this process, on loopback, over a disposable store. The practice workspace, its people and
    the later export that closes a case are set up here, on the server's side, because nothing a browser can
    send adds a person, starts a collection or supplies evidence.
    """
    import json
    import subprocess
    import threading
    import time

    import uvicorn
    from fastapi.testclient import TestClient

    from conftest import APP, CHROME, NODE, free_port, seeded_world
    from deputyguard import synthetic as syn
    from deputyguard.operations import OPERATIONS
    from deputyguard.rest import create_app

    if not (NODE and CHROME):
        pytest.skip("needs Node 20+ and a local Chrome or Chromium (set DEPUTYGUARD_CHROME to its path)")
    world, port = seeded_world(), free_port()
    accounts.seed_operators(world.store)
    practice = accounts.create_workspace(world.store, "operator-2", "Tidewater practice", now=world.clock()).id
    accounts.set_plan(world.store, practice, "Professional", now=world.clock())
    rf.seed_workspace(world.store, practice, world.clock())
    for who, role in ((CCO, "compliance"), (AUD, "auditor")):
        accounts.grant(world.store, practice, who, role, actor="fixture", now=world.clock())
    accounts.name_person(world.store, AUD, AUDITOR_NAME)
    accounts.name_person(world.store, CCO, OFFICER_NAME)
    server = uvicorn.Server(uvicorn.Config(create_app(world.store, world.service), host="127.0.0.1", port=port,
                                           log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    script = [NODE, str(APP / "web-tests" / "browser-check.mjs"), f"http://127.0.0.1:{port}", CHROME]

    def run(phase: str) -> dict:
        result = subprocess.run([*script, f"compliance:{phase}"], capture_output=True, text=True, timeout=300)
        assert result.returncode == 0, result.stderr[-3000:] or result.stdout[-3000:]
        return json.loads(result.stdout)

    try:
        seen = {"sample": run("sample"), "practice": run("practice")}
        # The business system's later export carries the revision that was missing, and the officer closes the case.
        client = TestClient(create_app(world.store, world.service))
        officer = {"Authorization": f"Bearer {syn.fixture_token(CCO)}"}
        case = only(client.get("/v1/exceptions", headers=officer).json()["cases"])
        rf.add_decisions(world.store, practice, [(rf.DECLINED_NO_REVISION, "declined", "UW-15")], world.clock())
        closed = client.post(f"/v1/exceptions/{case['id']}/closure", headers=officer,
                             json={"expected_revision": case["revision"], "note": "The provider sent the revision"})
        assert closed.status_code == 200, closed.text
        seen["retest"] = run("retest")
        seen["allowed_writes"] = sorted(f"POST {re.sub(r'{[a-z_]+}', '{id}', op.path)}"
                                        for op in OPERATIONS if op.method == "POST")
        yield seen
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_console_the_package_screens_load_send_nothing_elsewhere_and_leave_no_dead_control(console):
    for phase in ("sample", "practice", "retest"):
        seen = console[phase]
        assert seen["dead_controls"] == [] and seen["console_errors"] == [] and seen["requests_elsewhere"] == [], phase
        assert set(seen["writes"]) <= set(console["allowed_writes"]), phase
    # A sample workspace is read-only: the only thing sent from it is a search, which is a read.
    assert console["sample"]["writes"] == []


PRINT, CSV, TEXT = "Print or save as PDF", "Download as a spreadsheet (CSV)", "Download as text"
# What was six tabs of Reports is three sections now. Reports keeps the outputs; the reviews are under Assurance.
REPORT_TABS = ["Downloads", "Brief", "Board copy", "Previews", "Trend"]
ASSURANCE_TABS = ["Examinations", "Evidence of testing", "Service providers", "Audit rooms", "Documents handed over"]


def test_g128_console_reports_is_in_tabs_and_opens_on_the_tab_a_role_works_in(console):
    s = console["sample"]
    assert s["cco_tabs"] == {"all": ASSURANCE_TABS, "current": "Examinations"}
    assert s["downloads"]["tabs"] == {"all": REPORT_TABS, "current": "Downloads"} and s["downloads"]["reviews_here"] is False
    # IT is offered only the tabs it can open, lands on Downloads, and is told under Assurance who reads the reviews.
    assert s["it"]["tabs"] == {"all": ["Downloads", "Brief", "Board copy", "Trend"], "current": "Downloads"}
    assert s["it"]["review_links"] is False and "none of those" in s["it"]["note"]
    assert s["it"]["assurance_tabs"] == [] and s["it"]["assurance_links"] is False
    # The screens Reports leads to carry the same tabs, so a person is never a click away from having lost them.
    assert (s["brief_tabs"]["current"], s["previews"]["tabs"]["current"], s["quarterly"]["tabs"]["current"]) == (
        "Brief", "Previews", "Rule sets")
    # The other records the reviews led to are tabs of Assurance now, so one link is left under the list.
    assert s["record_links"] == ["How a random sample is drawn"]
    assert set(ASSURANCE_TABS[1:]) <= set(s["cco_tabs"]["all"])


def test_g020_console_a_digest_the_plan_leaves_out_is_one_quiet_line_with_nothing_to_press(console):
    locked = console["sample"]["locked_digest"]
    assert (locked["card"], locked["heading"], locked["controls"]) == (False, False, 0)
    assert "Essentials" in locked["text"] and "No plan hides" in locked["text"]


def test_g081_console_the_quarterly_brief_a_rule_set_names_leads_to_the_one_page_brief(console):
    s = console["sample"]
    assert s["quarterly"]["text"].startswith("Open the one-page brief") and s["quarterly"]["href"].startswith("#/brief")
    assert "nothing draws it each quarter and nothing is sent" in s["quarterly"]["text"]
    assert s["downloads"]["planned"] is True                     # and Reports says so under what is planned


def test_g072_console_the_review_has_sections_a_results_picture_and_a_way_back(console):
    review, trace = console["sample"]["review"], console["sample"]["trace"]
    assert review["jumps"] == ["Result", "Samples", "Where the decisions come from", "Systems", "Documents", "Handed over"]
    assert review["jump"] == {"same_screen": True, "focus_in": True}
    assert review["funnel"] is True and review["headline"].startswith("9 of 12 sampled decisions")
    assert review["crumbs"].startswith("Assurance") and "EX-17" in review["crumbs"]    # the path, by the home of a review
    assert trace["back"] == "EX-17" and "/exam/exm_" in trace["back_href"]      # a trace leads back to its review


def test_g069_console_every_sample_is_listed_and_the_review_follows_the_mark_and_nothing_else(console):
    s, p = console["sample"], console["practice"]
    assert s["review"]["relied"].startswith("The examination reports EX-17:r1 Marked as the one relied on by Priya Nair")
    assert "Noah Brandt" in only(s["review"]["revisions"]) and "Relied on" in only(s["review"]["revisions"])
    assert s["review"]["forms"] == 0 and s["auditor"]["freeze"] is False             # a sample is read-only
    # A second sample replaces nothing: the headline and the sample relied on stay as they were.
    assert (p["first"]["snapshot"], p["second"]["snapshot"]) == ("EX-31:r1", "EX-31:r1")
    assert p["second"]["headline"] == p["first"]["headline"] and p["first"]["headline"].startswith("9 of 12")
    assert len(p["second"]["revisions"]) == 2 and all(AUDITOR_NAME in row for row in p["second"]["revisions"])
    assert "first sample frozen" in p["second"]["relied"]
    # A working sample is the auditor's alone and changes nothing anyone else sees.
    assert p["working"]["title"] == "Working sample EX-31:w1" and p["working"]["handed_over"] is False
    assert len(p["working"]["listed_for_drawer"]) == 1 and p["officer_sees_working"] is False
    assert p["working"]["headline_after"] == p["first"]["headline"]
    # The mark belongs to a person with the right to it, never to whoever drew the sample.
    assert p["auditor_marks"] is False and p["officer_freezes"] is True
    assert p["marked"]["snapshot"] == "EX-31:r2" and p["marked"]["headline"].startswith("5 of 5 sampled decisions")
    assert f"by {OFFICER_NAME}, Compliance officer" in p["marked"]["relied"]
    assert "EX-31:r2" in p["marked"]["reports_row"] and "2 samples kept · marked by a person" in p["marked"]["reports_row"]
    assert (p["marked_back"]["snapshot"], p["marked_back"]["marks"]) == ("EX-31:r1", 2)        # every mark is kept


def test_g069_console_the_freeze_form_shows_one_methods_fields_then_a_preview_then_a_confirmation(console):
    p = console["practice"]
    form = p["form"]
    assert form["buttons"] == [PRINT, "Preview the sample"] and form["confirm"] is False
    assert (form["random"], form["judgment"]) == (True, False)
    assert form["after_choice"] == {"random": False, "judgment": True}
    assert p["first_preview"] == {"name": "This would be EX-31:r1", "selected": 12, "cleared_by_an_edit": True}
    assert (p["second_preview"], p["working_preview"]) == ("This would be EX-31:r2", "This would be EX-31:w1")
    # Nothing is frozen that was not previewed first.
    writes = p["writes"]
    frozen_at = [i for i, w in enumerate(writes) if w.endswith("/samples") or w.endswith("/working-samples")]
    assert len(frozen_at) == 3 and all(writes[i - 1].endswith("/sample-previews") for i in frozen_at)


def test_g070_console_a_hand_picked_sample_has_nothing_to_redraw_and_the_method_is_published(console):
    s, p = console["sample"], console["practice"]
    assert s["sample"]["rerun"] == "Hand-picked: nothing to redraw" and "Drawn again" not in s["sample"]["rerun_says"]
    assert p["working"]["rerun"] == "Drawn again: the same decisions"           # said only of a random draw
    assert "Sample label: audit-second-draw" in p["second"]["revisions"][1]
    assert s["sample"]["drawn"].startswith("Chosen by judgment") and "by Noah Brandt" in s["sample"]["drawn"]
    assert s["method"] == {"name": "Hash-ordered draw, version 1", "steps": 5, "example": "The sample: A-1, A-2.", "values": 4}
    source = (WEB / "ext-compliance.js").read_text(encoding="utf-8")
    assert "from seed" not in source and "seed ${" not in source                # it is called a sample label


def test_g071_console_where_the_decisions_come_from_is_drawn_stated_and_reconciled(console):
    review, scope = console["sample"]["review"], console["practice"]["scope"]
    assert review["picture"] is True and review["rule"].startswith("The rule: Every decision reference")
    assert any("cannot be in this population" in line for line in review["outside"])
    assert review["stated"] == "Underwriting and pricing decisions issued in 2026"
    assert only(review["stated_outside"]).startswith("Outside: Claims.") and review["reconciliation"] == "The counts match"
    assert scope["reconciliation"].startswith("The counts differ") and "This population holds 20" in scope["reconciliation"]
    assert f"Entered by {OFFICER_NAME}, Compliance officer, not verified" in scope["reconciliation"]
    assert only(scope["outside"]).startswith("Outside: Claims.")


def test_g021_console_a_gap_names_its_person_and_date_or_says_nobody_is_assigned(console):
    review, case = console["sample"]["review"], console["practice"]["case"]
    assert all(part in review["assigned"] for part in ("Soren Halvorsen", "Due Mon 11 Jan 2027", "EXC-0001", "Open"))
    assert "Nobody assigned" in review["unassigned"] and "can supply it" in review["unassigned"]
    assert "Soren Halvorsen" in case["on_review"] and "Due Fri 15 Jan 2027" in case["on_review"]


def test_g048_console_a_trace_has_an_approval_step_drawn_as_missing_when_no_record_is_offered(console):
    trace = console["sample"]["trace"]
    assert trace["chain"][0] == "Approval of the system" and trace["approval"] == "Approval of the systemMissing"
    assert "Approval of the system | Missing" in trace["picture"]
    assert "who approved it, when, which version, and where the approval is kept" in trace["approval_says"]
    # The step is shown and counted apart: it does not turn a complete chain into an incomplete one.
    assert trace["verdict"] == "Cannot reconstruct" and console["practice"]["lookup"]["before"] == "On record"
    source = (WEB / "ext-compliance.js").read_text(encoding="utf-8")
    assert 'kit.slot("approval", t.system.id)' in source and 'offered.state === "on_record"' in source


def test_g076_console_a_trace_says_where_each_record_is_kept_and_what_a_person_looked_up(console):
    s, p = console["sample"], console["practice"]
    assert s["trace"]["kept_in"] and all(line.startswith("Reference only, kept in ") for line in s["trace"]["kept_in"])
    assert s["trace"]["inputs"] == 3 and s["trace"]["lookup_form"] is False
    assert "Entered by Priya Nair (sample person), Compliance officer, not verified" in s["looked_up"]
    assert "R. Okonkwo, agreed with the system" in p["lookup"]["shown"]
    assert f"Entered by {OFFICER_NAME}, Compliance officer, not verified" in p["lookup"]["shown"]
    assert p["lookup"]["after"] == p["lookup"]["before"]                 # a person's word changes no state
    # From a system's own page: its decisions, searched by reference. IT is shown none of them.
    assert s["system"]["rows"] == 4 and s["system"]["found"] == ["UWD-0412"]
    assert s["system"]["it"] == {"card": None, "references": False}


def test_g054_console_evidence_screens_print_and_say_who_read_them_as_of_when(console):
    s = console["sample"]
    for screen in ("review", "sample", "trace"):
        stamp = s[screen]["stamp"]
        assert "Read by Priya Nair (sample person), Compliance officer" in stamp and "sha256:" in stamp, screen
        assert PRINT in s[screen]["buttons"], screen
    assert "as of Mon 28 Dec 2026, 09:00." in s["review"]["stamp"] and CSV in s["review"]["buttons"]
    assert s["trace"]["buttons"] == [PRINT, TEXT]
    assert s["trace"]["sheet"][0] == "Decision UWD-0977 was declined on Fri 19 Jun 2026."
    assert s["trace"]["sheet"][-1].startswith("DeputyGuard keeps references to where each record is kept.")
    # A screen that keeps no fingerprint of its own prints with who and when, and says so.
    assert s["system"]["print"] is True and "no fingerprint of its own" in s["system"]["stamp"]
    assert "Read by Priya Nair" in s["system"]["stamp"]


def test_g050_g082_console_a_preview_reads_as_a_document_with_its_fingerprint_at_the_foot(console):
    report = console["sample"]["report"]
    assert report["title"] == "RP-0001 · AI governance evidence appendix" and "sha256" not in report["title"]
    assert report["state"] == "Preview · not final, not signed, not submitted"
    assert "fingerprint sha256:" in report["foot"] and "prepared by Priya Nair" in report["foot"]
    assert "prints the document alone" in report["note"] and report["buttons"] == [PRINT, TEXT, CSV]
    # Printed, the document stands alone: the menu, the tools and the links to other screens are left out.
    assert report["print"] == {"tools": "none", "note": "none", "side": "none", "crumbs": "none", "linked": "none",
                               "foot": "block", "facts": "block"}
    review = console["sample"]["review"]
    assert review["folded"] >= 1 and review["folded_in_print"] == 0 and review["folded_after"] == review["folded"]
    assert report["tables"] >= 2 and report["missing"] >= 1
    assert set(report["states"]) <= {"On record", "Partly on record", "Not on record"}
    source = (WEB / "ext-compliance.js").read_text(encoding="utf-8") + (WEB / "app.js").read_text(encoding="utf-8").split(
        "const SECTION_STATE")[1].split("\n")[0]
    assert not re.search(r"Not held|Held in part|\[\"Held\"", source)


def test_g079_g086_console_evidence_owed_names_a_person_or_says_nobody_was_asked(console):
    s, p = console["sample"], console["practice"]
    assert "1 of 9 pieces of evidence of testing" in s["report"]["testing"] and s["report"]["oversight"] == "Partly on record"
    seen = s["assurance"]
    assert seen["states"] == ["Asked for", "Not on record", "On record, as entered"] and seen["bars"] == 2
    assert "Dana Okafor" in seen["asked"] and "Fri 15 Jan 2027" in seen["asked"] and seen["owed"] == 10
    assert "not verified" in seen["kept"] and "not verified" in seen["oversight"] and seen["forms"] == 0
    assert "not a filing requirement" in seen["scope"] and "nothing is treated as met" in seen["scope"]
    local = p["assurance"]
    assert local["on_record_before"] == 0                                    # nothing is on record by default
    assert f"Entered by {OFFICER_NAME}, Compliance officer, not verified" in local["kept"]
    assert "Soren Halvorsen" in local["asked"] and "Wed 20 Jan 2027" in local["asked"]
    assert local["owed_after"] == local["owed_before"] - 1


def test_g080_console_one_row_a_provider_with_what_is_not_recorded_said(console):
    s, p = console["sample"], console["practice"]
    for part in ("credit-score-vendor", "Quote Assistant, Renewal Pricing Assistant", "Contract CT-2025-031", "INC-0001"):
        assert part in s["providers"]["row"], part
    assert only(s["providers"]["named"]).startswith("Claude desktop app") and s["providers"]["form"] is False
    assert "Contract: not recorded" in p["provider"] and f"Entered by {OFFICER_NAME}" in p["provider"]


def test_g083_g056_console_the_examiner_package_says_what_is_missing_and_a_person_hands_it_over(console):
    s, p = console["sample"], console["practice"]
    package = p["package"]
    assert package["title"] == "RP-0001 · Examiner package" and package["state"].startswith("Preview · not final")
    assert len(package["sections"]) == 9 and package["sections"][0].startswith("Scope of the examination")
    assert package["sections"][-1].startswith("Documents asked for and handed over")
    assert package["missing"] == ["Missing: The population differs from the business system's own count.",
                                  "Missing: 2 gaps have nobody named."]
    assert package["tables"] >= 4 and package["csv"] == package["tables"]     # every table can be handed over as a file
    assert f"prepared by {OFFICER_NAME}" in package["foot"] and "fingerprint sha256:" in package["foot"]
    handed = only(package["handed"])
    assert handed.startswith("RL-0002: handed to Examiner (synthetic), printed.") and "also prepared it" in handed
    assert package["foot"].split("fingerprint ")[1] in handed                  # the fingerprint of what was held then
    assert only(p["release"]["on_review"]).startswith("RL-0001: handed to Examiner (synthetic), saved as pdf")
    assert "EX-31" in only(p["release"]["listed"]) and OFFICER_NAME in only(p["release"]["listed"])
    assert s["releases"] == "Nothing has been recorded as handed over." and s["report"]["handed"].startswith("No hand-over")


def test_g078_g059_console_the_documents_are_drawn_from_previews_and_each_lists_the_others(console):
    s, p = console["sample"], console["practice"]
    assert p["subjects"] == ["Appendix · EX-31 Underwriting review, second run"]       # the first form is as it was
    assert p["documents"] == ["Examiner package · EX-31 Underwriting review, second run",
                              "Annual compliance review · EX-31 Underwriting review, second run",
                              "Service provider accountability report · this workspace",
                              "Records and disposition list · this workspace"]
    assert len(s["previews"]["documents"]) == 6 and s["previews"]["forms"] == 0
    linked = s["report"]["linked"]
    assert [line.split(":")[0].split(" · ")[0] for line in linked] == [
        "Annual compliance review", "Service provider accountability report", "Regulatory decision and deadline record",
        "Records and disposition list"]
    assert "RP-0002" in linked[2] and "not drawn yet" in linked[0]


def test_g073_console_a_case_says_what_keeps_it_closed_and_a_failed_retest_reopens_it(console):
    s, p, r = console["sample"], console["practice"], console["retest"]
    assert "Priya Nair (sample person), Compliance officer" in s["case"]["opened"] and s["case"]["forms"] == 0
    assert s["case"]["criteria"].startswith("Nobody has said") and s["case"]["retests"].startswith("No retest is recorded")
    assert p["case"]["criteria"].startswith("To stay closed: The provider's release notes")
    assert "A retest is due by Mon 15 Feb 2027" in p["case"]["criteria"] and p["case"]["retest_form"] is False
    # The officer who closed it is not offered the retest. The auditor is, and a failed one reopens the case.
    assert r["officer"] == {"state": "Closed", "retest_form": False,
                            "closed": f"Closed by {OFFICER_NAME}, Compliance officer, Mon 28 Dec 2026, 14:00: "
                                      "The provider sent the revision"}
    assert (r["before"]["state"], r["after"]["state"]) == ("Closed", "Open")
    assert r["after"]["reopened"].startswith("Reopened by a failed retest") and AUDITOR_NAME in r["after"]["reopened"]
    assert only(r["after"]["retests"]).startswith("Failed ")
    assert any("Closed: the evidence is on record" in line for line in r["after"]["history"])     # the closure stays
    assert len(r["after"]["history"]) == 4 and r["after"]["retest_form"] is False


def test_g084_console_an_audit_room_is_opened_read_through_and_closed(console):
    p, r = console["practice"], console["retest"]
    for part in ("AR-001", f"{AUDITOR_NAME}, Internal audit", "EX-31", "Sun 31 Jan 2027", "Open"):
        assert part in p["room"]["row"], part
    assert "EX-31 until Sun 31 Jan 2027" in p["room"]["note"] and p["room"]["reviews"] == ["EX-31 · Underwriting review, second run"]
    assert "Closed early" in r["room"]["row"] and r["room"]["review_title"] == "Not available"
    assert "has ended" in r["room"]["mine"]
    assert console["sample"]["rooms"]["form"] is False
