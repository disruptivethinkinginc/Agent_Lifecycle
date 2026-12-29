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
    assert systems["columns"] == ["Key", "System", "State in the register", "What the register calls it",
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
    assert any("Outside the review, as stated: Claims" in line for line in later["scope"]["lines"])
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
    assert kept["cases"]["lines"] == ["No retirement or destruction case is recorded in this workspace."]
    assert "no certificate of destruction is ever issued from here" in kept["certificates"]["lines"][0]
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
