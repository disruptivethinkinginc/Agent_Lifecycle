"""Gap package ``record``: one system's record.

One verdict per system from one function, the one scale of how firmly a thing is known, evidence by source name
and date, approvals, what stops if a system is switched off, version history, who decides and by when, named
assignees on exit-plan items, the business owner answering for themselves, and one offboarding record.

Everything is synthetic. Nothing here reaches another system: an approval, a purpose, an assignment and an
offboarding task are records a person enters, and each is worded "entered by a person, not verified".
"""
from __future__ import annotations

import json
import re

import pytest

from deputyguard import accounts
from deputyguard.operations import MCP_TOOLS, OPERATIONS

from conftest import only
from test_dg02 import OP, ok, read, send, status, today
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)
from test_dg03 import REV, W1, accept, err, owned, pro, rule  # noqa: F401
from test_dg04 import at, contain, opened, q  # noqa: F401
from test_dg04 import case as q_case
from test_dg05 import case as r_case
from test_dg05 import retired
from test_dg06 import p  # noqa: F401

SCALE = {"system", "file", "person", "asked", "open", "unknown"}
STAGES = ["found", "owned", "exit_plan", "out_of_service", "retired", "disposed"]
# The plan a workspace pays for. "Exit plan" is the record's own term and is not plan wording.
PLAN_WORDS = re.compile(r"\b(Free|Essentials|Professional|Premium)\b|(?<!exit )(?<!Exit )\bplan\b")


def name(world, who: str, called: str) -> None:
    assert world.client.post("/v1/account/name", json={"name": called},
                             headers={"Authorization": f"Bearer local-fixture-{who}"}).status_code == 200


def add(world, who: str, role: str) -> None:
    accounts.grant(world.store, world.ws, who, role, actor="fixture", now=world.clock())


def verdict(world, asset: str, who: str = OP) -> dict:
    return read(world, f"/v1/assets/{asset}/verdict", who)


def card(world, asset: str, who: str = OP) -> dict:
    return read(world, f"/v1/assets/{asset}", who)


def sample_asset(world, key: str, who: str = "acct-tech") -> str:
    return only(a["id"] for a in read(world, "/v1/agents", who, limit=200)["agents"] if a["key"] == key)


# -- G-030: one verdict per system ----------------------------------------------------------------------------------

def test_g030_one_function_makes_the_verdict_and_the_card_and_the_list_carry_the_same(q):
    name(q, OP, "Dana Whitfield")
    v = verdict(q, q.a1)
    listed = only(x for x in read(q, "/v1/verdicts")["verdicts"] if x["asset"]["id"] == q.a1)

    assert card(q, q.a1)["verdict"] == v
    assert (listed["stage"], listed["line"]) == (v["stage"], v["line"])
    assert (v["stage"], v["stage_says"]) == ("owned", "Owned")
    # How firmly known: the register is a file somebody uploaded, and the verdict says who.
    assert v["known"]["basis"] == "file" and v["known"]["source"] == "Systems list"
    assert v["known"]["by"] == "Dana Whitfield, IT operator"
    assert v["line"].split(" · ")[:2] == ["Owned", "From an uploaded file"]
    assert v["remains"] and any("xit plan" in x for x in v["remains"]) and v["line"].endswith(v["remains_says"])
    assert v["disagrees"] is None and v["cases"] == []
    assert [s["key"] for s in v["rail"]] == STAGES
    assert [s["state"] for s in v["rail"]] == ["done", "done", "now", "none", "none", "none"]
    assert all(s["mark"] and s["says"] for s in v["rail"])


def test_g030_going_out_of_service_is_asked_not_confirmed_until_the_reports_are_in(q):
    case_id = opened(q)
    before = verdict(q, q.a1)
    number = q_case(q, case_id)["number"]

    assert before["stage"] == "out_of_service" and before["stage_says"] == "Going out of service (quarantine)"
    assert before["known"]["basis"] == "asked"
    assert before["line"].startswith("Going out of service (quarantine) · Asked, not confirmed · ")
    assert any(number in x and "7 of 7" in x for x in before["remains"])
    assert before["rail"][3]["state"] == "now" and before["rail"][3]["ref"] == number

    at(q, 60)
    contain(q, case_id)
    after = verdict(q, q.a1)
    assert after["stage_says"] == "Out of service (quarantine)" and after["known"]["basis"] == "file"
    assert after["known"]["at"] == "2026-12-28T15:00:00Z" and number in after["known"]["source"]
    assert after["rail"][3]["state"] == "done"
    assert only(after["cases"])["kind"] == "quarantine" and only(after["cases"])["superseded_by"] is None
    # The case's own page and the system's page are given the same sentence: both read it from here.
    assert card(q, q.a1)["verdict"]["line"] == after["line"]


def test_g030_an_earlier_case_reads_superseded_and_an_older_export_is_named_not_called_a_contradiction(q):
    case_id = opened(q)
    at(q, 60)
    contain(q, case_id)
    retirement = retired(q)
    v = verdict(q, q.a1)
    cases = {c["kind"]: c for c in v["cases"]}

    assert (v["stage"], v["stage_says"]) == ("retired", "Retired") and v["known"]["basis"] == "file"
    assert v["disagrees"] is None
    assert cases["retirement"]["current"] and cases["retirement"]["superseded_by"] is None
    assert cases["quarantine"]["superseded_by"] == r_case(q, retirement)["number"]
    assert cases["quarantine"]["says"].startswith("Superseded by retirement case ")
    # The access export is older than the reports the verdict rests on. It is named as something to refresh.
    assert any("Access export" in x and "older" in x for x in v["remains"])
    assert [s["state"] for s in v["rail"]][3:5] == ["done", "done"]


def test_g030_when_two_records_disagree_both_are_named_and_the_more_cautious_governs(q):
    case_id = opened(q)                                  # asked for, and no system has reported yet
    retirement = retired(q)
    v = verdict(q, q.a1)
    said = v["disagrees"]

    assert said is not None and said["says"] == "Evidence disagrees"
    assert len(said["readings"]) == 2
    assert {r["source"] for r in said["readings"]} == {
        f"Retirement case {r_case(q, retirement)['number']}", f"Out-of-service case {q_case(q, case_id)['number']}"}
    assert said["governs"] == f"Out-of-service case {q_case(q, case_id)['number']}"
    assert v["stage"] == "out_of_service" and v["known"]["basis"] in ("asked", "open")
    assert v["line"].startswith("Evidence disagrees · Going out of service (quarantine) · ")
    assert v["rail"][4]["state"] == "disputed"


def test_g030_a_register_entry_that_the_sources_contradict_is_a_disagreement_in_a_read_only_sample(w):  # noqa: F811
    expense = sample_asset(w, "EXP-03")                  # retired in the register; its schedule is still enabled
    v = verdict(w, expense, "acct-tech")

    assert v["disagrees"] and v["line"].startswith("Evidence disagrees · ")
    assert v["disagrees"]["readings"][0]["source"] == "Systems list"
    assert "retired" in v["disagrees"]["readings"][0]["says"]
    assert v["disagrees"]["governs"] != "Systems list" and v["stage"] in ("found", "owned", "exit_plan")
    assert v["known"]["by"] == "the sample's own set-up"
    assert status(w, f"/v1/assets/{expense}/verdict", "north-tech")[0] == 404     # another workspace's system


# -- G-033 and G-034: nothing known is not "confirmed", and one scale ---------------------------------------------------

def test_g033_a_check_met_only_because_nothing_is_listed_is_marked_nothing_known(q):
    checks = card(q, q.a1)["if_turned_off"]["exit_checks"]
    start = only(c for c in checks if c["obligation"] == "execution")
    present = next(c for c in checks if c["status"] == "open")

    assert start["status"] == "met" and start["nothing_known"] is True and start["known"] == "unknown"
    assert present["nothing_known"] is False and present["known"] == "file"
    assert {c["known"] for c in checks} <= SCALE


def test_g033_a_count_of_confirmed_checks_leaves_out_what_is_merely_not_listed(w):  # noqa: F811
    legacy = sample_asset(w, "UW-16", "ins-it")          # retired: its runtime is off, and nothing else is listed
    page = card(w, legacy, "ins-it")
    checks = page["if_turned_off"]["exit_checks"]
    nothing = [c for c in checks if c["nothing_known"]]
    v = page["verdict"]

    assert len(nothing) == 2 and all(c["status"] == "met" for c in nothing)
    assert any("nothing being listed" in x for x in v["remains"])
    assert "Confirmed" not in v["line"]
    owner = next(o["person_id"] for o in page["identity"]["owners"] if o["person_id"])
    lead = read(w, f"/v1/owners/{owner}/impact", "ins-it")["headline"]
    if lead["asset"] and lead["asset"]["id"] == legacy:
        assert lead["confirmed"] == sum(c["status"] == "met" and not c["nothing_known"] for c in checks)
        assert "Nothing known" in lead["blocker"]


def test_g034_every_statement_says_how_firmly_it_is_known_on_one_scale(q):
    name(q, OP, "Dana Whitfield")
    said = {s["topic"]: s for s in card(q, q.a1)["summary"]}

    assert all(s["known"]["basis"] in SCALE and s["known"]["says"] for s in said.values())
    assert said["owner"]["known"] == {"basis": "file", "says": "From an uploaded file", "source": "Systems list",
                                      "by": "Dana Whitfield, IT operator", "at": W1}
    assert said["usage"]["known"]["basis"] == "unknown" and said["usage"]["known"]["says"] == "Not known"
    # A collected source is a system's own answer, and the sample says the connection is scripted.
    quote = {s["topic"]: s for s in card(q, sample_asset(q, "UW-03", "ins-it"), "ins-it")["summary"]}
    assert quote["owner"]["known"]["basis"] == "system" and quote["owner"]["known"]["by"] == "a simulated collector"
    assert "simulated connection" in quote["owner"]["known"]["says"]


# -- G-042: a page that cannot contradict itself --------------------------------------------------------------------

def test_g042_a_persons_answer_is_said_in_the_summary_instead_of_nothing_is_known(q):
    name(q, OP, "Dana Whitfield")
    said = {s["topic"]: s for s in card(q, q.a1)["summary"]}
    other = {s["topic"]: s for s in card(q, q.a2)["summary"]}

    assert "Nothing is known to start" not in said["schedule"]["text"]
    assert "No connected source lists what starts" in said["schedule"]["text"]
    assert "a schedule" in said["schedule"]["text"] and "Dana Whitfield" in said["schedule"]["text"]
    assert said["schedule"]["known"]["basis"] == "person"
    assert "No identity is known" not in said["shared"]["text"] and "Finance Automation" in said["shared"]["text"]
    assert "Payroll runner" in said["shared"]["text"] and said["shared"]["known"]["basis"] == "person"
    # Where nobody answered, it still says that nothing is known, and never as a confirmation.
    assert "Nothing is known to start" in other["schedule"]["text"] and other["schedule"]["known"]["basis"] == "unknown"


# -- G-046 and G-047: evidence by name, and where an extract came from ---------------------------------------------

def test_g046_evidence_is_named_by_its_source_and_date(q):
    ids = next(s["evidence"] for s in card(q, q.a1)["summary"] if s["topic"] == "capability")
    page = read(q, "/v1/evidence-names", ids=",".join(ids))

    assert [r["id"] for r in page["records"]] == ids and page["missing"] == 0
    for record in page["records"]:
        assert record["source"] == "Access export" and record["at"] == W1 and record["known"]["basis"] == "file"
        assert record["says"] and not re.search(r"\b(ev|rdg)_[0-9a-f]{20}\b", record["says"])
    # One that is not in this workspace is counted and nothing about it is said.
    assert read(q, "/v1/evidence-names", ids="ev_" + "0" * 20) == {"records": [], "missing": 1}
    assert status(q, "/v1/evidence-names", ids="ev_1; drop table")[0] == 400
    assert status(q, "/v1/evidence-names")[0] == 400
    add(q, "board", "board")                             # a board reader has the brief and no evidence
    assert status(q, "/v1/evidence-names", "board", ids=ids[0])[0] == 403


def test_g047_an_evidence_record_says_which_extract_it_came_from_and_who_brought_it_in(q):
    name(q, OP, "Dana Whitfield")
    add(q, "auditor", "auditor")
    add(q, "compliance", "compliance")
    record = card(q, q.a1)["summary"][2]["evidence"][0]
    mine = read(q, f"/v1/evidence/{record}")
    source = mine["provenance"]

    assert (source["source"], source["kind"], source["kind_says"]) == ("Systems list", "file", "An uploaded file")
    assert source["extract_at"] == W1 and source["rows"] == 2 and source["complete"] is True
    assert source["fingerprint"].startswith("sha256:") and "what was kept" in source["fingerprint_of"]
    assert source["brought"]["by"] == OP and source["brought"]["by_says"] == "Dana Whitfield, IT operator"
    assert mine["known"]["basis"] == "file"
    # Audit and compliance are the two who trace a record to its source. A reviewer reads where it came from.
    for who in ("auditor", "compliance"):
        assert read(q, f"/v1/evidence/{record}", who)["source_reference"]["status"] == "available", who
    theirs = read(q, f"/v1/evidence/{record}", REV)
    assert theirs["source_reference"]["status"] == "withheld" and theirs["provenance"] == source


def test_g047_the_samples_auditor_reads_the_reference_and_a_collected_record_is_a_systems_answer(w):  # noqa: F811
    asset = sample_asset(w, "UW-03", "ins-audit")
    record = card(w, asset, "ins-audit")["summary"][2]["evidence"][0]
    seen = read(w, f"/v1/evidence/{record}", "ins-audit")

    assert seen["source_reference"]["status"] == "available"
    assert seen["provenance"]["kind"] == "system" and "simulated connection" in seen["provenance"]["kind_says"]
    assert seen["provenance"]["brought"]["by_says"] == "a simulated collector"
    assert read(w, f"/v1/evidence/{record}", "ins-it")["source_reference"]["status"] == "withheld"


# -- G-048: approval records -----------------------------------------------------------------------------------------

APPROVAL = {"approver": "Ana Ruiz, Finance Director", "approved_on": "2026-11-30", "version": "v7",
            "kept_in": "Change ticket CHG-204 in the service desk"}


def test_g048_an_approval_is_a_record_with_who_when_which_version_and_where_it_is_kept(q):
    name(q, OP, "Dana Whitfield")
    path = f"/v1/assets/{q.a1}/approval"
    before = read(q, path)
    made = ok(send(q, path, APPROVAL))

    assert before["state"] == "not_on_record" and before["register_says"] == "unreviewed" and before["approver"] is None
    assert before["can_record"] is True
    assert (made["state"], made["approver"], made["at"], made["version"], made["kept_in"]) == (
        "on_record", APPROVAL["approver"], "2026-11-30", "v7", APPROVAL["kept_in"])
    assert made["known"]["basis"] == "person" and made["known"]["by"] == "Dana Whitfield, IT operator"
    assert made["recorded"]["by"] == OP and made["recorded"]["recorded_at"]
    assert made["in_place"]["matches"] == "unknown" and "No source reports a version" in made["in_place"]["says"]
    # A second record replaces the first, and the first is kept as it was.
    again = ok(send(q, path, {**APPROVAL, "version": "v8", "approved_on": "2026-12-20"}))
    assert again["version"] == "v8" and [e["version"] for e in again["earlier"]] == ["v7"]
    assert read(q, f"/v1/assets/{q.a1}")["approval_record"]["version"] == "v8"


@pytest.mark.parametrize("change", [
    {"approver": ""}, {"approved_on": "2031-01-01"}, {"approved_on": "yesterday"}, {"kept_in": "x" * 301},
    {"approver": "password=hunter2-AKIAABCDEFGHIJKLMNOP"}, {"shoe_size": 9}])
def test_g048_an_approval_that_is_incomplete_or_dated_ahead_is_refused(q, change):
    assert err(send(q, f"/v1/assets/{q.a1}/approval", {**APPROVAL, **change}))[0] == 400


def test_g048_only_someone_who_keeps_the_record_enters_an_approval_and_a_sample_compares_versions(q):
    path = f"/v1/assets/{q.a1}/approval"
    assert err(send(q, path, APPROVAL, REV)) == (403, "forbidden")
    invoice = sample_asset(q, "INV-02")
    assert err(send(q, f"/v1/assets/{invoice}/approval", APPROVAL, "acct-tech")) == (403, "forbidden")
    seen = read(q, f"/v1/assets/{invoice}/approval", "acct-tech")
    # The register says "approved" and nobody recorded who, when or which version: that is said, not hidden.
    assert seen["register_says"] == "approved" and seen["state"] == "not_on_record" and seen["can_record"] is False
    assert seen["in_place"]["versions"] == ["v7"] and "no approver" in seen["says"]


# -- G-077: what stops if it is switched off ---------------------------------------------------------------------

PURPOSE = {"does": "Matches supplier invoices to purchase orders", "volume": "About 400 invoices a week",
           "fallback": "Two people in Finance match them by hand", "restore": "Resume its schedule in the scheduler"}


def test_g077_what_stops_is_said_first_and_is_a_persons_word(q):
    name(q, OP, "Dana Whitfield")
    path = f"/v1/assets/{q.a1}/purpose"
    before = read(q, path)
    made = ok(send(q, path, PURPOSE))

    assert before["state"] == "not_on_record" and before["sentence"].startswith("If this is switched off: ")
    assert "not known" in before["sentence"] and before["register_purpose"] == "Matches invoices"
    assert made["sentence"].startswith("If this is switched off: ")
    assert all(text in made["sentence"] for text in PURPOSE.values())
    assert made["known"]["basis"] == "person" and made["known"]["by"] == "Dana Whitfield, IT operator"
    assert made["known"]["says"] == "Entered by a person, not verified"
    # What the evidence does show is said beside it either way: who else leans on the same account.
    assert "Payroll runner" in " ".join(made["also_affected"]) and before["also_affected"] == made["also_affected"]
    assert card(q, q.a1)["what_stops"]["sentence"] == made["sentence"]
    assert err(send(q, path, {"does": ""}))[0] == 400 and err(send(q, path, PURPOSE, REV)) == (403, "forbidden")


# -- G-116: version history -------------------------------------------------------------------------------------------

def test_g116_version_history_lists_what_a_source_reported_and_what_a_person_entered(q):
    name(q, OP, "Dana Whitfield")
    invoice = sample_asset(q, "INV-02")
    sample = read(q, f"/v1/assets/{invoice}/versions", "acct-tech")
    path = f"/v1/assets/{q.a1}/versions"
    empty = read(q, path)
    made = ok(send(q, path, {"version": "v2", "changed_on": "2026-12-18", "what_changed": "A mail step was added"}))

    assert [(v["label"], v["current"], v["entered"]) for v in sample["versions"]] == [("v7", True, False)]
    assert sample["versions"][0]["source"] == "Systems list" and sample["versions"][0]["first_seen"]
    assert "Earlier versions are not on record" in sample["says"]
    assert empty["versions"] == [] and "No source reports a version" in empty["says"]
    entry = only(made["versions"])
    assert (entry["label"], entry["entered"], entry["what_changed"]) == ("v2", True, "A mail step was added")
    assert entry["known"]["basis"] == "person" and entry["recorded"]["by"] == OP
    assert any(h["type"] == "version_entered" and "v2" in h["text"] for h in card(q, q.a1)["history"])
    assert err(send(q, path, {"version": "v3", "changed_on": "2031-01-01"}))[0] == 400


def test_g116_lineage_is_a_link_between_two_systems_that_a_person_entered(q):
    made = ok(send(q, f"/v1/assets/{q.a1}/lineage", {"relation": "replaces", "other_asset_id": q.a2,
                                                    "note": "Took over the invoice matching in November"}))
    link = only(made["lineage"])
    back = only(read(q, f"/v1/assets/{q.a2}/versions")["lineage"])

    assert link["says"] == "Replaces Payroll runner" and link["other"]["id"] == q.a2 and link["known"]["basis"] == "person"
    assert back["says"] == "Replaced by Invoice assistant" and back["other"]["id"] == q.a1
    assert err(send(q, f"/v1/assets/{q.a1}/lineage", {"relation": "replaces", "other_asset_id": q.a1}))[0] == 400
    assert err(send(q, f"/v1/assets/{q.a1}/lineage", {"relation": "owns", "other_asset_id": q.a2}))[0] == 400


# -- G-036: history that says who, which check and why -------------------------------------------------------------

def test_g036_a_history_line_names_the_person_the_reason_and_the_time_it_was_stored(pro):  # noqa: F811
    name(pro, OP, "Dana Whitfield")
    ok(accept(pro, pro.a1, pro.ana, note="Confirmed by email on 12 December"))
    history = card(pro, pro.a1)["history"]
    accepted = only(h for h in history if h["type"] == "owner_accepted")
    listed = only(h for h in history if h["type"] == "enrolled")

    assert accepted["who"] == "Dana Whitfield, IT operator" and accepted["kind"] == "decision"
    assert accepted["reason"] == "Confirmed by email on 12 December" and accepted["recorded_at"]
    assert "on their behalf" in accepted["text"]
    assert listed["kind"] == "evidence" and listed["source"] == "Systems list" and listed["who"] is None
    assert len({(h["at"], h["text"]) for h in history}) == len(history)       # no two lines read the same


def test_g036_a_retired_system_has_a_dated_entry_for_each_check_that_was_confirmed(q):
    retirement = retired(q)
    number = r_case(q, retirement)["number"]
    history = card(q, q.a1)["history"]
    checked = [h for h in history if h["type"] == "check_confirmed"]
    schedule = only(h for h in checked if h["check"] == "Its schedule removed")

    assert len(checked) >= 5 and all(h["kind"] == "evidence" and h["source"] and h["check"] for h in checked)
    assert schedule["source"] == "Scheduler" and schedule["at"] == "2026-12-28T16:00:00Z"
    assert schedule["text"] == f"Checked, and it was removed: its schedule. Report from Scheduler on retirement case {number}."
    assert any(h["type"] == "case" and number in h["text"] for h in history)
    assert len({(h["at"], h["text"]) for h in history}) == len(history)


# -- G-022: who decides, by when, and how long it has been open ---------------------------------------------------------

def unowned(world) -> dict:
    """The item for the system that names no accountable owner."""
    return only(f for f in rule(today(world), "owner_missing") if f["variant"] == "no_owner")


def test_g022_a_decision_names_who_decides_how_long_it_has_been_open_and_the_next_step(pro):  # noqa: F811
    before = unowned(pro)
    name(pro, OP, "Dana Whitfield")
    named = unowned(pro)

    assert before["decider"] == {"says": "the IT operator role, no person recorded", "named": False, "role": "technician"}
    assert named["decider"] == {"says": "Dana Whitfield, IT operator", "named": True, "role": "technician"}
    assert named["open_days"] == 6 and named["due"] is None and named["due_says"] == "No date set"
    assert named["action"] == named["next_step"] and "passport" not in named["action"].lower()


def test_g022_a_date_and_a_named_person_can_be_set_on_a_decision(pro):  # noqa: F811
    finding = unowned(pro)
    path = f"/v1/findings/{finding['id']}/plan"
    made = ok(send(pro, path, {"decider_id": pro.cy, "due": "2027-01-08"}))
    seen = unowned(pro)

    assert made["id"] == finding["id"] and seen["due"] == "2027-01-08" and seen["due_basis"] == "set"
    assert seen["decider"]["says"] == "Cy Okoro" and seen["decider"]["named"] is True
    assert seen["due_says"] == "Due 2027-01-08, in 11 days"
    pro.clock.set("2027-01-09T09:00:00Z")
    assert unowned(pro)["due_says"] == "Due 2027-01-08, 1 day overdue"
    assert err(send(pro, path, {"due": "2026-01-01"}))[0] == 400
    assert err(send(pro, path, {}))[0] == 400
    assert err(send(pro, path, {"due": "2027-01-20"}, REV)) == (403, "forbidden")
    assert err(send(pro, f"/v1/findings/fnd_{'0' * 20}/plan", {"due": "2027-01-20"})) == (404, "not_found")


def test_g022_a_leaver_is_due_on_their_last_day_and_the_date_says_where_it_comes_from(w):  # noqa: F811
    leaving = only(f for f in today(w, "acct-tech")["needs_decision"] if f["variant"] == "owner_leaving")

    assert leaving["due"] == "2027-01-01" and leaving["due_basis"] == "evidence"
    assert leaving["due_says"] == "Due 2027-01-01, in 4 days"
    assert leaving["decider"]["named"] is True and "sample person" in leaving["decider"]["says"]


# -- G-021: an exit-plan item is given to a named person with a date ---------------------------------------------

def test_g021_an_exit_plan_item_is_assigned_to_a_named_person_with_a_date(q):
    name(q, OP, "Dana Whitfield")
    path = f"/v1/assets/{q.a1}/work"
    before = read(q, path)
    item = before["items"][0]
    made = ok(send(q, path, {"item": item["key"], "assignee_id": q.cy, "due": "2027-01-06"}))
    got = only(i for i in made["items"] if i["key"] == item["key"])

    assert before["can_assign"] and item["assignee"] is None and item["role"] and item["text"]
    assert {i["kind"] for i in before["items"]} <= {"gap", "step"} and len(before["items"]) >= 3
    assert got["assignee"] == {"id": q.cy, "name": "Cy Okoro", "says": "Cy Okoro"} and got["due"] == "2027-01-06"
    assert got["overdue"] is False and got["assigned"]["by_says"] == "Dana Whitfield, IT operator"
    q.clock.set("2027-01-07T09:00:00Z")
    assert only(i for i in read(q, path)["items"] if i["key"] == item["key"])["overdue"] is True
    assert err(send(q, path, {"item": "gap:nothing", "assignee_id": q.cy, "due": "2027-02-01"}))[0] == 400
    assert err(send(q, path, {"item": item["key"], "assignee_id": q.cy, "due": "2027-02-01"}, REV)) == (403, "forbidden")


# -- G-020: no plan wording inside a risk record ------------------------------------------------------------------------

@pytest.mark.parametrize("who, key", [("acct-tech", "INV-02"), ("north-tech", "INV-02"), ("premium-tech", "EXP-03")])
def test_g020_a_systems_record_carries_no_plan_wording(w, who, key):  # noqa: F811
    page = card(w, sample_asset(w, key, who), who)
    spoken = [g["text"] + " " + g["plan_note"] + " " + g["label"] for g in page["if_turned_off"]["gates"]]
    spoken += [a["label"] + " " + a["reason"] for a in page["actions"]]
    spoken += [page["verdict"]["line"], *page["verdict"]["remains"]]

    assert not [text for text in spoken if PLAN_WORDS.search(text)]
    # Blocked always says by what.
    for gate in page["if_turned_off"]["gates"]:
        assert gate["status"] != "blocked" or "check" in gate["text"]


# -- G-004: the business owner answers for themselves ----------------------------------------------------------------

@pytest.fixture
def boss(pro):  # noqa: F811
    """Ana Ruiz signs in as a business owner, and IT has said which person on the roster that sign-in is."""
    name(pro, OP, "Dana Whitfield")
    name(pro, "owner", "Ana Ruiz")
    add(pro, "owner", "owner")
    pro.link = ok(send(pro, f"/v1/owners/{pro.ana}/sign-in", {"member": "owner"}))
    return pro


def test_g004_an_owner_is_asked_about_their_own_systems_and_answers_for_themselves(boss):
    ok(send(boss, f"/v1/assets/{boss.a1}/owner", {"owner_id": boss.ana, "role": "owner"}))
    asked = read(boss, "/v1/me/systems", "owner")
    question = only(asked["asks"])
    done = ok(send(boss, f"/v1/assets/{boss.a1}/owner/answer",
                   {"role": "owner", "response": "accept", "next_review": "2027-06-30"}, "owner"))
    after = read(boss, "/v1/me/systems", "owner")
    line = only(h for h in card(boss, boss.a1)["history"] if h["type"] == "owner_accepted")

    assert boss.link["member"]["says"] == "Ana Ruiz, Business owner" and asked["person"]["display_name"] == "Ana Ruiz"
    assert question["kind"] == "accept_ownership" and question["asset"]["id"] == boss.a1 and question["can_answer"]
    assert done["state"] == "accepted" and done["own"] is True and "themselves" in done["note"]
    assert "on their behalf" not in done["note"]
    assert after["asks"] == [] and [s["asset"]["id"] for s in after["systems"]] == [boss.a1]
    mine = only(after["systems"])
    assert mine["roles"] == ["business"] and mine["verdict"] and mine["decisions"]
    assert line["who"] == "Ana Ruiz, Business owner" and "on their behalf" not in line["text"]


def test_g004_an_owner_answers_only_for_a_system_that_names_them_and_a_refusal_keeps_it_open(boss):
    ok(send(boss, f"/v1/assets/{boss.a1}/owner", {"owner_id": boss.cy, "role": "owner"}))
    body = {"role": "owner", "response": "accept", "next_review": "2027-06-30"}
    theirs = err(send(boss, f"/v1/assets/{boss.a1}/owner/answer", body, "owner"))
    ok(send(boss, f"/v1/assets/{boss.a1}/owner", {"owner_id": boss.ana, "role": "owner"}))
    asking = ok(send(boss, f"/v1/assets/{boss.a1}/owner/answer",
                     {"role": "owner", "response": "question", "note": "Is this the old matcher or the new one?"}, "owner"))
    declined = ok(send(boss, f"/v1/assets/{boss.a1}/owner/answer",
                       {"role": "owner", "response": "decline", "note": "Finance no longer uses it"}, "owner"))

    assert theirs == (403, "forbidden")
    assert asking["state"] == "awaiting_acceptance" and asking["question"]["text"] == "Is this the old matcher or the new one?"
    assert declined["state"] == "declined" and declined["own"] is True
    # IT can still record an answer on someone's behalf, and that is what the record says.
    ok(send(boss, f"/v1/assets/{boss.a1}/owner", {"owner_id": boss.cy, "role": "owner"}))
    behalf = ok(send(boss, f"/v1/assets/{boss.a1}/owner/response",
                     {"role": "owner", "response": "accept", "note": "By phone", "next_review": "2027-06-30"}))
    assert behalf["own"] is False and "on their behalf" in behalf["note"]
    assert err(send(boss, f"/v1/assets/{boss.a1}/owner/answer", body)) == (403, "forbidden")    # IT has no such answer


def test_g004_a_sign_in_that_is_nobody_on_the_roster_is_told_so_and_a_sample_cannot_link_one(pro):  # noqa: F811
    add(pro, "owner", "owner")
    page = read(pro, "/v1/me/systems", "owner")

    assert page["person"] is None and page["systems"] == [] and "has not said which person" in page["note"]
    assert err(send(pro, f"/v1/owners/{pro.ana}/sign-in", {"member": "nobody"}))[0] == 400
    assert err(send(pro, f"/v1/owners/{pro.ana}/sign-in", {"member": "owner"}, REV)) == (403, "forbidden")
    sample = read(pro, "/v1/me/systems", "acct-tech")
    assert sample["person"] is None and "sample" in sample["note"]


# -- G-029: one offboarding record -------------------------------------------------------------------------------

@pytest.fixture
def leaver(q):
    """Ana Ruiz is leaving. She is accountable for the invoice assistant."""
    name(q, OP, "Dana Whitfield")
    q.off = ok(send(q, f"/v1/owners/{q.ana}/offboarding", {"last_day": "2027-01-15"}))
    return q


def test_g029_one_record_lists_what_a_leaver_answers_for_with_the_picture(leaver):
    record = leaver.off
    listed = read(leaver, "/v1/offboardings")

    assert record["state"] == "open" and record["person"]["name"] == "Ana Ruiz" and record["last_day"] == "2027-01-15"
    assert record["opened"]["by_says"] == "Dana Whitfield, IT operator"
    assert record["progress"] == {"done": 0, "total": len(record["tasks"])} and len(record["tasks"]) >= 2
    assert all(t["key"] and t["text"] and t["done"] is None and t["assignee"] is None for t in record["tasks"])
    assert any(t["asset"] and t["asset"]["id"] == leaver.a1 for t in record["tasks"])
    branch = only(record["picture"]["branches"])
    assert record["picture"]["centre"] == "Ana Ruiz" and branch["asset"]["id"] == leaver.a1 and branch["touches"]
    assert "Ana Ruiz" in record["message"] and "2027-01-15" in record["message"] and "Nothing was sent" in record["note"]
    assert [o["id"] for o in listed["offboardings"]] == [record["id"]]
    assert read(leaver, f"/v1/offboardings/{record['id']}") == {**record, "context": record["context"]}
    # One open record per person: asking again gives the same one back.
    assert ok(send(leaver, f"/v1/owners/{leaver.ana}/offboarding", {"last_day": "2027-01-15"}))["id"] == record["id"]


def test_g029_a_task_is_assigned_dated_ticked_and_the_record_is_closed(leaver):
    record = leaver.off
    path = f"/v1/offboardings/{record['id']}/tasks"
    first, second = record["tasks"][0]["key"], record["tasks"][1]["key"]
    ok(send(leaver, path, {"task": first, "assignee_id": leaver.cy, "due": "2027-01-10"}))
    ticked = ok(send(leaver, path, {"task": first, "state": "done", "note": "Cy accepted by email"}))
    task = only(t for t in ticked["tasks"] if t["key"] == first)
    early = err(send(leaver, f"/v1/offboardings/{record['id']}/closure", {"note": "Done"}))
    ok(send(leaver, path, {"task": second, "state": "done"}))
    for rest in ticked["tasks"][2:]:
        ok(send(leaver, path, {"task": rest["key"], "state": "done"}))
    # W7: a tick is a person's word. Each system also needs its one outcome, settled, before the record closes.
    for system in ticked["systems"]:
        ok(send(leaver, f"/v1/offboardings/{record['id']}/outcomes", {"asset_id": system["asset"]["id"], "outcome": "transfer", "new_owner_id": leaver.cy}))
        ok(send(leaver, f"/v1/assets/{system['asset']['id']}/owner/response", {"role": "owner", "response": "accept", "note": "By email", "next_review": "2027-06-30"}))
    closed = ok(send(leaver, f"/v1/offboardings/{record['id']}/closure", {"note": "Everything handed over"}))

    assert task["assignee"]["name"] == "Cy Okoro" and task["due"] == "2027-01-10"
    assert task["done"]["by_says"] == "Dana Whitfield, IT operator" and task["done"]["note"] == "Cy accepted by email"
    assert ticked["progress"]["done"] == 1
    assert early == (409, "tasks_open")
    assert closed["state"] == "closed" and closed["closed"]["by"] == OP
    assert err(send(leaver, path, {"task": first, "state": "open"})) == (409, "offboarding_closed")
    assert err(send(leaver, path, {"task": "nothing", "state": "done"}))[0] in (400, 409)


def test_g029_todays_next_step_leads_to_the_record_and_only_it_writes_one(w):  # noqa: F811
    leaving = only(f for f in today(w, "acct-tech")["needs_decision"] if f["variant"] == "owner_leaving")
    person = leaving["subject"]["id"]

    assert leaving["next_step"] == "Start offboarding" and leaving["action"] == "Start its retirement"
    assert err(send(w, f"/v1/owners/{person}/offboarding", {}, "acct-tech")) == (403, "forbidden")
    assert read(w, "/v1/offboardings", "acct-tech")["offboardings"] == []


# -- the surface ------------------------------------------------------------------------------------------------------

WRITES = {"approval_record", "purpose_record", "version_record", "lineage_record", "work_assign", "decision_plan",
          "owner_link", "owner_answer", "offboarding_open", "offboarding_task", "offboarding_close"}
READS = {"asset_verdict", "verdicts_list", "evidence_names", "approval_get", "purpose_get", "versions_get", "work_get",
         "my_systems", "offboardings_list", "offboarding_get"}


def test_the_package_serves_its_operations_and_none_of_them_is_an_mcp_tool(w):  # noqa: F811
    from deputyguard.ext import record

    mine = {op.name: op for op in record.OPERATIONS}
    assert set(mine) == WRITES | READS and set(mine) <= {op.name for op in OPERATIONS}
    assert {n for n, op in mine.items() if op.method == "POST"} == WRITES
    assert all(mine[n].permission for n in WRITES)             # every write names a permission no sample holds
    assert not set(mine) & set(MCP_TOOLS)
    for op in mine.values():
        if op.method != "POST":
            continue
        path = op.path.replace("{asset_id}", "agt_" + "0" * 20).replace("{owner_id}", "per_" + "0" * 20) \
            .replace("{finding_id}", "fnd_" + "0" * 20).replace("{offboarding_id}", "off_" + "0" * 20)
        assert w.client.post(path, json={}).status_code == 401, path
        assert err(send(w, path, {}, "acct-tech")) == (403, "forbidden"), path
        assert err(send(w, path, {}, "ins-cco")) == (403, "forbidden"), path


def test_what_a_person_enters_is_never_stored_as_evidence_and_the_log_keeps_who(q):
    name(q, OP, "Dana Whitfield")
    before = len(q.store.observations(q.ws))
    ok(send(q, f"/v1/assets/{q.a1}/approval", APPROVAL))
    ok(send(q, f"/v1/assets/{q.a1}/purpose", PURPOSE))
    kinds = [e.kind for e in q.store.events(q.ws)]
    last = q.store.events(q.ws)[-1]

    assert len(q.store.observations(q.ws)) == before
    assert kinds[-2:] == ["approval_recorded", "purpose_recorded"]
    assert last.actor == OP and last.actor_name == "Dana Whitfield" and last.recorded_at is not None
    assert "hunter2" not in json.dumps([e.payload for e in q.store.events(q.ws)])


# -- in a browser -------------------------------------------------------------------------------------------------

SCALE_WORDS = {"Read from the system itself (a simulated connection)", "From an uploaded file",
               "Entered by a person, not verified", "Asked, not confirmed", "Not confirmed", "Not known"}
EIGHT = ["Proposed", "Assessed", "Approved", "In service", "Under review", "Out of service", "Retired", "Disposed"]
# A system and an inventory row show the eight stages of its life; a case keeps the six of its own rail.
EIGHT = ["Proposed", "Assessed", "Approved", "In service", "Under review", "Out of service", "Retired", "Disposed"]


@pytest.fixture(scope="module")
def console():
    """The record's screens in headless Chrome on loopback: a read-only sample, then a local operator who keeps a
    system's record and a business owner who answers for themselves."""
    import subprocess
    import threading
    import time

    import uvicorn

    from conftest import APP, CHROME, NODE, free_port
    from deputyguard.rest import create_app
    from test_dg02 import asset, asset_id, op_world
    from test_dg03 import register
    from test_dg04 import SYSTEMS, build

    if not (NODE and CHROME):
        pytest.skip("needs Node 20+ and a local Chrome or Chromium (set DEPUTYGUARD_CHROME to its path)")
    world = build(op_world())
    name(world, OP, "Dana Whitfield")
    name(world, "owner", "Ana Ruiz")
    add(world, "owner", "owner")
    # A third system that nobody answers for, with Ana Ruiz proposed as its owner, and a case on the first.
    extra = asset("A-3", "Timesheet reminder", purpose="Reminds staff about timesheets")
    assert register(world, SYSTEMS + [extra], at="2026-12-23T08:00:00Z").status_code == 200
    ok(send(world, f"/v1/assets/{asset_id(world, 'A-3')}/owner", {"owner_id": world.ana, "role": "owner"}))
    opened(world)
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(world.store, world.service), host="127.0.0.1", port=port,
                                           log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    try:
        found = {}
        for phase in ("sample", "local"):
            run = subprocess.run([NODE, str(APP / "web-tests" / "browser-check.mjs"), f"http://127.0.0.1:{port}", CHROME,
                                  f"record:{phase}"], capture_output=True, text=True, timeout=300)
            assert run.returncode == 0, run.stderr[-3000:] or run.stdout[-3000:]
            found[phase] = json.loads(run.stdout)
        found["events"] = [e.kind for e in world.store.events(world.ws)]
        yield found
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_console_a_system_page_leads_with_the_one_verdict_and_the_eight_stages(console):
    system = console["sample"]["system"]
    assert system["line"].startswith("Evidence disagrees · Found · From an uploaded file · ")
    assert system["stages"] == EIGHT and len(system["words"]) == 8
    # Both readings are named with their dates, and the page says which governs and why.
    assert len(system["readings"]) == 2 and system["readings"][0].startswith("Systems list: ")
    assert system["readings"][1].endswith("Governs") and "more cautious one governs" in system["disagrees"]
    assert system["parts"] == ["Overview", "Linked", "Connections", "Activity", "Exit plan", "Records and retention",
                               "Decisions", "Evidence", "History", "Everything"]
    assert system["shown"] == ["overview"] and system["after_exit"] == ["exit"] and system["after_everything"] == 9
    assert system["plan_words"] == [] and system["writes_offered"] == 0            # G-020, and a sample only reads
    # G-147: "above" is said only where the form stands above. A sample draws it now, shut (DEMO-1).
    assert system["owner_form"] is True or "propose a new owner above" not in system["keep"]
    assert system["stops"].startswith("If this is switched off: what stops is not known.")
    assert "no approver, date, version or place" in system["approval"] and system["in_place"].startswith("Cannot be compared")
    assert "reports version r2" in system["versions"] and system["work_rows"] >= 1
    assert system["history_rows"] >= 3 and "Source: Systems list" in system["history_first"]


def test_console_statements_use_one_scale_and_evidence_is_named_not_coded(console):
    system = console["sample"]["system"]
    assert system["chips"] and set(system["chips"]) <= SCALE_WORDS and "Not known" in system["chips"]
    assert system["codes_in_text"] == 0
    assert all(re.search(r"^Evidence: [A-Z].* \(\w{3} \d{1,2} \w{3} \d{4}\)", line) for line in system["evidence_summaries"])
    assert all(re.search(r" · \w{3} \d{1,2} \w{3} \d{4}, \d\d:\d\d ", row) for row in system["evidence_rows"])
    assert all(row.endswith(tuple(SCALE_WORDS)) for row in system["evidence_rows"])
    evidence = console["sample"]["evidence"]
    assert "Brought in by" in evidence["provenance"] and "not a fingerprint of the original file" in evidence["provenance"]
    assert evidence["chip"] == "From an uploaded file" and evidence["reference"].startswith("Not shown to your role.")


def test_console_inventory_rows_and_cases_each_carry_their_rail(console):
    inventory, case = console["sample"]["inventory"], console["local"]["case"]
    assert inventory["rails"] == inventory["rows"] >= 5 and inventory["marks"] == 8 * inventory["rows"]
    assert inventory["spoken"].startswith("Proposed: Not recorded, Assessed: Not recorded, ") and "Under review" in inventory["key"]
    assert case["stages"] == EIGHT and case["words"][5] == "In progress"
    assert case["line"] == case["line_on_system"]                                  # one verdict, wherever it is shown
    assert case["line"].startswith("Going out of service (quarantine) · Asked, not confirmed · ")


def test_console_a_today_card_says_the_next_step_and_its_task_is_first_on_the_record(console):
    sample = console["sample"]
    assert "Start offboarding" in sample["today"]["buttons"] and "Open the record" not in sample["today"]["buttons"]
    # Today is one queue in one format: who it waits on, by when, and how long it has been open.
    assert all(line.startswith(("You, as IT operator", "Nobody named")) for line in sample["today"]["who"])
    assert all("No date set" in line or "Due " in line for line in sample["today"]["who"])
    task = sample["task"]
    assert task["heading"] == "What you came here to do" and task["first_in_pane"] == "task-first"
    assert task["href"].endswith(f"task={task['first']}") and task["self_links"] == 0
    plan = console["local"]["plan"]
    assert plan["who_before"].startswith("The proposed owner") and "No date set" in plan["who_before"]
    assert plan["who_after"].startswith("Cy Okoro")
    assert "Due Fri 8 Jan 2027 (a member set the date)" in plan["who_after"]            # one date format on the page


def test_console_a_sample_offers_nothing_that_writes_and_no_dead_control(console):
    import pins_record
    sample = console["sample"]
    import pins_agent
    import pins_inventory
    # The systems table and the record of a person are the inventory package's: its chips, headings and "Close
    # record", which took the place of "Close preview", are pinned there.
    before = {"Overview", "Connections", "History", "Map", "Table", "Print or save as PDF", "Show",
              "Needs you", "To read", "Waiting on others", "Watching", "What this role does here", "Got it",
              "Download inventory (CSV)",
              "New case"} | pins_inventory.BUTTONS | pins_agent.BUTTONS                       # every page of Cases offers "New case"
    seen = {re.sub(r" \(\d+\)$", "", label) for label in sample["buttons"]}      # a count beside a label is not the label
    assert pins_record.BUTTONS <= seen <= before | pins_record.BUTTONS
    assert sample["writes"] == [] and sample["dead_controls"] == [] and sample["console_errors"] == []
    assert sample["requests_elsewhere"] == []
    assert sample["leaver_button"] == "Start offboarding" and sample["person"]["start_offered"] == 0
    # DEMO-1: the form stands there with every control off, and the page says once why.
    assert sample["person"]["shut"] > 0 and "read-only" in sample["person"]["reason"]
    assert "No sign-in is tied to this person" in sample["person"]["sign_in"]
    assert "stands for a role, not for a person" in sample["mine"]
    assert sample["offboardings"].startswith("No offboarding record has been opened.")


def test_console_a_person_enters_what_stops_an_approval_a_version_and_who_does_an_item(console):
    local = console["local"]
    assert local["stops"]["sentence"].startswith("If this is switched off: this work stops: Matching supplier invoices")
    assert local["stops"]["chip"] == "Entered by a person, not verified"
    assert local["stops"]["by"].endswith("by Dana Whitfield, IT operator.")
    assert local["approval"]["says"].startswith("Approved by Helen Brandt, Finance director on Fri 20 Nov 2026, version r1.")
    assert local["approval"]["chip"] == "Entered by a person, not verified"
    assert local["approval"]["in_place"].startswith("Cannot be compared")
    assert "credit notes" in only(local["versions"]) and "Entered by a person, not verified" in only(local["versions"])
    assert all("Nobody named: falls to" in row for row in local["work_before"])
    assert "Cy Okoro" in only(local["work_after"]) and "by Dana Whitfield, IT operator." in only(local["work_after"])
    assert any("Approval entered" in line and "By Dana Whitfield, IT operator" in line for line in local["history"])
    assert "To transfer it, propose a new owner above." in local["before"]["keep"]   # said where the form is above


def test_console_a_refusal_on_someones_behalf_asks_twice(console):
    decline = console["local"]["decline"]
    assert decline["confirm_hidden_first"] and decline["confirm_shown"] and decline["after_leaving"]
    assert "refusal on their behalf, under your name" in decline["asks"]
    assert decline["state"] == "Not yet accepted"                                  # leaving it recorded nothing
    assert console["events"].count("owner_responded") == 1                         # only the owner's own acceptance


def test_console_one_offboarding_record_is_opened_assigned_ticked_and_not_closed_early(console):
    local = console["local"]
    off = local["offboarding"]
    assert "No sign-in is tied" in local["person"]["sign_in_before"]
    # The tie is recorded from the Access part of the person's record now, in that part's words.
    assert local["person"]["sign_in_after"].startswith("Ana Ruiz holds the Business owner role here")
    assert off["title"] == "Offboarding: Ana Ruiz" and off["lede"] == "Last day Fri 15 Jan 2027. 0 of 4 tasks ticked."
    assert off["tasks"] == 4 and off["picture_nodes"] >= 3 and off["table_rows"] >= 1   # a table for the picture
    # The message goes through the outbox: text to copy, and a place to record what a person did with it.
    assert off["buttons"] == ["Print or save as PDF", "Copy message", "Record this"] and "Nothing was sent" in off["note"]
    assert "Cy Okoro" in off["ticked"] and "Sun 10 Jan 2027" in off["ticked"] and "Agreed with Cy by phone" in off["ticked"]
    assert off["lede_after"].endswith("1 of 4 tasks ticked.") and "Tasks are still open" in off["close_refused"]
    assert only(off["listed"]).startswith("Ana RuizFri 15 Jan 2027Open1 of 4")
    assert "offboarding_closed" not in console["events"]


def test_console_a_business_owner_is_asked_on_today_and_answers_for_themselves(console):
    local = console["local"]
    owner = local["owner"]
    assert owner["today"].startswith("For you, Ana Ruiz1 question is waiting for your own answer.")
    # The sidebar carries no shortcut of the owner's own now: the way to their systems is on the workbench itself.
    assert owner["shortcut"] == [] and owner["mine_link"] is True
    assert owner["ask"] == "Will you be accountable for Timesheet reminder?"
    assert "recorded as your own answer" in owner["decline_asks"]
    assert owner["systems_before"] == ["Invoice assistant"]
    assert owner["systems_after"] == ["Invoice assistant", "Timesheet reminder"]
    assert owner["verdicts"][1].startswith("Owned · Entered by a person, not verified · ")
    assert only(owner["decided"]).endswith("answering for themselves. No access changed.")
    assert local["writes"] == [
        "POST /v1/assets/{id}/purpose", "POST /v1/assets/{id}/approval", "POST /v1/assets/{id}/versions",
        "POST /v1/assets/{id}/work", "POST /v1/findings/{id}/plan", "POST /v1/people/records/{id}/access",
        "POST /v1/owners/{id}/offboarding", "POST /v1/offboardings/{id}/tasks", "POST /v1/offboardings/{id}/closure",
        "POST /v1/assets/{id}/owner/answer"]
    assert local["dead_controls"] == [] and local["console_errors"] == [] and local["requests_elsewhere"] == []
    for kind in ("purpose_recorded", "approval_recorded", "version_recorded", "work_assigned", "decision_planned",
                 "owner_linked", "offboarding_opened", "offboarding_task"):
        assert kind in console["events"], kind
