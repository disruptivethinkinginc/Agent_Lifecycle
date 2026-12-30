"""Package "find" of the next build: search (NAV-8), pins (NAV-7) and saved views (INV-2).

The service, never the page, decides what a search, a pin or a shared view may tell a reader. Each rule is read
here over REST for every sample sign-in, and the screens are driven once in headless Chrome at 1100 by 700.
Everything is synthetic and local.
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from urllib.parse import quote

import pytest

from deputyguard import accounts, preservation
from deputyguard.authz import ROLE_PERMISSIONS, context_for_principal
from deputyguard.rest import create_app

from conftest import APP, CHROME, NODE, free_port, only, seeded_world
from test_dg02 import (OP, asset, auth, create, events, imp, installs, mcp, ok, plan, read, register, roster,  # noqa: F401
                       send, status, w)
from test_dg02c import AUD, CCO, LEGAL, exam, x  # noqa: F401
from test_dg03 import err
from test_nb_inventory import ten  # noqa: F401

WEB = APP / "deputyguard" / "web"
IT, OFFICER, COUNSEL, AUDIT, SEC = "ins-it", "ins-cco", "ins-counsel", "ins-audit", "ins-sec"
INS = (IT, OFFICER, COUNSEL, AUDIT, SEC)
HEADER = "X-DeputyGuard-Search"
TERMS = "Terms no workspace holds"


def samples(world) -> dict[str, str]:
    """Every sample sign-in that names a person of a role, with its workspace."""
    return {p.key: tenant for tenant in world.store.tenant_ids() for p in world.store.tenant(tenant).principals if p.role}


def ask(world, text, key=OP, workspace=None, **params):
    return world.client.get("/v1/search", headers={**auth(key, workspace), HEADER: quote(text)}, params=params)


def find(world, text, key=OP, workspace=None) -> dict:
    return ok(ask(world, text, key, workspace))


def hits(world, text, key=OP, workspace=None, kind=None) -> list[dict]:
    return [r for r in find(world, text, key, workspace)["results"] if kind is None or r["kind"] == kind]


def opens(world, result: dict, key: str) -> bool:
    """Whether the record a result leads to opens for this reader, asked of the record's own read."""
    reads = {"asset": "/v1/assets/{}", "product": None, "owners": "/v1/people/records/{}", "requests": "/v1/access-requests/{}",
             "incident": "/v1/incidents/{}", "exception": "/v1/exceptions/{}", "quarantine": "/v1/quarantines/{}",
             "retirement": "/v1/retirements/{}", "destruction": "/v1/destructions/{}", "offboarding": "/v1/offboardings/{}",
             "exam": "/v1/exams/{}/gaps", "decision": "/v1/decisions/{}/trace", "matter": "/v1/matters/{}"}
    match = re.fullmatch(r"/([a-z]+)/([a-z]+_[0-9a-f]{20})", result["href"])
    if match is None or reads.get(match[1]) is None:
        return True
    return status(world, reads[match[1]].format(match[2]), key)[0] == 200


# -- NAV-8: what a search tells each reader ------------------------------------------------------------------------

def fixed_queries(world) -> list[str]:
    """One list of queries, asked by everyone: every matter title and number, references and names of each kind."""
    asked = ["UWD-0981", "UWD", "EX-17", "Underwriting and pricing review", "INC-0001", "Vendor score feed", "EXC-0001",
             "LR-", "Quote", "Dana Okafor", "Okafor", "Priya", "hold", "examination", "credential", "M-0001", "review", "a"]
    for tenant in world.store.tenant_ids():
        for matter in preservation.replay(world.store, tenant, world.clock()).values():
            asked += [matter["title"], matter["title"].split()[0], matter["number"], matter["id"]]
    return list(dict.fromkeys(asked))


def test_nav8_every_result_a_reader_is_shown_opens_for_that_reader(w):  # noqa: F811
    for key in samples(w):
        for text in fixed_queries(w):
            page = find(w, text, key)
            for result in page["results"]:
                assert opens(w, result, key), (key, text, result)
            assert page["total"] >= len(page["results"])


def test_nav8_a_matter_title_is_found_by_counsel_and_by_nobody_else(w):  # noqa: F811
    everyone = samples(w)
    for tenant in w.store.tenant_ids():
        for matter in preservation.replay(w.store, tenant, w.clock()).values():
            for key, held in everyone.items():
                page = find(w, matter["title"], key)
                counsel = held == tenant and context_for_principal(w.store, key).allows("matters.read")
                assert [r["kind"] for r in page["results"]] == (["matter"] if counsel else []), (key, matter["title"])
                if not counsel:
                    # The same answer, to the letter, as for words no workspace holds.
                    assert {**page, "as_of": None} == {**find(w, TERMS, key), "as_of": None}
                    assert matter["title"] not in json.dumps(find(w, matter["title"].split()[0], key))


def test_nav8_everybody_finds_a_hold_by_the_neutral_reference_they_already_see(w):  # noqa: F811
    shown = {r["hold"]: r["id"] for r in read(w, "/v1/inventory/systems", IT)["rows"] if r["hold"]}
    reference, system = only(shown.items())
    for key in INS:
        found = find(w, reference, key)["results"]
        assert (found[0]["kind"], found[0]["ref"], found[0]["href"]) == ("hold", reference, f"/asset/{system}")
        assert "M-0001" not in json.dumps(found) or key == COUNSEL
        assert "complaint" not in json.dumps(found).lower() or key == COUNSEL


def test_nav8_a_decision_is_found_exactly_where_its_trace_opens(w):  # noqa: F811
    for key in INS:
        listed = hits(w, "UWD-0981", key, kind="decision")
        if context_for_principal(w.store, key).allows("compliance.read"):
            assert listed[0]["ref"] == "UWD-0981" and find(w, "uwd 0981", key)["results"][0]["ref"] == "UWD-0981"
            assert find(w, "UWD-0981", key)["results"][0]["kind"] == "decision"
        else:
            assert find(w, "UWD-0981", key)["results"] == [] and find(w, "UWD-0981", key)["total"] == 0


def test_nav8_a_role_without_the_permission_learns_nothing_from_a_count_or_a_kind(w):  # noqa: F811
    # IT is not on the incident team, reads no examination and no matter.
    for text in ("INC-0001", "Vendor score feed", "EXC-0001", "EX-17", "Underwriting and pricing review", "M-0001"):
        page = find(w, text, IT)
        assert page["results"] == [] and page["total"] == 0, text
    hidden = {"incident", "exception", "examination", "decision", "deadline", "matter"}
    for text in ("a", "e", "review", "17"):
        assert not {r["kind"] for r in find(w, text, IT)["results"]} & hidden
    assert not {"Matters", "Incidents", "Examinations"} & set(find(w, TERMS, IT)["looks_in"])
    assert "Matters" not in find(w, TERMS, OFFICER)["looks_in"] and "Matters" in find(w, TERMS, COUNSEL)["looks_in"]


def test_nav8_an_auditor_in_an_audit_room_finds_that_examination_and_no_other(x):  # noqa: F811
    one = ok(exam(x))
    two = ok(exam(x, ref="EX-22", title="Claims handling review", period_start="2025-01-01", period_end="2025-12-31"))
    assert {r["ref"] for r in hits(x, "EX-2", AUD, kind="examination")} == {"EX-21", "EX-22"}
    before = len(find(x, "UWD", AUD)["results"])
    assert before
    ok(send(x, "/v1/audit-rooms", {"member": AUD, "exam_id": two["id"], "ends_on": "2027-01-10"}, CCO))
    assert [r["ref"] for r in hits(x, "EX-2", AUD, kind="examination")] == ["EX-22"]
    assert find(x, "EX-21", AUD)["results"] == [] and find(x, "EX-21", AUD)["total"] == 0
    assert find(x, "Underwriting review, practice run", AUD)["total"] == 0 and one["id"] != two["id"]
    # The decisions sampled fall outside the period of the room's examination, so none of them is found.
    assert find(x, "UWD-0981", AUD)["results"] == [] and hits(x, "UWD", AUD, kind="decision") == []
    assert find(x, "UWD-0981", CCO)["results"][0]["ref"] == "UWD-0981"


def test_nav8_a_board_reader_is_refused_the_same_way_whatever_they_ask(w):  # noqa: F811
    space = create(w)
    accounts.grant(w.store, space, "board", "board", actor="fixture", now=w.clock())
    said = {json.dumps(ask(w, text, "board").json()) for text in ("Dana", "", "x" * 5000, "UWD-0981", "[")}
    assert len(said) == 1 and ask(w, "Dana", "board").status_code == 403


def test_nav8_another_workspace_is_never_searched(w):  # noqa: F811
    theirs = [r["name"] for r in read(w, "/v1/inventory/systems", OFFICER)["rows"]]
    mine = {r["name"] for r in read(w, "/v1/inventory/systems", "util-it")["rows"]}
    for name in theirs:
        for result in find(w, name, "util-it")["results"]:
            assert result["name"] in mine or result["kind"] in ("page", "action"), (name, result)
    space = create(w)
    assert [r for r in find(w, "Quote", OP, space)["results"] if r["kind"] not in ("page", "action")] == []
    assert ask(w, "Quote", OP, "ins").status_code == 404


# -- NAV-8: order, and what each result says -----------------------------------------------------------------------

def test_nav8_an_exact_reference_is_first_then_names_that_start_then_names_that_hold(w):  # noqa: F811
    create(w)
    plan(w, only(w.store.memberships(OP)), "Professional")
    ok(register(w, [asset("Quote", "Zebra ledger"), asset("A-1", "Old quote reader"), asset("A-2", "Quote assistant"),
                    asset("A-3", "Reader that quotes")]))
    assert [r["name"] for r in hits(w, "quote", OP, kind="system")] == [
        "Zebra ledger", "Quote assistant", "Old quote reader", "Reader that quotes"]
    assert [r["name"] for r in hits(w, "reader quote", OP, kind="system")] == ["Old quote reader", "Reader that quotes"]


def test_nav8_a_result_says_what_it_is_and_its_state_in_one_line(w):  # noqa: F811
    seen = set()
    for key in (*INS, "acct-tech", "util-sec"):
        for text in ("a", "e", "UWD", "EX", "INC", "EXC", "LR", "M-", "requests", "notice"):
            for r in find(w, text, key)["results"]:
                seen.add(r["kind"])
                assert set(r) == {"kind", "kind_says", "ref", "name", "says", "href", "query"}
                assert r["kind_says"] and r["href"].startswith("/") and (r["name"] or r["ref"])
                assert r["says"] and "\n" not in r["says"] and "\u2014" not in r["says"] and len(r["says"]) <= 220, r
                assert "None" not in r["says"] and "_" not in r["says"].replace("New_York", ""), r
    assert {"system", "person", "member", "decision", "examination", "incident", "exception", "hold", "matter", "page",
            "deadline"} <= seen


def test_nav8_pages_and_the_things_a_role_may_do_are_found_by_name(w):  # noqa: F811
    page = only(r for r in hits(w, "exit plans", OFFICER, kind="page"))
    assert page["href"] == "/inventory/contracts"
    assert hits(w, "audit rooms", IT, kind="page") == []            # a page this role may not open
    assert hits(w, "assess a system", OFFICER, kind="action") == []  # a sample records nothing
    space = create(w)
    plan(w, space, "Professional")
    accounts.grant(w.store, space, "security", "security", actor="fixture", now=w.clock())
    assert only(hits(w, "import a list", OP, kind="action"))["href"] == "/add"
    assert hits(w, "import a list", "security", kind="action") == []


# -- NAV-8: the words are text, and are kept nowhere ----------------------------------------------------------------

@pytest.mark.parametrize("text", [".*", "[", "(", "\\", "^", "$", "a|b", "(a+)+$", "%", "_", "' OR 1=1 --", "<b>Quote</b>",
                                  "<script>alert(1)</script>", "\u0000", "\r\nX-Other: 1", "\U0001f600", "{}", "None"])
def test_nav8_what_is_typed_is_compared_as_text_and_never_repeated_back(w, text):  # noqa: F811
    response = ask(w, text, OFFICER)
    assert response.status_code == 200
    for result in response.json()["results"]:          # only where the characters themselves are in the name
        assert text.strip().lower() in f"{result['ref']} {result['name']}".lower(), (text, result)
    assert response.json()["total"] < 10 and "query" not in {*response.json()}
    if len(text) > 3:
        assert response.json()["results"] == [] and json.dumps(text)[1:-1] not in response.text


def test_nav8_empty_and_very_long_words(w):  # noqa: F811
    for blank in ("", "   ", "\t"):
        page = find(w, blank, OFFICER)
        assert page["results"] == [] and page["total"] == 0
    no_header = w.client.get("/v1/search", headers=auth(OFFICER))
    assert no_header.status_code == 200 and no_header.json()["results"] == []
    long = ask(w, "quote " * 2000, OFFICER)
    assert err(long) == (400, "invalid_request") and "quote quote" not in long.text
    assert ask(w, "\u00e9" * 100, OFFICER).status_code == 200


def test_nav8_a_word_typed_in_another_form_is_the_same_word(w):  # noqa: F811
    straight = [r["href"] for r in find(w, "quote assistant", OFFICER)["results"]]
    assert straight and straight == [r["href"] for r in find(w, "  \uff31UOTE   Assistant ", OFFICER)["results"]]


def test_nav8_the_words_never_travel_in_an_address_and_never_reach_the_log(w, capfd, caplog):  # noqa: F811
    """They come in a header. The address, the workspace log, the event log and the process output hold none of them."""
    word = "Zanzibarquestion"
    refused = w.client.get("/v1/search", headers=auth(OFFICER), params={"q": word})
    assert err(refused) == (400, "invalid_request") and word not in refused.text
    refused = w.client.get("/v1/search", headers=auth(OFFICER), params={"words": word})
    assert err(refused) == (400, "invalid_request") and word not in refused.text
    space = create(w)
    find(w, word, OP, space)
    ask(w, word * 200, OP, space)
    log = json.dumps(read(w, "/v1/log", OP, space))
    assert "workspace_search" in log and word not in log
    assert word not in json.dumps([[e.kind, e.subject, e.payload] for e in events(w, space)])
    out = capfd.readouterr()
    assert word not in out.out + out.err + caplog.text


def test_nav8_search_is_not_a_tool_of_the_assistant_connection(w):  # noqa: F811
    names, _ = mcp(w, OFFICER, [])
    assert not {"workspace_search", "pins_list", "pin_put", "pin_remove", "views_list"} & set(names)


# -- NAV-7: pins ----------------------------------------------------------------------------------------------------

def pins(world, key=OP, workspace=None) -> list[str]:
    return [p["href"] for p in read(world, "/v1/pins", key, workspace)["pins"]]


def pin(world, href, key=OP, **more):
    return send(world, "/v1/pins", {"href": href, **more}, key)


def test_nav7_a_page_a_view_and_a_record_are_pinned_named_by_the_service_and_kept(ten):  # noqa: F811
    x = ten  # noqa: F811
    system = read(x, "/v1/inventory/systems")["rows"][0]
    view = ok(send(x, "/v1/groups", {"name": "Mine to fix", "conditions": ["no_deputy"], "visibility": "private"}))["group"]
    ok(pin(x, "/cases/service"))
    ok(pin(x, f"/asset/{system['id']}"))
    page = ok(pin(x, f"/inventory/systems?v={view['id']}"))
    assert [(p["kind_says"], p["label"]) for p in page["pins"]] == [
        ("Page", "Out of service"), (system["kind_says"], system["name"]), ("Saved view", "Mine to fix")]
    assert (page["limit"], page["can_pin"], page["why_not"]) == (7, True, None)
    # Read again by a service started afresh on the same records.
    from starlette.testclient import TestClient
    from deputyguard.service import InventoryService
    x.client = TestClient(create_app(x.store, InventoryService(x.store, clock=x.clock)))
    assert pins(x) == [p["href"] for p in page["pins"]]


def test_nav7_seven_fit_an_eighth_is_refused_in_words_and_each_is_pinned_once(ten):  # noqa: F811
    x = ten  # noqa: F811
    seven = ["/cases", "/cases/service", "/cases/retirement", "/cases/disposal", "/reports", "/settings/plan", "/settings/log"]
    for href in seven:
        ok(pin(x, href))
    ok(pin(x, "/reports"))
    assert pins(x) == seven
    refused = pin(x, "/settings/glossary")
    assert refused.status_code == 409 and "seven" in refused.json()["error"]["message"]
    ok(send(x, "/v1/pins/removal", {"href": "/cases"}))
    ok(pin(x, "/settings/glossary"))
    assert pins(x) == [*seven[1:], "/settings/glossary"]
    ok(pin(x, "/settings/glossary", place=1))
    ok(pin(x, "/cases/service", place=7))
    assert pins(x) == ["/settings/glossary", *seven[2:], "/cases/service"]
    for place in (0, 8, "1st"):
        assert pin(x, "/reports", place=place).status_code == 400


def test_nav7_pins_belong_to_one_person_in_one_workspace(w):  # noqa: F811
    space = create(w)
    accounts.grant(w.store, space, "compliance", "compliance", actor="fixture", now=w.clock())
    ok(pin(w, "/cases/service"))
    assert pins(w) == ["/cases/service"] and pins(w, "compliance") == []
    other = create(w, "operator-2", "Second")
    plan(w, other, "Professional")
    accounts.grant(w.store, other, OP, "viewer", actor="fixture", now=w.clock())
    assert pins(w, OP, other) == [] and pins(w, OP, space) == ["/cases/service"]


@pytest.mark.parametrize("href", ["http://example.test/", "//example.test", "/asset/agt_00000000000000000000", "/nowhere",
                                  "/cases?x=1", "/inventory/systems?v=grp_00000000000000000000", "javascript:alert(1)",
                                  "/asset/../cases", "/assurance/rooms", "/cases/holds", "", "/cases#x"])
def test_nav7_only_something_this_person_may_open_is_pinned(ten, href):  # noqa: F811
    refused = pin(ten, href)
    assert refused.status_code == 404 and refused.json()["error"]["message"] == pin(ten, "/nothing").json()["error"]["message"]
    assert pins(ten) == [] and events(ten, ten.ws, "person_pins") == []


def test_nav7_a_pin_that_no_longer_opens_is_gone_without_a_word_and_leaves_its_place_free(x):  # noqa: F811
    one = ok(exam(x))
    ok(pin(x, f"/exam/{one['id']}", AUD))
    ok(pin(x, "/assurance", AUD))
    two = ok(exam(x, ref="EX-22", title="Claims handling review"))
    quiet = read(x, "/v1/pins", "operator")
    ok(send(x, "/v1/audit-rooms", {"member": AUD, "exam_id": two["id"], "ends_on": "2027-01-10"}, CCO))
    page = read(x, "/v1/pins", AUD)
    assert [p["href"] for p in page["pins"]] == ["/assurance"]
    assert set(page) == set(quiet) and one["id"] not in json.dumps(page) and "EX-21" not in json.dumps(page)
    # It is asked for like something that never existed, and the seven places are the reader's to use.
    assert pin(x, f"/exam/{one['id']}", AUD).status_code == 404
    for href in ("/cases", "/cases/service", "/cases/retirement", "/cases/disposal", "/reports", "/settings"):
        ok(pin(x, href, AUD))
    assert len(pins(x, AUD)) == 7


def test_nav7_a_sample_records_no_pin_and_says_why(w):  # noqa: F811
    for key in samples(w):
        assert pin(w, "/cases/service", key).status_code == 403
        page = read(w, "/v1/pins", key)
        assert page["pins"] == [] and page["can_pin"] is False and "read-only" in page["why_not"]


def test_nav7_the_pages_that_can_be_pinned_are_the_pages_the_console_has():
    from deputyguard.ext import find as package
    nav = (WEB / "ext-nav.js").read_text(encoding="utf-8")
    tabs = [(label, target, tuple(re.findall(r'"([^"]+)"', needs or ""))) for label, target, needs in
            re.findall(r'^\s+tab\("[^"]+", "([^"]+)", "([^"]+)"(?:, \[([^\]]*)\])?\)', nav, re.M)]
    held = {(p.label, p.path, p.needs) for p in package.PAGES}
    assert len(tabs) >= 25 and set(tabs) <= held
    app = (WEB / "app.js").read_text(encoding="utf-8")
    listed = re.search(r"const TABS = (\[\[.*?\]\]);", app, re.S).group(1)
    for key, label in re.findall(r'\["([^"]+)", "([^"]+)"\]', listed):
        assert (label, f"/inventory/{key}", ("inventory.read",)) in held


def test_nav7_what_a_person_pinned_is_not_news_for_others_and_not_in_the_workspace_export(ten):  # noqa: F811
    ok(pin(ten, "/cases/service"))
    exported = json.dumps(read(ten, "/v1/leaving/export"))
    assert "person_pins" not in exported


# -- INV-2: saved views ----------------------------------------------------------------------------------------------

def views(world, key=OP, workspace=None) -> list[dict]:
    return read(world, "/v1/views", key, workspace)["views"]


def save(world, name, key=OP, **more):
    return send(world, "/v1/groups", {"name": name, **more}, key)


def test_inv2_a_view_keeps_its_conditions_sort_and_columns_and_is_worked_out_again_each_time(ten):  # noqa: F811
    x = ten  # noqa: F811
    made = ok(save(x, "No deputy, by owner", conditions=["no_deputy"], sort="owner", direction="desc", grouping="team",
                   columns=["owner", "deputy", "tier"], text="", visibility="private"))["group"]
    held = only(views(x))
    assert held["table"] == {"c": ["no_deputy"], "q": "", "type": "", "sort": "owner", "dir": "desc", "group": "team",
                             "cols": ["tier", "owner", "deputy"]}
    rows = read(x, "/v1/inventory/systems")["rows"]
    assert held["id"] == made["id"] and held["count"] == sum("no_deputy" in r["conditions"] for r in rows) > 0
    assert (held["shared"], held["mine"], held["can_remove"]) == (False, True, True)
    # A view of what was asked for holds nothing until somebody asks. It was not touched, and then it holds one row.
    ok(save(x, "Asked for", conditions=["review_asked"]))
    assert next(v for v in views(x) if v["name"] == "Asked for")["count"] == 0
    ok(send(x, "/v1/inventory/reviews/ask", {"asset_ids": x.ids[:1], "due": "2027-02-01"}))
    assert next(v for v in views(x) if v["name"] == "Asked for")["count"] == 1


def test_inv2_a_private_view_is_the_makers_alone_and_a_shared_one_is_everybodys(x):  # noqa: F811
    ok(save(x, "Officer's own", CCO, conditions=["held"], visibility="private"))
    ok(save(x, "For everyone", CCO, conditions=["nobody"], visibility="shared"))
    assert [v["name"] for v in views(x, CCO)] == ["For everyone", "Officer's own"]
    assert [v["name"] for v in views(x)] == ["For everyone"]
    theirs = only(views(x))
    assert (theirs["shared"], theirs["mine"]) == (True, False) and "compliance officer" in theirs["by_says"].lower()
    private = next(v for v in views(x, CCO) if not v["shared"])["id"]
    assert err(send(x, f"/v1/groups/{private}/remove", {})) == (404, "not_found")
    assert err(send(x, "/v1/groups", {"name": "Taken", "view_id": private, "conditions": ["held"]})) == (404, "not_found")
    assert "Officer's own" not in json.dumps(read(x, "/v1/groups")) and "Officer's own" not in json.dumps(read(x, "/v1/leaving/export"))
    assert [r["name"] for r in hits(x, "Officer's own", CCO, kind="view")] == ["Officer's own"]
    assert find(x, "Officer's own")["total"] == 0


def test_inv2_the_maker_changes_a_view_and_shares_it_later(x):  # noqa: F811
    first = ok(save(x, "Draft", CCO, conditions=["nobody"], visibility="private"))["group"]["id"]
    ok(save(x, "Nobody named", CCO, view_id=first, conditions=["nobody", "not_reviewed"], visibility="shared"))
    held = only(views(x))
    assert (held["id"], held["name"], held["table"]["c"]) == (first, "Nobody named", ["nobody", "not_reviewed"])
    assert err(save(x, "Mine now", view_id=first, conditions=["held"])) == (403, "forbidden")
    ok(send(x, f"/v1/groups/{first}/remove", {}))                    # the IT operator runs the workspace
    assert views(x) == [] and views(x, CCO) == []


def test_inv2_a_shared_view_shows_each_reader_their_own_rows_and_nothing_they_are_not_offered(x):  # noqa: F811
    space = only(x.store.memberships(OP))
    accounts.grant(x.store, space, "steward", "steward", actor="fixture", now=x.clock())
    ok(save(x, "Not assessed yet", CCO, conditions=["not_assessed"], visibility="shared"))
    ok(save(x, "By rule set", CCO, conditions=["nobody"], sort="rules", columns=["rules", "owner"], visibility="shared"))
    assert [v["name"] for v in views(x, CCO)] == ["By rule set", "Not assessed yet"]
    for key in (OP, "steward"):                                       # neither is offered rule-set decisions
        page = read(x, "/v1/views", key)
        shown = only(page["views"])
        assert shown["name"] == "By rule set"
        assert shown["table"]["sort"] == "" and shown["table"]["cols"] == ["owner"]
        assert "Not assessed yet" not in json.dumps(page) and "not_assessed" not in json.dumps(page["views"])
    for key in (OP, CCO, "steward"):
        rows = read(x, "/v1/inventory/systems", key)["rows"]
        assert next(v for v in views(x, key) if v["name"] == "By rule set")["count"] == sum("nobody" in r["conditions"] for r in rows)


def test_inv2_a_shared_name_that_tells_of_something_not_everyone_may_open_is_refused(x):  # noqa: F811
    title = "Ferrell dispute (synthetic)"
    ok(send(x, "/v1/matters", {"title": title}, LEGAL))
    one = ok(exam(x))
    for key, name in ((LEGAL, f"Systems in {title}"), (LEGAL, "m-0001 systems"), (CCO, "Systems for EX-21")):
        refused = save(x, name, key, conditions=["nobody"], visibility="shared")
        assert err(refused) == (400, "invalid_request"), name
        assert "everyone" in refused.json()["error"]["message"]
        ok(save(x, name, key, conditions=["nobody"], visibility="private"))
    assert err(save(x, "Mail", LEGAL, conditions=["nobody"], text=title, visibility="shared")) == (400, "invalid_request")
    # Somebody who may not open the matter is told nothing by typing its title: it is a name like any other.
    ok(save(x, f"Systems in {title}", conditions=["nobody"], visibility="shared"))
    assert views(x)[0]["name"] == f"Systems in {title}" and one


def test_inv2_a_name_that_came_to_tell_something_is_replaced_for_readers_who_may_not_open_it(x):  # noqa: F811
    ok(save(x, "Ferrell dispute", LEGAL, conditions=["nobody"], visibility="shared"))
    assert only(views(x))["name"] == "Ferrell dispute"
    ok(send(x, "/v1/matters", {"title": "Ferrell dispute"}, LEGAL))
    for key in (OP, CCO, AUD):
        page = read(x, "/v1/views", key)
        assert only(page["views"])["name"] == "Systems: Nobody named as owner"
        assert "Ferrell" not in json.dumps(page) and "Ferrell" not in json.dumps(read(x, "/v1/groups", key))
        assert find(x, "Ferrell", key)["total"] == 0
    assert only(views(x, LEGAL))["name"] == "Ferrell dispute"


def test_inv2_an_older_saved_group_opens_as_a_view_with_nothing_lost(ten):  # noqa: F811
    x = ten  # noqa: F811
    ok(imp(x, installs("Acrobat Reader", range(1, 4))))
    old = [("Unowned", "asset", [{"field": "owner", "op": "is", "value": "unassigned"}]),
           ("Not retired", "asset", [{"field": "lifecycle", "op": "is_not", "value": "retired"}]),
           ("Installed", "application", [{"field": "installed", "op": "is", "value": "yes"}])]
    for name, subject, rule in old:
        ok(send(x, "/v1/groups", {"name": name, "subject": subject, "all": rule}))
    groups = {g["name"]: g for g in read(x, "/v1/groups")["groups"] if g["kind"] == "saved"}
    rows = {r["id"] for r in read(x, "/v1/inventory/systems")["rows"]}
    for held in views(x):
        group = groups[held["name"]]
        assert held["shared"] and held["mine"] and held["rule"]["says"] and "_" not in held["rule"]["says"]
        everything = set(held["rule"]["members"]) | {b["id"] for b in held["rule"]["beside"]}
        assert everything == {m["id"] for m in group["members"]} and set(held["rule"]["members"]) <= rows
        assert held["count"] == len(everything) == group["count"]
        assert [b["name"] for b in held["rule"]["beside"]] == (["Acrobat Reader"] if held["name"] == "Installed" else [])
        assert group["definition"] and group["subject"] in ("asset", "application")
    assert set(groups) == {"Unowned", "Not retired", "Installed"} == {v["name"] for v in views(x)}


def test_inv2_a_view_must_say_something_and_only_from_what_this_reader_is_offered(ten):  # noqa: F811
    for body in ({}, {"conditions": []}, {"conditions": ["no_such"]}, {"sort": "no_such"}, {"columns": ["no_such"]},
                 {"grouping": "no_such"}, {"direction": "up", "sort": "owner"}, {"conditions": ["nobody"], "visibility": "public"},
                 {"conditions": ["not_assessed"]}, {"conditions": ["nobody"], "subject": "asset"}):
        assert err(save(ten, "A view", **body)) == (400, "invalid_request"), body
    for name in ("", "  ", "x" * 61, "two\nlines"):
        assert err(save(ten, name, conditions=["nobody"])) == (400, "invalid_request")
    assert views(ten) == []


def test_inv2_the_limits_tell_nobody_about_another_persons_private_views(x):  # noqa: F811
    for n in range(20):
        ok(save(x, f"Own {n}", CCO, conditions=["nobody"], visibility="private"))
    refused = save(x, "One more", CCO, conditions=["nobody"], visibility="private")
    assert err(refused) == (400, "invalid_request") and "20" in refused.json()["error"]["message"]
    ok(save(x, "Mine", conditions=["nobody"], visibility="private"))
    ok(save(x, "Shared", CCO, conditions=["nobody"], visibility="shared"))


def test_inv2_saving_is_on_the_paid_plans_and_the_reason_is_said_without_hiding_anything(ten):  # noqa: F811
    x = ten  # noqa: F811
    space = only(x.store.memberships(OP))
    ok(save(x, "Kept", conditions=["nobody"]))
    before = read(x, "/v1/inventory/systems")
    ok(pin(x, f"/inventory/systems?v={only(views(x))['id']}"))
    plan(x, space, "Free")
    page = read(x, "/v1/views")
    assert page["plan"]["allowed"] is False and "Essentials" in page["plan"]["says"] and page["can_save"] is False
    kept = only(page["views"])
    assert kept["name"] == "Kept" and kept["open"] is False
    assert err(save(x, "Another", conditions=["nobody"])) == (403, "plan_required")
    after = read(x, "/v1/inventory/systems")
    assert after["conditions"] == before["conditions"] and after["rows"] == before["rows"]
    assert read(x, "/v1/pins")["pins"] == [] and hits(x, "Kept", kind="view") == []
    plan(x, space, "Essentials")
    assert only(views(x))["open"] is True and len(pins(x)) == 1


def test_inv2_who_may_save(w):  # noqa: F811
    from deputyguard.authz import permissions_for
    assert {role for role in ROLE_PERMISSIONS if "groups.manage" not in permissions_for(role)} == {"viewer", "board"}
    assert {role for role in ROLE_PERMISSIONS if "pins.manage" not in permissions_for(role)} == {"board"}
    for key in samples(w):
        page = read(w, "/v1/views", key)
        assert page["can_save"] is False and page["why_not"]
        assert save(w, "A view", key, conditions=["nobody"]).status_code == 403


def test_inv2_a_plan_notice_counts_only_the_views_its_reader_may_see(x):  # noqa: F811
    space = only(x.store.memberships(OP))
    ok(save(x, "Officer's own", CCO, conditions=["nobody"], visibility="private"))
    plan(x, space, "Free")
    assert "saved" not in " ".join(read(x, "/v1/workspace")["plan"]["notices"])
    assert "1 saved" in " ".join(read(x, "/v1/workspace", CCO)["plan"]["notices"])


# -- the console -----------------------------------------------------------------------------------------------------

def test_the_console_keeps_no_search_and_writes_only_a_persons_own_pins():
    module = (WEB / "ext-find.js").read_text(encoding="utf-8")
    assert re.search(r"export const WRITES = \[/\^\\/v1\\/pins\$/, /\^\\/v1\\/pins\\/removal\$/\];", module)
    for token in ("localStorage", "sessionStorage", "indexedDB", "document.cookie", "innerHTML", "fetch(", "history."):
        assert token not in module, token
    page = (WEB / "index.html").read_text(encoding="utf-8")
    assert 'href="/ui/ext-find.css"' in page and 'from "./ext-find.js"' in (WEB / "app.js").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def console():
    """The screens driven in headless Chrome on loopback: the samples, a paid workspace of one's own and a Free one."""
    import uvicorn
    from starlette.testclient import TestClient

    from deputyguard import regulated_fixture as rf

    if not (NODE and CHROME):
        pytest.skip("needs Node 20+ and a local Chrome or Chromium (set DEPUTYGUARD_CHROME to its path)")
    world, port = seeded_world(), free_port()
    accounts.seed_operators(world.store)
    app = create_app(world.store, world.service)
    world.client = TestClient(app)
    space = create(world, name="Tidewater practice")
    plan(world, space, "Professional")
    rf.seed_workspace(world.store, space, world.clock())
    for key, role in (("compliance", "compliance"), ("board", "board")):
        accounts.grant(world.store, space, key, role, actor="fixture", now=world.clock())
    ok(imp(world, installs("Acrobat Reader", range(1, 4))))
    create(world, "operator-2", "Second")
    ok(save(world, "My own", conditions=["nobody"], visibility="private"))
    ok(save(world, "Not retired", subject="asset", all=[{"field": "lifecycle", "op": "is_not", "value": "retired"}]))
    ok(save(world, "Installed applications", subject="application", all=[{"field": "installed", "op": "is", "value": "yes"}]))
    world.space = space
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)

    def phase(name: str) -> dict:
        run = subprocess.run([NODE, str(APP / "web-tests" / "browser-check.mjs"), f"http://127.0.0.1:{port}", CHROME,
                              f"find:{name}"], capture_output=True, text=True, timeout=400)
        assert run.returncode == 0, run.stderr[-3000:] or run.stdout[-3000:]
        return json.loads(run.stdout)

    try:
        yield {name: phase(name) for name in ("search", "refused", "views", "pins")} | {"world": world}
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def clean(seen: dict) -> bool:
    return seen["dead_controls"] == [] and seen["console_errors"] == [] and seen["requests_elsewhere"] == []


def test_console_nav8_the_search_is_used_by_the_keyboard_alone(console):
    s = console["search"]
    assert clean(s), (s["dead_controls"], s["console_errors"], s["requests_elsewhere"])
    assert s["header"] == {"fits": True, "height": 52} or s["header"]["height"] <= 53 and s["header"]["fits"]
    opened = s["opened"]
    assert opened["open"] and opened["focused"] and (opened["role"], opened["controls"], opened["list"]) == (
        "combobox", "find-list", "listbox")
    assert s["decision"]["text"] and "UWD" not in s["decision"]["hash"]
    assert s["recent"]["focused"] and len(s["recent"]["options"]) == 1 and "UWD-0981" in s["recent"]["options"][0]["text"]
    a = s["arrows"]
    assert a["first"] and a["second"] and a["wraps"] and a["one"] == [1, 1, 1] and a["options"] == 20 and "of" in a["status"]
    assert s["picture"]["inside"] and s["closed"] == {"open": False, "empty": ""}


def test_console_nav8_the_shortcut_waits_while_something_else_is_open(console):
    assert console["search"]["over_a_dialog"] is False and console["search"]["over_a_panel"] is False


def test_console_nav8_what_was_typed_is_text_and_is_in_no_address(console):
    s = console["search"]
    assert s["typed_in_an_address"] == [] and s["searches"] >= 3 and s["writes"] == []
    assert s["markup"]["options"] == [] and s["markup"]["images"] == 0
    assert s["markup"]["status"].startswith("Nothing found.") and "onerror" not in s["markup"]["status"]
    assert s["title"]["it"] == s["title"]["it_nothing"] and s["title"]["it"]["options"] == 0
    assert s["title"]["counsel"]["options"] == 1


def test_console_nav7_the_menu_stands_still_with_seven_pins(console):
    p = console["pins"]
    assert clean(p), (p["dead_controls"], p["console_errors"])
    assert [row[0] for row in p["none"]["fixed"]] == ["Workbench", "Inventory", "Cases", "Obligations", "Assurance",
                                                      "Reports", "Settings"]
    for state in (p["seven"], p["reloaded"], p["unpinned"]["menu"]):
        assert state["fixed"] == p["none"]["fixed"]
        assert state["settings_in_view"] and state["all_pins_in_view"] and not state["side_scrolls"]
    assert p["none"]["pins"] == [] and p["current"] == [p["seven"]["pins"][-1]]
    assert p["seven"]["pins"] == ["Out of service", "Retirement", "Disposal", "Brief", "Plan", "Glossary", p["seven"]["pins"][-1]]
    assert "seven" in p["eighth"]["said"] or "7" in p["eighth"]["said"]
    assert p["eighth"]["pins"] == 7


def test_console_nav7_pins_are_moved_by_keys_and_by_the_mouse_and_are_kept(console):
    p = console["pins"]
    seven = p["seven"]["pins"]
    keyed = [*seven[:4], seven[6], *seven[4:6]]
    assert p["keyed"]["pins"] == keyed and p["keyed"]["focus"] == f"pin-grip {seven[6]}"
    assert "place 5 of 7" in p["keyed"]["said"]
    assert p["dragged"] == [keyed[1], keyed[2], keyed[0], *keyed[3:]]
    assert p["reloaded"]["pins"] == p["dragged"]
    assert p["unpinned"]["pressed"] == "false" and p["unpinned"]["menu"]["pins"] == p["dragged"][1:]
    assert p["officer"] == [] and p["flash"] is False
    assert p["board"] == {"search_hidden": True, "open": False, "pin": 0, "pins": []}
    assert set(p["writes"]) == {"POST /v1/pins", "POST /v1/pins/removal"}


def test_console_inv2_a_view_is_saved_opened_again_and_removed(console):
    v = console["views"]
    assert clean(v), (v["dead_controls"], v["console_errors"])
    assert "Deputies to name" in v["will_record"] and "No deputy named" in v["will_record"] and "Everyone" in v["will_record"]
    assert v["saved"]["rows"] == v["rows"] == int(v["saved"]["count"]) > 0
    assert re.search(r"\?v=grp_[0-9a-f]{20}&as=operator$|as=operator&v=grp_[0-9a-f]{20}$", v["saved"]["hash"]), v["saved"]["hash"]
    assert v["reopened"] == {"rows": v["rows"], "pressed": ["no_deputy"], "columns": ["name", "owner", "deputy"], "sorted": "owner"}
    assert v["changed"]["rows"] > v["rows"] and v["changed"]["again"] == v["changed"]["rows"]
    assert v["pin_of_a_changed_view"] == 0 and v["menu_inside"]
    assert "Deputies to name" not in v["after"] and "My own" in v["after"]
    assert set(v["writes"]) == {"POST /v1/groups", "POST /v1/groups/{id}/remove"}


def test_console_inv2_an_older_group_opens_with_its_rule_in_words_and_every_member(console):
    v = console["views"]
    for name in ("Not retired", "Installed applications"):
        held = v[name]
        assert held["rule"].startswith("This view follows a rule.") and held["rows"] + held["beside"] == held["count"] > 0
    assert v["Installed applications"]["beside"] > 0


def test_console_inv2_another_reader_is_shown_the_shared_views_and_told_nothing_of_the_rest(console):
    v = console["views"]
    assert v["officer"] == ["Deputies to name", "Installed applications", "Not retired"] and v["own_found"]
    assert v["foreign"] == v["unknown"] and v["foreign"]["note"].startswith("That view is not here")


def test_console_a_sample_shows_why_and_a_free_workspace_is_told_its_plan(console):
    r = console["refused"]
    assert clean(r) and r["writes"] == []
    assert "read-only" in r["pin"] and "read-only" in r["view"] and r["controls"] == 0 and r["pins"] == []
    assert "Essentials" in r["free"]["says"] and r["free"]["conditions"] and not r["free"]["menu"] and r["free"]["gate_controls"] == 0
    world = console["world"]
    for tenant in world.store.tenant_ids():
        if world.store.tenant(tenant).synthetic:
            assert not [e for e in world.store.events(tenant) if e.kind in ("person_pins", "group_saved", "view_saved")]
