"""Package ``casework`` of the next build: the work inside a case, from the screens of the role that owns each step
(owner's review, LIF-3, QUE-4 to QUE-6, workflows W3, W5, W6, W7 and W8, findings F12, F16 and F17).

Everything is over REST in a workspace of the operator's own that holds the insurer's synthetic records, with one
stand-in per role. The console's part is driven in headless Chrome at the end of this file, by
``web-tests/phase-casework.mjs``. Nothing is sent, nothing is changed anywhere else, and every sample is read-only.
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from deputyguard import accounts
from deputyguard import regulated_fixture as rf
from deputyguard import synthetic as syn
from deputyguard.domain import iso
from deputyguard.rest import create_app

from conftest import APP, CHROME, NODE, free_port, seeded_world

ROLES = {"compliance": "compliance", "counsel": "legal", "auditor": "auditor", "risk": "risk", "owner": "owner",
         "security": "security", "reviewer": "reviewer", "records": "records"}
NAMES = {"operator": "Dana Whitfield", "compliance": "Priya Nair", "counsel": "Marcus Oyelaran", "auditor": "Ines Duarte",
         "risk": "Leila Haddad", "owner": "Imani Castellanos", "security": "Tobias Renner", "reviewer": "Grace Obi",
         "records": "Hugo Lindgren"}
TESTING = ("validation", "bias_testing", "drift_monitoring")


def auth(principal: str, workspace: str | None = None) -> dict:
    headers = {"Authorization": f"Bearer {syn.fixture_token(principal)}"}
    if workspace:
        headers["X-DeputyGuard-Workspace"] = workspace
    return headers


class Desk:
    """One workspace of the operator's own, and a stand-in in each role."""

    def __init__(self, *, plan: str = "Professional") -> None:
        self.world = seeded_world()
        accounts.seed_operators(self.world.store)
        self.client = TestClient(create_app(self.world.store, self.world.service))
        self.post("/v1/account/name", {"name": NAMES["operator"]}, "operator")
        made = self.post("/v1/workspaces", {"name": "Harbor Line Mutual"}, "operator")
        self.ws = made["workspace"]["id"]
        accounts.set_plan(self.world.store, self.ws, plan, now=self.world.clock())
        rf.seed_workspace(self.world.store, self.ws, self.world.clock())
        for who, role in ROLES.items():
            accounts.grant(self.world.store, self.ws, who, role, actor="operator", now=self.world.clock())
            self.post("/v1/account/name", {"name": NAMES[who]}, who)

    def get(self, path: str, who: str = "operator", **params):
        found = self.client.get(path, params=params, headers=auth(who))
        assert found.status_code == 200, (who, path, found.status_code, found.text[:400])
        return found.json()

    def post(self, path: str, body: dict, who: str = "operator"):
        made = self.client.post(path, json=body, headers=auth(who))
        assert made.status_code in (200, 201), (who, path, made.status_code, made.text[:400])
        return made.json()

    def refused(self, path: str, body: dict, who: str) -> tuple[int, str]:
        made = self.client.post(path, json=body, headers=auth(who))
        assert made.status_code >= 400, (who, path, made.text[:300])
        return made.status_code, made.json()["error"]["code"]

    def person(self, name: str) -> str:
        return next(p["id"] for p in self.get("/v1/owners")["owners"] if p["display_name"] == name)

    def system(self, key: str) -> dict:
        return next(a for a in self.get("/v1/agents", limit=200)["agents"] if a["key"] == key)

    def is_person(self, who: str, name: str) -> None:
        """The IT operator says which person on the staff list a sign-in is."""
        self.post(f"/v1/people/records/{self.person(name)}/access", {"sign_in": who})

    def later(self, **delta) -> None:
        self.world.clock.set((self.world.clock() + timedelta(**delta)).strftime("%Y-%m-%dT%H:%M:%SZ"))

    def bench(self, who: str) -> dict:
        return self.get("/v1/me/workbench", who)

    def row(self, who: str, ends: str, tab: str | None = None) -> dict | None:
        return next((r for r in self.bench(who)["rows"] if r["id"].endswith(ends) and tab in (None, r["tab"])), None)

    def next(self, who: str, kind: str, ident: str) -> dict:
        return self.get("/v1/cases/next-step", who, kind=kind, case_id=ident)

    # -- the insurer's rule set, switched on by counsel --

    def rule_set(self) -> "Desk":
        self.post("/v1/profile", {"expected_revision": 0, "entity": "insurer", "zone": "America/New_York",
                                  "jurisdictions": ["US-NY"], "responsible_official_id": self.person("Soren Halvorsen")},
                  "compliance")
        packs = self.get("/v1/obligations", "counsel")["packs"]
        self.pack = next(p for p in packs if p["entity"] == "insurer")
        self.post("/v1/obligations/packs", {"pack": self.pack["id"], "version": self.pack["versions"][-1],
                                            "approver_id": self.person("Soren Halvorsen"),
                                            "owner_id": self.person("Mei-Lin Abernathy")}, "counsel")
        return self

    def rows(self, state: str | None = None, who: str = "compliance") -> list[dict]:
        found = self.get("/v1/obligations", who)["applicability"]
        return [r for r in found if state in (None, r["state"])]

    def decide(self, keys, decision: str, who: str = "compliance", **more) -> dict:
        ids = [r["asset"]["id"] for r in self.rows() if r["asset"]["key"] in keys]
        body = {"items": [{"asset_id": i} for i in ids], "pack": self.pack["id"], "decision": decision,
                "basis": "Read against the systems list and its purpose", **more}
        if decision != "unknown":
            body.setdefault("activity", "underwriting_pricing" if decision == "applies" else "other")
        return self.post("/v1/applicability/decisions", body, who)


@pytest.fixture
def desk() -> Desk:
    return Desk()


@pytest.fixture
def ruled(desk) -> Desk:
    return desk.rule_set()


# -- W3, LIF-3: a rule-set decision is a task, and the count can reach zero ----------------------------------------------

def test_w3_every_system_reaches_a_checked_decision_from_the_not_assessed_view(ruled):
    d = ruled
    waiting = d.rows("not_assessed")
    assert len(waiting) == 17
    task = d.row("compliance", ":assess", "needs")
    assert "17 systems" in task["ask"] and task["action"]["label"] == "Assess"
    assert task["action"]["href"] == "/obligations" and task["action"]["query"] == {"show": "not_assessed", "at": "assess-form"}

    # Applies names what is expected of each system: a person and a date for every piece of evidence.
    applied = d.decide(["UW-07", "UW-12"], "applies", evidence_due="2027-01-29")
    assert (applied["recorded"], applied["evidence_requests"]) == (2, 6)
    owed = [o for o in d.get("/v1/assurance-evidence", "compliance")["owed"] if o["area"] == "testing"]
    assert {(o["asset"]["key"], o["kind"]) for o in owed} == {(k, t) for k in ("UW-07", "UW-12") for t in TESTING}
    assert {(o["asset"]["key"], o["who"], o["due"]) for o in owed} == {
        ("UW-07", "Dana Okafor", "2027-01-29"), ("UW-12", "Priya Venkataraman", "2027-01-29")}    # its own accountable owner
    assert all(o["state"] == "asked" for o in owed)                                              # nothing is met by default
    named = d.decide(["UW-15"], "applies", evidence_due="2027-01-20", evidence_owner_id=d.person("Tomas Lindqvist"))
    assert named["evidence_requests"] == 3

    routed = d.decide(["UW-11"], "unknown")
    assert routed["recorded"] == 1 and routed["evidence_requests"] == 0
    rest = [r["asset"]["key"] for r in d.rows("not_assessed")]
    assert d.decide(rest, "does_not_apply")["recorded"] == 13
    assert d.rows("not_assessed") == [] and d.row("compliance", ":assess") is None

    # Counsel answers the routed question from Needs you, and nobody else settles it meanwhile.
    question = d.row("counsel", ":applicability", "needs")
    assert question["action"]["label"] == "Answer" and question["action"]["query"]["at"] == "assess-form"
    asset = question["object"]["id"]
    body = {"items": [{"asset_id": asset}], "pack": d.pack["id"], "decision": "does_not_apply", "activity": "other", "basis": "Memo"}
    assert d.refused("/v1/applicability/decisions", body, "compliance") == (409, "routed")
    d.post("/v1/applicability/decisions", body, "counsel")
    assert d.row("counsel", ":applicability") is None

    # The second check is somebody else's. The person who decided cannot make it, whatever role they hold.
    mine = d.row("counsel", ":second_check", "needs")
    assert "16" in mine["ask"] and mine["action"]["query"]["show"] == "decided"
    ids = [{"id": r["id"], "revision": r["revision"]} for r in d.rows("decided")]
    assert d.refused("/v1/applicability/second-checks", {"items": ids}, "compliance") == (409, "own_decision")
    assert len(d.rows("decided")) == 17                                                            # all or none
    checked = d.post("/v1/applicability/second-checks",
                     {"items": [i for i in ids if i["id"] != next(r["id"] for r in d.rows("decided") if r["asset"]["key"] == "UW-11")]}, "counsel")
    assert checked["recorded"] == 16
    theirs = d.row("compliance", ":second_check", "needs")
    assert "1 rule-set decision" in theirs["ask"]                                                   # counsel's own answer goes to somebody else
    last = d.rows("decided")
    d.post("/v1/applicability/second-checks", {"items": [{"id": last[0]["id"], "revision": last[0]["revision"]}]}, "compliance")
    assert {r["state"] for r in d.rows()} == {"reviewed"} and all(r["decided_by"] != r["reviewed_by"] for r in d.rows())


def test_w3_refusals_record_nothing(ruled):
    d = ruled
    ids = {r["asset"]["key"]: r["asset"]["id"] for r in d.rows()}
    base = {"items": [{"asset_id": ids["UW-07"]}, {"asset_id": ids["UW-12"]}], "pack": d.pack["id"], "basis": "Read"}
    path = "/v1/applicability/decisions"
    applies = {**base, "decision": "applies", "activity": "underwriting_pricing", "evidence_due": "2027-01-29"}
    for who in ("operator", "auditor", "owner", "risk", "reviewer", "security"):
        assert d.refused(path, applies, who) == (403, "forbidden")
    assert d.refused(path, {**applies, "evidence_due": None}, "compliance")[0] == 400                # each request has a date
    assert d.refused(path, {**applies, "evidence_due": "2026-12-01"}, "compliance") == (400, "invalid_request")
    assert d.refused(path, {**applies, "activity": "other"}, "compliance") == (409, "activity_not_covered")
    assert d.refused(path, {**applies, "basis": " "}, "compliance") == (400, "invalid_request")
    assert d.refused(path, {**applies, "items": []}, "compliance") == (400, "invalid_request")
    assert d.refused(path, {**applies, "items": [{"asset_id": ids["UW-07"]}, {"asset_id": "agt_" + "0" * 20}]}, "compliance") == (404, "not_found")
    other = d.get("/v1/agents", "ins-cco", limit=5)["agents"][0]["id"]                               # another tenant's system
    if other not in ids.values():
        assert d.refused(path, {**applies, "items": [{"asset_id": other}]}, "compliance") == (404, "not_found")
    assert len(d.rows("not_assessed")) == 17 and d.get("/v1/assurance-evidence", "compliance")["summary"]["testing"]["asked"] == 0
    # A sample is read-only for every one of its people.
    sample = d.get("/v1/obligations", "ins-cco")["applicability"]
    assert d.refused(path, {**applies, "items": [{"asset_id": sample[0]["asset"]["id"]}]}, "ins-cco")[0] == 403


# -- W6, F16, F17: from an evidence gap to an accepted risk and its retest -----------------------------------------------

def owed(d: Desk, state: str | None = None) -> list[dict]:
    return [o for o in d.get("/v1/assurance-evidence", "compliance")["owed"] if state in (None, o["state"])]


@pytest.fixture
def gaps(ruled) -> Desk:
    """Three systems under the rule set and nobody asked for anything: nine pieces of testing and three of oversight."""
    d = ruled
    for key in ("UW-07", "UW-12", "UW-15"):
        asset = next(r["asset"]["id"] for r in d.rows() if r["asset"]["key"] == key)
        d.post("/v1/applicability", {"asset_id": asset, "pack": d.pack["id"], "decision": "applies", "activity": "underwriting_pricing", "basis": "Read"}, "compliance")
    return d


def assign(d: Desk, items: list[dict], owner: str, due: str = "2027-01-15", who: str = "compliance") -> dict:
    return d.post("/v1/evidence-owed/assignments", {"items": [
        {"kind": i["kind"], "owner_id": d.person(owner), "due": due, **({"asset_id": i["asset"]["id"]} if i["asset"] else {})} for i in items]}, who)


def test_w6_an_evidence_gap_goes_from_a_named_person_to_an_accepted_risk_and_its_retest(gaps):
    d = gaps
    row = d.row("compliance", ":assign", "needs")
    assert row["ask"] == "Assign 12 evidence requests"
    assert row["action"] == {"label": "Assign", "href": "/assurance/evidence", "query": {"at": "assign-owed"}}
    made = assign(d, owed(d, "not_on_record"), "Imani Castellanos")
    assert made["recorded"] == 12 and owed(d, "not_on_record") == [] and d.row("compliance", ":assign") is None

    # The person asked sees it on their own workbench once IT has said which sign-in is theirs, whatever their role.
    assert d.get("/v1/me/asked", "owner")["items"] == []
    d.is_person("owner", "Imani Castellanos")
    asked = d.get("/v1/me/asked", "owner")["items"]
    assert len(asked) == 12 and {a["type"] for a in asked} == {"evidence"}
    mine = [r for r in d.bench("owner")["rows"] if r["id"].endswith(":supply") and r["tab"] == "needs"]
    assert len(mine) == 12 and mine[0]["due"] == "2027-01-15" and mine[0]["action"]["href"] == "/mine"
    assert mine[0]["action"]["query"]["at"].startswith("asked-") and mine[0]["action"]["label"] == "Answer"

    # A reference is attached by the person asked, under their own name, and is not verified.
    first, second = (next(a for a in asked if a["kind"] == k and a["asset"]["key"] == "UW-07") for k in ("validation", "bias_testing"))
    answer = "/v1/evidence-owed/answers"
    supplied = {"kind": first["kind"], "asset_id": first["asset"]["id"], "response": "supplied", "reference": "Model file MF-07, section 3", "dated": "2026-11-30"}
    d.post(answer, supplied, "owner")
    record = next(r for r in d.get("/v1/assurance-evidence", "compliance")["testing"] if r["kind"] == "validation" and r["asset"]["key"] == "UW-07")
    assert record["state"] == "on_record" and "Imani Castellanos" in record["entered"]["basis"] and "not verified" in record["entered"]["basis"]

    # Or they say that it cannot be supplied, and why. That supplies nothing: it is still owed.
    gap = {"kind": second["kind"], "asset_id": second["asset"]["id"]}
    opening = {**gap, "owner_id": d.person("Dana Okafor"), "interim_protection": "A second underwriter reads every declined quote", "due": "2027-02-12"}
    assert d.refused("/v1/evidence-owed/exceptions", opening, "compliance") == (409, "still_asked")
    d.post(answer, {**gap, "response": "cannot_supply", "reason": "The vendor ran no such test"}, "owner")
    still = next(o for o in owed(d) if o["kind"] == "bias_testing" and o["asset"]["key"] == "UW-07")
    assert still["state"] == "asked" and still["cannot"]["reason"] == "The vendor ran no such test"
    chase = d.row("compliance", ":chase", "needs")
    assert "cannot be supplied" in chase["ask"] and chase["action"]["label"] == "Open an exception case"

    for who in ("operator", "owner", "risk", "auditor", "counsel"):
        assert d.refused("/v1/evidence-owed/exceptions", opening, who) == (403, "forbidden")
    case = d.post("/v1/evidence-owed/exceptions", opening, "compliance")
    assert case["number"] == "EXC-0001" and case["exam"] is None and case["decision"] is None
    assert "unfair outcomes" in case["gap_says"].lower() and case["about"]["href"] == f"/asset/{second['asset']['id']}"
    assert d.post("/v1/evidence-owed/exceptions", opening, "compliance")["replayed"] is True

    # The risk owner decides. The compliance officer who opened it does not, once somebody holds that role.
    path = f"/v1/exceptions/{case['id']}"
    accept = {"expected_revision": case["revision"], "outcome": "risk_accepted", "until": "2027-03-31", "retest_due": "2027-03-01",
              "note": "The vendor has committed to a test by March"}
    assert d.refused(path + "/decision", accept, "compliance") == (409, "risk_owner_decides")
    assert d.refused(path + "/decision", accept, "auditor") == (403, "forbidden")
    row = d.row("risk", ":exception", "needs")
    assert row["action"]["href"] == f"/exception/{case['id']}" and row["action"]["query"] == {"at": "accept-risk"}
    refusal = d.post(path + "/decision", {"expected_revision": case["revision"], "outcome": "risk_refused", "note": "Not without a test"}, "risk")
    assert refusal["state"] == "open" and refusal["refused"]["note"] == "Not without a test" and "refused" in refusal["history"][-1]["text"].lower()
    assert d.row("compliance", ":exception", "needs") is not None                                   # a refusal goes back to who opened it
    accepted = d.post(path + "/decision", {**accept, "expected_revision": refusal["revision"]}, "risk")
    assert (accepted["state"], accepted["accepted_until"], accepted["retest_due"], accepted["refused"]) == ("risk_accepted", "2027-03-31", "2027-03-01", None)
    assert next(o for o in owed(d) if o["kind"] == "bias_testing" and o["asset"]["key"] == "UW-07")["state"] == "asked"   # still a gap

    # The retest is recorded by someone who did not open, decide or close it.
    retest = {"expected_revision": accepted["revision"], "result": "passed", "note": "Read ten declined quotes: a second reader signed each"}
    for who in ("compliance", "risk"):
        assert d.refused(path + "/retests", retest, who) == (403, "forbidden")
    assert d.row("auditor", ":exception", "needs")["action"]["query"] == {"at": "retest-form"}
    done = d.post(path + "/retests", retest, "auditor")
    assert done["retests"][-1]["result"] == "passed" and done["state"] == "risk_accepted"
    failed = d.post(path + "/retests", {**retest, "expected_revision": done["revision"], "result": "failed", "note": "Nobody read them"}, "auditor")
    assert failed["state"] == "open"                                                                # what the acceptance stood on is not there


def test_w6_the_person_asked_answers_and_nobody_else_does(gaps):
    d = gaps
    item = owed(d, "not_on_record")[0]
    body = {"kind": item["kind"], "asset_id": item["asset"]["id"], "response": "cannot_supply", "reason": "Not kept"}
    answer = "/v1/evidence-owed/answers"
    assert d.refused(answer, body, "compliance") == (409, "not_asked")
    assign(d, [item], "Imani Castellanos")
    d.is_person("owner", "Imani Castellanos")
    d.is_person("reviewer", "Tomas Lindqvist")
    for who in ("reviewer", "operator", "auditor", "security"):
        assert d.refused(answer, body, who) == (403, "forbidden")
    assert d.refused(answer, {**body, "reason": None}, "owner") == (400, "invalid_request")
    assert d.refused(answer, {**body, "response": "supplied"}, "owner") == (400, "invalid_request")
    # A compliance officer may write down what the person said. The record says who typed it and for whom.
    page = d.post(answer, body, "compliance")
    cannot = next(o for o in page["owed"] if o["kind"] == item["kind"] and o["asset"] == item["asset"])["cannot"]
    assert cannot["by_says"].startswith("Priya Nair") and "for Imani Castellanos" in cannot["says"]
    # Assigning is the compliance officer's. All of a list is recorded, or none of it.
    owner = d.person("Dana Okafor")
    rows = [{"kind": "validation", "asset_id": item["asset"]["id"], "owner_id": owner, "due": "2027-01-15"}, {"kind": "validation", "asset_id": item["asset"]["id"], "owner_id": owner, "due": "2020-01-01"}]
    assert d.refused("/v1/evidence-owed/assignments", {"items": rows}, "compliance") == (400, "invalid_request")
    assert d.refused("/v1/evidence-owed/assignments", {"items": rows[:1]}, "operator") == (403, "forbidden")
    assert d.refused("/v1/evidence-owed/assignments", {"items": rows[:1]}, "ins-cco")[0] == 403
    assert len(owed(d, "asked")) == 1


def test_w6_the_nine_items_of_the_sample_are_on_the_form_and_cannot_be_recorded_there(desk):
    d = desk
    row = next(r for r in d.bench("ins-cco")["rows"] if r["id"].endswith(":assign"))
    assert row["ask"] == "Assign 9 evidence requests" and row["action"]["query"] == {"at": "assign-owed"}
    page = d.get("/v1/assurance-evidence", "ins-cco")
    assert sum(o["state"] == "not_on_record" for o in page["owed"]) == 9 and page["can"]["ask"] is False


def test_w6_without_a_risk_owner_the_compliance_officer_records_the_decision_as_before(gaps):
    d = gaps
    accounts.revoke(d.world.store, d.ws, "risk", actor="operator", now=d.world.clock())
    item = owed(d, "not_on_record")[0]
    gap = {"kind": item["kind"], "asset_id": item["asset"]["id"]}
    assign(d, [item], "Imani Castellanos")
    d.post("/v1/evidence-owed/answers", {**gap, "response": "cannot_supply", "reason": "Not kept"}, "compliance")
    case = d.post("/v1/evidence-owed/exceptions", {**gap, "owner_id": d.person("Dana Okafor"), "interim_protection": "Read by hand", "due": "2027-02-12"}, "compliance")
    said = d.post(f"/v1/exceptions/{case['id']}/decision", {"expected_revision": 1, "outcome": "risk_accepted", "until": "2027-03-31", "note": "The owner's email of today"}, "compliance")
    assert said["state"] == "risk_accepted" and said["retest_due"] == "2027-03-31"                  # no date given: the day it ends


# -- W5, F12: an incident with a legal deadline ---------------------------------------------------------------------------

@pytest.fixture
def incident(ruled) -> tuple[Desk, str]:
    d = ruled
    made = d.post("/v1/incidents", {"pack": d.pack["id"], "title": "Vendor file left open", "event": "cyber_incident"}, "compliance")
    got = d.post(f"/v1/incidents/{made['id']}/record", {"expected_revision": 0, "reason": "What is known now", "facts": [
        {"fact": "determined", "at": iso(d.world.clock() - timedelta(hours=5))}]}, "compliance")
    assert any(c["legal_due_utc"] for c in got["clocks"])
    return d, made["id"]


def test_w5_a_named_sender_records_the_notice_and_the_clock_closes_as_met(incident):
    d, ident = incident
    inc = d.get(f"/v1/incidents/{ident}", "compliance")
    clock = min((c for c in inc["clocks"] if c["legal_due_utc"]), key=lambda c: c["legal_due_utc"])
    assert inc["account"] is None and inc["next"]["sender"] is None
    row = d.row("compliance", ":incident_notice", "needs")
    assert row["action"] == {"label": "Name sender", "href": f"/incident/{ident}", "query": {"at": "notice-plan"}}

    path = f"/v1/incidents/{ident}/notice-plan"
    sender = d.person("Rafael Mbeki")
    for who in ("operator", "counsel", "auditor", "owner"):
        assert d.refused(path, {"sender_id": sender}, who) == (403, "forbidden")
    late = {"targets": [{"clock_id": clock["id"], "at": "2027-12-01T09:00"}]}
    assert d.refused(path, late, "compliance") == (400, "invalid_request")                          # a target is never after the legal date
    assert d.refused(path, {}, "compliance") == (400, "invalid_request")
    planned = d.post(path, {"sender_id": sender, "targets": [{"clock_id": clock["id"], "at": "2026-12-28T17:00"}]}, "compliance")
    after = next(c for c in planned["clocks"] if c["id"] == clock["id"])
    assert planned["next"]["sender"] == "Rafael Mbeki" and after["internal_target_local"].startswith("2026-12-28T17:00")
    assert (after["legal_due_utc"], after["status"]) == (clock["legal_due_utc"], clock["status"])   # the legal date is the legal date
    assert any("Rafael Mbeki" in line["text"] for line in planned["chronology"])

    step = d.next("counsel", "incident", ident)
    assert step["steps"][0]["mine"] and step["steps"][0]["control"] == "review-row" and "calculation" in step["steps"][0]["ask"]
    d.post(f"/v1/incidents/{ident}/review", {"calculation": planned["calculations"][-1]["number"], "outcome": "confirmed"}, "counsel")

    # The sender may hold any role. They see the notice they send and nothing else of the incident.
    d.is_person("owner", "Rafael Mbeki")
    assert d.client.get(f"/v1/incidents/{ident}", headers=auth("owner")).status_code == 403
    asked = [a for a in d.get("/v1/me/asked", "owner")["items"] if a["type"] == "notice"]
    first = next(a for a in asked if a["clock_id"] == clock["id"])
    assert "Vendor file left open" not in json.dumps(asked) and "DeputyGuard sends nothing" in first["why"]
    mine = next(r for r in d.bench("owner")["rows"] if r["id"].endswith(":incident_notice"))
    assert mine["tab"] == "needs" and mine["legal"] and mine["action"]["label"] == "Record that it went"
    receipt = {"done_at": "2026-12-28T08:45", "reference": "Portal receipt 44-1182"}
    assert d.refused(f"/v1/deadlines/{clock['id']}/receipt", receipt, "reviewer") == (403, "forbidden")
    assert d.refused(f"/v1/deadlines/{clock['id']}/receipt", {"done_at": "2026-12-28T08:45"}, "owner") == (400, "invalid_request")
    said = d.post(f"/v1/deadlines/{clock['id']}/receipt", receipt, "owner")
    assert "Vendor file left open" not in json.dumps(said)                                          # the answer gives away no more than the ask
    done = next(c for c in d.get(f"/v1/incidents/{ident}", "compliance")["clocks"] if c["id"] == clock["id"])
    assert done["status"] == "met" and done["receipt"]["reference"] == "Portal receipt 44-1182" and done["receipt"]["submitted_by_deputyguard"] is False
    assert all(a["clock_id"] != clock["id"] for a in d.get("/v1/me/asked", "owner")["items"] if a["type"] == "notice")


def test_w5_the_account_and_the_plan_name_one_sender(incident):
    d, ident = incident
    d.post(f"/v1/incidents/{ident}/notice-plan", {"sender_id": d.person("Rafael Mbeki")}, "compliance")
    kept = d.post(f"/v1/incidents/{ident}/account", {"what_happened": "A vendor left a file open"}, "security")
    assert kept["account"]["sender"]["name"] == "Rafael Mbeki" == kept["next"]["sender"]
    changed = d.post(f"/v1/incidents/{ident}/account", {"sender_id": d.person("Dana Okafor")}, "security")
    assert changed["next"]["sender"] == "Dana Okafor"
    again = d.post(f"/v1/incidents/{ident}/notice-plan", {"sender_id": d.person("Tomas Lindqvist")}, "compliance")
    assert again["account"]["sender"]["name"] == "Tomas Lindqvist" == again["next"]["sender"]
