"""Quarantine before destruction: the decision model, as a simulation.

This module is a fixture store with an injected clock. It decides; it does not act.

* "Dispatch" appends a proposed handoff to a list for a named administrator. Nothing is sent.
* "Evidence" is a synthetic observation that a test or the demo supplies on behalf of a fixture
  authority. Nothing is collected.
* A certificate is a labelled sample. Nothing is destroyed and nothing real is issued.

Three things are kept apart for every case, because they answer different questions:

    operating state   active | restricted | quarantined | retired | destroyed_in_scope
    assurance         unknown | partial | verified_in_scope | stale | contradicted
    disposition       undecided | release_proposed | retention_required | destruction_pending |
                      partial_disposal | certified

A control counts as verified only from a fresh reading by the authority that governs it. A request,
an acknowledgment, an operator's word and the agent's own word never count. The product reaches this
model through ``quarantines.py``, which replays each workspace case through it. The parts about retirement
and destruction are reached by nothing yet.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone

T0 = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)      # Monday, 09:00 UTC: the fixture's start
DEPLOYMENT = "invoice-assistant/prod/v7"
TIERS = ("Free", "Essentials", "Professional", "Premium")
PROTECTIVE = frozenset({"pause", "block", "restrict", "detach", "protect", "reconcile", "check"})
QUEUE_OUTCOMES = frozenset({"completed_reconciled", "canceled", "held_for_review", "handed_to_substitute"})
CONTINUITY = frozenset({"replacement_confirmed", "discontinuation_approved"})
APPROVAL_LIFE = timedelta(days=7)
NEVER_BY_QUARANTINE = {
    "dispose": "The right to take a system out of service does not include disposing of anything.",
    "purge": "The right to take a system out of service does not include disposing of anything.",
    "delete": "The right to take a system out of service does not include disposing of anything.",
    "release": "Release is a separate, approved change. It is never part of containment.",
    "lift_hold": "Only the records authority can lift a hold.",
    "expose_content": "Containment never opens private content.",
}


def stamp(at: datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def triple(status: dict) -> tuple[str, str, str]:
    return status["operating_state"], status["assurance"], status["disposition"]


class Refused(Exception):
    """A command the model will not carry out. Every refusal is also kept in ``Simulation.denied``."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class Clock:
    def __init__(self, now: datetime):
        self._now = now

    def now(self) -> datetime:
        return self._now

    def set(self, at: datetime) -> None:
        self._now = at

    def advance(self, **delta) -> None:
        self._now += timedelta(**delta)


@dataclass(frozen=True)
class Control:
    """One required path, and the only authority whose reading can confirm it."""

    key: str
    label: str
    path: str                              # execution | access | data | continuity
    target: str                            # native identifier of the thing the control is on
    desired: str                           # the state the authority must report
    authority: str
    native_control: str                    # where an administrator makes the change
    administrator: str
    effect: str
    reversible: bool = True
    residual: timedelta = timedelta(0)     # how long old access can outlive the change
    change_source: str | None = None       # who reports the change that starts that clock
    change_result: str | None = None
    freshness: timedelta = timedelta(hours=24)
    survivor: str | None = None            # the protected workload this check is about
    trigger: bool = False                  # it starts work: a release brings these back last


@dataclass(frozen=True)
class Observation:
    source: str
    subject: str                           # a control key, the deployment, an identity or an artifact
    result: str
    occurred_at: datetime
    ingested_at: datetime
    kind: str = "state"                    # state | preventive_block | acknowledgment | unobservable |
    complete_through: datetime | None = None   # attempt_denied | action_succeeded | new_copy | possible_copy | restored
    attributed_to: str | None = None
    id: str | None = None


def obs(source: str, subject: str, result: str, at: datetime, *, kind: str = "state", ingested: datetime | None = None,
        through: datetime | None = None, attributed: str | None = None) -> Observation:
    return Observation(source, subject, result, at, ingested or at, kind, through, attributed)


@dataclass(frozen=True)
class QueueItem:
    id: str
    description: str


@dataclass(frozen=True)
class Artifact:
    key: str
    label: str
    authority: str
    disposition: str = "destroy"           # destroy | revoke_or_detach
    custodian: str | None = None
    recoverable_for: timedelta | None = None


@dataclass(frozen=True)
class Estate:
    name: str
    deployment: str
    generation: int
    shared_identity: str
    shared_identity_id: str
    configuration_reference: str
    controls: tuple[Control, ...]
    queue: tuple[QueueItem, ...]
    artifacts: tuple[Artifact, ...]
    preserved: tuple[str, ...]
    emergency_responders: frozenset[str]
    reviewers: frozenset[str]
    escalation: str
    survivor_owners: dict = field(default_factory=dict)
    unobservable: dict = field(default_factory=dict)


def invoice_assistant() -> Estate:
    """Invoice Assistant shares the Finance Automation identity with Payroll, and has one invoice in flight."""
    c = Control
    return Estate(
        name="Invoice Assistant", deployment=DEPLOYMENT, generation=7,
        shared_identity="Finance Automation", shared_identity_id="identity/finance-automation",
        configuration_reference="ref:config/invoice-assistant/v7#rev-7",
        controls=(
            c("schedule", "Scheduled workflow stopped", "execution", "sched/invoice-weekday", "paused", "scheduler",
              "Scheduler: pause the weekday invoice job", "scheduler administrator", "pause", trigger=True),
            c("launch", "Interactive launch blocked", "execution", "platform/invoice-assistant", "blocked", "platform",
              "Agent platform: block this deployment", "platform administrator", "block"),
            c("queue", "In-flight payments reconciled", "execution", "queue/invoice-approvals", "reconciled", "finance",
              "Finance system: reconcile each approved invoice at the payment authority", "finance reviewer", "reconcile"),
            c("survivor:payroll", "Shared payroll service healthy", "continuity", "workflow/payroll", "healthy", "payroll",
              "Payroll: run the standing health check", "payroll owner", "check", survivor="Payroll"),
            c("memory", "Agent memory protected", "data", "store/invoice-memory", "protected", "storage",
              "Storage: deny this deployment access and keep the contents", "storage administrator", "protect"),
            c("access", "Existing delegated access", "access", "binding/invoice-assistant@finance-automation", "contained",
              "resource", "Identity: remove this deployment's own connection to Finance Automation", "identity administrator",
              "detach", residual=timedelta(minutes=60), change_source="issuer", change_result="issuance_stopped"),
            c("local_runner", "Local runner on laptop FIN-14", "execution", "device/FIN-14/invoice-runner", "paused",
              "device-mgmt", "Device management: pause this runner only", "device administrator", "pause"),
        ),
        queue=(QueueItem("INV-2207", "Invoice approved by the agent; payment outcome unknown"),),
        artifacts=(
            Artifact("definition", "Agent definition and versions", "registry"),
            Artifact("memory", "Agent memory and transcripts", "storage"),
            Artifact("backup", "Backup copy", "archive", custodian="Backup administrator", recoverable_for=timedelta(days=19)),
            Artifact("local-copy", "Local copy on FIN-14", "endpoint"),
            Artifact("credential-material", "Dedicated credential material", "vault", disposition="revoke_or_detach"),
        ),
        preserved=("Payroll workflow", "Finance Automation identity", "Original invoices and audit history"),
        emergency_responders=frozenset({"it-lead"}),
        reviewers=frozenset({"ops-manager", "msp-reviewer"}),
        escalation="ops-manager",
        survivor_owners={"Payroll": "payroll-owner"},
    )


@dataclass
class Case:
    id: str
    reason: str
    mode: str
    requested_by: str
    requested_at: datetime
    decision_owner: str
    owner: str
    review_at: datetime
    retrospective_reviewer: str | None = None
    generation: int = 1
    previous: list = field(default_factory=list)
    scope_revision: int = 1
    approved_revision: int = 1
    controls: list = field(default_factory=list)
    control_revision: dict = field(default_factory=dict)
    tasks: dict = field(default_factory=dict)
    keys: dict = field(default_factory=dict)
    observations: list = field(default_factory=list)
    matches: dict = field(default_factory=dict)
    outcomes: dict = field(default_factory=dict)
    holds: dict = field(default_factory=dict)
    floor: datetime | None = None            # evidence older than this belongs to an earlier generation
    contradiction_open: bool = False
    causes: set = field(default_factory=set)
    release: dict | None = None
    released: bool = False
    retired: bool = False
    retired_at: datetime | None = None
    destruction: dict | None = None
    manifest_revisions: int = 0
    receipts: dict = field(default_factory=dict)
    partial_disposal: bool = False
    certified: bool = False
    restored: bool = False
    records: list = field(default_factory=list)
    escalated: set = field(default_factory=set)


class Simulation:
    """The fixture store. Edition and monitoring are its own state; no command takes them as input."""

    def __init__(self, estate: Estate, clock: Clock, edition: str = "Professional"):
        if edition not in TIERS:
            raise ValueError("Unknown synthetic edition")
        self.estate, self.clock, self.edition = estate, clock, edition
        self.handoffs: list[dict] = []       # proposed work for named administrators; never sent
        self.notices: list[dict] = []        # in-product notices; never sent
        self.denied: list[dict] = []
        self.cases: list[Case] = []
        self.monitoring_ended_at: datetime | None = None
        self._evidence = 0
        self._case_number = 1041

    # --- helpers -------------------------------------------------------------------------

    def _rank(self) -> int:
        return TIERS.index(self.edition)

    def _refuse(self, code: str, message: str, *, surface: str | None = None, actor: str | None = None):
        self.denied.append({"code": code, "message": message, "surface": surface, "actor": actor,
                            "at": stamp(self.clock.now())})
        raise Refused(code, message)

    def _handoff(self, kind: str, case: Case, subject: str, to: str, **more) -> dict:
        entry = {"kind": kind, "case": case.id, "subject": subject, "to": to, "at": stamp(self.clock.now()), **more}
        self.handoffs.append(entry)
        return entry

    def _refresh(self, case: Case, subject: str) -> None:
        self._handoff("evidence_refresh", case, subject, "read-only verifier")

    def recheck(self, case: Case, subject: str) -> None:
        """Ask for a fresh reading. A proposed read-only hand-off: nothing is collected by asking."""
        if subject not in [c.key for c in case.controls]:
            self._refuse("unknown_control", f"{subject} is not in this case's scope.")
        self._refresh(case, subject)

    def _control(self, case: Case, key: str) -> Control:
        for control in case.controls:
            if control.key == key:
                return control
        self._refuse("unknown_control", f"{key} is not in this case's scope.")

    # --- reads ---------------------------------------------------------------------------

    def preview(self) -> dict:
        """What would stop, what is kept, who else is affected, what cannot be shown yet. No action."""
        e = self.estate
        core = [c for c in e.controls if c.path in ("execution", "access")]
        waiting = [c for c in e.controls if c.residual or c.key in e.unobservable]
        return {
            "deployment": e.deployment,
            "stop_now": [{"key": c.key, "label": c.label, "target": c.target, "effect": c.effect,
                          "native_control": c.native_control, "who_can_change_it": c.administrator,
                          "reversible": c.reversible, "confirmed_by": c.authority} for c in core],
            "preserve": [e.configuration_reference, *e.preserved, "Agent memory, held in place", "Audit and decision history"],
            "other_services_affected": [{
                "name": name,
                "because": f"{e.name} and {name} both use {e.shared_identity}. Disabling this account would stop both. "
                           "Remove this deployment's own connection instead.",
            } for name in e.survivor_owners],
            "cannot_verify_yet": [{"key": c.key, "label": c.label,
                                   "why": e.unobservable.get(c.key) or "Independent access is not yet verified."}
                                  for c in waiting],
            "required_checks": [{"key": c.key, "label": c.label, "confirmed_by": c.authority} for c in e.controls],
        }

    def _control_state(self, case: Case, c: Control, now: datetime) -> dict:
        seen = [(i, o) for i, o in enumerate(case.observations) if o.subject == c.key and o.ingested_at <= now]
        own = [(i, o) for i, o in seen if o.source == c.authority and o.kind in ("state", "preventive_block", "unobservable")]
        latest = max(own, key=lambda p: (p[1].ingested_at, p[0]), default=None)
        good = [(i, o) for i, o in own if o.kind == "preventive_block" or (o.kind == "state" and o.result == c.desired)]
        bound = None
        if c.residual:
            changes = [o for _, o in seen if o.source == c.change_source and o.kind == "state" and o.result == c.change_result]
            bound = max(o.occurred_at for o in changes) + c.residual if changes else None
            good = [(i, o) for i, o in good if o.kind == "preventive_block"
                    or (bound and o.complete_through and o.complete_through >= bound)]
        current = [(i, o) for i, o in good if case.floor is None or o.ingested_at > case.floor]
        newest = max(current, key=lambda p: (p[1].ingested_at, p[0]), default=None)
        last_good = max(good, key=lambda p: (p[1].ingested_at, p[0]), default=None)
        effective = None
        if current:
            first = min(current, key=lambda p: (p[1].ingested_at, p[0]))[1]
            effective = bound if (bound and first.kind == "state") else first.occurred_at
        state, reason = "open", f"No confirmation from {c.authority} yet."
        if latest and latest[1].kind == "unobservable" and (not newest or (latest[1].ingested_at, latest[0]) > (newest[1].ingested_at, newest[0])):
            state, reason = ("stale" if good else "unknown"), latest[1].result
        elif latest and latest[1].kind == "state" and latest[1].result != c.desired and not bound_pending(c, bound, latest[1]) \
                and (not newest or (latest[1].ingested_at, latest[0]) > (newest[1].ingested_at, newest[0])):
            reason = f"{c.authority} reports {latest[1].result}"
        elif newest:
            if now - newest[1].ingested_at > c.freshness:
                state, reason = "stale", f"Last confirmed {stamp(newest[1].ingested_at)}; older than the freshness limit."
            elif self.monitoring_ended_at is not None:
                state, reason = "stale", "Monitoring ended with the plan change; no later report."
            else:
                state, reason = "verified", None
        elif good:
            state, reason = "stale", "Confirmed before this version of the list; a fresh report is needed."
        elif c.residual and bound:
            reason = (f"Existing access may remain effective until {bound.strftime('%H:%M')} UTC; "
                      f"{c.authority} evidence must cover that time.")
        elif c.residual:
            reason = f"No change reported by {c.change_source}; {c.authority} confirmation needed."
        task = "verified" if state == "verified" else case.tasks[c.key]["state"]
        return {
            "key": c.key, "label": c.label, "path": c.path, "state": state, "task": task, "reason": reason,
            "authority": c.authority, "evidence": [o.id for _, o in good],
            "verified_at": stamp(min(o.ingested_at for _, o in current)) if state == "verified" else None,
            "last_confirmed_at": stamp(last_good[1].ingested_at) if last_good else None,
            "effective": effective, "survivor": c.survivor,
            "failed": bool(latest and latest[1].kind == "state" and latest[1].result == "failed"),
        }

    def _gate(self, case: Case, now: datetime) -> tuple[bool, list[str], list[dict]]:
        """The quarantine gate. Every condition must hold; a count of passing checks is never enough."""
        states = [self._control_state(case, c, now) for c in case.controls]
        blockers = [f"{s['label']}: {s['reason']}" for s in states if s["state"] != "verified"]
        blockers += [f"Possible copy not resolved: {m['name']}" for m in case.matches.values() if m["state"] == "unresolved"]
        if not (case.owner and case.review_at and self.estate.escalation):
            blockers.append("A current owner, a check-back date and an escalation contact are required.")
        return not blockers, blockers, states

    def _contained_from(self, case: Case, states: list[dict]) -> datetime | None:
        core = [s for s in states if s["path"] in ("execution", "access")]
        if not core or any(s["state"] not in ("verified", "stale") or s["effective"] is None for s in core):
            return None
        return max([s["effective"] for s in core] + ([case.floor] if case.floor else []))

    def _residuals(self, case: Case) -> list[dict]:
        out = []
        for a in self.estate.artifacts:
            hold = case.holds.get(a.key)
            if hold:
                out.append({"type": a.key, "access": "contained", "recoverable": True, "custodian": hold["by"],
                            "review_at": stamp(hold["review_at"])})
            elif a.recoverable_for and not self._receipt_ok(case, a):
                out.append({"type": a.key, "access": "isolated", "recoverable": True, "custodian": a.custodian,
                            "next_recheck": stamp(case.retired_at + a.recoverable_for) if case.retired_at else None})
        return out

    def _disposition(self, case: Case) -> str:
        if case.certified:
            return "certified"
        if case.partial_disposal:
            return "partial_disposal"
        if case.destruction:
            return "destruction_pending"
        if case.release and case.release["state"] in ("draft", "approved"):
            return "release_proposed"
        if case.holds or (case.retired and self._residuals(case)):
            return "retention_required"
        return "undecided"

    def status(self, case: Case) -> dict:
        now = self.clock.now()
        passes, blockers, states = self._gate(case, now)
        confirmed = [s for s in states if s["state"] == "verified"]
        still = [s for s in states if s["state"] != "verified"]
        kinds = [s["state"] for s in states]
        if passes:
            assurance = "verified_in_scope"
        elif case.contradiction_open:
            assurance = "contradicted"
        elif not still:
            assurance = "partial"
        elif not any(k in ("verified", "stale") for k in kinds):
            assurance = "unknown"
        elif all(k in ("verified", "stale") for k in kinds):
            assurance = "stale"
        else:
            assurance = "partial"
        core = [s for s in states if s["path"] in ("execution", "access")]
        held = [s for s in core if s["state"] in ("verified", "stale")]
        if case.certified:
            operating = "destroyed_in_scope"
        elif case.retired:
            operating = "retired"
        elif case.released:
            operating = "active"
        else:
            operating = "quarantined" if len(held) == len(core) else "restricted" if held else "active"
        disposition = self._disposition(case)
        residuals = self._residuals(case)
        survivors = [{"name": s["survivor"], "status": "healthy" if s["state"] == "verified" else "failed" if s["failed"]
                      else "unverified"} for s in states if s["survivor"]]
        collateral = [s for s in survivors if s["status"] == "failed"]
        contained_from = self._contained_from(case, states)
        attempts, successes, history, investigate = [], [], [], []
        for o in case.observations:
            if o.ingested_at > now or o.kind not in ("attempt_denied", "action_succeeded"):
                continue
            entry = {"at": stamp(o.occurred_at), "what": o.result, "source": o.source, "evidence": o.id}
            if o.kind == "attempt_denied":
                attempts.append(entry)
                investigate.append(f"A denied attempt at {o.occurred_at.strftime('%H:%M')} UTC shows a trigger is still "
                                   "firing. Find what started it.")
            elif o.attributed_to != self.estate.deployment:
                investigate.append(f"Activity on {o.subject} at {o.occurred_at.strftime('%H:%M')} UTC: initiating workload "
                                   "unknown. It cannot be tied to this deployment.")
            elif o.id in case.causes:
                (successes if case.contradiction_open else history).append(entry)
            elif contained_from is None and o.occurred_at >= case.requested_at:
                successes.append(entry)
            else:
                history.append(entry)
        investigate += [f"Possible copy: {m['name']} (reported by {m['source']}). A name is a lead, not a match."
                        for m in case.matches.values() if m["state"] == "unresolved"]
        verified_as_of = max((s["verified_at"] for s in confirmed), default=None) if passes else None
        n, r = len(confirmed), len(states)
        if case.certified:
            headline = "Disposed of, for the items on its list · sample certificate issued"
        elif case.released:
            headline = "Released · reinstated after checks"
        elif case.retired:
            parts = ["Retired"] + ([] if passes else [f"evidence {assurance}"])
            parts += [f"{x['type'].capitalize()} {'held' if 'review_at' in x else 'retained'}" for x in residuals]
            parts += {"destruction_pending": ["Disposal pending"], "partial_disposal": ["Partial disposal"]}.get(disposition, [])
            headline = " · ".join(parts)
        elif collateral:
            headline = f"Contained with collateral impact · {collateral[0]['name']} check failed"
        elif passes:
            headline = f"Out of service · confirmed for the checks in its plan as of {verified_as_of}"
        elif assurance == "contradicted":
            headline = "Out of service, contradicted · activity after containment"
        elif assurance == "stale":
            headline = f"Out of service · evidence out of date · {n} of {r} current"
        elif assurance == "unknown":
            headline = f"Out of service asked for · 0 of {r} confirmed"
        else:
            headline = f"Partly out of service · {n} of {r} confirmed"
        unresolved = len(still) + sum(1 for m in case.matches.values() if m["state"] == "unresolved")
        verdict = self.destruction_status(case)
        if unresolved:
            why = f"{unresolved} required check{'' if unresolved == 1 else 's'} remain{'s' if unresolved == 1 else ''} unresolved."
        elif not case.retired:
            why = "Retire the agent before disposal can be planned."
        elif self._rank() < TIERS.index("Premium"):
            why = "Disposal is a Premium capability. Known residuals stay visible."
        else:
            why = "Every gate has passed." if verdict["certificate"] else "; ".join(verdict["warnings"])
        ready = bool(verdict["certificate"])
        if case.certified:
            actions = ["export_certificate", "monitor_recurrence"]
        elif case.partial_disposal:
            actions = ["recovery_decision", "export_status"]
        elif case.destruction:
            actions = ["review_manifest", "request_evidence", "cancel_destruction"]
        elif case.released:
            actions = ["monitor_first_cycle"]
        elif case.retired:
            actions = ["review_residuals", "request_release_review",
                       "preview_destruction" if self.edition == "Premium" else "see_native_options"]
        elif assurance == "contradicted":
            actions = ["investigate_activity", "request_evidence", "export_status"]
        elif not passes:
            actions = ["request_evidence", "assign_follow_up", "export_status"]
        elif disposition == "release_proposed":
            actions = ["approve_release", "extend", "request_retirement"]
        else:
            actions = ["review_dependencies", "extend", "draft_release", "request_retirement"]
        independent = [o.ingested_at for c in case.controls for o in case.observations
                       if o.subject == c.key and o.source == c.authority and o.ingested_at <= now]
        overdue = now > case.review_at and not (case.released or case.certified)
        public = ("key", "label", "path", "state", "task", "reason", "authority", "evidence", "verified_at", "last_confirmed_at")
        return {
            "case_id": case.id, "generation": case.generation, "previous_generations": list(case.previous),
            "deployment": self.estate.deployment, "mode": case.mode, "reason": case.reason, "owner": case.owner,
            "operating_state": operating, "assurance": assurance, "disposition": disposition, "headline": headline,
            "as_of": stamp(now), "verified_as_of": verified_as_of,
            "controls": {"required": r, "verified": n},
            "confirmed": [{k: s[k] for k in public} for s in confirmed],
            "still_open": [{k: s[k] for k in public} for s in still],
            "blockers": blockers, "survivors": survivors, "collateral_impact": collateral,
            "attempts_denied": attempts, "successful_actions": successes, "historical_activity": history,
            "investigate": investigate, "uncertain_matches": [m for m in case.matches.values() if m["state"] == "unresolved"],
            "plan": {"scope_revision": case.scope_revision, "approved_revision": case.approved_revision,
                     "approval": "current" if case.approved_revision == case.scope_revision else "stale"},
            "plan_snapshot": {
                "configuration_reference": self.estate.configuration_reference,
                "targets": [{"key": c.key, "native_id": c.target, "generation": self.estate.generation} for c in case.controls],
                "work_in_flight": [{"id": i.id, "note": i.description, "outcome": case.outcomes.get(i.id)} for i in self.estate.queue],
                "preserved": list(self.estate.preserved),
            },
            "review": {"due": stamp(case.review_at), "state": "overdue" if overdue else "pending",
                       "escalated_to": self.estate.escalation if overdue else None,
                       "retrospective_reviewer": case.retrospective_reviewer},
            "business_review": "complete" if (case.retired or case.released) else "pending",
            "retirement": "retired" if case.retired else "not_approved",
            "monitoring": {"active": self.monitoring_ended_at is None,
                           "last_observation_at": stamp(max(independent)) if independent else None,
                           "note": None if self.monitoring_ended_at is None else
                           "Monitoring ended with the plan change. Continuing assurance is unverified."},
            "residuals": residuals, "destruction_ready": ready, "destruction": {"available": ready, "reason": why},
            "next_actions": actions, "certificate_issued": case.certified,
            "records": [{"kind": x["kind"], "generation": x["generation"], "validity": x["validity"]} for x in case.records],
        }

    def records(self, case: Case) -> list[dict]:
        return copy.deepcopy(case.records)

    # --- opening a case, and the authority that goes with it ---------------------------------

    def request(self, *, reason: str, actor: str, mode: str = "planned", decision_owner: str | None = None,
                review_at: datetime | None = None, retrospective_reviewer: str | None = None,
                from_retirement: list[Observation] | None = None, case_id: str | None = None) -> Case:
        now = self.clock.now()
        if mode not in ("planned", "emergency"):
            raise ValueError("Unknown mode")
        if mode == "emergency":
            if actor not in self.estate.emergency_responders:
                self._refuse("not_authorized", f"{actor} is not a pre-authorized emergency responder.", actor=actor)
            if not reason or not retrospective_reviewer:
                self._refuse("incomplete_request", "An emergency case names its reason and its retrospective approver.", actor=actor)
            decision_owner, review_at = decision_owner or actor, review_at or now + timedelta(hours=1)
        elif not reason or not decision_owner:
            self._refuse("incomplete_request", "An out-of-service plan names its reason and its decision owner.", actor=actor)
        self._case_number += 1
        controls = list(self.estate.controls)
        case = Case(
            id=case_id or f"DG-{self._case_number}", reason=reason, mode=mode, requested_by=actor, requested_at=now,
            decision_owner=decision_owner, owner=decision_owner, review_at=review_at or now + timedelta(days=7),
            retrospective_reviewer=retrospective_reviewer, controls=controls,
            control_revision={c.key: 1 for c in controls}, tasks={c.key: {"state": "open_native_control"} for c in controls})
        self.cases.append(case)
        if from_retirement is not None:                 # an already retired agent: reuse evidence, restart nothing
            case.retired, case.retired_at = True, now
            self.ingest(case, *from_retirement)
            if not self._gate(case, now)[0]:
                self._refresh(case, "every required control")
        return case

    def permitted(self, case: Case, actor: str, effect: str, target: str | None = None) -> dict:
        e = self.estate
        if effect == "disable" and target == e.shared_identity_id:
            return {"allowed": False, "reason": f"{e.shared_identity} is also used by {', '.join(e.survivor_owners)}. Disabling "
                                                "it would stop both. That needs the broader incident authority."}
        if effect in NEVER_BY_QUARANTINE:
            return {"allowed": False, "reason": NEVER_BY_QUARANTINE[effect]}
        if effect not in PROTECTIVE:
            return {"allowed": False, "reason": f"{effect} is not a protective control."}
        if target is not None and target not in [c.key for c in case.controls]:
            return {"allowed": False, "reason": f"{target} is outside the frozen scope of this case."}
        if case.mode == "emergency" and actor not in e.emergency_responders:
            return {"allowed": False, "reason": f"{actor} is not a pre-authorized emergency responder."}
        return {"allowed": True, "reason": "A narrowly scoped protective control on a target in this case."}

    def review_plan(self, case: Case, by: str) -> None:
        if by != case.decision_owner:
            self._refuse("not_authorized", "Only the decision owner can approve the revised scope.", actor=by)
        case.approved_revision = case.scope_revision

    # --- control tasks: proposed work only --------------------------------------------------

    def dispatch(self, case: Case, control_key: str, key: str) -> dict:
        control = self._control(case, control_key)
        if key in case.keys:
            return dict(case.keys[key])                 # the same delivery again: the original, and nothing new
        if case.tasks[control_key]["state"] == "uncertain":
            self._refuse("reconcile_first", "The last request has an unknown outcome. Read the current state before acting.")
        if case.mode == "planned" and case.control_revision[control_key] > case.approved_revision:
            self._refuse("approval_stale", "The scope changed after the plan was approved. Approve it again.")
        verdict = self.permitted(case, case.requested_by, control.effect, control_key)
        if not verdict["allowed"]:
            self._refuse("not_permitted", verdict["reason"])
        entry = self._handoff("change_request", case, control_key, control.administrator, native_control=control.native_control,
                              desired=control.desired, reversible=control.reversible, idempotency_key=key)
        case.keys[key] = entry
        case.tasks[control_key]["state"] = "change_requested"
        return dict(entry)

    def provider_response(self, case: Case, control_key: str, outcome: str) -> None:
        self._control(case, control_key)
        case.tasks[control_key]["state"] = {"acknowledged": "provider_acknowledged", "timeout": "uncertain"}[outcome]

    def retry(self, case: Case, control_key: str, key: str) -> dict:
        control = self._control(case, control_key)
        now = self.clock.now()
        readings = [o for o in case.observations if o.subject == control_key and o.source == control.authority
                    and o.kind == "state" and o.ingested_at <= now]
        if not readings:
            self._refresh(case, control_key)
            return {"action": "reconcile", "reason": "No report from the authority yet. A read-only check is queued."}
        if max(readings, key=lambda o: o.ingested_at).result == control.desired:
            case.tasks[control_key]["state"] = "provider_acknowledged"
            return {"action": "none", "reason": "The earlier request had been applied. Nothing is sent again."}
        case.tasks[control_key]["state"] = "open_native_control"
        return {"action": "resend", "handoff": self.dispatch(case, control_key, key)}

    def ingest(self, case: Case, *observations: Observation) -> None:
        now = self.clock.now()
        for o in observations:
            self._evidence += 1
            o = replace(o, id=o.id or f"ev-{self._evidence}")
            before = self._contained_from(case, self._gate(case, now)[2])
            case.observations.append(o)
            if o.kind == "new_copy" and o.attributed_to == self.estate.deployment:
                self._add_copy(case, o.result, o.source)
            elif o.kind == "possible_copy":
                case.matches[o.id] = {"id": o.id, "name": o.result, "source": o.source, "state": "unresolved"}
            elif o.kind == "restored":
                case.restored, case.certified = True, False
                self._new_generation(case, o, "A disposed artifact is back. The earlier certificate is superseded.")
            elif o.kind == "action_succeeded" and o.attributed_to == self.estate.deployment and before and o.occurred_at > before:
                self._new_generation(case, o, "Activity tied to it after containment. The earlier verification is contradicted.")
            elif o.kind == "state" and o.result == "failed":
                survivor = next((c.survivor for c in case.controls if c.key == o.subject and c.survivor), None)
                if survivor:
                    self.notices.append({"kind": "escalation", "to": self.estate.survivor_owners[survivor], "case": case.id,
                                         "text": f"{survivor} failed its check after a control change."})
        if case.contradiction_open and self._gate(case, now)[0]:
            case.contradiction_open = False             # containment re-established on new evidence

    def _add_copy(self, case: Case, native_id: str, source: str) -> None:
        key = f"copy:{native_id}"
        if key in case.control_revision:
            return
        case.scope_revision += 1
        case.controls.append(Control(key, f"Copy found at {native_id}", "execution", native_id, "paused", source,
                                     f"{source}: pause this copy only", f"{source} administrator", "pause"))
        case.control_revision[key] = case.scope_revision
        case.tasks[key] = {"state": "open_native_control"}
        self._refresh(case, key)

    def _new_generation(self, case: Case, cause: Observation, text: str) -> None:
        for record in case.records:
            if record["validity"] == "current":
                record["validity"] = "superseded" if record["kind"] == "destruction_certificate" else "contradicted"
        case.previous.append(case.generation)
        case.generation += 1
        case.floor, case.contradiction_open = self.clock.now(), True
        case.causes.add(cause.id)
        self.notices.append({"kind": "alert", "to": case.owner, "case": case.id, "text": text})

    def resolve_match(self, case: Case, match_id: str, *, related: bool, by: str) -> None:
        match = case.matches[match_id]
        match.update(state="related" if related else "not_related", resolved_by=by)
        if related:
            self._add_copy(case, match["name"], match["source"])

    def run_due(self, case: Case) -> None:
        """What the simulated worker does on a tick: escalate and ask for readings. It never changes a control."""
        now = self.clock.now()
        if now > case.review_at and not (case.released or case.certified) and case.review_at not in case.escalated:
            case.escalated.add(case.review_at)
            self.notices.append({"kind": "escalation", "to": self.estate.escalation, "case": case.id,
                                 "text": "The check-back date has passed with no decision. Nothing was released or removed."})
        for residual in self._residuals(case):
            due = residual.get("next_recheck")
            if due and stamp(now) >= due and (residual["type"], due) not in case.escalated:
                case.escalated.add((residual["type"], due))
                self._refresh(case, residual["type"])

    # --- records ----------------------------------------------------------------------------

    def issue_verification_record(self, case: Case) -> dict | None:
        now = self.clock.now()
        passes, _, states = self._gate(case, now)
        if not passes or self._rank() < TIERS.index("Professional"):
            return None
        for record in case.records:
            if record["kind"] == "quarantine_verification" and record["generation"] == case.generation and record["validity"] == "current":
                return copy.deepcopy(record)
        record = {
            "kind": "quarantine_verification", "case_id": case.id, "generation": case.generation,
            "scope_revision": case.scope_revision, "deployment": self.estate.deployment,
            "as_of": max(s["verified_at"] for s in states),
            "claim": "The listed execution and access paths are contained within the stated scope as of this time.",
            "claims_destruction": False, "evidence": {s["key"]: list(s["evidence"]) for s in states},
            "survivors": [s["survivor"] for s in states if s["survivor"]],
            "next_review": stamp(case.review_at), "decision_owner": case.decision_owner, "validity": "current",
        }
        case.records.append(record)
        return copy.deepcopy(record)

    # --- how quarantine ends ----------------------------------------------------------------

    def set_outcome(self, case: Case, item_id: str, outcome: str, *, by: str) -> None:
        if item_id not in [i.id for i in self.estate.queue] or outcome not in QUEUE_OUTCOMES or not by:
            self._refuse("incomplete_request", "A queued item needs a known outcome and the person who decided it.", actor=by)
        case.outcomes[item_id] = {"outcome": outcome, "by": by}

    def _irreversible(self, case: Case) -> bool:
        return case.partial_disposal or any(r["result"] == "disposed" for r in case.receipts.values())

    def draft_release(self, case: Case, *, by: str, issue_resolved: bool, owner: str | None, replay: tuple[str, ...] = (),
                      replay_authorized_by: str | None = None) -> dict:
        if self._irreversible(case):
            self._refuse("irreversible_started", "Something has been disposed of. A return needs a new deployment and a new approval.")
        undecided = [i.id for i in self.estate.queue if i.id not in case.outcomes]
        if undecided:
            self._refuse("queue_undecided", f"Queued work has no recorded outcome: {', '.join(undecided)}.")
        for item in replay:
            if case.outcomes[item]["outcome"] != "held_for_review":
                self._refuse("duplicate_risk", f"{item} is already {case.outcomes[item]['outcome']}. Replaying it could repeat it.")
            if not replay_authorized_by:
                self._refuse("replay_not_authorized", f"A named person must authorize replaying {item}.")
        if not issue_resolved:
            self._refuse("issue_unresolved", "The reason for taking it out of service has not been resolved.")
        if not owner:
            self._refuse("owner_required", "A current owner must accept responsibility before release.")
        order = sorted((c for c in case.controls if c.path != "continuity"), key=lambda c: (c.trigger, c.path != "access"))
        case.release = {
            "state": "draft", "author": by, "owner": owner, "revision": self.estate.configuration_reference,
            "steps": [{"control": c.key, "native_control": c.native_control, "who": c.administrator} for c in order],
            "access": "Grant current approved rights anew; do not restore old credential material.",
            "replay": list(replay), "replay_authorized_by": replay_authorized_by,
            "rollback": "A failed check returns the case to containment, to be checked again.", "approver": None,
        }
        return copy.deepcopy(case.release)

    def approve_release(self, case: Case, *, reviewer: str) -> dict:
        if not case.release or case.release["state"] != "draft":
            self._refuse("no_request", "There is no release plan to approve.")
        if reviewer == case.release["author"] or reviewer not in self.estate.reviewers:
            self._refuse("independent_review_required", "A release is approved by an approver who did not draft it.", actor=reviewer)
        case.release.update(state="approved", approver=reviewer)
        for step in case.release["steps"]:              # schedules come back last
            self._handoff("release_step", case, step["control"], step["who"], native_control=step["native_control"])
        return copy.deepcopy(case.release)

    def complete_release(self, case: Case, *, checks: dict[str, bool]) -> dict:
        if not case.release or case.release["state"] != "approved":
            self._refuse("no_request", "There is no approved release to complete.")
        if not all(checks.get(name) for name in ("downstream", "survivors", "first_cycle")):
            case.release["state"] = "failed"
            self._refresh(case, "every required control")
            return {"outcome": "containment_review", "failed": [k for k, ok in checks.items() if not ok]}
        case.release["state"], case.released, case.owner = "complete", True, case.release["owner"]
        case.records.append({"kind": "release", "case_id": case.id, "generation": case.generation,
                             "as_of": stamp(self.clock.now()), "approved_by": case.release["approver"],
                             "revision": case.release["revision"], "replayed": case.release["replay"], "validity": "current"})
        return {"outcome": "released"}

    def extend(self, case: Case, *, reason: str, review_at: datetime, accountable: str) -> None:
        if not reason or not accountable or review_at <= self.clock.now():
            self._refuse("incomplete_request", "An extension needs a reason, a later check-back date and an accountable person.")
        case.review_at, case.decision_owner = review_at, accountable
        self._refresh(case, "controls whose evidence expires before the new check-back date")

    def transfer(self, case: Case, *, to: str, accepted: bool) -> None:
        if not accepted:
            self._refuse("acceptance_required", f"{to} has not accepted ownership.", actor=to)
        case.owner = to                                 # ownership only: nothing is reinstated

    def place_hold(self, case: Case, artifact: str, *, by: str, review_at: datetime) -> None:
        case.holds[artifact] = {"by": by, "review_at": review_at}

    def retire(self, case: Case, *, by: str, continuity: str) -> dict:
        now = self.clock.now()
        if not self._gate(case, now)[0]:
            self._refuse("quarantine_not_verified", "Retirement starts from a system confirmed out of service.", actor=by)
        if continuity not in CONTINUITY:
            self._refuse("continuity_unresolved", "Confirm the replacement or the approved discontinuation first.", actor=by)
        if [i for i in self.estate.queue if i.id not in case.outcomes]:
            self._refuse("queue_undecided", "Queued work has no recorded outcome.", actor=by)
        case.retired, case.retired_at, case.release = True, now, None
        if self._rank() >= TIERS.index("Professional"):
            case.records.append({"kind": "retirement_evidence", "case_id": case.id, "generation": case.generation,
                                 "as_of": stamp(now), "continuity": continuity, "obligations": self._residuals(case),
                                 "claims_destruction": False, "validity": "current"})
        return {"outcome": "retired", "obligations": self._residuals(case)}

    # --- the handoff to destruction (Premium; simulated) ---------------------------------------

    def _manifest(self, case: Case) -> list[dict]:
        rows = [{"key": a.key, "label": a.label, "authority": a.authority, "custodian": a.custodian,
                 "class": "hold" if a.key in case.holds else a.disposition} for a in self.estate.artifacts]
        return rows + [{"key": name, "label": name, "authority": None, "custodian": None, "class": "preserve"}
                       for name in self.estate.preserved]

    def _receipt_ok(self, case: Case, a: Artifact) -> bool:
        r = case.receipts.get(a.key)
        return bool(r and r["authority"] == a.authority and r["ref"] and r["fresh"] is True and r["result"] == "disposed")

    def _approval_ok(self, case: Case) -> bool:
        d = case.destruction
        a = d and d["approval"]
        return bool(a and a["manifest_revision"] == d["manifest_revision"] and a["expires"] >= self.clock.now()
                    and a["reviewer"] != d["requested_by"] and d["generation"] == case.generation)

    def disposition_preview(self, case: Case) -> dict:
        premium = self.edition == "Premium"
        verdict = self.destruction_status(case)
        return {
            "residuals": self._residuals(case),         # known residuals are shown on every plan
            "manifest": self._manifest(case) if premium else None,
            "ready": bool(verdict["certificate"]), "blockers": verdict["warnings"] if premium else [],
            "route": "destruction_planning" if premium else "premium_required",
            "next_actions": self.status(case)["next_actions"],
        }

    def request_destruction(self, case: Case, *, actor: str, surface: str = "console", claims: dict | None = None) -> dict:
        del claims                                      # whatever a client says about its plan is not read
        if self.edition != "Premium":
            self._refuse("premium_required", "Disposal planning is a Premium capability.", surface=surface, actor=actor)
        if not case.retired:
            self._refuse("retire_first", "Disposal cannot skip retirement.", surface=surface, actor=actor)
        if not self._gate(case, self.clock.now())[0]:
            self._refuse("checkpoint_not_verified", "The out-of-service checks are not confirmed for this version.",
                         surface=surface, actor=actor)
        case.manifest_revisions += 1
        case.destruction = {"requested_by": actor, "manifest_revision": case.manifest_revisions, "generation": case.generation,
                            "scope_revision": case.scope_revision, "approval": None, "dispatched": {}}
        return {"state": "draft", "manifest_revision": case.manifest_revisions, "manifest": self._manifest(case)}

    def approve_destruction(self, case: Case, *, reviewer: str) -> dict:
        d = case.destruction
        if not d:
            self._refuse("no_request", "There is no disposal request to decide on.", actor=reviewer)
        if reviewer == d["requested_by"] or reviewer not in self.estate.reviewers:
            self._refuse("independent_review_required", "Irreversible work needs a distinct, authorized approver.", actor=reviewer)
        now = self.clock.now()
        d["approval"] = {"reviewer": reviewer, "at": now, "expires": now + APPROVAL_LIFE,
                         "manifest_revision": d["manifest_revision"]}
        return {"reviewer": reviewer, "expires": stamp(now + APPROVAL_LIFE), "manifest_revision": d["manifest_revision"]}

    def dispose(self, case: Case, artifact: str, key: str) -> dict:
        if self.edition != "Premium":
            self._refuse("premium_required", "New irreversible steps are frozen without the Premium entitlement.")
        if not case.destruction:
            self._refuse("no_request", "There is no disposal request.")
        if not self._approval_ok(case):
            self._refuse("independent_review_required", "A current approval of this exact disposal list is required.")
        row = next((m for m in self._manifest(case) if m["key"] == artifact), None)
        if row and row["class"] == "hold":
            self._refuse("held", f"{row['label']} is under a hold. It cannot be disposed of.")
        if not row or row["class"] == "preserve":
            self._refuse("not_in_manifest", f"{artifact} is not a disposable item in this disposal list.")
        if key in case.keys:
            return dict(case.keys[key])
        entry = self._handoff("disposal_task", case, artifact, row["custodian"] or f"{row['authority']} custodian",
                              idempotency_key=key, manifest_revision=case.destruction["manifest_revision"])
        case.keys[key] = entry
        case.destruction["dispatched"][artifact] = key
        return dict(entry)

    def receipt(self, case: Case, artifact: str, *, authority: str, result: str, ref: str, fresh: bool = True) -> None:
        """Consume a synthetic receipt. Recording one decides nothing by itself."""
        case.receipts[artifact] = {"authority": authority, "result": result, "ref": ref, "fresh": fresh,
                                   "at": stamp(self.clock.now())}

    def destruction_status(self, case: Case) -> dict:
        e = self.estate
        passes, _, states = self._gate(case, self.clock.now())
        problems = []
        if not (case.retired and passes):
            problems.append("retirement or out-of-service checks not confirmed")
        problems += [f"hold: {key}" for key in case.holds]
        if any(s["survivor"] and s["state"] != "verified" for s in states):
            problems.append("shared service not verified")
        if not self._approval_ok(case):
            problems.append("independent sign-off missing")
        for a in e.artifacts:
            r = case.receipts.get(a.key)
            if not self._receipt_ok(case, a):
                problems.append(f"{a.key}: " + ("missing" if not r else r["result"] if r["result"] != "disposed" else "unverified proof of disposal"))
        if set(case.receipts) - {a.key for a in e.artifacts}:
            problems.append("unexpected target: re-scope")
        if case.restored:
            status = "SUPERSEDED_REOPENED"
        elif self.edition != "Premium":
            status = "PREMIUM_REQUIRED"
        elif problems:
            status = "BLOCKED"
        else:
            status = "SIMULATED_SCOPED_CERTIFICATE"
        d = case.destruction
        certificate = None
        if status == "SIMULATED_SCOPED_CERTIFICATE":
            certificate = {
                "label": f"SAMPLE ONLY: {e.name} v{e.generation}", "synthetic": True, "case_id": case.id,
                "generation": case.generation, "quarantine_generation": d["generation"], "scope_revision": d["scope_revision"],
                "manifest_revision": d["manifest_revision"], "scope": [a.key for a in e.artifacts],
                "preserved": list(e.preserved), "receipts": copy.deepcopy(case.receipts),
                "reviewer": d["approval"]["reviewer"], "as_of": stamp(self.clock.now()),
            }
        return {"status": status, "warnings": problems, "synthetic": True, "certificate": certificate,
                "manifest_revision": d["manifest_revision"] if d else None, "residuals": self._residuals(case)}

    def certify(self, case: Case) -> dict:
        verdict = self.destruction_status(case)
        if not verdict["certificate"]:
            self._refuse("not_certifiable", "; ".join(verdict["warnings"]) or verdict["status"])
        record = {"kind": "destruction_certificate", **verdict["certificate"], "validity": "current"}
        case.records.append(record)
        case.certified = True
        return copy.deepcopy(record)

    def cancel_destruction(self, case: Case, *, by: str) -> dict:
        d = case.destruction
        if not d:
            self._refuse("no_request", "There is no disposal request to cancel.", actor=by)
        if any(r["result"] == "disposed" for r in case.receipts.values()):
            case.partial_disposal = True                # past the point of no return: no way back by a button
            return {"outcome": "partial_disposal", "next": "recovery_decision"}
        if any(artifact not in case.receipts for artifact in d["dispatched"]):
            return {"outcome": "reconcile_first", "next": "Find out what happened to the disposal already sent."}
        case.destruction = None
        return {"outcome": "cancelled", "next": "request_release_review"}

    def change_edition(self, edition: str) -> None:
        """A plan change, made by the store. It never lifts a control and never removes a record."""
        if edition not in TIERS:
            raise ValueError("Unknown synthetic edition")
        self.edition = edition
        if self._rank() < TIERS.index("Professional") and self.monitoring_ended_at is None:
            self.monitoring_ended_at = self.clock.now()
            for case in self.cases:
                self.notices.append({"kind": "follow_up", "to": case.decision_owner, "case": case.id,
                                     "text": "Monitoring has ended. Decide who will watch the controls that remain in place."})
        elif self._rank() >= TIERS.index("Professional"):
            self.monitoring_ended_at = None


def bound_pending(control: Control, bound: datetime | None, reading: Observation) -> bool:
    """A right-looking reading that does not yet cover the old access's lifetime is "not yet", not "wrong"."""
    return bool(control.residual) and reading.result == control.desired


# --- fixture timelines: synthetic readings from the fixture authorities ------------------------


def contain(sim: Simulation, case: Case, skip: tuple[str, ...] = ()) -> None:
    """Monday morning, as the authorities report it. 09:00 pause; 09:15 issuance stops; 10:35 the resource feed covers 10:15."""
    m = lambda n: T0 + timedelta(minutes=n)  # noqa: E731
    timeline = [
        obs("scheduler", "schedule", "paused", m(0), ingested=m(5)),
        obs("platform", "launch", "blocked", m(0), ingested=m(5)),
        obs("finance", "queue", "reconciled", m(10), ingested=m(20)),
        obs("storage", "memory", "protected", m(10), ingested=m(20)),
        obs("issuer", "access", "issuance_stopped", m(15), ingested=m(16)),
        obs("device-mgmt", "local_runner", "paused", m(20), ingested=m(25)),
        obs("payroll", "survivor:payroll", "healthy", m(80), ingested=m(85)),
        obs("resource", "access", "contained", m(75), ingested=m(95), through=m(75)),
    ]
    if sim.clock.now() < m(95):
        sim.clock.set(m(95))
    sim.ingest(case, *[o for o in timeline if o.subject not in skip])


def reconfirm(sim: Simulation, case: Case, skip: tuple[str, ...] = ()) -> None:
    """Every authority reads its control again, now."""
    now = sim.clock.now()
    sim.ingest(case, *[obs(c.authority, c.key, c.desired, now, through=now) for c in case.controls if c.key not in skip])


def retirement_evidence(at: datetime) -> list[Observation]:
    """What an existing retirement record holds: readings taken at ``at`` for controls applied a month earlier."""
    then = at - timedelta(days=30)
    estate = invoice_assistant()
    return [obs("issuer", "access", "issuance_stopped", then, ingested=at)] + [
        obs(c.authority, c.key, c.desired, then, ingested=at, through=at) for c in estate.controls]


def demo() -> list[tuple[str, dict]]:
    """One departure from start to finish, then a second case that ends in a release."""
    out: list[tuple[str, dict]] = []
    clock = Clock(T0)
    sim = Simulation(invoice_assistant(), clock, edition="Premium")
    case = sim.request(reason="Departing contractor owned Invoice Assistant", actor="it-lead", decision_owner="it-lead",
                       review_at=T0 + timedelta(days=7))
    clock.set(T0 + timedelta(minutes=10))
    sim.ingest(case, obs("platform", "launch", "blocked", T0 + timedelta(minutes=5)))
    out.append(("front end paused only", sim.status(case)))
    contain(sim, case, skip=("access", "local_runner"))
    sim.ingest(case, obs("device-mgmt", "local_runner", "Device offline; last seen Tuesday", clock.now(), kind="unobservable"))
    out.append(("partial containment", sim.status(case)))
    clock.advance(hours=2)
    contain(sim, case, skip=("local_runner",))
    sim.ingest(case, obs("device-mgmt", "local_runner", "paused", clock.now()))
    out.append(("confirmed out of service", sim.status(case)))
    sim.issue_verification_record(case)
    sim.set_outcome(case, "INV-2207", "completed_reconciled", by="finance-reviewer")
    sim.retire(case, by="it-lead", continuity="replacement_confirmed")
    out.append(("retention", sim.status(case)))
    sim.request_destruction(case, actor="it-lead")
    sim.approve_destruction(case, reviewer="ops-manager")
    for a in sim.estate.artifacts:
        sim.dispose(case, a.key, key=f"d-{a.key}")
        result = "recoverable; recheck in 19 days" if a.key == "backup" else "disposed"
        sim.receipt(case, a.key, authority=a.authority, result=result, ref=f"demo/{a.authority}/007")
    out.append(("disposal hand-off", sim.status(case)))
    clock.advance(days=19)
    reconfirm(sim, case)
    sim.run_due(case)
    out.append(("day 19 recheck", sim.status(case)))
    sim.receipt(case, "backup", authority="archive", result="disposed", ref="demo/archive/019")
    sim.approve_destruction(case, reviewer="ops-manager")
    sim.certify(case)
    out.append(("sample certificate", sim.status(case)))
    clock.advance(days=30)
    sim.ingest(case, obs("archive", "backup", "restored", clock.now(), kind="restored"))
    out.append(("recurrence", sim.status(case)))

    clock = Clock(T0)
    sim = Simulation(invoice_assistant(), clock, edition="Professional")
    case = sim.request(reason="Unexpected tool connection, since explained", actor="it-lead", decision_owner="it-lead",
                       review_at=T0 + timedelta(days=3))
    contain(sim, case)
    sim.set_outcome(case, "INV-2207", "completed_reconciled", by="finance-reviewer")
    sim.draft_release(case, by="it-lead", issue_resolved=True, owner="finance-lead")
    sim.approve_release(case, reviewer="ops-manager")
    sim.complete_release(case, checks={"downstream": True, "survivors": True, "first_cycle": True})
    out.append(("controlled release", sim.status(case)))
    return out


if __name__ == "__main__":
    for stage, s in demo():
        print(f"{stage:<24} {s['operating_state']:<19} {s['assurance']:<18} {s['disposition']:<20} {s['headline']}")
