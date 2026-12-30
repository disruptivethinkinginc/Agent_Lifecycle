"""The shared ground the gap packages build on: named people, recorded time, more roles, settings, extension points.

Everything here is synthetic and local. A sign-in is still a stand-in, not authentication: a name is what the
person typed about themselves, kept so that a record can say who made it.
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from deputyguard import accounts, authz, ext
from deputyguard import synthetic as syn
from deputyguard.operations import OPERATIONS
from deputyguard.rest import create_app
from deputyguard.store import Store

from conftest import APP, CHROME, NODE, free_port, seeded_world

WEB = Path(__file__).resolve().parents[1] / "deputyguard" / "web"
PACKAGES = ('base', 'setup', 'record', 'cases', 'disposal', 'compliance', 'legal', 'people', 'industry', 'workbench',
            'inventory', 'casework', 'lifecycle', 'agent', 'find', 'demo')


def auth(principal: str, workspace: str | None = None) -> dict:
    headers = {"Authorization": f"Bearer {syn.fixture_token(principal)}"}
    if workspace:
        headers["X-DeputyGuard-Workspace"] = workspace
    return headers


@pytest.fixture
def local():
    """A seeded world, the local sign-ins, and one workspace made by the first operator."""
    world = seeded_world()
    accounts.seed_operators(world.store)
    client = TestClient(create_app(world.store, world.service))
    made = client.post("/v1/workspaces", json={"name": "Harbor Line Architecture"}, headers=auth("operator"))
    assert made.status_code == 201
    return world, client, made.json()["workspace"]["id"]


# -- extension points ---------------------------------------------------------------------------------------------

def test_every_package_has_a_service_module_a_console_module_and_a_stylesheet():
    assert tuple(p.NAME for p in ext.PACKAGES) == PACKAGES
    for name in PACKAGES:
        assert (WEB / f"ext-{name}.js").exists() and (WEB / f"ext-{name}.css").exists(), name
    page = (WEB / "index.html").read_text(encoding="utf-8")
    assert all(f'href="/ui/ext-{name}.css"' in page for name in PACKAGES)
    app = (WEB / "app.js").read_text(encoding="utf-8")
    assert all(f'from "./ext-{name}.js"' in app for name in PACKAGES)


def test_a_package_operation_is_served_like_any_other(local):
    world, client, _ = local
    names = {op.name for op in OPERATIONS}
    assert {op.name for op in ext.OPERATIONS} <= names and {"members_list", "settings_get", "settings_save"} <= names
    assert world.service.workspace.ext("base") is world.service.workspace.ext("base")
    with pytest.raises(KeyError):
        world.service.workspace.ext("nothing")


def test_no_console_module_but_the_core_can_reach_the_network():
    for path in sorted(WEB.glob("ext-*.js")):
        source = path.read_text(encoding="utf-8")
        for token in ("fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "EventSource", "innerHTML", "outerHTML",
                      "insertAdjacentHTML", "document.write", "eval(", "localStorage", "sessionStorage", "indexedDB"):
            assert token not in source, (path.name, token)
        assert not re.search(r"https?://", source), path.name
        assert "export function install(kit)" in source and "export const WRITES" in source, path.name


# -- people -------------------------------------------------------------------------------------------------------

def test_a_person_names_themselves_and_what_they_record_carries_the_name(local):
    world, client, ws = local
    before = client.get("/v1/account", headers=auth("operator")).json()["account"]
    saved = client.post("/v1/account/name", json={"name": "  Dana Whitfield "}, headers=auth("operator"))
    after = client.get("/v1/account", headers=auth("operator")).json()["account"]

    assert before["name"] is None and saved.status_code == 200 and after["name"] == "Dana Whitfield"
    client.post("/v1/settings", json={"time_zone": "America/New_York"}, headers=auth("operator"))
    event = world.store.events(ws, "setting_set")[-1]
    assert event.actor == "operator" and event.actor_name == "Dana Whitfield"
    # Two times: the clock the workspace reads its evidence against, and the moment this computer stored the entry.
    assert event.at == world.clock() and event.recorded_at.tzinfo is not None
    assert abs((datetime.now(timezone.utc) - event.recorded_at).total_seconds()) < 60
    # The name stays as it was when recorded, whatever the person is called later.
    client.post("/v1/account/name", json={"name": "Dana W."}, headers=auth("operator"))
    assert world.store.events(ws, "setting_set")[-1].actor_name == "Dana Whitfield"


@pytest.mark.parametrize("name", ["", "   ", "x" * 81, "two\nlines", 7, None])
def test_a_name_is_one_short_line(local, name):
    _, client, _ = local
    assert client.post("/v1/account/name", json={"name": name}, headers=auth("operator")).status_code == 400


def test_a_sample_sign_in_cannot_rename_itself_and_has_a_sample_person(local):
    _, client, _ = local
    assert client.post("/v1/account/name", json={"name": "Somebody"}, headers=auth("acct-tech")).status_code == 403
    account = client.get("/v1/account", headers=auth("ins-cco")).json()["account"]
    assert account["name"] and account["kind"] == "sample"


def test_members_are_listed_with_name_role_and_title(local):
    world, client, ws = local
    client.post("/v1/account/name", json={"name": "Dana Whitfield"}, headers=auth("operator"))
    accounts.grant(world.store, ws, "reviewer", "reviewer", actor="operator", now=world.clock())
    page = client.get("/v1/members", headers=auth("operator")).json()
    people = {p["key"]: p for p in page["people"]}

    assert people["operator"] == {"key": "operator", "name": "Dana Whitfield", "role": "technician",
                                  "title": "IT operator", "you": True, "says": "Dana Whitfield, IT operator"}
    assert people["reviewer"]["name"] is None and people["reviewer"]["says"] == "the reviewer role, no person recorded"
    # The same sentence the service uses when it writes about somebody.
    base = world.service.workspace.ext("base")
    assert base.who(ws, "operator") == "Dana Whitfield, IT operator"
    assert base.who(ws, "nobody-here") == "a sign-in that is no longer a member"
    assert base.who(ws, "system") == "DeputyGuard itself"


def test_the_insurer_sample_has_a_named_person_for_each_role_and_a_security_lead(local):
    _, client, _ = local
    people = {p["key"]: p for p in client.get("/v1/members", headers=auth("ins-cco")).json()["people"]}
    assert {"ins-it", "ins-cco", "ins-counsel", "ins-audit", "ins-sec"} <= set(people)
    assert all(p["name"] for p in people.values())
    security = client.get("/v1/workspace", headers=auth("ins-sec")).json()["principal"]
    assert {"inventory.read", "evidence.read", "incidents.read"} <= set(security["permissions"])
    assert not any(p.endswith((".manage", ".import", ".assign")) for p in security["permissions"])   # samples only read


# -- roles --------------------------------------------------------------------------------------------------------

def test_the_added_roles_can_be_granted_and_none_of_them_operates_the_workspace(local):
    world, _, ws = local
    added = ("owner", "board", "records", "privacy", "risk", "steward")
    assert set(added) <= set(accounts.ROLES)
    for role in added:
        held = authz.permissions_for(role)
        assert "attention.acknowledge" in held and "inventory.import" not in held, role
        assert role in accounts.UNCOUNTED_ROLES                    # none takes a paid operator place
    assert authz.permissions_for("board") <= {"brief.read", "attention.acknowledge"}
    assert "inventory.read" in authz.permissions_for("owner") and "ownership.answer" in authz.permissions_for("owner")
    world.store.put_account("someone", "A director", syn.fixture_token("someone"))
    accounts.grant(world.store, ws, "someone", "board", actor="operator", now=world.clock())
    assert world.ctx("someone").role == "board"


def test_a_package_can_add_a_permission_to_a_role_without_touching_the_core_table():
    assert authz.permissions_for("technician") >= authz.ROLE_PERMISSIONS["technician"] | {"settings.manage"}
    assert "settings.manage" not in authz.permissions_for("reviewer")
    with pytest.raises(KeyError):
        authz.permissions_for("emperor")


# -- settings -----------------------------------------------------------------------------------------------------

def test_a_workspace_keeps_its_time_zone(local):
    _, client, _ = local
    start = client.get("/v1/settings", headers=auth("operator")).json()
    saved = client.post("/v1/settings", json={"time_zone": "America/New_York"}, headers=auth("operator"))
    again = client.get("/v1/settings", headers=auth("operator")).json()

    assert start["settings"]["time_zone"] is None and saved.status_code == 200
    assert again["settings"]["time_zone"] == "America/New_York"
    assert again["recorded"]["time_zone"]["by"] == "operator" and again["recorded"]["time_zone"]["recorded_at"]
    assert client.post("/v1/settings", json={"time_zone": "Mars/Olympus"}, headers=auth("operator")).status_code == 400
    assert client.post("/v1/settings", json={"shoe_size": "9"}, headers=auth("operator")).status_code == 400
    assert client.post("/v1/settings", json={"time_zone": "UTC"}, headers=auth("acct-tech")).status_code == 403


# -- the store keeps older files ----------------------------------------------------------------------------------

def test_an_older_data_file_gains_the_new_columns_and_keeps_its_rows(tmp_path):
    path = tmp_path / "old.db"
    engine = sa.create_engine(f"sqlite:///{path}")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE meta (key VARCHAR PRIMARY KEY, value VARCHAR NOT NULL)")
        conn.exec_driver_sql("INSERT INTO meta VALUES ('schema_version', '2')")
        conn.exec_driver_sql("CREATE TABLE accounts (account_key VARCHAR PRIMARY KEY, label VARCHAR NOT NULL, "
                             "token_sha256 VARCHAR NOT NULL UNIQUE)")
        conn.exec_driver_sql("INSERT INTO accounts VALUES ('operator', 'Local operator', 'abc')")
        conn.exec_driver_sql("CREATE TABLE workspace_events (seq INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id VARCHAR "
                             "NOT NULL, kind VARCHAR NOT NULL, subject VARCHAR, payload TEXT NOT NULL, actor VARCHAR "
                             "NOT NULL, at VARCHAR NOT NULL)")
        conn.exec_driver_sql("INSERT INTO workspace_events (tenant_id, kind, payload, actor, at) VALUES "
                             "('ws-1', 'plan_set', '{\"edition\":\"Free\"}', 'system', '2026-12-28T14:00:00Z')")
    engine.dispose()

    store = Store(f"sqlite:///{path}")
    old = store.events("ws-1")[0]
    store.append_event("ws-1", "setting_set", actor="operator", at=datetime(2026, 12, 28, 14, tzinfo=timezone.utc))
    new = store.events("ws-1")[-1]

    assert (old.kind, old.recorded_at, old.actor_name) == ("plan_set", None, None)     # nothing is invented for the past
    assert new.recorded_at is not None and store.account_by_key("operator").name is None
    store.close()


# -- in a browser -------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def seen():
    """The glossary, a name given at creation and the time zone card, driven in headless Chrome on loopback."""
    import uvicorn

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
    try:
        run = subprocess.run([NODE, str(APP / "web-tests" / "browser-check.mjs"), f"http://127.0.0.1:{port}", CHROME,
                              "base:words"], capture_output=True, text=True, timeout=300)
        assert run.returncode == 0, run.stderr[-3000:] or run.stdout[-3000:]
        found = json.loads(run.stdout)
        client = TestClient(create_app(world.store, world.service))
        found["account"] = client.get("/v1/account", headers=auth("operator")).json()["account"]
        ws = next(t for t in world.store.tenant_ids() if "operator" in world.store.members(t))
        found["events"] = [(e.kind, e.actor_name) for e in world.store.events(ws)]
        yield found
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_words_used_here_explains_the_terms_and_the_reference_numbers(seen):
    assert seen["title"].startswith("Glossary · Settings")            # the glossary is a part of Settings now
    for term in ("Record", "First import", "Exit plan", "Out of service (quarantine)", "Disposal case", "Review",
                 "Rule set", "Hold", "Confirmed", "Not known", "Stand-in"):
        assert term in seen["terms"], term
    assert seen["terms"] == sorted(seen["terms"], key=str.casefold) and len(seen["terms"]) >= 25
    assert seen["filtered"] == ["Out of service (quarantine)"]            # the filter narrows the list
    assert {"DG-1042", "M-0001", "INC-0001", "EXC-0001"} <= set(seen["references"])
    # The sidebar no longer carries it: it is the Glossary tab of Settings.
    assert "Words used here" not in seen["nav"] and "Glossary" in seen["tabs"]
    assert seen["dead_controls"] == [] and seen["console_errors"] == [] and seen["requests_elsewhere"] == []


def test_a_name_given_at_creation_is_on_the_first_entries_and_the_zone_is_kept_and_named(seen):
    assert "Shown on what you record" in seen["name_help"]
    assert seen["account"]["name"] == "Dana Whitfield"
    assert ("membership_granted", "Dana Whitfield") in seen["events"]      # the very first entry carries the name
    assert ("setting_set", "Dana Whitfield") in seen["events"]
    # A sample is told which zone its times are in and can change nothing.
    assert "this computer's zone (UTC)" in seen["sample_zone"] and seen["sample_zone_controls"] == 0
    assert "Times are shown in UTC" in seen["zone_before"] and "by Dana Whitfield, IT operator" in seen["zone_before"]
    assert "Times are shown in London time" in seen["zone_after"] and "stored in UTC" in seen["zone_after"]
    assert sorted(set(seen["writes"])) == ["POST /v1/account/name", "POST /v1/settings", "POST /v1/workspaces"]
