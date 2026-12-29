"""Groups: the five default groups, one per rule, and groups a workspace saves for itself.

A group is a view. Its members are worked out from current evidence every time it is read, so a
group never goes out of date and never holds a copy of anything. A saved group is a short rule
over a fixed vocabulary: a subject (assets or applications) and up to five conditions, each a
field, ``is`` or ``is_not``, and a value from that field's list. There is no free text, no
pattern, no query and no expression in a rule, so nothing a caller sends is ever evaluated.

Saving or removing a group changes which views exist. It changes no asset, application or finding.
"""
from __future__ import annotations

import secrets
import unicodedata

from pydantic import BaseModel

from .analysis import Analysis
from .authz import AuthContext
from .errors import InvalidRequest, NotFound
from .findings import Finding
from .domain import make_id
from .service import View, valid_id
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
        saved: dict[str, dict] = {}
        for event in self.inv.store.events(tenant_id):
            if event.kind == "group_saved":
                saved[event.subject] = event.payload
            elif event.kind == "group_removed":
                saved.pop(event.subject, None)
        return saved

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

    def _views(self, view: View) -> list[GroupView]:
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
        for group_id, saved in self._saved(view.tenant.id).items():
            members = self._members(view, an, findings, saved["subject"], saved["all"])
            groups.append(GroupView(id=group_id, name=saved["name"], kind="saved", rule=None, subject=saved["subject"],
                                    definition=[Condition(**c) for c in saved["all"]], count=len(members),
                                    members=members))
        return groups

    # -- operations --

    def groups_list(self, ctx: AuthContext) -> GroupsPage:
        self.inv.require(ctx, "inventory.read")
        view = self.inv.view(ctx)
        unknowns = ["A group shows what current evidence supports. A source that is out of date cannot show that "
                    "something has left a group."]
        return GroupsPage(
            context=self.ws._context(view, "/#/groups", unknowns), groups=self._views(view),
            vocabulary={subject: {field: list(values) for field, values in fields.items()}
                        for subject, fields in VOCABULARY.items()},
            operators=list(OPS), can_save=ctx.allows("groups.manage"))

    def group_save(self, ctx: AuthContext, name: str, subject: str, all: list) -> GroupSaved:      # noqa: A002
        self.inv.require(ctx, "groups.manage")
        view = self.inv.view(ctx)
        label = name.strip()
        if not 1 <= len(label) <= NAME_LIMIT or any(unicodedata.category(ch).startswith("C") for ch in label):
            raise InvalidRequest(f"name must be one line of 1 to {NAME_LIMIT} characters.")
        fields = VOCABULARY.get(subject)
        if fields is None:
            raise InvalidRequest("subject must be asset or application.")
        if not 1 <= len(all) <= MAX_CONDITIONS:
            raise InvalidRequest(f"A group takes 1 to {MAX_CONDITIONS} conditions.")
        conditions = []
        for raw in all:
            if (not isinstance(raw, dict) or set(raw) != {"field", "op", "value"}
                    or not all_text(raw.values()) or raw["field"] not in fields or raw["op"] not in OPS
                    or raw["value"] not in fields[raw["field"]]):
                raise InvalidRequest("Each condition is a field, is or is_not, and a value from that field's list.")
            conditions.append({"field": raw["field"], "op": raw["op"], "value": raw["value"]})
        saved = self._saved(view.tenant.id)
        if len(saved) >= MAX_GROUPS:
            raise InvalidRequest(f"This build keeps up to {MAX_GROUPS} saved groups in a workspace.")
        group_id = "grp_" + secrets.token_hex(10)
        self.inv.store.append_event(view.tenant.id, "group_saved", subject=group_id, actor=ctx.principal,
                                    at=self.inv.clock(), payload={"name": label, "subject": subject, "all": conditions})
        return GroupSaved(group=next(g for g in self._views(view) if g.id == group_id))

    def group_remove(self, ctx: AuthContext, group_id: str) -> GroupRemoved:
        self.inv.require(ctx, "groups.manage")
        view = self.inv.view(ctx)
        if not valid_id(group_id, "grp") or group_id not in self._saved(view.tenant.id):
            raise NotFound()              # missing, another workspace's, or one of the five defaults
        self.inv.store.append_event(view.tenant.id, "group_removed", subject=group_id, actor=ctx.principal,
                                    at=self.inv.clock())
        return GroupRemoved(removed=group_id)


def all_text(values) -> bool:
    return all(isinstance(value, str) for value in values)
