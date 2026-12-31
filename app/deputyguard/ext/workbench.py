"""The workbench: who you are here, what needs you, and the one action for each item.

Package ``workbench`` of the next build (owner's review, WB-1 to WB-12). One read, ``GET /v1/me/workbench``, works
out for the caller everything the landing page shows: the rows of Needs you, Waiting on others and Watching, the
count the nav badge shows, the alerts strip, the role's panels and its quick actions. The console draws what it is
given, so the badge, the role line and the tab cannot disagree.

Nothing here reads a record of its own. Every figure comes from another part's read, taken under that part's own
permission and plan checks (``people.Service._read``): what the caller may not open is never fetched, so it is
never counted, listed or hinted at. A role that may not read incidents gets no legal date; only counsel reads a
matter, so only counsel's rows name one; everyone else sees a hold as a neutral sentence and a routing reference.

One row stands for one object and one ask. Notices about the same thing are folded into it. A row names one actor
(a person once somebody is assigned, a role until then), one action and a date, or says that no date is set. A
legal deadline is stated once on the page: in the alerts strip while it is close, in the Deadlines panel otherwise.

Nothing is written, sent or changed by this module.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any
from urllib.parse import parse_qsl
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from ..authz import ROLE_TITLES, AuthContext
from ..domain import iso, parse_timestamp
from ..opkit import Operation, Setting
from .setup import coverage_says

NAME = "workbench"
GRANTS: dict[str, frozenset[str]] = {}
SETTINGS: tuple[Setting, ...] = ()

# Roles that read and are assigned nothing: their first tab is "To read", and no row is worded as theirs to do.
READ_ONLY = frozenset({"auditor", "board", "viewer"})
ORDER_RULE = ("One list, in this order: a legal due time, then anything a hold touches, then consequence, then the "
              "nearer date, then the oldest.")
# A running legal date this close is an alert for everyone who may see it. Later ones are listed in the Deadlines
# panel, so that each date is stated in one place.
ALERT_WINDOW = timedelta(days=7)
RANK = {"high": 0, "medium": 1, "low": 2}
SCREEN = re.compile(r"^/[a-z]+(?:/[a-z]+)?(?:/[a-z]+_[0-9a-f]{20})?$")
OBJECT_SCREEN = re.compile(r"^/([a-z]+)/([a-z]+_[0-9a-f]{20})$")
# What a notice is about, so that it folds into the row for the same thing instead of standing beside it.
NOTICE_ASK = {"deadline": "incident_notice", "short_clock": "incident_notice", "missing_evidence": "exception",
              "restricted_task": "hold_custodians", "applicability_question": "applicability",
              "applicability_dispute": "applicability", "recurrence": "recurrence", "calculation_review": "calculation",
              # The everyday notices: each is about a row that is already there.
              "review_due": "review_due", "request_waiting": "case", "access_changed": "case", "quarantine_review": "case",
              "source_stale": "refresh"}
STEP_KIND = {"accept": "Ownership", "owner": "Ownership", "tier": "Proposed", "evidence": "Proposed", "more": "Proposed",
             "deputy": "Ownership", "approve": "Approval", "golive": "Approved", "review": "Review due",
             "not_allowed": "Not allowed", "rules": "Rule sets"}
GAP_ASK = {"vendor_revision": "Chase the vendor score revision", "notice_reference": "Chase the notice reference",
           "input_record": "Chase the input record", "model_version": "Chase the model version",
           "reviewer_record": "Chase the approver's record"}
GAP_WORDS = {"vendor_revision": "the vendor score's revision", "notice_reference": "the notice reference",
             "input_record": "the input record", "model_version": "the model version",
             "reviewer_record": "the approver's record"}
# A reader's own step on a case: the control that records it, and what its button says.
DESK = {"access_request": ("decide", "Decide the request"), "access_draft": ("submit", "Send for approval"),
        "release_plan": ("release-decide", "Decide on the release plan"), "draft_case": ("confirm", "Confirm the plan"),
        "overdue_review": ("extend", "Move the check-back date"), "case_changed": ("case-watch", "Decide on what is new"),
        "retirement_plan": ("approve", "Decide on the plan"), "retirement_sign": ("sign", "Read and sign"),
        "disposal_clearance": ("clear", "Read the list and decide"), "disposal_sign": ("sign", "Compare and sign"),
        "hold_question": ("hold-questions", "Answer the question")}
# What a button says where the step is somebody else's: it opens the thing and promises nothing more.
READS = re.compile(r"^(Open|See|Read)\b")
OPENS = {"exception": "case", "incident": "incident", "matter": "matter", "quarantine": "case", "retirement": "case",
         "destruction": "case", "requests": "request", "applicability": "rule sets", "asset": "record", "product": "application",
         "applications": "list", "evidence": "evidence", "person": "record", "decision": "decision"}
SAMPLE_READ_ONLY = "This sample is read-only. Create a workspace of your own to do this."

# The owner's table, "Target workbench by role": the panels a role is given, in order. A panel is drawn only from
# reads the caller holds, and never headlines somebody else's task.
MODULES = {
    "compliance": ("deadlines", "assessment", "examinations", "exceptions"),
    "legal": ("matters", "deadlines", "rule_sets"),
    "technician": ("sources", "unowned", "exit_plans", "leaving"),
    "security": ("containment", "operation_rules", "access_changes"),
    "owner": ("my_systems", "upcoming_reviews"),
    "risk": ("exceptions", "accepted_risks"),
    "reviewer": ("requests_waiting", "approvals_given"),
    "auditor": ("examinations", "audit_rooms", "evidence_gaps"),
    "board": ("brief", "trend"),
    "records": ("retention", "copies_outside"),
    "privacy": ("deadlines", "retention", "copies_outside"),
    "steward": ("retention", "copies_outside"),
    "viewer": ("sources", "unowned"),
}
# Quick actions: (label, where it is done today, the permission the action itself needs or None for a read).
# Only actions that work today are listed. A "#" names the control on that screen, so that a button lands on what it
# says (QUE-4). An action done on one object at a time lands on the first that waits for it: see ONE_OF.
ONE_OF = {
    "exception": (("exception", "exception", "/reports/reviews"), "No exception case is waiting for your decision."),
    "request": (("requests", "case", "/requests"), "No request is waiting for your decision."),
    "question": (("asset", "case", "/matters"), "IT has asked no question that is still open."),
    "calculation": (("incident", "calculation", "/deadlines"), "No deadline calculation is waiting for a check."),
    "disposal": (("destruction", "case", "/requests"), "No disposal list is waiting for your decision."),
}
# Two controls that stand on one card share the row that leads to it.
BESIDE = {"refuse-risk": "accept-risk"}
QUICK = {
    "compliance": (("Assess a system", "/obligations?show=not_assessed#assess-form", "applicability.decide"),
                   ("Open an examination", "/reports/reviews#open-exam", "compliance.manage"),
                   ("Record an incident", "/deadlines#incident-report-form", "incidents.manage"),
                   ("Ask for evidence", "/assurance/evidence#ask-form", "compliance.manage")),
    "legal": (("Place a hold", "/matters?for=hold#choose-one", "matters.manage"),
              ("Switch on a rule set", "/obligations#activate-form", "obligations.approve"),
              ("Check a deadline calculation", "calculation#review-row", "clocks.review"),
              ("Answer IT's question", "question#hold-questions", "hold_questions.answer")),
    "technician": (("Propose an agent", "/propose#lp-name", "agents.propose"), ("Import a list", "/add", "inventory.import"),
                   ("Name an owner", "/inventory/assets?for=owner#choose-one", "ownership.assign"),
                   ("Start a retirement", "/inventory/contracts?for=retirement#choose-one", "retirement.manage")),
    "security": (("Take a system out of service", "/inventory/assets?for=quarantine#choose-one", "quarantine.manage"),
                 ("Record an incident", "/deadlines#incident-report-form", "incidents.manage"),
                 ("Add a rule about one operation", "/rules#rule-form", "operation_rules.manage")),
    "owner": (("Answer what is asked of me", "/mine", "ownership.answer"), ("Propose an agent", "/propose#lp-name", "agents.propose"),
              ("Open my systems", "/mine", None),
              ("Read the one-page brief", "/brief", None)),
    "risk": (("Accept a risk", "exception#accept-risk", "risk.accept"), ("Refuse a risk", "exception#refuse-risk", "risk.accept"),
             ("Read the exception cases", "/reports/reviews", None), ("Read the evidence of testing", "/assurance", None)),
    "reviewer": (("Approve a request", "request#decide", "requests.decide"), ("Refuse a request", "request#decide", "requests.decide"),
                 ("Ask for more on a request", "request#decide", "requests.decide"), ("Read the inventory", "/inventory", None)),
    "auditor": (("Freeze a sample", "examination#freeze", "audit.sample"), ("Open a decision trace", "/reports/reviews", None),
                ("Read the workspace log", "/log", "log.read")),
    "board": (("Print the brief", "/brief", None), ("Compare with earlier periods", "/trend", None),
              ("Read the words used here", "/words", None)),
    "records": (("Decide on a disposal list", "disposal#clear", "destruction.review"),
                ("Record retention", "/retention?for=records#choose-one", "records.manage"), ("Read the disposition log", "/retention", None)),
    "privacy": (("Record an incident", "/deadlines#incident-report-form", "incidents.manage"),
                ("Record retention", "/retention?for=records#choose-one", "records.manage"), ("Read the one-page brief", "/brief", None)),
    "steward": (("Record retention", "/retention?for=records#choose-one", "records.manage"), ("Read the inventory", "/inventory", None),
                ("Read the one-page brief", "/brief", None)),
    "viewer": (("Read the inventory", "/inventory", None), ("Read the one-page brief", "/brief", None),
               ("See what changed", "/inventory/changes", None)),
}


class Space(BaseModel):
    id: str
    label: str
    synthetic: bool


class Workbench(BaseModel):
    workspace: Space
    as_of: str
    person: dict                 # { key, name, says }
    role: str
    role_title: str
    read_only: bool
    needs_you: int               # the number of rows in the first tab: the nav badge shows this and nothing else
    tabs: list[dict]             # [{ key: needs | others | watching, label, count }]
    order_rule: str
    alerts: list[dict]
    rows: list[dict]
    no_date: int                 # rows with no date set, each flagged so that somebody sets one
    modules: list[dict]
    quick_actions: list[dict]
    next_step: dict | None       # the one step of a new or empty workspace
    says: str


def _plural(n: int, noun: str, many: str | None = None) -> str:
    return f"{n} {noun if n == 1 else many or noun + 's'}"


def _path(console: str | None) -> str | None:
    """A console link as a screen path, or None where it is not one this console serves."""
    if not isinstance(console, str):
        return None
    path = console[2:] if console.startswith("/#/") else console
    return path if SCREEN.match(path) else None


def _stamp(value: str | None) -> float:
    if not value:
        return float("inf")
    try:
        return parse_timestamp(value if "T" in value else f"{value}T23:59:59Z").timestamp()
    except (ValueError, TypeError):
        return float("inf")


WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
DATED = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?")


def _date_words(value: str | None) -> str:
    """"Mon 11 Jan 2027", and "Wed 30 Dec 2026, 09:30" where a time is given. The one way a date is written here.
    A timestamp is worded as it stands: a local one in its own zone, and nothing is moved to another."""
    found = DATED.match(value or "")
    if not found:
        return value or ""
    year, month, day = int(found.group(1)), int(found.group(2)), int(found.group(3))
    try:
        weekday = WEEKDAYS[date(year, month, day).weekday()]
    except ValueError:
        return value or ""
    clock = f", {found.group(4)}:{found.group(5)}" if found.group(4) else ""
    return f"{weekday} {day} {MONTHS[month - 1]} {year}{clock}"


BASIS = {"evidence": " (the date comes from a source)", "set": " (a member set the date)"}


def _due_says(row: dict, clocks: dict, now, zone: str | None) -> str:
    """The one line a row says about its date. A legal deadline is stated once on the page, so a row whose deadline
    stands in the alerts strip or in the Deadlines panel points there and does not repeat the time. A role that may
    not open the clock itself gets the same moment in the workspace's own zone."""
    if not row["due"]:
        return "No date set"
    if row["legal"]:
        if row["due_shown_in"] == "alert":
            return "Legal deadline, in the alert above"
        if row["due_shown_in"] == "panel":
            return "Legal deadline, in the Deadlines panel"
        clock = clocks.get(row["deadline"])
        if clock and clock.get("legal_due_local"):
            zone = str(clock.get("zone") or "UTC").replace("_", " ")
            return f"Legal deadline {_date_words(clock['legal_due_local'])}, {zone} time"
        if zone and "T" in row["due"]:
            there = parse_timestamp(row["due"]).astimezone(ZoneInfo(zone)).isoformat()
            return f"Legal deadline {_date_words(there)}, {zone.replace('_', ' ')} time"
        return f"Legal deadline {_date_words(row['due'])}{' UTC' if 'T' in row['due'] else ''}"
    passed = ", passed" if _stamp(row["due"]) < now.timestamp() else ""
    return f"Due {_date_words(row['due'][:10])}{passed}{BASIS.get(row.get('due_basis'), '')}"


def _order(row: dict) -> tuple:
    legal = 0 if row["legal"] and row["due"] else 1
    return (legal, _stamp(row["due"]) if legal == 0 else 0, 0 if row["held"] else 1, RANK.get(row["consequence"], 1),
            _stamp(row["due"]), _stamp(row["since"]))


def _first_sentence(text: str, limit: int = 110) -> tuple[str, str]:
    """A notice's first sentence as the ask, and the rest as the reason."""
    text = " ".join(str(text or "").split())
    cut = re.search(r"(?<=[.?!])\s", text)
    head, rest = (text[:cut.start()], text[cut.end():]) if cut else (text, "")
    if len(head) > limit:
        head, rest = head[:limit - 1].rstrip() + "…", text
    return head.rstrip("."), rest


class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace
        self.inv = workspace.inv

    def _read(self, name: str, ctx: AuthContext, **arguments):
        return self.ws.ext("people")._read(name, ctx, **arguments)

    # -- who --

    def _role_actor(self, tenant_id: str, role: str) -> dict:
        title = ROLE_TITLES.get(role, role)
        held = bool(self.ws.ext("people")._holders(tenant_id, role))
        return {"key": None, "role": role, "person": False,
                "says": f"{title} role" if held else f"{title} role, which nobody holds here"}

    @staticmethod
    def _person_actor(name: str, role: str | None = None) -> dict:
        return {"key": None, "role": role, "person": True, "says": name}

    # -- the read --

    def workbench_get(self, ctx: AuthContext) -> Workbench:
        tenant = self.inv.view(ctx).tenant
        people, base = self.ws.ext("people"), self.ws.ext("base")
        role = people._role(ctx) or "viewer"
        me = base.person(tenant.id, ctx.principal, viewer=ctx.principal)
        read_only = role in READ_ONLY
        now = self.inv.clock()
        seen = _Gather(self, ctx, tenant, role, me, read_only, now)
        rows, alerts = seen.rows(), seen.alerts
        # A row somebody took over or put off says so before anything is counted (casework).
        self.ws.ext("casework").overlay(ctx, tenant, rows, now)
        for row in rows:
            row["tab"] = "watching" if row.pop("watch") else "needs" if row["mine"] else "others"
        rows.sort(key=_order)
        modules = [m for m in (seen.module(key) for key in MODULES.get(role, MODULES["viewer"])) if m is not None]
        # Where each legal date is stated. The alert comes first; then the Deadlines panel; then the row itself.
        in_panel = {line["deadline"] for m in modules if m["key"] == "deadlines" for line in m["lines"]}
        in_alert = {a["deadline"] for a in alerts if a["kind"] == "legal_deadline"}
        clocks = {**getattr(seen, "asked_clocks", {}), **{c["id"]: c for c in getattr(seen, "running", [])}}
        zone = base.setting(tenant.id, "time_zone") or base._sample_zone(tenant)
        for row in rows:
            row["due_shown_in"] = ("alert" if row["deadline"] in in_alert else "panel" if row["deadline"] in in_panel
                                   else "row")
            row["due_says"] = _due_says(row, clocks, now, zone)
        counts = {tab: sum(1 for row in rows if row["tab"] == tab) for tab in ("needs", "others", "watching")}
        first = next((row for row in rows if row["id"] == "workspace:first-list:first_list"), None)
        return Workbench(
            workspace=Space(id=tenant.id, label=tenant.label, synthetic=tenant.synthetic), as_of=iso(now),
            person={"key": me.key, "name": me.name, "says": me.says}, role=role,
            role_title=ROLE_TITLES.get(role, "Sample reader"), read_only=read_only, needs_you=counts["needs"],
            tabs=[{"key": "needs", "label": "To read" if read_only else "Needs you", "count": counts["needs"]},
                  {"key": "others", "label": "Waiting on others", "count": counts["others"]},
                  {"key": "watching", "label": "Watching", "count": counts["watching"]}],
            order_rule=ORDER_RULE, alerts=alerts, rows=rows, no_date=sum(1 for row in rows if row["no_date"]),
            modules=modules, quick_actions=self._quick(ctx, tenant, role, seen),
            next_step={"ask": first["ask"], "why": first["why"], "action": first["action"]} if first else None,
            says="Worked out from what your role may read. A row is one object and one ask; notices about the same "
                 "thing are folded into it. Marking a notice as seen does not do the work.")

    def own_rows(self, ctx: AuthContext) -> list[dict]:
        """The rows of one member, as their workbench lists them. Read by the records laid over a row (casework)."""
        tenant, role = self.inv.view(ctx).tenant, self.ws.ext("people")._role(ctx) or "viewer"
        me, now = self.ws.ext("base").person(tenant.id, ctx.principal, viewer=ctx.principal), self.inv.clock()
        rows = _Gather(self, ctx, tenant, role, me, role in READ_ONLY, now).rows()
        self.ws.ext("casework").overlay(ctx, tenant, rows, now)
        return rows

    def _quick(self, ctx: AuthContext, tenant, role: str, seen: "_Gather") -> list[dict]:
        out = []
        for label, href, needs in QUICK.get(role, QUICK["viewer"]):
            # A read is offered to whoever holds it. Anything that records is never offered in a read-only sample.
            reads = needs is None or needs.endswith(".read")
            allowed = (needs is None or ctx.allows(needs)) and (reads or not tenant.synthetic)
            why = None if allowed else SAMPLE_READ_ONLY if tenant.synthetic else "Your role here does not do this."
            path, _, control = href.partition("#")
            path, _, extra = path.partition("?")
            query = dict([extra.split("=")]) if extra else {}
            if path == "examination":                   # a sample is drawn from one examination: the first on the list
                exams = (seen.read("exams_list") or {}).get("exams", []) if allowed else []
                path = f"/exam/{exams[0]['id']}" if exams else "/reports/reviews"
                allowed, why = bool(exams), why if exams or not allowed else "No examination is open to draw a sample from."
            elif path in ONE_OF and not allowed:
                path = ONE_OF[path][0][2]
            elif path in ONE_OF:                        # done on one object: the first that waits for it, or none
                kind, none = ONE_OF[path]
                row = next((r for r in seen.folded if r["mine"] and r["object"]["type"] == kind[0]
                            and r["ask_key"] == kind[1] and (r["action"]["query"] or {}).get("at") == BESIDE.get(control, control)), None)
                allowed, path, why = row is not None, row["href"] if row else kind[2], None if row else none
            out.append({"key": re.sub(r"[^a-z]+", "-", label.lower()).strip("-"), "label": label, "href": path,
                        "query": {**query, "at": control} if control and allowed else None, "allowed": allowed, "why_not": why})
        return out


class _Gather:
    """One pass over what the caller may read. Kept for one answer and then dropped."""

    def __init__(self, service: Service, ctx: AuthContext, tenant, role: str, me, read_only: bool, now) -> None:
        self.s, self.ctx, self.tenant, self.role, self.me, self.read_only, self.now = service, ctx, tenant, role, me, read_only, now
        self.items: list[dict] = []
        self.alerts: list[dict] = []
        self._cache: dict[str, Any] = {}
        self.clocks_alerted: set[str] = set()
        self.attested: set[str] = set()     # systems whose owner signs in and has a review waiting
        self.asked_clocks: dict[str, dict] = {}
        self.folded: list[dict] = []

    # -- reading, once each --

    def read(self, name: str, **arguments):
        key = name + repr(sorted(arguments.items()))
        if key not in self._cache:
            self._cache[key] = self.s._read(name, self.ctx, **arguments)
        return self._cache[key]

    # -- building rows --

    def role_actor(self, role: str) -> dict:
        return self.s._role_actor(self.tenant.id, role)

    def is_me(self, name: str | None) -> bool:
        mine = (self.me.name or "").strip().casefold()
        return bool(mine) and (name or "").strip().casefold() in (mine, (self.me.says or "").strip().casefold())

    def add(self, *, kind: str, key: str, obj: dict, ask_key: str, ask: str, why: str, actor: dict, mine: bool | None = None,
            due: str | None = None, legal: bool = False, deadline: str | None = None, held: bool = False,
            consequence: str = "medium", since: str | None = None, href: str | None = None, action: str = "Open",
            query: dict | None = None, weight: int = 5, notice: dict | None = None, watch: bool = False,
            finding: str | None = None, due_basis: str | None = None) -> None:
        if mine is None:
            mine = actor.get("role") == self.role and not actor.get("person")
        self.items.append({
            "kind": kind, "key": key, "object": obj, "ask_key": ask_key, "ask": ask, "why": why, "actor": actor,
            "mine": bool(mine) and not watch, "due": due, "legal": legal, "deadline": deadline, "held": held,
            "consequence": consequence if consequence in RANK else "medium", "since": since, "href": href,
            "action": action, "query": query, "weight": weight, "notice": notice, "watch": watch, "finding": finding,
            "due_basis": due_basis})

    def rows(self) -> list[dict]:
        if self.role == "board":                    # the brief and nothing else: nothing is gathered for it
            return []
        self.asked()
        self.findings()
        self.cases()
        self.incidents()
        self.examinations()
        self.matters()
        self.evidence_owed()
        self.exceptions()
        self.applicability()
        self.own_systems()
        self.lifecycle()
        self.setup()
        self.restrictions()
        self.notices()
        self.folded = self.fold()
        return self.folded

    def fold(self) -> list[dict]:
        groups: dict[tuple, list[dict]] = {}
        for item in self.items:
            groups.setdefault((item["object"]["type"], item["object"]["id"], item["ask_key"]), []).append(item)
        out = []
        for (kind, ident, ask_key), found in groups.items():
            lead = max(found, key=lambda item: item["weight"])
            notices = [item["notice"] for item in found if item["notice"]]
            due = lead["due"] or next((item["due"] for item in found if item["due"]), None)
            href = lead["href"] or next((item["href"] for item in found if item["href"]), None) or "/today"
            since = min((item["since"] for item in found if item["since"]), default=None)
            # A notice tells this role of something. It does not make somebody else's step theirs.
            asks = [item for item in found if not item["notice"]]
            mine = any(item["mine"] for item in (found if self.read_only or not asks else asks))
            label, query = lead["action"], lead["query"]
            if not mine and not READS.match(label):     # somebody else's step: the button opens it and offers no task
                label = f"Open the {OPENS[kind]}" if kind in OPENS else "Open"
                query = {k: v for k, v in (query or {}).items() if k not in ("at", "task")} or None
            out.append({
                "ask_key": ask_key, "id": f"{kind}:{ident}:{ask_key}", "kind": lead["kind"], "key": lead["key"], "object": lead["object"],
                "ask": lead["ask"], "why": lead["why"], "actor": lead["actor"],
                "mine": mine, "watch": all(item["watch"] for item in found),
                "due": due, "no_date": due is None, "due_basis": lead["due_basis"],
                "legal": any(item["legal"] for item in found),
                "deadline": next((item["deadline"] for item in found if item["deadline"]), None),
                "held": any(item["held"] for item in found),
                "consequence": min((item["consequence"] for item in found), key=lambda c: RANK[c]),
                "since": since, "href": href, "action": {"label": label, "href": href, "query": query},
                "notices": notices, "folded": len(found), "finding": lead["finding"]})
        return out

    def at(self, control: str) -> dict:
        """The control an action lands on. A sample draws no control, so there it lands on the panel that says whose
        step it is and why nothing can be recorded."""
        return {"at": "next-step" if self.tenant.synthetic else control}

    # -- what is asked of the person this sign-in is, whatever their role (casework) --

    def asked(self) -> None:
        page = self.read("me_asked") or {}
        self.asked_items = page.get("items", [])
        if not self.asked_items:
            return
        me = self._person(page.get("person") or self.me.says, self.role)
        gives = {}
        for a in self.asked_items:
            if a["type"] == "notice":
                self.asked_clocks[a["clock_id"]] = {"legal_due_local": a["due_local"], "zone": a["zone"]}
                gives.setdefault(a["case_id"], a)          # one row for each incident: its first date
            elif a["type"] == "evidence" and not a["answered"]:
                asset = a["asset"] or {}
                self.add(kind="Evidence", key="more", obj={"type": "evidence", "id": f"{a['kind']}:{asset.get('id') or 'workspace'}",
                                                           "label": asset.get("name") or "Oversight"},
                         ask_key="supply", ask=f"Say where it is kept: {a['title']}", why=a["why"], actor=me, mine=True,
                         due=a["due"], consequence="high" if a["overdue"] else "medium", href="/mine", action="Answer",
                         query={"at": a["id"]}, weight=9)
            elif a["type"] == "exception" and not a["answered"]:
                self.add(kind="Exception case", key="more", obj={"type": "exception", "id": a["case_id"], "label": a["number"]},
                         ask_key="exception_answer", ask=f"Say whether you can supply it: {a['title']}", why=a["why"], actor=me,
                         mine=True, due=a["due"], consequence="high" if a["overdue"] else "medium", href="/mine",
                         action="Answer", query={"at": a["id"]}, weight=9)
        for case_id, a in gives.items():
            self.add(kind="Incident", key="work", obj={"type": "incident", "id": case_id, "label": a["number"]},
                     ask_key="incident_notice", ask="Send the incident notice and record that it went",
                     why=f"{a['title']}. {a['why']}", actor=me, mine=True, due=a["due"], legal=True, deadline=a["clock_id"],
                     consequence="high", href="/mine", action="Record that it went", query={"at": a["id"]}, weight=9)

    # -- what the connected sources raise (inventory.read) --

    def findings(self) -> None:
        page = self.read("findings_list")
        if not page:
            return
        summary = page["summary"]
        held = self.held_assets()
        found = self.s.ws.ext("lifecycle").waiting_items(self.ctx)

        def finding(f: dict, key: str, actor: dict | None = None, mine: bool | None = None, weight: int = 5) -> None:
            subject = f["subject"]
            decider = f.get("decider") or {}
            if decider.get("named") and decider.get("role") is None:            # a person somebody chose is named
                actor, mine = self._person(decider["says"]), self.is_me(decider["says"])
            elif actor is None:
                actor = self.role_actor(decider.get("role") or "technician")
            link = next((_path(a.get("console")) for a in f.get("next_actions", []) if _path(a.get("console"))), None)
            item = found.pop(subject.get("id"), None) if f["rule"] == "unreviewed_ai" else None
            if item is not None:                    # something found: its one step is an outcome (LIF-5)
                self.found_item(item, "unreviewed_ai" if key == "decide" else key, f)
                return
            label = next((a.get("label") for a in f.get("next_actions", []) if _path(a.get("console"))), "Open")
            self.add(kind="Decision" if key == "decide" else "Found at the first import" if key == "baseline" else
                     "Waiting on acceptance" if key == "acceptance" else "Waiting on a decision",
                     key=key, obj={"type": subject["type"], "id": subject.get("id") or f["id"], "label": subject.get("name") or "A system"},
                     ask_key=f["rule"] if key == "decide" else key, ask=f["title"],
                     why=f.get("consequence_says") or f["detail"], actor=actor, mine=mine, due=f.get("due"),
                     due_basis=f.get("due_basis"), consequence=f["consequence"], since=f.get("first_seen"), href=link,
                     action=f.get("action") or label, weight=weight, finding=f["id"],
                     query={"task": f["id"]} if link and link.startswith("/asset/") and re.fullmatch(r"fnd_[0-9a-f]{20}", f["id"])
                     else {"at": "product-review"} if link and link.startswith("/product/")
                     else {"at": "offboarding-here"} if link and link.startswith("/owners/") else None,
                     held=subject["type"] == "asset" and subject.get("id") in held)

        for f in page["needs_decision"]:
            finding(f, "decide")
        for f in (page.get("baseline_review") or {}).get("findings", []):
            finding(f, "baseline")
        for f in page["awaiting_acceptance"]:
            finding(f, "acceptance", actor={"key": None, "role": "owner", "person": False,
                                             "says": "The proposed owner, whose answer is recorded on the system's record"},
                    mine=False)
        for f in page["awaiting_review"]:
            finding(f, "review", actor=self.role_actor("reviewer"))

        for item in found.values():                 # found with no finding of its own, such as a key a list never gave
            self.found_item(item, "unreviewed_ai", None)

        for t in page.get("source_tasks") or []:
            self.add(kind="Source", key="sources", obj={"type": "source", "id": t["title"], "label": t["title"]},
                     ask_key="read", ask=t["title"], why="A read did not finish. What it read before is kept with its own "
                     "date, and nothing is treated as gone.", actor=self.role_actor("technician"), since=t.get("since"),
                     href="/sources", action="Open sources")
        # Where the owner signs in, the review is theirs: IT sees that it waits on them (LIF-6).
        attested = self.attested = {s["asset"]["id"] for s in self.steps() if s["key"] == "review" and s["role"] is None}
        for d in page.get("reviews_due") or []:
            asset = d["asset"]
            self.add(kind="Review due", key="due", obj={"type": "asset", "id": asset.get("id") or d["console"], "label": asset.get("name") or "A system"},
                     ask_key="review_due", ask=f"Review {asset.get('name') or 'a system'}: its review date has passed",
                     why="Ask the accountable owner whether it is still needed, then keep it with a new date or plan its "
                         "retirement. Nothing is changed, paused or released when a date passes.",
                     actor=self.role_actor("technician"), due=d["next_review"], since=d["next_review"],
                     href=_path(d["console"]), action="Open the record", held=asset.get("id") in held,
                     mine=False if asset.get("id") in attested else None)

        # A new or empty workspace has one next step, not one row per source that has sent nothing (WB-12).
        waiting = page.get("waiting_for_evidence") or []
        empty = summary.get("last_import_at") is None and not page["needs_decision"] and not page.get("baseline_review")
        self.empty = empty
        if empty:
            can = self.ctx.allows("inventory.import") and not self.tenant.synthetic
            if self.role == "technician":
                self.add(kind="Setting up", key="setup", obj={"type": "workspace", "id": "first-list", "label": self.tenant.label},
                         ask_key="first_list", ask="Add your first list",
                         why=("Nothing has been brought in yet, so there is nothing to decide. A list of computers, "
                              "applications, systems or staff is enough to start." if can else
                              "Nothing has been received for this sample, and a sample is read-only. A preview reads a "
                              "file in this browser and stores nothing."),
                         actor=self.role_actor("technician"), consequence="medium",
                         href="/add" if can else "/preview", action="Add a list" if can else "Preview a list")
            return
        stale = [w for w in waiting if w["status"] != "not_connected"]
        if stale:
            names = [w["boundary"] for w in stale]
            self.add(kind="Source", key="evidence", obj={"type": "sources", "id": "out-of-date", "label": "Sources"},
                     ask_key="refresh",
                     ask=f"Bring {names[0]} up to date" if len(names) == 1 else f"Bring {len(names)} sources up to date",
                     why=f"Out of date or incomplete: {', '.join(names[:4])}{f' and {len(names) - 4} more' if len(names) > 4 else ''}. "
                         "A source that is out of date cannot show a change.",
                     actor=self.role_actor("technician"), since=min((w["last_success_at"] for w in stale if w["last_success_at"]), default=None),
                     href="/sources", action="Open sources")
        for w in waiting:
            if w["status"] == "not_connected":
                self.add(kind="Not covered", key="evidence", obj={"type": "boundary", "id": w["boundary"], "label": w["boundary"]},
                         ask_key="not_connected", ask=f"{w['boundary']}: no source is connected",
                         why=w["detail"] or "Nothing here says what it holds. That is not the same as nothing being there.",
                         actor={"key": None, "role": None, "person": False, "says": w.get("owner") or "Nobody named"},
                         mine=False, consequence="low", href="/sources", action="See sources", watch=True)

    @staticmethod
    def _person(name: str, role: str | None = None) -> dict:
        return Service._person_actor(name, role)

    # -- cases and requests (inventory.read) --

    def cases(self) -> None:
        page = self.read("findings_list")
        if not page:
            return
        held = self.held_assets()
        security = "security" if self.s.ws.ext("people")._holders(self.tenant.id, "security") else "technician"
        notes = (("access_requests", "requests", "Access request", None, "Open the request"),
                 ("quarantines", "quarantine", "Out of service", security, "Open the case"),
                 ("destructions", "destruction", "Disposal", "technician", "Open the case"),
                 ("retirements", "retirement", "Retirement", "technician", "Open the case"))
        for field, key, kind, whose, label in notes:
            for n in page.get(field) or []:
                path = _path(n.get("console"))
                found = OBJECT_SCREEN.match(path or "")
                actor_role = whose or ("reviewer" if n.get("state") == "in_review" else "technician")
                state = n.get("state") or ""
                level = "high" if state in ("in_place_without_approval", "still_in_place_after_expiry", "broader_than_approved",
                                            "contradicted", "collateral_impact", "overdue") else "medium"
                asset = n.get("asset") or {}
                self.add(kind=kind, key=key, obj={"type": found.group(1) if found else key, "id": found.group(2) if found else n.get("id") or n["title"],
                                                  "label": n.get("number") or asset.get("name") or kind},
                         ask_key="case", ask=n["title"], why=n.get("next_step") or n.get("detail") or kind,
                         actor=self.role_actor(actor_role), consequence=level, href=path, action=label, weight=3,
                         held=bool(asset.get("id") and asset["id"] in held))
        # The reader's own next step on a case or a request stands for the general note about the same case.
        desk = self.read("cases_desk")
        for w in (desk or {}).get("waiting", []):
            path = _path(w.get("href"))
            found = OBJECT_SCREEN.match(path or "")
            self.add(kind="Case", key="more", obj={"type": found.group(1) if found else "case", "id": found.group(2) if found else w["title"],
                                                   "label": w.get("number") or w["title"]},
                     ask_key="case", ask=w["title"], why=w.get("detail") or "Your next step on this case.",
                     actor=self._person(self.me.says, self.role), mine=not self.read_only, since=w.get("since"), href=path,
                     action=DESK.get(w["kind"], (None, w.get("action") or "Open"))[1], weight=6,
                     query=self.at(DESK[w["kind"]][0]) if w["kind"] in DESK else None)

    # -- incidents and their legal dates (incidents.read) --

    def incidents(self) -> None:
        page = self.read("deadlines_list")
        if not page:
            return
        running = [c for c in page["clocks"] if c["status"] in ("running", "overdue") and c.get("legal_due_utc")]
        self.running = running
        by_incident: dict[str, list[dict]] = {}
        for clock in sorted(running, key=lambda c: c["legal_due_utc"]):
            due = parse_timestamp(clock["legal_due_utc"])
            hours = int((due - self.now).total_seconds() // 3600)
            if due - self.now <= ALERT_WINDOW:
                incident = clock.get("incident")
                named = (clock.get("owner") or {}).get("name")
                self.alerts.append({
                    "kind": "legal_deadline", "label": "Legal deadline", "deadline": clock["id"],
                    "text": clock["obligation"]["title"],
                    "object": {"type": "incident", "id": incident["id"], "label": incident["number"]} if incident
                    else {"type": "deadline", "id": clock["id"], "label": clock["obligation"]["title"]},
                    "href": f"/incident/{incident['id']}" if incident else "/deadlines", "reference": None,
                    "due_utc": clock["legal_due_utc"], "due_local": clock["legal_due_local"], "zone": clock.get("zone"),
                    "hours_left": hours, "tone": "high" if hours < 24 else "medium",
                    "who": named, "notices": []})
                self.clocks_alerted.add(clock["id"])
            if clock.get("incident"):
                by_incident.setdefault(clock["incident"]["id"], []).append(clock)
        for incident_id, clocks in by_incident.items():
            first = clocks[0]
            detail = self.read("incident_get", incident_id=incident_id) or {}
            sender = (detail.get("next") or {}).get("sender")
            number = first["incident"]["number"]
            newest = (detail.get("calculations") or [None])[-1]
            if newest and newest["review"] is None:
                can = bool((detail.get("can") or {}).get("review")) and newest["by"] != self.ctx.principal
                self.add(kind="Incident", key="work", obj={"type": "incident", "id": incident_id, "label": number},
                         ask_key="calculation", ask=f"Check how the dates of {number} were worked out",
                         why=f"Calculation {newest['number']} has not been confirmed by a second person. The dates stand "
                             "meanwhile.", actor=self.role_actor("legal"), mine=can or None, due=first["legal_due_utc"],
                         legal=True, deadline=first["id"], consequence="high", since=newest["at"],
                         href=f"/incident/{incident_id}", action="Check the calculation", query=self.at("review-row"), weight=8)
            if sender:
                actor, mine = self._person(sender), self.is_me(sender)
                ask, action, control = "Send the incident notice and record that it went", "Record that it went", "notice-receipt"
                why = (f"{first['obligation']['title']}, to {first.get('recipient') or 'a recipient not recorded'}. "
                       "DeputyGuard sends nothing: the sender does, and records the reference.")
            else:
                actor, mine = self.role_actor("compliance"), None
                ask, action, control = "Name who sends the incident notice", "Name sender", "notice-plan"
                why = (f"{first['obligation']['title']}, to {first.get('recipient') or 'a recipient not recorded'}. "
                       "Nobody is named to send it, and DeputyGuard sends nothing.")
            self.add(kind="Incident", key="work", obj={"type": "incident", "id": incident_id, "label": number},
                     ask_key="incident_notice", ask=ask, why=why, actor=actor, mine=mine, due=first["legal_due_utc"],
                     legal=True, deadline=first["id"], consequence="high", since=(first.get("trigger") or {}).get("at_utc"),
                     href=f"/incident/{incident_id}", action=action,
                     # A role that only reads is drawn no form, so it lands on the panel that says whose step it is.
                     query={"at": "next-step"} if self.read_only else self.at(control),
                     weight=10 if not sender or detail.get("can", {}).get("receipt") else 8)

    # -- examinations: gaps and documents (compliance.read) --

    def examinations(self) -> None:
        if self.role == "legal":
            return
        page = self.read("exams_list")
        for exam in (page or {}).get("exams", [])[:3]:
            gaps = self.read("evidence_gaps", exam_id=exam["id"])
            for d in (gaps or {}).get("decisions", []):
                if d["supported"] or d.get("exception"):
                    continue
                assigned = (d.get("assigned") or {}).get("name") if isinstance(d.get("assigned"), dict) else None
                who = assigned or d.get("responsible")
                missing = " and ".join(GAP_WORDS.get(m, m.replace("_", " ")) for m in d.get("missing", [])) or "its support"
                self.add(kind="Evidence gap", key="named" if who else "work",
                         obj={"type": "decision", "id": d["id"], "label": d["ref"]}, ask_key="gap",
                         ask=f"Get {missing} for decision {d['ref']}",
                         why=f"{exam['ref']}: the sampled decision is missing {missing}, and no exception case is open. "
                             f"{d.get('next_step') or ''}".strip(),
                         actor=self._person(who) if who else self.role_actor("compliance"), mine=self.is_me(who) if who else None,
                         due=(d.get("assigned") or {}).get("due") if isinstance(d.get("assigned"), dict) else None,
                         since=exam.get("opened_at"), href=f"/decision/{d['id']}", action="Open the decision")
            requests = self.read("evidence_requests_list", exam_id=exam["id"])
            for r in (requests or {}).get("items", []):
                if r["status"] == "produced":
                    continue
                who = (r.get("assignee") or {}).get("name")
                self.add(kind="Document", key="named" if who else "work",
                         obj={"type": "document", "id": r["id"], "label": r["scope"]}, ask_key="document",
                         ask=f"Hand over: {r['scope']}",
                         why=f"Asked for under {exam['ref']}. It is {r['status'].replace('_', ' ')} and has not been handed over.",
                         actor=self._person(who) if who else self.role_actor("compliance"), mine=self.is_me(who) if who else None,
                         due=r.get("due"), since=exam.get("opened_at"), href=f"/exam/{exam['id']}", action="Open the examination")

    # -- counsel's holds (matters.read: counsel alone) --

    def matters(self) -> None:
        page = self.read("matters_list")
        for m in (page or {}).get("matters", []):
            holds = [h for h in m["holds"] if h["state"] == "in_force"]
            bindings = [b for h in holds for b in h["bindings"]]
            untold = [b for b in bindings if b["state"] == "not_sent"]
            open_ = [b for b in bindings if b["state"] != "confirmed"]
            if not holds or (bindings and not open_):
                continue
            total = _plural(len(bindings), "custodian")
            if not bindings:
                # A hold is not changed once it is placed: a second one names them, and both stand.
                ask, why, action = f"Name the custodians of the hold on {m['number']}", \
                    "No custodian is named, so nothing can be told or confirmed. A second hold on the same systems names " \
                    "them.", "Name custodians"
                control = "place-hold"
            elif untold:
                ask, action = f"Tell the custodians of the hold on {m['number']}", "Tell custodians"
                control = self.notices_of(holds, "not_sent")
                why = (f"{len(untold)} of {total} not told. Until a custodian is told, nothing asks them to keep what the "
                       "hold covers. DeputyGuard sends nothing: copy each notice, send it and record that you did.")
            else:
                ask, action = f"Get the hold on {m['number']} confirmed by each custodian's own system", "Open the matter"
                control = self.notices_of(holds)
                why = (f"{len(open_)} of {total} not confirmed by their own system. A custodian's word is entered by a "
                       "person and is not a confirmation.")
            self.add(kind="Hold", key="work", obj={"type": "matter", "id": m["id"], "label": m["number"]},
                     ask_key="hold_custodians", ask=ask, why=f"{m['title']}. {why}", actor=self.role_actor("legal"), held=True,
                     consequence="high", since=min((h["placed_at"] for h in holds if h.get("placed_at")), default=None),
                     href=f"/matter/{m['id']}", action=action, query=self.at(control), weight=8)

    @staticmethod
    def notices_of(holds: list[dict], state: str | None = None) -> str:
        """The notices of the first hold with a custodian still to tell or to hear from."""
        hold = next(h for h in holds if any(b["state"] == state if state else b["state"] != "confirmed" for b in h["bindings"]))
        return f"hold-notices-{hold['id'].split('_')[1][:12]}"

    # -- evidence of testing and oversight (compliance.read) --

    def evidence_owed(self) -> None:
        if self.role != "compliance":
            return
        page = self.read("assurance_evidence_list")
        owed = (page or {}).get("owed", [])
        nobody = [o for o in owed if o["state"] == "not_on_record"]
        if nobody:
            self.add(kind="Evidence", key="more", obj={"type": "evidence", "id": "testing-and-oversight", "label": "Testing and oversight"},
                     ask_key="assign", ask=f"Assign {_plural(len(nobody), 'evidence request')}",
                     why="Evidence of testing or oversight that is not on record, and nobody has been asked for any of it.",
                     actor=self.role_actor("compliance"), href="/assurance/evidence", action="Assign", query={"at": "assign-owed"})
        for o in owed:
            if o["state"] == "asked" and o.get("cannot") and not o.get("case"):
                asset = o.get("asset") or {}
                self.add(kind="Evidence", key="more",
                         obj={"type": "evidence", "id": f"{o['kind']}:{asset.get('id') or 'workspace'}", "label": asset.get("name") or "Oversight"},
                         ask_key="chase", ask=f"{o['kind_says']}{' for ' + asset['name'] if asset.get('name') else ''} cannot be supplied",
                         why=f"{o['cannot']['by_says']} said why: {o['cannot']['reason']}. An exception case puts the gap to the "
                             "risk owner.", actor=self.role_actor("compliance"), due=o.get("due"),
                         consequence="high", href="/assurance/evidence", action="Open an exception case", query={"at": o["at"]})
            elif o["state"] == "asked" and o.get("overdue") and not o.get("case"):
                asset = o.get("asset") or {}
                self.add(kind="Evidence", key="more",
                         obj={"type": "evidence", "id": f"{o['kind']}:{asset.get('id') or 'workspace'}", "label": asset.get("name") or "Oversight"},
                         ask_key="chase", ask=f"Chase {o['kind_says'].lower()}{' for ' + asset['name'] if asset.get('name') else ''}",
                         why=f"Asked of {o.get('who') or 'a person no longer on the roster'}, and overdue.",
                         actor=self.role_actor("compliance"), due=o.get("due"), consequence="high", href="/assurance/evidence",
                         action="Remind", query={"at": o["at"]})

    # -- exception cases (compliance.read) --

    def exceptions(self) -> None:
        page = self.read("exceptions_list")
        self.exception_cases = (page or {}).get("cases", [])
        for c in self.exception_cases:
            can = c.get("can") or {}
            owner = (c.get("owner") or {}).get("name")
            obj = {"type": "exception", "id": c["id"], "label": c["number"]}
            base = f"{c['about']['text']}: {c['gap_says']}." if c.get("exam") else f"{c['gap_says'][0].upper()}{c['gap_says'][1:]}."
            decides = bool(can.get("accept_risk")) if not self.tenant.synthetic else self.role == "risk"
            href = f"/exception/{c['id']}"
            if can.get("retest"):
                self.add(kind="Retest", key="more", obj=obj, ask_key="exception", ask=f"Retest {c['number']}",
                         why=f"{base} {('To stay closed: ' + c['criteria']) if c.get('criteria') else 'Closed, with nothing recorded about what keeps it closed.'}",
                         actor=self._person(self.me.says, self.role), mine=True, due=c.get("retest_due"), href=href,
                         action="Record the retest", weight=7, query=self.at("retest-form"))
            elif c["state"] != "open":
                continue
            elif self.role == "risk":
                self.add(kind="Exception case", key="more", obj=obj, ask_key="exception", ask=f"Accept or refuse the risk on {c['number']}",
                         why=f"{base} An accepted risk is a decision until a date, never a passed test.",
                         actor=self.role_actor("risk"), mine=False if c.get("refused") else None, due=c.get("due"), since=c.get("opened_at"),
                         href=href, action="Accept or refuse" if decides else "Open the case", weight=7,
                         consequence="high" if c.get("overdue") else "medium", query=self.at("accept-risk") if decides else None)
            elif self.role == "compliance" and c.get("evidence_on_record"):
                self.add(kind="Exception case", key="more", obj=obj, ask_key="exception", ask=f"Close {c['number']}",
                         why=f"{base} What was missing is on record now.", actor=self.role_actor("compliance"), due=c.get("due"),
                         since=c.get("opened_at"), href=href, action="Close the case", weight=7, query=self.at("close-exception"))
            elif self.role == "compliance" and c.get("evidence") and not c.get("refused") and c["decider"]["named"]:
                self.add(kind="Exception case", key="more", obj=obj, ask_key="exception", ask=f"{c['number']} is with the risk owner",
                         why=f"{base} The risk owner accepts the risk until a date or refuses it.", actor=self.role_actor("risk"),
                         due=c.get("due"), since=c.get("opened_at"), href=href, action="Open the case", weight=7)
            elif self.role == "compliance":
                # The compliance officer chases; the person asked supplies. Both are said, so the row has one actor.
                self.add(kind="Exception case", key="more", obj=obj, ask_key="exception",
                         ask=f"Get what {c['number']} is missing: the risk was refused" if c.get("refused") else
                         GAP_ASK.get(c["gap"], f"Chase what {c['number']} is missing"),
                         why=f"{base} {'Asked of ' + owner if owner else 'Nobody is asked'}"
                             f"{'. Meanwhile: ' + c['interim_protection'] if c.get('interim_protection') else ''}.",
                         actor=self.role_actor("compliance"), due=c.get("due"), since=c.get("opened_at"), href=href,
                         action="Record the answer" if c.get("refused") else "Remind", weight=7,
                         consequence="high" if c.get("overdue") else "medium",
                         query=self.at("case-answer" if c.get("refused") else "remind-owner"))
            else:
                self.add(kind="Exception case", key="named", obj=obj, ask_key="exception",
                         ask=f"Supply what {c['number']} is missing", why=base,
                         actor=self._person(owner) if owner else self.role_actor("compliance"),
                         mine=False, due=c.get("due"), since=c.get("opened_at"), href=href,
                         action="Open the case", weight=7, consequence="high" if c.get("overdue") else "medium")

    # -- rule-set questions sent to counsel (compliance.read) --

    def applicability(self) -> None:
        page = self.read("obligations_list")
        self.obligations = page
        if self.role not in ("legal", "compliance"):
            return
        rows = (page or {}).get("applicability") or []
        # The second check goes to counsel, or to the compliance officer where counsel decided or nobody is counsel.
        # Nobody checks their own decision. What is not assessed yet is the Assessment panel's, not a row for each.
        check = [r for r in rows if r.get("state") == "decided"]
        mine = [r for r in check if r.get("decided_by") != self.ctx.principal]
        if self.role == "compliance":
            counsel = {m.key for m in self.s.ws.ext("people")._holders(self.tenant.id, "legal")}
            mine = [r for r in mine if not counsel - {r.get("decided_by")}]
        if check:
            told = mine or check
            self.add(kind="Rule sets", key="more", obj={"type": "applicability", "id": "second-check", "label": "Rule sets"},
                     ask_key="second_check", ask=f"Second-check {_plural(len(told), 'rule-set decision')}",
                     why="A second person reads each decision and its basis. The person who decided never makes the check.",
                     actor=self.role_actor(self.role if mine else "legal"), mine=bool(mine), href="/obligations",
                     action="Check" if mine else "Open rule sets",
                     query={"show": "decided", "at": "second-check-form"} if mine else {"show": "decided"})
        for row in (page or {}).get("applicability") or []:
            if row.get("state") != "with_counsel":
                continue
            asset = row.get("asset") or {}
            self.add(kind="Rule-set question", key="work", obj={"type": "asset", "id": asset.get("id") or row["id"], "label": asset.get("name") or "A system"},
                     ask_key="applicability", ask=f"Answer whether a rule set reaches {asset.get('name') or 'this system'}",
                     why="The compliance officer sent the question to counsel. Until it is answered the system counts as "
                         "not assessed against that rule set.",
                     actor=self.role_actor("legal"), since=row.get("decided_at") or row.get("at"), href="/obligations",
                     action="Answer" if self.role == "legal" else "Open rule sets", weight=7,
                     query={"show": "with_counsel", "at": "assess-form"} if self.role == "legal" else {"show": "with_counsel"})

    # -- the lifecycle: what is proposed, waits for approval, goes live or is due for review (inventory.read) --

    def found_item(self, item: dict, ask_key: str, f: dict | None) -> None:
        self.add(kind="Found by a source", key="triage", obj={"type": item["type"], "id": item["id"], "label": item["name"]},
                 ask_key=ask_key, ask=f"Decide what {item['name']} is", weight=9,
                 why=f"{item['source'] or 'A source'} found it: {item['says']}. Add it to the list, or say it is not AI, "
                     "a duplicate or not allowed.",
                 actor=self.role_actor("technician"), consequence=f["consequence"] if f else "medium",
                 since=item["since"], href=_path(item["console"]), action="Triage it",
                 query={"at": "lc-triage", **({"part": "overview"} if item["type"] == "asset" else {})},
                 finding=f["id"] if f else None)

    def steps(self) -> list[dict]:
        if "steps" not in self._cache:
            self._cache["steps"] = self.s.ws.ext("lifecycle").queue(self.ctx)
        return self._cache["steps"]

    def lifecycle(self) -> None:
        if not self.ctx.allows("inventory.read"):
            return
        for step in self.steps():
            if step["key"] == "triage":
                continue                            # drawn above, with the finding it settles
            person, own = step["person"], step["person"] is not None and step["role"] is None
            actor = self._person("You" if own and person["member"] == self.ctx.principal else person["name"], None) if own \
                else self.role_actor(step["role"])
            mine = person["member"] == self.ctx.principal if own else None
            # One row per system and ask: an acceptance and a review fold into the row other parts draw for the same thing.
            ask_key = {"accept": "acceptance", "review": "review_due", "owner": "owner_missing"}.get(step["key"], step["key"])
            self.add(kind=STEP_KIND[step["key"]], key="lifecycle",
                     obj={"type": "asset", "id": step["asset"]["id"], "label": step["asset"]["name"]}, ask_key=ask_key,
                     ask=step["ask"], why=step["why"], actor=actor, mine=mine, due=step["due"], due_basis="set" if step["due"] else None,
                     consequence=step["consequence"], since=step["since"], href=step["href"].split("?")[0], action=step["action"],
                     query={"at": step["at"], "part": "overview"} if step["at"] else
                     dict(parse_qsl(step["href"].partition("?")[2])) or None, weight=9)

    # -- what is asked of the person signed in (inventory.read) --

    def own_systems(self) -> None:
        page = self.read("my_systems")
        self.my_systems = page
        if not page or not page.get("person"):
            return
        me = self._person(page["person"].get("display_name") or self.me.says, self.role)
        for n, a in enumerate(page.get("asks", [])):
            asset = a.get("asset") or {}
            self.add(kind="Ownership", key="more", obj={"type": "asset", "id": asset.get("id") or a.get("id") or a["text"], "label": asset.get("name") or "A system"},
                     ask_key="acceptance", ask=a["text"],
                     why=f"Asked by {a.get('asked_by') or 'the IT operator'}. Your answer is recorded as your own.",
                     actor=me, mine=True, since=a.get("asked_at"), href="/mine", action="Answer", weight=8,
                     query={"at": f"ask-{n}"})
        for system in page.get("systems", []):
            asset = system.get("asset") or {}
            for w in system.get("work", []):
                self.add(kind="Exit plan", key="more", obj={"type": "asset", "id": asset.get("id") or w["text"], "label": asset.get("name") or "A system"},
                         ask_key=f"work:{w.get('id') or w['text'][:40]}", ask=w["text"],
                         why=f"Given to you on {asset.get('name') or 'a system'}.", actor=me, mine=True, due=w.get("due"),
                         consequence="high" if w.get("overdue") else "medium", since=(w.get("assigned") or {}).get("at"),
                         href=_path(system.get("console")) or "/mine", action="Open the exit plan", weight=7)

    # -- setting up (inventory.read) --

    def setup(self) -> None:
        page = self.read("setup_summary")
        self.setup_page = page
        if getattr(self, "empty", False):          # a new workspace has one next step, and this is not it
            return
        apps = (page or {}).get("ai_apps_without_owner") or []
        if apps:
            names = ", ".join(a["name"] for a in apps[:4]) + (f" and {len(apps) - 4} more" if len(apps) > 4 else "")
            self.add(kind="Owner missing", key="more", obj={"type": "applications", "id": "without-owner", "label": "AI apps"},
                     ask_key="name_owner", ask=f"Name an owner for {_plural(len(apps), 'AI app')}",
                     why=f"{names}. Until somebody is named, nobody decides whether each app is approved.",
                     actor=self.role_actor("technician"), mine=bool(page.get("can_assign")) or None if self.role == "technician" else False,
                     href="/inventory/applications", action="Name an owner", query={"at": "app-owner-card"})
        org = self.read("organisation_get")
        if org and org.get("asked") and self.role == "technician":
            self.add(kind="Setting up", key="more", obj={"type": "workspace", "id": "organisation", "label": self.tenant.label},
                     ask_key="organisation", ask="Say what kind of organisation this is",
                     why="Asked once. It picks the words used here, the example rule set pointed at and the sample to look at.",
                     actor=self.role_actor("technician"), consequence="low", href="/add", action="Answer", query={"at": "org-kind-ask"})

    # -- holds and restrictions: the alerts strip (inventory.read) --

    def held_assets(self) -> set[str]:
        return {a["object"]["id"] for a in self.restricted() if a["kind"] == "legal_hold"}

    def restricted(self) -> list[dict]:
        if "restricted" not in self._cache:
            found = []
            agents = (self.read("agents_list", limit=200) or {}).get("agents", [])
            for agent in agents[:60]:
                c = self.read("disposition_constraints", asset_id=agent["id"])
                if not c or not c.get("blocked"):
                    continue
                hold = any(r["code"] == "preservation_required" for r in c["reasons"])
                found.append({
                    "kind": "legal_hold" if hold else "restriction", "label": "Legal hold" if hold else "Disposal restricted",
                    "deadline": None, "object": {"type": "asset", "id": agent["id"], "label": agent.get("display_name") or agent["key"]},
                    "text": " ".join(r["text"] for r in c["reasons"]) + " Nothing of it may be handed off for disposal. "
                            "Taking it out of service is not affected.",
                    "href": f"/asset/{agent['id']}", "reference": next((r["reference"] for r in c["reasons"] if r.get("reference")), None),
                    "due_utc": None, "due_local": None, "zone": None, "hours_left": None, "tone": "hold" if hold else "medium",
                    "who": None, "notices": []})
            self._cache["restricted"] = found
        return self._cache["restricted"]

    def restrictions(self) -> None:
        # Holds first, then other restrictions, then legal dates: each once.
        self.alerts[:0] = sorted(self.restricted(), key=lambda a: a["kind"] != "legal_hold")

    # -- notices routed to the reader's role (inventory.read) --

    def notices(self) -> None:
        page = self.read("my_attention")
        for n in (page or {}).get("items", []):
            state = {"id": n["id"], "seen": bool(n["acknowledged"]), "seen_by": n.get("seen_by"), "seen_at": n.get("seen_at"),
                     "can_mark": bool(n.get("can_acknowledge")) and not n["acknowledged"],
                     "state_words": n.get("state_words") or ("Seen" if n["acknowledged"] else "Not yet marked as seen"),
                     "priority": n["priority"]}
            path = _path(n.get("destination"))
            found = OBJECT_SCREEN.match(path or "")
            if n["event"] == "preservation_restriction" and found:
                alert = next((a for a in self.alerts if a["object"]["id"] == found.group(2)), None)
                if alert is not None:                     # the hold is said once, in the strip
                    alert["notices"].append(state)
                    continue
            ask_key = NOTICE_ASK.get(n["event"], f"notice:{n['event']}")
            obj = None
            if n["event"] == "source_stale":
                # One row asks for every source that is out of date: a notice about one of them is folded into it.
                obj = next((item["object"] for item in self.items if item["ask_key"] == ask_key), None)
            elif found:
                obj = {"type": found.group(1), "id": found.group(2), "label": n.get("kind_words") or "Notice"}
            else:
                # A notice that names no screen of its own is matched to the one open row of its kind that it names.
                near = [item for item in self.items if item["ask_key"] == ask_key and item["object"]["label"] in n["text"]]
                if len(near) == 1:
                    obj = near[0]["object"]
            same = [item for item in self.items if obj and item["ask_key"] == ask_key
                    and (item["object"]["type"], item["object"]["id"]) == (obj["type"], obj["id"])]
            if not obj:
                obj = {"type": "notice", "id": n["id"], "label": n.get("kind_words") or "Notice"}
            if same:
                obj = same[0]["object"]
            ask, rest = _first_sentence(n["text"])
            actor = ({"key": None, "role": self.role, "person": False, "says": f"{ROLE_TITLES.get(self.role, 'This role')}, to read"}
                     if self.read_only else self.role_actor(self.role))
            self.add(kind=n.get("kind_words") or "Notice", key="role", obj=obj, ask_key=ask_key, ask=ask,
                     why=rest or "A notice routed to your role.", actor=actor,
                     # A review that waits on its owner is not IT's to do because IT was told of it.
                     mine=not (ask_key == "review_due" and obj["id"] in self.attested), due=n.get("deadline"),
                     legal=bool(n.get("deadline")) and n["event"] in ("deadline", "short_clock"),
                     consequence="medium" if n["priority"] == "normal" else "high", href=path or "/today", action="Open",
                     weight=1, notice=state)

    # -- the role's panels --

    def module(self, key: str) -> dict | None:
        build = getattr(self, f"m_{key}", None)
        made = build() if build else None
        if made is None:
            return None
        title, lines, empty, see_all = made[:4]
        bar = made[4] if len(made) > 4 else None
        shown = [{"text": line[0], "detail": line[1] if len(line) > 1 else None, "href": line[2] if len(line) > 2 else None,
                  "query": line[3].get("query") if len(line) > 3 else None,
                  "deadline": line[3].get("deadline") if len(line) > 3 else None,
                  "due_utc": line[3].get("due_utc") if len(line) > 3 else None,
                  "due_local": line[3].get("due_local") if len(line) > 3 else None,
                  "zone": line[3].get("zone") if len(line) > 3 else None} for line in lines[:5]]
        return {"key": key, "title": title, "lines": shown, "more": max(0, len(lines) - 5),
                "empty": None if shown else empty, "bar": bar, "see_all": {"label": see_all[0], "href": see_all[1]}}

    def m_deadlines(self):
        page = self.read("deadlines_list")
        if page is None:
            return None
        later = [c for c in sorted((c for c in page["clocks"] if c["status"] in ("running", "overdue") and c.get("legal_due_utc")),
                                   key=lambda c: c["legal_due_utc"]) if c["id"] not in self.clocks_alerted]
        lines = []
        for c in later:
            days = int((parse_timestamp(c["legal_due_utc"]) - self.now).total_seconds() // 86400)
            number = (c.get("incident") or {}).get("number")
            lines.append((f"{c['obligation']['title']}{' · ' + number if number else ''}", f"in {_plural(days, 'day')}",
                          f"/incident/{c['incident']['id']}" if c.get("incident") else "/deadlines",
                          {"deadline": c["id"], "due_utc": c["legal_due_utc"], "due_local": c["legal_due_local"], "zone": c.get("zone")}))
        empty = ("No other date is running. The one that is close is in the alert above." if self.clocks_alerted
                 else "No legal date is running in this workspace.")
        return "Deadlines", lines, empty, ("See all deadlines", "/deadlines")

    def m_assessment(self):
        page = self.read("coverage_summary")
        counted = (page or {}).get("assessed")
        if not counted:
            return "Assessment", [], "No rule set is switched on, so no system has been assessed against one.", ("See rule sets", "/obligations")
        bar = {"figure": counted["assessed"], "of": counted["of"],
               "label": f"{counted['assessed']} of {_plural(counted['of'], 'system')} assessed against a rule set"}
        states = counted.get("states") or {}
        at = lambda show: {"query": {"show": show, "at": "second-check-form" if show == "decided" else "assess-form"}}  # noqa: E731
        lines = [(f"{counted['not_assessed']} not assessed", None, "/obligations", at("not_assessed"))]
        if states.get("with_counsel"):
            lines.append((f"{states['with_counsel']} with counsel", None, "/obligations", at("with_counsel")))
        if states.get("decided"):
            lines.append((f"{states['decided']} decided, waiting for a second check", None, "/obligations", at("decided")))
        return "Assessment", lines, None, ("See all", "/obligations"), bar

    def m_examinations(self):
        page = self.read("exams_list")
        if page is None:
            return None
        lines = []
        for exam in page["exams"][:5]:
            gaps = self.read("evidence_gaps", exam_id=exam["id"]) if exam.get("sample_id") else None
            lines.append((f"{exam['ref']} · {gaps['supported']} of {gaps['sampled']}" if gaps and gaps.get("sampled") else f"{exam['ref']} · no sample frozen",
                          "support on record" if gaps and gaps.get("sampled") else exam["title"], f"/exam/{exam['id']}"))
        return "Examinations and samples", lines, "No examination is open.", ("See all examinations", "/reports/reviews")

    def m_exceptions(self):
        if self.read("exceptions_list") is None:
            return None
        cases = getattr(self, "exception_cases", [])
        lines = [(f"{c['number']} · {c['state'].replace('_', ' ')}", f"due {_date_words(c['due'])}" if c.get("due") else "no date set",
                  f"/exception/{c['id']}", {"deadline": None, "due_utc": c.get("due"), "due_local": None, "zone": None})
                 for c in sorted(cases, key=lambda c: (c["state"] != "open", c.get("due") or "9999"))]
        return "Exception cases", lines, "No exception case is open.", ("See all exception cases", "/reports/reviews")

    def m_accepted_risks(self):
        if self.read("exceptions_list") is None:
            return None
        cases = [c for c in getattr(self, "exception_cases", []) if c.get("accepted_until")]
        lines = [(f"{c['number']} · accepted until {_date_words(c['accepted_until'])}", c.get("accepted_by_says") or None, f"/exception/{c['id']}")
                 for c in sorted(cases, key=lambda c: c["accepted_until"])]
        return "Accepted risks by expiry date", lines, "No risk is accepted at present.", ("See all exception cases", "/reports/reviews")

    def m_matters(self):
        page = self.read("matters_list")
        if page is None:
            return None
        lines = []
        for m in page["matters"]:
            holds = [h for h in m["holds"] if h["state"] == "in_force"]
            lines.append((f"{m['number']} · {m['title']}", f"{_plural(len(holds), 'hold')} in force", f"/matter/{m['id']}"))
        return "Matters and holds", lines, "No matter is open.", ("See all matters", "/matters")

    def m_rule_sets(self):
        page = getattr(self, "obligations", None) or self.read("obligations_list")
        if page is None:
            return None
        rows = page.get("applicability") or []
        waiting = [r for r in rows if r.get("state") in ("with_counsel", "decided")]
        lines = [(f"{(r.get('asset') or {}).get('name') or 'A system'}",
                  "sent to counsel" if r["state"] == "with_counsel" else "decided, waiting for a second check", "/obligations")
                 for r in sorted(waiting, key=lambda r: r["state"] != "with_counsel")]
        return "Rule sets awaiting a check", lines, "No rule-set decision is waiting for a check.", ("See rule sets", "/obligations")

    def m_sources(self):
        page = getattr(self, "setup_page", None) or self.read("setup_summary")
        counted = (page or {}).get("sources")
        if not counted:
            return None
        lines = [(name, "out of date", "/sources") for name in counted.get("not_current", [])]
        lines += [(name, "not connected", "/sources") for name in counted.get("not_connected", [])]
        bar = {"figure": counted["connected"], "of": counted["expected"],
               "label": coverage_says(counted["expected"], counted["connected"], counted["current"])}
        return "Sources and imports", lines, "Every expected source is connected and up to date." if counted["expected"] else "Add a list and its source is shown here.", ("See all sources", "/sources"), bar

    def m_unowned(self):
        agents = (self.read("agents_list", limit=200) or {}).get("agents")
        if agents is None:
            return None

        def answering(a: dict) -> bool:
            said = a.get("answers") or {"name": (a.get("owners") or {}).get("business"), "state": "named"}
            return bool(said.get("name")) and said.get("state") not in ("departed", "not_on_roster")

        lines = [(a.get("display_name") or a["key"], "nobody named as accountable owner", f"/asset/{a['id']}")
                 for a in agents if not answering(a)]
        counted = ((getattr(self, "setup_page", None) or {}).get("coverage") or {}).get("reviewed")
        if counted and counted.get("not_reviewed"):
            lines.append((f"{_plural(counted['not_reviewed'], 'system')} not reviewed", f"of {counted['of']}", "/inventory/assets"))
        return "Without an owner or a review", lines, "Every system names an accountable owner and has been reviewed." if agents else "No system is in the inventory yet.", ("See the inventory", "/inventory/assets")

    def m_exit_plans(self):
        page = self.read("contracts_list")
        if page is None:
            return None
        t = page["totals"]
        bar = {"figure": t["complete"], "of": t["assets"], "label": f"{t['complete']} of {_plural(t['assets'], 'system')} not retired with a complete exit plan"}
        lines = []
        if t.get("missing"):
            lines.append((f"{t['missing']} with no exit plan", None, "/inventory/contracts"))
        if t.get("incomplete"):
            lines.append((f"{t['incomplete']} incomplete", None, "/inventory/contracts"))
        if t.get("needs_refresh"):
            lines.append((f"{t['needs_refresh']} to look at again", None, "/inventory/contracts"))
        return "Exit plans", lines, "Every system has a complete exit plan." if t["assets"] else "No system is in the inventory yet.", ("See all exit plans", "/inventory/contracts"), bar

    def m_leaving(self):
        page = self.read("owners_list")
        if page is None:
            return None
        leaving = [o for o in page["owners"] if o.get("departing") or o.get("status") in ("leaving", "departed")]
        lines = [(o["display_name"] or "Unnamed", f"{'left' if o.get('status') == 'departed' else 'leaves'} {_date_words(o.get('end_date')) or 'on a date not recorded'} · "
                  f"{_plural(o.get('owned_assets') or 0, 'system')}", f"/owners/{o['id']}") for o in sorted(leaving, key=lambda o: o.get("end_date") or "9999")]
        return "People leaving", lines, "Nobody named on a system is recorded as leaving.", ("See everyone named on a system", "/inventory/owners")

    def m_containment(self):
        page = self.read("quarantines_list")
        if page is None:
            return None
        lines = [(f"{c.get('number') or 'Case'} · {(c.get('asset') or {}).get('name') or 'a system'}", str(c.get("state_says") or c.get("state") or "").replace("_", " "),
                  f"/quarantine/{c['id']}") for c in page["cases"] if c.get("state") not in ("closed", "released")]
        return "Containment", lines, "No out-of-service case is open.", ("See all cases", "/requests")

    def m_operation_rules(self):
        page = self.read("operation_rules")
        if page is None:
            return None
        lines = [(f"{v.get('says') or 'A rule is broken'}", None, "/rules") for v in page.get("violations", [])]
        lines += [(r.get("says") or f"No system may {r.get('operation')} {r.get('resource')}", None, "/rules") for r in page.get("rules", [])]
        return "Operation rules", lines, "No rule about one operation is set.", ("See operation rules", "/rules")

    def m_access_changes(self):
        page = self.read("changes_list")
        if page is None:
            return None
        lines = [(c["text"], str(c["at"])[:10], "/inventory/changes") for c in page["changes"] if c.get("material")]
        return "Material access changes", lines, "No source has reported a material change in access.", ("See what changed", "/inventory/changes")

    def m_my_systems(self):
        page = getattr(self, "my_systems", None) or self.read("my_systems")
        if page is None:
            return None
        lines = [((s.get("asset") or {}).get("name") or "A system", f"{_plural(len(s.get('work', [])), 'item')} given to you",
                  _path(s.get("console")) or "/mine") for s in page.get("systems", [])]
        empty = "No system names you yet." if page.get("person") else (page.get("note") or "Nothing is addressed to you yet.")
        return "My systems", lines, empty, ("Open my systems", "/mine")

    def m_upcoming_reviews(self):
        page = getattr(self, "my_systems", None) or self.read("my_systems")
        if page is None:
            return None
        due = [s for s in page.get("systems", []) if s.get("next_review")]
        lines = [((s.get("asset") or {}).get("name") or "A system", f"review by {_date_words(s['next_review'])}", _path(s.get("console")) or "/mine")
                 for s in sorted(due, key=lambda s: s["next_review"])]
        return "Upcoming reviews", lines, "No review date is recorded on a system that names you.", ("Open my systems", "/mine")

    def m_requests_waiting(self):
        page = self.read("findings_list")
        if page is None:
            return None
        lines = [(n["title"], None, _path(n.get("console")) or "/requests") for n in page.get("access_requests", []) if n.get("state") == "in_review"]
        return "Requests awaiting me", lines, "No request is waiting for a decision.", ("See all requests", "/requests")

    def m_approvals_given(self):
        desk = self.read("cases_desk")
        if desk is None:
            return None
        lines = [(g.get("title") or "An approval", g.get("lapses_says") or (f"lapses {g['lapses']}" if g.get("lapses") else None),
                  _path(g.get("href")) or "/requests") for g in desk.get("given", [])]
        return "Approvals I gave and when each lapses", lines, "You have approved nothing that is still in force.", ("See all requests", "/requests")

    def m_audit_rooms(self):
        page = self.read("audit_rooms_list")
        if page is None:
            return None
        lines = [(r.get("title") or r.get("exam", {}).get("ref") or "An audit room", f"open until {r['until']}" if r.get("until") else None, "/audit-rooms")
                 for r in page.get("rooms", [])]
        return "Audit rooms", lines, "No audit room is open.", ("See audit rooms", "/audit-rooms")

    def m_evidence_gaps(self):
        page = self.read("exams_list")
        if page is None:
            return None
        lines, sampled = [], 0
        for exam in page["exams"][:3]:
            sampled += exam.get("sampled") or 0
            gaps = self.read("evidence_gaps", exam_id=exam["id"])
            for d in (gaps or {}).get("decisions", []):
                if not d["supported"]:
                    missing = " and ".join(GAP_WORDS.get(m, m.replace("_", " ")) for m in d.get("missing", []))
                    lines.append((f"{d['ref']} · missing {missing}", "exception case open" if d.get("exception") else "no exception case",
                                  f"/decision/{d['id']}"))
        return "Evidence gaps", lines, "Every sampled decision has its support on record." if sampled else "No decision has been sampled yet.", ("See all examinations", "/reports/reviews")

    def m_brief(self):
        return ("The brief", [("One page: counts, dates and who decides", "Staff are given by role, not by name.", "/brief")], None,
                ("Open the brief", "/brief"))

    def m_trend(self):
        return ("Trend", [("This period beside earlier ones", "Figures kept at each weekly check.", "/trend")], None,
                ("Open the trend", "/trend"))

    def m_retention(self):
        page = self.read("disposal_ledger")
        if page is None:
            return None
        lines = [(f"{r['system']} · {r.get('disposition_says') or r['disposition']}", f"held by {r['holder']}" if r.get("holder") else None,
                  _path(r.get("console")) or "/retention") for r in page.get("rows", [])]
        return "Retention record", lines, "Nothing is on the retention record yet.", ("See the retention record", "/retention")

    def m_copies_outside(self):
        desk = self.read("cases_desk")
        if desk is None:
            return None
        lines = [(c.get("title") or "A copy", c.get("says") or None, _path(c.get("href")) or "/retention") for c in desk.get("copies", [])]
        return "Copies held outside", lines, "No copy held outside is recorded.", ("See the retention record", "/retention")


_call = lambda method: (lambda service, ctx, **a: getattr(service.workspace.ext(NAME), method)(ctx, **a))  # noqa: E731

OPERATIONS: tuple[Operation, ...] = (
    Operation(
        name="workbench_get", path="/v1/me/workbench", permission=None, title="Show my workbench",
        description="For the caller in this workspace: who they are here, the rows that need them, wait on others "
                    "or are only watched, the count the nav badge shows, the alerts everyone allowed should see, the "
                    "role's panels and its quick actions. Worked out from reads the caller already holds: what they "
                    "may not open is not counted, listed or hinted at. One row per object and ask.",
        call=_call("workbench_get")),
)
