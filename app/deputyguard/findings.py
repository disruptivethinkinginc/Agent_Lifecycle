"""The five default rules behind the Today queue.

A finding is recomputed from current evidence each time. Its identifier depends only on the
rule and the subject, so the same condition is the same finding next week, a reinstall does
not raise it again, and replaying a file creates nothing new. A finding goes away only when
the evidence that supports it is confirmed gone; a stale or partial source marks it
``cannot_recheck`` and leaves it open.

No rule approves, blocks or changes anything, and none of them reads imported text as an
instruction.
"""
from __future__ import annotations

from datetime import date, timedelta

from pydantic import BaseModel

from .analysis import SENSITIVE, USAGE_LABELS, Analysis, CapabilityView, classify_signals
from .domain import make_id, parse_timestamp, sha256
from .known import arrived
from .projection import Agent, Product

__all__ = ["Finding", "NextAction", "Subject", "USAGE_LABELS", "classify_signals", "evaluate", "material",
           "paths_revision"]

LEAVING_WINDOW_DAYS = 30
CONSEQUENCE = {"high": 0, "medium": 1, "low": 2}
CONFIDENCE = {"confirmed": 0, "entered": 0, "potential": 1, "unknown": 2}
INSTALLED_NOT_USED = "Installed is not the same as used. No usage evidence is connected for this product."
COUNT_ONLY = "The source reports a count of devices only. Which devices, and whose, is not known."


class NextAction(BaseModel):
    action: str
    label: str
    operation: str | None            # the read that backs it, where there is one
    target_id: str | None
    console: str
    available: bool


class Subject(BaseModel):
    type: str                        # asset | product | person
    id: str | None
    name: str | None


class Decider(BaseModel):
    """Who decides an item: a named person, or a role nobody has put a name to."""

    says: str
    named: bool
    role: str | None                 # the membership role that decides by default; None for a person someone chose


# Why a finding carries the level it does. Keyed by rule, then variant where the variant decides, then level.
# Each sentence restates the test the rule applied. None is a score, a legal conclusion or a statement about harm done.
_WHY = {
    ("owner_missing", None, "high"): "it is rated high risk and nobody answers for it",
    ("owner_missing", None, "medium"): "nobody answers for it, and it is not rated high risk",
    ("owner_missing", "owner_leaving", "high"): "this person is leaving soon and answers for a system rated high risk",
    ("owner_missing", "owner_leaving", "medium"): "this person is leaving soon and is named on systems, none of them rated "
                                                  "high risk",
    ("unreviewed_ai", "prohibited_present", "high"): "your own policy lists this product as prohibited, and a source shows it in use",
    ("unreviewed_ai", "outside_approved_scope", "low"): "the product is approved, and this use is outside what was approved",
    ("unreviewed_ai", "new_product", "low"): "nobody has triaged this product yet, which is not the same as prohibited",
    ("unreviewed_ai", "baseline_product", "low"): "it was already here at the first import, so it is not a change",
    ("unreviewed_ai", "unregistered_runtime", "medium"): "it started running after the first import and is on no systems list",
    ("unreviewed_ai", "unregistered_runtime", "low"): "it was already running at the first import and is on no systems list",
    ("material_access_change", None, "high"): "the new access can send outside the organisation or delete",
    ("material_access_change", None, "medium"): "what it can reach has widened, and the new access cannot send outside or delete",
    ("exit_incomplete", None, "high"): "it is recorded as retired and a current source still shows something of it in place",
    ("exit_incomplete", None, "medium"): "it is recorded as retired and a check cannot be confirmed from current sources",
    ("retired_activity_returned", None, "high"): "it is recorded as retired and a source shows it ran again",
}
_LEVEL = {"high": "it needs a decision before anything else", "medium": "it needs a decision, and nothing shows urgency",
          "low": "it is worth knowing and nothing shows a need to act today"}


def why_level(rule: str, variant: str | None, level: str) -> str:
    reason = _WHY.get((rule, variant, level)) or _WHY.get((rule, None, level)) or _LEVEL.get(level, "")
    return f"{level.capitalize()}: {reason}." if reason else ""


class Finding(BaseModel):
    id: str
    rule: str
    variant: str | None
    title: str
    detail: str
    next_step: str
    subject: Subject
    consequence: str                 # high | medium | low
    consequence_says: str = ""       # why it is that level, in a sentence about the rule that raised it
    confidence: str                  # confirmed | potential | unknown
    baseline: bool                   # already present at the first import; not a new alert
    status: str                      # open | cannot_recheck | awaiting_acceptance | awaiting_removal | referred
    revision: str | None = None      # for a material access change: a digest of the exact paths it is about
    first_seen: str | None
    last_confirmed: str | None
    due: str | None
    supporting_records: int
    evidence: list[str]
    unknowns: list[str]
    next_actions: list[NextAction]
    # Who decides, by when and for how long it has been open. Filled in by the workspace service, which knows the
    # members and what they set; a rule knows only the evidence.
    decider: Decider | None = None
    due_basis: str | None = None     # evidence: the date follows from a source | set: a member chose it
    due_says: str = "No date set"
    open_days: int | None = None     # whole days since it was first seen
    action: str = ""                 # what the button on its card says: the next step, not where it leads


def material(capability: CapabilityView) -> bool:
    """Access that changes what an asset can affect: it can alter, remove or send, reach outside, or read
    something marked sensitive. A link that is only a proposal is never counted."""
    return capability.certainty != "unknown" and (
        capability.action in ("write", "delete", "send", "delegate") or capability.external
        or capability.resource.classification in SENSITIVE)


def paths_revision(paths) -> str:
    """Names the exact set of paths a decision was about. A further change gives a different value."""
    return sha256("|".join(sorted(paths)))[:16]


def _devices(count: int) -> str:
    return f"{count} device{'' if count == 1 else 's'}"


def open_asset(agent: Agent) -> NextAction:
    return NextAction(action="open_asset", label="Open the record", operation="asset_get", target_id=agent.id,
                      console=f"/#/asset/{agent.id}", available=True)


def open_person(person_id: str) -> NextAction:
    return NextAction(action="preview_departure", label="Preview the departure", operation="owner_impact",
                      target_id=person_id, console=f"/#/owners/{person_id}", available=True)


def open_product(product: Product) -> NextAction:
    return NextAction(action="review_product", label="See the product and its installations",
                      operation="products_list", target_id=product.id, console=f"/#/product/{product.id}",
                      available=True)


class _Rules:
    def __init__(self, an: Analysis) -> None:
        self.an, self.v, self.p = an, an.v, an.p
        self.findings: list[Finding] = []

    def add(self, rule: str, subject: Subject, key: str, *, title: str, detail: str, next_step: str,
            consequence: str, confidence: str, evidence, actions, variant: str | None = None,
            baseline: bool = False, current: bool = True, first_seen: str | None = None,
            last_confirmed: str | None = None, due: str | None = None, supporting: int | None = None,
            unknowns=(), revision: str | None = None) -> None:
        evidence = self.v.evidence_ids(dict.fromkeys(evidence))
        # What a person typed in is said to be that, and never a source's listing (LIF-8).
        if confidence == "confirmed" and evidence and all(
                arrived(self.v.scope_cfg[self.p.evidence[e].scope_key].connector) == "person" for e in evidence):
            confidence = "entered"
        # Unless a rule says otherwise, a finding dates from its oldest and newest supporting record.
        dated = sorted((parse_timestamp(self.p.evidence[e].occurred_at), self.p.evidence[e].occurred_at)
                       for e in evidence)
        self.findings.append(Finding(
            id=make_id("fnd", self.p.tenant_id, rule, subject.type, key), rule=rule, variant=variant, title=title,
            detail=detail, next_step=next_step, subject=subject, consequence=consequence,
            consequence_says=why_level(rule, variant, consequence), confidence=confidence,
            baseline=baseline, status="open" if current else "cannot_recheck", revision=revision,
            first_seen=first_seen or (dated[0][1] if dated else None),
            last_confirmed=last_confirmed or (dated[-1][1] if dated else None), due=due,
            supporting_records=len(evidence) if supporting is None else supporting, evidence=evidence,
            unknowns=list(unknowns), next_actions=list(actions)))

    # -- shared --

    def assets(self) -> list[Agent]:
        return [a for a in self.v.agents() if a.lifecycle == "registered"]

    @staticmethod
    def asset(agent: Agent) -> Subject:
        return Subject(type="asset", id=agent.id, name=agent.display_name or agent.key)

    def roster_current(self) -> bool:
        scopes = {k for person in self.p.people.values() for k in person.scope_keys}
        return bool(scopes) and self.v.fresh(scopes)

    # -- rule 1: owner missing --

    def owner_missing(self) -> None:
        leaving: dict[str, list[Agent]] = {}
        for agent in self.assets():
            if agent.declared_lifecycle == "retired" or agent.asset_type not in ("automation", "agent"):
                continue
            slots = {slot.role: slot for slot in self.an.owner_slots(agent)}
            for slot in slots.values():
                if slot.roster_status == "leaving" and slot.person_id:
                    leaving.setdefault(slot.person_id, []).append(agent)
            owner, name = slots["business"], agent.display_name or agent.key
            consequence = "high" if agent.risk_class == "high" else "medium"
            common = dict(subject=self.asset(agent), key=agent.id, actions=[open_asset(agent)],
                          consequence=consequence, current=self.roster_current() or owner.roster_status == "unassigned")
            evidence = agent.evidence[:1] + owner.evidence
            if owner.roster_status == "unassigned":
                self.add("owner_missing", variant="no_owner", title=f"{name} has no accountable owner",
                         detail="The systems list names no business owner. A technical owner or author is not the "
                                "same as an accountable owner.", next_step="Assign an owner",
                         confidence="confirmed", evidence=evidence, **common)
            elif owner.roster_status == "departed":
                self.add("owner_missing", variant="owner_left", title=f"{name}'s owner has left",
                         detail=f"{owner.name} is recorded as having left"
                                + (f" on {owner.end_date}." if owner.end_date else "."),
                         next_step="Transfer or retire", confidence="confirmed", evidence=evidence, **common)
            elif owner.roster_status == "not_on_roster":
                self.add("owner_missing", variant="owner_not_on_roster",
                         title=f"{name}'s owner is no longer on the roster",
                         detail=f"{owner.name} was on an earlier roster and is missing from the complete rosters "
                                "received since. Nobody has accepted the system.",
                         next_step="Transfer or retire", confidence="potential", evidence=evidence, **common)
            elif owner.roster_status == "not_matched":
                self.add("owner_missing", variant="owner_not_matched",
                         title=f"{name}'s owner cannot be matched to the roster",
                         detail="The systems list gives an owner reference that no roster has listed.",
                         next_step="Confirm the owner", confidence="unknown", evidence=evidence, **common)
            elif owner.roster_status == "name_only":
                gone = [person for person in self.an.namesakes(owner.name)
                        if self.an.person_state(person) in ("departed", "not_on_roster")]
                if gone:
                    self.add("owner_missing", variant="owner_name_match",
                             title=f"{name}'s owner may have left (name match only)",
                             detail=f"The systems list names {owner.name} without a staff reference. Someone with "
                                    "that name has left. A matching name does not identify a person.",
                             next_step="Confirm the owner", confidence="potential",
                             evidence=evidence + [e for person in gone for e in person.evidence[:1]], **common)

        horizon = (date.fromisoformat(self.an.today) + timedelta(days=LEAVING_WINDOW_DAYS)).isoformat()
        for person_id, agents in leaving.items():
            person = self.p.people[person_id]
            if not person.end_date or person.end_date > horizon:
                continue
            agents = list({a.id: a for a in agents}.values())
            business = [a for a in agents if "business" in self.an.roles_of(a, person)]
            self.add("owner_missing", Subject(type="person", id=person.id, name=person.display_name), person.id,
                     variant="owner_leaving",
                     title=f"{person.display_name} leaves on {person.end_date} and is named on "
                           f"{len(agents)} system{'' if len(agents) == 1 else 's'}",
                     detail=f"Accountable owner of {len(business)}; named in another role on "
                            f"{len(agents) - len(business)}. Each needs a decision before the last day.",
                     next_step="Start its retirement", confidence="confirmed", due=person.end_date,
                     consequence="high" if any(a.risk_class == "high" for a in business) else "medium",
                     evidence=person.evidence[:1] + [e for a in agents for e in a.evidence[:1]],
                     actions=[open_person(person.id)], current=self.roster_current(), supporting=len(agents))

    # -- rule 2: unreviewed AI --

    def unreviewed_ai(self) -> None:
        for product in sorted(self.p.products.values(), key=lambda item: item.id):
            if not product.ai_capable or not all(self.v.ctx.can_see(self.v.scope_cfg[k].environment)
                                                 for k in product.scope_keys):
                continue
            active = [i for i in product.installations if i.active]
            unconfirmed = [i for i in active if i.presence.value == "not_observed"]
            reported = sum(a.device_count for a in product.aggregates)
            if not active and not reported:
                continue
            subject = Subject(type="product", id=product.id, name=product.name)
            evidence = [i.evidence_id for i in active] or [e for a in product.aggregates for e in a.evidence]
            unknowns = [INSTALLED_NOT_USED]
            if not active:
                unknowns.insert(0, COUNT_ONLY)
            if unconfirmed:
                unknowns.append(f"{len(unconfirmed)} installation{'' if len(unconfirmed) == 1 else 's'} missing "
                                "from the latest export. One export is not confirmation of removal.")
            where = _devices(len(active)) if active else f"{_devices(reported)} (count only)"
            common = dict(subject=subject, key=product.key, evidence=evidence, actions=[open_product(product)],
                          unknowns=unknowns, current=self.v.fresh(product.scope_keys),
                          confidence="confirmed" if active else "potential", last_confirmed=product.last_seen_at)

            if product.approval == "prohibited":
                self.add("unreviewed_ai", variant="prohibited_present", consequence="high",
                         title=f"{product.name} is marked prohibited and is present on {where}",
                         detail="A recorded decision prohibits this product. Presence is not evidence of use.",
                         next_step="Escalate with evidence", first_seen=product.first_seen_at, **common)
            elif product.approval in ("approved", "restricted"):
                allowed = set(product.approval_teams)
                outside = [i for i in active if allowed and (i.team or "No team recorded") not in allowed]
                if outside:
                    teams = sorted({i.team or "No team recorded" for i in outside})
                    common.update(evidence=[i.evidence_id for i in outside])
                    self.add("unreviewed_ai", variant="outside_approved_scope", consequence="low",
                             title=f"{product.name} is installed outside its approved teams: {', '.join(teams)} "
                                   f"({_devices(len(outside))})",
                             detail=f"Approved for {', '.join(sorted(allowed))}. Approve for these teams too, or "
                                    "ask for removal.", next_step="Check team approval", **common)
            elif product.after_baseline:
                self.add("unreviewed_ai", variant="new_product", consequence="low",
                         title=f"New AI application on {where}: {product.name}",
                         detail="First reported after the first import. No decision has been recorded.",
                         next_step="Triage product once", first_seen=product.appeared_at, **common)
            else:
                state = "is installed on" if active else "is reported on"
                self.add("unreviewed_ai", variant="baseline_product", consequence="low", baseline=True,
                         title=f"{product.name} {state} {where} and has not been triaged",
                         detail="Already present at the first import. Not triaged is not the same as prohibited.",
                         next_step="Triage product once", first_seen=product.first_seen_at, **common)

        for agent in self.v.agents():
            if agent.lifecycle != "discovered_candidate":
                continue
            deployments = self.an.deployments(agent) or self.v.deployments_of(agent)[0]
            nodes = [self.p.nodes[d.runtime_id] for d in deployments]
            if not nodes:
                continue
            new = all(node.after_baseline for node in nodes)
            name = agent.display_name or nodes[0].native.id
            self.add("unreviewed_ai", self.asset(agent), agent.id,
                     variant="unregistered_runtime", baseline=not new, consequence="medium" if new else "low",
                     title=f"{name} is running and is not registered",
                     detail="A source lists it as running. No systems list gives it an owner or a purpose.",
                     next_step="Enrol or retire", confidence="confirmed",
                     evidence=[e for node in nodes for e in node.evidence[:1]], actions=[open_asset(agent)],
                     current=self.v.fresh({k for node in nodes for k in node.scope_keys}),
                     first_seen=min((n.appeared_at or n.first_observed_at or "" for n in nodes)) or None)

    # -- rule 3: material access change --

    def material_access_change(self) -> None:
        for agent in self.assets():
            if agent.declared_lifecycle == "retired":
                continue
            # A path that a standing approval or a reviewer's time-limited acceptance covers was decided
            # already. It comes back when that runs out, and anything beyond it is a new decision.
            new = [c for c in self.an.capabilities(agent)
                   if c.new_since_baseline and material(c) and not self.an.covered(agent, c)]
            if not new:
                continue
            name = agent.display_name or agent.key
            pick = lambda test: next((c for c in new if test(c)), None)     # noqa: E731
            lead = (pick(lambda c: c.action == "send" and c.external) or pick(lambda c: c.action == "delete")
                    or pick(lambda c: c.action in ("write", "send")) or pick(lambda c: c.action == "delegate") or new[0])
            target = lead.resource.display_name or lead.resource.native.id
            variant, title, verb = {
                "send": ("external_send" if lead.external else "send",
                         f"{name} can now send outside the company" if lead.external else f"{name} can now send to {target}",
                         "Sending"),
                "delete": ("delete", f"{name} can now delete from {target}", "Deleting"),
                "write": ("write", f"{name} can now write to {target}", "Writing"),
                "delegate": ("delegation", f"{name} can now use {target}", "Use of it"),
            }.get(lead.action, ("sensitive_read", f"{name} can now reach {target}", "Use of it"))
            related = [c for c in new if c.action == lead.action] if lead.action != "delegate" else new
            used = [c for c in related if c.observed]
            observed_at = None
            if used:
                deployment = next(d for d in self.an.deployments(agent) if d.id == used[0].deployment_id)
                records = [r for r in self.an.activity(deployment.runtime_id) if r.object_node_id == used[0].resource.id]
                observed_at = records[-1].occurred_at if records else None
            routes = "; ".join(sorted({
                f"{c.action} {c.resource.display_name or c.resource.native.id}"
                + (f" through {' then '.join(v.display_name or v.native.id for v in c.via)}" if c.via else "")
                for c in new}))
            seen = [c.appeared_at for c in new if c.appeared_at]
            self.add("material_access_change", self.asset(agent), agent.id, variant=variant, title=title,
                     detail=f"New since the first import: {routes}. "
                            + (f"{verb} was observed on {observed_at}." if used else
                               f"No {verb.lower()} has been observed. This is what it could do, not what it did."),
                     next_step="Decide on new access", consequence="high" if variant in ("external_send", "delete") else "medium",
                     confidence="confirmed" if used else "potential",
                     evidence=[e for c in new for e in c.evidence], actions=[open_asset(agent)],
                     current=all(c.current for c in new), first_seen=min(seen) if seen else None,
                     supporting=len(new),
                     revision=paths_revision({f"{c.action}:{c.resource.native.id}" for c in new}))

    # -- rules 4 and 5: exit incomplete, retired activity returned --

    def retired(self) -> None:
        titles = {
            "execution": "still has a scheduled job", "runtime": "is still listed in the place it ran",
            "access": "still has access", "credential": "still has a credential",
            "data": "may have left data behind",
        }
        withdrawn = {
            "execution": "can still be started", "runtime": "is still listed in the place it ran",
            "access": "still has access", "credential": "still has a credential",
            "data": "may have left data behind",
        }
        for agent in self.assets():
            if agent.declared_lifecycle not in ("retired", "removed"):
                continue
            name = agent.display_name or agent.key
            plan = self.an.exit_plan(agent)
            if agent.declared_lifecycle == "removed":
                self._removed(agent, name, plan, withdrawn)
                continue
            unresolved = [c for c in plan.checks if c.status != "met"]
            open_checks = [c for c in unresolved if c.status == "open"]
            if open_checks:
                first = open_checks[0]
                self.add("exit_incomplete", self.asset(agent), agent.id, variant=first.obligation,
                         title=f"Retired {name} {titles[first.obligation]}",
                         detail=" ".join(c.text for c in open_checks[:4]), next_step="Finish retiring it",
                         consequence="high", confidence="confirmed",
                         evidence=[e for c in open_checks for e in c.evidence] + agent.evidence[:1],
                         actions=[open_asset(agent)], supporting=len(open_checks),
                         unknowns=[c.text for c in unresolved if c.status == "unverified"])
            elif unresolved:
                self.add("exit_incomplete", self.asset(agent), agent.id, variant="unverified",
                         title=f"Retired {name} cannot be confirmed as off",
                         detail=" ".join(c.text for c in unresolved[:4]), next_step="Refresh sources and recheck",
                         consequence="medium", confidence="unknown", current=False,
                         evidence=[e for c in unresolved for e in c.evidence] + agent.evidence[:1],
                         actions=[open_asset(agent)], supporting=len(unresolved),
                         unknowns=[c.text for c in unresolved])

            since = parse_timestamp(agent.lifecycle_since) if agent.lifecycle_since else None
            late = [r for d in self.an.deployments(agent) for r in self.an.activity(d.runtime_id, after=since)]
            if since and late:
                late.sort(key=lambda r: parse_timestamp(r.occurred_at))
                self.add("retired_activity_returned", self.asset(agent), agent.id,
                         title=f"Retired {name} ran again on {late[-1].occurred_at[:10]}",
                         detail=f"{len(late)} run{'' if len(late) == 1 else 's'} tied to it after it was "
                                f"recorded as retired on {agent.lifecycle_since[:10]}. The retirement record is "
                                "kept as it was; this contradicts it.",
                         next_step="Reopen and investigate", consequence="high", confidence="confirmed",
                         evidence=[r.id for r in reversed(late)], actions=[open_asset(agent)],
                         first_seen=late[0].occurred_at, last_confirmed=late[-1].occurred_at)


    def _removed(self, agent: Agent, name: str, plan, titles: dict[str, str]) -> None:
        """A register entry was withdrawn. That records an intention; it does not show that anything stopped."""
        on = (agent.lifecycle_since or "")[:10]
        unresolved = [c for c in plan.checks if c.status != "met"]
        open_checks = [c for c in unresolved if c.status == "open"]
        lead = (open_checks or unresolved or [None])[0]
        if lead is not None:
            self.add("exit_incomplete", self.asset(agent), agent.id,
                     variant=lead.obligation if open_checks else "unverified",
                     title=(f"{name} was removed from the systems list but {titles[lead.obligation]}" if open_checks
                            else f"{name} was removed from the systems list and cannot be confirmed as off"),
                     detail=f"The entry on the systems list was removed on {on}. That is a record, not evidence that it "
                            "stopped. " + " ".join(c.text for c in (open_checks or unresolved)[:4]),
                     next_step="See how to turn this off", consequence="high" if open_checks else "medium",
                     confidence="confirmed" if open_checks else "unknown", current=bool(open_checks),
                     evidence=[e for c in (open_checks or unresolved) for e in c.evidence] + agent.evidence[:1],
                     actions=[open_asset(agent)], supporting=len(open_checks or unresolved),
                     unknowns=[c.text for c in unresolved if c.status == "unverified"])
        since = parse_timestamp(agent.lifecycle_since) if agent.lifecycle_since else None
        late = [r for d in self.an.deployments(agent) for r in self.an.activity(d.runtime_id, after=since)]
        if since and late:
            late.sort(key=lambda r: parse_timestamp(r.occurred_at))
            self.add("retired_activity_returned", self.asset(agent), agent.id, variant="after_removal",
                     title=f"{name} ran on {late[-1].occurred_at[:10]}, after it was removed from the systems list",
                     detail=f"{len(late)} run{'' if len(late) == 1 else 's'} tied to it after the systems list "
                            f"entry was removed on {on}. The systems list is kept as it was; this contradicts it.",
                     next_step="Check what it did", consequence="high", confidence="confirmed",
                     evidence=[r.id for r in reversed(late)], actions=[open_asset(agent)],
                     first_seen=late[0].occurred_at, last_confirmed=late[-1].occurred_at)


def evaluate(an: Analysis) -> list[Finding]:
    rules = _Rules(an)
    rules.owner_missing()
    rules.unreviewed_ai()
    rules.material_access_change()
    rules.retired()
    return sorted(rules.findings, key=lambda f: (CONSEQUENCE[f.consequence], f.due or "9999", CONFIDENCE[f.confidence],
                                                 f.title))
