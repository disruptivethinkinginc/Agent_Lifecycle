"""Gap package ``setup``: getting lists in, and reading what came of them.

Everything here is synthetic and local. A "schedule" runs when a test asks for what is due, a "connection" reads
a scripted stand-in, and nothing reaches another system.
"""
from __future__ import annotations

import csv
import io
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from deputyguard import accounts, csvio, entitlements
from deputyguard.ext import setup as pkg
from deputyguard.ext import setup_guides

from conftest import NOW, only
from test_dg02 import (CHATGPT, CLAUDE, OP, PEOPLE, W1, W2, W3, asset, asset_id, auth, create, events, imp, installs,
                       ok, person_id, plan, read, register, roster, send, status, today)
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)
from test_dg04 import at, t
from test_dg07 import REGISTRY, collect, connector, enroll, frame, script, signal

APP = Path(__file__).resolve().parents[1]
WEB = APP / "deputyguard" / "web"
WEB_TESTS = APP / "web-tests"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node 20+ is required for the browser-module tests")
FREE = {"managed_devices": 25, "tracked_agents": 5, "inventory_sources": 1, "technicians": 1}


def code(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def products(world, who: str = OP) -> dict[str, dict]:
    return {p["name"]: p for p in read(world, "/v1/products", who)["products"]}


def preview_cli(files: dict[str, str], **options) -> dict:
    """What the browser's own reader makes of a file's text. Runs the console module in Node; no network."""
    result = subprocess.run([NODE, str(WEB_TESTS / "setup-cli.mjs")], input=json.dumps({"files": files, **options}),
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


# -- G-009: where each list comes from ----------------------------------------------------------------------------

def test_g009_every_list_has_steps_for_a_named_product_a_request_to_send_and_a_sample_file(w):
    create(w)
    page = read(w, "/v1/import-guides")
    formats = {f["id"] for f in json.loads((WEB / "formats.json").read_text(encoding="utf-8"))["formats"]}

    assert {g["format"] for g in page["guides"]} == formats == set(csvio.ROW_MODELS)
    assert "not checked against the live product" in page["notice"]
    named = {p["product"] for g in page["guides"] for p in g["products"]}
    assert {"Microsoft 365 admin centre", "Google Workspace admin console", "Microsoft Intune admin centre"} <= named
    for guide in page["guides"]:
        assert guide["who"] and guide["needs"], guide["format"]
        assert guide["products"] and all(len(p["steps"]) >= 2 for p in guide["products"]), guide["format"]
        # A request a person can send as it stands: it is a letter, it asks for a CSV, and nothing sends it.
        assert guide["ask"].startswith("Hello") and "Thank you" in guide["ask"] and len(guide["ask"]) > 120
        assert len(guide["sample"].strip().splitlines()) >= 2
    # A sample sign-in reads the same guides: they are help, not data.
    assert read(w, "/v1/import-guides", "acct-tech")["guides"] == page["guides"]


@needs_node
def test_g009_each_sample_file_is_read_as_the_list_it_is_a_sample_of():
    seen = preview_cli({g["format"]: g["sample"] for g in setup_guides.GUIDES})

    for guide in setup_guides.GUIDES:
        got = seen[guide["format"]]
        assert got["format"] == guide["format"], (guide["format"], got)
        assert got["rows"] >= 1 and got["errors"] == [], (guide["format"], got)


# -- G-010: files with no staff number and no asset key -----------------------------------------------------------

def test_g010_the_same_name_gives_the_same_key_in_the_browser_and_on_the_server():
    assert pkg.name_key("Invoice matcher") == "name-invoice-matcher-a3ae5b"
    assert pkg.name_key("  ANA   Ruiz ") == pkg.name_key("Ana Ruiz") == "name-ana-ruiz-b82a20"
    assert pkg.name_key("日本") == "name-5ffcbe"
    long = pkg.name_key("x" * 300)
    assert len(long) <= 64 and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}", long)


@needs_node
def test_g010_a_staff_list_and_an_asset_list_are_read_without_identifiers_and_never_guessed():
    seen = preview_cli({
        "people": "Name,Department,Last day\nAna Ruiz,Finance,\nBo Lind,Finance,2026-11-30\nAna Ruiz,Tax,\n",
        "systems": "Name,Type,Owner,Purpose\nInvoice matcher,automation,Bo Lind,Matches invoices\n"
                   "Meeting notes,tool,,Writes up calls\n",
        "both": "Name,Status\nSomething,active\n",
    }, peopleByName=True)

    people = seen["people"]
    assert (people["format"], people["derived"]) == ("roster", ["person_id"])
    # Two people with exactly the same name cannot be told apart, so neither is kept and both rows are named.
    assert people["kept"] == [{"person_id": pkg.name_key("Bo Lind"), "name": "Bo Lind", "team": "Finance",
                               "end_date": "2026-11-30"}]
    assert people["errors"] == [{"row": 1, "fields": ["person_id"], "reason": "same_name"},
                                {"row": 3, "fields": ["person_id"], "reason": "same_name"}]
    systems = seen["systems"]
    assert (systems["format"], systems["derived"]) == ("asset_register", ["asset_key"])
    assert systems["kept"][0] == {"asset_key": "name-invoice-matcher-a3ae5b", "name": "Invoice matcher",
                                  "type": "automation", "owner": "Bo Lind", "owner_id": pkg.name_key("Bo Lind"),
                                  "purpose": "Matches invoices"}
    assert "owner_id" not in systems["kept"][1]
    # A file two layouts read equally well is not guessed at: a person says which it is.
    assert seen["both"]["format"] is None and set(seen["both"]["candidates"]) == {"roster", "asset_register"}


def test_g010_people_and_systems_identified_by_name_are_matched_to_each_other(w):
    create(w)
    ok(imp(w, [{"person_id": pkg.name_key("Bo Lind"), "name": "Bo Lind", "team": "Finance"}], W1, "roster", "roster"))
    key = pkg.name_key("Invoice matcher")
    made = ok(register(w, [{"asset_key": key, "name": "Invoice matcher", "type": "automation", "owner": "Bo Lind",
                            "owner_id": pkg.name_key("Bo Lind")}]))

    assert made["counted"] == {"systems": 1}
    card = read(w, f"/v1/assets/{asset_id(w, key)}")
    owner = only(s for s in card["identity"]["owners"] if s["role"] == "business")
    assert (owner["name"], owner["roster_status"]) == ("Bo Lind", "active")


# -- G-011: typing a tool, a person or a leaving date -------------------------------------------------------------

def test_g011_a_tool_a_person_and_a_leaving_date_can_be_typed(w):
    ws = create(w)
    roster(w)
    cy = person_id(w, "P-3")

    made = ok(send(w, "/v1/typed/tools", {"name": "Meeting notes assistant", "type": "tool",
                                          "purpose": "Writes up client calls", "owner_id": cy}))
    card = read(w, f"/v1/assets/{made['asset']['id']}")
    assert made["asset"]["key"] == pkg.name_key("Meeting notes assistant")
    assert only(s for s in card["identity"]["owners"] if s["role"] == "business")["name"] == "Cy Okoro"
    assert "typed in by" in made["says"] and "No source has confirmed it" in made["says"]
    assert code(send(w, "/v1/typed/tools", {"name": "meeting  notes ASSISTANT"})) == (409, "conflict")
    assert send(w, "/v1/typed/tools", {"name": "x", "type": "robot"}).status_code == 400

    person = ok(send(w, "/v1/typed/people", {"name": "Dee Marsh", "team": "Studio"}))["person"]
    listed = {p["person_id"]: p for p in read(w, "/v1/owners")["owners"]}
    assert person["person_id"] == pkg.name_key("Dee Marsh") and listed[person["person_id"]]["display_name"] == "Dee Marsh"
    # Somebody with the same name as a person already listed cannot be told apart from them.
    assert code(send(w, "/v1/typed/people", {"name": "Ana Ruiz"})) == (409, "conflict")

    left = ok(send(w, f"/v1/typed/people/{cy}/leaving", {"end_date": "2027-01-15"}))
    assert (left["person"]["state"], left["person"]["end_date"]) == ("leaving", "2027-01-15")
    assert send(w, f"/v1/typed/people/{cy}/leaving", {"end_date": "15 January"}).status_code == 400
    # What was typed stays apart from what a file says, and each entry names who typed it.
    assert [e.payload["what"] for e in events(w, ws, "typed_entry")] == ["tool", "person", "leaving"]
    assert {e.actor for e in events(w, ws, "typed_entry")} == {OP}
    labels = [s["label"] for s in read(w, "/v1/sources/account")["sources"]]
    assert "Typed in by a person" in labels and "Staff roster" in labels
    # A newer staff list has the last word.
    w.clock.set("2026-12-30T09:00:00Z")
    roster(w, PEOPLE, "2026-12-30T08:00:00Z")
    assert only(p for p in read(w, "/v1/owners")["owners"] if p["person_id"] == "P-3")["end_date"] is None


def test_g011_a_typed_tool_counts_against_the_plan_like_any_other(w):
    create(w)
    assert register(w, [asset(f"A-{n}", f"Automation {n}") for n in range(1, 6)]).status_code == 200

    refused = send(w, "/v1/typed/tools", {"name": "One more"})

    assert refused.status_code == 409 and refused.json()["limit"]["name"] == "tracked_agents"
    assert len(read(w, "/v1/agents", limit=200)["agents"]) == 5


# -- G-012: names beside device codes -----------------------------------------------------------------------------

def test_g012_a_computers_name_and_main_user_sit_beside_its_code(w):
    create(w)
    rows = [
        {"device_id": "D-001", "device_name": "Front desk laptop", "user": "Ana Ruiz", "product": "ChatGPT"},
        {"device_id": "D-001", "device_name": "Front desk laptop", "user": "Ana Ruiz", "product": "Ledger Desktop"},
        {"device_id": "D-002", "user": "Bo Lind", "product": "Claude"},
        {"device_id": "D-003", "product": "ChatGPT"},
    ]
    ok(imp(w, rows))

    devices = {d["device"]: d for d in products(w)[CHATGPT]["installations"]["devices"]}
    assert (devices["D-001"]["name"], devices["D-001"]["user"]) == ("Front desk laptop", "Ana Ruiz")
    assert (devices["D-003"]["name"], devices["D-003"]["user"]) == (None, None)
    uses = read(w, "/v1/people/uses")
    assert [(p["user"], [a["name"] for a in p["apps"]], p["ai_apps"]) for p in uses["people"]] == [
        ("Ana Ruiz", [CHATGPT, "Ledger Desktop"], 1), ("Bo Lind", [CLAUDE], 1)]
    assert uses["people"][0]["computers"] == [{"device": "D-001", "name": "Front desk laptop"}]
    assert uses["computers_without_user"] == 1 and "not matched to the staff list" in uses["says"]
    assert "installed is not the same as used" in uses["says"]


def test_g012_a_file_without_the_name_columns_is_the_same_import_it_always_was(w):
    create(w)
    plain = installs("ChatGPT", [1, 2])
    first = ok(imp(w, plain))
    again = ok(imp(w, plain))

    assert again["status"] == "replayed" and again["run_id"] == first["run_id"]
    assert read(w, "/v1/people/uses")["people"] == []


# -- G-013: what was left out at import stays on record -----------------------------------------------------------

def test_g013_what_an_import_left_out_is_kept_and_said_until_the_whole_list_is_in(w):
    ws = create(w)
    thirty = installs("ChatGPT", range(1, 31)) + installs("Perplexity", [30]) + installs("Claude", [28, 29])
    ok(imp(w, thirty, subset={"devices": [f"D-{n:03d}" for n in range(1, 26)]}))

    page = read(w, "/v1/imports/left-out")
    item = only(page["items"])
    assert (item["in_file"], item["kept"], item["left"], item["measure"]) == (30, 25, 5, "devices")
    assert {a["name"]: a["computers"] for a in item["ai_apps"]} == {CHATGPT: 5, CLAUDE: 2, "Perplexity": 1}
    assert item["says"].startswith("5 computers of the 30 in the latest file were left out because of the plan's "
                                   "limit, and are not assessed.")
    assert item["recorded"]["by"] == OP and item["source"]["label"] == "Device software inventory"
    assert "does not mean clean" in page["says"]
    # It is the server's own record of the request, not a browser's word, and it names no left-out computer.
    kept = json.dumps([e.payload for e in events(w, ws, "import_left_out")])
    assert "D-030" not in kept and "D-026" not in kept
    assert read(w, "/v1/imports/left-out") == page                              # still there on the next read
    assert read(w, "/v1/setup/summary")["left_out"] == page["items"]

    plan(w, ws, "Essentials")
    ok(imp(w, thirty, W2))
    cleared = read(w, "/v1/imports/left-out")
    assert cleared["items"] == [] and cleared["says"] == "Nothing was left out at import."


def test_g013_systems_left_out_of_a_list_are_named(w):
    create(w)
    seven = [asset(f"A-{n}", f"Automation {n}") for n in range(1, 8)]
    assert register(w, seven, subset={"assets": [f"A-{n}" for n in range(1, 6)]}).status_code == 200

    item = only(read(w, "/v1/imports/left-out")["items"])

    assert (item["measure"], item["left"], item["names"]) == ("assets", 2, ["Automation 6", "Automation 7"])
    assert item["says"].startswith("2 systems of the 7 in the latest file were left out")


# -- G-014: an import result in numbers that match the file ------------------------------------------------------

def test_g014_an_import_result_counts_what_the_file_named_never_records_stored(w):
    create(w)
    rows = installs("ChatGPT", range(1, 21)) + installs("Claude", range(1, 11))   # 30 rows, 20 computers

    result = ok(imp(w, rows))

    assert result["counted"] == {"computers": 20, "applications on them": 30}
    assert result["says"] == "Imported 20 computers and 30 applications on them, from a file of 30 rows."
    assert result["accepted"] != 30                                              # the old figure a reader tripped on
    again = ok(imp(w, rows))
    assert again["says"] == ("This file was imported before, so nothing was added. It names 20 computers and 30 "
                             "applications on them.")
    people = ok(imp(w, PEOPLE + [{"person_id": "P-9"}], W1, "roster", "roster"))
    assert people["says"] == ("Imported 3 people, from a file of 4 rows. 1 row could not be read and was not kept.")


def test_g014_one_sentence_covers_the_file_the_workspace_and_what_reported(w):
    create(w)
    thirty = installs("ChatGPT", range(1, 31))
    result = ok(imp(w, thirty, subset={"devices": [f"D-{n:03d}" for n in range(1, 26)]}))

    assert result["says"] == ("Imported 25 computers and 25 applications on them, from a file of 30 rows. The file "
                              "names 30 computers; 5 were left out by your choice and are not assessed.")
    note = today(w)["summary"]["coverage_note"]
    assert note == ("25 of the 30 devices in the latest file are in this workspace, and all 25 reported. The other "
                    "5 were left out when it was imported and are not assessed. Unmanaged devices are not counted.")
    assert "All 25 managed devices reported" not in note


# -- G-017, G-018, G-019: plans -----------------------------------------------------------------------------------

def test_g017_g019_plans_are_compared_by_limits_and_features_and_nothing_is_priced(w):
    create(w)
    ok(imp(w, installs("ChatGPT", [1, 2, 3])))

    page = read(w, "/v1/plans")

    assert [p["edition"] for p in page["plans"]] == list(entitlements.EDITIONS)
    free = page["plans"][0]
    assert free["current"] and page["current"] == "Free" and free["limits"] == FREE == entitlements.LIMITS["Free"]
    assert [p["current"] for p in page["plans"]].count(True) == 1
    assert {f["name"] for f in page["features"]} == set(entitlements.FEATURES)
    assert all(f["says"] and f["from"] in entitlements.EDITIONS for f in page["features"])
    assert all(set(p["includes"]) == set(entitlements.FEATURES) for p in page["plans"])
    assert page["usage"]["managed_devices"] == 3 and len(page["always"]) >= 5
    text = json.dumps(page)
    assert not re.search(r"[$€£]|\bper (month|year|seat|device|user)\b|\bcheckout\b|\bbuy\b|\bsubscribe\b", text, re.I)
    assert "there is no trial" in page["note"] and "Nothing is priced" in page["note"]
    # No route changes a plan, starts a trial or buys anything.
    for path in ("/v1/plans", "/v1/plans/trial", "/v1/plans/upgrade", "/v1/workspace/plan"):
        assert w.client.post(path, json={}, headers=auth(OP)).status_code in (404, 405), path


def test_g018_a_counts_only_application_summary_sits_beside_the_one_computer_list_on_free(w):
    create(w)
    ok(imp(w, installs("ChatGPT", [1, 2, 3])))

    summary = imp(w, [{"product": "ChatGPT", "device_count": 40}, {"product": "Claude", "device_count": 12}], W1,
                  "apps", "aggregate_apps")

    assert summary.status_code == 200 and summary.json()["counted"] == {"applications": 2}
    used = read(w, "/v1/workspace")["plan"]
    assert used["limits"] == FREE and used["usage"]["inventory_sources"] == 1    # the summary is not counted
    assert accounts.INVENTORY_FORMATS == ("device_software",)
    assert {p["name"] for p in read(w, "/v1/products")["products"] if p["ai_capable"]} == {CHATGPT, CLAUDE}
    limit = only(row for row in read(w, "/v1/plans")["limits"] if row["name"] == "inventory_sources")
    assert "is not counted" in limit["says"]


# -- G-028: owners for AI apps ------------------------------------------------------------------------------------

def test_g028_one_person_is_named_as_the_owner_of_several_ai_apps_at_once(w):
    ws = create(w)
    roster(w)
    ok(imp(w, installs("ChatGPT", [1, 2, 3]) + installs("Claude", [1])))
    before = products(w)
    assert before[CHATGPT]["owner"] is None
    assert sorted(a["name"] for a in read(w, "/v1/setup/summary")["ai_apps_without_owner"]) == [CHATGPT, CLAUDE]

    done = ok(send(w, "/v1/products/owners", {"products": [before[CHATGPT]["id"], before[CLAUDE]["id"]],
                                              "owner_id": person_id(w, "P-1")}))

    after = products(w)
    assert done["owner"]["name"] == "Ana Ruiz" and "they have not been asked" in done["says"]
    for name in (CHATGPT, CLAUDE):
        assert (after[name]["owner"]["name"], after[name]["owner"]["state"]) == ("Ana Ruiz", "active")
        assert after[name]["owner"]["recorded"]["by"] == OP
    assert read(w, "/v1/setup/summary")["ai_apps_without_owner"] == []
    rows = {r["name"]: r for r in read(w, "/v1/inventory/everything")["rows"] if r["row"] == "app"}
    assert rows[CHATGPT]["owner"] == {"name": "Ana Ruiz", "state": "active"}
    # Somebody who has left cannot be named, an application must exist, and an owner can be cleared.
    gone = send(w, "/v1/products/owners", {"products": [before[CHATGPT]["id"]], "owner_id": person_id(w, "P-2")})
    assert gone.status_code == 400
    assert send(w, "/v1/products/owners", {"products": ["prd_" + "0" * 20]}).status_code == 404
    ok(send(w, "/v1/products/owners", {"products": [before[CLAUDE]["id"]]}))
    assert products(w)[CLAUDE]["owner"] is None and products(w)[CHATGPT]["owner"]["name"] == "Ana Ruiz"
    assert len(events(w, ws, "product_owner_set")) == 3


# -- G-037, G-038, G-057, G-137: one account of the counts --------------------------------------------------------

def test_g037_one_statement_reconciles_today_the_systems_the_download_and_the_deployments(w):
    page = read(w, "/v1/inventory/everything", "ins-cco")
    counts = page["counts"]
    summary = today(w, "ins-cco")["summary"]
    population = read(w, "/v1/agents", "ins-cco", limit=200)["population"]
    download = list(csv.DictReader(io.StringIO(
        w.client.get("/v1/reports/inventory.csv", headers=auth("ins-cco")).text)))

    assert counts["systems"] == population["systems"] == 17 and counts["deployments"] == population["deployments"]
    assert counts["today"] == {"ai_tools": summary["ai_tools"], "automations": summary["automations"],
                               "agents": summary["agents"], "sum": 18}
    assert counts["download_rows"] == len(download) == page["download"]["rows"]
    assert counts["on_your_list"] + counts["found_not_listed"] == 17
    assert sum(counts["by_kind"].values()) == counts["on_your_list"]
    says = counts["says"]
    assert says["systems"].startswith("17 systems are in this workspace: ")
    assert "The three add to 18, which is not the 17 systems: 1 app is not a system" in says["today"]
    assert says["download"] == ("The inventory download holds 18 rows: 17 systems and 1 AI app. A row is "
                                "one system or one application.")
    assert "one system, counted in two places" in says["deployments"]
    assert {k["kind"] for k in counts["kinds"]} == {"automation", "agent", "tool", "unclassified", "ai_app"}
    assert all(k["says"] for k in counts["kinds"]) and "register" not in counts["statement"].lower()


def test_g038_one_count_of_sources_names_the_one_that_is_not_connected(w):
    page = read(w, "/v1/inventory/everything", "ins-cco")
    cover = read(w, "/v1/agents", "ins-cco", limit=200)["coverage"]
    sources = page["sources"]

    assert (sources["expected"], sources["connected"], sources["current"]) == (12, 11, 11) == (
        cover["boundaries"]["expected"], cover["boundaries"]["connected"], cover["boundaries"]["fresh"])
    twelfth = only(g["boundary"] for g in cover["gaps"] if g["status"] == "not_connected")
    assert sources["not_connected"] == [twelfth]
    assert sources["says"] == f"11 of 12 expected sources connected, all current. Not connected: {twelfth}."
    # The same count wherever it is asked for, and Settings lists the twelfth as a row.
    assert read(w, "/v1/setup/summary", "ins-cco")["sources"] == sources
    account = read(w, "/v1/sources/account", "ins-cco")
    assert account["count"] == sources and len(account["sources"]) == 12
    assert only(r for r in account["sources"] if r["status"] == "not_connected")["label"] == twelfth
    late = read(w, "/v1/inventory/everything", "acct-tech")["sources"]
    assert (late["expected"], late["connected"], late["current"]) == (11, 10, 8) and len(late["not_current"]) == 2
    assert all(label in late["says"] for label in late["not_current"] + late["not_connected"])


def test_g057_the_download_says_what_its_rows_are_and_as_of_when(w):
    page = read(w, "/v1/inventory/everything", "ins-cco")
    text = w.client.get("/v1/reports/inventory.csv", headers=auth("ins-cco")).text
    rows = list(csv.DictReader(io.StringIO(text)))

    assert page["download"]["rows"] == len(rows)
    assert page["download"]["systems"] == sum(1 for r in rows if r["record_type"] == "asset") == 17
    assert page["download"]["applications"] == sum(1 for r in rows if r["record_type"] == "product")
    assert page["download"]["as_of"] == NOW == rows[0]["as_of"]


def test_g137_everything_is_one_list_with_purpose_owner_account_and_reach(w):
    page = read(w, "/v1/inventory/everything", "ins-cco")
    systems = [r for r in page["rows"] if r["row"] == "system"]
    apps = [r for r in page["rows"] if r["row"] == "app"]

    assert len(systems) == 17 and len(apps) == page["counts"]["ai_apps"] == 1
    for row in systems:
        assert set(row["reach"]) == {"inside", "outside", "sensitive"} and isinstance(row["runs_as"], list)
        assert row["kind_says"] and row["listed_says"] in ("On your list", "Found by a source, not listed")
        assert row["ai"]["code"] in pkg.SIGN_ORDER and row["console"] == f"/#/asset/{row['id']}"
    assert any(r["purpose"] for r in systems) and any(r["owner"]["name"] for r in systems)
    assert any(r["reach"]["sensitive"] for r in systems) and any(r["shared_account"] for r in systems)
    assert any(r["runs_as"] for r in systems)
    smb = [r for r in read(w, "/v1/inventory/everything", "acct-tech")["rows"] if r["row"] == "system"]
    assert any(r["reach"]["outside"] for r in smb)
    assert sum(f["count"] for f in page["filters"]) == len(page["rows"])
    reviewed = page["reviewed"]
    assert reviewed["reviewed"] + reviewed["not_reviewed"] == reviewed["of"] == 17
    assert reviewed["reviewed"] == sum(1 for r in systems if r["reviewed"])
    assert apps[0]["listed_says"] == "An app on computers, not a system" and apps[0]["reach"] is None


# -- G-039: the digest beside Today and "What changed" ------------------------------------------------------------

def test_g039_the_digest_says_how_it_fits_with_today_and_what_changed(w):
    ws = create(w)
    plan(w, ws, "Essentials")
    roster(w, at="2026-12-01T08:00:00Z")
    assert register(w, at="2026-12-01T08:00:00Z").status_code == 200
    base = installs("ChatGPT", [1, 2, 3])
    ok(imp(w, base, "2026-12-10T08:00:00Z"))
    ok(imp(w, base + installs("Claude", [3]), "2026-12-18T08:00:00Z"))
    ok(imp(w, base + installs("Perplexity", [4]), "2026-12-26T08:00:00Z"))
    ok(imp(w, base + installs("Perplexity", [4]), "2026-12-27T08:00:00Z"))

    digest = read(w, "/v1/digest/preview")
    page = today(w)

    assert digest["counts"] == {"new": 1, "unresolved": 2, "resolved": 1, "unknown": 1}
    first, second, third = digest["reconciles"]
    assert first == ("This digest counts findings only: 4 open now (1 new, 2 still open, 1 that could not be "
                     "rechecked).")
    assert len(page["waiting_for_evidence"]) == 1 and "1 source that is out of date" in second
    assert "which are not findings and are not counted here" in second
    assert third.startswith("1 finding was open a week ago and is not open now.")
    assert "\"What changed\" lists only what sources reported" in third
    resolved = only(digest["resolved"])
    assert resolved["because"].startswith("Open a week ago and not open now.")
    assert resolved["console"] == f"/#/product/{resolved['subject']['id']}"
    assert "How this fits with the Workbench and What changed" in digest["text"] and first in digest["text"]
    changes = read(w, "/v1/changes")
    assert "What people recorded here" in changes["says"]
    assert "the weekly digest counts 1 finding resolved this week" in changes["says"]


# -- G-074: AI or not, for every system ---------------------------------------------------------------------------

def test_g074_every_system_is_listed_with_a_sign_of_ai_or_that_none_was_seen(w):
    page = read(w, "/v1/ai-or-not", "ins-cco")
    signs = {b["code"]: b["count"] for b in page["bars"]}

    assert page["systems"] == len(page["rows"]) == sum(signs.values()) == 17
    seen = signs["model_called"] + signs["agent_seen"] + signs["could_call"]
    assert seen == 6 and (signs["model_called"], signs["agent_seen"]) == (1, 4)
    assert page["says"].startswith(f"17 systems = 6 with a sign of AI + {signs['listed_ai']} listed as AI with no "
                                   f"sign seen + {signs['no_sign']} with no sign of AI seen.")
    assert "No sign seen is not the same as not AI" in page["says"]
    assert page["ai_apps"] == 1 and "is not in the count above" in page["apps_say"]
    assert page["can_decide"] is False and all(r["decision"] is None for r in page["rows"])
    assert [b["label"] for b in page["bars"]] == [pkg.SIGN_SAYS[c] for c in pkg.SIGN_ORDER]


def test_g074_a_named_person_records_not_ai_with_the_reason(w):
    ws = create(w)
    w.client.post("/v1/account/name", json={"name": "Dana Whitfield"}, headers=auth(OP))
    assert register(w).status_code == 200
    a1 = asset_id(w, "A-1")
    assert read(w, "/v1/ai-or-not")["can_decide"] is True

    done = ok(send(w, f"/v1/assets/{a1}/ai-decision", {"answer": "not_ai", "reason": "A fixed rule. No model."}))

    row = only(r for r in read(w, "/v1/ai-or-not")["rows"] if r["id"] == a1)
    assert done["says"] == "Recorded as Not AI by Dana Whitfield, IT operator. Entered by a person, not verified."
    assert (row["decision"]["answer"], row["decision"]["reason"]) == ("not_ai", "A fixed rule. No model.")
    assert row["decision"]["recorded"]["by_says"] == "Dana Whitfield, IT operator"
    assert row["sign"]["code"] == "no_sign"                                      # the sources' sign is not rewritten
    page = read(w, "/v1/ai-or-not")
    assert page["decided"] == {"ai": 0, "not_ai": 1, "not_sure": 0}
    assert "1 as not AI" in page["people_say"] and "1 has no answer recorded" in page["people_say"]
    assert send(w, f"/v1/assets/{a1}/ai-decision", {"answer": "maybe", "reason": "x"}).status_code == 400
    assert send(w, f"/v1/assets/{a1}/ai-decision", {"answer": "ai"}).status_code == 400    # a reason is required
    ok(send(w, f"/v1/assets/{a1}/ai-decision", {"answer": "ai", "reason": "It calls a model after all."}))
    assert [e.payload["answer"] for e in events(w, ws, "ai_decision")] == ["not_ai", "ai"]  # the first is kept
    assert only(r for r in read(w, "/v1/inventory/everything")["rows"] if r["id"] == a1)["ai_answer"] == "ai"


# -- G-075: the coverage gap as one number ------------------------------------------------------------------------

def test_g075_how_many_systems_are_assessed_is_one_number_and_what_no_source_covers_is_named(w):
    page = read(w, "/v1/coverage/summary", "ins-cco")

    assert page["headline"]["measure"] == "assessed" and page["headline"]["of"] == 17
    assert page["assessed"]["assessed"] + page["assessed"]["not_assessed"] == 17
    # 5 and 12, not 4 and 13: the sample's proposed system (UW-17) is midway through approval, so its rule set is decided (DEMO-2).
    assert page["assessed"]["not_assessed"] == 12
    assert page["headline"]["says"] == ("5 of 17 systems have been assessed against the rule sets in force. 12 are "
                                        "not assessed.")
    for words in ("Personal and unmanaged", "inside software you already buy", "in a browser", "suppliers"):
        assert any(words in line for line in page["no_source_for"]), words
    assert page["not_covered_says"].startswith("No source in this workspace covers: ")
    assert "Nothing here says they are clean" in page["not_covered_says"]
    assert any("expected and not connected" in gap for gap in page["gaps"])
    assert read(w, "/v1/setup/summary", "ins-cco")["coverage"]["headline"] == page["headline"]
    # A reader who may not open the compliance record gets the review count, never a borrowed figure.
    it = read(w, "/v1/coverage/summary", "ins-it")
    assert it["assessed"] is None and it["headline"]["measure"] == "reviewed" and it["headline"]["of"] == 17
    assert it["no_source_for"] == page["no_source_for"]


# -- G-102: a schedule that runs when asked -----------------------------------------------------------------------

@pytest.fixture
def e(w):  # noqa: F811
    """An operator's workspace on Essentials: the lowest plan that may connect a source."""
    w.ws = create(w)
    plan(w, w.ws, "Essentials")
    return w


def schedule(world, key: str = "registry_api") -> dict:
    return only(s for s in read(world, "/v1/schedules")["schedules"] if s["key"] == key)


def test_g102_a_schedule_reads_what_is_due_waits_backs_off_and_stops(e):
    assert schedule(e)["state"] == "not_connected"
    ok(enroll(e, "registry_api"))
    assert schedule(e)["state"] == "off"
    script(e, "registry_api", frame(REGISTRY), *(frame(REGISTRY, 60 * h, missing=[2]) for h in (6, 7, 9, 13, 21)),
           frame(REGISTRY, 60 * 60))

    page = ok(send(e, "/v1/connectors/registry_api/schedule", {"every_hours": 6}))
    assert "Nothing in this build runs by itself" in page["simulation"] and "no incremental update" in page["simulation"]
    assert schedule(e)["state"] == "due"
    ran = ok(send(e, "/v1/schedules/run", {}))
    assert [(r["key"], r["complete"]) for r in ran["ran"]] == [("registry_api", True)]
    assert ran["says"] == "1 connection was read: 1 finished and 0 did not."
    assert connector(e, "registry_api")["last_run"]["complete"] is True
    # Not due again until its interval has passed: asking again reads nothing.
    waiting = schedule(e)
    assert (waiting["state"], waiting["next_due_at"]) == ("waiting", t(360))
    again = ok(send(e, "/v1/schedules/run", {}))
    assert again["ran"] == [] and again["says"] == "Nothing was due." and only(again["waiting"])["state"] == "waiting"

    # A read that does not finish is tried again after 1 hour, then 2, then 4, then 8.
    waits = []
    for minutes in (360, 420, 540, 780, 1260):
        at(e, minutes)
        assert schedule(e)["state"] == "due", minutes
        assert only(ok(send(e, "/v1/schedules/run", {}))["ran"])["complete"] is False
        waits.append((schedule(e)["state"], schedule(e)["failures"], schedule(e)["next_due_at"]))
    assert waits[:4] == [("backing_off", 1, t(420)), ("backing_off", 2, t(540)), ("backing_off", 3, t(780)),
                         ("backing_off", 4, t(1260))]
    # After five in a row it stops, and asking for what is due no longer reads it.
    assert waits[4][:2] == ("stopped", 5) and "Read it once by hand" in schedule(e)["says"]
    at(e, 3600)
    assert ok(send(e, "/v1/schedules/run", {}))["ran"] == []
    # A person reads it by hand; a read that finishes starts the schedule again.
    assert ok(collect(e, "registry_api"))["run"]["complete"] is True
    assert schedule(e)["state"] == "waiting" and schedule(e)["failures"] == 0


def test_g102_a_schedule_needs_a_plan_with_connections_a_real_key_and_a_sane_interval(e):
    assert send(e, "/v1/connectors/nothing/schedule", {"every_hours": 6}).status_code == 404
    assert send(e, "/v1/connectors/scheduler/schedule", {"every_hours": 500}).status_code == 400
    assert send(e, "/v1/connectors/scheduler/schedule", {"every_hours": "six"}).status_code == 400
    plan(e, e.ws, "Free")
    assert code(send(e, "/v1/connectors/scheduler/schedule", {"every_hours": 6})) == (403, "plan_required")
    assert code(send(e, "/v1/schedules/run", {})) == (403, "plan_required")
    assert read(e, "/v1/schedules")["can_manage"] is False
    assert read(e, "/v1/schedules", "acct-tech")["schedules"] == []              # a sample connects nothing


# -- G-103: three more file layouts -------------------------------------------------------------------------------

def test_g103_a_registry_a_scheduler_and_an_agent_platform_export_are_imported(w):
    ws = create(w)
    plan(w, ws, "Essentials")
    roster(w)

    registry = ok(imp(w, [{"asset_key": "M-1", "name": "Claims triage model", "type": "automation", "owner_id": "P-1",
                           "owner": "Ana Ruiz", "purpose": "Sorts new claims", "status": "active", "risk": "high",
                           "approval": "approved", "review_due": "2027-06-30"}], W1, "models", "model_registry"))
    platform = ok(imp(w, [{"asset_key": "agent-7f2", "name": "Client intake assistant", "owner_id": "P-3",
                           "purpose": "Collects details from new clients", "state": "published"}], W1, "platform",
                      "platform_agents"))
    jobs = ok(imp(w, [{"asset_key": "M-1", "job": "job-0412", "job_name": "Nightly claims sort", "state": "enabled",
                       "runs_as": "svc-claims"}], W1, "jobs", "scheduler_jobs"))

    assert registry["counted"] == {"systems": 1} and platform["counted"] == {"systems": 1}
    assert jobs["counted"] == {"systems": 1, "jobs": 1}
    assert all(r["rejected"] == {} and r["complete"] for r in (registry, platform, jobs))
    model = read(w, f"/v1/assets/{asset_id(w, 'M-1')}")
    assert (model["identity"]["name"], model["identity"]["approval"]) == ("Claims triage model", "approved")
    assert only(s for s in model["identity"]["owners"] if s["role"] == "business")["name"] == "Ana Ruiz"
    listed = {s["label"] for s in read(w, "/v1/sources/account")["sources"]}
    assert {"Model or system registry export", "Scheduler export", "Agent platform export"} <= listed
    rows = {r["name"]: r for r in read(w, "/v1/inventory/everything")["rows"]}
    assert rows["Client intake assistant"]["kind"] == "agent" and rows["Client intake assistant"]["listed"]
    # The scheduler export says what could start the model and the account it runs as. It is not a sign that it ran.
    assert rows["Claims triage model"]["runs_as"] == ["svc-claims"]
    deps = read(w, f"/v1/agents/{asset_id(w, 'M-1')}/dependencies")
    assert "job-0412" in json.dumps(deps) and rows["Claims triage model"]["ai"]["code"] == "no_sign"
    # A value the layout does not list is refused by field name, as for every other layout.
    bad = ok(imp(w, [{"asset_key": "M-2", "name": "x", "approval": "rubber-stamped"}], W2, "models", "model_registry"))
    assert [(e["fields"], e["reason"]) for e in bad["row_errors"]] == [(["approval"], "invalid")]


# -- G-105: how each source's data arrived ------------------------------------------------------------------------

def test_g105_each_source_says_how_its_data_arrived_and_its_state_in_words(e):
    e.client.post("/v1/account/name", json={"name": "Dana Whitfield"}, headers=auth(OP))
    roster(e, at=W3)
    ok(imp(e, installs("ChatGPT", [1, 2]), W3, complete=False))
    ok(enroll(e, "registry_api"))
    script(e, "registry_api", frame(REGISTRY))
    ok(collect(e, "registry_api"))

    page = read(e, "/v1/sources/account")
    rows = {r["label"]: r for r in page["sources"]}

    people = rows["Staff roster"]
    assert (people["status_says"], people["arrived"]["how"]) == ("Current", "file")
    assert people["arrived"]["says"] == ("Imported from a file, 1 time. The latest was sent by Dana Whitfield, IT "
                                         "operator.")
    devices = rows["Device software inventory"]
    assert devices["status_says"] == "Latest import incomplete"
    assert devices["reasons"] == [{"code": "declared_incomplete",
                                   "says": "The latest import was marked as not being the whole list."}]
    read_by = only(r for r in page["sources"] if r["arrived"]["how"] == "connection")
    assert "which is connected" in read_by["arrived"]["says"] and "scripted stand-in" in read_by["arrived"]["says"]
    assert "A connection is a separate thing" in page["says"]
    assert page["count"]["expected"] == len(page["sources"]) == 3
    sample = read(e, "/v1/sources/account", "acct-tech")
    assert {r["arrived"]["how"] for r in sample["sources"]} == {"sample", "none"}
    assert all(set(r["status_says"]) and "_" not in r["status_says"] for r in sample["sources"])


# -- G-106: files only, and marks on a system ---------------------------------------------------------------------

def test_g106_files_only_is_a_recorded_setting_that_refuses_every_connection(e):
    e.client.post("/v1/account/name", json={"name": "Tom Akers"}, headers=auth(OP))
    ok(enroll(e, "scheduler"))
    before = read(e, "/v1/data-rules")
    assert before["file_only"]["on"] is False and before["file_only"]["recorded"] is None and before["can_change"]

    ok(send(e, "/v1/settings", {"file_only": "on"}))

    rules = read(e, "/v1/data-rules")
    assert rules["file_only"]["on"] is True
    assert rules["file_only"]["recorded"]["by_says"] == "Tom Akers, IT operator"
    assert rules["file_only"]["says"].startswith("Files only. Every connection is refused")
    assert "still connected and cannot read while this is on" in rules["file_only"]["connected_says"]
    assert code(enroll(e, "registry_api")) == (409, "file_only")
    assert code(collect(e, "scheduler")) == (409, "file_only")
    assert code(send(e, "/v1/connectors/scheduler/schedule", {"every_hours": 6})) == (409, "file_only")
    assert code(send(e, "/v1/schedules/run", {})) == (409, "file_only")
    offers = {c["key"]: c["offers"] for c in read(e, "/v1/connectors")["connectors"]}
    assert offers["scheduler"] == ["disconnect"] and all(o == [] for k, o in offers.items() if k != "scheduler")
    assert "files only" in read(e, "/v1/connectors")["plan_note"]
    assert {s["state"] for s in read(e, "/v1/schedules")["schedules"]} == {"files_only"}
    # Files still come in, and the page says which columns are taken from each and where they are kept.
    assert imp(e, installs("ChatGPT", [1])).status_code == 200
    taken = {f["format"]: f["taken"] for f in rules["fields"]}
    assert set(taken) == set(csvio.ROW_MODELS)
    assert taken["roster"] == sorted(csvio.ROW_MODELS["roster"].model_fields)
    assert "stay in the browser" in rules["fields_say"] and "no model reads it" in rules["stored"]["where"]
    assert send(e, "/v1/settings", {"file_only": "yes"}).status_code == 400
    # Turning it off is recorded too, and connections are offered again.
    ok(send(e, "/v1/settings", {"file_only": "off"}))
    assert [ev.payload["value"] for ev in events(e, e.ws, "setting_set") if ev.subject == "file_only"] == ["on", "off"]
    assert ok(enroll(e, "registry_api"))


def test_g106_a_system_is_marked_sensitive_out_of_scope_or_operational_technology(w):
    ws = create(w)
    assert register(w).status_code == 200
    a1 = asset_id(w, "A-1")
    assert read(w, f"/v1/assets/{a1}/marks")["marks"] == [] and read(w, f"/v1/assets/{a1}/marks")["can_mark"]

    done = ok(send(w, f"/v1/assets/{a1}/marks", {"mark": "operational_technology", "on": "on",
                                                 "reason": "Runs the pump controller."}))
    ok(send(w, f"/v1/assets/{a1}/marks", {"mark": "sensitive", "on": "on", "reason": "Handles payroll."}))

    assert [m["mark"] for m in done["marks"]] == ["operational_technology"]
    marks = read(w, f"/v1/assets/{a1}/marks")["marks"]
    assert [(m["mark"], m["reason"], m["recorded"]["by"]) for m in marks] == [
        ("operational_technology", "Runs the pump controller.", OP), ("sensitive", "Handles payroll.", OP)]
    assert only(r for r in read(w, "/v1/inventory/everything")["rows"] if r["id"] == a1)["marks"] == [
        "operational_technology", "sensitive"]
    assert read(w, "/v1/data-rules")["marks"]["counts"] == {"sensitive": 1, "out_of_scope": 0,
                                                            "operational_technology": 1}
    assert send(w, f"/v1/assets/{a1}/marks", {"mark": "sensitive", "on": "on"}).status_code == 400   # needs a reason
    assert send(w, f"/v1/assets/{a1}/marks", {"mark": "secret", "on": "on", "reason": "x"}).status_code == 400
    ok(send(w, f"/v1/assets/{a1}/marks", {"mark": "sensitive", "on": "off"}))
    assert [m["mark"] for m in read(w, f"/v1/assets/{a1}/marks")["marks"]] == ["operational_technology"]
    assert len(events(w, ws, "asset_mark")) == 3                                 # taking a mark off is recorded too
    assert read(w, f"/v1/assets/{asset_id(w, 'A-2')}/marks")["marks"] == []


# -- G-107: rules for signal data ---------------------------------------------------------------------------------

def test_g107_signals_have_a_retention_rule_a_small_group_rule_and_a_named_team(e):
    ok(enroll(e, "endpoint_signals"))
    script(e, "endpoint_signals", frame([[
        signal("EV-1", "inventory", device="dev-01"), signal("EV-2", "inventory", device="dev-02"),
        signal("EV-3", "inventory", device="dev-03", catalog="old-assistant", bucket=t(-60 * 24 * 40)),
        signal("EV-4", "sdk_dependency", catalog="invoice-script", workload="wl-invoices", team="Finance operations"),
    ]]))
    ok(collect(e, "endpoint_signals"))
    before = read(e, "/v1/ai-use/signals")
    rows = {r["catalog"]: r for r in before["rows"]}
    assert set(rows) == {"ide-assistant", "old-assistant", "invoice-script"}
    assert (rows["ide-assistant"]["devices"], rows["ide-assistant"]["devices_says"]) == (2, "2")
    assert before["rules"]["retention_days"] == 0 and "No retention rule is set" in before["rules"]["says"]
    assert (rows["invoice-script"]["accountable_team"], rows["invoice-script"]["team_basis"]) == (
        "Finance operations", "source")
    assert rows["ide-assistant"]["accountable_team"] is None and before["rules"]["can_name_team"] is True

    ok(send(e, "/v1/settings", {"signal_retention_days": 30, "signal_min_group": 3}))
    e.client.post("/v1/account/name", json={"name": "Marcus Oyelaran"}, headers=auth(OP))
    named = ok(send(e, "/v1/ai-use/signals/team", {"catalog": "ide-assistant", "team": "Studio"}))

    after = read(e, "/v1/ai-use/signals")
    rows = {r["catalog"]: r for r in after["rows"]}
    # The signal older than the rule is left out of the page and counted as left out. Nothing was deleted.
    assert "old-assistant" not in rows and after["rules"]["left_out_by_age"] == 1
    assert "1 signal older than the rule is left out of this page." in after["rules"]["says"]
    assert len(connector(e, "endpoint_signals")["last_run"]) and after["rejected"] == before["rejected"]
    # A count that would point at one or two computers is shown as fewer than the rule's number.
    assert (rows["ide-assistant"]["devices"], rows["ide-assistant"]["devices_says"]) == (None, "fewer than 3")
    # A team a person named is shown as theirs, and never replaces a team the source names.
    assert named["says"] == ("Studio is named as the team that answers for it, by Marcus Oyelaran, IT operator. "
                             "Named by a person, not by the source.")
    assert (rows["ide-assistant"]["accountable_team"], rows["ide-assistant"]["team_basis"]) == ("Studio", "person")
    assert rows["ide-assistant"]["team_named_by"]["by_says"] == "Marcus Oyelaran, IT operator"
    ok(send(e, "/v1/ai-use/signals/team", {"catalog": "invoice-script", "team": "Somebody else"}))
    assert only(r for r in read(e, "/v1/ai-use/signals")["rows"] if r["catalog"] == "invoice-script")[
        "accountable_team"] == "Finance operations"
    assert send(e, "/v1/ai-use/signals/team", {"catalog": "nothing-here", "team": "x"}).status_code == 404
    assert send(e, "/v1/settings", {"signal_retention_days": 3}).status_code == 400
    rules = read(e, "/v1/data-rules")["signals"]
    assert (rules["retention_days"], rules["min_group"]) == (30, 3)
    assert status(e, "/v1/ai-use/signals", "acct-tech")[0] == 200


# -- in a browser -------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def console():
    """The package's screens driven in headless Chrome on loopback: a sample, a new workspace on Free, then the
    same workspace on a plan with connections, whose scripted sources are set here on the server's side."""
    import threading
    import time

    import uvicorn

    from conftest import APP, CHROME, free_port, seeded_world
    from deputyguard import connectors as cx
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
                              f"setup:{name}"], capture_output=True, text=True, timeout=400)
        assert run.returncode == 0, run.stderr[-3000:] or run.stdout[-3000:]
        return json.loads(run.stdout)

    try:
        seen = {"sample": phase("sample"), "operator": phase("operator")}
        ws = next(x for x in world.store.tenant_ids() if "operator" in world.store.members(x))
        seen["events"] = [e.kind for e in world.store.events(ws)]
        accounts.set_plan(world.store, ws, "Essentials", now=world.clock())
        for key, pages in (("registry_api", REGISTRY), ("endpoint_signals", [[
                signal("EV-1", "inventory", device="dev-01"), signal("EV-2", "inventory", device="dev-02"),
                signal("EV-4", "sdk_dependency", catalog="invoice-script", workload="wl-invoices",
                       team="Finance operations")]])):
            cx.load_source(world.store, ws, key, {"spec": cx.SOURCE_SPEC, "connector": key,
                                                  "frames": [frame(pages)]}, at=world.clock())
        seen["paid"] = phase("paid")
        yield seen
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def clean(seen: dict) -> bool:
    return seen["dead_controls"] == [] and seen["console_errors"] == [] and seen["requests_elsewhere"] == []


def test_console_the_inventory_opens_on_everything_with_counts_that_reconcile(console):
    # The next build's inventory package made Everything and "Automations and agents" one table, Systems, with one
    # count, conditions as chips and the counting said once on Coverage. What this test pinned is read there now.
    s = console["sample"]
    assert clean(s), (s["dead_controls"], s["console_errors"])
    e = s["everything"]
    assert e["tabs"][0] == "Systems" and e["rows"] == 5 + 8             # five systems and eight AI apps, one list
    assert e["count"] == "13 rows: 5 systems and 8 AI apps" and e["population"].startswith("5 systems")
    assert "of 11 expected sources connected" in e["coverage"]
    assert any(line.startswith("13 inventory rows: 5 systems and 8 AI apps") for line in e["beside"])
    assert any("An app is not a system" in line for line in e["beside"])
    assert {"Name", "Type", "Stage", "Risk tier", "Owner", "Approval", "Next review", "Open items"} <= set(e["columns"])
    assert {"What it is for", "Runs as", "Can reach", "AI", "Registered"} <= set(e["offered"])
    assert e["measures"] is True and e["write_controls"] == 0           # a sample ticks rows to export them, no more
    assert re.fullmatch(r"\d+ of 13 rows shown", e["outside"]) and e["apps"] == "8 of 13 rows shown"
    # G-057: the download says what its rows are and as of when.
    assert e["download"].startswith("Downloaded 14 rows as of ") and "5 systems, 8 AI apps and 1 other application" in e["download"]
    assert "14 rows" in s["reports"] and "As of" in s["reports"]
    assert s["map"]["narrowed"].endswith("not out of the inventory.") and len(s["map"]["choices"]) == 4
    assert "since each one's first import: 7 changes" in s["changes"]    # G-039: the page says what its count holds


def test_console_every_system_is_ai_or_not_and_coverage_is_one_number(console):
    s = console["sample"]
    ai = s["ai"]
    assert ai["rows"] == 17 and ai["bar"] is True and ai["form"] is False   # a sample cannot record an answer
    assert ai["says"].startswith("17 systems = ") and "no answer recorded" in ai["people"]
    assert ai["heads"][:2] == ["System", "What a source saw"]              # plain words, not workload and signs
    # One sentence about coverage on every screen (INF-3). What is assessed or reviewed is stated on Coverage instead.
    assert s["today"]["coverage"].startswith("10 of 11 expected sources connected, 8 current.")
    assert "Personal and unmanaged computers" in s["today"]["no_source"] and s["today"]["not_included"] is False
    assert "Owner" in s["applications"]["columns"] and "Since the first import" in s["applications"]["columns"]
    assert "No source in this workspace covers" in s["exam"] and "Personal and unmanaged computers" in s["exam"]
    assert "systems" in s["exam"] and "size is not known" in s["exam"]
    assert "main user" in s["people"]["who_uses"].lower()


def test_console_settings_come_in_sections_with_one_count_and_how_data_arrived(console):
    st = console["sample"]["settings"]
    # Plan and Data rules are parts of Settings itself now, beside Access and the log, so they left this inner row.
    assert st["tabs"] == ["Sources", "Connections", "AI-use signals", "Imports"]
    assert st["shown"] == ["sources"] and st["rules_shown"] == ["rules"]
    # G-038: the same sentence about sources on Settings, Inventory and Today.
    # Inventory states coverage in the one sentence the next build gives every screen; its count is the same count.
    assert st["count"] == console["sample"]["today"]["sources"] and st["count"].startswith("10 of 11 expected sources connected, 8 current. Not connected:")
    assert "of 11 expected sources connected" in console["sample"]["everything"]["coverage"]
    assert "The three add to 13, which is not the 5 systems" in console["sample"]["today"]["counts"]      # G-037
    assert all("sample workspace" in text for text in st["arrived"][:3]) and st["raw_codes"] is False
    assert any("Not connected" in text for text in st["states"])
    rules = st["rules"]
    assert rules["file_only"].startswith("Off.") and "stay in the browser" in rules["fields"]
    assert "No retention rule is set" in rules["signals"] and rules["controls"] == 0


def test_console_plans_are_compared_by_features_and_limits_and_carry_no_price(console):
    plans = console["sample"]["plans"]
    assert plans["heads"][0] == "Limit" and any("Free" in h for h in plans["heads"])
    free, wide = next(i for i, h in enumerate(plans["heads"]) if h.startswith("Free")), len(plans["heads"])
    # The Free figures, as the kit fixes them: 25 computers, 5 systems, 1 computer list, 1 person running it.
    assert [plans["limits"][row * wide + free] for row in range(4)] == ["25", "5", "1", "1"]
    assert "No limit" in plans["limits"]
    assert plans["features"] >= 8 and "Nothing is priced" in plans["note"]
    assert not re.search(r"[$€£]|per month|per seat|trial starts|buy now|upgrade now", plans["text"], re.I)
    g = console["sample"]["guides"]
    assert g["lists"] == 8 and "Microsoft 365 admin centre" in g["roster"] and "not checked" in g["roster"]
    assert g["ask"] and g["sample"] and g["copy"]
    groups = console["sample"]["groups"]
    # Groups are conditions now: the old address lands on the table, and an empty one is folded away, not a row.
    assert groups["lands"].startswith("#/inventory/systems") and groups["chips"] >= 20
    assert groups["empty_shown"] == 0 and groups["empty_folded"] >= 1


def test_console_lists_with_no_staff_numbers_or_keys_go_in_and_what_was_left_out_stays_said(console):
    o = console["operator"]
    assert clean(o), (o["dead_controls"], o["console_errors"])
    a = o["added"]
    assert sorted(a["lists"]) == ["aggregate_apps", "device_software", "roster"]    # the fourth file was not recognised
    assert "identified by name" in a["by_name"] and a["one_list_choice"] is False   # G-018: nothing to choose between
    assert a["fit"].startswith("30 computers") and a["compare"] is True and a["import_offered"] is False
    assert "not counted" in a["plan"] and "The system that grants the access" in a["guide"] and "not checked" in a["guide"]
    assert a["asked"][0] == "It is a…" and any("Name" in label for label in a["asked"][1:])
    assert "identified by its name" in a["said"]["by_name"] and "2 owners matched" in a["said"]["owners"]
    assert a["said"]["unknown_left"] is False
    assert a["pick"][0].startswith("Front desk laptop, used by Ana Ruiz") and "D-001" in a["pick"][0]
    assert a["sent_before_import"] == 0
    f = o["found"]
    assert f["imports_sent"] == 4 and all(r.startswith("Imported") for r in f["results"])
    devices = next(r for r in f["results"] if "Computers and their software" in r)
    assert "25 computers" in devices and "names 30 computers; 5 were left out" in devices and "record" not in devices
    assert "5 computers of the 30" in f["not_included"] and "Claude" in f["not_included"]
    assert f["still_said"] == f["not_included"]                           # a standing record, not said once
    assert "1 computer list" in f["one_list"] and "not counted against that" in f["one_list"]
    assert {"import_by", "device_labels", "import_left_out"} <= set(console["events"])


def test_console_owners_answers_marks_and_typed_entries_carry_a_name(console):
    o = console["operator"]
    inv = o["inventory"]
    assert inv["owner"] in ("Ana Ruiz", "Bo Lind", "Cy Okoro") and any(inv["owner"] in cell for cell in inv["app_owners"])
    assert "Owner" in inv["application_columns"]
    # G-043: a name that holds markup is shown as text, flagged, and runs nothing.
    assert inv["unusual"] == {"flagged": 1, "injected": 0, "ran": False}
    assert "Owner:" in o["product"]["owner"] and any("Front desk laptop" in c or "Studio Mac" in c for c in o["product"]["computers"])
    assert any(row.startswith("Ana Ruiz") and "Front desk laptop" in row for row in o["who_uses"])
    assert any("Not AI because It only moves files on a timer" in cell and "Not verified" in cell for cell in o["ai"]["answers"])
    assert "1 as not AI" in o["ai"]["people"]
    assert "Sensitive" in o["mark"] and "Holds client payment details" in o["mark"] and "Marked" in o["mark"]
    t_ = o["typed"]
    assert "Meeting notes bot is on your list, typed in by" in t_["tool"] and "what a person entered" in t_["tool"]
    assert "Sam Okafor was added" in t_["person"] and "Fri 15 Jan 2027" in t_["leaving"]
    assert {"typed_entry", "product_owner_set", "ai_decision", "asset_mark"} <= set(console["events"])


def test_console_files_only_signal_rules_and_the_one_file_page(console):
    o = console["operator"]
    r = o["rules"]
    assert r["before"].startswith("Off.") and "Every connection is refused" in r["on"] and "Turned on" in r["by"]
    assert "Turned off" in r["off"] and "older than 30 days" in r["signals"] and "fewer than 3" in r["signals"]
    assert "A simulation" in r["connections"]["schedules"] and r["connections"]["buttons"] == 0
    assert "names 30 computers and the Free plan covers 25" in o["one_file"]["over_limit"]
    assert o["one_file"]["samples_folder"] is False and o["one_file"]["guide"] is True
    assert o["groups_gate"]["compare"] is True and o["groups_gate"]["controls"] == 0     # a saved view is the paid part
    assert o["groups_gate"]["chips"] >= 20                                              # conditions are on every plan
    assert {"POST /v1/typed/tools", "POST /v1/people/records", "POST /v1/typed/people/{id}/leaving", "POST /v1/products/owners",
            "POST /v1/assets/{id}/ai-decision", "POST /v1/assets/{id}/marks"} <= set(o["writes"])


def test_console_a_read_schedule_runs_when_asked_and_a_person_can_name_a_team(console):
    p = console["paid"]
    assert clean(p), (p["dead_controls"], p["console_errors"])
    assert any("Not connected" in row for row in p["before"])
    assert any(row.startswith("Model registry") and "6 hours" in row and "Due now" in row for row in p["scheduled"])
    assert "1 connection was read: 1 finished" in p["ran"]["said"] and "Nothing in this build runs by itself" in p["ran"]["simulation"]
    assert any(row.startswith("Model registry") and "Not due yet" in row for row in p["ran"]["rows"])
    sig = p["signals"]
    assert "fewer than 3" in " ".join(sig["computers"]) and "30 days" in sig["note"] and sig["form"] is True
    assert any("Studio operations" in cell and "not by the source" in cell for cell in sig["teams"])
    assert any("Read through the connection" in cell for cell in p["arrived"])
    assert any("Imported from a file" in cell for cell in p["arrived"]) and any("Typed in by a person" in cell for cell in p["arrived"])
