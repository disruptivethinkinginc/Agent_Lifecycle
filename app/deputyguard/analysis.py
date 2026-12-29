"""Facts derived for the small-business views.

One :class:`Analysis` wraps one caller's :class:`~deputyguard.service.View`. The Today queue, the asset
card and the departure preview all read the same derived facts from it, so a card cannot say
something the queue contradicts.

Nothing here decides anything. Each derived fact keeps its evidence references, says whether
its sources are current, and falls back to "unverified" or "unknown" instead of guessing.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from pydantic import BaseModel

from .domain import AssertionClass, Capability, Predicate, Presence, ResourceKind, normalize_name, parse_timestamp
from .known import SYSTEM_CONNECTORS, Known
from .exposure import ACTION, ACTION_NAME, DELEGATION, IDENTITY, STARTS, Path, Reach, certainty, configured, reach, removed
from .projection import Agent, Deployment, Edge, Node, Person
from .service import Consumer, DeploymentView, ResourceRef, ResourceView, ReviewView, View, Window

DISABLED_STATES = frozenset({"disabled", "off", "paused", "stopped"})
SENSITIVE = frozenset({"restricted", "confidential"})
STATUS_RANK = {"met": 0, "unverified": 1, "open": 2}

USAGE_LABELS = {
    "agent_candidate": ("Agent candidate", "Confirm autonomy, owner and reach"),
    "ai_use_observed": ("AI use observed", "Review business approval and data category"),
    "potential_ai_use": ("Could be using AI, not seen doing so", "Ask owner about purpose"),
    "ai_capable": ("AI capable", "Inventory only"),
    "unknown": ("Unknown", "Restore coverage, do not mark clean"),
}


def classify_signals(signals) -> str:
    """Evidence level for a workload. Mirrors the lab's triage tool, plus the declared call-site level."""
    found = set(signals)
    if {"tool_loop", "attributed_inference"} <= found:
        return "agent_candidate"
    if "attributed_inference" in found:
        return "ai_use_observed"
    if "ci_callsite" in found:
        return "potential_ai_use"
    if found & {"sdk", "mcp_config"}:
        return "ai_capable"
    return "unknown"


# --- models shared by the card, the queue and the departure preview ---------------------------------


class TargetRef(ResourceRef):
    classification: str | None
    custodian: str | None


class OwnerSlot(BaseModel):
    role: str                        # business | technical | backup
    name: str | None
    person_id: str | None            # the matched roster entry, by stable reference only
    roster_status: str               # active | leaving | departed | on_leave | not_on_roster | not_matched |
    end_date: str | None             #   name_only | unassigned | roster_unavailable
    evidence: list[str]
    basis: str = "register"          # register: named by the asset register | accepted: acceptance recorded here


class UsageLabel(BaseModel):
    code: str
    label: str
    safe_decision: str
    signals: list[str]
    current: bool
    evidence: list[str]


class TriggerView(BaseModel):
    resource: ResourceView
    predicates: list[str]
    certainty: str                   # confirmed | declared | observed | unknown
    basis: list[str]
    state: str | None
    current: bool
    evidence: list[str]
    known: Known | None = None       # how firmly it is known, on the one scale; filled where a system's record is drawn


class IdentityView(BaseModel):
    resource: ResourceRef
    predicate: str
    shared: bool
    consumers: int
    certainty: str
    current: bool
    evidence: list[str]
    known: Known | None = None       # how firmly it is known, on the one scale; filled where a system's record is drawn


class CapabilityView(BaseModel):
    action: str
    predicate: str
    resource: TargetRef
    external: bool
    via: list[ResourceRef]
    certainty: str                   # confirmed | declared | unknown
    basis: list[str]
    conditions: dict[str, str]
    current: bool                    # every source on the path is current
    new_since_baseline: bool
    appeared_at: str | None          # when the newest part of the path was first listed, if after the baseline
    via_shared: bool
    observed: bool                   # a successful use was attributed to this workload
    label: str = "Could reach it, not seen doing so"  # what it could do; " · observed in use" is added only on evidence of use
    deployment_id: str
    evidence: list[str]
    known: Known | None = None       # how firmly it is known, on the one scale; filled where a system's record is drawn


class ObservedOperation(BaseModel):
    action: str
    resource: TargetRef
    count: int
    window: Window
    configured_path: bool            # a known configuration explains it
    evidence: list[str]


class AttemptView(BaseModel):
    action: str
    resource: TargetRef
    denied: int
    error: int
    unknown: int
    evidence: list[str]


class Removal(BaseModel):
    allowed: bool
    reason: str


class SharedView(BaseModel):
    resource: ResourceRef
    relationship: str
    consumers: list[Consumer]
    consumers_omitted: int
    broad_removal: Removal
    safe_action: str


class DataView(BaseModel):
    resource: TargetRef
    relationship: str
    observed_state: str
    evidence: list[str]


class ExitCheck(BaseModel):
    obligation: str                  # execution | runtime | access | credential | data | visibility
    status: str                      # open | met | unverified
    text: str
    short: str                       # what the check is about, in a few words, for a one-line summary
    resource: ResourceRef | None
    source: str | None               # the source that would have to show the result
    responsible: str | None          # who can produce that evidence or make that change
    as_of: str | None                # how far that source's last complete report reaches
    evidence: list[str]
    known: str = "unknown"           # how firmly: system | file | open | unknown (see ``known.SCALE``)
    nothing_known: bool = False      # met only because no source lists anything: never worded "confirmed"


class Step(BaseModel):
    kind: str
    text: str
    responsible: str
    verified_by: str | None          # the source that would have to show the result
    blocked: bool
    target: str | None = None        # the native identifier of what the step is on
    name: str | None = None          # what people call it
    generation: str | None = None    # the generation of that record when the step was worked out


class AssetRef(BaseModel):
    id: str | None
    key: str | None
    display_name: str | None


class Survivor(BaseModel):
    """Another asset that keeps working only if something this asset is bound to stays in place."""

    asset: AssetRef
    shares: ResourceRef
    also_shares: list[ResourceRef]
    text: str


class PreserveView(BaseModel):
    resource: TargetRef
    reason: str                      # shared_resource | business_record
    text: str


class ExitPlan(BaseModel):
    checks: list[ExitCheck]
    steps: list[Step]
    shared: list[SharedView]
    survivors: list[Survivor]
    preserve: list[PreserveView]
    data_remaining: list[DataView]
    verification: str                # open | blocked | clear_in_scope
    blocked_by: list[str]
    scope_limits: list[str]


def phrase(predicate: Predicate, target: Node) -> str:
    name = target.display_name or target.native.id
    if predicate is Predicate.SENDS_TO and target.kind is ResourceKind.EXTERNAL_PARTY:
        return f"send outside the company ({name})"
    return {
        Predicate.READS: f"read {name}", Predicate.WRITES: f"write to {name}",
        Predicate.DELETES: f"delete from {name}", Predicate.QUERIES: f"query {name}",
        Predicate.SENDS_TO: f"send to {name}", Predicate.AUTHENTICATES_TO: f"sign in to {name}",
        Predicate.DELEGATES_TO: f"use {name}", Predicate.INVOKES: f"call {name}",
    }.get(predicate, f"{predicate.value.lower()} {name}")


class Analysis:
    def __init__(self, view: View, decisions=None) -> None:
        """``decisions`` is what members recorded in the workspace (see :mod:`deputyguard.decisions`), or None."""
        self.v, self.p = view, view.p
        self.decisions = decisions
        self.today = view.now.date().isoformat()
        self.people_by_ref: dict[str, Person] = {person.person_id: person for person in self.p.people.values()}
        self.people_by_name: dict[str, list[Person]] = defaultdict(list)
        for person in self.p.people.values():
            self.people_by_name[normalize_name(person.display_name)].append(person)
        self._reach: dict[str, Reach] = {}
        self._plans: dict[str, ExitPlan] = {}
        self._caps: dict[str, list[CapabilityView]] = {}
        self._activity: dict[str, list] | None = None

    # -- small helpers --

    def name(self, node: Node) -> str:
        return node.display_name or node.native.id

    def label(self, scope_key: str) -> str:
        return self.v.scope_cfg[scope_key].label or scope_key

    def target(self, node: Node) -> TargetRef:
        return TargetRef(**self.v.resource_ref(node).model_dump(), classification=node.classification,
                         custodian=node.custodian)

    def config_scopes(self, edge: Edge) -> list[str]:
        return sorted({a.scope_key for a in edge.assertions if a.basis is not AssertionClass.OBSERVED})

    def edge_evidence(self, edge: Edge) -> list[str]:
        return self.v.evidence_ids([a.evidence_id for a in edge.assertions])

    def consumer_count(self, node: Node) -> int:
        visible, hidden = self.v.consumers(node)
        return len(visible) + hidden

    def stale_sources(self, *capabilities: Capability) -> list[str]:
        """Sources that could answer a question of this kind and are not current."""
        return [self.label(key) for key, cfg in self.v.scope_cfg.items()
                if any(cfg.has(c) for c in capabilities) and not self.v.fresh([key])
                and self.v.ctx.can_see(cfg.environment)]

    def relation_gaps(self) -> list[str]:
        """Sources that could hold a trigger, binding or grant and are not current."""
        return self.stale_sources(Capability.RELATIONS)

    def deployments(self, agent: Agent) -> list[Deployment]:
        return [d for d in self.v.deployments_of(agent)[0] if d.status == "established"]

    def reach(self, runtime_id: str) -> Reach:
        if runtime_id not in self._reach:
            self._reach[runtime_id] = reach(self.p, runtime_id)
        return self._reach[runtime_id]

    # -- owners --

    def person_state(self, person: Person) -> str:
        if person.presence is Presence.NOT_OBSERVED and person.disappearance_confirmed:
            return "not_on_roster"      # one roster without them is not yet a departure
        if person.status == "departed" or (person.end_date and person.end_date <= self.today):
            return "departed"
        if person.end_date:
            return "leaving"
        return "on_leave" if person.status == "on_leave" else "active"

    def owner_slots(self, agent: Agent) -> list[OwnerSlot]:
        """Who holds each role. A recorded acceptance stands in front of what the register names."""
        accepted = self.decisions.accepted if self.decisions is not None and agent.key else {}
        slots = []
        for role, name, ref in (("business", agent.business_owner, agent.business_owner_ref),
                                ("technical", agent.technical_owner, agent.technical_owner_ref),
                                ("backup", agent.deputy, agent.deputy_ref)):
            basis, held = "register", accepted.get((agent.key, role))
            if held is not None:
                name, ref, basis = None, held.person_ref, "accepted"
            person = self.people_by_ref.get(ref) if ref else None
            if person is not None:
                status = self.person_state(person)
            elif ref:
                status = "not_matched" if self.p.people else "roster_unavailable"
            else:
                status = "name_only" if name else "unassigned"
            slots.append(OwnerSlot(
                role=role, name=name or (person.display_name if person else None),
                person_id=person.id if person else None, roster_status=status,
                end_date=person.end_date if person else None,
                evidence=self.v.evidence_ids(person.evidence[:1]) if person else [], basis=basis))
        return slots

    def accountable(self, agent: Agent) -> OwnerSlot | None:
        """The business owner, if they are on the current roster. Nobody else is accountable for the asset."""
        slot = next(s for s in self.owner_slots(agent) if s.role == "business")
        return slot if slot.roster_status in ("active", "on_leave") else None

    def namesakes(self, name: str | None) -> list[Person]:
        return self.people_by_name.get(normalize_name(name), []) if name else []

    def roles_of(self, agent: Agent, person: Person) -> list[str]:
        return [slot.role for slot in self.owner_slots(agent) if slot.person_id == person.id]

    def covered(self, agent: Agent, capability: "CapabilityView") -> bool:
        """Whether a standing approval or a reviewer's time-limited acceptance covers this exact path."""
        if self.decisions is None or not agent.key:
            return False
        return self.decisions.covers(agent.key, f"{capability.action}:{capability.resource.native.id}")

    # -- usage evidence --

    def usage(self, agent: Agent) -> UsageLabel:
        signals, evidence, scopes = set(), [], set()
        for deployment in self.deployments(agent):
            node = self.p.nodes[deployment.runtime_id]
            signals.update(node.signals)
            evidence += node.signal_evidence
            scopes.update(self.p.evidence[e].scope_key for e in node.signal_evidence if e in self.p.evidence)
        code = classify_signals(signals)
        label, decision = USAGE_LABELS[code]
        return UsageLabel(code=code, label=label, safe_decision=decision, signals=sorted(signals),
                          current=bool(scopes) and self.v.fresh(scopes), evidence=self.v.evidence_ids(evidence))

    # -- what starts it, what it acts as --

    def _trigger(self, source: Node, edges: list[Edge]) -> TriggerView:
        classes = sorted({a.basis.value for e in edges for a in e.assertions})
        if "authorized" in classes:
            sure = "confirmed"
        else:
            sure = next((c for c in ("declared", "observed") if c in classes), "unknown")
        scopes = {k for e in edges for k in self.config_scopes(e)} | set(source.scope_keys)
        return TriggerView(
            resource=self.v.resource(source), predicates=sorted({e.predicate.value for e in edges}),
            certainty=sure, basis=classes, state=source.state, current=bool(scopes) and self.v.fresh(scopes),
            evidence=[i for e in edges for i in self.edge_evidence(e)])

    def triggers(self, deployment: Deployment) -> list[TriggerView]:
        grouped: dict[str, list[Edge]] = defaultdict(list)
        for edge in self.reach(deployment.runtime_id).start_edges:
            if self.v.node_visible(edge.from_id):
                grouped[edge.from_id].append(edge)
        views = [self._trigger(self.p.nodes[source], edges) for source, edges in grouped.items()]
        return sorted(views, key=lambda t: t.resource.native.id)

    def identities(self, deployment: Deployment) -> list[IdentityView]:
        views = []
        for edge_id in self.p.out_edges.get(deployment.runtime_id, []):
            edge = self.p.edges[edge_id]
            if edge.predicate not in IDENTITY or not configured(edge) or removed(edge):
                continue
            if not self.v.node_visible(edge.to_id):
                continue
            node = self.p.nodes[edge.to_id]
            count = self.consumer_count(node)
            views.append(IdentityView(
                resource=self.v.resource_ref(node), predicate=edge.predicate.value, shared=count >= 2,
                consumers=count, certainty=certainty(edge), current=self.v.fresh(self.config_scopes(edge)),
                evidence=self.edge_evidence(edge)))
        return sorted(views, key=lambda i: i.resource.native.id)

    # -- what it can do --

    def _observed_targets(self, runtime_id: str) -> set[tuple[Predicate, str]]:
        return {(self.p.edges[e].predicate, self.p.edges[e].to_id)
                for e in self.p.out_edges.get(runtime_id, [])
                if any(a.basis is AssertionClass.OBSERVED for a in self.p.edges[e].assertions)}

    def _capability(self, path: Path, deployment: Deployment, observed: set) -> CapabilityView | None:
        if any(not self.v.node_visible(hop.node_id) for hop in path.hops):
            return None
        edge, target = path.terminal.edge, self.p.nodes[path.terminal.node_id]
        scopes = {k for hop in path.hops for k in self.config_scopes(hop.edge)}
        conditions: dict[str, str] = {}
        for assertion in edge.assertions:
            conditions.update(assertion.conditions)
        return CapabilityView(
            action=ACTION_NAME[edge.predicate], predicate=edge.predicate.value, resource=self.target(target),
            external=target.kind is ResourceKind.EXTERNAL_PARTY,
            via=[self.v.resource_ref(self.p.nodes[n]) for n in path.via], certainty=path.certainty,
            basis=sorted({a.basis.value for a in edge.assertions}), conditions=conditions,
            current=self.v.fresh(scopes), new_since_baseline=any(hop.edge.after_baseline for hop in path.hops),
            appeared_at=max((hop.edge.appeared_at for hop in path.hops if hop.edge.after_baseline and
                             hop.edge.appeared_at), default=None),
            via_shared=any(self.consumer_count(self.p.nodes[n]) >= 2 for n in path.via),
            observed=(edge.predicate, target.id) in observed, deployment_id=deployment.id,
            label="Could reach it · seen in use" if (edge.predicate, target.id) in observed
            else "Could reach it, not seen doing so",
            evidence=[i for hop in path.hops for i in self.edge_evidence(hop.edge)])

    def capabilities(self, agent: Agent) -> list[CapabilityView]:
        if agent.id not in self._caps:
            found = []
            for deployment in self.deployments(agent):
                observed = self._observed_targets(deployment.runtime_id)
                for path in self.reach(deployment.runtime_id).paths:
                    if path.terminal.edge.predicate in IDENTITY:
                        continue        # what it acts as is listed with where it runs
                    view = self._capability(path, deployment, observed)
                    if view is not None:
                        found.append(view)
            self._caps[agent.id] = sorted(found, key=lambda c: (c.action, c.resource.native.id, c.deployment_id))
        return self._caps[agent.id]

    # -- what it has done --

    def _activity_by_runtime(self) -> dict[str, list]:
        if self._activity is None:
            index: dict[str, list] = defaultdict(list)
            for record in self.p.evidence.values():
                if record.kind != "activity_observed" or record.superseded_by or not record.object_node_id:
                    continue
                actor = record.initiator_node_id or (None if record.details.get("bridge") else record.subject_node_id)
                if actor and self.v.evidence_visible(record):
                    index[actor].append(record)
            for records in index.values():
                records.sort(key=lambda r: (parse_timestamp(r.occurred_at), r.id))
            self._activity = index
        return self._activity

    def activity(self, runtime_id: str, *, after: datetime | None = None) -> list:
        """Successful operations attributed to this runtime, oldest first."""
        return [r for r in self._activity_by_runtime().get(runtime_id, [])
                if r.result == "success" and (after is None or parse_timestamp(r.occurred_at) > after)]

    def has_done(self, agent: Agent) -> tuple[list[ObservedOperation], list[AttemptView]]:
        operations, attempts = [], []
        for deployment in self.deployments(agent):
            reached = {(ACTION_NAME[p.terminal.edge.predicate], p.terminal.node_id)
                       for p in self.reach(deployment.runtime_id).paths}
            done, tried = defaultdict(list), defaultdict(list)
            for record in self._activity_by_runtime().get(deployment.runtime_id, []):
                (done if record.result == "success" else tried)[(record.action, record.object_node_id)].append(record)
            for (action, node_id), records in done.items():
                name = "sign_in" if action == "authenticate" else action
                operations.append(ObservedOperation(
                    action=name, resource=self.target(self.p.nodes[node_id]), count=len(records),
                    window=Window(first=records[0].occurred_at, last=records[-1].occurred_at),
                    configured_path=(name, node_id) in reached,
                    evidence=[r.id for r in reversed(records)][:20]))
            for (action, node_id), records in tried.items():
                counts = {result: sum(1 for r in records if r.result == result) for result in ("denied", "error", "unknown")}
                attempts.append(AttemptView(action=action, resource=self.target(self.p.nodes[node_id]), **counts,
                                            evidence=[r.id for r in reversed(records)][:20]))
        key = lambda item: (item.action, item.resource.native.id)   # noqa: E731
        return sorted(operations, key=key), sorted(attempts, key=key)

    def unattributed(self, agent: Agent) -> list[ReviewView]:
        reviews, _ = self.v.reviews_for(agent.id)
        return [self.v.review(r) for r in reviews if r.type == "unresolved_attribution"]

    # -- what turning it off involves --

    def _edge_state(self, edge: Edge, extra_scopes=()) -> str:
        """present | removed | missing_once | not_current, for a configured edge."""
        if edge.presence is Presence.NOT_OBSERVED:
            return "removed" if edge.disappearance_confirmed else "missing_once"
        return "present" if self.v.fresh(set(self.config_scopes(edge)) | set(extra_scopes)) else "not_current"

    def _source_of(self, edge: Edge | None, node: Node | None = None) -> tuple[str | None, str]:
        scopes = (self.config_scopes(edge) if edge else []) or (list(node.scope_keys) if node else [])
        if not scopes:
            return None, "IT generalist"
        return self.label(scopes[0]), self.v.scope_cfg[scopes[0]].owner

    def exit_plan(self, agent: Agent) -> ExitPlan:
        if agent.id not in self._plans:
            self._plans[agent.id] = self._build_exit_plan(agent)
        return self._plans[agent.id]

    def _build_exit_plan(self, agent: Agent) -> ExitPlan:
        v, p = self.v, self.p
        asset = agent.display_name or agent.key or "this system"
        checks: list[ExitCheck] = []
        steps: dict[str, list[Step]] = defaultdict(list)
        shared: dict[str, SharedView] = {}
        data: dict[str, DataView] = {}
        direct: set[str] = set()           # what this asset is itself bound to, as opposed to what it can reach
        gaps = self.relation_gaps()

        def check(obligation: str, status: str, text: str, node: Node | None = None, evidence=(), *,
                  edge: Edge | None = None, short: str | None = None, absent: bool = False) -> None:
            scopes = (self.config_scopes(edge) if edge else []) or (list(node.scope_keys) if node else [])
            # How firmly: a check nothing answers is not known, one that cannot be made is not confirmed, and the
            # rest are as firm as the source that would show them: a system's own answer, or a file somebody uploaded.
            answered = scopes or [key for key, cfg in v.scope_cfg.items() if cfg.has(Capability.RELATIONS)]
            firm = ("unknown" if absent or not answered else "open" if status == "unverified" else
                    "system" if all(v.scope_cfg[k].connector.startswith(SYSTEM_CONNECTORS) for k in answered)
                    else "file")
            source, owner = self._source_of(edge, node) if scopes else (None, None)
            if owner is None and status != "met":
                # No single source answers this one. Whoever owns the sources that are not current comes next.
                owner = ", ".join(sorted({cfg.owner for key, cfg in v.scope_cfg.items()
                                          if cfg.has(Capability.RELATIONS) and not v.fresh([key])
                                          and v.ctx.can_see(cfg.environment)})) or "IT generalist"
            reached = [v.states[k].watermark or v.states[k].last_success_at for k in scopes]
            checks.append(ExitCheck(
                obligation=obligation, status=status, text=text, short=short or text.rstrip("."),
                resource=v.resource_ref(node) if node else None, source=source, responsible=owner,
                as_of=min(reached, key=parse_timestamp) if reached and all(reached) else None,
                evidence=list(evidence), known=firm, nothing_known=absent))

        def step(kind: str, text: str, edge: Edge | None = None, node: Node | None = None, *,
                 responsible: str | None = None) -> None:
            source, owner = self._source_of(edge, node)
            on = node or (p.nodes.get(edge.to_id) if edge else None)
            steps[kind].append(Step(kind=kind, text=text, responsible=responsible or owner, verified_by=source,
                                    blocked=source is None or not v.fresh(
                                        self.config_scopes(edge) if edge else (node.scope_keys if node else [])),
                                    target=on.native.id if on else None, name=self.name(on) if on else None,
                                    generation=on.native.generation if on else None))

        def from_state(obligation: str, state: str, what: str, node: Node, evidence, *, subject: str,
                       edge: Edge | None = None) -> str:
            source = self._source_of(edge, node)[0]
            status, text, short = {
                "present": ("open", what, subject),
                "removed": ("met", f"No longer listed: {what[0].lower()}{what[1:]} (confirmed by complete exports).",
                            subject),
                "missing_once": ("unverified", f"Missing from the latest export only; not yet confirmed: {what}",
                                 f"{subject} (missing from one export only)"),
                "not_current": ("unverified", f"Last known, source out of date: {what}",
                                f"{subject} ({source or 'its source'} is out of date)"),
            }[state]
            check(obligation, status, text, node, evidence, edge=edge, short=short)
            return status

        def data_store(edge: Edge) -> None:
            store = p.nodes[edge.to_id]
            if store.id in data or removed(edge) or not v.node_visible(store.id):
                return
            state = v.observed_state(store)
            status = {"observed": "open", "not_observed": "met" if store.disappearance_confirmed else "unverified"}.get(
                state, "unverified")
            check("data", status, f"Data may remain in {self.name(store)}. Decide whether to dispose of it or keep it, "
                                  "and who decides.", store, self.edge_evidence(edge),
                  short=f"data in {self.name(store)}")
            data[store.id] = DataView(resource=self.target(store), relationship="writes", observed_state=state,
                                      evidence=self.edge_evidence(edge))
            step("decide_data", f"Decide whether to dispose of or keep {self.name(store)}, and record who decided.",
                 None, store, responsible=store.custodian)

        for deployment in self.deployments(agent):
            runtime = p.nodes[deployment.runtime_id]

            # Execution: everything that can start it.
            starters: dict[str, list[Edge]] = defaultdict(list)
            downstream = set(self.reach(runtime.id).nodes)
            for edge_id in p.in_edges.get(runtime.id, []):
                edge = p.edges[edge_id]
                if (edge.predicate in STARTS and configured(edge) and edge.from_id not in downstream
                        and v.node_visible(edge.from_id)):
                    starters[edge.from_id].append(edge)
            for source_id, edges in sorted(starters.items()):
                source, edge = p.nodes[source_id], edges[0]
                evidence = [i for e in edges for i in self.edge_evidence(e)]
                name = self.name(source)
                if all(e.status == "candidate" for e in edges):
                    check("execution", "unverified", f"{name} may start it. This link is a proposal, not a "
                                                     "confirmed trigger.", source, evidence,
                          short=f"{name} (a proposed link)")
                    continue
                state = self._edge_state(edge, source.scope_keys)
                if state == "present" and (source.state or "") in DISABLED_STATES:
                    check("execution", "met", f"{name} is {source.state}. Its definition is still present.",
                          source, evidence, edge=edge, short=name)
                else:
                    current_state = source.state or "state not reported"
                    from_state("execution", state, f"{name} can still start it ({current_state}).", source, evidence,
                               subject=name, edge=edge)
                if state != "removed":
                    step("disable_trigger", f"Disable {name} so that it no longer starts {asset}.", edge, source)
            if not starters:
                if gaps:
                    check("execution", "unverified", "No trigger is known, but these sources cannot be checked: "
                          + ", ".join(gaps) + ".", short="whether anything starts it")
                else:
                    check("execution", "met", "No trigger is known in current sources.", short="what starts it",
                          absent=True)

            # The runtime record itself.
            evidence = v.evidence_ids(runtime.evidence[:1])
            if runtime.referenced_only:
                check("runtime", "unverified", "No connected source has ever listed the place it runs.", runtime,
                      short="the place it runs (never listed by a connected source)")
            elif not v.fresh(runtime.scope_keys):
                check("runtime", "unverified", "The source that lists the place it runs is out of date.", runtime,
                      evidence, short="the place it runs (source out of date)")
            elif runtime.presence is Presence.NOT_OBSERVED:
                confirmed = runtime.disappearance_confirmed
                check("runtime", "met" if confirmed else "unverified",
                      "It is no longer listed in the place it ran (confirmed by complete exports)." if confirmed else
                      "It was missing, in the place it runs, from the latest export only.", runtime, evidence,
                      short="the place it runs" + ("" if confirmed else " (missing from one export only)"))
            elif (runtime.state or "") in DISABLED_STATES:
                check("runtime", "met", f"It is still listed in the place it runs, as {runtime.state}.", runtime, evidence)
            else:
                check("runtime", "open", "It is still listed in the place it runs.", runtime, evidence,
                      short="the place it runs")
            if not (runtime.presence is Presence.NOT_OBSERVED and runtime.disappearance_confirmed):
                step("retire_runtime", f"Switch it off or remove it in the place it runs ({runtime.native.id}).", None, runtime)

            # Bindings, grants, credentials and data.
            access_seen = False
            for edge_id in p.out_edges.get(runtime.id, []):
                edge = p.edges[edge_id]
                if not configured(edge) or edge.status == "candidate" or not v.node_visible(edge.to_id):
                    continue
                other, state, evidence = p.nodes[edge.to_id], self._edge_state(edge), self.edge_evidence(edge)
                name = self.name(other)
                direct.add(other.id)
                if edge.predicate is Predicate.WRITES:
                    data_store(edge)
                elif edge.predicate is Predicate.USES_CREDENTIAL:
                    from_state("credential", state, f"It still uses the credential reference {name}.", other, evidence,
                               subject=f"the credential reference {name}", edge=edge)
                    if state != "removed":
                        step("revoke_credential", f"Revoke the credential reference {name} with its custodian.", edge)
                elif edge.predicate in IDENTITY:
                    access_seen = True
                    consumers, hidden = v.consumers(other)
                    is_shared = len(consumers) + hidden >= 2
                    from_state("access", state, f"It is still bound to the identity {name}.", other, evidence,
                               subject=f"its connection to {name}", edge=edge)
                    if is_shared:
                        others = len(consumers) + hidden - 1
                        shared[other.id] = SharedView(
                            resource=v.resource_ref(other), relationship=edge.predicate.value, consumers=consumers,
                            consumers_omitted=hidden, safe_action="detach_binding_only",
                            broad_removal=Removal(allowed=False, reason=(
                                f"{others} other automation{'s' if others != 1 else ''} use{'' if others != 1 else 's'} "
                                "this identity. Disabling or deleting it would affect them.")))
                        if state != "removed":
                            step("detach_binding", f"Remove {asset}'s connection to {name}. Leave the identity in "
                                                   f"place: {others} other automation{'s' if others != 1 else ''} "
                                                   f"use{'' if others != 1 else 's'} it.", edge)
                        continue
                    if state != "removed":
                        step("detach_binding", f"Remove {asset}'s connection to {name}.", edge)
                    # No other user of this identity is known, so what it can still reach is this asset's to close.
                    for grant_id in p.out_edges.get(other.id, []):
                        grant = p.edges[grant_id]
                        if grant.predicate not in ACTION or not configured(grant) or not v.node_visible(grant.to_id):
                            continue
                        target = p.nodes[grant.to_id]
                        grant_state = self._edge_state(grant)
                        from_state("access", grant_state, f"{name} can still {phrase(grant.predicate, target)}. "
                                   "No other user of this identity is known.", target, self.edge_evidence(grant),
                                   subject=f"{name}'s access to {self.name(target)}", edge=grant)
                        if grant_state != "removed":
                            step("remove_access", f"Remove the grant that lets {name} "
                                                  f"{phrase(grant.predicate, target)}.", grant)
                elif edge.predicate in DELEGATION or edge.predicate in ACTION:
                    access_seen = True
                    from_state("access", state, f"It can still {phrase(edge.predicate, other)}.", other, evidence,
                               subject=f"its access to {name}", edge=edge)
                    if state != "removed":
                        kind = "remove_tool_binding" if edge.predicate in DELEGATION else "remove_access"
                        step(kind, f"Remove {asset}'s ability to {phrase(edge.predicate, other)}.", edge)
            if not access_seen:
                if gaps:
                    check("access", "unverified", "No connection or grant is known, but these sources cannot be "
                          "checked: " + ", ".join(gaps) + ".", short="whether it has any access")
                else:
                    check("access", "met", "No connection or grant is known in current sources.", short="its access",
                          absent=True)

            # Anything on its reach that others also depend on.
            for path in self.reach(runtime.id).paths:
                node = p.nodes[path.terminal.node_id]
                if node.id in shared or not v.node_visible(node.id):
                    continue
                consumers, hidden = v.consumers(node)
                if len(consumers) + hidden >= 2:
                    others = len(consumers) + hidden - 1
                    shared[node.id] = SharedView(
                        resource=v.resource_ref(node), relationship=path.terminal.edge.predicate.value,
                        consumers=consumers, consumers_omitted=hidden, safe_action="detach_binding_only",
                        broad_removal=Removal(allowed=False, reason=(
                            f"{others} other automation{'s' if others != 1 else ''} depend"
                            f"{'' if others != 1 else 's'} on it. Remove only this system's connection.")))

        limits = [g.boundary for g in v.coverage.gaps if g.status == "not_connected"]
        if gaps:
            check("visibility", "unverified", "These sources are out of date, so other triggers, connections or "
                  "grants cannot be ruled out: " + ", ".join(gaps) + ".",
                  short="other triggers or grants")
        else:
            check("visibility", "met", "Every source that could hold a trigger, connection or grant is current."
                  + (" Not covered at all: " + ", ".join(limits) + "." if limits else ""))

        order = ("disable_trigger", "detach_binding", "revoke_credential", "remove_tool_binding", "remove_access",
                 "decide_data", "retire_runtime")
        # Within a kind, by wording rather than by opaque id, so the same evidence gives the same list in
        # every workspace.
        ordered = [s for kind in order for s in sorted(steps[kind], key=lambda s: s.text)]
        ordered.append(Step(
            kind="recheck", responsible="IT generalist", verified_by=None, blocked=bool(gaps),
            text="Import fresh exports and confirm each item above from its own source." + (
                " This cannot be completed until these sources are current: " + ", ".join(gaps) + "." if gaps else "")))
        statuses = {c.status for c in checks}
        verification = "open" if "open" in statuses else ("blocked" if "unverified" in statuses else "clear_in_scope")
        checks.sort(key=lambda c: ("execution runtime access credential data visibility".split().index(c.obligation),
                                   -STATUS_RANK[c.status], c.text))
        # Who else stops working if something this asset is bound to is switched off rather than detached.
        accounts = {predicate.value for predicate in IDENTITY}
        survivors: dict[str, Survivor] = {}
        for node_id, entry in sorted(shared.items(), key=lambda kv: (kv[1].relationship not in accounts,
                                                                     kv[1].resource.native.id)):
            if node_id not in direct:
                continue
            users = len(entry.consumers) + entry.consumers_omitted
            for consumer in entry.consumers:
                if consumer.agent_id == agent.id:
                    continue
                key = consumer.agent_id or consumer.deployment_id
                if key in survivors:
                    survivors[key].also_shares.append(entry.resource)
                    continue
                who = consumer.agent_name or consumer.agent_key or "Something running that is on no systems list"
                thing = entry.resource.display_name or entry.resource.native.id
                if entry.relationship in accounts:
                    text = (f"{who} also uses this account. Turning it off would affect "
                            + ("both workflows." if users == 2 else f"all {users} workflows."))
                else:
                    text = f"{who} also uses {thing}. Remove only {asset}'s connection and leave {thing} in place."
                survivors[key] = Survivor(
                    asset=AssetRef(id=consumer.agent_id, key=consumer.agent_key, display_name=consumer.agent_name),
                    shares=entry.resource, also_shares=[], text=text)

        # What must stay: anything others depend on, and business records this asset only reads.
        preserve: dict[str, PreserveView] = {}
        for node_id in shared:
            node = p.nodes[node_id]
            preserve[node_id] = PreserveView(
                resource=self.target(node), reason="shared_resource",
                text=f"{self.name(node)} is shared. Remove only {asset}'s connection to it and leave it in place.")
        for deployment in self.deployments(agent):
            for path in self.reach(deployment.runtime_id).paths:
                node = p.nodes[path.terminal.node_id]
                if (node.id in preserve or node.id in data or not v.node_visible(node.id)
                        or node.kind is not ResourceKind.STORE
                        or path.terminal.edge.predicate not in (Predicate.READS, Predicate.QUERIES)):
                    continue
                preserve[node.id] = PreserveView(
                    resource=self.target(node), reason="business_record",
                    text=f"{self.name(node)} holds business records that {asset} reads. Retiring {asset} does not "
                         "remove them, and nothing here should.")

        return ExitPlan(checks=checks, steps=ordered, shared=sorted(shared.values(), key=lambda s: s.resource.native.id),
                        survivors=sorted(survivors.values(), key=lambda s: s.asset.key or ""),
                        preserve=sorted(preserve.values(), key=lambda x: (x.reason, x.resource.native.id)),
                        data_remaining=sorted(data.values(), key=lambda d: d.resource.native.id),
                        verification=verification, blocked_by=gaps, scope_limits=limits)

    # -- deployments, for the card --

    def deployment_view(self, deployment: Deployment) -> DeploymentView:
        return self.v.deployment(deployment)
