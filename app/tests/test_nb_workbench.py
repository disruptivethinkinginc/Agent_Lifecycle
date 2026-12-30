"""Package ``workbench`` of the next build: one page that says who you are here, what needs you and the one action
for each item (owner's review, WB-1 to WB-10, WB-12, QUE-1, QUE-2, INF-6, findings F1 to F11).

The rows, their tabs, the alerts strip, the role's modules, the quick actions and the Needs-you count are worked out
once, by the service, from what the caller may read: ``GET /v1/me/workbench``. These tests read that answer over
REST. The console draws what it is given; its part is driven in headless Chrome at the end of this file, by
``web-tests/phase-workbench.mjs``. Everything is synthetic and local, and every sample is read-only.
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from deputyguard import accounts
from deputyguard import regulated_fixture as rf
from deputyguard import synthetic as syn
from deputyguard.ext import workbench
from deputyguard.operations import MCP_OPERATIONS
from deputyguard.rest import create_app

from conftest import APP, CHROME, NODE, free_port, seeded_world

# A due date written into a sentence: what F8 found beside a chip that said "No date set".
DUE_IN_WORDS = re.compile(r"\b[Dd]ue (?:on |by )?(?:20\d\d-\d\d-\d\d|\d{1,2} [A-Z][a-z]{2})")
TABS = ("needs", "others", "watching")
# The owner's table, "Target workbench by role": which panels each role is given. Two to four each.
MODULES = {
    "compliance": ["deadlines", "assessment", "examinations", "exceptions"],
    "legal": ["matters", "deadlines", "rule_sets"],
    "technician": ["sources", "unowned", "exit_plans", "leaving"],
    "security": ["containment", "operation_rules", "access_changes"],
    "auditor": ["examinations", "audit_rooms", "evidence_gaps"],
}


def auth(principal: str, workspace: str | None = None) -> dict:
    headers = {"Authorization": f"Bearer {syn.fixture_token(principal)}"}
    if workspace:
        headers["X-DeputyGuard-Workspace"] = workspace
    return headers


@pytest.fixture(scope="module")
def samples():
    """The seeded samples, read-only: one client for every test that only reads."""
    world = seeded_world()
    accounts.seed_operators(world.store)
    client = TestClient(create_app(world.store, world.service))
    keys = [s["key"] for s in client.get("/v1/stand-ins").json()["stand_ins"] if s["kind"] == "sample"]
    return world, client, keys


@pytest.fixture
def local():
    """A workspace of the operator's own, holding the insurer's synthetic records, with one person in each role."""
    world = seeded_world()
    accounts.seed_operators(world.store)
    client = TestClient(create_app(world.store, world.service))
    client.post("/v1/account/name", json={"name": "Dana Whitfield"}, headers=auth("operator"))
    made = client.post("/v1/workspaces", json={"name": "Harbor Line Mutual"}, headers=auth("operator"))
    assert made.status_code == 201
    ws = made.json()["workspace"]["id"]
    accounts.set_plan(world.store, ws, "Professional", now=world.clock())
    return world, client, ws


def held(world, client, ws: str) -> None:
    """The insurer's practice records in an operator's workspace, counsel and a compliance officer added, and one hold
    placed by counsel over REST: so that a notice exists that the person it is routed to may mark as seen."""
    accounts.set_plan(world.store, ws, "Professional", now=world.clock())
    rf.seed_workspace(world.store, ws, world.clock())
    accounts.grant(world.store, ws, "compliance", "compliance", actor="operator", now=world.clock())
    accounts.grant(world.store, ws, "counsel", "legal", actor="operator", now=world.clock())
    system = client.get("/v1/agents", params={"limit": 200}, headers=auth("operator")).json()["agents"][0]["id"]
    matter = client.post("/v1/matters", json={"title": "Supplier dispute 2026-044 (synthetic)"}, headers=auth("counsel"))
    assert matter.status_code in (200, 201), matter.text
    placed = client.post(f"/v1/matters/{matter.json()['id']}/holds", headers=auth("counsel"), json={
        "asset_id": system, "items": ["Assistant memory"],
        "custodians": [{"source": "Storage", "custodian": "Records team"}, {"source": "Search index", "custodian": "Vendor: Indexa"}]})
    assert placed.status_code in (200, 201), placed.text


def bench(client, who: str, workspace: str | None = None, *, shown: bool = False) -> dict:
    """``shown`` asks as the console does for a sample: with what the role could do, which is shut there (DEMO-1)."""
    response = client.get("/v1/me/workbench", headers={**auth(who, workspace), **({"X-DeputyGuard-Show": "actions"} if shown else {})})
    assert response.status_code == 200, (who, response.status_code, response.text[:300])
    return response.json()


def rows(page: dict, tab: str = "needs") -> list[dict]:
    return [row for row in page["rows"] if row["tab"] == tab]


def said(page: dict) -> str:
    return json.dumps(page)


# -- WB-6, F3: one count ------------------------------------------------------------------------------------------

def test_wb6_the_count_the_tab_and_the_rows_are_one_number_for_every_sample_sign_in(samples):
    _, client, keys = samples
    assert {"acct-tech", "ins-cco", "ins-counsel", "ins-audit", "ins-sec", "ins-it", "lab-tech"} <= set(keys)
    for who in keys:
        page = bench(client, who)
        assert [tab["key"] for tab in page["tabs"]] == list(TABS), who
        for tab in page["tabs"]:
            assert tab["count"] == len(rows(page, tab["key"])), (who, tab)
        assert page["needs_you"] == page["tabs"][0]["count"], who
        assert {row["tab"] for row in page["rows"]} <= set(TABS), who
        # A row in the first tab is the reader's own, and no row anywhere else is.
        assert all(row["mine"] == (row["tab"] == "needs") for row in page["rows"]), who
    # The compliance officer of the insurer: the three rows of the owner's picture, and no other count beside them.
    cco = bench(client, "ins-cco")
    assert cco["needs_you"] == 3 and cco["tabs"][0]["label"] == "Needs you"
    assert "waiting_on_you" not in cco and "tiles" not in cco


def test_wb1_the_answer_says_who_is_reading_and_in_which_role(samples):
    _, client, _ = samples
    cco = bench(client, "ins-cco")
    assert cco["workspace"]["label"].startswith("Tidewater Mutual") and cco["workspace"]["synthetic"] is True
    assert cco["person"]["name"].startswith("Priya Nair") and cco["role"] == "compliance"
    assert cco["role_title"] == "Compliance officer" and cco["read_only"] is False
    assert cco["as_of"] == "2026-12-28T14:00:00Z"
    it = bench(client, "ins-it")
    assert it["role"] == "technician" and it["role_title"] == "IT operator" and it["person"]["name"].startswith("Robin Tate")


# -- WB-2, QUE-1, F8, F16: what a row holds -----------------------------------------------------------------------

def test_wb2_every_row_names_the_ask_the_object_the_reason_one_actor_one_action_and_a_date_or_its_absence(samples):
    _, client, keys = samples
    seen = 0
    for who in keys:
        for row in bench(client, who)["rows"]:
            seen += 1
            assert row["ask"] and row["why"] and row["object"]["label"] and row["object"]["type"], (who, row)
            assert row["actor"] and row["actor"]["says"], (who, row)
            assert row["action"] and row["action"]["label"] and row["action"]["href"].startswith("/"), (who, row)
            # QUE-1: a date, or a flag that says no date is set. Never a date in the words and none in the field.
            assert (row["due"] is None) == row["no_date"] == (row["due_says"] == "No date set"), (who, row)
            # The date is worded once, by the service, in one format: "Due Mon 11 Jan 2027", never an ISO date.
            assert not re.search(r"\d{4}-\d{2}-\d{2}", row["due_says"]), (who, row)
            assert row["due_says"].startswith(("No date set", "Due ", "Legal deadline")), (who, row)
            if row["due"] is None:
                assert not DUE_IN_WORDS.search(row["ask"] + " " + row["why"]), (who, row)
            assert row["consequence"] in ("high", "medium", "low") and row["id"], (who, row)
    assert seen > 20
    # Every id is the row's own.
    for who in keys:
        ids = [row["id"] for row in bench(client, who)["rows"]]
        assert len(ids) == len(set(ids)), who


def test_que1_a_document_that_is_owed_carries_its_date_as_a_date(samples):
    _, client, _ = samples
    owed = [row for row in bench(client, "ins-cco")["rows"] if row["object"]["type"] == "document"]
    assert owed and all(row["due"] == "2027-01-08" and not row["no_date"] for row in owed)       # F8
    assert {row["due_says"] for row in owed} == {"Due Fri 8 Jan 2027"}
    assert all(row["actor"]["says"].startswith("Tomas Lindqvist") and row["tab"] == "others" for row in owed)
    page = bench(client, "ins-cco")
    assert page["no_date"] == sum(1 for row in page["rows"] if row["no_date"]) and page["no_date"] >= 1


def test_wb2_the_three_rows_of_the_compliance_officer_each_with_its_own_action(samples):
    _, client, _ = samples
    mine = rows(bench(client, "ins-cco"))
    by_object = {row["object"]["label"]: row for row in mine}
    assert set(by_object) == {"INC-0001", "EXC-0001", "Testing and oversight"}
    incident = by_object["INC-0001"]
    assert incident["ask"] == "Name who sends the incident notice" and incident["action"]["label"] == "Name sender"
    assert incident["legal"] is True and incident["action"]["href"].startswith("/incident/inc_")
    assert incident["actor"]["role"] == "compliance" and incident["actor"]["person"] is False    # a role until assigned
    # F16: the exception case is somebody else's to supply and the compliance officer's to chase. Both are said.
    chase = by_object["EXC-0001"]
    assert chase["ask"].startswith("Chase ") and chase["action"]["label"] == "Remind" and chase["due"] == "2027-01-11"
    assert "Soren Halvorsen" in chase["why"]
    assign = by_object["Testing and oversight"]
    assert assign["ask"] == "Assign 9 evidence requests" and assign["action"] == {"label": "Assign", "href": "/assurance/evidence", "query": {"at": "assign-owed"}}
    assert assign["no_date"] is True
    # Ranked: the legal due time first (WB-3), and the rule is given once, for a tooltip.
    assert mine[0]["object"]["label"] == "INC-0001"
    assert "legal due time" in bench(client, "ins-cco")["order_rule"]


# -- WB-5, F4: one row per object and ask -------------------------------------------------------------------------

def test_wb5_the_incident_is_one_row_and_the_notice_about_it_is_folded_in(samples):
    _, client, _ = samples
    for who in ("ins-cco", "ins-audit", "ins-sec", "ins-counsel"):
        page = bench(client, who)
        about = [row for row in page["rows"] if "INC-0001" in json.dumps(row)]
        assert len(about) <= 1, (who, [row["ask"] for row in about])
    cco = [row for row in bench(client, "ins-cco")["rows"] if row["object"]["label"] == "INC-0001"]
    assert len(cco) == 1 and cco[0]["folded"] == 2 and len(cco[0]["notices"]) == 1
    assert cco[0]["notices"][0]["seen"] is False


def test_wb5_a_hold_is_one_row_for_counsel_with_one_custodian_count(samples):
    _, client, _ = samples
    page = bench(client, "ins-counsel")
    held = [row for row in page["rows"] if row["object"]["label"] == "M-0001"]
    assert len(held) == 1 and held[0]["tab"] == "needs" and held[0]["held"] is True
    words = held[0]["ask"] + " " + held[0]["why"]
    assert re.findall(r"\d+ of \d+ custodians?", words) == ["1 of 3 custodians"]
    assert held[0]["action"]["href"].startswith("/matter/mtr_") and len(held[0]["notices"]) == 1
    assert sum("custodian" in json.dumps(row) for row in page["rows"]) == 1


# -- WB-4, F5: tabs, and a reader who is assigned nothing ---------------------------------------------------------

def test_wb4_internal_audit_reads_and_is_told_nothing_waits_on_it(samples):
    _, client, _ = samples
    page = bench(client, "ins-audit")
    assert page["read_only"] is True
    assert [tab["label"] for tab in page["tabs"]] == ["To read", "Waiting on others", "Watching"]
    assert page["needs_you"] == len(rows(page)) >= 1
    assert "aiting on you" not in said(page) and "Needs you" not in said(page)
    other = bench(client, "ins-cco")
    assert [tab["label"] for tab in other["tabs"]] == ["Needs you", "Waiting on others", "Watching"]


# -- WB-8, INF-6, F2, F6, F7: one alerts strip, and a deadline once -----------------------------------------------

def test_wb8_a_running_legal_deadline_is_stated_once_and_a_met_date_is_not_running(samples):
    _, client, _ = samples
    page = bench(client, "ins-cco")
    dates = [a for a in page["alerts"] if a["kind"] == "legal_deadline"]
    assert len(dates) == 1 and dates[0]["due_utc"] == "2026-12-30T14:30:00Z" and dates[0]["object"]["label"] == "INC-0001"
    assert dates[0]["hours_left"] == 48 and dates[0]["zone"] == "America/New_York"
    clock = dates[0]["deadline"]
    # The row about the same incident points at the alert and does not state the time again.
    row = next(r for r in page["rows"] if r["object"]["label"] == "INC-0001")
    assert row["deadline"] == clock and row["due_shown_in"] == "alert" and row["due"] == "2026-12-30T14:30:00Z"
    # The Deadlines panel lists what else is running: the certification, and never the date the alert already gives.
    deadlines = next(m for m in page["modules"] if m["key"] == "deadlines")
    assert [line["deadline"] for line in deadlines["lines"]].count(clock) == 0
    assert len(deadlines["lines"]) == 1 and "certification" in deadlines["lines"][0]["text"].lower()
    assert deadlines["lines"][0]["due_utc"].startswith("2027-04-16")
    # F7: the date met in April 2026 is not listed as running anywhere on the page.
    assert "2026-04-1" not in said(page)
    # Each deadline is given in one place.
    stated = [a["deadline"] for a in page["alerts"] if a["kind"] == "legal_deadline"] \
        + [line["deadline"] for line in deadlines["lines"]] \
        + [r["deadline"] for r in page["rows"] if r["deadline"] and r["due_shown_in"] == "row"]
    assert len(stated) == len(set(stated)) == 2


def test_wb8_restrictions_apply_before_anything_is_counted_or_shown(samples):
    _, client, _ = samples
    it = bench(client, "ins-it")
    # Legal dates are hidden from the IT operator: no alert, no row, no panel and no word of the incident.
    assert [a["kind"] for a in it["alerts"]] == ["legal_hold", "restriction"]       # a hold, then a copy nobody has decided on
    assert "INC-0001" not in said(it) and "incident" not in said(it).lower() and "deadlines" not in [m["key"] for m in it["modules"]]
    # A hold shows to IT as a reference only. Counsel alone sees a matter's title or number.
    hold = it["alerts"][0]
    assert hold["reference"] == "LR-235DF3" and hold["object"]["label"] == "Quote Assistant" and "Contact Legal" in hold["text"]
    for who in ("ins-it", "ins-cco", "ins-audit", "ins-sec"):
        text = said(bench(client, who))
        assert "Policyholder complaint" not in text and "M-0001" not in text and "custodian" not in text, who
    counsel = said(bench(client, "ins-counsel"))
    assert "M-0001" in counsel and "Policyholder complaint 2026-118" in counsel
    # The hold is said once on the page: in the strip, with the notice about it folded in, and not as a row as well.
    assert len(it["alerts"][0]["notices"]) == 1
    assert not [row for row in it["rows"] if "Preservation required" in json.dumps(row)]
    # A sign-in of another workspace learns nothing of this one.
    assert "Tidewater" not in said(bench(client, "acct-tech")) and "Quote Assistant" not in said(bench(client, "acct-tech"))


# -- WB-7, F9: the role's own panels ------------------------------------------------------------------------------

def test_wb7_each_role_has_its_own_two_to_four_panels_of_five_lines_with_a_way_to_all(samples):
    _, client, keys = samples
    for who, role in (("ins-cco", "compliance"), ("ins-counsel", "legal"), ("ins-it", "technician"), ("ins-sec", "security"),
                      ("ins-audit", "auditor")):
        page = bench(client, who)
        assert [m["key"] for m in page["modules"]] == MODULES[role], who
    for who in keys:
        page = bench(client, who)
        assert 2 <= len(page["modules"]) <= 4, who
        for module in page["modules"]:
            assert module["title"] and len(module["lines"]) <= 5, (who, module["key"])
            assert module["lines"] or module["empty"], (who, module["key"])
            assert module["see_all"] and module["see_all"]["href"].startswith("/") and module["see_all"]["label"], (who, module["key"])
    cco = {m["key"]: m for m in bench(client, "ins-cco")["modules"]}
    # 5 and 12, not 4 and 13: the sample's proposed system (UW-17) is midway through approval, so its rule set is decided (DEMO-2).
    assert cco["assessment"]["bar"] == {"figure": 5, "of": 17, "label": "5 of 17 systems assessed against a rule set"}
    assert cco["assessment"]["lines"][0]["text"] == "12 not assessed"
    assert "EX-17" in cco["examinations"]["lines"][0]["text"] and "9 of 12" in cco["examinations"]["lines"][0]["text"]
    assert cco["examinations"]["title"] == "Examinations and samples"
    assert cco["exceptions"]["lines"][0]["text"].startswith("EXC-0001 · open")
    # F9: nothing on the compliance officer's page headlines a decision that is somebody else's to make.
    assert "waiting for a decision" not in said(bench(client, "ins-cco"))
    assert all(row["tab"] != "needs" for row in bench(client, "ins-cco")["rows"] if row["actor"]["role"] == "technician")


# -- WB-10: quick actions -----------------------------------------------------------------------------------------

def test_wb10_each_role_has_three_or_four_quick_actions_and_none_is_a_dead_end(samples, local):
    _, client, keys = samples
    for who in keys:
        actions = bench(client, who)["quick_actions"]
        assert 3 <= len(actions) <= 4, (who, actions)
        for action in actions:
            assert action["label"] and action["href"].startswith("/"), (who, action)
            # What a read-only sample cannot do is said, with the reason, and is not offered as a control.
            assert action["allowed"] or action["why_not"], (who, action)
    sample = {a["label"]: a for a in bench(client, "ins-cco")["quick_actions"]}
    assert set(sample) == {"Assess a system", "Open an examination", "Record an incident", "Ask for evidence"}
    assert not any(a["allowed"] for a in sample.values()) and "read-only" in sample["Record an incident"]["why_not"]
    # In a workspace of one's own the same actions are offered to the person who may take them.
    world, mine, ws = local
    accounts.grant(world.store, ws, "compliance", "compliance", actor="operator", now=world.clock())
    own = {a["label"]: a for a in bench(mine, "compliance")["quick_actions"]}
    assert set(own) == set(sample) and all(a["allowed"] and a["why_not"] is None for a in own.values())
    it = [a["label"] for a in bench(mine, "operator")["quick_actions"]]
    assert it == ["Propose an agent", "Import a list", "Name an owner", "Start a retirement"]


# -- WB-12, F10: a new or empty workspace -------------------------------------------------------------------------

def test_wb12_an_empty_workspace_shows_one_next_step_and_not_a_row_per_source(samples, local):
    _, client, _ = samples
    empty = bench(client, "lab-tech")
    assert [row["ask"] for row in rows(empty)] == ["Add your first list"] and empty["needs_you"] == 1
    assert empty["next_step"]["ask"] == "Add your first list" and len(empty["rows"]) == 1
    assert not any(label in said(empty) for label in ("Scheduler export", "Runtime summaries", "Access grant export"))
    # The sample cannot import, so its one step is the preview, which stores nothing.
    assert rows(empty)[0]["action"] == {"label": "Preview a list", "href": "/preview", "query": None}
    _, mine, _ = local
    fresh = bench(mine, "operator")
    assert [row["ask"] for row in rows(fresh)] == ["Add your first list"]
    assert rows(fresh)[0]["action"] == {"label": "Add a list", "href": "/add", "query": None}
    assert fresh["next_step"] is not None and bench(client, "ins-cco")["next_step"] is None


# -- WB-11: the workbench of the role a member holds here ---------------------------------------------------------

def test_wb11_a_member_added_as_business_owner_gets_the_business_owners_workbench_under_their_own_name(local):
    world, client, ws = local
    assert client.post("/v1/people", json={"sign_in": "owner", "role": "owner"}, headers=auth("operator")).status_code == 200
    client.post("/v1/account/name", json={"name": "Maya Ortiz"}, headers=auth("owner"))
    page = bench(client, "owner")
    assert page["role"] == "owner" and page["role_title"] == "Business owner"
    assert page["person"]["name"] == "Maya Ortiz" and page["person"]["says"] == "Maya Ortiz, Business owner"
    assert [m["key"] for m in page["modules"]] == ["my_systems", "upcoming_reviews"]
    labels = [a["label"] for a in page["quick_actions"]]
    assert labels[0] == "Answer what is asked of me" and 3 <= len(labels) <= 4
    # The owner is not handed the IT operator's first step.
    assert not any(row["ask"] == "Add your first list" and row["mine"] for row in page["rows"])
    operator = bench(client, "operator")
    assert operator["role"] == "technician" and operator["person"]["name"] == "Dana Whitfield"


def test_a_board_reader_is_given_the_brief_and_nothing_to_do(local):
    world, client, ws = local
    assert client.post("/v1/people", json={"sign_in": "board", "role": "board"}, headers=auth("operator")).status_code == 200
    page = bench(client, "board")
    assert page["rows"] == [] and page["needs_you"] == 0 and page["alerts"] == [] and page["read_only"] is True
    assert [m["key"] for m in page["modules"]] == ["brief", "trend"] and page["tabs"][0]["label"] == "To read"


# -- QUE-2: seen is not done --------------------------------------------------------------------------------------

def test_que2_a_notice_marked_as_seen_stays_in_needs_you(local):
    world, client, ws = local
    held(world, client, ws)
    before = bench(client, "counsel")
    noticed = [row for row in rows(before) if row["notices"] and row["notices"][0]["can_mark"]]
    assert noticed, [row["ask"] for row in before["rows"]]
    row = noticed[0]
    assert row["ask"].startswith("Tell the custodians of the hold") and row["folded"] == 2     # the notice is in the row
    done = client.post(f"/v1/me/attention/{row['notices'][0]['id']}/acknowledge", json={}, headers=auth("counsel"))
    assert done.status_code == 200, done.text
    after = bench(client, "counsel")
    same = next(r for r in after["rows"] if r["id"] == row["id"])
    assert same["tab"] == "needs" and same["notices"][0]["seen"] is True and same["notices"][0]["can_mark"] is False
    assert same["notices"][0]["seen_by"] and after["needs_you"] == before["needs_you"]
    # IT is told of the hold once, in the alerts strip: the notice about it is folded there and is not a row.
    it = bench(client, "operator")
    alert = next(a for a in it["alerts"] if a["kind"] == "legal_hold")
    assert len(alert["notices"]) == 1 and alert["notices"][0]["can_mark"] is True and alert["reference"]
    assert "Supplier dispute" not in said(it) and not any(r["notices"] for r in it["rows"])


# -- WB-3: the order ----------------------------------------------------------------------------------------------

def test_wb3_rows_keep_the_order_legal_time_hold_consequence_nearer_date_oldest(samples):
    _, client, keys = samples
    rank = {"high": 0, "medium": 1, "low": 2}

    def stamp(value):
        return datetime.fromisoformat((value if "T" in value else value + "T23:59:59Z").replace("Z", "+00:00")).timestamp() \
            if value else float("inf")

    def key(row):
        legal = 0 if row["legal"] and row["due"] else 1
        return (legal, stamp(row["due"]) if legal == 0 else 0, 0 if row["held"] else 1, rank[row["consequence"]],
                stamp(row["due"]), stamp(row["since"]))

    for who in keys:
        page = bench(client, who)
        for tab in TABS:
            listed = rows(page, tab)
            assert listed == sorted(listed, key=key), (who, tab, [r["ask"] for r in listed])


# -- F11: what other people recorded -----------------------------------------------------------------------------

def test_f11_a_new_workspace_does_not_count_its_makers_own_steps_as_other_peoples(local):
    world, client, ws = local
    desk = client.get("/v1/me/desk", headers=auth("operator")).json()
    assert desk["since"]["total"] == 0 and desk["since"]["entries"] == []
    assert client.post("/v1/people", json={"sign_in": "reviewer", "role": "reviewer"}, headers=auth("operator")).status_code == 200
    theirs = client.get("/v1/me/desk", headers=auth("reviewer")).json()
    assert theirs["since"]["total"] >= 1                         # the operator's entries are other people's to the reviewer
    assert client.get("/v1/me/desk", headers=auth("operator")).json()["since"]["total"] == 0


# -- the surface --------------------------------------------------------------------------------------------------

def test_the_package_lists_what_it_adds_writes_nothing_and_offers_no_new_tool_to_an_assistant(samples):
    import pins_workbench

    world, client, keys = samples
    mine = {op.path: op for op in workbench.OPERATIONS}
    assert set(pins_workbench.ROUTES) == set(mine) == {"/v1/me/workbench"}
    assert all(op.method == "GET" for op in workbench.OPERATIONS) and workbench.GRANTS == {}
    assert not {op.name for op in workbench.OPERATIONS} & {op.name for op in MCP_OPERATIONS}
    before = {t: len(world.store.events(t)) for t in world.store.tenant_ids()}
    for who in keys:
        bench(client, who)
    assert before == {t: len(world.store.events(t)) for t in world.store.tenant_ids()}      # a read stores nothing
    assert client.get("/v1/me/workbench").status_code == 401
    assert client.get("/v1/me/workbench", params={"as": "ins-counsel"}, headers=auth("ins-it")).status_code == 400


# -- in a browser -------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def seen():
    """The console's part, in headless Chrome on loopback over a disposable store, at 1100 by 700."""
    import uvicorn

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
    script = [NODE, str(APP / "web-tests" / "browser-check.mjs"), f"http://127.0.0.1:{port}", CHROME]
    client = TestClient(create_app(world.store, world.service))
    try:
        found = {}
        for phase in ("sample", "own", "seen"):
            if phase == "seen":
                # The workspace the browser just made is given the regulated fixture and a compliance officer, so
                # that a notice exists which the person it is routed to may mark. Seeded here: a sample is read-only.
                ws = client.get("/v1/account", headers=auth("operator")).json()["workspaces"][0]["id"]
                held(world, client, ws)
            before = {t: len(world.store.events(t)) for t in world.store.tenant_ids()}
            run = subprocess.run([*script, f"workbench:{phase}"], capture_output=True, text=True, timeout=420)
            assert run.returncode == 0, run.stderr[-3000:] or run.stdout[-3000:]
            found[phase] = json.loads(run.stdout)
            found[phase]["stored"] = {t: len(world.store.events(t)) - n for t, n in before.items()}
        found["rest"] = {who: bench(client, who, shown=True) for who in ("ins-cco", "ins-counsel", "ins-audit", "ins-sec", "ins-it",
                                                              "acct-tech", "lab-tech")}
        yield found
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_wb1_the_first_row_is_on_the_first_screen_at_1100_by_700(seen):
    first = seen["sample"]["cco"]["first_screen"]
    assert first["window"] == [1100, 700]
    assert first["first_row"]["top"] >= 0 and first["first_row"]["bottom"] <= 700           # F1: no scrolling to reach it
    # Two whole rows and not three: a sample now says above them that it is read-only, where to try it and which role
    # this is (DEMO-1, DEMO-3), and each row shows the actions it takes in a workspace, shut. WB-1 asks for the first.
    assert first["rows_on_screen"] >= 2 and first["heading"] == "Workbench"
    assert "Priya Nair" in first["who"] and "Compliance officer" in first["who"] and "3 need you" in first["who"]
    assert first["blocks_above_queue"] <= 3 and first["heading_tag"] == "H1"                  # the heading with the role line, the alerts
    assert seen["sample"]["cco"]["title"].startswith("Workbench · Tidewater Mutual")


def test_wb6_the_tab_the_role_line_and_the_offered_count_agree_in_the_console_for_every_role(seen):
    for who, got in seen["sample"]["counts"].items():
        wanted = seen["rest"][who]["needs_you"]
        assert got["tab"] == got["rows"] == got["slot"] == got["line"] == wanted, (who, got, wanted)
    assert seen["sample"]["counts"]["ins-cco"]["tab_labels"] == ["Needs you (3)", "Waiting on others (%d)" % seen["rest"]["ins-cco"]["tabs"][1]["count"],
                                                                 "Watching (%d)" % seen["rest"]["ins-cco"]["tabs"][2]["count"]]


def test_wb2_a_row_on_screen_shows_the_ask_the_object_the_reason_the_date_the_actor_and_one_button(seen):
    cards = seen["sample"]["cco"]["rows"]
    assert [c["ask"] for c in cards] == [r["ask"] for r in seen["rest"]["ins-cco"]["rows"] if r["tab"] == "needs"]
    for card in cards:
        assert card["ask"] and card["object"] and card["why"] and card["who"] and card["due"], card
        assert card["buttons"] == 1 and card["action"], card
    assert [c["action"] for c in cards] == ["Name sender", "Remind", "Assign"]
    assert cards[0]["who"].startswith("You, as compliance officer") and cards[2]["due"] == "No date set"
    assert cards[1]["due"] == "Due Mon 11 Jan 2027"                                           # one date format, no ISO date
    # WB-3: the rule is a tooltip, and no sentence about the order stands above the list.
    order = seen["sample"]["cco"]["order"]
    assert "a legal due time, then anything a hold touches" in order["title"] and order["text"] == "Order" and order["sentence_above"] is False


def test_wb8_inf6_the_deadline_is_on_the_page_once(seen):
    cco = seen["sample"]["cco"]
    # F2: once, not six times. One strip: a hold, a restriction and the deadline that is close, once each.
    assert cco["alerts"] == ["Legal hold", "Disposal restricted", "Legal deadline"] and cco["deadline_times_on_page"] == 1
    assert "Wed 30 Dec 2026, 09:30" in cco["alert_text"] and "in 48 h" in cco["alert_text"] and "INC-0001" in cco["alert_text"]
    assert cco["rows"][0]["due"] == "Legal deadline, in the alert above"
    assert cco["old_blocks"] == {"tiles": False, "dates": False, "legal_date_banner": False, "headline_sentence": False,
                                 "queue_order_sentence": False, "reviews_bars": False}
    it = seen["sample"]["it"]
    # IT sees the hold as a reference and is told nothing of a legal date.
    assert it["alerts"] == ["Legal hold", "Disposal restricted"] and "LR-235DF3" in it["alert_text"] and it["legal_words"] is False
    assert "Policyholder complaint" not in it["alert_text"] and "M-0001" not in it["alert_text"]


def test_wb4_no_row_says_waiting_on_you_to_internal_audit(seen):
    audit = seen["sample"]["audit"]
    assert audit["tabs"][0].startswith("To read (") and audit["waiting_on_you"] is False
    assert all(not card["who"].startswith("You") for card in audit["rows"]) and audit["rows"]
    assert audit["can_cannot"] is True


def test_wb5_one_row_for_the_incident_and_one_for_the_hold_in_the_console(seen):
    assert seen["sample"]["cco"]["incident_rows_all_tabs"] == 1
    counsel = seen["sample"]["counsel"]
    assert counsel["hold_rows_all_tabs"] == 1 and counsel["custodian_counts"] == ["1 of 3 custodians"]


def test_wb7_wb10_panels_and_quick_actions_are_drawn_as_the_service_gave_them(seen):
    cco = seen["sample"]["cco"]
    # Two panels beside the rows and the others under them, as the service listed them.
    assert sorted(cco["modules"]) == sorted(["Deadlines", "Assessment", "Examinations and samples", "Exception cases"])
    assert cco["see_all"] == 4 and cco["assessment"] == "5 of 17 systems assessed against a rule set"
    assert cco["quick"]["labels"] == ["Assess a system", "Open an examination", "Record an incident", "Ask for evidence"]
    # A sample (DEMO-1): each opens its form, which is shut there. The page's bar says why once, so none says it here.
    assert cco["quick"]["links"] == 4 and cco["quick"]["reasons"] == []
    own = seen["own"]["quick"]
    assert own["labels"] == ["Propose an agent", "Import a list", "Name an owner", "Start a retirement"] and own["links"] == 4
    assert seen["own"]["quick_opens"] == "Propose an agent"


def test_wb12_one_next_step_in_an_empty_workspace_and_the_kind_of_organisation_on_step_one(seen):
    empty = seen["sample"]["empty"]
    assert [c["ask"] for c in empty["rows"]] == ["Add your first list"] and empty["tabs"][0] == "Needs you (1)"
    assert empty["rows"][0]["action"] == "Add a list"                          # the form is shown there too, and shut (DEMO-1)
    own = seen["own"]
    assert own["create"]["kind_on_step_one"] is True and own["create"]["kinds"] >= 3
    assert own["create"]["chosen_beforehand"] == ""                                           # nothing is chosen for the person
    assert own["create"]["asked_again_after"] is False and own["create"]["kind_saved"] == "insurer"
    assert own["first"]["asked_on_the_page"] is False and own["first"]["tabs"][0] == "Needs you (1)"
    assert [c["ask"] for c in own["first"]["rows"]] == ["Add your first list"] and own["first"]["rows"][0]["action"] == "Add a list"


def test_wb9_the_first_visit_card_shows_once_and_is_reachable_from_help(seen):
    own = seen["own"]["hello"]
    assert own["first"] is True and own["after_got_it"] is False and own["after_reload"] is False
    assert own["help"] == "What this role does here" and own["after_help"] is True and own["help_closes"] is False
    sample = seen["sample"]["hello"]
    assert sample["first"] is True and sample["after_got_it"] is False and sample["second_visit"] is False


def test_que2_mark_as_seen_is_a_row_action_and_the_row_stays(seen):
    marked = seen["seen"]["seen"]
    assert marked["offered"] is True and marked["rows_before"] == marked["rows_after"] and marked["still_listed"] is True
    assert marked["state_before"] == "Not yet marked as seen" and marked["state_after"].startswith("Seen by")
    assert marked["offered_after"] is False and marked["count_after"] == marked["rows_after"]
    assert seen["seen"]["dead_controls"] == [] and seen["seen"]["console_errors"] == []
    # The hold's own notice is marked in the alerts strip, where IT is told of the hold: the alert stays.
    it = seen["seen"]["it"]
    assert it["alerts"][0] == "Legal hold" and it["offered"] is True and it["rows_with_a_mark"] == 0 and it["names_the_matter"] is False
    assert it["state_after"].startswith("Seen by") and it["alerts_after"] == it["alerts"]


def test_a_sample_phase_stores_and_sends_nothing_and_no_control_is_dead(seen):
    s = seen["sample"]
    assert set(s["stored"].values()) == {0} and s["writes"] == []
    assert s["dead_controls"] == [] and seen["own"]["dead_controls"] == []
    assert s["console_errors"] == [] and seen["own"]["console_errors"] == []
    assert s["sideways"] == []                                                                # nothing scrolls sideways at 1100
    # The other tabs hold other people's rows, and going back to the first tab shows what it showed.
    assert s["others"]["rows"] == seen["rest"]["ins-cco"]["tabs"][1]["count"] and s["others"]["yours"] == 0
    assert s["watching"]["rows"] == seen["rest"]["ins-cco"]["tabs"][2]["count"] and s["back"]["rows"] == 3
