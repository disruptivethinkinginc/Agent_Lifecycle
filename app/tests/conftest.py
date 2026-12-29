"""Shared helpers for the slice A acceptance tests.

Everything here is synthetic. Tests build small tenants through the same import
pipeline the seeded demo estate uses; nothing reads a live system.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest
import sqlalchemy as sa

from deputyguard import synthetic as syn
from deputyguard.authz import context_for_principal
from deputyguard.ingest import import_run
from deputyguard.projection import project
from deputyguard.service import InventoryService
from deputyguard.store import Store

# Anything a test starts as a separate process keeps its operator workspaces in memory, so a test run
# never writes to the local data file a developer's own demo uses.
os.environ.setdefault("DEPUTYGUARD_DATA", "memory")

NOW = "2026-12-28T14:00:00Z"
T_REG = "2026-12-01T09:00:00Z"
D27 = "2026-12-27T06:00:00Z"
D28 = "2026-12-28T06:00:00Z"
D28_NOON = "2026-12-28T12:00:00Z"


def parse(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(timezone.utc)


# The quarantine case routes that write (DG-04). Each records in the workspace's own log; none reaches another
# system, and none removes or disposes of anything.
CASE_WRITES = (
    "/v1/quarantines", "/v1/quarantines/{case_id}/confirmation", "/v1/quarantines/{case_id}/tasks",
    "/v1/quarantines/{case_id}/readings", "/v1/quarantines/{case_id}/rechecks", "/v1/quarantines/{case_id}/outcomes",
    "/v1/quarantines/{case_id}/matches", "/v1/quarantines/{case_id}/extension",
    "/v1/quarantines/{case_id}/release-plans", "/v1/quarantines/{case_id}/release-plans/decision",
    "/v1/quarantines/{case_id}/closure")
CASE_READS = ("/v1/assets/{asset_id}/quarantine-preview", "/v1/quarantines", "/v1/quarantines/{case_id}",
              "/v1/quarantines/{case_id}/disposition")
NO_CASE = "qtn_" + "0" * 20
# The retirement case routes that write (DG-05). Each records in the workspace's own log: a draft, a revision, a
# reviewer's decision, a hand-off note, imported receipts, a sign-off, a cancellation. None reaches another system
# and none removes anything.
RETIREMENT_WRITES = (
    "/v1/retirements", "/v1/retirements/{case_id}/revision", "/v1/retirements/{case_id}/approval",
    "/v1/retirements/{case_id}/tasks", "/v1/retirements/{case_id}/readings", "/v1/retirements/{case_id}/closure",
    "/v1/retirements/{case_id}/cancellation")
# DG-01C: the regulated extension's reads. Every one is a GET.
COMPLIANCE_PATHS = ("/v1/sources/coverage", "/v1/ai-use", "/v1/assets/{asset_id}/constraints", "/v1/exams",
                    "/v1/exams/{exam_id}/population", "/v1/exams/{exam_id}/gaps", "/v1/decisions/{decision_id}/trace",
                    "/v1/matters",
                    # DG-02C: counsel's matter, the routes and what they delivered, what waits for a role, a frozen
                    # sample, the exception cases and the document request list.
                    "/v1/matters/{matter_id}", "/v1/notifications/routes", "/v1/notifications/deliveries",
                    "/v1/me/attention", "/v1/samples/{sample_id}", "/v1/exceptions",
                    "/v1/exceptions/{exception_id}", "/v1/exams/{exam_id}/requests",
                    # DG-03C: the profile, the requirements in force, incidents and their clocks, report previews.
                    "/v1/profile", "/v1/obligations", "/v1/incidents", "/v1/incidents/{incident_id}", "/v1/deadlines",
                    "/v1/reports/previews", "/v1/reports/previews/{report_id}")
# DG-02C: the regulated extension's writes. Each records in the workspace's own log: a matter and its holds, a
# route and its test, a delivery attempt to a simulated destination, an acknowledgement, an examination, a frozen
# sample, an exception case, a document request and a production. None sends anything, preserves anything in
# another system, releases anything or disposes of anything.
COMPLIANCE_WRITES = (
    "/v1/matters", "/v1/matters/{matter_id}/holds", "/v1/matters/{matter_id}/acknowledgements",
    "/v1/matters/{matter_id}/readings", "/v1/matters/{matter_id}/release",
    "/v1/notifications/routes", "/v1/notifications/routes/test", "/v1/notifications/dispatch",
    "/v1/me/attention/{notice_id}/acknowledge",
    "/v1/exams", "/v1/exams/{exam_id}/samples", "/v1/exams/{exam_id}/productions",
    "/v1/exceptions", "/v1/exceptions/{exception_id}/decision", "/v1/exceptions/{exception_id}/closure",
    "/v1/evidence-requests/drafts", "/v1/evidence-requests/{request_id}/status",
    # DG-03C: a profile, counsel's activation of an example pack, applicability, an incident and what is recorded
    # on it, a review, a decision, a receipt a person records, and a report preview. Nothing is submitted anywhere.
    "/v1/profile", "/v1/obligations/packs", "/v1/applicability", "/v1/applicability/{applicability_id}/review",
    "/v1/incidents", "/v1/incidents/{incident_id}/record", "/v1/incidents/{incident_id}/review",
    "/v1/deadlines/{clock_id}/decision", "/v1/deadlines/{clock_id}/receipt", "/v1/reports/previews")
_NOTHING = {"matter_id": "mtr", "notice_id": "ntc", "exam_id": "exm", "exception_id": "exc", "request_id": "erq",
            "sample_id": "smp", "incident_id": "inc", "clock_id": "clk", "applicability_id": "apd", "report_id": "rpt"}


def nowhere(path: str) -> str:
    """A regulated path with every identifier replaced by one that names nothing."""
    import re
    return re.sub(r"\{([a-z_]+)\}", lambda m: _NOTHING[m.group(1)] + "_" + "0" * 20, path)
RETIREMENT_READS = ("/v1/assets/{asset_id}/retirement-preview", "/v1/retirements", "/v1/retirements/{case_id}")
NO_RETIREMENT = "ret_" + "0" * 20
# DG-06: destruction. Receipts and stopping a case are never sold; the other four writes need Premium.
DESTRUCTION_WRITES = (
    "/v1/destructions", "/v1/destructions/{case_id}/approval", "/v1/destructions/{case_id}/tasks",
    "/v1/destructions/{case_id}/receipts", "/v1/destructions/{case_id}/sign-off",
    "/v1/destructions/{case_id}/cancellation")
DESTRUCTION_READS = ("/v1/assets/{asset_id}/destruction-preview", "/v1/destructions", "/v1/destructions/{case_id}",
                     "/v1/destructions/{case_id}/certificate")
NO_DESTRUCTION = "dst_" + "0" * 20
# DG-07: connectors. A caller names a key from the fixed catalog, or a case, and nothing else. Connecting, reading
# and collecting for a case need a plan that includes connectors; disconnecting is on every plan.
CONNECTOR_WRITES = (
    "/v1/connectors/{key}/enrollment", "/v1/connectors/{key}/collections", "/v1/connectors/{key}/disconnection",
    "/v1/quarantines/{case_id}/collection", "/v1/retirements/{case_id}/collection")
CONNECTOR_READS = ("/v1/connectors", "/v1/telemetry/workload", "/v1/ai-use/signals", "/v1/pilot-checklist")
CONNECTOR_KEYS = ("registry_api", "mcp_inventory", "scheduler", "access_authority", "endpoint_signals")


def no_connector(path: str) -> str:
    """A connector write addressed to a real catalog key and to a case that does not exist."""
    return path.replace("{key}", "scheduler").replace(
        "{case_id}", NO_RETIREMENT if "retirements" in path else NO_CASE)

class FixedClock:
    def __init__(self, iso: str) -> None:
        self.now = parse(iso)

    def set(self, iso: str) -> None:
        self.now = parse(iso)

    def __call__(self) -> datetime:
        return self.now


class World:
    """One disposable in-memory store with a controllable clock."""

    def __init__(self, now: str = NOW) -> None:
        self.store = Store()
        self.clock = FixedClock(now)
        self.service = InventoryService(self.store, clock=self.clock, cursor_key=b"k" * 32)

    def add_tenant(self, config: dict) -> "World":
        self.store.put_tenant(config)
        return self

    def load(self, tenant_id: str, *envelopes: dict, received_at: str = NOW):
        return [import_run(self.store, tenant_id, e, received_at=parse(received_at)) for e in envelopes]

    def ctx(self, principal_key: str, client: str = "test"):
        return context_for_principal(self.store, principal_key, client=client)

    def digest(self, tenant_id: str) -> str:
        return project(self.store, tenant_id).digest

    def agents(self, principal_key: str, **kwargs) -> dict:
        return self.service.agents_list(self.ctx(principal_key), **kwargs).model_dump(mode="json")

    def deps(self, principal_key: str, agent_id: str, **kwargs) -> dict:
        return self.service.agent_dependencies(self.ctx(principal_key), agent_id, **kwargs).model_dump(mode="json")

    def evidence(self, principal_key: str, evidence_id: str) -> dict:
        return self.service.evidence_get(self.ctx(principal_key), evidence_id).model_dump(mode="json")

    def evidence_id(self, tenant_id: str, event_id: str, version: int = 1) -> str:
        matches = [
            o.evidence_id
            for o in self.store.observations(tenant_id)
            if o.event_id == event_id and o.event_version == version
        ]
        assert len(matches) == 1, f"expected one stored observation for {event_id} v{version}, got {len(matches)}"
        return matches[0]


def mini_tenant(tenant_id: str = "tx", *, boundaries=(), inv_sentinels=(), extra_scopes=()) -> dict:
    return syn.tenant(
        tenant_id,
        environments=["prod", "test"],
        scopes=[
            syn.scope("reg", "deputyguard.registry", "enrollment", "global", ["registry"],
                      mode="incremental", freshness_seconds=30 * 86400),
            syn.scope("inv", "dataverse", "org-prod", "prod", ["inventory", "relations"],
                      sentinels=inv_sentinels),
            syn.scope("inv-test", "dataverse", "org-test", "test", ["inventory", "relations"]),
            syn.scope("dir", "entra.graph", "directory", "global", ["inventory", "relations"]),
            syn.scope("audit", "audit.log", "audit-prod", "prod", ["activity", "attribution"],
                      mode="incremental"),
            *extra_scopes,
        ],
        principals=[
            syn.principal(f"{tenant_id}-op", ["inventory.read", "evidence.read", "evidence.source"]),
            syn.principal(f"{tenant_id}-reader", ["inventory.read"]),
        ],
        boundaries=boundaries,
    )


# --- compact row builders -------------------------------------------------

def bot(n, *, instance: str = "org-prod", environment: str = "prod", generation: str = "1") -> dict:
    return syn.ref("dataverse.bot", f"bot-{n}", instance=instance, environment=environment, generation=generation)


MI = syn.ref("entra.managed_identity", "mi-1", instance="directory", environment="global")
SITE = syn.ref("sharepoint.site", "site-1", instance="sharepoint", environment="prod")


def declare(key: str, name: str, **kwargs) -> dict:
    kwargs.setdefault("business_owner", "Maya Chen")
    kwargs.setdefault("technical_owner", "Priya Nair")
    kwargs.setdefault("deputy", "Jon Reyes")
    return syn.agent_declared(f"agent:{key}", T_REG, key, name, **kwargs)


def mapping(key: str, runtime: dict, **kwargs) -> dict:
    event_id = f"map:{runtime['id']}:{runtime.get('generation', '1')}:{runtime['environment']}:{key}"
    return syn.deployment_mapped(event_id, T_REG, runtime, key, **kwargs)


def seen(run_id: str, at: str, target: dict, kind: str = "agent_runtime", **kwargs) -> dict:
    event_id = f"{run_id}:{target['type']}:{target['id']}:{target.get('generation', '1')}"
    return syn.object_seen(event_id, at, target, kind, **kwargs)


def registry(*rows: dict, run_id: str = "reg-1", at: str = T_REG) -> dict:
    return syn.run(run_id, "reg", at, list(rows))


def snapshot(run_id: str, at: str, *rows: dict, scope: str = "inv", **kwargs) -> dict:
    return syn.run(run_id, scope, at, list(rows), **kwargs)


def base_runs() -> list[dict]:
    """One registered agent with one production runtime seen in a fresh, complete snapshot."""
    return [
        registry(declare("CA-1", "Claims Assistant", risk_class="high", purpose="Triage inbound claims"),
                 mapping("CA-1", bot(1), revision_label="v7")),
        snapshot("inv-1", D28, seen("inv-1", D28, bot(1), display_name="Claims Assistant", state="published")),
    ]


# --- response helpers -----------------------------------------------------

def agent_by_key(page: dict, key: str) -> dict:
    matches = [a for a in page["agents"] if a["key"] == key]
    assert len(matches) == 1, f"expected one agent with key {key}, got {len(matches)}"
    return matches[0]


def only(items):
    items = list(items)
    assert len(items) == 1, f"expected exactly one item, got {len(items)}: {items}"
    return items[0]


def all_edges(deps: dict) -> list[dict]:
    return [edge for d in deps["deployments"] for edge in d["dependencies"]]


def edge_to(deps: dict, predicate: str, native_id: str) -> dict:
    return only(e for e in all_edges(deps)
                if e["predicate"] == predicate and e["resource"]["native"]["id"] == native_id)


def scope_coverage(coverage: dict, label: str) -> dict:
    return only(s for s in coverage["scopes"] if s["label"] == label)


def dump_database(store: Store) -> str:
    """Every stored value in every table, as text, for 'never persisted' assertions."""
    chunks: list[str] = []
    with store.engine.connect() as conn:
        for table in sa.inspect(conn).get_table_names():
            for row in conn.exec_driver_sql(f'SELECT * FROM "{table}"'):
                chunks.append(json.dumps([str(v) for v in row]))
    return "\n".join(chunks)


# --- fixtures -------------------------------------------------------------

@pytest.fixture
def world() -> World:
    return World().add_tenant(mini_tenant("tx"))


def seeded_world(now: str = syn.SYNTHETIC_NOW) -> World:
    w = World(now)
    w.reports = syn.seed_demo(w.store)
    return w


def writable_lab(world: World) -> World:
    """Give the empty test workspace a sign-in that may import.

    No sample sign-in in the product holds a permission that writes. Tests of the import path itself
    replace the empty workspace with one whose sign-in does, on a plan without the Free limits.
    """
    from deputyguard import smb_fixture as fx
    world.store.put_tenant(fx.workspace("lab", "Empty test workspace (synthetic)", edition="Essentials", principals=[
        syn.principal("lab-tech", ["inventory.read", "inventory.import", "evidence.read"],
                      label="IT generalist (test workspace)")]))
    return world


# --- one real browser run, shared by every test that reads what the console did ---------------------

APP = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
CHROME = next((p for p in (
    os.environ.get("DEPUTYGUARD_CHROME", ""),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    shutil.which("google-chrome") or "", shutil.which("chromium") or "") if p and Path(p).exists()), None)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class _Failed(dict):
    """Stands in for a browser run that did not finish, so that only the tests which read it fail, with the reason."""

    def __init__(self, why: str) -> None:
        super().__init__()
        self.why = why

    def __getitem__(self, key):
        raise AssertionError(f"this part of the browser run did not finish: {self.why}")


def _quarantine_estate(client, headers) -> None:
    """Invoice assistant and Payroll runner, both running as Finance Automation, beside the sample assets."""
    def post(path: str, body: dict) -> dict:
        response = client.post(path, headers=headers, json=body)
        assert response.status_code == 200, f"{path}: {response.text}"
        return response.json()

    def rows(name: str) -> list[dict]:
        import csv
        import io
        with open(APP / "samples" / name, encoding="utf-8") as handle:
            return list(csv.DictReader(io.StringIO(handle.read())))

    register = [{"asset_key": r["Asset key"], "name": r["Name"], "type": r["Type"], "purpose": r["Purpose"],
                 "status": r["Status"], **({"owner_id": r["Owner ID"], "owner": r["Owner"]} if r["Owner ID"] else {})}
                for r in rows("workspace-5-asset-register.csv")]
    register += [
        {"asset_key": "A-3", "name": "Invoice assistant", "type": "automation", "owner_id": "P-1", "owner": "Ana Ruiz",
         "purpose": "Matches invoices", "status": "active"},
        {"asset_key": "A-4", "name": "Payroll runner", "type": "automation", "owner_id": "P-3", "owner": "Cy Okoro",
         "status": "active"}]
    access = [{"asset_key": r["Asset key"], "resource": r["Resource"], "operation": r["Operation"],
               "resource_name": r["Resource name"], "resource_type": r["Resource type"]}
              for r in rows("workspace-9-access-week-3.csv")]
    access += [
        {"asset_key": "A-3", "resource": "ap-invoices", "operation": "read", "resource_name": "Invoices folder"},
        {"asset_key": "A-4", "resource": "ap-invoices", "operation": "read", "resource_name": "Invoices folder"},
        {"asset_key": "A-3", "resource": "ap-mail-out", "operation": "send", "resource_name": "Outside recipients",
         "resource_type": "external"}]
    at = "2026-12-28T12:00:00Z"
    post("/v1/imports", {"source": "register", "format": "asset_register", "collected_at": at, "rows": register})
    post("/v1/imports", {"source": "access", "format": "access_grants", "collected_at": at, "rows": access})
    assets = {a["key"]: a["id"] for a in client.get("/v1/agents", headers=headers, params={"limit": 50}).json()["agents"]}
    people = {p["person_id"]: p["id"] for p in client.get("/v1/owners", headers=headers).json()["owners"]}
    for key, answers in (("A-3", {"starts": "schedule", "runs_as": "Finance Automation", "verifier_id": people["P-3"]}),
                         ("A-4", {"runs_as": "Finance Automation"})):
        path = f"/v1/assets/{assets[key]}/contract"
        revision = client.get(path, headers=headers).json()["revision"]
        post(path, {"expected_revision": revision, **answers})


@pytest.fixture(scope="session")
def browser():
    """Drive the console in headless Chrome once: the sample workspaces, then a local operator.

    The server is this process, on loopback, over a disposable in-memory store with the seeded samples
    and the two local operator sign-ins. Nothing is read from or written to the local data file.
    """
    import uvicorn
    from fastapi.testclient import TestClient

    from deputyguard import accounts
    from deputyguard import smb_fixture as fx
    from deputyguard.operations import OPERATIONS
    from deputyguard.rest import create_app
    from smbkit import person_id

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
    try:
        result = subprocess.run(script, capture_output=True, text=True, timeout=300)
        assert result.returncode == 0, result.stderr[-3000:] or result.stdout[-3000:]
        client = TestClient(create_app(world.store, world.service))
        leaver = person_id(world, fx.LEAVER, "acct-tech")
        token = {"Authorization": f"Bearer {syn.fixture_token('acct-tech')}"}
        seen = {"seen": json.loads(result.stdout), "rest": client.get(f"/v1/owners/{leaver}/impact", headers=token).json()}
        # DG-01C reads the regulated sample as its four roles. Nothing is set up for it: the sample is seeded.
        regulated = subprocess.run([*script, "dg01c"], capture_output=True, text=True, timeout=300)
        seen["dg01c"] = (json.loads(regulated.stdout) if regulated.returncode == 0
                         else _Failed(regulated.stderr[-3000:] or regulated.stdout[-3000:]))
        # DG-03 continues in the operator's workspace. Its plan and its reviewer are set here, on the server's
        # side, because nothing a browser can send chooses a plan or adds a person.
        workspace = next(t for t in world.store.tenant_ids() if "operator" in world.store.members(t))
        accounts.set_plan(world.store, workspace, "Professional", now=world.clock())
        accounts.grant(world.store, workspace, "reviewer", "reviewer", actor="fixture", now=world.clock())
        later = subprocess.run([*script, "dg03"], capture_output=True, text=True, timeout=300)
        if later.returncode == 0:
            seen["dg03"] = json.loads(later.stdout)
            # What the console may write is read from the operation table, not from the script that drove it.
            seen["dg03"]["allowed_writes"] = sorted(
                {"POST /v1/workspaces", "POST /v1/imports"}
                | {f"POST {re.sub(r'{[a-z_]+}', '{id}', op.path)}" for op in OPERATIONS if op.method == "POST"})
        else:
            seen["dg03"] = _Failed(later.stderr[-3000:] or later.stdout[-3000:])
        # DG-04 goes on in the same workspace. Two more assets are registered and listed by an access export,
        # and their retirement contracts say what starts them and what they run as: the estate the service
        # tests use. That is done here, over REST, because the console's own import and contract screens were
        # already driven above.
        try:
            _quarantine_estate(client, {"Authorization": f"Bearer {syn.fixture_token('operator')}"})
            last = subprocess.run([*script, "dg04"], capture_output=True, text=True, timeout=300)
            if last.returncode == 0:
                seen["dg04"] = json.loads(last.stdout)
                seen["dg04"]["allowed_writes"] = sorted(
                    f"POST {re.sub(r'{[a-z_]+}', '{id}', op.path)}" for op in OPERATIONS if op.method == "POST")
            else:
                seen["dg04"] = _Failed(last.stderr[-3000:] or last.stdout[-3000:])
        except AssertionError as problem:
            seen["dg04"] = _Failed(str(problem))
        # DG-05 retires the same asset in the same workspace: preview, draft, the reviewer's approval, a
        # hand-off and receipts imported as files.
        final = subprocess.run([*script, "dg05"], capture_output=True, text=True, timeout=300)
        if final.returncode == 0:
            seen["dg05"] = json.loads(final.stdout)
            seen["dg05"]["allowed_writes"] = sorted(
                f"POST {re.sub(r'{[a-z_]+}', '{id}', op.path)}" for op in OPERATIONS if op.method == "POST")
        else:
            seen["dg05"] = _Failed(final.stderr[-3000:] or final.stdout[-3000:])
        # DG-06 goes on with the asset DG-05 retired, whose backup can still be recovered. The workspace is put on
        # Premium for this phase and back on Professional afterwards: nothing a browser can send chooses a plan.
        # The case stays, as a case does after a downgrade.
        try:
            accounts.set_plan(world.store, workspace, "Premium", now=world.clock())
            destroyed = subprocess.run([*script, "dg06"], capture_output=True, text=True, timeout=300)
            assert destroyed.returncode == 0, destroyed.stderr[-3000:] or destroyed.stdout[-3000:]
            seen["dg06"] = json.loads(destroyed.stdout)
            seen["dg06"]["allowed_writes"] = sorted(
                f"POST {re.sub(r'{[a-z_]+}', '{id}', op.path)}" for op in OPERATIONS if op.method == "POST")
        except Exception as problem:  # noqa: BLE001  (reported by the tests that read this phase)
            seen["dg06"] = _Failed(f"{type(problem).__name__}: {problem}")
        finally:
            accounts.set_plan(world.store, workspace, "Professional", now=world.clock())
        # DG-02C. Counsel and a security lead join the operator's workspace. A second workspace, the other
        # operator's, is given the synthetic insurer's sources, a compliance officer and an auditor. All of it is
        # done here, on the server's side: nothing a browser can send adds a person or starts a collection.
        try:
            from deputyguard import regulated_fixture as rf
            for who, role in (("counsel", "legal"), ("security", "security")):
                accounts.grant(world.store, workspace, who, role, actor="fixture", now=world.clock())
            theirs = [t for t in world.store.tenant_ids() if "operator-2" in world.store.members(t)]
            practice = theirs[0] if theirs else accounts.create_workspace(
                world.store, "operator-2", "Tidewater practice", now=world.clock()).id
            accounts.set_plan(world.store, practice, "Professional", now=world.clock())
            rf.seed_workspace(world.store, practice, world.clock())
            for who, role in (("compliance", "compliance"), ("auditor", "auditor")):
                accounts.grant(world.store, practice, who, role, actor="fixture", now=world.clock())
            routes = subprocess.run([*script, "dg02c-routes"], capture_output=True, text=True, timeout=300)
            assert routes.returncode == 0, routes.stderr[-3000:] or routes.stdout[-3000:]
            # The chat app is removed from the primary conversation. Only the simulated destination knows.
            world.service.workspace.notify.sinks["teams"].uninstall("19:finance-ops@thread.v2")
            rest = subprocess.run([*script, "dg02c"], capture_output=True, text=True, timeout=300)
            assert rest.returncode == 0, rest.stderr[-3000:] or rest.stdout[-3000:]
            first, second = json.loads(routes.stdout), json.loads(rest.stdout)
            seen["dg02c"] = {**first, **second, **{name: first[name] + second[name] for name in (
                "dead_controls", "console_errors", "requests_elsewhere", "writes")}}
            seen["dg02c"]["allowed_writes"] = sorted(
                f"POST {re.sub(r'{[a-z_]+}', '{id}', op.path)}" for op in OPERATIONS if op.method == "POST")
        except Exception as problem:  # noqa: BLE001  (reported by the tests that read this phase)
            seen["dg02c"] = _Failed(f"{type(problem).__name__}: {problem}")
        # DG-03C. Counsel moves to the second workspace, beside its compliance officer and its auditor: a sign-in
        # belongs to one workspace. Again on the server's side, where no browser request reaches.
        try:
            accounts.revoke(world.store, workspace, "counsel", actor="fixture", now=world.clock())
            accounts.grant(world.store, practice, "counsel", "legal", actor="fixture", now=world.clock())
            clocks = subprocess.run([*script, "dg03c"], capture_output=True, text=True, timeout=300)
            assert clocks.returncode == 0, clocks.stderr[-3000:] or clocks.stdout[-3000:]
            seen["dg03c"] = json.loads(clocks.stdout)
            seen["dg03c"]["allowed_writes"] = sorted(
                f"POST {re.sub(r'{[a-z_]+}', '{id}', op.path)}" for op in OPERATIONS if op.method == "POST")
        except Exception as problem:  # noqa: BLE001  (reported by the tests that read this phase)
            seen["dg03c"] = _Failed(f"{type(problem).__name__}: {problem}")
        # DG-07, last, back in the operator's workspace. What each scripted source answers is set here, on the
        # server's side: nothing a browser can send says what a source holds. The registry's second page never
        # arrives. Invoice matcher is given its contract and an open quarantine case, over REST, because the
        # console's own contract and case screens were driven above.
        try:
            from deputyguard import connectors
            scripts = fx.source_scripts()
            registry = dict(scripts["source-registry.json"])
            registry["frames"] = [{**registry["frames"][0], "missing": [2]}]
            for script_ in (registry, scripts["source-endpoint-signals.json"], scripts["source-scheduler.json"],
                            scripts["source-access-authority.json"]):
                connectors.load_source(world.store, workspace, script_["connector"], script_, at=world.clock())
            headers = {"Authorization": f"Bearer {syn.fixture_token('operator')}"}

            def post(path: str, body: dict) -> dict:
                response = client.post(path, headers=headers, json=body)
                assert response.status_code == 200, f"{path}: {response.text}"
                return response.json()

            assets = {a["key"]: a["id"]
                      for a in client.get("/v1/agents", headers=headers, params={"limit": 50}).json()["agents"]}
            people = {p["person_id"]: p["id"] for p in client.get("/v1/owners", headers=headers).json()["owners"]}
            path = f"/v1/assets/{assets['A-1']}/contract"
            post(path, {"expected_revision": client.get(path, headers=headers).json()["revision"],
                        "starts": "schedule", "runs_as": "Invoice Matching", "verifier_id": people["P-3"]})
            made = post("/v1/quarantines", {"operation_key": "dg07-browser", "asset_id": assets["A-1"],
                                            "mode": "planned", "reason": "Its owner has left and nobody accepted it",
                                            "decision_owner_id": people["P-1"]})
            post(f"/v1/quarantines/{made['id']}/confirmation", {"expected_scope_revision": made["scope"]["revision"]})
            wired = subprocess.run([*script, "dg07"], capture_output=True, text=True, timeout=300)
            assert wired.returncode == 0, wired.stderr[-3000:] or wired.stdout[-3000:]
            seen["dg07"] = json.loads(wired.stdout)
            seen["dg07"]["allowed_writes"] = sorted(
                f"POST {re.sub(r'{[a-z_]+}', '{id}', op.path)}" for op in OPERATIONS if op.method == "POST")
        except Exception as problem:  # noqa: BLE001  (reported by the tests that read this phase)
            seen["dg07"] = _Failed(f"{type(problem).__name__}: {problem}")
        yield seen
    finally:
        server.should_exit = True
        thread.join(timeout=10)


@pytest.fixture(scope="module")
def demo() -> World:
    """The seeded two-tenant estate. Module scoped: tests must treat it as read-only."""
    return seeded_world()
