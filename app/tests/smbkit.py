"""Helpers for the small-business acceptance tests. Everything is synthetic."""
from __future__ import annotations

from deputyguard import smb_fixture as fx
from deputyguard import synthetic as syn

from conftest import NOW, World

W = "w1"
TECH, VIEWER = "w1-tech", "w1-viewer"
D1, D2, D3 = "2026-12-14T08:00:00Z", "2026-12-21T08:00:00Z", "2026-12-28T08:00:00Z"
T0 = "2026-11-02T10:00:00Z"
ALL_SCOPES = ("register", "apps", "devices", "roster", "platform", "scheduler", "grants", "runtime")


def smb_world(now: str = NOW, **kwargs) -> World:
    return World(now).add_tenant(fx.workspace(W, "Test firm (synthetic)", principals=[
        syn.principal(TECH, ["inventory.read", "inventory.import", "evidence.read"]),
        syn.principal(VIEWER, ["inventory.read"]),
    ], **kwargs))


def dump(model) -> dict:
    return model.model_dump(mode="json")


def today(world: World, principal: str = TECH) -> dict:
    return dump(world.service.workspace.findings_list(world.ctx(principal)))


def products(world: World, principal: str = TECH) -> list[dict]:
    return dump(world.service.workspace.products_list(world.ctx(principal)))["products"]


def changes(world: World, principal: str = TECH, **kwargs) -> list[dict]:
    return dump(world.service.workspace.changes_list(world.ctx(principal), **kwargs))["changes"]


def people(world: World, principal: str = TECH) -> list[dict]:
    return dump(world.service.workspace.owners_list(world.ctx(principal)))["owners"]


def asset_id(world: World, key: str, principal: str = TECH) -> str:
    matches = [a["id"] for a in world.agents(principal, limit=200)["agents"] if a["key"] == key]
    assert len(matches) == 1, f"expected one system with key {key}"
    return matches[0]


def card(world: World, key: str, principal: str = TECH) -> dict:
    return dump(world.service.workspace.asset_get(world.ctx(principal), asset_id(world, key, principal)))


def person_id(world: World, native_id: str, principal: str = TECH) -> str:
    matches = [p["id"] for p in people(world, principal) if p["person_id"] == native_id]
    assert len(matches) == 1, f"expected one person {native_id}"
    return matches[0]


def impact(world: World, native_id: str, principal: str = TECH) -> dict:
    return dump(world.service.workspace.owner_impact(world.ctx(principal), person_id(world, native_id, principal)))


def all_findings(page: dict) -> list[dict]:
    baseline = page["baseline_review"]["findings"] if page["baseline_review"] else []
    return page["needs_decision"] + baseline


def found(page: dict, rule: str, name: str | None = None) -> list[dict]:
    return [f for f in all_findings(page) if f["rule"] == rule and (name is None or f["subject"]["name"] == name)]


# --- rows ------------------------------------------------------------------------------------------

def sw(n: int, product: str, publisher: str | None = None, team: str = "Tax", version: str = "1.0") -> dict:
    return {"device_id": f"dev-{n:03d}", "product": product, "publisher": publisher or "", "version": version,
            "team": team, "device_status": "reporting"}


def devices_run(run_id: str, at: str, software: list[dict], **kwargs) -> dict:
    listed = sorted({r["device_id"] for r in software})
    devices = [{"device_id": d, "team": "", "device_status": "reporting"} for d in listed]
    return syn.run(run_id, "devices", at, fx.device_rows(run_id, at, software, devices), **kwargs)


def apps_run(run_id: str, at: str, *counts: tuple[str, int]) -> dict:
    summary = [{"product": name, "publisher": "", "version": "", "device_count": count} for name, count in counts]
    return syn.run(run_id, "apps", at, fx.aggregate_rows(run_id, at, summary))


def roster_run(run_id: str, at: str, *rows: tuple) -> dict:
    """Rows are ``(person_id, name, status, end_date)``."""
    people_rows = [{"person_id": pid, "name": name, "team": "Finance", "status": status, "end_date": end}
                   for pid, name, status, end in rows]
    return syn.run(run_id, "roster", at, fx.roster_rows(run_id, at, people_rows))


def register(*rows: dict, run_id: str = "reg-1", at: str = T0) -> dict:
    return syn.run(run_id, "register", at, list(rows))


def declare(key: str, name: str, *, at: str = T0, event: str | None = None, **fields) -> dict:
    fields.setdefault("asset_type", "automation")
    return syn.agent_declared(event or f"declare:{key}:{at}", at, key, name, **fields)


def mapped(key: str, target: dict, at: str = T0) -> dict:
    return syn.deployment_mapped(f"map:{key}:{target['id']}", at, target, key)


def wf(name: str) -> dict:
    return fx.runtime("workflow", name)


def platform_run(run_id: str, at: str, *rows: dict, **kwargs) -> dict:
    return syn.run(run_id, "platform", at, list(rows), **kwargs)


def scheduler_run(run_id: str, at: str, *jobs: tuple, **kwargs) -> dict:
    """Jobs are ``(task_id, target, state)``."""
    rows = []
    for task_id, target, state in jobs:
        rows.append(syn.seen(run_id, at, fx.task(task_id), "scheduler", display_name=f"Job {task_id}", state=state))
        rows.append(syn.relation(f"{run_id}:triggers:{task_id}", at, fx.task(task_id), "TRIGGERS", target))
    return syn.run(run_id, "scheduler", at, rows, **kwargs)


def grants_run(run_id: str, at: str, *rows: dict, **kwargs) -> dict:
    return syn.run(run_id, "grants", at, list(rows), **kwargs)


def runtime_run(run_id: str, at: str, *rows: dict) -> dict:
    return syn.run(run_id, "runtime", at, list(rows))


def refresh(world: World, at: str, *scopes: str, tag: str = "fresh") -> None:
    """Complete, empty runs so the named sources count as current at ``at``."""
    world.load(W, *[syn.run(f"{tag}-{scope}", scope, at, []) for scope in scopes])
