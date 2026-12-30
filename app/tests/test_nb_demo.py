"""Package ``demo`` of the next build: samples a prospect can try, on a practice copy (owner's review, DEMO-1 to
DEMO-3 and finding F51).

A sample is read-only and never changes. What a role could do is shown on it and shut, and the same thing can be done
in a practice copy: a disposable copy of the sample, held in memory, that belongs to the sign-in that made it. The
browser part is at the end of this file and is driven by ``web-tests/phase-demo.mjs``.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from deputyguard import accounts, practice
from deputyguard import regulated_fixture as rf
from deputyguard import store as tables
from deputyguard import synthetic as syn
from deputyguard.operations import OPERATIONS
from deputyguard.rest import create_app
from deputyguard.service import InventoryService
from deputyguard.store import SplitStore, Store

from conftest import APP, CHROME, NODE, free_port, seeded_world

INS = rf.TENANT
CCO = "ins-cco"
LOGS = (tables.observations, tables.collector_runs, tables.run_items, tables.quarantine, tables.workspace_events)


def dump(store, tenant_id: str) -> str:
    """Every row one workspace holds, in order, as the bytes the store keeps."""
    home = store._owner(tenant_id) if hasattr(store, "_owner") else store
    with home._lock, home.engine.connect() as conn:
        return json.dumps([[str(v) for v in row] for table in LOGS for row in conn.execute(
            sa.select(table).where(table.c.tenant_id == tenant_id).order_by(table.c.seq))])


class Demo:
    """The samples, the local sign-ins, and a client that can act in a practice copy."""

    def __init__(self) -> None:
        self.world = seeded_world()
        self.store = self.world.store
        accounts.seed_operators(self.store)
        self.client = TestClient(create_app(self.store, self.world.service))

    def call(self, method: str, path: str, who: str, body: dict | None = None, *, ws: str | None = None,
             playing: str | None = None, show: bool = False, **params):
        headers = {"Authorization": f"Bearer {syn.fixture_token(who)}"}
        if ws:
            headers["X-DeputyGuard-Workspace"] = ws
        if playing:
            headers["X-DeputyGuard-Playing"] = playing
        if show:
            headers["X-DeputyGuard-Show"] = "actions"
        return self.client.request(method, path, headers=headers, params=params,
                                   **({"json": body} if method == "POST" else {}))

    def ok(self, *args, **kw):
        found = self.call(*args, **kw)
        assert found.status_code == 200, (args, kw, found.status_code, found.text[:400])
        return found.json()

    def refused(self, *args, **kw) -> tuple[int, str]:
        found = self.call(*args, **kw)
        assert found.status_code >= 400, (args, kw, found.text[:300])
        return found.status_code, found.json()["error"]["code"]

    def copy(self, who: str = CCO, **body) -> "Copy":
        return Copy(self, who, self.ok("POST", "/v1/practice", who, body))

    def copies(self, who: str = CCO) -> list[dict]:
        return self.ok("GET", "/v1/practice", who)["practice"]


class Copy:
    def __init__(self, demo: Demo, who: str, made: dict) -> None:
        self.demo, self.who, self.made, self.id = demo, who, made, made["id"]

    def seat(self, role: str) -> str:
        return next(s["key"] for s in self.made["seats"] if s["role"] == role)

    def _by(self, role: str) -> dict:
        return {"ws": self.id, "playing": self.seat(role)}

    def get(self, path: str, role: str, **params):
        return self.demo.ok("GET", path, self.who, **self._by(role), **params)

    def post(self, path: str, body: dict, role: str):
        return self.demo.ok("POST", path, self.who, body, **self._by(role))

    def refused(self, path: str, body: dict, role: str) -> tuple[int, str]:
        return self.demo.refused("POST", path, self.who, body, **self._by(role))

    def held(self) -> int:
        return next(c["entries"] for c in self.demo.copies(self.who) if c["id"] == self.id)


@pytest.fixture
def d() -> Demo:
    return Demo()


@pytest.fixture
def c(d) -> Copy:
    return d.copy()


def note_name(c: Copy) -> None:
    """One small write any copy accepts: a setting, by its IT operator."""
    c.post("/v1/settings", {"time_zone": "Europe/London"}, "technician")


# -- the sample never changes ------------------------------------------------------------------------------------------

def test_every_write_as_every_person_of_the_sample_leaves_its_log_byte_for_byte_the_same(d):
    before = dump(d.store, INS)
    keys = [p.key for p in d.store.tenant(INS).principals if p.role]
    d.copy()                                                    # having a practice copy opens nothing on the sample
    tried = 0
    for op in OPERATIONS:
        if op.method != "POST":
            continue
        path = re.sub(r"\{[a-z_]+\}", "x_" + "0" * 20, op.path)
        for who in keys:
            for extra in ({}, {"ws": INS}, {"show": True}):
                status, code = d.refused("POST", path, who, {}, **extra)
                assert (status, code) == (403, "forbidden"), (op.name, who, extra, code)
                tried += 1
    for who in keys:
        assert d.refused("POST", "/v1/imports", who, {}) == (403, "forbidden")
    assert tried > 500 and dump(d.store, INS) == before


def test_what_a_role_could_do_is_shown_and_still_belongs_to_the_sample(d):
    before = dump(d.store, INS)
    plain = d.ok("GET", "/v1/workspace", CCO)
    shown = d.ok("GET", "/v1/workspace", CCO, show=True)
    assert shown["workspace"] == plain["workspace"] and shown["workspace"]["synthetic"] is True
    assert "compliance.manage" in shown["principal"]["permissions"]
    assert "compliance.manage" not in plain["principal"]["permissions"]
    assert set(plain["operations"]) < set(shown["operations"])
    page = d.ok("GET", "/v1/assurance-evidence", CCO, show=True)
    assert page["can"]["record"] is True and page["workspace"] == d.ok("GET", "/v1/assurance-evidence", CCO)["workspace"]
    # Asking for it is not holding it: nothing but a read is ever answered that way.
    assert d.refused("POST", "/v1/profile", CCO, {}, show=True) == (403, "forbidden")
    assert dump(d.store, INS) == before


def test_showing_what_a_role_could_do_is_for_samples_only(d):
    d.world.client = d.client
    made = d.call("POST", "/v1/workspaces", "operator", {"name": "Harbor Line"}).json()["workspace"]["id"]
    assert d.ok("GET", "/v1/workspace", "operator", show=True) == d.ok("GET", "/v1/workspace", "operator")
    assert d.ok("GET", "/v1/workspace", "operator", show=True)["workspace"]["id"] == made


def test_the_figures_of_the_shown_sample_are_the_sample_s_own(d):
    for who in (p.key for p in d.store.tenant(INS).principals if p.role):
        for path in ("/v1/agents", "/v1/summary", "/v1/today"):
            a, b = d.call("GET", path, who), d.call("GET", path, who, show=True)
            assert a.status_code == b.status_code
        a, b = (d.ok("GET", "/v1/agents", who, show=s) for s in (False, True))
        assert a["agents"] == b["agents"]


# -- a practice copy -----------------------------------------------------------------------------------------------------

def test_a_practice_copy_is_named_as_one_and_holds_the_same_records(d, c):
    assert re.fullmatch(r"pc-[0-9a-f]{16}", c.id)
    assert c.made["label"] == "Practice copy of Tidewater Mutual" and c.made["sample"]["id"] == INS
    assert c.made["entries"] == 0
    space = c.get("/v1/workspace", "compliance")["workspace"]
    assert (space["id"], space["label"], space["synthetic"], space["practice"]) == (c.id, c.made["label"], False, True)
    # The same record has the same address, so the same page opens in the copy.
    assert ({a["id"] for a in c.get("/v1/agents", "compliance", limit=200)["agents"]}
            == {a["id"] for a in d.ok("GET", "/v1/agents", CCO, limit=200)["agents"]})
    assert c.get("/v1/me/workbench", "compliance")["needs_you"] == d.ok("GET", "/v1/me/workbench", CCO)["needs_you"]


def test_asking_twice_opens_the_same_copy_and_each_sign_in_has_its_own(d, c):
    note_name(c)
    again = d.copy()
    assert again.id == c.id and again.made["entries"] == 1
    theirs = d.copy("ins-it")
    assert theirs.id != c.id and theirs.made["entries"] == 0


def test_every_role_of_the_sample_is_played_with_its_own_permissions(d, c):
    roles = {s["role"] for s in c.made["seats"]}
    assert {"technician", "compliance", "legal", "auditor", "security", "owner", "reviewer", "risk"} <= roles
    for who in (p.key for p in d.store.tenant(INS).principals if p.role):
        assert any(s["stands_for"] == who for s in c.made["seats"]), who
    assert c.refused("/v1/profile", {}, "technician") == (403, "forbidden")
    c.post("/v1/settings", {"time_zone": "Europe/London"}, "technician")
    log = d.store.events(INS)
    assert c.held() == 1 and all(e.payload != {"value": "Europe/London"} for e in log)


def test_a_seat_must_be_named_and_must_be_one_of_that_copy(d, c):
    assert d.refused("GET", "/v1/workspace", CCO, ws=c.id) == (400, "invalid_request")
    for seat in ("nobody", "ins-cco", "operator", "system"):
        assert d.refused("GET", "/v1/workspace", CCO, ws=c.id, playing=seat) == (403, "forbidden")


def test_another_sign_in_cannot_open_it(d, c):
    d.copy("ins-it")
    seat = c.seat("compliance")
    for who in ("ins-it", "ins-audit", "acct-tech", "operator"):
        assert d.refused("GET", "/v1/workspace", who, ws=c.id, playing=seat) == (404, "not_found")
        assert d.refused("POST", "/v1/settings", who, {"time_zone": "UTC"}, ws=c.id, playing=seat) == (404, "not_found")
        assert c.id not in json.dumps(d.copies(who))
    assert d.client.get("/v1/practice").status_code == 401
    assert c.held() == 0


def test_one_person_cannot_check_or_approve_what_the_same_seat_did(d, c):
    """Separation of duty holds between the played roles: each is a separate principal in the record."""
    rows = [r for r in c.get("/v1/obligations", "compliance")["applicability"] if r["state"] == "decided"]
    fixture_s = next(r for r in rows if r["asset"]["key"] == "UW-12")        # decided by the sample's compliance officer
    second = {"items": [{"id": fixture_s["id"], "revision": fixture_s["revision"]}]}
    # The seat is that same invented person, so the sample's own decision is not a stranger's to check.
    assert c.refused("/v1/applicability/second-checks", second, "compliance") == (409, "own_decision")
    assert c.post("/v1/applicability/second-checks", second, "auditor")["recorded"] == 1

    owner = next(p["id"] for p in c.get("/v1/owners", "technician")["owners"] if p["display_name"] == "Tomas Lindqvist")
    made = c.post("/v1/proposals", {
        "name": "Broker letter helper", "purpose": "Drafts letters to brokers", "business_unit": "Distribution",
        "vendor": "Harbor Labs", "model": "Harbor small 2", "version": "1.0", "data_touched": "Broker names",
        "decisions": "None", "go_live": "2027-02-01", "type": "agent", "owner_id": owner, "affects_people": "no",
        "data_class": "public", "autonomy": "suggests", "sends_outside": "no", "undo": "yes"}, "technician")["asset"]["id"]
    decide = {"decision": "refuse", "seen": 1, "note": "No"}
    assert c.refused(f"/v1/assets/{made}/decision", decide, "technician") == (403, "forbidden")
    # Even a seat that is given the approver's role afterwards is still who proposed it.
    seat, copy = c.seat("technician"), practice.of(d.world.service).find(CCO, c.id)
    for kind, role in (("membership_revoked", None), ("membership_granted", "reviewer")):
        copy.store.append_event(INS, kind, subject=seat, actor="fixture", at=d.world.clock(), payload={"role": role} if role else {})
    assert c.refused(f"/v1/assets/{made}/decision", decide, "technician") == (403, "self_approval")
    seen = c.get(f"/v1/assets/{made}/lifecycle", "reviewer")["revision"]
    c.post(f"/v1/assets/{made}/decision", {**decide, "seen": seen}, "reviewer")


# -- it is a workspace nobody can mistake for their own ------------------------------------------------------------------

def test_playing_a_role_is_impossible_outside_a_practice_copy(d, c):
    d.call("POST", "/v1/workspaces", "operator", {"name": "Harbor Line"})
    own = next(iter(d.store.memberships("operator")))
    accounts.grant(d.store, own, "reviewer", "reviewer", actor="fixture", now=d.world.clock())
    before = dump(d.store, own)
    for seat in ("reviewer", "operator", c.seat("reviewer")):
        for extra in ({"ws": own}, {}):
            assert d.refused("GET", "/v1/workspace", "operator", playing=seat, **extra) == (403, "forbidden")
            assert d.refused("POST", "/v1/settings", "operator", {"time_zone": "UTC"}, playing=seat, **extra) == (403, "forbidden")
    for extra in ({"ws": INS}, {}):
        assert d.refused("GET", "/v1/workspace", CCO, playing="ins-counsel", **extra) == (403, "forbidden")
    assert dump(d.store, own) == before


def test_a_copy_is_on_no_list_of_the_person_s_own_and_counts_against_no_plan(d):
    d.call("POST", "/v1/workspaces", "operator", {"name": "Harbor Line"})
    before = d.ok("GET", "/v1/account", "operator"), d.ok("GET", "/v1/workspace", "operator")["plan"], d.store.tenant_ids()
    made = d.copy("operator", sample=INS)
    note_name(made)
    after = d.ok("GET", "/v1/account", "operator"), d.ok("GET", "/v1/workspace", "operator")["plan"], d.store.tenant_ids()
    assert before == after
    fresh = d.copy("operator-2", sample=INS)                     # having one does not use up the one workspace
    assert fresh.id != made.id and d.ok("GET", "/v1/account", "operator-2")["can_create_workspace"] is True


def test_nothing_a_caller_sends_marks_a_workspace_as_practice(d):
    assert d.refused("POST", "/v1/practice", CCO, {"sample": "acct"})[0] == 404          # another sample's sign-in
    assert d.refused("POST", "/v1/practice", "operator", {})[0] == 400                   # an operator says which
    assert d.refused("POST", "/v1/practice", "operator", {"sample": "ws-" + "0" * 16})[0] == 404
    d.call("POST", "/v1/workspaces", "operator", {"name": "Harbor Line"})
    own = next(iter(d.store.memberships("operator")))
    assert d.refused("POST", "/v1/practice", "operator", {"sample": own})[0] == 404      # not a sample
    for extra in ({"practice": True}, {"label": "Mine"}, {"plan": "Premium"}, {"owner": "ins-it"}, {"id": own}):
        assert d.refused("POST", "/v1/practice", CCO, extra)[0] == 400
    assert d.call("POST", "/v1/workspaces", "operator-2", {"name": "X", "practice_of": INS}).status_code == 400
    assert d.store.tenant(own).practice_of is None and d.copies("operator") == []


def test_the_owner_s_data_file_is_never_written_by_a_practice_copy(tmp_path):
    split = SplitStore(samples=Store("sqlite://"), workspaces=Store(f"sqlite:///{tmp_path / 'own.db'}"))
    syn.seed_demo(split)
    accounts.seed_operators(split)
    d = Demo.__new__(Demo)
    d.store, service = split, InventoryService(split, clock=syn.fixed_clock())
    d.client = TestClient(create_app(split, service))
    before = (tmp_path / "own.db").read_bytes()
    c = d.copy()
    note_name(c)
    d.ok("POST", f"/v1/practice/{c.id}/restart", CCO, {"entries": 1})
    assert (tmp_path / "own.db").read_bytes() == before


# -- start again is a deletion ---------------------------------------------------------------------------------------------

def test_start_again_puts_the_copy_back_as_it_was_and_touches_nothing_else(d, c):
    first = c.get("/v1/me/workbench", "compliance")
    other = d.copy("ins-it")
    note_name(other), note_name(c)
    sample = dump(d.store, INS)
    fresh = d.ok("POST", f"/v1/practice/{c.id}/restart", CCO, {"entries": 1})
    assert fresh["entries"] == 0 and fresh["removed"] == 1 and fresh["id"] != c.id
    assert [x["id"] for x in d.copies()] == [fresh["id"]]
    assert d.refused("GET", "/v1/workspace", CCO, ws=c.id, playing=c.seat("compliance")) == (404, "not_found")
    assert Copy(d, CCO, fresh).get("/v1/me/workbench", "compliance")["rows"] == first["rows"]
    assert other.held() == 1 and dump(d.store, INS) == sample


def test_start_again_is_refused_when_more_was_recorded_than_the_person_was_told(d, c):
    note_name(c)
    for told in (0, 2):
        assert d.refused("POST", f"/v1/practice/{c.id}/restart", CCO, {"entries": told}) == (409, "stale_revision")
    for body in ({}, {"entries": "1"}, {"entries": True}, {"entries": -1}, {"entries": 1, "all": True}):
        assert d.refused("POST", f"/v1/practice/{c.id}/restart", CCO, body)[0] == 400
    assert c.held() == 1


def test_start_again_cannot_be_pointed_at_anything_else(d, c):
    """A sample, a workspace of a person's own, somebody else's copy, nothing at all: refused, and nothing is lost."""
    d.call("POST", "/v1/workspaces", "operator", {"name": "Harbor Line"})
    own = next(iter(d.store.memberships("operator")))
    theirs = d.copy("ins-it")
    note_name(theirs), note_name(c)
    before = {t: dump(d.store, t) for t in d.store.tenant_ids()}
    targets = [INS, "acct", own, theirs.id, "pc-" + "0" * 16, "nothing", "*", "%25", "ins%20", c.id.upper()]
    for who in (CCO, "operator"):
        for target in targets:
            for entries in (0, 1):
                assert d.refused("POST", f"/v1/practice/{target}/restart", who, {"entries": entries}) == (404, "not_found"), (who, target)
    assert d.refused("POST", f"/v1/practice/{c.id}/restart", "operator", {"entries": 1}) == (404, "not_found")
    assert d.client.post(f"/v1/practice/{c.id}/restart", json={"entries": 1}).status_code == 401
    assert {t: dump(d.store, t) for t in d.store.tenant_ids()} == before
    assert c.held() == 1 and theirs.held() == 1


def test_no_statement_of_the_product_deletes_a_record():
    """Starting again makes a fresh copy and lets the old one go. The logs stay append-only everywhere."""
    text = (APP / "deputyguard" / "practice.py").read_text()
    assert ".delete(" not in text and "DELETE" not in text and "DROP" not in text
    held = practice.build(seeded_world().store, INS, syn.fixed_clock())
    with pytest.raises(sa.exc.IntegrityError, match="append-only"), held.store.engine.begin() as conn:
        conn.execute(tables.workspace_events.delete())
