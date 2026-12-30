"""Read-only connector adapters, their metadata contracts and what each run cost in units of work (DG-07).

A connector here is an adapter over a **scripted source**: a small file of what a source would answer, kept
with the workspace on this computer. It is a fixture, not a vendor's interface, and nothing in this module
has been run against a live system. No named customer integration exists in this build, and none is added
without separate permission: a named sandbox, scoped identities, the fields to read and the specific action.

What a caller can do is small on purpose. A technician can connect a connector from a fixed catalog, ask it
to read, and disconnect it. A caller never names a server, a URL, a path, a resource or a tool, and never
supplies what a source "found": the script is set on the server's side (:func:`load_source`), by a local
command or a test. So nothing a client sends can become a reading.

What an adapter does:

* reads only the fields its contract names. An item with any other field is refused whole and not kept;
* follows pages to the end. A page that does not arrive, a refused read, a stale or repeated cursor and a
  changed tool listing each leave the run incomplete, and an incomplete run can never show that something
  is gone. The next read starts again from the first page;
* advertises read, verify, restrict, pause, release and dispose separately. Every adapter here reads; two
  also verify, which means their reading can count for the one check their system governs. None restricts,
  pauses, releases or disposes of anything, and none ever reports a change, because it made none.

The pair this slice proves is a **scheduler** and an **independent access authority**. On a case, the
scheduler reports whether what starts the asset is stopped, and the resource owner's own system reports
whether its access is gone. The system that made a change is never the one that confirms it.

Each run is metered in units of work (requests, pages, items, bytes) so that connector workload can be told
apart for internal analysis. No price is held anywhere.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, StrictBool, StrictInt

from . import entitlements, signals
from .authz import AuthContext
from .collect import ENV, Approved, Collection, _typed, collect_api, collect_mcp
from .domain import SafeId, SourceScopeConfig, Strict, Text, Timestamp, Token, canonical_json, iso, parse_timestamp
from .errors import CaseRefused, NotFound, StaleRevision
from .fixture_sources import CursorExpired, InventoryServer, PagedApi, SourceDenied, SourceUnavailable
from .service import View
from .workspace import Context

SOURCE_SPEC = "deputyguard.fixture-source/1"
FEATURE = "connectors"
SIMULATION = ("Every connector in this build reads a scripted source kept with the workspace on this computer: a "
              "fixture, not a vendor's interface. Nothing is queried anywhere else, and no connector changes "
              "anything.")
PERMISSION_NOTE = ("No named customer integration is enabled in this build. Each one needs separate permission "
                   "first: a named sandbox, scoped identities, the fields to read and the specific action.")
WHERE = "This computer. A scripted fixture kept with the workspace, not a vendor's interface."
MAX_PAGES, MAX_ITEMS = 200, 5_000
FRESH_SIGNAL = timedelta(days=8)
PRODUCERS = ("managed-edr-export", "ide-usage-report", "runtime-telemetry", "ci-build-manifest")
TOOL_SCHEMA = {"type": "object", "properties": {"reference": {"type": "string"}}}


# --- the catalog ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Manifest:
    key: str
    title: str
    kind: str                          # inventory | verification | signals
    contract: str                      # the name and version of the metadata contract
    purpose: str
    reads: tuple[str, ...]
    never: tuple[str, ...]
    categories: tuple[str, ...]
    refresh_hours: int
    disconnect: str
    authority: str | None = None       # the name a case knows this system by, when it can verify a check
    scope: dict | None = None          # the workspace source an inventory connector reads into

    @property
    def capabilities(self) -> dict[str, bool]:
        return {"read": True, "verify": self.authority is not None, "restrict": False, "pause": False,
                "release": False, "dispose": False}


_DISCONNECT = ("Choose Disconnect. Reading stops at once, what was read stays with its own dates and is marked "
               "stale, and nothing is treated as deleted or released because the source went quiet.")
_NEVER = ("Credentials, tokens or keys", "Prompts, transcripts or document content", "Instructions or definitions")

CATALOG: tuple[Manifest, ...] = (
    Manifest(
        key="registry_api", title="Model registry (API)", kind="inventory", contract="deputyguard.inventory/1",
        purpose="List the systems a registry knows: what each is called, who owns it and where it runs.",
        reads=("System key, name and type", "Lifecycle and approval status", "Owner, technical owner and deputy",
               "Deployment identifier, revision and state", "The account it runs as, by identifier"),
        never=_NEVER, categories=("Inventory metadata", "Names of accountable people"), refresh_hours=24,
        disconnect=_DISCONNECT,
        scope=dict(key="registry-api", connector="api.model_registry", instance="model-registry", environment=ENV,
                   capabilities=["registry", "inventory", "relations"], freshness_seconds=2 * 86_400,
                   label="Model registry (API)", owner="Workspace technician")),
    Manifest(
        key="mcp_inventory", title="Approved MCP inventory", kind="inventory", contract="deputyguard.inventory/1",
        purpose="Read one approved inventory resource from an approved MCP server, and record the names of the "
                "tools it advertises. No tool is ever called.",
        reads=("The one approved inventory resource", "Tool names and the shape of their inputs, as a digest",
               "The server's name, version and protocol"),
        never=(*_NEVER, "Tool descriptions", "Any resource that was not approved", "The result of any tool"),
        categories=("Inventory metadata", "Tool names"), refresh_hours=24, disconnect=_DISCONNECT,
        scope=dict(key="archive-mcp", connector="mcp.inventory", instance="release-archive", environment=ENV,
                   capabilities=["registry", "inventory", "relations"], freshness_seconds=2 * 86_400,
                   label="Approved MCP inventory", owner="Workspace technician")),
    Manifest(
        key="scheduler", title="Job scheduler", kind="verification", contract="deputyguard.schedule/1",
        authority="Scheduler",
        purpose="Report whether the schedule that starts a system is enabled, paused or removed, for the one "
                "check on a case that the scheduler governs.",
        reads=("Schedule identifier", "The system key it is filed under", "State: enabled, paused, disabled, "
               "removed or deleted", "When that was observed", "The next run time, if one is set"),
        never=(*_NEVER, "The payload a schedule delivers", "Anything about a run's content"),
        categories=("Schedule settings",), refresh_hours=1, disconnect=_DISCONNECT),
    Manifest(
        key="access_authority", title="Access authority", kind="verification", contract="deputyguard.access/1",
        authority="Resource owner",
        purpose="Report, from the resource owner's own system, whether a system's access is still there. It is "
                "independent of the system that made the change, and it never reports a change.",
        reads=("Grant identifier", "The system key it is filed under", "The account or the resource, by identifier",
               "State: present, contained, detached or removed", "When that was observed and how far it reaches"),
        never=(*_NEVER, "What was read or written through the access", "Document or record content"),
        categories=("Access settings",), refresh_hours=1, disconnect=_DISCONNECT),
    Manifest(
        key="endpoint_signals", title="Endpoint signal export", kind="signals", contract="deputyguard.signal/1",
        purpose="Read an approved export of AI-use signals and keep installed, launched, attempted and completed "
                "apart. A device that does not report is unknown, not clean.",
        reads=("Event identifier and producer", "Kind of signal and outcome", "Catalog or workload identifier",
               "A pseudonymous device or workload identifier", "A logical call identifier and a count",
               "The hour it falls in"),
        never=(*_NEVER, "Scripts, shell history or arguments", "Keystrokes or screenshots", "Who typed what"),
        categories=("Usage metadata", "Pseudonymous device identifiers"), refresh_hours=24, disconnect=_DISCONNECT),
)
BY_KEY = {m.key: m for m in CATALOG}

# --- what a source may send ----------------------------------------------------------------------------------------


class ScheduleItem(Strict):
    kind: Literal["schedule"]
    id: SafeId
    asset: Token
    state: Literal["enabled", "paused", "disabled", "removed", "deleted"]
    observed_at: Timestamp
    next_run: Timestamp | None = None


class AccessItem(Strict):
    """What the resource owner's system lists for one account or one resource. A state, never a change."""

    kind: Literal["access"]
    id: SafeId
    asset: Token
    principal: Text | None = None
    resource: SafeId | None = None
    state: Literal["present", "contained", "detached", "removed"]
    observed_at: Timestamp
    covers_through: Timestamp | None = None


class SignalItem(Strict):
    """One AI-use signal. There is no field for a prompt, a response, a script or a claim of being trusted."""

    kind: Literal["signal"]
    id: SafeId
    producer: Token
    signal: Token
    catalog: Token
    bucket: Timestamp
    device: SafeId | None = None
    workload: SafeId | None = None
    scope: Token | None = None
    logical_id: SafeId | None = None
    final: StrictBool | None = None
    success: StrictBool | None = None
    count: StrictInt | None = None
    team: Text | None = None           # the team that answers for the workload or the device, when the source names one


ITEM = {"scheduler": ScheduleItem, "access_authority": AccessItem, "endpoint_signals": SignalItem}

# --- what the service returns ------------------------------------------------------------------------------------


class ConnectorView(BaseModel):
    key: str
    title: str
    kind: str
    authority: str | None
    purpose: str
    reads: list[str]
    never_collects: list[str]
    data_categories: list[str]
    refresh_hours: int
    limits: dict
    where: str
    contract: str
    capabilities: dict[str, bool]
    how_to_disconnect: str
    state: str                         # not_enrolled | enrolled | disconnected
    enrolled_by: str | None
    enrolled_at: str | None
    disconnected_at: str | None
    history: str | None                # said once a connector is disconnected: what its earlier readings are now
    last_run: dict | None
    last_complete_at: str | None
    due: str                           # never_run | current | due | stopped | not_connected
    schema_: dict | None = None        # an MCP inventory only: the listing approved and the listing last seen
    offers: list[str]

    def model_dump(self, **kw):        # "schema" is the field's public name
        out = super().model_dump(**kw)
        out["schema"] = out.pop("schema_")
        return out


class ConnectorsPage(BaseModel):
    context: Context
    simulation: str
    connectors: list[dict]
    tasks: list[dict]
    named_integrations: list[str]
    permission_note: str
    plan_note: str | None
    can_manage: bool


class CollectionRun(BaseModel):
    status: str
    run: dict
    connector: dict
    tasks: list[dict]


class CaseCollection(BaseModel):
    status: str                        # collected | replayed
    accepted: int
    rejected: list[dict]
    source: list[dict]                 # one entry per connector that was read: the run and how many rows it gave
    not_connected: list[dict]
    case: Any

    def model_dump(self, **kw):        # "from" is the field's public name, and a reserved word here
        out = super().model_dump(**kw)
        out["from"] = out.pop("source")
        return out


class Workload(BaseModel):
    context: Context
    says: str
    connectors: list[dict]
    totals: dict
    events_stored: int


class SignalsPage(BaseModel):
    context: Context
    as_of: str
    rows: list[dict]
    coverage: dict
    unverified: int
    rejected: int
    rules: dict                        # the workspace's own rules for signal data, and what they left out here
    statement: str


class Checklist(BaseModel):
    context: Context
    items: list[dict]
    named_integrations: list[str]
    statement: str


POTENTIAL = {"present", "configured", "running", "potential", "discovery"}
OBSERVED = {"attempt", "blocked", "interaction", "tool_attempt", "tool_completed", "generation"}


class NotEnrolled(CaseRefused):
    def __init__(self, code: str = "not_enrolled", message: str | None = None) -> None:
        super().__init__(code, message or "No connector is connected for this. Connect one under Settings, Sources and imports first.")


TASKS = {
    "page_missing": ("A page did not arrive", "The read stopped before the end. What it had already listed stays "
                     "as it was, and nothing on the missing page is treated as gone.",
                     "Read it again. The next read starts from the first page."),
    "access_denied": ("The source refused the read", "The permission this connector was given is no longer there. "
                      "Nothing it listed before is treated as deleted: it is shown with the date it was last seen.",
                      "Ask whoever administers the source to restore the read permission, or disconnect it."),
    "cursor_stale": ("The source no longer honours its cursor", "The read could not be continued, so it proves "
                     "nothing about what came after. Nothing it listed before is treated as gone.",
                     "Read it again. A stale cursor is never resumed: the next read starts from the first page."),
    "cursor_repeated": ("The source handed back a cursor it had already given", "The read stopped rather than go "
                        "round again. Nothing it listed before is treated as gone.",
                        "Read it again, and tell whoever administers the source if it keeps happening."),
    "schema_changed": ("The server's tool listing changed", "The tools this server advertises are not the ones "
                       "that were approved. Until the new listing is approved its inventory bounds nothing, so "
                       "nothing missing from it is treated as gone. No tool was called.",
                       "Look at what changed with whoever runs the server, then approve the new listing"),
    "item_rejected": ("The source sent something outside its contract", "At least one item carried a field the "
                      "contract does not name, or something that looks like a secret. It was refused whole and "
                      "not kept, so this read is not complete and nothing is treated as gone.",
                      "Ask whoever administers the source to send only the agreed fields."),
    "source_unreachable": ("The source could not be reached", "Nothing was read. Nothing it listed before is "
                           "treated as gone.", "Check the source is there, then read it again."),
    "page_malformed": ("The source sent a page that could not be read", "The read stopped. Nothing it listed "
                       "before is treated as gone.", "Read it again, and tell whoever administers the source."),
    "page_limit": ("The source has more pages than this build reads", "The read stopped at the limit, so it is "
                   "not complete and nothing is treated as gone.", "Ask for a narrower export."),
}
WHO = "Workspace technician"


# --- the scripted source --------------------------------------------------------------------------------------------


def load_source(store, tenant_id: str, key: str, script: dict, *, at: datetime, actor: str = "fixture") -> None:
    """Set what a connector's scripted source answers. A server-side function: no request reaches it."""
    if key not in BY_KEY:
        raise ValueError("unknown connector")
    tenant = store.tenant(tenant_id)
    if tenant is None or tenant.synthetic:
        raise ValueError("not an operator workspace")
    if not isinstance(script, dict) or script.get("spec") != SOURCE_SPEC or script.get("connector") != key:
        raise ValueError(f"a scripted source names the spec {SOURCE_SPEC} and its connector")
    frames = script.get("frames")
    if not isinstance(frames, list) or not frames or len(frames) > 50:
        raise ValueError("a scripted source has between 1 and 50 frames")
    clean = []
    for frame in frames:
        if not isinstance(frame, dict) or not set(frame) <= {"from", "pages", "missing", "fault", "tools"}:
            raise ValueError("a frame takes from, pages, missing, fault and tools")
        pages = frame.get("pages")
        if not isinstance(pages, list) or not all(isinstance(page, list) for page in pages) or len(pages) > MAX_PAGES:
            raise ValueError("pages is a list of pages, each a list of items")
        if frame.get("fault") not in (None, "denied", "stale_cursor", "repeat_cursor"):
            raise ValueError("fault is denied, stale_cursor or repeat_cursor")
        clean.append({"from": iso(parse_timestamp(frame["from"])), "pages": pages,
                      "missing": [int(n) for n in frame.get("missing") or []], "fault": frame.get("fault"),
                      "tools": [str(name)[:64] for name in frame.get("tools") or []]})
    store.append_event(tenant_id, "fixture_source_set", subject=key, actor=actor, at=at,
                       payload={"spec": SOURCE_SPEC, "frames": sorted(clean, key=lambda f: f["from"])})


def _frame(script: dict | None, now: datetime) -> dict | None:
    """The answer in effect at this moment: the last frame that has started."""
    if script is None:
        return None
    current = None
    for frame in script["frames"]:
        if parse_timestamp(frame["from"]) <= now:
            current = frame
    return current


@dataclass
class _State:
    enrolled: dict | None = None       # {"by", "at"}
    disconnected: dict | None = None
    approved_schema: str | None = None
    runs: list[dict] = None
    script: dict | None = None


class Connectors:
    def __init__(self, workspace) -> None:
        self.ws = workspace
        self.inv = workspace.inv
        self.store = workspace.inv.store

    # -- the record --

    def _states(self, tenant_id: str) -> dict[str, _State]:
        states = {m.key: _State(runs=[]) for m in CATALOG}
        for event in self.store.events(tenant_id):
            state = states.get(event.subject or "")
            if state is None:
                continue
            if event.kind == "connector_enrolled":
                state.enrolled, state.disconnected = {"by": event.actor, "at": iso(event.at)}, None
            elif event.kind == "connector_disconnected":
                state.disconnected = {"by": event.actor, "at": iso(event.at)}
            elif event.kind == "connector_schema_approved":
                state.approved_schema = event.payload["digest"]
            elif event.kind == "connector_run":
                state.runs.append(event.payload)
            elif event.kind == "fixture_source_set":
                state.script = event.payload
        return states

    @staticmethod
    def _connected(state: _State) -> bool:
        return state.enrolled is not None and state.disconnected is None

    def has_any(self, tenant_id: str) -> bool:
        return bool(self.store.events(tenant_id, "connector_enrolled"))

    def verifying(self, tenant_id: str) -> list[str]:
        """The connected adapters whose readings can count for a check. Empty when none is connected."""
        if not self.has_any(tenant_id):
            return []
        states = self._states(tenant_id)
        return [m.key for m in CATALOG if m.authority and self._connected(states[m.key])]

    def _task(self, manifest: Manifest, state: _State) -> dict | None:
        """What the newest run left for a person to do. A complete run leaves nothing."""
        if not self._connected(state) or not state.runs or state.runs[-1]["complete"]:
            return None
        reason = next((r for r in state.runs[-1]["reasons"] if r in TASKS), None)
        if reason is None:
            return None
        title, detail, step = TASKS[reason]
        since = state.runs[-1]["at"]
        for run in reversed(state.runs):
            if run["complete"] or reason not in run["reasons"]:
                break
            since = run["at"]
        if reason == "schema_changed":
            step = f"{step}: {state.runs[-1].get('schema_seen')}."
        return {"connector": manifest.key, "source": manifest.title, "reason": reason,
                "title": f"{manifest.title}: {title[0].lower()}{title[1:]}", "detail": detail, "next_step": step,
                "who": WHO, "since": since, "console": "/#/sources"}

    def _one(self, ctx: AuthContext, view: View, manifest: Manifest, state: _State, now: datetime) -> dict:
        included = entitlements.includes(view.tenant.edition, FEATURE)
        manage = ctx.allows("connectors.manage") and not view.tenant.synthetic
        connected = self._connected(state)
        last = state.runs[-1] if state.runs else None
        complete = next((r["at"] for r in reversed(state.runs) if r["complete"]), None)
        if state.disconnected is not None:
            due = "stopped"
        elif not connected:
            due = "not_connected"
        elif complete is None:
            due = "never_run"
        else:
            age = now - parse_timestamp(complete)
            due = "current" if age <= timedelta(hours=manifest.refresh_hours) else "due"
        offers: list[str] = []
        file_only = not view.tenant.synthetic and self.ws.ext("setup").file_only(view.tenant.id)
        if manage:
            if connected:
                offers = (["collect"] if included and not file_only else []) + ["disconnect"]
            elif included and not file_only:
                offers = ["enroll"]
        return ConnectorView(
            key=manifest.key, title=manifest.title, kind=manifest.kind, authority=manifest.authority,
            purpose=manifest.purpose, reads=list(manifest.reads), never_collects=list(manifest.never),
            data_categories=list(manifest.categories), refresh_hours=manifest.refresh_hours,
            limits={"pages": MAX_PAGES, "items": MAX_ITEMS}, where=WHERE, contract=manifest.contract,
            capabilities=manifest.capabilities, how_to_disconnect=manifest.disconnect,
            state="disconnected" if state.disconnected else "enrolled" if connected else "not_enrolled",
            enrolled_by=state.enrolled["by"] if state.enrolled else None,
            enrolled_at=state.enrolled["at"] if state.enrolled else None,
            disconnected_at=state.disconnected["at"] if state.disconnected else None,
            history=("Disconnected. What it read before is kept with its own dates and is stale from here on. "
                     "Nothing is treated as deleted or released.") if state.disconnected else None,
            last_run=_public(last) if last else None, last_complete_at=complete, due=due,
            schema_={"approved": state.approved_schema, "seen": last.get("schema_seen") if last else None}
            if manifest.key == "mcp_inventory" else None,
            offers=offers).model_dump()

    def _page(self, ctx: AuthContext, view: View) -> ConnectorsPage:
        states = self._states(view.tenant.id)
        included = entitlements.includes(view.tenant.edition, FEATURE)
        return ConnectorsPage(
            context=self.ws._context(view, "/#/sources"), simulation=SIMULATION,
            connectors=[self._one(ctx, view, m, states[m.key], view.now) for m in CATALOG],
            tasks=[t for m in CATALOG if (t := self._task(m, states[m.key])) is not None],
            named_integrations=[], permission_note=PERMISSION_NOTE,
            plan_note=("This workspace is set to files only, so no connection can be made or read. See Data rules."
                       if not view.tenant.synthetic and self.ws.ext("setup").file_only(view.tenant.id) else
                       None if included or view.tenant.synthetic else entitlements.FEATURE_SAYS[FEATURE]),
            can_manage=ctx.allows("connectors.manage") and not view.tenant.synthetic)

    def notes(self, tenant_id: str) -> list[dict]:
        """Open source tasks, for Today. Cheap when nothing was ever connected."""
        if not self.has_any(tenant_id):
            return []
        states = self._states(tenant_id)
        return [t for m in CATALOG if (t := self._task(m, states[m.key])) is not None]

    # -- reads --

    def catalog(self, ctx: AuthContext) -> ConnectorsPage:
        view, _ = self.ws._open(ctx)
        return self._page(ctx, view)

    # -- connecting and disconnecting --

    def enroll(self, ctx: AuthContext, key: str, approve_schema: str | None = None) -> ConnectorsPage:
        view, _ = self.ws._open(ctx, "connectors.manage")
        manifest = BY_KEY.get(key)
        if manifest is None or view.tenant.synthetic:
            raise NotFound()
        tenant_id, now = view.tenant.id, self.inv.clock()
        self.ws.ext("setup").refuse_if_file_only(tenant_id)
        state = self._states(tenant_id)[key]
        if approve_schema is not None:
            seen = state.runs[-1].get("schema_seen") if state.runs else None
            if key != "mcp_inventory" or not self._connected(state) or approve_schema != seen:
                raise StaleRevision("That is not the listing this server last showed. Read the source again and "
                                    "approve the digest it shows.")
            if approve_schema != state.approved_schema:
                self.store.append_event(tenant_id, "connector_schema_approved", subject=key, actor=ctx.principal,
                                        at=now, payload={"digest": approve_schema})
        elif not self._connected(state):
            if manifest.scope is not None:
                base = self.store.tenant(tenant_id)
                if base.scope(manifest.scope["key"]) is None:
                    scope = SourceScopeConfig.model_validate(manifest.scope)
                    # A registry files its deployments under its own environment, so the workspace gains it.
                    self.store.put_tenant(base.model_copy(update={
                        "scopes": (*base.scopes, scope),
                        "environments": tuple(sorted({*base.environments, scope.environment}))}))
            self.store.append_event(tenant_id, "connector_enrolled", subject=key, actor=ctx.principal, at=now,
                                    payload={"contract": manifest.contract})
        return self._page(ctx, self.inv.view(ctx))

    def disconnect(self, ctx: AuthContext, key: str) -> ConnectorsPage:
        view, _ = self.ws._open(ctx, "connectors.manage")
        if key not in BY_KEY or view.tenant.synthetic:
            raise NotFound()
        state = self._states(view.tenant.id)[key]
        if state.enrolled is None:
            raise NotEnrolled()
        if state.disconnected is None:
            self.store.append_event(view.tenant.id, "connector_disconnected", subject=key, actor=ctx.principal,
                                    at=self.inv.clock(), payload={})
        return self._page(ctx, self.inv.view(ctx))

    # -- reading a source --

    def _ready(self, view: View, key: str) -> tuple[Manifest, _State]:
        manifest = BY_KEY.get(key)
        if manifest is None or view.tenant.synthetic:
            raise NotFound()
        state = self._states(view.tenant.id)[key]
        if state.disconnected is not None:
            raise NotEnrolled("disconnected", "This connector was disconnected. Connect it again before reading.")
        if state.enrolled is None:
            raise NotEnrolled()
        return manifest, state

    def _record(self, tenant_id: str, manifest: Manifest, state: _State, now: datetime, actor: str,
                summary: dict) -> dict:
        number = len(state.runs) + 1
        run = {"number": number, "at": iso(now), "by": actor, "started_from": "the first page",
               "reasons": [], "tools_called": 0, "resources_read": 0, "schema_seen": None, **summary}
        run["complete"] = bool(run["complete"]) and not run["reasons"]
        self.store.append_event(tenant_id, "connector_run", subject=manifest.key, actor=actor, at=now, payload=run)
        state.runs.append(run)
        return run

    def _pages(self, frame: dict | None) -> tuple[list[list], dict]:
        """Walk a scripted paged source to its end or to the first fault. Returns the pages and what it cost."""
        cost = {"requests": 0, "pages_received": 0, "pages_expected": None, "bytes_read": 0, "reasons": []}
        if frame is None:
            cost["reasons"].append("source_unreachable")
            return [], cost
        api = PagedApi(frame["pages"], missing=frame["missing"], repeat_cursor=frame["fault"] == "repeat_cursor",
                       denied=frame["fault"] == "denied", stale_cursor=frame["fault"] == "stale_cursor")
        pages, cursor, seen = [], None, set()
        while True:
            if cursor in seen:
                cost["reasons"].append("cursor_repeated")
                break
            seen.add(cursor)
            if cost["pages_received"] >= MAX_PAGES:
                cost["reasons"].append("page_limit")
                break
            cost["requests"] += 1
            try:
                page = api.page(cursor)
            except SourceUnavailable:
                cost["reasons"].append("page_missing")
                break
            except SourceDenied:
                cost["reasons"].append("access_denied")
                break
            except CursorExpired:
                cost["reasons"].append("cursor_stale")
                break
            cost["pages_received"] += 1
            cost["pages_expected"] = page["pages"]
            cost["bytes_read"] += len(canonical_json(page))
            pages.append(page["items"])
            cursor = page["next"]
            if not cursor:
                break
        if cost["pages_expected"] is not None and cost["pages_received"] != cost["pages_expected"] \
                and not cost["reasons"]:
            cost["reasons"].append("page_missing")
        return pages, cost

    def _read_items(self, tenant_id: str, manifest: Manifest, state: _State, now: datetime, actor: str
                    ) -> tuple[list, dict]:
        """Read a verification or signal source: typed items that passed the contract, and the run's record."""
        pages, cost = self._pages(_frame(state.script, now))
        model, kept, received, rejected = ITEM[manifest.key], [], 0, 0
        for page in pages:
            for raw in page[:MAX_ITEMS]:
                received += 1
                item = _typed(raw, model)
                if item is None:
                    rejected += 1
                else:
                    kept.append(item)
        if rejected:
            cost["reasons"].append("item_rejected")
        summary = {**cost, "items_received": received, "items_kept": len(kept), "items_rejected": rejected,
                   "complete": not cost["reasons"]}
        if manifest.kind == "signals":
            summary["signals"] = [item.model_dump(exclude_none=True) for item in kept]
        return kept, self._record(tenant_id, manifest, state, now, actor, summary)

    def _read_inventory(self, tenant_id: str, manifest: Manifest, state: _State, now: datetime, actor: str) -> dict:
        frame = _frame(state.script, now)
        run_id = f"{manifest.key}-{len(state.runs) + 1}"
        scope_key = manifest.scope["key"]
        if frame is None:
            return self._record(tenant_id, manifest, state, now, actor, {
                "requests": 0, "pages_received": 0, "pages_expected": None, "bytes_read": 0, "items_received": 0,
                "items_kept": 0, "items_rejected": 0, "complete": False, "reasons": ["source_unreachable"]})
        extra: dict = {}
        if manifest.key == "registry_api":
            api = PagedApi(frame["pages"], missing=frame["missing"], repeat_cursor=frame["fault"] == "repeat_cursor",
                           denied=frame["fault"] == "denied", stale_cursor=frame["fault"] == "stale_cursor")
            result: Collection = collect_api(self.store, tenant_id, scope_key, api, run_id=run_id, at=now)
        else:
            server = InventoryServer([item for page in frame["pages"] for item in page], frame["tools"],
                                     as_of=iso(now))
            result = collect_mcp(self.store, tenant_id, scope_key, server.connect, approved=Approved(),
                                 run_id=run_id, at=now, approved_digest=state.approved_schema)
            seen = (result.server or {}).get("schema_digest")
            extra = {"tools_called": len(server.calls), "resources_read": len(server.reads), "schema_seen": seen}
            if state.approved_schema is None and seen is not None and "schema_changed" not in result.reasons:
                # The first listing read is the one on record. A later one that differs needs a person.
                self.store.append_event(tenant_id, "connector_schema_approved", subject=manifest.key,
                                        actor="first_read", at=now, payload={"digest": seen})
                state.approved_schema = seen
        reasons = list(dict.fromkeys(result.reasons))
        return self._record(tenant_id, manifest, state, now, actor, {
            "requests": result.requests, "pages_received": result.pages_received,
            "pages_expected": result.pages_expected, "bytes_read": result.bytes_read,
            "items_received": result.items_received, "items_rejected": result.items_rejected,
            "items_kept": result.items_received - result.items_rejected, "complete": result.complete,
            "reasons": reasons, **extra})

    def collect(self, ctx: AuthContext, key: str) -> CollectionRun:
        view, _ = self.ws._open(ctx, "connectors.manage")
        manifest, state = self._ready(view, key)
        self.ws.ext("setup").refuse_if_file_only(view.tenant.id)
        now = self.inv.clock()
        if manifest.kind == "inventory":
            run = self._read_inventory(view.tenant.id, manifest, state, now, ctx.principal)
        else:
            _, run = self._read_items(view.tenant.id, manifest, state, now, ctx.principal)
        after = self.inv.view(ctx)
        page = self._page(ctx, after)
        return CollectionRun(status="collected", run=_public(run),
                             connector=next(c for c in page.connectors if c["key"] == key), tasks=page.tasks)

    # -- reading for a case --

    @staticmethod
    def _rows(manifest: Manifest, items: list, asset_key: str, checks: list[dict]) -> tuple[list[dict], int]:
        """One reading for each item that is about this asset and names a check its system governs."""
        by_key = {c["key"]: c for c in checks}
        rows, unmatched = [], 0
        for item in items:
            if item.asset != asset_key:
                unmatched += 1
                continue
            if isinstance(item, ScheduleItem):
                target = by_key.get("start")
            elif item.resource is not None:
                target = by_key.get(f"access:{item.resource}")
            else:
                target = by_key.get("identity")
            if target is None:
                unmatched += 1
                continue
            rows.append({"control": target["ref"], "source": manifest.authority, "kind": "state",
                         "result": item.state, "occurred_at": item.observed_at,
                         **({"covers_through": item.covers_through}
                            if getattr(item, "covers_through", None) else {})})
        return rows, unmatched

    def collect_for(self, ctx: AuthContext, service, case_id: str, permission: str) -> CaseCollection:
        """Ask each connected verifying adapter for the checks of one case its system governs.

        The rows go through the case's own import, so the same rules decide what counts. A caller supplies
        nothing: not a row, not a source, not a time.
        """
        view, _ = self.ws._open(ctx, permission)
        opened = service.status(ctx, case_id)                       # not found for another workspace's case
        tenant_id = view.tenant.id
        if not view.tenant.synthetic:
            self.ws.ext("setup").refuse_if_file_only(tenant_id)
        states = self._states(tenant_id)
        mine = [m for m in CATALOG if m.authority]
        connected = [m for m in mine if self._connected(states[m.key])]
        if not connected:
            raise NotEnrolled()
        asset_key = service.asset_key(view, case_id)
        now = self.inv.clock()
        have = {(r.get("check"), r["source"], r["kind"], r["result"], r["occurred_at"], r.get("covers_through"))
                for r in opened.readings if r.get("via")}
        accepted, rejected, sources, fresh = 0, [], [], False
        for manifest in connected:
            items, run = self._read_items(tenant_id, manifest, states[manifest.key], now, ctx.principal)
            rows, unmatched = self._rows(manifest, items, asset_key, opened.checks)
            new = [r for r in rows if (r["control"], r["source"], r["kind"], r["result"],
                                       iso(parse_timestamp(r["occurred_at"])),
                                       iso(parse_timestamp(r["covers_through"])) if r.get("covers_through") else None)
                   not in have]
            if new:
                result = service.readings(ctx, case_id, iso(now), new, via=f"connector:{manifest.key}")
                accepted += result.accepted
                rejected += [{**r, "connector": manifest.key} for r in result.rejected]
                fresh = fresh or result.status == "imported"
            sources.append({"connector": manifest.key, "title": manifest.title, "rows": len(rows),
                            "unmatched": unmatched, "run": _public(run)})
        return CaseCollection(
            status="collected" if fresh else "replayed", accepted=accepted, rejected=rejected, source=sources,
            not_connected=[{"connector": m.key, "title": m.title,
                            "says": "Not connected, so nothing was read from it. Its checks keep the reports they had."}
                           for m in mine if m not in connected],
            case=service.status(ctx, case_id))

    # -- workload --

    def workload(self, ctx: AuthContext) -> Workload:
        view, _ = self.ws._open(ctx, "connectors.manage")
        states = self._states(view.tenant.id)
        units = ("requests", "pages", "items_read", "items_kept", "items_rejected", "bytes_read")
        rows = []
        for manifest in CATALOG:
            runs = states[manifest.key].runs
            if not runs:
                continue
            rows.append({"key": manifest.key, "title": manifest.title, "runs": len(runs),
                         "complete_runs": sum(1 for r in runs if r["complete"]),
                         "requests": sum(r["requests"] for r in runs),
                         "pages": sum(r["pages_received"] for r in runs),
                         "items_read": sum(r["items_received"] for r in runs),
                         "items_kept": sum(r["items_kept"] for r in runs),
                         "items_rejected": sum(r["items_rejected"] for r in runs),
                         "bytes_read": sum(r["bytes_read"] for r in runs),
                         "last_run_at": runs[-1]["at"]})
        totals = {name: sum(r[name] for r in rows) for name in ("runs", "complete_runs", *units)}
        return Workload(
            context=self.ws._context(view, "/#/sources"),
            says="Units of work each connector did, kept apart for internal analysis. A request that got no answer "
                 "is still counted. These are counts of work and nothing more: nothing here is billed, and no rate "
                 "is held anywhere in this build.",
            connectors=rows, totals=totals, events_stored=len(self.store.events(view.tenant.id)))

    # -- AI-use signals --

    def signals(self, ctx: AuthContext) -> SignalsPage:
        view, _ = self.ws._open(ctx)
        state = self._states(view.tenant.id)["endpoint_signals"] if not view.tenant.synthetic else _State(runs=[])
        latest: dict[str, dict] = {}
        rejected = 0
        for run in state.runs:
            rejected += run["items_rejected"]
            for item in run.get("signals", []):
                latest[item["id"]] = item                    # a corrected event replaces the one it corrects
        by_catalog: dict[str, list[dict]] = {}
        unverified = 0
        inventory, launch, telemetry = set(), set(), set()
        # The workspace's own rules for signal data: how long a signal is counted for, the smallest group a
        # count is shown for, and a team a person named where the source names none. Nothing is deleted.
        rules = self.ws.ext("setup")
        retention, min_group = (0, 0) if view.tenant.synthetic else rules.signal_rules(view.tenant.id)
        named = {} if view.tenant.synthetic else rules.signal_teams(view.tenant.id)
        aged_out = 0
        for item in sorted(latest.values(), key=lambda i: (i["bucket"], i["id"])):
            if retention and view.now - parse_timestamp(item["bucket"]) > timedelta(days=retention):
                aged_out += 1
                continue
            trusted = item["producer"] in PRODUCERS
            unverified += 0 if trusted else 1
            event = {"kind": item["signal"], "trusted": trusted, "tenant": view.tenant.id,
                     "scope": item.get("scope") or "unscoped", "logical_id": item.get("logical_id"),
                     "final": item.get("final"), "success": item.get("success"), "tokens": item.get("count"),
                     "bucket": item["bucket"], "device": item.get("device"), "workload": item.get("workload"),
                     "team": item.get("team")}
            by_catalog.setdefault(item["catalog"], []).append(event)
            fresh = view.now - parse_timestamp(item["bucket"]) <= FRESH_SIGNAL
            if trusted and fresh and item.get("device"):
                if item["signal"] == "inventory":
                    inventory.add(item["device"])
                elif item["signal"] == "launch":
                    launch.add(item["device"])
            if trusted and item.get("workload") and item["signal"] == "response" and signals.completion(event):
                telemetry.add(item["workload"])
        rows = []
        for catalog, events in sorted(by_catalog.items()):
            labels, completed = signals.reduce(events)
            devices = {e["device"] for e in events if e["device"]}
            teams = sorted({e["team"] for e in events if e["team"]})
            # Three standings, kept apart. Present, configured or started is potential use. An attempt, an
            # interaction, a tool call or a completed response is observed use. A signal never makes an agent.
            standing = ("observed_use" if completed or set(labels) & OBSERVED else
                        "potential_use" if set(labels) & POTENTIAL else "not_counted")
            small = bool(min_group) and 0 < len(devices) < min_group
            by_person = named.get(catalog) if not teams else None
            rows.append({"catalog": catalog, "standing": standing, "confirmed_agent": False,
                         "accountable_team": ", ".join(teams) or (by_person["team"] if by_person else None),
                         # Who says so: the source that sent the signal, or a person who named a team here.
                         "team_basis": "source" if teams else "person" if by_person else None,
                         "team_named_by": by_person["recorded"] if by_person else None,
                         "labels": labels, "completed_generations": completed,
                         "devices": None if small else len(devices),
                         "devices_says": f"fewer than {min_group}" if small else str(len(devices)),
                         "workloads": len({e["workload"] for e in events if e["workload"]}),
                         "last_observed": max(e["bucket"] for e in events),
                         "says": " ".join(signals.SAYS[label] for label in labels)})
        managed = self.ws._summary(view).devices_managed or None       # None: no device inventory was imported
        return SignalsPage(
            context=self.ws._context(view, "/#/sources"), as_of=iso(view.now), rows=rows,
            coverage={"managed_devices": managed, "devices_with_fresh_inventory": len(inventory),
                      "devices_with_fresh_launch_feed": len(launch),
                      "workloads_with_response_telemetry": len(telemetry)},
            unverified=unverified, rejected=rejected,
            rules={"retention_days": retention, "min_group": min_group, "left_out_by_age": aged_out,
                   "says": rules._signal_rule_says(retention, min_group)
                   + (f" {aged_out} signal{'' if aged_out == 1 else 's'} older than the rule "
                      f"{'is' if aged_out == 1 else 'are'} left out of this page." if aged_out else ""),
                   "can_name_team": ctx.allows("signals.manage") and not view.tenant.synthetic},
            statement="Installed, started, attempted and completed are separate facts, each with its own count of "
                      "what reported. A device or a workload that sent nothing is unknown, not zero and not clean. "
                      "No script, prompt or response is held, and none of this is an agent or a violation by "
                      "itself. What could be in use and what was seen in use are shown apart. A confirmed agent is an entry in "
                      "the systems list with an accountable owner, and no signal makes one.")

    # -- pilot preparation --

    def checklist(self, ctx: AuthContext) -> Checklist:
        view, _ = self.ws._open(ctx)
        tenant_id = view.tenant.id
        states = self._states(tenant_id) if not view.tenant.synthetic else {m.key: _State(runs=[]) for m in CATALOG}
        connected = [m for m in CATALOG if self._connected(states[m.key])]
        read_ok = [m for m in connected if any(r["complete"] for r in states[m.key].runs)]
        open_tasks = [t for m in CATALOG if (t := self._task(m, states[m.key])) is not None]
        used = {e.payload.get("via") for kind in ("quarantine_readings", "retirement_readings")
                for e in self.store.events(tenant_id, kind)} if not view.tenant.synthetic else set()
        pair = {"connector:scheduler", "connector:access_authority"} <= used
        reviewer = "reviewer" in self.store.members(tenant_id).values() if not view.tenant.synthetic else False

        def item(key: str, label: str, met: bool, detail: str) -> dict:
            return {"key": key, "label": label, "met": met, "detail": detail}

        items = [
            item("connectors_enrolled", "At least one connector is connected", bool(connected),
                 f"{len(connected)} of {len(CATALOG)} connected: " + (", ".join(m.title for m in connected) or "none")
                 + "."),
            item("complete_reads", "Every connected connector has a complete read",
                 bool(connected) and len(read_ok) == len(connected),
                 f"{len(read_ok)} of {len(connected)} connected connectors have read their source to the end."),
            item("no_open_source_task", "No source task is open", not open_tasks,
                 "None open." if not open_tasks else "Open: " + "; ".join(t["title"] for t in open_tasks) + "."),
            item("scheduler_and_access_authority", "A scheduler and an independent access authority have both "
                 "reported on a case", pair,
                 "Both have given a report that a case accepted as evidence." if pair else
                 "Not yet. Connect both, then collect reports on an out-of-service or a retirement case."),
            item("independent_reviewer", "Someone other than the operator can review", reviewer,
                 "A reviewer is a member of this workspace." if reviewer else
                 "No reviewer is a member of this workspace. Releases, retirements and disposal need one."),
            item("named_integration", "A named customer integration is enabled", False,
                 "None is, and none can be enabled from here. " + PERMISSION_NOTE),
        ]
        return Checklist(
            context=self.ws._context(view, "/#/sources"), items=items, named_integrations=[],
            statement="A list of facts about fixtures in this workspace. It is not a readiness decision, a "
                      "certification or a statement about any live system: every source here is scripted.")


def _public(run: dict) -> dict:
    """A run as a caller sees it: its counts and reasons. The kept signals stay in the record."""
    return {k: v for k, v in run.items() if k != "signals"}
