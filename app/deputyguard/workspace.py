"""The small-business views: Today, the asset card, the departure preview, products, changes,
the inventory export and the explicit import.

Every response names the active workspace, when it was generated, how current each source is,
what is not known, what the caller can do next and where to open it in the console. The
workspace is always the caller's own; no method takes one as an argument.

Nothing here changes a customer system. The one write is an explicit import of typed rows into
a workspace whose principal holds ``inventory.import``; it goes through the same append-only
path as every other source. Keep, transfer, retire and destroy are described and never
performed.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from pydantic import BaseModel

from . import csvio
from .analysis import (SENSITIVE, Analysis, AssetRef, AttemptView, CapabilityView, DataView, ExitCheck, ExitPlan,
                       IdentityView, ObservedOperation, OwnerSlot, PreserveView, SharedView, Step, Survivor,
                       TriggerView, UsageLabel, phrase)
from .authz import AuthContext
from .domain import Capability, Presence, ResourceKind, ScopeStatus, iso, normalize_name, parse_timestamp
from .errors import InvalidRequest, NotFound
from .exposure import ACTION, DELEGATION, IDENTITY, configured, removed
from .findings import Finding, NextAction, Subject, evaluate
from .ingest import ImportRejected, import_run
from .projection import Agent, Person, Product
from .service import AgentSummary, Consumer, DeploymentView, ResourceRef, ReviewView, SourceRef, View, valid_id

NO_TEAM = "No team recorded"
ROW_ERROR_LIMIT = 50
CLOCK_SKEW_SECONDS = 300
MATERIAL_ACTIONS = frozenset({"write", "delete", "send", "delegate", "invoke"})
EXPORT_COLUMNS = ["record_type", "key", "name", "type", "approval", "approved_teams", "lifecycle", "owner",
                  "technical_owner", "backup", "usage_evidence", "installations", "reported_devices", "teams",
                  "versions", "first_seen", "last_seen", "source_status", "open_findings", "as_of"]


# --- response models -----------------------------------------------------------------------------


class WorkspaceRef(BaseModel):
    id: str
    label: str
    synthetic: bool
    edition: str                     # from the workspace record; never from the caller


class SourceHealth(BaseModel):
    scope_id: str
    label: str
    status: str                      # fresh | stale | degraded | never_collected
    last_checked_at: str | None
    last_observed_at: str | None
    age_seconds: int | None


class Context(BaseModel):
    workspace: WorkspaceRef
    generated_at: str
    environments: list[str]
    sources: list[SourceHealth]
    coverage_complete: bool
    unknowns: list[str]
    next_actions: list[NextAction]
    console: str


class Summary(BaseModel):
    ai_tools: int
    automations: int
    agents: int
    candidates: int
    devices_managed: int | None      # None: no device-level source has listed a device
    devices_reporting: int | None
    sources_overdue: int
    last_import_at: str | None
    coverage_note: str | None        # what the device count does and does not cover, in one sentence


class BaselineReview(BaseModel):
    count: int
    title: str
    next_step: str
    findings: list[Finding]


class Waiting(BaseModel):
    boundary: str
    scope_id: str | None
    status: str                      # stale | degraded | never_collected | not_connected
    detail: str
    last_success_at: str | None
    next_step: str
    owner: str


class Today(BaseModel):
    context: Context
    summary: Summary
    needs_decision: list[Finding]
    baseline_review: BaselineReview | None
    waiting_for_evidence: list[Waiting]


class Statement(BaseModel):
    topic: str                       # schedule | capability | owner | shared | usage
    text: str
    basis: list[str]
    certainty: str                   # confirmed | declared | potential | unknown
    as_of: str | None
    evidence: list[str]


class IdentitySection(BaseModel):
    name: str | None
    key: str | None
    asset_type: str
    approval: str
    declared_lifecycle: str | None
    lifecycle_since: str | None
    purpose: str | None
    risk_class: str
    review_due: str | None
    aliases: list[str]
    owners: list[OwnerSlot]
    usage: UsageLabel


class RunsHere(BaseModel):
    deployment: DeploymentView
    triggers: list[TriggerView]
    identities: list[IdentityView]


class HasDone(BaseModel):
    operations: list[ObservedOperation]
    attempts: list[AttemptView]
    unattributed: list[ReviewView]
    note: str


class GateReason(BaseModel):
    text: str
    status: str                      # open | unverified
    source: str | None
    responsible: str
    as_of: str | None


class Gate(BaseModel):
    """Whether the evidence would allow a later step. This build performs none of them."""

    action: str                      # verified_quarantine | destroy
    label: str
    status: str                      # blocked | clear_in_scope
    available: bool                  # always False here: nothing in this build quarantines or destroys
    in_plan: bool                    # whether the workspace's plan includes the capability at all
    plan_note: str
    text: str
    reasons: list[GateReason]


class TurnedOff(BaseModel):
    starts_it: list[TriggerView]
    shared: list[SharedView]
    survivors: list[Survivor]
    preserve: list[PreserveView]
    data_remaining: list[DataView]
    exit_checks: list[ExitCheck]
    steps: list[Step]
    verification: str                # open | blocked | clear_in_scope
    blocked_by: list[str]
    scope_limits: list[str]
    gates: list[Gate]


class HistoryEntry(BaseModel):
    at: str
    type: str
    text: str
    evidence: list[str]


class AssetAction(BaseModel):
    action: str                      # keep | transfer | quarantine | retire | destroy
    label: str
    available: bool
    status: str                      # planned: described here, not offered as a control
    reason: str


class AssetCard(BaseModel):
    context: Context
    asset: AgentSummary
    summary: list[Statement]
    identity: IdentitySection
    runs_here: list[RunsHere]
    can_do: list[CapabilityView]
    has_done: HasDone
    if_turned_off: TurnedOff
    history: list[HistoryEntry]
    findings: list[Finding]
    actions: list[AssetAction]
    questions: dict[str, str]        # the three questions the card answers separately


class PersonView(BaseModel):
    id: str
    person_id: str
    display_name: str
    status: str                      # what the roster says: active | departed | on_leave
    roster_status: str               # what follows from it today: active | leaving | departed | on_leave | not_on_roster
    team: str | None
    worker_type: str | None          # employee | contractor, when the roster says
    end_date: str | None
    departing: bool
    owned_assets: int
    name_shared: bool
    last_listed_at: str | None
    evidence: list[str]


class OwnersPage(BaseModel):
    context: Context
    owners: list[PersonView]


class Successor(BaseModel):
    name: str
    role: str
    person_id: str | None
    roster_status: str
    end_date: str | None


class ImpactAsset(BaseModel):
    asset: AgentSummary
    roles: list[str]
    recommended: str                 # transfer | retire | confirm
    reason: str
    successor_candidates: list[Successor]
    steps: list[Step]
    unknowns: list[str]


class PossibleMatch(BaseModel):
    asset: AgentSummary
    role: str
    reason: str


class SharedIdentity(BaseModel):
    identity: ResourceRef
    consumers: list[Consumer]
    consumers_omitted: int
    rule: str


class Totals(BaseModel):
    transfer: int = 0
    retire: int = 0
    confirm: int = 0


class Headline(BaseModel):
    """The one thing in the way and the one thing to do next, for a screen with no room for more."""

    asset: AssetRef | None
    confirmed: int
    total: int
    blocker: str
    next_action: str
    responsible: str


class OwnerImpact(BaseModel):
    context: Context
    preview: bool
    headline: Headline
    person: PersonView
    same_name: list[PersonView]
    assets: list[ImpactAsset]
    possible_matches: list[PossibleMatch]
    shared_identities: list[SharedIdentity]
    unattributed_activity: list[ReviewView]
    totals: Totals


class Approval(BaseModel):
    status: str
    teams: list[str]
    evidence: list[str]


class DeviceInstall(BaseModel):
    device: str
    team: str | None
    version: str | None
    first_seen: str
    last_seen: str
    presence: str
    evidence: str


class Installations(BaseModel):
    count: int
    missing_unconfirmed: int
    teams: dict[str, int]
    devices: list[DeviceInstall]


class Reported(BaseModel):
    source: SourceRef
    device_count: int
    reported_at: str
    evidence: list[str]


class ProductView(BaseModel):
    id: str
    key: str
    name: str
    category: str | None
    match: str                       # catalog | ambiguous | unmatched
    ai_capable: bool
    approval: Approval
    installations: Installations     # device grain: named devices
    reported: list[Reported]         # aggregate grain: counts only. Never added to the installations.
    usage_evidence: str
    first_seen: str | None
    last_seen: str | None
    new_since_baseline: bool
    appeared_at: str | None
    current: bool
    finding_id: str | None


class ProductsPage(BaseModel):
    context: Context
    products: list[ProductView]


class Change(BaseModel):
    at: str
    type: str
    material: bool
    subject: Subject
    text: str
    certainty: str
    evidence: list[str]


class ChangesPage(BaseModel):
    context: Context
    since: str | None
    changes: list[Change]


class PrincipalView(BaseModel):
    key: str
    label: str | None
    permissions: list[str]
    environments: list[str]


class ImportSource(BaseModel):
    source: str
    format: str
    label: str


class Imports(BaseModel):
    allowed: bool
    sources: list[ImportSource]


class PlanView(BaseModel):
    edition: str                     # Free | Essentials | Professional | Premium
    source: str                      # always "workspace_record"
    includes: dict[str, bool]        # capabilities a later build gates by plan; none is offered in this build
    note: str


class WorkspaceInfo(BaseModel):
    workspace: WorkspaceRef
    principal: PrincipalView
    operations: list[str]
    imports: Imports
    plan: PlanView


class RowError(BaseModel):
    row: int
    fields: list[str]
    reason: str


class ImportResult(BaseModel):
    status: str                      # imported | replayed
    run_id: str
    source: SourceRef
    format: str
    collected_at: str
    rows: int
    accepted: int
    duplicates: int
    rejected: dict[str, int]
    row_errors: list[RowError]
    row_errors_omitted: int
    complete: bool
    reason_codes: list[str]
    baseline: bool
    note: str


# --- helpers -------------------------------------------------------------------------------------


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


def _join(parts: list[str]) -> str:
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def _worst(values, order=("unknown", "potential", "declared", "observed", "confirmed")) -> str:
    present = set(values)
    return next((v for v in order if v in present), "unknown")


# Described, not offered. The console lists these as text and draws no control for them.
_ACTIONS = (
    AssetAction(action="keep", label="Keep", available=False, status="planned",
                reason="Recording a keep decision with an owner and a review date comes in a later build. "
                       "Nothing here changes the register."),
    AssetAction(action="transfer", label="Transfer", available=False, status="planned",
                reason="Transfer with the new owner's acceptance comes in a later build. The departure preview "
                       "shows what a transfer involves."),
    AssetAction(action="quarantine", label="Quarantine", available=False, status="planned",
                reason="Stopping new work and containing access, then checking each control from its own source, "
                       "comes in a later build. The checks below show what it would have to confirm."),
    AssetAction(action="retire", label="Retire", available=False, status="planned",
                reason="This build shows what turning it off involves. It does not open a case or change any "
                       "system."),
    AssetAction(action="destroy", label="Destroy Agent", available=False, status="planned",
                reason="A Premium capability in a later build, after verified quarantine and retirement and with "
                       "a second person's approval. Nothing here deletes anything."),
)
# Which plans include a capability. Being in the plan never unblocks it: the evidence decides that.
PLAN_INCLUDES = {"verified_quarantine": ("Professional", "Premium"), "destroy": ("Premium",)}
QUESTIONS = {"can_do": "What can it do?", "has_done": "What did it do?",
             "if_turned_off": "What else would break if removed?"}


class _Event(BaseModel):
    at: str
    type: str
    text: str
    evidence: list[str]
    material: bool
    certainty: str


class WorkspaceService:
    def __init__(self, inventory) -> None:
        self.inv = inventory

    # -- shared --

    def _open(self, ctx: AuthContext, permission: str = "inventory.read") -> tuple[View, Analysis]:
        self.inv.require(ctx, permission)
        view = self.inv.view(ctx)
        return view, Analysis(view)

    @staticmethod
    def _workspace(view: View) -> WorkspaceRef:
        return WorkspaceRef(id=view.tenant.id, label=view.tenant.label, synthetic=view.tenant.synthetic,
                            edition=view.tenant.edition)

    def _context(self, view: View, console: str, unknowns=(), next_actions=()) -> Context:
        sources = []
        for cfg in view.tenant.scopes:
            if not view.ctx.can_see(cfg.environment):
                continue
            state = view.states[cfg.key]
            observed = state.watermark or state.last_success_at
            age = int((view.now - parse_timestamp(observed)).total_seconds()) if observed else None
            sources.append(SourceHealth(
                scope_id=view.tenant.scope_id(cfg.key), label=cfg.label or cfg.key, status=state.status.value,
                last_checked_at=state.last_attempt_at, last_observed_at=observed, age_seconds=age))
        gaps = [f"{gap.boundary}: {gap.status.replace('_', ' ')}." for gap in view.coverage.gaps]
        if view.coverage.restricted_scopes_omitted:
            gaps.append(f"{_plural(view.coverage.restricted_scopes_omitted, 'source')} outside your access "
                        "are not shown.")
        return Context(
            workspace=self._workspace(view), generated_at=iso(view.now),
            environments=sorted(e for e in view.tenant.environments if view.ctx.can_see(e)), sources=sources,
            coverage_complete=view.coverage.complete, unknowns=list(unknowns) + gaps,
            next_actions=list(next_actions), console=console)

    @staticmethod
    def _go(action: str, label: str, operation: str | None, console: str, target: str | None = None,
            available: bool = True) -> NextAction:
        return NextAction(action=action, label=label, operation=operation, target_id=target, console=console,
                          available=available)

    def _registered(self, view: View) -> list[Agent]:
        return [a for a in view.agents() if a.lifecycle == "registered"]

    def _visible_people(self, view: View) -> list[Person]:
        return [person for person in view.p.people.values()
                if all(view.ctx.can_see(view.scope_cfg[k].environment) for k in person.scope_keys)]

    def _visible_products(self, view: View) -> list[Product]:
        return [product for product in view.p.products.values()
                if all(view.ctx.can_see(view.scope_cfg[k].environment) for k in product.scope_keys)]

    # -- workspace --

    def workspace_get(self, ctx: AuthContext) -> WorkspaceInfo:
        from .operations import OPERATIONS      # the operation table imports nothing from here

        view = self.inv.view(ctx)               # any authenticated caller may ask where they are
        config = next((p for p in view.tenant.principals if p.key == ctx.principal), None)
        may_import = ctx.allows("inventory.import")
        formats = {f["id"]: f for f in csvio.formats()}
        sources = []
        if may_import:
            for format_id, connector in csvio.CONNECTOR.items():
                for cfg in view.tenant.scopes:
                    if cfg.connector == connector and ctx.can_see(cfg.environment):
                        sources.append(ImportSource(source=cfg.key, format=format_id,
                                                    label=formats[format_id]["label"]))
        return WorkspaceInfo(
            workspace=self._workspace(view),
            principal=PrincipalView(
                key=ctx.principal, label=config.label if config else None, permissions=sorted(ctx.permissions),
                environments=["*"] if ctx.all_environments else sorted(ctx.environments)),
            operations=[op.name for op in OPERATIONS if op.allowed(ctx)],
            imports=Imports(allowed=may_import, sources=sources),
            plan=PlanView(
                edition=view.tenant.edition, source="workspace_record",
                includes={capability: view.tenant.edition in editions
                          for capability, editions in PLAN_INCLUDES.items()},
                note="The plan is read from the workspace record. Known risks, source gaps, shared users and "
                     "exports are shown on every plan."))

    # -- Today --

    def _waiting(self, view: View) -> list[Waiting]:
        keys = {view.tenant.scope_id(key): key for key in view.scope_cfg}
        waiting = []
        for gap in view.coverage.gaps:
            state = view.states[keys[gap.scope_id]] if gap.scope_id else None
            if gap.status == "stale":
                reference = parse_timestamp(state.watermark or state.last_success_at)
                days = (view.now.date() - reference.date()).days
                detail = (f"Last source update {_plural(days, 'day')} ago. What it listed then is the last known "
                          "state, not a current fact.")
                step = "Refresh source"
            elif gap.status == "degraded":
                cfg = view.scope_cfg[keys[gap.scope_id]]
                absent = sorted(set(cfg.expected_partitions) - set(state.observed_partitions))
                detail = ((f"{', '.join(absent)} did not report. " if absent else "")
                          + "The latest import was incomplete (" + ", ".join(gap.reason_codes) + "). The last "
                          "complete state is kept. Nothing is concluded from what this import did not list.")
                step = "Fix and import again"
            elif gap.status == "never_collected":
                detail, step = "Nothing has been received from this source.", "Connect or import"
            else:
                detail, step = "Not connected. Nothing is known about this boundary.", "Decide whether to cover it"
            waiting.append(Waiting(boundary=gap.boundary, scope_id=gap.scope_id, status=gap.status, detail=detail,
                                   last_success_at=gap.last_success_at, next_step=step, owner=gap.owner))
        return waiting

    def _summary(self, view: View) -> Summary:
        registered = self._registered(view)
        ai = [p for p in self._visible_products(view)
              if p.ai_capable and (any(i.active for i in p.installations) or any(a.device_count for a in p.aggregates))]
        devices = [n for n in view.p.nodes.values()
                   if n.kind is ResourceKind.ENDPOINT and not n.referenced_only and view.node_visible(n.id)
                   and not (n.presence is Presence.NOT_OBSERVED and n.disappearance_confirmed)]
        attempts = [s.last_attempt_at for key, s in view.states.items()
                    if s.last_attempt_at and view.ctx.can_see(view.scope_cfg[key].environment)]
        reporting = sum(1 for n in devices if n.state == "reporting")
        note = None
        if devices and reporting < len(devices):
            note = (f"{reporting} of {len(devices)} managed devices reported. We don’t know what ran on the "
                    f"other {len(devices) - reporting}.")
        elif devices:
            note = f"All {len(devices)} managed devices reported. Unmanaged devices are not counted."
        return Summary(
            coverage_note=note,
            ai_tools=len(ai), automations=sum(1 for a in registered if a.asset_type == "automation"),
            agents=sum(1 for a in registered if a.asset_type == "agent"),
            candidates=sum(1 for a in view.agents() if a.lifecycle == "discovered_candidate"),
            devices_managed=len(devices) if devices else None,
            devices_reporting=sum(1 for n in devices if n.state == "reporting") if devices else None,
            sources_overdue=sum(1 for key, s in view.states.items() if s.status is not ScopeStatus.FRESH
                                and view.ctx.can_see(view.scope_cfg[key].environment)),
            last_import_at=max(attempts, key=parse_timestamp) if attempts else None)

    def findings_list(self, ctx: AuthContext) -> Today:
        view, an = self._open(ctx)
        findings = evaluate(an)
        needs = [f for f in findings if not f.baseline]
        baseline = [f for f in findings if f.baseline]
        review = None
        if baseline:
            review = BaselineReview(
                count=len(baseline), findings=baseline, next_step="Review each product once",
                title=f"{_plural(len(baseline), 'item')} already present at the first import and not yet reviewed")
        actions = [self._go("open_inventory", "Open the inventory", "products_list", "/#/inventory"),
                   self._go("export_inventory", "Export the inventory", None, "/#/reports")]
        return Today(context=self._context(view, "/#/today", next_actions=actions), summary=self._summary(view),
                     needs_decision=needs, baseline_review=review, waiting_for_evidence=self._waiting(view))

    # -- the asset card --

    def _agent(self, view: View, asset_id) -> Agent:
        if not valid_id(asset_id, "agt"):
            raise NotFound()
        agent = view.p.agents.get(asset_id)
        if agent is None or not view.agent_visible(agent):
            raise NotFound()
        return agent

    def _events(self, an: Analysis, agent: Agent) -> list[_Event]:
        """What the evidence says happened to this asset, oldest first."""
        v, p = an.v, an.p
        name = agent.display_name or agent.key or "It"
        events: list[_Event] = []

        def add(at, kind, text, evidence, material=True, certainty="confirmed") -> None:
            if at:
                events.append(_Event(at=at, type=kind, text=text, evidence=v.evidence_ids(dict.fromkeys(evidence)),
                                     material=material, certainty=certainty))

        previous: dict | None = None
        for evidence_id in reversed(agent.evidence):
            record = p.evidence.get(evidence_id)
            if record is None or record.superseded_by:
                continue
            now = record.details
            if previous is None:
                add(record.occurred_at, "enrolled", f"Entered in the asset register as "
                    f"{now.get('asset_type', 'unclassified')}, lifecycle {now.get('lifecycle', 'not stated')}.",
                    [evidence_id], certainty="declared")
            else:
                if now.get("lifecycle") != previous.get("lifecycle"):
                    add(record.occurred_at, "lifecycle_changed", f"Lifecycle recorded as {now.get('lifecycle')} "
                        f"(was {previous.get('lifecycle')}).", [evidence_id], certainty="declared")
                for role, label in (("business_owner", "Accountable owner"), ("technical_owner", "Technical owner"),
                                    ("deputy", "Deputy")):
                    if now.get(role) != previous.get(role):
                        add(record.occurred_at, "owner_changed", f"{label} recorded as "
                            f"{now.get(role) or 'nobody'} (was {previous.get(role) or 'nobody'}).", [evidence_id],
                            certainty="declared")
                if now.get("approval") != previous.get("approval"):
                    add(record.occurred_at, "approval_changed", f"Approval recorded as {now.get('approval')} "
                        f"(was {previous.get('approval')}).", [evidence_id], certainty="declared")
            previous = now

        gained: dict[str, list[CapabilityView]] = {}
        for capability in an.capabilities(agent):
            if capability.appeared_at:
                gained.setdefault(capability.appeared_at, []).append(capability)
        for at, capabilities in gained.items():
            what = sorted({self._capability_phrase(c) for c in capabilities})
            add(at, "access_added", f"{name} can now {_join(what)}.", [e for c in capabilities for e in c.evidence],
                material=any(self._material(c) for c in capabilities),
                certainty=_worst(c.certainty for c in capabilities))

        for deployment in an.deployments(agent):
            runtime = p.nodes[deployment.runtime_id]
            for edge_id in p.out_edges.get(runtime.id, []):
                edge = p.edges[edge_id]
                if configured(edge) and removed(edge) and v.node_visible(edge.to_id) and (
                        edge.predicate in ACTION or edge.predicate in DELEGATION or edge.predicate in IDENTITY):
                    target = p.nodes[edge.to_id]
                    what = (f"bound to {an.name(target)}" if edge.predicate in IDENTITY
                            else f"able to {phrase(edge.predicate, target)}")
                    add(edge.missing_since, "access_removed", f"{name} is no longer listed as {what} "
                        "(confirmed by later complete exports).", an.edge_evidence(edge), material=False)
            if runtime.presence is Presence.NOT_OBSERVED and not runtime.referenced_only:
                add(runtime.missing_since, "runtime_missing",
                    f"The runtime record {runtime.native.id} is missing from the source that listed it"
                    + (" (confirmed by later complete exports)." if runtime.disappearance_confirmed
                       else " (one export only; not confirmed)."), runtime.evidence[:1],
                    certainty="confirmed" if runtime.disappearance_confirmed else "potential")
            if agent.declared_lifecycle == "retired" and agent.lifecycle_since:
                late = an.activity(runtime.id, after=parse_timestamp(agent.lifecycle_since))
                if late:
                    add(late[-1].occurred_at, "activity_after_retirement",
                        f"{_plural(len(late), 'attributed operation')} after it was recorded as retired.",
                        [r.id for r in reversed(late)])
        return sorted(events, key=lambda e: (parse_timestamp(e.at), e.type, e.text))

    @staticmethod
    def _material(capability: CapabilityView) -> bool:
        return (capability.action in MATERIAL_ACTIONS or capability.external
                or capability.resource.classification in SENSITIVE)

    @staticmethod
    def _capability_phrase(capability: CapabilityView) -> str:
        name = capability.resource.display_name or capability.resource.native.id
        if capability.action == "send" and capability.external:
            return f"send outside the company ({name})"
        return {"read": f"read {name}", "write": f"write to {name}", "delete": f"delete from {name}",
                "query": f"query {name}", "send": f"send to {name}", "sign_in": f"sign in to {name}",
                "delegate": f"use {name}", "invoke": f"call {name}"}.get(capability.action, f"{capability.action} {name}")

    def _statements(self, an: Analysis, agent: Agent, runs: list[RunsHere], capabilities: list[CapabilityView],
                    owners: list[OwnerSlot], usage: UsageLabel) -> list[Statement]:
        v, p = an.v, an.p
        name = agent.display_name or agent.key or "This asset"

        def as_of(evidence) -> str | None:
            times = [p.evidence[e].occurred_at for e in evidence if e in p.evidence]
            return max(times, key=parse_timestamp) if times else None

        def statement(topic, text, evidence, basis, certainty) -> Statement:
            evidence = list(dict.fromkeys(evidence))[:20]
            return Statement(topic=topic, text=text, basis=sorted(set(basis)), certainty=certainty,
                             as_of=as_of(evidence), evidence=evidence)

        out = []
        if agent.declared_lifecycle == "removed":
            on = (agent.lifecycle_since or "")[:10]
            out.append(statement(
                "register", f"The register shows {name} as removed on {on}. That is a record of an intention, not "
                "evidence that it stopped: its triggers, access and copies are checked separately below.",
                agent.evidence[:1], ["declared"], "declared"))
        triggers = [t for run in runs for t in run.triggers]
        if triggers:
            parts = [f"{t.resource.display_name or t.resource.native.id} ({t.state or 'state not reported'})"
                     for t in triggers]
            stale = "" if all(t.current for t in triggers) else " The source for this is not current."
            out.append(statement("schedule", f"{name} is started by {_join(parts)}.{stale}",
                                 [e for t in triggers for e in t.evidence], [b for t in triggers for b in t.basis],
                                 _worst(t.certainty for t in triggers)))
        else:
            gaps = an.relation_gaps()
            out.append(statement("schedule", f"Nothing is known to start {name}."
                                 + (" These sources cannot be checked: " + ", ".join(gaps) + "." if gaps else ""),
                                 [], [], "unknown"))

        known = [c for c in capabilities if c.certainty != "unknown"]
        rank = {"send": 0, "delete": 1, "write": 2, "delegate": 3, "invoke": 3, "read": 4}
        known.sort(key=lambda c: (0 if c.external else 1, rank.get(c.action, 5), c.resource.native.id))
        if known:
            phrases = list(dict.fromkeys(self._capability_phrase(c) for c in known))
            shown, more = phrases[:5], len(phrases) - 5
            text = "It can " + (", ".join(shown) + f", and {more} more." if more > 0 else _join(shown) + ".")
            if not all(c.current for c in known):
                text += " Part of this is the last known state from a source that is not current."
            out.append(statement("capability", text + " This is what it could do, not what it did.",
                                 [e for c in known for e in c.evidence], [b for c in known for b in c.basis],
                                 _worst(c.certainty for c in known)))
        else:
            out.append(statement("capability", "No access is known for it from connected sources. That is not "
                                 "evidence that it has none.", [], [], "unknown"))

        slots = {slot.role: slot for slot in owners}
        business, backup = slots["business"], slots["backup"]
        text = {
            "active": f"{business.name} owns it.",
            "on_leave": f"{business.name} owns it and is on leave.",
            "leaving": f"{business.name} owns it and leaves on {business.end_date}.",
            "departed": f"{business.name} is recorded as its owner and has left.",
            "not_on_roster": f"{business.name} is recorded as its owner and is no longer on the roster.",
            "name_only": f"{business.name} is named as its owner, without a staff reference.",
            "unassigned": "No accountable owner is recorded.",
        }.get(business.roster_status, f"{business.name} is recorded as its owner. The roster cannot confirm this.")
        if business.roster_status == "unassigned" and slots["technical"].name:
            text += f" {slots['technical'].name} is named as technical owner, which is not the same thing."
        text += f" Deputy: {backup.name}." if backup.name else " No deputy is named."
        out.append(statement("owner", text, agent.evidence[:1] + business.evidence + backup.evidence, ["declared"],
                             "declared"))

        shared = [i for run in runs for i in run.identities if i.shared]
        if shared:
            first = shared[0]
            others = first.consumers - 1
            out.append(statement(
                "shared", f"{_plural(others, 'other automation')} use{'s' if others == 1 else ''} the same identity "
                f"({first.resource.display_name or first.resource.native.id}). Turning that identity off would "
                "affect them.", [e for i in shared for e in i.evidence], ["authorized"],
                _worst(i.certainty for i in shared)))
        else:
            identities = [i for run in runs for i in run.identities]
            text = ("No other automation is known to use its identity." if identities
                    else "No identity is known for it.")
            if not v.coverage.complete:
                text += " Coverage is incomplete, so this does not show that it is exclusive."
            out.append(statement("shared", text, [e for i in identities for e in i.evidence], [], "unknown"))

        out.append(statement("usage", f"Usage evidence: {usage.label}. {usage.safe_decision}.", usage.evidence,
                             ["observed"] if usage.evidence else [],
                             "unknown" if usage.code == "unknown" or not usage.current else "confirmed"))
        return out

    def asset_get(self, ctx: AuthContext, asset_id: str) -> AssetCard:
        self.inv.require(ctx, "inventory.read")
        view = self.inv.view(ctx)
        agent = self._agent(view, asset_id)
        an = Analysis(view)

        owners, usage = an.owner_slots(agent), an.usage(agent)
        runs = [RunsHere(deployment=view.deployment(d), triggers=an.triggers(d), identities=an.identities(d))
                for d in view.deployments_of(agent)[0]]
        capabilities = an.capabilities(agent)
        operations, attempts = an.has_done(agent)
        plan = an.exit_plan(agent)
        history = [HistoryEntry(at=e.at, type=e.type, text=e.text, evidence=e.evidence)
                   for e in reversed(self._events(an, agent))]
        mine = [f for f in evaluate(an) if f.subject.type == "asset" and f.subject.id == agent.id]

        unknowns = []
        if any(c.certainty == "unknown" for c in capabilities):
            unknowns.append("Some links are proposals from an inferring source. They are shown as unknown, not as access.")
        if any(not c.current for c in capabilities):
            unknowns.append("Some access is the last known state from a source that is not current.")
        if not operations:
            unknowns.append("No successful operation has been attributed to it. That is not evidence that it does not run.")
        for run in runs:
            if run.deployment.runtime.referenced_only:
                unknowns.append(f"No connected source has listed the runtime record {run.deployment.runtime.native.id}.")
        person = next((s.person_id for s in owners if s.role == "business" and s.person_id), None)
        actions = [self._go("open_dependencies", "See every direct dependency and its evidence class",
                            "agent_dependencies", f"/#/asset/{agent.id}", agent.id)]
        if person:
            actions.append(self._go("preview_departure", "Preview the owner's departure", "owner_impact",
                                    f"/#/owners/{person}", person))
        return AssetCard(
            context=self._context(view, f"/#/asset/{agent.id}", unknowns, actions),
            asset=view.agent_summary(agent),
            summary=self._statements(an, agent, runs, capabilities, owners, usage),
            identity=IdentitySection(
                name=agent.display_name, key=agent.key, asset_type=agent.asset_type, approval=agent.approval,
                declared_lifecycle=agent.declared_lifecycle, lifecycle_since=agent.lifecycle_since,
                purpose=agent.purpose, risk_class=agent.risk_class, review_due=agent.review_due,
                aliases=list(agent.aliases), owners=owners, usage=usage),
            runs_here=runs, can_do=capabilities,
            has_done=HasDone(
                operations=operations, attempts=attempts, unattributed=an.unattributed(agent),
                note="Only successful operations tied to this workload by a run-specific identifier are listed. "
                     "Activity on a shared identity with no such tie is shown as unattributed."),
            if_turned_off=TurnedOff(
                starts_it=[t for run in runs for t in run.triggers], shared=plan.shared,
                survivors=plan.survivors, preserve=plan.preserve,
                data_remaining=plan.data_remaining, exit_checks=plan.checks, steps=plan.steps,
                verification=plan.verification, blocked_by=plan.blocked_by, scope_limits=plan.scope_limits,
                gates=self._gates(view, plan)),
            history=history, findings=mine, actions=list(_ACTIONS), questions=dict(QUESTIONS))

    @staticmethod
    def _gates(view: View, plan: ExitPlan) -> list[Gate]:
        """What the evidence would allow. The plan a workspace is on is reported beside it and changes nothing."""
        reasons = [GateReason(text=c.text, status=c.status, source=c.source,
                              responsible=c.responsible or "IT generalist", as_of=c.as_of)
                   for c in plan.checks if c.status != "met"]
        status = "blocked" if reasons else "clear_in_scope"
        count = f"{_plural(len(reasons), 'check')} {'is' if len(reasons) == 1 else 'are'} open or cannot be made"
        labels = {"verified_quarantine": "Verified quarantine", "destroy": "Destroy Agent"}
        texts = {
            "verified_quarantine": (f"Containment cannot be verified: {count}." if reasons else
                                    "Nothing in connected sources stands in the way. This build does not quarantine."),
            "destroy": (f"Not safe to destroy: {count}. Missing evidence is not permission." if reasons else
                        "Nothing in connected sources stands in the way. This build does not destroy anything."),
        }
        gates = []
        for action, editions in PLAN_INCLUDES.items():
            included = view.tenant.edition in editions
            if included:
                note = f"Included in the {view.tenant.edition} plan. The plan does not change what the evidence says."
            else:
                note = (f"{labels[action]} is a {editions[0]} capability. It would be blocked here on any plan, "
                        "for the reasons listed.") if reasons else f"{labels[action]} is a {editions[0]} capability."
            gates.append(Gate(action=action, label=labels[action], status=status, available=False, in_plan=included,
                              plan_note=note, text=texts[action], reasons=reasons))
        return gates

    # -- people and the departure preview --

    def _person_view(self, an: Analysis, person: Person, owned: Counter, names: Counter) -> PersonView:
        state = an.person_state(person)
        return PersonView(
            id=person.id, person_id=person.person_id, display_name=person.display_name, status=person.status,
            roster_status=state, team=person.team, worker_type=person.worker_type, end_date=person.end_date,
            departing=state == "leaving",
            owned_assets=owned[person.person_id], name_shared=names[normalize_name(person.display_name)] > 1,
            last_listed_at=person.last_listed_at, evidence=an.v.evidence_ids(person.evidence[:1]))

    def _people_index(self, view: View) -> tuple[list[Person], Counter, Counter]:
        people = self._visible_people(view)
        owned: Counter = Counter()
        for agent in self._registered(view):
            for ref in {agent.business_owner_ref, agent.technical_owner_ref, agent.deputy_ref} - {None}:
                owned[ref] += 1
        names = Counter(normalize_name(person.display_name) for person in people)
        return people, owned, names

    def owners_list(self, ctx: AuthContext) -> OwnersPage:
        view, an = self._open(ctx)
        people, owned, names = self._people_index(view)
        people.sort(key=lambda person: (normalize_name(person.display_name), person.person_id))
        unknowns = []
        if not people:
            unknowns.append("No roster has been imported. Owners cannot be checked against one.")
        return OwnersPage(
            context=self._context(view, "/#/inventory/owners", unknowns),
            owners=[self._person_view(an, person, owned, names) for person in people])

    def _transfer_steps(self, an: Analysis, agent: Agent, person: Person, successors: list[Successor]) -> list[Step]:
        plan = an.exit_plan(agent)
        # A transfer is confirmed from the register and the roster; a later run from the runtime summaries.
        gaps = an.stale_sources(Capability.REGISTRY, Capability.ROSTER)
        runtime_gaps = an.stale_sources(Capability.ACTIVITY)
        name = agent.display_name or agent.key
        named = ", ".join(f"{s.name} ({'deputy' if s.role == 'backup' else s.role}, "
                          f"{s.roster_status.replace('_', ' ')})" for s in successors)
        steps = [
            Step(kind="choose_successor", responsible="Business sponsor", verified_by="Asset register", blocked=False,
                 text=f"Choose who becomes accountable for {name} and get their acceptance before "
                      f"{person.end_date or 'the last day'}. " + (f"Already named on it: {named}." if named else
                                                                  "Nobody else is named on it.")),
            Step(kind="record_transfer", responsible="IT generalist", verified_by="Asset register", blocked=False,
                 text="Record the new owner and a deputy in the asset register."),
        ]
        for shared in plan.shared:
            if shared.relationship not in {p.value for p in IDENTITY}:
                continue
            others = len(shared.consumers) + shared.consumers_omitted - 1
            identity = shared.resource.display_name or shared.resource.native.id
            steps.append(Step(
                kind="keep_shared_identity", responsible="IT generalist", verified_by=None, blocked=False,
                text=f"Leave {identity} enabled. {_plural(others, 'other automation')} "
                     f"use{'s' if others == 1 else ''} it, so it is not the leaver's to switch off."))
        steps.append(Step(
            kind="confirm_next_run", responsible="New owner", verified_by=None, blocked=bool(runtime_gaps),
            text=f"After the handover, confirm from a fresh runtime summary that {name} still runs." + (
                " These sources are not current: " + ", ".join(runtime_gaps) + "." if runtime_gaps else "")))
        steps.append(Step(
            kind="recheck", responsible="IT generalist", verified_by=None, blocked=bool(gaps),
            text="Import a fresh register and roster and confirm the new owner is recorded." + (
                " These sources are not current: " + ", ".join(gaps) + "." if gaps else "")))
        return steps

    def _impact_asset(self, an: Analysis, agent: Agent, person: Person) -> ImpactAsset:
        roles = an.roles_of(agent, person)
        held = " and ".join({"business": "accountable owner", "technical": "technical owner", "backup": "deputy"}[r]
                            for r in roles)
        slots = an.owner_slots(agent)
        order = {"backup": 0, "technical": 1, "business": 2}
        successors = [Successor(name=s.name, role=s.role, person_id=s.person_id, roster_status=s.roster_status,
                                end_date=s.end_date)
                      for s in sorted(slots, key=lambda s: order[s.role])
                      if s.name and s.person_id != person.id]
        business = next(s for s in slots if s.role == "business")
        plan = an.exit_plan(agent)
        unknowns = [c.text for c in plan.checks if c.status == "unverified"]
        unknowns.append(f"Whether it depends on {person.display_name}'s own account or sign-in is not shown by "
                        "any connected source.")
        if agent.declared_lifecycle in ("retiring", "retired", "removed"):
            recommended = "retire"
            reason = (f"The register already records it as {agent.declared_lifecycle}. That is a record, not "
                      "evidence that it has stopped.")
            steps = list(plan.steps)
        elif "business" in roles:
            recommended, reason = "transfer", f"{person.display_name} is its accountable owner."
            steps = self._transfer_steps(an, agent, person, successors)
        elif business.roster_status in ("active", "on_leave"):
            recommended = "transfer"
            reason = f"{person.display_name} is its {held}. {business.name} remains accountable."
            steps = self._transfer_steps(an, agent, person, successors)
        else:
            recommended = "confirm"
            reason = f"{person.display_name} is named as {held} only. Nobody is recorded as accountable for it."
            unknowns.insert(0, "No accountable owner is recorded. Having written or maintained it does not make "
                               f"{person.display_name} accountable for it.")
            if not an.has_done(agent)[0]:
                unknowns.append("No activity has been attributed to it. That is not evidence that it does not run.")
            steps = [
                Step(kind="confirm_with_author", responsible="IT generalist", verified_by=None, blocked=False,
                     text=f"Ask {person.display_name}, before {person.end_date or 'the last day'}, what starts it, "
                          "which identity it uses, where it writes and who relies on it."),
                Step(kind="assign_or_retire", responsible="Business sponsor", verified_by="Asset register",
                     blocked=False, text="Name an accountable owner, or decide to retire it. Until then it stays open."),
                Step(kind="recheck", responsible="IT generalist", verified_by=None, blocked=bool(plan.blocked_by),
                     text="Import fresh exports and confirm what the answers say from each source." + (
                         " These sources are not current: " + ", ".join(plan.blocked_by) + "."
                         if plan.blocked_by else "")),
            ]
        return ImpactAsset(asset=an.v.agent_summary(agent), roles=roles, recommended=recommended, reason=reason,
                           successor_candidates=successors, steps=steps, unknowns=unknowns)

    def _headline(self, an: Analysis, person: Person, assets: list[ImpactAsset]) -> Headline:
        if not assets:
            return Headline(asset=None, confirmed=0, total=0, responsible="IT generalist",
                            blocker=f"No asset names {person.display_name} by staff reference.",
                            next_action="Nothing to do from current evidence.")
        plans = {item.asset.id: an.exit_plan(an.p.agents[item.asset.id]) for item in assets}
        # Lead with the asset that is being switched off and has the most left unresolved.
        lead = max(assets, key=lambda item: (item.recommended == "retire",
                                             sum(c.status != "met" for c in plans[item.asset.id].checks)))
        name = lead.asset.display_name or lead.asset.key or "This asset"
        ref = AssetRef(id=lead.asset.id, key=lead.asset.key, display_name=lead.asset.display_name)
        step = next((s for s in lead.steps if not s.blocked), lead.steps[0])
        checks = plans[lead.asset.id].checks
        if lead.recommended != "retire":
            when = f" and leaves on {person.end_date}" if person.end_date else ""
            return Headline(asset=ref, confirmed=0, total=0, next_action=step.text, responsible=step.responsible,
                            blocker=f"{person.display_name} is tied to {_plural(len(assets), 'asset')}{when}. "
                                    f"{name} needs a new accountable owner first.")
        met = sum(c.status == "met" for c in checks)
        still = [c.short for c in checks if c.status == "open"]
        unknown = [c.short for c in checks if c.status == "unverified"]
        blocker = f"{met} of {len(checks)} checks confirmed for {name}."
        if still:
            blocker += " Still in place: " + "; ".join(still) + "."
        if unknown:
            blocker += " Not confirmed: " + "; ".join(unknown) + "."
        return Headline(asset=ref, confirmed=met, total=len(checks), blocker=blocker, next_action=step.text,
                        responsible=step.responsible)

    def owner_impact(self, ctx: AuthContext, owner_id: str) -> OwnerImpact:
        self.inv.require(ctx, "inventory.read")
        view = self.inv.view(ctx)
        person_id = owner_id
        if not valid_id(person_id, "per"):
            raise NotFound()
        people, owned, names = self._people_index(view)
        person = next((p for p in people if p.id == person_id), None)
        if person is None:
            raise NotFound()
        an = Analysis(view)

        assets, possible = [], []
        shared: dict[str, SharedIdentity] = {}
        reviews: dict[str, ReviewView] = {}
        identity_predicates = {p.value for p in IDENTITY}
        for agent in self._registered(view):
            if an.roles_of(agent, person):
                assets.append(self._impact_asset(an, agent, person))
                for entry in an.exit_plan(agent).shared:
                    if entry.relationship in identity_predicates:
                        shared[entry.resource.id] = SharedIdentity(
                            identity=entry.resource, consumers=entry.consumers,
                            consumers_omitted=entry.consumers_omitted, rule="do_not_disable")
                for review in an.unattributed(agent):
                    reviews[review.id] = review
                continue
            for slot in an.owner_slots(agent):
                if slot.roster_status == "name_only" and normalize_name(slot.name) == normalize_name(person.display_name):
                    possible.append(PossibleMatch(asset=view.agent_summary(agent), role=slot.role, reason="name_only"))
        assets.sort(key=lambda a: ({"transfer": 0, "retire": 1, "confirm": 2}[a.recommended], a.asset.key or ""))
        same_name = [self._person_view(an, other, owned, names) for other in an.namesakes(person.display_name)
                     if other.id != person.id and other in people]

        unknowns = []
        if same_name:
            unknowns.append(f"{_plural(len(same_name), 'other person')} on the roster "
                            f"{'has' if len(same_name) == 1 else 'have'} the same name. Assets are matched by staff "
                            "reference only.")
        if possible:
            unknowns.append(f"{_plural(len(possible), 'asset')} name{'s' if len(possible) == 1 else ''} this "
                            "person without a staff reference. A matching name is a possibility, not ownership.")
        if reviews:
            unknowns.append("Activity on a shared identity could not be tied to one asset. It is listed separately "
                            "and assigned to none.")
        actions = [self._go("open_asset", f"Open {a.asset.display_name or a.asset.key}", "asset_get",
                            f"/#/asset/{a.asset.id}", a.asset.id) for a in assets]
        return OwnerImpact(
            context=self._context(view, f"/#/owners/{person.id}", unknowns, actions), preview=True,
            headline=self._headline(an, person, assets),
            person=self._person_view(an, person, owned, names), same_name=same_name, assets=assets,
            possible_matches=sorted(possible, key=lambda m: (m.asset.key or "", m.role)),
            shared_identities=sorted(shared.values(), key=lambda s: s.identity.native.id),
            unattributed_activity=[reviews[key] for key in sorted(reviews)],
            totals=Totals(**Counter(a.recommended for a in assets)))

    # -- products --

    def _product_view(self, view: View, product: Product, finding_ids: dict[str, str]) -> ProductView:
        active = [i for i in product.installations if i.active and view.node_visible(i.device_id)]
        teams = Counter(i.team or NO_TEAM for i in active)
        devices = [DeviceInstall(
            device=view.p.nodes[i.device_id].native.id, team=i.team, version=i.version, first_seen=i.first_seen_at,
            last_seen=i.last_seen_at, presence=i.presence.value, evidence=i.evidence_id)
            for i in sorted(active, key=lambda i: view.p.nodes[i.device_id].native.id)]
        return ProductView(
            id=product.id, key=product.key, name=product.name, category=product.category, match=product.match,
            ai_capable=product.ai_capable,
            approval=Approval(status=product.approval, teams=list(product.approval_teams),
                              evidence=view.evidence_ids(product.approval_evidence[:1])),
            installations=Installations(
                count=len(active), missing_unconfirmed=sum(1 for i in active if i.presence is Presence.NOT_OBSERVED),
                teams=dict(sorted(teams.items())), devices=devices),
            reported=[Reported(source=view.source(a.scope_key), device_count=a.device_count, reported_at=a.reported_at,
                               evidence=view.evidence_ids(a.evidence)) for a in product.aggregates],
            usage_evidence="none connected", first_seen=product.first_seen_at, last_seen=product.last_seen_at,
            new_since_baseline=product.after_baseline, appeared_at=product.appeared_at,
            current=view.fresh(product.scope_keys), finding_id=finding_ids.get(product.id))

    def _product_views(self, view: View, an: Analysis) -> list[ProductView]:
        finding_ids = {f.subject.id: f.id for f in evaluate(an) if f.subject.type == "product"}
        products = sorted(self._visible_products(view),
                          key=lambda p: (not p.ai_capable, normalize_name(p.name), p.id))
        return [self._product_view(view, product, finding_ids) for product in products]

    def products_list(self, ctx: AuthContext) -> ProductsPage:
        view, an = self._open(ctx)
        unknowns = ["Installed is not the same as used. No usage evidence is connected for any product.",
                    "A count from an aggregate source names no device. It is shown beside the device records and "
                    "never added to them."]
        return ProductsPage(context=self._context(view, "/#/inventory", unknowns),
                            products=self._product_views(view, an))

    # -- what changed --

    def changes_list(self, ctx: AuthContext, since: str | None = None) -> ChangesPage:
        self.inv.require(ctx, "inventory.read")
        moment = None
        if since is not None:
            try:
                moment = parse_timestamp(since)
            except (ValueError, TypeError):
                raise InvalidRequest("since must be an ISO 8601 timestamp with a timezone.") from None
        view = self.inv.view(ctx)
        an = Analysis(view)

        changes: list[Change] = []
        for agent in self._registered(view):
            subject = Subject(type="asset", id=agent.id, name=agent.display_name or agent.key)
            for event in self._events(an, agent):
                if event.type != "enrolled":       # the first register entry is the baseline, not a change
                    changes.append(Change(at=event.at, type=event.type, material=event.material, subject=subject,
                                          text=event.text, certainty=event.certainty, evidence=event.evidence))
        for product in self._visible_products(view):
            if not product.after_baseline or not product.appeared_at:
                continue
            active = [i for i in product.installations if i.active]
            where = (_plural(len(active), "device") if active
                     else f"{_plural(sum(a.device_count for a in product.aggregates), 'device')} (count only)")
            changes.append(Change(
                at=product.appeared_at, type="product_appeared", material=product.ai_capable,
                subject=Subject(type="product", id=product.id, name=product.name),
                text=f"{product.name} first reported on {where}.", certainty="confirmed" if active else "potential",
                evidence=view.evidence_ids([i.evidence_id for i in active]
                                           or [e for a in product.aggregates for e in a.evidence])[:20]))
        if moment is not None:
            changes = [c for c in changes if parse_timestamp(c.at) > moment]
        changes.sort(key=lambda c: (parse_timestamp(c.at), c.type, c.subject.name or ""), reverse=True)
        unknowns = ["Changes are measured against each source's first complete import. What was already there is "
                    "not listed as a change.",
                    "A source that is not current cannot show that something stopped or was removed."]
        return ChangesPage(context=self._context(view, "/#/changes", unknowns), since=iso(moment), changes=changes)

    # -- export --

    def inventory_csv(self, ctx: AuthContext) -> str:
        view, an = self._open(ctx)
        as_of = iso(view.now)
        open_by_subject = Counter(f.subject.id for f in evaluate(an))
        rows: list[dict] = []
        for agent in view.agents():
            usage = an.usage(agent)
            scopes = {k for d in an.deployments(agent) for k in view.p.nodes[d.runtime_id].scope_keys}
            rows.append({
                "record_type": "asset", "key": agent.key, "name": agent.display_name, "type": agent.asset_type,
                "approval": agent.approval, "lifecycle": agent.declared_lifecycle, "owner": agent.business_owner,
                "technical_owner": agent.technical_owner, "backup": agent.deputy, "usage_evidence": usage.label,
                "source_status": "current" if scopes and view.fresh(scopes) else "not current",
                "open_findings": open_by_subject[agent.id], "as_of": as_of})
        for product in self._product_views(view, an):
            versions = sorted({d.version for d in product.installations.devices if d.version})
            rows.append({
                "record_type": "product", "key": product.key, "name": product.name,
                "type": "AI application" if product.ai_capable else "application", "approval": product.approval.status,
                "approved_teams": "; ".join(product.approval.teams), "usage_evidence": product.usage_evidence,
                "installations": product.installations.count,
                "reported_devices": sum(r.device_count for r in product.reported) or "",
                "teams": "; ".join(product.installations.teams), "versions": "; ".join(versions),
                "first_seen": product.first_seen, "last_seen": product.last_seen,
                "source_status": "current" if product.current else "not current",
                "open_findings": open_by_subject[product.id], "as_of": as_of})
        return csvio.write_csv(EXPORT_COLUMNS, rows)

    # -- import --

    def import_rows(self, ctx: AuthContext, body: Any) -> ImportResult:
        """Append one explicitly imported file's rows. Refused whole unless every part of the request is valid."""
        self.inv.require(ctx, "inventory.import")
        allowed, required = {"source", "format", "collected_at", "rows", "complete"}, {"source", "format",
                                                                                       "collected_at", "rows"}
        if not isinstance(body, dict) or not required <= set(body) <= allowed:
            raise InvalidRequest("An import takes source, format, collected_at, rows and optionally complete.")
        source, format_id, rows, complete = body["source"], body["format"], body["rows"], body.get("complete", True)
        if not isinstance(format_id, str) or format_id not in csvio.ROW_MODELS:
            raise InvalidRequest("format is not one this build imports.")
        if not isinstance(complete, bool):
            raise InvalidRequest("complete must be true or false.")
        if not isinstance(rows, list) or len(rows) > csvio.MAX_ROWS:
            raise InvalidRequest(f"rows must be a list of at most {csvio.MAX_ROWS} rows.")
        try:
            collected = parse_timestamp(body["collected_at"])
        except (ValueError, TypeError):
            raise InvalidRequest("collected_at must be an ISO 8601 timestamp with a timezone.") from None
        now = self.inv.clock()
        if (collected - now).total_seconds() > CLOCK_SKEW_SECONDS:
            raise InvalidRequest("collected_at is in the future.")
        view = self.inv.view(ctx)
        scope = view.tenant.scope(source) if isinstance(source, str) else None
        if scope is None or scope.connector != csvio.CONNECTOR[format_id] or not ctx.can_see(scope.environment):
            raise InvalidRequest("source does not accept this format.")

        at = iso(collected)
        run_id = csvio.run_identity(scope.key, format_id, at, complete, rows)
        typed, errors = [], []
        for number, raw in enumerate(rows, start=1):
            row, fields, reason = csvio.parse_row(format_id, raw)
            if row is None:
                errors.append(RowError(row=number, fields=fields, reason=reason))
            else:
                typed.append(row)
        observations = csvio.to_observations(format_id, run_id, at, typed)
        # A rejected row is put through the import path as a marker, so the snapshot is recorded as incomplete
        # and nothing is concluded from what it did not list. The marker holds field names, never values.
        observations += [csvio.rejected_marker(run_id, e.row, e.fields, e.reason) for e in errors]
        envelope = {
            "manifest": {"spec": "deputyguard.run/1", "run_id": run_id, "scope": scope.key,
                         "collector_version": "console-import-1", "started_at": at, "ended_at": at, "watermark": at,
                         "observed_partitions": list(scope.expected_partitions), "pages": 1,
                         "rows": len(observations), "complete": complete, "reason_codes": []},
            "observations": observations,
        }
        try:
            report = import_run(self.inv.store, ctx.tenant_id, envelope, received_at=now)
        except ImportRejected as error:
            raise InvalidRequest(f"The import was refused: {error.code}.") from None

        complete_runs = [r for r in self.inv.store.runs(ctx.tenant_id) if r.scope_key == scope.key and r.complete]
        first = min(complete_runs, key=lambda r: (r.ended_at, r.run_id), default=None)
        baseline = first is not None and first.run_id == run_id
        if not report.complete:
            note = ("Recorded as an incomplete snapshot. The accepted rows count as seen; nothing is concluded from "
                    "what this file did not list.")
        elif baseline:
            note = "First complete import for this source. It sets the baseline: nothing in it is reported as new."
        else:
            note = "Compared with the earlier complete imports of this source."
        return ImportResult(
            status=report.status, run_id=run_id, source=view.source(scope.key), format=format_id, collected_at=at,
            rows=len(rows), accepted=report.accepted, duplicates=report.duplicates, rejected=dict(report.quarantined),
            row_errors=errors[:ROW_ERROR_LIMIT], row_errors_omitted=max(0, len(errors) - ROW_ERROR_LIMIT),
            complete=report.complete, reason_codes=list(report.reason_codes), baseline=baseline, note=note)
