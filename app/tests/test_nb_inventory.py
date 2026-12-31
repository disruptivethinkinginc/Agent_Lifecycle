"""Next build, package ``inventory``: one systems table, counted conditions, the People lens, one person record.

Everything is synthetic and local. A sign-in is a stand-in with no password, a person's answer is entered by a
named person and not verified, and nothing here reaches another system.
"""
from __future__ import annotations

import json
import re
import subprocess

import pytest

from deputyguard import accounts
from deputyguard.ext import inventory as pkg

from conftest import APP, CHROME, NODE, free_port, only, seeded_world
from test_dg02 import (OP, PEOPLE, W1, W2, asset, asset_id, auth, create, events, imp, ok, person_id, read, register,
                       roster, send, status)
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)

CCO, IT, TECH, LAB = "ins-cco", "ins-it", "acct-tech", "lab-tech"
GROUPS = {"owner_missing", "unreviewed_ai", "material_access_change", "exit_incomplete", "retired_activity_returned"}
SHOW = {"outside", "shared", "sensitive", "nobody", "not_reviewed", "not_listed", "marked"}
REVIEW = {"owner_leaving", "no_deputy", "not_assessed", "high_no_approval", "approval_out_of_date", "review_overdue",
          "exit_plan", "held"}
TEN = [asset(f"T-{n:02d}", f"Ten system {n:02d}", owner_id="P-1", owner="Ana Ruiz") for n in range(1, 11)]


def systems(world, who: str = CCO, **kw) -> dict:
    return read(world, "/v1/inventory/systems", who, **kw)


def row(page: dict, name: str) -> dict:
    return only(r for r in page["rows"] if r["name"] == name)


def code(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


@pytest.fixture
def ten(w):  # noqa: F811
    """A local workspace on a paid plan with three people and ten systems that Ana Ruiz is named on."""
    w.ws = create(w)
    accounts.set_plan(w.store, w.ws, "Professional", now=w.clock())
    roster(w)
    ok(register(w, TEN))
    w.ids = [asset_id(w, f"T-{n:02d}") for n in range(1, 11)]
    w.ana, w.cy = person_id(w, "P-1"), person_id(w, "P-3")
    return w


# -- INV-1: conditions are counted chips, on every plan --------------------------------------------------------------

def test_inv1_the_five_groups_and_the_seven_show_options_are_all_counted_conditions(w):  # noqa: F811
    page = systems(w)
    held = {c["key"]: c for c in page["conditions"]}

    assert GROUPS | SHOW | REVIEW <= set(held)
    for key, condition in held.items():
        assert condition["count"] == sum(1 for r in page["rows"] if key in r["conditions"]), key
        assert condition["label"] and condition["says"] and condition["group"] in pkg.CONDITION_GROUPS
    # The two groups that held something in the sample still do, as conditions.
    assert held["unreviewed_ai"]["count"] == 1 and "unreviewed_ai" in row(page, "Claude desktop app")["conditions"]
    assert "exit_incomplete" in row(page, "Quote Assistant")["conditions"]
    # 12, not 13: the sample's proposed system (UW-17) is midway through approval, so its rule set is decided (DEMO-2).
    assert held["not_assessed"]["count"] == 12
    # A system inside a line that was stated as having no source says so on its own row.
    assert row(page, "Claims Triage Draft")["scope"]["state"] == "no_source"
    assert row(page, "Quote Assistant")["scope"] is None


def test_inv1_conditions_are_on_every_plan(w):  # noqa: F811
    assert status(w, "/v1/groups", LAB) == (403, "plan_required")          # a saved group is still a paid part
    page = systems(w, LAB)
    assert page["rows"] == [] and {c["count"] for c in page["conditions"]} == {0}
    assert GROUPS | SHOW <= {c["key"] for c in page["conditions"]}


def test_inv1_a_condition_never_counts_what_the_viewer_may_not_open(w):  # noqa: F811
    """Restrictions apply before aggregation: IT reads no compliance record, so it is offered no chip about one."""
    mine, theirs = systems(w, IT), systems(w)
    assert "not_assessed" not in {c["key"] for c in mine["conditions"]}
    assert all(r["rules"] is None and "not_assessed" not in r["conditions"] for r in mine["rows"])
    assert mine["measures"]["assessed"]["figure"] is None and "not shown to" in mine["measures"]["assessed"]["says"]
    assert theirs["measures"]["assessed"]["figure"] == 5
    assert "rules" not in mine["columns"]["default"] and "rules" in theirs["columns"]["default"]
    # A hold is told to every role as a reference and nothing more: no matter, no title, no count of matters.
    held = [r for r in mine["rows"] if "held" in r["conditions"]]
    assert held and "matter" not in json.dumps(held).lower()


# -- INV-4, INV-5: one table, and the facts a row must show ----------------------------------------------------------

def test_inv5_every_row_holds_the_default_columns_and_never_a_blank_or_a_guess(w):  # noqa: F811
    page = systems(w)
    assert page["columns"]["default"] == ["name", "type", "stage", "tier", "owner", "approval", "rules", "next_review",
                                          "open_items"]
    assert {c["key"] for c in page["columns"]["all"]} >= {"line", "team", "purpose", "runs_as", "reach", "ai", "registered"}
    assert len(page["rows"]) == 18 and sum(1 for r in page["rows"] if r["row"] == "system") == 17
    for r in page["rows"]:
        for column in page["columns"]["default"]:
            cell = r[column] if column not in ("name", "type") else r["name" if column == "name" else "kind_says"]
            says = cell if isinstance(cell, (str, int)) else cell["says"]
            assert says not in ("", None), (r["name"], column)

    pricing = row(page, "Renewal Pricing Assistant")
    assert pricing["tier"] == {"tier": "high", "says": "High", "basis": "Risk class on the systems list", "reason": None}
    # The systems list says approved and no approval record exists: that is a claim, never "Approved".
    assert pricing["approval"]["state"] == "claimed" and pricing["approval"]["says"] == "Approval claimed, no record"
    assert pricing["rules"]["state"] == "reviewed" and pricing["rules"]["says"] == "Applies"
    assert pricing["next_review"]["says"] == "Not recorded" and pricing["next_review"]["date"] is None
    assert pricing["stage"]["stage"] and pricing["stage"]["says"]
    assert pricing["owner"]["says"] == "Dana Okafor" and pricing["owner"]["technical"] == "Rafael Mbeki"
    assert "high_no_approval" in pricing["conditions"] and pricing["open_items"] >= 0
    app = row(page, "Claude desktop app")
    assert app["row"] == "app" and app["stage"]["says"] == "Found, not registered"
    assert app["tier"]["tier"] is None and app["tier"]["says"] == "Not a system"
    assert row(page, "Loss-run Parser Script")["rules"]["says"] == "Not assessed"


def test_inv5_an_approval_record_makes_it_approved_with_its_date(ten):
    path = f"/v1/assets/{ten.ids[0]}/approval"
    before = row(systems(ten, OP), "Ten system 01")
    ok(send(ten, path, {"approver": "Cy Okoro", "approved_on": "2026-12-01", "version": "v1", "kept_in": "Ticket 12"}))
    after = row(systems(ten, OP), "Ten system 01")

    assert before["approval"]["state"] == "none" and before["approval"]["says"] == "No approval on record"
    assert after["approval"]["state"] == "approved" and after["approval"]["at"] == "2026-12-01"
    assert after["approval"]["approver"] == "Cy Okoro"
    measures = systems(ten, OP)["measures"]
    assert (measures["approved"]["figure"], measures["approved"]["of"]) == (1, 10)


# -- INV-6: bulk actions on ticked rows ----------------------------------------------------------------------------

def test_inv6_a_review_is_asked_of_the_owners_of_ten_ticked_systems(ten):
    for system in ten.ids:                                               # Ana accepts nothing yet: she is named
        ok(send(ten, f"/v1/assets/{system}/owner", {"owner_id": ten.ana, "role": "owner"}))
        ok(send(ten, f"/v1/assets/{system}/owner/response",
                {"role": "owner", "response": "accept", "note": "Said yes by phone", "next_review": "2027-06-30"}))
    done = ok(send(ten, "/v1/inventory/reviews/ask", {"asset_ids": ten.ids, "due": "2027-01-31"}))

    assert done["asked"] == 10 and done["refused"] == [] and "Nothing was sent" in done["says"]
    asked = events(ten, ten.ws, "review_asked")
    assert len(asked) == 10 and {e.payload["due"] for e in asked} == {"2027-01-31"} and {e.actor for e in asked} == {OP}
    page = systems(ten, OP)
    assert all(r["next_review"]["asked"] for r in page["rows"])
    assert only(c for c in page["conditions"] if c["key"] == "review_asked")["count"] == 10


def test_inv6_a_review_is_not_asked_where_nobody_answers_and_never_by_a_sample_or_a_role_without_it(ten):
    ok(register(ten, [asset("N-1", "Nobody's script")], W2))
    lone = asset_id(ten, "N-1")
    done = ok(send(ten, "/v1/inventory/reviews/ask", {"asset_ids": [lone, ten.ids[0]], "due": "2027-01-31"}))
    assert done["asked"] == 1 and [(r["name"], r["reason"]) for r in done["refused"]] == [
        ("Nobody's script", "nobody answers for it")]
    assert send(ten, "/v1/inventory/reviews/ask", {"asset_ids": ten.ids, "due": "soon"}).status_code == 400
    assert send(ten, "/v1/inventory/reviews/ask", {"asset_ids": [], "due": "2027-01-31"}).status_code == 400
    accounts.grant(ten.store, ten.ws, "reviewer", "reviewer", actor=OP, now=ten.clock())
    assert code(send(ten, "/v1/inventory/reviews/ask", {"asset_ids": ten.ids, "due": "2027-01-31"}, "reviewer")) \
        == (403, "forbidden")
    some = systems(ten, TECH)["rows"][0]["id"]
    assert send(ten, "/v1/inventory/reviews/ask", {"asset_ids": [some], "due": "2027-01-31"}, TECH).status_code in (403, 404)
    # What each role is offered, and why not, is said by the server and not worked out in the browser.
    can = systems(ten, "reviewer")["can"]
    assert can["ask_review"] == {"allowed": False, "why": "The Approver role does not ask for reviews. The IT operator "
                                                         "or the compliance officer does."}
    sample = systems(ten, TECH)["can"]
    assert {k: v["allowed"] for k, v in sample.items()} == {"assign": False, "ask_review": False, "decide_rules": False,
                                                           "place": False, "export": True}
    assert "sample" in sample["assign"]["why"] and "read-only" in sample["assign"]["why"]


def test_inv6_ten_ticked_systems_are_given_a_line_of_business_and_a_team(ten):
    done = ok(send(ten, "/v1/inventory/placement",
                   {"asset_ids": ten.ids, "line_of_business": "Client accounts", "team": "Finance operations"}))
    page = systems(ten, OP)

    assert done["placed"] == 10
    for r in page["rows"]:
        assert r["line"]["says"] == "Client accounts" and r["team"]["says"] == "Finance operations"
        assert r["line"]["basis"].startswith("Entered by ") and "not verified" in r["line"]["basis"]
    assert send(ten, "/v1/inventory/placement", {"asset_ids": ten.ids}).status_code == 400
    assert send(ten, "/v1/inventory/placement", {"asset_ids": ten.ids, "team": "x" * 81}).status_code == 400


# -- INV-8: a line of business and a team on every system -----------------------------------------------------------

def test_inv8_no_line_of_business_in_scope_lists_no_system_while_systems_exist(w):  # noqa: F811
    page = systems(w)
    for r in page["rows"]:
        if r["row"] == "system":
            assert r["line"]["name"] and r["team"]["name"], r["name"]
    assert row(page, "Renewal Pricing Assistant")["line"]["says"] == "Pricing"
    assert row(page, "Renewal Pricing Assistant")["team"]["says"] == "Pricing"
    parts = read(w, "/v1/boundary", CCO)["parts"]
    in_scope = [p for p in parts if p["state"] == "in_scope"]
    assert len(in_scope) == 3 and all(p["systems"] for p in in_scope)
    assert sum(len(p["systems"]) for p in parts) == 17
    assert {g["key"] for g in page["groupings"]} == {"owner", "team", "line", "tier", "stage"}


def test_inv8_a_systems_list_can_carry_a_column_for_each(ten):
    ok(register(ten, [asset("L-1", "Ledger poster", owner_id="P-3", owner="Cy Okoro", line_of_business="Tax",
                            team="Tax operations"), asset("L-2", "Plain script")], W2))
    page = systems(ten, OP)
    placed, plain = row(page, "Ledger poster"), row(page, "Plain script")

    assert (placed["line"]["says"], placed["team"]["says"]) == ("Tax", "Tax operations")
    assert placed["line"]["basis"] == "From the systems list"
    # Nothing is guessed for the one that names neither. Its owner's team is offered as that, and labelled.
    assert plain["line"] == {"name": None, "says": "Not recorded", "basis": None}
    assert plain["team"]["says"] == "Not recorded"
    owned = row(page, "Ten system 01")["team"]
    assert owned == {"name": "Finance", "says": "Finance", "basis": "Its owner's team on the staff list"}
    layout = only(f for f in json.loads((APP / "deputyguard" / "web" / "formats.json").read_text())["formats"]
                  if f["id"] == "asset_register")
    assert {"line_of_business", "team"} <= {f["name"] for f in layout["fields"]}


# -- INV-7, PPL-1: the People lens and the one person record ----------------------------------------------------------

def test_inv7_everyone_named_on_a_system_is_listed_with_systems_open_items_and_leaving_date(w):  # noqa: F811
    page = read(w, "/v1/inventory/people", CCO)
    named = {p["name"]: p for p in page["people"]}

    assert len(named) == 7 and all(p["systems"]["total"] > 0 for p in named.values())
    assert named["Rafael Mbeki"]["systems"] == {"accountable": 0, "technical": 15, "deputy": 0, "total": 15}
    assert named["Imani Castellanos"]["systems"]["accountable"] == 5 and named["Imani Castellanos"]["team"] == "Underwriting"
    assert all(set(p) >= {"id", "staff_id", "status_says", "leaving", "open_items", "access"} for p in named.values())
    assert all(p["access"] is None for p in named.values())             # no owner is a member in this sample
    leaving = {p["name"]: p for p in read(w, "/v1/inventory/people", TECH)["people"]}
    assert leaving["Morgan Ellis"]["leaving"] and leaving["Morgan Ellis"]["status_says"] == "Leaving"
    assert leaving["Morgan Ellis"]["open_items"] >= 1


def test_ppl1_a_person_named_on_a_system_and_a_member_are_one_record(ten):
    """Linked by a recorded answer, never by a silent match of names."""
    accounts.set_account_name(ten.store, "owner", "Ana Ruiz") if hasattr(accounts, "set_account_name") else \
        ok(ten.client.post("/v1/account/name", json={"name": "Ana Ruiz"}, headers=auth("owner")))
    accounts.grant(ten.store, ten.ws, "owner", "owner", actor=OP, now=ten.clock())
    before = only(m for m in read(ten, "/v1/people")["members"] if m["key"] == "owner")
    lens = {p["name"]: p for p in read(ten, "/v1/inventory/people")["people"]}

    assert before["person"] is None and before["proposed"]["name"] == "Ana Ruiz" and before["proposed"]["id"] == ten.ana
    assert before["proposed"]["says"] == "Is this the same person as Ana Ruiz, Finance?"
    assert lens["Ana Ruiz"]["access"] is None                               # a name alone ties nothing

    linked = ok(send(ten, f"/v1/people/records/{ten.ana}/access", {"sign_in": "owner"}))
    after = only(m for m in read(ten, "/v1/people")["members"] if m["key"] == "owner")
    record = read(ten, f"/v1/people/records/{ten.ana}")

    assert linked["status"] == "linked" and after["person"] == {"id": ten.ana, "name": "Ana Ruiz"}
    assert after["proposed"] is None
    assert record["access"]["title"] == "Business owner" and record["access"]["sign_in"] == "Local business owner"
    assert record["person"]["name"] == "Ana Ruiz" and record["person"]["team"] == "Finance"
    assert len(record["systems"]["accountable"]) == 10 and record["systems"]["technical"] == []
    assert read(ten, "/v1/inventory/people")["people"][0]["access"]["title"] == "Business owner"
    assert "no password" in record["access"]["says"]


# -- PPL-3: one add flow that matches before it creates ---------------------------------------------------------------

def test_ppl3_adding_a_person_proposes_an_existing_record_before_it_creates_one(ten):
    first = ok(send(ten, "/v1/people/records", {"name": "cy  okoro"}))
    assert first["status"] == "match" and first["matches"] == [
        {"id": ten.cy, "name": "Cy Okoro", "team": "Tax", "exact": True, "says": "Is this the same person as Cy Okoro, Tax?"}]
    assert len(read(ten, "/v1/owners")["owners"]) == 3                       # nothing was created by asking

    same = ok(send(ten, "/v1/people/records", {"name": "Cy Okoro", "same_as": ten.cy}))
    assert same["status"] == "found" and same["person"]["id"] == ten.cy
    assert len(read(ten, "/v1/owners")["owners"]) == 3
    # Somebody with exactly the same name cannot be told apart from them without a staff number.
    assert code(send(ten, "/v1/people/records", {"name": "Cy Okoro", "same_as": "new"})) == (409, "conflict")

    near = ok(send(ten, "/v1/people/records", {"name": "C. Okoro", "team": "Tax"}))
    assert near["status"] == "match" and near["matches"][0]["exact"] is False
    made = ok(send(ten, "/v1/people/records", {"name": "C. Okoro", "team": "Tax", "same_as": "new"}))
    fresh = ok(send(ten, "/v1/people/records", {"name": "Dee Marsh", "team": "Studio"}))

    assert made["status"] == "added" and fresh["status"] == "added" and "typed in by" in fresh["says"]
    assert {p["display_name"] for p in read(ten, "/v1/owners")["owners"]} >= {"C. Okoro", "Dee Marsh"}


def test_ppl3_the_same_flow_gives_the_new_person_a_role_and_links_the_two(ten):
    made = ok(send(ten, "/v1/people/records", {"name": "Dee Marsh", "team": "Studio", "role": "owner", "sign_in": "owner"}))
    member = only(m for m in read(ten, "/v1/people")["members"] if m["key"] == "owner")

    assert made["status"] == "added" and made["access"]["title"] == "Business owner"
    assert member["person"] == {"id": made["person"]["id"], "name": "Dee Marsh"}
    assert "no password" in made["says"] and "Nothing was sent" in made["says"]
    # A role without a sign-in, a sign-in that is taken and a role this build does not have are all refused whole.
    for body in ({"name": "Eli Voss", "role": "owner"}, {"name": "Eli Voss", "role": "owner", "sign_in": "owner"},
                 {"name": "Eli Voss", "role": "emperor", "sign_in": "board"}):
        assert send(ten, "/v1/people/records", body).status_code in (400, 409)
    assert "Eli Voss" not in {p["display_name"] for p in read(ten, "/v1/owners")["owners"]}


def test_ppl3_only_whoever_runs_the_workspace_adds_a_person_and_never_in_a_sample(ten):
    accounts.grant(ten.store, ten.ws, "reviewer", "reviewer", actor=OP, now=ten.clock())
    assert code(send(ten, "/v1/people/records", {"name": "Eli Voss"}, "reviewer")) == (403, "forbidden")
    assert send(ten, "/v1/people/records", {"name": "Eli Voss"}, TECH).status_code in (403, 404)
    assert send(ten, "/v1/people/records", {"name": ""}).status_code == 400


# -- PPL-4: an owner is given the Business owner role from their record -------------------------------------------------

def test_ppl4_an_owner_given_the_role_from_their_record_attests_under_their_own_name(ten):
    for system in ten.ids[:2]:
        ok(send(ten, f"/v1/assets/{system}/owner", {"owner_id": ten.ana, "role": "owner"}))
        ok(send(ten, f"/v1/assets/{system}/owner/response",
                {"role": "owner", "response": "accept", "note": "Said yes by phone", "next_review": "2027-01-10"}))
    before = read(ten, f"/v1/people/records/{ten.ana}")
    given = ok(send(ten, f"/v1/people/records/{ten.ana}/access", {"sign_in": "owner", "role": "owner"}))

    assert before["access"] is None and before["can"]["give_access"] is True
    assert [c["key"] for c in before["sign_ins"]] and "owner" in [c["key"] for c in before["sign_ins"]]
    assert given["status"] == "given" and ten.store.members(ten.ws)["owner"] == "owner"
    assert "Ana Ruiz" in given["says"] and "no password" in given["says"]

    mine = read(ten, f"/v1/people/records/{ten.ana}", "owner", workspace=ten.ws)
    assert mine["yours"] is True and mine["can"]["attest"] is True
    done = ok(ten.client.post(f"/v1/assets/{ten.ids[0]}/attestation", json={"next_review": "2027-06-30"},
                              headers=auth("owner", ten.ws)))
    event = events(ten, ten.ws, "asset_kept")[-1]
    record = read(ten, f"/v1/people/records/{ten.ana}")
    attested = only(record["attestations"])

    assert event.actor == "owner" and event.payload["own"] is True and event.payload["name"] == "Ana Ruiz"
    assert done["says"].startswith("Recorded under Ana Ruiz's own sign-in")
    assert attested["by_says"].startswith("Ana Ruiz") and attested["own"] is True and attested["next_review"] == "2027-06-30"
    assert row(systems(ten, OP), "Ten system 01")["next_review"]["date"] == "2027-06-30"
    # Only for a system they are accountable for, and only under a sign-in tied to a person.
    ok(register(ten, [asset("N-1", "Nobody's script"), asset("C-1", "Cy's script", owner_id="P-3", owner="Cy Okoro")], W2))
    for other in ("N-1", "C-1"):
        assert ten.client.post(f"/v1/assets/{asset_id(ten, other)}/attestation", json={"next_review": "2027-06-30"},
                               headers=auth("owner", ten.ws)).status_code == 403
    assert code(send(ten, f"/v1/assets/{ten.ids[0]}/attestation", {"next_review": "2027-06-30"})) == (403, "forbidden")


def test_ppl4_a_person_who_has_left_is_given_nothing_and_a_sample_changes_nothing(ten):
    gone = person_id(ten, "P-2")
    assert send(ten, f"/v1/people/records/{gone}/access", {"sign_in": "owner", "role": "owner"}).status_code == 400
    someone = read(ten, "/v1/inventory/people", TECH)["people"][0]["id"]
    assert send(ten, f"/v1/people/records/{someone}/access", {"sign_in": "owner", "role": "owner"}, TECH).status_code \
        in (403, 404)
    assert read(ten, f"/v1/people/records/{someone}", TECH)["can"] == {"give_access": False, "tie": False, "attest": False}


# -- PPL-5: people are offboarded, systems are retired ----------------------------------------------------------------

def test_ppl5_no_item_about_a_system_says_offboarding(w):  # noqa: F811
    for who in (TECH, CCO, IT, "premium-tech", "north-tech"):
        page = read(w, "/v1/findings", who)
        found = page["needs_decision"] + page["awaiting_acceptance"] + page["awaiting_review"] \
            + (page["baseline_review"]["findings"] if page["baseline_review"] else [])
        for finding in found:
            if finding["subject"]["type"] == "asset":
                assert "offboard" not in (finding["next_step"] + finding["title"] + finding["action"]).lower(), finding["title"]
    # In a workspace of your own a member's stand-in key is not printed: the page says once what a sign-in is.
    members = read(w, "/v1/people", CCO)
    assert members["demo"] is True


def test_ppl5_the_members_page_says_once_that_a_sign_in_has_no_password(ten):
    page = read(ten, "/v1/people")
    assert page["demo"] is False and "no password" in page["rules"][0].lower()
    assert all(m["sign_in"] for m in page["members"])                         # the stand-in's label, not its key


# -- INF-1, INF-2, INF-3: one population, three measures, one coverage sentence ---------------------------------------

def test_inf1_one_population_with_a_stated_rule_and_every_other_number_says_what_it_counts(w):  # noqa: F811
    m = systems(w)["measures"]
    assert m["population"]["figure"] == 17 and m["population"]["says"] == (
        "17 systems: registered automations, agents and AI tools. 2 of them are retired and still counted.")
    assert "counted beside" in m["population"]["rule"] and "never inside" in m["population"]["rule"]
    beside = {b["key"]: b for b in m["population"]["beside"]}
    assert beside["rows"]["figure"] == 18 and beside["rows"]["says"] == "18 inventory rows: 17 systems and 1 AI app."
    assert beside["not_retired"]["figure"] == 15 and "15 systems not retired" in beside["not_retired"]["says"]
    assert beside["apps"]["figure"] == 1
    exit_plans = read(w, "/v1/contracts", CCO)["totals"]["assets"]
    assert exit_plans == beside["not_retired"]["figure"]


def test_inf2_approved_assessed_and_reviewed_are_three_measures_with_one_definition_each(w):  # noqa: F811
    m = systems(w)["measures"]
    assert [m[k]["label"] for k in ("approved", "assessed", "reviewed")] == ["Approved", "Assessed", "Reviewed"]
    assert m["approved"]["rule"] == "Approved: an approval record is on file."
    assert m["assessed"]["rule"] == "Assessed against a rule set: a rule-set decision is recorded."
    assert m["reviewed"]["rule"] == "Reviewed: the owner's review (attestation) is recorded and in date."
    assert (m["approved"]["figure"], m["approved"]["of"]) == (0, 17)
    assert (m["assessed"]["figure"], m["assessed"]["of"]) == (5, 17)
    assert m["reviewed"]["of"] == 17 and m["approved"]["says"] == "0 of 17 systems approved"
    # The same three, whoever asks: a role is never shown a different measure under the same heading.
    assert systems(w, IT)["measures"]["reviewed"] == m["reviewed"] and systems(w, IT)["measures"]["approved"] == m["approved"]
    assert read(w, "/v1/inventory/measures", CCO) == {**m, "as_of": read(w, "/v1/inventory/measures", CCO)["as_of"],
                                                       "conditions": read(w, "/v1/inventory/measures", CCO)["conditions"]}


def test_inf3_the_coverage_sentence_is_one_sentence(w):  # noqa: F811
    cover = systems(w)["measures"]["coverage"]
    assert cover["says"] == "11 of 12 expected sources connected, all current"
    assert (cover["figure"], cover["of"]) == (11, 12)
    other = systems(w, TECH)["measures"]["coverage"]
    assert other["says"] == "10 of 11 expected sources connected, 8 current"
    assert systems(w, LAB)["measures"]["coverage"]["says"] == "8 of 8 expected sources connected, none current"
    create(w)
    assert systems(w, OP)["measures"]["coverage"]["says"] == "No source is expected yet"


# -- the console: surface and wiring ---------------------------------------------------------------------------------

def test_the_console_module_is_registered_and_writes_only_through_its_own_paths():
    web = APP / "deputyguard" / "web"
    app = (web / "app.js").read_text(encoding="utf-8")
    module = (web / "ext-inventory.js").read_text(encoding="utf-8")
    assert 'from "./ext-inventory.js"' in app and 'href="/ui/ext-inventory.css"' in (web / "index.html").read_text()
    for path in ("/v1/people/records", "/v1/inventory/reviews/ask", "/v1/inventory/placement"):
        assert any(re.fullmatch(pattern.strip("/").replace("\\/", "/"), path) for pattern in
                   re.findall(r"/\^.*?\$/", module)), path
    # Only one control in the product is called "Add a person".
    sources = "".join(p.read_text(encoding="utf-8") for p in web.glob("*.js"))
    assert len(re.findall(r'"Add a person"', sources)) == 1


@pytest.fixture(scope="module")
def console():
    """The package's screens driven in headless Chrome on loopback, in a 1100 by 700 window."""
    import threading
    import time

    import uvicorn

    from deputyguard.rest import create_app

    if not (NODE and CHROME):
        pytest.skip("needs Node 20+ and a local Chrome or Chromium (set DEPUTYGUARD_CHROME to its path)")
    world, port = seeded_world(), free_port()
    accounts.seed_operators(world.store)
    server = uvicorn.Server(uvicorn.Config(create_app(world.store, world.service), host="127.0.0.1", port=port,
                                           log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)

    def phase(name: str) -> dict:
        run = subprocess.run([NODE, str(APP / "web-tests" / "browser-check.mjs"), f"http://127.0.0.1:{port}", CHROME,
                              f"inventory:{name}"], capture_output=True, text=True, timeout=400)
        assert run.returncode == 0, run.stderr[-3000:] or run.stdout[-3000:]
        return json.loads(run.stdout)

    try:
        seen = {"sample": phase("sample"), "people": phase("people")}
        yield seen
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def clean(seen: dict) -> bool:
    return seen["dead_controls"] == [] and seen["console_errors"] == [] and seen["requests_elsewhere"] == []


def test_console_inv5_the_default_columns_fit_a_1100_window_with_eight_rows_on_a_screen(console):
    s = console["sample"]
    assert clean(s), (s["dead_controls"], s["console_errors"])
    t = s["table"]
    assert s["window"] == [1100, 700]
    assert t["columns"] == ["Name", "Type", "Stage", "Risk tier", "Owner", "Approval", "Rule sets", "Next review",
                            "Open items"]
    assert t["rows"] == 18 and t["clipped_columns"] == [] and t["sideways"] is False
    assert t["rows_on_a_screen"] >= 8 and t["blank_cells"] == 0
    assert t["one_systems_tab"] == ["Systems"] and "Everything" not in s["tabs"] and "Owners" not in s["tabs"]
    assert "People" in s["tabs"] and "Coverage" in s["tabs"] and s["tab_rows"] == 1
    # IT reads no compliance record: its default columns leave rule sets out.
    assert "Rule sets" not in s["it_columns"] and len(s["it_columns"]) == 9


def test_console_inv1_inv3_chips_filter_the_table_and_the_filter_lives_in_the_address(console):
    s = console["sample"]
    chips = s["chips"]
    assert {"AI not triaged 1", "Not assessed against a rule set 12"} <= set(chips["with_something"])
    assert chips["all"] >= 20 and chips["groups_and_show_options_missing"] == []
    f = s["filter"]
    assert f["after_chip"]["count"] == "12 of 18 rows shown" and f["after_chip"]["rows"] == 12
    assert "c=not_assessed" in f["after_chip"]["hash"] and f["after_chip"]["counts_on_screen"] == 1
    assert f["pasted"]["rows"] == 12 and f["pasted"]["pressed"] == ["Not assessed against a rule set 12"]
    assert f["with_text"]["count"] == "1 of 18 rows shown" and "q=renewal" in f["with_text"]["hash"]
    assert f["empty"]["rows"] == 0 and f["empty"]["says"].startswith("Nothing matches these filters.")
    assert f["cleared"]["count"] == "18 rows: 17 systems and 1 AI app" and "c=" not in f["cleared"]["hash"]
    # F22: the filter chosen in one workspace is not applied in another workspace or under another role.
    assert f["other_workspace"]["count"] == "13 rows: 5 systems and 8 AI apps" and f["other_workspace"]["pressed"] == []
    assert f["other_role"]["rows"] == 18 and f["other_role"]["pressed"] == []


def test_console_inv6_inv8_headers_sort_rows_group_and_ticked_rows_are_exported(console):
    s = console["sample"]
    assert s["sort"]["first_by_name"] == "Appetite guide chatbot".title().replace("Guide Chatbot", "Guide Chatbot")
    assert s["sort"]["first_by_name_down"] == "Vendor Credit Score Connector" and "sort=name" in s["sort"]["hash"]
    assert s["sort"]["aria"] == "descending"
    assert s["group"]["heads"][:2] == ["Distribution and broker service · 2", "Pricing · 7"] or \
        "Pricing" in " ".join(s["group"]["heads"])
    assert s["group"]["none_listed"] is False
    b = s["bulk"]
    assert b["ticked"] == 10 and b["export"].startswith("Downloaded 10 rows")
    # DEMO-1: the forms of the bulk actions are drawn in a sample, every one of them shut; the reason is the page's own.
    assert "read-only" in b["refused"] and b["write_forms"] >= 1 and b["write_controls"] == 0 and b["left_out_said"] == 1
    assert s["picker"]["after_adding"] == 10 and "Line of business" in s["picker"]["columns"]
    assert s["picker"]["scroll_cue_or_fits"] is True and s["picker"]["first_column_fixed"] is True


def test_console_inv9_coverage_is_one_page_and_one_line_elsewhere(console):
    s = console["sample"]
    c = s["coverage"]
    assert c["tables_on_coverage"] == 1 and c["tables_on_other_tabs"] == {"systems": 0, "map": 0, "applications": 0,
                                                                         "people": 0, "contracts": 0, "aiuse": 0,
                                                                         "changes": 0}
    assert c["line"] == "11 of 12 expected sources connected, all current" and c["none_listed"] is False
    assert c["measures"] == ["Approved", "Assessed", "Reviewed"]
    assert c["slot"]["coverage"] == c["line"] and c["slot"]["population"].startswith("17 systems")
    assert s["conditions_slot"] >= 20 and s["exit_plans"]["says"].startswith("15 systems not retired")
    assert "contract" not in s["exit_plans"]["text"].lower()


def test_console_ui4_the_map_fits_and_can_be_zoomed(console):
    m = console["sample"]["map"]
    assert m["can_reach_visible"] is True and m["fits"] is True and m["titles"] > 0
    assert m["zoomed_wider"] is True and m["fit_again"] is True


def test_console_inv7_ppl1_the_people_lens_opens_the_person_record(console):
    p = console["sample"]["people"]
    assert p["columns"][:6] == ["Name", "Team", "Status", "Leaving", "Systems", "Open items"]
    assert p["rows"] == 7 and p["old_route_lands"] is True
    assert p["record"]["title"] == "Imani Castellanos" and p["record"]["systems_by_role"] is True
    assert "Access" in p["record"]["heads"] and p["record"]["no_departure_title"] is True


def test_console_ppl_one_add_flow_matches_first_and_gives_a_role_from_the_record(console):
    p = console["people"]
    assert clean(p), (p["dead_controls"], p["console_errors"])
    assert p["add"]["asked"] == "Is this the same person as Cy Okoro, Office?"
    assert p["add"]["after_yes"].startswith("Cy Okoro is already here")
    assert p["add"]["after_new"].startswith("Dee Marsh was added")
    assert p["give"]["says"].startswith("Cy Okoro now has the Business owner role")
    assert p["access"]["linked"] == "Cy Okoro" and p["access"]["stand_in_ids"] == 0
    assert p["access"]["add_controls"] == 0 and p["attest"]["says"].startswith("Recorded under")
    assert p["groups_route"].startswith("#/inventory/systems") and p["plan_notice"] is False
