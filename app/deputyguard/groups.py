"""Groups: the five default groups, one per rule, and the views people save for themselves or for everyone.

A group is a view. Its members are worked out from current evidence every time it is read, so a
group never goes out of date and never holds a copy of anything. A saved view keeps how the systems
table was set: which of its counted conditions hold, the words and the type it was filtered by, its
order, its grouping and its columns. An older saved group is a short rule over a fixed vocabulary: a
subject (assets or applications) and up to five conditions, each a field, ``is`` or ``is_not``, and a
value from that field's list. It is the same record and opens as a view. Nothing a caller sends is
ever evaluated: keys come from fixed lists, and the words are compared as text.

A private view is its maker's alone: nobody else is told that it exists. A shared one is read by
everyone who reads the inventory, each over the rows they may open. A view that rests on something a
reader is not offered is left out for them, and its name never tells them of a record they may not
open (see ``_telling``).

Saving or removing a view changes which views exist. It changes no asset, application or finding.
"""
from __future__ import annotations

import secrets
import unicodedata

from pydantic import BaseModel

from .analysis import Analysis
from .authz import AuthContext, context_for_principal
from .errors import Forbidden, InvalidRequest, NotFound, ServiceError
from .findings import Finding
from .domain import make_id
from .service import View, valid_id
from .textmatch import bare
from .workspace import Context

RULE_GROUPS = (("owner_missing", "Owner missing"), ("unreviewed_ai", "Unreviewed AI"),
               ("material_access_change", "Material access change"), ("exit_incomplete", "Exit incomplete"),
               ("retired_activity_returned", "Retired activity returned"))
RULES = tuple(rule for rule, _ in RULE_GROUPS)
OPS = ("is", "is_not")
VOCABULARY: dict[str, dict[str, tuple[str, ...]]] = {
    "asset": {
        "type": ("tool", "automation", "agent"),
        "approval": ("approved", "restricted", "prohibited", "unreviewed"),
        "lifecycle": ("proposed", "active", "retiring", "retired", "removed"),
        "risk": ("low", "medium", "high", "unclassified"),
        "owner": ("active", "leaving", "departed", "on_leave", "not_on_roster", "not_matched", "name_only",
                  "unassigned", "roster_unavailable"),
        "finding": RULES + ("none",),
    },
    "application": {
        "ai": ("yes", "no"),
        "approval": ("approved", "restricted", "prohibited", "unreviewed"),
        "installed": ("yes", "no"),
        "finding": RULES + ("none",),
    },
}
MAX_CONDITIONS, MAX_GROUPS, NAME_LIMIT = 5, 20, 60
RULES_ONLY = {"not_assessed"}         # conditions that rest on rule-set decisions, which not every role reads
MAX_PRIVATE = 20                    # for each person, so that nobody's limit tells them of another's private views
BLANK = {"c": [], "q": "", "type": "", "sort": "", "dir": "asc", "group": "", "cols": []}
# An older rule in the words a person would use for it.
SUBJECT_SAYS = {"asset": "Systems", "application": "Applications"}
FIELD_SAYS = {"type": "type", "approval": "approval", "lifecycle": "place in its life", "risk": "risk", "owner": "owner",
              "finding": "open item", "ai": "AI features", "installed": "installed on a computer"}
VALUE_SAYS = {"not_on_roster": "no longer on the staff list", "not_matched": "not matched to the staff list",
              "name_only": "a name only", "unassigned": "nobody named", "roster_unavailable": "no staff list to check",
              "departed": "has left", "owner_missing": "owner missing", "unreviewed_ai": "AI nobody has reviewed",
              "material_access_change": "access that changed", "exit_incomplete": "exit plan incomplete",
              "retired_activity_returned": "ran after it was retired", "unclassified": "not classified",
              "unreviewed": "not reviewed"}


class Condition(BaseModel):
    field: str
    op: str
    value: str


class Member(BaseModel):
    type: str                        # asset | application | person
    id: str | None
    name: str | None


class GroupView(BaseModel):
    id: str
    name: str
    kind: str                        # default | saved
    rule: str | None                 # the rule a default group follows
    subject: str | None              # asset | application, for a saved group
    definition: list[Condition] | None
    count: int
    members: list[Member]


class GroupsPage(BaseModel):
    context: Context
    groups: list[GroupView]
    vocabulary: dict[str, dict[str, list[str]]]
    operators: list[str]
    can_save: bool


class GroupSaved(BaseModel):
    group: GroupView


class GroupRemoved(BaseModel):
    removed: str


class Groups:
    def __init__(self, workspace) -> None:
        self.ws, self.inv = workspace, workspace.inv

    def _saved(self, tenant_id: str) -> dict[str, dict]:
        """Every saved view by id: how it was last set, who made it first and whether it is shared."""
        saved: dict[str, dict] = {}
        for event in self.inv.store.events(tenant_id):
            if event.kind in ("group_saved", "view_saved"):
                held = saved.get(event.subject)
                p = event.payload
                saved[event.subject] = {
                    "name": p["name"], "subject": p.get("subject"), "all": p.get("all") or [],
                    "table": {**BLANK, **(p.get("table") or {})}, "shared": event.kind == "group_saved",
                    "by": held["by"] if held else event.actor, "by_name": held["by_name"] if held else event.actor_name}
            elif event.kind in ("group_removed", "view_removed"):
                saved.pop(event.subject, None)
        return saved

    # -- what a reader is told of a view --

    def _rules_role(self, ctx: AuthContext) -> bool:
        return ctx.allows("compliance.read")

    def _telling(self, ctx: AuthContext) -> set[str]:
        """The references and titles of records this caller may open and some reader of the inventory may not."""
        return self.ws.ext("find").restricted_terms(ctx)

    def _maker(self, tenant_id: str, key: str) -> AuthContext | None:
        try:
            return context_for_principal(self.inv.store, key, workspace=tenant_id)
        except ServiceError:
            return None                       # no longer a member: what they could open is not known any more

    def held(self, ctx: AuthContext) -> dict[str, dict]:
        """The saved views this reader is told of, each with the name they may read. Nothing says one was left out."""
        saved = {i: v for i, v in self._saved(ctx.tenant_id).items() if v["shared"] or v["by"] == ctx.principal}
        mine: set[str] | None = None
        told: dict[str, set[str]] = {}
        shown = {}
        for view_id, held in saved.items():
            if not self._rules_role(ctx) and RULES_ONLY & set(held["table"]["c"]):
                continue
            maker = held["by"]
            if maker != ctx.principal:
                # Sharing refuses a name that tells something. A record opened since may have made it tell something.
                if maker not in told:
                    who = self._maker(ctx.tenant_id, maker)
                    told[maker] = self._telling(who) if who else set()
                if told[maker]:
                    mine = self._telling(ctx) if mine is None else mine
                    closed = told[maker] - mine
                    if names_one(held["table"]["q"], closed):
                        continue
                    if names_one(held["name"], closed):
                        held = {**held, "name": self._plain_name(held)}
            shown[view_id] = held
        return shown

    def held_for(self, ctx: AuthContext) -> int:
        return len(self.held(ctx))

    @staticmethod
    def _plain_name(held: dict) -> str:
        """A name made of what the view shows, for a reader whom its own name would tell too much."""
        from .ext.inventory import CONDITIONS
        labels = {key: label for key, label, _, _ in CONDITIONS}
        if held["subject"]:
            return rule_says(held["subject"], held["all"])
        return "Systems: " + (", ".join(labels[k] for k in held["table"]["c"] if k in labels) or "a shared view")

    def table_for(self, ctx: AuthContext, held: dict, page: dict) -> dict:
        """How the table is set for this reader. A column they are not offered is dropped, never shown empty."""
        columns = [c["key"] for c in page["columns"]["all"]]
        table = {**held["table"]}
        table["cols"] = [key for key in columns if key in table["cols"] and key != "name"]
        if table["sort"] not in columns:
            table["sort"], table["dir"] = "", "asc"
        return table

    @staticmethod
    def opens(held: dict, page: dict) -> bool:
        return set(held["table"]["c"]) <= {c["key"] for c in page["conditions"]}

    def rows(self, table: dict, page: dict, among: set[str] | None = None) -> list[dict]:
        """The rows a table set this way shows this reader. The console filters by the same rules."""
        needle = table["q"].strip().lower()
        return [r for r in page["rows"] if set(table["c"]) <= set(r["conditions"])
                and (not table["type"] or r["kind"] == table["type"]) and (among is None or r["id"] in among)
                and (not needle or any(needle in str(text).lower() for text in (
                    r["name"], r["owner"]["says"], r["team"]["says"], r["line"]["says"], r["kind_says"], r["purpose"] or "")))]

    def members_of(self, ctx: AuthContext, held: dict, page: dict) -> list[Member]:
        """What a view holds for this reader now: rows of the table and, for an older rule, applications beside it."""
        ruled = self._members(page["view"], page["an"], self.ws.findings(page["an"]), held["subject"], held["all"]) \
            if held["subject"] else None
        among = {m.id for m in ruled} if ruled is not None else None
        rows = self.rows(self.table_for(ctx, held, page), page, among)
        kept = [Member(type="asset" if r["row"] == "system" else "application", id=r["id"], name=r["name"]) for r in rows]
        in_table = {r["id"] for r in page["rows"]}
        kept += [m for m in ruled or () if m.id not in in_table]
        return sorted(kept, key=lambda m: ((m.name or "").casefold(), m.id or ""))

    # -- membership, from current evidence --

    @staticmethod
    def _holds(facts: dict[str, set[str]], conditions: list[dict]) -> bool:
        return all((c["value"] in facts[c["field"]]) == (c["op"] == "is") for c in conditions)

    def _members(self, view: View, an: Analysis, findings: list[Finding], subject: str, conditions: list[dict]) -> list[Member]:
        open_rules: dict[str, set[str]] = {}
        for finding in findings:
            if finding.subject.id:
                open_rules.setdefault(finding.subject.id, set()).add(finding.rule)
        members = []
        if subject == "asset":
            for agent in self.ws._registered(view):
                owner = next(slot for slot in an.owner_slots(agent) if slot.role == "business")
                facts = {"type": {agent.asset_type}, "approval": {agent.approval},
                         "lifecycle": {agent.declared_lifecycle or "active"}, "risk": {agent.risk_class},
                         "owner": {owner.roster_status}, "finding": open_rules.get(agent.id) or {"none"}}
                if self._holds(facts, conditions):
                    members.append(Member(type="asset", id=agent.id, name=agent.display_name or agent.key))
        else:
            for product in self.ws._visible_products(view):
                installed = any(i.active for i in product.installations)
                if not installed and not any(a.device_count for a in product.aggregates):
                    continue
                facts = {"ai": {"yes" if product.ai_capable else "no"}, "approval": {product.approval},
                         "installed": {"yes" if installed else "no"}, "finding": open_rules.get(product.id) or {"none"}}
                if self._holds(facts, conditions):
                    members.append(Member(type="application", id=product.id, name=product.name))
        return sorted(members, key=lambda m: ((m.name or "").casefold(), m.id or ""))

    def _views(self, ctx: AuthContext, view: View) -> list[GroupView]:
        an = self.ws.analysis(view)
        findings = self.ws.findings(an)
        groups = []
        for rule, name in RULE_GROUPS:
            subjects = {f.subject.id: f.subject for f in findings if f.rule == rule}
            groups.append(GroupView(
                id=make_id("grp", view.tenant.id, "default", rule), name=name, kind="default", rule=rule, subject=None,
                definition=None, count=len(subjects),
                members=[Member(type="application" if s.type == "product" else s.type, id=s.id, name=s.name)
                         for s in subjects.values()]))
        held = self.held(ctx)
        page = self.ws.ext("inventory")._page(ctx) if held else None
        for group_id, saved in held.items():
            if not self.opens(saved, page):
                continue
            members = self.members_of(ctx, saved, page)
            groups.append(GroupView(id=group_id, name=saved["name"], kind="saved", rule=None, subject=saved["subject"],
                                    definition=[Condition(**c) for c in saved["all"]] if saved["subject"] else None,
                                    count=len(members), members=members))
        return groups

    # -- operations --

    def groups_list(self, ctx: AuthContext) -> GroupsPage:
        self.inv.require(ctx, "inventory.read")
        view = self.inv.view(ctx)
        unknowns = ["A group shows what current evidence supports. A source that is out of date cannot show that "
                    "something has left a group."]
        return GroupsPage(
            context=self.ws._context(view, "/#/groups", unknowns), groups=self._views(ctx, view),
            vocabulary={subject: {field: list(values) for field, values in fields.items()}
                        for subject, fields in VOCABULARY.items()},
            operators=list(OPS), can_save=ctx.allows("groups.manage"))

    def _rule(self, subject: str | None, all: list | None) -> list[dict]:                          # noqa: A002
        fields = VOCABULARY.get(subject)
        if fields is None:
            raise InvalidRequest("subject must be asset or application.")
        if not all or len(all) > MAX_CONDITIONS:
            raise InvalidRequest(f"A group takes 1 to {MAX_CONDITIONS} conditions.")
        conditions = []
        for raw in all:
            if (not isinstance(raw, dict) or set(raw) != {"field", "op", "value"}
                    or not all_text(raw.values()) or raw["field"] not in fields or raw["op"] not in OPS
                    or raw["value"] not in fields[raw["field"]]):
                raise InvalidRequest("Each condition is a field, is or is_not, and a value from that field's list.")
            conditions.append({"field": raw["field"], "op": raw["op"], "value": raw["value"]})
        return conditions

    def _table(self, page: dict, conditions, text, type, sort, direction, grouping, columns) -> dict:      # noqa: A002
        """How the table is set, checked against what this caller is offered in it."""
        offered = {c["key"] for c in page["conditions"]}
        shown = [c["key"] for c in page["columns"]["all"]]
        words = (text or "").strip()
        checks = (
            (set(conditions or ()) <= offered, "conditions must be keys of the table's own conditions."),
            (not any(unicodedata.category(ch).startswith("C") for ch in words), "text must be one line."),
            (not type or type in {r["kind"] for r in page["rows"]}, "type must be a type the table holds."),
            (not sort or sort in shown, "sort must be a column of the table."),
            (direction in (None, "asc", "desc"), "direction must be asc or desc."),
            (not grouping or grouping in {g["key"] for g in page["groupings"]}, "grouping is not one the table offers."),
            (set(columns or ()) <= set(shown), "columns must be columns of the table."),
        )
        for good, says in checks:
            if not good:
                raise InvalidRequest(says)
        return {"c": [key for key in dict.fromkeys(conditions or ())], "q": words, "type": type or "", "sort": sort or "",
                "dir": "desc" if sort and direction == "desc" else "asc", "group": grouping or "",
                "cols": [key for key in shown if key in (columns or ()) and key != "name"]}

    def group_save(self, ctx: AuthContext, name: str, subject: str | None = None, all: list | None = None,  # noqa: A002
                   view_id: str | None = None, conditions: list | None = None, text: str | None = None,
                   type: str | None = None, sort: str | None = None, direction: str | None = None,          # noqa: A002
                   grouping: str | None = None, columns: list | None = None, visibility: str | None = None) -> GroupSaved:
        self.inv.require(ctx, "groups.manage")
        view = self.inv.view(ctx)
        label = name.strip()
        if not 1 <= len(label) <= NAME_LIMIT or any(unicodedata.category(ch).startswith("C") for ch in label):
            raise InvalidRequest(f"name must be one line of 1 to {NAME_LIMIT} characters.")
        if visibility not in (None, "shared", "private"):
            raise InvalidRequest("visibility must be shared or private.")
        shared = visibility != "private"
        saved = self._saved(view.tenant.id)
        held = None
        if view_id is not None:
            held = self._reachable(ctx, saved, view_id)
            if held["by"] != ctx.principal:
                raise Forbidden("Only the person who made a view changes it. Save your own beside it.")
        given = (conditions, text, type, sort, grouping, columns)
        page = self.ws.ext("inventory")._page(ctx)
        # A view that began as an older rule keeps the rule when its table is set another way.
        rule = self._rule(subject, all) if subject is not None or all is not None else held["all"] if held else []
        subject = subject if subject is not None else held["subject"] if held else None
        table = self._table(page, conditions, text, type, sort, direction, grouping, columns)
        if not subject and table == BLANK:
            raise InvalidRequest("A view keeps at least one condition, filter, order, grouping or choice of columns."
                                 if any(given) or direction else "Set the table first: there is nothing to keep yet.")
        if shared:
            tells = names_one(f"{label} / {table['q']}", self._telling(ctx))
            if tells:
                raise InvalidRequest("A shared view's name and words are read by everyone here, and these name a record "
                                     "that not everyone may open. Choose other words, or keep the view to yourself.")
        if held is None or held["shared"] != shared:
            same = [v for i, v in saved.items() if v["shared"] == shared and i != view_id
                    and (shared or v["by"] == ctx.principal)]
            if shared and len(same) >= MAX_GROUPS:
                raise InvalidRequest(f"This build keeps up to {MAX_GROUPS} shared views in a workspace.")
            if not shared and len(same) >= MAX_PRIVATE:
                raise InvalidRequest(f"This build keeps up to {MAX_PRIVATE} views of your own.")
        group_id = view_id or "grp_" + secrets.token_hex(10)
        now = self.inv.clock()
        if held is not None and held["shared"] and not shared:
            self.inv.store.append_event(view.tenant.id, "group_removed", subject=group_id, actor=ctx.principal, at=now)
        payload = {"name": label, "subject": subject, "all": rule, "table": table}
        self.inv.store.append_event(view.tenant.id, "group_saved" if shared else "view_saved", subject=group_id,
                                    actor=ctx.principal, at=now, payload=payload)
        return GroupSaved(group=next(g for g in self._views(ctx, view) if g.id == group_id))

    def _reachable(self, ctx: AuthContext, saved: dict[str, dict], view_id) -> dict:
        """A saved view this caller may know of. Another person's private one is as absent as one never made."""
        held = saved.get(view_id) if valid_id(view_id, "grp") else None
        if held is None or view_id not in self.held(ctx):
            raise NotFound()              # missing, another workspace's, somebody's own, or one of the five defaults
        return held

    def may_remove(self, ctx: AuthContext, held: dict) -> bool:
        return ctx.allows("groups.manage") and (held["by"] == ctx.principal or ctx.role == "technician")

    def group_remove(self, ctx: AuthContext, group_id: str) -> GroupRemoved:
        self.inv.require(ctx, "groups.manage")
        view = self.inv.view(ctx)
        held = self._reachable(ctx, self._saved(view.tenant.id), group_id)
        if not self.may_remove(ctx, held):
            raise Forbidden("A shared view is removed by the person who made it or by the IT operator.")
        self.inv.store.append_event(view.tenant.id, "group_removed" if held["shared"] else "view_removed",
                                    subject=group_id, actor=ctx.principal, at=self.inv.clock())
        return GroupRemoved(removed=group_id)


def rule_says(subject: str, conditions: list[dict]) -> str:
    """An older rule in words: "Systems: owner is nobody named"."""
    return f"{SUBJECT_SAYS[subject]}: " + ", and ".join(
        f"{FIELD_SAYS[c['field']]} {'is not' if c['op'] == 'is_not' else 'is'} "
        f"{VALUE_SAYS.get(c['value'], c['value'].replace('_', ' '))}" for c in conditions)


def names_one(text: str, terms: set[str]) -> bool:
    """Whether a text holds one of these references or titles, word for word."""
    if not terms:
        return False
    held = f" {bare(text)} "
    return any(f" {term} " in held for term in terms)


def all_text(values) -> bool:
    return all(isinstance(value, str) for value in values)
