"""Read-only collectors: a paged API and an approved MCP inventory.

This is DeputyGuard as a client of a source. It is the other direction from :mod:`deputyguard.mcp_server`,
where DeputyGuard answers a caller, and the two share nothing but the store.

A collector is a server-side function. No REST route and no MCP tool reaches one, so nothing a caller sends can
name a server, a URL, a resource or a tool to use. What a collector may read is fixed by the administrator's
approval (:class:`Approved`), and what it keeps is fixed by a typed contract: an item with a field the contract
does not name is refused whole and its content is not kept.

What a collector never does:

* call a tool. A tool listing is read for its names and the shape of its inputs, and nothing in it is run;
* read a resource other than the approved one, whatever else the server lists;
* keep a tool's description, a prompt, a transcript, a definition or a credential;
* treat a page that did not arrive as an empty page. The run is recorded as incomplete, and an incomplete run
  can never show that something is gone.

Each run goes through the ordinary import path, so the same screening, capability checks and completeness
rules apply as for an imported file. The fixtures in :mod:`deputyguard.fixture_sources` are not vendor
interfaces, and nothing here has been run against a live system.
"""
from __future__ import annotations

import asyncio
import json
import re
import threading
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Literal

import anyio
from mcp import ClientSession
from mcp.client.stdio import stdio_client
from pydantic import AnyUrl, Field, ValidationError

from . import synthetic as syn
from .domain import DateStr, SafeId, Strict, Text, LongText, Timestamp, Token, canonical_json, iso, sha256
from .fixture_sources import (INVENTORY_SPEC, INVENTORY_URI, SERVER_NAME, CursorExpired, SourceDenied,
                              SourceUnavailable)
from .ingest import ImportReport, import_run
from .redaction import screen

MAX_PAGES = 200
MAX_ITEMS = 5_000
MAX_DOCUMENT = 2 * 1024 * 1024
ENV = "prod"
SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}")
DEPLOYMENT_TYPE, DEPLOYMENT_INSTANCE = "registry.deployment", "model-registry"


# --- what a source may send: the approved metadata contract ------------------------------------------------


class PersonItem(Strict):
    ref: SafeId
    name: Text


class DeploymentItem(Strict):
    id: SafeId
    revision: Token | None = None
    state: Token | None = None
    runs_as: SafeId | None = None            # the account's identifier. Never a credential.
    name: Text | None = None


class SystemItem(Strict):
    """One system as a registry lists it. Purpose and names are text; nothing else is free-form."""

    kind: Literal["system"] = "system"
    key: Token
    name: Text
    type: Literal["tool", "automation", "agent"] = "agent"
    lifecycle: Literal["proposed", "active", "retiring", "retired", "removed"] = "active"
    approval: Literal["approved", "restricted", "prohibited", "unreviewed"] = "unreviewed"
    risk: Literal["low", "medium", "high", "unclassified"] = "unclassified"
    purpose: LongText | None = None
    owner: PersonItem | None = None
    technical_owner: PersonItem | None = None
    deputy: PersonItem | None = None
    review_due: DateStr | None = None
    recorded_at: Timestamp | None = None
    deployment: DeploymentItem | None = None
    deployments: tuple[DeploymentItem, ...] = Field(default=(), max_length=20)


class BindingItem(Strict):
    """A registry's statement that a deployment connects to an MCP server and may use some of its tools.

    ``deployment`` is the registry's own identifier for the deployment. Without it there is only a name, and a
    name joins nothing.
    """

    kind: Literal["binding"]
    id: SafeId
    deployment: SafeId | None = None
    name: Text | None = None
    server: SafeId
    tools: tuple[SafeId, ...] = Field(default=(), max_length=50)


class InventoryDocument(Strict):
    spec: Literal["deputyguard.inventory/1"]
    as_of: Timestamp
    items: tuple[dict, ...] = Field(default=(), max_length=MAX_ITEMS)


@dataclass(frozen=True)
class Approved:
    """What the workspace's administrator approved for one MCP source. Set on the server, never by a caller."""

    server: str = SERVER_NAME
    resource: str = INVENTORY_URI
    spec: str = INVENTORY_SPEC


@dataclass
class Collection:
    """What one collection run did. ``complete`` is the collector's view; the import recomputes its own."""

    complete: bool
    pages_received: int
    pages_expected: int | None
    items_received: int = 0
    items_rejected: int = 0
    reasons: list[str] = field(default_factory=list)
    server: dict | None = None
    report: ImportReport | None = None
    requests: int = 0                 # how many times the source was asked, an answer or not
    bytes_read: int = 0               # the size of what came back, as canonical JSON. A unit of work, not a price.


# --- native references shared by both collectors -----------------------------------------------------------


def deployment_ref(deployment_id: str) -> dict:
    """The registry's deployment, wherever the reference to it came from."""
    return syn.ref(DEPLOYMENT_TYPE, deployment_id, instance=DEPLOYMENT_INSTANCE, environment=ENV)


def account_ref(account_id: str) -> dict:
    return syn.ref("directory.service_account", account_id, instance="directory", environment=ENV)


def _system_rows(run_id: str, at: str, item: SystemItem) -> list[dict]:
    when = item.recorded_at or at
    people = {}
    for slot, person in (("business_owner", item.owner), ("technical_owner", item.technical_owner),
                         ("deputy", item.deputy)):
        if person is not None:
            people[slot] = person.name
            people[f"{slot}_ref"] = person.ref
    rows = [syn.agent_declared(
        f"{run_id}:sys:{item.key}", when, item.key, item.name, asset_type=item.type, lifecycle=item.lifecycle,
        approval=item.approval, risk_class=item.risk, purpose=item.purpose, review_due=item.review_due, **people)]
    for deployment in (*((item.deployment,) if item.deployment else ()), *item.deployments):
        target = deployment_ref(deployment.id)
        rows.append(syn.object_seen(f"{run_id}:dep:{deployment.id}", at, target, "agent_runtime",
                                    display_name=deployment.name or item.name, state=deployment.state))
        rows.append(syn.deployment_mapped(f"{run_id}:map:{deployment.id}", when, target, item.key,
                                          revision_label=deployment.revision))
        if deployment.runs_as:
            rows.append(syn.relation(f"{run_id}:runs-as:{deployment.id}", at, target, "RUNS_AS",
                                     account_ref(deployment.runs_as), attribution="declared"))
    return rows


def _typed(raw: Any, model) -> Any | None:
    """The item as the contract defines it, or None. A refused item's content goes no further than this."""
    if not isinstance(raw, dict) or screen(raw):
        return None
    try:
        return model.model_validate(raw)
    except ValidationError:
        return None


def _finish(store, tenant_id: str, scope_key: str, run_id: str, at: datetime, rows: list[dict],
            result: Collection, connector: str) -> Collection:
    if result.items_rejected:
        result.reasons.append("item_rejected")
    if result.pages_expected is not None and result.pages_received != result.pages_expected:
        if "page_missing" not in result.reasons:
            result.reasons.append("page_missing")
    result.complete = not result.reasons
    envelope = syn.run(run_id, scope_key, iso(at), rows, complete=result.complete, reason_codes=result.reasons,
                       pages=result.pages_received, collector_version=f"collect-{connector}-1")
    result.report = import_run(store, tenant_id, envelope, received_at=at)
    result.complete = result.complete and result.report.complete
    store.append_event(tenant_id, "source_collected", subject=scope_key, actor="collector", at=at, payload={
        "run_id": run_id, "connector": connector, "complete": result.complete, "reasons": list(result.reasons),
        "pages_received": result.pages_received, "pages_expected": result.pages_expected,
        "items_received": result.items_received, "items_rejected": result.items_rejected, "server": result.server})
    return result


# --- a paged API ---------------------------------------------------------------------------------------------


def collect_api(store, tenant_id: str, scope_key: str, source, *, run_id: str, at: datetime) -> Collection:
    """Walk a paged listing to its end, or to the first page that does not arrive, and import what came."""
    result = Collection(complete=False, pages_received=0, pages_expected=None)
    stamp, rows, cursor, seen = iso(at), [], None, set()
    while True:
        if cursor in seen:
            result.reasons.append("cursor_repeated")     # the source handed back a cursor it had already given
            break
        seen.add(cursor)
        if result.pages_received >= MAX_PAGES:
            result.reasons.append("page_limit")
            break
        result.requests += 1
        try:
            page = source.page(cursor)
        except SourceUnavailable:
            result.reasons.append("page_missing")
            break
        except SourceDenied:
            result.reasons.append("access_denied")     # the permission is gone. Nothing is concluded from that.
            break
        except CursorExpired:
            result.reasons.append("cursor_stale")      # continuity cannot be shown: the next read starts over
            break
        if (not isinstance(page, dict) or not isinstance(page.get("items"), list)
                or not isinstance(page.get("next"), (str, type(None)))):
            result.reasons.append("page_malformed")
            break
        result.pages_received += 1
        result.bytes_read += len(canonical_json(page))
        if isinstance(page.get("pages"), int) and not isinstance(page["pages"], bool):
            result.pages_expected = page["pages"]
        for raw in page["items"][:MAX_ITEMS]:
            result.items_received += 1
            item = _typed(raw, SystemItem)
            if item is None:
                result.items_rejected += 1
                continue
            rows += _system_rows(run_id, stamp, item)
        cursor = page.get("next")
        if not cursor:
            break
    return _finish(store, tenant_id, scope_key, run_id, at, rows, result, "api")


# --- an approved MCP inventory -------------------------------------------------------------------------------


def stdio_connector(parameters) -> Callable:
    """A connector that starts a local MCP server as a child process and speaks to it over stdio."""
    @asynccontextmanager
    async def connect():
        async with stdio_client(parameters) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                yield session
    return connect


def _tool_ref(server: str, name: str) -> dict:
    return syn.ref("mcp.tool", name, instance=server, environment=ENV)


def _server_ref(approved: Approved, server_id: str) -> dict:
    return syn.ref("mcp.server", server_id, instance=approved.server, environment=ENV)


async def _read(connect, approved: Approved) -> dict:
    """Everything the exchange with the server is allowed to yield: its identity, tool names and one document."""
    out: dict = {"reasons": [], "tools": [], "pages": 0, "document": None, "server": None}
    async with connect() as session:
        hello = await session.initialize()
        out["server"] = {"name": hello.serverInfo.name, "version": hello.serverInfo.version,
                         "protocol": str(hello.protocolVersion)}
        if hello.serverInfo.name != approved.server:
            out["reasons"].append("server_not_approved")       # nothing further is asked of it
            return out
        cursor, seen = None, set()
        while True:
            listing = await session.list_tools(cursor)
            out["pages"] += 1
            # Names and the shape of the inputs. The description is free text written by someone else and is
            # not read into anything.
            out["tools"] += [(tool.name, tool.inputSchema) for tool in listing.tools]
            cursor = listing.nextCursor
            if not cursor:
                break
            if cursor in seen or out["pages"] >= MAX_PAGES:
                out["reasons"].append("cursor_repeated")
                break
            seen.add(cursor)
        if hello.capabilities.resources is None:
            out["reasons"].append("no_inventory_resource")     # a server need not offer a list of agents
            return out
        listed, cursor = [], None
        for _ in range(MAX_PAGES):
            page = await session.list_resources(cursor)
            listed += [str(resource.uri) for resource in page.resources]
            cursor = page.nextCursor
            if not cursor:
                break
        if approved.resource not in listed:
            out["reasons"].append("resource_not_listed")
            return out
        answer = await session.read_resource(AnyUrl(approved.resource))
        text = next((part.text for part in answer.contents if hasattr(part, "text")), None)
        if text is None or len(text) > MAX_DOCUMENT:
            out["reasons"].append("resource_unreadable")
            return out
        out["document"] = text
    return out


def _await(make) -> Any:
    """Run one exchange to its end from ordinary code, whether or not an event loop is already running here."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return anyio.run(make)
    box: dict = {}

    def work() -> None:
        try:
            box["value"] = anyio.run(make)
        except BaseException as error:  # noqa: BLE001 (handed back to the caller's thread)
            box["error"] = error
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]
    return box["value"]


def collect_mcp(store, tenant_id: str, scope_key: str, connect, *, approved: Approved, run_id: str,
                at: datetime, approved_digest: str | None = None) -> Collection:
    """Read an approved server's identity, its tool listing and its one approved inventory resource.

    ``approved_digest`` is the tool listing an administrator approved, if one is on record. A listing that
    differs makes the run incomplete, so that nothing missing from it can be read as gone.
    """
    stamp = iso(at)
    try:
        got = _await(lambda: _read(connect, approved))
    except Exception:  # noqa: BLE001 (a server that cannot be reached is a failed run, not a crash)
        got = {"reasons": ["source_unreachable"], "tools": [], "pages": 0, "document": None, "server": None}
    result = Collection(complete=False, pages_received=got["pages"], pages_expected=None, reasons=list(got["reasons"]))
    rows: list[dict] = []
    advertised = []
    for name, _schema in got["tools"]:
        if SAFE_ID.fullmatch(name or ""):
            advertised.append(name)
            rows.append(syn.object_seen(f"{run_id}:tool:{name}", stamp, _tool_ref(approved.server, name), "tool",
                                        display_name=name))
    digest = "sha256:" + sha256(canonical_json(sorted([name, schema] for name, schema in got["tools"])))
    bound: set[str] = set()
    result.requests = got["pages"] + (2 if got["document"] is not None else 0)
    result.bytes_read = len(got["document"] or "")
    if approved_digest is not None and got["server"] is not None and digest != approved_digest:
        result.reasons.append("schema_changed")

    items: list = []
    if got["document"] is not None:
        try:
            document = InventoryDocument.model_validate(json.loads(got["document"]))
            items = list(document.items)
        except (ValidationError, ValueError):
            result.reasons.append("resource_malformed")
    for raw in items:
        result.items_received += 1
        kind = raw.get("kind") if isinstance(raw, dict) else None
        item = _typed(raw, BindingItem if kind == "binding" else SystemItem)
        if item is None:
            result.items_rejected += 1
            continue
        if isinstance(item, SystemItem):
            rows += _system_rows(run_id, stamp, item)
            continue
        server = _server_ref(approved, item.server)
        rows.append(syn.object_seen(f"{run_id}:server:{item.server}:{item.id}", stamp, server, "tool",
                                    display_name=f"MCP server {item.server}"))
        if item.deployment:
            source = deployment_ref(item.deployment)                 # joined by the registry's own identifier
        else:
            # Only a name. It is kept against the item the source listed, and joined to nothing.
            source = syn.ref("mcp.inventory_item", item.id, instance=approved.server, environment=ENV)
            rows.append(syn.object_seen(f"{run_id}:item:{item.id}", stamp, source, "unknown",
                                        display_name=item.name, state="unmapped"))
        rows.append(syn.relation(f"{run_id}:bind:{item.id}", stamp, source, "DELEGATES_TO", server))
        for name in item.tools:
            if name in advertised:
                bound.add(name)
                rows.append(syn.relation(f"{run_id}:offers:{item.id}:{name}", stamp, server, "INVOKES",
                                         _tool_ref(approved.server, name)))
    if got["server"] is not None:
        result.server = {**got["server"], "tools_advertised": len(got["tools"]), "tools_bound": len(bound),
                         "schema_digest": digest, "resource": approved.resource}
    return _finish(store, tenant_id, scope_key, run_id, at, rows, result, "mcp")

