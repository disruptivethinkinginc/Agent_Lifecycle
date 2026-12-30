"""Deterministic projection of the observation log.

``project`` folds a tenant's accepted observations into agents, deployments, resources,
typed edges, products, people and open review items. It is a pure function of the
evidence: arrival order and ingestion time never change the result, so a replay yields
the same projection and the same digest.

Rules worth knowing before reading the code:

* A display name is never a join key. Only an explicit mapping ties a runtime to an agent.
* Two conflicting mappings leave the runtime disputed. It is counted under neither agent.
* Absence is bounded by the source contract: an item is ``not_observed`` only after a later
  *complete* snapshot of the same scope omits it. It is never called deleted.
* Assertion classes sit side by side on an edge. Agreement between sources promotes nothing.
* A denied or failed attempt is recorded as an attempt and never as access.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable

from pydantic import BaseModel

from .catalog import Catalog, default_catalog
from .domain import (ACTION_PREDICATE, ESTABLISHING, OBSERVATION, AssertionClass, Capability, NativeKey, OwnerRef,
                     Predicate, Presence, ResourceKind, TenantConfig, canonical_json, edge_id, iso, make_id,
                     node_id, normalize_name, resolve, sha256)
from .ingest import snapshot_item
from .store import QuarantineEntry, Store, StoredObservation, StoredRun

IDENTITY_PREDICATES = (Predicate.RUNS_AS, Predicate.CAN_ASSUME, Predicate.USES_CREDENTIAL)

REVIEW_SUMMARY = {
    "disputed_mapping": "Mappings assign this running system to more than one agent. It is counted under none "
                        "of them until an approver resolves it.",
    "candidate_link": "Something running that is mapped to nothing shares a display name with an agent on the systems list. A name can "
                      "propose a link but cannot establish one.",
    "unresolved_attribution": "Activity was observed on an identity that more than one running system can "
                              "use. The initiating agent is unknown.",
}


# --- projected records ---------------------------------------------------------------


class Node(BaseModel):
    id: str
    native: NativeKey
    kind: ResourceKind = ResourceKind.UNKNOWN
    display_name: str | None = None
    aliases: list[str] = []
    state: str | None = None
    owner_ref: OwnerRef | None = None
    classification: str | None = None
    custodian: str | None = None
    partition: str | None = None
    referenced_only: bool = True
    scope_keys: list[str] = []
    presence: Presence = Presence.UNKNOWN
    missing_since: str | None = None
    snapshots_missing: int = 0
    disappearance_confirmed: bool = False
    first_observed_at: str | None = None
    last_observed_at: str | None = None
    evidence: list[str] = []            # newest first
    signals: list[str] = []
    signal_evidence: list[str] = []
    appeared_at: str | None = None      # first snapshot that listed it, if that was after the baseline
    after_baseline: bool = False


class Assertion(BaseModel):
    """All statements of one class from one source about one edge, collapsed to the latest."""

    basis: AssertionClass
    scope_key: str
    evidence_id: str
    occurred_at: str
    first_occurred_at: str
    count: int
    valid_from: str | None = None
    valid_to: str | None = None
    grant_ref: str | None = None
    rights: list[str] = []
    conditions: dict[str, str] = {}
    bridge: str | None = None


class Edge(BaseModel):
    id: str
    from_id: str
    predicate: Predicate
    to_id: str
    assertions: list[Assertion] = []
    attempts: dict[str, int] = {"denied": 0, "error": 0, "unknown": 0}
    attempt_evidence: list[str] = []
    presence: Presence = Presence.UNKNOWN
    missing_since: str | None = None
    snapshots_missing: int = 0
    disappearance_confirmed: bool = False
    first_seen_at: str | None = None
    last_seen_at: str | None = None
    appeared_at: str | None = None          # first snapshot that listed it, if that was after the baseline
    after_baseline: bool = False

    @property
    def basis(self) -> list[str]:
        return sorted({a.basis.value for a in self.assertions})

    @property
    def status(self) -> str:
        classes = {a.basis for a in self.assertions}
        if classes & set(ESTABLISHING):
            return "established"
        return "candidate" if classes else "attempt_only"

    @property
    def scope_keys(self) -> list[str]:
        return sorted({a.scope_key for a in self.assertions})


class Deployment(BaseModel):
    id: str
    runtime_id: str
    environment: str
    status: str                              # established | disputed | unmapped
    agent_ids: list[str]
    basis: list[str] = []
    bridge_type: str | None = None
    evidence: list[str] = []
    revision_label: str | None = None
    config_fingerprint: str | None = None


class Agent(BaseModel):
    id: str
    key: str | None = None
    display_name: str | None = None
    aliases: list[str] = []
    lifecycle: str                           # registered | discovered_candidate | unregistered
    declared_lifecycle: str | None = None
    lifecycle_since: str | None = None
    asset_type: str = "unclassified"
    approval: str = "unreviewed"
    purpose: str | None = None
    risk_class: str = "unclassified"
    business_owner: str | None = None
    technical_owner: str | None = None
    deputy: str | None = None
    business_owner_ref: str | None = None
    technical_owner_ref: str | None = None
    deputy_ref: str | None = None
    review_due: str | None = None
    evidence: list[str] = []
    deployment_ids: list[str] = []
    disputed_deployment_ids: list[str] = []


class Review(BaseModel):
    id: str
    type: str
    summary: str
    subject_ids: list[str]
    agent_ids: list[str]
    candidate_agent_ids: list[str]
    evidence: list[str]


class EvidenceRecord(BaseModel):
    id: str
    kind: str
    scope_key: str
    run_id: str
    event_id: str
    event_version: int
    occurred_at: str
    occurred_at_source: str
    observed_at: str | None
    received_at: str
    payload_digest: str
    basis: str | None = None
    action: str | None = None
    result: str | None = None
    subject_node_id: str | None = None
    subject_agent_id: str | None = None
    subject_label: str | None = None
    object_node_id: str | None = None
    object_agent_id: str | None = None
    initiator_node_id: str | None = None     # the runtime a trusted, run-specific bridge names
    node_ids: list[str] = []
    details: dict = {}
    superseded_by: str | None = None
    item_key: str | None = None
    latest_for_item: bool = True


class RunFact(BaseModel):
    run_id: str
    ended_at: str
    watermark: str | None
    complete: bool
    reason_codes: list[str]
    observed_partitions: list[str]


class ScopeFacts(BaseModel):
    scope_key: str
    scope_id: str
    runs: int = 0
    latest: RunFact | None = None
    last_complete: RunFact | None = None
    first_complete: RunFact | None = None


class Person(BaseModel):
    id: str
    person_id: str
    display_name: str
    status: str
    team: str | None = None
    end_date: str | None = None
    worker_type: str | None = None
    presence: Presence = Presence.OBSERVED
    disappearance_confirmed: bool = False
    last_listed_at: str | None = None
    scope_keys: list[str] = []
    evidence: list[str] = []


class Installation(BaseModel):
    device_id: str
    team: str | None = None
    version: str | None = None
    scope_key: str
    evidence_id: str
    first_seen_at: str
    last_seen_at: str
    presence: Presence = Presence.OBSERVED
    disappearance_confirmed: bool = False

    @property
    def active(self) -> bool:
        """Still to be counted: listed, or missing without confirmation. One missed export is not removal."""
        return self.presence is not Presence.NOT_OBSERVED or not self.disappearance_confirmed


class AggregateReport(BaseModel):
    """What an aggregate source said. A count of devices, with no devices named."""

    scope_key: str
    device_count: int
    reported_at: str
    evidence: list[str]


class Product(BaseModel):
    id: str
    key: str
    name: str
    category: str | None = None
    match: str                               # catalog | ambiguous | unmatched
    ai_capable: bool = False
    approval: str = "unreviewed"
    approval_teams: list[str] = []
    approval_evidence: list[str] = []
    installations: list[Installation] = []
    aggregates: list[AggregateReport] = []
    scope_keys: list[str] = []
    first_seen_at: str | None = None
    last_seen_at: str | None = None
    after_baseline: bool = False
    appeared_at: str | None = None


@dataclass
class Projection:
    tenant_id: str
    as_of: datetime | None
    agents: dict[str, Agent]
    deployments: dict[str, Deployment]
    nodes: dict[str, Node]
    edges: dict[str, Edge]
    reviews: dict[str, Review]
    evidence: dict[str, EvidenceRecord]
    scopes: dict[str, ScopeFacts]
    people: dict[str, Person]
    products: dict[str, Product]
    observation_count: int
    digest: str = ""
    # Derived from quarantine. Kept outside the digest: rejected rows are not evidence.
    quarantined: dict[str, int] = field(default_factory=dict)
    conflicted: set[str] = field(default_factory=set)
    # Lookup indices.
    out_edges: dict[str, list[str]] = field(default_factory=dict)
    in_edges: dict[str, list[str]] = field(default_factory=dict)
    deployment_of: dict[str, str] = field(default_factory=dict)       # runtime node -> deployment

    def consumers(self, resource_id: str) -> list[str]:
        """Deployments joined to a resource by an established edge, in either direction."""
        found = set()
        for edge_key in self.out_edges.get(resource_id, []) + self.in_edges.get(resource_id, []):
            edge = self.edges[edge_key]
            if edge.status != "established":
                continue
            other = edge.to_id if edge.from_id == resource_id else edge.from_id
            if other in self.deployment_of and other != resource_id:
                found.add(self.deployment_of[other])
        return sorted(found)

    def agents_of(self, deployment_id: str) -> list[str]:
        return self.deployments[deployment_id].agent_ids


# --- the fold --------------------------------------------------------------------------


def project(store: Store, tenant_id: str, *, as_of: datetime | None = None,
            catalog: Catalog | None = None) -> Projection:
    tenant = store.tenant(tenant_id)
    if tenant is None:
        raise KeyError(tenant_id)
    return build(tenant, store.observations(tenant_id), store.runs(tenant_id), store.run_items(tenant_id),
                 store.quarantine(tenant_id), as_of=as_of, catalog=catalog or default_catalog())


def build(tenant: TenantConfig, observations: list[StoredObservation], runs: list[StoredRun],
          run_items: Iterable[tuple[str, str, str]], quarantine: list[QuarantineEntry], *,
          as_of: datetime | None, catalog: Catalog) -> Projection:
    return _Builder(tenant, observations, runs, run_items, quarantine, as_of, catalog).run()


class _Builder:
    def __init__(self, tenant, observations, runs, run_items, quarantine, as_of, catalog) -> None:
        self.tenant = tenant
        self.tid = tenant.id
        self.as_of = as_of
        self.catalog = catalog
        self.scope_cfg = {s.key: s for s in tenant.scopes}
        if as_of is not None:
            runs = [r for r in runs if r.ended_at <= as_of]
            observations = [o for o in observations if o.occurred_at <= as_of]
        self.observations = [o for o in observations if o.scope_key in self.scope_cfg]
        self.quarantine_entries = quarantine

        self.runs_by_scope: dict[str, list[StoredRun]] = defaultdict(list)
        for run in sorted(runs, key=lambda r: (r.ended_at, r.run_id)):
            if run.scope_key in self.scope_cfg:
                self.runs_by_scope[run.scope_key].append(run)
        run_index = {(r.scope_key, r.run_id): r for rs in self.runs_by_scope.values() for r in rs}
        self.item_runs: dict[tuple[str, str], list[StoredRun]] = defaultdict(list)
        for scope_key, run_id, item in run_items:
            run = run_index.get((scope_key, run_id))
            if run is not None:
                self.item_runs[(scope_key, item)].append(run)
        for listed in self.item_runs.values():
            listed.sort(key=lambda r: (r.ended_at, r.run_id))
        self.first_complete = {k: next((r for r in rs if r.complete), None) for k, rs in self.runs_by_scope.items()}

        self.nodes: dict[str, Node] = {}
        self.edges: dict[str, Edge] = {}
        self.models = {}

    # -- small helpers --

    def _touch(self, key: NativeKey) -> Node:
        nid = node_id(self.tid, key)
        if nid not in self.nodes:
            self.nodes[nid] = Node(id=nid, native=key)
        return self.nodes[nid]

    def _node(self, ref, scope_key: str) -> Node:
        return self._touch(resolve(ref, self.scope_cfg[scope_key]))

    def _presence(self, scope_key: str, item: str):
        """Presence of one snapshot item in one scope, or ``None`` if the scope cannot bound absence."""
        if self.scope_cfg[scope_key].mode != "snapshot":
            return None
        listed = self.item_runs.get((scope_key, item), [])
        if not listed:
            return (Presence.OBSERVED, None, 0, False)
        last_seen = listed[-1]
        later = [r for r in self.runs_by_scope[scope_key] if r.complete and r.ended_at > last_seen.ended_at]
        if not later:
            return (Presence.OBSERVED, None, 0, False)
        needed = self.tenant.policy.disappearance_confirmations
        return (Presence.NOT_OBSERVED, iso(later[0].ended_at), len(later), len(later) >= needed)

    @staticmethod
    def _combine(parts: list, *, default: Presence):
        known = [p for p in parts if p is not None]
        if not known:
            return (default, None, 0, False)
        if any(p[0] is Presence.OBSERVED for p in known):
            return (Presence.OBSERVED, None, 0, False)
        return (Presence.NOT_OBSERVED, max(p[1] for p in known), min(p[2] for p in known), all(p[3] for p in known))

    def _first_listing(self, scope_key: str, item: str):
        """``(first run that listed the item, whether that was after the scope's baseline)``."""
        listed = self.item_runs.get((scope_key, item), [])
        if not listed:
            return None, False
        baseline = self.first_complete.get(scope_key)
        return listed[0], baseline is not None and listed[0].ended_at > baseline.ended_at

    # -- the fold --

    def run(self) -> Projection:
        by_event: dict[tuple[str, str], list[StoredObservation]] = defaultdict(list)
        for obs in self.observations:
            by_event[(obs.scope_key, obs.event_id)].append(obs)
            self.models[obs.evidence_id] = OBSERVATION.validate_python(obs.payload)
        superseded: dict[str, str] = {}
        effective: list[StoredObservation] = []
        for versions in by_event.values():
            versions.sort(key=lambda o: o.event_version)
            effective.append(versions[-1])
            for older in versions[:-1]:
                superseded[older.evidence_id] = versions[-1].evidence_id
        effective.sort(key=lambda o: (o.occurred_at, o.scope_key, o.event_id, o.event_version))
        self.effective = effective

        sightings: dict[str, list[StoredObservation]] = defaultdict(list)
        relation_groups: dict[str, dict[tuple, list[StoredObservation]]] = defaultdict(lambda: defaultdict(list))
        edge_meta: dict[str, tuple[str, Predicate, str]] = {}
        attempts: dict[str, list[tuple[StoredObservation, str]]] = defaultdict(list)
        declarations: dict[str, list[StoredObservation]] = defaultdict(list)
        mappings: dict[str, dict[str, list[StoredObservation]]] = defaultdict(lambda: defaultdict(list))
        unbridged: list[tuple[StoredObservation, str, Predicate, str]] = []
        signals: dict[str, list[StoredObservation]] = defaultdict(list)
        mapped_runtimes: set[str] = set()

        def edge_key(source: Node, predicate: Predicate, target: Node) -> str:
            eid = edge_id(self.tid, source.id, predicate.value, target.id)
            edge_meta[eid] = (source.id, predicate, target.id)
            return eid

        for obs in effective:
            model, scope = self.models[obs.evidence_id], self.scope_cfg[obs.scope_key]
            kind = obs.kind
            if kind == "object_seen":
                sightings[self._node(model.subject, obs.scope_key).id].append(obs)
            elif kind == "relation_asserted":
                source, target = self._node(model.subject, obs.scope_key), self._node(model.object, obs.scope_key)
                relation_groups[edge_key(source, model.predicate, target)][
                    (obs.scope_key, model.attribution, None)].append(obs)
            elif kind == "activity_observed":
                actor, target = self._node(model.subject, obs.scope_key), self._node(model.object, obs.scope_key)
                predicate = ACTION_PREDICATE[model.action]
                honoured = model.bridge is not None and scope.has(Capability.ATTRIBUTION)
                initiator = self._node(model.bridge.runtime, obs.scope_key) if honoured else None
                bridge = model.bridge.type if honoured else None
                actor_edge = edge_key(actor, predicate, target)
                initiator_edge = (edge_key(initiator, predicate, target)
                                  if initiator is not None and initiator.id != actor.id else None)
                if model.result == "success":
                    relation_groups[actor_edge][(obs.scope_key, "observed", bridge)].append(obs)
                    if initiator_edge:
                        relation_groups[initiator_edge][(obs.scope_key, "observed", bridge)].append(obs)
                    if not honoured:
                        unbridged.append((obs, actor.id, predicate, target.id))
                else:
                    attempts[actor_edge].append((obs, model.result))
                    if initiator_edge:
                        attempts[initiator_edge].append((obs, model.result))
            elif kind == "agent_declared":
                declarations[model.agent_key].append(obs)
            elif kind == "deployment_mapped":
                runtime = self._node(model.subject, obs.scope_key)
                mapped_runtimes.add(runtime.id)
                mappings[runtime.id][model.agent_key].append(obs)
            elif kind == "usage_signal":
                signals[self._node(model.subject, obs.scope_key).id].append(obs)
            elif kind in ("installation_seen", "decision_recorded"):
                self._node(model.subject, obs.scope_key)

        self._fill_nodes(sightings, signals)
        self._fill_edges(relation_groups, edge_meta, attempts)
        out_edges, in_edges = defaultdict(list), defaultdict(list)
        for edge in sorted(self.edges.values(), key=lambda e: e.id):
            out_edges[edge.from_id].append(edge.id)
            in_edges[edge.to_id].append(edge.id)

        agents, deployments, reviews = self._resolve_identity(declarations, mappings, mapped_runtimes)
        deployment_of = {d.runtime_id: d.id for d in deployments.values()}
        projection = Projection(
            tenant_id=self.tid, as_of=self.as_of, agents=agents, deployments=deployments, nodes=self.nodes,
            edges=self.edges, reviews=reviews, evidence={}, scopes=self._scope_facts(), people=self._people(),
            products=self._products(), observation_count=len(self.observations),
            out_edges=dict(out_edges), in_edges=dict(in_edges), deployment_of=deployment_of)
        self._unresolved_attribution(projection, unbridged)
        projection.evidence = self._evidence_index(superseded, agents)
        projection.quarantined = dict(Counter(q.scope_key for q in self.quarantine_entries if q.scope_key))
        projection.conflicted = {q.conflicts_with for q in self.quarantine_entries if q.conflicts_with}
        projection.digest = _digest(projection)
        return projection

    def _fill_nodes(self, sightings, signals) -> None:
        for nid, seen in sightings.items():
            node = self.nodes[nid]
            latest = self.models[seen[-1].evidence_id]
            names = [self.models[o.evidence_id].display_name for o in seen]
            scope_keys = sorted({o.scope_key for o in seen})
            presence = self._combine([self._presence(k, "n|" + nid) for k in scope_keys], default=Presence.OBSERVED)
            node.kind = latest.resource_kind
            node.display_name = latest.display_name
            node.aliases = sorted({n for n in names if n})
            node.state, node.owner_ref = latest.state, latest.owner_ref
            node.classification, node.custodian, node.partition = (
                latest.classification, latest.custodian, latest.partition)
            node.referenced_only = False
            node.scope_keys = scope_keys
            node.presence, node.missing_since, node.snapshots_missing, node.disappearance_confirmed = presence
            node.first_observed_at, node.last_observed_at = iso(seen[0].occurred_at), iso(seen[-1].occurred_at)
            node.evidence = [o.evidence_id for o in reversed(seen)]
            listings = [self._first_listing(k, "n|" + nid) for k in scope_keys]
            listings = [(run, after) for run, after in listings if run is not None]
            if listings and all(after for _, after in listings):
                node.after_baseline, node.appeared_at = True, iso(min(run.ended_at for run, _ in listings))
        for nid, seen in signals.items():
            node = self.nodes[nid]
            node.signals = sorted({self.models[o.evidence_id].signal for o in seen})
            node.signal_evidence = [o.evidence_id for o in reversed(seen)]

    def _fill_edges(self, relation_groups, edge_meta, attempts) -> None:
        for eid, (source, predicate, target) in edge_meta.items():
            edge = Edge(id=eid, from_id=source, predicate=predicate, to_id=target)
            parts, listings = [], []
            for (scope_key, basis, bridge), group in sorted(
                    relation_groups.get(eid, {}).items(), key=lambda kv: (kv[0][1], kv[0][0], kv[0][2] or "")):
                last = self.models[group[-1].evidence_id]
                edge.assertions.append(Assertion(
                    basis=AssertionClass(basis), scope_key=scope_key, evidence_id=group[-1].evidence_id,
                    occurred_at=iso(group[-1].occurred_at), first_occurred_at=iso(group[0].occurred_at),
                    count=len(group), valid_from=getattr(last, "valid_from", None),
                    valid_to=getattr(last, "valid_to", None), grant_ref=getattr(last, "grant_ref", None),
                    rights=list(getattr(last, "rights", ())), conditions=dict(getattr(last, "conditions", {})),
                    bridge=bridge))
                if basis != "observed":
                    item = f"e|{eid}|{basis}"
                    parts.append(self._presence(scope_key, item))
                    if basis == "authorized":
                        listings.append(self._first_listing(scope_key, item))
            edge.presence, edge.missing_since, edge.snapshots_missing, edge.disappearance_confirmed = (
                self._combine(parts, default=Presence.UNKNOWN))
            tried = attempts.get(eid, [])
            for _, result in tried:
                edge.attempts[result] += 1
            edge.attempt_evidence = [o.evidence_id for o, _ in reversed(tried)]
            if edge.assertions:
                edge.first_seen_at = min(a.first_occurred_at for a in edge.assertions)
                edge.last_seen_at = max(a.occurred_at for a in edge.assertions)
            first_runs = [(run, after) for run, after in listings if run is not None]
            if first_runs and all(after for _, after in first_runs):
                edge.after_baseline = True
                edge.appeared_at = iso(min(run.ended_at for run, _ in first_runs))
            self.edges[eid] = edge

    def _resolve_identity(self, declarations, mappings, mapped_runtimes):
        agents: dict[str, Agent] = {}
        deployments: dict[str, Deployment] = {}
        reviews: dict[str, Review] = {}

        def agent_for(key: str) -> Agent:
            aid = make_id("agt", self.tid, "key", key)
            if aid in agents:
                return agents[aid]
            declared = declarations.get(key)
            if not declared:
                agents[aid] = Agent(id=aid, key=key, lifecycle="unregistered")
                return agents[aid]
            models = [self.models[o.evidence_id] for o in declared]
            latest = models[-1]
            since = declared[-1].occurred_at
            for obs, model in zip(reversed(declared), reversed(models)):
                if model.lifecycle != latest.lifecycle:
                    break
                since = obs.occurred_at
            agents[aid] = Agent(
                id=aid, key=key, display_name=latest.display_name,
                aliases=sorted({m.display_name for m in models}), lifecycle="registered",
                declared_lifecycle=latest.lifecycle, lifecycle_since=iso(since), asset_type=latest.asset_type,
                approval=latest.approval, purpose=latest.purpose, risk_class=latest.risk_class,
                business_owner=latest.business_owner, technical_owner=latest.technical_owner,
                deputy=latest.deputy, business_owner_ref=latest.business_owner_ref,
                technical_owner_ref=latest.technical_owner_ref, deputy_ref=latest.deputy_ref,
                review_due=latest.review_due, evidence=[o.evidence_id for o in reversed(declared)])
            return agents[aid]

        for key in sorted(declarations):
            agent_for(key)

        registered_names: dict[str, list[str]] = defaultdict(list)
        for agent in list(agents.values()):
            for alias in agent.aliases:
                registered_names[normalize_name(alias)].append(agent.id)

        runtimes = sorted({n.id for n in self.nodes.values() if n.kind is ResourceKind.AGENT_RUNTIME} | mapped_runtimes)
        for runtime_id in runtimes:
            node = self.nodes[runtime_id]
            dep_id = make_id("dep", self.tid, *node.native.parts())
            claims = mappings.get(runtime_id, {})
            keys = sorted(claims)
            if len(keys) == 1:
                agent = agent_for(keys[0])
                latest = self.models[claims[keys[0]][-1].evidence_id]
                deployments[dep_id] = Deployment(
                    id=dep_id, runtime_id=runtime_id, environment=node.native.environment, status="established",
                    agent_ids=[agent.id], basis=["declared"], bridge_type=latest.bridge_type,
                    evidence=[o.evidence_id for o in reversed(claims[keys[0]])],
                    revision_label=latest.revision_label, config_fingerprint=latest.config_fingerprint)
                agent.deployment_ids.append(dep_id)
            elif len(keys) > 1:
                candidates = [agent_for(k) for k in keys]
                evidence = [claims[k][-1].evidence_id for k in keys]
                deployments[dep_id] = Deployment(
                    id=dep_id, runtime_id=runtime_id, environment=node.native.environment, status="disputed",
                    agent_ids=sorted(a.id for a in candidates), basis=["declared"], evidence=evidence)
                for agent in candidates:
                    agent.disputed_deployment_ids.append(dep_id)
                rid = make_id("rev", self.tid, "disputed_mapping", runtime_id)
                reviews[rid] = Review(
                    id=rid, type="disputed_mapping", summary=REVIEW_SUMMARY["disputed_mapping"],
                    subject_ids=[runtime_id], agent_ids=sorted(a.id for a in candidates),
                    candidate_agent_ids=sorted(a.id for a in candidates), evidence=evidence)
            else:
                aid = make_id("agt", self.tid, "native", *node.native.parts())
                agents[aid] = Agent(id=aid, display_name=node.display_name, aliases=list(node.aliases),
                                    lifecycle="discovered_candidate", deployment_ids=[dep_id])
                deployments[dep_id] = Deployment(
                    id=dep_id, runtime_id=runtime_id, environment=node.native.environment, status="unmapped",
                    agent_ids=[aid])
                matches = sorted({a for alias in node.aliases for a in registered_names.get(normalize_name(alias), [])})
                if matches:
                    rid = make_id("rev", self.tid, "candidate_link", runtime_id)
                    reviews[rid] = Review(
                        id=rid, type="candidate_link", summary=REVIEW_SUMMARY["candidate_link"],
                        subject_ids=[runtime_id], agent_ids=sorted([aid, *matches]),
                        candidate_agent_ids=matches, evidence=node.evidence[:1])
        for agent in agents.values():
            agent.deployment_ids.sort()
            agent.disputed_deployment_ids.sort()
        return agents, deployments, reviews

    def _unresolved_attribution(self, projection: Projection, unbridged) -> None:
        grouped: dict[tuple[str, Predicate, str], list[StoredObservation]] = defaultdict(list)
        for obs, actor_id, predicate, target_id in unbridged:
            grouped[(actor_id, predicate, target_id)].append(obs)
        for (actor_id, predicate, target_id), group in grouped.items():
            if actor_id in projection.deployment_of:
                continue  # the actor is itself a runtime; nothing to attribute
            users = set()
            for edge_key in projection.in_edges.get(actor_id, []):
                edge = projection.edges[edge_key]
                if (edge.predicate in IDENTITY_PREDICATES and edge.status == "established"
                        and edge.from_id in projection.deployment_of):
                    users.add(projection.deployment_of[edge.from_id])
            if len(users) < 2:
                continue  # one known user is still not proof; the activity simply stays on the identity
            candidates = sorted({a for d in users for a in projection.agents_of(d)})
            rid = make_id("rev", self.tid, "unresolved_attribution", actor_id, predicate.value, target_id)
            projection.reviews[rid] = Review(
                id=rid, type="unresolved_attribution", summary=REVIEW_SUMMARY["unresolved_attribution"],
                subject_ids=[actor_id, target_id], agent_ids=candidates, candidate_agent_ids=candidates,
                evidence=[o.evidence_id for o in reversed(group)][:10])

    def _scope_facts(self) -> dict[str, ScopeFacts]:
        def fact(run: StoredRun | None) -> RunFact | None:
            if run is None:
                return None
            return RunFact(run_id=run.run_id, ended_at=iso(run.ended_at), watermark=iso(run.watermark),
                           complete=run.complete, reason_codes=list(run.reason_codes),
                           observed_partitions=list(run.observed_partitions))
        facts = {}
        for key in self.scope_cfg:
            runs = self.runs_by_scope.get(key, [])
            complete = [r for r in runs if r.complete]
            facts[key] = ScopeFacts(
                scope_key=key, scope_id=self.tenant.scope_id(key), runs=len(runs),
                latest=fact(runs[-1] if runs else None), last_complete=fact(complete[-1] if complete else None),
                first_complete=fact(complete[0] if complete else None))
        return facts

    def _people(self) -> dict[str, Person]:
        listed: dict[str, list[StoredObservation]] = defaultdict(list)
        for obs in self.effective:
            if obs.kind == "person_listed":
                listed[self.models[obs.evidence_id].person_id].append(obs)
        people = {}
        for person_id, rows in listed.items():
            latest = self.models[rows[-1].evidence_id]
            scope_keys = sorted({o.scope_key for o in rows})
            presence, _, _, confirmed = self._combine([self._presence(k, "p|" + person_id) for k in scope_keys],
                                                      default=Presence.OBSERVED)
            pid = make_id("per", self.tid, person_id)
            people[pid] = Person(
                id=pid, person_id=person_id, display_name=latest.display_name, status=latest.status,
                team=latest.team, end_date=latest.end_date, worker_type=latest.worker_type, presence=presence,
                disappearance_confirmed=confirmed,
                last_listed_at=iso(rows[-1].occurred_at), scope_keys=scope_keys,
                evidence=[o.evidence_id for o in reversed(rows)])
        return people

    def _products(self) -> dict[str, Product]:
        installs: dict[str, dict[tuple[str, str], list[StoredObservation]]] = defaultdict(lambda: defaultdict(list))
        aggregates: dict[str, dict[str, list[StoredObservation]]] = defaultdict(lambda: defaultdict(list))
        names: dict[str, str] = {}
        matches = {}
        reviews: dict[str, list[StoredObservation]] = defaultdict(list)
        listings: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
        for obs in self.effective:
            model = self.models[obs.evidence_id]
            if obs.kind == "product_reviewed":
                reviews[model.product_key].append(obs)
            if obs.kind not in ("installation_seen", "software_reported"):
                continue
            match = self.catalog.match(model.product_name, model.publisher)
            matches[match.key] = match
            names[match.key] = match.entry.name if match.entry else model.product_name
            item = snapshot_item(self.tid, self.scope_cfg[obs.scope_key], model)
            listings[match.key][obs.scope_key].append(self._first_listing(obs.scope_key, item))
            if obs.kind == "installation_seen":
                device = self._node(model.subject, obs.scope_key)
                installs[match.key][(obs.scope_key, device.id)].append(obs)
            else:
                aggregates[match.key][obs.scope_key].append(obs)

        products = {}
        for key, match in matches.items():
            pid = make_id("prd", self.tid, key)
            product = Product(id=pid, key=key, name=names[key], match=match.status, ai_capable=match.ai_capable,
                              category=match.entry.category if match.entry else None)
            seen_times = []
            for (scope_key, device_id), rows in sorted(installs.get(key, {}).items()):
                latest = self.models[rows[-1].evidence_id]
                presence = self._presence(scope_key, snapshot_item(self.tid, self.scope_cfg[scope_key], latest))
                product.installations.append(Installation(
                    device_id=device_id, team=latest.team, version=latest.version, scope_key=scope_key,
                    evidence_id=rows[-1].evidence_id, first_seen_at=iso(rows[0].occurred_at),
                    last_seen_at=iso(rows[-1].occurred_at), presence=presence[0] if presence else Presence.OBSERVED,
                    disappearance_confirmed=bool(presence and presence[3])))
                seen_times += [rows[0].occurred_at, rows[-1].occurred_at]
            for scope_key, rows in sorted(aggregates.get(key, {}).items()):
                newest_run = rows[-1].run_id
                current = [o for o in rows if o.run_id == newest_run]
                product.aggregates.append(AggregateReport(
                    scope_key=scope_key, device_count=sum(self.models[o.evidence_id].device_count for o in current),
                    reported_at=iso(rows[-1].occurred_at), evidence=[o.evidence_id for o in reversed(current)]))
                seen_times += [rows[0].occurred_at, rows[-1].occurred_at]
            product.scope_keys = sorted({scope for scope, _ in installs.get(key, {})} | set(aggregates.get(key, {})))
            product.first_seen_at, product.last_seen_at = iso(min(seen_times)), iso(max(seen_times))
            # New only if every source that lists it first did so after that source's baseline snapshot.
            per_scope = []
            for scope_key, firsts in listings[key].items():
                runs = [(run, after) for run, after in firsts if run is not None]
                if runs:
                    earliest = min(runs, key=lambda pair: pair[0].ended_at)
                    per_scope.append(earliest)
            if per_scope and all(after for _, after in per_scope):
                product.after_baseline = True
                product.appeared_at = iso(min(run.ended_at for run, _ in per_scope))
            decided = reviews.get(key)
            if decided:
                latest = self.models[decided[-1].evidence_id]
                product.approval, product.approval_teams = latest.status, sorted(latest.teams)
                product.approval_evidence = [o.evidence_id for o in reversed(decided)]
            products[pid] = product
        return products

    def _evidence_index(self, superseded: dict[str, str], agents: dict[str, Agent]) -> dict[str, EvidenceRecord]:
        latest_for_item: dict[tuple[str, str], str] = {}
        for obs in self.effective:
            scope = self.scope_cfg[obs.scope_key]
            item = snapshot_item(self.tid, scope, self.models[obs.evidence_id])
            if item is not None:
                latest_for_item[(obs.scope_key, item)] = obs.evidence_id

        index = {}
        for obs in self.observations:
            model, scope = self.models[obs.evidence_id], self.scope_cfg[obs.scope_key]
            record = EvidenceRecord(
                id=obs.evidence_id, kind=obs.kind, scope_key=obs.scope_key, run_id=obs.run_id,
                event_id=obs.event_id, event_version=obs.event_version, occurred_at=iso(obs.occurred_at),
                occurred_at_source=obs.occurred_at_source, observed_at=iso(obs.observed_at),
                received_at=iso(obs.received_at), payload_digest=obs.payload_digest,
                superseded_by=superseded.get(obs.evidence_id))
            item = snapshot_item(self.tid, scope, model)
            if item is not None and scope.mode == "snapshot":
                record.item_key = item
                record.latest_for_item = latest_for_item.get((obs.scope_key, item)) == obs.evidence_id
            nodes = []
            if hasattr(model, "subject"):
                record.subject_node_id = node_id(self.tid, resolve(model.subject, scope))
                nodes.append(record.subject_node_id)
            if hasattr(model, "object"):
                record.object_node_id = node_id(self.tid, resolve(model.object, scope))
                nodes.append(record.object_node_id)
            kind = obs.kind
            if kind == "object_seen":
                record.action, record.result = "list", "present"
                record.details = _compact(resource_kind=model.resource_kind.value, state=model.state,
                                          classification=model.classification, partition=model.partition)
            elif kind == "relation_asserted":
                record.basis, record.action, record.result = model.attribution, model.predicate.value, "asserted"
                record.details = _compact(grant_ref=model.grant_ref, rights=list(model.rights) or None,
                                          conditions=dict(model.conditions) or None,
                                          valid_from=model.valid_from, valid_to=model.valid_to)
            elif kind == "activity_observed":
                honoured = model.bridge is not None and scope.has(Capability.ATTRIBUTION)
                record.basis = "observed" if model.result == "success" else None
                record.action, record.result = model.action, model.result
                if model.bridge is not None:
                    initiator = node_id(self.tid, resolve(model.bridge.runtime, scope))
                    nodes.append(initiator)
                    record.initiator_node_id = initiator if honoured else None
                record.details = _compact(bridge=model.bridge.type if model.bridge else None,
                                          bridge_honoured=honoured if model.bridge else None)
            elif kind == "agent_declared":
                record.basis, record.action, record.result = "declared", "declare", "recorded"
                record.subject_agent_id = make_id("agt", self.tid, "key", model.agent_key)
                record.subject_label = model.display_name
                record.details = _compact(agent_key=model.agent_key, lifecycle=model.lifecycle,
                                          risk_class=model.risk_class, asset_type=model.asset_type,
                                          approval=model.approval, business_owner=model.business_owner,
                                          technical_owner=model.technical_owner, deputy=model.deputy)
            elif kind == "deployment_mapped":
                record.basis, record.action, record.result = "declared", "map", "recorded"
                record.object_agent_id = make_id("agt", self.tid, "key", model.agent_key)
                record.details = _compact(agent_key=model.agent_key, revision_label=model.revision_label,
                                          bridge_type=model.bridge_type, config_fingerprint=model.config_fingerprint,
                                          manifest_digest=model.manifest_digest)
            elif kind == "software_reported":
                record.action, record.result = "report", "present"
                record.subject_label = model.product_name
                record.details = _compact(grain="aggregate", device_count=model.device_count, version=model.version)
            elif kind == "installation_seen":
                record.action, record.result = "list", "installed"
                record.subject_label = model.product_name
                record.details = _compact(grain="device", version=model.version, team=model.team)
            elif kind == "person_listed":
                record.action, record.result = "list", model.status
                record.subject_label = model.display_name
                record.details = _compact(end_date=model.end_date, team=model.team, worker_type=model.worker_type)
            elif kind == "product_reviewed":
                record.basis, record.action, record.result = "declared", "review", model.status
                record.subject_label = model.product_key
                record.details = _compact(teams=list(model.teams) or None)
            elif kind == "usage_signal":
                record.action, record.result = "signal", model.signal
            elif kind == "decision_recorded":
                # References to where each supporting record is kept. No reason text, score or name is held.
                record.action, record.result = "decide", model.outcome
                record.subject_label = model.decision_ref
                record.details = _compact(
                    decision_ref=model.decision_ref, business_activity=model.business_activity,
                    model_revision=model.model_revision, score_source=model.score_source,
                    score_revision=model.score_revision, human_review_ref=model.human_review_ref,
                    reason_ref=model.reason_ref, notice_ref=model.notice_ref,
                    notice_required=model.notice_required or None, complaint_ref=model.complaint_ref)
            record.node_ids = sorted(set(nodes))
            index[record.id] = record
        return index


def _compact(**values) -> dict:
    return {k: v for k, v in values.items() if v is not None}


def _digest(projection: Projection) -> str:
    def dump(records: dict) -> dict:
        return {key: records[key].model_dump(mode="json") for key in sorted(records)}
    evidence = dump(projection.evidence)
    for record in evidence.values():
        record.pop("received_at")  # ingestion time is not part of what the evidence means
    body = {
        "agents": dump(projection.agents), "deployments": dump(projection.deployments),
        "nodes": dump(projection.nodes), "edges": dump(projection.edges), "reviews": dump(projection.reviews),
        "scopes": dump(projection.scopes), "people": dump(projection.people),
        "products": dump(projection.products), "evidence": evidence,
    }
    return "sha256:" + sha256(canonical_json(body))
