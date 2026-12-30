"""Package ``casework`` of the next build: the work inside a case, from the screens of the role that owns each step
(owner's review, LIF-3, QUE-4 to QUE-6, workflows W3, W5, W6, W7 and W8, findings F12, F16 and F17).

Everything is over REST in a workspace of the operator's own that holds the insurer's synthetic records, with one
stand-in per role. The console's part is driven in headless Chrome at the end of this file, by
``web-tests/phase-casework.mjs``. Nothing is sent, nothing is changed anywhere else, and every sample is read-only.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from contextlib import contextmanager
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from deputyguard import accounts
from deputyguard import regulated_fixture as rf
from deputyguard import synthetic as syn
from deputyguard.domain import iso
from deputyguard.rest import create_app

from conftest import APP, CHROME, NODE, free_port, seeded_world
from test_dg02 import OP, ok, person_id, read, roster, send
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)
from test_dg03 import REV, err
from test_dg04 import at, build, contain, opened
from test_dg04 import q  # noqa: F401
from test_dg05 import approve as retire_approve
from test_dg05 import case as r_case
from test_dg05 import draft as retire_draft
from test_dg05 import settle, things, stamp, receipts
from test_dg05 import task as retire_task
from test_dg06 import (BACKUP, DAY, DESTROY, DETACH, clear, dcase, handed_off, pending_backup, proof, request, sign,
                       take)
from test_dg06 import p  # noqa: F401
from test_dg06 import row as d_row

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
    # The Assessment panel and the quick action both land on the form, with the rows that are not assessed.
    to_form = ("/obligations", {"show": "not_assessed", "at": "assess-form"})
    assert next((q["href"], q["query"]) for q in d.bench("compliance")["quick_actions"] if q["label"] == "Assess a system") == to_form

    def not_assessed():
        return next(m for m in d.bench("compliance")["modules"] if m["key"] == "assessment")["lines"][0]
    line = not_assessed()
    assert line["text"] == "17 not assessed" and (line["href"], line["query"]) == to_form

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
    assert d.rows("not_assessed") == [] and not_assessed()["text"] == "0 not assessed"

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


# -- W7: an owner leaves ---------------------------------------------------------------------------------------------------

def step(world, kind: str, ident: str, who: str = OP) -> dict:
    return read(world, "/v1/cases/next-step", who, kind=kind, case_id=ident)


def keys(world, kind: str, ident: str, who: str = OP) -> list[str]:
    return [s["key"] for s in step(world, kind, ident, who)["steps"]]


@pytest.fixture
def leaving(q):  # noqa: F811
    """Ana Ruiz is leaving and is accountable for both systems. Cy Okoro signs in as a business owner."""
    contracted = {a["key"]: a["id"] for a in read(q, "/v1/agents", limit=50)["agents"]}
    q.assets = contracted
    accounts.grant(q.store, q.ws, "owner", "owner", actor="fixture", now=q.clock())
    ok(send(q, f"/v1/owners/{q.cy}/sign-in", {"member": "owner"}))
    q.off = ok(send(q, f"/v1/owners/{q.ana}/offboarding", {"last_day": "2027-01-15"}))
    return q


def test_w7_each_system_gets_one_outcome_the_new_owner_accepts_and_a_newer_staff_list_confirms_it(leaving):
    w7 = leaving
    path = f"/v1/offboardings/{w7.off['id']}/outcomes"
    systems = w7.off["systems"]
    assert systems and all(x["outcome"] is None for x in systems)
    first = systems[0]["asset"]["id"]
    due = step(w7, "offboarding", w7.off["id"])["steps"][0]
    assert due["key"] == "outcomes" and due["mine"] and due["control"] == "off-outcomes" and due["due"] == "2027-01-15"
    assert err(send(w7, path, {"asset_id": first, "outcome": "transfer", "new_owner_id": w7.cy}, REV)) == (403, "forbidden")
    assert err(send(w7, path, {"asset_id": first, "outcome": "transfer", "new_owner_id": w7.ana})) == (400, "invalid_request")
    assert err(send(w7, path, {"asset_id": first, "outcome": "transfer"}))[0] == 400
    assert err(send(w7, path, {"asset_id": first, "outcome": "delete"})) == (400, "invalid_request")

    # Confirm first keeps what has to be known. It settles nothing.
    assert err(send(w7, path, {"asset_id": first, "outcome": "confirm_first"})) == (400, "invalid_request")
    waits = ok(send(w7, path, {"asset_id": first, "outcome": "confirm_first", "note": "Does payroll still read it?"}))
    assert waits["systems"][0]["settled"] is False and "Does payroll still read it?" in waits["systems"][0]["says"]
    assert "confirm_first" in keys(w7, "offboarding", w7.off["id"])

    # A transfer proposes the new owner. They accept from their own workbench: nobody accepts for them.
    asked = ok(send(w7, path, {"asset_id": first, "outcome": "transfer", "new_owner_id": w7.cy}))["systems"][0]
    assert asked["waits_on"] == "Cy Okoro" and asked["settled"] is False
    assert any(s["key"] == "accept" and s["who"]["says"] == "Cy Okoro" and not s["can"] for s in step(w7, "offboarding", w7.off["id"])["steps"])
    row = next(r for r in read(w7, "/v1/me/workbench", "owner")["rows"] if r["id"] == f"asset:{first}:acceptance")
    assert row["tab"] == "needs" and row["action"]["href"] == "/mine" and row["action"]["query"]["at"].startswith("ask-")
    ok(send(w7, f"/v1/assets/{first}/owner/answer", {"role": "owner", "response": "accept", "next_review": "2027-06-30"}, "owner"))
    accepted = read(w7, f"/v1/offboardings/{w7.off['id']}")["systems"][0]
    assert accepted["settled"] and not accepted["confirmed"] and "nothing confirms it yet" in accepted["says"]
    assert "import" in keys(w7, "offboarding", w7.off["id"])

    # Only a staff list brought in after the acceptance confirms it: the leaver leaving and the new owner still here.
    at(w7, 180)
    listed = [{"person_id": "P-1", "name": "Ana Ruiz", "status": "active", "end_date": "2027-01-15", "team": "Finance"},
              {"person_id": "P-2", "name": "Bo Lind", "status": "active", "team": "Finance"},
              {"person_id": "P-3", "name": "Cy Okoro", "status": "active", "team": "IT"}]
    roster(w7, listed, at=stamp(w7))
    confirmed = read(w7, f"/v1/offboardings/{w7.off['id']}")["systems"][0]
    assert confirmed["confirmed"] and "Cy Okoro here and Ana Ruiz leaving" in confirmed["says"]
    assert "import" not in keys(w7, "offboarding", w7.off["id"])


def test_w7_the_record_closes_only_when_every_system_has_its_outcome(leaving):
    w7 = leaving
    base = f"/v1/offboardings/{w7.off['id']}"
    for t in w7.off["tasks"]:
        ok(send(w7, base + "/tasks", {"task": t["key"], "state": "done", "note": "Done by hand"}))
    assert err(send(w7, base + "/closure", {})) == (409, "outcomes_open")            # a tick is a person's word, not an outcome
    for x in w7.off["systems"]:
        turned = ok(send(w7, base + "/outcomes", {"asset_id": x["asset"]["id"], "outcome": "turn_off"}))
    row = turned["systems"][0]
    assert row["settled"] is False and "nothing is switched off from here" in row["says"]
    plan_step = next(s for s in step(w7, "offboarding", w7.off["id"])["steps"] if s["key"] == "turn_off")
    assert plan_step["href"] == f"/retirement/new/{row['asset']['id']}" and plan_step["mine"]
    assert err(send(w7, base + "/closure", {})) == (409, "outcomes_open")
    for n, x in enumerate(w7.off["systems"]):
        made = ok(retire_draft(w7, f"off{n}", asset_id=x["asset"]["id"], decision_owner_id=w7.cy))
    after = read(w7, base)["systems"]
    assert after[-1]["case"]["number"] == made["number"] and all(x["settled"] and not x["confirmed"] for x in after)
    assert ok(send(w7, base + "/closure", {"note": "Handed over"}))["state"] == "closed"
    assert step(w7, "offboarding", w7.off["id"])["steps"] == [] and "Closed" in step(w7, "offboarding", w7.off["id"])["done"]
    assert err(send(w7, base + "/outcomes", {"asset_id": x["asset"]["id"], "outcome": "turn_off"})) == (409, "offboarding_closed")


# -- W8: retire and dispose, from the record to the end --------------------------------------------------------------------

def test_w8_a_retirement_is_followed_by_its_next_step_to_the_sign_off(q):  # noqa: F811
    made = ok(retire_draft(q))
    ident = made["id"]
    ok(receipts(q, ident, things(stamp(q))))
    mine, theirs = step(q, "retirement", ident), step(q, "retirement", ident, REV)
    assert mine["steps"][0]["key"] == "approve" and mine["steps"][0]["mine"] is False and mine["steps"][0]["control"] is None
    assert theirs["steps"][0]["mine"] and theirs["steps"][0]["control"] == "approve"
    assert err(retire_approve(q, ident, OP))[0] == 403                                # the requester never approves it
    ok(retire_approve(q, ident))
    assert keys(q, "retirement", ident)[0] == "hand_off" and step(q, "retirement", ident)["steps"][0]["control"] == "checks"
    first = r_case(q, ident)["checks"][0]["label"]
    ok(retire_task(q, ident, first, "t1"))
    assert "readings" in keys(q, "retirement", ident)                                 # asked is not done: its system has to report it
    at(q, 120)
    settle(q, ident)
    signing = step(q, "retirement", ident, REV)["steps"][0]
    assert signing["key"] == "sign" and signing["control"] == "sign" and signing["mine"]
    ok(send(q, f"/v1/retirements/{ident}/closure", {"expected_revision": r_case(q, ident, REV)["revision"], "note": "Read against each reading"}, REV))
    end = step(q, "retirement", ident, REV)
    assert "sign" not in [s["key"] for s in end["steps"]] and end["done"]


def test_w8_a_disposal_waits_for_the_reviewer_for_every_proof_and_for_a_second_person_to_sign(p):  # noqa: F811
    made = ok(request(p))
    ident = made["id"]
    assert keys(p, "destruction", ident) == ["clear"]
    assert step(p, "destruction", ident)["steps"][0]["mine"] is False
    assert step(p, "destruction", ident, REV)["steps"][0]["control"] == "clear"
    assert err(clear(p, ident, OP))[0] == 403                                          # nobody clears what they asked for
    ok(clear(p, ident))
    asked = step(p, "destruction", ident)["steps"][0]
    assert asked["key"] == "hand_off" and f"{len(DESTROY) + len(DETACH)} to ask" in asked["ask"]
    handed_off(p, ident)
    assert keys(p, "destruction", ident)[0] == "receipts"
    at(p, 180)
    view = dcase(p, ident)
    ok(take(p, ident, proof(view, view["as_of"], **{BACKUP: {"result": "recoverable", "until": "2027-01-16"}})))
    wait = step(p, "destruction", ident)["steps"][0]
    assert wait["key"] == "recheck" and wait["due"] == "2027-01-16" and "proves nothing" in wait["why"]
    at(p, 20 * DAY)
    view = dcase(p, ident)
    ok(take(p, ident, [r for r in proof(view, view["as_of"]) if r["item"] in (d_row(view, BACKUP)["ref"], d_row(view, "Payroll runner")["ref"])]))
    ok(clear(p, ident))
    assert step(p, "destruction", ident, REV)["steps"][0]["control"] == "sign"
    ok(sign(p, ident))
    assert step(p, "destruction", ident)["steps"] == [] and "Nothing is due" in step(p, "destruction", ident)["done"]


def test_w8_a_hold_blocks_disposal_and_leaves_the_out_of_service_steps_open(p):  # noqa: F811
    ident = ok(request(p))["id"]
    ok(clear(p, ident))
    accounts.grant(p.store, p.ws, "counsel", "legal", actor="fixture", now=p.clock())
    matter = ok(send(p, "/v1/matters", {"title": "Supplier dispute"}, "counsel"))
    assert keys(p, "matter", matter["id"], "counsel") == ["place"]
    ok(send(p, f"/v1/matters/{matter['id']}/scoped-holds", {"asset_ids": [p.a1], "items": ["memory"], "custodians": [
        {"source": "Assistant memory", "custodian": "Records Lead"}]}, "counsel"))
    told = step(p, "matter", matter["id"], "counsel")["steps"][0]
    assert told["key"] == "tell" and told["control"].startswith("hold-notices-") and told["mine"]
    waits = step(p, "destruction", ident)["steps"]
    assert waits[0]["key"] == "hold" and "never handed off" in waits[0]["why"] and all(s["key"] not in ("hand_off", "sign") for s in waits)
    assert "Supplier dispute" not in json.dumps(waits)                                 # a hold is never named to the operator
    label = DESTROY[0]
    from test_dg06 import task as dispose_task
    assert err(dispose_task(p, ident, label, "held"))[0] == 409
    # Stopping it is still open: a new out-of-service case on the same system reaches its first check.
    case_id = opened(p, "after-hold")
    out = keys(p, "quarantine", case_id)
    assert "hand_off" in out or "readings" in out


# -- QUE-6: a next step on every case page -----------------------------------------------------------------------------------

def test_que6_an_out_of_service_case_names_its_next_step_from_the_draft_to_the_end(q):  # noqa: F811
    from test_dg04 import confirm, draft
    ident = ok(draft(q))["id"]
    begin = step(q, "quarantine", ident)["steps"][0]
    assert begin["key"] == "confirm" and begin["control"] == "confirm" and begin["mine"]
    assert step(q, "quarantine", ident, REV)["steps"][0]["control"] is None            # for anyone else: who it waits on
    assert step(q, "quarantine", ident, REV)["steps"][0]["who"]["says"].startswith("operator") or step(q, "quarantine", ident, REV)["steps"][0]["who"]["role"] == "technician"
    ok(confirm(q, ident))
    assert keys(q, "quarantine", ident)[0] == "hand_off"
    at(q, 120)
    contain(q, ident)
    assert keys(q, "quarantine", ident) == ["after"]


def test_que6_every_kind_of_case_answers_in_a_sample_and_offers_nothing_there(desk):
    d = desk
    found = {
        "incident": (d.get("/v1/incidents", "ins-cco")["incidents"][0]["id"], "ins-cco"),
        "exception": (d.get("/v1/exceptions", "ins-cco")["cases"][0]["id"], "ins-risk"),     # the sample has a risk owner now, and accepting a risk is theirs
        "matter": (d.get("/v1/matters", "ins-counsel")["matters"][0]["id"], "ins-counsel")}
    for kind, (ident, who) in found.items():
        page = d.get("/v1/cases/next-step", who, kind=kind, case_id=ident)
        assert page["read_only"] and (page["steps"] or page["done"]), kind
        assert all(s["can"] is False and s["control"] is None for s in page["steps"]), kind
        assert any(s["mine"] and "read-only" in s["why_not"] for s in page["steps"]), kind
    sender = d.next("ins-cco", "incident", found["incident"][0])["steps"][0]
    assert sender["key"] == "sender" and sender["legal"] and sender["due_local"]
    # Read under the case's own permission: what a reader may not open is not there for them.
    for who, kind in (("ins-it", "matter"), ("ins-cco", "matter"), ("ins-it", "incident")):
        got = d.client.get("/v1/cases/next-step", params={"kind": kind, "case_id": found[kind][0]}, headers=auth(who))
        assert got.status_code in (403, 404), (who, kind)
    for who in ("compliance", "counsel"):                                               # another tenant's case
        assert d.client.get("/v1/cases/next-step", params={"kind": "incident", "case_id": found["incident"][0]}, headers=auth(who)).status_code == 404
    assert d.client.get("/v1/cases/next-step", params={"kind": "invoice", "case_id": "x"}, headers=auth("ins-cco")).status_code == 400


def test_que6_a_request_names_who_decides_and_then_what_puts_it_in_place(q):  # noqa: F811
    from test_dg03 import propose, submit
    made = ok(propose(q))
    first = step(q, "request", made["id"])["steps"][0]
    assert first["key"] == "submit" and first["control"] == "submit"
    ok(submit(q, made["id"]))
    assert step(q, "request", made["id"])["steps"][0]["mine"] is False
    decide = step(q, "request", made["id"], REV)["steps"][0]
    assert decide["mine"] and decide["control"] == "decide"


# -- QUE-5: reassign, snooze, comment --------------------------------------------------------------------------------------

ITEM = "/v1/workbench/items"


def test_que5_a_row_is_put_off_with_a_reason_and_a_date_and_its_history_says_so(gaps):
    d = gaps
    row = d.row("compliance", ":assign", "needs")
    before = d.bench("compliance")["needs_you"]
    assert row["item"]["can"] == {"comment": True, "reassign": True, "snooze": True, "wake": False}
    body = {"item": row["id"], "until": "2027-01-08", "reason": "The vendor files arrive in the first week"}
    assert d.refused(ITEM + "/snooze", {**body, "reason": None}, "compliance") == (400, "invalid_request")
    assert d.refused(ITEM + "/snooze", {**body, "until": "2026-12-01"}, "compliance")[0] == 400
    assert d.refused(ITEM + "/snooze", {**body, "until": "2027-12-01"}, "compliance") == (400, "invalid_request")
    said = d.post(ITEM + "/snooze", body, "compliance")
    assert said["history"][-1]["kind"] == "snoozed" and "first week" in said["history"][-1]["text"] and "Priya Nair" in said["history"][-1]["by_says"]
    page = d.bench("compliance")
    after = next(r for r in page["rows"] if r["id"] == row["id"])
    assert page["needs_you"] == before - 1 == sum(r["tab"] == "needs" for r in page["rows"])
    assert after["tab"] == "watching" and after["item"]["snoozed"]["until"] == "2027-01-08" and after["due"] == row["due"]
    d.post(ITEM + "/snooze", {"item": row["id"]}, "compliance")                        # put back
    assert d.bench("compliance")["needs_you"] == before
    d.post(ITEM + "/snooze", body, "compliance")
    d.later(days=12)
    assert d.row("compliance", ":assign")["tab"] == "needs"                            # it comes back on its day by itself


def test_que5_a_legal_deadline_a_hold_and_an_overdue_row_cannot_be_put_off(incident):
    d, ident = incident
    legal = d.row("compliance", ":incident_notice", "needs")
    assert legal["item"]["can"]["snooze"] is False and "legal deadline" in legal["item"]["why_not_snooze"]
    assert d.refused(ITEM + "/snooze", {"item": legal["id"], "until": "2026-12-29", "reason": "Later"}, "compliance") == (409, "cannot_snooze")
    asset = d.system("UW-07")["id"]
    matter = d.post("/v1/matters", {"title": "Complaint"}, "counsel")
    d.post(f"/v1/matters/{matter['id']}/scoped-holds", {"asset_ids": [asset], "items": ["decision_records"], "custodians": [
        {"source": "Claims archive", "custodian": "Records Lead"}]}, "counsel")
    held = d.row("counsel", ":hold_custodians", "needs")
    assert held["held"] and d.refused(ITEM + "/snooze", {"item": held["id"], "until": "2026-12-30", "reason": "Later"}, "counsel") == (409, "cannot_snooze")
    # Overdue: a snooze taken before the due date never outlasts it.
    item = next(o for o in owed(d))
    assign(d, [item], "Imani Castellanos", due="2026-12-31")
    d.is_person("owner", "Imani Castellanos")
    row = d.row("owner", ":supply", "needs")
    assert d.refused(ITEM + "/snooze", {"item": row["id"], "until": "2027-01-10", "reason": "Away"}, "owner") == (400, "invalid_request")
    d.post(ITEM + "/snooze", {"item": row["id"], "until": "2026-12-31", "reason": "Away until then"}, "owner")
    assert d.row("owner", ":supply")["tab"] == "watching"
    d.later(days=5)
    late = d.row("owner", ":supply")
    assert late["tab"] == "needs" and late["item"]["can"]["snooze"] is False and late["due"] == "2026-12-31"
    assert d.refused(ITEM + "/snooze", {"item": row["id"], "until": "2027-01-10", "reason": "Away"}, "owner")[0] == 409


def test_que5_a_row_is_handed_to_somebody_who_already_has_it_and_to_nobody_else(gaps):
    d = gaps
    row = d.row("compliance", ":assign", "needs")
    nobody = d.get("/v1/workbench/item", "compliance", item=row["id"])
    assert nobody["people"] == [] and "second person" in nobody["nobody"]
    accounts.grant(d.world.store, d.ws, "privacy", "compliance", actor="operator", now=d.world.clock())
    d.post("/v1/account/name", {"name": "Noor Haddad"}, "privacy")
    people = d.get("/v1/workbench/item", "compliance", item=row["id"])["people"]
    assert [x["key"] for x in people] == ["privacy"]
    body = {"item": row["id"], "to": "privacy", "reason": "On leave next week"}
    for to in ("risk", "counsel", "operator", "nobody", "ins-cco"):                    # it never gives anyone a right they lack
        assert d.refused(ITEM + "/reassignment", {**body, "to": to}, "compliance") == (400, "invalid_request")
    assert d.refused(ITEM + "/reassignment", {**body, "reason": ""}, "compliance")[0] == 400
    said = d.post(ITEM + "/reassignment", body, "compliance")
    assert said["history"][-1]["kind"] == "assigned" and "Noor Haddad" in said["history"][-1]["text"]
    mine, theirs = d.row("compliance", ":assign"), d.row("privacy", ":assign")
    assert mine["tab"] == "others" and "Noor Haddad" in mine["actor"]["says"] and theirs["tab"] == "needs"
    for who in ("compliance", "privacy"):
        page = d.bench(who)
        assert page["needs_you"] == sum(r["tab"] == "needs" for r in page["rows"]) == page["tabs"][0]["count"]
    assert d.refused(ITEM + "/reassignment", {**body, "to": "compliance"}, "counsel")[0] == 404   # not on their workbench
    # A comment is read by whoever has the same row, and by nobody else.
    d.post(ITEM + "/comments", {"item": row["id"], "text": "The vendor files are in the shared folder"}, "privacy")
    assert "shared folder" in json.dumps(d.get("/v1/workbench/item", "compliance", item=row["id"])["history"])
    assert d.client.get("/v1/workbench/item", params={"item": row["id"]}, headers=auth("counsel")).status_code == 404
    # Whoever took it leaves the role: it goes back to the role, never to nobody.
    accounts.revoke(d.world.store, d.ws, "privacy", actor="operator", now=d.world.clock())
    assert d.row("compliance", ":assign")["tab"] == "needs"


def test_que5_a_sample_records_nothing_about_a_row(desk):
    d = desk
    row = d.bench("ins-cco")["rows"][0]
    assert not any(row["item"]["can"].values())
    for path, body in (("/snooze", {"until": "2027-01-04", "reason": "Later"}), ("/comments", {"text": "Hello"}),
                       ("/reassignment", {"to": "ins-counsel", "reason": "Hello"})):
        assert d.refused(ITEM + path, {"item": row["id"], **body}, "ins-cco")[0] in (403, 404)


# -- QUE-4: every button lands on the control it names ---------------------------------------------------------------------

READS = re.compile(r"^(Open|See|Read|Preview)\b")


def test_que4_a_button_that_names_a_task_names_its_control_for_every_role(gaps):
    d = gaps
    everyone = [*NAMES, *(p.key for t in d.world.store._tenants.values() if t.synthetic for p in t.principals)]
    walked = 0
    for who in everyone:
        page = d.bench(who)
        for r in page["rows"]:
            action, query = r["action"], r["action"]["query"] or {}
            walked += 1
            assert r["mine"] or READS.match(action["label"]), (who, r["ask"], action)   # somebody else's task is never on a button
            assert READS.match(action["label"]) or "at" in query or "task" in query or action["href"] == "/add", (who, r["ask"], action)
        for q_ in page["quick_actions"]:
            assert q_["allowed"] or q_["why_not"], (who, q_)
            opens = re.match(r"^(Open|See|Read|Add a system|Import|Answer what|Print|Compare)", q_["label"])
            assert opens or not q_["allowed"] or "at" in (q_["query"] or {}), (who, q_)
    assert walked > 40


# -- in a browser, with a separate sign-in per role -----------------------------------------------------------------------

@contextmanager
def console(world):
    """The console over ``world`` on loopback, at 1100 by 700. Yields ``run(phase, **given)``, which returns what it saw."""
    import uvicorn

    if not (NODE and CHROME):
        pytest.skip("needs Node 20+ and a local Chrome or Chromium (set DEPUTYGUARD_CHROME to its path)")
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(world.store, world.service), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)

    def run(phase: str, **given) -> dict:
        script = [NODE, str(APP / "web-tests" / "browser-check.mjs"), f"http://127.0.0.1:{port}", CHROME, f"casework:{phase}"]
        done = subprocess.run(script, capture_output=True, text=True, timeout=420,
                              env={**os.environ, "DEPUTYGUARD_CASEWORK": json.dumps(given)})
        assert done.returncode == 0, done.stderr[-3000:] or done.stdout[-3000:]
        found = json.loads(done.stdout)
        assert found["console_errors"] == [] and found["requests_elsewhere"] == []
        assert found["sideways"] == [] and found["repeated_ids"] == []
        return found
    try:
        yield run
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_w3_in_the_browser_the_not_assessed_count_reaches_zero_and_a_second_person_checks(ruled):
    d = ruled
    with console(d.world) as run:
        seen = run("w3")
    assert "17 not assessed" in seen["panel_before"] and "0 not assessed" in seen["panel_after"] and seen["landed"]
    assert seen["chips_before"][0] == "Not assessed (17)" and seen["applies"]["ticked"] == 2 and seen["routed"]["ticked"] == 1
    assert "2 decisions recorded, and 6 evidence requests" in seen["applies"]["said"]
    assert seen["chips_decided"][:3] == ["Not assessed (0)", "With counsel (1)", "Waiting for a second check (16)"]
    assert seen["own"] == {"boxes": 16, "offered": 0}                                   # the person who decided is offered no check
    assert seen["counsel"]["question"]["control"] == "assess-form" and seen["counsel"]["check"]["control"] == "second-check-form"
    assert seen["counsel"]["ticked"] == 16 and seen["compliance"]["ticked"] == 1
    assert seen["chips_end"] == ["Not assessed (0)", "With counsel (0)", "Waiting for a second check (0)", "Disputed (0)", "Checked (17)"]
    assert {r["state"] for r in d.rows()} == {"reviewed"} and all(r["decided_by"] != r["reviewed_by"] for r in d.rows())
    assert {o["state"] for o in owed(d) if o["area"] == "testing"} == {"asked"}         # asked for, and nothing met


def test_w6_in_the_browser_a_gap_goes_to_an_accepted_risk_and_an_independent_retest(gaps):
    d = gaps
    d.is_person("owner", "Imani Castellanos")
    with console(d.world) as run:
        seen = run("w6")
    assert seen["assign"]["control"] == "assign-owed" and seen["assign"]["rows"] == 12 and "(12)" in seen["assign"]["heading"]
    assert "12 requests recorded" in seen["assign"]["said"]
    assert (seen["owner"]["cards"], seen["owner"]["cards_after"]) == (12, 11)            # a reference answers it, a refusal does not
    assert seen["chase"]["control"].startswith("owed-")
    assert seen["case"]["for_who_opened"][0]["mine"] is False and seen["case"]["offers_a_decision"] is False
    assert seen["risk"]["steps"][0]["mine"] and seen["risk"]["in_panel"] and "Not without a test" in seen["risk"]["refused"]
    assert seen["back"]["control"] == "case-answer" and seen["back"]["steps"][0]["mine"] and seen["back"]["forms"]
    assert seen["risk"]["state"].startswith("Risk accepted until") and "2027-" not in seen["risk"]["state"]
    assert seen["risk"]["may_retest"] is False and seen["opener_may_retest"] is False
    assert seen["audit"]["control"] == "retest-form" and "Passed" in seen["audit"]["retest"]
    case = d.get("/v1/exceptions", "compliance")["cases"][0]
    full = d.get(f"/v1/exceptions/{case['id']}", "compliance")
    assert len({full["opened_by"], full["accepted_by"], full["retests"][-1]["by"]}) == 3 and full["evidence_on_record"] is False


def test_w5_and_que5_in_the_browser_the_clock_closes_as_met_and_a_row_is_put_off(incident):
    d, ident = incident
    d.is_person("owner", "Rafael Mbeki")
    d.post("/v1/evidence-owed/assignments", {"items": [{"kind": "training", "owner_id": d.person("Dana Okafor"), "due": "2027-03-31"}]}, "compliance")
    needs = [r for r in d.bench("compliance")["rows"] if r["tab"] == "needs" and r["item"]["can"]["snooze"]]
    clocks = [c for c in d.get(f"/v1/incidents/{ident}", "compliance")["clocks"] if c["legal_due_utc"]]
    with console(d.world) as run:
        if needs:
            put = run("items", words=needs[0]["ask"])
        seen = run("w5", incident=ident)
    assert needs, "a row that may be put off"
    rows = put["before"]["rows"]
    assert put["before"]["tab"] == f"Needs you ({rows})" and put["after"]["tab"] == f"Needs you ({rows - 1})" == f"Needs you ({put['after']['rows']})"
    assert put["woken"] == put["before"] and "The desk is back on Monday" in put["says"] and "Asked the desk" in put["history"]
    assert put["legal"]["offered"] is False and "legal deadline" in put["legal"]["says"]

    assert seen["name"]["control"] == "notice-plan" and seen["name"]["steps"][0]["key"] == "sender" and seen["name"]["steps"][0]["control"]
    assert not any(s["key"] == "sender" for s in seen["name"]["after"]) and seen["name"]["targets"] == len(clocks)
    assert seen["counsel"]["control"] == "review-row" and not any(s["key"] == "calculation" for s in seen["counsel"]["after"])
    assert "DeputyGuard sends nothing" in seen["sender"]["card"] and seen["sender"]["left"] == seen["sender"]["notices"] - 1
    assert "Met" in seen["clocks"] and seen["page_says"] and seen["sender"]["sees_the_incident"] is False
    done = [c for c in d.get(f"/v1/incidents/{ident}", "compliance")["clocks"] if c["status"] == "met"]
    assert [c["receipt"]["reference"] for c in done] == ["Portal receipt 44-1182"]


def test_w7_in_the_browser_a_leavers_systems_each_get_one_outcome(leaving):
    w7 = leaving
    first, *more = w7.off["systems"]
    with console(w7) as run:
        seen = run("w7", offboarding=w7.off["id"], first=first["asset"]["name"], second=bool(more))
        at(w7, 2 * DAY)                                                                   # a file names a day, not an hour
        later = stamp(w7)[:10]
        listed = ["Employee ID,Name,Status,Last day,Department,Report date", f"P-1,Ana Ruiz,active,2027-01-15,Finance,{later}",
                  f"P-2,Bo Lind,active,,Finance,{later}", f"P-3,Cy Okoro,active,,IT,{later}"]
        seen["confirmed"] = run("w7later", offboarding=w7.off["id"], roster="\n".join(listed) + "\n")["confirmed"]
    assert seen["systems"] == len(w7.off["systems"]) and seen["kinds"] == ["Transfer to a new owner", "Turn it off", "Confirm something first"]
    assert seen["begin"][0]["key"] == "outcomes" and seen["begin"][0]["mine"] and seen["begin"][0]["control"]
    waits = next(s for s in seen["proposed"] if s["key"] == "accept")
    assert waits["mine"] is False and "Cy Okoro" in waits["who"] and not waits["control"]
    assert "Agreed, not confirmed" in seen["accepted"]["table"] and any(s["key"] == "import" for s in seen["accepted"]["steps"])
    if more:
        assert seen["turn_off"].startswith("#/retirement/new/")
    assert "Confirmed" in seen["confirmed"]["table"] and not any(s["key"] == "import" for s in seen["confirmed"]["steps"])


def test_w8_in_the_browser_a_retirement_is_approved_and_signed_by_somebody_else(q):  # noqa: F811
    ident = ok(retire_draft(q))["id"]
    ok(receipts(q, ident, things(stamp(q))))
    page = f"/retirement/{ident}"
    with console(q) as run:
        first = run("w8", pages=[{"path": page, "who": OP, "control": "approve"},
                                 {"path": page, "who": REV, "control": "approve", "press": "approve-plan"}, {"path": page, "who": OP}])["pages"]
        at(q, 120)
        settle(q, ident)
        last = run("w8", pages=[{"path": page, "who": OP, "control": "sign"},
                                {"path": page, "who": REV, "control": "sign", "press": "sign-off", "fill": {"sign-note": "Read against each reading"}}])["pages"]
    asked, approved, handed = first
    assert all(seen["opens_with_it"] for seen in first + last)                         # above everything else the page says
    assert asked["steps"][0]["key"] == "approve" and not asked["steps"][0]["mine"] and not asked["in_panel"]
    assert asked["steps"][0]["who"].startswith("Waits on")
    assert approved["steps"][0]["mine"] and approved["in_panel"] and approved["after"][0]["key"] == "hand_off"
    assert handed["steps"][0]["mine"] and handed["steps"][0]["control"]
    assert last[0]["steps"][0]["key"] == "sign" and not last[0]["in_panel"] and last[1]["in_panel"]
    assert not any(s["key"] == "sign" for s in last[1]["after"]) and last[1]["done_after"]


def test_w8_in_the_browser_a_disposal_waits_for_proof_and_a_hold_stops_it(p):  # noqa: F811
    ident = ok(request(p))["id"]
    page = f"/destruction/{ident}"
    with console(p) as run:
        first = run("w8", pages=[{"path": page, "who": OP, "control": "clear"},
                                 {"path": page, "who": REV, "control": "clear", "press": "clear-manifest"}, {"path": page, "who": OP}])["pages"]
        accounts.grant(p.store, p.ws, "counsel", "legal", actor="fixture", now=p.clock())
        matter = ok(send(p, "/v1/matters", {"title": "Supplier dispute"}, "counsel"))
        ok(send(p, f"/v1/matters/{matter['id']}/scoped-holds", {"asset_ids": [p.a1], "items": ["memory"], "custodians": [
            {"source": "Assistant memory", "custodian": "Records Lead"}]}, "counsel"))
        out_of_service = opened(p, "after-hold")
        held = run("w8", pages=[{"path": page, "who": OP}, {"path": f"/matter/{matter['id']}", "who": "counsel"},
                                {"path": f"/quarantine/{out_of_service}", "who": OP}])["pages"]
    assert all(seen["opens_with_it"] for seen in first + held)
    assert not first[0]["steps"][0]["mine"] and not first[0]["in_panel"] and first[1]["in_panel"]
    assert first[1]["after"][0]["key"] == "hand_off" and first[2]["steps"][0]["mine"]
    assert [s["key"] for s in held[0]["steps"]][0] == "hold" and not held[0]["steps"][0]["control"]
    assert not any(s["key"] in ("hand_off", "sign") for s in held[0]["steps"])
    assert held[1]["steps"][0]["key"] == "tell" and held[1]["steps"][0]["control"]
    assert any(s["key"] in ("hand_off", "readings") and s["mine"] for s in held[2]["steps"])      # stopping it is still open


def test_que4_in_the_browser_every_button_lands_on_the_control_it_names(gaps):
    d = gaps
    made = d.post("/v1/incidents", {"pack": d.pack["id"], "title": "Vendor file left open", "event": "cyber_incident"}, "compliance")
    d.post(f"/v1/incidents/{made['id']}/record", {"expected_revision": 0, "reason": "What is known now", "facts": [
        {"fact": "determined", "at": iso(d.world.clock() - timedelta(hours=5))}]}, "compliance")
    items = [o for o in owed(d, "not_on_record") if o["asset"]][:3]
    assign(d, items, "Imani Castellanos")
    d.is_person("owner", "Imani Castellanos")
    gap = {"kind": items[0]["kind"], "asset_id": items[0]["asset"]["id"]}
    d.post("/v1/evidence-owed/answers", {**gap, "response": "cannot_supply", "reason": "Not kept"}, "owner")
    d.post("/v1/evidence-owed/exceptions", {**gap, "owner_id": d.person("Dana Okafor"), "interim_protection": "A second reader", "due": "2027-02-12"}, "compliance")
    d.post(f"/v1/owners/{d.person('Dana Okafor')}/offboarding", {"last_day": "2027-01-15"})
    d.post("/v1/applicability/decisions", {"items": [{"asset_id": d.rows("not_assessed")[0]["asset"]["id"]}], "pack": d.pack["id"],
                                           "decision": "unknown", "basis": "Is it underwriting?"}, "compliance")
    d.post("/v1/exams", {"ref": "EX-30", "title": "Pricing review", "period_start": "2026-10-01", "period_end": "2026-12-28"}, "compliance")
    for who, role in {"board": "board", "privacy": "privacy", "steward": "steward"}.items():
        accounts.grant(d.world.store, d.ws, who, role, actor="operator", now=d.world.clock())
    # Every sign-in the console offers: one per role in the workspace, and each person of each sample.
    offered = re.findall(r'\{ key: "([a-z0-9-]+)", group: "(?:People added|Sample)', (APP / "deputyguard" / "web" / "app.js").read_text("utf-8"))
    with console(d.world) as run:
        seen = run("walk", who=["operator", *offered])
        sample = {"inc": d.get("/v1/incidents", "ins-cco")["incidents"][0]["id"], "exc": d.get("/v1/exceptions", "ins-cco")["cases"][0]["id"],
                  "mtr": d.get("/v1/matters", "ins-counsel")["matters"][0]["id"]}
        shut = run("sample", cases=[["ins-cco", f"/incident/{sample['inc']}"], ["ins-cco", f"/exception/{sample['exc']}"], ["ins-counsel", f"/matter/{sample['mtr']}"]])
    assert seen["lost"] == [], json.dumps(seen["lost"], indent=1)
    assert seen["walked"] > 60
    # DEMO-1: the forms are drawn in a sample with every control off, and the reason stands once, at the top of the page.
    assert shut["assess"]["live"] == 0 and shut["assess"]["off"] > 0 and "read-only" in shut["assess"]["says"]
    assert shut["assign"]["live"] == 0 and shut["assign"]["off"] > 0 and "(9)" in shut["assign"]["heading"] and "read-only" in shut["assign"]["says"]
    assert all(not s["records"] for c in shut["cases"] for s in c["steps"]) and all(c["steps"] or c["done"] for c in shut["cases"])
