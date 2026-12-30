"""Next build, package ``agent``: one system's record, from its header to what is linked to it.

AGT-1 to AGT-5, AGT-7, AGT-8 and LIF-7 of the owner's review, with findings F30, F31, F33, F34, F37, F38, F40, F41
and F44. Everything is synthetic and local. A source's word is shown as that source's claim, a restriction applies
before anything is counted, and nothing here reaches another system.
"""
from __future__ import annotations

import json
import re
import subprocess

import pytest

from deputyguard import accounts, regulated_fixture as rf

from conftest import APP, CHROME, NODE, free_port, only, seeded_world
from test_dg02 import OP, W1, W2, asset, asset_id, auth, create, imp, ok, person_id, read, register, roster, send, status
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)
from test_dg02c import exam, frozen
from test_dg03c import fact, ready, record

IT, CCO, COUNSEL, AUDIT, SEC = "ins-it", "ins-cco", "ins-counsel", "ins-audit", "ins-sec"
SAMPLE_ROLES = (IT, CCO, COUNSEL, AUDIT, SEC)
PRICING, QUOTE = "Renewal Pricing Assistant", "Quote Assistant"
MATTER = "Policyholder complaint"


def system(world, name: str, who: str = CCO, **kw) -> str:
    return only(r["id"] for r in read(world, "/v1/inventory/systems", who, **kw)["rows"] if r["name"] == name)


def header(world, name: str = PRICING, who: str = CCO, **kw) -> dict:
    return read(world, f"/v1/assets/{system(world, name, who, **kw)}/header", who, **kw)


def linked(world, name: str = PRICING, who: str = CCO, **kw) -> dict:
    return read(world, f"/v1/assets/{system(world, name, who, **kw)}/linked", who, **kw)


def group(page: dict, key: str) -> dict:
    return only(g for g in page["groups"] if g["key"] == key)


@pytest.fixture
def own(w):  # noqa: F811
    """A workspace of one's own, on a paid plan, with nobody on a staff list and one system typed in."""
    w.ws = create(w)
    accounts.set_plan(w.store, w.ws, "Professional", now=w.clock())
    w.made = ok(send(w, "/v1/typed/tools", {"name": "Reply drafter", "type": "agent", "purpose": "Drafts replies"}))
    w.id = w.made["asset"]["id"]
    return w


@pytest.fixture
def practice(w):  # noqa: F811
    """The regulated sample's own records in a writable workspace, with a member in each role that reads them."""
    w.ws = create(w, name="Tidewater practice")
    accounts.set_plan(w.store, w.ws, "Premium", now=w.clock())
    rf.seed_workspace(w.store, w.ws, w.clock())
    for key in ("compliance", "counsel", "auditor", "security"):
        accounts.grant(w.store, w.ws, key, {"counsel": "legal"}.get(key, key), actor=OP, now=w.clock())
    w.exam = ok(exam(w))["id"]
    ok(frozen(w, w.exam, method="judgment", size=None, seed=None, selected=[row[0] for row in rf.SAMPLED],
              rationale="The examiner's twelve"))
    hold(w, "First quiet matter")
    return w


def hold(world, title: str, name: str = QUOTE) -> None:
    matter = ok(send(world, "/v1/matters", {"title": title}, "counsel"))["id"]
    ok(send(world, f"/v1/matters/{matter}/holds", {"asset_id": system(world, name, OP), "items": ["Drafts"],
                                                   "custodians": [{"source": "Mail", "custodian": "Records"}]}, "counsel"))


# -- AGT-1: the facts of the header ---------------------------------------------------------------------------------

@pytest.mark.parametrize("who", SAMPLE_ROLES)
def test_agt1_every_sample_role_reads_the_facts_of_the_pricing_assistant_at_the_top(w, who):  # noqa: F811
    page = header(w, who=who)
    facts = page["facts"]

    assert (page["asset"]["name"], page["asset"]["key"], page["asset"]["type_says"]) == (PRICING, "UW-07", "Agent")
    assert facts["accountable"]["says"] == "Dana Okafor" and facts["technical"]["says"] == "Rafael Mbeki"
    assert facts["accountable"]["person_id"].startswith("per_")
    assert facts["approval"]["state"] == "claimed" and facts["approval"]["says"] == "Approval claimed, no record"
    assert facts["next_review"]["says"] == "Not recorded" and facts["open_items"]["count"] == 0
    assert facts["stage"]["says"]
    for name, fact in facts.items():
        assert fact is None or fact["says"] not in (None, ""), name


@pytest.mark.parametrize("who", SAMPLE_ROLES)
def test_f30_a_risk_class_is_the_claim_of_the_source_that_states_it_and_never_a_tier(w, who):  # noqa: F811
    tier = header(w, who=who)["facts"]["tier"]
    assert tier["says"] == "Not set" and tier["tier"] is None
    assert tier["claim"]["value"] == "high" and tier["claim"]["source"] == "Model registry (API)"
    assert tier["claim"]["at"].startswith("2026-02-02")
    assert tier["claim"]["says"] == "Model registry (API) says risk class high"


def test_agt1_no_answer_about_risk_is_not_set_and_never_low(own):
    tier = read(own, f"/v1/assets/{own.id}/header")["facts"]["tier"]
    assert tier["says"] == "Not set" and tier["claim"] is None


def test_f38_rule_sets_are_shown_to_the_roles_that_read_them_and_withheld_by_name_from_the_others(w):  # noqa: F811
    for who in (CCO, COUNSEL, AUDIT):
        rules = header(w, who=who)["facts"]["rules"]
        assert rules["says"] == "1 rule set applies" and "underwriting and pricing" in only(rules["sets"])["title"]
    for who in (IT, SEC):
        page = header(w, who=who)
        assert page["facts"]["rules"] is None
        # The same for a system no rule set reaches: what is withheld does not say whether there is anything.
        assert header(w, "Loss-run Parser Script", who)["facts"]["rules"] is None
        assert "rule set" not in json.dumps(page["next_step"]).lower()


def test_agt1_an_approval_on_record_is_approved_with_its_date_and_another_version_puts_it_out_of_date(own):
    path = f"/v1/assets/{own.id}"
    assert read(own, f"{path}/header")["facts"]["approval"]["state"] == "none"
    ok(send(own, f"{path}/approval", {"approver": "Cy Okoro", "approved_on": "2026-12-01", "version": "v1"}))
    approval = read(own, f"{path}/header")["facts"]["approval"]
    assert (approval["state"], approval["says"], approval["at"], approval["approver"]) \
        == ("approved", "Approved", "2026-12-01", "Cy Okoro")
    assert approval["known"]["basis"] == "person"                          # an entry is a person's word


# -- AGT-2: conflicts -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("who", SAMPLE_ROLES)
def test_agt2_a_claimed_approval_with_no_record_is_a_conflict_at_the_top(w, who):  # noqa: F811
    conflict = only(c for c in header(w, who=who)["conflicts"] if c["key"] == "approval")
    assert conflict["says"] == "Approval claimed, no record"
    assert [r["source"] for r in conflict["readings"]] == ["Model registry (API)", "Approval records here"]
    assert "approved" in conflict["readings"][0]["says"] and conflict["readings"][0]["at"].startswith("2026-02-02")


def test_agt2_records_that_disagree_about_the_stage_are_a_conflict(w):  # noqa: F811
    conflict = only(c for c in header(w, "Expense Bot", "acct-tech")["conflicts"] if c["key"] == "stage")
    assert conflict["says"] == "Evidence disagrees" and len(conflict["readings"]) == 2 and conflict["governs"]


def test_agt2_two_sources_that_state_a_different_risk_are_both_named_and_the_higher_one_is_shown(w):  # noqa: F811
    w.ws = create(w)
    accounts.set_plan(w.store, w.ws, "Premium", now=w.clock())
    rows = [asset("A-1", "Invoice matcher", risk="low", status="active")]
    ok(register(w, rows))
    registry = next(s for s in read(w, "/v1/workspace")["imports"]["sources"] if s["format"] == "model_registry")
    ok(imp(w, [asset("A-1", "Invoice matcher", risk="high")], W2, registry["source"], "model_registry"))
    page = read(w, f"/v1/assets/{asset_id(w, 'A-1')}/header")
    conflict = only(c for c in page["conflicts"] if c["key"] == "risk")
    assert {r["says"] for r in conflict["readings"]} == {"risk class low", "risk class high"}
    assert page["facts"]["tier"]["claim"]["value"] == "high" and page["facts"]["tier"]["says"] == "Not set"


def test_agt2_a_named_owner_who_has_left_is_a_conflict(w):  # noqa: F811
    page = header(w, "Payroll helper", "acct-tech")
    assert any(c["key"] == "owner" for c in page["conflicts"]) or page["facts"]["accountable"]["state"] != "departed"


def test_agt2_nothing_is_invented_where_nothing_disagrees(own):
    assert read(own, f"/v1/assets/{own.id}/header")["conflicts"] == []


# -- AGT-3: one next step ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("who", [*SAMPLE_ROLES, "acct-tech", "premium-tech", "util-sec"])
def test_agt3_each_role_has_one_next_step_with_a_place_and_it_is_never_disposal(w, who):  # noqa: F811
    for row in read(w, "/v1/inventory/systems", who)["rows"]:
        if row["row"] != "system":
            continue
        step = read(w, f"/v1/assets/{row['id']}/header", who)["next_step"]
        assert step["label"] and step["why"], row["name"]
        assert bool(step["href"]) != bool(step["at"]), row["name"]          # another screen, or a control on this one
        assert not any(word in step["label"].lower() for word in ("destroy", "dispos", "delet")), step
        if step["kind"] == "do":
            assert step["can"] is False and "read-only" in step["refused"]   # a sample says why, and draws no button


def test_agt3_the_step_fits_the_role(w):  # noqa: F811
    step = {who: header(w, who=who)["next_step"] for who in SAMPLE_ROLES}
    assert (step[IT]["label"], step[IT]["at"]) == ("Record the approval", "approval")
    assert step[CCO]["label"].startswith("Assign the evidence gap on UWD-") and step[CCO]["href"].startswith("/exam/exm_")
    assert step[AUDIT]["at"] == "linked" and step[SEC]["at"] == "connections-top"


def test_agt3_a_role_is_never_offered_a_step_it_may_not_take(practice):
    steps = {who: header(practice, who=who)["next_step"] for who in (OP, "compliance", "counsel", "auditor", "security")}
    assert steps[OP]["key"] == "approval" and steps[OP]["can"] is True and steps[OP]["at"] == "approval-form"
    assert steps["compliance"]["key"] == "gap" and steps["compliance"]["can"] is True
    assert all(steps[who]["key"] not in ("approval", "owner", "exit_plan") for who in ("compliance", "counsel", "auditor", "security"))


def test_agt3_the_operators_steps_follow_the_record(own):
    path = f"/v1/assets/{own.id}"
    first = read(own, f"{path}/header")["next_step"]
    assert (first["key"], first["label"], first["at"]) == ("owner", "Assign an owner", "assignment")
    person = ok(send(own, "/v1/people/records", {"name": "Dee Marsh"}))["person"]["id"]
    ok(send(own, f"{path}/owner", {"owner_id": person, "role": "owner"}))
    second = read(own, f"{path}/header")["next_step"]
    assert (second["key"], second["at"]) == ("answer", "owner-note") and "Dee Marsh" in second["why"]
    ok(send(own, f"{path}/owner/response", {"role": "owner", "response": "accept", "note": "By phone",
                                            "next_review": "2027-06-30"}))
    third = read(own, f"{path}/header")
    assert third["next_step"]["key"] not in ("owner", "answer")
    assert third["facts"]["accountable"]["says"] == "Dee Marsh" and third["facts"]["next_review"]["date"] == "2027-06-30"


# -- AGT-7: what is linked ---------------------------------------------------------------------------------------------

def test_agt7_the_pricing_assistant_links_to_the_examination_and_the_decisions_in_its_sample(w):  # noqa: F811
    page = linked(w)
    exam = only(group(page, "examinations")["items"])
    assert exam["label"].startswith("EX-17") and exam["href"].startswith("/exam/exm_")
    refs = {i["label"]: i for i in group(page, "decisions")["items"]}
    assert {"UWD-0981", "UWD-0990"} <= set(refs) and refs["UWD-0981"]["href"].startswith("/decision/dcn_")
    assert refs["UWD-0981"]["state"] == "missing" and "revision" in refs["UWD-0981"]["says"]
    assert "UWD-0412" not in refs                                    # another system's decision
    assert "underwriting and pricing" in only(group(page, "rules")["items"])["label"]
    deadline = group(page, "deadlines")["items"]
    assert deadline and all("rule set" in d["says"] for d in deadline)
    assert group(page, "incidents")["items"] == []                   # INC-0001 names no system


@pytest.mark.parametrize("who, held", [
    (IT, {"requests", "holds"}),
    (CCO, {"rules", "examinations", "decisions", "exceptions", "incidents", "deadlines", "requests", "holds"}),
    (COUNSEL, {"rules", "examinations", "decisions", "exceptions", "incidents", "deadlines", "requests", "holds"}),
    (AUDIT, {"rules", "examinations", "decisions", "exceptions", "incidents", "deadlines", "requests", "holds"}),
    (SEC, {"incidents", "deadlines", "requests", "holds"})])
def test_agt7_a_kind_a_role_may_not_open_is_absent_for_every_system_whether_or_not_it_holds_anything(w, who, held):  # noqa: F811
    for name in (PRICING, QUOTE, "Loss-run Parser Script"):
        page = linked(w, name, who)
        assert {g["key"] for g in page["groups"]} == held, name
        assert "total" not in page and "hidden" not in json.dumps(page) and "withheld" not in json.dumps(page)
    if who == IT:
        assert "EX-17" not in json.dumps(linked(w, who=who)) and "UWD-" not in json.dumps(linked(w, who=who))


@pytest.mark.parametrize("who", [IT, CCO, AUDIT, SEC])
def test_agt7_a_hold_is_a_reference_and_no_role_but_counsel_learns_of_a_matter(w, who):  # noqa: F811
    page, top = linked(w, QUOTE, who), header(w, QUOTE, who)
    hold = only(group(page, "holds")["items"])
    assert hold["label"].startswith("LR-") and hold["href"] is None and "Contact Legal" in hold["says"]
    for said in (json.dumps(page), json.dumps(top)):
        assert MATTER not in said and "M-0001" not in said and "matter" not in said.lower() and "mtr_" not in said


def test_agt7_counsel_reads_the_matter_by_its_title(w):  # noqa: F811
    hold = only(group(linked(w, QUOTE, COUNSEL), "holds")["items"])
    assert MATTER in hold["label"] and hold["href"].startswith("/matter/mtr_")


def test_agt7_a_second_matter_on_the_same_system_changes_nothing_for_anybody_else(practice):
    before = {who: json.dumps(group(linked(practice, QUOTE, who), "holds")) for who in (OP, "compliance", "auditor")}
    hold(practice, "Second quiet matter")
    after = {who: json.dumps(group(linked(practice, QUOTE, who), "holds")) for who in before}
    assert before == after and all("quiet" not in text for text in after.values())
    assert len(group(linked(practice, QUOTE, "counsel"), "holds")["items"]) == 2


def test_agt7_an_incident_that_names_the_system_is_linked_with_its_deadlines(practice):
    pricing = system(practice, PRICING, OP)
    assert group(linked(practice, who="compliance"), "incidents")["items"] == []
    ready(practice, "insurer", "insurer-example")
    made = ok(send(practice, "/v1/incidents", {"pack": "insurer-example", "title": "Vendor key exposed"}, "compliance"))
    ok(record(practice, made, "Determined", facts=[fact("determined", "2026-12-27T09:30:00-05:00")]))
    incident = made["id"]
    ok(send(practice, f"/v1/incidents/{incident}/account", {"what_happened": "A vendor key was exposed",
                                                            "asset_ids": [pricing]}, "compliance"))
    page = linked(practice, who="compliance")
    assert only(group(page, "incidents")["items"])["href"] == f"/incident/{incident}"
    assert any("Notice of a cybersecurity incident" in d["label"] and d["due"]
               for d in group(page, "deadlines")["items"])
    assert "incidents" not in {g["key"] for g in linked(practice, who=OP)["groups"]}


def test_agt7_another_workspace_and_a_made_up_system_are_not_found(w):  # noqa: F811
    theirs = system(w, PRICING)
    for part in ("header", "linked"):
        assert status(w, f"/v1/assets/{theirs}/{part}", "acct-tech")[0] == 404
        assert status(w, f"/v1/assets/agt_{'0' * 20}/{part}", CCO)[0] == 404
        assert w.client.get(f"/v1/assets/{theirs}/{part}").status_code == 401


# -- AGT-5: provenance is kept ---------------------------------------------------------------------------------------

def test_agt5_every_fact_of_the_header_says_its_source_its_date_and_how_firmly_it_is_known(w):  # noqa: F811
    facts = header(w)["facts"]
    for name in ("stage", "accountable", "technical", "approval"):
        known = facts[name]["known"]
        assert known["source"] == "Model registry (API)" and known["at"] and known["basis"] == "system", name
        assert facts[name]["evidence"], name


# -- a hostile name ----------------------------------------------------------------------------------------------------

def test_a_hostile_name_is_kept_as_text(w):  # noqa: F811
    create(w)
    hostile = '<img src=x onerror="window.__ran=1">'
    ok(register(w, [asset("A-9", hostile)]))
    assert read(w, f"/v1/assets/{asset_id(w, 'A-9')}/header")["asset"]["name"] == hostile


def test_the_header_words_stage_tier_and_approval_as_the_lifecycle_package_does_once_it_is_here(own, monkeypatch):
    from deputyguard.ext import agent as pkg
    monkeypatch.setattr(pkg.Service, "_cells", lambda self, ctx, view, an, agent: {
        "stage": {"stage": "in_service", "says": "In service", "since": "2026-12-01"},
        "tier": {"tier": "medium", "says": "Medium", "reason": "It drafts letters", "basis": "Example scheme"},
        "approval": {"state": "out_of_date", "says": "Approval out of date", "approver": "Helen Brandt",
                     "at": "2026-01-05", "version": "1.0", "detail": "It ran out on 5 December."}})
    page = read(own, f"/v1/assets/{own.id}/header")
    facts = page["facts"]
    assert facts["stage"]["says"] == "In service" and facts["tier"]["says"] == "Medium"
    assert facts["approval"]["says"] == "Approval out of date"
    assert "It ran out on 5 December." in str(only(c for c in page["conflicts"] if c["key"] == "approval"))


# -- the console ----------------------------------------------------------------------------------------------------

TABS = ["Overview", "Linked", "Connections", "Activity", "Exit plan", "Records and retention", "Decisions", "Evidence",
        "History", "Everything"]

# What the lifecycle and casework packages will offer once they are merged, in the shape of the slot contract.
STAND_INS = """
kit.provide("stage", () => ({ stage: "in_use", label: "In use (stand-in)", since: "2026-03-01T00:00:00Z", stages: [] }));
kit.provide("tier", () => ({ tier: "high", reason: "Prices renewals", basis: "3 answers" }));
kit.provide("approvalRecord", () => ({ state: "approved", approver: "Helen Brandt", at: "2026-11-20", version: "r2", expiry: "2027-11-20", kept_in: "Committee minutes" }));
kit.provide("lifecycleBar", () => h("div", { class: "card", id: "lifecycle" }, "Eight stages (stand-in)"));
kit.provide("lifecycleForms", () => [h("details", { class: "card section", id: "lc-tier" }, h("summary", {}, "Set the tier"), h("button", { type: "button", id: "lc-tier-go" }, "Record these answers"))]);
kit.provide("nextStep", (about) => state.principal === "ins-it" ? null : h("a", { class: "next", id: "stand-in-step", href: link("/cases") }, `Stand-in step for one ${about.kind}`));
"""


def with_stand_ins(app):
    """The same app, with the slots of the packages that are not merged yet filled inside the console module."""
    marker = "for (const module of PACKAGES) module.install(kit);"

    async def wrapped(scope, receive, send_):
        if scope["type"] == "http" and re.fullmatch(r"/v1/assets/agt_[0-9a-f]{20}/lifecycle", scope["path"]):
            said = {"synthetic": False, "steps": [
                {"key": "approve", "mine": False, "ask": "Approve it", "action": "Decide", "at": "lc-approve"},
                {"key": "tier", "mine": True, "ask": "Answer five questions", "action": "Answer the questions", "at": "lc-tier"}]}
            await send_({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
            await send_({"type": "http.response.body", "body": json.dumps(said).encode("utf-8")})
            return
        if scope["type"] != "http" or scope["path"] != "/ui/app.js":
            await app(scope, receive, send_)
            return
        source = (APP / "deputyguard" / "web" / "app.js").read_text(encoding="utf-8")
        assert source.count(marker) == 1
        body = source.replace(marker, marker + STAND_INS).encode("utf-8")
        await send_({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/javascript"),
                                                                               (b"cache-control", b"no-store")]})
        await send_({"type": "http.response.body", "body": body})

    return wrapped


@pytest.fixture(scope="module")
def console():
    """The record of a system driven in headless Chrome on loopback, in a 1100 by 700 window."""
    import threading
    import time

    import uvicorn

    from deputyguard.rest import create_app

    if not (NODE and CHROME):
        pytest.skip("needs Node 20+ and a local Chrome or Chromium (set DEPUTYGUARD_CHROME to its path)")
    world = seeded_world()
    accounts.seed_operators(world.store)
    app = create_app(world.store, world.service)
    running = []
    for served in (app, with_stand_ins(app)):
        port = free_port()
        server = uvicorn.Server(uvicorn.Config(served, host="127.0.0.1", port=port, log_level="warning",
                                               lifespan="on" if served is app else "off"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        deadline = time.time() + 15
        while not server.started and time.time() < deadline:
            time.sleep(0.05)
        running.append((port, server, thread))

    def phase(name: str, port: int) -> dict:
        run = subprocess.run([NODE, str(APP / "web-tests" / "browser-check.mjs"), f"http://127.0.0.1:{port}", CHROME,
                              f"agent:{name}"], capture_output=True, text=True, timeout=400)
        assert run.returncode == 0, run.stderr[-3000:] or run.stdout[-3000:]
        return json.loads(run.stdout)

    try:
        yield {"sample": phase("sample", running[0][0]), "slots": phase("slots", running[1][0]),
               "local": phase("local", running[0][0])}
    finally:
        for _, server, thread in running:
            server.should_exit = True
            thread.join(timeout=10)


def clean(seen: dict) -> bool:
    return seen["dead_controls"] == [] and seen["console_errors"] == [] and seen["requests_elsewhere"] == []


@pytest.mark.parametrize("who", SAMPLE_ROLES)
def test_console_agt1_the_header_answers_the_first_questions_without_a_tab_or_a_scroll(console, who):
    assert clean(console["sample"]), (console["sample"]["dead_controls"], console["sample"]["console_errors"])
    r = console["sample"]["roles"][who]
    facts = r["facts"]
    assert r["title"] == PRICING and "UW-07" in r["id_line"] and "Agent" in r["id_line"]
    assert set(facts) == {"stage", "tier", "accountable", "technical", "approval", "rules", "review", "items"}
    assert all(fact["says"] for fact in facts.values())
    assert facts["approval"]["says"] == "Approval claimed, no record"
    assert facts["tier"]["says"] == "Not set" and facts["tier"]["note"] == "Risk class high says Model registry (API)"
    assert facts["accountable"]["says"] == "Dana Okafor" and facts["technical"]["says"] == "Rafael Mbeki"
    assert facts["rules"]["says"] == ("1 rule set applies" if who in (CCO, COUNSEL, AUDIT) else "Not shown to this role")
    assert r["scroll"] == 0 and r["facts_seen"] and r["step_seen"], r["facts_bottom"]
    assert r["sideways"] is False


@pytest.mark.parametrize("who", SAMPLE_ROLES)
def test_console_agt2_agt3_conflicts_and_one_next_step_that_lands_on_its_control(console, who):
    r = console["sample"]["roles"][who]
    assert len(r["conflicts"]) >= 1 and any("pproval" in line for line in r["conflicts"])
    assert r["steps"] == 1 and r["step"] and not re.search(r"destr|dispos", r["step"], re.I)
    assert r["landed"]["there"] is True, r["landed"]


@pytest.mark.parametrize("who", SAMPLE_ROLES)
def test_console_agt4_tabs_hold_the_page_and_nothing_is_drawn_below_them(console, who):
    r = console["sample"]["roles"][who]
    assert r["tabs"] == TABS and r["tab_rows"] == 1 and r["shown"] == ["overview"]
    assert r["below"] == []


def test_console_agt4_the_two_new_tabs_hold_their_blocks_and_an_address_opens_the_tab_of_its_control(console):
    s = console["sample"]
    assert s["everything"] == ["overview", "linked", "connections", "activity", "exit", "records", "decisions", "evidence",
                               "history"]
    assert "etention" in s["records"] and len(s["decisions"]) > 40
    assert s["at"] == {"shown": ["evidence"], "seen": True}
    assert s["arrow"] == {"shown": ["linked"], "focus": "part-linked"}


def test_console_agt5_one_line_of_provenance_and_a_panel_the_keyboard_opens_and_closes(console):
    pop = console["sample"]["popover"]
    assert pop["opened"] == 1 and pop["focus_inside"] is True and pop["expanded"] == "true" and pop["inside_window"] is True
    assert "Model registry (API) says risk class high" in pop["says"]
    assert pop["after_escape"] == 0 and pop["focus_back"] is True
    assert pop["after_scroll"] == 0 and pop["reopened"] == 1 and pop["after_outside"] == 0
    short = console["sample"]["short"]
    assert short["height"] <= 620 and short["statements"] >= 4
    assert short["with_provenance"] == short["chips"] == short["statements"] and short["records"] >= 3


def test_console_agt7_the_linked_panel_shows_each_role_what_it_may_open_and_no_more(console):
    roles = console["sample"]["roles"]
    for who in (CCO, COUNSEL, AUDIT):
        assert any("EX-17" in label for label in roles[who]["linked"]["examinations"]), who
        assert any("UWD-0981" in label for label in roles[who]["linked"]["decisions"]), who
    assert set(roles[IT]["linked"]) == {"requests", "holds"}
    assert set(roles[SEC]["linked"]) == {"incidents", "deadlines", "requests", "holds"}
    for who in (IT, SEC):
        assert MATTER not in roles[who]["page"] and "EX-17" not in roles[who]["linked_words"], who


def test_console_the_header_reads_the_slots_of_the_other_packages_once_they_are_there(console):
    s = console["slots"]
    assert clean(s), (s["dead_controls"], s["console_errors"])
    assert s["facts"]["stage"]["says"] == "In use (stand-in)" and s["facts"]["tier"]["says"] == "High"
    assert "Risk class high" in s["facts"]["tier"]["note"]                     # the claim stays named beside the tier
    assert s["facts"]["approval"]["says"] == "Approved"
    assert s["facts"]["approval"]["note"] == "Fri 20 Nov 2026, Helen Brandt, version r2, until Sat 20 Nov 2027"
    assert not any("pproval" in line for line in s["conflicts"])
    assert s["steps"] == 1 and "Stand-in step for one asset" in s["step"]
    # The lifecycle package's bar and forms are in the overview, its first step for this reader is the record's, and
    # an address that names one of its forms opens the tab and the form.
    assert s["lifecycle"] == {"bar": "Eight stages (stand-in)", "bars": 1, "pane": "overview", "step": "Answer the questions"}
    assert s["addressed"] == {"shown": ["overview"], "open": True, "seen": True}
    assert s["pressed"] == {"shown": ["overview"], "open": True, "seen": True}


def test_console_agt8_adding_an_agent_ends_on_its_record_and_a_hostile_name_is_text(console):
    local = console["local"]
    assert clean(local), (local["dead_controls"], local["console_errors"])
    added = local["added"]
    assert added["hash"].startswith("#/asset/") and added["title"].startswith('<img src=x onerror="window.__ran=1"> bot')
    assert "bot" in added["said"] and added["said_role"] == "status" and added["waiting"] is False
    assert added["images"] == 0 and added["ran"] == 0 and local["ran"] == 0
    assert added["step"] == "Assign an owner" and added["step_seen"] is True


def test_console_lif7_an_owner_is_assigned_in_a_workspace_with_no_roster(console):
    owner = console["local"]["owner"]
    assert owner["shown"] == ["overview"] and owner["forms"] == 1 and owner["named_the_same"] == 0
    assert owner["dead_end"] is False and owner["propose_before"] is False
    assert owner["chosen"] == "Dana <b>Whitfield</b>" and owner["bold"] == 0 and owner["says"]
    match = console["local"]["match"]
    assert console["local"]["bulk"] == "Bo Lind"
    assert match["forms"] == 1 and "Dana" in match["asked"] and match["listed"] == 1


def test_console_agt8_an_action_is_confirmed_in_place_with_the_next_step(console):
    done = console["local"]["proposed"]
    assert done["said"] == "The proposal is recorded." and done["said_seen"] is True
    assert abs(done["after"]["top"] - done["before"]["top"]) <= 4 and done["before"]["y"] > 0 and done["after"]["y"] > 0
    assert done["fact"]["says"] == "Nobody" and done["fact"]["note"].startswith("Proposed: Dana <b>Whitfield</b>")
    assert done["next"] == done["step"] != "Assign an owner" and done["lands_on"] == "owner-note"
    accepted = console["local"]["accepted"]
    assert accepted["said"] == "Their answer is recorded." and accepted["closed"] is True
    assert accepted["facts"]["accountable"]["says"].startswith("Dana <b>Whitfield</b>")
    assert accepted["facts"]["review"]["says"] == "Wed 30 Jun 2027"
    assert console["local"]["opened_again"] is False
