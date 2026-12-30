"""Package "consistency" of the next build: one count, one clock, one date format, one name for a person.

INF-1 to INF-8 of the owner's review, with findings F13, F14, F28, F36, F53 and F54. The service's answers are read
over REST. The screens are read in one walk over every sample sign-in and five local ones, and each rule is then
checked against everything a person could read on them. Everything is synthetic and local.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from collections import Counter
from datetime import datetime, timedelta

import pytest

from deputyguard import accounts, regulated_fixture as rf
from deputyguard.domain import parse_timestamp
from deputyguard.ext.setup import coverage_says
from deputyguard.rest import create_app

from conftest import APP, CHROME, NODE, free_port, seeded_world
from test_dg02 import OP, auth, create, ok, read, send, w  # noqa: F401  (w is a fixture)
from test_nb_inventory import ten  # noqa: F401  (a fixture: ten systems in a workspace of one's own)

CCO, IT, TECH = "ins-cco", "ins-it", "acct-tech"
LOCAL = {"operator": None, "compliance": "compliance", "counsel": "legal", "owner": "owner", "board": "board"}

DATE = r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{4}"
ISO_DATE = re.compile(r"\b\d{4}-\d\d-\d\d|\dT\d\d:\d\d")
COVER = re.compile(r"\d+ of \d+ expected sources? connected, (?:none current|all current|\d+ current)|No source is expected yet")


def moment(words: str) -> datetime:
    """A date as the console writes it. A date with no time is read as the start of its day."""
    form = "%a %d %b %Y, %H:%M" if "," in words else "%a %d %b %Y"
    return datetime.strptime(words, form)


# -- the service ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("expected, connected, current, says", [
    (0, 0, 0, "No source is expected yet"),
    (3, 0, 0, "0 of 3 expected sources connected, none current"),
    (1, 1, 1, "1 of 1 expected source connected, all current"),
    (11, 10, 8, "10 of 11 expected sources connected, 8 current"),
    (12, 11, 11, "11 of 12 expected sources connected, all current"),
])
def test_inf3_the_coverage_sentence_never_calls_nothing_current(expected, connected, current, says):
    assert coverage_says(expected, connected, current) == says


@pytest.mark.parametrize("who", [CCO, IT, TECH, "lab-tech", "util-sec"])
def test_inf3_every_answer_gives_the_same_coverage_sentence(w, who):  # noqa: F811
    says = read(w, "/v1/inventory/measures", who)["coverage"]["says"]
    assert COVER.fullmatch(says)
    assert read(w, "/v1/inventory/systems", who)["measures"]["coverage"]["says"] == says
    assert read(w, "/v1/coverage/summary", who)["sources"]["says"].startswith(f"{says}.")
    for module in read(w, "/v1/me/workbench", who)["modules"]:
        if module.get("bar") and "expected source" in module["bar"]["label"]:
            assert module["bar"]["label"] == says


@pytest.mark.parametrize("who", [CCO, IT, TECH])
def test_inf2_reviewed_has_one_meaning_and_one_figure(w, who):  # noqa: F811
    measure = read(w, "/v1/inventory/measures", who)["reviewed"]
    summary = read(w, "/v1/coverage/summary", who)["reviewed"]
    listed = read(w, "/v1/inventory/everything", who)["reviewed"]
    assert (summary["reviewed"], summary["of"]) == (listed["reviewed"], listed["of"]) == (measure["figure"], measure["of"])
    assert "an approval" not in listed["says"]              # an approval is a different measure


def test_inf2_an_approval_moves_approved_and_a_review_moves_reviewed(ten):  # noqa: F811
    def figures():
        measures, summary = read(ten, "/v1/inventory/measures"), read(ten, "/v1/coverage/summary")
        return measures["approved"]["figure"], measures["reviewed"]["figure"], summary["reviewed"]["reviewed"]

    before = figures()
    ok(send(ten, f"/v1/assets/{ten.ids[0]}/approval",
            {"approver": "Cy Okoro", "approved_on": "2026-12-01", "version": "v1", "kept_in": "Ticket 12"}))
    approved = figures()
    for body in ({"path": "owner", "owner_id": ten.ana, "role": "owner"},
                 {"path": "owner/response", "role": "owner", "response": "accept", "note": "Said yes", "next_review": "2027-01-10"}):
        ok(send(ten, f"/v1/assets/{ten.ids[1]}/{body.pop('path')}", body))
    assert (before, approved, figures()) == ((0, 0, 0), (1, 0, 0), (1, 1, 1))


def test_inf1_the_exit_plan_count_says_what_it_counts(w):  # noqa: F811
    beside = {b["key"]: b["figure"] for b in read(w, "/v1/inventory/measures", TECH)["population"]["beside"]}
    bar = next(m["bar"] for m in read(w, "/v1/me/workbench", TECH)["modules"] if m["title"] == "Exit plans")
    assert bar["label"].endswith("systems not retired with a complete exit plan")
    assert bar["of"] == beside["not_retired"] != read(w, "/v1/inventory/measures", TECH)["population"]["figure"]


@pytest.mark.parametrize("who", [CCO, IT, TECH])
def test_inf5_an_item_is_as_old_on_every_answer_and_counts_from_the_as_of_time(w, who):  # noqa: F811
    as_of = parse_timestamp(read(w, "/v1/inventory/measures", who)["as_of"])
    decisions = read(w, "/v1/findings", who)["needs_decision"]
    ages = {f["id"]: f["open_days"] for f in decisions if f["first_seen"]}
    assert ages
    for finding in decisions:
        if finding["first_seen"]:
            assert finding["open_days"] == (as_of - parse_timestamp(finding["first_seen"])).days, finding["title"]
    rows = [r for r in read(w, "/v1/me/workbench", who)["rows"] if r.get("finding") in ages]
    assert rows
    for row in rows:
        # The console words this moment as "Open for N days", counted from the page's as-of time.
        assert (as_of - parse_timestamp(row["since"])).days == ages[row["finding"]], row["ask"]


def test_inf5_the_week_is_counted_by_the_workspace_clock(w):  # noqa: F811
    week = read(w, "/v1/me/desk", TECH)["week"]
    assert week["says"].startswith("In the last 7 days: ") and "computer" not in week["says"]


def test_inf4_a_sample_says_which_zone_it_is_shown_in_and_chooses_none(w):  # noqa: F811
    page = read(w, "/v1/settings", CCO)
    assert page["shown_in"] == "America/New_York" and page["settings"]["time_zone"] is None
    assert read(w, "/v1/settings", TECH)["shown_in"] is None          # it states no zone, so none is guessed
    create(w)
    assert read(w, "/v1/settings", OP)["shown_in"] is None            # nor in a workspace of one's own
    ok(w.client.post("/v1/settings", json={"time_zone": "Europe/London"}, headers=auth(OP)))
    assert read(w, "/v1/settings", OP)["settings"]["time_zone"] == "Europe/London"


# -- every screen ---------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def walked():
    """Every screen of every sample sign-in and of five local roles, as text, in headless Chrome over loopback."""
    import uvicorn

    if not (NODE and CHROME):
        pytest.skip("needs Node 20+ and a local Chrome or Chromium (set DEPUTYGUARD_CHROME to its path)")
    world = seeded_world()
    accounts.seed_operators(world.store)
    ws = accounts.create_workspace(world.store, OP, "Tidewater practice", now=world.clock()).id
    accounts.set_plan(world.store, ws, "Premium", now=world.clock())
    rf.seed_workspace(world.store, ws, world.clock())
    for key, role in LOCAL.items():
        if role:
            accounts.grant(world.store, ws, key, role, actor=OP, now=world.clock())
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(world.store, world.service), host="127.0.0.1", port=port,
                                           log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    try:
        run = subprocess.run([NODE, str(APP / "web-tests" / "browser-check.mjs"), f"http://127.0.0.1:{port}", CHROME,
                              "consistency:everywhere"], capture_output=True, text=True, timeout=1500,
                             env={**os.environ, "CONSISTENCY_LOCAL": json.dumps({key: ws for key in LOCAL}),
                                  "CONSISTENCY_ONLY": ""})
        assert run.returncode == 0, run.stderr[-3000:] or run.stdout[-3000:]
        yield json.loads(run.stdout)
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def pages(walked) -> list[tuple[str, dict]]:
    return [(who, page) for group in ("samples", "local") for who, held in walked[group].items() for page in held]


def place(page: dict) -> str:
    return re.sub(r"_[0-9a-f]{20}", "", page["at"].split("?")[0])


def shown(page: dict) -> list[str]:
    return [*page["lines"], *page["named"], page["as_of"], page["as_of_full"]]


def faults(walked, wrong) -> list[tuple]:
    """Each text a rule finds fault with, once, with the first sign-in and screen it was read on."""
    found: dict[str, tuple] = {}
    for who, page in pages(walked):
        for text in shown(page):
            if wrong(page, text):
                found.setdefault(re.sub(r"\d+", "#", text), (who, place(page), text[:160]))
    return list(found.values())


def test_the_walk_reached_every_sample_role_and_ran_clean(walked):
    assert len(walked["samples"]) >= 21 and set(walked["local"]) == set(LOCAL)
    assert all(len(held) > 25 for held in walked["samples"].values())
    assert walked["console_errors"] == [] and walked["dead_controls"] == [] and walked["requests_elsewhere"] == []
    assert walked["writes"] == []
    assert faults(walked, lambda page, text: re.search(r"is not a function|is not defined|undefined|Cannot read|\[object|NaN", text)) == []


def test_inf4_no_screen_shows_an_iso_date(walked):
    assert faults(walked, lambda page, text: ISO_DATE.search(text)) == []


def test_inf4_a_date_always_has_its_weekday_and_its_year(walked):
    bare = re.compile(r"\b\d{1,2} (?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b(?! \d{4})")
    assert faults(walked, lambda page, text: bare.search(text)) == []


def test_inf4_the_zone_is_named_once_in_the_header(walked):
    for who, page in pages(walked):
        assert re.match(rf"As of {DATE}, \d\d:\d\d (?:[A-Z]{{2,4}}|[A-Z]\w+ time)\b", page["as_of"]), (who, page["as_of"])
    # A message is read away from the page, so its preview names the zone itself.
    after = re.compile(r"\d\d:\d\d(?::\d\d)? (?:UTC|GMT|[ECMP][SD]?T)\b")
    assert faults(walked, lambda page, text: after.search(text) and not text.startswith("As of ")
                  and place(page) != "/settings/notifications") == []


def test_inf5_no_record_is_later_than_the_as_of_time(walked):
    verb = re.compile(rf"\b(?:[Rr]ecorded|[Ss]tored|[Ss]aved|[Oo]pened|[Cc]hosen|[Aa]nswered|[Ss]tated|[Aa]dded|[Ii]mported|"
                      rf"[Ss]hown|[Rr]ead|[Ss]een|[Ss]igned|[Aa]sked|loaded them|[Ll]ast import:?)(?: on| at|:)? ({DATE}(?:, \d\d:\d\d)?)")

    def later(page, text):
        now = moment(re.search(rf"{DATE}, \d\d:\d\d", page["as_of"]).group(0))
        return any(moment(found) > now for found in verb.findall(text))

    assert faults(walked, later) == []
    for who, page in pages(walked):
        now = moment(re.search(rf"{DATE}, \d\d:\d\d", page["as_of"]).group(0))
        for table in page["tables"]:
            for at, head in enumerate(table["heads"]):
                if head not in ("Recorded", "At", "Stored", "Last checked", "Covers up to", "Here since"):
                    continue
                for row in table["rows"]:
                    for found in re.findall(rf"{DATE}(?:, \d\d:\d\d)?", row[at] if at < len(row) else ""):
                        assert moment(found) <= now, (who, place(page), head, row[at])


def test_inf7_no_screen_names_a_person_by_a_key(walked):
    keys = "|".join(sorted(map(re.escape, walked["samples"]), key=len, reverse=True))
    raw = re.compile(rf"\bfixture-\w+|\b(?:{keys})\b|\bby (?:operator|reviewer|fixture)\b(?! )")
    assert faults(walked, lambda page, text: raw.search(text)) == []


def test_inf3_the_header_and_the_page_state_coverage_in_the_same_words(walked):
    stated = Counter()
    for who, page in pages(walked):
        header = COVER.search(page["as_of"])
        if who == "board" and place(page) != "/reports/brief":     # reads the brief and no other count of sources
            assert not any(COVER.search(text) for text in shown(page) if place(page) != "/reports/board")
            continue
        assert header, (who, place(page), page["as_of"])
        for text in shown(page):
            for found in COVER.finditer(text):
                assert found.group(0) == header.group(0), (who, place(page), text)
                stated[place(page)] += 1
            assert not re.search(r"\d+ of \d+ (?:connected )?sources up to date|\d+ sources are expected", text), (who, text)
    for where in ("/workbench", "/inventory/coverage", "/reports", "/settings"):
        assert stated[where], where
        assert all(COVER.search(" ".join(page["lines"])) for who, page in pages(walked)
                   if place(page) == where and who != "board" and page["title"] != "Not available"), where


def test_inf1_inf2_one_population_and_each_measure_has_one_figure(walked):
    said = re.compile(r"(\d+) of (\d+) systems? (approved|reviewed|assessed)\b")
    for group in ("samples", "local"):
        for who, held in walked[group].items():
            figures: dict[str, set] = {}
            for page in held:
                for text in shown(page):
                    assert "been reviewed by a person" not in text and "How much has been looked at" not in text, (who, text)
                    for done, of, measure in said.findall(text):
                        figures.setdefault(measure, set()).add((int(done), int(of)))
            assert all(len(held_) == 1 for held_ in figures.values()), (who, figures)
            assert len({of for held_ in figures.values() for _, of in held_}) <= 1, (who, figures)


def test_inf6_a_deadline_is_stated_once_on_a_page_and_a_met_one_is_not_running(walked):
    looked = 0
    for who, page in pages(walked):
        where = place(page)
        if where not in ("/workbench", "/obligations/deadlines", "/reports/brief", "/reports/board", "/incident/inc"):
            continue
        due = Counter(found for text in page["lines"] for found in re.findall(rf"{DATE}, \d\d:\d\d", text))
        if who == CCO:
            assert due["Wed 30 Dec 2026, 09:30"] == 1, (where, due)
            looked += 1
        if where == "/obligations/deadlines" and who == CCO:
            top = page["lines"][:page["lines"].index("Every date, on one line")]
            assert "in 48 h" in " ".join(top) and "Met" not in top and "2025" not in " ".join(top)
    assert looked >= 5


def test_inf8_the_utc_column_holds_utc(walked):
    page = next(p for p in walked["samples"][CCO] if place(p) == "/incident/inc")
    facts = next(t for t in page["tables"] if "UTC" in t["heads"])
    here, utc = facts["heads"].index("When it happened"), facts["heads"].index("UTC")
    assert facts["rows"]
    for row in facts["rows"]:
        times = [moment(re.search(rf"{DATE}, \d\d:\d\d", row[at]).group(0)) for at in (here, utc)]
        assert times[1] - times[0] == timedelta(hours=5), row         # New York in December


def test_nav9_the_persons_name_is_whole_in_the_header_at_1100_px(walked):
    for who, page in pages(walked):
        assert page["person"] and page["person"]["whole"], (who, page["person"])


def test_the_table_of_parts_stands_on_the_coverage_page_alone(walked):
    held = {place(page) for _, page in pages(walked) for table in page["tables"] if "Stated as" in table["heads"]}
    assert held == {"/inventory/coverage"}
    reports = next(p for p in walked["samples"][CCO] if place(p) == "/reports")
    assert any("See what this workspace covers" in line for line in reports["lines"])
