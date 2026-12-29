"""Where the workspace log is kept: one append-only table beside the evidence store's own.

A read of a workspace must leave its record untouched, so a line about who read what cannot go in the workspace
event log. It goes here: which operation was asked for, by whom, through what, and how it ended. Never an input,
a body, a token, a prompt or any content. A sample workspace's lines live in memory and go when the process stops.
"""
from __future__ import annotations

import sqlalchemy as sa

from ..domain import iso

metadata = sa.MetaData()

use_log = sa.Table(
    "use_log", metadata,
    sa.Column("seq", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("tenant_id", sa.String, nullable=False),
    sa.Column("actor", sa.String, nullable=False),
    sa.Column("actor_name", sa.String),                    # the person's name as it was then, if one was known
    sa.Column("client", sa.String, nullable=False),        # rest | mcp | local
    sa.Column("operation", sa.String, nullable=False),     # the operation's name from the shared table
    sa.Column("method", sa.String, nullable=False),        # GET reads, POST writes to the workspace's own records
    sa.Column("subject", sa.String),                       # identifiers from the path, as the server made them
    sa.Column("outcome", sa.String, nullable=False),       # ok, or the error's code
    sa.Column("at", sa.String, nullable=False),            # the clock the workspace reads its evidence against
    sa.Column("recorded_at", sa.String, nullable=False),   # this computer's clock
)


def _home(store, tenant_id: str):
    """The store that holds this workspace: the in-memory one for a sample, the file for an operator's."""
    owner = getattr(store, "_owner", None)
    return owner(tenant_id) if callable(owner) else store


def _ready(home) -> None:
    if getattr(home, "_use_log_ready", False):
        return
    with home._lock:
        metadata.create_all(home.engine)
        if home.engine.dialect.name == "sqlite":
            with home.engine.begin() as conn:
                for operation in ("UPDATE", "DELETE"):
                    conn.exec_driver_sql(
                        f"CREATE TRIGGER IF NOT EXISTS use_log_no_{operation.lower()} BEFORE {operation} ON use_log "
                        "BEGIN SELECT RAISE(ABORT, 'use_log is append-only'); END")
        home._use_log_ready = True


def record(store, tenant_id: str, *, actor: str, client: str, operation: str, method: str, subject: str | None,
           outcome: str, at) -> None:
    home = _home(store, tenant_id)
    _ready(home)
    name = (getattr(home, "names", None) or home.actor_name)(tenant_id, actor)
    with home._lock, home.engine.begin() as conn:
        conn.execute(use_log.insert().values(
            tenant_id=tenant_id, actor=actor, actor_name=name, client=client, operation=operation, method=method,
            subject=subject, outcome=outcome, at=iso(at), recorded_at=iso(home.wall())))


def rows(store, tenant_id: str) -> list[dict]:
    """Every line of one workspace, oldest first. No other workspace's line is ever returned."""
    home = _home(store, tenant_id)
    _ready(home)
    with home._lock, home.engine.connect() as conn:
        found = conn.execute(sa.select(use_log).where(use_log.c.tenant_id == tenant_id).order_by(use_log.c.seq))
        return [dict(row) for row in found.mappings().all()]
