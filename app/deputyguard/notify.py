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
SIMULATED = ("Simulated. DeputyGuard sends nothing: each route is a stand-in that records what would have been "
             "delivered and answers as a provider would.")
SAYS = (SIMULATED + " Accepted by a provider is not acknowledged by a person, and acknowledged is not done. A "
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
AUDIENCE_WORDS = {"technician": "IT", "security": "Security on call", "compliance": "Compliance", "legal": "Counsel"}
ROLE_AUDIENCE = {"technician": "technician", "security": "security", "compliance": "compliance", "legal": "legal"}
EVENTS = [
    {"event": "recurrence", "audience": "security", "urgency": "immediate", "acknowledge_within_minutes": 5,
     "then": "technician", "says": "Activity attributed to an asset after it was retired."},
    {"event": "preservation_restriction", "audience": "technician", "urgency": "high", "acknowledge_within_minutes": None,
     "then": None, "says": "A hold now restricts disposal of an asset. Counsel's own task stays in the console."},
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
                           "stay in the console."},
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


class Attempt(BaseModel):
    route: str                       # primary | fallback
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
    state: str                       # queued | accepted | failed | acknowledged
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
    priority: str
    text: str
    deadline: str | None
    channel_state: str
    acknowledged: bool
    can_acknowledge: bool
    destination: str | None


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
        state = {"primary": None, "fallback": None, "revision": 0, "tests": {}}
        for event in self.store.events(tenant_id):
            if event.kind == "routes_saved":
                state["primary"], state["fallback"] = event.payload["primary"], event.payload["fallback"]
                state["revision"] += 1
            elif event.kind == "route_tested":
                state["tests"][event.payload["fingerprint"]] = {
                    "state": event.payload["state"], "reason": event.payload.get("reason"), "at": iso(event.at)}
                state["revision"] += 1
        return state

    def _route_view(self, state: dict, which: str) -> RouteView | None:
        route = state[which]
        if route is None:
            return None
        last = state["tests"].get(_fingerprint(route))
        verified = bool(last and last["state"] == "accepted")
        return RouteView(
            **route, verified=verified, verified_at=last["at"] if verified else None, last_test=last,
            says=("Tested and in use." if verified else
                  "The last test failed, so this route is not used." if last else
                  "Not tested yet, so it is not used. Send a test first."))

    def _usable(self, state: dict, edition: str) -> list[tuple[str, dict]]:
        if not entitlements.includes(edition, "routes"):
            return []
        out = []
        for which in ("primary", "fallback"):
            route = state[which]
            last = state["tests"].get(_fingerprint(route)) if route else None
            if route and last and last["state"] == "accepted":
                out.append((which, route))
        return out

    def routes_get(self, ctx: AuthContext) -> RoutesView:
        self.inv.require(ctx, "inventory.read")
        view = self.inv.view(ctx)
        state = self._routes(view.tenant.id)
        included = entitlements.includes(view.tenant.edition, "routes")
        return RoutesView(
            workspace=self.ws._workspace(view), revision=state["revision"],
            primary=self._route_view(state, "primary"), fallback=self._route_view(state, "fallback"), in_app=True,
            services=sorted(REFS), events=EVENTS,
            can_change=ctx.allows("routes.manage") and included and not view.tenant.synthetic,
            plan_note=None if included else entitlements.FEATURE_SAYS["routes"], simulated=True,
            says=SIMULATED + " A route is used only after a test was accepted on it. The in-app queue holds "
                 "everything whatever is configured here.")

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

    def route_test(self, ctx: AuthContext, route: str) -> RoutesView:
        """Hand one fixed, nonsensitive message to the simulated destination, and record the answer."""
        self.inv.require(ctx, "routes.manage")
        if route not in ("primary", "fallback"):
            raise InvalidRequest("route must be primary or fallback.")
        target = self._routes(ctx.tenant_id)[route]
        if target is None:
            raise InvalidRequest(f"No {route} route is configured.")
        accepted, detail = self.sinks[target["service"]].deliver(target, TEST_TEXT)
        self.store.append_event(ctx.tenant_id, "route_tested", actor=ctx.principal, at=self.inv.clock(), payload={
            "route": route, "fingerprint": _fingerprint(target), "state": "accepted" if accepted else "failed",
            "reason": None if accepted else detail})
        return self.routes_get(ctx)

    # -- what is due, worked out from the records --

    def _due(self, view: View) -> list[dict]:
        from . import examinations, preservation

        tenant_id, now = view.tenant.id, view.now
        out: list[dict] = []

        def add(event: str, audience: str, subject: str, generation, stage: int, text: str, created: datetime,
                urgency: str, destination: str | None, assignee: str | None = None, deadline: str | None = None,
                posted: str | None = None, needs: str | None = None):
            # ``posted`` is what a route is handed, and what a reader without ``needs`` is shown: a notice never
            # carries more to a channel, or to another role, than that role could read in the console.
            out.append({"id": make_id("ntc", tenant_id, subject, str(generation), event, audience, str(stage)),
                        "event": event, "audience": audience, "assignee": assignee, "urgency": urgency,
                        "stage": stage, "text": text, "posted": posted or text, "needs": needs,
                        "destination": destination, "subject": subject,
                        "subject_generation": generation, "created_at": iso(created), "deadline": deadline})

        # A hold in force. One neutral notice per asset, whatever the number of matters; counsel's own per hold.
        for asset_id, holds in preservation.in_force(self.store, tenant_id, now).items():
            agent = view.p.agents.get(asset_id)
            name = (agent.display_name or agent.key) if agent else "an asset"
            started = min(h["at"] for h in holds)
            add("preservation_restriction", "technician", asset_id, iso(started), 0,
                f"Preservation required for {name}. Contact Legal. Nothing of it may be handed off for disposal. "
                f"Reference {preservation.reference(tenant_id, asset_id)}.", started, "high", f"/asset/{asset_id}")
            for hold in holds:
                waiting = [b for b in hold["bindings"] if b["state"] != "confirmed"]
                if waiting:
                    add("restricted_task", "legal", hold["id"], 1, 0,
                        "A restricted task is waiting for you. Open it in the console.", hold["at"],
                        "high" if any(b["escalated"] for b in waiting) else "normal", f"/matter/{hold['matter']}")

        # A retirement reopened by fresh activity: the responder at once, then the backup if nobody acknowledges.
        ctx = system_context(tenant_id)
        an = self.ws.analysis(view)
        acks = self._acks(tenant_id)
        for case in self.ws.retirements._rows(ctx, view, an):
            if case.decision != "reopened":
                continue
            when = next((parse_timestamp(m["at"]) for m in reversed(case.milestones)
                         if m["what"] == "reopened" and m["generation"] == case.generation), now)
            first = make_id("ntc", tenant_id, case.id, str(case.generation), "recurrence", "security", "0")
            add("recurrence", "security", case.id, case.generation, 0,
                f"{case.number} · Review required. Activity returned after retirement. Acknowledge and open the "
                "case.", when, "immediate", f"/retirement/{case.id}", deadline=iso(when + ACK_WINDOW))
            answered = acks.get(first)
            if (answered is None and now - when > ACK_WINDOW) or (answered and answered["at"] - when > ACK_WINDOW):
                add("recurrence", "technician", case.id, case.generation, 1,
                    f"{case.number} · Not acknowledged within {int(ACK_WINDOW.total_seconds() // 60)} minutes. "
                    "Activity returned after retirement. Acknowledge and open the case.", when + ACK_WINDOW,
                    "immediate", f"/retirement/{case.id}")

        # An exception case: the request, a reminder before it is due, and an escalation when it is overdue.
        for case in examinations.exceptions(self.store, tenant_id, now.date()).values():
            if case["state"] != "open":
                continue
            due = date.fromisoformat(case["due"])
            what = f"{case['number']}: {examinations.GAP_WORDS[case['gap']]} for decision {case['decision_ref']}"
            neutral = f"{case['number']} · Evidence is missing for a sampled decision. Open the case in the console."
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

        self._clock_notices(tenant_id, now, acks, add)
        return out

    def _clock_notices(self, tenant_id: str, now: datetime, acks: dict, add) -> None:
        """Clocks and applicability. Worked out from the records by the server: no assistant is in this path.

        A clock of a day or less, or one running on an unconfirmed fact, goes to the incident commander and the
        compliance duty officer at once. The others are the compliance officer's and step up at the internal
        target and when overdue. A notice is keyed to the calculation and the due time it was raised for, so a
        changed deadline is a new notice and the earlier one is kept, resolved. The times of day here are the
        legal due times; the five-minute window is the fixture's internal policy.
        """
        from . import clocks as clk, obligations as obl

        board = self.ws.clocks
        recorded = {(inc["id"], calc["number"]): calc["at"]
                    for inc in clk.incidents(self.store, tenant_id).values() for calc in inc["calculations"]}
        minutes = int(ACK_WINDOW.total_seconds() // 60)
        for row in board.rows(tenant_id, now):
            if row.status not in clk.OPEN or row.legal_due_utc is None:
                continue
            due, there = clk._moment(row.legal_due_utc), ZoneInfo(row.zone)        # noqa: SLF001
            when = (f"{due.astimezone(there).strftime('%H:%M %Z')} ({due.strftime('%H:%M')} UTC) on "
                    f"{due.astimezone(there).strftime('%a %d %b')}")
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
                    neutral = (f"{label} · An urgent alert was not acknowledged within {minutes} minutes. Find the "
                               "incident commander or the compliance duty officer now.")
                    add("short_clock", "technician", row.id, generation, 1, neutral, created + ACK_WINDOW,
                        "immediate", where, needs="incidents.read", posted=neutral)
                continue
            target = clk._moment(row.internal_target_utc)                          # noqa: SLF001
            stage, urgency, lead = ((2, "immediate", "Past the legal due time") if now > due else
                                    (1, "high", "The internal target has passed") if now >= target else
                                    (0, "normal", "Running"))
            add("deadline", "compliance", row.id, generation, stage,
                f"{label} · {row.obligation['title']}. {lead}: legal due {when}.", created, urgency, where,
                deadline=row.legal_due_utc, needs="incidents.read",
                posted=f"{label} · A deadline needs attention. Open Deadlines in the console.")
        for item in board.pending(tenant_id):
            if item["what"] == "unreviewed_calculation":
                add("calculation_review", "legal", item["incident"]["id"], item["calculation"], 0,
                    "A deadline calculation is waiting for your review. Open it in the console.",
                    parse_timestamp(item["at"]), "high", f"/incident/{item['incident']['id']}")
        for row in obl.routed(self.store, tenant_id):
            if row["state"] == "with_counsel":
                add("applicability_question", "legal", row["id"], row["revision"], 0,
                    "A question about whether a requirement reaches a system is waiting for you. Open Obligations "
                    "in the console.", row["decided_at"], "normal", "/obligations")
            else:
                official = (row.get("routed_official") or {}).get("name")
                add("applicability_dispute", "compliance", row["id"], row["revision"], 0,
                    f"A classification is disputed. It goes to {official or 'the responsible official'}, and neither "
                    "party to the dispute settles it. Open Obligations.", row["reviewed_at"], "high", "/obligations",
                    assignee=official, needs="compliance.read",
                    posted="A classification is disputed. Open Obligations in the console.")

    def _acks(self, tenant_id: str) -> dict[str, dict]:
        return {e.subject: {"by": e.actor, "at": e.at} for e in self.store.events(tenant_id, "notice_acknowledged")}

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
        usable = self._usable(self._routes(tenant_id), tenant.edition)
        recorded, attempts = self._log(tenant_id)
        now = self.inv.clock()
        for notice in self._due(view):
            if notice["id"] not in recorded:
                self.store.append_event(tenant_id, "notice_recorded", subject=notice["id"], actor="system", at=now,
                                        payload=notice)
            if notice["audience"] == "legal":
                continue                              # restricted: kept in the console, posted to no route
            made = attempts.get(notice["id"], [])
            if any(a["state"] == "accepted" for a in made):
                continue
            together = notice["urgency"] == "immediate"   # independent paths at once, not one after the other
            for which, route in usable:
                tried = [a for a in made if a["route"] == which]
                if len(tried) >= MAX_ATTEMPTS:
                    continue
                accepted, detail = self.sinks[route["service"]].deliver(route, notice["posted"])
                attempt = {"route": which, "service": route["service"], "state": "accepted" if accepted else "failed",
                           "reason": None if accepted else detail,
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
            return ROLE_AUDIENCE.get(ctx.role)
        # A sample sign-in has no membership role. It reads as the role its permissions describe.
        return ("legal" if ctx.allows("matters.read") else "compliance" if ctx.allows("compliance.read")
                else "technician")

    def _notices(self, ctx: AuthContext, view: View) -> list[NoticeView]:
        recorded, attempts = self._log(view.tenant.id)
        acks = self._acks(view.tenant.id)
        due = {n["id"]: n for n in self._due(view)}
        rows = []
        for notice_id, n in {**recorded, **due}.items():
            if n["audience"] == "legal" and not ctx.allows("matters.read"):
                continue                              # nobody else learns that a restricted task exists
            made = attempts.get(notice_id, [])
            accepted = next((a for a in made if a["state"] == "accepted"), None)
            ack = acks.get(notice_id)
            whole = not n.get("needs") or ctx.allows(n["needs"])     # may this reader open what it is about?
            rows.append(NoticeView(
                id=notice_id, event=n["event"], audience=n["audience"],
                assignee=n.get("assignee") if whole else None, urgency=n["urgency"], stage=n["stage"],
                text=n["text"] if whole else n.get("posted", n["text"]),
                destination=n["destination"] if whole else None,
                subject_generation=n["subject_generation"], created_at=n["created_at"],
                state=("acknowledged" if ack else "accepted" if accepted else "failed" if made else "queued"),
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
        deadlines = {d["id"]: d["deadline"] for d in self._due(view)}
        for n in self._notices(ctx, view):
            if n.resolved or n.audience != mine:
                continue
            accepted = next((a for a in n.attempts if a.state == "accepted"), None)
            channel = ("kept in this console" if n.audience == "legal" else
                       f"accepted by {accepted.service}" + (" (backup route)" if accepted.route == "fallback" else "")
                       if accepted else
                       "not delivered outside this console" if n.attempts else "in this console only")
            items.append(AttentionItem(
                id=n.id, event=n.event, priority=n.urgency, text=n.text,
                deadline=deadlines.get(n.id),
                channel_state=channel, acknowledged=n.acknowledged_by is not None,
                can_acknowledge=n.acknowledged_by is None and ctx.allows("attention.acknowledge"),
                destination=n.destination))
        order = {"immediate": 0, "high": 1, "normal": 2}
        items.sort(key=lambda i: (i.acknowledged, order.get(i.priority, 3), i.id))
        return AttentionView(
            workspace=self.ws._workspace(view), items=items,
            says="What is waiting for your role in this workspace. Acknowledging says you have seen it. It does "
                 "not do the work, and it changes nothing else.")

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
