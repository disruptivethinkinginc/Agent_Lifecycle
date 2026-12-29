"""Append-only observation import.

A collector run arrives as an envelope: a manifest plus rows. Each row is screened,
validated against the allowlisted schema, checked against what its source is permitted
to assert, deduplicated, and then appended. Rows that fail are quarantined with a reason
code and field names only; their content is neither stored nor logged.

Completeness is recomputed here. A manifest that says ``complete`` is one input; the
tenant's own scope configuration decides whether the run can bound absence.
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping

from pydantic import ValidationError

from .domain import (OBSERVATION, Capability, RunManifest, SourceScopeConfig, TenantConfig, canonical_json,
                     edge_id, evidence_id, iso, node_id, normalize_name, parse_timestamp, resolve, sha256)
from .redaction import describe_validation_errors, screen
from .store import Store, Transaction

log = logging.getLogger("deputyguard.ingest")

MAX_ROWS = 50_000

_REQUIRED_CAPABILITY = {
    "object_seen": Capability.INVENTORY,
    "software_reported": Capability.INVENTORY,
    "installation_seen": Capability.INVENTORY,
    "activity_observed": Capability.ACTIVITY,
    "usage_signal": Capability.ACTIVITY,
    "agent_declared": Capability.REGISTRY,
    "deployment_mapped": Capability.REGISTRY,
    "product_reviewed": Capability.REGISTRY,
    "person_listed": Capability.ROSTER,
    "decision_recorded": Capability.RECORDS,
}
_RELATION_CAPABILITY = {"declared": Capability.REGISTRY, "authorized": Capability.RELATIONS}
_EVENT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}")


class ImportRejected(Exception):
    """The whole run was refused. Nothing from it was appended."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass
class ImportReport:
    run_id: str
    scope_id: str
    status: str                      # "imported" or "replayed"
    complete: bool
    reason_codes: list[str]
    rows: int
    accepted: int = 0
    duplicates: int = 0
    quarantined: dict[str, int] = field(default_factory=dict)


def snapshot_item(tenant_id: str, scope: SourceScopeConfig, observation) -> str | None:
    """Key under which a snapshot lists an item, so later complete snapshots can miss it."""
    kind = observation.kind
    if kind == "object_seen":
        return "n|" + node_id(tenant_id, resolve(observation.subject, scope))
    if kind == "relation_asserted":
        source = node_id(tenant_id, resolve(observation.subject, scope))
        target = node_id(tenant_id, resolve(observation.object, scope))
        return "e|" + edge_id(tenant_id, source, observation.predicate.value, target) + "|" + observation.attribution
    if kind == "installation_seen":
        device = node_id(tenant_id, resolve(observation.subject, scope))
        return "i|" + device + "|" + normalize_name(observation.product_name)
    if kind == "software_reported":
        return "a|" + normalize_name(observation.product_name)
    if kind == "person_listed":
        return "p|" + observation.person_id
    return None


def _references(observation) -> list:
    refs = [getattr(observation, name) for name in ("subject", "object") if hasattr(observation, name)]
    bridge = getattr(observation, "bridge", None)
    if bridge is not None:
        refs.append(bridge.runtime)
    return refs


def _capability_gap(observation, scope: SourceScopeConfig) -> str | None:
    if observation.kind == "relation_asserted":
        needed = _RELATION_CAPABILITY.get(observation.attribution)
        if needed is None:   # an inferred link is only a proposal; any source may make one
            return None
    else:
        needed = _REQUIRED_CAPABILITY[observation.kind]
    return None if scope.has(needed) else needed.value


def _raw_digest(raw: Any) -> str:
    try:
        return "sha256:" + sha256(json.dumps(raw, sort_keys=True, default=str))
    except (TypeError, ValueError):
        return "sha256:" + sha256(repr(type(raw)))


def _safe_event(raw: Any) -> tuple[str | None, int | None]:
    """Identify a rejected row for the operator, but only if its identifiers are well formed."""
    if not isinstance(raw, dict):
        return None, None
    event_id, version = raw.get("event_id"), raw.get("event_version", 1)
    ok_id = isinstance(event_id, str) and _EVENT_ID.fullmatch(event_id)
    ok_version = isinstance(version, int) and not isinstance(version, bool) and 1 <= version <= 1_000_000
    return (event_id if ok_id else None), (version if ok_version else None)


def import_run(store: Store, tenant_id: str, envelope: Mapping[str, Any], *, received_at: datetime) -> ImportReport:
    tenant = store.tenant(tenant_id)
    if tenant is None:
        raise ImportRejected("unknown_tenant")
    if (not isinstance(envelope, Mapping) or set(envelope) != {"manifest", "observations"}
            or not isinstance(envelope["manifest"], Mapping) or not isinstance(envelope["observations"], list)
            or len(envelope["observations"]) > MAX_ROWS):
        raise ImportRejected("invalid_envelope")
    try:
        manifest = RunManifest.model_validate(dict(envelope["manifest"]))
        started, ended = parse_timestamp(manifest.started_at), parse_timestamp(manifest.ended_at)
    except (ValidationError, ValueError):
        raise ImportRejected("invalid_manifest") from None
    scope = tenant.scope(manifest.scope)
    if scope is None:
        raise ImportRejected("unknown_scope")

    rows = envelope["observations"]
    manifest_digest = "sha256:" + sha256(canonical_json(manifest.model_dump(mode="json")))
    received = iso(received_at)
    report = ImportReport(run_id=manifest.run_id, scope_id=tenant.scope_id(scope.key), status="imported",
                          complete=False, reason_codes=[], rows=len(rows))

    with store.transaction(tenant_id) as tx:
        existing = tx.find_run(scope.key, manifest.run_id)
        if existing is not None and existing.manifest_digest != manifest_digest:
            tx.insert_quarantine(
                scope_key=scope.key, run_id=manifest.run_id, event_id=None, event_version=None,
                reason_code="run_manifest_conflict", detail="run identifier reused with a different manifest",
                payload_digest=manifest_digest, conflicts_with=None, received_at=received)
            conflict = True
        else:
            conflict = False
            quarantined, items = _append_rows(tx, tenant, scope, manifest.run_id, rows, received, report)
            reasons = _incompleteness(tenant, scope, manifest, len(rows), quarantined, items)
            if existing is None:
                tx.insert_run(
                    scope_key=scope.key, run_id=manifest.run_id, manifest_digest=manifest_digest,
                    started_at=iso(started), ended_at=iso(ended),
                    watermark=iso(parse_timestamp(manifest.watermark)) if manifest.watermark else None,
                    observed_partitions=json.dumps(sorted(set(manifest.observed_partitions))),
                    complete=not reasons, reason_codes=json.dumps(reasons),
                    rows_declared=manifest.rows, rows_received=len(rows), received_at=received)
                report.complete, report.reason_codes = not reasons, reasons
            else:
                # The stored run governs. A replay appends anything new but rewrites nothing.
                report.status = "replayed"
                report.complete, report.reason_codes = existing.complete, list(existing.reason_codes)
            report.quarantined = dict(sorted(quarantined.items()))
    if conflict:
        log.warning("import rejected run=%s scope=%s reason=run_manifest_conflict", manifest.run_id, scope.key)
        raise ImportRejected("run_manifest_conflict")

    log.info("import run=%s scope=%s status=%s rows=%d accepted=%d duplicates=%d quarantined=%d complete=%s",
             manifest.run_id, scope.key, report.status, report.rows, report.accepted, report.duplicates,
             sum(report.quarantined.values()), report.complete)
    return report


def _append_rows(tx: Transaction, tenant: TenantConfig, scope: SourceScopeConfig, run_id: str,
                 rows: list, received: str, report: ImportReport) -> tuple[Counter, set[str]]:
    quarantined: Counter = Counter()
    items: set[str] = set()
    environments = set(tenant.environments) | {"global"}

    def reject(raw: Any, reason: str, detail: str, conflicts_with: str | None = None) -> None:
        event_id, version = _safe_event(raw)
        tx.insert_quarantine(scope_key=scope.key, run_id=run_id, event_id=event_id, event_version=version,
                             reason_code=reason, detail=detail[:300], payload_digest=_raw_digest(raw),
                             conflicts_with=conflicts_with, received_at=received)
        quarantined[reason] += 1

    for raw in rows:
        if not isinstance(raw, dict):
            reject(raw, "schema_violation", "row: not_an_object")
            continue
        flagged = screen(raw)
        if flagged:
            reject(raw, *flagged)
            continue
        try:
            observation = OBSERVATION.validate_python(raw)
        except ValidationError as error:
            reject(raw, "schema_violation", describe_validation_errors(
                error.errors(include_url=False, include_context=False, include_input=False)))
            continue
        gap = _capability_gap(observation, scope)
        if gap:
            reject(raw, "capability_not_granted", f"{observation.kind}: requires {gap}")
            continue
        if any(resolve(ref, scope).environment not in environments for ref in _references(observation)):
            reject(raw, "unknown_environment", f"{observation.kind}: reference to an undeclared environment")
            continue

        payload = observation.model_dump(mode="json", exclude_none=True)
        digest = "sha256:" + sha256(canonical_json(payload))
        item = snapshot_item(tenant.id, scope, observation) if scope.mode == "snapshot" else None
        found = tx.find_observation(scope.key, observation.event_id, observation.event_version)
        if found is not None:
            stored_evidence, stored_digest = found
            if stored_digest != digest:
                reject(raw, "payload_conflict", "same source event and version, different content",
                       conflicts_with=stored_evidence)
                continue
            report.duplicates += 1
        else:
            occurred = parse_timestamp(observation.occurred_at)
            tx.insert_observation(
                evidence_id=evidence_id(tenant.id, scope.key, observation.event_id, observation.event_version),
                scope_key=scope.key, run_id=run_id, event_id=observation.event_id,
                event_version=observation.event_version, kind=observation.kind,
                occurred_at=iso(occurred), occurred_at_source=observation.occurred_at,
                observed_at=iso(parse_timestamp(observation.observed_at)) if observation.observed_at else None,
                received_at=received, payload=canonical_json(payload), payload_digest=digest)
            report.accepted += 1
        if item is not None:
            # Listed by this snapshot, whether or not the row itself was new.
            tx.insert_run_item(scope.key, run_id, item)
            items.add(item)
    return quarantined, items


def _incompleteness(tenant: TenantConfig, scope: SourceScopeConfig, manifest: RunManifest, received_rows: int,
                    quarantined: Counter, items: set[str]) -> list[str]:
    """Every reason this run cannot be used to say that something is no longer there."""
    reasons: list[str] = []
    if not manifest.complete:
        reasons.append("declared_incomplete")
    reasons += [f"source:{code}" for code in manifest.reason_codes]
    if manifest.rows != received_rows:
        reasons.append("row_count_mismatch")
    if set(scope.expected_partitions) - set(manifest.observed_partitions):
        reasons.append("partition_missing")
    if quarantined:
        reasons.append("rows_quarantined")
    if scope.mode == "snapshot":
        for sentinel in scope.sentinels:
            if "n|" + node_id(tenant.id, resolve(sentinel, scope)) not in items:
                reasons.append("sentinel_missing")
                break
    return reasons
