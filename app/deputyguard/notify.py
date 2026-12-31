"""Attention: who needs to know, and whether a route delivered it. Simulated. Sends nothing.

A company chooses where its alerts go: a chat service, a backup route, and the in-app queue that exists whatever
else is configured. In this build every route is a stand-in. A "sink" records, in memory, what would have been
delivered and answers as a provider would: accepted, or failed with a reason. Nothing leaves this process. No
address outside it is ever resolved, and this module holds no client for any network service.

What a notice is. It is derived from the records themselves: a hold in force on an asset, a retirement that was
reopened by fresh activity, an exception case and its due date, a reporting clock and its due time, a question
about whether a requirement reaches a system. There is no moment at which the record exists
and its notice does not, because the notice is computed from the record. What is appended to the log is each
delivery attempt, under a key derived from the workspace, the subject and its generation, the event, the
audience, the route and the escalation stage. An attempt that was accepted is never made again, so a replay or
a retry creates no duplicate, and a new generation of a case is a new event that is not silenced.

What the states mean. *Accepted* is a provider's answer. *Acknowledged* is a person's, and it is not the work
being done. A failure is shown to the administrator and never turned into a success. A route is used only after
a test with a nonsensitive message was accepted on it. A restricted task for counsel is kept in the console and
is posted to no route. No notice carries a matter's title, a record's content or a credential. A message to a
responder is not evidence that a customer, a regulator or anyone outside was told.

The timings here (five minutes to acknowledge, two days before a due date) are internal policy examples of the
fixture. They are not regulatory deadlines.

Everyday notices. A review that is overdue, a source that is out of date, a request that waits, a case that has
stopped moving: these are derived from the same records as Today's list and raise a notice of their own. By
default they are kept in DeputyGuard as the material of a digest that nobody is sent; a workspace can choose to
hand each one to its routes instead. Either way nothing leaves this process.

Words. What a reader is shown is written here, in plain sentences: which system a task concerns, whether a
stand-in for a route took a copy, and who marked a notice as seen. "Seen" is a person's; it is never the work.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from . import entitlements
from .authz import AuthContext
from .domain import iso, make_id, parse_timestamp, sha256
from .errors import InvalidRequest, NotFound, StaleRevision
from .service import View, valid_id
from .workspace import WorkspaceRef

MAX_ATTEMPTS = 3
ACK_WINDOW = timedelta(minutes=5)           # fixture policy, for an immediate alert
REMIND_BEFORE = timedelta(days=2)           # fixture policy, for an exception's due date
TEST_TEXT = "DeputyGuard test message. Nothing needs doing."
SIMULATED = ("Simulated: DeputyGuard sends nothing. Each route is a stand-in that records what would have been "
             "delivered and answers as a provider would.")
SAYS = (SIMULATED + " Accepted by a provider is not seen by a person, and seen is not done. A "
        "message to a responder is not evidence that a customer, a regulator or anyone outside was told.")
SERVICE_NAME = {"slack": "Slack", "teams": "Teams", "email": "Email"}
# A destination is an identifier a provider issues and never changes. A display name is not one.
REFS = {
    "slack": (re.compile(r"T[A-Z0-9]{8,12}"), re.compile(r"[CGD][A-Z0-9]{8,12}"),
              "a Slack workspace ID such as T04ABCDEF12 and a conversation ID such as C07ABCDEF34"),
    "teams": (re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"),
              re.compile(r"19:[A-Za-z0-9_.\-]{3,80}@thread\.(?:v2|tacv2|skype)"),
              "a Teams tenant ID (a GUID) and a conversation ID such as 19:...@thread.v2"),
    # Only a mailbox on a reserved test domain: this build could not reach a real one, and must not look as if it did.
    "email": (re.compile(r"mail"), re.compile(r"[a-z0-9._\-]{1,40}@[a-z0-9.\-]{1,40}\.(?:test|example|invalid)"),
              "the word mail and a mailbox on a reserved test domain such as it-duty@company.test"),
}
AUDIENCE_WORDS = {"technician": "IT", "security": "Security on call", "compliance": "Compliance", "legal": "Counsel",
                  "reviewer": "Approvers"}
ROLE_AUDIENCE = {"technician": "technician", "security": "security", "compliance": "compliance", "legal": "legal",
                 "reviewer": "reviewer"}
# An audience may have a route of its own, used before the workspace's. Counsel never has one: a task for counsel
# is handed to no route at all.
ROUTED_AUDIENCES = ("technician", "security", "compliance", "reviewer")
# What a kind of notice is called where a person reads it.
EVENT_WORDS = {
    "preservation_restriction": "Preservation required", "restricted_task": "A hold needs you",
    "recurrence": "Activity after retirement", "missing_evidence": "Evidence missing",
    "short_clock": "Urgent reporting deadline", "deadline": "Legal deadline",
    "calculation_review": "Deadline calculation to check",
    "applicability_question": "Does a rule apply to this system?",
    "applicability_dispute": "Disputed classification",
    "review_due": "Review overdue", "quarantine_review": "Out of service (quarantine): check-back date",
    "source_stale": "Source out of date", "access_changed": "Access changed", "request_waiting": "Request waiting",
    "handoff_waiting": "Hand-off not confirmed", "disposal_case": "Disposal case",
}
EVERYDAY = ("review_due", "quarantine_review", "source_stale", "access_changed", "request_waiting",
            "handoff_waiting", "disposal_case")
EVERYDAY_WORDS = {"each": "each one is handed to the routes as it arises",
                  "daily": "kept for a daily digest", "weekly": "kept for a weekly digest"}
SOON = timedelta(days=2)                    # fixture policy: how long before a review date a notice is raised
EVENTS = [
    {"event": "recurrence", "audience": "security", "urgency": "immediate", "acknowledge_within_minutes": 5,
     "then": "technician", "says": "Activity tied to a system after it was retired."},
    {"event": "preservation_restriction", "audience": "technician", "urgency": "high", "acknowledge_within_minutes": None,
     "then": None, "says": "A hold now restricts disposal of a system. Counsel's own task stays in DeputyGuard."},
    {"event": "missing_evidence", "audience": "compliance", "urgency": "normal", "acknowledge_within_minutes": None,
     "then": "compliance", "says": "An exception case: a request, a reminder before it is due, and an escalation "
                                   "when it is overdue."},
    {"event": "short_clock", "audience": "security", "urgency": "immediate", "acknowledge_within_minutes": 5,
     "then": "technician", "says": "A reporting clock of a day or less, or one running on an unconfirmed fact: to "
                                   "the incident commander and the compliance duty officer at once, on every "
                                   "route together."},
    {"event": "deadline", "audience": "compliance", "urgency": "normal", "acknowledge_within_minutes": None,
     "then": "compliance", "says": "A running legal deadline: raised when it starts, again at the internal target "
                                   "and again when it is overdue. A change of deadline replaces the reminder."},
    {"event": "applicability_dispute", "audience": "compliance", "urgency": "high", "acknowledge_within_minutes": None,
     "then": None, "says": "A disputed classification, routed to the responsible official. Counsel's own questions "
                           "stay in DeputyGuard."},
    {"event": "review_due", "audience": "technician", "urgency": "normal", "acknowledge_within_minutes": None,
     "then": None, "everyday": True, "says": "A system whose recorded review date has passed."},
    {"event": "quarantine_review", "audience": "security", "urgency": "normal", "acknowledge_within_minutes": None,
     "then": None, "everyday": True, "says": "A system out of service (quarantine) whose check-back date is within two "
                                             "days, and again once it has passed."},
    {"event": "source_stale", "audience": "technician", "urgency": "normal", "acknowledge_within_minutes": None,
     "then": None, "everyday": True, "says": "A source whose newest import is out of date or incomplete."},
    {"event": "access_changed", "audience": "technician", "urgency": "normal", "acknowledge_within_minutes": None,
     "then": None, "everyday": True, "says": "Access in place that was not approved, is wider than approved or "
                                             "outlived its approval."},
    {"event": "request_waiting", "audience": "reviewer", "urgency": "normal", "acknowledge_within_minutes": None,
     "then": None, "everyday": True, "says": "An access request waiting for an approver."},
    {"event": "handoff_waiting", "audience": "technician", "urgency": "normal", "acknowledge_within_minutes": None,
     "then": None, "everyday": True, "says": "A retirement hand-off with no report from its system yet, or a "
                                             "check of what remains that is overdue."},
    {"event": "disposal_case", "audience": "reviewer", "urgency": "normal", "acknowledge_within_minutes": None,
     "then": None, "everyday": True, "says": "A disposal case waiting for someone else to clear its list, blocked "
                                             "or reopened."},
]


# --- the simulated destinations ----------------------------------------------------------------------------------

class Sink:
    """A stand-in for a provider. It keeps what it was handed in memory and sends nothing."""

    name = "sink"

    def __init__(self) -> None:
        self.received: list[dict] = []
        self.removed: set[str] = set()

    def uninstall(self, conversation_ref: str) -> None:
        """Fixture control: the app is no longer in that conversation, as an administrator might have removed it."""
        self.removed.add(conversation_ref)

    def deliver(self, route: dict, text: str) -> tuple[bool, str]:
        if route["conversation_ref"] in self.removed:
            return False, "app_not_installed" if self.name == "teams" else "destination_not_found"
        self.received.append({"workspace_ref": route["workspace_ref"], "conversation_ref": route["conversation_ref"],
                              "text": text, "unfurl": False})
        return True, f"{self.name}-{len(self.received):04d}"


class FakeSlack(Sink):
    name = "slack"


class FakeTeams(Sink):
    name = "teams"


class FakeEmail(Sink):
    name = "email"


# --- models ---------------------------------------------------------------------------------------------------------

class RouteView(BaseModel):
    service: str
    workspace_ref: str
    conversation_ref: str
    verified: bool
    verified_at: str | None
    last_test: dict | None
    says: str
    client: str = ""                     # the workspace this route belongs to, by name
    team_name: str | None = None         # what a person typed for the team. Nothing looked it up.
    channel_name: str | None = None      # what a person typed for the channel or mailbox
    named: dict | None = None            # who typed the names and when
    name_says: str = ""
    last_delivery: dict | None = None    # {state, reason, at}: the last hand-over to this route's stand-in
    failing: bool = False                # its last delivery failed and no test was accepted since
    needs_retest: bool = False           # its accepted test is older than the workspace allows
    clash: dict | None = None            # {with, says}: the same destination is a route of another workspace
    mark: str = ""                       # the words for its tag


class RoutesView(BaseModel):
    workspace: WorkspaceRef
    revision: int
    primary: RouteView | None
    fallback: RouteView | None
    in_app: bool
    services: list[str]
    events: list[dict]
    can_change: bool
    plan_note: str | None
    simulated: bool
    says: str
    belongs_to: str = ""
    audience_routes: list[dict] = []     # {audience, words, route, holders, holders_says}
    settings: dict = {}                  # quiet hours, everyday notices, retest days, backup role: what is in force
    lookup_says: str = ""


class AllRoutes(BaseModel):
    as_of: str
    workspaces: list[dict]               # {id, label, here, routes: [{which, words, route}]}
    clashes: int
    elsewhere: int                       # destinations here that a workspace you are not in also uses
    simulated: bool
    says: str


class Attempt(BaseModel):
    route: str                       # primary | fallback | audience
    service: str
    state: str                       # accepted | failed
    reason: str | None
    at: str


class NoticeView(BaseModel):
    id: str
    event: str
    audience: str
    assignee: str | None
    urgency: str
    stage: int
    text: str
    destination: str | None
    subject_generation: int | str | None
    created_at: str
    state: str                       # queued | accepted | failed | acknowledged | held | digest
    kind_words: str = ""             # what kind of notice it is, in plain words
    state_words: str = ""            # what happened to it, in a sentence
    audience_words: str = ""
    everyday: bool = False
    nobody_holds: bool = False       # nobody holds the role it is for in this workspace now
    resolved: bool                   # what it was about no longer holds
    attempts: list[Attempt]
    delivered_by: str                # primary | fallback | in_app_only
    acknowledged_by: str | None
    acknowledged_at: str | None
    sent: bool                       # always false: nothing is sent in this build


class DeliveriesView(BaseModel):
    workspace: WorkspaceRef
    notices: list[NoticeView]
    failures: int
    simulated: bool
    says: str


class AttentionItem(BaseModel):
    id: str
    event: str
    priority: str                    # immediate | high | legal_deadline | normal
    text: str
    deadline: str | None
    channel_state: str
    acknowledged: bool
    can_acknowledge: bool
    destination: str | None
    kind_words: str = ""
    priority_words: str = ""
    state_words: str = ""            # "Seen by [name]" or "Not yet marked as seen"
    seen_by: str | None = None
    seen_at: str | None = None
    everyday: bool = False


class AttentionView(BaseModel):
    workspace: WorkspaceRef
    items: list[AttentionItem]
    says: str


def _fingerprint(route: dict) -> str:
    return sha256("\x1f".join((route["service"], route["workspace_ref"], route["conversation_ref"])))[:16]


def system_context(tenant_id: str) -> AuthContext:
    """The server's own view of one workspace, for working out what is due. No caller ever holds this."""
    return AuthContext(tenant_id=tenant_id, principal="system", client="system",
                       permissions=frozenset({"inventory.read", "evidence.read"}), environments=frozenset(),
                       all_environments=True)


class Notify:
    def __init__(self, workspace) -> None:
        self.ws = workspace
        self.inv = workspace.inv
        self.store = workspace.inv.store
        self.sinks: dict[str, Sink] = {"slack": FakeSlack(), "teams": FakeTeams(), "email": FakeEmail()}

    # -- routes --

    def _routes(self, tenant_id: str) -> dict:
        state = {"primary": None, "fallback": None, "revision": 0, "tests": {}, "names": {}, "audiences": {},
                 "deliveries": {}}
        for event in self.store.events(tenant_id):
            p = event.payload
            if event.kind == "routes_saved":
                state["primary"], state["fallback"] = p["primary"], p["fallback"]
                state["revision"] += 1
            elif event.kind == "route_tested":
                state["tests"][p["fingerprint"]] = {"state": p["state"], "reason": p.get("reason"), "at": iso(event.at)}
                state["revision"] += 1
                if p["state"] == "accepted":
                    state["deliveries"].pop(p["fingerprint"], None)     # an accepted test after a failure clears it
            elif event.kind == "audience_route_saved":
                state["audiences"][p["audience"]] = p["route"]
                state["revision"] += 1
            elif event.kind == "route_named":
                state["names"][p["fingerprint"]] = {"team_name": p["team_name"], "channel_name": p["channel_name"],
                                                    "event": event}
            elif event.kind == "delivery_attempt" and p.get("fingerprint"):
                state["deliveries"][p["fingerprint"]] = {"state": p["state"], "reason": p.get("reason"),
                                                         "at": iso(event.at)}
        return state

    def _setting(self, tenant_id: str, key: str):
        return self.ws.ext("base").setting(tenant_id, key)

    def _destinations(self, tenant_id: str) -> set[str]:
        """The fingerprints of every destination a workspace has as a route now."""
        found: dict[str, dict | None] = {}
        for event in self.store.events(tenant_id):
            if event.kind == "routes_saved":
                found["primary"], found["fallback"] = event.payload["primary"], event.payload["fallback"]
            elif event.kind == "audience_route_saved":
                found[event.payload["audience"]] = event.payload["route"]
        return {_fingerprint(route) for route in found.values() if route}

    def _clashes(self, tenant_id: str, viewer: str | None) -> dict[str, dict]:
        """Destinations of this workspace that another workspace also has as a route. The other workspace is
        named only to somebody who is a member of it; nothing of its contents is read here."""
        mine = self._destinations(tenant_id)
        if not mine:
            return {}
        memberships = self.store.memberships(viewer) if viewer else {}
        found: dict[str, dict] = {}
        for other in self.store.tenant_ids():
            tenant = self.store.tenant(other)
            if other == tenant_id or tenant is None or tenant.synthetic:
                continue
            for fingerprint in mine & self._destinations(other):
                label = tenant.label if other in memberships else None
                found[fingerprint] = {
                    "with": label,
                    "says": (f"Clash: this destination is also a route of {label or 'another workspace'}"
                             f"{'' if label else ', one you are not a member of'}. A destination should belong to "
                             "one workspace, so that one client's notices cannot land where another's are read. "
                             "Change one of them.")}
        return found

    def _route_card(self, tenant, state: dict, route: dict | None, clashes: dict) -> RouteView | None:
        if route is None:
            return None
        fingerprint = _fingerprint(route)
        last = state["tests"].get(fingerprint)
        verified = bool(last and last["state"] == "accepted")
        delivery = state["deliveries"].get(fingerprint)
        failing = bool(verified and delivery and delivery["state"] == "failed")
        days = self._setting(tenant.id, "notice_retest_days")
        stale = bool(verified and days and
                     self.inv.clock() - parse_timestamp(last["at"]) > timedelta(days=days))
        names = state["names"].get(fingerprint)
        recorded = self.ws.ext("base").recorded(tenant.id, names["event"]).model_dump() if names else None
        says = ("Tested and in use." if verified else
                "The last test failed, so this route is not used." if last else
                "Not tested yet, so it is not used. Send a test first.")
        if failing:
            why = (delivery["reason"] or "no reason given").replace("_", " ")
            says = (f"Its last delivery failed: {why}. The test before that was "
                    "accepted, so it is still tried. Test it again.")
        elif stale:
            says += f" The accepted test is more than {days} days old: test it again."
        return RouteView(
            **route, verified=verified, verified_at=last["at"] if verified else None, last_test=last, says=says,
            client=tenant.label, team_name=names["team_name"] if names else None,
            channel_name=names["channel_name"] if names else None, named=recorded,
            name_says=(f"Names entered by {recorded['by_says']}, not verified. DeputyGuard looked nothing up."
                       if recorded else
                       "No names recorded. Only the identifiers a provider issued are shown: a name would have to "
                       "be typed by a person, because DeputyGuard looks nothing up."),
            last_delivery=delivery, failing=failing, needs_retest=stale, clash=clashes.get(fingerprint),
            mark=("Last delivery failed" if failing else "Tested and accepted" if verified else
                  "Last test failed" if last else "Not tested"))

    def _route_view(self, state: dict, which: str, tenant=None, clashes: dict | None = None) -> RouteView | None:
        route = state[which]
        if route is None:
            return None
        if tenant is not None:
            return self._route_card(tenant, state, route, clashes or {})
        last = state["tests"].get(_fingerprint(route))
        verified = bool(last and last["state"] == "accepted")
        return RouteView(
            **route, verified=verified, verified_at=last["at"] if verified else None, last_test=last,
            says=("Tested and in use." if verified else
                  "The last test failed, so this route is not used." if last else
                  "Not tested yet, so it is not used. Send a test first."))

    def _usable(self, state: dict, edition: str, audience: str | None = None) -> list[tuple[str, dict]]:
        if not entitlements.includes(edition, "routes"):
            return []
        out = []
        own = state["audiences"].get(audience) if audience else None
        for which, route in (("audience", own), ("primary", state["primary"]), ("fallback", state["fallback"])):
            last = state["tests"].get(_fingerprint(route)) if route else None
            if route and last and last["state"] == "accepted":
                out.append((which, route))
        return out

    def _holders(self, tenant_id: str, audience: str) -> int:
        """How many people hold the role a notice is for, in this workspace, now."""
        tenant = self.store.tenant(tenant_id)
        roles = [role for role, name in ROLE_AUDIENCE.items() if name == audience]
        if tenant is not None and tenant.synthetic:
            return sum(1 for person in tenant.principals if getattr(person, "role", None) in roles)
        return sum(1 for role in self.store.members(tenant_id).values() if role in roles)

    def _quiet(self, tenant_id: str, now: datetime) -> str | None:
        """The end of the quiet hours that are running now, as the workspace's own clock says it, or None."""
        window = self._setting(tenant_id, "notice_quiet_hours")
        if not window:
            return None
        try:
            zone = ZoneInfo(self._setting(tenant_id, "time_zone") or "UTC")
        except (KeyError, ValueError):
            zone = ZoneInfo("UTC")
        start, end = window.split("-")
        local = now.astimezone(zone).strftime("%H:%M")
        inside = start <= local < end if start < end else (local >= start or local < end)
        return f"{end} ({zone.key})" if inside else None

    def routes_get(self, ctx: AuthContext) -> RoutesView:
        self.inv.require(ctx, "inventory.read")
        view = self.inv.view(ctx)
        state = self._routes(view.tenant.id)
        included = entitlements.includes(view.tenant.edition, "routes")
        tenant = view.tenant
        clashes = self._clashes(tenant.id, ctx.principal)
        audiences = []
        for audience in ROUTED_AUDIENCES + ("legal",):
            holders = self._holders(tenant.id, audience)
            audiences.append({
                "audience": audience, "words": AUDIENCE_WORDS[audience], "holders": holders,
                "route": (self._route_card(tenant, state, state["audiences"].get(audience), clashes)
                          if audience != "legal" else None),
                "holders_says": (f"{holders} {'person holds' if holders == 1 else 'people hold'} this role here now."
                                 if holders else
                                 "Nobody holds this role in this workspace now, so nobody would read its notices "
                                 "in DeputyGuard."),
                "says": ("Kept in DeputyGuard only. A task for counsel is never handed to a route."
                         if audience == "legal" else
                         "Has a route of its own, tried before the workspace's routes."
                         if state["audiences"].get(audience) else "Uses the workspace's routes.")})
        everyday, quiet = self._setting(tenant.id, "notice_everyday"), self._setting(tenant.id, "notice_quiet_hours")
        backup = self._setting(tenant.id, "notice_backup_role")
        return RoutesView(
            workspace=self.ws._workspace(view), revision=state["revision"],
            primary=self._route_view(state, "primary", tenant, clashes),
            fallback=self._route_view(state, "fallback", tenant, clashes), in_app=True,
            services=sorted(REFS), events=EVENTS,
            can_change=ctx.allows("routes.manage") and included and not view.tenant.synthetic,
            plan_note=None if included else entitlements.FEATURE_SAYS["routes"], simulated=True,
            says=SIMULATED + " A route is used only after a test was accepted on it. The in-app queue holds "
                 "everything whatever is configured here.",
            belongs_to=f"These routes belong to {tenant.label} only. No other workspace's notices are handed to "
                       "them, and none of this workspace's notices is handed to another workspace's routes.",
            audience_routes=audiences,
            settings={
                "notice_everyday": everyday, "notice_quiet_hours": quiet,
                "notice_retest_days": self._setting(tenant.id, "notice_retest_days"), "notice_backup_role": backup,
                "quiet_now": self._quiet(tenant.id, view.now),
                "says": [
                    f"Everyday notices: {EVERYDAY_WORDS[everyday]}. Simulated: no digest is sent.",
                    (f"Quiet hours {quiet}: a notice that is not urgent is held until they end. An urgent one is "
                     "never held." if quiet else "No quiet hours are set."),
                    f"An urgent alert nobody marks as seen in {int(ACK_WINDOW.total_seconds() // 60)} minutes goes "
                    f"to {AUDIENCE_WORDS[backup]} next.",
                ]},
            lookup_says="A team or channel name here is what a person typed. Showing a name a provider confirmed "
                        "would take a live lookup, and DeputyGuard makes none.")

    @staticmethod
    def _route(service, workspace_ref, conversation_ref, which: str) -> dict | None:
        if service is None and workspace_ref is None and conversation_ref is None:
            return None
        if service not in REFS:
            raise InvalidRequest(f"{which}_service must be one of: {', '.join(sorted(REFS))}.")
        space, conversation, hint = REFS[service]
        if not isinstance(workspace_ref, str) or not space.fullmatch(workspace_ref) \
                or not isinstance(conversation_ref, str) or not conversation.fullmatch(conversation_ref):
            raise InvalidRequest(f"The {which} route needs {hint}. A display name or a channel name is not a "
                                 "destination: it can be renamed or reused.")
        return {"service": service, "workspace_ref": workspace_ref, "conversation_ref": conversation_ref}

    def routes_save(self, ctx: AuthContext, expected_revision: int, primary_service: str | None = None,
                    primary_workspace_ref: str | None = None, primary_conversation_ref: str | None = None,
                    fallback_service: str | None = None, fallback_workspace_ref: str | None = None,
                    fallback_conversation_ref: str | None = None) -> RoutesView:
        self.inv.require(ctx, "routes.manage")
        state = self._routes(ctx.tenant_id)
        if expected_revision != state["revision"]:
            raise StaleRevision()
        primary = self._route(primary_service, primary_workspace_ref, primary_conversation_ref, "primary")
        fallback = self._route(fallback_service, fallback_workspace_ref, fallback_conversation_ref, "fallback")
        if primary is None and fallback is not None:
            raise InvalidRequest("A backup route needs a primary route.")
        if primary and fallback and _fingerprint(primary) == _fingerprint(fallback):
            raise InvalidRequest("The backup route has to be a different destination.")
        self.store.append_event(ctx.tenant_id, "routes_saved", actor=ctx.principal, at=self.inv.clock(),
                                payload={"primary": primary, "fallback": fallback})
        return self.routes_get(ctx)

    def _named(self, state: dict, route: str) -> dict | None:
        """The route a caller named: primary, fallback, or for_<audience>."""
        if route in ("primary", "fallback"):
            return state[route]
        if isinstance(route, str) and route.startswith("for_") and route[4:] in ROUTED_AUDIENCES:
            return state["audiences"].get(route[4:])
        raise InvalidRequest("route must be primary, fallback, or for_ followed by technician, security, "
                             "compliance or reviewer.")

    def audience_route_save(self, ctx: AuthContext, audience: str, service: str | None = None,
                            workspace_ref: str | None = None, conversation_ref: str | None = None) -> RoutesView:
        """A route of an audience's own, tried before the workspace's. Leave the three fields out to remove it."""
        self.inv.require(ctx, "routes.manage")
        if audience not in ROUTED_AUDIENCES:
            raise InvalidRequest("audience must be technician, security, compliance or reviewer. A task for "
                                 "counsel is never handed to a route.")
        state = self._routes(ctx.tenant_id)
        route = self._route(service, workspace_ref, conversation_ref, AUDIENCE_WORDS[audience])
        if route is None and state["audiences"].get(audience) is None:
            raise InvalidRequest("That audience has no route of its own to remove.")
        self.store.append_event(ctx.tenant_id, "audience_route_saved", actor=ctx.principal, at=self.inv.clock(),
                                payload={"audience": audience, "route": route})
        return self.routes_get(ctx)

    def route_name(self, ctx: AuthContext, route: str, team_name: str, channel_name: str) -> RoutesView:
        """What a person calls a destination: its team and its channel. Typed, kept as typed, and never verified:
        nothing is looked up at a provider."""
        self.inv.require(ctx, "routes.manage")
        target = self._named(self._routes(ctx.tenant_id), route)
        if target is None:
            raise InvalidRequest("No such route is configured.")
        self.store.append_event(ctx.tenant_id, "route_named", actor=ctx.principal, at=self.inv.clock(), payload={
            "fingerprint": _fingerprint(target), "team_name": self.ws.typed_text(team_name, "team_name", 80),
            "channel_name": self.ws.typed_text(channel_name, "channel_name", 80)})
        return self.routes_get(ctx)

    def routes_all(self, ctx: AuthContext) -> AllRoutes:
        """Every route of every workspace the caller administers, in one list, with a destination used twice
        marked. A workspace the caller is not a member of is never named and none of its routes is listed."""
        self.inv.require(ctx, "routes.manage")
        from .authz import permissions_for

        rows, seen, clashes, elsewhere = [], {}, 0, 0
        memberships = self.store.memberships(ctx.principal)
        for tenant_id, role in memberships.items():
            tenant = self.store.tenant(tenant_id)
            if tenant is None or "routes.manage" not in permissions_for(role):
                continue
            state = self._routes(tenant_id)
            found = self._clashes(tenant_id, ctx.principal)
            listed = [("primary", "Primary", state["primary"]), ("fallback", "Backup", state["fallback"])] + [
                (f"for_{a}", f"{AUDIENCE_WORDS[a]}'s own", state["audiences"].get(a)) for a in ROUTED_AUDIENCES]
            routes = []
            for which, words, route in listed:
                card = self._route_card(tenant, state, route, found)
                if card is None:
                    continue
                routes.append({"which": which, "words": words, "route": card.model_dump()})
                seen.setdefault(_fingerprint(route), set()).add(tenant_id)
                elsewhere += bool(card.clash and card.clash["with"] is None)
            rows.append({"id": tenant_id, "label": tenant.label, "here": tenant_id == ctx.tenant_id, "routes": routes})
        clashes = sum(1 for where in seen.values() if len(where) > 1)
        rows.sort(key=lambda r: (not r["here"], r["label"].casefold()))
        return AllRoutes(
            as_of=iso(self.inv.clock()), workspaces=rows, clashes=clashes, elsewhere=elsewhere, simulated=True,
            says=("Every route of the workspaces you administer. " +
                  (f"{clashes} destination{'s are' if clashes != 1 else ' is'} used by more than one of them. "
                   if clashes else "No destination is used by two of them. ") +
                  (f"{elsewhere} of the destinations here {'are' if elsewhere != 1 else 'is'} also a route of a "
                   "workspace you are not a member of, which is not named. " if elsewhere else "") + SIMULATED))

    def route_test(self, ctx: AuthContext, route: str) -> RoutesView:
        """Hand one fixed, nonsensitive message to the simulated destination, and record the answer."""
        self.inv.require(ctx, "routes.manage")
        target = self._named(self._routes(ctx.tenant_id), route)
        if target is None:
            raise InvalidRequest(f"No {route} route is configured.")
        accepted, detail = self.sinks[target["service"]].deliver(target, TEST_TEXT)
        self.store.append_event(ctx.tenant_id, "route_tested", actor=ctx.principal, at=self.inv.clock(), payload={
            "route": route, "fingerprint": _fingerprint(target), "state": "accepted" if accepted else "failed",
            "reason": None if accepted else detail})
        return self.routes_get(ctx)

    # -- what is due, worked out from the records --

    def _due(self, view: View) -> list[dict]:
        """What is due, worked out once for a view: the same request asks for it more than once. A view is made
        afresh for each read and after each write, so nothing here outlives the records it was read from."""
        kept = getattr(view, "_notices_due", None)
        if kept is None:
            kept = view._notices_due = self._work_out(view)                         # noqa: SLF001
        return kept

    def _work_out(self, view: View) -> list[dict]:
        from . import examinations, preservation

        tenant_id, now = view.tenant.id, view.now
        out: list[dict] = []
        backup = self._setting(tenant_id, "notice_backup_role")

        def add(event: str, audience: str, subject: str, generation, stage: int, text: str, created: datetime,
                urgency: str, destination: str | None, assignee: str | None = None, deadline: str | None = None,
                posted: str | None = None, needs: str | None = None, everyday: bool = False,
                asset: str | None = None):
            # ``posted`` is what a route is handed, and what a reader without ``needs`` is shown: a notice never
            # carries more to a channel, or to another role, than that role could read in the console.
            out.append({"id": make_id("ntc", tenant_id, subject, str(generation), event, audience, str(stage)),
                        "event": event, "audience": audience, "assignee": assignee, "urgency": urgency,
                        "stage": stage, "text": text, "posted": posted or text, "needs": needs,
                        "destination": destination, "subject": subject, "everyday": everyday, "asset": asset,
                        "subject_generation": generation, "created_at": iso(created), "deadline": deadline})

        # A hold in force. One neutral notice per asset, whatever the number of matters; counsel's own per hold.
        for asset_id, holds in preservation.in_force(self.store, tenant_id, now).items():
            agent = view.p.agents.get(asset_id)
            name = (agent.display_name or agent.key) if agent else "a system"
            started = min(h["at"] for h in holds)
            add("preservation_restriction", "technician", asset_id, iso(started), 0,
                f"Preservation required for {name}. Contact Legal. Nothing of it may be handed off for disposal. "
                f"Reference {preservation.reference(tenant_id, asset_id)}.", started, "high", f"/asset/{asset_id}")
            for hold in holds:
                if hold["asset_ids"][0] != asset_id:
                    continue                          # counsel's task is raised once for a hold, not per system
                waiting = [b for b in hold["bindings"] if b["state"] != "confirmed"]
                if waiting:
                    # Counsel alone reads this, in DeputyGuard, and it is handed to no route. It names the
                    # system and what is waiting, and never the matter.
                    unsent = sum(1 for b in waiting if b["state"] == "not_sent")
                    more = len(hold["asset_ids"]) - 1
                    what = (f"{unsent} of {len(hold['bindings'])} custodians have not been told yet" if unsent else
                            f"{len(waiting)} of {len(hold['bindings'])} custodians have not confirmed from their "
                            "own system")
                    add("restricted_task", "legal", hold["id"], 1, 0,
                        f"Hold on {name}{f' and {more} more' if more else ''}: {what}. Open the matter.",
                        hold["at"], "high" if any(b["escalated"] for b in waiting) else "normal",
                        f"/matter/{hold['matter']}")

        # A retirement reopened by fresh activity: the responder at once, then the backup if nobody acknowledges.
        ctx = system_context(tenant_id)
        an = self.ws.analysis(view)
        acks = self._acks(tenant_id)
        cases = self.ws.retirements._rows(ctx, view, an)                           # noqa: SLF001
        for case in cases:
            if case.decision != "reopened":
                continue
            when = next((parse_timestamp(m["at"]) for m in reversed(case.milestones)
                         if m["what"] == "reopened" and m["generation"] == case.generation), now)
            first = make_id("ntc", tenant_id, case.id, str(case.generation), "recurrence", "security", "0")
            add("recurrence", "security", case.id, case.generation, 0,
                f"{case.number} · Check required. Activity returned after retirement. Acknowledge and open the "
                "case.", when, "immediate", f"/retirement/{case.id}", deadline=iso(when + ACK_WINDOW))
            answered = acks.get(first)
            if (answered is None and now - when > ACK_WINDOW) or (answered and answered["at"] - when > ACK_WINDOW):
                add("recurrence", backup, case.id, case.generation, 1,
                    f"{case.number} · Not seen within {int(ACK_WINDOW.total_seconds() // 60)} minutes. "
                    "Activity returned after retirement. Acknowledge and open the case.", when + ACK_WINDOW,
                    "immediate", f"/retirement/{case.id}")

        # An exception case: the request, a reminder before it is due, and an escalation when it is overdue.
        for case in examinations.exceptions(self.store, tenant_id, now.date()).values():
            if case["state"] != "open":
                continue
            due = date.fromisoformat(case["due"])
            what = f"{case['number']}: {examinations.gap_words(case)}" + (
                "" if case.get("evidence") else f" for decision {case['decision_ref']}")
            neutral = (f"{case['number']} · Evidence is missing{'' if case.get('evidence') else ' for a sampled decision'}. "
                       "Open the case in DeputyGuard.")
            common = {"assignee": case["owner_name"], "deadline": case["due"], "needs": "compliance.read"}
            add("missing_evidence", "compliance", case["id"], 1, 0,
                f"{what}. Asked of {case['owner_name']}, due {case['due']}.", case["at"], "normal",
                f"/exception/{case['id']}", posted=f"{neutral} Due {case['due']}.", **common)
            if now.date() >= due - REMIND_BEFORE:
                add("missing_evidence", "compliance", case["id"], 1, 1,
                    f"{what}. Reminder: due {case['due']}.", case["at"], "normal", f"/exception/{case['id']}",
                    posted=f"{neutral} Reminder: due {case['due']}.", **common)
            if now.date() > due:
                add("missing_evidence", "compliance", case["id"], 1, 2,
                    f"{what}. Overdue since {case['due']}. Escalated to the compliance officer.", case["at"], "high",
                    f"/exception/{case['id']}", posted=f"{neutral} Overdue since {case['due']}.", **common)

        self._clock_notices(tenant_id, now, acks, add, view)
        self.ws.ext("legal").everyday(view, an, ctx, add, cases)     # the everyday notices: see that module
        return out

    def _clock_notices(self, tenant_id: str, now: datetime, acks: dict, add, view: View | None = None) -> None:
        """Clocks and applicability. Worked out from the records by the server: no assistant is in this path.

        A clock of a day or less, or one running on an unconfirmed fact, goes to the incident commander and the
        compliance duty officer at once. The others are the compliance officer's and step up at the internal
        target and when overdue. A notice is keyed to the calculation and the due time it was raised for, so a
        changed deadline is a new notice and the earlier one is kept, resolved. The times of day here are the
        legal due times; the five-minute window is the fixture's internal policy.
        """
        from . import clocks as clk, obligations as obl

        board = self.ws.clocks
        backup = self._setting(tenant_id, "notice_backup_role")
        numbers = {inc["id"]: inc["number"] for inc in clk.incidents(self.store, tenant_id).values()}
        recorded = {(inc["id"], calc["number"]): calc["at"]
                    for inc in clk.incidents(self.store, tenant_id).values() for calc in inc["calculations"]}
        minutes = int(ACK_WINDOW.total_seconds() // 60)
        for row in board.rows(tenant_id, now):
            if row.status not in clk.OPEN or row.legal_due_utc is None:
                continue
            due, there = clk._moment(row.legal_due_utc), ZoneInfo(row.zone)        # noqa: SLF001
            local = due.astimezone(there)
            # The screens' one form for a time. A notice is read away from the page, so it names the zone itself.
            when = (f"{local:%a} {local.day} {local:%b %Y, %H:%M %Z}"
                    + ("" if local.tzname() == "UTC" else f" ({due:%H:%M} UTC)"))
            generation = f"{row.calculation}:{row.legal_due_utc}"
            if row.incident is None:
                target = clk._moment(row.internal_target_utc)                      # noqa: SLF001
                if now < target:
                    continue                          # a yearly filing is raised from its internal target on
                label, where, created, short = f"Filing for {row.covers_year}", "/deadlines", target, False
            else:
                label, where = row.incident["number"], f"/incident/{row.incident['id']}"
                created = recorded.get((row.incident["id"], row.calculation), now)
                started = clk._moment(row.trigger["at_utc"])                        # noqa: SLF001
                short = row.uncertain or due - started <= clk.SHORT
            if short:
                text = (f"{label} · A reporting clock {'may be' if row.uncertain else 'is'} running. Legal due "
                        f"{when}. Acknowledge and open the incident.")
                first = []
                for audience in ("security", "compliance"):
                    add("short_clock", audience, row.id, generation, 0, text, created, "immediate", where,
                        deadline=row.legal_due_utc, needs="incidents.read")
                    first.append(make_id("ntc", tenant_id, row.id, generation, "short_clock", audience, "0"))
                in_time = any(acks[i]["at"] - created <= ACK_WINDOW for i in first if i in acks)
                if not in_time and now - created > ACK_WINDOW:
                    neutral = (f"{label} · An urgent alert was not seen within {minutes} minutes. Find the "
                               "incident commander or the compliance duty officer now.")
                    add("short_clock", backup, row.id, generation, 1, neutral, created + ACK_WINDOW,
                        "immediate", where, needs="incidents.read", posted=neutral)
                continue
            target = clk._moment(row.internal_target_utc)                          # noqa: SLF001
            stage, urgency, lead = ((2, "immediate", "Past the legal due time") if now > due else
                                    (1, "high", "The internal target has passed") if now >= target else
                                    (0, "normal", "Running"))
            add("deadline", "compliance", row.id, generation, stage,
                f"{label} · {row.obligation['title']}. {lead}: legal due {when}.", created, urgency, where,
                deadline=row.legal_due_utc, needs="incidents.read",
                posted=f"{label} · A deadline needs attention. Open Deadlines in DeputyGuard.")
        for item in board.pending(tenant_id):
            if item["what"] == "unreviewed_calculation":
                number = numbers.get(item["incident"]["id"], "an incident")
                add("calculation_review", "legal", item["incident"]["id"], item["calculation"], 0,
                    f"{number} · A deadline calculation is waiting for you to check it. Until you do, the "
                    "deadline is shown as not confirmed. Open the incident.",
                    parse_timestamp(item["at"]), "high", f"/incident/{item['incident']['id']}")
        for row in obl.routed(self.store, tenant_id):
            if row["state"] == "with_counsel":
                agent = view.p.agents.get(row.get("asset_id")) if view is not None else None
                name = (agent.display_name or agent.key) if agent is not None and view.agent_visible(agent) \
                    else "a system"
                add("applicability_question", "legal", row["id"], row["revision"], 0,
                    f"Does a rule reach {name}? The question was sent to you to decide. Open Rule sets and scope.",
                    row["decided_at"], "normal", "/obligations")
            else:
                official = (row.get("routed_official") or {}).get("name")
                add("applicability_dispute", "compliance", row["id"], row["revision"], 0,
                    f"A classification is disputed. It goes to {official or 'the responsible official'}, and neither "
                    "party to the dispute settles it. Open Obligations.", row["reviewed_at"], "high", "/obligations",
                    assignee=official, needs="compliance.read",
                    posted="A classification is disputed. Open Rule sets in DeputyGuard.")

    def _acks(self, tenant_id: str) -> dict[str, dict]:
        return {e.subject: {"by": e.actor, "at": e.at, "name": e.actor_name}
                for e in self.store.events(tenant_id, "notice_acknowledged")}

    def _log(self, tenant_id: str) -> tuple[dict[str, dict], dict[str, list[dict]]]:
        recorded: dict[str, dict] = {}
        attempts: dict[str, list[dict]] = {}
        for event in self.store.events(tenant_id):
            if event.kind == "notice_recorded":
                recorded[event.subject] = event.payload
            elif event.kind == "delivery_attempt":
                attempts.setdefault(event.subject, []).append({**event.payload, "at": iso(event.at)})
        return recorded, attempts

    def dispatch(self, tenant_id: str) -> None:
        """Deliver what is due and has not been accepted yet. Safe to call again: nothing accepted is repeated."""
        tenant = self.store.tenant(tenant_id)
        if tenant is None:
            return
        view = self.inv.view(system_context(tenant_id))
        state = self._routes(tenant_id)
        recorded, attempts = self._log(tenant_id)
        now = self.inv.clock()
        each = self._setting(tenant_id, "notice_everyday") == "each"
        quiet = self._quiet(tenant_id, now)
        for notice in list(self._due(view)):
            if notice["id"] not in recorded:
                self.store.append_event(tenant_id, "notice_recorded", subject=notice["id"], actor="system", at=now,
                                        payload=notice)
            if notice["audience"] == "legal":
                continue                              # restricted: kept in the console, posted to no route
            if notice.get("everyday") and not each:
                continue                              # digest material: kept in DeputyGuard, handed to no route
            made = attempts.get(notice["id"], [])
            if any(a["state"] == "accepted" for a in made):
                continue
            together = notice["urgency"] == "immediate"   # independent paths at once, not one after the other
            if quiet and not together:
                continue                              # held: tried again by the first dispatch after quiet hours
            for which, route in self._usable(state, tenant.edition, notice["audience"]):
                tried = [a for a in made if a["route"] == which]
                if len(tried) >= MAX_ATTEMPTS:
                    continue
                accepted, detail = self.sinks[route["service"]].deliver(route, notice["posted"])
                attempt = {"route": which, "service": route["service"], "state": "accepted" if accepted else "failed",
                           "reason": None if accepted else detail, "fingerprint": _fingerprint(route),
                           "key": sha256("\x1f".join((tenant_id, notice["subject"], str(notice["subject_generation"]),
                                                      notice["event"], notice["audience"], which,
                                                      str(notice["stage"]))))[:24]}
                self.store.append_event(tenant_id, "delivery_attempt", subject=notice["id"], actor="system", at=now,
                                        payload=attempt)
                made.append(attempt)
                if accepted and not together:
                    break

    # -- reads --

    def _audience(self, ctx: AuthContext) -> str | None:
        if ctx.role is not None:
            audience = ROLE_AUDIENCE.get(ctx.role)
            if audience or not self.store.tenant(ctx.tenant_id).practice_of:
                return audience
        # A sample sign-in has no membership role. It reads as the role its permissions describe, and the same role
        # played in a practice copy of the sample reads the same notices.
        return ("legal" if ctx.allows("matters.read") else "compliance" if ctx.allows("compliance.read")
                else "technician")

    def _channel(self, n: dict, made: list[dict], context: dict) -> tuple[str, str]:
        """Where a notice went, as a state and as a sentence a person can read. Nothing was sent, and it says so."""
        accepted = next((a for a in made if a["state"] == "accepted"), None)
        if n["audience"] == "legal":
            return "queued", "Kept in DeputyGuard only. A task for counsel is never handed to a route."
        if accepted:
            failed = [SERVICE_NAME[a["service"]] for a in made if a["state"] == "failed"]
            aside = (f" (backup; {' and '.join(dict.fromkeys(failed))} failed)" if accepted["route"] == "fallback"
                     and failed else " (backup route)" if accepted["route"] == "fallback" else
                     f" ({AUDIENCE_WORDS[n['audience']]}'s own route)" if accepted["route"] == "audience" else "")
            return "accepted", (f"Notice delivered to {SERVICE_NAME[accepted['service']]}{aside}. Simulated: nothing "
                                "was sent.")
        if made:
            return "failed", "Not delivered outside DeputyGuard: every route failed. It is shown here only."
        if n.get("everyday") and context["everyday"] != "each":
            return "digest", (f"Kept in DeputyGuard for a {context['everyday']} digest. Simulated: no digest is "
                              "sent.")
        if context["quiet"] and n["urgency"] != "immediate" and context["routes"]:
            return "held", (f"Held for quiet hours until {context['quiet']}. It is shown in DeputyGuard now and is "
                            "handed to a route afterwards. Simulated: nothing is sent.")
        return "queued", ("Shown in DeputyGuard only. No tested route is set up for it." if not context["routes"]
                          else "Shown in DeputyGuard. It has not been handed to a route yet.")

    def _notices(self, ctx: AuthContext, view: View) -> list[NoticeView]:
        recorded, attempts = self._log(view.tenant.id)
        acks = self._acks(view.tenant.id)
        due = {n["id"]: n for n in self._due(view)}
        base, tenant_id = self.ws.ext("base"), view.tenant.id
        context = {"everyday": self._setting(tenant_id, "notice_everyday"), "quiet": self._quiet(tenant_id, view.now),
                   "routes": bool(self._usable(self._routes(tenant_id), view.tenant.edition))}
        holders: dict[str, int] = {}
        rows = []
        for notice_id, n in {**recorded, **due}.items():
            if n["audience"] == "legal" and not ctx.allows("matters.read"):
                continue                              # nobody else learns that a restricted task exists
            if n.get("asset") and notice_id not in due:
                agent = view.p.agents.get(n["asset"])
                if agent is None or not view.agent_visible(agent):
                    continue                          # about a system outside this reader's view
            made = attempts.get(notice_id, [])
            accepted = next((a for a in made if a["state"] == "accepted"), None)
            ack = acks.get(notice_id)
            whole = not n.get("needs") or ctx.allows(n["needs"])     # may this reader open what it is about?
            went, channel = self._channel(n, made, context)
            if n["audience"] not in holders:
                holders[n["audience"]] = self._holders(tenant_id, n["audience"])
            seen = f"Seen by {base.who(tenant_id, ack['by'], ack.get('name'))}. " if ack else ""
            rows.append(NoticeView(
                id=notice_id, event=n["event"], audience=n["audience"],
                assignee=n.get("assignee") if whole else None, urgency=n["urgency"], stage=n["stage"],
                text=n["text"] if whole else n.get("posted", n["text"]),
                destination=n["destination"] if whole else None,
                subject_generation=n["subject_generation"], created_at=n["created_at"],
                state="acknowledged" if ack else went,
                kind_words=EVENT_WORDS.get(n["event"], n["event"].replace("_", " ").capitalize()),
                state_words=seen + channel, audience_words=AUDIENCE_WORDS.get(n["audience"], n["audience"]),
                everyday=bool(n.get("everyday")), nobody_holds=holders[n["audience"]] == 0,
                resolved=notice_id not in due,
                attempts=[Attempt(route=a["route"], service=a["service"], state=a["state"], reason=a["reason"],
                                  at=a["at"]) for a in made],
                delivered_by=accepted["route"] if accepted else "in_app_only",
                acknowledged_by=ack["by"] if ack else None, acknowledged_at=iso(ack["at"]) if ack else None,
                sent=False))
        return sorted(rows, key=lambda r: (r.created_at, r.id), reverse=True)

    def deliveries_list(self, ctx: AuthContext) -> DeliveriesView:
        self.inv.require(ctx, "inventory.read")
        view = self.inv.view(ctx)
        rows = self._notices(ctx, view)
        return DeliveriesView(workspace=self.ws._workspace(view), notices=rows,
                              failures=sum(1 for r in rows if r.state == "failed" and not r.resolved),
                              simulated=True, says=SAYS)

    def deliveries_dispatch(self, ctx: AuthContext) -> DeliveriesView:
        """Try again what failed, within the bound, and deliver what has come due since."""
        self.inv.require(ctx, "routes.manage")
        self.dispatch(ctx.tenant_id)
        return self.deliveries_list(ctx)

    def _attention(self, ctx: AuthContext, view: View) -> AttentionView:
        mine = self._audience(ctx)
        items = []
        due = {d["id"]: d for d in self._due(view)}
        _, attempts = self._log(view.tenant.id)
        tenant_id, base = view.tenant.id, self.ws.ext("base")
        acks = self._acks(tenant_id)
        context = {"everyday": self._setting(tenant_id, "notice_everyday"), "quiet": self._quiet(tenant_id, view.now),
                   "routes": bool(self._usable(self._routes(tenant_id), view.tenant.edition))}
        words = {"immediate": "Immediate", "high": "High", "legal_deadline": "Legal deadline", "normal": "Normal"}
        for n in self._notices(ctx, view):
            if n.resolved or n.audience != mine:
                continue
            deadline = due[n.id]["deadline"] if n.id in due else None
            # A notice about a legal date is never "normal": it says what it is.
            priority = "legal_deadline" if n.urgency == "normal" and n.event in ("deadline", "short_clock") else n.urgency
            ack = acks.get(n.id)
            who = base.who(tenant_id, ack["by"], ack.get("name")) if ack else None
            items.append(AttentionItem(
                id=n.id, event=n.event, priority=priority, text=n.text, deadline=deadline,
                channel_state=self._channel(due.get(n.id, {"audience": n.audience, "urgency": n.urgency,
                                                           "everyday": n.everyday}),
                                            attempts.get(n.id, []), context)[1],
                acknowledged=n.acknowledged_by is not None,
                can_acknowledge=n.acknowledged_by is None and ctx.allows("attention.acknowledge"),
                destination=n.destination, kind_words=n.kind_words, priority_words=words[priority],
                state_words=f"Seen by {who}" if who else "Not yet marked as seen",
                seen_by=who, seen_at=n.acknowledged_at, everyday=n.everyday))
        order = {"immediate": 0, "high": 1, "legal_deadline": 2, "normal": 3}
        items.sort(key=lambda i: (i.acknowledged, order.get(i.priority, 4), i.everyday, i.id))
        return AttentionView(
            workspace=self.ws._workspace(view), items=items,
            says="What is waiting for your role in this workspace. Marking a notice as seen says you have seen it. "
                 "It does not do the work, and it changes nothing else. " + SIMULATED)

    def my_attention(self, ctx: AuthContext) -> AttentionView:
        self.inv.require(ctx, "inventory.read")
        return self._attention(ctx, self.inv.view(ctx))

    def attention_acknowledge(self, ctx: AuthContext, notice_id: str) -> AttentionView:
        self.inv.require(ctx, "attention.acknowledge")
        view = self.inv.view(ctx)
        mine = next((i for i in self._attention(ctx, view).items if i.id == notice_id), None) \
            if valid_id(notice_id, "ntc") else None
        if mine is None:
            raise NotFound()                          # not yours, not open or not there: the same answer
        if not mine.acknowledged:
            self.store.append_event(view.tenant.id, "notice_acknowledged", subject=notice_id, actor=ctx.principal,
                                    at=self.inv.clock(), payload={})
        return self._attention(ctx, self.inv.view(ctx))
