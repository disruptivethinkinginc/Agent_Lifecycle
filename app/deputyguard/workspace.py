"""The small-business views: Today, the asset card, the departure preview, products, changes,
the inventory export and the explicit import.

Every response names the active workspace, when it was generated, how current each source is,
what is not known, what the caller can do next and where to open it in the console. The
workspace is always the caller's own; no method takes one as an argument.

Nothing here changes a customer system. What is written goes to the workspace's own records:
an explicit import of typed rows by a member who holds ``inventory.import``, through the same
append-only path as every other source, and what members decide about ownership (a proposed
owner or backup, the answer recorded for them, a keep decision with its next review), appended
to the workspace event log. A plan's limits apply when an import is stored, never when
something already stored is read. Quarantine, retire and destroy are described and never
performed, and an ownership change moves no access.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel

from . import accounts, csvio, entitlements
from .analysis import (SENSITIVE, Analysis, AssetRef, AttemptView, CapabilityView, DataView, ExitCheck, ExitPlan,
                       IdentityView, ObservedOperation, OwnerSlot, PreserveView, SharedView, Step, Survivor,
                       TriggerView, UsageLabel, phrase)
from .authz import AuthContext
from .decisions import OWNER_ROLE, ROLE_WORD, Decisions, Proposal
from .decisions import build as build_decisions
from .domain import (EDITIONS, Capability, Presence, ResourceKind, ScopeStatus, clean_text, iso, make_id,
                     normalize_name, parse_timestamp)
from .errors import InvalidRequest, NotFound, NothingProposed, OwnerRequired, SubsetMustKeep
from .exposure import ACTION, DELEGATION, IDENTITY, configured, removed
from .findings import Finding, NextAction, Subject, evaluate
from .redaction import screen
from .ingest import ImportRejected, import_run
from .known import Known, Verdict
from .known import known as how_known
from .projection import Agent, Person, Product
from .service import AgentSummary, Consumer, DeploymentView, ResourceRef, ReviewView, SourceRef, View, valid_id

NO_TEAM = "No team recorded"
REVIEW_HORIZON_DAYS = 366            # a review date, an expiry or an acceptance is never open-ended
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


class AssetName(BaseModel):
    id: str | None
    name: str | None


class RequestNote(BaseModel):
    """An access request that needs someone's attention today."""

    id: str
    state: str                       # in_review | invalidated | broader_than_approved | in_place_without_approval |
    title: str                       #   still_in_place_after_expiry
    detail: str
    next_step: str
    asset: AssetName
    console: str


class CaseNote(BaseModel):
    """One quarantine or retirement case that still needs someone, as Today lists it."""

    id: str
    number: str
    state: str                       # contradicted | collateral_impact | overdue | draft | not_verified |
    title: str                       #   release_proposed | verified
    detail: str
    next_step: str
    asset: AssetName
    console: str


class CaseBrief(BaseModel):
    """The case open on one asset, for its card."""

    id: str
    number: str
    state: str                       # a quarantine case's state, or a retirement case's decision
    headline: str
    console: str


class ReviewDue(BaseModel):
    asset: AssetName
    next_review: str
    recorded_at: str
    recorded_by: str
    console: str


class Today(BaseModel):
    context: Context
    summary: Summary
    needs_decision: list[Finding]
    baseline_review: BaselineReview | None
    awaiting_acceptance: list[Finding]   # an owner was proposed; the item stays open until they accept
    awaiting_review: list[Finding]       # new access someone was asked to remove or to review; still open
    access_requests: list[RequestNote]   # requests waiting for a reviewer, invalidated, or not matching what is in place
    quarantines: list[CaseNote]          # quarantine cases still being worked, the most pressing first
    retirements: list[CaseNote]          # retirement cases that are not signed off, the most pressing first
    destructions: list[CaseNote]         # destruction cases that still need someone, the most pressing first
    source_tasks: list[dict] = []        # what a connected source's newest read left for a person to do
    reviews_due: list[ReviewDue]         # assets whose recorded review date has passed
    waiting_for_evidence: list[Waiting]


class Statement(BaseModel):
    topic: str                       # schedule | capability | owner | shared | usage
    text: str
    basis: list[str]
    certainty: str                   # confirmed | declared | potential | unknown
    as_of: str | None
    evidence: list[str]
    known: Known                     # how firmly, on the one scale: a system, a file, a person's word, or not known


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
    plan_note: str                   # always empty: plan wording is kept out of a system's record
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
    kind: str = "evidence"           # evidence: a source reported it | decision: a member decided it |
                                     #   case: a step of a case | entry: a person entered it, not verified
    who: str | None = None           # the person who decided or entered it, in words; None for what a source reported
    reason: str | None = None        # the reason or note that person typed
    recorded_at: str | None = None   # when this computer stored it
    source: str | None = None        # for evidence: the source that reported it, by name
    check: str | None = None         # for a confirmed check: which check


class AssetAction(BaseModel):
    action: str                      # keep | transfer | quarantine | retire | destroy
    label: str
    available: bool                  # whether this caller can record it here
    status: str                      # available | not_permitted | plan_required: named here, with the reason
    reason: str


class OwnerChoice(BaseModel):
    id: str
    name: str | None


class Assignment(BaseModel):
    owner: OwnerChoice
    role: str = "owner"              # owner | backup
    state: str                       # awaiting_acceptance | lapsed | accepted | declined
    assigned_at: str
    assigned_by: str
    note: str
    recorded_at: str | None = None   # when their answer was recorded, and by which member on their behalf
    recorded_by: str | None = None
    said: str | None = None          # how the answer was confirmed, as that member typed it
    next_review: str | None = None
    own: bool = False                # they answered for themselves, signed in as a business owner
    question: dict | None = None     # {text, at, by}: what they asked before answering


class OwnerAssignment(Assignment):
    asset: Subject


class ReviewRecord(BaseModel):
    next_review: str
    recorded_at: str
    recorded_by: str
    overdue: bool


class KeepRecord(BaseModel):
    asset: Subject
    owner: OwnerChoice
    review: ReviewRecord
    note: str


class ContractBrief(BaseModel):
    state: str                       # missing | incomplete | complete | needs_refresh
    gaps: int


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
    assignment: Assignment | None    # an owner proposed in this workspace, and whether it still holds
    backup_assignment: Assignment | None
    review: ReviewRecord | None      # when it is next reviewed, as last recorded
    contract: ContractBrief | None   # the retirement contract's state, for an asset in the register
    quarantine: CaseBrief | None     # the quarantine case open on it, if there is one
    retirement: CaseBrief | None     # its retirement case, if it has one that was not cancelled
    destruction: CaseBrief | None = None   # its destruction case, if one was drafted and not simply cancelled
    people: list[OwnerChoice]        # who can be proposed: people on the current roster
    verdict: Verdict                 # where it stands: the one verdict, made in ``ext.record_verdict`` and nowhere else
    approval_record: dict | None = None      # who approved it, when, which version, where it is kept (``ApprovalView``)
    what_stops: dict | None = None           # what stops if it is switched off, as a person entered it (``PurposeView``)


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
    signs_in_as: dict | None = None   # the sign-in an IT operator said this person is, where one was recorded


class Approval(BaseModel):
    status: str
    teams: list[str]
    evidence: list[str]


class DeviceInstall(BaseModel):
    device: str
    name: str | None = None          # what the device list calls the computer, where it says
    user: str | None = None          # who the device list says mainly uses it, where it says. A label, not a match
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
    owner: dict | None = None        # who a member recorded as answering for this application, if anyone


class ProductsPage(BaseModel):
    context: Context
    products: list[ProductView]
    can_assign_owner: bool = False   # this sign-in may name a person as the owner of an application
    people: list[OwnerChoice] = []   # who can be named, for a sign-in that may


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
    says: str = ""                   # how this list relates to the weekly digest, which counts something else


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


class PlanChange(BaseModel):
    edition: str
    at: str


class PlanView(BaseModel):
    edition: str                     # Free | Essentials | Professional | Premium
    source: str                      # always "workspace_record"
    includes: dict[str, bool]        # what the plan includes; read from the workspace record, never the request
    limits: dict[str, int | None]    # None: the plan sets no limit
    usage: dict[str, int]
    history: list[PlanChange]        # every recorded plan change of an operator workspace, oldest first
    notices: list[str]               # what a plan change left in place and what it paused
    note: str


class WorkspaceInfo(BaseModel):
    workspace: WorkspaceRef
    principal: PrincipalView
    operations: list[str]
    imports: Imports
    plan: PlanView
    as_of: str                       # the server's clock; an import cannot claim to be collected after it


class RowError(BaseModel):
    row: int
    fields: list[str]
    reason: str


class CoverageView(BaseModel):
    measure: str                     # devices | assets
    in_file: int
    kept: int
    excluded: int
    statement: str


class ImportResult(BaseModel):
    status: str                      # imported | replayed
    coverage: CoverageView | None    # how much of the file is in the workspace; None where the format has no limit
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
    counted: dict[str, int] = {}     # what the kept rows name, in the things a person would count
    says: str = ""                   # the result in one sentence whose numbers match the file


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


# Keep and transfer are recorded here by a member who may assign ownership. The other three are described,
# not offered: the console lists them as text and draws no control for them.
_RECORDED = {
    "keep": ("Keep", "Records that the accountable owner keeps it, with the date it is next reviewed. Nothing "
                     "else changes."),
    "transfer": ("Transfer", "A transfer starts when a new owner is proposed. It holds once their acceptance is "
                             "recorded, and it moves no access."),
}
_QUARANTINE = ("Take out of service (quarantine)", "Opens a case that lists what has to stop, who can change it and which system has to "
                               "confirm each check. A simulation: DeputyGuard changes nothing in any other system.")
_RETIRE = ("Retire", "Opens a case that sets out how it is ended for good: what is removed, what it leaves behind "
                     "and who else is affected. Someone else approves it. A simulation: DeputyGuard changes "
                     "nothing in any other system.")
# A system's own record says what the evidence allows and carries no sentence about what the workspace pays for.
_DESTROY = ("Dispose of what it leaves", "Opens a case with the disposal list of what would be disposed of, revoked or detached and "
                             "preserved, and what cannot be verified. It needs a verified retirement first. A "
                             "second person clears the disposal list before anything starts and signs it at the end. A "
                             "simulation: DeputyGuard disposes of nothing in any other system.")
# How a person's answer about what starts a system reads inside a sentence.
STARTED_BY = {"schedule": "a schedule", "person": "a person", "event": "an event or a message",
              "another_system": "another system"}
AWAITING_NOTE = ("Recorded as the proposed owner. The item stays open until their acceptance is recorded. An "
                 "ownership change does not restore or grant any access.")
LAPSED_NOTE = "The proposed owner has left or is leaving, so this proposal no longer holds. Choose someone else."
ACCEPTED_NOTE = ("Their acceptance was recorded by a workspace member on their behalf, and the record names that "
                 "member. Accepting restores or grants no access.")
DECLINED_NOTE = "Recorded as declined. The system still needs someone to accept it."
OWN_ACCEPTED_NOTE = "They accepted for themselves, signed in as a business owner. Accepting restores or grants no access."
OWN_DECLINED_NOTE = "They declined for themselves. The system still needs someone to accept it."
KEEP_NOTE = "Recorded as kept. Nothing was changed in any other system, and no access was granted or renewed."
NOUN = {"devices": "device", "assets": "system"}
ONE = {"computers": "computer", "applications on them": "application on it", "applications": "application",
       "people": "person", "systems": "system", "things they can reach": "thing it can reach", "jobs": "job"}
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
        self._history = self._groups = self._requests = self._contracts = self._quarantines = None
        self._retirements = self._compliance = self._destructions = self._connectors = None
        self._preservation = self._notify = self._examinations = None
        self._obligations = self._clocks = self._reports = None
        self._ext: dict[str, object] = {}

    def ext(self, name: str):
        """A gap package's service, made the first time it is asked for. Imported late: packages build on this."""
        if name not in self._ext:
            from .ext import BY_NAME
            self._ext[name] = BY_NAME[name].Service(self)
        return self._ext[name]

    @property
    def history(self):
        """Import history, comparison and the digest preview. Imported late: that module builds on this one."""
        if self._history is None:
            from .history import History
            self._history = History(self)
        return self._history

    @property
    def groups(self):
        if self._groups is None:
            from .groups import Groups
            self._groups = Groups(self)
        return self._groups

    @property
    def requests(self):
        if self._requests is None:
            from .requests import Requests
            self._requests = Requests(self)
        return self._requests

    @property
    def contracts(self):
        if self._contracts is None:
            from .contracts import Contracts
            self._contracts = Contracts(self)
        return self._contracts

    @property
    def quarantines(self):
        if self._quarantines is None:
            from .quarantines import Quarantines
            self._quarantines = Quarantines(self)
        return self._quarantines

    @property
    def retirements(self):
        if self._retirements is None:
            from .retirements import Retirements
            self._retirements = Retirements(self)
        return self._retirements

    @property
    def destructions(self):
        if self._destructions is None:
            from .destructions import Destructions
            self._destructions = Destructions(self)
        return self._destructions

    @property
    def connectors(self):
        if self._connectors is None:
            from .connectors import Connectors
            self._connectors = Connectors(self)
        return self._connectors

    @property
    def compliance(self):
        """The same evidence read for a compliance officer, counsel and an auditor. Reads only."""
        if self._compliance is None:
            from .compliance import Compliance
            self._compliance = Compliance(self)
        return self._compliance

    @property
    def preservation(self):
        """Legal holds across cases: counsel's matters, and the neutral block everyone else is told about."""
        if self._preservation is None:
            from .preservation import Preservation
            self._preservation = Preservation(self)
        return self._preservation

    @property
    def notify(self):
        """Who needs to know, and whether a route delivered it. Simulated: nothing is sent."""
        if self._notify is None:
            from .notify import Notify
            self._notify = Notify(self)
        return self._notify

    @property
    def examinations(self):
        """Frozen samples, exception cases and the document request list."""
        if self._examinations is None:
            from .examinations import Examinations
            self._examinations = Examinations(self)
        return self._examinations

    @property
    def obligations(self):
        """The profile, the activated example packs and which systems a person brought under them."""
        if self._obligations is None:
            from .obligations import Obligations
            self._obligations = Obligations(self)
        return self._obligations

    @property
    def clocks(self):
        """Incidents, their facts and the due times worked out from them. Nothing is submitted."""
        if self._clocks is None:
            from .clocks import Clocks
            self._clocks = Clocks(self)
        return self._clocks

    @property
    def reports(self):
        """Report previews: snapshots for a named person to review, never a filing."""
        if self._reports is None:
            from .reports import Reports
            self._reports = Reports(self)
        return self._reports

    # -- shared --

    def analysis(self, view: View) -> Analysis:
        """Evidence with what members recorded laid over it, both as of the view's moment."""
        return Analysis(view, build_decisions(self.inv.store, view.tenant.id, view.now))

    def _open(self, ctx: AuthContext, permission: str = "inventory.read") -> tuple[View, Analysis]:
        self.inv.require(ctx, permission)
        view = self.inv.view(ctx)
        return view, self.analysis(view)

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
        partial = self._partial_coverage(view)
        return Context(
            workspace=self._workspace(view), generated_at=iso(view.now),
            environments=sorted(e for e in view.tenant.environments if view.ctx.can_see(e)), sources=sources,
            coverage_complete=view.coverage.complete and not partial, unknowns=list(unknowns) + gaps + partial,
            next_actions=list(next_actions), console=console)

    # -- how much of each file is in the workspace --

    def _coverage_events(self, tenant_id: str) -> dict[tuple[str, str], dict]:
        """Per source and import: how many devices or assets the file named and how many were kept."""
        return {(e.subject, e.payload["run_id"]): e.payload
                for e in self.inv.store.events(tenant_id, "import_coverage")}

    def _latest_coverage(self, view: View) -> list[dict]:
        """For each source, the coverage of its newest import that was stored with a count."""
        newest: dict[str, dict] = {}
        for (scope_key, _), payload in self._coverage_events(view.tenant.id).items():
            held = newest.get(scope_key)
            if held is None or parse_timestamp(payload["collected_at"]) >= parse_timestamp(held["collected_at"]):
                newest[scope_key] = payload
        return [newest[key] for key in sorted(newest)]

    def _partial_coverage(self, view: View) -> list[str]:
        """A subset is never a whole-organization answer, and every response says so."""
        return [self._statement(c["measure"], c["in_file"], c["kept"], where="the latest file")
                for c in self._latest_coverage(view) if c["kept"] < c["in_file"]]

    @staticmethod
    def _statement(measure: str, in_file: int, kept: int, where: str = "this file") -> str:
        noun = NOUN[measure]
        if kept >= in_file:
            return (f"The one {noun} in {where} is in this workspace." if in_file == 1
                    else f"All {in_file} {noun}s in {where} are in this workspace.")
        rest = in_file - kept
        return (f"{kept} of the {in_file} {noun}s in {where} are in this workspace. The other {rest} "
                f"{'was' if rest == 1 else 'were'} not assessed.")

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
        tenant = view.tenant
        config = next((p for p in tenant.principals if p.key == ctx.principal), None)
        account = None if config else self.inv.store.account_by_key(ctx.principal)
        may_import = ctx.allows("inventory.import")
        formats = {f["id"]: f for f in csvio.formats()}
        sources = []
        if may_import:
            for format_id, connector in csvio.CONNECTOR.items():
                # An operator workspace gains a source the first time a file of its format is imported.
                offered = [cfg.key for cfg in tenant.scopes
                           if cfg.connector == connector and ctx.can_see(cfg.environment)]
                if not offered and not tenant.synthetic:
                    offered = [accounts.SOURCES[format_id]["key"]]
                sources += [ImportSource(source=key, format=format_id, label=formats[format_id]["label"])
                            for key in offered]
        return WorkspaceInfo(
            workspace=self._workspace(view),
            principal=PrincipalView(
                key=ctx.principal, label=config.label if config else (account.label if account else None),
                permissions=sorted(ctx.permissions),
                environments=["*"] if ctx.all_environments else sorted(ctx.environments)),
            operations=[op.name for op in OPERATIONS if op.allowed(ctx) and self.inv.plan_allows(ctx, op.feature)],
            imports=Imports(allowed=may_import, sources=sources),
            plan=self._plan(view), as_of=iso(self.inv.clock()))

    def _usage(self, view: View) -> dict[str, int]:
        tenant = view.tenant
        # A reviewer decides what someone else asked for and takes none of the plan's places.
        people = (accounts.seats_used(self.inv.store.members(tenant.id)) if not tenant.synthetic
                  else len(tenant.principals))
        return {
            "managed_devices": self._summary(view).devices_managed or 0,
            "tracked_agents": len(self._registered(view)),
            "inventory_sources": sum(1 for cfg in tenant.scopes if cfg.key in accounts.INVENTORY_KEYS),
            "technicians": people,
        }

    def _plan(self, view: View) -> PlanView:
        tenant = view.tenant
        edition, usage, limits = tenant.edition, self._usage(view), entitlements.limits(tenant.edition)
        changes = [] if tenant.synthetic else self.inv.store.events(tenant.id, "plan_set")
        history = [PlanChange(edition=e.payload["edition"], at=iso(e.at)) for e in changes]
        notices: list[str] = []
        order = list(EDITIONS)
        higher = [h for h in history if order.index(h.edition) > order.index(edition)]
        if higher:
            was = max(higher, key=lambda h: order.index(h.edition))
            notices.append(f"This workspace was on the {was.edition} plan and is now on {edition}. Nothing was "
                           "deleted: every record, warning, earlier import and export is still here.")
            groups = self._saved_group_count(tenant.id)
            if groups and not entitlements.includes(edition, "groups"):
                notices.append(f"{_plural(groups, 'saved group')} {'is' if groups == 1 else 'are'} kept and will "
                               "work again on a plan that includes groups.")
            for name, noun, verb in (("managed_devices", "device", "recorded"), ("tracked_agents", "system", "tracked")):
                if limits[name] is not None and usage[name] > limits[name]:
                    notices.append(f"{_plural(usage[name], noun)} are {verb}, above the {edition} limit of "
                                   f"{limits[name]}. They stay visible. A new import above the limit is refused, and "
                                   "a source that stops receiving imports is shown as out of date, not as clean.")
            if limits["inventory_sources"] is not None and usage["inventory_sources"] > limits["inventory_sources"]:
                notices.append(f"{usage['inventory_sources']} inventory sources are connected. On {edition} only the "
                               "first accepts new imports; the other stays visible and will show as out of date.")
            requests = sum(1 for e in self.inv.store.events(tenant.id, "request_proposed"))
            if requests and not entitlements.includes(edition, "approvals"):
                notices.append(f"{_plural(requests, 'access request')} {'is' if requests == 1 else 'are'} kept and "
                               "can be read. A new request or a decision needs a plan that includes approvals. "
                               "Nothing that was invalidated or refused is reopened, and a pending request is "
                               "still invalidated by a material change.")
        return PlanView(
            edition=edition, source="workspace_record",
            includes={feature: entitlements.includes(edition, feature) for feature in entitlements.FEATURES},
            limits=limits, usage=usage, history=history, notices=notices,
            note="The plan is read from the workspace record. Known risks, source gaps, shared users, earlier "
                 "evidence, the change comparison and exports are shown on every plan.")

    def _saved_group_count(self, tenant_id: str) -> int:
        saved: set[str] = set()
        for event in self.inv.store.events(tenant_id):
            if event.kind == "group_saved":
                saved.add(event.subject)
            elif event.kind == "group_removed":
                saved.discard(event.subject)
        return len(saved)

    # -- Today --

    def _waiting(self, view: View) -> list[Waiting]:
        keys = {view.tenant.scope_id(key): key for key in view.scope_cfg}
        waiting = []
        for gap in view.coverage.gaps:
            state = view.states[keys[gap.scope_id]] if gap.scope_id else None
            if gap.status == "stale":
                reference = parse_timestamp(state.watermark or state.last_success_at)
                days = max(0, (view.now - reference).days)      # whole days gone by, as every other age is counted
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
        latest = self._latest_coverage(view)
        cut = next((c for c in latest if c["measure"] == "devices" and c["kept"] < c["in_file"]), None)
        if devices and cut is not None:
            # One sentence for the three figures a reader would otherwise have to reconcile: how many the file
            # named, how many are here, and how many of those reported.
            rest = cut["in_file"] - cut["kept"]
            heard = (f"all {len(devices)} reported" if reporting == len(devices) else
                     f"{reporting} of them reported, and we don’t know what ran on the other {len(devices) - reporting}")
            note = (f"{cut['kept']} of the {cut['in_file']} devices in the latest file are in this workspace, and "
                    f"{heard}. The other {rest} {'was' if rest == 1 else 'were'} left out when it was imported and "
                    f"{'is' if rest == 1 else 'are'} not assessed. Unmanaged devices are not counted.")
        partial = [self._statement(c["measure"], c["in_file"], c["kept"], where="the latest file")
                   for c in latest if c["kept"] < c["in_file"] and not (devices and c is cut)]
        if partial:
            note = " ".join(([note] if note else []) + partial)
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

    # -- owners: proposed, accepted, declined --

    def _assignment(self, an: Analysis, proposal: Proposal) -> Assignment:
        person = an.people_by_ref.get(proposal.person_ref)
        choice = OwnerChoice(id=person.id if person else make_id("per", an.v.tenant.id, proposal.person_ref),
                             name=person.display_name if person else None)
        if proposal.response == "accept":
            state, note = "accepted", OWN_ACCEPTED_NOTE if proposal.own else ACCEPTED_NOTE
        elif proposal.response == "decline":
            state, note = "declined", OWN_DECLINED_NOTE if proposal.own else DECLINED_NOTE
        else:
            holds = person is not None and an.person_state(person) in ("active", "on_leave")
            state, note = ("awaiting_acceptance", AWAITING_NOTE) if holds else ("lapsed", LAPSED_NOTE)
        return Assignment(
            owner=choice, role=ROLE_WORD[proposal.role], state=state, assigned_at=iso(proposal.at),
            assigned_by=proposal.by, note=note, recorded_at=iso(proposal.responded_at),
            recorded_by=proposal.responded_by, said=proposal.said, next_review=proposal.next_review,
            own=proposal.own, question=proposal.question)

    def _assignments(self, an: Analysis, role: str = "business") -> dict[str, Assignment]:
        """The latest person proposed for a role on each asset key, and what became of the proposal."""
        proposals = an.decisions.proposals if an.decisions is not None else {}
        return {key: self._assignment(an, proposal) for (key, held), proposal in proposals.items() if held == role}

    def _review(self, an: Analysis, key: str | None) -> ReviewRecord | None:
        held = an.decisions.reviews.get(key) if an.decisions is not None and key else None
        if held is None:
            return None
        return ReviewRecord(next_review=held.next_review, recorded_at=iso(held.at), recorded_by=held.by,
                            overdue=held.next_review < an.today)

    def findings(self, an: Analysis) -> list[Finding]:
        """The five rules, with what members recorded noted on them. A proposal never closes an item:
        acceptance does. Asking for a removal or a review never closes one either: evidence or a reviewer does."""
        return self.ext("lifecycle").triaged(an, self.ext("record").decided(an, self._noted(an)))

    def _noted(self, an: Analysis) -> list[Finding]:
        findings, assigned = evaluate(an), self._assignments(an)
        routed = an.decisions.routed if an.decisions is not None else {}
        if not assigned and not routed:
            return findings
        keys = {a.id: a.key for a in an.v.agents() if a.key}
        out = []
        for finding in findings:
            key = keys.get(finding.subject.id) if finding.subject.type == "asset" else None
            if finding.rule == "material_access_change" and key in routed:
                out.append(self._routed(an, finding, routed[key]))
                continue
            held = assigned.get(key) if key else None
            if held is None or finding.rule != "owner_missing" or held.state == "accepted":
                out.append(finding)     # an accepted owner who has since left is an owner who has left
            elif held.state == "awaiting_acceptance":
                out.append(finding.model_copy(update={
                    "status": "awaiting_acceptance", "next_step": "Wait for acceptance",
                    "detail": f"{finding.detail} {held.owner.name} was recorded as the proposed owner on "
                              f"{held.assigned_at[:10]}. The item stays open until they accept."}))
            elif held.state == "declined":
                who = held.owner.name or "The proposed owner"
                out.append(finding.model_copy(update={
                    "detail": f"{finding.detail} {who} was proposed as owner on {held.assigned_at[:10]} and "
                              f"declined on {(held.recorded_at or '')[:10]}. Choose someone else."}))
            else:
                who = held.owner.name or "The proposed owner"
                out.append(finding.model_copy(update={
                    "detail": f"{finding.detail} {who} was proposed as owner on {held.assigned_at[:10]} and has "
                              "since left or is leaving. Choose someone else."}))
        return out

    @staticmethod
    def _routed(an: Analysis, finding: Finding, routed: dict) -> Finding:
        """A change someone was asked to remove or to review. A further change makes it a new decision."""
        if routed["revision"] != finding.revision:
            return finding
        on, said = routed["at"][:10], f" {routed['note']}" if routed.get("note") else ""
        if routed["decision"] == "ask_removal":
            return finding.model_copy(update={
                "status": "awaiting_removal", "next_step": "Import a fresh access export once it is removed",
                "detail": f"{finding.detail} Removal was asked for on {on}.{said} It stays open until a source "
                          "shows the access is gone."})
        person = an.people_by_ref.get(routed.get("refer_to") or "")
        who = person.display_name if person else "a reviewer"
        return finding.model_copy(update={
            "status": "referred", "next_step": "Wait for the review",
            "detail": f"{finding.detail} Referred to {who} for review on {on}.{said} It stays open until a "
                      "reviewer decides or a source shows the access is gone."})

    def _reviews_due(self, view: View, an: Analysis) -> list[ReviewDue]:
        due = []
        for agent in self._registered(view):
            review = self._review(an, agent.key)
            if review is not None and review.overdue and agent.declared_lifecycle not in ("retired", "removed"):
                due.append(ReviewDue(
                    asset=AssetName(id=agent.id, name=agent.display_name or agent.key),
                    next_review=review.next_review, recorded_at=review.recorded_at, recorded_by=review.recorded_by,
                    console=f"/#/asset/{agent.id}"))
        return sorted(due, key=lambda d: (d.next_review, d.asset.name or ""))

    def findings_list(self, ctx: AuthContext) -> Today:
        view, an = self._open(ctx)
        findings = self.findings(an)
        awaiting = [f for f in findings if f.status == "awaiting_acceptance"]
        reviewing = [f for f in findings if f.status in ("awaiting_removal", "referred")]
        findings = [f for f in findings if f.status not in ("awaiting_acceptance", "awaiting_removal", "referred")]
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
                     needs_decision=needs, baseline_review=review, awaiting_acceptance=awaiting,
                     awaiting_review=reviewing, access_requests=self.requests.notes(view, an),
                     quarantines=self.quarantines.notes(ctx, view, an),
                     retirements=self.retirements.notes(ctx, view, an),
                     destructions=(self.destructions.notes(ctx, view, an)
                                   if self.destructions.has_cases(view.tenant.id) else []),
                     source_tasks=[] if view.tenant.synthetic else self.connectors.notes(view.tenant.id),
                     reviews_due=self._reviews_due(view, an), waiting_for_evidence=self._waiting(view))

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
                add(record.occurred_at, "enrolled", f"Entered in the systems list as "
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
                    f"The place it runs ({runtime.native.id}) is missing from the source that listed it"
                    + (" (confirmed by later complete exports)." if runtime.disappearance_confirmed
                       else " (one export only; not confirmed)."), runtime.evidence[:1],
                    certainty="confirmed" if runtime.disappearance_confirmed else "potential")
            if agent.declared_lifecycle == "retired" and agent.lifecycle_since:
                late = an.activity(runtime.id, after=parse_timestamp(agent.lifecycle_since))
                if late:
                    add(late[-1].occurred_at, "activity_after_retirement",
                        f"{_plural(len(late), 'run')} tied to it after it was recorded as retired.",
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
        name = agent.display_name or agent.key or "This system"

        def as_of(evidence) -> str | None:
            times = [p.evidence[e].occurred_at for e in evidence if e in p.evidence]
            return max(times, key=parse_timestamp) if times else None

        record = self.ext("record")

        def statement(topic, text, evidence, basis, certainty, known: Known | None = None) -> Statement:
            evidence = list(dict.fromkeys(evidence))[:20]
            return Statement(topic=topic, text=text, basis=sorted(set(basis)), certainty=certainty,
                             as_of=as_of(evidence), evidence=evidence,
                             known=known or record.known_of(v, evidence, certainty))

        # What a person answered where no source says. It is said as their answer, never as a source's.
        answers = (an.decisions.contracts.get(agent.key) if an.decisions is not None and agent.key else None) or {}
        answered = (how_known("person", source="The exit plan recorded here",
                              by=self.ext("base").who(v.tenant.id, answers["by"]), at=answers["at"])
                    if answers else None)

        out = []
        if agent.declared_lifecycle == "removed":
            on = (agent.lifecycle_since or "")[:10]
            out.append(statement(
                "register", f"The systems list shows {name} as removed on {on}. That is a record of an intention, not "
                "evidence that it stopped: its triggers, access and copies are checked separately below.",
                agent.evidence[:1], ["declared"], "declared"))
        triggers = [t for run in runs for t in run.triggers]
        if triggers:
            parts = [f"{t.resource.display_name or t.resource.native.id} ({t.state or 'state not reported'})"
                     for t in triggers]
            stale = "" if all(t.current for t in triggers) else " The source for this is out of date."
            out.append(statement("schedule", f"{name} is started by {_join(parts)}.{stale}",
                                 [e for t in triggers for e in t.evidence], [b for t in triggers for b in t.basis],
                                 _worst(t.certainty for t in triggers)))
        elif answers.get("starts") in STARTED_BY:
            out.append(statement(
                "schedule", f"No connected source lists what starts {name}. {answered.by} recorded that "
                f"{STARTED_BY[answers['starts']]} starts it. That is a person's answer, not a source's.",
                [], ["declared"], "declared", answered))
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
                text += " Part of this is the last known state from a source that is out of date."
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
        # The register names the owner, unless an acceptance recorded here stands in front of it.
        held = an.decisions.accepted.get((agent.key, "business")) if an.decisions is not None and agent.key else None
        named = (how_known("person", source="An acceptance recorded here",
                           by=self.ext("base").who(v.tenant.id, held.responded_by), at=iso(held.responded_at))
                 if business.basis == "accepted" and held is not None and held.responded_by else
                 record.known_of(v, agent.evidence[:1], "declared"))
        out.append(statement("owner", text, agent.evidence[:1] + business.evidence + backup.evidence, ["declared"],
                             "declared", named))

        shared = [i for run in runs for i in run.identities if i.shared]
        if shared:
            first = shared[0]
            others = first.consumers - 1
            out.append(statement(
                "shared", f"{_plural(others, 'other automation')} use{'s' if others == 1 else ''} the same identity "
                f"({first.resource.display_name or first.resource.native.id}). Turning that identity off would "
                "affect them.", [e for i in shared for e in i.evidence], ["authorized"],
                _worst(i.certainty for i in shared)))
        elif not [i for run in runs for i in run.identities] and answers.get("runs_as"):
            account = answers["runs_as"]
            same = sorted({other.display_name or other.key for other in self._registered(v)
                           if other.id != agent.id and other.key and normalize_name(
                               (an.decisions.contracts.get(other.key) or {}).get("runs_as") or "") == normalize_name(account)})
            text = f"No connected source lists the account it runs as. {answered.by} recorded that it runs as {account}."
            text += (f" {_join(same)} {'is' if len(same) == 1 else 'are'} recorded as running as the same account, so "
                     f"switching that account off would affect {'it' if len(same) == 1 else 'them'} too."
                     if same else " No other system is recorded as running as it.")
            out.append(statement("shared", text + " That is a person's answer, not a source's.", [], ["declared"],
                                 "declared", answered))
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
        an = self.analysis(view)

        owners, usage = an.owner_slots(agent), an.usage(agent)
        runs = [RunsHere(deployment=view.deployment(d), triggers=an.triggers(d), identities=an.identities(d))
                for d in view.deployments_of(agent)[0]]
        capabilities = an.capabilities(agent)
        operations, attempts = an.has_done(agent)
        plan = an.exit_plan(agent)
        history, said = self._asset_history(an, agent), self.ext("record")
        # One scale for every row of the record: what starts it, the accounts it runs as and what it can reach.
        for row in [*capabilities, *(t for run in runs for t in run.triggers), *(i for run in runs for i in run.identities)]:
            row.known = said.known_of(view, row.evidence, row.certainty)
        mine = [f for f in self.findings(an) if f.subject.type == "asset" and f.subject.id == agent.id]

        unknowns = []
        if any(c.certainty == "unknown" for c in capabilities):
            unknowns.append("Some links are proposals from an inferring source. They are shown as unknown, not as access.")
        if any(not c.current for c in capabilities):
            unknowns.append("Some access is the last known state from a source that is out of date.")
        if not operations:
            unknowns.append("No successful run can be tied to it. That is not evidence that it does not run.")
        for run in runs:
            if run.deployment.runtime.referenced_only:
                unknowns.append(f"No connected source has listed the place it runs ({run.deployment.runtime.native.id}).")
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
                     "Activity on a shared identity with no such tie is shown as tied to no one system."),
            if_turned_off=TurnedOff(
                starts_it=[t for run in runs for t in run.triggers], shared=plan.shared,
                survivors=plan.survivors, preserve=plan.preserve,
                data_remaining=plan.data_remaining, exit_checks=plan.checks, steps=plan.steps,
                verification=plan.verification, blocked_by=plan.blocked_by, scope_limits=plan.scope_limits,
                gates=self._gates(view, plan)),
            history=history, findings=mine, actions=self._actions(ctx, agent, view.tenant.edition), questions=dict(QUESTIONS),
            assignment=self._assignments(an).get(agent.key) if agent.key else None,
            backup_assignment=self._assignments(an, "backup").get(agent.key) if agent.key else None,
            review=self._review(an, agent.key), contract=self.contracts.brief(view, an, agent),
            quarantine=self.quarantines.brief(view, an, agent) if agent.key else None,
            retirement=self.retirements.brief(view, an, agent) if agent.key else None,
            destruction=(self.destructions.brief(view, an, agent)
                         if agent.key and self.destructions.has_cases(view.tenant.id) else None),
            people=self._choices(view, an) if ctx.allows("ownership.assign") else [],
            verdict=said.verdict_of(view, an, agent),
            approval_record=said._approval(ctx, view, an, agent).model_dump(mode="json"),
            what_stops=said._purpose(ctx, view, an, agent).model_dump(mode="json"))

    def _choices(self, view: View, an: Analysis) -> list[OwnerChoice]:
        """People who can be proposed for a role: on the current roster, and neither gone nor going."""
        people = [p for p in self._visible_people(view) if an.person_state(p) in ("active", "on_leave")]
        return [OwnerChoice(id=p.id, name=p.display_name)
                for p in sorted(people, key=lambda p: (normalize_name(p.display_name), p.person_id))]

    @staticmethod
    def _actions(ctx: AuthContext, agent: Agent, edition: str) -> list[AssetAction]:
        may = ctx.allows("ownership.assign") and agent.lifecycle == "registered"
        recorded = [AssetAction(action=action, label=label, available=may,
                                status="available" if may else "not_permitted",
                                reason=reason if may else f"{reason} This sign-in cannot record it.")
                    for action, (label, reason) in _RECORDED.items()]
        can = ctx.allows("quarantine.manage") and agent.lifecycle == "registered"
        label, reason = _QUARANTINE
        quarantine = AssetAction(action="quarantine", label=label, available=can,
                                 status="available" if can else "not_permitted",
                                 reason=reason if can else f"{reason} This sign-in cannot open one.")
        ends = ctx.allows("retirement.manage") and bool(agent.key)
        label, reason = _RETIRE
        retire = AssetAction(action="retire", label=label, available=ends,
                             status="available" if ends else "not_permitted",
                             reason=reason if ends else f"{reason} This sign-in cannot open one.")
        label, reason = _DESTROY
        premium = entitlements.includes(edition, "destroy")
        plans = ctx.allows("destruction.manage") and bool(agent.key)
        destroy = AssetAction(
            action="destroy", label=label, available=plans and premium,
            status="available" if plans and premium else "plan_required" if plans else "not_permitted",
            reason=reason if plans else f"{reason} This sign-in cannot open one.")
        return [*recorded, quarantine, retire, destroy]             # always last: never the first thing offered

    def _asset_history(self, an: Analysis, agent: Agent) -> list[HistoryEntry]:
        """One system's history, newest first: what sources reported, what members decided, what its cases
        confirmed and what a person entered. Each line says which of those it is, and no two read the same."""
        v = an.v

        def source(evidence: list[str]) -> str | None:
            record = next((v.p.evidence[e] for e in evidence if e in v.p.evidence), None)
            cfg = v.scope_cfg[record.scope_key] if record is not None else None
            return (cfg.label or cfg.key) if cfg is not None else None

        history = [HistoryEntry(at=e.at, type=e.type, text=e.text, evidence=e.evidence, source=source(e.evidence))
                   for e in self._events(an, agent)]
        history += self._recorded_history(an, agent) + self.ext("record").history_lines(an, agent)
        history.sort(key=lambda h: (parse_timestamp(h.at), h.type, h.text), reverse=True)
        seen: Counter = Counter((h.at, h.text) for h in history)
        count: Counter = Counter()
        for line in history:
            if seen[(line.at, line.text)] > 1:      # the same thing stored more than once at the same moment
                count[(line.at, line.text)] += 1
                line.text = f"{line.text} (entry {count[(line.at, line.text)]} of {seen[(line.at, line.text)]})"
        return history

    def _recorded_history(self, an: Analysis, agent: Agent) -> list[HistoryEntry]:
        """What members recorded about this asset. Decisions, not evidence: none of them cites a source. Each
        names the person who recorded it, the reason they typed and when it was stored."""
        d = an.decisions
        if d is None or not agent.key:
            return []
        base, tenant = self.ext("base"), an.v.tenant.id

        def who(ref: str | None) -> str:
            person = an.people_by_ref.get(ref or "")
            return person.display_name if person else "Someone no longer on the roster"

        lines: list[HistoryEntry] = []

        def add(event, kind: str, text, reason: str | None = None) -> None:
            by = base.who(tenant, event.actor, event.actor_name)
            lines.append(HistoryEntry(
                at=iso(event.at), type=kind, text=text(by) if callable(text) else text, evidence=[], kind="decision",
                who=by, reason=reason, recorded_at=iso(event.recorded_at) if event.recorded_at else None))

        proposed: dict[str, str] = {}
        for event in d.log.get(agent.key, []):
            payload = event.payload
            if event.kind == "owner_assigned":
                role = payload.get("role", "business")
                proposed[role] = payload["person_id"]
                add(event, "owner_proposed", lambda by: f"{who(payload['person_id'])} proposed as "
                    f"{'accountable owner' if role == 'business' else 'backup owner'} by {by}.")
            elif event.kind == "owner_responded":
                role, name = payload["role"], who(proposed.get(payload["role"]))
                said = "accepted" if payload["response"] == "accept" else "declined"
                slot = "accountable owner" if role == "business" else "backup owner"
                add(event, f"owner_{said}", (lambda by: f"{name} {said} as {slot}, answering for themselves. No "
                                             "access changed.") if payload.get("own") else
                    (lambda by: f"{name} {said} as {slot}. Recorded by {by} on their behalf. No access changed."),
                    payload.get("note"))
            elif event.kind == "owner_asked":
                add(event, "owner_question", f"{who(proposed.get(payload['role']))} asked a question before "
                    "answering. The proposal stays open.", payload.get("text"))
            elif event.kind == "asset_kept":
                add(event, "kept", lambda by: f"Kept by decision of {by}. Next review {payload['next_review']}.")
            elif event.kind == "contract_recorded":
                add(event, "contract_recorded", lambda by: f"Exit plan recorded by {by} (revision "
                    f"{payload['revision']}).")
            elif event.kind == "change_routed":
                text = ("Removal of new access asked for" if payload["decision"] == "ask_removal"
                        else f"New access referred to {who(payload.get('refer_to'))} for review")
                add(event, "change_routed", lambda by: f"{text} by {by}.", payload.get("note"))
            elif event.kind == "change_approved":
                add(event, "change_approved", lambda by: f"New access accepted by {by} until {payload['until']}: "
                    f"{_join(sorted(payload.get('says', payload['paths'])))}. Nothing was granted by this; it "
                    "records a decision about access a source already listed.", payload.get("note"))
        for record in d.requests.values():
            if record.body["asset_key"] != agent.key:
                continue
            what = f"Access request ({_join(record.body['operations'])} on " \
                   f"{record.body.get('resource_name') or record.body['resource']})"
            for line in record.history:
                lines.append(HistoryEntry(at=line["at"], type=f"request_{line['type']}", evidence=[], kind="decision",
                                          text=f"{what}: {line['text']}", who=base.who(tenant, line["by"])))
        return lines

    def _asset_in_register(self, view: View, asset_id) -> Agent:
        agent = self._agent(view, asset_id)
        if agent.lifecycle != "registered" or not agent.key:
            raise InvalidRequest("Only a system on your systems list can be given an owner.")
        return agent

    def person_on_roster(self, view: View, an: Analysis, person_id) -> Person:
        """Someone who can take a role today. Missing and foreign look the same; gone or going is refused."""
        person = next((p for p in self._visible_people(view) if p.id == person_id), None) \
            if valid_id(person_id, "per") else None
        if person is None:
            raise NotFound()
        if an.person_state(person) not in ("active", "on_leave"):
            raise InvalidRequest("That person has left or is leaving. Choose someone on the current roster.")
        return person

    def future_date(self, value, name: str) -> str:
        """A date after today and within a year: nothing recorded here is open-ended."""
        today = self.inv.clock().date()
        try:
            chosen = date.fromisoformat(value) if isinstance(value, str) and len(value) == 10 else None
        except ValueError:
            chosen = None
        if chosen is None or not today < chosen <= today + timedelta(days=REVIEW_HORIZON_DAYS):
            raise InvalidRequest(f"{name} must be a date (YYYY-MM-DD) after today and within "
                                 f"{REVIEW_HORIZON_DAYS} days.")
        return chosen.isoformat()

    @staticmethod
    def typed_text(value, name: str, limit: int, *, required: bool = True) -> str | None:
        """Text a member typed: kept as data, one line, bounded, and never a credential."""
        if value is None and not required:
            return None
        text = clean_text(value, limit + 1) if isinstance(value, str) else ""
        if not text and not required:
            return None
        if not 1 <= len(text) <= limit:
            raise InvalidRequest(f'Fill in "{name.replace("_", " ")}" with 1 to {limit} characters.')
        if screen({"value": text}):
            raise InvalidRequest(f"{name} looks like it holds a credential. Describe it without the secret.")
        return text

    def owner_assign(self, ctx: AuthContext, asset_id: str, owner_id: str, role: str = "owner") -> OwnerAssignment:
        """Record a proposed owner or backup. Appended to the workspace log; nothing else changes."""
        view, an = self._open(ctx, "ownership.assign")
        if role not in OWNER_ROLE:
            raise InvalidRequest("role must be owner or backup.")
        slot = OWNER_ROLE[role]
        agent = self._agent(view, asset_id)
        person = next((p for p in self._visible_people(view) if p.id == owner_id), None) \
            if valid_id(owner_id, "per") else None
        if person is None:
            raise NotFound()
        if agent.lifecycle != "registered" or not agent.key:
            raise InvalidRequest("Only a system on your systems list can be given an owner.")
        if an.person_state(person) not in ("active", "on_leave"):
            raise InvalidRequest("That person has left or is leaving. Choose someone on the current roster.")
        other = next(s for s in an.owner_slots(agent) if s.role == ("backup" if slot == "business" else "business"))
        if slot == "backup" and other.person_id == person.id:
            raise InvalidRequest("The accountable owner cannot also be the backup. Choose someone else.")
        self.inv.store.append_event(view.tenant.id, "owner_assigned", subject=agent.key, actor=ctx.principal,
                                    at=self.inv.clock(), payload={"person_id": person.person_id, "role": slot})
        held = self._assignments(self.analysis(self.inv.view(ctx)), slot)[agent.key]
        return OwnerAssignment(asset=Subject(type="asset", id=agent.id, name=agent.display_name or agent.key),
                               **held.model_dump())

    def owner_respond(self, ctx: AuthContext, asset_id: str, role: str, response: str, note: str,
                      next_review: str | None = None) -> OwnerAssignment:
        """Record the proposed person's answer, on their behalf. Accepting moves no access.

        This build has no sign-in for an owner, so a member records the answer and says how it was confirmed.
        The record names that member. It is a statement by them, not a verification of the owner.
        """
        view, an = self._open(ctx, "ownership.assign")
        if role not in OWNER_ROLE or response not in ("accept", "decline"):
            raise InvalidRequest("role must be owner or backup, and response accept or decline.")
        slot = OWNER_ROLE[role]
        said = self.typed_text(note, "note", 300)
        review = None
        if next_review is None and self._agent(view, asset_id).declared_lifecycle == "proposed":
            pass                    # a proposed system gets its review date from its tier, when it goes live
        elif response == "accept" and slot == "business":
            review = self.future_date(next_review, "next_review")
        elif next_review is not None:
            raise InvalidRequest("next_review is recorded only when an accountable owner accepts.")
        agent = self._asset_in_register(view, asset_id)
        held = self._assignments(an, slot).get(agent.key)
        if held is None or held.state != "awaiting_acceptance":
            raise NothingProposed()
        self.inv.store.append_event(
            view.tenant.id, "owner_responded", subject=agent.key, actor=ctx.principal, at=self.inv.clock(),
            payload={"role": slot, "response": response, "note": said, **({"next_review": review} if review else {})})
        done = self._assignments(self.analysis(self.inv.view(ctx)), slot)[agent.key]
        return OwnerAssignment(asset=Subject(type="asset", id=agent.id, name=agent.display_name or agent.key),
                               **done.model_dump())

    def asset_keep(self, ctx: AuthContext, asset_id: str, next_review: str) -> KeepRecord:
        """Record that the accountable owner keeps the asset, and when it is next reviewed."""
        view, an = self._open(ctx, "ownership.assign")
        review = self.future_date(next_review, "next_review")
        agent = self._asset_in_register(view, asset_id)
        owner = an.accountable(agent)
        if owner is None:
            raise OwnerRequired()
        self.ext("lifecycle").within_tier(view, agent, review)
        self.inv.store.append_event(view.tenant.id, "asset_kept", subject=agent.key, actor=ctx.principal,
                                    at=self.inv.clock(), payload={"next_review": review})
        after = self.analysis(self.inv.view(ctx))
        return KeepRecord(asset=Subject(type="asset", id=agent.id, name=agent.display_name or agent.key),
                          owner=OwnerChoice(id=owner.person_id, name=owner.name),
                          review=self._review(after, agent.key), note=KEEP_NOTE)

    @staticmethod
    def _gates(view: View, plan: ExitPlan) -> list[Gate]:
        """What the evidence would allow, and by which checks it is blocked. ``in_plan`` says whether the
        workspace's plan includes the capability; no sentence about plans is written into a system's record."""
        reasons = [GateReason(text=c.text, status=c.status, source=c.source,
                              responsible=c.responsible or "IT generalist", as_of=c.as_of)
                   for c in plan.checks if c.status != "met"]
        status = "blocked" if reasons else "clear_in_scope"
        count = f"{_plural(len(reasons), 'check')} {'is' if len(reasons) == 1 else 'are'} open or cannot be made"
        labels = {"verified_quarantine": "Confirmed out of service (quarantine)", "destroy": "Dispose of what it leaves"}
        texts = {
            "verified_quarantine": (f"It cannot be confirmed out of service: {count}." if reasons else
                                    "Nothing in connected sources stands in the way. This build takes nothing out of service."),
            "destroy": (f"Not safe to dispose of: {count}. Missing evidence is not permission." if reasons else
                        "Nothing in connected sources stands in the way. This build disposes of nothing."),
        }
        gates = []
        for action in ("verified_quarantine", "destroy"):
            included = entitlements.includes(view.tenant.edition, action)
            gates.append(Gate(action=action, label=labels[action], status=status, available=False, in_plan=included,
                              plan_note="", text=texts[action], reasons=reasons))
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

    def _people_index(self, view: View, an: Analysis) -> tuple[list[Person], Counter, Counter]:
        people = self._visible_people(view)
        refs = {person.id: person.person_id for person in view.p.people.values()}
        owned: Counter = Counter()
        for agent in self._registered(view):
            # Counted from who holds each role today: a recorded acceptance stands in front of the register.
            for person_id in {slot.person_id for slot in an.owner_slots(agent)} - {None}:
                owned[refs[person_id]] += 1
        names = Counter(normalize_name(person.display_name) for person in people)
        return people, owned, names

    def owners_list(self, ctx: AuthContext) -> OwnersPage:
        view, an = self._open(ctx)
        people, owned, names = self._people_index(view, an)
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
            Step(kind="choose_successor", responsible="Business sponsor", verified_by="Systems list", blocked=False,
                 text=f"Choose who becomes accountable for {name} and get their acceptance before "
                      f"{person.end_date or 'the last day'}. " + (f"Already named on it: {named}." if named else
                                                                  "Nobody else is named on it.")),
            Step(kind="record_transfer", responsible="IT generalist", verified_by="Systems list", blocked=False,
                 text="Record the new owner and a deputy in the systems list."),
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
                " These sources are out of date: " + ", ".join(runtime_gaps) + "." if runtime_gaps else "")))
        steps.append(Step(
            kind="recheck", responsible="IT generalist", verified_by=None, blocked=bool(gaps),
            text="Import a fresh systems list and roster and confirm the new owner is recorded." + (
                " These sources are out of date: " + ", ".join(gaps) + "." if gaps else "")))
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
            reason = (f"The systems list already records it as {agent.declared_lifecycle}. That is a record, not "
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
                unknowns.append("No activity can be tied to it. That is not evidence that it does not run.")
            steps = [
                Step(kind="confirm_with_author", responsible="IT generalist", verified_by=None, blocked=False,
                     text=f"Ask {person.display_name}, before {person.end_date or 'the last day'}, what starts it, "
                          "which identity it uses, where it writes and who relies on it."),
                Step(kind="assign_or_retire", responsible="Business sponsor", verified_by="Systems list",
                     blocked=False, text="Name an accountable owner, or decide to retire it. Until then it stays open."),
                Step(kind="recheck", responsible="IT generalist", verified_by=None, blocked=bool(plan.blocked_by),
                     text="Import fresh exports and confirm what the answers say from each source." + (
                         " These sources are out of date: " + ", ".join(plan.blocked_by) + "."
                         if plan.blocked_by else "")),
            ]
        return ImpactAsset(asset=an.v.agent_summary(agent), roles=roles, recommended=recommended, reason=reason,
                           successor_candidates=successors, steps=steps, unknowns=unknowns)

    def _headline(self, an: Analysis, person: Person, assets: list[ImpactAsset]) -> Headline:
        if not assets:
            return Headline(asset=None, confirmed=0, total=0, responsible="IT generalist",
                            blocker=f"No system names {person.display_name} by staff reference.",
                            next_action="Nothing to do from current evidence.")
        plans = {item.asset.id: an.exit_plan(an.p.agents[item.asset.id]) for item in assets}
        # Lead with the asset that is being switched off and has the most left unresolved.
        lead = max(assets, key=lambda item: (item.recommended == "retire",
                                             sum(c.status != "met" for c in plans[item.asset.id].checks)))
        name = lead.asset.display_name or lead.asset.key or "This system"
        ref = AssetRef(id=lead.asset.id, key=lead.asset.key, display_name=lead.asset.display_name)
        step = next((s for s in lead.steps if not s.blocked), lead.steps[0])
        checks = plans[lead.asset.id].checks
        if lead.recommended != "retire":
            when = f" and leaves on {person.end_date}" if person.end_date else ""
            return Headline(asset=ref, confirmed=0, total=0, next_action=step.text, responsible=step.responsible,
                            blocker=f"{person.display_name} is tied to {_plural(len(assets), 'system')}{when}. "
                                    f"{name} needs a new accountable owner first.")
        # A check met only because no source lists anything is not a confirmation, and is not counted as one.
        met = sum(c.status == "met" and not c.nothing_known for c in checks)
        still = [c.short for c in checks if c.status == "open"]
        unknown = [c.short for c in checks if c.status == "unverified"]
        absent = [c.short for c in checks if c.nothing_known]
        blocker = f"{met} of {len(checks)} checks confirmed for {name}."
        if still:
            blocker += " Still in place: " + "; ".join(still) + "."
        if unknown:
            blocker += " Not confirmed: " + "; ".join(unknown) + "."
        if absent:
            blocker += " Nothing known, which is not the same as off: " + "; ".join(absent) + "."
        return Headline(asset=ref, confirmed=met, total=len(checks), blocker=blocker, next_action=step.text,
                        responsible=step.responsible)

    def owner_impact(self, ctx: AuthContext, owner_id: str) -> OwnerImpact:
        self.inv.require(ctx, "inventory.read")
        view = self.inv.view(ctx)
        person_id = owner_id
        if not valid_id(person_id, "per"):
            raise NotFound()
        an = self.analysis(view)
        people, owned, names = self._people_index(view, an)
        person = next((p for p in people if p.id == person_id), None)
        if person is None:
            raise NotFound()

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
                            f"{'has' if len(same_name) == 1 else 'have'} the same name. Systems are matched by staff "
                            "reference only.")
        if possible:
            unknowns.append(f"{_plural(len(possible), 'system')} name{'s' if len(possible) == 1 else ''} this "
                            "person without a staff reference. A matching name is a possibility, not ownership.")
        if reviews:
            unknowns.append("Activity on a shared identity could not be tied to one system. It is listed separately "
                            "and assigned to none.")
        actions = [self._go("open_asset", f"Open {a.asset.display_name or a.asset.key}", "asset_get",
                            f"/#/asset/{a.asset.id}", a.asset.id) for a in assets]
        signs_in = self.ext("record").signed_in_as(view, person)
        return OwnerImpact(
            context=self._context(view, f"/#/owners/{person.id}", unknowns, actions), preview=True,
            headline=self._headline(an, person, assets),
            person=self._person_view(an, person, owned, names), same_name=same_name, assets=assets,
            possible_matches=sorted(possible, key=lambda m: (m.asset.key or "", m.role)),
            shared_identities=sorted(shared.values(), key=lambda s: s.identity.native.id),
            unattributed_activity=[reviews[key] for key in sorted(reviews)],
            totals=Totals(**Counter(a.recommended for a in assets)),
            signs_in_as=signs_in.model_dump(mode="json") if signs_in is not None else None)

    # -- products --

    def _product_view(self, view: View, product: Product, finding_ids: dict[str, str], labels: dict | None = None,
                      owners: dict | None = None) -> ProductView:
        active = [i for i in product.installations if i.active and view.node_visible(i.device_id)]
        teams = Counter(i.team or NO_TEAM for i in active)
        if labels is None:
            labels = self.ext("setup").device_labels(view.tenant.id)
        if owners is None:
            owners = self.ext("setup").product_owners(view)
        devices = [DeviceInstall(
            device=view.p.nodes[i.device_id].native.id, team=i.team, version=i.version, first_seen=i.first_seen_at,
            name=labels.get(view.p.nodes[i.device_id].native.id, {}).get("name"),
            user=labels.get(view.p.nodes[i.device_id].native.id, {}).get("user"),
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
            current=view.fresh(product.scope_keys), finding_id=finding_ids.get(product.id),
            owner=owners.get(product.id))

    def _product_views(self, view: View, an: Analysis) -> list[ProductView]:
        finding_ids = {f.subject.id: f.id for f in evaluate(an) if f.subject.type == "product"}
        products = sorted(self._visible_products(view),
                          key=lambda p: (not p.ai_capable, normalize_name(p.name), p.id))
        labels, owners = self.ext("setup").device_labels(view.tenant.id), self.ext("setup").product_owners(view)
        return [self._product_view(view, product, finding_ids, labels, owners) for product in products]

    def products_list(self, ctx: AuthContext) -> ProductsPage:
        view, an = self._open(ctx)
        unknowns = ["Installed is not the same as used. No usage evidence is connected for any product.",
                    "A count from an aggregate source names no device. It is shown beside the device records and "
                    "never added to them."]
        may = ctx.allows("ownership.assign") and not view.tenant.synthetic
        return ProductsPage(context=self._context(view, "/#/inventory", unknowns),
                            products=self._product_views(view, an), can_assign_owner=may,
                            people=self._choices(view, an) if may else [])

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
        an = self.analysis(view)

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
                    "A source that is out of date cannot show that something stopped or was removed."]
        return ChangesPage(context=self._context(view, "/#/changes", unknowns), since=iso(moment), changes=changes,
                           says=self.history.changes_note(ctx, view, len(changes)))

    # -- export --

    def inventory_csv(self, ctx: AuthContext) -> str:
        view, an = self._open(ctx)
        as_of = iso(view.now)
        open_by_subject = Counter(f.subject.id for f in evaluate(an))
        rows: list[dict] = []
        for agent in view.agents():
            usage = an.usage(agent)
            scopes = {k for d in an.deployments(agent) for k in view.p.nodes[d.runtime_id].scope_keys}
            slots = {slot.role: slot.name for slot in an.owner_slots(agent)}
            rows.append({
                "record_type": "asset", "key": agent.key, "name": agent.display_name, "type": agent.asset_type,
                "approval": agent.approval, "lifecycle": agent.declared_lifecycle, "owner": slots["business"],
                "technical_owner": slots["technical"], "backup": slots["backup"], "usage_evidence": usage.label,
                "source_status": "current" if scopes and view.fresh(scopes) else "out of date",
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
                "source_status": "current" if product.current else "out of date",
                "open_findings": open_by_subject[product.id], "as_of": as_of})
        return csvio.write_csv(EXPORT_COLUMNS, rows)

    # -- import --

    def _listed_by_latest_complete_run(self, tenant_id: str, scope_key: str) -> set[str]:
        """Device identifiers the newest complete import of this source listed: what the workspace manages."""
        runs = [r for r in self.inv.store.runs(tenant_id) if r.scope_key == scope_key and r.complete]
        latest = max(runs, key=lambda r: (r.ended_at, r.run_id), default=None)
        if latest is None:
            return set()
        return {o.payload["subject"]["id"] for o in self.inv.store.observations(tenant_id)
                if o.scope_key == scope_key and o.run_id == latest.run_id and o.kind == "object_seen"}

    def _ever_listed(self, ctx: AuthContext, scope, format_id: str) -> set[str]:
        """Every device or asset this workspace has held from this source, in any import."""
        if scope is None:
            return set()
        if format_id == "device_software":
            return {o.payload["subject"]["id"] for o in self.inv.store.observations(ctx.tenant_id)
                    if o.scope_key == scope.key and o.kind == "object_seen"}
        if format_id in csvio.DECLARES:
            return {a.key for a in self._registered(self.inv.view(ctx)) if a.key}
        return set()

    @staticmethod
    def _import_note(*, complete: bool, alone: bool, baseline: bool, later: bool) -> str:
        """Where this import falls among the complete imports of its source. Arrival order decides nothing."""
        if not complete:
            return ("Recorded as an incomplete snapshot. The accepted rows count as seen; nothing is concluded from "
                    "what this file did not list.")
        if alone:
            return "First complete import for this source. Later imports are compared with it: nothing in it is reported as new."
        if later and baseline:
            return ("An import collected later is already here, so this one is placed before it. It is now the "
                    "earliest complete import for this source and is what later imports are compared with. What the newest import "
                    "established is unchanged.")
        if later:
            return ("An import collected later is already here, so this one is placed in order before it. What the "
                    "newest import established is unchanged.")
        return "Compared with the earlier complete imports of this source."

    @staticmethod
    def _import_says(status: str, counted: dict[str, int], rows: int, unread: int, covered) -> str:
        """The result in the numbers a person can check against the file they chose. A count of stored records
        is not one of them: one row of a computer list becomes more than one record."""
        things = _join([f"{n} {noun if n != 1 else ONE.get(noun, noun)}" for noun, n in counted.items()]) or "nothing"
        text = (f"This file was imported before, so nothing was added. It names {things}."
                if status == "replayed" else f"Imported {things}, from a file of {_plural(rows, 'row')}.")
        if covered is not None and covered.excluded:
            text += (f" The file names {covered.in_file} {'computers' if covered.measure == 'devices' else 'systems'}; "
                     f"{covered.excluded} "
                     f"{'was' if covered.excluded == 1 else 'were'} left out by your choice and "
                     f"{'is' if covered.excluded == 1 else 'are'} not assessed.")
        if unread:
            text += f" {_plural(unread, 'row')} could not be read and {'was' if unread == 1 else 'were'} not kept."
        return text

    @staticmethod
    def _coverage_clause(measure: str, added: int, partial: list[dict], previous: dict | None) -> str:
        """What an earlier import by choice means for this one. Rows left out were never stored, so which
        devices or assets they named is not known: a newcomer cannot be told apart from one left out earlier."""
        noun = NOUN[measure]
        if added and partial:
            last = max(partial, key=lambda c: parse_timestamp(c["collected_at"]))
            return (f" {added} {noun}{'' if added == 1 else 's'} in this import {'was' if added == 1 else 'were'} "
                    f"not in this workspace before. An earlier import of this source kept {last['kept']} of "
                    f"{last['in_file']} {noun}s by choice, so {'it is' if added == 1 else 'they are'} new to this "
                    "workspace, not necessarily new to the organization.")
        if previous is not None and previous["kept"] < previous["in_file"]:
            return (f" The import before it kept {previous['kept']} of {previous['in_file']} {noun}s by choice, so "
                    "the two are not like for like.")
        return ""

    @staticmethod
    def _subset(body: dict, key: str) -> list[str] | None:
        """The operator's explicit choice, by identifier. Nothing else selects a subset."""
        if "subset" not in body:
            return None
        subset = body["subset"]
        chosen = subset.get(key) if isinstance(subset, dict) and set(subset) == {key} else None
        if (not isinstance(chosen, list) or not 1 <= len(chosen) <= csvio.MAX_ROWS or len(set(map(str, chosen))) != len(chosen)
                or not all(isinstance(item, str) and 1 <= len(item) <= 128 for item in chosen)):
            raise InvalidRequest(f"subset must be a list of {key} named in the file, each once.")
        return chosen

    def _limit_rows(self, ctx: AuthContext, tenant, scope, format_id: str, body: dict, typed: list):
        """Apply the plan's limits to one file. Returns the rows to keep and what the file covered.

        Above a limit, nothing is stored until the operator names the subset to keep. A subset must keep every
        device the workspace already manages that is still in the file: leaving one out would make it look gone.
        """
        edition = tenant.edition
        if format_id == "device_software":
            measure, name, field = "devices", "managed_devices", "device_id"
            held = self._listed_by_latest_complete_run(tenant.id, scope.key) if scope else set()
        elif format_id in csvio.DECLARES:
            measure, name, field = "assets", "tracked_agents", "asset_key"
            held = {a.key for a in self._registered(self.inv.view(ctx)) if a.key}
        else:
            if "subset" in body:
                raise InvalidRequest("This format has no limit and takes no subset.")
            return typed, None
        in_file = list(dict.fromkeys(getattr(row, field) for row in typed))
        must_keep = [item for item in in_file if item in held]
        cap, chosen = entitlements.limit(edition, name), self._subset(body, measure)
        total = len(in_file) if measure == "devices" else len(held | set(in_file))
        if cap is None or total <= cap:
            if chosen is not None:
                raise InvalidRequest("subset is only for a file above the plan's limit.")
            return typed, (measure, len(in_file), len(in_file))
        noun = NOUN[measure]
        facts = dict(in_file=len(in_file), must_keep=must_keep,
                     already=len(held), room=max(0, cap - (len(must_keep) if measure == "devices" else len(held))))
        if chosen is None:
            if measure == "devices" and len(must_keep) > cap:
                message = (f"This workspace already holds {len(must_keep)} of these devices, from a plan without "
                           f"this limit. On the {edition} plan an import covers up to {cap}. Everything already "
                           "recorded is kept and stays visible; nothing was stored from this file.")
            elif measure == "assets" and len(held) >= cap:
                message = (f"This workspace tracks {len(held)} systems and the {edition} plan covers {cap}. They are "
                           "kept and stay visible; nothing was stored from this file.")
            else:
                message = (f"This file names {len(in_file)} {noun}s and the {edition} plan covers {cap}. Choose "
                           f"which {noun}s to keep in this workspace. Nothing has been stored.")
            raise entitlements.exceeded(edition, name, message, **facts)
        if not set(chosen) <= set(in_file):
            raise InvalidRequest(f"subset names a {noun} that is not in the file.")
        kept_total = len(chosen) if measure == "devices" else len(held | set(chosen))
        if kept_total > cap:
            raise entitlements.exceeded(edition, name, f"The chosen subset is above the {edition} limit of {cap} "
                                                       f"{noun}s. Nothing has been stored.", **facts)
        if measure == "devices" and not set(must_keep) <= set(chosen):
            raise SubsetMustKeep(details={"limit": {"name": name, "plan": edition, "limit": cap, **facts}})
        keep = set(chosen)
        return [row for row in typed if getattr(row, field) in keep], (measure, len(in_file), len(keep))

    def import_rows(self, ctx: AuthContext, body: Any) -> ImportResult:
        """Append one explicitly imported file's rows. Refused whole unless every part of the request is valid."""
        self.inv.require(ctx, "inventory.import")
        allowed, required = {"source", "format", "collected_at", "rows", "complete", "subset"}, {
            "source", "format", "collected_at", "rows"}
        if not isinstance(body, dict) or not required <= set(body) <= allowed:
            raise InvalidRequest("An import takes source, format, collected_at, rows and optionally complete and "
                                 "subset.")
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
        tenant = self.inv.view(ctx).tenant
        scope = tenant.scope(source) if isinstance(source, str) else None
        # An operator workspace gains a source with the first file of its format. Nothing is added until the
        # whole request has passed every check below.
        new_source = (scope is None and not tenant.synthetic and format_id in accounts.SOURCES
                      and accounts.SOURCES[format_id]["key"] == source)
        if not new_source and (scope is None or scope.connector != csvio.CONNECTOR[format_id]
                               or not ctx.can_see(scope.environment)):
            raise InvalidRequest("source does not accept this format.")
        if format_id in accounts.INVENTORY_FORMATS:
            cap = entitlements.limit(tenant.edition, "inventory_sources")
            connected = [cfg.key for cfg in tenant.scopes if cfg.key in accounts.INVENTORY_KEYS]
            if cap is not None and source not in connected[:cap] and len(connected) >= cap:
                self.ext("setup").note_refused(ctx, format_id, rows)
                raise entitlements.exceeded(
                    tenant.edition, "inventory_sources",
                    f"The {tenant.edition} plan keeps one inventory source per workspace, and this workspace "
                    "already has one. What it holds is kept and stays visible; nothing was stored from this file. "
                    "A note that it was turned away is kept and shown on the Workbench.",
                    used=len(connected))

        at = iso(collected)
        parsed, errors = [], []
        for number, raw in enumerate(rows, start=1):
            row, fields, reason = csvio.parse_row(format_id, raw)
            if row is None:
                errors.append((RowError(row=number, fields=fields, reason=reason), raw))
            else:
                parsed.append((row, raw))
        typed, coverage = self._limit_rows(ctx, tenant, scope, format_id, body, [row for row, _ in parsed])
        kept = {id(row) for row in typed}
        # The same file with the same choice is the same import. Rows left out by the choice are not part of it.
        stored_rows = [raw for row, raw in parsed if id(row) in kept] + [raw for _, raw in errors]
        if new_source:
            tenant = accounts.ensure_source(self.inv.store, tenant, format_id)
            scope = tenant.scope(source)
        run_id = csvio.run_identity(scope.key, format_id, at, complete,
                                    rows if len(typed) == len(parsed) else stored_rows)
        errors = [error for error, _ in errors]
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
        known_before = self._ever_listed(ctx, scope, format_id)
        coverage_before = [c for c in self._coverage_events(tenant.id).values() if c["scope"] == scope.key]
        try:
            report = import_run(self.inv.store, ctx.tenant_id, envelope, received_at=now)
        except ImportRejected as error:
            raise InvalidRequest(f"The import was refused: {error.code}.") from None
        # A new material path invalidates a request that was waiting on a decision or on being put in place.
        self.requests.after_import(ctx)
        if coverage is not None and report.status == "imported":
            measure, in_file, kept_count = coverage
            self.inv.store.append_event(tenant.id, "import_coverage", subject=scope.key, actor=ctx.principal, at=now,
                                        payload={"run_id": run_id, "scope": scope.key, "measure": measure,
                                                 "in_file": in_file, "kept": kept_count, "collected_at": at})
        if report.status == "imported":
            # What the choice left out is read from the request itself, never from what a browser says it left out.
            self.ext("setup").after_import(ctx, scope.key, format_id, run_id, typed, at,
                                           left=[row for row, _ in parsed if id(row) not in kept])
        # Gap package ``record``: who brought this file in, where the entry above does not already say.
        self.ext("record").imported(ctx, scope.key, run_id, at, coverage is None and report.status == "imported")

        complete_runs = [r for r in self.inv.store.runs(ctx.tenant_id) if r.scope_key == scope.key and r.complete]
        first = min(complete_runs, key=lambda r: (r.ended_at, r.run_id), default=None)
        mine = next((r for r in complete_runs if r.run_id == run_id), None)
        baseline = first is not None and first.run_id == run_id
        later = mine is not None and any(r.ended_at > mine.ended_at for r in complete_runs)
        note = self._import_note(complete=report.complete, alone=len(complete_runs) == 1 and mine is not None,
                                 baseline=baseline, later=later)
        view = self.inv.view(ctx)
        covered = None
        if coverage is not None:
            measure, in_file, kept_count = coverage
            covered = CoverageView(measure=measure, in_file=in_file, kept=kept_count, excluded=in_file - kept_count,
                                   statement=self._statement(measure, in_file, kept_count))
            if report.complete and report.status == "imported" and not later:
                # Only the newest import is weighed against what came before it.
                older = [c for c in coverage_before if c["run_id"] != run_id
                         and parse_timestamp(c["collected_at"]) <= collected]
                field = "device_id" if measure == "devices" else "asset_key"
                added = len({getattr(row, field) for row in typed} - known_before)
                note += self._coverage_clause(
                    measure, added, [c for c in older if c["kept"] < c["in_file"]],
                    max(older, key=lambda c: parse_timestamp(c["collected_at"]), default=None))
        counted = csvio.counted(format_id, typed)
        return ImportResult(
            counted=counted, says=self._import_says(report.status, counted, len(rows), len(errors), covered),
            status=report.status, run_id=run_id, source=view.source(scope.key), format=format_id, collected_at=at,
            rows=len(rows), accepted=report.accepted, duplicates=report.duplicates, rejected=dict(report.quarantined),
            row_errors=errors[:ROW_ERROR_LIMIT], row_errors_omitted=max(0, len(errors) - ROW_ERROR_LIMIT),
            complete=report.complete, reason_codes=list(report.reason_codes), baseline=baseline, note=note,
            coverage=covered)
