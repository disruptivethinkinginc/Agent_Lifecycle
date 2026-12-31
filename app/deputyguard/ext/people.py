"""Who is here, what waits on them, and how the workspace looks from each seat.

Gap package ``people``. The people of a workspace, added and removed as local records by its IT operator; the
one-page brief built on the server so that a board reader can open it; a desk read for the clients board; marks a
person leaves for themselves (looked, weekly check done, first-visit card seen); figures kept per period; the
workspace log; pseudonymous counters of use; the pilot's workbook and scoring; and a plan for leaving.

A sign-in in this build is a stand-in a person picks. Nothing here is authentication, nothing is sent to
anybody, and no invitation exists: adding a person records a membership and that is all.
"""
from __future__ import annotations

import hashlib
import re
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from typing import Any

from pydantic import BaseModel

from .. import accounts, entitlements
from ..authz import ROLE_TITLES, AuthContext
from ..domain import iso, parse_timestamp
from ..errors import Conflict, Forbidden, InvalidRequest, NotFound, ServiceError
from ..opkit import Operation, Param, Setting  # noqa: F401  (what a package declares with)
from . import people_log
from .base import NOT_A_PERSON

NAME = "people"
# The IT operator runs the workspace, so manages its people and its pilot paperwork. The log is read by the roles
# that answer for the record. None of these permissions reaches another system.
GRANTS: dict[str, frozenset[str]] = {
    "technician": frozenset({"members.manage", "log.read", "pilot.manage"}),
    "auditor": frozenset({"log.read"}),
    "compliance": frozenset({"log.read"}),
    "legal": frozenset({"log.read"}),
    "security": frozenset({"log.read"}),
}
SETTINGS: tuple[Setting, ...] = ()
# Reads a sample's invented person holds when their role does. Never anything that writes.
SAMPLE_READS = frozenset({"log.read"})

# What the brief may count for a reader who holds nothing but the brief. It is used inside the brief and nowhere else.
BRIEF_READS = frozenset({"inventory.read", "evidence.read", "incidents.read", "compliance.read"})
# Reads the console's own frame makes on every screen. They say nothing about what a person looked at.
QUIET = frozenset({"workspace_get", "settings_get", "members_list", "my_attention", "desk_get", "workbench_get",
                   "pins_list", "views_list"})
SAFE_SUBJECT = re.compile(r"[A-Za-z0-9_.:-]{1,80}")
MARKS = ("looked", "weekly_check", "greeted")
WEEK = timedelta(days=7)

ROLE_DOES = {
    "technician": "Runs the workspace: adds lists, names owners, opens and works cases, adds and removes people.",
    "viewer": "Reads the inventory and the evidence. Records nothing.",
    "reviewer": "Decides what someone else asked for. Never their own request.",
    "compliance": "Assembles the record for an examination. Operates nothing.",
    "legal": "Counsel: alone opens a matter and places or releases a hold.",
    "auditor": "Reads everything an examination rests on and freezes a sample. Edits nothing.",
    "security": "Leads containment and records an incident's facts.",
    "owner": "A business owner: reads the inventory and answers for the systems they are named on.",
    "board": "A board or committee reader: opens the one-page brief and nothing else.",
    "records": "Keeps the retention record and clears disposal somebody else asked for.",
    "privacy": "Keeps the retention record and works incidents.",
    "risk": "Reads the compliance record and may accept a risk put to them.",
    "steward": "Keeps the retention record.",
}
RULES = (
    "There is no password. A sign-in is a stand-in a person picks, so this page records who is "
    "meant to work here. It cannot prove who is at the keyboard.",
    "Adding a person sends nothing: no email and no invitation. Tell them yourself which sign-in is theirs.",
    "A sign-in holds one role in a workspace. To change a role, remove the person and add them again.",
    "A person who asks for something never decides it. The server refuses a decision by the person who asked, "
    "whatever role they hold by then.",
    "You cannot remove yourself or change your own role. Another IT operator does that.",
    "DeputyGuard cannot stop one person from picking two sign-ins. That would take real authentication, and there is none here.",
)
# What a line of the log calls the surface a call came through.
CLIENT_WORDS = {"rest": "DeputyGuard itself", "mcp": "an assistant, over the MCP connection", "local": "a local command"}
# Workspace entries an IT operator's export carries in full: the operator's own records, none of which refers to
# another role's.
OWN_KINDS = ("plan_", "membership_", "owner_", "asset_", "group_", "import_", "contract_", "setting_", "person_mark",
             "period_snapshot", "pilot_", "connector_", "source_", "fixture_source_")
# Entries of the operator's own cases: listed with who and when. Their detail stays on each case's page, where it
# is already worded for whoever reads it.
CASE_KINDS = ("request_", "quarantine_", "retirement_", "destruction_")
# Everything else (matters and holds, incidents and dates, reviews, notices and routes, and whatever a later
# version adds) is another role's record. It is left out of the export and is not counted in it either: a count
# of counsel's entries would say how many matters there are.
OTHER_HOLDERS = ("counsel", "the incident team", "the compliance officer")
WORKBOOK = (
    ("ground-truth.csv", "What the evaluator already knows is there, written down before the product is shown anything.",
     "kind,name,expected\nsystem,Invoice matcher,present\nsystem,Old intake bot,absent\nai_tool,ChatGPT,present\n"),
    ("sessions.csv", "One row per evaluation session: who sat it, in which role, and what they were asked to find.",
     "date,evaluator,role,task,finished,minutes,what_stopped_them\n"),
    ("findings-review.csv", "One row per item the product raised: whether the evaluator agrees, and why not.",
     "item,raised_as,evaluator_agrees,reason,source_checked\n"),
)


# --- what the service says ---------------------------------------------------------------------------------------

class Space(BaseModel):
    id: str
    label: str
    synthetic: bool


class Member(BaseModel):
    key: str
    name: str | None
    role: str | None
    title: str | None
    you: bool
    says: str
    since: str | None               # the clock the workspace read its evidence against, when they were added
    recorded_at: str | None         # this computer's clock then
    added_by: str | None            # in words
    takes_place: bool               # whether the role counts against the plan's limit on people
    sign_in: str | None = None      # what the local stand-in is called. Its key is printed in a sample only.
    person: dict | None = None      # the person on the staff list somebody said this member is
    proposed: dict | None = None    # one person of the same name, put as a question. Nothing is tied by a name.


class RoleChoice(BaseModel):
    role: str
    title: str
    does: str
    takes_place: bool
    fits: bool
    why_not: str | None


class StandIn(BaseModel):
    key: str
    label: str
    name: str | None


class Places(BaseModel):
    limit: int | None
    used: int
    says: str


class PeoplePage(BaseModel):
    workspace: Space
    members: list[Member]
    places: Places
    can_manage: bool
    candidates: list[StandIn]
    roles: list[RoleChoice]
    history: list[dict]
    rules: list[str]
    says: str
    demo: bool = False              # a sample: stand-in keys are shown so that somebody can switch between them
    can_link: bool = False


class BriefPage(BaseModel):
    workspace: Space
    as_of: str
    edition: str
    read_as: str
    board_copy: bool
    headline: str
    tiles: list[dict]
    not_assessed: dict
    decisions: list[dict]
    more_decisions: int
    dates: list[dict]
    dates_says: str
    changed: list[dict]
    changed_says: str
    owners: list[dict]
    tools: list[dict]
    coverage: dict
    sources: list[dict]
    limits: list[str]


class Desk(BaseModel):
    workspace: Space
    as_of: str
    role: str | None
    title: str | None
    edition: str
    decisions: int | None
    high_decisions: int | None
    waiting_on_you: int | None
    sources_out_of_date: int | None
    oldest_other: dict | None
    failed_notices: int | None
    last_import_at: str | None
    looked: dict | None
    weekly_check: dict | None
    since: dict
    week: dict
    greeted: list[str]
    can_mark: bool
    tiles: list[dict]            # the brief's three figures, as this person may see them: Today opens with them
    says: str


class TrendPage(BaseModel):
    workspace: Space
    now: dict
    periods: list[dict]
    says: list[str]
    note: str


class LogPage(BaseModel):
    workspace: Space
    entries: list[dict]
    counts: dict[str, int]
    shown: int
    says: str


class UsagePage(BaseModel):
    workspace: Space
    counters: list[dict]
    csv: str
    says: str


class PilotPage(BaseModel):
    workspace: Space
    workbook: list[dict]
    scoring: list[str]
    dry_run: dict
    scores: list[dict]
    example: dict | None
    can_score: bool


class ScoreView(BaseModel):
    counts: dict[str, int]
    rows: list[dict]
    extras: list[dict]
    says: str
    recorded: dict | None


class LeavingPage(BaseModel):
    workspace: Space
    export_holds: list[dict]
    remains: list[dict]
    steps: list[str]
    can_export: bool
    says: str


class ExportPage(BaseModel):
    format: str
    workspace: Space
    exported_at: str
    exported_by: str
    members: list[dict]
    events: list[dict]
    inventory_csv: str
    not_included: list[str]
    limits: list[str]


# --- the workspace log's hook ------------------------------------------------------------------------------------

@contextmanager
def logged(operation, service, ctx, raw=None, *, refusals_only: bool = False):
    """Note one call in the workspace log: its operation, caller, surface and outcome. Never an input's content."""
    if ctx is None or operation.name in QUIET:
        yield
        return
    try:
        yield
    except ServiceError as error:
        _note(operation, service, ctx, raw, error.code)
        raise
    except Exception:
        _note(operation, service, ctx, raw, "error")
        raise
    else:
        if not refusals_only:
            _note(operation, service, ctx, raw, "ok")


def _note(operation, service, ctx, raw, outcome: str) -> None:
    try:
        named = [raw.get(p.name) for p in operation.params if p.in_path] if hasattr(raw, "get") else []
        subject = "/".join(v for v in named if isinstance(v, str) and SAFE_SUBJECT.fullmatch(v)) or None
        people_log.record(service.store, ctx.tenant_id, actor=ctx.principal, client=ctx.client,
                          operation=operation.name, method=operation.method, subject=subject, outcome=outcome,
                          at=service.clock())
    except Exception:           # the log never stops the call it describes
        pass


def note(service, ctx, name: str, method: str, outcome: str = "ok") -> None:
    """The same line for a route the REST adapter serves itself (an import, the inventory export)."""
    try:
        people_log.record(service.store, ctx.tenant_id, actor=ctx.principal, client=ctx.client, operation=name,
                          method=method, subject=None, outcome=outcome, at=service.clock())
    except Exception:
        pass


# --- scoring against ground truth (the pilot's workbook) ---------------------------------------------------------

def _fold(text: str) -> str:
    return " ".join(str(text).casefold().split())


def score(truth: list[dict], systems: list[str], tools: list[str]) -> dict:
    """Compare what an evaluator wrote down beforehand with what the workspace lists. Counts, never a rate."""
    listed = {"system": {_fold(n): n for n in systems}, "ai_tool": {_fold(n): n for n in tools}}
    rows, named = [], {"system": set(), "ai_tool": set()}
    counts = {"found": 0, "missed": 0, "correctly_absent": 0, "unexpected": 0, "extra": 0}
    for row in truth:
        kind, name, expected = row["kind"], row["name"], row["expected"]
        there = _fold(name) in listed[kind]
        named[kind].add(_fold(name))
        outcome = ("found" if there else "missed") if expected == "present" else ("unexpected" if there else "correctly_absent")
        counts[outcome] += 1
        rows.append({"kind": kind, "name": name, "expected": expected, "outcome": outcome})
    extras = [{"kind": kind, "name": shown} for kind in ("system", "ai_tool")
              for folded, shown in sorted(listed[kind].items()) if folded not in named[kind]]
    counts["extra"] = len(extras)
    expected_present = counts["found"] + counts["missed"]
    says = (f"{counts['found']} of {expected_present} things the evaluator expected were listed, {counts['missed']} "
            f"were not. {counts['unexpected']} listed that the evaluator said should not be there. "
            f"{counts['extra']} listed that the evaluator's list does not mention: each is either a real find or a "
            "false one, and only a person can say which. These are counts against one person's list, not a rate "
            "and not a statement about the product.")
    return {"counts": counts, "rows": rows, "extras": extras[:50], "says": says}


def _truth(rows) -> list[dict]:
    if not isinstance(rows, list) or not rows:
        raise InvalidRequest("rows must list at least one thing the evaluator expected.")
    clean = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"kind", "name", "expected"}:
            raise InvalidRequest("Each row takes kind, name and expected, and nothing else.")
        name = accounts.clean_name(row["name"])
        if row["kind"] not in ("system", "ai_tool") or row["expected"] not in ("present", "absent"):
            raise InvalidRequest("kind is system or ai_tool; expected is present or absent.")
        clean.append({"kind": row["kind"], "name": name, "expected": row["expected"]})
    return clean


# --- the service -------------------------------------------------------------------------------------------------

_GONE = {"departed": "has left", "not_on_roster": "no longer on the staff list"}


def _answers(system: dict) -> tuple[str, str]:
    """Who is named for a system in the list, and why they can no longer answer for it ("" while they can)."""
    said = system.get("answers") or {"name": system["owners"]["business"], "state": "named"}
    name = said["name"] or ""
    return name, _GONE.get(said["state"], "") if name else ""


def _answering(system: dict) -> bool:
    """Somebody is named and has not gone. A person who has left answers for nothing."""
    name, gone = _answers(system)
    return bool(name) and not gone


def _plural(n: int, noun: str, many: str | None = None) -> str:
    return f"{n} {noun if n == 1 else many or noun + 's'}"


def _days(later: str | None, earlier: str | None) -> int | None:
    if not later or not earlier:
        return None
    try:
        return max(0, (parse_timestamp(later) - parse_timestamp(earlier)).days)
    except (ValueError, TypeError):
        return None



# What other people recorded since a member last looked, by what it is about. Each row: a key, the stored kinds
# of entry that start with these words, the words a person reads, and the permission a member needs before an
# entry of that kind is counted for them at all. The first row that matches wins.
_SINCE_SKIPPED = frozenset({"person_mark", "period_snapshot", "delivery_attempt", "notice_recorded",
                            "notice_acknowledged", "item_snoozed", "item_assigned", "item_commented",
                            "person_pins", "view_saved", "view_removed"})
_SINCE_GROUPS: tuple[tuple[str, tuple[str, ...], str, str], ...] = (
    ("legal", ("matter_", "hold_", "counsel_", "outbox_"), "about matters and holds", "matters.read"),
    ("incidents", ("incident_", "clock_"), "about incidents and their dates", "incidents.read"),
    ("reviews", ("exam_", "exception_", "sample_", "production_", "evidence_request_", "audit_room_", "review_",
                 "report_", "assurance_", "assessment_", "provider_", "exemption_", "ai_decision", "decision_lookup",
                 "applicability_", "pack_", "calculation_"), "about examinations and exception cases", "compliance.read"),
    ("imports", ("import_", "file_imported", "device_labels", "typed_entry", "fixture_source_", "source_"),
     "about lists brought in", "inventory.read"),
    ("sources", ("connector_", "schedule_"), "about connected sources", "inventory.read"),
    ("people", ("membership_", "profile_", "owner_linked"), "about who is in the workspace", "inventory.read"),
    ("requests", ("request_",), "about access requests", "inventory.read"),
    ("out_of_service", ("quarantine", "release_", "operation_rule_"), "about out-of-service cases", "inventory.read"),
    ("retirement", ("retirement", "offboarding_"), "about retiring systems and offboarding people", "inventory.read"),
    ("disposal", ("destruction",), "about disposal cases", "inventory.read"),
    ("ownership", ("owner_", "asset_", "product_owner_", "work_", "decision_planned", "approval_", "purpose_",
                   "version_", "lineage_", "signal_", "contract_"), "about owners and what is recorded on a system",
     "inventory.read"),
    ("settings", ("setting_", "plan_", "group_", "route", "audience_", "practice_", "boundary_", "pilot_"),
     "about settings, saved views and routes", "inventory.read"),
)


def _since_group(ctx: AuthContext, kind: str) -> str | None:
    """The row of the table a stored kind of entry falls under, or None when this member is not to count it."""
    if kind in _SINCE_SKIPPED:
        return None
    for group, starts, _, needs in _SINCE_GROUPS:
        if kind.startswith(starts):
            return group if ctx.allows(needs) else None
    return "other" if ctx.allows("inventory.read") else None

class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace                  # the workspace service: views, analysis, the other parts
        self.inv = workspace.inv             # the inventory service: store, clock, plan checks

    # -- shared --

    def _space(self, ctx: AuthContext):
        tenant = self.inv.view(ctx).tenant
        return tenant, Space(id=tenant.id, label=tenant.label, synthetic=tenant.synthetic)

    def _read(self, name: str, ctx: AuthContext, **arguments):
        """Another part's read, under its own permission and plan checks. None where this caller may not have it."""
        from ..operations import OPERATIONS

        operation = next((op for op in OPERATIONS if op.name == name), None)
        if operation is None or operation.method != "GET" or not operation.allowed(ctx) \
                or not self.inv.plan_allows(ctx, operation.feature):
            return None
        try:
            return operation.call(self.inv, ctx, **arguments).model_dump(mode="json")
        except ServiceError:
            return None

    def _role(self, ctx: AuthContext) -> str | None:
        if ctx.role:
            return ctx.role
        tenant = self.inv.store.tenant(ctx.tenant_id)
        principal = next((p for p in tenant.principals if p.key == ctx.principal), None) if tenant else None
        return principal.role if principal else None

    def _holders(self, tenant_id: str, role: str) -> list:
        base = self.ws.ext("base")
        known = base._known(tenant_id)
        return [base.person(tenant_id, key, known=known) for key, (_, held) in known.items()
                if held == role and self._signs_in(tenant_id, key)]

    def _signs_in(self, tenant_id: str, key: str) -> bool:
        store = self.inv.store
        tenant = store.tenant(tenant_id)
        return key in store.members(tenant_id) or any(p.key == key for p in (tenant.principals if tenant else ()))

    def _who_holds(self, tenant_id: str, role: str, *, names: bool = True) -> str:
        title = ROLE_TITLES.get(role, role)
        lower = title if title.startswith("IT ") else title[0].lower() + title[1:]
        holders = self._holders(tenant_id, role)
        if not holders:
            return f"Nobody holds the {lower} role here"
        if not names:
            return f"the {lower} role"
        return " or ".join(h.says for h in holders[:3])

    # -- people (G-001, G-003, G-026) --

    def _membership_events(self, tenant_id: str) -> list:
        return [e for e in self.inv.store.events(tenant_id) if e.kind in ("membership_granted", "membership_revoked")]

    def people_get(self, ctx: AuthContext) -> PeoplePage:
        tenant, space = self._space(ctx)
        store, base = self.inv.store, self.ws.ext("base")
        known = base._known(tenant.id)
        granted = {}
        history = []
        for event in self._membership_events(tenant.id):
            stored = base.recorded(tenant.id, event)
            who = base.person(tenant.id, event.subject, known=known)
            role = event.payload.get("role") if event.kind == "membership_granted" else None
            history.append({"at": stored.at, "recorded_at": stored.recorded_at, "by": stored.by_says,
                            "what": "added" if role else "removed", "who": who.name or event.subject,
                            "role": ROLE_TITLES.get(role, role) if role else None})
            if role:
                granted[event.subject] = stored
            else:
                granted.pop(event.subject, None)
        current = store.members(tenant.id)
        keys = list(current) if not tenant.synthetic else [p.key for p in tenant.principals if p.role]
        members = []
        for key in keys:
            person = base.person(tenant.id, key, viewer=ctx.principal, known=known)
            stored = granted.get(key)
            members.append(Member(**person.model_dump(), since=stored.at if stored else None,
                                  recorded_at=stored.recorded_at if stored else None,
                                  added_by=("themselves, by creating the workspace" if stored and stored.by == key
                                            else stored.by_says if stored else "the sample's own set-up"),
                                  takes_place=bool(person.role) and person.role not in accounts.UNCOUNTED_ROLES))
        members.sort(key=lambda m: (not m.you, m.title or "~", (m.name or "~").casefold(), m.key))
        # One record per person: the person on the staff list each member was said to be (next build, PPL-1).
        labels = {p.key: p.label for p in tenant.principals}
        tied = self.ws.ext("inventory").member_people(self.inv.view(ctx), keys, {m.key: m.name for m in members})
        for member in members:
            account = store.account_by_key(member.key)
            member.sign_in = (account.label if account else labels.get(member.key)) or member.key
            member.person, member.proposed = tied[member.key]["person"], tied[member.key]["proposed"]
        limit = entitlements.limit(tenant.edition, "technicians")
        used = accounts.seats_used(current) if not tenant.synthetic else sum(1 for m in members if m.takes_place)
        can = ctx.allows("members.manage") and not tenant.synthetic
        full = limit is not None and used >= limit
        roles = []
        for role in accounts.ROLES:
            takes = role not in accounts.UNCOUNTED_ROLES
            roles.append(RoleChoice(
                role=role, title=ROLE_TITLES[role], does=ROLE_DOES[role], takes_place=takes, fits=not (takes and full),
                why_not=(f"The {tenant.edition} plan covers {_plural(limit, 'person', 'people')} who "
                         f"{'takes' if limit == 1 else 'take'} a place, and {used} {'is' if used == 1 else 'are'} "
                         "in use.") if takes and full else None))
        candidates = [StandIn(key=key, label=label, name=(store.account_by_key(key).name if store.account_by_key(key) else None))
                      for key, label in accounts.OPERATORS
                      if store.account_by_key(key) is not None and key not in current] if can else []
        places = Places(limit=limit, used=used, says=(
            f"{used} of {_plural(limit, 'place')} in use on the {tenant.edition} plan. An IT operator, a viewer and a "
            "security lead each take a place. An approver, a business owner, a board reader and the other roles "
            "that only answer, read or decide take none." if limit is not None else
            f"The {tenant.edition} plan sets no limit on people. {_plural(used, 'person', 'people')} "
            f"{'holds' if used == 1 else 'hold'} a role that would take a place on the Free plan."))
        return PeoplePage(
            workspace=space, members=members, places=places, can_manage=can, candidates=candidates, roles=roles,
            history=history[::-1], rules=list(RULES), demo=tenant.synthetic, can_link=can,
            says=("Invented people of a sample workspace. Nothing here is a real sign-in, and a sample cannot be "
                  "changed." if tenant.synthetic else
                  "Invented people of a practice copy. Whoever made the copy plays each of them, and none of them is "
                  "a real sign-in." if tenant.practice_of else
                  "The people meant to work here, as the workspace's IT operator recorded them. A sign-in in "
                  "DeputyGuard is a local stand-in, not authentication."))

    def person_add(self, ctx: AuthContext, sign_in: str, role: str) -> PeoplePage:
        self.inv.require(ctx, "members.manage")
        tenant, _ = self._space(ctx)
        store = self.inv.store
        if tenant.synthetic:
            raise Forbidden()
        if role not in accounts.ROLES:
            raise InvalidRequest("role is not one of the roles here.")
        if store.account_by_key(sign_in) is None:
            raise InvalidRequest("sign_in is not one of this computer's local sign-ins. Only those can be added.")
        held = store.members(tenant.id).get(sign_in)
        if held is not None:
            raise Conflict(f"That sign-in is already here as {ROLE_TITLES.get(held, held)}. A sign-in holds one "
                           "role in a workspace: remove it first to give it another.")
        try:
            accounts.grant(store, tenant.id, sign_in, role, actor=ctx.principal, now=self.inv.clock())
        except ValueError as error:
            raise InvalidRequest(str(error)) from None
        return self.people_get(ctx)

    def person_remove(self, ctx: AuthContext, sign_in: str) -> PeoplePage:
        self.inv.require(ctx, "members.manage")
        tenant, _ = self._space(ctx)
        if tenant.synthetic:
            raise Forbidden()
        if sign_in == ctx.principal:
            raise Conflict("You cannot remove yourself. Another IT operator of this workspace does that.")
        if sign_in not in self.inv.store.members(tenant.id):
            raise NotFound()
        accounts.revoke(self.inv.store, tenant.id, sign_in, actor=ctx.principal, now=self.inv.clock())
        return self.people_get(ctx)

    # -- the one-page brief (G-005, G-049, G-139) --

    def brief_get(self, ctx: AuthContext, copy: str | None = None) -> BriefPage:
        if not (ctx.allows("brief.read") or ctx.allows("inventory.read")):
            raise Forbidden()
        if copy not in (None, "", "board", "full"):
            raise InvalidRequest("copy is board or full.")
        tenant, space = self._space(ctx)
        # A reader who holds only the brief gets the copy without staff names, whatever they ask for.
        board = copy == "board" or not ctx.allows("inventory.read")
        reader = replace(ctx, permissions=ctx.permissions | BRIEF_READS) if ctx.allows("brief.read") else ctx
        now = iso(self.inv.clock())
        today = self._read("findings_list", reader) or {}
        owners = (self._read("owners_list", reader) or {}).get("owners", [])
        agents = (self._read("agents_list", reader, limit=200) or {}).get("agents", [])
        products = (self._read("products_list", reader) or {}).get("products", [])
        deadlines = self._read("deadlines_list", reader)
        applicability = (self._read("obligations_list", reader) or {}).get("applicability")
        changes = (self._read("changes_list", reader, since=iso(self.inv.clock() - WEEK)) or {}).get("changes", [])
        measures = self._read("inventory_measures", reader) or {}
        summary = today.get("summary") or {}
        sources = (today.get("context") or {}).get("sources", [])
        base = self.ws.ext("base")
        staff = sorted({p["display_name"] for p in owners if p.get("display_name")}
                       | {name for name, _ in base._known(tenant.id).values() if name}, key=len, reverse=True)

        def plain(text):
            if not board or not isinstance(text, str):
                return text
            for name in staff:
                text = re.sub(re.escape(name), "a member of staff", text, flags=re.IGNORECASE)
            return text

        decider = self._who_holds(tenant.id, "technician", names=not board)
        needs = today.get("needs_decision", [])
        decisions = [{"title": plain(f["title"]), "next_step": plain(f["next_step"]), "consequence": f["consequence"],
                      "decider": decider, "due": f.get("due"), "open_days": _days(now, f.get("first_seen")),
                      "asset": f["subject"]["id"] if f["subject"]["type"] == "asset" else None} for f in needs[:5]]

        running = sorted((c for c in (deadlines or {}).get("clocks", []) if c["status"] == "running" and c["legal_due_utc"]),
                         key=lambda c: c["legal_due_utc"])
        dates = []
        for c in running:
            hours = (parse_timestamp(c["legal_due_utc"]) - self.inv.clock()).total_seconds() / 3600
            named = (c.get("owner") or {}).get("name")
            dates.append({"title": c["obligation"]["title"], "legal_due_utc": c["legal_due_utc"],
                          "legal_due_local": c["legal_due_local"], "zone": c["zone"], "hours_left": int(hours),
                          "incident": (c.get("incident") or {}).get("number"),
                          "who": ("Somebody is named for it" if named else "Nobody is named for it") if board
                          else (named or "Nobody named")})
        dates_says = ("No legal date is running in this workspace." if deadlines is not None and not dates else
                      "Counted from facts a person recorded. An example interpretation of each rule, not legal advice."
                      if dates else "Legal dates are kept by the incident team and are not shown to this role. Ask the "
                                    "compliance officer or counsel whether one is running.")

        assessed = None
        if applicability is not None:
            assets = {row["asset"].get("id") for row in applicability}
            open_assets = {row["asset"].get("id") for row in applicability if row["state"] == "not_assessed"}
            assessed = {"figure": len(open_assets), "of": len(assets),
                        "says": (f"{len(open_assets)} of {_plural(len(assets), 'system')} have not been assessed "
                                 "against an active rule set." if assets else
                                 "No rule set is active, so no system has been assessed against one.")}
        not_assessed = assessed or {"figure": None, "of": None,
                                    "says": "Not known here: assessment against a rule set is kept in the "
                                            "compliance record, which this role does not read."}
        stale = [s for s in sources if s["status"] != "fresh"]
        unowned = [a for a in agents if not _answering(a)]
        tiles = [
            ({"key": "not_covered", "figure": str(assessed["figure"]), "of": str(assessed["of"]),
              "label": "systems not assessed", "from": "Counted from the active rule sets' rows", "tone": "medium" if assessed["figure"] else "ok"}
             if assessed and assessed["of"] else
             {"key": "not_covered", "figure": str(len(stale)) if sources else "Not known", "of": str(len(sources)) if sources else None,
              "label": "sources out of date" if sources else "No source is connected",
              "from": "Counted from the connected sources", "tone": "medium" if stale or not sources else "ok"}),
            {"key": "needs_decision", "figure": str(len(needs)), "of": None, "label": "waiting for a decision",
             "from": f"Decider: {decider}", "tone": "medium" if needs else "ok"},
            ({"key": "next_legal_date", "figure": dates[0]["legal_due_local"], "of": None,
              "label": f"next legal date · {dates[0]['title']}", "from": dates[0]["who"], "zone": dates[0]["zone"],
              "hours_left": dates[0]["hours_left"], "tone": "high" if dates[0]["hours_left"] < 72 else "medium"} if dates else
             {"key": "next_legal_date", "figure": "None running" if deadlines is not None else "Not shown",
              "of": None, "label": "next legal date", "from": dates_says, "tone": "plain"}),
        ]
        parts = []
        if assessed and assessed["of"]:
            parts.append(f"{assessed['figure']} of {_plural(assessed['of'], 'system')} have not been assessed.")
        elif summary.get("last_import_at") is None and not agents:
            parts.append("No list has been imported yet, so there is nothing to summarise.")
        else:
            parts.append(f"{_plural(summary.get('ai_tools', 0), 'AI tool')} found. {_plural(len(agents), 'automation or agent', 'automations and agents')} "
                         f"registered, {len(unowned)} with no accountable owner.")
        if dates:
            left = dates[0]["hours_left"]
            parts.append(f"1 legal date is due in {left} h." if 0 <= left < 72 else
                         f"A legal date is overdue by {-left} h." if left < 0 else
                         f"The next legal date is in {left // 24} days.")
        if needs:
            oldest = max((d["open_days"] or 0) for d in decisions)
            parts.append(f"{_plural(len(needs), 'decision')} {'is' if len(needs) == 1 else 'are'} waiting"
                         + (f", the oldest for {_plural(oldest, 'day')}." if oldest else "."))

        # Whoever accepted a system stands in front of the name on the list, and a person who has left answers
        # for nothing: they are named as having left, and the system counts as having no accountable owner.
        by_owner: dict[tuple, list[str]] = {}
        for a in agents:
            by_owner.setdefault(_answers(a), []).append(a.get("display_name") or a["key"])
        owners_out = [{"who": ("Nobody named" if not who else
                               ("A named owner" + (f" who {gone}" if gone == "has left" else f", {gone}" if gone else ""))
                               if board else f"{who} ({gone})" if gone else who),
                       "named": bool(who) and not gone, "systems": sorted(names)}
                      for (who, gone), names in sorted(by_owner.items(),
                                                       key=lambda kv: (kv[0][0] != "", kv[0][0].casefold(), kv[0][1]))]
        tools = sorted((p for p in products if p.get("ai_capable")), key=lambda p: -p["installations"]["count"])
        role = self._role(ctx)
        return BriefPage(
            workspace=space, as_of=now, edition=tenant.edition,
            read_as=f"Read through the {ROLE_TITLES.get(role, 'sample reader')}'s view" if role else "Read through a sample sign-in",
            board_copy=board, headline=" ".join(parts), tiles=tiles, not_assessed=not_assessed, decisions=decisions,
            more_decisions=max(0, len(needs) - len(decisions)), dates=dates, dates_says=dates_says,
            changed=[{"at": c["at"], "text": plain(c["text"]), "material": c["material"]} for c in changes[:8]],
            changed_says=(f"{_plural(len(changes), 'change')} in the 7 days to {now[:10]}, measured against each "
                          "source's first import." if changes else
                          f"No source reported a change in the 7 days to {now[:10]}. A source that is out of date "
                          "cannot show one."),
            owners=owners_out,
            tools=[{"name": t["name"], "computers": t["installations"]["count"], "approval": t["approval"]["status"]} for t in tools[:6]],
            coverage={"sources": len(sources), "sources_fresh": len(sources) - len(stale),
                      "devices_managed": summary.get("devices_managed"), "devices_reporting": summary.get("devices_reporting"),
                      "ai_tools": summary.get("ai_tools", 0), "systems": len(agents), "unowned": len(unowned),
                      # The same measures and the same sentence as every other screen, for a reader of the brief alone.
                      "measures": {key: measures.get(key) for key in ("coverage", "approved", "reviewed")},
                      "note": summary.get("coverage_note") or "No device-level source has listed a device, so nothing "
                                                              "here says how many devices are covered."},
            sources=[{"label": s["label"], "status": s["status"], "last_observed_at": s["last_observed_at"]} for s in sources],
            limits=["Personal and unmanaged devices are not covered. Their number is not known.",
                    "Installed is not the same as used.",
                    "A count is what the connected sources listed, as of the time above. It is not proof that nothing else exists.",
                    "This is a summary of imported lists, not a certificate, an audit opinion or legal advice."]
                   + (["This copy leaves out staff names. Systems are named; people are given by role."] if board else []))

    # -- marks, the desk, since I last looked (G-099, G-121, G-145) --

    def _marks(self, tenant_id: str, who: str) -> dict:
        found: dict[str, Any] = {"greeted": []}
        for event in self.inv.store.events(tenant_id, "person_mark"):
            if event.subject != who:
                continue
            mark = event.payload.get("mark")
            if mark == "greeted":
                found["greeted"].append(event.payload.get("role") or "")
            else:
                found[mark] = event
        return found

    def _figures(self, ctx: AuthContext) -> dict:
        today = self._read("findings_list", ctx) or {}
        summary = today.get("summary") or {}
        needs = today.get("needs_decision", [])
        agents = (self._read("agents_list", ctx, limit=200) or {}).get("agents", [])
        deadlines = self._read("deadlines_list", ctx)
        now = self.inv.clock()
        overdue = len(today.get("reviews_due", [])) + sum(
            1 for c in (deadlines or {}).get("clocks", [])
            if c["status"] in ("running", "overdue") and c["legal_due_utc"] and parse_timestamp(c["legal_due_utc"]) < now)
        sources = (today.get("context") or {}).get("sources", [])
        return {"open_decisions": len(needs) + len(today.get("awaiting_acceptance", [])) + len(today.get("awaiting_review", [])),
                "high_decisions": sum(1 for f in needs if f["consequence"] == "high"),
                "overdue": overdue, "sources": len(sources),
                "sources_out_of_date": sum(1 for s in sources if s["status"] != "fresh"),
                "systems": len(agents), "unowned": sum(1 for a in agents if not _answering(a)),
                "devices_managed": summary.get("devices_managed"), "devices_reporting": summary.get("devices_reporting")}

    @staticmethod
    def _since_words(ctx: AuthContext, events: list) -> list[dict]:
        """What other people recorded, counted by what it is about, in plain words.

        The restriction applies before the count: an entry about a matter, a hold, an incident or a review is
        counted only for a member who may read that record, so a count never says that one exists.
        """
        tally: dict[str, int] = {}
        for event in events:
            key = _since_group(ctx, event.kind)
            if key is not None:
                tally[key] = tally.get(key, 0) + 1
        words = {group: says for group, _, says, _ in _SINCE_GROUPS}
        return [{"kind": key, "says": words.get(key, "about something else"), "count": n}
                for key, n in sorted(tally.items(), key=lambda kv: (-kv[1], kv[0]))]

    def desk_get(self, ctx: AuthContext) -> Desk:
        tenant, space = self._space(ctx)
        base, store = self.ws.ext("base"), self.inv.store
        role = self._role(ctx)
        today = self._read("findings_list", ctx)
        waiting = self._read("my_attention", ctx)
        deliveries = self._read("deliveries_list", ctx)
        marks = self._marks(tenant.id, ctx.principal)
        events = store.events(tenant.id)
        looked = marks.get("looked")
        after = [e for e in events if looked is None or e.seq > looked.seq]
        # Other people's entries only: not the reader's own, and not what the product or a sample's set-up stored
        # on nobody's behalf (the plan a new workspace starts on, for one).
        mine_out = [e for e in after if e.actor != ctx.principal and e.actor not in NOT_A_PERSON]
        now = self.inv.clock()              # the one clock every screen reads by, never this computer's (INF-5)
        recent = [e for e in events if now - WEEK <= e.at <= now]
        tally = {"decided": 0, "verified": 0, "reopened": 0}
        for e in recent:
            kind = e.kind
            if _since_group(ctx, kind) is None:          # not this member's to read, so not this member's to count
                continue
            if any(word in kind for word in ("reopened", "invalidated", "refused", "withdrawn")):
                tally["reopened"] += 1
            elif any(word in kind for word in ("readings", "receipts", "reviewed", "acknowledged", "confirmed")):
                tally["verified"] += 1
            elif kind.endswith("_decided") or kind in ("owner_assigned", "asset_kept", "contract_recorded", "exception_closed"):
                tally["decided"] += 1
        oldest = None
        if today:
            others = sorted(((f.get("first_seen") or "9999", f["title"]) for f in
                             [*today["awaiting_acceptance"], *today["awaiting_review"]]), key=lambda pair: pair[0])
            if others:
                oldest = {"title": others[0][1], "days": _days(iso(self.inv.clock()), others[0][0] if others[0][0] != "9999" else None)}
        check = marks.get("weekly_check")
        try:
            tiles = self.brief_get(ctx).tiles
        except Forbidden:
            tiles = []

        def stored(event):
            return base.recorded(tenant.id, event).model_dump() if event is not None else None

        return Desk(
            workspace=space, as_of=iso(self.inv.clock()), role=role, title=ROLE_TITLES.get(role) if role else None,
            edition=tenant.edition,
            decisions=len(today["needs_decision"]) if today else None,
            high_decisions=sum(1 for f in today["needs_decision"] if f["consequence"] == "high") if today else None,
            waiting_on_you=sum(1 for item in waiting["items"] if not item["acknowledged"]) if waiting else None,
            sources_out_of_date=today["summary"]["sources_overdue"] if today else None, oldest_other=oldest,
            failed_notices=deliveries["failures"] if deliveries else None,
            last_import_at=today["summary"]["last_import_at"] if today else None,
            looked=stored(looked), weekly_check=stored(check),
            since={"from": iso(looked.at) if looked else None, "entries": self._since_words(ctx, mine_out),
                   "total": sum(x["count"] for x in self._since_words(ctx, mine_out)),
                   "says": ("Recorded by other people since you last marked this workspace as looked at."
                            if looked else "You have not marked this workspace as looked at yet, so this is everything "
                                           "other people have recorded in it.")},
            week={**tally, "says": f"In the last 7 days: {_plural(tally['decided'], 'decision')} "
                                   f"recorded, {tally['verified']} verified or decided, {tally['reopened']} reopened, refused or withdrawn."},
            greeted=sorted(set(marks["greeted"])), can_mark=ctx.allows("attention.acknowledge"), tiles=tiles,
            says="Counts only, read under this workspace's own permissions. Nothing of one workspace appears in another.")

    def mark_set(self, ctx: AuthContext, mark: str) -> Desk:
        self.inv.require(ctx, "attention.acknowledge")
        if mark not in MARKS:
            raise InvalidRequest("mark is looked, weekly_check or greeted.")
        now = self.inv.clock()
        self.inv.store.append_event(ctx.tenant_id, "person_mark", actor=ctx.principal, at=now, subject=ctx.principal,
                                    payload={"mark": mark, "role": self._role(ctx)})
        if mark == "weekly_check":
            # The moment a person says "checked" is the moment this period's figures are kept, for the trend.
            self.inv.store.append_event(ctx.tenant_id, "period_snapshot", actor=ctx.principal, at=now,
                                        payload={"figures": self._figures(ctx)})
        return self.desk_get(ctx)

    # -- a trend across periods (G-100) --

    def trend_get(self, ctx: AuthContext) -> TrendPage:
        if not (ctx.allows("brief.read") or ctx.allows("inventory.read")):
            raise Forbidden()
        tenant, space = self._space(ctx)
        reader = replace(ctx, permissions=ctx.permissions | BRIEF_READS) if ctx.allows("brief.read") else ctx
        now = self._figures(reader)
        base = self.ws.ext("base")
        periods = [{"at": iso(e.at), "recorded_at": iso(e.recorded_at) if e.recorded_at else None,
                    "by": base.who(tenant.id, e.actor, e.actor_name), "figures": e.payload.get("figures", {}),
                    "sample_label": False} for e in self.inv.store.events(tenant.id, "period_snapshot")]
        note = ("A period's figures are kept when someone marks the weekly check as done. Nothing is worked out "
                "for a period nobody kept.")
        if tenant.synthetic and not periods:
            # A sample cannot be written to, so it has no kept period. Three invented ones show what a trend looks like.
            clock = self.inv.clock()
            for weeks, more in ((3, 3), (2, 2), (1, 1)):
                figures = dict(now)
                figures["open_decisions"] = now["open_decisions"] + more
                figures["sources_out_of_date"] = min(now["sources"], now["sources_out_of_date"] + (1 if weeks > 1 else 0))
                figures["unowned"] = now["unowned"] + (1 if weeks == 3 else 0)
                periods.append({"at": iso(clock - weeks * WEEK), "recorded_at": None, "by": "the sample's own set-up",
                                "figures": figures, "sample_label": True})
            note = ("Earlier periods in a sample are invented, like the rest of the sample, to show what a trend "
                    "looks like. In a workspace of your own a period is kept when someone marks the weekly check done.")
        says = []
        if periods:
            first, last = periods[0], periods[-1]
            for key, noun, many in (("open_decisions", "open decision", None), ("overdue", "overdue item", None),
                                    ("sources_out_of_date", "source out of date", "sources out of date"),
                                    ("unowned", "system with no accountable owner", "systems with no accountable owner")):
                for label, then in (("the period before", last), ("the first period kept", first)):
                    before = then["figures"].get(key)
                    if before is None or (label == "the first period kept" and first is last):
                        continue
                    delta = now[key] - before
                    says.append(f"{_plural(now[key], noun, many)} now: {'no change from' if not delta else f'{abs(delta)} ' + ('more than' if delta > 0 else 'fewer than')} "
                                f"{label} ({then['at'][:10]}).")
        else:
            says.append("No earlier period has been kept yet, so there is nothing to compare today with.")
        return TrendPage(workspace=space, now=now, periods=periods, says=says, note=note)

    # -- the workspace log (G-058) and counters of use (G-149) --

    def _log_rows(self, tenant_id: str, reader: AuthContext | None = None) -> list[dict]:
        from ..operations import OPERATIONS

        titles = {op.name: (op.title, op.path) for op in OPERATIONS}
        # Which record a call was about is shown only to a reader who could have made that call themselves. A line
        # about counsel opening a matter says that it happened, and never which matter.
        may = {op.name for op in OPERATIONS if reader is not None and op.allowed(reader)} | {"imports_create", "inventory_export"}
        titles.update({"imports_create": ("Import one file's rows", "/v1/imports"),
                       "inventory_export": ("Export the inventory", "/v1/reports/inventory.csv")})
        base = self.ws.ext("base")
        known = base._known(tenant_id)
        out = []
        for row in people_log.rows(self.inv.store, tenant_id):
            title, path = titles.get(row["operation"], (row["operation"].replace("_", " "), ""))
            out.append({"seq": row["seq"], "at": row["at"], "recorded_at": row["recorded_at"],
                        "by": row["actor"], "by_says": base.person(tenant_id, row["actor"], name=row["actor_name"], known=known).says,
                        "through": CLIENT_WORDS.get(row["client"], row["client"]), "client": row["client"],
                        "did": title, "operation": row["operation"], "kind": "read" if row["method"] == "GET" else "write",
                        "subject": row["subject"] if row["operation"] in may else None,
                        "subject_withheld": bool(row["subject"]) and row["operation"] not in may,
                        "outcome": row["outcome"], "refused": row["outcome"] != "ok",
                        "area": path.split("/")[2] if path.count("/") >= 2 else "other"})
        return out

    def log_list(self, ctx: AuthContext, only: str | None = None, limit: int = 100) -> LogPage:
        self.inv.require(ctx, "log.read")
        if only not in (None, "", "reads", "writes", "refused", "assistant"):
            raise InvalidRequest("only is reads, writes, refused or assistant.")
        _, space = self._space(ctx)
        rows = self._log_rows(ctx.tenant_id, ctx)
        counts = {"all": len(rows), "reads": sum(1 for r in rows if r["kind"] == "read"),
                  "writes": sum(1 for r in rows if r["kind"] == "write"),
                  "refused": sum(1 for r in rows if r["refused"]), "assistant": sum(1 for r in rows if r["client"] == "mcp")}
        keep = {"reads": lambda r: r["kind"] == "read", "writes": lambda r: r["kind"] == "write",
                "refused": lambda r: r["refused"], "assistant": lambda r: r["client"] == "mcp"}.get(only or "", lambda r: True)
        shown = [r for r in rows if keep(r)][::-1][:max(1, min(limit, 500))]
        return LogPage(workspace=space, entries=shown, counts=counts, shown=len(shown),
                       says="Each line is one call: who asked, through what, for which operation, about which record, "
                            "and how it ended. It holds no question, no answer and no content. DeputyGuard's own "
                            "frame reads (which workspace, its settings, its people) are left out. A sample's log is "
                            "kept in memory and starts again when the server does."
                            if space.synthetic else
                            "Each line is one call: who asked, through what, for which operation, about which record, "
                            "and how it ended. It holds no question, no answer and no content. DeputyGuard's own "
                            "frame reads (which workspace, its settings, its people) are left out. A sign-in is a "
                            "stand-in, so a line names the stand-in that was used, not a verified person.")

    def usage_get(self, ctx: AuthContext) -> UsagePage:
        self.inv.require(ctx, "log.read")
        _, space = self._space(ctx)
        known = self.ws.ext("base")._known(ctx.tenant_id)
        tally: dict[tuple, dict] = {}
        for row in self._log_rows(ctx.tenant_id):
            person = "p-" + hashlib.sha256(f"{ctx.tenant_id}:{row['by']}".encode("utf-8")).hexdigest()[:10]
            role = known.get(row["by"], (None, None))[1]
            key = (row["recorded_at"][:10], person, ROLE_TITLES.get(role, "Not a member now") if role else "Not a member now",
                   row["area"], row["client"])
            cell = tally.setdefault(key, {"calls": 0, "writes": 0, "refused": 0})
            cell["calls"] += 1
            cell["writes"] += row["kind"] == "write"
            cell["refused"] += row["refused"]
        counters = [{"day": day, "person": person, "role": role, "area": area, "through": client, **cell}
                    for (day, person, role, area, client), cell in sorted(tally.items())]
        lines = ["day,person,role,area,through,calls,writes,refused"] + [
            ",".join(str(c[k]) for k in ("day", "person", "role", "area", "through", "calls", "writes", "refused")) for c in counters]
        return UsagePage(workspace=space, counters=counters, csv="\n".join(lines) + "\n",
                         says="How this workspace was used, as counts. A person is a code made from the workspace and "
                              "the sign-in, so the same person has the same code each day and no name leaves with the "
                              "file. Nothing typed, read or answered is counted or kept: only which part of the "
                              "product a call went to.")

    # -- the pilot's paperwork (G-148) --

    def _listed(self, ctx: AuthContext) -> tuple[list[str], list[str]]:
        agents = (self._read("agents_list", ctx, limit=200) or {}).get("agents", [])
        products = (self._read("products_list", ctx) or {}).get("products", [])
        return ([a.get("display_name") or a["key"] for a in agents], [p["name"] for p in products if p.get("ai_capable")])

    def pilot_get(self, ctx: AuthContext) -> PilotPage:
        self.inv.require(ctx, "inventory.read")
        tenant, space = self._space(ctx)
        base = self.ws.ext("base")
        scores = [{**base.recorded(tenant.id, e).model_dump(), "counts": e.payload.get("counts", {}), "rows": e.payload.get("rows", 0)}
                  for e in self.inv.store.events(tenant.id, "pilot_scored")][::-1]
        example = None
        if tenant.synthetic:
            systems, tools = self._listed(ctx)
            truth = ([{"kind": "system", "name": n, "expected": "present"} for n in systems[:3]]
                     + [{"kind": "ai_tool", "name": n, "expected": "present"} for n in tools[:2]]
                     + [{"kind": "system", "name": "Shadow intake bot (invented for this example)", "expected": "present"},
                        {"kind": "ai_tool", "name": "A tool nobody uses (invented for this example)", "expected": "absent"}])
            example = {"truth": truth, **score(truth, systems, tools),
                       "note": "A worked example on this sample: an evaluator's list made from the sample itself, plus "
                               "one system the sample does not hold and one tool it should not."}
        return PilotPage(
            workspace=space,
            workbook=[{"name": name, "purpose": purpose, "csv": text} for name, purpose, text in WORKBOOK],
            scoring=["Before the product is shown anything, the evaluator writes down what they know is there and what "
                     "they know is not (ground-truth.csv).",
                     "After the lists are imported, the same rows are scored here: found, missed, correctly absent, unexpected.",
                     "What the product lists beyond the evaluator's list is given as extra, for a person to judge.",
                     "The result is a set of counts against one person's list. It is recorded with who scored it and when."],
            dry_run={"built": False,
                     "says": "There is no separate dry-run switch, because every connector already reads "
                             "only a simulated source kept on this computer: nothing live is queried. In a pilot, a dry "
                             "run would read a real source into a holding area, show what would be stored and what "
                             "would be refused, and store nothing until a named person accepts it.",
                     "steps": ["Load a simulated source with the local command (see Settings).",
                               "Connect it and ask it to read: the result names what was read and what was left.",
                               "Compare the inventory with ground-truth.csv using the scoring on this page."]},
            scores=scores, example=example, can_score=ctx.allows("pilot.manage") and not tenant.synthetic)

    def pilot_score(self, ctx: AuthContext, rows: list) -> ScoreView:
        self.inv.require(ctx, "pilot.manage")
        tenant, _ = self._space(ctx)
        if tenant.synthetic:
            raise Forbidden()
        truth = _truth(rows)
        result = score(truth, *self._listed(ctx))
        self.inv.store.append_event(tenant.id, "pilot_scored", actor=ctx.principal, at=self.inv.clock(),
                                    payload={"counts": result["counts"], "rows": len(truth)})
        event = self.inv.store.events(tenant.id, "pilot_scored")[-1]
        return ScoreView(**result, recorded=self.ws.ext("base").recorded(tenant.id, event).model_dump())

    # -- leaving DeputyGuard (G-151) --

    def _own_events(self, tenant_id: str) -> list:
        return [e for e in self.inv.store.events(tenant_id) if e.kind.startswith(OWN_KINDS + CASE_KINDS)]

    def leaving_get(self, ctx: AuthContext) -> LeavingPage:
        self.inv.require(ctx, "inventory.read")
        tenant, space = self._space(ctx)
        today = self._read("findings_list", ctx) or {}
        events = self._own_events(tenant.id)
        routes = any(e.kind == "routes_saved" for e in self.inv.store.events(tenant.id, "routes_saved"))
        remains = [
            {"what": "Legal holds in force", "count": None,
             "after": "Not counted here: each held system says so on its own page, by a neutral reference. "
                       "Counsel, and the systems that hold the records. DeputyGuard never enforced a hold: it recorded "
                      "that one exists and stopped its own hand-offs for disposal. That stop goes when DeputyGuard does."},
            {"what": "Open out-of-service (quarantine) cases", "count": len(today.get("quarantines", [])),
             "after": "IT and the security lead. Whatever was paused or blocked in another system stays as it is "
                      "there, and nobody is reminded to recheck it."},
            {"what": "Retirement cases not signed off", "count": len(today.get("retirements", [])),
             "after": "IT. Proof of removal that was asked for and has not arrived will no longer be chased."},
            {"what": "Disposal cases that still need someone", "count": len(today.get("destructions", [])),
             "after": "The records manager and each holder of a copy. Recoverable-until dates stay in the export only."},
            {"what": "Access requests still open or not matching what is in place", "count": len(today.get("access_requests", [])),
             "after": "The system that grants the access, and its administrator."},
            {"what": "Review dates that have passed", "count": len(today.get("reviews_due", [])),
             "after": "Each accountable owner. No date will ask anybody anything once the workspace is gone."},
            {"what": "Simulated notification routes", "count": 1 if routes else 0,
             "after": "Nobody: they were simulations and sent nothing."},
        ]
        families: dict[str, int] = {}
        for event in events:
            families[event.kind.split("_")[0]] = families.get(event.kind.split("_")[0], 0) + 1
        return LeavingPage(
            workspace=space,
            export_holds=[{"what": "Recorded entries of the IT operator's own", "count": len(events),
                           "note": "Who, when (both clocks) and what. Entries held by " + ", ".join(OTHER_HOLDERS[:-1])
                                   + " and " + OTHER_HOLDERS[-1] + " are not in the export and are not counted here."},
                          {"what": "Kinds of entry", "count": len(families),
                           "note": ", ".join(f"{name} ({n})" for name, n in sorted(families.items())) or "none yet"},
                          {"what": "People of the workspace", "count": len(self.inv.store.members(tenant.id)) or len([p for p in tenant.principals if p.role]),
                           "note": "Stand-in, name as typed and role."},
                          {"what": "The inventory", "count": 1, "note": "The same CSV as Reports offers, as text inside the export."}],
            remains=remains,
            steps=["Download the export below and keep it with your own records.",
                   "Go through the list of what remains and give each line a named person outside DeputyGuard.",
                   "Ask counsel, the incident team and the compliance officer for what only they may read. None of it "
                   "is in this export.",
                   "Stop adding lists. This practice copy is kept in memory only: it goes when DeputyGuard stops or the "
                   "copy is started again." if tenant.practice_of else
                   "Stop adding lists. A workspace is a file on this computer: removing that file is done on the "
                   "computer, by you, and not from this page."],
            can_export=ctx.allows("members.manage") and not tenant.synthetic,
            says="DeputyGuard changed nothing in any other system, so leaving it removes a record and a set of "
                 "reminders, not a control. What it tracked still has to be managed by somebody.")

    def leaving_export(self, ctx: AuthContext) -> ExportPage:
        self.inv.require(ctx, "members.manage")
        tenant, space = self._space(ctx)
        if tenant.synthetic:
            raise Forbidden()
        base = self.ws.ext("base")
        known = base._known(tenant.id)
        rows = []
        for event in self._own_events(tenant.id):
            full = event.kind.startswith(OWN_KINDS)
            rows.append({"seq": event.seq, "kind": event.kind, "subject": event.subject, "at": iso(event.at),
                         "recorded_at": iso(event.recorded_at) if event.recorded_at else None,
                         "by": base.person(tenant.id, event.actor, name=event.actor_name, known=known).says,
                         "payload": event.payload if full else None,
                         "note": None if full else "Its detail is on the case's own page."})
        page = self.people_get(ctx)
        return ExportPage(
            format="deputyguard-export/1", workspace=space, exported_at=iso(self.inv.clock()),
            exported_by=base.who(tenant.id, ctx.principal),
            members=[m.model_dump() for m in page.members], events=rows, inventory_csv=self.ws.inventory_csv(ctx),
            not_included=list(OTHER_HOLDERS),
            limits=["This is the workspace's own record. It is not evidence that anything happened in another system.",
                    "Entries held by counsel, the incident team and the compliance officer are not in this export and "
                    "are not counted in it. Ask each of them for their own.",
                    "Imported source rows are summarised by the inventory, not repeated here.",
                    "Pins and views that a member keeps to themselves are not in this export.",
                    "A sign-in is a stand-in: a name is what a person typed about themselves."])


_call = lambda method: (lambda service, ctx, **a: getattr(service.workspace.ext("people"), method)(ctx, **a))  # noqa: E731

OPERATIONS: tuple[Operation, ...] = (
    Operation(
        name="people_get", path="/v1/people", permission=None, title="Show who works in this workspace",
        description="The people of this workspace with role, since when and who added them, the plan's places, the "
                    "roles there are and whether each fits the plan, and the rules that hold. Nothing here is "
                    "authentication.", call=_call("people_get")),
    Operation(
        name="person_add", path="/v1/people", permission="members.manage", method="POST",
        title="Add a person to this workspace",
        description="Record that a local stand-in works here in one role. Sends no invitation and no email. Refused "
                    "above the plan's limit on people, and for a sign-in that already holds a role here.",
        call=_call("person_add"),
        params=(Param("sign_in", "The local stand-in to add, as people_get lists it.", required=True, max_length=40),
                Param("role", "The one role it holds here.", required=True, max_length=20))),
    Operation(
        name="person_remove", path="/v1/people/{sign_in}/removal", permission="members.manage", method="POST",
        title="Remove a person from this workspace",
        description="Record that a stand-in no longer works here. What they recorded stays, with their name as it "
                    "was. Nobody removes themselves.", call=_call("person_remove"),
        params=(Param("sign_in", "The stand-in to remove.", required=True, in_path=True, max_length=40),)),
    Operation(
        name="brief_get", path="/v1/brief", permission=None, title="Show the one-page brief",
        description="One page for a reader who will not open DeputyGuard: what is not covered, what waits for a "
                    "decision and who decides it, the next legal date as this reader may see it, what changed and "
                    "what the page does not show. Needs brief.read or inventory.read. A reader who holds only the "
                    "brief gets the copy without staff names.", call=_call("brief_get"),
        params=(Param("copy", "board leaves staff names out; full keeps them where the caller may read them.", max_length=8),)),
    Operation(
        name="desk_get", path="/v1/me/desk", permission=None, title="Show what this workspace needs from me",
        description="Counts for the caller in this workspace: decisions, notices waiting, sources out of date, the "
                    "oldest item waiting on someone else, what others recorded since the caller last looked, and "
                    "their own marks. Counts only.", call=_call("desk_get")),
    Operation(
        name="mark_set", path="/v1/me/marks", permission="attention.acknowledge", method="POST",
        title="Leave a mark for myself",
        description="Record that the caller looked at this workspace, did its weekly check or has seen the "
                    "first-visit card. A weekly check also keeps this period's figures. Changes nothing else.",
        call=_call("mark_set"),
        params=(Param("mark", "looked, weekly_check or greeted.", required=True, max_length=20),)),
    Operation(
        name="trend_get", path="/v1/trend", permission=None, title="Compare this period with earlier ones",
        description="The figures kept at each weekly check beside today's. Needs brief.read or inventory.read.",
        call=_call("trend_get")),
    Operation(
        name="log_list", path="/v1/log", permission="log.read", title="Read the workspace log",
        description="Who asked for which operation, in DeputyGuard or through an assistant, about which record, and "
                    "whether it was refused. Holds no input, answer or content.", call=_call("log_list"),
        params=(Param("only", "reads, writes, refused or assistant.", max_length=12),
                Param("limit", "How many lines, newest first.", type="integer", minimum=1, maximum=500))),
    Operation(
        name="usage_get", path="/v1/usage", permission="log.read", title="Count how the product was used",
        description="Calls per day, per pseudonymous person, per part of the product. No name and no content.",
        call=_call("usage_get")),
    Operation(
        name="pilot_get", path="/v1/pilot", permission="inventory.read", title="Show the pilot's workbook",
        description="CSV templates for an evaluator, how scoring against ground truth works, what a dry run is in "
                    "this build, and the scores recorded so far.", call=_call("pilot_get")),
    Operation(
        name="pilot_score", path="/v1/pilot/scores", permission="pilot.manage", method="POST",
        title="Score the inventory against an evaluator's list",
        description="Compare rows an evaluator wrote down beforehand with what the workspace lists, and record the "
                    "counts. The rows themselves are not kept.", call=_call("pilot_score"),
        params=(Param("rows", "Rows of kind (system or ai_tool), name and expected (present or absent).", type="list",
                      required=True, maximum=200),)),
    Operation(
        name="leaving_get", path="/v1/leaving", permission="inventory.read", title="Show the plan for leaving",
        description="What an export of this workspace holds and what stays to be managed by somebody once "
                    "DeputyGuard is no longer used.", call=_call("leaving_get")),
    Operation(
        name="leaving_export", path="/v1/leaving/export", permission="members.manage",
        title="Export the workspace's own records",
        description="The workspace's recorded entries, people and inventory as one document. Entries another role "
                    "holds are listed without their content.", call=_call("leaving_export")),
)
