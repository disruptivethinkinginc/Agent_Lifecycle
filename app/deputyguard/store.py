"""Append-only evidence store.

Five logs are append-only and enforced as such by the database itself: observations,
collector runs, the items each snapshot run listed, quarantined rows, and the workspace
event log (plan changes, memberships, owner assignments, saved groups, import coverage).
Every read takes a tenant and returns only that tenant's rows. The one read that crosses
tenants is ``memberships``, which answers "which workspaces is this sign-in a member of"
and is used only to resolve a caller.

This build runs on SQLite through SQLAlchemy Core so it needs no service to start. The
sample workspaces live in memory and are rebuilt at each start; workspaces an operator
creates live in a file. ``SplitStore`` routes between the two by workspace. The target is
PostgreSQL with forced row-level policies; that move, and the isolation tests that go
with it, are listed as open work in app/README.md. SQLite here is not proof of it.
"""
from __future__ import annotations

import hashlib
import json
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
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

accounts = sa.Table(
    "accounts", metadata,
    sa.Column("account_key", sa.String, primary_key=True),
    sa.Column("label", sa.String, nullable=False),
    sa.Column("token_sha256", sa.String, nullable=False, unique=True),   # a digest; the token is never stored
    sa.Column("person_name", sa.String),                                 # what the person typed about themselves
)

workspace_events = sa.Table(
    "workspace_events", metadata,
    sa.Column("seq", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("tenant_id", sa.String, nullable=False),
    sa.Column("kind", sa.String, nullable=False),
    sa.Column("subject", sa.String),
    sa.Column("payload", sa.Text, nullable=False),
    sa.Column("actor", sa.String, nullable=False),
    sa.Column("at", sa.String, nullable=False),                 # the clock the workspace read its evidence against
    sa.Column("recorded_at", sa.String),                        # when this computer stored the entry, UTC
    sa.Column("actor_name", sa.String),                         # the actor's name as it was then, if one was known
)

meta = sa.Table(
    "meta", metadata,
    sa.Column("key", sa.String, primary_key=True),
    sa.Column("value", sa.String, nullable=False),
)

SCHEMA_VERSION = 3
# Columns a later version added to a table an older data file already has. Added in place; no row is rewritten.
ADDED_COLUMNS = (("accounts", "person_name"), ("workspace_events", "recorded_at"), ("workspace_events", "actor_name"))
APPEND_ONLY = ("observations", "collector_runs", "run_items", "quarantine", "workspace_events")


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


@dataclass(frozen=True)
class StoredEvent:
    seq: int
    kind: str
    subject: str | None
    payload: dict
    actor: str
    at: datetime
    recorded_at: datetime | None = None     # None for an entry stored before this was kept
    actor_name: str | None = None


@dataclass(frozen=True)
class Account:
    """A local operator sign-in. A fixture stand-in for a verified person, not an authentication protocol."""

    key: str
    label: str
    name: str | None = None                 # the person's own name, if they gave one. Not a verified identity.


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
        # When an entry is stored, as opposed to the moment the workspace's evidence is read against. A test may
        # replace it; nothing a caller sends can.
        self.wall = lambda: datetime.now(timezone.utc)
        self.names = None                   # set by SplitStore: where to ask for an actor's name
        metadata.create_all(self.engine)
        self._add_columns()
        self._check_schema()
        if self.engine.dialect.name == "sqlite":
            self._install_append_only_triggers()
        self._load_tenants()

    def _add_columns(self) -> None:
        """Bring an older data file up to this version's tables. Columns are added; nothing is rewritten."""
        with self.engine.begin() as conn:
            for table, column in ADDED_COLUMNS:
                held = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")} \
                    if self.engine.dialect.name == "sqlite" else {column}
                if column not in held:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} VARCHAR")

    def _check_schema(self) -> None:
        with self.engine.begin() as conn:
            found = conn.execute(sa.select(meta.c.value).where(meta.c.key == "schema_version")).scalar()
            if found is None:
                conn.execute(meta.insert().values(key="schema_version", value=str(SCHEMA_VERSION)))
            elif not found.isdigit() or int(found) > SCHEMA_VERSION:
                raise RuntimeError(f"This database has schema version {found}; this build reads up to "
                                   f"{SCHEMA_VERSION}. It was left untouched.")
            elif int(found) < SCHEMA_VERSION:
                conn.execute(meta.update().where(meta.c.key == "schema_version").values(value=str(SCHEMA_VERSION)))

    def close(self) -> None:
        self.engine.dispose()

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
        """The workspace record. Its plan is the latest recorded plan change, read each time."""
        config = self._tenants.get(tenant_id)
        if config is None:
            return None
        with self._lock, self.engine.connect() as conn:
            row = conn.execute(sa.select(workspace_events.c.payload).where(
                workspace_events.c.tenant_id == tenant_id, workspace_events.c.kind == "plan_set"
            ).order_by(workspace_events.c.seq.desc()).limit(1)).first()
        edition = json.loads(row[0]).get("edition") if row else None
        return config.model_copy(update={"edition": edition}) if edition and edition != config.edition else config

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

    # --- local operator sign-ins (administrative) ------------------------------------------

    def put_account(self, key: str, label: str, token: str) -> Account:
        with self._lock, self.engine.begin() as conn:
            name = conn.execute(sa.select(accounts.c.person_name).where(accounts.c.account_key == key)).scalar()
            conn.execute(accounts.delete().where(accounts.c.account_key == key))
            conn.execute(accounts.insert().values(account_key=key, label=label, token_sha256=_token_digest(token),
                                                  person_name=name))     # seeding again keeps a name already given
        return Account(key, label, name)

    def name_account(self, key: str, name: str | None) -> Account | None:
        """Keep what a person calls themselves. It says nothing about who they are: a sign-in is still a stand-in."""
        with self._lock, self.engine.begin() as conn:
            conn.execute(accounts.update().where(accounts.c.account_key == key).values(person_name=name))
        return self.account_by_key(key)

    def account_by_key(self, key: str) -> Account | None:
        return self._account(accounts.c.account_key == key)

    def account_by_token(self, token: str) -> Account | None:
        return self._account(accounts.c.token_sha256 == _token_digest(token))

    def _account(self, condition) -> Account | None:
        with self._lock, self.engine.connect() as conn:
            row = conn.execute(sa.select(accounts).where(condition)).mappings().first()
        return Account(row["account_key"], row["label"], row["person_name"]) if row else None

    def actor_name(self, tenant_id: str, actor: str) -> str | None:
        """The name behind an actor key, if this store knows one: a local sign-in, or a sample's invented person."""
        account = self.account_by_key(actor)
        if account is not None:
            return account.name
        tenant = self._tenants.get(tenant_id)
        if tenant is None:
            return None
        for known in (*tenant.principals, *tenant.people):
            if known.key == actor:
                return getattr(known, "person", None) or getattr(known, "name", None)
        return None

    # --- the workspace event log ------------------------------------------------------------

    def append_event(self, tenant_id: str, kind: str, *, actor: str, at: datetime, subject: str | None = None,
                     payload: dict | None = None) -> None:
        name = (self.names or self.actor_name)(tenant_id, actor)
        with self._lock, self.engine.begin() as conn:
            conn.execute(workspace_events.insert().values(
                tenant_id=tenant_id, kind=kind, subject=subject, payload=canonical_json(payload or {}),
                actor=actor, at=iso(at), recorded_at=iso(self.wall()), actor_name=name))

    def events(self, tenant_id: str, kind: str | None = None) -> list[StoredEvent]:
        query = sa.select(workspace_events).where(workspace_events.c.tenant_id == tenant_id)
        if kind is not None:
            query = query.where(workspace_events.c.kind == kind)
        with self._lock, self.engine.connect() as conn:
            rows = conn.execute(query.order_by(workspace_events.c.seq)).mappings().all()
        return [StoredEvent(seq=r["seq"], kind=r["kind"], subject=r["subject"], payload=json.loads(r["payload"]),
                            actor=r["actor"], at=parse_timestamp(r["at"]), recorded_at=_when(r["recorded_at"]),
                            actor_name=r["actor_name"]) for r in rows]

    def members(self, tenant_id: str) -> dict[str, str]:
        """Sign-ins with a current membership of this workspace, and the role each holds."""
        current: dict[str, str] = {}
        for event in self.events(tenant_id):
            if event.kind == "membership_granted":
                current[event.subject] = event.payload["role"]
            elif event.kind == "membership_revoked":
                current.pop(event.subject, None)
        return current

    def memberships(self, account_key: str) -> dict[str, str]:
        """Workspaces this sign-in is currently a member of. The only read that looks across workspaces."""
        with self._lock, self.engine.connect() as conn:
            rows = conn.execute(sa.select(
                workspace_events.c.tenant_id, workspace_events.c.kind, workspace_events.c.payload).where(
                workspace_events.c.subject == account_key,
                workspace_events.c.kind.in_(("membership_granted", "membership_revoked"))
            ).order_by(workspace_events.c.seq)).all()
        current: dict[str, str] = {}
        for tenant_id, kind, payload in rows:
            if kind == "membership_granted":
                current[tenant_id] = json.loads(payload)["role"]
            else:
                current.pop(tenant_id, None)
        return {t: role for t, role in current.items() if t in self._tenants}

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


class SplitStore:
    """Sample workspaces in memory, operator workspaces in a file.

    The samples are rebuilt from fixtures at each start and are never written to disk. Everything an
    operator creates is routed to the file. Each call is answered by exactly one of the two stores,
    chosen by the workspace it names.
    """

    _BY_WORKSPACE = ("tenant", "transaction", "observations", "runs", "run_items", "quarantine", "high_water",
                     "append_event", "events", "members")

    def __init__(self, samples: Store, workspaces: Store) -> None:
        self.samples, self.workspaces = samples, workspaces
        # A local sign-in is kept in the file, whichever store the workspace it acts in belongs to.
        samples.names = workspaces.names = self.actor_name

    def actor_name(self, tenant_id: str, actor: str) -> str | None:
        return self.workspaces.actor_name(tenant_id, actor) or self.samples.actor_name(tenant_id, actor)

    def name_account(self, key: str, name: str | None) -> Account | None:
        return self.workspaces.name_account(key, name)

    @property
    def wall(self):
        return self.workspaces.wall

    @wall.setter
    def wall(self, clock) -> None:
        self.samples.wall = self.workspaces.wall = clock

    def _owner(self, tenant_id: str) -> Store:
        return self.samples if tenant_id in self.samples._tenants else self.workspaces

    def __getattr__(self, name: str):
        if name in SplitStore._BY_WORKSPACE:
            return lambda tenant_id, *args, **kwargs: getattr(self._owner(tenant_id), name)(tenant_id, *args, **kwargs)
        raise AttributeError(name)

    def put_tenant(self, config: TenantConfig | dict) -> TenantConfig:
        config = config if isinstance(config, TenantConfig) else TenantConfig.model_validate(config)
        if not config.synthetic and config.id in self.samples._tenants:
            raise ValueError("a workspace cannot take a sample workspace's identifier")
        return (self.samples if config.synthetic else self.workspaces).put_tenant(config)

    def tenant_ids(self) -> list[str]:
        return sorted(set(self.samples.tenant_ids()) | set(self.workspaces.tenant_ids()))

    def principal_by_key(self, key: str):
        return self.samples.principal_by_key(key)

    def principal_by_token(self, token: str):
        return self.samples.principal_by_token(token)

    def put_account(self, key: str, label: str, token: str) -> Account:
        return self.workspaces.put_account(key, label, token)

    def account_by_key(self, key: str) -> Account | None:
        return self.workspaces.account_by_key(key)

    def account_by_token(self, token: str) -> Account | None:
        return self.workspaces.account_by_token(token)

    def memberships(self, account_key: str) -> dict[str, str]:
        return self.workspaces.memberships(account_key)

    def close(self) -> None:
        self.samples.close()
        self.workspaces.close()


__all__ = ["Account", "SplitStore", "Store", "StoredEvent", "Transaction", "StoredObservation", "StoredRun",
           "QuarantineEntry", "canonical_json", "iso"]
