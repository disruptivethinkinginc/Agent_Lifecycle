"""Typed rows for explicit imports, and a formula-safe CSV writer.

The browser parses a file locally and, only when the operator chooses to import, sends rows
that contain nothing but the fields listed here. This module is the authority on those
fields: a row with anything else is rejected, by field name, without storing its content.
Accepted rows become ordinary observations and go through the same append-only import path
as every other source.
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from .domain import ACTION_PREDICATE, SafeId, Token, canonical_json, sha256
from .redaction import safe_name, screen

FORMATS_PATH = Path(__file__).parent / "web" / "formats.json"
MAX_ROWS = 5000
MAX_BODY_BYTES = 2 * 1024 * 1024

Cell = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class _Row(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DeviceSoftwareRow(_Row):
    """Device grain: one product on one device."""

    device_id: SafeId
    product: Cell
    publisher: Cell | None = None
    version: Cell | None = None
    team: Cell | None = None
    device_status: Literal["reporting", "not_reporting"] | None = None
    # What a person would call the computer, and who mainly uses it, where the export says. Both are labels kept
    # beside the device code so that a person can choose and read by name. Neither identifies anybody.
    device_name: Cell | None = None
    user: Cell | None = None


class AggregateAppRow(_Row):
    """Aggregate grain: a product and a count of devices. It names no device."""

    product: Cell
    publisher: Cell | None = None
    version: Cell | None = None
    device_count: int = Field(ge=0, le=10_000_000)


class RosterRow(_Row):
    person_id: SafeId
    name: Cell
    status: Literal["active", "departed", "on_leave"] | None = None
    team: Cell | None = None
    end_date: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")] | None = None


class AssetRegisterRow(_Row):
    """One automation, agent or AI tool the business relies on, as its owner describes it."""

    asset_key: Token
    name: Cell
    type: Literal["tool", "automation", "agent"] | None = None
    owner_id: SafeId | None = None       # the staff identifier; a name alone identifies nobody
    owner: Cell | None = None
    deputy_id: SafeId | None = None
    deputy: Cell | None = None
    purpose: Cell | None = None
    status: Literal["proposed", "active", "retiring", "retired", "removed"] | None = None
    risk: Literal["low", "medium", "high"] | None = None
    # Where the system sits, where the list says. Both are labels a person reads and groups by; neither changes
    # what the row declares, so neither is part of the row's identity.
    line_of_business: Cell | None = None
    team: Cell | None = None


class AccessGrantRow(_Row):
    """One thing an asset is permitted to do to one resource, as the system that grants it reports it.

    A grant says what the asset could do. It says nothing about whether it ever did.
    """

    asset_key: Token
    resource: SafeId                     # the granting system's own identifier for the resource
    operation: Literal["read", "write", "delete", "send"]
    resource_name: Cell | None = None
    resource_type: Literal["store", "tool", "external"] | None = None
    classification: Literal["public", "internal", "confidential", "restricted"] | None = None
    grant_ref: SafeId | None = None


class ModelRegistryRow(_Row):
    """One system as a model or system registry lists it: what it is, who answers for it and how it was reviewed."""

    asset_key: Token
    name: Cell
    type: Literal["tool", "automation", "agent"] | None = None
    owner_id: SafeId | None = None
    owner: Cell | None = None
    purpose: Cell | None = None
    status: Literal["proposed", "active", "retiring", "retired", "removed"] | None = None
    risk: Literal["low", "medium", "high"] | None = None
    approval: Literal["approved", "restricted", "prohibited", "unreviewed"] | None = None
    review_due: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")] | None = None


class SchedulerJobRow(_Row):
    """One job a scheduler holds: what it starts and, where the export says, the account it runs as."""

    asset_key: Token
    job: SafeId
    job_name: Cell | None = None
    state: Literal["enabled", "disabled"] | None = None
    runs_as: SafeId | None = None


class PlatformAgentRow(_Row):
    """One agent as the platform it was built on lists it."""

    asset_key: Token
    name: Cell
    owner_id: SafeId | None = None
    owner: Cell | None = None
    purpose: Cell | None = None
    state: Literal["published", "draft", "disabled"] | None = None


ROW_MODELS: dict[str, type[_Row]] = {
    "device_software": DeviceSoftwareRow, "aggregate_apps": AggregateAppRow, "roster": RosterRow,
    "asset_register": AssetRegisterRow, "access_grants": AccessGrantRow,
    "model_registry": ModelRegistryRow, "scheduler_jobs": SchedulerJobRow, "platform_agents": PlatformAgentRow,
}
# An import may only target a source that was configured for that kind of export.
CONNECTOR = {"device_software": "csv.device_software", "aggregate_apps": "csv.aggregate_apps", "roster": "csv.roster",
             "asset_register": "csv.asset_register", "access_grants": "csv.access_grants",
             "model_registry": "csv.model_registry", "scheduler_jobs": "csv.scheduler_jobs",
             "platform_agents": "csv.platform_agents"}
# The formats whose rows put a system on the workspace's list. The plan's limit on tracked agents applies to each.
DECLARES = frozenset({"asset_register", "model_registry", "platform_agents"})
DEVICE_TYPE = "device.managed"
RUNTIME_TYPE = "automation.runtime"
JOB_TYPE = "scheduler.job"
ACCOUNT_TYPE = "identity.account"
PLATFORM_TYPE = "platform.agent"
ACCESS_INSTANCE = "access"             # where the access export files a runtime; a scheduler export points at the same one
# A key the browser worked out from a name, for a file that holds no staff number or asset key.
NAME_KEY = "name-"
ACCESS_TYPE = {"store": "access.store", "tool": "access.tool", "external": "access.external"}
ACCESS_KIND = {"store": "store", "tool": "tool", "external": "external_party"}
# One row of these formats becomes several observations, so a row is screened whole before any of it is kept.
SCREENED_WHOLE = frozenset({"access_grants"})


def formats() -> list[dict]:
    return json.loads(FORMATS_PATH.read_text(encoding="utf-8"))["formats"]


def parse_row(format_id: str, raw: Any) -> tuple[_Row | None, list[str], str]:
    """Return ``(row, bad_field_names, reason)``. Empty optional cells count as absent."""
    if not isinstance(raw, dict):
        return None, [], "not_an_object"
    model = ROW_MODELS[format_id]
    if format_id in SCREENED_WHOLE:
        flagged = screen(raw)
        if flagged:
            return None, sorted({safe_name(k) for k, v in raw.items() if screen({k: v})}), flagged[0]
    cleaned = {k: v for k, v in raw.items()
               if not (v is None or (isinstance(v, str) and not v.strip())) or model.model_fields.get(k) is None
               or model.model_fields[k].is_required()}
    try:
        return model.model_validate(cleaned), [], ""
    except ValidationError as error:
        problems = error.errors(include_url=False, include_context=False, include_input=False)
        fields = sorted({safe_name(e["loc"][0]) if e.get("loc") else "?" for e in problems})
        unknown = any(e["type"] == "extra_forbidden" for e in problems)
        missing = any(e["type"] in ("missing", "string_too_short") for e in problems)
        return None, fields, "unknown_field" if unknown else ("missing" if missing else "invalid")


def run_identity(scope_key: str, format_id: str, collected_at: str, complete: bool, rows: list) -> str:
    """The same file, for the same source and time, is the same run. Replaying it adds nothing."""
    try:
        body = json.dumps(rows, sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        body = repr(type(rows))
    return "imp-" + sha256(canonical_json([scope_key, format_id, collected_at, complete]) + body)[:20]


def _event(run_id: str, tag: str, *parts: Any) -> str:
    return f"{run_id}:{tag}:{sha256(canonical_json(list(parts)))[:16]}"


def _observation(kind: str, event_id: str, at: str, **fields: Any) -> dict:
    row = {"spec": "deputyguard.observation/1", "kind": kind, "event_id": event_id, "event_version": 1, "occurred_at": at}
    row.update({k: v for k, v in fields.items() if v is not None})
    return row


def to_observations(format_id: str, run_id: str, at: str, rows: list[_Row]) -> list[dict]:
    """Typed rows as ordinary observations. References carry no instance: the source's own is used."""
    out: list[dict] = []
    if format_id == "device_software":
        status: dict[str, str | None] = {}
        for row in rows:
            status[row.device_id] = status.get(row.device_id) or row.device_status
        for device_id, state in status.items():
            name = next((row.device_name for row in rows if row.device_id == device_id and row.device_name), None)
            out.append(_observation("object_seen", _event(run_id, "d", device_id, *([name] if name else [])), at,
                                    subject={"type": DEVICE_TYPE, "id": device_id}, resource_kind="endpoint",
                                    state=state, display_name=name))
        for row in rows:
            # The event is named from the fields a row always had, so that a file imported before computer and
            # user names were read is still the same import.
            out.append(_observation(
                "installation_seen",
                _event(run_id, "i", row.model_dump(mode="json", exclude={"device_name", "user"})), at,
                subject={"type": DEVICE_TYPE, "id": row.device_id}, product_name=row.product,
                publisher=row.publisher, version=row.version, team=row.team))
    elif format_id == "aggregate_apps":
        for row in rows:
            out.append(_observation(
                "software_reported", _event(run_id, "a", row.model_dump(mode="json")), at, product_name=row.product,
                publisher=row.publisher, version=row.version, device_count=row.device_count))
    elif format_id == "roster":
        for row in rows:
            # A listed person with no status column is taken as on the roster; an end date still governs.
            out.append(_observation(
                "person_listed", _event(run_id, "p", row.model_dump(mode="json")), at, person_id=row.person_id,
                display_name=row.name, status=row.status or "active", team=row.team, end_date=row.end_date))
    elif format_id == "asset_register":
        for row in rows:
            # A register row is a declaration. A row that is absent from a later file retires nothing.
            out.append(_observation(
                "agent_declared",
                _event(run_id, "r", row.model_dump(mode="json", exclude={"line_of_business", "team"})), at,
                agent_key=row.asset_key,
                display_name=row.name, purpose=row.purpose, asset_type=row.type or "automation",
                business_owner=row.owner, business_owner_ref=row.owner_id, deputy=row.deputy,
                deputy_ref=row.deputy_id, lifecycle=row.status or "active", risk_class=row.risk or "unclassified"))
    elif format_id == "access_grants":
        # The export names the asset each grant belongs to. That explicit key is the only thing that ties a
        # grant to an asset; a matching name never does.
        runtimes = list(dict.fromkeys(row.asset_key for row in rows))
        resources: dict[tuple[str, str], AccessGrantRow] = {}
        for row in rows:
            key = (row.resource_type or "store", row.resource)
            held = resources.get(key)
            if held is None or (held.resource_name is None and row.resource_name is not None):
                resources[key] = row
        for asset_key in runtimes:
            ref = {"type": RUNTIME_TYPE, "id": asset_key}
            out.append(_observation("object_seen", _event(run_id, "w", asset_key), at, subject=ref,
                                    resource_kind="agent_runtime"))
            out.append(_observation("deployment_mapped", _event(run_id, "m", asset_key), at, subject=ref,
                                    agent_key=asset_key))
        for (kind, native), row in resources.items():
            out.append(_observation(
                "object_seen", _event(run_id, "t", kind, native), at, subject={"type": ACCESS_TYPE[kind], "id": native},
                resource_kind=ACCESS_KIND[kind], display_name=row.resource_name, classification=row.classification))
        listed: set[tuple] = set()
        for row in rows:
            kind = row.resource_type or "store"
            edge = (row.asset_key, kind, row.resource, row.operation)
            if edge in listed:
                continue
            listed.add(edge)
            out.append(_observation(
                "relation_asserted", _event(run_id, "g", *edge), at, subject={"type": RUNTIME_TYPE, "id": row.asset_key},
                object={"type": ACCESS_TYPE[kind], "id": row.resource}, predicate=ACTION_PREDICATE[row.operation].value,
                attribution="authorized", grant_ref=row.grant_ref, rights=[row.operation]))
    elif format_id == "model_registry":
        for row in rows:
            out.append(_observation(
                "agent_declared", _event(run_id, "r", row.model_dump(mode="json")), at, agent_key=row.asset_key,
                display_name=row.name, purpose=row.purpose, asset_type=row.type or "automation",
                business_owner=row.owner, business_owner_ref=row.owner_id, lifecycle=row.status or "active",
                risk_class=row.risk or "unclassified", approval=row.approval or "unreviewed",
                review_due=row.review_due))
    elif format_id == "platform_agents":
        lifecycle = {"published": "active", "draft": "proposed", "disabled": "retired"}
        for row in rows:
            ref = {"type": PLATFORM_TYPE, "id": row.asset_key}
            out.append(_observation(
                "agent_declared", _event(run_id, "r", row.model_dump(mode="json")), at, agent_key=row.asset_key,
                display_name=row.name, purpose=row.purpose, asset_type="agent", business_owner=row.owner,
                business_owner_ref=row.owner_id, lifecycle=lifecycle.get(row.state or "published", "active")))
            out.append(_observation("object_seen", _event(run_id, "w", row.asset_key), at, subject=ref,
                                    resource_kind="agent_runtime", display_name=row.name, state=row.state))
            out.append(_observation("deployment_mapped", _event(run_id, "m", row.asset_key), at, subject=ref,
                                    agent_key=row.asset_key))
    elif format_id == "scheduler_jobs":
        # A job starts a runtime. The runtime is the one the access export files under the same key, so that what
        # starts a system and what it can reach are said of one running copy, not of two.
        seen: set[tuple] = set()

        def once(tag: str, *parts: Any) -> bool:
            if (tag, *parts) in seen:
                return False
            seen.add((tag, *parts))
            return True

        for row in rows:
            runtime = {"type": RUNTIME_TYPE, "id": row.asset_key, "instance": ACCESS_INSTANCE}
            job = {"type": JOB_TYPE, "id": row.job}
            if once("w", row.asset_key):
                out.append(_observation("object_seen", _event(run_id, "w", row.asset_key), at, subject=runtime,
                                        resource_kind="agent_runtime"))
                out.append(_observation("deployment_mapped", _event(run_id, "m", row.asset_key), at, subject=runtime,
                                        agent_key=row.asset_key))
            if once("j", row.job):
                out.append(_observation("object_seen", _event(run_id, "j", row.job), at, subject=job,
                                        resource_kind="scheduler", display_name=row.job_name, state=row.state))
            if once("t", row.job, row.asset_key):
                out.append(_observation("relation_asserted", _event(run_id, "t", row.job, row.asset_key), at,
                                        subject=job, object=runtime, predicate="TRIGGERS", attribution="authorized"))
            if row.runs_as:
                account = {"type": ACCOUNT_TYPE, "id": row.runs_as}
                if once("a", row.runs_as):
                    out.append(_observation("object_seen", _event(run_id, "a", row.runs_as), at, subject=account,
                                            resource_kind="service_principal"))
                if once("u", row.asset_key, row.runs_as):
                    out.append(_observation("relation_asserted", _event(run_id, "u", row.asset_key, row.runs_as), at,
                                            subject=runtime, object=account, predicate="RUNS_AS",
                                            attribution="authorized"))
    return out


def counted(format_id: str, rows: list[_Row]) -> dict[str, int]:
    """What a file's kept rows name, in the things a person would count. Never the number of records stored."""
    if format_id == "device_software":
        return {"computers": len({row.device_id for row in rows}), "applications on them": len(rows)}
    if format_id == "aggregate_apps":
        return {"applications": len({(row.product, row.publisher, row.version) for row in rows})}
    if format_id == "roster":
        return {"people": len({row.person_id for row in rows})}
    if format_id in DECLARES:
        return {"systems": len({row.asset_key for row in rows})}
    if format_id == "access_grants":
        return {"systems": len({row.asset_key for row in rows}),
                "things they can reach": len({(row.resource_type or "store", row.resource) for row in rows})}
    if format_id == "scheduler_jobs":
        return {"systems": len({row.asset_key for row in rows}), "jobs": len({row.job for row in rows})}
    return {}


def rejected_marker(run_id: str, row: int, fields: list[str], reason: str) -> dict:
    """Stands in for a row that failed the typed check. It fails the observation schema by design, so the
    import path counts it, records field names only and marks the snapshot incomplete."""
    return {"spec": "deputyguard.observation/1", "kind": "import_row_rejected", "event_id": f"{run_id}:x:{row}",
            "row": row, "reason": reason, "fields": list(fields)}


# --- export ---------------------------------------------------------------------------------------

_FORMULA_LEAD = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value: Any) -> str:
    """Text that a spreadsheet will show as text. A leading formula character gets an apostrophe."""
    text = "" if value is None else str(value)
    text = text.replace("\r", " ").replace("\n", " ").replace("\x00", "")
    return "'" + text if text.startswith(_FORMULA_LEAD) else text


def write_csv(columns: list[str], rows: list[dict]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([safe_cell(row.get(column)) for column in columns])
    return out.getvalue()
