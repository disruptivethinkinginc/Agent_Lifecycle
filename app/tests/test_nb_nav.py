"""Package "nav" of the next build: the sidebar, the header, the section pages and the role a screen is drawn for.

NAV-1 to NAV-6, NAV-9, NAV-10, UI-1, UI-2, UI-5, PPL-2, QUE-3 and WB-11 of the owner's review, with findings F35,
F48, F49 and F52. Everything is synthetic and local: the samples are read-only, a sign-in is a stand-in and not
authentication, and nothing here reaches another system.
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from pathlib import Path

import pytest

from deputyguard import accounts
from deputyguard.rest import create_app

from conftest import APP, CHROME, NODE, free_port

WEB = Path(__file__).resolve().parents[1] / "deputyguard" / "web"
SIX = ["Workbench", "Inventory", "Cases", "Obligations", "Assurance", "Reports"]
ROLES = ("ins-cco", "ins-it", "ins-sec", "ins-counsel", "ins-audit", "acct-tech", "lab-tech")


# -- the files ------------------------------------------------------------------------------------------------------

def test_the_package_has_a_console_module_and_a_stylesheet_and_both_are_loaded():
    assert (WEB / "ext-nav.js").exists() and (WEB / "ext-nav.css").exists()
    assert 'href="/ui/ext-nav.css"' in (WEB / "index.html").read_text(encoding="utf-8")
    app = (WEB / "app.js").read_text(encoding="utf-8")
    assert 'from "./ext-nav.js"' in app and "extNav" in app


def test_the_shortcut_list_is_gone_from_the_console():
    for path in sorted(WEB.glob("*.js")):
        source = path.read_text(encoding="utf-8")
        assert "Your shortcuts" not in source, path.name
        assert not re.search(r"kit\.shortcuts\b.*(push|=)", source), path.name
        assert not re.search(r"kit\.nav\.(push|splice)", source), path.name
    assert "const SHORTCUTS" not in (WEB / "app.js").read_text(encoding="utf-8")


def test_the_header_is_opaque_and_keeps_to_one_row():
    css = (WEB / "style.css").read_text(encoding="utf-8")
    rule = re.search(r"^\.context \{([^}]*)\}", css, re.M).group(1)
    assert "rgba" not in rule and "flex-wrap: nowrap" in rule and "position: sticky" in rule


def test_nothing_is_kept_in_browser_storage_for_the_way_back():
    for name in ("app.js", "ext-nav.js"):
        source = (WEB / name).read_text(encoding="utf-8")
        for token in ("localStorage", "sessionStorage", "indexedDB", "document.cookie"):
            assert token not in source, (name, token)


# -- in a browser ---------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def seen():
    """The console at 1100 by 700 in headless Chrome, on loopback over a disposable store."""
    import uvicorn

    from test_dg02 import create, op_world, plan
    from test_dg03 import register, roster

    if not (NODE and CHROME):
        pytest.skip("needs Node 20+ and a local Chrome or Chromium (set DEPUTYGUARD_CHROME to its path)")
    world = op_world()
    assert world.client.post("/v1/account/name", json={"name": "Dana Whitfield"},
                             headers={"Authorization": "Bearer local-fixture-operator"}).status_code == 200
    ws = create(world, name="Harbor Line Architecture")
    plan(world, ws, "Professional")
    roster(world)
    assert register(world).status_code == 200
    port = free_port()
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
        for phase in ("structure", "own", "board"):
            if phase == "board":
                accounts.grant(world.store, ws, "board", "board", actor="operator", now=world.clock())
            run = subprocess.run([*script, f"nav:{phase}"], capture_output=True, text=True, timeout=600)
            assert run.returncode == 0, run.stderr[-3000:] or run.stdout[-3000:]
            found[phase] = json.loads(run.stdout)
        found["members"] = dict(world.store.members(ws))
        yield found
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_the_console_runs_clean(seen):
    for phase in ("structure", "own", "board"):
        assert seen[phase]["console_errors"] == [], phase
        assert seen[phase]["dead_controls"] == [], phase
        assert seen[phase]["requests_elsewhere"] == [], phase
    assert seen["structure"]["writes"] == []                     # a sample is read-only


def test_nav_1_six_items_and_settings_in_the_footer_for_every_role(seen):
    for who in ROLES:
        for visit in seen["structure"]["sidebar"][who]:
            assert [item["label"] for item in visit["items"]] == [*SIX, "Settings"], (who, visit["at"])
    side = seen["structure"]["sidebar_text"]
    for gone in ("Your shortcuts", "Groups", "People", "Add information", "Words used here", "Today", "Requests",
                 "Viewing as"):
        assert gone not in side, gone


def test_nav_1_every_older_address_lands_within_the_new_structure(seen):
    moved = seen["structure"]["moved"]
    assert {old: page["path"] for old, page in moved.items()} == {
        "/today": "/workbench", "/requests": "/cases/requests", "/requests/access": "/cases/requests",
        "/requests/service": "/cases/service", "/requests/retirement": "/cases/retirement",
        "/requests/disposal": "/cases/disposal", "/matters": "/cases/holds", "/matters as counsel": "/cases/holds",
        "/offboardings": "/cases/offboarding",
        "/deadlines": "/obligations/deadlines", "/rules": "/obligations/rules",
        "/reports/reviews": "/assurance", "/reports/downloads": "/reports", "/providers": "/assurance/providers",
        "/audit-rooms": "/assurance/rooms", "/releases": "/assurance/releases", "/brief": "/reports/brief",
        "/previews": "/reports/previews", "/trend": "/reports/trend", "/sources": "/settings",
        "/sources/connections": "/settings/connections", "/sources/plan": "/settings/plan",
        "/sources/rules": "/settings/rules", "/people": "/settings/access", "/log": "/settings/log",
        "/notifications": "/settings/notifications", "/words": "/settings/glossary"}
    # Counsel alone reads matters: for anyone else the older address says so, as it did.
    assert [old for old, page in moved.items() if page.get("unavailable")] == ["/matters"]
    assert moved["/matters as counsel"]["h2"] == "Holds and matters"


def test_nav_2_one_name_in_the_sidebar_the_title_the_breadcrumb_and_the_tab(seen):
    sections = seen["structure"]["sections"]
    assert set(sections) == {"Cases", "Obligations", "Assurance", "Reports", "Settings"}
    for label, section in sections.items():
        # The sidebar's label opens a page with that title.
        assert section["first"]["h1"] == label and section["first"]["area"] == label, label
        for page in section["pages"]:
            assert page["h1"] == label and page["h1s"] == 1, page
            assert page["tab"] == page["h2"], page                       # the tab and the heading under it
            assert page["crumbs"] == f"{label} › {page['tab']}", page    # and the breadcrumb
            assert page["title"].startswith(f"{page['tab']} · {label} · "), page
            assert page["area"] == label, page
    tabs = {label: [page["tab"] for page in section["pages"]] for label, section in sections.items()}
    assert tabs["Obligations"] == ["Rule sets", "Deadlines", "Operation rules"]
    assert tabs["Assurance"] == ["Examinations", "Evidence of testing", "Service providers", "Audit rooms",
                                 "Documents handed over"]
    assert tabs["Settings"] == ["Sources and imports", "Access", "Plan", "Data rules", "Notifications", "Log",
                                "Glossary"]
    # Every page of the walk says where it is by the sidebar's own word.
    for who in ROLES:
        for visit in seen["structure"]["sidebar"][who]:
            # A page this role may not read says so under the same sidebar item. It is never shown as empty.
            assert visit["where"]["h1"] in (visit["where"]["area"], "Not available"), (who, visit["at"], visit["where"])
            assert visit["where"]["area"] in (*SIX, "Settings"), (who, visit["at"], visit["where"])


def test_nav_3_reports_holds_outputs_only(seen):
    reports = seen["structure"]["reports"]
    assert reports["tabs"] == ["Downloads", "Brief", "Board copy", "Previews", "Trend"]
    assert reports["it_tabs"] == ["Downloads", "Brief", "Board copy", "Trend"]      # IT may not open a preview
    for link in reports["links"]:
        assert not re.match(r"^/(deadlines|obligations|rules|exam|exception|incident|matters|matter|assurance|cases"
                            r"|requests|retention$)", link), link
    for word in ("Compliance workspace", "Rule sets", "Deadlines", "Exception cases", "Examination"):
        assert word not in reports["text"], word
    assert seen["structure"]["moved"]["/reports/reviews"]["h1"] == "Assurance"


def test_nav_4_the_breadcrumb_and_the_sidebar_show_the_objects_home(seen):
    homes = seen["structure"]["homes"]
    assert homes["incident"]["area"] == "Cases" and homes["incident"]["crumbs"].startswith("Cases › Incidents › ")
    assert homes["exception"]["area"] == "Cases" and homes["exception"]["crumbs"].startswith("Cases › Exception cases › ")
    assert homes["exam"]["area"] == "Assurance" and homes["exam"]["crumbs"].startswith("Assurance › Examinations › ")
    assert homes["asset"]["area"] == "Inventory" and homes["asset"]["crumbs"].startswith("Inventory › ")
    deadlines = seen["structure"]["moved"]["/deadlines"]
    assert deadlines["area"] == "Obligations" and deadlines["crumbs"] == "Obligations › Deadlines"
    for page in homes.values():
        assert "Reports" not in page["crumbs"] and "Requests" not in page["crumbs"], page


def test_nav_5_the_sidebar_never_moves(seen):
    for who in ROLES:
        visits = seen["structure"]["sidebar"][who]
        places = [[(item["label"], item["top"], item["left"], item["href"]) for item in visit["items"]] for visit in visits]
        assert all(place == places[0] for place in places), who
        # Exactly one item is lit, and it is the section the page belongs to.
        for visit in visits:
            assert sum(item["current"] for item in visit["items"]) == 1, (who, visit["at"])
    # While a page loads, the list is never drawn with anything else in it.
    assert seen["structure"]["while_loading"] in ([], ["|".join(SIX)])


def test_nav_6_no_two_sidebar_entries_open_the_same_address(seen):
    for who in ROLES:
        hrefs = [item["href"] for item in seen["structure"]["sidebar"][who][0]["items"]]
        assert len(set(hrefs)) == len(hrefs) == 7, (who, hrefs)
    landing = seen["structure"]["landing"]
    assert landing["ins-sec"]["Cases"] == "/cases/service"            # containment
    assert landing["ins-cco"]["Obligations"] == "/obligations/deadlines"
    assert landing["ins-counsel"]["Cases"] == "/cases/holds"
    assert landing["ins-it"]["Cases"] == "/cases" and landing["ins-audit"]["Assurance"] == "/assurance"
    assert all(item["Workbench"] == "/workbench" and item["Settings"] == "/settings" for item in landing.values())


def test_nav_9_workspace_person_and_role_are_in_the_header_on_every_page(seen):
    s = seen["structure"]
    assert s["window"] == {"width": 1100, "height": 700}
    named = {"ins-cco": ("Tidewater Mutual", "Priya Nair", "Compliance officer"), "ins-it": ("Tidewater Mutual", "Robin Tate", "IT operator")}
    for key, header in {**s["header"], "incident": s["header_on_incident"], "record": s["header_on_record"],
                        "scrolled": s["header_scrolled"]}.items():
        for part in ("workspace", "person", "role"):
            assert header[part]["visible"] and header[part]["text"], (key, part)
        who = key.split(" ")[0]
        if who in named:
            assert header["workspace"]["text"].startswith(named[who][0]) and header["person"]["text"].startswith(named[who][1]), key
            assert header["role"]["text"].startswith(named[who][2]), key
    assert s["header_scrolled"]["y"] > 300 and s["header_scrolled"]["top"] == 0


def test_nav_9_switching_workspace_keeps_the_role_or_says_which(seen):
    rows = seen["structure"]["switcher"]
    here = [row for row in rows if row["open"]]
    assert len(here) == 1 and "Tidewater Mutual" in here[0]["text"] and "as=ins-cco" in here[0]["href"]
    assert "Compliance officer" in here[0]["text"]
    # Every other workspace says in which role it would be read, before it is chosen.
    for row in rows:
        assert re.search(r"(you are|opens as) [A-Z]", row["text"]), row
    assert "plan" in seen["structure"]["plan_line"]


def test_ui_1_the_header_stays_on_one_row_and_a_long_breadcrumb_is_cut_in_the_middle(seen):
    s = seen["structure"]
    for key, header in {**s["header"], "incident": s["header_on_incident"], "record": s["header_on_record"]}.items():
        assert header["rows"] == 1 and header["height"] <= 60 and header["fits"] and not header["sideways"], (key, header)
        assert header["crumbs"]["height"] <= 34 and header["crumbs"]["fits"], (key, header["crumbs"])
    cut = s["crumbs_cut"]
    assert cut["height"] <= 34 and cut["fits"]
    assert "…" in cut["here"] and not cut["here"].endswith("…") and not cut["here"].startswith("…")
    assert cut["here"][:6] == cut["full"][:6] and cut["here"][-6:] == cut["full"][-6:] and len(cut["here"]) < len(cut["full"])
    assert cut["h1"] in cut["full"] and cut["text"].startswith("Cases") and not cut["sideways"]    # the whole name stays in the tooltip and on the page


def test_ui_1_at_a_phones_width_nothing_runs_off_the_side_and_the_foot_bar_holds_the_six(seen):
    narrow = seen["structure"]["narrow"]
    assert not narrow["sideways"] and narrow["foot"] == SIX and narrow["foot_fits"], narrow
    assert narrow["workspace"].startswith("Tidewater Mutual") and narrow["role"] == "Compliance officer"


def test_ui_2_the_header_is_opaque_and_popovers_close_on_scroll_or_a_press_outside(seen):
    s = seen["structure"]
    colour = s["header_scrolled"]["background"]
    assert colour.startswith("rgb(") and s["header_scrolled"]["position"] == "sticky" and s["under_header"]
    assert s["popovers"] == {"notice_opened": True, "notice_after_scroll": False, "notice_reopened": True,
                             "notice_after_outside_click": False,
                             "as_opened": True, "as_inside_window": True, "as_after_scroll": False,
                             "switcher_opened": True, "switcher_after_outside_click": False}


def test_ui_5_a_plan_gated_feature_is_the_same_in_the_sidebar_and_by_address(seen):
    free, paid = seen["structure"]["plans"]["lab-tech"], seen["structure"]["plans"]["acct-tech"]
    assert free["nav"] == paid["nav"] == [*SIX, "Settings"]            # no plan adds or removes an item
    # Groups became the conditions above the Systems table, on every plan. What a plan leaves out is saving a view,
    # and the note that says so is the same from the sidebar as from the older Groups address.
    for plan in (free, paid):
        assert plan["path"] == "/inventory/systems" and plan["area"] == "Inventory" and plan["h1"] == "Inventory"
        assert (plan["gate"], plan["words"]) == (plan["by_sidebar"]["gate"], plan["by_sidebar"]["words"])
        assert plan["by_sidebar"]["path"] in ("/inventory", "/inventory/systems")
    # A sample saves nothing on any plan, so neither sample is told about a plan. The note itself, in a workspace on
    # the Free plan, is checked from both addresses in test_ux and test_gap_setup.
    assert not free["gate"] and not paid["gate"]


def test_ppl_2_members_roles_and_the_log_live_under_settings(seen):
    s = seen["structure"]
    assert s["access"]["path"] == "/settings/access" and s["access"]["h1"] == "Settings" and s["access"]["h2"] == "Access"
    assert s["kept"]["people_members"] >= 5
    assert s["glossary"]["path"] == "/settings/glossary" and s["glossary"]["h2"] == "Glossary"
    assert "Log" in s["access"]["tabs"] and "Access" in s["access"]["tabs"]
    assert seen["own"]["access"] == {"h1": "Settings", "tab": "Access", "sidebar": [*SIX, "Settings"]}


def test_que_3_one_index_of_cases_with_a_type_filter_and_a_new_case_button(seen):
    cases = seen["structure"]["cases"]
    assert {"Incident", "Exception case"} <= set(cases["all"]["types"]) and cases["all"]["new_case"]
    assert cases["all"]["options"][0] == "All cases" and cases["all"]["chosen"] == "All cases"
    assert {"Requests", "Incidents", "Exception cases", "Out of service", "Retirement", "Disposal",
            "Person offboarding"} <= set(cases["all"]["options"])
    assert cases["incidents"]["types"] == ["Incident"] and 0 < cases["incidents"]["rows"] < cases["all"]["rows"]
    assert cases["incidents_page"]["crumbs"] == "Cases › Incidents" and cases["incidents_page"]["h1"] == "Cases"
    # DEMO-1: a sample names the kinds this role starts, and each leads to its form, which is shut there.
    assert "Record an incident" in cases["sample_new"]
    # Restrictions before aggregation: counsel reads matters, IT learns of none from the index.
    assert "Hold or matter" in cases["counsel"]["types"] and "Holds and matters" in cases["counsel"]["options"]
    assert "Hold or matter" not in cases["it"]["types"] and "Holds and matters" not in cases["it"]["options"]
    assert "M-0001" not in cases["it_text"]
    assert cases["it_holds"]["h1"] == "Not available"


def test_que_3_a_case_is_started_from_the_index(seen):
    cases = seen["own"]["cases"]
    assert cases["h1"] == "Cases"
    assert "Take a system out of service" in cases["kinds"] and "Retire a system" in cases["kinds"]
    assert cases["systems"] >= 2 and cases["will"]
    assert cases["started"]["path"] == "/quarantine/new/{id}" and cases["started"]["area"] == "Cases"
    assert cases["started"]["crumbs"].startswith("Cases › Out of service › ")
    # Starting a case records nothing by itself: the two people added and the one name typed are all that was sent.
    assert seen["own"]["writes"] == ["POST /v1/people", "POST /v1/people", "POST /v1/account/name"]


def test_wb_11_a_member_opens_in_the_role_they_hold_in_that_workspace(seen):
    own = seen["own"]
    assert own["before"]["title"] == "Not added to a workspace yet"
    assert own["operator"] == {"name": "Dana Whitfield", "role": "IT operator", "workspace": "Harbor Line Architecture"}
    assert seen["members"]["owner"] == "owner" and seen["members"]["compliance"] == "compliance"
    for who, role in (("owner", "Business owner"), ("compliance", "Compliance officer")):
        member = own["members"][who]
        assert member["listed"], who                                   # the list of this workspace's people offers them
        assert member["role"] == role and member["workspace"] == "Harbor Line Architecture", member
        assert member["name"] and member["name"] != "No name given" and "IT operator" not in member["name"], member
        assert "IT operator" not in (member["hello"] or ""), member
        assert member["sidebar"] == SIX
    assert own["members"]["owner_plain"]["role"] == "Business owner"


def test_wb_11_a_stand_in_with_no_name_says_what_it_is_called_from_the_header(seen):
    naming = seen["own"]["naming"]
    assert naming["offered"] and naming["before"] == "Local business owner"
    after = naming["after"]
    assert after["name"] == "Morgan Ellery" and after["role"] == "Business owner" and not after["offered_again"]
    assert after["listed"].startswith("ME") and "Morgan Ellery" in after["listed"] and "Business owner" in after["listed"]


def test_nav_10_back_restores_the_scroll_position_and_what_was_opened(seen):
    back = seen["own"]["back"]
    assert back["before"] == {"y": 260, "open": True} and back["away"] == 0
    assert back["after"]["open"] and abs(back["after"]["y"] - 260) <= 2, back
    assert back["fresh"] == {"y": 0, "open": False}                    # a new visit starts at the top


def test_a_board_reader_still_holds_the_brief_and_nothing_else(seen):
    board = seen["board"]
    assert board["path"] == "/reports/brief" and board["asked_for_cases"] == "/reports/brief"
    assert board["sidebar"] == ["Brief", "Trend"] and board["tabs"] == []
    assert board["who"]["role"] == "Board or committee reader"
