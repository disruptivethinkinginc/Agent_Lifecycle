"""Gap package ``industry``: a workspace that fits the kind of organisation it belongs to (G-118 to G-125).

Four more read-only samples (a small studio, an investment adviser, a clinic group, an electric utility), one
question about what kind of organisation a workspace is, a statement of what a workspace covers and what it leaves
out, and a risk assessment a person records on a healthcare incident.

Everything is synthetic. Every organisation, person and system is invented. A rule set is an example nobody's
lawyer has reviewed, nothing here is a legal conclusion, and a part marked out of scope is never shown as clear.
"""
from __future__ import annotations

import json
import re

import pytest

from deputyguard import accounts, industry_fixture as fx, obligations
from deputyguard import regulated_fixture as rf
from deputyguard.operations import MCP_TOOLS, OPERATIONS

from conftest import only
from test_dg02 import OP, OP2, create, ok, plan, read, register, roster, send, status
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)
from test_dg03 import err

LEGAL, CCO, AUD, SEC, REV = "counsel", "compliance", "auditor", "security", "reviewer"
READS = {"inventory.read", "evidence.read", "evidence.source", "compliance.read", "matters.read", "incidents.read",
         "brief.read"}
NEW = {"studio": "small_business", "adviser": "adviser", "clinic": "healthcare", "utility": "utility"}
FACTORS = ("information", "recipient", "acquired", "mitigation")


def organisation(world, who: str = OP, **kw) -> dict:
    return read(world, "/v1/organisation", who, **kw)


def boundary(world, who: str = OP) -> dict:
    return read(world, "/v1/boundary", who)


def part(page: dict, label: str) -> dict:
    return only(p for p in page["parts"] if p["label"] == label)


def staff(world, *roles):
    for who, role in roles or ((LEGAL, "legal"), (CCO, "compliance"), (AUD, "auditor"), (SEC, "security")):
        accounts.grant(world.store, world.ws, who, role, actor="fixture", now=world.clock())
    return world


@pytest.fixture
def own(w):  # noqa: F811
    """A local operator's own, empty workspace on a plan that includes the compliance workspace."""
    w.ws = create(w, name="Harbor Line Architecture")
    plan(w, w.ws, "Professional")
    return w


# --- the samples -----------------------------------------------------------------------------------------------

def test_industry_every_new_sample_is_read_only_and_its_people_are_invented(w):  # noqa: F811
    listed = {s["key"]: s for s in ok(w.client.get("/v1/stand-ins"))["stand_ins"] if s["kind"] == "sample"}
    for tenant_id in NEW:
        tenant = w.store.tenant(tenant_id)
        assert tenant.synthetic and tenant.label.endswith("(sample workspace)"), tenant_id
        assert tenant.principals and all(set(p.permissions) <= READS for p in tenant.principals)
        for p in tenant.principals:
            assert p.person.endswith("(sample person)") and p.role in accounts.ROLES
            assert listed[p.key]["workspace"] == tenant.label and listed[p.key]["person"] == p.person
            # No sample sign-in records anything: not a setting, not a statement of scope.
            assert err(send(w, "/v1/settings", {"org_kind": "insurer"}, p.key)) == (403, "forbidden")
            assert err(send(w, "/v1/boundary", {"kind": "line", "label": "X", "state": "in_scope"}, p.key))[0] == 403
        assert organisation(w, tenant.principals[0].key)["kind"] == NEW[tenant_id]
    # The samples that were there before say what they are as well, and nothing was recorded in them to do it.
    assert organisation(w, "acct-tech")["kind"] == "professional_firm" and organisation(w, "ins-cco")["kind"] == "insurer"
    assert w.store.events("acct", "setting_set") == [] and w.store.events("ins", "setting_set") == []


def test_g120_the_small_sample_is_a_studio_of_about_25_people_with_everyday_tools(w):  # noqa: F811
    who = "studio-it"
    space = read(w, "/v1/workspace", who)
    assert "Studio" in space["workspace"]["label"] and space["workspace"]["synthetic"] is True
    assert space["plan"]["edition"] == "Free"
    people = read(w, "/v1/owners", who)["owners"]
    assert len(people) == 25 and not {p["team"] for p in people} & {"Tax", "Audit"}
    products = {p["name"]: p for p in read(w, "/v1/products", who)["products"]}
    # A chat assistant and a meeting note taker: the tools a small office actually has.
    assert {"ChatGPT desktop app", "Otter.ai"} <= set(products)
    today = read(w, "/v1/findings", who)["summary"]
    assert today["ai_tools"] >= 3 and today["devices_managed"] == 25 and today["sources_overdue"] == 0
    # On the Free plan a workspace keeps one inventory list, and the sample does not pretend otherwise.
    usage = space["plan"]["usage"]
    assert usage["inventory_sources"] == 1 and usage["managed_devices"] <= 25 and usage["tracked_agents"] <= 5
    page = organisation(w, who)
    assert page["label"] == "Small business or studio" and page["asked"] is False and page["can_change"] is False


def test_g120_a_small_business_is_pointed_at_sample_files_that_look_like_a_studio_and_they_import(own):
    import csv
    import io

    from conftest import APP

    plan(own, own.ws, "Free")
    assert organisation(own)["sample_files"] is None                    # nobody has said what this workspace is
    ok(send(own, "/v1/settings", {"org_kind": "small_business"}))
    files = organisation(own)["sample_files"]
    assert files["folder"] == "samples/studio" and files["names"] == ["studio-devices.csv", "studio-staff-roster.csv"]
    assert "invented" in files["says"] and all(name in files["says"] for name in files["names"])
    generated = fx.sample_files()
    folder = APP / "samples" / "studio"
    assert {p.name for p in folder.iterdir()} == set(generated) == set(files["names"])
    for name, text in generated.items():
        assert (folder / name).read_text(encoding="utf-8") == text, name
    rows = {name: list(csv.DictReader(io.StringIO(text))) for name, text in generated.items()}
    devices, people = rows["studio-devices.csv"], rows["studio-staff-roster.csv"]
    # A studio's teams and a small office's tools, and no accounting firm's.
    teams = {r["Department"] for r in devices} | {r["Department"] for r in people}
    assert teams == {"Partners", "Design", "Projects", "Interiors", "Studio management"} and not teams & {"Tax", "Audit"}
    assert {"ChatGPT", "Otter.ai"} <= {r["Application"] for r in devices}
    assert len({r["Device ID"] for r in devices}) == 25 and len(people) == 25
    # They go in through the ordinary import, as the files of any operator do, and fit the Free plan whole.
    day = devices[0]["Report date"] + "T08:00:00Z"
    ok(send(own, "/v1/imports", {"source": "devices", "format": "device_software", "collected_at": day, "rows": [
        {"device_id": r["Device ID"], "product": r["Application"], "publisher": r["Publisher"], "version": r["Version"],
         "team": r["Department"], "device_status": r["Status"]} for r in devices]}))
    ok(send(own, "/v1/imports", {"source": "roster", "format": "roster", "collected_at": day, "rows": [
        {"person_id": r["Employee ID"], "name": r["Name"], "status": r["Status"], "team": r["Department"]}
        for r in people]}))
    summary = read(own, "/v1/findings")["summary"]
    assert summary["devices_managed"] == 25 and summary["ai_tools"] >= 3
    assert len(read(own, "/v1/owners")["owners"]) == 25
    assert {"ChatGPT desktop app", "Otter.ai"} <= {p["name"] for p in read(own, "/v1/products")["products"]}
    # Another kind of organisation is pointed at no files of a studio's.
    ok(send(own, "/v1/settings", {"org_kind": "utility"}))
    assert organisation(own)["sample_files"] is None
    assert organisation(own, "studio-it")["sample_files"] is None        # a sample has nothing to import


# --- G-118: what kind of organisation is this? -----------------------------------------------------------------

def test_g118_a_new_workspace_is_asked_once_what_it_is_and_nothing_is_chosen_for_it(own):
    first = organisation(own)
    assert first["kind"] is None and first["label"] is None and first["asked"] is True and first["can_change"] is True
    assert [k["kind"] for k in first["kinds"]] == ["small_business", "professional_firm", "insurer", "adviser",
                                                   "healthcare", "utility", "other"]
    assert first["rule_set"] is None and first["sample"] is None and first["recorded"] is None
    assert err(send(own, "/v1/settings", {"org_kind": "bank"})) == (400, "invalid_request")
    ok(send(own, "/v1/settings", {"org_kind": "adviser"}))
    page = organisation(own)
    assert (page["kind"], page["label"], page["asked"]) == ("adviser", "Investment adviser", False)
    assert page["recorded"]["by"] == OP and page["recorded"]["recorded_at"]
    # The example rule set written for that kind is pointed at and is not switched on by the answer.
    assert page["rule_set"]["id"] == "adviser-example" and page["rule_set"]["state"] == "not_switched_on"
    assert "example" in page["rule_set"]["says"] and "not legal advice" in page["rule_set"]["says"]
    assert own.store.events(own.ws, "pack_activated") == [] and own.store.events(own.ws, "profile_saved") == []
    # The sample to look at is the adviser's, with its sign-ins, and the words are an adviser's.
    assert page["sample"]["workspace"] == "adviser" and {s["key"] for s in page["sample"]["sign_ins"]} >= {"adv-cco"}
    assert page["words"]["customer"] == "client" and page["words"]["provider"] == "service provider"
    assert "not a regulator's examination" in page["notes"]["exam"]


def test_g118_everyone_reads_the_answer_and_only_the_operator_changes_it(own):
    staff(own)
    assert organisation(own, CCO, workspace=own.ws)["asked"] is False            # asked of the person who can answer
    assert organisation(own, CCO, workspace=own.ws)["can_change"] is False
    assert err(send(own, "/v1/settings", {"org_kind": "insurer"}, CCO, workspace=own.ws)) == (403, "forbidden")
    ok(send(own, "/v1/settings", {"org_kind": "healthcare"}))
    seen = organisation(own, CCO, workspace=own.ws)
    assert seen["kind"] == "healthcare" and seen["rule_set"]["id"] == "clinic-example"
    assert {"legal hold", "retention schedule", "disposition", "record series"} <= set(seen["words"].values())
    # The compliance profile is somebody else's record. Where it says something different, that is shown, not hidden.
    assert seen["profile_differs"] is None
    current = read(own, "/v1/profile", CCO, workspace=own.ws)
    ok(send(own, "/v1/profile", {"expected_revision": current["revision"], "entity": "insurer",
                                 "zone": "America/Chicago"}, CCO, workspace=own.ws))
    assert organisation(own)["profile_differs"] is True
    ok(send(own, "/v1/settings", {"org_kind": "insurer"}))
    assert organisation(own)["profile_differs"] is False


# --- G-119: a workspace of your own starts empty, or as what you said it is -----------------------------------------

def test_g119_practice_data_matches_what_the_workspace_said_it_is_and_says_what_it_is(tmp_path, monkeypatch, capsys):
    from deputyguard import admin
    from test_dg02 import _demo

    first = _demo(tmp_path, monkeypatch)
    said, unsaid = create(first, name="Second and Co"), create(first, OP2, "Third and Co")
    assert read(first, "/v1/agents", limit=200)["agents"] == [] and organisation(first)["practice"] is None
    ok(send(first, "/v1/settings", {"org_kind": "adviser"}))
    first.store.close()

    # Nobody has said what the second workspace is, so nothing is loaded into it by a guess.
    assert admin.main(["practice", unsaid]) == 1
    assert "what kind of organisation" in capsys.readouterr().err
    # An insurer's practice data does not go into a workspace that said it is an adviser.
    assert admin.main(["practice", said, "insurer"]) == 1
    assert "investment adviser" in capsys.readouterr().err.lower()
    assert admin.main(["practice", said]) == 0 and admin.main(["practice", unsaid, "utility"]) == 0
    assert "invented" in capsys.readouterr().out
    assert admin.main(["practice", unsaid, "bank"]) == 1

    second = _demo(tmp_path, monkeypatch)
    names = {a["display_name"] for a in read(second, "/v1/agents", limit=200)["agents"]}
    assert "Meeting Note Taker" in names and not [n for n in names if "Underwriting" in n or "Quote" in n]
    page = organisation(second)
    assert page["practice"]["kind"] == "adviser" and page["practice"]["differs"] is False
    assert "invented" in page["practice"]["says"] and "not your" in page["practice"]["says"]
    other = organisation(second, OP2)
    assert other["practice"]["kind"] == "utility" and other["kind"] is None and other["asked"] is True
    ok(send(second, "/v1/settings", {"org_kind": "healthcare"}, OP2))
    assert organisation(second, OP2)["practice"]["differs"] is True
    assert "start again in an empty workspace" in organisation(second, OP2)["practice"]["says"]
    second.store.close()


def test_g119_the_insurer_practice_function_refuses_a_workspace_that_said_it_is_something_else(own):
    ok(send(own, "/v1/settings", {"org_kind": "utility"}))
    with pytest.raises(ValueError, match="electric utility"):
        rf.seed_workspace(own.store, own.ws, own.clock())
    assert read(own, "/v1/agents", limit=200)["agents"] == []
    with pytest.raises(ValueError):
        fx.practice(own.store, "acct", own.clock(), "adviser")                    # a sample is nobody's to load into


# --- G-122 and G-125: what a workspace covers, and what it leaves out ------------------------------------------------

def test_g122_the_insurer_sample_says_which_lines_are_in_scope_and_that_claims_is_not_assessed(w):  # noqa: F811
    page = boundary(w, "ins-cco")
    lines = {p["label"]: p for p in page["parts"] if p["kind"] == "line"}
    assert lines["Underwriting"]["state"] == "in_scope" and lines["Pricing"]["state"] == "in_scope"
    claims = lines["Claims"]
    assert claims["state"] == "no_source" and claims["state_words"] == "No source connected"
    assert "not a finding that" in claims["says"] and "clear" in claims["says"]
    assert [s["name"] for s in claims["systems"]] == ["Claims Triage Draft"]
    assert claims["recorded"]["by_says"] == "Priya Nair (sample person), Compliance officer"
    assert len(lines) >= 5                                                    # more of the business than underwriting
    assert page["can_change"] is False and "Claims" in page["says"]
    # A statement of scope changes nothing that was counted: the register is the same seventeen systems.
    assert len(read(w, "/v1/agents", "ins-cco", limit=200)["agents"]) == 17


def test_g125_the_utility_sample_marks_operational_technology_as_not_assessed_by_choice(w):  # noqa: F811
    who = "util-sec"
    page = boundary(w, who)
    zone = only(p for p in page["parts"] if p["kind"] == "zone" and p["state"] == "out_by_choice")
    assert "operational technology" in zone["label"].lower()
    assert zone["state_words"] == "Left out by choice"
    assert "not a finding that" in zone["says"] and "clear" in zone["says"]
    inside = only(zone["systems"])
    assert page["assets"][inside["id"]]["state"] == "out_by_choice"
    assert page["assets"][inside["id"]]["says"].startswith("It is inside \"") and "Nothing about it is read" in page["assets"][inside["id"]]["says"]
    corporate = only(p for p in page["parts"] if p["kind"] == "zone" and p["state"] == "in_scope")
    assert len(corporate["systems"]) >= 2
    # The finance assistant is outside the utility rule set on a recorded basis, and somebody else agreed.
    rows = read(w, "/v1/obligations", "util-cco")["applicability"]
    finance = only(r for r in rows if r["decision"] == "does_not_apply")
    assert finance["state"] == "reviewed" and finance["basis"]
    assert organisation(w, who)["kind"] == "utility"
    assert "North Basin" not in json.dumps(page) and "North Basin" not in w.store.tenant("utility").label


def test_industry_a_person_states_what_is_in_scope_and_a_part_left_out_is_never_shown_as_clear(own):
    staff(own, (SEC, "security"), (REV, "reviewer"))
    ok(register(own, [{"asset_key": "A-1", "name": "Plant log summarizer", "type": "agent", "purpose": "Summarises logs"}]))
    asset_id = only(a["id"] for a in read(own, "/v1/agents", limit=200)["agents"])
    assert boundary(own)["parts"] == [] and boundary(own)["can_change"] is True
    body = {"kind": "zone", "label": "Control room", "state": "out_by_choice",
            "note": "Only approved exports leave the control room", "asset_ids": [asset_id]}
    made = part(ok(send(own, "/v1/boundary", body, SEC, workspace=own.ws)), "Control room")
    assert made["revision"] == 1 and made["recorded"]["by"] == SEC and made["systems"][0]["id"] == asset_id
    assert made["state_words"] == "Left out by choice" and "not a finding that" in made["says"]
    assert boundary(own)["assets"][asset_id]["part"] == "Control room"
    # Said again, it is a new revision of the same part; the earlier one is kept.
    again = part(ok(send(own, "/v1/boundary", {**body, "state": "in_scope", "asset_ids": []})), "Control room")
    assert again["revision"] == 2 and again["systems"] == [] and len(again["history"]) == 2
    assert boundary(own)["assets"] == {}
    for bad in ({**body, "state": "clear"}, {**body, "kind": "country"}, {**body, "label": ""},
                {**body, "asset_ids": ["agt_" + "0" * 20]}):
        assert err(send(own, "/v1/boundary", bad))[0] in (400, 404), bad
    assert err(send(own, "/v1/boundary", body, REV, workspace=own.ws)) == (403, "forbidden")
    assert len(own.store.events(own.ws, "boundary_stated")) == 2


# --- G-123: the investment adviser ---------------------------------------------------------------------------------

def test_g123_the_adviser_sample_is_an_adviser_s_in_its_tools_rule_set_and_words(w):  # noqa: F811
    cco = "adv-cco"
    names = {a["display_name"] for a in read(w, "/v1/agents", cco, limit=200)["agents"]}
    assert {"Meeting Note Taker", "Client Email Drafting Assistant"} <= names
    assert not [n for n in names if re.search(r"underwrit|pricing|quote|claim", n, re.I)]
    packs = {p["id"]: p for p in read(w, "/v1/obligations", cco)["packs"]}
    assert packs["adviser-example"]["state"] == "active" and packs["insurer-example"]["state"] == "available"
    # One incident with two separate clocks: the provider's notice to the firm, and the firm's notice to clients.
    incident = only(read(w, "/v1/incidents", cco)["incidents"])
    opened = read(w, f"/v1/incidents/{incident['id']}", cco)
    clocks = {c["obligation"]["key"]: c for c in opened["clocks"]}
    assert clocks["provider-notice"]["legal_due_utc"] and clocks["individual-notice"]["legal_due_utc"]
    assert clocks["provider-notice"]["legal_due_utc"] != clocks["individual-notice"]["legal_due_utc"]
    page = organisation(w, cco)
    assert page["kind"] == "adviser" and page["rule_set"]["state"] == "switched_on"
    assert "not a regulator's examination" in page["notes"]["reports"]
    assert "two separate clocks" in page["notes"]["deadlines"]
    assert not re.search(r"underwrit|insurer", json.dumps([page["words"], page["notes"]]), re.I)
    # Each tool names the provider behind it, and a source says whether client information goes in.
    taker = only(a["id"] for a in read(w, "/v1/agents", cco, limit=200)["agents"] if a["display_name"] == "Meeting Note Taker")
    reach = json.dumps(read(w, f"/v1/assets/{taker}", cco))
    assert "service provider" in reach and "Client meeting recordings" in reach


# --- G-124: healthcare ---------------------------------------------------------------------------------------------

def test_g124_the_example_healthcare_rule_set_has_a_version_with_an_example_state_clock():
    versions = obligations.CATALOGUE["clinic-example"]["versions"]
    assert list(versions) == ["2026.1", "2026.2"]
    first, second = ({o["key"] for o in versions[v]["obligations"]} for v in versions)
    assert first < second and second - first == {"state-resident-notice", "state-regulator-notice"}
    for rule in versions["2026.2"]["obligations"]:
        if rule["key"].startswith("state-"):
            assert "example" in rule["citation"].lower() and rule["source_url"] is None
            assert rule["trigger"] == "discovered"


def test_g124_the_clinic_sample_follows_one_incident_from_discovery_to_a_recorded_assessment(w):  # noqa: F811
    privacy = "clinic-privacy"
    assert organisation(w, privacy)["kind"] == "healthcare"
    incident = only(read(w, "/v1/incidents", privacy)["incidents"])
    opened = read(w, f"/v1/incidents/{incident['id']}", privacy)
    assert {f["fact"] for f in opened["facts"]} >= {"discovered", "provider_aware"}
    clocks = {c["obligation"]["key"]: c for c in opened["clocks"]}
    # Federal and state example clocks, each from the discovery date, and the vendor's own duty to tell the clinic.
    assert {"individual-notice", "secretary-notice-annual", "state-resident-notice", "state-regulator-notice",
            "associate-notice"} <= set(clocks)
    assert clocks["individual-notice"]["legal_due_utc"] != clocks["state-resident-notice"]["legal_due_utc"]
    assert opened["population"]["potential"] > 0                                 # numbers only, never a list of people
    page = read(w, f"/v1/incidents/{incident['id']}/assessment", privacy)
    assert page["applies"] is True and [f["factor"] for f in page["factors"]] == list(FACTORS)
    assert all(f["finding"] and f["weight_words"] for f in page["factors"])
    assert page["recorded"]["by_says"].endswith("Privacy officer") and page["reading_words"]
    assert "not a legal conclusion" in page["says"].lower() and page["kept_in"]
    assert page["disclosures"] and all(set(d) == {"to", "on", "purpose", "people"} for d in page["disclosures"])
    assert page["can_record"] is False
    assert err(send(w, f"/v1/incidents/{incident['id']}/assessment", {"expected_revision": 1}, privacy))[0] == 403
    # Records language is there for a records manager to read.
    words = organisation(w, "clinic-records")
    assert "disposition" in words["notes"]["destruction"] and "legal hold" in words["notes"]["matters"]
    assert "retention schedule" in words["notes"]["retirement"]


def test_g124_a_person_records_the_four_factors_and_every_revision_is_kept(own):
    staff(own)
    roster(own)
    people = [p["id"] for p in read(own, "/v1/owners")["owners"] if p["status"] == "active"]
    ok(send(own, "/v1/profile", {"expected_revision": 0, "entity": "provider", "zone": "America/Denver"}, CCO,
            workspace=own.ws))
    ok(send(own, "/v1/obligations/packs", {"pack": "clinic-example", "version": "2026.2", "approver_id": people[0],
                                           "owner_id": people[1]}, LEGAL, workspace=own.ws))
    opened = ok(send(own, "/v1/incidents", {"pack": "clinic-example", "title": "Practice event (synthetic)",
                                            "event": "breach"}, CCO, workspace=own.ws))
    path = f"/v1/incidents/{opened['id']}/assessment"
    empty = read(own, path, CCO, workspace=own.ws)
    assert empty["applies"] is True and empty["revision"] == 0 and empty["recorded"] is None
    assert [f["factor"] for f in empty["factors"]] == list(FACTORS) and all(f["finding"] is None for f in empty["factors"])
    assert all(f["asks"] for f in empty["factors"]) and empty["can_record"] is True
    factors = [{"factor": name, "finding": f"What was found about {name}", "weight": "lower"} for name in FACTORS]
    body = {"expected_revision": 0, "factors": factors, "reading": "not_concluded",
            "kept_in": "Privacy office case file PF-12 (synthetic)"}
    for bad in ({**body, "factors": factors[:3]}, {**body, "reading": "safe"}, {**body, "kept_in": ""},
                {**body, "factors": [{**factors[0], "weight": "none"}, *factors[1:]]},
                {**body, "disclosures": [{"to": "A vendor", "on": "2026-12-20", "purpose": "Referral", "people": -1}]}):
        assert err(send(own, path, bad, CCO, workspace=own.ws)) == (400, "invalid_request"), bad
    first = ok(send(own, path, body, CCO, workspace=own.ws))
    assert first["revision"] == 1 and first["recorded"]["by"] == CCO and first["reading_words"] == "Not concluded yet"
    assert err(send(own, path, body, CCO, workspace=own.ws)) == (409, "stale_revision")
    second = ok(send(own, path, {**body, "expected_revision": 1, "reading": "low_probability", "disclosures": [
        {"to": "Referral vendor", "on": "2026-12-20", "purpose": "Unapproved destination", "people": 40}]},
        SEC, workspace=own.ws))
    assert second["revision"] == 2 and len(second["history"]) == 2 and second["disclosures"][0]["people"] == 40
    assert "counsel" in second["says"].lower() and "not a legal conclusion" in second["says"].lower()
    # Reading it needs the incident team; recording it needs the right to record on an incident.
    assert err(send(own, path, {**body, "expected_revision": 2}, AUD, workspace=own.ws)) == (403, "forbidden")
    assert status(own, path, OP)[0] == 403
    assert status(own, "/v1/incidents/inc_" + "0" * 20 + "/assessment", CCO, own.ws)[0] == 404


def test_g124_the_four_factors_belong_to_a_healthcare_incident_and_to_no_other(w):  # noqa: F811
    incident = only(read(w, "/v1/incidents", "ins-cco")["incidents"])
    page = read(w, f"/v1/incidents/{incident['id']}/assessment", "ins-cco")
    assert page["applies"] is False and page["factors"] == [] and "healthcare" in page["says"]


# --- the surface ------------------------------------------------------------------------------------------------

def test_industry_adds_reads_and_two_writes_and_no_tool_and_loads_no_fixture_by_request():
    mine = {op.name: op for op in OPERATIONS if op.name in (
        "organisation_get", "boundary_get", "boundary_save", "assessment_get", "assessment_record")}
    assert len(mine) == 5 and not set(mine) & set(MCP_TOOLS)
    assert {n for n, op in mine.items() if op.method == "POST"} == {"boundary_save", "assessment_record"}
    assert not [op.name for op in OPERATIONS if re.search(r"practice|seed|fixture", op.name + op.path)]
    # Every organisation in the new samples is invented here: none carries a name from the planning documents.
    labels = " ".join(t["label"] for t in fx.tenants())
    assert not re.search(r"Cedar Bay|Harbor Elm|Juniper Ridge|North Basin", labels)


# --- the console, in a real browser ----------------------------------------------------------------------------

@pytest.fixture(scope="module")
def seen():
    """Both browser phases of this package, against this process on loopback over a disposable store."""
    import subprocess
    import threading
    import time

    import uvicorn
    from fastapi.testclient import TestClient

    from deputyguard import synthetic as syn
    from deputyguard.rest import create_app

    from conftest import APP, CHROME, NODE, free_port, seeded_world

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

    def phase(name: str) -> dict:
        ran = subprocess.run([*script, f"industry:{name}"], capture_output=True, text=True, timeout=300)
        assert ran.returncode == 0, ran.stderr[-3000:] or ran.stdout[-3000:]
        return json.loads(ran.stdout)

    try:
        out = {"samples": phase("samples")}
        # A clinic's own workspace, set up on the server's side: nothing a browser can send chooses a plan, adds
        # a person or switches a rule set on without the right to.
        world.client = TestClient(create_app(world.store, world.service))
        world.ws = create(world, name="Harbor Line Clinic")
        plan(world, world.ws, "Professional")
        staff(world)
        roster(world)
        people = [p["id"] for p in read(world, "/v1/owners")["owners"] if p["status"] == "active"]
        ok(send(world, "/v1/profile", {"expected_revision": 0, "entity": "provider", "zone": "America/Denver"}, CCO))
        ok(send(world, "/v1/obligations/packs", {"pack": "clinic-example", "version": "2026.2",
                                                 "approver_id": people[0], "owner_id": people[1]}, LEGAL))
        ok(send(world, "/v1/incidents", {"pack": "clinic-example", "title": "Practice event (synthetic)",
                                         "event": "breach"}, CCO))
        out["kind"] = phase("kind")
        out["stored"] = {"kind": organisation(world)["kind"], "parts": boundary(world)["parts"],
                         "answers": [e.payload["value"] for e in world.store.events(world.ws, "setting_set")
                                     if e.subject == "org_kind"],
                         "events": len(world.store.events(world.ws, "assessment_recorded"))}
        yield out
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_industry_console_the_first_screen_offers_a_sample_for_each_kind_and_each_reads_as_its_own(seen):
    s = seen["samples"]
    assert s["start"]["kinds"] == ["Small business or studio", "Investment adviser", "Healthcare provider", "Electric utility"]
    assert {"#/today?as=studio-it", "#/today?as=adv-cco", "#/today?as=clinic-privacy", "#/today?as=util-sec"} <= set(s["start"]["links"])
    assert s["start"]["view_as"] == ["IT", "Compliance", "Counsel", "Internal audit", "A one-page brief"]   # as before
    assert s["studio"]["line"].startswith("Small business or studio") and s["studio"]["asked"] is False
    assert "Wren & Tamsin Studio" in s["studio"]["workspace"]
    assert s["adviser"]["line"].startswith("Investment adviser") and "switched on by counsel" in s["adviser"]["line"]
    assert "not a regulator's examination" in s["adviser"]["reports"]
    assert "two separate clocks" in s["adviser"]["deadlines"]
    clinic = s["clinic"]
    assert len(clinic["factors"]) == 4 and "not a legal conclusion" in clinic["says"].lower()
    assert "Odalys Brennan (sample person), Privacy officer" in clinic["recorded"]
    assert clinic["form"] is False and clinic["disclosures"] is True and "discovery date" in clinic["note"]
    utility = s["utility"]
    assert "Left out by choice" in utility["states"] and "In scope" in utility["states"]
    assert any("not a finding that" in line for line in utility["says"])
    assert utility["system"].startswith("Left out by choice")
    assert "Claims · Line of business" in s["insurer"]["parts"] and "not a finding that" in s["insurer"]["claims"]
    # A sample is read-only: no button, no write, no dead control, nothing fetched from anywhere else.
    assert s["insurer_line"]["tables"] == 0 and "Claims" in s["insurer_line"]["says"] and s["insurer_line"]["href"].startswith("#/inventory/coverage")
    assert s["insurer"]["buttons"] == [] and s["writes"] == [] and s["dead_controls"] == []
    assert s["requests_elsewhere"] == [] and s["console_errors"] == []


def test_industry_console_the_question_is_asked_once_with_nothing_chosen_and_the_answer_is_kept(seen):
    k = seen["kind"]
    assert k["asked"]["chosen"] == 0 and k["asked"]["line"] is False and len(k["asked"]["kinds"]) == 7
    assert "choose one" in k["asked"]["unanswered"]
    assert k["answered"]["line"].startswith("Healthcare provider") and "not switched on" not in k["answered"]["line"]
    assert k["answered"]["sample"] == "#/today?as=clinic-it"
    assert "healthcare provider" in k["settings"]["kind"] and k["settings"]["picked"] == "healthcare"
    # The answer was corrected once, in Settings: both answers are kept and the later one is what the workspace is.
    assert seen["stored"]["answers"] == ["healthcare", "small_business"] and seen["stored"]["kind"] == "small_business"
    assert "small business or studio" in k["corrected"]
    # A small business is pointed at sample files that look like a studio, on the screen where files are chosen.
    assert k["files"].startswith("Small business or studio") and "samples/studio" in k["files"]
    assert "studio-devices.csv" in k["files"] and "invented" in k["files"]
    assert any("Imaging network" in row and "Left out by choice" in row for row in k["stated"])
    assert k["stated_line"].startswith("1 part of the organisation stated, 1 not assessed: Imaging network.")
    assert [p["state"] for p in seen["stored"]["parts"]] == ["out_by_choice"]
    assert k["dead_controls"] == [] and k["console_errors"] == [] and k["requests_elsewhere"] == []


def test_industry_console_a_compliance_officer_records_the_four_factors_on_the_incident_page(seen):
    k = seen["kind"]
    assert "No risk assessment has been recorded" in k["before"]["empty"] and len(k["before"]["questions"]) == 4
    assert "a low probability cannot be shown" in k["after"]["reading"] and "Case file PF-7" in k["after"]["reading"]
    # The local compliance sign-in gave no name, and the record says exactly that.
    assert "by the compliance officer role, no person recorded" in k["after"]["recorded"]
    assert k["after"]["disclosures"] == ["A vendor (synthetic)", "Sun 20 Dec 2026", "Routing", "12"]
    assert seen["stored"]["events"] == 1
    assert sorted(set(k["writes"])) == ["POST /v1/boundary", "POST /v1/incidents/{id}/assessment", "POST /v1/settings"]
