"""One domain service behind every interface.

REST, MCP and the console call the same methods and get the same Pydantic models back,
so identity, coverage, uncertainty and errors cannot drift between them. Every method
takes an :class:`AuthContext`; the tenant is read from it and from nowhere else.

Order of checks, the same everywhere: permission (403, before any lookup), request shape
(400), then the lookup itself, where missing, foreign, malformed and environment-hidden
all give the same 404.
"""
from __future__ import annotations

import os
import threading
from collections import Counter, OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Literal

from pydantic import BaseModel

from . import cursor as cursors
from .authz import AuthContext
from .domain import (ESTABLISHING, ID_PATTERN, Presence, ScopeStatus, SourceScopeConfig, TenantConfig, iso,
                     parse_timestamp)
from .known import Known, Provenance
from .errors import Forbidden, InvalidRequest, NotFound, ServiceError
from .projection import (Agent, Deployment, Edge, EvidenceRecord, Node, Projection, Review, ScopeFacts, project)
from .store import Store

DEFAULT_LIMIT, MAX_LIMIT = 50, 200
WITHHELD = ["source_body", "prompts", "credential_values", "document_content", "unlisted_fields"]


# --- response models ---------------------------------------------------------------


class Native(BaseModel):
    instance: str
    environment: str
    type: str
    id: str
    generation: str


class OwnerRefView(BaseModel):
    type: str
    id: str


class ResourceRef(BaseModel):
    id: str
    kind: str
    display_name: str | None
    native: Native


class ResourceView(ResourceRef):
    state: str | None
    classification: str | None
    custodian: str | None
    partition: str | None
    source_owner_ref: OwnerRefView | None
    referenced_only: bool
    presence: str                    # what the source last said: observed | not_observed | unknown
    observed_state: str              # what may be relied on now; "unknown" when the source is not current
    stale: bool
    missing_since: str | None
    snapshots_missing: int
    disappearance_confirmed: bool
    first_observed_at: str | None
    last_observed_at: str | None
    evidence: list[str]


class Consumer(BaseModel):
    agent_id: str | None
    agent_key: str | None
    agent_name: str | None
    deployment_id: str
    environment: str
    attribution: str


class DependencyResource(ResourceView):
    ownership_mode: str              # shared | exclusive | unknown
    consumers: list[Consumer]
    consumers_omitted: int


class DeploymentAttribution(BaseModel):
    status: str                      # established | disputed | unmapped
    basis: list[str]
    bridge_type: str | None
    candidate_agent_ids: list[str]
    evidence: list[str]


class DeploymentView(BaseModel):
    id: str
    environment: str
    attribution: DeploymentAttribution
    revision_label: str | None
    config_fingerprint: str | None
    runtime: ResourceView


class Owners(BaseModel):
    business: str | None
    technical: str | None
    deputy: str | None


class DeploymentCounts(BaseModel):
    observed: int = 0
    not_observed: int = 0
    unknown: int = 0
    disputed: int = 0


class Answerable(BaseModel):
    """Who answers for a system today. A recorded acceptance stands in front of what the list names."""
    name: str | None
    state: str                       # the staff list's word for them: active | departed | ... | unassigned
    basis: str                       # accepted: recorded here | register: named by the systems list


class AgentSummary(BaseModel):
    id: str
    key: str | None
    display_name: str | None
    lifecycle: str                   # registered | discovered_candidate | unregistered
    declared_lifecycle: str | None   # what the enrollment record says: proposed | active | retiring | retired
    asset_type: str
    approval: str
    risk_class: str
    owners: Owners
    ownership_status: str            # named | incomplete | missing
    answers: Answerable | None = None   # filled in by the list of systems; owners stays what the list names


class AgentView(AgentSummary):
    aliases: list[str]
    purpose: str | None
    review_due: str | None
    deployments: list[DeploymentView]
    deployment_counts: DeploymentCounts
    restricted_deployments_omitted: int
    open_reviews: int
    evidence: list[str]


class SourceRef(BaseModel):
    scope_id: str
    label: str
    connector: str
    instance: str
    environment: str


class AssertionView(BaseModel):
    basis: str
    source: SourceRef
    evidence: str
    occurred_at: str
    first_occurred_at: str
    count: int
    bridge: str | None
    grant_ref: str | None
    rights: list[str]
    conditions: dict[str, str]
    valid_from: str | None
    valid_to: str | None


class EdgeAttribution(BaseModel):
    status: str                      # established | candidate | attempt_only
    basis: list[str]


class Window(BaseModel):
    first: str | None
    last: str | None


class EdgeView(BaseModel):
    id: str
    direction: str                   # outbound: this deployment reaches the resource. inbound: the reverse.
    predicate: str
    resource: DependencyResource
    attribution: EdgeAttribution
    assertions: list[AssertionView]
    attempts: dict[str, int]
    attempt_evidence: list[str]
    presence: str
    stale: bool
    missing_since: str | None
    snapshots_missing: int
    disappearance_confirmed: bool
    observation_window: Window


class CandidateView(BaseModel):
    id: str
    key: str | None
    display_name: str | None


class ReviewView(BaseModel):
    id: str
    type: str
    summary: str
    subjects: list[ResourceRef]
    candidates: list[CandidateView]
    evidence: list[str]


class ScopeCoverage(SourceRef):
    capabilities: list[str]
    mode: str
    status: str                      # fresh | stale | degraded | never_collected
    reason_codes: list[str]
    last_attempt_at: str | None
    last_success_at: str | None
    watermark: str | None
    freshness_seconds: int
    expected_partitions: list[str]
    observed_partitions: list[str]
    quarantined_rows: int
    owner: str


class Gap(BaseModel):
    boundary: str
    scope_id: str | None
    status: str                      # stale | degraded | never_collected | not_connected
    reason_codes: list[str]
    last_success_at: str | None
    owner: str


class BoundaryCounts(BaseModel):
    expected: int
    connected: int
    fresh: int


class Coverage(BaseModel):
    complete: bool
    boundaries: BoundaryCounts
    scopes: list[ScopeCoverage]
    gaps: list[Gap]
    restricted_scopes_omitted: int


class Total(BaseModel):
    returned: int
    matching: int
    estate: int | Literal["unknown"]


class Population(BaseModel):
    """The denominator for a review: every distinct system this caller may see, however it stands today.

    A system is counted once however many places it runs, and its deployments are counted beside it. A
    retired or proposed system stays in the count: a review of a period needs the ones no longer running.
    It is a count of what connected sources show, and says so whenever coverage is incomplete.
    """

    systems: int
    in_register: dict[str, int]      # by what the register says of each: active | proposed | retiring | retired | ...
    not_in_register: int             # a source lists it and no register entry claims it
    deployments: int                 # counted separately from systems
    complete: bool                   # False while an expected source is missing, stale or incomplete
    statement: str


class AgentsPage(BaseModel):
    agents: list[AgentView]
    next_cursor: str | None
    total: Total
    population: Population           # of everything in view, not of this page or this filter
    coverage: Coverage


class DeploymentDependencies(BaseModel):
    deployment: DeploymentView
    dependencies: list[EdgeView]


class Omitted(BaseModel):
    deployments: int
    edges: int
    consumers: int
    reviews: int


class DependenciesResponse(BaseModel):
    agent: AgentSummary
    as_of: str | None
    deployments: list[DeploymentDependencies]
    unresolved: list[ReviewView]
    omitted_restricted: Omitted
    coverage: Coverage


class EvidenceParty(BaseModel):
    type: str                        # resource | agent | product | person
    id: str | None
    display_name: str | None
    native: Native | None


class Freshness(BaseModel):
    status: str                      # current | stale | historical | superseded
    source_status: str


class Redaction(BaseModel):
    policy: str
    withheld: list[str]


class SourceReference(BaseModel):
    status: str                      # available | withheld
    requires: str
    run_id: str | None
    event_id: str | None
    event_version: int | None


class EvidenceView(BaseModel):
    id: str
    kind: str
    basis: str | None
    source: SourceRef
    occurred_at: str
    occurred_at_source: str
    observed_at: str | None
    received_at: str
    subject: EvidenceParty | None
    object: EvidenceParty | None
    action: str | None
    result: str | None
    details: dict
    freshness: Freshness
    superseded_by: str | None
    conflict_reported: bool
    payload_digest: str
    redaction: Redaction
    source_reference: SourceReference
    provenance: Provenance | None = None     # which extract it came from and who brought it in (gap G-047)
    known: Known | None = None               # how firmly: a system's own answer, or a file somebody uploaded


# --- source state -------------------------------------------------------------------


@dataclass(frozen=True)
class ScopeState:
    status: ScopeStatus
    reason_codes: tuple[str, ...]
    last_attempt_at: str | None
    last_success_at: str | None
    watermark: str | None
    observed_partitions: tuple[str, ...]


def scope_state(config: SourceScopeConfig, facts: ScopeFacts, now: datetime) -> ScopeState:
    """Whether a source can be relied on right now, and if not, why not."""
    latest, good = facts.latest, facts.last_complete
    if latest is None:
        return ScopeState(ScopeStatus.NEVER_COLLECTED, (), None, None, None, ())
    lagging = False
    if good is not None:
        reference = parse_timestamp(good.watermark or good.ended_at)
        lagging = (now - reference).total_seconds() > config.freshness_seconds
    if not latest.complete:
        # The last good state is kept, but nothing may be inferred from what this run did not list.
        status, reasons = ScopeStatus.DEGRADED, tuple(latest.reason_codes) + (("watermark_lag",) if lagging else ())
    elif lagging:
        status, reasons = ScopeStatus.STALE, ("watermark_lag",)
    else:
        status, reasons = ScopeStatus.FRESH, ()
    return ScopeState(status, reasons, latest.ended_at, good.ended_at if good else None,
                      good.watermark if good else None, tuple(latest.observed_partitions))


# --- one caller's view of one projection --------------------------------------------------


class View:
    """Everything a single request may see: a projection filtered through one caller's scope."""

    def __init__(self, tenant: TenantConfig, ctx: AuthContext, projection: Projection, now: datetime) -> None:
        self.tenant, self.ctx, self.p, self.now = tenant, ctx, projection, now
        self.scope_cfg = {s.key: s for s in tenant.scopes}
        self.states = {key: scope_state(cfg, projection.scopes[key], now) for key, cfg in self.scope_cfg.items()}
        self.coverage = self._coverage()

    # -- visibility --

    def node_visible(self, node_id: str) -> bool:
        return self.ctx.can_see(self.p.nodes[node_id].native.environment)

    def deployment_visible(self, deployment: Deployment) -> bool:
        return self.node_visible(deployment.runtime_id)

    def deployments_of(self, agent: Agent) -> tuple[list[Deployment], int]:
        every = [self.p.deployments[d] for d in sorted(agent.deployment_ids + agent.disputed_deployment_ids)]
        visible = [d for d in every if self.deployment_visible(d)]
        return visible, len(every) - len(visible)

    def agent_visible(self, agent: Agent) -> bool:
        visible, hidden = self.deployments_of(agent)
        return bool(visible) or hidden == 0

    def agents(self) -> list[Agent]:
        return [a for _, a in sorted(self.p.agents.items()) if self.agent_visible(a)]

    def evidence_visible(self, record: EvidenceRecord) -> bool:
        if not self.ctx.can_see(self.scope_cfg[record.scope_key].environment):
            return False
        if not all(self.node_visible(n) for n in record.node_ids):
            return False
        for agent_id in (record.subject_agent_id, record.object_agent_id):
            agent = self.p.agents.get(agent_id) if agent_id else None
            if agent is not None and not self.agent_visible(agent):
                return False
        return True

    def evidence_ids(self, ids) -> list[str]:
        """Only references this caller could open. Nothing that would 404 is handed out."""
        return [i for i in ids if i in self.p.evidence and self.evidence_visible(self.p.evidence[i])]

    def review_visible(self, review: Review) -> bool:
        return (all(self.node_visible(s) for s in review.subject_ids)
                and all(self.agent_visible(self.p.agents[a]) for a in review.agent_ids))

    def reviews_for(self, agent_id: str) -> tuple[list[Review], int]:
        mine = [r for _, r in sorted(self.p.reviews.items()) if agent_id in r.agent_ids]
        visible = [r for r in mine if self.review_visible(r)]
        return visible, len(mine) - len(visible)

    # -- source state --

    def fresh(self, scope_keys) -> bool:
        return all(self.states[k].status is ScopeStatus.FRESH for k in scope_keys)

    def source(self, scope_key: str) -> SourceRef:
        cfg = self.scope_cfg[scope_key]
        return SourceRef(scope_id=self.tenant.scope_id(cfg.key), label=cfg.label or cfg.key,
                         connector=cfg.connector, instance=cfg.instance, environment=cfg.environment)

    def _coverage(self) -> Coverage:
        scopes, gaps, omitted, fresh = [], [], 0, 0
        for cfg in self.tenant.scopes:
            if not self.ctx.can_see(cfg.environment):
                omitted += 1
                continue
            state = self.states[cfg.key]
            entry = ScopeCoverage(
                **self.source(cfg.key).model_dump(), capabilities=[c.value for c in cfg.capabilities],
                mode=cfg.mode, status=state.status.value, reason_codes=list(state.reason_codes),
                last_attempt_at=state.last_attempt_at, last_success_at=state.last_success_at,
                watermark=state.watermark, freshness_seconds=cfg.freshness_seconds,
                expected_partitions=list(cfg.expected_partitions),
                observed_partitions=list(state.observed_partitions),
                quarantined_rows=self.p.quarantined.get(cfg.key, 0), owner=cfg.owner)
            scopes.append(entry)
            if state.status is ScopeStatus.FRESH:
                fresh += 1
            else:
                gaps.append(Gap(boundary=entry.label, scope_id=entry.scope_id, status=entry.status,
                                reason_codes=entry.reason_codes, last_success_at=entry.last_success_at,
                                owner=entry.owner))
        for boundary in self.tenant.boundaries:
            gaps.append(Gap(boundary=boundary.label, scope_id=None, status="not_connected", reason_codes=[],
                            last_success_at=None, owner=boundary.owner))
        return Coverage(
            complete=not gaps and omitted == 0,
            boundaries=BoundaryCounts(expected=len(scopes) + len(self.tenant.boundaries),
                                      connected=len(scopes), fresh=fresh),
            scopes=scopes, gaps=gaps, restricted_scopes_omitted=omitted)

    # -- resources --

    def observed_state(self, node: Node) -> str:
        if node.referenced_only or not self.fresh(node.scope_keys):
            return Presence.UNKNOWN.value
        return node.presence.value

    def resource_ref(self, node: Node) -> ResourceRef:
        return ResourceRef(id=node.id, kind=node.kind.value, display_name=node.display_name,
                           native=Native(**node.native.model_dump()))

    def _resource_fields(self, node: Node) -> dict:
        return dict(
            **self.resource_ref(node).model_dump(), state=node.state, classification=node.classification,
            custodian=node.custodian, partition=node.partition,
            source_owner_ref=OwnerRefView(**node.owner_ref.model_dump()) if node.owner_ref else None,
            referenced_only=node.referenced_only, presence=node.presence.value,
            observed_state=self.observed_state(node),
            stale=not node.referenced_only and not self.fresh(node.scope_keys),
            missing_since=node.missing_since, snapshots_missing=node.snapshots_missing,
            disappearance_confirmed=node.disappearance_confirmed, first_observed_at=node.first_observed_at,
            last_observed_at=node.last_observed_at, evidence=self.evidence_ids(node.evidence))

    def resource(self, node: Node) -> ResourceView:
        return ResourceView(**self._resource_fields(node))

    def consumers(self, node: Node) -> tuple[list[Consumer], int]:
        visible, omitted = [], 0
        for deployment_id in self.p.consumers(node.id):
            deployment = self.p.deployments[deployment_id]
            if not self.deployment_visible(deployment):
                omitted += 1
                continue
            agent = self.p.agents[deployment.agent_ids[0]] if deployment.status != "disputed" else None
            visible.append(Consumer(
                agent_id=agent.id if agent else None, agent_key=agent.key if agent else None,
                agent_name=agent.display_name if agent else None, deployment_id=deployment.id,
                environment=deployment.environment, attribution=deployment.status))
        # Ordered by register key, not by opaque id, so the same evidence reads the same in every workspace.
        visible.sort(key=lambda c: (c.agent_key is None, c.agent_key or "", c.deployment_id))
        return visible, omitted

    def ownership_mode(self, known_consumers: int) -> str:
        if known_consumers >= 2:
            return "shared"
        # One known consumer proves nothing while any boundary is unseen.
        return "exclusive" if known_consumers == 1 and self.coverage.complete else "unknown"

    def dependency_resource(self, node: Node) -> DependencyResource:
        consumers, omitted = self.consumers(node)
        return DependencyResource(**self._resource_fields(node), consumers=consumers, consumers_omitted=omitted,
                                  ownership_mode=self.ownership_mode(len(consumers) + omitted))

    # -- deployments and agents --

    def deployment(self, deployment: Deployment) -> DeploymentView:
        node = self.p.nodes[deployment.runtime_id]
        return DeploymentView(
            id=deployment.id, environment=deployment.environment,
            attribution=DeploymentAttribution(
                status=deployment.status, basis=list(deployment.basis), bridge_type=deployment.bridge_type,
                candidate_agent_ids=list(deployment.agent_ids) if deployment.status == "disputed" else [],
                evidence=self.evidence_ids(deployment.evidence)),
            revision_label=deployment.revision_label, config_fingerprint=deployment.config_fingerprint,
            runtime=self.resource(node))

    @staticmethod
    def _summary_fields(agent: Agent) -> dict:
        named = [agent.business_owner, agent.technical_owner, agent.deputy]
        status = "named" if all(named) else ("incomplete" if any(named) else "missing")
        return dict(
            id=agent.id, key=agent.key, display_name=agent.display_name, lifecycle=agent.lifecycle,
            declared_lifecycle=agent.declared_lifecycle, asset_type=agent.asset_type, approval=agent.approval,
            risk_class=agent.risk_class, ownership_status=status,
            owners=Owners(business=agent.business_owner, technical=agent.technical_owner, deputy=agent.deputy))

    def agent_summary(self, agent: Agent) -> AgentSummary:
        return AgentSummary(**self._summary_fields(agent))

    def agent(self, agent: Agent) -> AgentView:
        deployments, hidden = self.deployments_of(agent)
        views = [self.deployment(d) for d in deployments]
        counts = Counter("disputed" if v.attribution.status == "disputed" else v.runtime.observed_state
                         for v in views)
        reviews, _ = self.reviews_for(agent.id)
        return AgentView(
            **self._summary_fields(agent), aliases=list(agent.aliases), purpose=agent.purpose,
            review_due=agent.review_due, deployments=views, deployment_counts=DeploymentCounts(**counts),
            restricted_deployments_omitted=hidden, open_reviews=len(reviews),
            evidence=self.evidence_ids(agent.evidence))

    # -- edges --

    def edge(self, edge: Edge, direction: str, other: Node) -> EdgeView | None:
        """The edge as this caller may see it, or ``None`` if nothing about it is visible."""
        if not self.node_visible(other.id):
            return None
        assertions = [a for a in edge.assertions if self.evidence_ids([a.evidence_id])]
        attempt_evidence = self.evidence_ids(edge.attempt_evidence)
        if not assertions and not attempt_evidence:
            return None
        classes = sorted({a.basis.value for a in assertions})
        if set(classes) & {c.value for c in ESTABLISHING}:
            status = "established"
        else:
            status = "candidate" if classes else "attempt_only"
        attempts = {"denied": 0, "error": 0, "unknown": 0}
        attempts.update(Counter(self.p.evidence[e].result for e in attempt_evidence))
        configured = [a.scope_key for a in assertions if a.basis.value != "observed"]
        return EdgeView(
            id=edge.id, direction=direction, predicate=edge.predicate.value,
            resource=self.dependency_resource(other),
            attribution=EdgeAttribution(status=status, basis=classes),
            assertions=[AssertionView(
                basis=a.basis.value, source=self.source(a.scope_key), evidence=a.evidence_id,
                occurred_at=a.occurred_at, first_occurred_at=a.first_occurred_at, count=a.count, bridge=a.bridge,
                grant_ref=a.grant_ref, rights=list(a.rights), conditions=dict(a.conditions),
                valid_from=a.valid_from, valid_to=a.valid_to) for a in assertions],
            attempts=attempts, attempt_evidence=attempt_evidence, presence=edge.presence.value,
            stale=bool(configured) and not self.fresh(configured), missing_since=edge.missing_since,
            snapshots_missing=edge.snapshots_missing, disappearance_confirmed=edge.disappearance_confirmed,
            observation_window=Window(
                first=min((a.first_occurred_at for a in assertions), default=None),
                last=max((a.occurred_at for a in assertions), default=None)))

    def dependencies(self, deployment: Deployment) -> tuple[list[EdgeView], int]:
        """Direct edges of one runtime, in both directions, and how many were withheld."""
        runtime = deployment.runtime_id
        pairs = [(e, "outbound", self.p.edges[e].to_id) for e in self.p.out_edges.get(runtime, [])]
        pairs += [(e, "inbound", self.p.edges[e].from_id) for e in self.p.in_edges.get(runtime, [])
                  if self.p.edges[e].from_id != runtime]
        shown, hidden = [], 0
        for edge_id, direction, other_id in pairs:
            view = self.edge(self.p.edges[edge_id], direction, self.p.nodes[other_id])
            if view is None:
                hidden += 1
            else:
                shown.append(view)
        shown.sort(key=lambda v: (v.direction != "outbound", v.predicate, v.resource.native.type,
                                  v.resource.native.id, v.id))
        return shown, hidden

    def review(self, review: Review) -> ReviewView:
        return ReviewView(
            id=review.id, type=review.type, summary=review.summary,
            subjects=[self.resource_ref(self.p.nodes[s]) for s in review.subject_ids],
            candidates=[CandidateView(id=a, key=self.p.agents[a].key, display_name=self.p.agents[a].display_name)
                        for a in review.candidate_agent_ids],
            evidence=self.evidence_ids(review.evidence))

    # -- evidence --

    def evidence_status(self, record: EvidenceRecord) -> Freshness:
        source = self.states[record.scope_key].status
        if record.superseded_by:
            status = "superseded"            # a corrected version of the same source event exists
        elif not record.latest_for_item:
            status = "historical"            # the same source has listed this item again since
        elif source is not ScopeStatus.FRESH:
            status = "stale"
        else:
            status = "current"
        return Freshness(status=status, source_status=source.value)

    def _party(self, node_id: str | None, agent_id: str | None, label: str | None, kind: str) -> EvidenceParty | None:
        if node_id:
            ref = self.resource_ref(self.p.nodes[node_id])
            return EvidenceParty(type="resource", id=ref.id, display_name=ref.display_name, native=ref.native)
        if agent_id:
            agent = self.p.agents.get(agent_id)
            return EvidenceParty(type="agent", id=agent_id, native=None,
                                 display_name=label or (agent.display_name if agent else None))
        if label:
            party = "person" if kind == "person_listed" else "product"
            return EvidenceParty(type=party, id=None, display_name=label, native=None)
        return None

    def evidence(self, record: EvidenceRecord) -> EvidenceView:
        # Tracing a record back to its source is for audit and compliance: a member whose role carries the
        # permission, or the sample sign-in that stands for one of those two roles.
        stands_for = next((p.role for p in self.tenant.principals if p.key == self.ctx.principal), None)
        may_trace = self.ctx.allows("evidence.source") or stands_for in ("auditor", "compliance")
        return EvidenceView(
            id=record.id, kind=record.kind, basis=record.basis, source=self.source(record.scope_key),
            occurred_at=record.occurred_at, occurred_at_source=record.occurred_at_source,
            observed_at=record.observed_at, received_at=record.received_at,
            subject=self._party(record.subject_node_id, record.subject_agent_id, record.subject_label, record.kind),
            object=self._party(record.object_node_id, record.object_agent_id, None, record.kind),
            action=record.action, result=record.result, details=record.details,
            freshness=self.evidence_status(record), superseded_by=record.superseded_by,
            conflict_reported=record.id in self.p.conflicted, payload_digest=record.payload_digest,
            redaction=Redaction(policy="metadata_only", withheld=WITHHELD),
            source_reference=SourceReference(
                status="available" if may_trace else "withheld", requires="evidence.source",
                run_id=record.run_id if may_trace else None, event_id=record.event_id if may_trace else None,
                event_version=record.event_version if may_trace else None))


# --- the service ----------------------------------------------------------------------


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def valid_id(value, prefix: str) -> bool:
    return isinstance(value, str) and value.startswith(prefix + "_") and bool(ID_PATTERN.match(value))


class InventoryService:
    def __init__(self, store: Store, clock: Callable[[], datetime] | None = None,
                 cursor_key: bytes | None = None) -> None:
        self.store = store
        self.clock = clock or _utc_now
        self._cursor_key = cursor_key or os.urandom(32)   # process-local: cursors do not survive a restart
        self._cache: OrderedDict[tuple, Projection] = OrderedDict()
        self._cache_lock = threading.Lock()      # REST handlers run on a thread pool
        self._workspace = None

    # -- shared plumbing --

    @staticmethod
    def require(ctx: AuthContext, permission: str) -> None:
        if ctx is None or not ctx.allows(permission):
            raise Forbidden()

    def plan_check(self, ctx: AuthContext, feature: str | None) -> None:
        """Refuse what the workspace's plan does not include. The plan is read from the workspace record.

        This is separate from permission, which is checked first, and from evidence, which a plan never
        changes. An MCP caller reading an operator workspace needs a plan that includes MCP reads; the
        sample workspaces answer over MCP on every plan.
        """
        from . import entitlements

        tenant = self.store.tenant(ctx.tenant_id)
        if tenant is None:
            raise NotFound()
        if ctx.client == "mcp" and not tenant.synthetic:
            entitlements.require(tenant.edition, "mcp_reads")
        if feature is not None:
            entitlements.require(tenant.edition, feature)

    def plan_allows(self, ctx: AuthContext, feature: str | None) -> bool:
        try:
            self.plan_check(ctx, feature)
        except ServiceError:
            return False
        return True

    @property
    def workspace(self):
        """The small-business views over the same projection. Imported late: that module builds on this one."""
        if self._workspace is None:
            from .workspace import WorkspaceService
            self._workspace = WorkspaceService(self)
        return self._workspace

    def projection(self, tenant_id: str, as_of: datetime | None = None) -> Projection:
        tenant = self.store.tenant(tenant_id)
        # A workspace gains a source with its first import of a format, so the sources are part of the key.
        sources = tuple(scope.key for scope in tenant.scopes) if tenant else ()
        key = (tenant_id, iso(as_of), self.store.high_water(tenant_id), sources)
        with self._cache_lock:
            cached = self._cache.get(key)
            if cached is None:
                cached = self._cache[key] = project(self.store, tenant_id, as_of=as_of)
                while len(self._cache) > 64:
                    self._cache.popitem(last=False)
            else:
                self._cache.move_to_end(key)
        return cached

    def view(self, ctx: AuthContext, as_of: datetime | None = None) -> View:
        tenant = self.store.tenant(ctx.tenant_id)
        if tenant is None:
            raise NotFound()
        now = self.clock()
        if as_of is not None and as_of < now:
            now = as_of          # judge freshness as it stood at that moment
        return View(tenant, ctx, self.projection(ctx.tenant_id, as_of), now)

    @staticmethod
    def parse_as_of(value) -> datetime | None:
        if value is None:
            return None
        try:
            return parse_timestamp(value)
        except (ValueError, TypeError):
            raise InvalidRequest("as_of must be an ISO 8601 timestamp with a timezone.") from None

    def check_environment(self, ctx: AuthContext, environment_id) -> None:
        if environment_id is None:
            return
        if not isinstance(environment_id, str) or not 1 <= len(environment_id) <= 64:
            raise InvalidRequest("environment_id is not valid.")
        tenant = self.store.tenant(ctx.tenant_id)
        if tenant is None or environment_id not in tenant.environments or not ctx.can_see(environment_id):
            raise NotFound()

    # -- reads --

    def agents_list(self, ctx: AuthContext, environment_id: str | None = None, cursor: str | None = None,
                    limit: int = DEFAULT_LIMIT) -> AgentsPage:
        self.require(ctx, "inventory.read")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
            raise InvalidRequest(f"limit must be between 1 and {MAX_LIMIT}.")
        self.check_environment(ctx, environment_id)
        view = self.view(ctx)
        everyone = view.agents()
        matching = everyone
        if environment_id is not None:
            matching = [a for a in everyone
                        if any(d.environment == environment_id for d in view.deployments_of(a)[0])]

        binding = (ctx.tenant_id, ctx.principal, environment_id or "", self.store.high_water(ctx.tenant_id))
        start = 0
        if cursor is not None:
            after = cursors.decode(self._cursor_key, binding, cursor)
            start = sum(1 for a in matching if a.id <= after)
        page = matching[start:start + limit]
        more = start + limit < len(matching)
        # owners is what the systems list names. Whoever accepted it since, and whether the person named has
        # left, is said beside it, so that no screen reading this list names a leaver as answering for a system.
        shown, an = [view.agent(a) for a in page], self.workspace.analysis(view) if page else None
        for agent, summary in zip(page, shown):
            slot = next(s for s in an.owner_slots(agent) if s.role == "business")
            summary.answers = Answerable(name=slot.name, state=slot.roster_status, basis=slot.basis)
        return AgentsPage(
            agents=shown,
            next_cursor=cursors.encode(self._cursor_key, binding, page[-1].id) if more and page else None,
            total=Total(returned=len(page), matching=len(matching),
                        estate=len(everyone) if view.coverage.complete else "unknown"),
            population=self._population(view, everyone), coverage=view.coverage)

    @staticmethod
    def _population(view: View, everyone: list[Agent]) -> Population:
        registered = [a for a in everyone if a.lifecycle == "registered"]
        by_state = Counter(a.declared_lifecycle or "not_stated" for a in registered)
        states = {state: by_state[state] for state in sorted(by_state)}
        deployments = sum(len(view.deployments_of(a)[0]) for a in everyone)
        outside = len(everyone) - len(registered)
        parts = [f"{n} {state.replace('_', ' ')}" for state, n in states.items()]
        listed = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + f" and {parts[-1]}" if parts else ""
        text = f"{len(everyone)} distinct system{'' if len(everyone) == 1 else 's'}"
        if registered:
            text += f": {len(registered)} on your systems list ({listed})"
        if outside:
            text += (" and " if registered else ": ") + f"{outside} that a source lists and no systems list claims"
        text += f". Running in {deployments} place{'' if deployments == 1 else 's'}, counted separately. "
        text += ("Every expected source is connected and current." if view.coverage.complete else
                 "Coverage is incomplete, so this is a count of what connected sources show, not of everything "
                 "the organization runs.")
        return Population(systems=len(everyone), in_register=states, not_in_register=outside,
                          deployments=deployments, complete=view.coverage.complete, statement=text)

    def agent_dependencies(self, ctx: AuthContext, agent_id: str, as_of: str | None = None) -> DependenciesResponse:
        self.require(ctx, "inventory.read")
        moment = self.parse_as_of(as_of)
        if not valid_id(agent_id, "agt"):
            raise NotFound()
        view = self.view(ctx, moment)
        agent = view.p.agents.get(agent_id)
        if agent is None or not view.agent_visible(agent):
            raise NotFound()

        deployments, hidden_deployments = view.deployments_of(agent)
        entries, hidden_edges = [], 0
        for deployment in deployments:
            edges, hidden = view.dependencies(deployment)
            hidden_edges += hidden
            entries.append(DeploymentDependencies(deployment=view.deployment(deployment), dependencies=edges))
        reviews, hidden_reviews = view.reviews_for(agent.id)
        return DependenciesResponse(
            agent=view.agent_summary(agent), as_of=iso(moment), deployments=entries,
            unresolved=[view.review(r) for r in reviews],
            omitted_restricted=Omitted(
                deployments=hidden_deployments, edges=hidden_edges, reviews=hidden_reviews,
                consumers=sum(e.resource.consumers_omitted for d in entries for e in d.dependencies)),
            coverage=view.coverage)

    def evidence_get(self, ctx: AuthContext, evidence_id: str) -> EvidenceView:
        self.require(ctx, "evidence.read")
        if not valid_id(evidence_id, "ev"):
            raise NotFound()
        view = self.view(ctx)
        record = view.p.evidence.get(evidence_id)
        if record is None or not view.evidence_visible(record):
            raise NotFound()
        said = self.workspace.ext("record")
        return view.evidence(record).model_copy(update={
            "provenance": said.provenance(view, record), "known": said.known_of(view, [record.id])})
