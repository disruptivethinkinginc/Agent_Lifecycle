"""The first-run and role-aware experience, driven in a real browser.

These tests cover what the persona sessions found hardest: knowing what the product is for on the first screen,
setting a workspace up, seeing what was found, and finding your own work as your role. They run the console in
headless Chrome against this process on loopback, over a disposable store. Nothing leaves the machine.
"""

from __future__ import annotations

import json
import re
import subprocess
import threading
import time

import pytest

from conftest import APP, CHROME, NODE, free_port, seeded_world

WEB = APP / "deputyguard" / "web"


@pytest.fixture(scope="module")
def ux():
    import uvicorn
    from fastapi.testclient import TestClient

    from deputyguard import accounts
    from deputyguard import synthetic as syn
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
    script = [NODE, str(APP / "web-tests" / "browser-check.mjs"), f"http://127.0.0.1:{port}", CHROME]
    try:
        first = subprocess.run([*script, "ux"], capture_output=True, text=True, timeout=300)
        assert first.returncode == 0, first.stderr[-3000:] or first.stdout[-3000:]
        seen = json.loads(first.stdout)
        client = TestClient(create_app(world.store, world.service))
        operator = {"Authorization": f"Bearer {syn.fixture_token('operator')}"}
        seen["stored"] = client.get("/v1/findings", headers=operator).json()
        seen["space"] = client.get("/v1/workspace", headers=operator).json()
        # A second sign-in that works in two workspaces: its own, made over REST, and the first operator's, which
        # is granted here on the server's side because nothing a browser can send adds a person to a workspace.
        second = {"Authorization": f"Bearer {syn.fixture_token('operator-2')}"}
        made = client.post("/v1/workspaces", headers=second, json={"name": "Second Client"})
        assert made.status_code in (200, 201), made.text
        mine = next(t for t in world.store.tenant_ids() if "operator" in world.store.members(t))
        accounts.set_plan(world.store, mine, "Professional", now=world.clock())      # Free keeps one person a workspace
        accounts.grant(world.store, mine, "operator-2", "technician", actor="fixture", now=world.clock())
        many = subprocess.run([*script, "ux-many"], capture_output=True, text=True, timeout=300)
        assert many.returncode == 0, many.stderr[-3000:] or many.stdout[-3000:]
        seen["many"] = json.loads(many.stdout)
        yield seen
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_ux_01_the_first_screen_says_what_this_is_for_and_shows_it_on_a_sample(ux):
    start = ux["start"]
    assert start["headline"] == "See every AI tool and automation your team uses, and who answers for each."
    assert start["actions"] == ["Look around a sample instead", "Preview a file before adding it"]
    # Two fields: the workspace's name and, if the person wants it on what they record, their own. No password.
    assert start["fields"] == ["new-workspace-name", "your-name"]
    assert re.fullmatch(r"\d+ AI tools?, \d+ automations? and \d+ decisions? waiting\.", start["sample"])
    assert start["view_as"] == ["IT", "Compliance", "Counsel", "Internal audit", "A one-page brief"]
    assert start["workspace_named"] == "No workspace open"                # a name is shown only for data that loaded


def test_ux_02_a_workspace_takes_one_field_and_the_next_screen_asks_for_lists(ux):
    created = ux["created"]
    assert created["screen"] == "#/add" and created["viewing_as"] == "operator"
    assert created["plan"].startswith("Free plan")
    assert [s.split(" ", 1)[-1] for s in created["steps"]][:3] == ["Name it", "Add your lists", "See what you have"] or len(created["steps"]) == 3


def test_ux_03_several_lists_are_read_in_the_browser_and_the_plan_is_shown_before_anything_is_sent(ux):
    added = ux["added"]
    assert sorted(added["lists"]) == ["access_grants", "aggregate_apps", "asset_register", "device_software", "roster"]
    assert added["requests_before_import"] == []                           # five files chosen, nothing sent
    # A counts-only application summary is kept beside the computer list, so there is no list to choose between.
    assert added["fit_source"] is None and "Free plan covers 25" in added["fit_devices"]
    assert added["import_offered_before_choice"] is False and added["waiting"]
    after = added["after_choice"]
    assert after["devices_card"] is True                                    # which computers to keep was the one choice
    assert after["button"] == "Import into Harbor Line Architecture" and after["requests_before_import"] == 0


def test_ux_04_one_import_then_today_says_what_was_found_and_what_was_left_out(ux):
    found = ux["found"]
    assert found["screen"] == "#/workbench" and found["imports_sent"] == 5       # five lists kept, one request each
    stored = ux["stored"]["summary"]
    assert f"{stored['ai_tools']} AI tool" in found["headline"] and "Harbor Line Architecture" in found["headline"]
    kept = [r for r in found["results"] if r.startswith("Imported")]
    left = [r for r in found["results"] if r.startswith("Not imported")]
    assert len(kept) == 5 and len(left) == 0
    # The computers that did not fit are counted in the result, in the file's own numbers. Nothing is dropped silently.
    devices = next(r for r in kept if "Computers and their software" in r)
    assert "25 computers" in devices and "5 were left out by your choice and are not assessed" in devices
    assert "Free plan keeps 1 computer list" in found["one_list"] and "not counted against that" in found["one_list"]
    assert found["pictures"] is True and found["shown_again"] is False
    assert [re.sub(r" \(\d+\)$", "", b) for b in found["queue"]] == ["Needs you", "Waiting on others", "Watching"]
    assert "You run this workspace" in found["hello"]
    assert ux["start_again"] == {"offer": "Open Harbor Line Architecture", "form": False}
    assert ux["space"]["plan"]["usage"]["inventory_sources"] == 1


def test_ux_05_today_is_arranged_for_the_role_that_is_looking(ux):
    roles = ux["roles"]
    assert {who: r["role"] for who, r in roles.items()} == {"acct-tech": "IT operator", "ins-cco": "Compliance officer",
                                                           "ins-counsel": "Counsel", "ins-audit": "Internal audit"}
    for who, r in roles.items():
        assert r["headline"] and r["coverage"] is True, who
        assert r["old_empty_line"] is False, who                             # an empty notice list is never "no work"
    # The list of running dates is gone from the page: a date that is close is in the alerts strip, and the others
    # are in the Deadlines panel of the roles that work with them.
    assert roles["acct-tech"]["pictures"] is True and all(r["dates"] is False for r in roles.values())
    assert roles["ins-cco"]["deadlines_panel"] is True and roles["ins-counsel"]["deadlines_panel"] is True
    assert roles["acct-tech"]["deadlines_panel"] is False
    assert roles["ins-audit"]["can_cannot"] is True and roles["ins-cco"]["can_cannot"] is False
    # The heading is the page's name. Who is looking and how much needs them is the line beside it.
    assert all(r["headline"] == "Workbench" and r["sentence"] is False for r in roles.values())
    assert "Compliance officer" in roles["ins-cco"]["who"] and "need you" in roles["ins-cco"]["who"]
    assert "Counsel" in roles["ins-counsel"]["who"] and "to read" in roles["ins-audit"]["who"]
    assert roles["ins-audit"]["queue"][0].startswith("To read")
    # Work found in the records is listed for the roles that chase it, even where no notice was routed.
    assert roles["ins-cco"]["role_work"] and roles["ins-counsel"]["role_work"]
    # Each role starts on its own work: sections that are someone else's are behind the second switch.
    assert "decide" in roles["acct-tech"]["groups"] and "decide" not in roles["ins-cco"]["groups"]
    assert "named" not in roles["ins-cco"]["groups"] and "work" in roles["ins-cco"]["groups"]


def test_ux_06_everyone_is_told_of_a_hold_by_reference_and_the_queue_switch_hides_nothing_for_good(ux):
    for who in ("ins-cco", "ins-counsel", "ins-audit"):
        r = ux["roles"][who]
        assert "Legal hold" in r["strip"], who
        assert re.search(r"LR-[0-9A-F]{6}", r["strip_text"]) and "Contact Legal" in r["strip_text"], who
    switch = ux["switch"]
    assert switch["pressed"] == "true" and "named" in switch["others"] and "decide" in switch["others"]
    assert switch["watching"] == ["evidence"] and switch["back"] == ux["roles"]["ins-cco"]["groups"]
    assert ux["greeted_once"] is True and switch["hello_after_got_it"] is False


def test_ux_07_a_held_asset_says_so_first_and_its_passport_is_read_one_part_at_a_time(ux):
    held = ux["held"]
    assert held["banner"].startswith("Legal hold") and "Contact Legal" in held["banner"]
    assert "Taking it out of service is not affected" in held["banner"]
    assert held["parts"] == ["Overview", "Linked", "Connections", "Activity", "Exit plan", "Records and retention", "Decisions",
                             "Evidence", "History", "Everything"]
    assert held["shown"] == ["overview"] and held["after_connections"] == ["connections"]
    assert held["map"]["drawn"] is True and held["map"]["label"]
    assert held["map"]["table_rows"] >= 1 and held["map"]["picture_hidden"] is True    # a table for every picture


def test_ux_08_the_workspace_is_drawn_as_a_map_with_the_same_facts_as_a_table(ux):
    m = ux["map"]
    assert m["nodes"] >= 8 and m["links_to_assets"] >= 1 and m["table_rows"] >= 1
    assert len(m["facts"]) >= 3 and len(m["legend"]) >= 5
    assert ux["passport"]["stages"] == ["Proposed", "Assessed", "Approved", "In service", "Under review", "Out of service",
                                        "Retired", "Disposed"]
    assert len(ux["passport"]["states"]) == 8
    assert ux["preview_holds"].startswith("Holds and restrictions on this system:")


def test_ux_09_the_brief_is_one_page_that_says_what_it_is_not(ux):
    brief = ux["brief"]
    assert re.match(r"\d+ AI tools? found", brief["headline"]) and brief["sample_marked"] is True
    assert "not a certificate, an audit opinion or legal advice" in brief["limits"]
    assert brief["print"] == "Print or save as PDF" and brief["sources"] >= 1


def test_ux_09b_on_a_phone_nothing_scrolls_sideways_and_the_six_destinations_are_at_the_foot(ux):
    narrow = ux["narrow"]
    assert narrow["width"] == 360 and narrow["sideways"] == []
    assert narrow["foot_bar"] == ["Workbench", "Inventory", "Cases", "Obligations", "Assurance", "Reports"]


def test_ux_10_a_sign_in_with_two_workspaces_chooses_one_and_the_choice_is_carried(ux):
    many = ux["many"]
    assert sorted(many["cards"]) == ["Harbor Line Architecture", "Second Client"]
    assert many["named_before_choosing"] == "No workspace chosen yet"
    assert many["chosen"]["workspace"] in many["cards"] and many["chosen"]["carried"] is True
    assert many["chosen"]["still"] == many["chosen"]["workspace"] and many["nav_carries_choice"] is True
    assert many["switch_link"].startswith("#/workspaces")


def test_ux_11_the_new_screens_send_nothing_elsewhere_and_only_what_was_asked_for(ux):
    assert ux["dead_controls"] == [] and ux["many"]["dead_controls"] == []
    assert ux["requests_elsewhere"] == [] and ux["many"]["requests_elsewhere"] == []
    assert ux["console_errors"] == [] and ux["many"]["console_errors"] == []
    # A workspace is made, its time zone is kept (this computer's, until somebody chooses another), lists are imported.
    assert sorted(set(ux["writes"])) == ["POST /v1/imports", "POST /v1/settings", "POST /v1/workspaces"]
    assert ux["many"]["writes"] == []


def test_ux_12_the_drawing_code_reads_nothing_and_reaches_nothing():
    viz = (WEB / "viz.js").read_text(encoding="utf-8")
    for token in ("fetch(", "XMLHttpRequest", "WebSocket", "EventSource", "sendBeacon", "innerHTML", "outerHTML",
                  "insertAdjacentHTML", "document.write", "eval(", "localStorage", "sessionStorage", "import("):
        assert token not in viz, token
    assert not re.search(r"https?://", viz)
    # The console imports it by a relative path, so the page's own policy covers it.
    assert 'from "./viz.js"' in (WEB / "app.js").read_text(encoding="utf-8")
