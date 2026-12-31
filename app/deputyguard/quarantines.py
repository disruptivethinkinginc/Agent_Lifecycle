"""Quarantine cases in a workspace: the decision model, reached through the product.

This is a simulation. DeputyGuard contains nothing: a case is

* a frozen list of checks, worked out from what the asset's own evidence and retirement contract show;
* proposed hand-offs for the named administrator of each check, which are recorded and never sent;
* readings a member imports from the system that governs each check;
* decisions people record: confirming the plan, what happened to work in flight, an extension, a release
  plan and its review, closing the case.

A check counts as confirmed only from a current reading by the system named for it. A request, an
acknowledgment, a flag in a request and a member's own word never count. Every case is kept as events in
the workspace's append-only log and is replayed through ``quarantine.Simulation`` each time it is read,
so the rules tested there are the rules applied here, and nothing about a case can be edited afterwards.

No timer acts. A review date that passes escalates to a named person; it releases, retires and removes
nothing. Nothing here retires or destroys anything: those are later slices.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta, timezone

from pydantic import BaseModel

from . import entitlements
from . import quarantine as model
from .authz import AuthContext
from .domain import EDITIONS, canonical_json, iso, make_id, parse_timestamp, sha256
from .exposure import STARTS
from .errors import (CaseRefused, Forbidden, InvalidRequest, KeyConflict, NotConfirmed, NotFound, NotPending,
                     SelfApproval, StaleRevision)
from .projection import Agent
from .redaction import screen
from .service import View, valid_id
from .workspace import AssetName, CaseBrief, CaseNote, Context

SIMULATION = ("Simulation. DeputyGuard changed nothing in any other system: hand-offs are proposals for the named "
              "administrator, and each check is read from what its own system reports.")
RESIDUAL_MINUTES = 60          # how long delegated access is assumed able to outlive the change: a fixture policy
FIRST_CASE = 1042
KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}")
REF = re.compile(r"C[1-9][0-9]{0,2}")
MODES = ("planned", "emergency")
TASK_STATES = ("requested", "acknowledged", "no_response")
ROW_FIELDS = {"control", "source", "kind", "result", "occurred_at", "covers_through", "until", "attributed", "item"}
ON_A_CHECK = ("state", "change", "block", "unobservable", "acknowledgment")
ABOUT_THE_CASE = ("denied", "succeeded", "copy", "possible_copy", "queued", "hold", "residual", "release_check")
NEEDS_ITEM = ("copy", "possible_copy", "queued", "hold", "residual", "release_check")
RELEASE_CHECKS = ("downstream", "first_cycle")
# What a governing system might call the state a check is waiting for.
WORDS = {
    "paused": {"paused", "disabled", "stopped", "suspended"}, "blocked": {"blocked", "denied", "not allowed"},
    "contained": {"contained", "removed", "revoked", "detached", "restricted"},
    "protected": {"protected", "access denied", "locked"}, "reconciled": {"reconciled", "nothing in flight"},
    "healthy": {"healthy", "working", "ok", "passed"}, "failed": {"failed", "broken", "not working"},
}
ROLE = {"trigger": "Scheduler", "launch": "Agent platform", "queue": "Business owner", "issuer": "Identity provider",
        "resource": "Resource owner", "credential": "Credential custodian", "data": "Storage"}
START = {"schedule": ("Its schedule stopped", "Scheduler", "Pause the schedule that starts it. Leave its definition "
                                                           "in place."),
         "event": ("The event that starts it stopped", "Event source", "Stop the event or message that starts it "
                                                                      "from reaching it."),
         "another_system": ("The calling system no longer starts it", "Calling system",
                            "Stop the calling system from starting it.")}
# How each kind of step is undone. A release plan orders these; nothing is undone by a date passing.
REVERSE = {
    "pause": "Resume it, last of all, once a release plan is approved.",
    "block": "Lift the block once a release plan is approved.",
    "restrict": "Give the access again through a new approval. Never restore old credential material.",
    "detach": "Attach it again through a new approval, with freshly issued access.",
    "protect": "Lift the denial once a release plan is approved. The contents were never touched.",
    "reconcile": "Nothing to undo. An item runs again only if a release plan names it.",
    "check": "Nothing to undo. It is a check of another service, not a change.",
}
NEXT_WORDS = {"confirm_plan": "Confirm the plan", "investigate_activity": "Investigate the activity",
              "request_evidence": "Ask for the missing reports", "assign_follow_up": "Assign a follow-up",
              "export_status": "Export status", "review_dependencies": "Check who depends on it",
              "extend": "Move the check-back date", "draft_release": "Draft a release plan",
              "approve_release": "Decide on the release plan", "monitor_first_cycle": "Watch the first cycle",
              "close": "Close the case"}
NOT_AUTHORIZED_HERE = [
    "Turning off a shared account. That needs the wider incident authority.",
    "Disposing of or deleting anything. Taking a system out of service keeps the evidence.",
    "A release without an approved release plan.",
    "Lifting a hold. Only the records authority can.",
    "Opening private content.",
]
PLAN_NOTE = ("Independent verification, survivor checks counted as evidence and an approved release record are part "
             "of the Professional plan. On this plan the reports are shown as reported and nothing is called "
             "verified. Known problems are shown on every plan.")
NOTE_ORDER = {"contradicted": 0, "collateral_impact": 1, "overdue": 2, "draft": 3, "not_verified": 4,
              "release_proposed": 5, "verified": 6}
AVAILABLE_NEXT = {"investigate_activity", "request_evidence", "assign_follow_up", "export_status",
                  "review_dependencies", "extend", "draft_release", "approve_release", "monitor_first_cycle"}
HISTORY = {
    "quarantine_requested": "Case drafted",
    "quarantine_confirmed": "Plan confirmed",
    "quarantine_task": "Hand-off recorded",
    "quarantine_readings": "Reports brought in",
    "quarantine_recheck": "Fresh reports asked for",
    "quarantine_outcome": "Work in flight decided",
    "quarantine_match": "Possible copy decided",
    "quarantine_extended": "Check-back date extended",
    "quarantine_release_drafted": "Release plan drafted",
    "quarantine_release_decided": "Release plan decided",
    "quarantine_closed": "Case closed",
    "quarantine_assigned": "Hand-off given to a named person",
}
# Checks are counted in four groups, never as one number: a count of very different things says little.
GROUPS = (("execution", "Execution"), ("access", "Access"), ("data", "Data"), ("coverage", "Coverage"))
GROUP_OF = {"execution": "execution", "access": "access", "data": "data", "continuity": "coverage"}
STOPPING = ("pause", "block", "detach", "restrict")     # steps that switch something off or take access away
NOBODY = "Workspace technician"                         # kept in a frozen scope where no source names anyone
FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,119}")
# The decision model words a lapse in monitoring by its cause. A risk record says what is known and what is not;
# why the workspace stopped reading is said once, in the plan sentence, and nowhere else.
PLAIN = (
    ("Monitoring ended with the plan change; no later report.",
     "No report has been read since monitoring stopped. What it showed then is not known to hold now."),
    ("Monitoring ended with the plan change. Continuing assurance is unverified.",
     "Monitoring has stopped, so no later report is read. Continuing assurance is unverified."),
)
HOLD_SAYS = ("A preservation hold is in force on this system. Taking it out of service is not refused because of "
             "the hold, but no step is to be started as if nothing were held: capture what the hold covers first, "
             "and ask counsel before anything is switched off or removed. A vendor may delete data when an account "
             "or a subscription is switched off.")
CHRONO = {"quarantine_requested": "decision", "quarantine_confirmed": "decision", "quarantine_task": "handoff",
          "quarantine_assigned": "handoff", "quarantine_readings": "evidence", "quarantine_recheck": "handoff"}
# Named review cadences. A template fills in a review date and how often fresh reports are asked for; it decides
# nothing, and no timer acts when a date passes.
TEMPLATES = (
    {"key": "owner_leaving", "name": "Owner leaving", "cycle": "Owner handover", "review_after_days": 7,
     "recheck_every_days": 1,
     "says": "Check back after a week, once a new owner has had time to accept it. Ask for fresh reports daily."},
    {"key": "incident", "name": "Incident containment", "cycle": "Incident check", "review_after_days": 2,
     "recheck_every_days": 1,
     "says": "Check back within two days, with the people working the incident. Ask for fresh reports daily."},
    {"key": "vendor_review", "name": "Vendor being checked", "cycle": "Vendor check", "review_after_days": 14,
     "recheck_every_days": 2,
     "says": "Check back after two weeks, when the vendor has answered. Ask for fresh reports every two days."},
    {"key": "month_end", "name": "Month-end close", "cycle": "Month-end close", "review_after_days": 35,
     "recheck_every_days": 7,
     "says": "Check back after the next month-end close has run without it. Silence before the close proves nothing."},
    {"key": "quarter_end", "name": "Quarter-end close", "cycle": "Quarter-end close", "review_after_days": 95,
     "recheck_every_days": 14,
     "says": "Check back after the next quarter-end close has run without it. Ask for fresh reports every two weeks."},
)


def next_number(store, tenant_id: str) -> str:
    """Case numbers run in one sequence across every kind of case in a workspace."""
    n = sum(1 for e in store.events(tenant_id)
            if e.kind in ("quarantine_requested", "retirement_requested", "destruction_requested"))
    return f"DG-{FIRST_CASE + n}"


def _rank(edition: str) -> int:
    return EDITIONS.index(edition)


def _same(a: str, b: str | None) -> bool:
    return b is not None and a.strip().casefold() == b.strip().casefold()


def _stamp(at: datetime) -> str:
    return model.stamp(at)


class PersonRef(BaseModel):
    id: str | None
    name: str | None


class CaseRow(BaseModel):
    id: str
    number: str
    asset: AssetName
    mode: str
    state: str                       # draft | open | released | closed
    operating_state: str
    assurance: str
    headline: str
    review_due: str | None
    review_on: str | None = None     # the review day, as the case itself prints it. One date, not two
    review_says: str | None = None
    deployment: str | None = None    # the one deployment this case covers, where it does not cover the system
    waits_on: str | None = None
    overdue: bool
    console: str


class CasesPage(BaseModel):
    context: Context
    cases: list[CaseRow]
    can_request: bool
    plan_note: str | None
    simulation: str


class Preview(BaseModel):
    context: Context
    asset: AssetName
    stop_now: list[dict]
    preserve: list[str]
    other_services_affected: list[dict]
    cannot_verify_yet: list[dict]
    required_checks: list[dict]
    not_authorized_here: list[str]
    open_case: CaseBrief | None
    can_request: bool
    plan_note: str | None
    changes_nothing: bool
    simulation: str
    hold: dict = {}                  # whether a preservation hold stands on it, and what that means for the steps


class CaseView(BaseModel):
    context: Context
    id: str
    number: str
    revision: int
    state: str                       # draft | open | released | closed
    asset: AssetName
    mode: str
    reason: str
    expected_cycle: str | None
    requested_by: str
    requested_at: str
    requested_through: str
    decision_owner: PersonRef
    owner: PersonRef | None          # who is accountable for the asset today
    retrospective_reviewer: PersonRef | None
    generation: int
    previous_generations: list[int]
    operating_state: str             # active | restricted | quarantined
    assurance: str                   # unknown | partial | verified_in_scope | stale | contradicted | not_verified
    disposition: str                 # undecided | release_proposed | retention_required
    headline: str
    summary: str                     # the count, and what still needs review, in one or two sentences
    as_of: str
    verified_as_of: str | None
    controls: dict[str, int]
    checks: list[dict]
    blockers: list[str]
    survivors: list[dict]
    collateral_impact: list[dict]
    other_services_affected: list[dict]
    preserve: list[str]
    cannot_verify_yet: list[dict]
    not_authorized_here: list[str]
    attempts_denied: list[dict]
    successful_actions: list[dict]
    historical_activity: list[dict]
    investigate: list[str]
    uncertain_matches: list[dict]
    scope: dict
    plan_snapshot: dict
    clocks: dict
    business_review: str
    monitoring: dict
    verification: dict
    work_in_flight: list[dict]
    holds: list[dict]
    residuals: list[dict]
    release: dict | None
    closure: dict | None
    records: list[dict]
    certificate_issued: bool
    destruction: dict
    next_actions: list[str]
    handoffs: list[dict]
    notices: list[dict]
    readings: list[dict]
    history: list[dict]
    can: dict[str, bool]
    offers: list[str]                # what this caller could record on the case as it stands, and nothing else
    status_report: str
    simulation: str
    review: dict = {}                # the one review date: the day, when it becomes overdue, and a sentence
    deployment: dict | None = None   # the one deployment this case covers, and which are outside it
    hold: dict = {}                  # a preservation hold on the system, and counsel's latest answer to IT
    waits_on: list[dict] = []        # who the case waits on: a named person, or a role with nobody named
    still_exposed: str = ""          # one plain sentence: what is not shown to be stopped
    answers: list[dict] = []         # the count, group by group: Execution, Access, Data, Coverage
    basis_counts: dict = {}          # of the confirmed checks, how many rest on a system's read and how many on a file
    count_says: str = ""
    asked_for: dict | None = None    # the last time fresh reports were asked for: who to ask for what
    watch: dict = {}                 # what changed since the list of checks was frozen, and what no source shows
    chronology: list[dict] = []      # what happened in order, with what is still to come


class ReadingsResult(BaseModel):
    status: str                      # imported | replayed
    accepted: int
    rejected: list[dict]
    case: CaseView


class DispositionPreview(BaseModel):
    context: Context
    id: str
    number: str
    asset: AssetName
    operating_state: str
    assurance: str
    residuals: list[dict]
    holds: list[dict]
    destruction: dict
    route: str                       # premium_required | retire_first: destruction is planned after retirement
    next_actions: list[str]
    simulation: str


@dataclass
class CaseRecord:
    id: str
    number: str
    key: str
    digest: str
    body: dict
    scope: dict
    by: str
    client: str
    at: datetime
    seq: int
    events: list = field(default_factory=list)


@dataclass
class _Pending:
    """A step about to be recorded, shaped like the stored event it will become."""

    kind: str
    payload: dict
    actor: str
    at: datetime
    seq: int = 10 ** 12


@dataclass
class _Run:
    """One case replayed through the decision model as far as a given moment."""

    record: CaseRecord
    clock: model.Clock
    edition: str
    sim: model.Simulation | None = None
    case: model.Case | None = None
    readings: list = field(default_factory=list)
    holds: dict = field(default_factory=dict)
    residuals: dict = field(default_factory=dict)
    release_checks: dict = field(default_factory=dict)
    approved_at: datetime | None = None
    closed: dict | None = None
    confirmed: list = field(default_factory=list)
    extension: dict | None = None
    release_note: dict | None = None
    retry: dict | None = None
    manual_release: bool = False
    assigned: dict = field(default_factory=dict)     # check key -> the person a hand-off was given to
    asked: dict = field(default_factory=dict)        # check key -> the last hand-off step recorded
    rechecked: dict | None = None                    # the last time fresh reports were asked for

    def tick(self, at: datetime) -> None:
        # Strictly later than the step before it, so two steps recorded in the same second keep their order.
        self.clock.set(max(self.clock.now() + timedelta(microseconds=1), at))

    def specs(self) -> list[dict]:
        """The checks in scope, in order. A copy found later is added by the model and takes the next reference."""
        frozen = self.record.scope["controls"]
        out = [{**spec, "ref": f"C{n}"} for n, spec in enumerate(frozen, start=1)]
        if self.case is not None:
            known = {spec["key"] for spec in out}
            for control in self.case.controls:
                if control.key not in known:
                    out.append({
                        "ref": f"C{len(out) + 1}", "key": control.key, "label": control.label, "path": control.path,
                        "effect": control.effect, "desired": control.desired, "authority": control.authority,
                        "change_source": None, "residual_minutes": 0, "administrator": control.administrator,
                        "native_control": control.native_control, "target": control.target, "generation": None,
                        "listed_by": control.authority, "survivor": None, "trigger": False, "reversible": True})
        return out

    def key_of(self, name) -> str | None:
        if not isinstance(name, str):
            return None
        return next((spec["key"] for spec in self.specs() if name in (spec["ref"], spec["key"])), None)


def _review_at(day: str) -> datetime:
    """A review dated to a day is overdue once that day has ended."""
    return datetime.combine(date.fromisoformat(day) + timedelta(days=1), time(0), tzinfo=timezone.utc)


class Quarantines:
    def __init__(self, workspace) -> None:
        self.ws, self.inv = workspace, workspace.inv

    # -- the scope: what would have to be stopped, kept and checked --

    def _steps(self, view: View, an, agent: Agent, deployment) -> list:
        """The steps of the exit plan, or only those of one deployment where a case covers one.

        The exit plan works its steps out deployment by deployment and does not say which is which, so a step is
        kept when what it is on can be reached from that deployment's runtime or starts it. A step with nothing
        it is on applies to the system as a whole and is kept."""
        steps = list(an.exit_plan(agent).steps)
        if deployment is None:
            return steps
        nodes = view.p.nodes
        inside = {deployment.runtime_id, *an.reach(deployment.runtime_id).nodes}
        for edge_id in view.p.in_edges.get(deployment.runtime_id, []):
            inside.add(view.p.edges[edge_id].from_id)
        native = {nodes[n].native.id for n in inside if n in nodes}
        kept, seen = [], set()
        for step in steps:
            if step.target is not None and (step.target not in native or (step.kind, step.target) in seen):
                continue
            seen.add((step.kind, step.target))
            kept.append(step)
        return kept

    def _deployment(self, view: View, an, agent: Agent, deployment_id):
        """One established deployment of this system by its identifier. Another system's looks like none."""
        found = next((d for d in an.deployments(agent) if d.id == deployment_id), None) \
            if valid_id(deployment_id, "dep") else None
        if found is None:
            raise NotFound()
        return found

    @staticmethod
    def deployment_label(view: View, deployment) -> str:
        node = view.p.nodes.get(deployment.runtime_id)
        return (node.native.id if node is not None else None) or deployment.id

    def _scope(self, view: View, an, agent: Agent, deployment=None) -> dict:
        plan = an.exit_plan(agent)
        asset = agent.display_name or agent.key or "this system"
        answers = (an.decisions.contracts.get(agent.key) if an.decisions and agent.key else None) or {}
        accountable = an.accountable(agent)
        controls: list[dict] = []
        seen: Counter = Counter()

        def add(prefix: str, target: str | None, *, label: str, path: str, effect: str, desired: str, authority: str,
                administrator: str | None, native_control: str, listed_by: str | None = None,
                change_source: str | None = None, residual: int = 0, survivor: str | None = None,
                trigger: bool = False, generation: str | None = None, blocked: bool = False) -> None:
            base = f"{prefix}:{target}" if target else prefix
            seen[base] += 1
            controls.append({
                "key": base if seen[base] == 1 else f"{base}#{seen[base]}", "label": label, "path": path,
                "effect": effect, "desired": desired, "authority": authority, "change_source": change_source,
                "residual_minutes": residual, "administrator": administrator or "Workspace technician",
                "native_control": native_control, "target": target, "generation": generation, "listed_by": listed_by,
                "survivor": survivor, "trigger": trigger, "reversible": True, "source_not_current": blocked})

        by_kind: dict[str, list] = {}
        for step in self._steps(view, an, agent, deployment):
            by_kind.setdefault(step.kind, []).append(step)

        for step in by_kind.get("disable_trigger", []):
            add("trigger", step.target, label=f"{step.name} stopped", path="execution", effect="pause",
                desired="paused", authority=step.verified_by or ROLE["trigger"], administrator=step.responsible,
                native_control=f"Pause {step.name} so that it no longer starts {asset}. Leave its definition in place.",
                listed_by=step.verified_by, trigger=True, generation=step.generation, blocked=step.blocked)
        starts = answers.get("starts")
        if not by_kind.get("disable_trigger") and starts in START:
            label, authority, how = START[starts]
            add("start", None, label=label, path="execution", effect="pause", desired="paused", authority=authority,
                administrator=None, native_control=how, trigger=True)
        for step in by_kind.get("retire_runtime", []):
            add("launch", step.target, label="New runs blocked", path="execution", effect="block", desired="blocked",
                authority=step.verified_by or ROLE["launch"], administrator=step.responsible,
                native_control=f"Block new runs of {asset} ({step.target}) and leave its definition in place.",
                listed_by=step.verified_by, generation=step.generation, blocked=step.blocked)
        add("queue", None, label="Work in flight reconciled", path="execution", effect="reconcile",
            desired="reconciled", authority=ROLE["queue"],
            administrator=(accountable.name if accountable else None) or "Its accountable owner",
            native_control="Find anything it had started and not finished, and record what happened to each item at "
                           "the system that holds the result. Nothing is retried automatically.")
        for step in by_kind.get("detach_binding", []):
            add("binding", step.target, label=f"Existing access through {step.name}", path="access", effect="detach",
                desired="contained", authority=ROLE["resource"], administrator=step.responsible,
                native_control=step.text, listed_by=step.verified_by,
                change_source=step.verified_by or ROLE["issuer"], residual=RESIDUAL_MINUTES,
                generation=step.generation, blocked=step.blocked)
        runs_as = answers.get("runs_as")
        sharing: list[Agent] = []
        if runs_as and not by_kind.get("detach_binding"):
            for key, other in sorted((an.decisions.contracts if an.decisions else {}).items()):
                if key != agent.key and _same(other.get("runs_as") or "", runs_as):
                    found = view.p.agents.get(make_id("agt", view.tenant.id, "key", key))
                    if found is not None and found.lifecycle == "registered":
                        sharing.append(found)
            also = (" " + _names(a.display_name or a.key for a in sharing) + " also "
                    + ("uses" if len(sharing) == 1 else "use") + " it.") if sharing else ""
            add("identity", None, label=f"Existing access through {runs_as}", path="access", effect="detach",
                desired="contained", authority=ROLE["resource"], administrator=None,
                native_control=f"Remove {asset}'s own use of {runs_as}. Leave the account itself in place.{also}",
                change_source=ROLE["issuer"], residual=RESIDUAL_MINUTES)
        for step in by_kind.get("revoke_credential", []):
            add("credential", step.target, label=f"Credential reference {step.name} blocked", path="access",
                effect="block", desired="blocked", authority=step.verified_by or ROLE["credential"],
                administrator=step.responsible, listed_by=step.verified_by, generation=step.generation,
                native_control=f"Block the credential reference {step.name} for this deployment with its custodian. "
                               "Never copy or record its value.", blocked=step.blocked)
        for kind in ("remove_tool_binding", "remove_access"):
            for step in by_kind.get(kind, []):
                how = "Suspend" + step.text[len("Remove"):] if step.text.startswith("Remove") else step.text
                add("access", step.target, label=f"Access to {step.name} contained", path="access", effect="restrict",
                    desired="contained", authority=step.verified_by or ROLE["resource"],
                    administrator=step.responsible, native_control=how, listed_by=step.verified_by,
                    generation=step.generation, blocked=step.blocked)
        for step in by_kind.get("decide_data", []):
            add("data", step.target, label=f"{step.name} protected", path="data", effect="protect",
                desired="protected", authority=step.verified_by or ROLE["data"], administrator=step.responsible,
                native_control=f"Deny {asset} access to {step.name} and keep its contents in place.",
                listed_by=step.verified_by, generation=step.generation, blocked=step.blocked)

        # Who else keeps working only if what this asset is bound to stays in place.
        affected: dict[str, dict] = {}
        for survivor in plan.survivors:
            name = survivor.asset.display_name or survivor.asset.key or "Another automation"
            thing = survivor.shares.display_name or survivor.shares.native.id
            affected[survivor.asset.key or name] = {
                "name": name, "asset_id": survivor.asset.id, "shares": thing,
                # The sentence from the exit plan may say "this account". Name what is shared where it does not.
                "because": survivor.text if thing in survivor.text else
                f"{survivor.text} What they share is {thing}: remove only {asset}'s own connection to it."}
        for other in sharing:
            name = other.display_name or other.key
            sentence = (f"{name} also runs as {runs_as}. Turning that account off would stop both. Remove only "
                        f"{asset}'s own use of it.")
            entry = affected.setdefault(other.key or name, {"name": name, "asset_id": other.id, "shares": runs_as,
                                                            "because": ""})
            entry["because"] = (sentence + " " + entry["because"]).strip()
        owners = {}
        for key, entry in sorted(affected.items()):
            other = view.p.agents.get(entry["asset_id"]) if entry["asset_id"] else None
            slot = an.accountable(other) if other is not None else None
            owners[entry["name"]] = slot.name if slot and slot.name else f"{entry['name']} owner"
            add("survivor", key, label=f"{entry['name']} still working", path="continuity", effect="check",
                desired="healthy", authority=f"{entry['name']} owner", administrator=owners[entry["name"]],
                native_control=f"Run {entry['name']}'s own check after each change above and say what it showed.",
                survivor=entry["name"])

        cannot = []
        for spec in controls:
            if spec["residual_minutes"]:
                cannot.append({"key": spec["key"], "label": spec["label"],
                               "why": f"Access already handed out can outlive the change. {spec['authority']} has to "
                                      "report past the time it could have run out."})
            elif spec["source_not_current"] and spec["listed_by"]:
                cannot.append({"key": spec["key"], "label": spec["label"],
                               "why": f"{spec['listed_by']} is out of date, so what it last showed may have changed."})
        if plan.blocked_by:
            cannot.append({"key": None, "label": "Other triggers, connections or grants",
                           "why": "These sources are out of date: " + ", ".join(plan.blocked_by) + "."})
        for limit in plan.scope_limits:
            cannot.append({"key": None, "label": limit, "why": "Not covered by any connected source."})
        if not by_kind.get("disable_trigger") and starts not in START and starts != "person":
            cannot.append({"key": None, "label": "What starts it",
                           "why": "No source shows a trigger and the exit plan does not say what starts it."})
        preserve = [p.text for p in plan.preserve] + [
            f"{d.resource.display_name or d.resource.native.id}: kept in place, with {asset}'s access to it denied."
            for d in plan.data_remaining] + [
            f"{asset}'s configuration and the definitions of what starts it, left in place.",
            "The record of what was decided, by whom and on what evidence."]
        for spec in controls:
            spec.pop("source_not_current")
        scope = {"revision": 1, "controls": controls, "preserve": preserve,
                 "affected": [{"name": e["name"], "because": e["because"]} for _, e in sorted(affected.items())],
                 "cannot_verify": cannot, "survivor_owners": owners,
                 "configuration_reference": f"ref:register/{agent.key or agent.id}"}
        if deployment is not None:
            others = [self.deployment_label(view, d) for d in an.deployments(agent) if d.id != deployment.id]
            scope["deployment"] = {"id": deployment.id, "label": self.deployment_label(view, deployment),
                                   "revision": deployment.revision_label, "environment": deployment.environment,
                                   "outside": sorted(others)}
        return scope

    # -- a hold on the system: what it means for the steps of a case --

    def _hold(self, view: View, asset_id: str | None) -> dict:
        """Whether a preservation hold stands on this system now, with counsel's latest answer to IT.

        Read on every plan and at every retry: nothing a plan includes or leaves out changes it. The matter
        itself is counsel's, and nothing of it is here."""
        from . import preservation

        if not asset_id or asset_id not in preservation.in_force(self.inv.store, view.tenant.id, view.now):
            return {"held": False, "reference": None, "says": None, "answer": None}
        return {"held": True, "reference": preservation.reference(view.tenant.id, asset_id), "says": HOLD_SAYS,
                "answer": self.ws.ext("cases").counsel_answer(view.tenant.id, asset_id)}

    @staticmethod
    def _hold_note(hold: dict, effect: str) -> str | None:
        """What a step that switches something off or takes access away says while a hold stands."""
        if not hold.get("held") or effect not in STOPPING:
            return None
        answer = hold.get("answer")
        if answer is None:
            return ("Hold in force. Not to be started until counsel has answered: capture what the hold covers "
                    "first, and ask before anything is switched off or removed.")
        said = {"may_proceed": "this may go ahead", "capture_first": "capture first, then this may go ahead",
                "do_not_proceed": "do not start this"}[answer["decision"]]
        return f"Hold in force. {answer['by_says']} answered on {answer['at'][:10]}: {said}. {answer['text']}"

    def _plan_note(self, view: View) -> str | None:
        return None if entitlements.includes(view.tenant.edition, "verified_quarantine") else PLAN_NOTE

    def preview(self, ctx: AuthContext, asset_id: str) -> Preview:
        """What a quarantine would stop, keep, affect and be unable to show. Nothing is recorded by asking."""
        view, an = self.ws._open(ctx)
        agent = self.ws._agent(view, asset_id)
        scope = self._scope(view, an, agent)
        hold = self._hold(view, agent.id)
        stop = [{"key": c["key"], "label": c["label"], "effect": c["effect"], "native_control": c["native_control"],
                 "who_can_change_it": c["administrator"], "reversible": True, "how_to_reverse": REVERSE[c["effect"]],
                 "confirmed_by": c["authority"], "listed_by": c["listed_by"],
                 "hold_note": self._hold_note(hold, c["effect"])}
                for c in scope["controls"] if c["path"] in ("execution", "access")]
        checks = [{"ref": f"C{n}", "key": c["key"], "label": c["label"], "confirmed_by": c["authority"]}
                  for n, c in enumerate(scope["controls"], start=1)]
        return Preview(
            context=self.ws._context(view, f"/#/quarantine/new/{agent.id}"),
            asset=AssetName(id=agent.id, name=agent.display_name or agent.key or "Unnamed system"),
            stop_now=stop, preserve=scope["preserve"], other_services_affected=scope["affected"],
            cannot_verify_yet=scope["cannot_verify"], required_checks=checks,
            not_authorized_here=list(NOT_AUTHORIZED_HERE), open_case=self.brief(view, an, agent),
            can_request=ctx.allows("quarantine.manage") and agent.lifecycle == "registered" and bool(agent.key),
            plan_note=self._plan_note(view), changes_nothing=True, simulation=SIMULATION, hold=hold)

    # -- the log, and one case replayed from it --

    def _log(self, tenant_id: str) -> tuple[dict[str, CaseRecord], list]:
        cases: dict[str, CaseRecord] = {}
        plans = []
        for event in self.inv.store.events(tenant_id):
            if event.kind == "plan_set":
                plans.append(event)
            elif event.kind == "quarantine_requested":
                p = event.payload
                cases[event.subject] = CaseRecord(
                    id=event.subject, number=p["number"], key=p["key"], digest=p["digest"], body=p["body"],
                    scope=p["scope"], by=event.actor, client=p["client"], at=event.at, seq=event.seq, events=[event])
            elif event.kind.startswith("quarantine_") and event.subject in cases:
                cases[event.subject].events.append(event)
        return cases, plans

    def _estate(self, record: CaseRecord) -> model.Estate:
        body, scope = record.body, record.scope
        controls = tuple(model.Control(
            key=c["key"], label=c["label"], path=c["path"], target=c["target"] or c["key"], desired=c["desired"],
            authority=c["authority"], native_control=c["native_control"], administrator=c["administrator"],
            effect=c["effect"], reversible=True, residual=timedelta(minutes=c["residual_minutes"]),
            change_source=c["change_source"], change_result="issuance_stopped" if c["residual_minutes"] else None,
            survivor=c["survivor"], trigger=c["trigger"]) for c in scope["controls"])
        return model.Estate(
            name=body["asset_name"], deployment=body["asset_key"], generation=1, shared_identity="",
            shared_identity_id="", configuration_reference=scope["configuration_reference"], controls=controls,
            queue=(), artifacts=(), preserved=tuple(scope["preserve"]), emergency_responders=frozenset({record.by}),
            reviewers=frozenset(), escalation=body["decision_owner_name"],
            survivor_owners=dict(scope["survivor_owners"]))

    def _apply(self, run: _Run, event) -> None:
        """Carry one recorded step into the model. Raises ``model.Refused`` where the model will not take it."""
        kind, p = event.kind, event.payload
        if kind == "quarantine_requested":
            return
        origin = {"by": event.actor, "name": getattr(event, "actor_name", None), "at": _stamp(run.clock.now()),
                  "recorded_at": getattr(event, "recorded_at", None)}
        if kind == "quarantine_assigned":
            run.assigned[p["control"]] = {**origin, "ref": p["person_ref"], "person": p["person_name"],
                                          "due_on": p.get("due_on")}
            return
        if kind == "quarantine_confirmed":
            if run.case is None:
                body = run.record.body
                run.sim = model.Simulation(self._estate(run.record), run.clock, edition=run.edition)
                run.case = run.sim.request(
                    reason=body["reason"], actor=run.record.by, mode=body["mode"],
                    decision_owner=body["decision_owner_name"], review_at=parse_timestamp(body["review_at"]),
                    retrospective_reviewer=body.get("retrospective_reviewer_name"), case_id=run.record.number)
            else:
                run.sim.review_plan(run.case, by=run.case.decision_owner)
            run.confirmed.append({"by": event.actor, "at": _stamp(run.clock.now())})
            return
        sim, case = run.sim, run.case
        if kind == "quarantine_task":
            if p["state"] == "requested":
                sim.dispatch(case, p["control"], p["key"])
            elif p["state"] == "retry":
                run.retry = sim.retry(case, p["control"], p["key"])
            else:
                sim.provider_response(case, p["control"], "acknowledged" if p["state"] == "acknowledged" else "timeout")
            run.asked[p["control"]] = {**origin, "state": p["state"]}
        elif kind == "quarantine_readings":
            collected = parse_timestamp(p["collected_at"])
            for row in p["rows"]:
                self._ingest(run, row, collected, {**origin, "file": p.get("file")})
        elif kind == "quarantine_recheck":
            for key in p["controls"]:
                sim.recheck(case, key)
            run.rechecked = {**origin, "controls": list(p["controls"])}
        elif kind == "quarantine_outcome":
            sim.set_outcome(case, p["item"], p["outcome"], by=event.actor)
        elif kind == "quarantine_match":
            if p["match"] not in case.matches or case.matches[p["match"]]["state"] != "unresolved":
                raise model.Refused("unknown_match", "That is not a possible copy waiting for an answer.")
            sim.resolve_match(case, p["match"], related=p["related"], by=event.actor)
        elif kind == "quarantine_extended":
            sim.extend(case, reason=p["reason"], review_at=parse_timestamp(p["review_at"]),
                       accountable=p["accountable_name"])
            sim.estate = replace(sim.estate, escalation=p["accountable_name"])
            run.extension = dict(p)
        elif kind == "quarantine_release_drafted":
            sim.draft_release(case, by=event.actor, issue_resolved=True, owner=p["owner_name"],
                              replay=tuple(p["replay"]), replay_authorized_by=event.actor if p["replay"] else None)
            run.approved_at, run.release_note = None, {"resolution": p["resolution"], "owner_ref": p["owner_ref"]}
        elif kind == "quarantine_release_decided":
            if not case.release or case.release["state"] != "draft":
                raise model.Refused("no_request", "There is no release plan waiting for a decision.")
            if p["decision"] == "approve":
                sim.estate = replace(sim.estate, reviewers=sim.estate.reviewers | {event.actor})
                sim.approve_release(case, reviewer=event.actor)
                run.approved_at = run.clock.now()
            else:
                case.release.update(state="rejected", approver=None, rejected_by=event.actor, note=p.get("note"))
        elif kind == "quarantine_closed":
            run.closed = {"at": _stamp(run.clock.now()), "by": event.actor, "note": p["note"],
                          "handover": {"id": None, "name": p["handover_name"], "ref": p["handover_ref"]}}

    def _ingest(self, run: _Run, row: dict, collected: datetime, origin: dict | None = None) -> None:
        sim, case = run.sim, run.case
        kind, source, rid = row["kind"], row["source"], row["id"]
        occurred = parse_timestamp(row["occurred_at"])
        through = parse_timestamp(row["covers_through"]) if row.get("covers_through") else None
        deployment = sim.estate.deployment
        attributed = deployment if row.get("attributed") == "yes" else None
        entry = {**row, "collected_at": _stamp(collected), "counted": True, "why": None, "_origin": origin or {}}
        if kind in ON_A_CHECK:
            control = next(c for c in case.controls if c.key == row["control"])
            governing = control.change_source if kind == "change" else control.authority
            if _same(source, governing):
                source = governing
            else:
                entry.update(counted=False, why=f"{row['source']} does not govern this check. It is confirmed by "
                                                f"{control.authority}.")
            if kind == "acknowledgment":
                entry.update(counted=False, why="An acknowledgment says a request was received. It is not a report "
                                                "of the result.")
            sim_kind = {"block": "preventive_block", "unobservable": "unobservable",
                        "acknowledgment": "acknowledgment"}.get(kind, "state")
            result = "issuance_stopped" if kind == "change" else row["result"]
            sim.ingest(case, model.Observation(source, control.key, result, occurred, collected, sim_kind, through,
                                               None, rid))
        elif kind in ("denied", "succeeded"):
            sim.ingest(case, model.Observation(
                source, row.get("control") or deployment, row["result"], occurred, collected,
                "attempt_denied" if kind == "denied" else "action_succeeded", None, attributed, rid))
        elif kind in ("copy", "possible_copy"):
            certain = kind == "copy" and attributed is not None
            sim.ingest(case, model.Observation(source, deployment, row["item"], occurred, collected,
                                               "new_copy" if certain else "possible_copy", None, attributed, rid))
        elif kind == "queued":
            if row["item"] not in [i.id for i in sim.estate.queue]:
                sim.estate = replace(sim.estate, queue=(*sim.estate.queue, model.QueueItem(row["item"], row["result"])))
        elif kind == "hold":
            run.holds[row["item"]] = {"item": row["item"], "custodian": source, "review_on": row.get("until"),
                                      "note": row["result"]}
            sim.place_hold(case, row["item"], by=source,
                           review_at=_review_at(row["until"]) if row.get("until") else collected)
        elif kind == "residual":
            run.residuals[row["item"]] = {"item": row["item"], "custodian": source, "recoverable": True,
                                          "state": row["result"], "next_recheck": row.get("until")}
        elif kind == "release_check":
            run.release_checks.setdefault(row["item"], []).append((collected, row["result"]))
        run.readings.append(entry)

    def _release_checks(self, run: _Run) -> dict[str, bool | None]:
        """Whether each check after a release was approved has been shown to pass, by readings taken since."""
        case, since = run.case, run.approved_at
        out: dict[str, bool | None] = {}
        for name in RELEASE_CHECKS:
            seen = [(at, result) for at, result in run.release_checks.get(name, []) if at > since]
            out[name] = (max(seen)[1] == "passed") if seen else None
        states = []
        for control in (c for c in case.controls if c.survivor):
            later = [o for o in case.observations if o.subject == control.key and o.source == control.authority
                     and o.kind == "state" and o.ingested_at > since]
            states.append(max(later, key=lambda o: o.ingested_at).result == control.desired if later else None)
        out["survivors"] = False if False in states else None if None in states else True
        return out

    def _settle(self, run: _Run) -> None:
        """After each step: complete a release whose checks are in, and issue what the plan and the evidence allow."""
        sim, case = run.sim, run.case
        if case is None or run.closed:
            return
        independent = _rank(sim.edition) >= _rank("Professional")
        if case.release and case.release["state"] == "approved" and run.approved_at is not None:
            checks = self._release_checks(run)
            if any(v is False for v in checks.values()) or all(v is True for v in checks.values()):
                done = sim.complete_release(case, checks={k: bool(v) for k, v in checks.items()})
                if done["outcome"] == "released" and not independent:
                    case.records[:] = [r for r in case.records if r["kind"] != "release"]
                    run.manual_release = True
        if independent and not case.released:
            sim.issue_verification_record(case)

    def _replay(self, view: View, record: CaseRecord, plans: list, now: datetime, pending=None) -> _Run:
        before = [e for e in plans if e.seq < record.seq]
        edition = before[-1].payload["edition"] if before else view.tenant.edition
        if not plans:
            edition = view.tenant.edition
        run = _Run(record=record, clock=model.Clock(record.at), edition=edition)
        timeline = sorted([*record.events, *(e for e in plans if e.seq > record.seq)], key=lambda e: e.seq)
        for event in timeline:
            run.tick(event.at)
            if event.kind == "plan_set":
                run.edition = event.payload["edition"]
                if run.sim is not None:
                    run.sim.change_edition(run.edition)
                continue
            try:
                self._apply(run, event)
            except model.Refused:
                pass            # it was checked before it was recorded; a later rule change must not lose history
            self._settle(run)
        run.tick(now)
        if pending is not None:
            self._apply(run, pending)        # a dry run: the caller decides whether to record it
        return run

    def _load(self, view: View, case_id, pending=None) -> tuple[CaseRecord, _Run, list]:
        cases, plans = self._log(view.tenant.id)
        record = cases.get(case_id) if valid_id(case_id, "qtn") else None
        if record is None:
            raise NotFound()
        return record, self._replay(view, record, plans, view.now, pending), plans

    # -- the view --

    def _person(self, an, ref: str | None, name: str | None) -> PersonRef | None:
        if not ref and not name:
            return None
        person = an.people_by_ref.get(ref) if ref else None
        return PersonRef(id=person.id if person else None, name=(person.display_name if person else None) or name)

    def _agent(self, view: View, record: CaseRecord) -> Agent | None:
        return view.p.agents.get(make_id("agt", view.tenant.id, "key", record.body["asset_key"]))

    @staticmethod
    def _state(run: _Run) -> str:
        if run.closed:
            return "closed"
        if run.case is None:
            return "draft"
        return "released" if run.case.released else "open"

    def _view(self, ctx: AuthContext, view: View, an, record: CaseRecord, run: _Run) -> CaseView:
        body, specs, state = record.body, run.specs(), self._state(run)
        by_key = {spec["key"]: spec for spec in specs}
        agent = self._agent(view, record)
        accountable = an.accountable(agent) if agent is not None else None
        independent = entitlements.includes(view.tenant.edition, "verified_quarantine")
        fields = ("ref", "key", "label", "path", "effect", "desired", "authority", "change_source", "residual_minutes",
                  "administrator", "native_control", "target", "listed_by", "reversible")

        if run.case is None:
            s = None
            checks = [{**{f: spec[f] for f in fields}, "how_to_reverse": REVERSE.get(spec["effect"]),
                       "state": "open", "task": "not_started",
                       "reason": "The plan is not confirmed yet.", "evidence": [], "verified_at": None,
                       "last_confirmed_at": None} for spec in specs]
            operating, assurance, disposition = "active", "unknown", "undecided"
            headline = f"Draft · {len(specs)} checks proposed · not confirmed"
            scope = {"revision": 1, "approved_revision": 0, "approval": "not_confirmed"}
            snapshot = {"configuration_reference": record.scope["configuration_reference"],
                        "targets": [{"key": c["key"], "native_id": c["target"], "generation": c["generation"]}
                                    for c in specs],
                        "work_in_flight": [], "preserved": list(record.scope["preserve"])}
            review_due, generation, previous = body["review_at"], 1, []
        else:
            s = _plain(run.sim.status(run.case))
            states = {c["key"]: c for c in [*s["confirmed"], *s["still_open"]]}
            checks = []
            for spec in specs:
                live = states[spec["key"]]
                shown = "reported" if (live["state"] == "verified" and not independent) else live["state"]
                checks.append({**{f: spec[f] for f in fields}, "how_to_reverse": REVERSE.get(spec["effect"]),
                               "state": shown, "task": live["task"],
                               "reason": live["reason"], "evidence": live["evidence"],
                               "verified_at": live["verified_at"] if independent else None,
                               "last_confirmed_at": live["last_confirmed_at"]})
            operating, assurance, disposition, headline = (s["operating_state"], s["assurance"], s["disposition"],
                                                           s["headline"])
            scope = {"revision": s["plan"]["scope_revision"], "approved_revision": s["plan"]["approved_revision"],
                     "approval": s["plan"]["approval"]}
            snapshot = dict(s["plan_snapshot"])
            snapshot["targets"] = [{"key": c["key"], "native_id": c["target"], "generation": c["generation"]}
                                   for c in specs]
            review_due, generation, previous = s["review"]["due"], s["generation"], s["previous_generations"]
            if disposition == "undecided" and (run.residuals or run.holds):
                disposition = "retention_required"
            if not independent and assurance not in ("contradicted",) and s["monitoring"]["active"]:
                assurance = "not_verified"
                reported = sum(1 for c in checks if c["state"] == "reported")
                if not (s["collateral_impact"] or run.case.released):
                    headline = (f"Out-of-service checklist · {reported} of {len(checks)} reported · not independently "
                                "verified")
            if run.case.released and run.manual_release:
                headline = "Released · reinstated after checks reported by hand · not independently verified"
        if state == "closed":
            headline = "Closed · no longer tracked here"

        verified = sum(1 for c in checks if c["state"] == "verified")
        waiting = [c["label"] for c in checks if c["state"] not in ("verified", "reported")]
        counted = len(checks) - len(waiting)
        if state == "draft":
            summary = f"Draft. {len(checks)} checks proposed. Nothing has been handed off."
        else:
            summary = (f"{counted} of {len(checks)} checks {'confirmed' if independent else 'reported'}. "
                       + (f"{_names(waiting)} still need{'s' if len(waiting) == 1 else ''} a current report." if waiting
                          else "Nothing is waiting for a decision."))
        overdue = bool(s and s["review"]["state"] == "overdue") and state == "open"
        decision_owner = self._person(an, (run.extension or {}).get("accountable_ref") or body["decision_owner_ref"],
                                      run.case.decision_owner if run.case else body["decision_owner_name"])
        clocks = self._clocks(run, s, checks, review_due, overdue, decision_owner, body, independent)
        release = None
        if run.case is not None and run.case.release:
            r = run.case.release
            release = {"state": r["state"], "author": r["author"], "owner": r["owner"], "approver": r["approver"],
                       "resolution": (run.release_note or {}).get("resolution"), "access": r["access"],
                       "replay": list(r["replay"]), "rollback": r["rollback"],
                       "steps": [{"control": by_key[step["control"]]["ref"], "label": by_key[step["control"]]["label"],
                                  "native_control": step["native_control"], "who": step["who"]} for step in r["steps"]],
                       "checks": self._release_checks(run) if run.approved_at is not None else None,
                       "note": r.get("note")}
        reasons = self._destruction_reasons(view, run, s, state)
        handoffs = []
        for h in (run.sim.handoffs if run.sim else []):
            spec = by_key.get(h["subject"])
            handoffs.append({"kind": h["kind"], "control": spec["ref"] if spec else None,
                             "subject": spec["label"] if spec else h["subject"], "to": h["to"], "at": h["at"],
                             "native_control": h.get("native_control"), "effect": spec["effect"] if spec else None,
                             "sent": False})
        next_actions = ["confirm_plan"] if state == "draft" else (
            [] if state in ("closed", "released") else [a for a in s["next_actions"] if a in AVAILABLE_NEXT])
        if state == "open" and not entitlements.includes(view.tenant.edition, "guided_release"):
            next_actions = [a for a in next_actions if a not in ("draft_release", "approve_release")]
        if state in ("draft", "open"):
            next_actions.append("close")
        if run.closed:
            run.closed["handover"] = self._person(an, run.closed["handover"]["ref"],
                                                  run.closed["handover"]["name"]).model_dump()
            run.closed["statement"] = ("Nothing was released, restored or removed by closing this case. Any control "
                                       "that was put in place stays as it is, and the person named here looks after it.")
        refs = {spec["key"]: spec for spec in specs}
        base = self.ws.ext("base")
        known = base._known(view.tenant.id)                                 # noqa: SLF001  (one read for the page)
        says = lambda key, name=None: base.person(view.tenant.id, key, name=name, known=known).says   # noqa: E731
        history = [{"at": iso(e.at), "type": e.kind, "by": e.actor, "text": self._told(e, refs),
                    "by_says": says(e.actor, e.actor_name),
                    "recorded_at": iso(e.recorded_at) if e.recorded_at else None,
                    "checks": self._about(e, refs), "why": self._why(e, body)} for e in record.events]
        readings = [self._reading(r, refs, says) for r in run.readings]
        extra = self._extra(view, an, record, run, agent, checks, readings, state, s, clocks, decision_owner, says,
                            history, independent)
        manage, review = ctx.allows("quarantine.manage"), ctx.allows("quarantine.review")
        guided = entitlements.includes(view.tenant.edition, "guided_release")
        offers: list[str] = []
        if manage and state == "draft":
            offers += ["confirm", "close"]
        elif manage and state == "open":
            offers.append("hand_off" if scope["approval"] == "current" else "confirm")
            offers.append("readings")
            if entitlements.includes(view.tenant.edition, "connectors") and self.ws.connectors.verifying(view.tenant.id):
                offers.append("collect")             # a connected adapter can read the checks its system governs
            if any(c["state"] not in ("verified", "reported") for c in checks):
                offers.append("recheck")
            if any(i.id not in run.case.outcomes for i in run.sim.estate.queue):
                offers.append("outcome")
            if s["uncertain_matches"]:
                offers.append("match")
            offers.append("extend")
            if guided and (release is None or release["state"] in ("rejected", "failed")):
                offers.append("draft_release")
            offers.append("close")
        if (review and guided and state == "open" and release and release["state"] == "draft"
                and release["author"] != ctx.principal):
            offers.append("decide_release")
        out = dict(
            context=self.ws._context(view, f"/#/quarantine/{record.id}"),
            id=record.id, number=record.number, revision=len(record.events), state=state,
            asset=AssetName(id=agent.id if agent else None, name=body["asset_name"]), mode=body["mode"],
            reason=body["reason"], expected_cycle=body.get("expected_cycle"), requested_by=record.by,
            requested_at=iso(record.at), requested_through=record.client, decision_owner=decision_owner,
            owner=PersonRef(id=accountable.person_id, name=accountable.name) if accountable else None,
            retrospective_reviewer=self._person(an, body.get("retrospective_reviewer_ref"),
                                                body.get("retrospective_reviewer_name")),
            generation=generation, previous_generations=previous, operating_state=operating, assurance=assurance,
            disposition=disposition, headline=headline, summary=summary, as_of=_stamp(run.clock.now()),
            verified_as_of=s["verified_as_of"] if (s and independent) else None,
            controls={"required": len(checks), "verified": verified}, checks=checks,
            blockers=s["blockers"] if s else ["The plan is not confirmed yet."],
            survivors=s["survivors"] if s else [], collateral_impact=s["collateral_impact"] if s else [],
            other_services_affected=record.scope["affected"], preserve=record.scope["preserve"],
            cannot_verify_yet=record.scope["cannot_verify"], not_authorized_here=list(NOT_AUTHORIZED_HERE),
            attempts_denied=s["attempts_denied"] if s else [], successful_actions=s["successful_actions"] if s else [],
            historical_activity=s["historical_activity"] if s else [], investigate=s["investigate"] if s else [],
            uncertain_matches=s["uncertain_matches"] if s else [], scope=scope, plan_snapshot=snapshot, clocks=clocks,
            business_review=s["business_review"] if s else "pending",
            monitoring=s["monitoring"] if s else {"active": True, "last_observation_at": None, "note": None},
            verification={"in_plan": independent, "note": None if independent else PLAN_NOTE},
            work_in_flight=[{"id": i.id, "note": i.description, "outcome": run.case.outcomes.get(i.id)}
                            for i in run.sim.estate.queue] if run.sim else [],
            holds=sorted(run.holds.values(), key=lambda h: h["item"]),
            residuals=sorted(run.residuals.values(), key=lambda r: r["item"]),
            release=release, closure=run.closed,
            records=run.sim.records(run.case) if run.sim else [], certificate_issued=False,
            destruction={"available": False, "reasons": reasons, "reason": (
                f"{len(waiting)} required check{'' if len(waiting) == 1 else 's'} remain{'s' if len(waiting) == 1 else ''} "
                "unresolved." if waiting and state != "draft" else reasons[0])},
            next_actions=next_actions, handoffs=handoffs, notices=list(run.sim.notices) if run.sim else [],
            readings=readings, history=history, can={"manage": manage, "review": review}, offers=offers,
            status_report="", simulation=SIMULATION, **extra)
        out["status_report"] = self._report(out)
        return CaseView(**out)

    # -- what a reader needs beside the model's answer: who, from what, how firmly, and what is still exposed --

    @staticmethod
    def _reading(r: dict, refs: dict, says) -> dict:
        """One report as a reader sees it: what it said, who brought it in, from what, and whether it was accepted."""
        origin = r.get("_origin") or {}
        via, spec = r.get("via"), refs.get(r["control"]) if r.get("control") else None
        who = says(origin["by"], origin.get("name")) if origin.get("by") else None
        if via:
            how, told = "system", f"Read from {r['source']} by a connected source" + (f", asked by {who}" if who else "")
        elif origin.get("file"):
            how, told = "file", f"From the file {origin['file']}, brought in by {who or 'a member'}"
        else:
            how, told = "file", f"Sent in by {who or 'a member'}; no file was named"
        out = {k: v for k, v in r.items() if k != "_origin"}
        out.update(via=via, check=spec["ref"] if spec else None, label=spec["label"] if spec else None, how=how,
                   how_says=told + ".", brought_by=origin.get("by"), brought_by_says=who, file=origin.get("file"),
                   recorded_at=iso(origin["recorded_at"]) if origin.get("recorded_at") else None,
                   accepted=r["counted"],
                   accepted_says="Accepted as evidence" if r["counted"] else "Not accepted: " + (
                       "wrong source" if "does not govern" in (r["why"] or "") else "it says a request was received"))
        return out

    @staticmethod
    def _about(event, refs: dict) -> list[str]:
        """The checks one recorded step is about, by reference."""
        p = event.payload
        keys = ([p["control"]] if event.kind in ("quarantine_task", "quarantine_assigned") else
                [row["control"] for row in p["rows"] if row.get("control")] if event.kind == "quarantine_readings" else
                list(p["controls"]) if event.kind == "quarantine_recheck" else [])
        return list(dict.fromkeys(refs[key]["ref"] for key in keys if key in refs))

    @staticmethod
    def _why(event, body: dict) -> str | None:
        """The reason a person typed with a step, where the step takes one."""
        p = event.payload
        return {"quarantine_requested": body["reason"], "quarantine_extended": p.get("reason"),
                "quarantine_release_drafted": p.get("resolution"), "quarantine_release_decided": p.get("note"),
                "quarantine_closed": p.get("note")}.get(event.kind)

    def _handoff_text(self, record: CaseRecord, k: dict, who: str | None, hold_note: str | None, asker: str) -> str:
        """A message for the administrator of one check. A person copies it and sends it; nothing here does."""
        body = record.body
        lines = [hold_note] if hold_note else []
        lines += [
            f"To: {who or k['administrator']}",
            f"About: {record.number}, {body['asset_name']}: {k['label']}",
            f"Please: {k['native_control']}",
            f"Why: {body['reason']} (out-of-service case {record.number}, asked by {asker}).",
        ]
        if k.get("how_to_reverse"):
            lines.append(f"To undo it later: {k['how_to_reverse']}")
        lines.append(f"What we need back: a report from {k['authority']} showing \"{k['desired']}\""
                     + (", covering the time until access already handed out has run out." if k["residual_minutes"]
                        else "."))
        lines.append("DeputyGuard sent nothing and changed nothing. This message is for a person to send.")
        return "\n".join(lines)

    def _extra(self, view: View, an, record: CaseRecord, run: _Run, agent: Agent | None, checks: list[dict],
               readings: list[dict], state: str, s, clocks: dict, decision_owner, says, history: list[dict],
               independent: bool) -> dict:
        body = record.body
        done = ("verified", "reported")
        hold = self._hold(view, agent.id if agent else None)
        roster = {p.display_name for p in an.people_by_ref.values() if p.display_name}
        asker = says(record.by, record.events[0].actor_name)
        by_check: dict[str, list[dict]] = {}
        for r in readings:
            if r.get("check"):
                by_check.setdefault(r["check"], []).append(r)
        for k in checks:
            k["group"] = GROUP_OF.get(k["path"], "coverage")
            mine = by_check.get(k["ref"], [])
            k["reports"] = [{f: r[f] for f in ("id", "source", "kind", "result", "occurred_at", "collected_at", "how",
                                               "how_says", "brought_by_says", "file", "accepted", "accepted_says",
                                               "why")} for r in mine]
            given = run.assigned.get(k["key"])
            person = an.people_by_ref.get(given["ref"]) if given else None
            k["who"] = {"id": person.id if person else None, "name": given["person"], "since": given["at"],
                        "due_on": given["due_on"], "by_says": says(given["by"], given["name"])} if given else None
            asked = run.asked.get(k["key"])
            k["asked"] = {"state": asked["state"], "at": asked["at"],
                          "by_says": says(asked["by"], asked["name"])} if asked else None
            role = "IT operator" if k["administrator"] == NOBODY else k["administrator"]
            k["person"] = given["person"] if given else k["administrator"] if k["administrator"] in roster else None
            if given:
                k["who_says"] = f"{given['person']}, named on {given['at'][:10]}" + (
                    f", due {given['due_on']}" if given["due_on"] else "")
            elif k["administrator"] in roster:
                k["who_says"] = f"{k['administrator']}, named by the source that lists it"
            else:
                k["who_says"] = f"Nobody named yet. Role: {role}"
            proof = [r for r in mine if r["id"] in k["evidence"]]
            newest = max(proof, key=lambda r: (r["collected_at"], r["id"]), default=None)
            if k["state"] in done and newest is not None:
                k["basis"] = {"basis": newest["how"], "by": newest["brought_by_says"], "source": newest["source"],
                              "at": newest["collected_at"], "file": newest["file"]}
            else:
                basis = ("unknown" if k["state"] == "unknown" else
                         "asked" if k["task"] in ("change_requested", "provider_acknowledged", "uncertain") else "open")
                k["basis"] = {"basis": basis, "by": k["asked"]["by_says"] if k["asked"] else None, "source": None,
                              "at": k["asked"]["at"] if k["asked"] else None, "file": None}
            k["hold_note"] = self._hold_note(hold, k["effect"])
            k["handoff_text"] = self._handoff_text(record, k, given["person"] if given else None, k["hold_note"], asker)

        # Who the case waits on: a named person where there is one, a role with nobody named where there is not.
        waits: dict[tuple, dict] = {}
        for k in checks:
            if k["state"] in done or state not in ("draft", "open"):
                continue
            named = k["who"] is not None or k["administrator"] in roster
            who = k["who"]["name"] if k["who"] else k["administrator"] if named else None
            role = "IT operator" if k["administrator"] == NOBODY else k["administrator"]
            entry = waits.setdefault((who, None if named else role), {
                "who": who, "role": None if named else role, "named": named, "checks": [], "since": None,
                "asked_at": None, "due_on": None})
            entry["checks"].append(k["ref"])
            asked_at = (k["asked"] or {}).get("at")
            if asked_at and (entry["asked_at"] is None or asked_at < entry["asked_at"]):
                entry["asked_at"] = asked_at
            since = (k["who"] or {}).get("since") or asked_at
            if since and (entry["since"] is None or since < entry["since"]):
                entry["since"] = since
            due = (k["who"] or {}).get("due_on")
            if due and (entry["due_on"] is None or due < entry["due_on"]):
                entry["due_on"] = due
        for entry in waits.values():
            about = _names(entry["checks"])
            asked = f"asked {entry['asked_at'][:10]}" if entry["asked_at"] else "not asked yet"
            entry["says"] = (f"{entry['who']} for {about}: {asked}"
                             + (f", due {entry['due_on']}" if entry["due_on"] else "") + "."
                             if entry["named"] else f"Nobody named yet for {about}. Role: {entry['role']}; {asked}.")
        waits_on = sorted(waits.values(), key=lambda e: (not e["named"], e["checks"]))

        # The count, group by group, and how the confirmed checks are known.
        answers = [{"group": key, "title": title,
                    "confirmed": sum(1 for k in checks if k["group"] == key and k["state"] in done),
                    "of": sum(1 for k in checks if k["group"] == key)} for key, title in GROUPS]
        confirmed = [k for k in checks if k["state"] in done]
        basis_counts = {"system": sum(1 for k in confirmed if k["basis"]["basis"] == "system"),
                        "file": sum(1 for k in confirmed if k["basis"]["basis"] == "file")}
        word = "confirmed" if independent else "reported"
        count_says = f"{len(confirmed)} of {len(checks)} checks {word}"
        if confirmed:
            count_says += (f": {basis_counts['system']} read from the governing system by a connected source, "
                           f"{basis_counts['file']} from an uploaded file")
        count_says += ". " + " · ".join(f"{a['title']} {a['confirmed']} of {a['of']}" for a in answers) + "."

        # One plain sentence on what is not shown to be stopped.
        exposed = [k for k in checks if k["path"] in ("execution", "access") and k["state"] not in done]
        waiting_until = clocks["technical"]["waiting_until"]
        unreadable = len(record.scope["cannot_verify"])
        if state == "closed":
            still = "This case is closed and no longer tracked here. What was put in place stays as it was."
        elif state == "draft":
            still = "Still exposed: everything. This is a draft, and nothing has been handed off."
        elif s and s["assurance"] == "contradicted":
            still = ("Still exposed: activity tied to it was reported after the checks were confirmed. Treat "
                     "every path as open until each system reports again.")
        elif exposed:
            still = ("Still exposed: no report from its own system yet shows "
                     + _names(f'"{k["label"]}"' for k in exposed)
                     + (f". Access already handed out may work until {waiting_until}" if waiting_until else "") + ".")
        else:
            still = ("Nothing in the checked scope is shown as still exposed. "
                     + (f"{unreadable} thing{'' if unreadable == 1 else 's'} no source can show "
                        f"{'is' if unreadable == 1 else 'are'} listed under Cannot verify yet."
                        if unreadable else "Nothing is listed as unreadable."))

        # The last time fresh reports were asked for: who to ask for what.
        asked_for = None
        if run.rechecked:
            by_key = {k["key"]: k for k in checks}
            asked_for = {"at": run.rechecked["at"], "by_says": says(run.rechecked["by"], run.rechecked["name"]),
                         "items": [{"ref": by_key[key]["ref"], "label": by_key[key]["label"],
                                    "from": by_key[key]["authority"], "who": by_key[key]["who_says"]}
                                   for key in run.rechecked["controls"] if key in by_key]}

        # One review date. The day is what a person reads; the moment after it is when it becomes overdue.
        business = clocks["business"]
        if business["review_on"]:
            review_says = f"Check back on {business['review_on']}. It becomes overdue when that day has ended."
        else:
            review_says = f"First check by {business['review_due']}: an emergency case is checked within the hour."
        review = {"on": business["review_on"], "at": None if business["review_on"] else business["review_due"],
                  "overdue_from": business["review_due"], "state": business["state"], "says": review_says}

        # What happened, in order, with what is still to come.
        chronology = [{"at": line["at"], "kind": CHRONO.get(line["type"], "decision"), "text": line["text"],
                       "who": line["by_says"], "source": None, "recorded_at": line["recorded_at"]} for line in history]
        for r in readings:
            chronology.append({"at": r["occurred_at"], "kind": "fact", "who": None, "recorded_at": r["recorded_at"],
                               "source": r["source"], "text": (f"{r['check']} {r['label']}: " if r["check"] else "")
                               + f"{r['source']} reports {r['result']}."})
        if state in ("draft", "open"):
            chronology.append({"at": f"{business['review_on']}T12:00:00Z" if business["review_on"] else
                               business["review_due"], "kind": "due", "who": decision_owner.name, "source": None,
                               "recorded_at": None, "text": review_says})
            if waiting_until:
                chronology.append({"at": waiting_until, "kind": "due", "who": None, "source": None,
                                   "recorded_at": None, "text": "Earliest the open access check can be confirmed: "
                                   "access already handed out could work until then."})
        chronology.sort(key=lambda row: row["at"])
        return dict(review=review, deployment=record.scope.get("deployment"), hold=hold, waits_on=waits_on,
                    still_exposed=still, answers=answers, basis_counts=basis_counts, count_says=count_says,
                    asked_for=asked_for, chronology=chronology,
                    watch=self._watch(view, an, record, run, agent, state, readings))

    def _watch(self, view: View, an, record: CaseRecord, run: _Run, agent: Agent | None, state: str,
               readings: list[dict]) -> dict:
        """What the sources show now, set against the list of checks frozen when the case was drafted.

        Worked out each time the case is read. No timer acts, and nothing is added to the case by it: a new path
        is shown to a person, who decides what to do about it."""
        cycle = (record.body.get("expected_cycle") or "").strip().casefold()
        template = next((t for t in TEMPLATES if t["cycle"].casefold() == cycle), None)
        every = template["recheck_every_days"] if template else 7
        last = max((r["collected_at"] for r in readings), default=None)
        start = parse_timestamp(last).date() if last else record.at.date()
        nxt = start + timedelta(days=every)
        cadence = {"template": template["key"] if template else None,
                   "name": template["name"] if template else "No template: fresh reports weekly",
                   "recheck_every_days": every, "last_report_at": last, "next_recheck_on": nxt.isoformat(),
                   "due": state == "open" and view.now.date() >= nxt}
        empty = {"state": "not_watched", "as_of": iso(view.now), "new_paths": [], "gone": [], "changed": [],
                 "blind": [], "coverage": [], "cadence": cadence,
                 "says": "This case is no longer open, so the sources are not compared with it."}
        if agent is None or state not in ("draft", "open"):
            return empty
        frozen = {c["key"]: c for c in record.scope["controls"]}
        chosen = record.scope.get("deployment")
        deployment = next((d for d in an.deployments(agent) if chosen and d.id == chosen["id"]), None)
        if chosen and deployment is None:
            return {**empty, "state": "blind", "says": "The deployment this case covers is no longer listed by its "
                                                       "source, so nothing can be compared with it."}
        current = self._scope(view, an, agent, deployment)
        now = {c["key"]: c for c in current["controls"]}
        new_paths = [{"key": key, "label": c["label"], "listed_by": c["listed_by"],
                      "says": f"{c['label']}: listed now" + (f" by {c['listed_by']}" if c["listed_by"] else "")
                              + ", and not on this case's list of checks."}
                     for key, c in now.items() if key not in frozen]
        gone = [{"key": key, "label": c["label"],
                 "says": f"{c['label']}: no longer listed by a source. That is a report of the source, not a check."}
                for key, c in frozen.items() if key not in now]
        changed = [{"key": key, "label": c["label"], "was": c["generation"], "now": now[key]["generation"],
                    "says": f"{c['label']}: its source now lists version {now[key]['generation']}, where the "
                            f"case froze {c['generation']}. It may have been deployed again."}
                   for key, c in frozen.items()
                   if key in now and c["generation"] and now[key]["generation"]
                   and c["generation"] != now[key]["generation"]]
        blind = list(an.exit_plan(agent).blocked_by)
        with_generation = sum(1 for c in frozen.values() if c["generation"])
        started = sorted({view.p.nodes[view.p.edges[e].to_id].display_name or view.p.nodes[view.p.edges[e].to_id].native.id
                          for d in an.deployments(agent) for e in view.p.out_edges.get(d.runtime_id, [])
                          if view.p.edges[e].predicate in STARTS and view.p.edges[e].to_id in view.p.nodes})
        coverage = [
            {"key": "child_agents", "title": "Agents and jobs it starts", "state": "listed" if started else "not_known",
             "says": ("It starts " + _names(started) + ". They are not part of this case: open a case for each "
                      "that has to stop too." if started else
                      "No source read here lists an agent or a job started by this one. That is not known to be none.")},
            {"key": "redeployment", "title": "Deployed again", "state": "partly" if with_generation else "not_known",
             "says": (f"A redeployment would show as a changed version on {with_generation} of {len(frozen)} "
                      "checks. The others have no version from their source, so a redeployment there would not "
                      "be seen." if with_generation else
                      "No source gives a version for what this case covers, so a redeployment would not be seen.")},
            {"key": "pipelines", "title": "Build and release pipelines", "state": "not_known",
             "says": "No connected source lists build or release pipelines, so a pipeline that deploys it again "
                     "would not be seen here."},
            {"key": "direct_routes", "title": "Direct routes", "state": "not_known",
             "says": "Calls made straight to a model provider with a key, outside the systems read here, are not "
                     "covered by any source."},
        ]
        kind = "changed" if (new_paths or changed) else "blind" if blind else "nothing_new"
        says = {"changed": "What the sources show no longer matches the list of checks this case froze. Nothing was "
                           "added to the case: decide on what is new, then draft a case that covers it or close this one.",
                "blind": "Sources out of date: " + _names(blind) + ". A new path listed there would not be seen.",
                "nothing_new": "The sources show nothing beyond the list of checks this case froze."}[kind]
        return {"state": kind, "as_of": iso(view.now), "new_paths": new_paths, "gone": gone, "changed": changed,
                "blind": blind, "coverage": coverage, "cadence": cadence, "says": says}

    @staticmethod
    def _told(event, refs: dict) -> str:
        """One line of a case's history: what was recorded, in words."""
        kind, p = event.kind, event.payload
        text = HISTORY.get(kind, kind)
        label = lambda key: refs[key]["label"] if key in refs else key      # noqa: E731
        if kind == "quarantine_task":
            said = {"requested": "handed to its administrator", "retry": "asked for again after a fresh report",
                    "acknowledged": "acknowledged by its administrator", "no_response": "no response"}[p["state"]]
            return f"{label(p['control'])}: {said}. Nothing was sent by DeputyGuard, and this confirms nothing."
        if kind == "quarantine_assigned":
            return (f"{label(p['control'])}: given to {p['person_name']}"
                    + (f", due {p['due_on']}" if p.get("due_on") else "") + ". Nothing was sent by DeputyGuard.")
        if kind == "quarantine_readings":
            n = len(p["rows"])
            about = [f"{refs[row['control']]['ref']} {refs[row['control']]['label']}: {row['source']} reports "
                     f"{row['result']}" if row.get("control") in refs
                     else f"{row.get('item') or 'the case'}: {row['source']} reports {row['result']}"
                     for row in p["rows"]]
            came = (" Read from a connected source." if p.get("via") else
                    f" From the file {p['file']}." if p.get("file") else " No file was named.")
            return (f"{n} report{'' if n == 1 else 's'} brought in, taken at {p['collected_at']}.{came} "
                    + "; ".join(about[:8]) + (f"; and {len(about) - 8} more" if len(about) > 8 else "") + ".")
        if kind == "quarantine_recheck":
            return "Fresh reports asked for: " + _names(label(key) for key in p["controls"]) + "."
        if kind == "quarantine_outcome":
            return f"Work in flight {p['item']}: {p['outcome'].replace('_', ' ')}."
        if kind == "quarantine_match":
            return f"Possible copy {p['match']}: " + ("the same workload. The plan has to be confirmed again."
                                                      if p["related"] else "not related.")
        if kind == "quarantine_extended":
            return f"Check-back date moved to {p['review_on']}; {p['accountable_name']} is accountable until then. {p['reason']}"
        if kind == "quarantine_release_drafted":
            return f"Release plan drafted, for {p['owner_name']} to accept. {p['resolution']}"
        if kind == "quarantine_release_decided":
            return ("Release plan approved." if p["decision"] == "approve" else "Release plan rejected.") + (
                f" {p['note']}" if p.get("note") else "")
        if kind == "quarantine_closed":
            return f"Case closed; {p['handover_name']} looks after what stays in place. {p['note']}"
        return text + "."

    @staticmethod
    def _clocks(run: _Run, s, checks, review_due, overdue, decision_owner, body, independent) -> dict:
        waiting, state = None, "not_started"
        if run.case is not None:
            now = run.clock.now()
            bounds = []
            for control in run.case.controls:
                if not control.residual:
                    continue
                live = next(c for c in checks if c["key"] == control.key)
                if live["state"] in ("verified", "reported"):
                    continue
                changes = [o.occurred_at for o in run.case.observations
                           if o.subject == control.key and o.source == control.change_source and o.kind == "state"
                           and o.result == control.change_result and o.ingested_at <= now]
                if changes:
                    bounds.append(max(changes) + control.residual)
            if s["assurance"] == "verified_in_scope":
                state = "verified" if independent else "reported"
            elif bounds:
                state, waiting = "waiting", _stamp(max(bounds))
            else:
                state = "open"
        technical = {
            "state": state, "waiting_until": waiting,
            "verified_as_of": s["verified_as_of"] if (s and independent) else None,
            "text": {"verified": "Every execution and access path in scope is confirmed by its own system.",
                     "reported": "Every check is reported. Nothing is called verified on this plan.",
                     "waiting": "Access already handed out may still work until the time shown. The earliest this can "
                                "be confirmed is when the resource reports past that time.",
                     "open": "At least one check has no current report from the system that governs it.",
                     "not_started": "The plan is not confirmed yet."}[state]}
        business_state = "complete" if (s and s["business_review"] == "complete") else "overdue" if overdue else "pending"
        business = {
            "review_on": (run.extension or {}).get("review_on") or body.get("review_on"), "review_due": review_due,
            "state": business_state, "escalated_to": decision_owner.name if overdue else None,
            "expected_cycle": body.get("expected_cycle"),
            "text": ("The check-back date has passed with no decision. Nothing was released or removed; "
                     f"{decision_owner.name} decides what happens next." if overdue else
                     "Time for the people who relied on it to notice what stopped. Silence is not proof that "
                     "nobody depends on it.")}
        return {"technical": technical, "business": business}

    @staticmethod
    def _destruction_reasons(view: View, run: _Run, s, state: str) -> list[str]:
        reasons = ["An out-of-service case disposes of nothing. Disposal is planned on a case of its own, after "
                   "retirement, and DeputyGuard disposes of nothing there either."]
        if s is None or s["assurance"] != "verified_in_scope":
            reasons.append("The out-of-service checks are not all confirmed.")
        for failed in (s["collateral_impact"] if s else []):
            reasons.append(f"{failed['name']} failed its check after a control change.")
        for hold in sorted(run.holds.values(), key=lambda h: h["item"]):
            reasons.append(f"{hold['item']} is under a hold placed by {hold['custodian']}. A held item is not "
                           "disposed of.")
        for residual in sorted(run.residuals.values(), key=lambda r: r["item"]):
            until = f" until {residual['next_recheck']}" if residual["next_recheck"] else ""
            reasons.append(f"{residual['item']} is still recoverable{until}; {residual['custodian']} holds it.")
        reasons.append("Irreversible work needs a verified retirement and the exact disposal list cleared by an "
                       "independent approver. Neither is part of an out-of-service case.")
        return reasons

    @staticmethod
    def _report(v: dict) -> str:
        business = v["clocks"]["business"]
        lines = [f"{(v['asset'].name or 'A system with no name').upper()}    Case {v['number']}", v["headline"],
                 f"Requested by: {v['history'][0]['by_says']}    "
                 f"Check back: {business['review_on'] or business['review_due']}",
                 f"As of {v['as_of']}. Reason: {v['reason']}", v["summary"], ""]
        done = [c for c in v["checks"] if c["state"] in ("verified", "reported")]
        rest = [c for c in v["checks"] if c["state"] not in ("verified", "reported")]
        lines.append("CONFIRMED" if v["verification"]["in_plan"] else "REPORTED")
        how = {"system": "read from it by a connected source", "file": "from an uploaded file"}
        lines += [f"  {c['ref']}  {c['label']} (by {c['authority']}; {how.get(c['basis']['basis'], 'no report kept')})"
                  for c in done] or ["  Nothing yet."]
        lines.append("STILL OPEN")
        lines += [f"  {c['ref']}  {c['label']}: {c['reason']}" for c in rest] or ["  Nothing."]
        if v["other_services_affected"]:
            lines.append("OTHER SERVICES")
            lines += [f"  {a['name']}: {a['because']}" for a in v["other_services_affected"]]
        kept = [f"  {h['item']}: held by {h['custodian']}" for h in v["holds"]] + [
            f"  {r['item']}: {r['state']}; {r['custodian']}" for r in v["residuals"]]
        if kept:
            lines += ["WHAT REMAINS", *kept]
        lines += ["", "NEXT: " + " | ".join(NEXT_WORDS.get(a, a.replace("_", " ")) for a in v["next_actions"]),
                  "Disposal unavailable: " + v["destruction"]["reason"],
                  f"{v['review']['says']} ({business['state']}). Decision owner: {v['decision_owner'].name}.",
                  v["still_exposed"],
                  "", SIMULATION]
        return "\n".join(lines)

    # -- reads --

    def status(self, ctx: AuthContext, case_id: str) -> CaseView:
        view, an = self.ws._open(ctx)
        record, run, _ = self._load(view, case_id)
        return self._view(ctx, view, an, record, run)

    def _rows(self, ctx: AuthContext, view: View, an) -> list[tuple[CaseRecord, CaseView]]:
        cases, plans = self._log(view.tenant.id)
        out = []
        for record in sorted(cases.values(), key=lambda r: r.seq, reverse=True):
            out.append((record, self._view(ctx, view, an, record, self._replay(view, record, plans, view.now))))
        return out

    def cases_list(self, ctx: AuthContext) -> CasesPage:
        view, an = self.ws._open(ctx)
        rows = [CaseRow(id=v.id, number=v.number, asset=v.asset, mode=v.mode, state=v.state,
                        operating_state=v.operating_state, assurance=v.assurance, headline=v.headline,
                        review_due=v.clocks["business"]["review_due"], review_on=v.review["on"],
                        review_says=v.review["says"],
                        deployment=v.deployment["label"] if v.deployment else None,
                        waits_on=" ".join(w["says"] for w in v.waits_on) or None,
                        overdue=v.clocks["business"]["state"] == "overdue", console=f"/#/quarantine/{v.id}")
                for _, v in self._rows(ctx, view, an)]
        return CasesPage(context=self.ws._context(view, "/#/requests"), cases=rows,
                         can_request=ctx.allows("quarantine.manage"), plan_note=self._plan_note(view),
                         simulation=SIMULATION)

    def brief(self, view: View, an, agent: Agent) -> CaseBrief | None:
        """The newest case on this asset that is still being worked."""
        cases, plans = self._log(view.tenant.id)
        for record in sorted(cases.values(), key=lambda r: r.seq, reverse=True):
            if record.body["asset_key"] != agent.key:
                continue
            run = self._replay(view, record, plans, view.now)
            state = self._state(run)
            if state in ("draft", "open"):
                v = self._view(view.ctx, view, an, record, run)
                return CaseBrief(id=v.id, number=v.number, state=v.state, headline=v.headline,
                                 console=f"/#/quarantine/{v.id}")
        return None

    def kept(self, view: View, an, agent: Agent) -> list[dict]:
        """What the newest case still being worked on this asset records as held or still recoverable."""
        cases, plans = self._log(view.tenant.id)
        for record in sorted(cases.values(), key=lambda r: r.seq, reverse=True):
            if record.body["asset_key"] != agent.key:
                continue
            run = self._replay(view, record, plans, view.now)
            if self._state(run) in ("draft", "open"):
                v = self._view(view.ctx, view, an, record, run)
                return ([{"case": v.number, "item": h["item"], "kind": "hold", "custodian": h["custodian"],
                          "review_on": h.get("review_on")} for h in v.holds]
                        + [{"case": v.number, "item": x["item"], "kind": "recoverable", "custodian": x["custodian"],
                            "review_on": x.get("next_recheck")} for x in v.residuals])
        return []

    def notes(self, ctx: AuthContext, view: View, an) -> list[CaseNote]:
        notes = []
        for _, v in self._rows(ctx, view, an):
            if v.state not in ("draft", "open"):
                continue
            business = v.clocks["business"]
            if v.state == "draft":
                kind, detail, step = "draft", "Drafted and not confirmed. Nothing has been handed off.", "Confirm the plan"
            elif v.assurance == "contradicted":
                kind, step = "contradicted", "See what ran, and ask each system for a fresh report"
                detail = "Activity tied to it was reported after containment. The earlier record is kept and marked."
            elif v.collateral_impact:
                kind, step = "collateral_impact", "Check the affected service with its owner"
                detail = f"{v.collateral_impact[0]['name']} failed its check after a control change."
            elif business["state"] == "overdue":
                kind, step = "overdue", "Extend, draft a release or close the case"
                detail = (f"The check-back was due {business['review_on'] or business['review_due']}. Nothing was "
                          f"released or removed. {business['escalated_to']} decides what happens next.")
            elif v.disposition == "release_proposed":
                kind, detail, step = "release_proposed", "A release plan is waiting for an approver who did not draft it.", "Decide on the release plan"
            elif v.assurance == "verified_in_scope":
                kind, step = "verified", "Check it on the date set"
                detail = f"Contained within the checked scope. Check back by {business['review_on'] or business['review_due']}."
            else:
                kind, step = "not_verified", "Ask for the reports that are missing"
                open_checks = [c["label"] for c in v.checks if c["state"] not in ("verified", "reported")]
                detail = ("Still open: " + _names(open_checks[:3]) + ("." if len(open_checks) <= 3 else
                                                                      f" and {len(open_checks) - 3} more.")
                          ) if open_checks else "Reported, and not independently verified on this plan."
            notes.append(CaseNote(id=v.id, number=v.number, state=kind, title=f"{v.number} · {v.asset.name}: {v.headline}",
                                  detail=detail, next_step=step, asset=v.asset, console=f"/#/quarantine/{v.id}"))
        return sorted(notes, key=lambda n: (NOTE_ORDER[n.state], n.number))

    def disposition(self, ctx: AuthContext, case_id: str) -> DispositionPreview:
        """What is known to remain and why nothing can be disposed of. A read: it starts nothing."""
        view, an = self.ws._open(ctx)
        record, run, _ = self._load(view, case_id)
        v = self._view(ctx, view, an, record, run)
        s = run.sim.status(run.case) if run.case is not None else None
        premium = entitlements.includes(view.tenant.edition, "destroy")
        return DispositionPreview(
            context=self.ws._context(view, f"/#/quarantine/{record.id}"), id=record.id, number=record.number,
            asset=v.asset, operating_state=v.operating_state, assurance=v.assurance, residuals=v.residuals,
            holds=v.holds, destruction={"available": False, "in_plan": premium,
                                        "reasons": self._destruction_reasons(view, run, s, v.state)},
            route="retire_first" if premium else "premium_required", next_actions=v.next_actions,
            simulation=SIMULATION)

    # -- a draft, and confirming it --

    def request(self, ctx: AuthContext, **raw) -> CaseView:
        """Record a draft case with its frozen scope. Nothing is handed off until a person confirms the plan."""
        view, an = self.ws._open(ctx, "quarantine.manage")
        ws = self.ws
        key = raw.get("operation_key")
        if not isinstance(key, str) or not KEY.fullmatch(key):
            raise InvalidRequest("operation_key must be 1 to 64 letters, digits, dots, colons, underscores or hyphens.")
        case_id = make_id("qtn", view.tenant.id, ctx.principal, key)
        digest = "sha256:" + sha256(canonical_json(raw))
        cases, _ = self._log(view.tenant.id)
        if case_id in cases:
            if cases[case_id].digest != digest:
                raise KeyConflict()
            return self.status(ctx, case_id)
        if screen(raw):
            raise InvalidRequest("A case never carries a credential. Describe the reason without the secret.")
        mode = raw.get("mode")
        if mode not in MODES:
            raise InvalidRequest("mode must be planned or emergency.")
        reason = ws.typed_text(raw.get("reason"), "reason", 400)
        cycle = ws.typed_text(raw.get("expected_cycle"), "expected_cycle", 160, required=False)
        agent = ws._agent(view, raw.get("asset_id"))
        if agent.lifecycle != "registered" or not agent.key:
            raise InvalidRequest("Only a registered system can be taken out of service here.")
        deployment = (self._deployment(view, an, agent, raw["deployment_id"])
                      if raw.get("deployment_id") is not None else None)
        now = self.inv.clock()
        accountable = an.accountable(agent)
        refs = {p.id: p for p in view.p.people.values()}
        owner = (ws.person_on_roster(view, an, raw["decision_owner_id"]) if raw.get("decision_owner_id") is not None
                 else refs.get(accountable.person_id) if accountable else None)
        reviewer = (ws.person_on_roster(view, an, raw["retrospective_reviewer_id"])
                    if raw.get("retrospective_reviewer_id") is not None else None)
        if mode == "emergency":
            if reviewer is None:
                raise InvalidRequest("An emergency case names who checks it afterwards.")
            if raw.get("review_on") is not None:
                raise InvalidRequest("An emergency case is first checked within the hour. It takes no check-back date.")
            review_on, review_at = None, now + timedelta(hours=1)
        else:
            review_on = (ws.future_date(raw["review_on"], "review_on") if raw.get("review_on") is not None
                         else (now.date() + timedelta(days=7)).isoformat())
            review_at = _review_at(review_on)
        if owner is None:
            raise InvalidRequest("Name the person who decides what happens to it: the system has no accountable owner "
                                 "on the current roster.")
        open_now = sum(1 for r in cases.values()
                       if self._state(self._replay(view, r, [], view.now)) in ("draft", "open"))
        if view.tenant.edition == "Free" and open_now >= 1:
            raise entitlements.exceeded(
                "Free", "open_cases", "The Free plan keeps one out-of-service checklist at a time. The one that is open "
                "stays open and readable; nothing was recorded for this one.", cap=1, used=open_now)
        body = {"asset_key": agent.key, "asset_name": agent.display_name or agent.key, "mode": mode, "reason": reason,
                "expected_cycle": cycle, "decision_owner_ref": owner.person_id,
                "decision_owner_name": owner.display_name, "review_on": review_on, "review_at": iso(review_at),
                "retrospective_reviewer_ref": reviewer.person_id if reviewer else None,
                "retrospective_reviewer_name": reviewer.display_name if reviewer else None}
        self.inv.store.append_event(
            view.tenant.id, "quarantine_requested", subject=case_id, actor=ctx.principal, at=now,
            payload={"key": key, "digest": digest, "client": ctx.client, "number": next_number(self.inv.store, view.tenant.id),
                     "body": body, "scope": self._scope(view, an, agent, deployment)})
        return self.status(ctx, case_id)

    def _record_step(self, ctx: AuthContext, case_id: str, permission: str, kind: str, build, *,
                     expected_revision: int | None = None, needs_case: bool = True):
        """Check a step against the model as the case stands now, and record it only if the model takes it."""
        view, an = self.ws._open(ctx, permission)
        record, run, plans = self._load(view, case_id)
        state = self._state(run)
        if state in ("closed", "released"):
            raise NotPending("This case is closed. Open a new one if it is needed again.")
        if needs_case and run.case is None:
            raise NotConfirmed()
        if expected_revision is not None and expected_revision != len(record.events):
            raise StaleRevision()
        payload = build(view, an, record, run)
        if payload is None:
            return self._view(ctx, view, an, record, run)       # the same step again: nothing new to record
        now = self.inv.clock()
        try:
            self._replay(view, record, plans, view.now, _Pending(kind, payload, ctx.principal, now))
        except model.Refused as refusal:
            raise _refused(refusal) from None
        self.inv.store.append_event(view.tenant.id, kind, subject=record.id, actor=ctx.principal, at=now,
                                    payload=payload)
        return self.status(ctx, case_id)

    def confirm(self, ctx: AuthContext, case_id: str, expected_scope_revision: int) -> CaseView:
        """A person confirms the exact scope that was read. Never offered to an MCP caller."""
        def build(view, an, record, run):
            current = run.case.scope_revision if run.case is not None else 1
            if expected_scope_revision != current:
                raise StaleRevision()
            if run.case is not None and run.case.approved_revision == current:
                return None
            return {"scope_revision": current}
        return self._record_step(ctx, case_id, "quarantine.manage", "quarantine_confirmed", build, needs_case=False)

    # -- hand-offs and readings --

    def task(self, ctx: AuthContext, case_id: str, control: str, operation_key: str, state: str = "requested") -> CaseView:
        """Record a hand-off to the named administrator, or what came back. Nothing is sent, and nothing is verified."""
        if state not in TASK_STATES:
            raise InvalidRequest("state must be requested, acknowledged or no_response. A check is confirmed only by "
                                 "a report from its own system.")
        if not isinstance(operation_key, str) or not KEY.fullmatch(operation_key):
            raise InvalidRequest("operation_key is not valid.")
        refused: list = []

        def build(view, an, record, run):
            key = run.key_of(control)
            if key is None:
                raise NotFound()
            current = run.case.tasks[key]["state"]
            if state != "requested":
                if current == "open_native_control":
                    raise NotPending("Nothing has been handed off for this check yet.")
                return {"control": key, "key": operation_key, "state": state}
            if operation_key in run.case.keys:
                return None                                  # delivered twice: the original stands
            if current == "uncertain":
                # The last request has an unknown outcome. Read the current state before anything goes out again.
                readings = [o for o in run.case.observations
                            if o.subject == key and o.kind == "state" and o.ingested_at <= run.clock.now()
                            and o.source == next(c for c in run.case.controls if c.key == key).authority]
                if not readings:
                    refused.append(True)
                return {"control": key, "key": operation_key, "state": "retry"}
            return {"control": key, "key": operation_key, "state": "requested"}

        result = self._record_step(ctx, case_id, "quarantine.manage", "quarantine_task", build)
        if refused:
            raise CaseRefused("reconcile_first", "The last request has an unknown outcome. A fresh report was asked "
                                                 "for; nothing is sent again until it arrives.")
        return result

    def asset_key(self, view: View, case_id: str) -> str:
        """The register key of the asset this case is about."""
        record, _, _ = self._load(view, case_id)
        return record.body["asset_key"]

    def _clean_rows(self, run: _Run, tenant_id: str, collected: datetime, rows: list) -> tuple[list[dict], list[dict]]:
        accepted, rejected = [], []
        stamp = iso(collected)
        for number, raw in enumerate(rows, start=1):
            if not isinstance(raw, dict) or not set(raw) <= ROW_FIELDS:
                raise InvalidRequest("A report takes control, source, kind, result, occurred_at, covers_through, "
                                     "until, attributed and item, and nothing else.")
            if screen(raw):
                raise InvalidRequest("A report never carries a credential.")

            def reject(reason: str) -> None:
                rejected.append({"row": number, "reason": reason})

            kind = raw.get("kind", "state")
            source, result = _line(raw.get("source"), 80), _line(raw.get("result"), 200)
            item = _line(raw.get("item"), 160)
            if kind not in ON_A_CHECK + ABOUT_THE_CASE:
                reject("unknown_kind")
                continue
            if not source or not result:
                reject("source_and_result_required")
                continue
            try:
                occurred = parse_timestamp(raw.get("occurred_at"))
                through = parse_timestamp(raw["covers_through"]) if raw.get("covers_through") else None
            except (ValueError, TypeError):
                reject("bad_timestamp")
                continue
            if occurred > collected or (through is not None and through > collected):
                reject("later_than_collected")
                continue
            until = raw.get("until")
            if until is not None:
                try:
                    until = date.fromisoformat(until).isoformat() if isinstance(until, str) and len(until) == 10 else None
                except ValueError:
                    until = None
                if until is None:
                    reject("bad_date")
                    continue
            key = None
            if raw.get("control") is not None or kind in ON_A_CHECK:
                key = run.key_of(raw.get("control"))
                if key is None:
                    reject("unknown_control")
                    continue
            if kind in NEEDS_ITEM and not item:
                reject("item_required")
                continue
            if raw.get("attributed", "no") not in ("yes", "no"):
                reject("attributed_must_be_yes_or_no")
                continue
            if kind == "state":
                word = result.casefold()
                result = next((canon for canon, words in WORDS.items() if word in words), result)
            elif kind == "release_check":
                item, result = item.casefold(), result.casefold()
                if item not in RELEASE_CHECKS or result not in ("passed", "failed"):
                    reject("release_check_needs_downstream_or_first_cycle_and_passed_or_failed")
                    continue
            row = {"control": key, "source": source, "kind": kind, "result": result, "occurred_at": iso(occurred),
                   "covers_through": iso(through) if through else None, "until": until,
                   "attributed": raw.get("attributed", "no"), "item": item}
            row["id"] = make_id("rdg", tenant_id, run.record.id, stamp, canonical_json(row))
            accepted.append(row)
        return accepted, rejected

    def assign(self, ctx: AuthContext, case_id: str, control: str, person_id: str,
               due_on: str | None = None) -> CaseView:
        """Name the person a hand-off is with, and when it is due. A record of who was asked; it confirms nothing."""
        due = self.ws.future_date(due_on, "due_on") if due_on is not None else None

        def build(view, an, record, run):
            key = run.key_of(control)
            if key is None:
                raise NotFound()
            person = self.ws.person_on_roster(view, an, person_id)
            return {"control": key, "person_ref": person.person_id, "person_name": person.display_name,
                    **({"due_on": due} if due else {})}
        return self._record_step(ctx, case_id, "quarantine.manage", "quarantine_assigned", build)

    def tasks_all(self, ctx: AuthContext, case_id: str, operation_key: str) -> CaseView:
        """Record every hand-off that has not been made yet as asked, in one step. Nothing is sent by it."""
        if not isinstance(operation_key, str) or not KEY.fullmatch(operation_key) or len(operation_key) > 56:
            raise InvalidRequest("operation_key is not valid.")
        view, an = self.ws._open(ctx, "quarantine.manage")
        record, run, _ = self._load(view, case_id)
        if self._state(run) in ("closed", "released"):
            raise NotPending("This case is closed. Open a new one if it is needed again.")
        if run.case is None:
            raise NotConfirmed()
        waiting = [spec["ref"] for spec in run.specs() if run.case.tasks[spec["key"]]["state"] == "open_native_control"]
        result = self._view(ctx, view, an, record, run)
        for ref in waiting:
            result = self.task(ctx, case_id, ref, f"{operation_key}:{ref}")
        return result

    def readings(self, ctx: AuthContext, case_id: str, collected_at: str, rows: list,
                 via: str | None = None, file_name: str | None = None) -> ReadingsResult:
        """Import what the governing systems reported. Each reading is weighed by the rules, never taken on trust.

        ``via`` is set by the service when a connected adapter read the source, and by nothing a caller sends.
        It says how a reading arrived. It changes nothing about whether the reading counts. ``file_name`` is the
        name of the file a person chose, kept as data so that a reader knows what a report came from.
        """
        if file_name is not None and (not isinstance(file_name, str) or not FILE_NAME.fullmatch(file_name)
                                      or ".." in file_name):
            raise InvalidRequest("file_name is the name of the file the reports came from: letters, digits, spaces "
                                 "and . _ - ( ) +, at most 120 characters, and no path.")
        view, an = self.ws._open(ctx, "quarantine.manage")
        record, run, plans = self._load(view, case_id)
        if self._state(run) in ("closed", "released"):
            raise NotPending("This case is closed. Open a new one if it is needed again.")
        if run.case is None:
            raise NotConfirmed()
        now = self.inv.clock()
        try:
            collected = parse_timestamp(collected_at)
        except (ValueError, TypeError):
            raise InvalidRequest("collected_at must be an ISO 8601 timestamp with a timezone.") from None
        if collected > now:
            raise InvalidRequest("collected_at is in the future. A report cannot be claimed for a time that has not "
                                 "come.")
        accepted, rejected = self._clean_rows(run, view.tenant.id, collected, rows)
        if via is not None:
            accepted = [{**reading, "via": via} for reading in accepted]
        payload = {"collected_at": iso(collected), "rows": accepted, "digest": sha256(canonical_json(accepted))}
        if via is not None:
            payload["via"] = via
        if file_name is not None:
            payload["file"] = file_name
        replayed = any(e.kind == "quarantine_readings" and e.payload["collected_at"] == payload["collected_at"]
                       and e.payload["digest"] == payload["digest"] for e in record.events)
        if accepted and not replayed:
            try:
                self._replay(view, record, plans, view.now, _Pending("quarantine_readings", payload, ctx.principal, now))
            except model.Refused as refusal:
                raise _refused(refusal) from None
            self.inv.store.append_event(view.tenant.id, "quarantine_readings", subject=record.id, actor=ctx.principal,
                                        at=now, payload=payload)
        return ReadingsResult(status="replayed" if replayed else "imported", accepted=len(accepted),
                              rejected=rejected, case=self.status(ctx, case_id))

    def recheck(self, ctx: AuthContext, case_id: str, controls: list | None = None) -> CaseView:
        """Ask for fresh readings. A list of who to ask for what; nothing is collected by asking."""
        def build(view, an, record, run):
            wanted = controls if controls else [c["ref"] for c in self._view(ctx, view, an, record, run).checks
                                                if c["state"] not in ("verified", "reported")]
            keys = [run.key_of(name) for name in wanted]
            if None in keys:
                raise NotFound()
            if not keys:
                raise NotPending("Every check has a current report.")
            return {"controls": keys}
        return self._record_step(ctx, case_id, "quarantine.manage", "quarantine_recheck", build)

    def outcome(self, ctx: AuthContext, case_id: str, item: str, outcome: str) -> CaseView:
        """What happened to one piece of work that was in flight. The member who records it is named on it."""
        if outcome not in model.QUEUE_OUTCOMES:
            raise InvalidRequest("outcome must be one of " + ", ".join(sorted(model.QUEUE_OUTCOMES)) + ".")

        def build(view, an, record, run):
            if item not in [i.id for i in run.sim.estate.queue]:
                raise NotFound()
            return {"item": item, "outcome": outcome}
        return self._record_step(ctx, case_id, "quarantine.manage", "quarantine_outcome", build)

    def match(self, ctx: AuthContext, case_id: str, match_id: str, decision: str) -> CaseView:
        if decision not in ("related", "not_related"):
            raise InvalidRequest("decision must be related or not_related.")
        return self._record_step(ctx, case_id, "quarantine.manage", "quarantine_match",
                                 lambda *_: {"match": match_id, "related": decision == "related"})

    # -- how a case ends --

    def extend(self, ctx: AuthContext, case_id: str, expected_revision: int, reason: str, review_on: str,
               accountable_id: str) -> CaseView:
        said, day = self.ws.typed_text(reason, "reason", 300), self.ws.future_date(review_on, "review_on")

        def build(view, an, record, run):
            person = self.ws.person_on_roster(view, an, accountable_id)
            return {"reason": said, "review_on": day, "review_at": iso(_review_at(day)),
                    "accountable_ref": person.person_id, "accountable_name": person.display_name}
        return self._record_step(ctx, case_id, "quarantine.manage", "quarantine_extended", build,
                                 expected_revision=expected_revision)

    def release_draft(self, ctx: AuthContext, case_id: str, resolution: str, owner_id: str,
                      replay: list | None = None) -> CaseView:
        """A proposed return to service. It lifts nothing, and someone who did not draft it has to approve it."""
        said = self.ws.typed_text(resolution, "resolution", 400)

        def build(view, an, record, run):
            person = self.ws.person_on_roster(view, an, owner_id)
            if replay and any(item not in [i.id for i in run.sim.estate.queue] for item in replay):
                raise NotFound()
            return {"resolution": said, "owner_ref": person.person_id, "owner_name": person.display_name,
                    "replay": list(replay or [])}
        return self._record_step(ctx, case_id, "quarantine.manage", "quarantine_release_drafted", build)

    def release_decide(self, ctx: AuthContext, case_id: str, expected_revision: int, decision: str,
                       note: str | None = None) -> CaseView:
        """A reviewer's decision on a release plan. Never the drafter's, and never offered to an MCP caller."""
        if decision not in ("approve", "reject"):
            raise InvalidRequest("decision must be approve or reject.")
        said = self.ws.typed_text(note, "note", 300, required=decision == "reject")

        def build(view, an, record, run):
            if run.case.release and run.case.release["author"] == ctx.principal:
                raise SelfApproval("The person who drafted this release cannot approve it. Someone else has to.")
            return {"decision": decision, **({"note": said} if said else {})}
        return self._record_step(ctx, case_id, "quarantine.review", "quarantine_release_decided", build,
                                 expected_revision=expected_revision)

    def close(self, ctx: AuthContext, case_id: str, expected_revision: int, note: str, handover_id: str) -> CaseView:
        """Stop tracking a case. Closing releases, restores and removes nothing, and names who looks after what stays."""
        said = self.ws.typed_text(note, "note", 300)

        def build(view, an, record, run):
            person = self.ws.person_on_roster(view, an, handover_id)
            return {"note": said, "handover_ref": person.person_id, "handover_name": person.display_name}
        return self._record_step(ctx, case_id, "quarantine.manage", "quarantine_closed", build,
                                 expected_revision=expected_revision, needs_case=False)


def _names(items) -> str:
    items = [i for i in items if i]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1] if items else ""


def _plain(value):
    """The model's answer with the cause of a lapse in monitoring left out of the risk record."""
    if isinstance(value, str):
        for old, new in PLAIN:
            value = value.replace(old, new)
        return value
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    return value


def _line(value, limit: int) -> str | None:
    """Text from a file: one line, bounded, kept as data."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return text if 0 < len(text) <= limit else None


def _refused(refusal: model.Refused):
    if refusal.code == "incomplete_request":
        return InvalidRequest(str(refusal))
    if refusal.code in ("not_authorized", "independent_review_required"):
        return Forbidden(str(refusal))
    return CaseRefused(refusal.code, str(refusal))
