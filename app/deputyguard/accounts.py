"""Local operator sign-ins, the workspaces they create, memberships and synthetic plan changes.

Everything here runs on the server. Creating a workspace is reached through ``POST /v1/workspaces``.
A membership is granted or revoked in two ways: by the local command (``admin.py``), and by the
workspace's own IT operator from the console (``ext/people.py``), which records the same event and
is held to the same plan limit. Nobody can add themselves, and nothing a caller sends can choose a
plan: changing one stays a server-side fixture function. All of it is recorded in the append-only
workspace event log. Adding a person sends nothing to anybody.

A sign-in is a fixture stand-in for a verified person. It is not an authentication protocol, and
there is no billing: plans are sample records.
"""
from __future__ import annotations

import secrets
import unicodedata
from datetime import datetime

from . import entitlements
from .domain import EDITIONS, SourceScopeConfig, TenantConfig
from .errors import Forbidden, InvalidRequest
from .synthetic import fixture_token

DAY = 86400
ENVIRONMENT = "main"
ROLES = ("technician", "viewer", "reviewer", "compliance", "legal", "auditor", "security",
         "owner", "board", "records", "privacy", "risk", "steward")
# A reviewer decides what someone else asked for and can do nothing else. A business owner or a delegated
# partner can hold that role without taking one of the plan's operator places.
# The same holds for a compliance officer, counsel and an auditor: none of them operates the workspace, and
# preserving a record or reviewing an exception must never need another paid place.
# A business owner, a board reader, a records manager, a privacy officer, a risk owner and a data steward are the
# same: they answer, read or decide, and none of them takes a place the plan charges for.
UNCOUNTED_ROLES = frozenset({"reviewer", "compliance", "legal", "auditor",
                             "owner", "board", "records", "privacy", "risk", "steward"})
OPERATORS = (("operator", "Local operator"), ("operator-2", "Second local operator"),
             ("reviewer", "Local reviewer"), ("compliance", "Local compliance officer"),
             ("counsel", "Local counsel"), ("auditor", "Local auditor"), ("security", "Local security lead"),
             ("owner", "Local business owner"), ("board", "Local board reader"),
             ("records", "Local records manager"), ("privacy", "Local privacy officer"),
             ("risk", "Local risk owner"), ("steward", "Local data steward"))
NAME_LIMIT = 80

# The sources a workspace can hold, one per import format. A source is added to the workspace the first
# time a file of that format is imported, so a workspace never lists a source nobody has used.
SOURCES: dict[str, dict] = {
    "asset_register": dict(key="register", connector="csv.asset_register", instance="register",
                           environment="global", capabilities=["registry"], mode="incremental",
                           freshness_seconds=30 * DAY, label="Asset register", owner="Workspace technician"),
    "device_software": dict(key="devices", connector="csv.device_software", instance="devices",
                            environment=ENVIRONMENT, capabilities=["inventory"], freshness_seconds=8 * DAY,
                            label="Device software inventory", owner="Workspace technician"),
    "aggregate_apps": dict(key="apps", connector="csv.aggregate_apps", instance="apps", environment=ENVIRONMENT,
                           capabilities=["inventory"], freshness_seconds=8 * DAY,
                           label="Application summary export", owner="Workspace technician"),
    "roster": dict(key="roster", connector="csv.roster", instance="roster", environment="global",
                   capabilities=["roster"], freshness_seconds=8 * DAY, label="Staff roster",
                   owner="Workspace technician"),
    # What each registered asset is permitted to do, as the granting system exports it. The export names the
    # asset key for every grant, which is why this source may map a grant to an asset.
    "access_grants": dict(key="access", connector="csv.access_grants", instance="access", environment=ENVIRONMENT,
                          capabilities=["inventory", "relations", "registry"], freshness_seconds=8 * DAY,
                          label="Access export", owner="Workspace technician"),
    # A model or system registry kept elsewhere, exported as a file. Like the asset register it declares systems.
    "model_registry": dict(key="models", connector="csv.model_registry", instance="models", environment="global",
                           capabilities=["registry"], mode="incremental", freshness_seconds=30 * DAY,
                           label="Model or system registry export", owner="Workspace technician"),
    # What starts each automation and the account it runs as, as the scheduler exports it. The export names the
    # asset key of each job, which is the only thing that ties a job to a system.
    "scheduler_jobs": dict(key="jobs", connector="csv.scheduler_jobs", instance="jobs", environment=ENVIRONMENT,
                           capabilities=["inventory", "relations", "registry"], freshness_seconds=8 * DAY,
                           label="Scheduler export", owner="Workspace technician"),
    # The agents an agent-building platform lists, exported as a file.
    "platform_agents": dict(key="platform", connector="csv.platform_agents", instance="platform",
                            environment=ENVIRONMENT, capabilities=["inventory", "registry"],
                            freshness_seconds=8 * DAY, label="Agent platform export", owner="Workspace technician"),
}
# What a person types in themselves: a person who is on no staff list yet, or a leaving date. It is a source of
# its own so that every typed entry stays apart from what a file says, and a newer staff list still has the last
# word. It is made the first time somebody types one.
TYPED_SOURCE = dict(key="typed", connector="typed.people", instance="typed", environment="global",
                    capabilities=["roster", "registry"], mode="incremental", freshness_seconds=366 * DAY,
                    label="Typed in by a person", owner="Workspace technician")
# The staff roster and the asset register are the workspace's own records. A list that names each computer is the
# inventory list a plan counts. A counts-only application summary names no computer and no person, answers the
# first question a workspace is opened for, and is kept on every plan beside it without being counted.
INVENTORY_FORMATS = ("device_software",)
INVENTORY_KEYS = tuple(SOURCES[f]["key"] for f in INVENTORY_FORMATS)
UNCOUNTED_INVENTORY_FORMATS = ("aggregate_apps",)


def seed_operators(store) -> None:
    """The local sign-ins this build offers. Seeding again changes nothing."""
    for key, label in OPERATORS:
        store.put_account(key, label, fixture_token(key))


def name_person(store, account_key: str, name) -> str:
    """Keep the name a local sign-in gives for itself. A sample sign-in is an invented person and cannot."""
    if store.account_by_key(account_key) is None:
        raise Forbidden()
    label = clean_name(value=name)
    store.name_account(account_key, label)
    return label


def clean_name(value) -> str:
    """A workspace name is data: bounded, single line, kept exactly as typed otherwise."""
    if not isinstance(value, str):
        raise InvalidRequest("name must be text.")
    name = value.strip()
    if not 1 <= len(name) <= NAME_LIMIT or any(unicodedata.category(ch).startswith("C") for ch in name):
        raise InvalidRequest(f"name must be one line of 1 to {NAME_LIMIT} characters.")
    return name


def create_workspace(store, account_key: str, name, *, now: datetime) -> TenantConfig:
    """A new, empty workspace on the Free plan, with the caller as its technician."""
    account = store.account_by_key(account_key)
    if account is None:
        raise Forbidden()                       # sample sign-ins do not create workspaces
    label = clean_name(name)
    if store.memberships(account_key):
        raise entitlements.exceeded("Free", "workspaces", cap=1, used=len(store.memberships(account_key)),
                                    message="This sign-in already has a workspace. This build keeps one per "
                                            "sign-in.")
    tenant_id = "ws-" + secrets.token_hex(8)
    config = store.put_tenant(TenantConfig(id=tenant_id, label=label, synthetic=False, edition="Free",
                                           environments=(ENVIRONMENT,), scopes=()))
    store.append_event(tenant_id, "plan_set", actor="system", at=now, payload={"edition": "Free", "reason": "created"})
    store.append_event(tenant_id, "membership_granted", subject=account_key, actor=account_key, at=now,
                       payload={"role": "technician"})
    return config


def _workspace(store, tenant_id: str) -> TenantConfig:
    tenant = store.tenant(tenant_id)
    if tenant is None or tenant.synthetic:
        raise ValueError("not an operator workspace: sample workspaces and their plans are part of the fixture")
    return tenant


def grant(store, tenant_id: str, account_key: str, role: str, *, actor: str, now: datetime) -> None:
    tenant = _workspace(store, tenant_id)
    if role not in ROLES or store.account_by_key(account_key) is None:
        raise ValueError("unknown role or sign-in")
    members = store.members(tenant_id)
    if account_key in members:
        raise ValueError("already a member; revoke first to change the role")
    allowed = entitlements.limit(tenant.edition, "technicians")
    seats = seats_used(members)
    if role not in UNCOUNTED_ROLES and allowed is not None and seats >= allowed:
        raise entitlements.exceeded(tenant.edition, "technicians",
                                    "This plan has one person per workspace.", used=seats)
    store.append_event(tenant_id, "membership_granted", subject=account_key, actor=actor, at=now,
                       payload={"role": role})


def seats_used(members: dict[str, str]) -> int:
    """Members who count against the plan's limit on people. A reviewer does not."""
    return sum(1 for role in members.values() if role not in UNCOUNTED_ROLES)


def revoke(store, tenant_id: str, account_key: str, *, actor: str, now: datetime) -> None:
    _workspace(store, tenant_id)
    if account_key not in store.members(tenant_id):
        raise ValueError("not a member")
    store.append_event(tenant_id, "membership_revoked", subject=account_key, actor=actor, at=now)


def set_plan(store, tenant_id: str, edition: str, *, now: datetime, reason: str = "fixture") -> None:
    """Record a synthetic plan change. Nothing is deleted, hidden or rewritten by it, in either direction."""
    if edition not in EDITIONS:
        raise ValueError("unknown plan")
    tenant = _workspace(store, tenant_id)
    store.append_event(tenant_id, "plan_set", actor="fixture", at=now,
                       payload={"edition": edition, "previous": tenant.edition, "reason": reason})


def source_for(tenant: TenantConfig, format_id: str) -> SourceScopeConfig | None:
    template = SOURCES.get(format_id)
    return tenant.scope(template["key"]) if template else None


def ensure_typed_source(store, tenant: TenantConfig) -> TenantConfig:
    """Add the source for what people type in to an operator workspace, if it is not there yet."""
    if tenant.synthetic or tenant.scope(TYPED_SOURCE["key"]) is not None:
        return tenant
    base = store.tenant(tenant.id)
    store.put_tenant(base.model_copy(update={"scopes": (*base.scopes, SourceScopeConfig.model_validate(TYPED_SOURCE))}))
    return store.tenant(tenant.id)


def ensure_source(store, tenant: TenantConfig, format_id: str) -> TenantConfig:
    """Add this format's source to an operator workspace if it is not there yet."""
    if tenant.synthetic or source_for(tenant, format_id) is not None:
        return tenant
    scope = SourceScopeConfig.model_validate(SOURCES[format_id])
    base = store.tenant(tenant.id)
    store.put_tenant(base.model_copy(update={"scopes": (*base.scopes, scope)}))
    return store.tenant(tenant.id)
