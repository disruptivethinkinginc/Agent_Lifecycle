"""One table of systems, counted conditions, the People lens and one record per person.

Next build, package ``inventory``. Everything a row of the inventory shows is worked out here, on the server, from
what the caller may read: its stage, its risk tier, who answers for it, whether an approval record is on file,
whether it was assessed against a rule set, when it is next reviewed, how many open items it has, and which line of
business and team it sits in. A condition is a named test of a row, counted over the rows this caller is shown and
over nothing else, so a restriction applies before anything is added up.

A person named on a system and a member of the workspace are one record once somebody says they are the same
person. That is a recorded answer, never a match of names. A sign-in in this build is a local stand-in with no
password: giving a person a role records who is meant to answer and proves nothing about who is at the keyboard.

Nothing here reaches another system. Asking for a review records the request and sends nothing.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict

from .. import accounts, entitlements, preservation
from ..authz import ROLE_PERMISSIONS, ROLE_TITLES, AuthContext, permissions_for
from ..domain import iso, normalize_name
from ..errors import Conflict, Forbidden, InvalidRequest, NotFound
from ..known import STAGES
from ..opkit import Operation, Param, Setting  # noqa: F401  (what a package declares with)
from ..service import valid_id

NAME = "inventory"
# Asking an owner for their review and saying where a system sits are the operator's work. The compliance officer
# may ask for a review as well. Neither permission reaches another system.
GRANTS: dict[str, frozenset[str]] = {
    "technician": frozenset({"reviews.ask", "placement.manage"}),
    "compliance": frozenset({"reviews.ask"}),
}
SETTINGS: tuple[Setting, ...] = ()

CONDITION_GROUPS = {
    "items": "Open items",
    "ownership": "Ownership",
    "review": "Approval and review",
    "reach": "What it can reach",
    "record": "On the record",
}
# key, label, group, what it means. The five that were groups and the seven that were Show options keep their keys.
CONDITIONS: tuple[tuple[str, str, str, str], ...] = (
    ("owner_missing", "Owner missing", "items", "An open item says nobody on the current staff list answers for it."),
    ("unreviewed_ai", "Unreviewed AI", "items", "An AI tool or app in use that no list records a review of."),
    ("material_access_change", "Material access change", "items", "It gained access that nobody has reviewed."),
    ("exit_incomplete", "Exit incomplete", "items", "It is retired on the systems list and something of it is still in place."),
    ("retired_activity_returned", "Retired activity returned", "items", "It is retired on the systems list and a source saw it act again."),
    ("nobody", "Nobody named as owner", "ownership", "No name is recorded as its owner."),
    ("owner_leaving", "Owner leaving", "ownership", "Its accountable owner has a last day on the staff list."),
    ("no_deputy", "No deputy named", "ownership", "It is in use and nobody is named as deputy."),
    ("not_reviewed", "Not reviewed", "review", "No approval is listed and no review date is recorded."),
    ("high_no_approval", "High risk, no approval record", "review", "Its risk tier is high and no approval record is on file."),
    ("approval_out_of_date", "Approval out of date", "review", "The approval on file names a version that is not the one in place."),
    ("not_assessed", "Not assessed against a rule set", "review", "No rule-set decision is recorded for it."),
    ("review_overdue", "Review overdue", "review", "Its next review date has passed."),
    ("review_asked", "Review asked for", "review", "Its owner was asked for a review and none is recorded since."),
    ("exit_plan", "No exit plan recorded", "review", "It is in use and nobody has recorded its exit plan."),
    ("outside", "Can send outside the company", "reach", "A source shows it can reach something outside the company."),
    ("sensitive", "Can reach sensitive information", "reach", "A source shows it can reach confidential or restricted information."),
    ("shared", "Shares an account", "reach", "It runs as an account another system also uses."),
    ("not_listed", "Found, not registered", "record", "A source found it and it is not on the systems list."),
    ("marked", "Marked by a person", "record", "A person marked it sensitive, out of scope or operational technology."),
    ("held", "On hold", "record", "A hold is in force for it. Nothing about why is shown here."),
)
COLUMNS: tuple[tuple[str, str], ...] = (
    ("name", "Name"), ("type", "Type"), ("stage", "Stage"), ("tier", "Risk tier"), ("owner", "Owner"),
    ("approval", "Approval"), ("rules", "Rule sets"), ("next_review", "Next review"), ("open_items", "Open items"),
    ("line", "Line of business"), ("team", "Team"), ("technical", "Technical owner"), ("deputy", "Deputy"),
    ("registered", "Registered"), ("purpose", "What it is for"), ("runs_as", "Runs as"), ("reach", "Can reach"),
    ("ai", "AI"),
)
DEFAULT = ("name", "type", "stage", "tier", "owner", "approval", "rules", "next_review", "open_items")
GROUPINGS = (("owner", "Owner"), ("team", "Team"), ("line", "Line of business"), ("tier", "Risk tier"), ("stage", "Stage"))
TIERS = {"high": "High", "medium": "Medium", "low": "Low"}
GONE = {"departed": "has left", "not_on_roster": "no longer on the staff list", "not_matched": "not on the staff list",
        "roster_unavailable": "no staff list to check against"}
STATUS = {"active": "Active", "leaving": "Leaving", "departed": "Has left", "on_leave": "On leave",
          "not_on_roster": "No longer on the staff list"}
DECISIONS = {"applies": "Applies", "does_not_apply": "Does not apply", "unknown": "Not known yet"}
NOT_RECORDED = "Not recorded"
RETIRED = ("retired", "removed")
POPULATION_RULE = ("A system is an automation, an agent or an AI tool that is registered on the systems list. A retired "
                   "system stays a system. An AI app found on computers, and anything a source found that nobody "
                   "registered, are counted beside systems and never inside them.")
RULES = {
    "approved": "Approved: an approval record is on file.",
    "assessed": "Assessed against a rule set: a rule-set decision is recorded.",
    "reviewed": "Reviewed: the owner's review (attestation) is recorded and in date.",
}
SIGN_IN_SAYS = ("a local stand-in with no password. It records who is meant to answer here and cannot prove who is "
                "at the keyboard")
NOTHING_SENT = "Nothing was sent: tell them yourself which sign-in is theirs."
# What each action is called in a sentence that says who may take it.
ACTIONS = {
    "assign": ("ownership.assign", "name owners"),
    "ask_review": ("reviews.ask", "ask for reviews"),
    "decide_rules": ("applicability.decide", "decide whether a rule set applies"),
    "place": ("placement.manage", "set a line of business or a team"),
}


class Page(BaseModel):
    """A plain answer. Each field is named where it is built."""

    model_config = ConfigDict(extra="allow")


_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _day(value: str) -> str:
    """A date as a sentence on a screen writes it: "Wed 30 Jun 2027". Fields keep the ISO date."""
    at = date.fromisoformat(value[:10])
    return f"{_DAYS[at.weekday()]} {at.day} {_MONTHS[at.month - 1]} {at.year}"


def _n(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else (many or one + 's')}"


def _join(parts: list[str], last: str = "and") -> str:
    parts = [p for p in parts if p]
    if len(parts) < 2:
        return "".join(parts)
    return ", ".join(parts[:-1]) + f" {last} " + parts[-1]


def _lower(title: str) -> str:
    return title if title.startswith("IT ") else title[0].lower() + title[1:]


def _tokens(name: str) -> list[str]:
    return [t for t in re.split(r"[^\w]+", normalize_name(name)) if t]


def alike(typed: str, held: str) -> bool:
    """Whether two names could be one person's: the family name agrees and one first name begins the other.

    It only decides who is offered as a possible match. A person answers the question; this never does.
    """
    a, b = _tokens(typed), _tokens(held)
    if not a or not b:
        return False
    if a == b:
        return True
    if len(a) < 2 or len(b) < 2 or a[-1] != b[-1]:
        return False
    return a[0].startswith(b[0]) or b[0].startswith(a[0])


def same_person_question(person) -> str:
    return f"Is this the same person as {person.display_name}{', ' + person.team if person.team else ''}?"


class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace
        self.inv = workspace.inv

    # -- shared --

    @property
    def store(self):
        return self.inv.store

    @property
    def base(self):
        return self.ws.ext("base")

    def _own(self, ctx: AuthContext, permission: str):
        """Open a workspace for a write of this package. A sample workspace is read-only whoever asks."""
        view, an = self.ws._open(ctx, permission)
        if view.tenant.synthetic:
            raise NotFound()
        return view, an

    def _role(self, ctx: AuthContext) -> str | None:
        if ctx.role:
            return ctx.role
        tenant = self.store.tenant(ctx.tenant_id)
        principal = next((p for p in tenant.principals if p.key == ctx.principal), None) if tenant else None
        return principal.role if principal else None

    @staticmethod
    def _who_may(permission: str) -> str:
        titles = [_lower(ROLE_TITLES[role]) for role in ROLE_PERMISSIONS if permission in permissions_for(role)]
        if not titles:
            return "Nobody"
        return "The " + _join([titles[0]] + [f"the {t}" for t in titles[1:]], "or")

    def _can(self, ctx: AuthContext, view, live_packs: bool) -> dict[str, dict]:
        """What this caller may do to ticked rows, and where they may not, the reason in a sentence."""
        role = self._role(ctx)
        title = ROLE_TITLES.get(role, "This")
        can: dict[str, dict] = {}
        for action, (permission, does) in ACTIONS.items():
            who = self._who_may(permission)
            if view.tenant.synthetic:
                can[action] = {"allowed": False, "why": "This is a sample workspace and it is read-only. In a workspace "
                                                         f"of your own, {_lower(who)} can {does}."}
            elif not ctx.allows(permission):
                can[action] = {"allowed": False, "why": f"The {title} role does not {does}. {who} does."}
            elif action == "decide_rules" and not self.inv.plan_allows(ctx, "compliance"):
                can[action] = {"allowed": False, "why": f"Rule sets are not part of the {view.tenant.edition} plan."}
            elif action == "decide_rules" and not live_packs:
                can[action] = {"allowed": False, "why": "No rule set is switched on in this workspace."}
            else:
                can[action] = {"allowed": True, "why": None}
        can["export"] = {"allowed": True, "why": None}
        return can

    # -- where a system sits (INV-8) --

    def _placed(self, view) -> dict[str, dict[str, tuple[str, Any]]]:
        """For each system key: the latest line of business and team anybody gave it, with the entry that said so."""
        held: dict[str, dict[str, tuple[str, Any]]] = {}
        for event in self.store.events(view.tenant.id, "system_placed"):
            if event.at > view.now:
                continue
            for field in ("line", "team"):
                if event.payload.get(field):
                    held.setdefault(event.subject, {})[field] = (event.payload[field], event)
        return held

    def _basis(self, tenant_id: str, event) -> str:
        if event.payload.get("source") == "list":
            return "From the systems list"
        return f"Entered by {self.base.who(tenant_id, event.actor, event.actor_name)}, not verified"

    def _place_of(self, view, an, agent, placed: dict, lines: dict[str, str]) -> tuple[dict, dict]:
        mine = placed.get(agent.key or agent.id, {})
        blank = {"name": None, "says": NOT_RECORDED, "basis": None}
        line, team = dict(blank), dict(blank)
        if "line" in mine:
            value, event = mine["line"]
            line = {"name": value, "says": value, "basis": self._basis(view.tenant.id, event)}
        elif agent.id in lines:
            line = {"name": lines[agent.id], "says": lines[agent.id],
                    "basis": "From what this workspace covers, as a person stated it"}
        if "team" in mine:
            value, event = mine["team"]
            team = {"name": value, "says": value, "basis": self._basis(view.tenant.id, event)}
        else:
            owner = next(s for s in an.owner_slots(agent) if s.role == "business")
            person = next((p for p in an.p.people.values() if p.id == owner.person_id), None) if owner.person_id else None
            if person is not None and person.team:
                team = {"name": person.team, "says": person.team, "basis": "Its owner's team on the staff list"}
        return line, team

    def _lines(self, view) -> dict[str, str]:
        """System id to the line of business a statement of what the workspace covers lists it under."""
        out: dict[str, str] = {}
        for part in self.ws.ext("industry")._parts(view.tenant.id).values():
            if part["kind"] == "line":
                for asset_id in part["asset_ids"]:
                    out.setdefault(asset_id, part["label"])
        return out

    def placed_in(self, view, kind: str, label: str) -> list:
        """The systems a person or a list put in a line of business of this name. Read by the statement of scope."""
        if kind != "line":
            return []
        placed, want = self._placed(view), normalize_name(label)
        return [a for a in view.agents()
                if "line" in placed.get(a.key or a.id, {}) and normalize_name(placed[a.key or a.id]["line"][0]) == want]

    def placed_from_list(self, ctx: AuthContext, rows: list) -> None:
        """Keep the line of business and team a systems list gave. Called once per import of a systems list."""
        tenant_id, now = ctx.tenant_id, self.inv.clock()
        held: dict[str, dict[str, str]] = {}
        for event in self.store.events(tenant_id, "system_placed"):
            if event.payload.get("source") == "list":
                held.setdefault(event.subject, {}).update(
                    {k: event.payload[k] for k in ("line", "team") if event.payload.get(k)})
        for row in rows:
            said = {k: v for k, v in (("line", getattr(row, "line_of_business", None)), ("team", getattr(row, "team", None)))
                    if v and held.get(row.asset_key, {}).get(k) != v}
            if said:
                self.store.append_event(tenant_id, "system_placed", subject=row.asset_key, actor=ctx.principal, at=now,
                                        payload={**said, "source": "list"})

    def placement(self, ctx: AuthContext, asset_ids: list, line_of_business: str | None = None,
                  team: str | None = None) -> Page:
        """Say which line of business and team the ticked systems sit in. A person's word."""
        view, an = self._own(ctx, "placement.manage")
        agents = self._chosen(view, asset_ids)
        line = self.ws.typed_text(line_of_business, "line_of_business", 80, required=False)
        group = self.ws.typed_text(team, "team", 80, required=False)
        if not line and not group:
            raise InvalidRequest("Give a line of business, a team, or both.")
        now = self.inv.clock()
        for agent in agents:
            self.store.append_event(view.tenant.id, "system_placed", subject=agent.key or agent.id, actor=ctx.principal,
                                    at=now, payload={**({"line": line} if line else {}),
                                                     **({"team": group} if group else {}), "source": "person"})
        what = _join([f"line of business {line}" if line else "", f"team {group}" if group else ""])
        return Page(status="recorded", placed=len(agents),
                    says=f"{_n(len(agents), 'system')} recorded under {what}. Entered by "
                         f"{self.base.who(view.tenant.id, ctx.principal)}, not verified.")

    def _chosen(self, view, asset_ids) -> list:
        if not isinstance(asset_ids, list) or not asset_ids or len(set(asset_ids)) != len(asset_ids):
            raise InvalidRequest("asset_ids must name at least one system, each once.")
        agents = {a.id: a for a in view.agents()}
        chosen = [agents.get(i) if valid_id(i, "agt") else None for i in asset_ids]
        if any(a is None for a in chosen):
            raise NotFound()
        return chosen

    # -- the table (INV-1, INV-4, INV-5) --

    def _asked(self, view) -> dict[str, Any]:
        """For each system key: the request for a review that no recorded review has answered yet, in log order."""
        asked: dict[str, Any] = {}
        for event in self.store.events(view.tenant.id):
            if event.at > view.now:
                continue
            if event.kind == "review_asked":
                asked[event.subject] = event
            elif event.kind == "asset_kept" or (event.kind == "owner_responded" and event.payload.get("next_review")) \
                    or (event.kind == "contract_recorded" and event.payload.get("review_on")):
                asked.pop(event.subject, None)
        return asked

    def _approval_cell(self, ctx, view, an, agent) -> dict:
        held = self.ws.ext("record")._approval(ctx, view, an, agent)
        cell = {"approver": held.approver, "at": held.at, "version": held.version, "detail": held.says}
        if held.state == "on_record":
            if held.in_place.matches == "no":
                return {"state": "out_of_date", "says": "Approval out of date", **cell}
            return {"state": "approved", "says": "Approved", **cell}
        if held.register_says in ("approved", "restricted"):
            return {"state": "claimed", "says": "Approval claimed, no record", **cell}
        return {"state": "none", "says": "No approval on record", **cell}

    @staticmethod
    def _app_approval(approval: str) -> dict:
        cell = {"approver": None, "at": None, "version": None, "detail": None}
        if approval in ("approved", "restricted"):
            return {"state": "claimed", "says": "Approval claimed, no record", **cell,
                    "detail": f"An approved-tools list lists it as {approval}. No approval record is on file here."}
        if approval == "prohibited":
            return {"state": "none", "says": "Listed as prohibited", **cell}
        return {"state": "none", "says": "No approval on record", **cell}

    @staticmethod
    def _rules_cell(rows: list, live: bool) -> dict:
        if not live:
            return {"state": "no_rule_set", "says": "No rule set switched on"}
        decided = [r for r in rows if r.state != "not_assessed"]
        if not decided:
            return {"state": "not_assessed", "says": "Not assessed"}
        if len(rows) == 1:
            row = rows[0]
            says = {"with_counsel": "With counsel", "disputed": "Disputed"}.get(row.state) \
                or DECISIONS.get(row.decision, "Decided")
            return {"state": row.state, "says": says}
        return {"state": "decided" if len(decided) == len(rows) else "partly",
                "says": f"{len(decided)} of {_n(len(rows), 'rule set')} assessed"}

    def _review_cell(self, an, agent, asked: dict, tenant_id: str) -> dict:
        held = self.ws._review(an, agent.key)
        cell = {"date": None, "says": NOT_RECORDED, "basis": None, "overdue": False, "asked": None, "in_date": False}
        if held is not None:
            cell.update(date=held.next_review, says=held.next_review, basis="A recorded review",
                        overdue=held.overdue, in_date=not held.overdue)
        elif agent.review_due:
            cell.update(date=agent.review_due, says=agent.review_due, basis="From the systems list",
                        overdue=agent.review_due < an.today)
        event = asked.get(agent.key) if agent.key else None
        if event is not None:
            cell["asked"] = {"due": event.payload["due"], "at": iso(event.at),
                             "by_says": self.base.who(tenant_id, event.actor, event.actor_name)}
        return cell

    def _page(self, ctx: AuthContext) -> dict:
        view, an = self.ws._open(ctx)
        tenant = view.tenant
        everything = self.ws.ext("setup").everything(ctx)
        record = self.ws.ext("record")
        agents = {a.id: a for a in view.agents()}
        findings = self.ws.findings(an)
        open_rules: dict[str, list[str]] = {}
        for finding in findings:
            if finding.subject.id:
                open_rules.setdefault(finding.subject.id, []).append(finding.rule)
        may_rules = ctx.allows("compliance.read") and self.inv.plan_allows(ctx, "compliance")
        by_asset: dict[str, list] = {}
        if may_rules:
            for row in self.ws.obligations._rows(view):
                by_asset.setdefault(row.asset["id"], []).append(row)
        live = bool(by_asset)
        holds = preservation.in_force(self.store, tenant.id, view.now)
        placed, lines, asked = self._placed(view), self._lines(view), self._asked(view)
        contracts = an.decisions.contracts if an.decisions is not None else {}
        # A system inside a part of the workspace that a person stated as left out says so beside its name.
        try:
            left_out = self.ws.ext("industry").boundary_get(ctx).assets
        except (Forbidden, NotFound):
            left_out = {}

        rows = []
        for r in everything.rows:
            agent = agents.get(r["id"]) if r["row"] == "system" else None
            found = set(open_rules.get(r["id"], ()))
            conditions = {key for key, _, group, _ in CONDITIONS if group == "items" and key in found}
            reach = r["reach"] or {}
            if reach.get("outside"):
                conditions.add("outside")
            if reach.get("sensitive"):
                conditions.add("sensitive")
            if r["shared_account"]:
                conditions.add("shared")
            if not r["owner"]["name"]:
                conditions.add("nobody")
            if not r["reviewed"]:
                conditions.add("not_reviewed")
            if r["marks"]:
                conditions.add("marked")
            row = {"id": r["id"], "row": r["row"], "name": r["name"], "kind": r["kind"], "kind_says": r["kind_says"],
                   "purpose": r["purpose"], "runs_as": r["runs_as"], "shared_account": r["shared_account"],
                   "reach": r["reach"], "ai": {"code": r["ai"]["code"], "says": r["ai"]["says"]}, "marks": r["marks"],
                   "lifecycle": r["lifecycle"], "open_items": len(open_rules.get(r["id"], ())), "hold": None,
                   "scope": None}
            if r["id"] in left_out:
                mine = left_out[r["id"]]
                row["scope"] = {"state": mine["state"], "part": mine["part"], "detail": mine["says"],
                                "says": ("Not assessed: no source connected" if mine["state"] == "no_source"
                                         else "Not assessed, by choice")}
            if agent is None:
                owner = r["owner"]
                gone = GONE.get(owner["state"]) if owner["name"] else None
                row.update(
                    registered={"is": False, "says": "Found, not registered"},
                    stage={"stage": "app", "says": "Found, not registered", "rail": None, "line": None,
                           "disagrees": False},
                    tier={"tier": None, "says": "Not a system", "basis": None, "reason": None},
                    owner={"name": owner["name"], "state": owner["state"], "technical": None, "deputy": None,
                           "leaving": None, "answering": bool(owner["name"]) and not gone,
                           "says": (f"{owner['name']} ({gone})" if gone else owner["name"]) if owner["name"] else "Nobody"},
                    approval=self._app_approval(r["approval"]),
                    rules={"state": "not_a_system", "says": "Not a system"} if may_rules else None,
                    next_review={"date": None, "says": NOT_RECORDED, "basis": None, "overdue": False, "asked": None,
                                 "in_date": False},
                    line={"name": None, "says": "Not a system", "basis": None},
                    team={"name": None, "says": NOT_RECORDED, "basis": None})
                row["conditions"] = sorted(conditions)
                rows.append(row)
                continue
            slots = {s.role: s for s in an.owner_slots(agent)}
            business = slots["business"]
            gone = GONE.get(business.roster_status) if business.name else None
            listed = agent.lifecycle == "registered"
            retired = agent.declared_lifecycle in RETIRED
            try:
                verdict = record.verdict_of(view, an, agent)
                stage = {"stage": verdict.stage, "says": verdict.stage_says, "rail": [s.state for s in verdict.rail],
                         "line": verdict.line, "disagrees": verdict.disagrees is not None}
            except Exception:                                   # noqa: BLE001  (a stage that cannot be worked out is said so)
                stage = {"stage": None, "says": NOT_RECORDED, "rail": None, "line": None, "disagrees": False}
            if not listed:
                stage = {**stage, "stage": "found", "says": "Found, not registered"}
            tier = agent.risk_class if agent.risk_class in TIERS else None
            approval = self._approval_cell(ctx, view, an, agent)
            review = self._review_cell(an, agent, asked, tenant.id)
            line, team = self._place_of(view, an, agent, placed, lines)
            row.update(
                registered={"is": listed, "says": ("Registered" + (f" ({agent.declared_lifecycle})" if listed and agent.declared_lifecycle not in (None, "active") else ""))
                            if listed else "Found, not registered"},
                stage=stage,
                tier={"tier": tier, "says": TIERS.get(tier, NOT_RECORDED),
                      "basis": "Risk class on the systems list" if tier else None, "reason": None},
                owner={"name": business.name, "state": business.roster_status, "person_id": business.person_id,
                       "technical": slots["technical"].name, "deputy": slots["backup"].name,
                       "leaving": business.end_date if business.roster_status == "leaving" else None,
                       "answering": bool(business.name) and not gone,
                       "says": (f"{business.name} ({gone})" if gone else business.name) if business.name else "Nobody"},
                approval=approval, rules=self._rules_cell(by_asset.get(agent.id, []), live) if may_rules else None,
                next_review=review, line=line, team=team)
            if not listed:
                conditions.add("not_listed")
            if business.roster_status == "leaving":
                conditions.add("owner_leaving")
            if listed and not retired and not slots["backup"].name:
                conditions.add("no_deputy")
            if tier == "high" and approval["state"] != "approved":
                conditions.add("high_no_approval")
            if approval["state"] == "out_of_date":
                conditions.add("approval_out_of_date")
            if may_rules and live and row["rules"]["state"] == "not_assessed":
                conditions.add("not_assessed")
            if review["overdue"]:
                conditions.add("review_overdue")
            if review["asked"]:
                conditions.add("review_asked")
            if self.ws.contracts._contracted(agent) and agent.key not in contracts:
                conditions.add("exit_plan")
            if agent.id in holds:
                conditions.add("held")
                row["hold"] = preservation.reference(tenant.id, agent.id)
            row["conditions"] = sorted(conditions)
            rows.append(row)

        offered = [c for c in CONDITIONS if c[0] != "not_assessed" or may_rules]
        counts = Counter(key for row in rows for key in row["conditions"])
        conditions = [{"key": key, "label": label, "group": group, "group_says": CONDITION_GROUPS[group],
                       "count": counts[key], "says": says} for key, label, group, says in offered]
        columns = [{"key": key, "label": label} for key, label in COLUMNS if key != "rules" or may_rules]
        default = list(DEFAULT) if may_rules else [c for c in DEFAULT if c != "rules"] + ["team"]
        packs = []
        if may_rules:
            from ..obligations import ACTIVITIES, CATALOGUE

            for pack in dict.fromkeys(r.pack for held in by_asset.values() for r in held):
                packs.append({"pack": pack, "title": CATALOGUE[pack]["title"],
                              "covers": [{"activity": a, "says": ACTIVITIES[a]} for a in CATALOGUE[pack]["covers"]]})
        return {
            "view": view, "an": an, "rows": rows, "conditions": conditions,
            "columns": {"all": columns, "default": default},
            "measures": self._measures(ctx, view, rows, may_rules, live, everything.sources),
            "groupings": [{"key": key, "label": label} for key, label in GROUPINGS],
            "can": self._can(ctx, view, live), "people": everything.people, "rule_sets": packs,
            "stages": [done for _, done, _ in STAGES], "download": everything.download,
        }

    def _measures(self, ctx: AuthContext, view, rows: list, may_rules: bool, live: bool, sources: dict) -> dict:
        registered = [r for r in rows if r["row"] == "system" and r["registered"]["is"]]
        found = sum(1 for r in rows if r["row"] == "system" and not r["registered"]["is"])
        apps = sum(1 for r in rows if r["row"] == "app")
        retired = sum(1 for r in registered if r["lifecycle"] in RETIRED)
        n = len(registered)
        of = _n(n, "system")
        parts = [of] + ([f"{found} found and not registered"] if found else []) + ([_n(apps, "AI app")] if apps else [])
        population = {
            "label": "Systems", "figure": n,
            "says": ("No system is registered yet." if not n else
                     f"{of}: registered automations, agents and AI tools. "
                     + ("None of them is retired." if not retired else
                        f"{retired} of them {'is' if retired == 1 else 'are'} retired and still counted.")),
            "rule": POPULATION_RULE,
            "beside": [
                {"key": "rows", "figure": len(rows), "says": f"{_n(len(rows), 'inventory row')}: {_join(parts)}."},
                {"key": "not_retired", "figure": n - retired,
                 "says": f"{_n(n - retired, 'system')} not retired. An exit plan is kept for each automation and agent "
                         "among them."},
                {"key": "found", "figure": found,
                 "says": f"{found} found by a source and not registered. Not a system until somebody registers it."},
                {"key": "apps", "figure": apps,
                 "says": f"{_n(apps, 'AI app')} found on computers. An app is not a system."},
            ]}
        approved = sum(1 for r in registered if r["approval"]["state"] in ("approved", "out_of_date"))
        reviewed = sum(1 for r in registered if r["next_review"]["in_date"])
        measures = {
            "population": population,
            "approved": {"label": "Approved", "figure": approved, "of": n, "says": f"{approved} of {of} approved",
                         "rule": RULES["approved"]},
            "reviewed": {"label": "Reviewed", "figure": reviewed, "of": n, "says": f"{reviewed} of {of} reviewed",
                         "rule": RULES["reviewed"]},
        }
        if may_rules:
            assessed = sum(1 for r in registered if r["rules"]["state"] not in ("not_assessed", "no_rule_set"))
            measures["assessed"] = {
                "label": "Assessed", "figure": assessed, "of": n, "rule": RULES["assessed"],
                "says": (f"{assessed} of {of} assessed against a rule set" if live else
                         "No rule set is switched on, so no system is assessed against one")}
        else:
            title = ROLE_TITLES.get(self._role(ctx))
            measures["assessed"] = {
                "label": "Assessed", "figure": None, "of": n, "rule": RULES["assessed"],
                "says": (f"Rule sets are not part of the {view.tenant.edition} plan" if ctx.allows("compliance.read") else
                         f"Rule-set decisions are not shown to {'the ' + _lower(title) + ' role' if title else 'this sign-in'}. "
                         "The compliance officer reads them.")}
        expected, connected, current = sources["expected"], sources["connected"], sources["current"]
        measures["coverage"] = {
            "label": "Coverage", "figure": connected if expected else None, "of": expected,
            "says": ("No source is expected yet" if not expected else
                     f"{connected} of {_n(expected, 'expected source')} connected, "
                     + ("none current" if connected and not current else "all current" if current == connected
                        else f"{current} current")),
            "rule": "A source is expected once a list of its kind was added or a connection was set up. Current means "
                    "its latest extract is inside the freshness window."}
        return measures

    def systems(self, ctx: AuthContext) -> Page:
        page = self._page(ctx)
        view = page.pop("view")
        page.pop("an")
        return Page(workspace={"id": view.tenant.id, "label": view.tenant.label, "synthetic": view.tenant.synthetic,
                               "edition": view.tenant.edition}, as_of=iso(view.now), **page)

    def measures(self, ctx: AuthContext) -> Page:
        """The one population, the three measures and the coverage sentence, for any screen that states one."""
        page = self._page(ctx)
        return Page(**page["measures"], as_of=iso(page["view"].now), conditions=page["conditions"])

    # -- asking an owner for their review (INV-6) --

    def reviews_ask(self, ctx: AuthContext, asset_ids: list, due: str) -> Page:
        """Ask the accountable owner of each ticked system for their review by a date. It is recorded; nothing is sent."""
        view, an = self._own(ctx, "reviews.ask")
        agents = self._chosen(view, asset_ids)
        when = self.ws.future_date(due, "due")
        now, asked, refused = self.inv.clock(), [], []
        for agent in agents:
            name = agent.display_name or agent.key or "A system with no name"
            owner = an.accountable(agent) if agent.lifecycle == "registered" and agent.key else None
            if owner is None:
                refused.append({"id": agent.id, "name": name, "reason": "nobody answers for it"})
                continue
            person = next(p for p in an.p.people.values() if p.id == owner.person_id)
            self.store.append_event(view.tenant.id, "review_asked", subject=agent.key, actor=ctx.principal, at=now,
                                    payload={"due": when, "person_ref": person.person_id})
            asked.append({"id": agent.id, "name": name, "owner": owner.name})
        says = (f"A review was asked of the owners of {_n(len(asked), 'system')}, due {_day(when)}." if asked
                else "No review was asked for.")
        if refused:
            says += (f" {_n(len(refused), 'system')} {'was' if len(refused) == 1 else 'were'} left out: nobody on the "
                     "current staff list answers for " + ("it." if len(refused) == 1 else "them."))
        says += " Nothing was sent: it waits on each owner's page and on the system's record."
        return Page(status="recorded", asked=len(asked), systems=asked, refused=refused, due=when, says=says)

    # -- the People lens and the person record (INV-7, PPL-1) --

    def _links(self, view) -> dict[str, str]:
        """Sign-in to staff reference, for sign-ins that are members today."""
        members = self.store.members(view.tenant.id)
        return {member: ref for member, ref in self.ws.ext("record")._links(view).items() if member in members}

    def _access(self, view, person, links: dict[str, str] | None = None) -> dict | None:
        if view.tenant.synthetic:
            return None                 # a sample sign-in stands for a role, never for a person on the staff list
        links = self._links(view) if links is None else links
        member = next((m for m, ref in links.items() if ref == person.person_id), None)
        if member is None:
            return None
        role = self.store.members(view.tenant.id)[member]
        account = self.store.account_by_key(member)
        label = account.label if account else member
        title = ROLE_TITLES.get(role, role)
        return {"role": role, "title": title, "sign_in": label, "key": member,
                "says": f"{person.display_name} holds the {title} role here and signs in as {label}, {SIGN_IN_SAYS}."}

    def member_people(self, view, keys: list[str], names: dict[str, str | None]) -> dict[str, dict]:
        """For the members page: the person each member was said to be, or the one a person is asked about."""
        out = {key: {"person": None, "proposed": None} for key in keys}
        if view.tenant.synthetic:
            return out
        links = self._links(view)
        people = self.ws._visible_people(view)
        by_ref = {p.person_id: p for p in people}
        taken = set(links.values())
        for key in keys:
            person = by_ref.get(links.get(key, ""))
            if person is not None:
                out[key]["person"] = {"id": person.id, "name": person.display_name}
                continue
            name = names.get(key)
            same = [p for p in people if name and normalize_name(p.display_name) == normalize_name(name)
                    and p.person_id not in taken]
            if len(same) == 1:
                out[key]["proposed"] = {"id": same[0].id, "name": same[0].display_name,
                                        "says": same_person_question(same[0])}
        return out

    def _person(self, view, person_id: str):
        person = next((p for p in self.ws._visible_people(view) if p.id == person_id), None) \
            if valid_id(person_id, "per") else None
        if person is None:
            raise NotFound()
        return person

    def _person_row(self, view, an, person, held: dict, items: Counter, links: dict) -> dict:
        state = an.person_state(person)
        mine = held.get(person.id, {"business": [], "technical": [], "backup": []})
        every = {a.id for role in mine.values() for a in role}
        return {
            "id": person.id, "name": person.display_name, "team": person.team,
            "staff_id": None if person.person_id.startswith("name-") else person.person_id,
            "state": state, "status_says": STATUS.get(state, state.replace("_", " ").capitalize()),
            "leaving": person.end_date if state == "leaving" else None, "end_date": person.end_date,
            "systems": {"accountable": len(mine["business"]), "technical": len(mine["technical"]),
                        "deputy": len(mine["backup"]), "total": len(every)},
            "open_items": sum(items[i] for i in every) + items[person.id],
            "access": self._access(view, person, links),
        }

    def _held(self, view, an) -> dict[str, dict[str, list]]:
        held: dict[str, dict[str, list]] = {}
        for agent in self.ws._registered(view):
            for slot in an.owner_slots(agent):
                if slot.person_id:
                    held.setdefault(slot.person_id, {"business": [], "technical": [], "backup": []})[slot.role].append(agent)
        return held

    def people(self, ctx: AuthContext) -> Page:
        view, an = self.ws._open(ctx)
        held = self._held(view, an)
        items = Counter(f.subject.id for f in self.ws.findings(an) if f.subject.id)
        links = self._links(view)
        linked = set(links.values())
        rows, others = [], 0
        for person in sorted(self.ws._visible_people(view), key=lambda p: (normalize_name(p.display_name), p.person_id)):
            typed = person.person_id.startswith("name-")
            if person.id in held or person.person_id in linked or typed:
                rows.append(self._person_row(view, an, person, held, items, links))
            else:
                others += 1
        may = ctx.allows("inventory.import") and not view.tenant.synthetic
        return Page(
            workspace={"id": view.tenant.id, "label": view.tenant.label, "synthetic": view.tenant.synthetic},
            people=rows, others=others, as_of=iso(view.now),
            others_says=(f"{_n(others, 'more person', 'more people')} on the staff list "
                         f"{'is' if others == 1 else 'are'} named on no system and {'is' if others == 1 else 'are'} "
                         "not listed here." if others else None),
            can_add=may,
            why_not=None if may else (
                "This is a sample workspace and it is read-only. In a workspace of your own, the IT operator adds a "
                "person." if view.tenant.synthetic else
                f"The {ROLE_TITLES.get(self._role(ctx), 'This')} role does not add a person. The IT operator does."),
            can_give=ctx.allows("members.manage") and not view.tenant.synthetic,
            roles=self._role_choices(), sign_ins=self._free_sign_ins(ctx, view),
            says="Everyone named on a system, with what they answer for. Open a name for the one record of that person.")

    @staticmethod
    def _role_choices() -> list[dict]:
        return [{"role": role, "title": ROLE_TITLES[role]} for role in accounts.ROLES]

    def _free_sign_ins(self, ctx: AuthContext, view) -> list[dict]:
        if view.tenant.synthetic or not ctx.allows("members.manage"):
            return []
        current = self.store.members(view.tenant.id)
        return [{"key": key, "label": label, "name": self.store.account_by_key(key).name}
                for key, label in accounts.OPERATORS
                if self.store.account_by_key(key) is not None and key not in current]

    def _system_line(self, view, an, agent, asked: dict) -> dict:
        review = self._review_cell(an, agent, asked, view.tenant.id)
        try:
            stage = self.ws.ext("record").verdict_of(view, an, agent).stage_says
        except Exception:                                       # noqa: BLE001
            stage = NOT_RECORDED
        return {"id": agent.id, "name": agent.display_name or agent.key or "No name recorded", "stage": stage,
                "lifecycle": agent.declared_lifecycle, "next_review": review, "console": f"/#/asset/{agent.id}"}

    def person_record(self, ctx: AuthContext, person_id: str) -> Page:
        """One person: what they are named on, role by role, the access they hold here and what they attested."""
        view, an = self.ws._open(ctx)
        person = self._person(view, person_id)
        held = self._held(view, an).get(person.id, {"business": [], "technical": [], "backup": []})
        items = Counter(f.subject.id for f in self.ws.findings(an) if f.subject.id)
        links, asked = self._links(view), self._asked(view)
        row = self._person_row(view, an, person, {person.id: held}, items, links)

        def listed(agents):
            return [self._system_line(view, an, a, asked)
                    for a in sorted(agents, key=lambda a: ((a.display_name or a.key or "").casefold(), a.id))]

        me = self.ws.ext("record").linked_person(view, an, ctx.principal)
        yours = me is not None and me.id == person.id
        keys = {a.key: a for a in held["business"] if a.key}
        attestations = []
        for event in self.store.events(view.tenant.id, "asset_kept"):
            agent = keys.get(event.subject)
            if agent is None or event.at > view.now:
                continue
            own = bool(event.payload.get("own"))
            stored = self.base.recorded(view.tenant.id, event)
            attestations.append({
                "asset": {"id": agent.id, "name": agent.display_name or agent.key}, "own": own,
                "next_review": event.payload["next_review"], "at": stored.at, "recorded_at": stored.recorded_at,
                "by_says": (f"{event.payload.get('name') or person.display_name}, under their own sign-in. Not verified."
                            if own else f"Recorded by {stored.by_says} on their behalf. Not verified.")})
        state = an.person_state(person)
        # A sign-in is tied to anybody still on the staff list, a leaver included: what they answer until they go
        # is then recorded as their own. A role is given only to somebody who is staying.
        can_tie = (ctx.allows("members.manage") and not view.tenant.synthetic and row["access"] is None
                   and state in ("active", "on_leave", "leaving"))
        can_give = can_tie and state != "leaving"
        return Page(
            workspace={"id": view.tenant.id, "label": view.tenant.label, "synthetic": view.tenant.synthetic},
            person=row, yours=yours, access=row["access"],
            systems={"accountable": listed(held["business"]), "technical": listed(held["technical"]),
                     "deputy": listed(held["backup"])},
            attestations=attestations[::-1],
            sign_ins=self._free_sign_ins(ctx, view) if can_give else [], roles=self._role_choices(),
            members=[{"key": key, "label": (self.store.account_by_key(key).label if self.store.account_by_key(key) else key),
                      "title": ROLE_TITLES.get(role, role)}
                     for key, role in self.store.members(view.tenant.id).items() if key not in links] if can_tie else [],
            can={"give_access": can_give, "tie": can_tie, "attest": yours and ctx.allows("ownership.answer") and bool(held["business"])},
            access_says=(row["access"]["says"] if row["access"] else
                         "No sign-in is tied to this person. A sample's invented people hold none: in a workspace of "
                         "your own, the IT operator gives a person a role from this page." if view.tenant.synthetic else
                         "No sign-in is tied to this person, so their answers are recorded by someone else on their "
                         "behalf."),
            sign_in_says=f"A sign-in in this build is {SIGN_IN_SAYS}.", as_of=iso(view.now))

    # -- one add flow (PPL-3) and access from the record (PPL-4) --

    def _check_access(self, tenant, sign_in, role) -> None:
        """Refuse what cannot be given before anything is stored, so that a refusal leaves nothing half done."""
        store = self.store
        if role is None:
            if not isinstance(sign_in, str) or sign_in not in store.members(tenant.id):
                raise InvalidRequest("sign_in must be a sign-in that already holds a role here. To give a role as well, "
                                     "name the role.")
            return
        if role not in accounts.ROLES:
            raise InvalidRequest("role is not a role of this build.")
        if not isinstance(sign_in, str) or store.account_by_key(sign_in) is None:
            raise InvalidRequest("Choose which local sign-in is theirs. A role is held by a sign-in.")
        held = store.members(tenant.id).get(sign_in)
        if held is not None:
            raise Conflict(f"That sign-in is already here as {ROLE_TITLES.get(held, held)}. A sign-in holds one role "
                           "in a workspace.")
        allowed, seats = entitlements.limit(tenant.edition, "technicians"), accounts.seats_used(store.members(tenant.id))
        if role not in accounts.UNCOUNTED_ROLES and allowed is not None and seats >= allowed:
            raise entitlements.exceeded(tenant.edition, "technicians", "This plan has one person per workspace.",
                                        used=seats)

    def _give(self, ctx: AuthContext, tenant, person, sign_in: str, role: str | None) -> tuple[str, dict, str]:
        store, now = self.store, self.inv.clock()
        if role is not None:
            accounts.grant(store, tenant.id, sign_in, role, actor=ctx.principal, now=now)
        store.append_event(tenant.id, "owner_linked", subject=person.person_id, actor=ctx.principal, at=now,
                           payload={"member": sign_in})
        held = store.members(tenant.id)[sign_in]
        title, label = ROLE_TITLES.get(held, held), store.account_by_key(sign_in).label
        access = {"role": held, "title": title, "sign_in": label, "key": sign_in}
        if role is not None:
            return "given", access, (f"{person.display_name} now has the {title} role and signs in as {label}, "
                                     f"{SIGN_IN_SAYS}. {NOTHING_SENT}")
        return "linked", access, (f"{label} is recorded as {person.display_name}'s sign-in, by "
                                  f"{self.base.who(tenant.id, ctx.principal)}. It is {SIGN_IN_SAYS}.")

    def access_give(self, ctx: AuthContext, person_id: str, sign_in: str, role: str | None = None) -> Page:
        """Say that a sign-in is this person's, and with a role, give them that role. A recorded answer."""
        view, an = self._own(ctx, "members.manage")
        person = self._person(view, person_id)
        state = an.person_state(person)
        if state not in ("active", "on_leave", "leaving"):
            raise InvalidRequest("That person is not on the current staff list, so no sign-in is tied to them.")
        if role is not None and state == "leaving":
            raise InvalidRequest("That person is leaving, so no role is given to them.")
        self._check_access(view.tenant, sign_in, role)
        status, access, says = self._give(ctx, view.tenant, person, sign_in, role)
        return Page(status=status, person={"id": person.id, "name": person.display_name}, access=access, says=says)

    def person_add(self, ctx: AuthContext, name: str, team: str | None = None, same_as: str | None = None,
                   role: str | None = None, sign_in: str | None = None) -> Page:
        """Add a person. An existing record that could be the same person is offered first, and a person answers."""
        view, an = self._own(ctx, "inventory.import")
        setup = self.ws.ext("setup")
        typed = setup._text(name, "name", 120)
        group = setup._text(team, "team", 80, required=False)
        wants_access = role is not None or sign_in is not None
        if wants_access:
            self.inv.require(ctx, "members.manage")
            if role is None:
                raise InvalidRequest("Name the role this person is given, or leave the sign-in out.")
            self._check_access(view.tenant, sign_in, role)
        people = self.ws._visible_people(view)
        matches = [p for p in people if alike(typed, p.display_name)]
        matches.sort(key=lambda p: (normalize_name(p.display_name) != normalize_name(typed),
                                    normalize_name(p.display_name), p.person_id))
        if same_as is None and matches:
            return Page(status="match", name=typed, team=group, matches=[
                {"id": p.id, "name": p.display_name, "team": p.team,
                 "exact": normalize_name(p.display_name) == normalize_name(typed), "says": same_person_question(p)}
                for p in matches[:5]],
                says="Somebody like this is already here. Say whether it is the same person. Nothing was added.")
        if same_as is not None and same_as != "new":
            person = self._person(view, same_as)
            says = f"{person.display_name} is already here. Nothing was added."
            access = self._access(view, person)
            if wants_access:
                if an.person_state(person) not in ("active", "on_leave"):
                    raise InvalidRequest("That person has left or is leaving, so no role is given to them.")
                _, access, given = self._give(ctx, view.tenant, person, sign_in, role)
                says = f"{person.display_name} is already here, so nobody was added. {given}"
            return Page(status="found", person={"id": person.id, "name": person.display_name, "team": person.team},
                        access=access, says=says)
        made = setup.typed_person(ctx, typed, group)             # the same name exactly is refused there
        person = self._person(self.inv.view(ctx), made.person["id"])
        access, says = None, made.says
        if wants_access:
            _, access, given = self._give(ctx, view.tenant, person, sign_in, role)
            says = f"{made.says} {given}"
        return Page(status="added", person={"id": person.id, "name": person.display_name, "team": person.team},
                    access=access, says=says)

    def attest(self, ctx: AuthContext, asset_id: str, next_review: str) -> Page:
        """The accountable owner's own review of a system they answer for, under the sign-in tied to them."""
        view, an = self.ws._open(ctx, "ownership.answer")
        when = self.ws.future_date(next_review, "next_review")
        agent = self.ws._agent(view, asset_id)
        person = self.ws.ext("record").linked_person(view, an, ctx.principal)
        owner = an.accountable(agent) if agent.lifecycle == "registered" and agent.key else None
        if person is None or owner is None or owner.person_id != person.id:
            raise Forbidden()           # an owner attests for a system they are accountable for, and for no other
        self.store.append_event(view.tenant.id, "asset_kept", subject=agent.key, actor=ctx.principal,
                                at=self.inv.clock(),
                                payload={"next_review": when, "own": True, "name": person.display_name})
        name = agent.display_name or agent.key
        return Page(status="recorded", asset={"id": agent.id, "name": name}, next_review=when,
                    says=f"Recorded under {person.display_name}'s own sign-in: {name} was reviewed and is kept. Next "
                         f"review {_day(when)}. Entered by {person.display_name}, not verified.")


def _call(method: str):
    return lambda service, ctx, **a: getattr(service.workspace.ext(NAME), method)(ctx, **a)


_WRITES_NOTHING_ELSE = " Recorded in this workspace's own log. Nothing is sent and no other system is changed."
_IDS = Param("asset_ids", "Systems, from inventory_systems.", type="strings", required=True, maximum=200)
_PERSON = Param("person_id", "A person, from inventory_people.", required=True, in_path=True, max_length=64)

OPERATIONS: tuple[Operation, ...] = (
    Operation(name="inventory_systems", path="/v1/inventory/systems", permission="inventory.read",
              title="List every system with what its row must show",
              description="One row per system and per AI app: stage, risk tier, who answers for it, approval, rule "
                          "sets, next review, open items, line of business and team. With every condition counted "
                          "over the rows this caller is shown, the one population, three measures and the coverage "
                          "sentence.", call=_call("systems")),
    Operation(name="inventory_measures", path="/v1/inventory/measures", permission="inventory.read",
              title="State the population, the three measures and the coverage sentence",
              description="How many systems there are and what is counted beside them; how many are approved, "
                          "assessed against a rule set and reviewed, each with its one definition; and how many "
                          "expected sources are connected and current.", call=_call("measures")),
    Operation(name="inventory_people", path="/v1/inventory/people", permission="inventory.read",
              title="List everyone named on a system",
              description="Each person with their team, status, last day, the systems they answer for by role, open "
                          "items and the role they hold here, if any.", call=_call("people")),
    Operation(name="person_record", path="/v1/people/records/{person_id}", permission="inventory.read",
              title="Show one person's record",
              description="The systems a person is accountable for, technical owner of and deputy for, the role they "
                          "hold in this workspace and what was attested for their systems.",
              call=_call("person_record"), params=(_PERSON,)),
    Operation(name="person_record_add", path="/v1/people/records", permission="inventory.import", method="POST",
              title="Add a person",
              description="Add a person who is on no staff list yet. Where somebody like them is already listed the "
                          "answer is a question, and nothing is added until a person says same or new. With a role "
                          "and a local sign-in, the person is given that role too." + _WRITES_NOTHING_ELSE,
              call=_call("person_add"),
              params=(Param("name", "The person's name.", required=True, max_length=120),
                      Param("team", "Their team.", max_length=80),
                      Param("same_as", "A person's identifier to say it is them, or new.", max_length=64),
                      Param("role", "A role to give them here.", max_length=20),
                      Param("sign_in", "The local stand-in that is theirs. Needed with a role.", max_length=40))),
    Operation(name="person_access_give", path="/v1/people/records/{person_id}/access", permission="members.manage",
              method="POST", title="Give a person a role, or say which sign-in is theirs",
              description="With a role: the local stand-in is added to the workspace in that role and recorded as "
                          "this person's. Without: a sign-in that already holds a role is recorded as this "
                          "person's. A stand-in has no password." + _WRITES_NOTHING_ELSE,
              call=_call("access_give"),
              params=(_PERSON, Param("sign_in", "The local stand-in.", required=True, max_length=40),
                      Param("role", "The role to give. Leave out to tie an existing member.", max_length=20))),
    Operation(name="reviews_ask", path="/v1/inventory/reviews/ask", permission="reviews.ask", method="POST",
              title="Ask owners for their review",
              description="Ask the accountable owner of each named system for their review by a date. A system "
                          "nobody answers for is left out and said so." + _WRITES_NOTHING_ELSE,
              call=_call("reviews_ask"),
              params=(_IDS, Param("due", "The date the review is due, YYYY-MM-DD.", required=True, max_length=10))),
    Operation(name="systems_place", path="/v1/inventory/placement", permission="placement.manage", method="POST",
              title="Set a line of business and a team",
              description="Record which line of business, which team, or both, the named systems sit in. A person's "
                          "word, shown as entered and not verified." + _WRITES_NOTHING_ELSE,
              call=_call("placement"),
              params=(_IDS, Param("line_of_business", "The line of business.", max_length=80),
                      Param("team", "The team.", max_length=80))),
    Operation(name="review_attest", path="/v1/assets/{asset_id}/attestation", permission="ownership.answer",
              method="POST", title="Record my own review of a system I answer for",
              description="The accountable owner's review, under the sign-in an IT operator tied to them, with the "
                          "date of the next one. Only for a system that names them." + _WRITES_NOTHING_ELSE,
              call=_call("attest"),
              params=(Param("asset_id", "The system, from agents_list.", required=True, in_path=True, max_length=64),
                      Param("next_review", "The date of the next review, YYYY-MM-DD.", required=True, max_length=10))),
)
