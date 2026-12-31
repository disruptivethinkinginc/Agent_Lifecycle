"""Package "copy" of the next build: one opening sentence, one word for one thing, and refusals beside their field.

CPY-1 to CPY-4 and UI-3 of the owner's review, with findings F15, F18, F26, F28, F43 and F50. One walk opens every
screen of every sample sign-in, of the local roles in a filled workspace, of an empty workspace and of a practice copy,
at 1100 by 700. Each rule is then held against everything a person could read there. Everything is synthetic and local.
"""
from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import threading
import time
from contextlib import contextmanager

import pytest

from deputyguard import accounts, regulated_fixture as rf
from deputyguard.authz import ROLE_TITLES
from deputyguard.rest import create_app

from conftest import APP, CHROME, NODE, free_port, seeded_world
from test_dg02 import OP, auth, create, ok, read, send, w  # noqa: F401  (w is a fixture)
from test_nb_inventory import ten  # noqa: F401  (a fixture: ten systems in a workspace of one's own)

CCO, IT, TECH = "ins-cco", "ins-it", "acct-tech"
LOCAL = {"operator": None, "compliance": "compliance", "counsel": "legal", "owner": "owner", "reviewer": "reviewer", "board": "board"}
SENTENCE = re.compile(r"[.?!](?=\s|$)")


# -- the browser -----------------------------------------------------------------------------------------------------

@contextmanager
def served():
    """The samples, a filled workspace with local roles, an empty workspace and a practice copy, over loopback."""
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
    empty = accounts.create_workspace(world.store, "operator-2", "Harbor Street Bakery", now=world.clock()).id
    app = create_app(world.store, world.service)
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    try:
        import httpx
        copy = httpx.post(f"http://127.0.0.1:{port}/v1/practice", json={}, headers={"x-deputyguard-as": IT} | auth(IT), timeout=30).json()
        yield port, {"ws": ws, "empty": empty, "copy": copy}
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def drive(port: int, phase: str, **env) -> dict:
    run = subprocess.run([NODE, str(APP / "web-tests" / "browser-check.mjs"), f"http://127.0.0.1:{port}", CHROME, f"copy:{phase}"],
                         capture_output=True, text=True, timeout=1800, env={**os.environ, **env})
    assert run.returncode == 0, run.stderr[-3000:] or run.stdout[-3000:]
    return json.loads(run.stdout)


@pytest.fixture(scope="module")
def world():
    with served() as (port, at):
        yield port, at


@pytest.fixture(scope="module")
def walked(world):
    port, at = world
    seats = {s["role"]: s["key"] for s in at["copy"]["seats"]}
    local = {key: {"as": key, "ws": at["ws"]} for key in LOCAL}
    local["empty"] = {"as": "operator-2", "ws": at["empty"]}
    for role in ("technician", "compliance", "legal"):
        local[f"copy-{role}"] = {"as": seats[role], "ws": at["copy"]["id"], "by": IT}
    return drive(port, "everywhere", COPY_LOCAL=json.dumps(local), COPY_ONLY="")


def pages(walked) -> list[tuple[str, dict]]:
    return [(who, page) for group in ("samples", "local") for who, held in walked[group].items() for page in held]


def place(page: dict) -> str:
    return re.sub(r"_[0-9a-f]{20}", "", page["at"].split("?")[0])


def read_there(page: dict) -> list[str]:
    return [*page["lines"], *page["named"], *(page["about"] or [])]


def faults(walked, wrong, texts=read_there) -> list[tuple]:
    """Each text a rule finds fault with, once, with the first sign-in and screen it was read on."""
    found: dict[str, tuple] = {}
    for who, page in pages(walked):
        for text in texts(page):
            if wrong(text):
                found.setdefault(re.sub(r"\d+", "#", text), (who, place(page), text[:200]))
    return list(found.values())


def test_the_walk_reached_every_role_an_empty_workspace_and_a_practice_copy(walked):
    assert len(walked["samples"]) >= 21
    assert {*LOCAL, "empty", "copy-technician", "copy-compliance", "copy-legal"} == set(walked["local"])
    assert all(len(held) > 25 for held in walked["samples"].values())
    assert walked["console_errors"] == [] and walked["requests_elsewhere"] == [] and walked["dead_controls"] == []


# -- CPY-1: one sentence, and one panel for the rest -----------------------------------------------------------------

def test_cpy1_no_page_opens_with_more_than_one_sentence_or_two_lines(walked):
    wrong = {}
    for who, page in pages(walked):
        said = sum(len(SENTENCE.findall(p["text"])) or 1 for p in page["intro"])
        if said > 1 or sum(p["lines"] for p in page["intro"]) > 2:
            wrong.setdefault(place(page), (who, [p["text"] for p in page["intro"]]))
    assert wrong == {}


def test_cpy1_a_page_has_one_panel_at_most_and_a_button_that_opens_it(walked):
    for who, page in pages(walked):
        assert page["about_boxes"] <= 1 and page["loose"] == 0, (who, place(page))
        assert page["about_open"] == bool(page["about"]), (who, place(page), page["about"])


# Where each limit that used to open a page or a card can be read now. A phrase of it is enough to find it.
MOVED = [
    (CCO, "/inventory/map", "Something missing from it has not been shown to be absent."),
    (CCO, "/inventory/aiuse", "No script, prompt or response is held here."),
    (CCO, "/inventory/contracts", "Recording one stops nothing"),
    (CCO, "/inventory/changes", "What was already there is not listed."),
    (CCO, "/assurance", "Counts only. No rate, score or conclusion is given"),
    (CCO, "/reports", "Not produced here. A disposal certificate as a file"),
    (CCO, "/reports", "Nothing here deletes anything or certifies that anything is gone."),
    (CCO, "/exam/exm", "It is not a count of the book of business."),
    (CCO, "/settings/signals", "No script, prompt or response is held, and none of this is an agent or a violation by itself."),
    (CCO, "/settings/notifications", "A destination is an identifier a provider issued, never a display name"),
    (CCO, "/settings/connections", "Each one needs separate permission first"),
    (CCO, "/decision/dcn", "Nothing is filled in where the record is silent."),
    (IT, "/workbench", "Marking a notice as seen does not do the work."),
    ("operator", "/cases/requests", "Only a source's own listing shows what is in place, and listed is not the same as used."),
    (IT, "/destruction/new/agt", "A clearance, a request, a date passing and a person's own word never count."),
    ("counsel", "/matter/mtr", "What each custodian's system reported is recorded beside its hold."),
]
# What must be read on the page itself, never only in its panel.
STAYS = [
    (IT, "/retirement/new/agt", "A request, an acknowledgment and a person's own word never count."),
    (IT, "/quarantine/new/agt", "Opening this preview records nothing and changes nothing. Simulation. DeputyGuard changed nothing in any other system"),
    (IT, "/retirement/new/agt", "Opening this preview records nothing and changes nothing. Simulation. DeputyGuard changed nothing in any other system"),
    (IT, "/destruction/new/agt", "Opening this preview records nothing and changes nothing. Simulation."),
    ("operator", "/cases/service", "Simulation. DeputyGuard changed nothing in any other system"),
    ("operator", "/requests/new", "A draft asks nobody for anything and changes no access."),
    ("counsel", "/matter/mtr", "DeputyGuard preserves nothing itself and cannot stop deletion in another system."),
    ("counsel", "/assurance/releases", "DeputyGuard sent nothing and filed nothing"),
    (CCO, "/assurance/providers", "Entered by Priya Nair (sample person), Compliance officer, not verified"),
    (CCO, "/assurance/rooms", "A sign-in is still a local stand-in here, not authentication."),
    (CCO, "/settings/notifications", "Simulated: DeputyGuard sends nothing."),
    (CCO, "/settings/connections", "Nothing is queried anywhere else, and no connector changes anything."),
    (CCO, "/settings/connections", "No named customer integration is enabled."),
    (CCO, "/settings/signals", "A device or a workload that sent nothing is unknown, not zero and not clean."),
    (CCO, "/settings/access", "There is no password. A sign-in is a stand-in a person picks"),
    (CCO, "/reports/trend", "Earlier periods in a sample are invented"),
    (CCO, "/inventory/aiuse", "No sign seen is not the same as not AI"),
    (CCO, "/exam/exm", "A part that is not assessed is not part of this examination and is never counted as clear."),
    (CCO, "/exam/exm", "DeputyGuard sends nothing and holds no document"),
    (CCO, "/product/prd", "Installed is not the same as used"),
    (CCO, "/obligations/deadlines", "DeputyGuard notifies nobody outside the company and files nothing"),
    (IT, "/workbench", "Preservation required. Contact Legal."),
    (IT, "/workbench", "Nothing of it may be handed off for disposal."),
    (TECH, "/workbench", "Not connected: Personal and unmanaged devices."),
    (TECH, "/asset/agt", "Part of this is the last known state from a source that is out of date."),
    ("counsel", "/obligations", "It is not legal advice"),
]


def held_at(walked, who: str, where: str) -> list[dict]:
    held = {**walked["samples"], **walked["local"]}[who]
    found = [page for page in held if place(page) == where]
    assert found, (who, where, sorted({place(p) for p in held}))
    return found


@pytest.mark.parametrize("who, where, phrase", MOVED)
def test_cpy1_a_limit_that_moved_is_read_in_the_panel(walked, who, where, phrase):
    assert any(phrase in line for page in held_at(walked, who, where) for line in page["about"] or []), (who, where)


@pytest.mark.parametrize("who, where, phrase", STAYS)
def test_cpy1_what_bears_on_safety_is_read_on_the_page_itself(walked, who, where, phrase):
    assert any(phrase in line for page in held_at(walked, who, where) for line in page["lines"]), (who, where)


def test_cpy1_the_panel_opens_and_closes_in_every_way_and_prints_whole(world):
    port, _ = world
    seen = drive(port, "panel")
    assert seen["console_errors"] == [] and seen["requests_elsewhere"] == []
    assert seen["shut"]["there"] and not seen["shut"]["open"] and seen["shut"]["says"] == "false"
    assert seen["by_key"]["open"] and seen["by_key"]["says"] == "true" and seen["by_key"]["inside"] and seen["by_key"]["fits"]
    assert not seen["after_escape"]["open"] and seen["after_escape"]["back"]
    assert seen["pressed"]["open"] and not seen["after_outside"]["open"] and not seen["after_scroll"]["open"]
    assert seen["printed"]["shown"] and not seen["printed"]["cut"] and seen["printed"]["where"] == "static"
    assert seen["narrow"]["open"] and seen["narrow"]["fits"]
    assert len(seen["rows"]) > 2
    for row in seen["rows"]:
        assert row["title"] and row["wide"] > 60 and not row["overlaps"] and row["above"] and row["seen"], row


# -- CPY-2 and CPY-3: one word for one thing, and no build notes -----------------------------------------------------

BUILD = re.compile(r"(?i)\bthis build\b|\b(?:later|next|this) slice\b|\bDG-?0\d|not yet applied|\w\.(?:py|mjs|js|json)\b|\bfixtures?\b|prototype|"
                   r"not (?:yet )?(?:built|implemented)|placeholder|\broad ?map\b|\bscripted\b|coming soon|\bTODO\b")
NOUN = re.compile(r"\bReviewer\b|[Bb]ackup owner|[Uu]nreviewed|on your (?:systems )?list\b|Exit contract|exit contract|[Ss]end for review|"
                  r"[Aa]ccess review\b|[Rr]eview case|\bToday page\b|[Ss]aved groups?\b|Not assessed: no source connected|Not assessed, by choice")
# A list's own column headings are what other products call them, and are told as they are.
HEADINGS = re.compile(r"^(?:[a-z][a-z ]+, )+[a-z][a-z ]+$|^group, |business unit")
DOUBLED = re.compile(r"\b([A-Za-z]{3,}) \1\b|(?<!\.)\.\.(?!\.)|\.\s+and [A-Z]|approval approved|\s,\s")
SPOKEN = re.compile(r"^ ?Proposed: ")             # a row of stages read out: its words repeat because its states do


def test_cpy3_no_screen_speaks_of_how_the_product_is_built(walked):
    assert faults(walked, BUILD.search) == []


def test_cpy2_no_screen_uses_a_word_the_vocabulary_dropped(walked):
    assert faults(walked, lambda text: NOUN.search(text) and not HEADINGS.search(text)) == []


def test_cpy2_no_screen_doubles_a_word_or_a_stop(walked):
    assert faults(walked, lambda text: DOUBLED.search(text) and not SPOKEN.search(text)) == []


def test_cpy2_no_screen_shows_a_name_only_the_service_uses(walked):
    # A record's own identifier and an address are what they are; every other joined-up name is the service's.
    key = re.compile(r"(?<![\w/.-])(?!(?:[a-z]{2,4}_[0-9a-f]{20})\b)[a-z]+(?:_[a-z0-9]+)+\b")
    assert faults(walked, lambda text: key.search(re.sub(r"https?://\S+|\w+_[0-9a-f]{20}", "", text))) == []


def test_cpy2_a_role_has_one_name_in_the_header_the_bar_and_members(walked):
    assert ROLE_TITLES["reviewer"] == "Approver"
    said = [line for page in held_at(walked, "operator", "/settings/access") for line in page["lines"]]
    assert "Approver" in said and "Reviewer" not in said
    assert any("Approver" in line for page in held_at(walked, "reviewer", "/workbench") for line in page["lines"])


def test_cpy2_the_glossary_is_short_and_every_term_in_it_is_used(walked):
    page = held_at(walked, CCO, "/settings/glossary")[0]
    terms = page["glossary"]
    assert 20 <= len(terms) <= 40 and len({t.casefold() for t in terms}) == len(terms)
    elsewhere = " ".join(line for who, p in pages(walked) if place(p) != "/settings/glossary" for line in read_there(p)).casefold()
    assert [t for t in terms if not re.search(rf"\b{re.escape(t.split(' (')[0].casefold())}", elsewhere)] == []


def test_f18_a_status_is_said_once(walked):
    for who, page in pages(walked):
        for text in page["lines"]:
            assert "tored on this computer" not in text or place(page) in ("/settings", "/settings/rules"), (who, place(page), text)
        if place(page) == "/exception/exc":
            assert not any(line.startswith("Open. ") for line in page["lines"]), who


def test_f26_the_accounting_sample_has_lines_of_business_and_teams_nobody_is_said_to_have_entered(w):  # noqa: F811
    rows = {r["name"]: r for r in read(w, "/v1/inventory/systems", TECH)["rows"] if r["row"] == "system"}
    assert len(rows) == 5
    for name, row in rows.items():
        assert row["line"]["name"] and row["team"]["name"], name
        assert row["line"]["basis"] == row["team"]["basis"] == "From the systems list", name
    assert len({row["line"]["name"] for row in rows.values()}) >= 3
    assert len({row["team"]["name"] for row in rows.values()}) >= 2


# -- the stages and the header ---------------------------------------------------------------------------------------

EIGHT = ["Proposed", "Assessed", "Approved", "In service", "Under review", "Out of service", "Retired", "Disposed"]


def test_every_row_of_stages_is_the_same_eight(walked):
    drawn = {place(page) for _, page in pages(walked) for row in page["stages"] if row == EIGHT}
    others = [(who, place(page), row) for who, page in pages(walked) for row in page["stages"] if row != EIGHT and "Retired" in row]
    assert others == [] and {"/asset/agt", "/retirement/ret"} <= drawn


def test_the_headers_coverage_sentence_takes_two_lines_at_most(walked):
    assert [(who, place(page), page["cover_lines"]) for who, page in pages(walked) if page["cover_lines"] > 2] == []


def test_two_records_of_an_exit_plan_are_said_to_be_two(ten):  # noqa: F811
    w, asset = ten, ten.ids[0]  # noqa: F811
    remains = read(w, f"/v1/assets/{asset}/verdict")["remains"]
    assert "No exit plan is recorded" in remains
    ok(send(w, f"/v1/assets/{asset}/evidence", {"item": "exit_plan", "reference": "Runbook 12"}))
    remains = read(w, f"/v1/assets/{asset}/verdict")["remains"]
    assert "No exit plan is recorded" not in remains
    assert any(r.startswith("No exit plan is recorded here. The one attached as evidence is a reference") for r in remains)


# -- CPY-4: a refusal names the field as the screen does, beside it --------------------------------------------------

def messages() -> set[str]:
    """Every fixed refusal of an input the service can give, with a stand-in value where it fills one in."""
    found: set[str] = set()
    for path in sorted((APP / "deputyguard").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if not (isinstance(node, ast.Call) and getattr(node.func, "id", "") == "InvalidRequest" and node.args):
                continue
            said = node.args[0]
            if isinstance(said, ast.Constant) and isinstance(said.value, str):
                found.add(said.value)
            elif isinstance(said, ast.JoinedStr):
                found.add("".join(p.value if isinstance(p, ast.Constant) else "asset_id" if n == 0 else "7"
                                  for n, p in enumerate(said.values)))
    return found


def test_cpy4_no_refusal_reaches_a_person_with_a_key_in_it():
    if not NODE:
        pytest.skip("needs Node 20+")
    said = sorted(messages())
    assert len(said) > 100
    run = subprocess.run([NODE, "--input-type=module", "-e",
                          "globalThis.Node = class {}; const { plain } = await import(process.argv[1]);"
                          "let all = ''; for await (const part of process.stdin) all += part;"
                          "console.log(JSON.stringify(JSON.parse(all).map((m) => [m, plain(m)])));",
                          (APP / "deputyguard" / "web" / "ext-copy.js").as_uri()],
                         input=json.dumps(said), capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    shown = json.loads(run.stdout)
    assert [pair for pair in shown if re.search(r"\b[a-z]+_[a-z_]+\b|\bparameter\b|\bJSON\b", pair[1])] == []


def test_cpy4_a_missing_answer_is_named_so_that_the_console_can_find_its_field(ten):  # noqa: F811
    answer = ten.client.post("/v1/access-requests", json={"resource": "Ledger"}, headers=auth(OP))
    error = answer.json()["error"]
    assert answer.status_code == 400 and error["message"] == "A required parameter is missing." and error["field"]
    assert error["field"] not in ("resource",)


FORMS = [
    {"name": "request", "at": "#/requests/new?as=operator", "press": "#save-draft"},
    {"name": "matter", "at": "#/matters?as=counsel", "press": "#matter-open"},
    {"name": "incident", "at": "#/obligations/deadlines?as=compliance", "press": "#incident-report"},
    {"name": "exam", "at": "#/assurance?as=compliance", "press": "#exam-open"},
    {"name": "provider", "at": "#/assurance/providers?as=compliance", "press": "#provider-record"},
    {"name": "rule", "at": "#/retention?as=compliance", "press": "#rule-save"},
    {"name": "release", "at": "#/assurance/releases?as=compliance", "press": "#release-record"},
    {"name": "boundary", "at": "#/settings?as=operator", "press": "#boundary-save"},
]


def test_cpy4_a_refused_form_marks_the_field_by_its_label_and_moves_to_it(world):
    port, at = world
    steps = [{**step, "at": f"{step['at']}&ws={at['ws']}"} for step in FORMS]
    seen = drive(port, "refusals", COPY_FORMS=json.dumps(steps))
    assert seen["requests_elsewhere"] == []
    for step in FORMS:
        answer = seen[step["name"]]
        assert answer["said"] and answer["beside"] and answer["described"] and answer["focus"], (step["name"], answer)
        name = re.search(r"\u201c(.+?)\u201d", answer["said"])
        assert name and name.group(1) in answer["label"], (step["name"], answer)
        assert not re.search(r"\b[a-z]+_[a-z_]+\b|parameter", " ".join([answer["said"], *answer["status"]])), answer
