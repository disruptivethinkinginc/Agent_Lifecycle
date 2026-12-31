"""Gap package ``people``: who is here, what waits on them, and how the workspace looks from each seat.

Service and REST acceptance tests. Everything is synthetic and local: a sign-in is a stand-in, adding a person
records a membership and sends nothing, and the workspace log holds operation names and outcomes, never content.
The console's part is driven in headless Chrome at the end of this file, by ``web-tests/phase-people.mjs``.
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time

import pytest
from fastapi.testclient import TestClient

from deputyguard import accounts, authz
from deputyguard import regulated_fixture as rf
from deputyguard import synthetic as syn
from deputyguard.ext import people, people_log
from deputyguard.operations import MCP_OPERATIONS, OPERATIONS, execute
from deputyguard.errors import Forbidden
from deputyguard.rest import create_app

from conftest import APP, CHROME, NODE, dump_database, free_port, seeded_world

CANARY = "CANARY-9f2c-people"


def auth(principal: str, workspace: str | None = None) -> dict:
    headers = {"Authorization": f"Bearer {syn.fixture_token(principal)}"}
    if workspace:
        headers["X-DeputyGuard-Workspace"] = workspace
    return headers


@pytest.fixture
def local():
    """A seeded world, the local stand-ins, and one workspace made by the first operator, who gave a name."""
    world = seeded_world()
    accounts.seed_operators(world.store)
    client = TestClient(create_app(world.store, world.service))
    client.post("/v1/account/name", json={"name": "Dana Whitfield"}, headers=auth("operator"))
    made = client.post("/v1/workspaces", json={"name": "Harbor Line Architecture"}, headers=auth("operator"))
    assert made.status_code == 201
    return world, client, made.json()["workspace"]["id"]


def rf_matter(world) -> str:
    listed = execute(next(op for op in OPERATIONS if op.name == "matters_list"), world.service, world.ctx("ins-counsel"), {})
    return listed.model_dump(mode="json")["matters"][0]["id"]


def get(client, path, who="operator", **params):
    response = client.get(path, headers=auth(who), params=params or None)
    assert response.status_code == 200, (path, who, response.status_code, response.text[:300])
    return response.json()


def post(client, path, body, who="operator"):
    return client.post(path, json=body, headers=auth(who))


# -- G-001, G-003, G-026: the people of a workspace, kept locally -------------------------------------------------

def test_g001_the_people_page_says_who_is_here_since_when_and_that_nothing_is_a_password(local):
    world, client, ws = local
    page = get(client, "/v1/people")

    assert [(m["key"], m["title"], m["you"], m["takes_place"]) for m in page["members"]] == [
        ("operator", "IT operator", True, True)]
    me = page["members"][0]
    assert me["name"] == "Dana Whitfield" and me["since"] and me["recorded_at"]
    assert me["added_by"] == "themselves, by creating the workspace"
    assert page["can_manage"] is True and page["places"]["limit"] == 1 and page["places"]["used"] == 1
    said = " ".join(page["rules"])
    assert "no password" in said and "sends nothing" in said and "one role" in said and "never decides it" in said
    assert "cannot stop one person from picking two sign-ins" in said           # said plainly, not hidden
    # Every role of the build is offered with what it does and whether it fits the plan, before anything is tried.
    roles = {r["role"]: r for r in page["roles"]}
    assert set(roles) == set(accounts.ROLES) and all(r["does"] and r["title"] for r in roles.values())
    assert roles["viewer"]["takes_place"] and roles["viewer"]["fits"] is False and "Free plan covers 1 person" in roles["viewer"]["why_not"]
    assert roles["owner"]["fits"] and roles["board"]["fits"] and roles["reviewer"]["fits"]
    assert {c["key"] for c in page["candidates"]} == {key for key, _ in accounts.OPERATORS} - {"operator"}


def test_g003_an_it_operator_adds_a_second_person_from_the_console_and_nothing_is_sent(local):
    world, client, ws = local
    before = len(world.store.events(ws))
    added = post(client, "/v1/people", {"sign_in": "owner", "role": "owner"})

    assert added.status_code == 200
    people_now = {m["key"]: m for m in added.json()["members"]}
    assert people_now["owner"]["title"] == "Business owner" and people_now["owner"]["takes_place"] is False
    assert people_now["owner"]["added_by"] == "Dana Whitfield, IT operator"
    kinds = [e.kind for e in world.store.events(ws)[before:]]
    assert kinds == ["membership_granted"]                       # one record; no notice, no delivery, no invitation
    # The person can now read the workspace through their own stand-in, and only as their role allows.
    assert client.get("/v1/findings", headers=auth("owner")).status_code == 200
    assert post(client, "/v1/people", {"sign_in": "board", "role": "board"}, who="owner").status_code == 403
    assert added.json()["history"][0]["what"] == "added" and added.json()["history"][0]["role"] == "Business owner"


def test_g003_the_plan_limit_is_shown_before_the_attempt_and_enforced_by_the_server(local):
    world, client, ws = local
    refused = post(client, "/v1/people", {"sign_in": "operator-2", "role": "viewer"})
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "limit_exceeded"
    assert "operator-2" not in world.store.members(ws)

    accounts.set_plan(world.store, ws, "Essentials", now=world.clock())
    page = get(client, "/v1/people")
    assert {r["role"]: r["fits"] for r in page["roles"]}["viewer"] is True and page["places"]["limit"] is None
    assert post(client, "/v1/people", {"sign_in": "operator-2", "role": "viewer"}).status_code == 200


def test_g001_one_role_per_sign_in_and_nobody_removes_themselves(local):
    world, client, ws = local
    assert post(client, "/v1/people", {"sign_in": "reviewer", "role": "reviewer"}).status_code == 200
    again = post(client, "/v1/people", {"sign_in": "reviewer", "role": "records"})
    assert again.status_code == 409 and "already here as Approver" in again.json()["error"]["message"]
    assert post(client, "/v1/people", {"sign_in": "operator", "role": "reviewer"}).status_code == 409   # nor a second role for yourself
    assert post(client, "/v1/people/operator/removal", {}).status_code == 409
    assert world.store.members(ws)["operator"] == "technician"

    removed = post(client, "/v1/people/reviewer/removal", {})
    assert removed.status_code == 200 and "reviewer" not in world.store.members(ws)
    assert client.get("/v1/findings", headers=auth("reviewer")).status_code == 409       # no workspace any more
    assert [h["what"] for h in removed.json()["history"]][:2] == ["removed", "added"]
    assert post(client, "/v1/people/reviewer/removal", {}).status_code == 404


@pytest.mark.parametrize("body", [{"sign_in": "nobody", "role": "viewer"}, {"sign_in": "reviewer", "role": "emperor"},
                                  {"sign_in": "reviewer"}, {"sign_in": "reviewer", "role": "reviewer", "workspace": "x"}])
def test_g003_only_a_local_stand_in_and_a_real_role_can_be_added(local, body):
    _, client, _ = local
    assert post(client, "/v1/people", body).status_code == 400


def test_g003_a_sample_is_never_changed_and_shows_its_invented_people(local):
    _, client, _ = local
    assert post(client, "/v1/people", {"sign_in": "reviewer", "role": "reviewer"}, who="acct-tech").status_code == 403
    assert post(client, "/v1/people/ins-cco/removal", {}, who="ins-it").status_code == 403
    page = get(client, "/v1/people", who="ins-cco")
    assert page["can_manage"] is False and page["candidates"] == []
    assert {"ins-it", "ins-cco", "ins-counsel", "ins-audit", "ins-sec"} <= {m["key"] for m in page["members"]}
    assert all(m["added_by"] == "the sample's own set-up" for m in page["members"])


def test_g026_the_added_roles_are_in_use_each_added_from_the_console_without_a_paid_place(local):
    world, client, ws = local
    for sign_in, role in (("records", "records"), ("privacy", "privacy"), ("risk", "risk"), ("steward", "steward"),
                          ("owner", "owner"), ("board", "board")):
        assert post(client, "/v1/people", {"sign_in": sign_in, "role": role}).status_code == 200, role
    page = get(client, "/v1/people")
    assert page["places"]["used"] == 1 and len(page["members"]) == 7          # six more people, still one paid place
    desk = get(client, "/v1/me/desk", who="records")
    assert desk["title"] == "Records manager" and desk["workspace"]["id"] == ws
    # A records manager reviews disposal somebody else asked for; a steward does not.
    assert "destruction.review" in authz.permissions_for("records")
    assert "destruction.review" not in authz.permissions_for("steward")


# -- G-005, G-049, G-139: the one-page brief ----------------------------------------------------------------------

def test_g005_a_board_reader_opens_the_brief_and_nothing_else(local):
    world, client, ws = local
    assert post(client, "/v1/people", {"sign_in": "board", "role": "board"}).status_code == 200
    assert client.get("/v1/findings", headers=auth("board")).status_code == 403
    assert client.get("/v1/agents", headers=auth("board")).status_code == 403
    brief = get(client, "/v1/brief", who="board")

    assert brief["board_copy"] is True and brief["read_as"] == "Read through the Board or committee reader's view"
    assert [t["key"] for t in brief["tiles"]] == ["not_covered", "needs_decision", "next_legal_date"]
    assert "Dana Whitfield" not in json.dumps(brief)                         # staff are given by role in this copy
    assert "the IT operator role" in brief["tiles"][1]["from"]
    assert any("leaves out staff names" in line for line in brief["limits"])
    # Asking for the full copy does not widen what a brief-only reader gets.
    assert get(client, "/v1/brief", who="board", copy="full")["board_copy"] is True
    assert client.get("/v1/brief", headers=auth("board"), params={"copy": "everything"}).status_code == 400


def test_g049_the_brief_names_the_next_legal_date_who_decides_what_changed_and_what_is_not_assessed(local):
    _, client, _ = local
    brief = get(client, "/v1/brief", who="ins-cco")

    date = brief["tiles"][2]
    assert date["key"] == "next_legal_date" and brief["dates"] and date["figure"] == brief["dates"][0]["legal_due_local"]
    assert brief["dates"][0]["zone"] and brief["dates"][0]["who"]
    assert brief["not_assessed"]["of"] is not None and "not been assessed" in brief["not_assessed"]["says"]
    assert brief["tiles"][0]["label"] == "systems not assessed"
    for decision in brief["decisions"]:
        assert decision["decider"] and "open_days" in decision and decision["title"]
    assert "IT operator" in brief["tiles"][1]["from"]
    assert brief["changed_says"] and brief["headline"] and brief["read_as"] == "Read through the Compliance officer's view"
    assert any("not a certificate, an audit opinion or legal advice" in line for line in brief["limits"])
    # The same page as a board copy: systems are named, the sample's invented staff are not.
    board = json.dumps(get(client, "/v1/brief", who="ins-cco", copy="board"))
    names = [m["name"] for m in get(client, "/v1/people", who="ins-cco")["members"] if m["name"]]
    assert names and not any(name in board for name in names)


def test_g049_a_role_outside_the_incident_team_is_told_that_dates_are_not_shown_to_it(local):
    _, client, _ = local
    brief = get(client, "/v1/brief", who="acct-tech")
    assert brief["dates"] == [] and "not shown to this role" in brief["dates_says"]
    assert brief["tiles"][2]["figure"] == "Not shown"
    assert brief["not_assessed"]["figure"] is None and "Not known here" in brief["not_assessed"]["says"]
    assert brief["tiles"][0]["label"] == "sources out of date" and brief["tiles"][0]["of"]


# -- G-058: the workspace log -------------------------------------------------------------------------------------

def test_g058_reads_refusals_and_writes_are_logged_by_operation_and_never_by_content(local):
    world, client, ws = local
    events_before = len(world.store.events(ws))
    client.get("/v1/findings", headers=auth("operator"))
    client.get("/v1/changes", headers=auth("operator"), params={"since": f"2026-01-01T00:00:00Z{CANARY}"})   # refused: bad value
    client.post("/v1/groups", json={"name": CANARY}, headers=auth("operator"))                              # plan or input refusal
    post(client, "/v1/people", {"sign_in": "auditor", "role": "auditor"})
    client.post("/v1/imports", json={"rows": [{"x": CANARY}]}, headers=auth("auditor"))                     # an auditor cannot import

    log = get(client, "/v1/log")
    by_op = {}
    for entry in log["entries"]:
        by_op.setdefault(entry["operation"], []).append(entry)
    assert by_op["findings_list"][0]["outcome"] == "ok" and by_op["findings_list"][0]["kind"] == "read"
    assert by_op["findings_list"][0]["by_says"] == "Dana Whitfield, IT operator"
    assert by_op["findings_list"][0]["through"] == "DeputyGuard itself" and by_op["findings_list"][0]["recorded_at"]
    assert by_op["changes_list"][0]["refused"] and by_op["changes_list"][0]["outcome"] == "invalid_request"
    assert by_op["person_add"][0]["kind"] == "write" and by_op["person_add"][0]["did"] == "Add a person to this workspace"
    assert by_op["imports_create"][0]["outcome"] == "forbidden" and by_op["imports_create"][0]["by"] == "auditor"
    assert log["counts"]["refused"] >= 2 and log["counts"]["writes"] >= 2
    # Reading left the workspace's record alone: only the one membership was stored there.
    assert len(world.store.events(ws)) == events_before + 1
    assert CANARY not in json.dumps(log) and CANARY not in dump_database(world.store)
    # A record's identifier from the path is kept; nothing from a body or a query is.
    post(client, "/v1/people/auditor/removal", {})
    assert get(client, "/v1/log", only="writes")["entries"][0]["subject"] == "auditor"
    assert get(client, "/v1/log", only="refused")["shown"] == log["counts"]["refused"]


def test_g058_what_an_assistant_read_over_mcp_is_in_the_log_and_the_log_is_not_for_everyone(local):
    world, client, _ = local
    assistant = world.ctx("ins-cco", client="mcp")
    tool = next(op for op in MCP_OPERATIONS if op.name == "source_coverage")
    execute(tool, world.service, assistant, {})
    with pytest.raises(Forbidden):
        execute(next(op for op in OPERATIONS if op.name == "matters_list"), world.service, assistant, {})

    log = get(client, "/v1/log", who="ins-audit", only="assistant")
    assert [(e["operation"], e["outcome"]) for e in log["entries"]] == [("matters_list", "forbidden"), ("source_coverage", "ok")]
    assert all(e["through"] == "an assistant, over the MCP connection" for e in log["entries"])
    assert "sample person" in log["entries"][0]["by_says"]
    # Only this workspace's lines, and only for the roles that answer for the record.
    assert all(row["tenant_id"] == rf.TENANT for row in people_log.rows(world.store, rf.TENANT))
    assert get(client, "/v1/log", who="acct-tech", only="assistant")["entries"] == []
    # Which record a call was about is shown only to a reader who could have made the call. Counsel opens a matter:
    # the auditor's log says that it happened and not which matter.
    execute(next(op for op in OPERATIONS if op.name == "matter_get"), world.service, world.ctx("ins-counsel", client="rest"),
            {"matter_id": rf_matter(world)})
    line = get(client, "/v1/log", who="ins-audit")["entries"][0]
    assert (line["operation"], line["subject"], line["subject_withheld"]) == ("matter_get", None, True)
    assert rf_matter(world) not in json.dumps(get(client, "/v1/log", who="ins-audit"))
    assert "log.read" not in authz.permissions_for("reviewer") and "log.read" in authz.permissions_for("auditor")
    assert client.get("/v1/log", headers=auth("operator"), params={"only": "secrets"}).status_code == 400


def test_g058_the_log_cannot_be_rewritten(local):
    world, client, ws = local
    get(client, "/v1/findings")
    import sqlalchemy as sa

    with pytest.raises(sa.exc.DBAPIError), world.store.engine.begin() as conn:
        conn.exec_driver_sql("DELETE FROM use_log")
    with pytest.raises(sa.exc.DBAPIError), world.store.engine.begin() as conn:
        conn.exec_driver_sql("UPDATE use_log SET outcome = 'ok'")


# -- G-099, G-100, G-145: marks a person leaves, and periods kept ---------------------------------------------------

def test_g099_since_i_last_looked_and_a_weekly_check_marked_done(local):
    world, client, ws = local
    post(client, "/v1/people", {"sign_in": "reviewer", "role": "reviewer"})
    first = get(client, "/v1/me/desk", who="reviewer")
    assert first["looked"] is None and first["weekly_check"] is None and first["can_mark"] is True
    assert first["since"]["total"] >= 1 and "not marked this workspace as looked at yet" in first["since"]["says"]

    looked = post(client, "/v1/me/marks", {"mark": "looked"}, who="reviewer").json()
    assert looked["looked"]["by"] == "reviewer" and looked["since"]["total"] == 0
    post(client, "/v1/settings", {"time_zone": "Europe/London"})                    # somebody else records something
    after = get(client, "/v1/me/desk", who="reviewer")
    assert [(x["kind"], x["says"], x["count"]) for x in after["since"]["entries"]] == [
        ("settings", "about settings, saved views and routes", 1)]
    # A mark is per person: the operator's own desk is not moved by the reviewer's.
    assert get(client, "/v1/me/desk")["looked"] is None

    done = post(client, "/v1/me/marks", {"mark": "weekly_check"}, who="reviewer").json()
    assert done["weekly_check"]["by_says"] == "the approver role, no person recorded" and done["weekly_check"]["recorded_at"]
    assert "In the last 7 days" in done["week"]["says"]
    assert post(client, "/v1/me/marks", {"mark": "everything"}, who="reviewer").status_code == 400
    assert post(client, "/v1/me/marks", {"mark": "looked"}, who="acct-tech").status_code == 403     # a sample is read-only


def test_g100_a_weekly_check_keeps_the_periods_figures_and_the_trend_compares_them(local):
    world, client, ws = local
    assert get(client, "/v1/trend")["periods"] == []
    assert "No earlier period has been kept yet" in get(client, "/v1/trend")["says"][0]
    post(client, "/v1/me/marks", {"mark": "weekly_check"})
    trend = get(client, "/v1/trend")

    assert len(trend["periods"]) == 1 and trend["periods"][0]["by"] == "Dana Whitfield, IT operator"
    assert trend["periods"][0]["figures"] == trend["now"] and trend["periods"][0]["sample_label"] is False
    assert set(trend["now"]) >= {"open_decisions", "overdue", "sources_out_of_date", "unowned", "systems"}
    assert any("no change from the period before" in line for line in trend["says"])
    # A sample cannot keep a period, so its earlier periods are invented and say so.
    sample = get(client, "/v1/trend", who="acct-tech")
    assert len(sample["periods"]) == 3 and all(p["sample_label"] for p in sample["periods"]) and "invented" in sample["note"]
    assert any("fewer than" in line for line in sample["says"])


def test_g145_the_first_visit_card_is_remembered_per_person_and_role(local):
    _, client, _ = local
    assert get(client, "/v1/me/desk")["greeted"] == []
    assert post(client, "/v1/me/marks", {"mark": "greeted"}).json()["greeted"] == ["technician"]
    assert get(client, "/v1/me/desk")["greeted"] == ["technician"]
    assert get(client, "/v1/me/desk", who="ins-cco")["can_mark"] is False        # a sample keeps it while the page is open


# -- G-121: several clients ---------------------------------------------------------------------------------------

def test_g121_each_clients_desk_is_read_under_that_workspaces_own_permissions(local):
    world, client, ws = local
    second = client.post("/v1/workspaces", json={"name": "Second Client"}, headers=auth("operator-2")).json()["workspace"]["id"]
    accounts.set_plan(world.store, ws, "Professional", now=world.clock())
    post(client, "/v1/people", {"sign_in": "operator-2", "role": "viewer"})

    mine = client.get("/v1/me/desk", headers=auth("operator-2", second)).json()
    theirs = client.get("/v1/me/desk", headers=auth("operator-2", ws)).json()
    assert (mine["title"], mine["workspace"]["label"]) == ("IT operator", "Second Client")
    assert (theirs["title"], theirs["workspace"]["label"]) == ("Viewer", "Harbor Line Architecture")
    assert set(theirs) >= {"decisions", "high_decisions", "waiting_on_you", "sources_out_of_date", "oldest_other",
                           "failed_notices", "last_import_at", "weekly_check"}
    assert "Counts only" in theirs["says"]
    assert client.get("/v1/me/desk", headers=auth("operator", second)).status_code == 404     # not a member: nothing


# -- G-148: the pilot's paperwork ---------------------------------------------------------------------------------

def test_g148_scoring_against_ground_truth_gives_counts_and_names_what_only_a_person_can_judge():
    truth = [{"kind": "system", "name": "Invoice matcher", "expected": "present"},
             {"kind": "system", "name": "old intake bot", "expected": "present"},
             {"kind": "system", "name": "Payroll runner", "expected": "absent"},
             {"kind": "ai_tool", "name": "chatgpt", "expected": "present"},
             {"kind": "ai_tool", "name": "Otter.ai", "expected": "absent"}]
    result = people.score(truth, systems=["Invoice Matcher", "Payroll runner", "Timesheet reminder"], tools=["ChatGPT", "Claude"])

    assert result["counts"] == {"found": 2, "missed": 1, "correctly_absent": 1, "unexpected": 1, "extra": 2}
    assert [r["outcome"] for r in result["rows"]] == ["found", "missed", "unexpected", "found", "correctly_absent"]
    assert result["extras"] == [{"kind": "system", "name": "Timesheet reminder"}, {"kind": "ai_tool", "name": "Claude"}]
    assert "not a rate" in result["says"] and "only a person can say which" in result["says"]


def test_g148_the_workbook_the_dry_run_account_and_a_recorded_score(local):
    world, client, ws = local
    page = get(client, "/v1/pilot")
    assert [w["name"] for w in page["workbook"]] == ["ground-truth.csv", "sessions.csv", "findings-review.csv"]
    assert page["workbook"][0]["csv"].startswith("kind,name,expected\n") and page["can_score"] is True
    assert page["dry_run"]["built"] is False and "no separate dry-run switch" in page["dry_run"]["says"]

    scored = post(client, "/v1/pilot/scores", {"rows": [{"kind": "system", "name": CANARY, "expected": "present"}]})
    assert scored.status_code == 200 and scored.json()["counts"]["missed"] == 1
    assert scored.json()["recorded"]["by_says"] == "Dana Whitfield, IT operator"
    kept = world.store.events(ws, "pilot_scored")[-1].payload
    assert kept == {"counts": scored.json()["counts"], "rows": 1} and CANARY not in dump_database(world.store)
    assert get(client, "/v1/pilot")["scores"][0]["counts"]["missed"] == 1
    for bad in ({"rows": []}, {"rows": [{"kind": "system", "name": "x"}]}, {"rows": [{"kind": "robot", "name": "x", "expected": "present"}]}):
        assert post(client, "/v1/pilot/scores", bad).status_code == 400
    # A sample shows a worked example and records nothing.
    sample = get(client, "/v1/pilot", who="acct-tech")
    assert sample["can_score"] is False and sample["example"]["counts"]["missed"] == 1 and sample["example"]["counts"]["found"] >= 1
    assert post(client, "/v1/pilot/scores", {"rows": [{"kind": "system", "name": "x", "expected": "present"}]}, who="acct-tech").status_code == 403


# -- G-149: product-use measurement -------------------------------------------------------------------------------

def test_g149_use_is_counted_by_pseudonym_and_part_of_the_product_and_holds_no_name_or_content(local):
    world, client, ws = local
    for _ in range(3):
        client.get("/v1/findings", headers=auth("operator"))
    client.get("/v1/agents", headers=auth("operator"), params={"limit": "5"})
    usage = get(client, "/v1/usage")

    findings = next(c for c in usage["counters"] if c["area"] == "findings")
    assert findings["calls"] == 3 and findings["role"] == "IT operator" and findings["through"] == "rest"
    assert findings["person"].startswith("p-") and len(findings["person"]) == 12
    said = json.dumps(usage["counters"]) + usage["csv"]
    assert "operator" not in said.replace("IT operator", "") and "Dana" not in said
    assert usage["csv"].splitlines()[0] == "day,person,role,area,through,calls,writes,refused"
    assert "no name leaves" in usage["says"]
    # The same person has the same code in this workspace and a different one in another.
    assert len({c["person"] for c in usage["counters"]}) == 1
    assert get(client, "/v1/usage", who="acct-tech")["counters"] == [] or all(
        c["person"] != findings["person"] for c in get(client, "/v1/usage", who="acct-tech")["counters"])


# -- G-151: a plan for leaving ------------------------------------------------------------------------------------

def test_g151_leaving_says_what_remains_to_be_managed_and_the_export_withholds_another_roles_records(local):
    world, client, ws = local
    world.store.append_event(ws, "matter_opened", actor="counsel", at=world.clock(), subject="mtr_x", payload={"title": CANARY})
    world.store.append_event(ws, "hold_placed", actor="counsel", at=world.clock(), subject="hld_x", payload={"note": CANARY})
    page = get(client, "/v1/leaving")

    remains = {r["what"]: r for r in page["remains"]}
    # Holds are never counted outside counsel's own screens: one matter or two, this page reads the same.
    assert remains["Legal holds in force"]["count"] is None and "never enforced a hold" in remains["Legal holds in force"]["after"]
    assert all(r["after"] for r in page["remains"]) and page["can_export"] is True
    assert "removes a record and a set of reminders, not a control" in page["says"]
    world.store.append_event(ws, "matter_opened", actor="counsel", at=world.clock(), subject="mtr_y", payload={"title": CANARY})
    assert get(client, "/v1/leaving") == page

    export = get(client, "/v1/leaving/export")
    assert export["format"] == "deputyguard-export/1" and export["exported_by"] == "Dana Whitfield, IT operator"
    kinds = {e["kind"]: e for e in export["events"]}
    assert kinds["membership_granted"]["payload"] == {"role": "technician"}
    # Another role's entries are not in the export at all, and are not counted in it.
    assert "matter_opened" not in kinds and "hold_placed" not in kinds and "notice_recorded" not in kinds
    assert export["not_included"] == ["counsel", "the incident team", "the compliance officer"]
    assert CANARY not in json.dumps(export) and "mtr_" not in json.dumps(export)
    assert export["inventory_csv"].splitlines()[0] and export["members"][0]["key"] == "operator"
    # A sample has nothing of the visitor's to take, and a reader who does not run the workspace cannot export it.
    assert get(client, "/v1/leaving", who="acct-tech")["can_export"] is False
    assert client.get("/v1/leaving/export", headers=auth("acct-tech")).status_code == 403


# -- the surface --------------------------------------------------------------------------------------------------

def test_the_package_lists_what_it_adds_and_offers_no_new_tool_to_an_assistant():
    import pins_people

    mine = {op.path: op for op in people.OPERATIONS}
    assert set(pins_people.ROUTES) == set(mine)
    assert not {op.name for op in people.OPERATIONS} & {op.name for op in MCP_OPERATIONS}
    assert people.SAMPLE_READS <= {"log.read"}                               # a sample's person only ever gains a read
    for role in accounts.ROLES:
        assert not (authz.sample_reads(role) - people.SAMPLE_READS)


# -- in a browser ---------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def seen():
    """The console's part of the package, in headless Chrome on loopback over a disposable store."""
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
    try:
        found = {}
        for phase in ("sample", "own"):
            before = {t: len(world.store.events(t)) for t in world.store.tenant_ids()}
            run = subprocess.run([*script, f"people:{phase}"], capture_output=True, text=True, timeout=420)
            assert run.returncode == 0, run.stderr[-3000:] or run.stdout[-3000:]
            found[phase] = json.loads(run.stdout)
            found[phase]["stored"] = {t: len(world.store.events(t)) - n for t, n in before.items()}
        mine = next(t for t in world.store.tenant_ids() if world.store.members(t).get("operator") == "technician")
        found["members"] = dict(world.store.members(mine))
        found["kinds"] = [e.kind for e in world.store.events(mine)]
        yield found
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_g007_the_rail_says_who_the_screen_is_read_as_and_viewing_as_lists_this_workspaces_people(seen):
    s = seen["sample"]
    who = s["identity"]
    assert who["name"].startswith("Jordan Avery") and who["role"] == "IT operator"       # the role alone: the chip says sample
    # The note moved with the person into the header: it opens the panel that lists who the screen can be read as.
    assert who["note"].startswith("A stand-in, not a real sign-in.") and who["initials"] == "JA"
    assert who["value"] == "acct-tech" and who["tag"] == "BUTTON"           # a panel, no longer a list of 22 choices
    v = s["viewing"]
    assert v["closed_first"] is True and v["expanded"] == "true" and v["inside"] is True and v["closed_by_escape"] is True
    assert len(v["people"]) == 1 and "Jordan Avery" in v["people"][0] and "IT operator" in v["people"][0]
    assert v["lenses"][0] == "One-page brief" and any(x.startswith("Owner brief") for x in v["lenses"])
    assert v["others"] >= 20                                                # every stand-in is still one press away
    # On a phone the panel hangs under the header, inside the window. It was a block of the opened menu before.
    assert s["phone"]["panel"] == {"open": True, "inside": True, "position": "absolute"}


def test_g121_the_switcher_lists_the_workspaces_and_keeps_the_section_in_view(seen):
    sw = seen["sample"]["switcher"]
    assert sw["open"] is True and sw["closed_by_a_press_elsewhere"] is True
    # The five first samples and the four the industry package adds.
    assert len(sw["samples"]) == 9 and all("read-only" in label for label in sw["samples"])
    assert all(href.startswith("#/inventory?as=") for href in sw["hrefs"])   # the section in view is kept
    assert sw["create"] == "Create a workspace of your own" and sw["board"].startswith("#/workspaces")
    many = seen["own"]["many"]
    assert sorted(many["switcher"])[0].startswith("Harbor Line Architecture") and len(many["switcher"]) == 2


def test_g143_the_bar_says_how_old_the_answer_is_shows_the_whole_path_and_the_tab_names_the_workspace(seen):
    bar = seen["sample"]["bar"]
    assert re.fullmatch(r"As of \w{3} \d+ \w{3} \d{4}, \d\d:\d\d UTC · 10 of 11 expected sources connected, 8 current", bar["as_of"])
    assert bar["as_of_href"].startswith("#/settings")                       # the sources are a part of Settings now
    assert bar["title"] == "Workbench · Alder & Finch Accounting (sample workspace) · DeputyGuard"
    nested = seen["sample"]["nested"]
    assert nested["crumbs"] == ["Obligations", "Deadlines"] and nested["in_page"] is False     # a deadline's home
    assert "Tidewater Mutual" in nested["title"]


def test_g023_today_is_one_ranked_queue_of_cards_in_one_format(seen):
    today = seen["sample"]["today"]
    assert today["sections"] == 0                                           # one list, not a stack of sections
    # The order is a rule said when asked for, in a tooltip, and no longer a sentence above the list (WB-3).
    assert "a legal due time, then anything a hold touches, then consequence" in today["order"] and today["order_sentence"] is False
    assert today["mine"] and all(card["mine"] == "true" for card in today["mine"])
    assert {card["mine"] for card in seen["sample"]["cco"]["all"]} == {"true", "false"}   # the three tabs between them
    for card in today["all"] + seen["sample"]["cco"]["all"]:
        assert card["kind"] and card["title"], card
        # Who it waits on: the reader, a named person or a role. Never "Waiting on you" as a tag on every row.
        assert card["who"] and not card["who"].startswith("Waiting on"), card
        assert card["due"] == "No date set" or card["due"].startswith(("Due ", "Legal deadline")), card
        assert card["chips"] <= 2, card
        assert card["age"] == "" or card["age"] == "Opened today" or re.fullmatch(r"Open for \d+ days?", card["age"]), card
    assert any(card["age"].startswith("Open for") for card in today["all"])
    # Ranked: a legal due time comes before everything that has none.
    legal = [card["due"].startswith("Legal deadline") for card in seen["sample"]["cco"]["mine"]]
    assert any(legal) and legal == sorted(legal, reverse=True)


def test_g139_three_tiles_open_the_brief_and_the_workbench_has_none(seen):
    # The owner's review took the tiles off the landing page (F1, F2, F9): one of them was another person's decision
    # and one repeated the legal date. They still open the brief, counted by the server (tested over REST above).
    keys = ["not_covered", "needs_decision", "next_legal_date"]
    assert seen["sample"]["brief"]["tiles"] == keys
    assert seen["sample"]["today"]["tiles_drawn"] is False and seen["sample"]["cco"]["tiles_drawn"] is False


def test_g049_the_brief_in_the_console_says_who_decides_the_dates_what_changed_and_its_limits(seen):
    brief = seen["sample"]["brief"]
    assert "Read through the Compliance officer's view" in brief["read_as"]
    assert brief["decisions"] and all("Decides: " in line for line in brief["decisions"] if not line.startswith("and "))
    assert brief["dates"] and any("Legal due" in line for line in brief["dates"])
    assert "7 days to" in brief["changed"] and "have not been assessed" in brief["not_assessed"]
    assert any("not a certificate, an audit opinion or legal advice" in line for line in brief["limits"])
    assert brief["trend"]                                                   # compared with earlier periods (G-100)
    assert brief["names_shown"] is True and brief["copy_marked"] is False
    copy = seen["sample"]["board_copy"]
    assert copy["marked"].startswith("Board copy") and copy["names_shown"] is False
    assert copy["button"] == "Full copy, with names" and "/reports/board" in copy["hash"]         # the board copy is a tab of Reports
    assert seen["sample"]["reports_links"] == ["Open the one-page brief", "Compare with earlier periods"]


def test_g001_people_log_trend_pilot_and_leaving_open_in_a_sample_and_offer_nothing_that_writes(seen):
    s = seen["sample"]
    assert "There is no password." in s["people"]["rules"] and s["people"]["can_add"] is False
    # People left the sidebar: who works here is the Access part of Settings.
    assert len(s["people"]["members"]) >= 1 and "People" not in " ".join(s["people"]["nav"])
    assert (s["people"]["section"], s["people"]["tab"]) == ("Settings", "Access")
    assert [re.sub(r" \(\d+\)$", "", b) for b in s["log"]["filters"]] == ["All", "Reads", "Writes", "Refused", "By an assistant"]
    assert s["log"]["rows"] >= 1 and s["log"]["refused_pressed"] is True
    assert s["trend"]["columns"][0] == "Figure" and s["trend"]["columns"][-1] == "Now" and "invented" in s["trend"]["note"]
    assert s["pilot"]["sheets"][:3] == ["ground-truth.csv", "sessions.csv", "findings-review.csv"]
    assert s["pilot"]["example"] is True and s["pilot"]["form"] is False and "There is no separate dry-run switch" in s["pilot"]["dry_run"]
    assert s["leaving"]["remains"] >= 3 and s["leaving"]["export_offered"] is False and "sample" in s["leaving"]["no_export"]
    assert s["settings_links"][0] == "People" and "Leaving DeputyGuard" in s["settings_links"]
    assert len(s["board"]["cards"]) == 1 and s["board"]["buttons"] == 0
    assert set(s["stored"].values()) == {0} and s["writes"] == []           # a sample phase stores and sends nothing
    assert s["dead_controls"] == [] and s["console_errors"] == [] and s["requests_elsewhere"] == []


def test_g138_g140_arrow_keys_move_in_a_picture_and_nothing_scrolls_sideways_at_1440_or_360(seen):
    s = seen["sample"]
    assert s["arrows"]["nodes"] >= 8 and s["arrows"]["started_on_a_node"] is True and any(s["arrows"]["moved"])
    assert s["sideways"] == {"wide": [], "narrow": []}
    # On a phone a table is read one record at a time: each cell is a line that carries its column's name.
    assert s["phone"]["cell"] == {"display": "block", "label": "When"}
    assert s["phone"]["core_table"]["display"] == "block" and s["phone"]["core_table"]["label"] and s["phone"]["core_table"]["stacked"]


def test_g008_a_change_of_stand_in_is_said_once_and_adding_lists_asks_which_workspace_first(seen):
    own = seen["own"]
    assert "switches you to the IT operator stand-in" in own["create_as"]
    assert own["switched"]["note"].startswith("You are now viewing as the IT operator stand-in")
    assert own["switched"]["viewing_as"] == "operator" and own["switched"]["name"] == "Dana Whitfield"
    assert own["switched"]["said_once"] is True and own["second_switched"] is False
    many = own["many"]
    assert many["asked_first"] == "Which workspace?" and sorted(many["cards"]) == ["Harbor Line Architecture", "Second Client"]
    assert many["opens"] == ["#/add", "#/add"]                               # the screen asked for, in the one chosen
    assert "The one that needs you most" in many["says"] and "holds counts only" in many["limits"] and many["weekly_list"] is True
    assert many["weekly_before"] is True and many["weekly_after"] is True


def test_g145_g099_the_first_visit_card_and_the_marks_a_person_leaves_survive_a_reload(seen):
    own = seen["own"]
    assert "You run this workspace" in own["hello"]["first"] and "Harbor Line Architecture" in own["hello"]["title"]
    assert own["hello"]["after_reload"] is False and own["hello"]["again"] is True
    assert "Mark as looked at" in own["since"]["before"]
    assert "Since you last looked, " in own["since"]["after_look"]
    assert "Weekly check marked done" in own["since"]["weekly"] and "by Dana Whitfield, IT operator" in own["since"]["weekly"]
    assert len(own["trend"]["columns"]) == 3 and own["trend"]["kept_by"] is True      # Figure, the period kept, Now
    assert {"person_mark", "period_snapshot"} <= set(seen["kinds"])


def test_g003_a_person_is_added_and_removed_from_the_console_and_the_plan_is_said_first(seen):
    people_ = seen["own"]["people"]
    assert "1 of 1" in people_["places"] and len(people_["before"]) == 1
    assert {"reviewer", "board", "security", "operator-2"} <= set(people_["who"])
    assert people_["viewer"]["offered"] is False and "Not possible on this plan" in people_["viewer"]["says"]
    assert people_["board"]["offered"] is True and people_["board"]["says"].startswith("This will record: ")
    assert "Nothing is sent to them" in people_["board"]["says"]
    assert len(people_["after"]) == 4 and len(people_["after_removal"]) == 3
    assert people_["own_row_has_no_remove"] is True and "no longer works here" in people_["confirm_says"]
    assert not any("Approver" in row and "Local approver" in row for row in people_["after_removal"])
    assert seen["members"] == {"operator": "technician", "board": "board", "operator-2": "reviewer"}
    assert len(people_["viewing_as"]) == 3                                   # the panel lists this workspace's people
    assert "under Settings, Access" in seen["own"]["not_added"] and "no invitation" in seen["own"]["not_added"].lower()


def test_g026_a_role_added_after_the_study_is_added_from_the_console_and_has_a_today_of_its_own(seen):
    own = seen["own"]
    assert own["people"]["owner_says"].startswith("This will record: ") and "Business owner" in own["people"]["owner_says"]
    assert own["people"]["owner_removed"] == 4
    records = own["records"]
    assert "You look after retention and disposal here" in records["hello"] and "Records manager" in records["hello"]
    assert records["role"] == "Records manager" and records["headline"] == "Workbench" and "Records manager" in records["who"]
    assert records["queue"][0].startswith("Needs you")
    assert {"membership_granted", "membership_revoked"} <= set(seen["kinds"])


def test_g005_a_board_reader_lands_on_the_brief_without_staff_names_and_can_open_nothing_else(seen):
    board = seen["own"]["board"]
    assert board["hash"] == "#/reports/brief" and board["inventory_opens"] == "#/reports/brief"
    assert board["nav"] == ["Brief", "Trend"] and board["foot"] == ["Brief", "Trend"]
    assert "You read the one-page brief" in board["hello"] and board["role"] == "Board or committee reader"
    assert board["copy"].startswith("Board copy") and board["names_shown"] is False and board["switch_offered"] is False
    assert "Board or committee reader's view" in board["read_as"] and board["trend"] == "Trend"


def test_g058_g148_g151_the_log_the_score_and_the_export_are_one_press_away_for_the_it_operator(seen):
    own = seen["own"]
    assert [re.sub(r" \(\d+\)$", "", b) for b in own["log"]["filters"]] == ["All", "Reads", "Writes", "Refused", "By an assistant"]
    assert any("person" in line.lower() for line in own["log"]["writes"])
    assert own["leaving"]["button"] == "Download the export (JSON)" and len(own["leaving"]["remains"]) >= 3
    assert re.match(r"0 found, 1 missed, 0 unexpected, \d+ extra\.", own["pilot"]["result"])
    assert sorted(set(own["writes"])) == ["POST /v1/account/name", "POST /v1/me/marks", "POST /v1/people",
                                          "POST /v1/people/owner/removal", "POST /v1/people/records/removal",
                                          "POST /v1/people/reviewer/removal", "POST /v1/pilot/scores", "POST /v1/settings",
                                          "POST /v1/workspaces"]
    assert own["dead_controls"] == [] and own["console_errors"] == [] and own["requests_elsewhere"] == []
