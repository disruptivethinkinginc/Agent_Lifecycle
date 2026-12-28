"""Append-only evidence store.

Four logs are append-only and enforced as such by the database itself: observations,
collector runs, the items each snapshot run listed, and quarantined rows. Every read
takes a tenant and returns only that tenant's rows; there is no cross-tenant query.

This slice runs on SQLite through SQLAlchemy Core so it needs no service to start.
The target is PostgreSQL with forced row-level policies; that move, and the isolation
tests that go with it, are listed as open work in app/README.md.
"""
from __future__ import annotations

import hashlib
import json
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Iterator

import sqlalchemy as sa
from sqlalchemy.pool import StaticPool

from .domain import PrincipalConfig, TenantConfig, canonical_json, iso, parse_timestamp

metadata = sa.MetaData()

tenants = sa.Table(
    "tenants", metadata,
    sa.Column("tenant_id", sa.String, primary_key=True),
    sa.Column("config", sa.Text, nullable=False),
)

principals = sa.Table(
    "principals", metadata,
    sa.Column("principal_key", sa.String, primary_key=True),
    sa.Column("tenant_id", sa.String, nullable=False),
    sa.Column("token_sha256", sa.String, nullable=False, unique=True),
)

observations = sa.Table(
    "observations", metadata,
    sa.Column("seq", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("tenant_id", sa.String, nullable=False),
    sa.Column("evidence_id", sa.String, nullable=False),
    sa.Column("scope_key", sa.String, nullable=False),
    sa.Column("run_id", sa.String, nullable=False),
    sa.Column("event_id", sa.String, nullable=False),
    sa.Column("event_version", sa.Integer, nullable=False),
    sa.Column("kind", sa.String, nullable=False),
    sa.Column("occurred_at", sa.String, nullable=False),         # event time, UTC
    sa.Column("occurred_at_source", sa.String, nullable=False),  # as the source wrote it
    sa.Column("observed_at", sa.String),                         # when the collector saw it, UTC
    sa.Column("received_at", sa.String, nullable=False),         # ingestion time, UTC
    sa.Column("payload", sa.Text, nullable=False),               # validated, allowlisted fields only
    sa.Column("payload_digest", sa.String, nullable=False),
    sa.UniqueConstraint("tenant_id", "scope_key", "event_id", "event_version", name="uq_source_event"),
    sa.UniqueConstraint("tenant_id", "evidence_id", name="uq_evidence"),
)

collector_runs = sa.Table(
    "collector_runs", metadata,
    sa.Column("seq", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("tenant_id", sa.String, nullable=False),
    sa.Column("scope_key", sa.String, nullable=False),
    sa.Column("run_id", sa.String, nullable=False),
    sa.Column("manifest_digest", sa.String, nullable=False),
    sa.Column("started_at", sa.String, nullable=False),
    sa.Column("ended_at", sa.String, nullable=False),
    sa.Column("watermark", sa.String),
    sa.Column("observed_partitions", sa.Text, nullable=False),
    sa.Column("complete", sa.Boolean, nullable=False),          # recomputed on import
    sa.Column("reason_codes", sa.Text, nullable=False),
    sa.Column("rows_declared", sa.Integer, nullable=False),
    sa.Column("rows_received", sa.Integer, nullable=False),
    sa.Column("received_at", sa.String, nullable=False),
    sa.UniqueConstraint("tenant_id", "scope_key", "run_id", name="uq_run"),
)

run_items = sa.Table(
    "run_items", metadata,
    sa.Column("seq", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("tenant_id", sa.String, nullable=False),
    sa.Column("scope_key", sa.String, nullable=False),
    sa.Column("run_id", sa.String, nullable=False),
    sa.Column("item_key", sa.String, nullable=False),
    sa.UniqueConstraint("tenant_id", "scope_key", "run_id", "item_key", name="uq_run_item"),
)

quarantine = sa.Table(
    "quarantine", metadata,
    sa.Column("seq", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("tenant_id", sa.String, nullable=False),
    sa.Column("scope_key", sa.String),
    sa.Column("run_id", sa.String),
    sa.Column("event_id", sa.String),
    sa.Column("event_version", sa.Integer),
    sa.Column("reason_code", sa.String, nullable=False),
    sa.Column("detail", sa.String, nullable=False),              # field names and codes, never values
    sa.Column("payload_digest", sa.String, nullable=False),
    sa.Column("conflicts_with", sa.String),
    sa.Column("received_at", sa.String, nullable=False),
)

APPEND_ONLY = ("observations", "collector_runs", "run_items", "quarantine")


@dataclass(frozen=True)
class StoredObservation:
    seq: int
    evidence_id: str
    scope_key: str
    run_id: str
    event_id: str
    event_version: int
    kind: str
    occurred_at: datetime
    occurred_at_source: str
    observed_at: datetime | None
    received_at: datetime
    payload: dict
    payload_digest: str


@dataclass(frozen=True)
class StoredRun:
    scope_key: str
    run_id: str
    manifest_digest: str
    started_at: datetime
    ended_at: datetime
    watermark: datetime | None
    observed_partitions: tuple[str, ...]
    complete: bool
    reason_codes: tuple[str, ...]
    rows_declared: int
    rows_received: int
    received_at: datetime


@dataclass(frozen=True)
class QuarantineEntry:
    scope_key: str | None
    run_id: str | None
    event_id: str | None
    event_version: int | None
    reason_code: str
    detail: str
    payload_digest: str
    conflicts_with: str | None
    received_at: datetime


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _when(value: str | None) -> datetime | None:
    return parse_timestamp(value) if value else None


class Transaction:
    """Write access to the logs. Insert only; nothing here updates or deletes."""

    def __init__(self, conn: sa.Connection, tenant_id: str) -> None:
        self._conn = conn
        self._tenant_id = tenant_id

    def find_run(self, scope_key: str, run_id: str) -> StoredRun | None:
        row = self._conn.execute(sa.select(collector_runs).where(
            collector_runs.c.tenant_id == self._tenant_id,
            collector_runs.c.scope_key == scope_key,
            collector_runs.c.run_id == run_id)).mappings().first()
        return _run(row) if row else None

    def insert_run(self, **values) -> None:
        self._conn.execute(collector_runs.insert().values(tenant_id=self._tenant_id, **values))

    def find_observation(self, scope_key: str, event_id: str, event_version: int) -> tuple[str, str] | None:
        row = self._conn.execute(
            sa.select(observations.c.evidence_id, observations.c.payload_digest).where(
                observations.c.tenant_id == self._tenant_id,
                observations.c.scope_key == scope_key,
                observations.c.event_id == event_id,
                observations.c.event_version == event_version)).first()
        return (row[0], row[1]) if row else None

    def insert_observation(self, **values) -> None:
        self._conn.execute(observations.insert().values(tenant_id=self._tenant_id, **values))

    def insert_run_item(self, scope_key: str, run_id: str, item_key: str) -> None:
        exists = self._conn.execute(sa.select(run_items.c.seq).where(
            run_items.c.tenant_id == self._tenant_id, run_items.c.scope_key == scope_key,
            run_items.c.run_id == run_id, run_items.c.item_key == item_key)).first()
        if not exists:
            self._conn.execute(run_items.insert().values(
                tenant_id=self._tenant_id, scope_key=scope_key, run_id=run_id, item_key=item_key))

    def insert_quarantine(self, **values) -> None:
        self._conn.execute(quarantine.insert().values(tenant_id=self._tenant_id, **values))


def _run(row) -> StoredRun:
    return StoredRun(
        scope_key=row["scope_key"], run_id=row["run_id"], manifest_digest=row["manifest_digest"],
        started_at=parse_timestamp(row["started_at"]), ended_at=parse_timestamp(row["ended_at"]),
        watermark=_when(row["watermark"]),
        observed_partitions=tuple(json.loads(row["observed_partitions"])),
        complete=bool(row["complete"]), reason_codes=tuple(json.loads(row["reason_codes"])),
        rows_declared=row["rows_declared"], rows_received=row["rows_received"],
        received_at=parse_timestamp(row["received_at"]))


class Store:
    def __init__(self, url: str = "sqlite://") -> None:
        if url in ("sqlite://", "sqlite:///:memory:"):
            # One shared in-memory database: disposable, and gone when the process exits.
            self.engine = sa.create_engine(url, poolclass=StaticPool, connect_args={"check_same_thread": False})
        else:
            self.engine = sa.create_engine(url)
        self._lock = threading.RLock()
        self._tenants: dict[str, TenantConfig] = {}
        metadata.create_all(self.engine)
        if self.engine.dialect.name == "sqlite":
            self._install_append_only_triggers()
        self._load_tenants()

    def _install_append_only_triggers(self) -> None:
        with self.engine.begin() as conn:
            for table in APPEND_ONLY:
                for operation in ("UPDATE", "DELETE"):
                    conn.exec_driver_sql(
                        f"CREATE TRIGGER IF NOT EXISTS {table}_no_{operation.lower()} "
                        f"BEFORE {operation} ON {table} "
                        f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")

    def _load_tenants(self) -> None:
        with self.engine.connect() as conn:
            for row in conn.execute(sa.select(tenants)).mappings():
                self._tenants[row["tenant_id"]] = TenantConfig.model_validate_json(row["config"])

    # --- configuration (administrative; not reachable from REST or MCP) ---------------

    def put_tenant(self, config: TenantConfig | dict) -> TenantConfig:
        config = config if isinstance(config, TenantConfig) else TenantConfig.model_validate(config)
        with self._lock, self.engine.begin() as conn:
            conn.execute(tenants.delete().where(tenants.c.tenant_id == config.id))
            conn.execute(principals.delete().where(principals.c.tenant_id == config.id))
            conn.execute(tenants.insert().values(tenant_id=config.id, config=config.model_dump_json()))
            for principal in config.principals:
                conn.execute(principals.insert().values(
                    principal_key=principal.key, tenant_id=config.id,
                    token_sha256=_token_digest(principal.token)))
        self._tenants[config.id] = config
        return config

    def tenant(self, tenant_id: str) -> TenantConfig | None:
        return self._tenants.get(tenant_id)

    def tenant_ids(self) -> list[str]:
        return sorted(self._tenants)

    def principal_by_key(self, key: str) -> tuple[TenantConfig, PrincipalConfig] | None:
        return self._principal(principals.c.principal_key == key)

    def principal_by_token(self, token: str) -> tuple[TenantConfig, PrincipalConfig] | None:
        return self._principal(principals.c.token_sha256 == _token_digest(token))

    def _principal(self, condition) -> tuple[TenantConfig, PrincipalConfig] | None:
        with self._lock, self.engine.connect() as conn:
            row = conn.execute(sa.select(principals).where(condition)).mappings().first()
        if not row:
            return None
        tenant = self._tenants.get(row["tenant_id"])
        principal = next((p for p in tenant.principals if p.key == row["principal_key"]), None) if tenant else None
        return (tenant, principal) if tenant and principal else None

    # --- writes ------------------------------------------------------------------

    @contextmanager
    def transaction(self, tenant_id: str) -> Iterator[Transaction]:
        with self._lock, self.engine.begin() as conn:
            yield Transaction(conn, tenant_id)

    # --- tenant-scoped reads ------------------------------------------------------------

    def observations(self, tenant_id: str) -> list[StoredObservation]:
        with self._lock, self.engine.connect() as conn:
            rows = conn.execute(sa.select(observations).where(
                observations.c.tenant_id == tenant_id).order_by(observations.c.seq)).mappings().all()
        return [StoredObservation(
            seq=r["seq"], evidence_id=r["evidence_id"], scope_key=r["scope_key"], run_id=r["run_id"],
            event_id=r["event_id"], event_version=r["event_version"], kind=r["kind"],
            occurred_at=parse_timestamp(r["occurred_at"]), occurred_at_source=r["occurred_at_source"],
            observed_at=_when(r["observed_at"]), received_at=parse_timestamp(r["received_at"]),
            payload=json.loads(r["payload"]), payload_digest=r["payload_digest"]) for r in rows]

    def runs(self, tenant_id: str) -> list[StoredRun]:
        with self._lock, self.engine.connect() as conn:
            rows = conn.execute(sa.select(collector_runs).where(
                collector_runs.c.tenant_id == tenant_id).order_by(collector_runs.c.seq)).mappings().all()
        return [_run(r) for r in rows]

    def run_items(self, tenant_id: str) -> list[tuple[str, str, str]]:
        with self._lock, self.engine.connect() as conn:
            rows = conn.execute(sa.select(run_items.c.scope_key, run_items.c.run_id, run_items.c.item_key).where(
                run_items.c.tenant_id == tenant_id).order_by(run_items.c.seq)).all()
        return [tuple(r) for r in rows]

    def quarantine(self, tenant_id: str) -> list[QuarantineEntry]:
        with self._lock, self.engine.connect() as conn:
            rows = conn.execute(sa.select(quarantine).where(
                quarantine.c.tenant_id == tenant_id).order_by(quarantine.c.seq)).mappings().all()
        return [QuarantineEntry(
            scope_key=r["scope_key"], run_id=r["run_id"], event_id=r["event_id"],
            event_version=r["event_version"], reason_code=r["reason_code"], detail=r["detail"],
            payload_digest=r["payload_digest"], conflicts_with=r["conflicts_with"],
            received_at=parse_timestamp(r["received_at"])) for r in rows]

    def high_water(self, tenant_id: str) -> tuple[int, int, int, int]:
        """Changes whenever this tenant's evidence changes. Used to key caches and bind cursors."""
        with self._lock, self.engine.connect() as conn:
            return tuple(
                conn.execute(sa.select(sa.func.count()).select_from(table).where(
                    table.c.tenant_id == tenant_id)).scalar_one()
                for table in (observations, collector_runs, run_items, quarantine))


__all__ = ["Store", "Transaction", "StoredObservation", "StoredRun", "QuarantineEntry",
           "canonical_json", "iso"]
