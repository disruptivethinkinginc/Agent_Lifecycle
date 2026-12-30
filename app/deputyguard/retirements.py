"""Retirement cases in a workspace: ending an asset for good, and saying exactly what remains.

This is a simulation. DeputyGuard retires nothing: a case is

* a plan worked out from the asset's own evidence and retirement contract, plus anything a member
  declares that it leaves behind and no connected source lists;
* an approval of that exact plan, by its digest, from someone who did not draft it;
* proposed hand-offs for the named administrator of each check, which are recorded and never sent;
* receipts a member imports from the system that governs each check;
* obligations for whatever remains: a hold, a transfer of custody or a recoverable copy, each with a
  custodian and a date.

The decision is computed from those and cannot be set. Execution, access, data and coverage are four
verdicts, never one badge. A receipt proves only what it covers: an entry-by-entry check is compared by
identifier and never by count, a named attestation is shown as one and never stands in for a machine
reading, and "could not look" is never an absence. No date passing confirms anything. Evidence that
contradicts a retirement opens a linked generation and keeps the earlier record.

Every case is kept as events in the workspace's append-only log and replayed each time it is read. Nothing
here removes, purges or destroys anything, and no certificate exists. Destruction is planned on a case of its
own (see ``destructions``), which reads this one and never changes it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from pydantic import BaseModel

from . import entitlements
from .authz import AuthContext
from .decisions import PENDING
from .domain import canonical_json, iso, make_id, parse_timestamp, sha256
from .errors import CaseRefused, InvalidRequest, KeyConflict, NotFound, NotPending, SelfApproval, StaleRevision
from .projection import Agent
from .quarantines import KEY, PersonRef, _line, _names, _Pending, _stamp, next_number
from .redaction import screen
from .service import View, valid_id
from .preservation import PRESERVE_TEXT
from .workspace import AssetName, CaseBrief, CaseNote, Context

SIMULATION = ("Simulation. DeputyGuard changed nothing in any other system: each hand-off is a proposal for the named "
              "administrator, and each check is read from what its own system reports.")
POLICY = "fixture-retirement-policy-1"
FRESH = timedelta(hours=24)            # how old a reading may be while the case is still being worked
APPROVAL_LIFE = timedelta(days=7)      # how long an approval of a plan lasts: a fixture policy
REVIEW_WITHIN_DAYS = 90                # the furthest ahead an obligation's review date may be: a fixture policy
MAX_IDS = 5000
REF = re.compile(r"R[1-9][0-9]{0,2}")
ENTRY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,79}")
TASK_STATES = ("requested", "acknowledged", "no_response")
ROW_FIELDS = {"control", "source", "kind", "result", "occurred_at", "covers_through", "until", "attributed", "item",
              "items", "owned", "survivors", "evidence", "attested_by", "excludes", "basis", "custodian", "generation",
              "operation"}
ON_A_CHECK = ("state", "change", "unobservable", "acknowledgment", "inventory")
OBLIGATION = ("hold", "hold_released", "residual", "transfer")
ABOUT_THE_CASE = ("item", "succeeded", "denied", "restored")
EVIDENCE = ("observation", "confirmation", "attestation")
WORDS = {
    "removed": {"removed", "deleted", "absent", "gone", "purged", "disabled", "stopped"},
    "detached": {"detached", "removed", "unbound"},
    "revoked": {"revoked", "disabled", "expired"},
    "reconciled": {"reconciled", "nothing in flight", "drained"},
    "healthy": {"healthy", "working", "ok", "passed"},
    "failed": {"failed", "broken", "not working"},
    "held": {"held", "sealed", "retained", "preserved"},
    "transferred": {"transferred", "handed over"},
    "recoverable": {"recoverable", "soft-deleted", "soft deleted"},
}
GONE = {"removed", "deleted", "absent", "gone"}
DECIDE = ("Decide with whoever is responsible for {name} what happens to it: it is kept under a named policy or "
          "hold, its custody is transferred, or it goes through your own disposal process. DeputyGuard removes "
          "nothing, and a held item is never disposed of.")
# What a member can declare that an asset leaves behind, and the check each one becomes.
# More kinds, each from the kit's resource matrix, each with the check it becomes: (path, state its own system has
# to report, evidence policy, label, what its administrator is asked to do). Prototype depth: the check is read
# from what a member imports, and nothing is discovered or changed.
MORE_THINGS = {
    "chat_interface": ("execution", "removed", "machine", "Chat interface {name} removed",
                       "Remove {name} where people reach it, so that nobody can start a conversation with it. "
                       "Hiding it is not removing it."),
    "bot": ("execution", "removed", "machine", "Bot {name} removed",
            "Remove the bot {name} from the workspace it is installed in. Its past messages are records and stay."),
    "gateway_route": ("execution", "removed", "machine", "Gateway route {name} removed",
                      "Remove only the route {name} at the gateway. Every other route stays."),
    "webhook": ("execution", "removed", "machine", "Webhook {name} removed",
                "Remove the webhook {name} at the system that calls it, so that nothing starts it from outside."),
    "function": ("execution", "removed", "machine", "Function {name} removed",
                 "Remove the function {name} and its versions. A disabled function is not a removed one."),
    "pipeline": ("execution", "removed", "machine", "Pipeline {name} removed",
                 "Remove the pipeline {name} and its triggers. A paused pipeline is not a removed one."),
    "scheduled_task": ("execution", "removed", "machine", "Scheduled task {name} removed",
                       "Remove the scheduled task {name} on the machine that runs it. Never wipe the machine."),
    "notebook": ("execution", "removed", "machine", "Notebook {name} removed",
                 "Remove the notebook {name} and its schedule. Its output is declared as an item of its own."),
    "model_deployment": ("execution", "removed", "machine", "Model deployment {name} removed",
                         "Remove only the deployment {name}. The shared model behind it stays, and nothing here "
                         "claims anything about what that model learned."),
    "tool_binding": ("access", "detached", "machine", "Its use of the tool {name} removed",
                     "Remove only this system's connection to {name}. The tool stays for everyone else."),
    "app_registration": ("access", "removed", "machine", "App registration {name} removed",
                         "Remove the app registration {name} at the identity provider, with its consent grants."),
    "permission_template": ("access", "removed", "machine", "Permission template {name} removed",
                            "Remove the template {name}, so that nothing is granted from it again. What it "
                            "already granted is declared and removed as items of their own."),
    "role_assignment": ("access", "removed", "machine", "Role assignment {name} removed",
                        "Remove only this system's assignment to {name}. The role stays."),
    "group_membership": ("access", "removed", "machine", "Its membership of {name} removed",
                         "Remove only this system from the group {name}. The group and its other members stay."),
    "federation": ("access", "removed", "machine", "Federated sign-in {name} removed",
                   "Remove the trust that lets {name} sign in as this system. Never copy or record a secret."),
}
THINGS = {
    **MORE_THINGS,
    "credential": ("access", "revoked", "machine", "Credential reference {name} revoked",
                   "Revoke {name} at its issuer. Never copy or record its value. A version that can still be "
                   "recovered is declared as an item of its own, so that it is decided."),
    "local_copy": ("execution", "removed", "machine", "{name} removed",
                   "Remove this launch path only, through device management. Never wipe the device."),
    "entries": ("data", "detached", "machine", "Its entries in {name} removed",
                "Remove only the entries listed as its own from {name}, then compare what is left entry by entry. "
                "Everything else in it stays."),
}
# Kinds that are something it leaves behind: each is decided (kept, held, handed over or put through your own
# disposal process), never assumed gone.
MORE_DATA_THINGS = ("object_store", "database", "cache", "vector_namespace", "training_data", "adapter", "package",
                    "instructions")
DATA_THINGS = ("memory", "transcripts", "export", "backup", "other", *MORE_DATA_THINGS)
# What each kind is called on a screen. A kind that is not here is shown by its own word.
KIND_WORDS = {
    "credential": "Credential reference", "local_copy": "Local copy", "entries": "Its entries in something shared",
    "memory": "Memory", "transcripts": "Transcripts", "export": "Export", "backup": "Backup", "other": "Something else",
    "chat_interface": "Chat interface", "bot": "Bot", "gateway_route": "Gateway route", "webhook": "Webhook",
    "function": "Function", "pipeline": "Pipeline", "scheduled_task": "Scheduled task", "notebook": "Notebook",
    "model_deployment": "Model deployment", "tool_binding": "Tool connection", "app_registration": "App registration",
    "permission_template": "Permission template", "role_assignment": "Role assignment",
    "group_membership": "Group membership", "federation": "Federated sign-in", "object_store": "Object store",
    "database": "Database", "cache": "Cache", "vector_namespace": "Vector namespace",
    "training_data": "Training or evaluation data", "adapter": "Adapter or tuned copy", "package": "Package or image",
    "instructions": "Instructions and prompts",
}
# Kinds named in the kit's resource matrix that this build does not add, and why.
KINDS_NOT_ADDED = (
    ("Whole accounts, subscriptions, tenants and resource groups",
     "Shared by design. Only this system's own use of one is ever removed, so there is no check for the whole thing."),
    ("Encryption keys and their versions",
     "A key that is destroyed cannot be put back, and destroying one can make other records unreadable. It needs a "
     "decision of its own that DeputyGuard does not record. A key is listed as a credential reference and revoked."),
    ("Devices and endpoints", "A device is never wiped from here. A launch path on one is declared as a local copy."),
    ("Logs, traces and telemetry held by a monitoring system",
     "They are records. They stay, and what happens to them is decided under a retention rule."),
    ("What a shared model learned", "No provider evidence about that is held and no claim about it is made."),
)
NEVER_DONE_HERE = [
    "Turning off or deleting a shared account. Only this system's own use of it is removed.",
    "Deleting business records or anything in a shared resource that belongs to others.",
    "Disposing of anything under a hold. Only whoever placed the hold can lift it.",
    "Wiping a device, or opening private content.",
    "Calling something erased. What remains is listed with who holds it and until when.",
]
PLAN_NOTE = ("Reports from systems accepted as independent evidence and a Retirement Evidence Record are part of the "
             "Professional plan. On this plan the reports are shown as reported and nothing is called verified. "
             "Known problems and what remains are shown on every plan.")
PROVES = {
    "observation": ("{source} reported {result} for \"{label}\" at {occurred}.",
                    "That no other path or copy exists, or that access already handed out has run out."),
    "confirmation": ("{source} confirmed {result} for what it listed{operation}.",
                     "Other replicas, backups or media, unless it lists them."),
    "attestation": ("{attested_by} attests: {result}. Excludes: {excludes}.",
                    "Independent technical verification."),
    "unobservable": ("{source} could not be read: {result}.", "Any successful outcome."),
}
NEXT_WORDS = {"approve_plan": "Have the plan approved", "revise_plan": "Check the plan against what changed",
              "hand_off": "Hand each change to its administrator", "request_evidence": "Ask for the missing reports",
              "decide_data": "Decide what happens to what it leaves behind", "export_status": "Export status",
              "investigate_activity": "Investigate what ran", "check_other_services": "Check the affected service with its owner",
              "review_obligations": "Check what remains on its date", "sign_off": "Have an approver sign it off",
              "name_decision_owner": "Name someone on the roster who decides"}
HISTORY = {"retirement_requested": "Case drafted", "retirement_revised": "Plan revised",
           "retirement_decided": "Plan decided", "retirement_task": "Hand-off recorded",
           "retirement_readings": "System reports imported", "retirement_signed": "Signed off",
           "retirement_cancelled": "Case cancelled"}
NOTE_ORDER = {"collateral_impact": 0, "reopened": 1, "obligation_overdue": 2, "plan_changed": 3, "draft": 4,
              "incomplete": 5, "observing": 6, "retired": 7}
COUNT = ("No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve")


class RetirementRow(BaseModel):
    id: str
    number: str
    asset: AssetName
    decision: str
    headline: str
    generation: int
    console: str


class RetirementsPage(BaseModel):
    context: Context
    cases: list[RetirementRow]
    can_request: bool
    plan_note: str | None
    simulation: str


class RetirementPreview(BaseModel):
    context: Context
    asset: AssetName
    end_for_good: list[dict]
    left_behind: list[dict]
    preserve: list[str]
    other_services_affected: list[dict]
    cannot_verify_yet: list[dict]
    required_checks: list[dict]
    never_done_here: list[str]
    plan_digest: str
    quarantine: CaseBrief | None
    recorded_in_quarantine: list[dict]   # held or recoverable on its quarantine case: shown, and not yet a check here
    open_case: CaseBrief | None
    can_request: bool
    plan_note: str | None
    changes_nothing: bool
    plan_sentence: str = ""
    simulation: str


class RetirementView(BaseModel):
    context: Context
    id: str
    number: str
    revision: int
    asset: AssetName
    reason: str
    requested_by: str
    requested_at: str
    requested_through: str
    decision_owner: dict                 # {id, name, status}
    escalated_to: PersonRef | None       # who is asked to take it when the person who decides has left
    decision: str                        # draft | incomplete | observing | checklist_complete | retired_with_obligations |
    generation: int                      #   retired_verified_in_scope | reopened | closed | cancelled
    previous_generations: list[int]
    headline: str
    summary: str
    as_of: str
    retired_at: str | None
    verdicts: dict                       # execution, access, data, coverage: four answers, never one
    plan: dict
    checks: list[dict]
    blocked_by: list[dict]
    obligations: list[dict]
    holds: list[dict]
    recorded_in_quarantine: list[dict]   # held or recoverable on its quarantine case, to declare here
    other_services_affected: list[dict]
    survivors: list[dict]
    collateral_impact: list[dict]
    preserve: list[str]
    cannot_verify_yet: list[dict]
    never_done_here: list[str]
    activity: dict
    investigate: list[str]
    suppression: dict | None
    frozen_requests: list[dict]
    handoffs: list[dict]
    notices: list[dict]
    readings: list[dict]
    history: list[dict]
    milestones: list[dict]
    records: list[dict]
    certificate_issued: bool
    destruction: dict
    verification: dict
    next_actions: list[str]
    can: dict[str, bool]
    offers: list[str]
    status_report: str
    plan_sentence: str                   # the one thing a case says about the subscription
    people: dict                         # who asked, who decides, who approved, who signed: by name
    chronology: list[dict]               # in order of when each thing happened, with when it was stored
    simulation: str


class ReceiptsResult(BaseModel):
    status: str                          # imported | replayed
    accepted: int
    rejected: list[dict]
    case: RetirementView


@dataclass
class CaseRecord:
    id: str
    number: str
    key: str
    digest: str
    body: dict
    base: dict
    by: str
    client: str
    at: datetime
    seq: int
    events: list = field(default_factory=list)


@dataclass
class _Run:
    """One case replayed from its events as far as a given moment."""

    record: CaseRecord
    edition: str
    base: dict
    revision: int = 1
    owner_ref: str | None = None
    owner_name: str | None = None
    items: list = field(default_factory=list)
    approval: dict | None = None
    readings: list = field(default_factory=list)
    tasks: dict = field(default_factory=dict)
    keys: dict = field(default_factory=dict)
    unknown_since: dict = field(default_factory=dict)
    asked: dict = field(default_factory=dict)
    handoffs: list = field(default_factory=list)
    notices: list = field(default_factory=list)
    holds: dict = field(default_factory=dict)
    residuals: dict = field(default_factory=dict)
    transfers: dict = field(default_factory=dict)
    restored: dict = field(default_factory=dict)
    check_floor: dict = field(default_factory=dict)
    generation: int = 1
    previous: list = field(default_factory=list)
    floor: int = 0                       # readings before this one belong to an earlier generation
    cause: tuple | None = None           # (kind, text, reading seq): evidence that contradicts a retirement
    reopened: dict | None = None
    retired_at: datetime | None = None
    retired_kind: str | None = None      # verified | checklist
    records: list = field(default_factory=list)
    signed: dict | None = None
    cancelled: dict | None = None
    activity: dict = field(default_factory=lambda: {"after_retirement": [], "before_retirement": [], "denied": []})
    investigate: list = field(default_factory=list)
    milestones: list = field(default_factory=list)
    escalated: set = field(default_factory=set)
    handed_off: bool = False
    turns: list = field(default_factory=list)   # (event seq, when, why) for each time the case was reopened

    def specs(self) -> list[dict]:
        out = [dict(c) for c in self.base["checks"]] + [dict(i["spec"]) for i in self.items]
        for n, spec in enumerate(out, start=1):
            spec["ref"] = f"R{n}"
        return out

    def spec(self, name) -> dict | None:
        if not isinstance(name, str):
            return None
        return next((s for s in self.specs() if name in (s["ref"], s["key"])), None)


@dataclass
class _Facts:
    agent: Agent | None
    changed: bool
    changes: list
    current_digest: str
    states: dict
    approval: dict
    owner: dict
    escalated: PersonRef | None
    collateral: list
    decision: str
    obligations: list
    independent: bool
    preserved: bool = False          # a legal hold is in force on this asset: nothing of its is handed off for disposal


def _last(items):
    out = None
    for item in items:
        out = item
    return out


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-") or "item"


def _manifest_digest(owned, survivors) -> str:
    return "sha256:" + sha256(canonical_json({"owned": sorted(owned), "survivors": sorted(survivors)}))


def plan_digest(base: dict, items: list) -> str:
    """One digest over the sorted plan, who else depends on what it touches, and the policy it was weighed under."""
    fields = ("key", "label", "path", "desired", "authority", "target", "generation", "native_action")
    checks = [{**{f: s[f] for f in fields}, "manifest": (s["manifest"] or {}).get("digest")}
              for s in [*base["checks"], *(i["spec"] for i in items)]]
    return "sha256:" + sha256(canonical_json({
        "policy": POLICY, "checks": sorted(checks, key=lambda c: c["key"]), "affected": base["affected"]}))


def _canon(spec: dict, word: str) -> str:
    """What a governing system might call the state this check is waiting for."""
    said = word.casefold()
    if spec["desired"] == "settled" or spec["manifest"]:
        return next((c for c in ("removed", "held", "transferred", "recoverable") if said in WORDS[c]), word)
    if spec["kind"] in MORE_THINGS and spec["desired"] == "removed":
        # Paused, disabled or hidden is not removed. Only the system's own word for gone counts.
        return "removed" if said in GONE else word
    return next((c for c in (spec["desired"], "failed") if said in WORDS.get(c, {c})), word)


def one_date(reports: list[dict]) -> dict | None:
    """One recoverable-until date for a copy, with its source beside it.

    Each report is ``{date, source, where}``: the date a system gave, the system, and the case it was reported
    on. Where two reports name different dates both are shown, as a disagreement, and the later date governs: a
    copy is treated as recoverable for as long as anything on record says it may be. No report, no date."""
    seen: dict[tuple, dict] = {}
    for r in reports:
        if r.get("date") and r.get("source"):
            seen[(r["source"].casefold(), r.get("where"))] = {"date": r["date"], "source": r["source"],
                                                              "where": r.get("where")}
    sources = sorted(seen.values(), key=lambda r: (r["date"], r["where"] or "", r["source"]))
    if not sources:
        return None
    governs = sources[-1]
    disagree = len({r["date"] for r in sources}) > 1

    def told(r: dict) -> str:
        return f"{r['source']} gave {r['date']}" + (f" on {r['where']}" if r["where"] else "")

    if disagree:
        says = (f"{_count(len(sources), 'report', 'reports')} on record and they disagree: "
                f"{_names([told(r) for r in sources])}. The later date, {governs['date']}, governs until "
                f"{governs['source']} reports again.")
    else:
        where = _names(sorted({r["where"] for r in sources if r["where"]}))
        says = (f"Recoverable until {governs['date']}. Source: "
                f"{_names(sorted({r['source'] for r in sources}))}" + (f", reported on {where}." if where else "."))
    return {"date": governs["date"], "source": governs["source"], "where": governs["where"], "sources": sources,
            "disagree": disagree, "says": says}


def plan_sentence(edition: str) -> str:
    """The one sentence a case says about the workspace's subscription, from the plan table and nothing else."""
    checked, disposal = entitlements.FEATURES["verified_retirement"], entitlements.FEATURES["destroy"]
    if entitlements.includes(edition, "destroy"):
        has = "It includes checked retirement and disposal cases."
    elif entitlements.includes(edition, "verified_retirement"):
        has = f"It includes checked retirement. Disposal cases start on the {disposal} plan."
    else:
        has = f"Checked retirement starts on the {checked} plan and disposal cases on the {disposal} plan."
    return (f"This workspace is on the {edition} plan. {has} What remains, holds and warnings are shown on every "
            "plan.")


def _count(n: int, one: str, many: str) -> str:
    return f"{COUNT[n] if n < len(COUNT) else n} {one if n == 1 else many}"


class Retirements:
    def __init__(self, workspace) -> None:
        self.ws, self.inv = workspace, workspace.inv

    # -- the plan: what ends for good, what is left behind, who else is affected --

    def _base(self, view: View, an, agent: Agent) -> dict:
        q = self.ws.quarantines._scope(view, an, agent)
        asset = agent.display_name or agent.key or "this system"
        checks, kept = [], []
        for c in q["controls"]:
            kind = c["key"].split(":")[0].split("#")[0]
            label, desired, action, path, policy = c["label"], c["desired"], c["native_control"], c["path"], "machine"
            if kind in ("trigger", "start"):
                what = label[:-len(" stopped")] if label.endswith(" stopped") else None
                label, desired = (f"{what} removed" if what else label), "removed"
                named = (what[0].lower() + what[1:]) if (what and kind == "start") else what
                action = (f"Remove {named} for good, so that nothing starts {asset} again. A pause is not a "
                          "retirement.") if what else "Remove what starts it for good. A pause is not a retirement."
            elif kind == "launch":
                where = f" ({c['target']})" if c["target"] else ""
                label, desired = "Removed from the place it runs", "removed"
                action = f"Remove {asset} from the place it runs{where}. Its entry on the systems list and its history are kept."
            elif kind == "queue":
                label = "Work in flight settled"
            elif kind in ("binding", "identity"):
                thing = label[len("Existing access through "):]
                label, desired = f"Its use of {thing} removed", "detached"
                if kind == "identity" and " also use" not in action:
                    action += " Nobody else is recorded as using it. That is not evidence that nobody does."
            elif kind == "credential":
                name = label[len("Credential reference "):-len(" blocked")]
                label, desired = f"Credential reference {name} revoked", "revoked"
                action = f"Revoke {name} at its issuer for this deployment. Never copy or record its value."
            elif kind == "access":
                thing = label[len("Access to "):-len(" contained")]
                label, desired = f"Access to {thing} removed", "removed"
                action = "Remove" + action[len("Suspend"):] if action.startswith("Suspend") else action
                kept.append(f"{thing}: stays where it is. Only {asset}'s access to it is removed.")
            elif kind == "data":
                name = label[:-len(" protected")]
                label, desired, policy = f"{name} decided", "settled", "machine_or_attestation"
                action = DECIDE.format(name=name)
            checks.append({
                "key": c["key"], "kind": kind, "label": label, "path": path, "desired": desired,
                "authority": c["authority"], "change_source": c["change_source"],
                "residual_minutes": c["residual_minutes"], "administrator": c["administrator"],
                "native_action": action, "target": c["target"], "generation": c["generation"],
                "listed_by": c["listed_by"], "survivor": c["survivor"], "evidence_policy": policy, "manifest": None})
        preserve = kept + [p for p in q["preserve"] if "definitions of what starts it" not in p]
        cannot = list(q["cannot_verify"])
        cannot.append({"key": None, "label": "What it leaves behind",
                       "why": "No connected source lists what it leaves behind: memory, copies, credentials, exports "
                              "or backups. Declare each one on the case so that it is decided and not forgotten."})
        return {"checks": checks, "preserve": preserve, "affected": q["affected"], "cannot_verify": cannot,
                "survivor_owners": q["survivor_owners"]}

    def _plan_note(self, view: View) -> str | None:
        return None if entitlements.includes(view.tenant.edition, "verified_retirement") else PLAN_NOTE

    def preview(self, ctx: AuthContext, asset_id: str) -> RetirementPreview:
        """What retiring one asset would end, leave behind and affect. Nothing is recorded by asking."""
        view, an = self.ws._open(ctx)
        agent = self.ws._agent(view, asset_id)
        base = self._base(view, an, agent)
        end = [{"key": c["key"], "label": c["label"], "native_action": c["native_action"],
                "who_can_change_it": c["administrator"], "confirmed_by": c["authority"], "permanent": True}
               for c in base["checks"] if c["path"] in ("execution", "access")]
        left = [{"key": c["key"], "label": c["label"], "native_action": c["native_action"],
                 "confirmed_by": c["authority"]} for c in base["checks"] if c["path"] == "data"]
        checks = [{"ref": f"R{n}", "key": c["key"], "label": c["label"], "confirmed_by": c["authority"]}
                  for n, c in enumerate(base["checks"], start=1)]
        return RetirementPreview(
            context=self.ws._context(view, f"/#/retirement/new/{agent.id}"),
            asset=AssetName(id=agent.id, name=agent.display_name or agent.key or "Unnamed system"),
            end_for_good=end, left_behind=left, preserve=base["preserve"], other_services_affected=base["affected"],
            cannot_verify_yet=base["cannot_verify"], required_checks=checks, never_done_here=list(NEVER_DONE_HERE),
            plan_digest=plan_digest(base, []), quarantine=self.ws.quarantines.brief(view, an, agent) if agent.key else None,
            recorded_in_quarantine=self.ws.quarantines.kept(view, an, agent) if agent.key else [],
            open_case=self.brief(view, an, agent) if agent.key else None,
            can_request=ctx.allows("retirement.manage") and bool(agent.key), plan_note=self._plan_note(view),
            changes_nothing=True, plan_sentence=plan_sentence(view.tenant.edition), simulation=SIMULATION)

    # -- the log, and one case replayed from it --

    def _log(self, tenant_id: str) -> tuple[dict[str, CaseRecord], list]:
        cases: dict[str, CaseRecord] = {}
        plans = []
        for event in self.inv.store.events(tenant_id):
            if event.kind == "plan_set":
                plans.append(event)
            elif event.kind == "retirement_requested":
                p = event.payload
                cases[event.subject] = CaseRecord(
                    id=event.subject, number=p["number"], key=p["key"], digest=p["digest"], body=p["body"],
                    base=p["base"], by=event.actor, client=p["client"], at=event.at, seq=event.seq, events=[event])
            elif event.kind.startswith("retirement_") and event.subject in cases:
                cases[event.subject].events.append(event)
        return cases, plans

    @staticmethod
    def _thing(row: dict) -> dict:
        """The check a declared item becomes."""
        name, kind = row["item"], row["result"]
        path, desired, policy, label, action = THINGS.get(kind) or (
            "data", "settled", "machine_or_attestation", "{name} decided", DECIDE)
        manifest = None
        if kind == "entries":
            manifest = {"owned": sorted(row["owned"]), "survivors": sorted(row["survivors"]),
                        "digest": _manifest_digest(row["owned"], row["survivors"])}
        return {"key": f"item:{_slug(name)}", "kind": kind, "label": label.format(name=name), "path": path,
                "desired": desired, "authority": row["source"], "change_source": None, "residual_minutes": 0,
                "administrator": f"{row['source']} administrator", "native_action": action.format(name=name),
                "target": name, "generation": row.get("generation"), "listed_by": None, "survivor": None,
                "evidence_policy": policy, "manifest": manifest, "name": name}

    def _approved(self, run: _Run) -> bool:
        a = run.approval
        return bool(a and a["decision"] == "approve" and a["generation"] == run.generation
                    and a["digest"] == plan_digest(run.base, run.items))

    def _apply(self, run: _Run, event) -> None:
        kind, p, at = event.kind, event.payload, event.at
        if kind == "retirement_requested":
            return
        if kind == "retirement_revised":
            run.base, run.revision = p["base"], run.revision + 1
            if p.get("owner_ref"):
                run.owner_ref, run.owner_name = p["owner_ref"], p["owner_name"]
        elif kind == "retirement_decided":
            run.approval = {"decision": p["decision"], "digest": p["digest"], "by": event.actor, "at": at,
                            "generation": run.generation, "note": p.get("note"),
                            "name": getattr(event, "actor_name", None)}
        elif kind == "retirement_task":
            spec = run.spec(p["control"])
            if spec is None:
                return
            key, state = spec["key"], p["state"]
            entry = {"control": spec["ref"], "subject": spec["label"], "at": _stamp(at), "sent": False}
            if state == "requested":
                run.tasks[key], run.handed_off = "requested", True
                run.keys[p["key"]] = key
                run.handoffs.append({**entry, "kind": "change_request", "to": spec["administrator"],
                                     "native_action": spec["native_action"]})
            elif state == "acknowledged":
                run.tasks[key] = "acknowledged"
            elif state == "no_response":
                run.tasks[key], run.unknown_since[key] = "outcome_unknown", len(run.readings)
                run.asked[key] = False
            elif state == "reconcile":
                run.asked[key] = True
                run.handoffs.append({**entry, "kind": "evidence_request", "to": spec["authority"],
                                     "native_action": f"Read the current state of \"{spec['label']}\" and change "
                                                      "nothing. The last request has an unknown outcome."})
            elif state == "applied":
                run.tasks[key] = "applied"
        elif kind == "retirement_readings":
            collected = parse_timestamp(p["collected_at"])
            first = len(run.readings)
            for row in p["rows"]:
                self._ingest(run, row, collected, at)
            for entry in run.readings[first:]:      # who brought it in, and when that was stored
                entry.update(by=event.actor, by_name=getattr(event, "actor_name", None), recorded_at=_stamp(at))
        elif kind == "retirement_signed":
            run.signed = {"by": event.actor, "at": _stamp(at), "note": p["note"], "generation": run.generation}
            for record in run.records:
                if record["validity"] == "current":
                    record.update(signed_by=event.actor, signed_at=_stamp(at))
        elif kind == "retirement_cancelled":
            run.cancelled = {"by": event.actor, "at": _stamp(at), "note": p["note"]}

    def _ingest(self, run: _Run, row: dict, collected: datetime, at: datetime) -> None:
        kind, source = row["kind"], row["source"]
        seq = len(run.readings)
        spec = run.spec(row["control"]) if row.get("control") else None
        entry = {**row, "seq": seq, "collected": collected, "collected_at": _stamp(collected), "counted": True,
                 "why": None, "mismatch": False}
        key = spec["key"] if spec else None
        attributed = row.get("attributed") == "yes"
        occurred = parse_timestamp(row["occurred_at"])

        def uncounted(why: str) -> None:
            entry.update(counted=False, why=why)

        if kind == "item":
            made = self._thing(row)
            run.items.append({"spec": made, "declared_at": _stamp(collected), "by_source": source})
            entry["control"] = made["key"]
            uncounted("A declaration adds a check to the plan. It is not a report from any system.")
            if run.retired_at is not None:
                run.cause = ("scope", f"Something it leaves behind was declared after retirement: {row['item']}.", seq)
        elif kind in ON_A_CHECK and spec is not None:
            evidence = row.get("evidence") or "observation"
            governing = spec["change_source"] if kind == "change" else spec["authority"]
            if kind == "acknowledgment":
                uncounted("An acknowledgment says a request was received. It is not a report of the result.")
            elif evidence == "attestation":
                if spec["evidence_policy"] == "machine":
                    uncounted(f"An attestation cannot confirm this check. It takes a report from {spec['authority']}.")
                elif row["result"] == "removed":
                    uncounted("An attestation cannot show that something was removed. That takes a report from "
                              f"{spec['authority']}.")
            elif source.casefold() != (governing or "").casefold():
                uncounted(f"{source} does not govern this check. It is confirmed by {spec['authority']}.")
            elif evidence == "confirmation" and spec["evidence_policy"] == "machine":
                uncounted("A provider's confirmation says what it did. This check takes a report of the result.")
            elif kind == "inventory" and not spec["manifest"]:
                uncounted("This check is not compared entry by entry.")
            elif kind == "state" and spec["manifest"] and row["result"] != "held":
                uncounted("This check is compared entry by entry. A status or a count is not a comparison.")
            if entry["counted"] and row.get("generation") and spec["generation"] \
                    and row["generation"] != spec["generation"]:
                entry["mismatch"] = True
                uncounted(f"{source} reports a different copy ({row['generation']}) than the plan approved "
                          f"({spec['generation']}). A report on another object settles nothing here.")
        elif kind in ("succeeded", "denied"):
            what = {"at": _stamp(occurred), "what": row["result"], "source": source, "evidence": row["id"]}
            uncounted(None)
            if kind == "denied":
                run.activity["denied"].append(what)
                run.investigate.append(f"A refused attempt at {_stamp(occurred)} shows something still tries to start "
                                       "it. Find what.")
            elif not attributed:
                run.investigate.append(f"Activity at {_stamp(occurred)} ({row['result']}) cannot be tied to this "
                                       "system. A shared account or a name is a lead, not a match.")
            elif run.retired_at is not None and occurred > run.retired_at:
                run.activity["after_retirement"].append(what)
                run.cause = ("activity", f"{row['result']} at {_stamp(occurred)}, after it was retired.", seq)
            else:
                run.activity["before_retirement"].append(what)
        elif kind == "restored" and spec is not None:
            uncounted(None)
            back = sorted(row.get("items") or [])
            run.restored[key] = {"source": source, "at": _stamp(occurred), "note": row["result"], "back": back}
            run.check_floor[key] = seq
            if run.retired_at is not None:
                run.cause = ("restored", f"{source} reports a copy restored for \"{spec['label']}\".", seq)
        elif kind == "hold" and spec is not None:
            uncounted(None)
            until = row.get("until")
            limit = (collected.date() + timedelta(days=REVIEW_WITHIN_DAYS)).isoformat()
            missing = [name for name, value in (("custodian", row.get("custodian")), ("basis", row.get("basis")),
                                                ("check-back date", until)) if not value]
            if until and not collected.date().isoformat() < until <= limit:
                missing.append(f"check-back date within {REVIEW_WITHIN_DAYS} days")
            run.holds.setdefault(key, []).append({
                "check": spec["ref"], "item": spec.get("name") or spec["label"], "basis": row.get("basis"),
                "custodian": row.get("custodian"), "placed_by": source, "review_on": until, "note": row.get("result"),
                "placed_at": _stamp(collected), "complete": not missing, "missing": missing})
            if run.tasks.get(key) in ("requested", "acknowledged", "outcome_unknown"):
                run.notices.append({
                    "kind": "stop", "to": spec["administrator"], "at": _stamp(at), "sent": False,
                    "text": f"Stop: \"{spec['label']}\" is now under a hold ({row.get('basis') or 'no basis recorded'}). "
                            "Do not go on with what was handed off for it."})
        elif kind == "hold_released" and spec is not None:
            placed = [h for h in run.holds.get(key, []) if h["placed_by"].casefold() == source.casefold()
                      and (h["basis"] or "") == (row.get("basis") or "")]
            if placed:
                uncounted(None)
                run.holds[key] = [h for h in run.holds[key] if h is not placed[0]]
                if not run.holds[key]:
                    del run.holds[key]
            else:
                uncounted("Only whoever placed a hold can lift it. No hold on this item was placed by "
                          f"{source} on that basis.")
        elif kind in ("residual", "transfer") and spec is not None:
            uncounted(None)
            record = {"check": spec["ref"], "item": spec.get("name") or spec["label"], "custodian": row.get("custodian"),
                      "basis": row.get("basis"), "review_on": row.get("until"), "placed_by": source,
                      "note": row.get("result"), "complete": bool(row.get("custodian") and row.get("until"))}
            (run.residuals if kind == "residual" else run.transfers)[key] = record
        if kind in ON_A_CHECK and spec is not None:
            evidence = "unobservable" if kind == "unobservable" else (row.get("evidence") or "observation")
            says, not_this = PROVES[evidence]
            entry["proves"] = says.format(
                source=source, result=row["result"], label=spec["label"], occurred=row["occurred_at"],
                attested_by=row.get("attested_by"), excludes=row.get("excludes"),
                operation=f", under {row['operation']}" if row.get("operation") else "")
            entry["does_not_prove"] = not_this
        entry["evidence"] = (row.get("evidence") or "observation") if kind in ON_A_CHECK else "record"
        entry["control"] = entry.get("control") if kind == "item" else key
        run.readings.append(entry)

    # -- weighing the evidence --

    def _state(self, run: _Run, spec: dict, now: datetime, sticky: bool) -> dict:
        key, authority = spec["key"], spec["authority"]
        floor = max(run.floor, run.check_floor.get(key, 0))
        mine = [x for x in run.readings if x["control"] == key and x["seq"] >= floor and x["kind"] in ON_A_CHECK]
        counted = [x for x in mine if x["counted"]]
        earlier = any(x["counted"] for x in run.readings if x["control"] == key and x["seq"] < floor
                      and x["kind"] in ON_A_CHECK)
        holds = run.holds.get(key, [])
        out = {"state": "open", "reason": None, "evidence": [], "evidence_class": None, "verified_at": None,
               "last_confirmed_at": None, "waiting_until": None, "disposition": None, "held": bool(holds),
               "contradicted": False, "label": spec["label"], "read": False, "latest": None}
        manifest = spec["manifest"]
        if manifest:
            out["manifest"] = {"owned": len(manifest["owned"]), "survivors": len(manifest["survivors"]),
                               "digest": manifest["digest"], "remaining": None, "missing_survivors": None,
                               "unlisted": None, "survivors_intact": None}
        else:
            out["manifest"] = None
        latest = _last(x for x in counted if x["kind"] in ("state", "unobservable", "inventory"))
        wrong = _last(x for x in mine if x["mismatch"])
        out["latest"] = latest["seq"] if latest else None

        def good(reading: dict, disposition: str | None = None) -> dict:
            if not sticky and now - reading["collected"] > FRESH:
                out.update(state="stale", reason=f"Last confirmed {reading['collected_at']}; older than a day. A "
                                                 "fresh report is needed.")
            else:
                out.update(state="verified", verified_at=reading["collected_at"], disposition=disposition)
            out.update(evidence=[reading["id"]], evidence_class=reading["evidence"],
                       last_confirmed_at=reading["collected_at"], read=True)
            return out

        if wrong and (latest is None or wrong["seq"] > latest["seq"]):
            out.update(state="changed", reason=wrong["why"] + " Revise the plan before anything is handed off for it.")
            return out
        if latest is None:
            if earlier:
                out.update(state="stale", reason="Confirmed before this version of the list. A fresh report is needed.")
            elif key in run.restored:
                out["reason"] = (f"{run.restored[key]['source']} reports a copy restored. A fresh, complete report "
                                 f"from {authority} is needed.")
            else:
                out["reason"] = f"No report from {authority} yet." + (
                    " A decision is needed on what happens to it." if spec["desired"] == "settled" else "")
            return out
        if latest["kind"] == "unobservable":
            out.update(state="unknown", reason=f"{latest['source']} could not be read: {latest['result']}. That is "
                                               "not an absence.")
            return out
        result = latest["result"]
        if holds and spec["path"] == "data":
            bases = _names(sorted({h["basis"] or "no basis recorded" for h in holds}))
            if latest["kind"] == "state" and result == "removed":
                out.update(state="conflict", contradicted=True,
                           reason=f"{authority} reports it removed while it is under a hold ({bases}). A held item "
                                  f"is never disposed of: tell {holds[0]['custodian'] or holds[0]['placed_by']}.")
            elif not all(h["complete"] for h in holds):
                gaps = _names(sorted({m for h in holds for m in h["missing"]}))
                out["reason"] = (f"It is under a hold that names no {gaps}. The hold still stops any disposal; it is "
                                 "not a settled obligation until that is recorded.")
            elif latest["kind"] == "state" and result == "held":
                return good(latest, "retained_under_hold")
            else:
                out["reason"] = f"It is under a hold ({bases}). {authority} has not confirmed that it is held."
            return out
        if manifest:
            if latest["kind"] != "inventory":
                out["reason"] = (f"{authority} reports it held, and no hold is recorded for it. A complete inventory "
                                 "or a recorded hold is needed.")
                return out
            if result != "complete":
                out.update(state="unknown", reason="The inventory was partial. An entry missing from a partial page "
                                                   "is not an absence.")
                return out
            present, owned, others = set(latest["items"]), set(manifest["owned"]), set(manifest["survivors"])
            remaining, missing = sorted(owned & present), sorted(others - present)
            unlisted = sorted(present - owned - others)
            out["manifest"].update(remaining=remaining, missing_survivors=missing, unlisted=unlisted,
                                   survivors_intact=len(others & present))
            if missing:
                out.update(state="collateral", contradicted=True,
                           reason=f"{_count(len(missing), 'entry that belongs', 'entries that belong')} to others "
                                  f"{'is' if len(missing) == 1 else 'are'} missing: {', '.join(missing[:5])}. Stop and "
                                  "tell its owner.")
            elif remaining:
                out.update(contradicted=True,
                           reason=f"{len(owned) - len(remaining)} of {len(owned)} removed. Still present: "
                                  f"{', '.join(remaining[:5])}{' and more' if len(remaining) > 5 else ''}.")
            elif unlisted:
                out["reason"] = (f"{len(unlisted)} {'entry is' if len(unlisted) == 1 else 'entries are'} in neither "
                                 "list. The scope has to be decided again.")
            else:
                return good(latest, "disposition_verified")
            out["read"] = True
            return out
        if spec["desired"] == "settled":
            if result == "removed":
                return good(latest, "disposition_verified")
            if result == "transferred":
                if (run.transfers.get(key) or {}).get("complete"):
                    return good(latest, "transferred")
                out["reason"] = (f"{latest['source']} reports it transferred. Nobody is recorded as having accepted "
                                 "custody, with a date for its next check.")
            elif result == "recoverable":
                if (run.residuals.get(key) or {}).get("complete"):
                    return good(latest, "recoverable")
                out["reason"] = ("It can still be recovered. Name who holds it and when it is next checked.")
            elif result == "held":
                out["reason"] = (f"{authority} reports it held, and no hold or retention is recorded for it. A fresh "
                                 "decision is needed on what happens to it.")
            else:
                out.update(contradicted=True, reason=f"{authority} reports {result}. A decision is needed on what "
                                                     "happens to it.")
            out["read"] = True
            return out
        if result != spec["desired"]:
            out.update(contradicted=True, read=True, reason=f"{authority} reports {result}.")
            return out
        if spec["residual_minutes"]:
            changes = [x for x in mine if x["kind"] == "change" and x["counted"]]
            if not changes:
                out.update(read=True, reason=f"No change reported by {spec['change_source']} yet, so how long access "
                                             "already handed out can last is not known.")
                return out
            bound = max(parse_timestamp(x["occurred_at"]) for x in changes) + timedelta(minutes=spec["residual_minutes"])
            covering = _last(x for x in counted if x["kind"] == "state" and x["result"] == spec["desired"]
                             and x.get("covers_through") and parse_timestamp(x["covers_through"]) >= bound)
            if covering is None:
                out.update(state="waiting", waiting_until=_stamp(bound), read=True,
                           reason=f"Access already handed out may still work until {bound.strftime('%H:%M')} UTC. "
                                  f"{authority} has to report past that time; time passing proves nothing.")
                return out
            return good(covering)
        return good(latest)

    def _states(self, run: _Run, now: datetime, sticky: bool) -> dict:
        return {spec["key"]: self._state(run, spec, now, sticky) for spec in run.specs()}

    def _obligations(self, run: _Run, states: dict, now: datetime, owner_name: str | None) -> list[dict]:
        out = []
        today = now.date().isoformat()
        for spec in run.specs():
            key, state = spec["key"], states[spec["key"]]
            if state["state"] != "verified" or spec["path"] != "data":
                continue
            kind = {"retained_under_hold": "hold", "recoverable": "recoverable", "transferred": "transfer"}.get(
                state["disposition"])
            records = (run.holds.get(key, []) if kind == "hold" else [run.residuals[key]] if kind == "recoverable"
                       else [run.transfers[key]] if kind == "transfer" else [])
            for record in records:
                overdue = bool(record["review_on"] and record["review_on"] < today)
                out.append({"check": spec["ref"], "item": spec.get("name") or spec["label"], "thing": spec["kind"],
                            "kind": kind, "custodian": record["custodian"], "basis": record["basis"],
                            "review_on": record["review_on"], "overdue": overdue,
                            "escalated_to": owner_name if overdue else None, "note": record.get("note")})
        return out

    def _reopen(self, run: _Run, at: datetime, kind: str, text: str, floor: int) -> None:
        for record in run.records:
            if record["validity"] == "current":
                record["validity"] = "superseded"
        run.previous.append(run.generation)
        run.generation += 1
        run.floor, run.retired_at, run.retired_kind = floor, None, None
        run.reopened = {"kind": kind, "text": text, "at": _stamp(at)}
        run.notices.append({"kind": "alert", "to": run.owner_name, "at": _stamp(at), "sent": False,
                            "text": f"{run.record.number} was reopened and the earlier record preserved. {text}"})
        run.milestones.append({"at": _stamp(at), "what": "reopened", "generation": run.generation, "text": text})

    def _settle(self, run: _Run, at: datetime) -> None:
        """After each step: reopen what new evidence contradicts, and record a retirement the evidence supports."""
        if run.cancelled:
            return
        states = self._states(run, at, run.retired_at is not None)
        done = all(s["state"] == "verified" for s in states.values())
        if run.retired_at is not None and (run.cause or not done):
            against = [(key, s) for key, s in states.items() if s["contradicted"]]
            if run.cause:
                self._reopen(run, at, *run.cause)
            elif against:
                # The reading that contradicts it opens the new generation; everything before it is the old record's.
                state = min((s for _, s in against), key=lambda s: s["latest"])
                self._reopen(run, at, "contradicted", f"{state['label']}: {state['reason']}", state["latest"])
            else:
                # Nothing came back. A check that was confirmed no longer is: a hold was lifted, or a system stopped
                # answering. The earlier record stays, superseded, and no new generation is opened.
                first = next(s for s in states.values() if s["state"] != "verified")
                run.retired_at, run.retired_kind = None, None
                for record in run.records:
                    if record["validity"] == "current":
                        record["validity"] = "superseded"
                run.milestones.append({"at": _stamp(at), "what": "no_longer_settled", "generation": run.generation,
                                       "text": f"{first['label']}: {first['reason']}"})
            states = self._states(run, at, False)
            done = all(s["state"] == "verified" for s in states.values())
        run.cause = None
        for key, state in states.items():
            spec = run.spec(key)
            harmed = state["state"] == "collateral" or (spec["survivor"] and state["contradicted"])
            mark = (key, state["latest"])
            if harmed and mark not in run.escalated:
                run.escalated.add(mark)
                owner = run.base["survivor_owners"].get(spec["survivor"]) if spec["survivor"] else spec["authority"]
                run.notices.append({"kind": "escalation", "to": owner or spec["administrator"], "at": _stamp(at),
                                    "sent": False, "text": f"{spec['label']}: {state['reason']}"})
        if run.retired_at is None and done and self._approved(run):
            independent = entitlements.includes(run.edition, "verified_retirement")
            run.retired_at, run.retired_kind = at, "verified" if independent else "checklist"
            run.reopened = None
            obligations = self._obligations(run, states, at, run.owner_name)
            attested = sum(1 for s in states.values() if s["evidence_class"] == "attestation")
            name = run.record.body["asset_name"]
            statement = (f"{name} can no longer operate within the checked scope: {len(states)} checks, each read "
                         f"from its own system, as of {_stamp(at)}. It says nothing about copies or backups that "
                         "nobody declared.")
            if obligations:
                statement += (f" {_count(len(obligations), 'item remains', 'items remain')} under a named custodian. "
                              "This is not erasure and not final closure.")
            if independent:
                run.records.append({
                    "kind": "retirement_evidence_record", "number": run.record.number, "generation": run.generation,
                    "validity": "current", "as_of": _stamp(at), "checks": len(states), "attested_checks": attested,
                    "obligations": len(obligations), "statement": statement, "issued_on": run.edition,
                    "plan_digest": plan_digest(run.base, run.items), "signed_by": None, "signed_at": None})
            run.milestones.append({"at": _stamp(at), "what": "retired", "generation": run.generation,
                                   "text": statement if independent else "Every check is reported."})

    def _replay(self, view: View, record: CaseRecord, plans: list, now: datetime, pending=None) -> _Run:
        before = [e for e in plans if e.seq < record.seq]
        edition = before[-1].payload["edition"] if before else view.tenant.edition
        if not plans:
            edition = view.tenant.edition
        run = _Run(record=record, edition=edition, base=record.base, owner_ref=record.body["owner_ref"],
                   owner_name=record.body["owner_name"])
        timeline = sorted([*record.events, *(e for e in plans if e.seq > record.seq)], key=lambda e: e.seq)
        for event in [*timeline, *([pending] if pending is not None else [])]:
            if event.kind == "plan_set":
                run.edition = event.payload["edition"]
                continue
            generation = run.generation
            self._apply(run, event)
            self._settle(run, event.at)
            if run.generation != generation:
                run.turns.append((event.seq, event.at, run.reopened["text"]))
        return run

    def _load(self, view: View, case_id, pending=None) -> tuple[CaseRecord, _Run, list]:
        cases, plans = self._log(view.tenant.id)
        record = cases.get(case_id) if valid_id(case_id, "ret") else None
        if record is None:
            raise NotFound()
        return record, self._replay(view, record, plans, view.now, pending), plans

    def _agent(self, view: View, record: CaseRecord) -> Agent | None:
        return view.p.agents.get(make_id("agt", view.tenant.id, "key", record.body["asset_key"]))

    def _facts(self, view: View, an, record: CaseRecord, run: _Run) -> _Facts:
        now = view.now
        agent = self._agent(view, record)
        current = self._base(view, an, agent) if agent is not None else run.base
        stored, live = plan_digest(run.base, run.items), plan_digest(current, run.items)
        changes = []
        if stored != live:
            old = {c["key"]: c for c in run.base["checks"]}
            new = {c["key"]: c for c in current["checks"]}
            changes += [f"New check: {new[k]['label']}." for k in new if k not in old]
            changes += [f"No longer in what the sources show: {old[k]['label']}." for k in old if k not in new]
            changes += [f"Changed: {new[k]['label']}. {new[k]['native_action']}" for k in new
                        if k in old and any(new[k][f] != old[k][f] for f in ("label", "native_action", "target",
                                                                              "generation", "authority", "desired"))]
            if not changes:
                changes.append("Who else depends on what it touches has changed.")
        a = run.approval
        if a is None:
            approval = {"state": "none", "by": None, "at": None, "expires_at": None, "digest": None,
                        "generation": None, "note": None}
        else:
            expires = a["at"] + APPROVAL_LIFE
            state = ("rejected" if a["decision"] != "approve" else
                     "stale" if (a["digest"] != stored or a["generation"] != run.generation or stored != live) else
                     "expired" if now > expires else "current")
            approval = {"state": state, "by": a["by"], "at": _stamp(a["at"]), "expires_at": _stamp(expires),
                        "digest": a["digest"], "generation": a["generation"], "note": a["note"]}
        person = an.people_by_ref.get(run.owner_ref) if run.owner_ref else None
        status = an.person_state(person) if person is not None else "not_on_roster"
        owner = {"id": person.id if person else None, "name": (person.display_name if person else None) or run.owner_name,
                 "status": status}
        escalated = None
        if status not in ("active", "on_leave") and agent is not None:
            backup = next((s for s in an.owner_slots(agent) if s.role == "backup"
                           and s.roster_status in ("active", "on_leave")), None)
            escalated = PersonRef(id=backup.person_id, name=backup.name) if backup else PersonRef(id=None, name=None)
        sticky = run.retired_at is not None
        states = self._states(run, now, sticky)
        independent = run.retired_kind == "verified" or (
            run.retired_kind is None and entitlements.includes(view.tenant.edition, "verified_retirement"))
        collateral = []
        for spec in run.specs():
            state = states[spec["key"]]
            if state["state"] == "collateral":
                collateral.append({"name": spec.get("name") or spec["label"], "check": spec["ref"],
                                   "text": f"{spec.get('name') or spec['label']}: {state['reason']}"})
            elif spec["survivor"] and state["contradicted"]:
                collateral.append({"name": spec["survivor"], "check": spec["ref"],
                                   "text": f"{spec['survivor']} failed its check after a change."})
        obligations = self._obligations(run, states, now, owner["name"])
        kinds = [s["state"] for s in states.values()]
        if run.cancelled:
            decision = "cancelled"
        elif run.reopened is not None:
            decision = "reopened"
        elif run.signed and run.signed["generation"] == run.generation and run.retired_at is not None:
            decision = "closed"
        elif run.retired_at is not None:
            decision = ("checklist_complete" if run.retired_kind == "checklist" else
                        "retired_with_obligations" if obligations else "retired_verified_in_scope")
        elif run.approval is None and run.generation == 1:
            decision = "draft"
        elif all(k in ("verified", "waiting") for k in kinds) and "waiting" in kinds:
            decision = "observing"
        else:
            decision = "incomplete"
        return _Facts(agent=agent, changed=stored != live, changes=changes, current_digest=live, states=states,
                      approval=approval, owner=owner, escalated=escalated, collateral=collateral, decision=decision,
                      obligations=obligations, independent=independent,
                      preserved=self.ws.preservation.restricted(view.tenant.id, agent.id if agent else None))

    # -- the view --

    @staticmethod
    def _remains(obligations: list[dict]) -> str:
        groups: dict[str, int] = {}
        for o in obligations:
            name = ("recoverable backup" if o["thing"] == "backup" else "recoverable copy") if o["kind"] == "recoverable" \
                else "held item" if o["kind"] == "hold" else "transferred item"
            groups[name] = groups.get(name, 0) + 1
        if not groups:
            return "Nothing is recorded as remaining."
        parts = [_count(n, name, name + "s") for name, n in groups.items()]
        parts = [parts[0]] + [p[0].lower() + p[1:] for p in parts[1:]]
        return f"{_names(parts)} remain{'s' if sum(groups.values()) == 1 else ''}."

    def _verdicts(self, run: _Run, specs: list[dict], states: dict) -> dict:
        def of(path: str) -> list[dict]:
            return [states[s["key"]] for s in specs if s["path"] == path]

        def against(found: list[dict]) -> bool:
            return any(s["contradicted"] for s in found)

        execution, access, data = of("execution"), of("access"), of("data")
        e = ("stopped_in_scope" if execution and all(s["state"] == "verified" for s in execution) else
             "active" if against(execution) else
             "stopping" if any(s["state"] == "verified" for s in execution) else "unknown")
        a = ("blocked_in_scope" if access and all(s["state"] == "verified" for s in access) else
             "reachable" if against(access) else
             "fenced_pending_verification" if access and all(s["state"] in ("verified", "waiting") for s in access)
             else "unknown")
        counts: dict[str, int] = {}
        for s in data:
            if s["state"] == "verified":
                counts[s["disposition"]] = counts.get(s["disposition"], 0) + 1
        if not data:
            d = "unclassified"
        elif not all(s["state"] == "verified" for s in data):
            d = "unknown" if all(s["state"] in ("verified", "unknown") for s in data) else "action_required"
        elif counts.get("retained_under_hold") or counts.get("recoverable"):
            d = "retained_under_policy"
        elif counts.get("transferred"):
            d = "transferred"
        else:
            d = "disposition_verified"
        by_source: dict[str, list[bool]] = {}
        for s in specs:
            by_source.setdefault(s["authority"], []).append(states[s["key"]]["read"])
        silent = sorted(source for source, read in by_source.items() if not all(read))
        reporting = sorted(source for source, read in by_source.items() if all(read))
        unknown = [s["label"] for s in specs if states[s["key"]]["state"] in ("unknown", "stale", "changed")]
        c = "complete_in_scope" if not silent and not unknown else "incomplete"
        say = {
            "stopped_in_scope": "Every execution path in the plan is confirmed ended by its own system.",
            "active": "At least one execution path is reported as still in place.",
            "stopping": "Some execution paths are confirmed ended. Others have no current report.",
            "blocked_in_scope": "Every access path in the plan is confirmed removed by its own system.",
            "reachable": "At least one access path is reported as still in place.",
            "fenced_pending_verification": "The access changes are reported. Access already handed out may still "
                                           "work until the resource reports past its lifetime.",
            "unclassified": "Nothing it leaves behind has been declared. That is not the same as nothing.",
            "action_required": "Something it leaves behind has no settled outcome yet.",
            "retained_under_policy": "What it leaves behind is kept under a named custodian with a check-back date. A "
                                     "kept item is not erased.",
            "transferred": "Custody of what it leaves behind was transferred. That proves the transfer only.",
            "disposition_verified": "Everything declared as left behind is reported gone by its own system.",
            "unknown": "No current report.",
            "complete_in_scope": "Every system named in the plan has reported on every check.",
            "incomplete": "Not every system named in the plan has reported. Silence is not a result.",
        }
        return {
            "execution": {"state": e, "text": say[e]}, "access": {"state": a, "text": say[a]},
            "data": {"state": d, "text": say[d], "counts": counts},
            "coverage": {"state": c, "text": say[c], "expected": sorted(by_source), "reporting": reporting,
                         "silent": silent, "not_current": unknown,
                         "scope": f"{len(specs)} checks named in this plan. It excludes copies and backups nobody "
                                  "declared, and anything no connected source lists."}}

    def _view(self, ctx: AuthContext, view: View, an, record: CaseRecord, run: _Run) -> RetirementView:
        facts = self._facts(view, an, record, run)
        now, body, specs, states = view.now, record.body, run.specs(), facts.states
        independent, decision = facts.independent, facts.decision
        fields = ("ref", "key", "kind", "label", "path", "desired", "authority", "change_source", "residual_minutes",
                  "administrator", "native_action", "target", "generation", "evidence_policy")
        checks = []
        for spec in specs:
            s = states[spec["key"]]
            shown = "reported" if (s["state"] == "verified" and not independent) else s["state"]
            checks.append({**{f: spec[f] for f in fields}, "state": shown,
                           "task": run.tasks.get(spec["key"], "not_started"), "reason": s["reason"],
                           "evidence": s["evidence"], "evidence_class": s["evidence_class"],
                           "verified_at": s["verified_at"] if independent else None,
                           "last_confirmed_at": s["last_confirmed_at"], "waiting_until": s["waiting_until"],
                           "disposition": s["disposition"], "manifest": s["manifest"], "held": s["held"]})
        done = [c for c in checks if c["state"] in ("verified", "reported")]
        rest = [c for c in checks if c["state"] not in ("verified", "reported")]
        word = "confirmed" if independent else "reported"
        owner = facts.owner
        blocked = []
        if owner["status"] not in ("active", "on_leave"):
            to = facts.escalated.name if facts.escalated and facts.escalated.name else None
            blocked.append({"reason": f"{owner['name']}, who decides for this case, has left. " + (
                f"{to}, the deputy, is asked to take it." if to else "Nobody is named to take it."),
                "resolver": to or "A workspace technician"})
        if facts.changed:
            blocked.append({"reason": "What the sources show has changed since the plan was written. "
                                      + " ".join(facts.changes[:3]), "resolver": "A workspace technician"})
        if decision not in ("draft", "cancelled") and facts.approval["state"] in ("none", "stale", "expired", "rejected") \
                and not facts.changed and (rest or decision == "reopened"):
            blocked.append({"reason": {"none": "The plan has not been approved.",
                                       "stale": "The plan or the evidence changed after it was approved.",
                                       "expired": "The approval has lapsed.",
                                       "rejected": "The plan was rejected."}[facts.approval["state"]],
                            "resolver": "An approver who did not draft it"})
        if facts.preserved:
            blocked.append({"reason": f"{PRESERVE_TEXT} Nothing of this system's is handed off for disposal.",
                            "resolver": "Legal"})
        for harm in facts.collateral:
            blocked.append({"reason": harm["text"], "resolver": run.base["survivor_owners"].get(harm["name"])
                            or f"{harm['name']} owner"})
        for c in rest:
            if c["state"] in ("unknown", "changed", "conflict") or c["held"]:
                blocked.append({"reason": f"{c['label']}: {c['reason']}", "resolver": c["administrator"]})

        asset = body["asset_name"]
        if decision == "cancelled":
            headline = "Cancelled · nothing was handed off"
        elif decision == "closed":
            headline = f"Closed · retired and signed off by {self.ws.ext('base').who(view.tenant.id, run.signed['by'])}"
        elif facts.collateral:
            headline = f"Stopped · {facts.collateral[0]['name']} was affected by a change"
        elif decision == "reopened":
            headline = (f"Activity returned after retirement. We reopened {record.number} and preserved the earlier "
                        "record." if run.reopened["kind"] == "activity" else
                        f"Reopened {record.number} · the earlier record is preserved")
        elif decision == "draft":
            headline = f"Draft · {len(checks)} checks proposed · not approved"
        elif decision in ("retired_verified_in_scope", "retired_with_obligations"):
            n = len(facts.obligations)
            headline = (f"Retired · confirmed for the checks in its plan · {n} item{'' if n == 1 else 's'} remain{'s' if n == 1 else ''}"
                        if n else f"Retired · confirmed for the checks in its plan as of {_stamp(run.retired_at)}")
        elif decision == "checklist_complete" or not independent:
            headline = (f"Retirement checklist · {len(done)} of {len(checks)} reported · not independently verified")
        elif decision == "observing":
            until = max(c["waiting_until"] for c in rest)
            headline = f"Access cut off · waiting for a report past {until}"
        elif rest and all(c["state"] == "unknown" for c in rest):
            headline = "Known paths ended · " + _names(c["label"] for c in rest) + " unknown"
        else:
            headline = f"Retirement incomplete · {len(done)} of {len(checks)} confirmed"
        if decision == "draft":
            summary = f"Draft. {len(checks)} checks proposed. Nothing has been handed off."
        elif decision in ("retired_verified_in_scope", "retired_with_obligations", "checklist_complete", "closed"):
            summary = ("The agent can no longer operate within the checked scope. " if independent else
                       "Every check is reported. Nothing is called verified on this plan. ") + self._remains(facts.obligations)
        else:
            summary = f"{len(done)} of {len(checks)} checks {word}. " + (
                f"{_names(c['label'] for c in rest)} still need{'s' if len(rest) == 1 else ''} a current report." if rest
                else "Nothing is waiting for a decision.")

        holds = []
        for spec in specs:
            for hold in run.holds.get(spec["key"], []):
                s = states[spec["key"]]
                latest = _last(x for x in run.readings if x["control"] == spec["key"] and x["counted"]
                               and x["kind"] in ("state", "unobservable"))
                applied = ("unknown" if latest and latest["kind"] == "unobservable" else
                           "confirmed" if latest and latest["result"] == "held" else "requested")
                holds.append({**{k: hold[k] for k in ("check", "item", "basis", "custodian", "placed_by", "review_on",
                                                       "note", "placed_at", "complete", "missing")},
                              "applied": applied, "settled": s["state"] == "verified"})
        notices = list(run.notices)
        if owner["status"] not in ("active", "on_leave") and facts.escalated and facts.escalated.name:
            notices.append({"kind": "escalation", "to": facts.escalated.name, "at": _stamp(now), "sent": False,
                            "text": f"{owner['name']} has left. {record.number} needs someone who decides."})
        for o in facts.obligations:
            if o["overdue"]:
                notices.append({"kind": "escalation", "to": o["escalated_to"], "at": _stamp(now), "sent": False,
                                "text": f"{o['item']}: the check-back due {o['review_on']} has passed. Nothing was "
                                        "assumed gone and nothing was accepted by default."})
        suppression = None
        for spec in specs:
            back = run.restored.get(spec["key"])
            if back and spec["manifest"] and states[spec["key"]]["state"] != "verified":
                suppression = {"check": spec["ref"], "entries": len(spec["manifest"]["owned"]),
                               "digest": spec["manifest"]["digest"], "back": back["back"], "reported_by": back["source"],
                               "text": "Keep the restored copy apart from service until the list of entries already "
                                       "removed has been applied to it, then ask for a fresh, complete inventory."}
        frozen = []
        if decision != "cancelled" and an.decisions is not None:
            for request in an.decisions.requests.values():
                if request.effective_state(an.today) in PENDING and request.body.get("asset_key") == body["asset_key"]:
                    frozen.append({"id": request.id, "state": request.effective_state(an.today),
                                   "console": f"/#/requests/{request.id}",
                                   "next_step": "Cancel or withdraw it. This system is being retired, so no new access "
                                                "is approved for it."})
        refs = {spec["key"]: spec for spec in specs}
        public = ("id", "source", "kind", "result", "occurred_at", "collected_at", "covers_through", "until", "evidence",
                  "attested_by", "excludes", "basis", "custodian", "generation", "item", "counted", "why", "proves",
                  "does_not_prove", "via")
        readings = [{**{k: r.get(k) for k in public}, "check": refs[r["control"]]["ref"] if r["control"] in refs else None,
                     "label": refs[r["control"]]["label"] if r["control"] in refs else None,
                     "entries": len(r["items"]) if r.get("items") is not None else None} for r in run.readings]
        names = {e.actor: e.actor_name for e in record.events if getattr(e, "actor_name", None)}
        base = self.ws.ext("base")

        def says(key: str | None) -> str | None:
            return base.who(view.tenant.id, key, names.get(key)) if key else None

        history = []
        for e in record.events:
            made = base.recorded(view.tenant.id, e)
            history.append({"at": iso(e.at), "type": e.kind, "by": e.actor, "by_says": made.by_says,
                            "recorded_at": made.recorded_at, "text": self._told(e, refs),
                            "rows": ([self._row_says(row, refs) for row in e.payload["rows"]]
                                     if e.kind == "retirement_readings" else [])})
        for c in checks:
            # Every time this check was read: what its system said, when, and who brought the report in.
            c["history"] = [{"observed_at": r["occurred_at"], "taken_at": r["collected_at"],
                             "recorded_at": r.get("recorded_at"), "source": r["source"], "kind": r["kind"],
                             "result": r["result"], "accepted": r["counted"], "why_not": r["why"],
                             "brought_in_by": says(r.get("by")), "via": r.get("via")}
                            for r in run.readings if r["control"] == c["key"] and r["kind"] in ON_A_CHECK]
            c["decided"] = self._decided(run, refs[c["key"]], states[c["key"]])
        dated = self.ws.destructions.until_reports(view, record.id)
        obligations = []
        for o in facts.obligations:
            o = dict(o)
            key = next(spec["key"] for spec in specs if spec["ref"] == o["check"])
            if o["kind"] == "recoverable":
                residual = run.residuals[key]
                o["recoverable_until"] = one_date([{"date": residual["review_on"], "source": residual["placed_by"],
                                                    "where": record.number}, *dated.get(key, [])])
            else:
                o["recoverable_until"] = None
            o["rule_says"] = self.ws.ext("disposal").rule_says(view.tenant.id, o["basis"])
            obligations.append(o)
        approved = dict(facts.approval, by_says=says(facts.approval["by"]))
        # A reviewer who rejected the plan is never named as the person who approved it.
        standing, reviewer = facts.approval["state"], approved["by_says"]
        people = {"asked": says(record.by), "decides": owner["name"],
                  "approved": reviewer if standing in ("current", "stale", "expired") else None,
                  "rejected": reviewer if standing == "rejected" else None,
                  "plan_says": {
                      "none": "Plan approved by: nobody yet.",
                      "current": f"Plan approved by {reviewer}.",
                      "rejected": f"Plan rejected by {reviewer}. Nobody has approved it.",
                      "stale": f"An earlier version of the plan was approved by {reviewer}. The plan has changed "
                               "since, and nobody has approved it as it stands.",
                      "expired": f"Plan approved by {reviewer}. That approval has lapsed."}[standing],
                  "signed": says(run.signed["by"]) if run.signed else None,
                  "says": "The person who decides answers for the system. The approver approves the plan and is "
                          "never the person who asked."}
        chronology = self._chronology(record, run, refs, history, obligations, says)
        manage, review = ctx.allows("retirement.manage"), ctx.allows("retirement.review")
        approval = facts.approval["state"]
        offers: list[str] = []
        working = decision not in ("cancelled",)
        if manage and working:
            if facts.changed or owner["status"] not in ("active", "on_leave"):
                offers.append("revise")
            if approval == "current" and decision not in ("closed",) and not facts.collateral:
                offers.append("hand_off")
            offers.append("readings")
            if entitlements.includes(view.tenant.edition, "connectors") and self.ws.connectors.verifying(view.tenant.id):
                offers.append("collect")             # a connected adapter can read the checks its system governs
            if not run.handed_off and decision in ("draft", "incomplete"):
                offers.append("cancel")
        if review and working and ctx.principal != record.by:
            if approval != "current" and not facts.changed and decision not in ("closed",) \
                    and owner["status"] in ("active", "on_leave") and (rest or decision in ("draft", "reopened")):
                offers.append("approve")
            if decision == "retired_verified_in_scope":
                offers.append("sign")
        if decision == "cancelled":
            nexts = []
        elif facts.changed:
            nexts = ["revise_plan"]
        elif owner["status"] not in ("active", "on_leave"):
            nexts = ["name_decision_owner"]
        elif facts.collateral:
            nexts = ["check_other_services", "export_status"]
        elif decision == "draft" or (approval != "current" and rest):
            nexts = ["approve_plan"]
        elif decision == "reopened":
            nexts = ["investigate_activity", "approve_plan", "request_evidence"]
        elif decision == "retired_verified_in_scope":
            nexts = ["sign_off", "export_status"]
        elif decision in ("retired_with_obligations", "checklist_complete", "closed"):
            nexts = ["review_obligations", "export_status"] if facts.obligations else ["export_status"]
        else:
            nexts = ["hand_off", "request_evidence"] + (
                ["decide_data"] if any(c["path"] == "data" for c in rest) else []) + ["export_status"]
        reasons = ["A retirement case disposes of nothing. Disposal is planned on a case of its own, from this "
                   "one, and DeputyGuard disposes of nothing there either."]
        retired = decision in ("retired_verified_in_scope", "retired_with_obligations", "closed")
        if not retired:
            reasons.append("The system is not retired with its checks confirmed.")
        reasons += [f"{h['item']} is under a hold ({h['basis'] or 'no basis recorded'}). A held item is not disposed of."
                    for h in holds]
        reasons += [f"{o['item']} is still recoverable until {o['recoverable_until']['date']}; {o['custodian']} "
                    "holds it." for o in obligations if o["kind"] == "recoverable"]
        reasons.append("Irreversible work needs the exact disposal list cleared by an independent approver, an out-of-service "
                       "case with its checks confirmed or current evidence, current proof of disposal for every target "
                       "and an independent "
                       "sign-off.")
        premium = entitlements.includes(view.tenant.edition, "destroy")     # said once, in plan_sentence
        destructions = self.ws.destructions
        planned = (destructions.brief(view, an, facts.agent)
                   if facts.agent is not None and destructions.has_cases(view.tenant.id) else None)
        out = dict(
            context=self.ws._context(view, f"/#/retirement/{record.id}"), id=record.id, number=record.number,
            revision=len(record.events), asset=AssetName(id=facts.agent.id if facts.agent else None, name=asset),
            reason=body["reason"], requested_by=record.by, requested_at=iso(record.at),
            requested_through=record.client, decision_owner=owner,
            escalated_to=facts.escalated if owner["status"] not in ("active", "on_leave") else None,
            decision=decision, generation=run.generation, previous_generations=list(run.previous), headline=headline,
            summary=summary, as_of=_stamp(now), retired_at=_stamp(run.retired_at) if run.retired_at else None,
            verdicts=self._verdicts(run, specs, states),
            plan={"revision": run.revision, "digest": plan_digest(run.base, run.items),
                  "current_digest": facts.current_digest, "changed": facts.changed, "changes": facts.changes,
                  "policy": POLICY, "approval": approved},
            checks=checks, blocked_by=blocked, obligations=obligations, holds=holds,
            recorded_in_quarantine=self._undeclared(view, an, facts.agent, run) if decision != "cancelled" else [],
            other_services_affected=run.base["affected"],
            survivors=[{"name": s["survivor"], "status": "healthy" if states[s["key"]]["state"] == "verified" else
                        "failed" if states[s["key"]]["contradicted"] else "unverified"} for s in specs if s["survivor"]],
            collateral_impact=facts.collateral, preserve=run.base["preserve"],
            cannot_verify_yet=run.base["cannot_verify"], never_done_here=list(NEVER_DONE_HERE),
            activity=run.activity, investigate=list(run.investigate), suppression=suppression, frozen_requests=frozen,
            handoffs=list(run.handoffs), notices=notices, readings=readings, history=history,
            milestones=list(run.milestones), records=[dict(r) for r in run.records], certificate_issued=False,
            destruction={"available": premium and retired, "reasons": reasons,
                         "case": planned.model_dump() if planned else None,
                         "preview": f"/#/destruction/new/{facts.agent.id}" if facts.agent is not None else None},
            verification={"in_plan": entitlements.includes(view.tenant.edition, "verified_retirement"),
                          "note": self._plan_note(view)},
            next_actions=nexts, can={"manage": manage, "review": review}, offers=offers, status_report="",
            plan_sentence=plan_sentence(view.tenant.edition), people=people, chronology=chronology,
            simulation=SIMULATION)
        out["status_report"] = self._report(out, independent)
        return RetirementView(**out)

    @staticmethod
    def _decided(run: _Run, spec: dict, state: dict) -> str | None:
        """What was decided about something it leaves behind, in a sentence. Never the bare word confirmed."""
        if spec["path"] != "data" or spec["desired"] != "settled":
            return None
        key, said = spec["key"], state["disposition"]
        if state["state"] != "verified":
            return "Not decided yet."
        if said == "retained_under_hold":
            hold = run.holds[key][0]
            return (f"Decided: kept under a hold ({hold['basis'] or 'no basis recorded'}). "
                    f"{hold['custodian'] or hold['placed_by']} holds it. It is not disposed of.")
        if said == "recoverable":
            kept = run.residuals[key]
            return (f"Decided: left with {kept['custodian']}, who can still recover it until {kept['review_on']}. "
                    "It is not disposed of.")
        if said == "transferred":
            return f"Decided: custody handed to {run.transfers[key]['custodian']}. It is theirs to keep or dispose of."
        return f"Decided: removed. {spec['authority']} reported it gone."

    @staticmethod
    def _row_says(row: dict, refs: dict) -> str:
        """One imported row in a sentence: which check, which system, what it said."""
        spec = refs.get(row.get("control"))
        name = f"{spec['ref']} {spec['label']}" if spec else (row.get("item") or "The case")
        kind, source, result = row["kind"], row["source"], row.get("result")
        if kind == "item":
            return (f"Declared: {row['item']} ({KIND_WORDS.get(result, result).lower()}), said to be governed by "
                    f"{source}.")
        if kind == "inventory":
            return f"{name}: {source} gave a {result} list of {len(row.get('items') or [])} entries."
        if kind == "unobservable":
            return f"{name}: {source} could not be read ({result})."
        if kind == "acknowledgment":
            return f"{name}: {source} acknowledged the request. That is not a report of the result."
        if kind == "hold":
            return f"{name}: {source} placed a hold" + (f" ({row['basis']})" if row.get("basis") else "") + "."
        if kind == "hold_released":
            return f"{name}: {source} lifted its hold."
        if kind == "residual":
            return (f"{name}: {source} says it can still be recovered"
                    + (f" until {row['until']}" if row.get("until") else "")
                    + (f"; {row['custodian']} holds it" if row.get("custodian") else "") + ".")
        if kind == "transfer":
            return f"{name}: {source} says custody went to {row.get('custodian') or 'nobody named'}."
        if kind == "restored":
            return f"{name}: {source} reports a copy restored."
        if kind in ("succeeded", "denied"):
            return f"{source} reported activity: {result}."
        return f"{name}: checked, and it was {result}. Reported by {source}."

    def _chronology(self, record: CaseRecord, run: _Run, refs: dict, history: list, obligations: list, says) -> list:
        """The case in order of when each thing happened, with when it was stored kept beside it."""
        kinds = {"retirement_requested": "fact", "retirement_revised": "fact", "retirement_decided": "decision",
                 "retirement_task": "handoff", "retirement_signed": "decision", "retirement_cancelled": "decision"}
        rows = [{"at": h["at"], "kind": kinds[h["type"]], "text": h["text"], "who": h["by_says"], "source": None,
                 "recorded_at": h["recorded_at"]} for h in history if h["type"] in kinds]
        rows += [{"at": r["occurred_at"], "kind": "evidence", "text": self._row_says(r, refs),
                  "who": says(r.get("by")), "source": r["source"], "recorded_at": r.get("recorded_at")}
                 for r in run.readings]
        rows += [{"at": f"{o['review_on']}T00:00:00Z", "kind": "due", "who": None, "source": None, "recorded_at": None,
                  "text": f"A check of {o['item']} is due. {o['custodian']} holds it."}
                 for o in obligations if o["review_on"]]
        return sorted(rows, key=lambda r: r["at"])

    def _undeclared(self, view: View, an, agent: Agent | None, run: _Run) -> list[dict]:
        """What its quarantine case keeps that nobody has declared on this case yet, matched by name."""
        if agent is None or not agent.key:
            return []
        declared = {i["spec"]["key"] for i in run.items}
        return [k for k in self.ws.quarantines.kept(view, an, agent) if f"item:{_slug(k['item'])}" not in declared]

    @staticmethod
    def _told(event, refs: dict) -> str:
        kind, p = event.kind, event.payload
        label = lambda key: refs[key]["label"] if key in refs else key      # noqa: E731
        if kind == "retirement_task":
            said = {"requested": "handed to its administrator", "acknowledged": "acknowledged by its administrator",
                    "no_response": "no response; the outcome is unknown",
                    "reconcile": "a fresh report was asked for before anything is asked again",
                    "applied": "the earlier request had been applied; nothing was asked again"}[p["state"]]
            return f"{label(p['control'])}: {said}. Nothing was sent by DeputyGuard, and this confirms nothing."
        if kind == "retirement_readings":
            n = len(p["rows"])
            return f"{n} system report{'' if n == 1 else 's'} imported, taken at {p['collected_at']}."
        if kind == "retirement_decided":
            return ("Plan approved" if p["decision"] == "approve" else "Plan rejected") + f" ({p['digest'][:19]}…)." + (
                f" {p['note']}" if p.get("note") else "")
        if kind == "retirement_revised":
            return "Plan revised to what the sources show now." + (
                f" {p['owner_name']} decides for this case." if p.get("owner_name") else "")
        if kind == "retirement_signed":
            return f"Signed off. {p['note']}"
        if kind == "retirement_cancelled":
            return f"Cancelled before anything was handed off. {p['note']}"
        return HISTORY.get(kind, kind) + "."

    @staticmethod
    def _report(v: dict, independent: bool) -> str:
        lines = [f"{(v['asset'].name or 'A system with no name').upper()}    Case {v['number']}    version {v['generation']}",
                 v["headline"], f"Requested by: {v['requested_by']}    Decides: {v['decision_owner']['name']}",
                 f"As of {v['as_of']}. Reason: {v['reason']}", v["summary"], ""]
        lines += [f"{name.capitalize()}: {v['verdicts'][name]['state'].replace('_', ' ')}. {v['verdicts'][name]['text']}"
                  for name in ("execution", "access", "data", "coverage")]
        done = [c for c in v["checks"] if c["state"] in ("verified", "reported")]
        rest = [c for c in v["checks"] if c["state"] not in ("verified", "reported")]
        lines += ["", "CONFIRMED" if independent else "REPORTED"]
        lines += [f"  {c['ref']}  {c['label']} (by {c['authority']})" for c in done] or ["  Nothing yet."]
        lines.append("STILL OPEN")
        lines += [f"  {c['ref']}  {c['label']}: {c['reason']}" for c in rest] or ["  Nothing."]
        if v["other_services_affected"]:
            lines.append("OTHER SERVICES")
            lines += [f"  {a['name']}: {a['because']}" for a in v["other_services_affected"]]
        lines.append("WHAT REMAINS")
        lines += [f"  {o['item']}: {o['kind']}; {o['custodian']}; check back {o['review_on']}"
                  + (" (overdue)" if o["overdue"] else "") for o in v["obligations"]] or ["  Nothing recorded."]
        approval = v["plan"]["approval"]
        lines += ["", "NEXT: " + " | ".join(NEXT_WORDS.get(a, a.replace("_", " ")) for a in v["next_actions"]),
                  f"Plan {v['plan']['digest'][:19]}… revision {v['plan']['revision']}; approval {approval['state']}"
                  + (f" by {approval['by']}" if approval["by"] else "") + ".",
                  "Disposal: " + v["destruction"]["reasons"][0], "", SIMULATION]
        return "\n".join(lines)

    # -- reads --

    def status(self, ctx: AuthContext, case_id: str) -> RetirementView:
        view, an = self.ws._open(ctx)
        record, run, _ = self._load(view, case_id)
        return self._view(ctx, view, an, record, run)

    def _rows(self, ctx: AuthContext, view: View, an) -> list[RetirementView]:
        cases, plans = self._log(view.tenant.id)
        return [self._view(ctx, view, an, record, self._replay(view, record, plans, view.now))
                for record in sorted(cases.values(), key=lambda r: r.seq, reverse=True)]

    def cases_list(self, ctx: AuthContext) -> RetirementsPage:
        view, an = self.ws._open(ctx)
        rows = [RetirementRow(id=v.id, number=v.number, asset=v.asset, decision=v.decision, headline=v.headline,
                              generation=v.generation, console=f"/#/retirement/{v.id}")
                for v in self._rows(ctx, view, an)]
        return RetirementsPage(context=self.ws._context(view, "/#/requests"), cases=rows,
                               can_request=ctx.allows("retirement.manage"), plan_note=self._plan_note(view),
                               simulation=SIMULATION)

    def _on(self, view: View, an, agent: Agent) -> RetirementView | None:
        """The newest case on this asset that was not cancelled."""
        cases, plans = self._log(view.tenant.id)
        for record in sorted(cases.values(), key=lambda r: r.seq, reverse=True):
            if record.body["asset_key"] != agent.key:
                continue
            v = self._view(view.ctx, view, an, record, self._replay(view, record, plans, view.now))
            if v.decision != "cancelled":
                return v
        return None

    def brief(self, view: View, an, agent: Agent) -> CaseBrief | None:
        v = self._on(view, an, agent)
        return None if v is None else CaseBrief(id=v.id, number=v.number, state=v.decision, headline=v.headline,
                                                console=f"/#/retirement/{v.id}")

    def retiring(self, view: View, an, agent: Agent | None) -> bool:
        """Whether new access for this asset is frozen: it has a retirement case that was not cancelled."""
        if agent is None or not agent.key:
            return False
        cases, plans = self._log(view.tenant.id)
        return any(r.body["asset_key"] == agent.key and self._replay(view, r, plans, view.now).cancelled is None
                   for r in cases.values())

    def notes(self, ctx: AuthContext, view: View, an) -> list[CaseNote]:
        notes = []
        for v in self._rows(ctx, view, an):
            if v.decision in ("cancelled", "closed"):
                continue
            overdue = [o for o in v.obligations if o["overdue"]]
            rest = [c["label"] for c in v.checks if c["state"] not in ("verified", "reported")]
            if v.collateral_impact:
                kind, step, detail = "collateral_impact", "Check the affected service with its owner", v.collateral_impact[0]["text"]
            elif v.decision == "reopened":
                kind, step = "reopened", "See what came back, have the plan approved again and ask for fresh reports"
                detail = v.milestones[-1]["text"] if v.milestones else "The earlier record is kept and superseded."
            elif overdue:
                kind, step = "obligation_overdue", "Ask its custodian what happened to it"
                detail = (f"{overdue[0]['item']}: the check-back due {overdue[0]['review_on']} has passed. Nothing was "
                          f"assumed gone. {overdue[0]['escalated_to']} decides what happens next.")
            elif v.plan["changed"]:
                kind, step, detail = "plan_changed", "Check the plan against what changed", " ".join(v.plan["changes"][:2])
            elif v.decision == "draft":
                kind, step, detail = "draft", "Have the plan approved", "Drafted. Nothing has been handed off."
            elif v.decision == "observing":
                kind, step = "observing", "Ask the resource for a report past the time shown"
                detail = "Access already handed out may still work. Time passing confirms nothing."
            elif v.decision == "incomplete":
                kind, step = "incomplete", "Ask for the reports that are missing"
                detail = "Still open: " + _names(rest[:3]) + ("." if len(rest) <= 3 else f" and {len(rest) - 3} more.")
            else:
                kind = "retired"
                step = ("Check what remains on its date" if v.obligations else
                        "Have an approver sign it off" if v.decision == "retired_verified_in_scope" else "Export the status")
                detail = v.summary
            notes.append(CaseNote(id=v.id, number=v.number, state=kind, title=f"{v.number} · {v.asset.name}: {v.headline}",
                                  detail=detail, next_step=step, asset=v.asset, console=f"/#/retirement/{v.id}"))
        return sorted(notes, key=lambda n: (NOTE_ORDER[n.state], n.number))

    # -- a draft, its plan and the approval --

    def request(self, ctx: AuthContext, **raw) -> RetirementView:
        """Record a draft case with its plan. Nothing can be handed off until someone else approves that plan."""
        view, an = self.ws._open(ctx, "retirement.manage")
        ws = self.ws
        key = raw.get("operation_key")
        if not isinstance(key, str) or not KEY.fullmatch(key):
            raise InvalidRequest("operation_key must be 1 to 64 letters, digits, dots, colons, underscores or hyphens.")
        case_id = make_id("ret", view.tenant.id, ctx.principal, key)
        digest = "sha256:" + sha256(canonical_json(raw))
        cases, plans = self._log(view.tenant.id)
        if case_id in cases:
            if cases[case_id].digest != digest:
                raise KeyConflict()
            return self.status(ctx, case_id)
        if screen(raw):
            raise InvalidRequest("A case never carries a credential. Describe the reason without the secret.")
        reason = ws.typed_text(raw.get("reason"), "reason", 400)
        agent = ws._agent(view, raw.get("asset_id"))
        if not agent.key:
            raise InvalidRequest("Only a registered system can be retired here.")
        accountable = an.accountable(agent)
        people = {p.id: p for p in view.p.people.values()}
        owner = (ws.person_on_roster(view, an, raw["decision_owner_id"]) if raw.get("decision_owner_id") is not None
                 else people.get(accountable.person_id) if accountable else None)
        if owner is None:
            raise InvalidRequest("Name the person who decides: the system has no accountable owner on the current "
                                 "roster, and nothing is retired with nobody answerable for it.")
        runs = {r.id: self._replay(view, r, plans, view.now) for r in cases.values()}
        if any(r.body["asset_key"] == agent.key and runs[r.id].cancelled is None for r in cases.values()):
            raise CaseRefused("case_open", "This system already has a retirement case. Evidence that it came back "
                                           "reopens that case; a second one is never opened beside it.")
        working = sum(1 for r in cases.values() if runs[r.id].cancelled is None and runs[r.id].retired_at is None)
        if view.tenant.edition == "Free" and working >= 1:
            raise entitlements.exceeded(
                "Free", "open_cases", "The Free plan keeps one retirement checklist at a time. The one being worked "
                "stays open and readable; nothing was recorded for this one.", cap=1, used=working)
        now = self.inv.clock()
        body = {"asset_key": agent.key, "asset_name": agent.display_name or agent.key, "reason": reason,
                "owner_ref": owner.person_id, "owner_name": owner.display_name}
        self.inv.store.append_event(
            view.tenant.id, "retirement_requested", subject=case_id, actor=ctx.principal, at=now,
            payload={"key": key, "digest": digest, "client": ctx.client,
                     "number": next_number(self.inv.store, view.tenant.id), "body": body,
                     "base": self._base(view, an, agent)})
        return self.status(ctx, case_id)

    def _record_step(self, ctx: AuthContext, case_id: str, permission: str, kind: str, build, *,
                     expected_revision: int | None = None):
        """Check a step against the case as it stands now, and record it only if it is allowed."""
        view, an = self.ws._open(ctx, permission)
        record, run, plans = self._load(view, case_id)
        if run.cancelled:
            raise NotPending("This case was cancelled. Open a new one if it is needed.")
        if expected_revision is not None and expected_revision != len(record.events):
            raise StaleRevision()
        facts = self._facts(view, an, record, run)
        payload = build(view, an, record, run, facts)
        if payload is None:
            return self._view(ctx, view, an, record, run)
        now = self.inv.clock()
        self.inv.store.append_event(view.tenant.id, kind, subject=record.id, actor=ctx.principal, at=now,
                                    payload=payload)
        return self.status(ctx, case_id)

    def revise(self, ctx: AuthContext, case_id: str, expected_digest: str, decision_owner_id: str | None = None):
        """Take the plan to what the sources show now, or name who decides. An approval of the old plan stops counting."""
        def build(view, an, record, run, facts):
            if expected_digest != facts.current_digest:
                raise StaleRevision()
            owner = self.ws.person_on_roster(view, an, decision_owner_id) if decision_owner_id is not None else None
            if not facts.changed and owner is None:
                raise NotPending("Nothing has changed since the plan was written.")
            current = self._base(view, an, facts.agent) if facts.agent is not None else run.base
            return {"base": current, "owner_ref": owner.person_id if owner else None,
                    "owner_name": owner.display_name if owner else None}
        return self._record_step(ctx, case_id, "retirement.manage", "retirement_revised", build)

    def decide(self, ctx: AuthContext, case_id: str, expected_digest: str, decision: str, note: str | None = None):
        """A reviewer approves or rejects the exact plan that was read. Never the drafter, and never an MCP caller."""
        if decision not in ("approve", "reject"):
            raise InvalidRequest("decision must be approve or reject.")
        said = self.ws.typed_text(note, "note", 300, required=decision == "reject")

        def build(view, an, record, run, facts):
            if ctx.principal == record.by:
                raise SelfApproval("The person who drafted this plan cannot approve it. Someone else has to.")
            if run.signed and run.signed["generation"] == run.generation:
                raise NotPending("This case is signed off.")
            if facts.changed:
                raise CaseRefused("plan_changed", "What the sources show has changed since this plan was written. "
                                                  "Revise it first; the old plan cannot be approved.")
            if facts.owner["status"] not in ("active", "on_leave"):
                raise CaseRefused("no_decision_owner", f"{facts.owner['name']}, who decides for this case, has left. "
                                                       "Name someone on the current roster first.")
            if expected_digest != plan_digest(run.base, run.items):
                raise StaleRevision()
            return {"decision": decision, "digest": expected_digest, **({"note": said} if said else {})}
        return self._record_step(ctx, case_id, "retirement.review", "retirement_decided", build)

    # -- hand-offs and receipts --

    @staticmethod
    def _may_hand_off(run: _Run, facts: _Facts, spec: dict) -> None:
        state = facts.states[spec["key"]]
        if facts.preserved and spec["path"] == "data":
            # Before every other rule, on every plan, and for a retry as for a first request.
            raise CaseRefused("preservation_required",
                              f"{PRESERVE_TEXT} Nothing of this system's is handed off for disposal, a retry "
                              "included. Stopping it and removing its access are not affected.")
        if state["held"]:
            raise CaseRefused("held", f"\"{spec['label']}\" is under a hold. Nothing is handed off for it, a retry "
                                      "included, until whoever placed the hold lifts it.")
        if state["state"] == "changed":
            raise CaseRefused("target_changed", "The target is not the one the plan approved. Revise the plan first.")
        if facts.changed:
            raise CaseRefused("plan_changed", "What the sources show has changed since the plan was approved. "
                                              "Revise it and have it approved again.")
        if facts.approval["state"] == "expired":
            raise CaseRefused("approval_expired", "The approval has lapsed. Have the plan approved again.")
        if facts.approval["state"] != "current":
            raise CaseRefused("not_approved", "Nothing is handed off until someone who did not draft this plan has "
                                              "approved it as it stands.")
        if facts.collateral:
            raise CaseRefused("collateral_impact", "Another service was affected by a change. Nothing more is handed "
                                                   "off until its owner has looked.")

    def task(self, ctx: AuthContext, case_id: str, control: str, operation_key: str, state: str = "requested"):
        """Record a hand-off to the named administrator, or what came back. Nothing is sent, and nothing is verified."""
        if state not in TASK_STATES:
            raise InvalidRequest("state must be requested, acknowledged or no_response. A check is confirmed only by "
                                 "a report from its own system.")
        if not isinstance(operation_key, str) or not KEY.fullmatch(operation_key):
            raise InvalidRequest("operation_key is not valid.")
        refused: list = []

        def build(view, an, record, run, facts):
            spec = run.spec(control)
            if spec is None:
                raise NotFound()
            key = spec["key"]
            current = run.tasks.get(key, "not_started")
            if state != "requested":
                if current == "not_started":
                    raise NotPending("Nothing has been handed off for this check yet.")
                return {"control": key, "key": operation_key, "state": state}
            if operation_key in run.keys:
                return None                                  # delivered twice: the original stands
            self._may_hand_off(run, facts, spec)
            if current == "outcome_unknown":
                # The last request has an unknown outcome. Read the current state before anything goes out again.
                since = run.unknown_since.get(key, 0)
                later = [x for x in run.readings if x["control"] == key and x["counted"] and x["seq"] >= since
                         and x["kind"] in ("state", "inventory")]
                if not later:
                    refused.append(True)
                    return None if run.asked.get(key) else {"control": key, "key": operation_key, "state": "reconcile"}
                if facts.states[key]["state"] == "verified":
                    return {"control": key, "key": operation_key, "state": "applied"}
            return {"control": key, "key": operation_key, "state": "requested"}

        result = self._record_step(ctx, case_id, "retirement.manage", "retirement_task", build)
        if refused:
            raise CaseRefused("reconcile_first", "The last request has an unknown outcome. A fresh report was asked "
                                                 "for; nothing is sent again until it arrives.")
        return result

    def _clean_rows(self, run: _Run, tenant_id: str, collected: datetime, rows: list) -> tuple[list[dict], list[dict]]:
        accepted, rejected = [], []
        stamp = iso(collected)
        declared = {i["spec"]["key"] for i in run.items} | {c["key"] for c in run.base["checks"]}
        for number, raw in enumerate(rows, start=1):
            if not isinstance(raw, dict) or not set(raw) <= ROW_FIELDS:
                raise InvalidRequest("A report takes " + ", ".join(sorted(ROW_FIELDS)) + ", and nothing else.")
            lists = {name: raw.get(name) for name in ("items", "owned", "survivors")}
            if screen({k: v for k, v in raw.items() if k not in lists}):
                raise InvalidRequest("A report never carries a credential.")

            def reject(reason: str) -> None:
                rejected.append({"row": number, "reason": reason})

            kind = raw.get("kind") or "state"
            if kind not in ON_A_CHECK + OBLIGATION + ABOUT_THE_CASE:
                reject("unknown_kind")
                continue
            source, result, item = _line(raw.get("source"), 80), _line(raw.get("result"), 200), _line(raw.get("item"), 120)
            if not source or (not result and kind not in OBLIGATION):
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
            bad_list = False
            for name, value in lists.items():
                if value is None:
                    continue
                if not isinstance(value, list) or len(value) > MAX_IDS or len(set(map(str, value))) != len(value) \
                        or not all(isinstance(v, str) and ENTRY.fullmatch(v) for v in value):
                    bad_list = True
            if bad_list:
                reject("bad_identifier_list")
                continue
            if raw.get("attributed", "no") not in ("yes", "no"):
                reject("attributed_must_be_yes_or_no")
                continue
            evidence = raw.get("evidence") or "observation"
            attested_by, excludes = _line(raw.get("attested_by"), 120), _line(raw.get("excludes"), 200)
            if evidence not in EVIDENCE:
                reject("unknown_evidence_class")
                continue
            if evidence == "attestation" and not (attested_by and excludes):
                reject("incomplete_attestation")           # who attests, and what the statement leaves out
                continue
            spec = None
            if kind != "item":
                if kind in ON_A_CHECK + OBLIGATION + ("restored",) or raw.get("control") is not None:
                    spec = run.spec(raw.get("control"))
                    if spec is None:
                        reject("unknown_control")
                        continue
            if kind in OBLIGATION and spec["path"] != "data":
                reject("not_something_it_leaves_behind")
                continue
            if kind == "residual" and source.casefold() != spec["authority"].casefold():
                reject("reported_by_another_system")
                continue
            if kind == "inventory":
                if lists["items"] is None or result.casefold() not in ("complete", "partial"):
                    reject("inventory_needs_items_and_complete_or_partial")
                    continue
                result = result.casefold()
            elif kind == "state":
                result = _canon(spec, result)
            elif kind == "item":
                thing = (result or "").casefold()
                if not item or thing not in (*THINGS, *DATA_THINGS):
                    reject("item_needs_a_name_and_a_kind")
                    continue
                if thing == "entries" and (not lists["owned"] or set(lists["owned"]) & set(lists["survivors"] or [])):
                    reject("entries_need_their_own_list_apart_from_everyone_elses")
                    continue
                if f"item:{_slug(item)}" in declared:
                    reject("already_declared")
                    continue
                declared.add(f"item:{_slug(item)}")
                result = thing
            row = {"control": spec["key"] if spec else None, "source": source, "kind": kind, "result": result,
                   "occurred_at": iso(occurred), "covers_through": iso(through) if through else None, "until": until,
                   "attributed": raw.get("attributed", "no"), "item": item, "items": lists["items"],
                   "owned": lists["owned"], "survivors": lists["survivors"] or ([] if kind == "item" else None),
                   "evidence": evidence if kind in ON_A_CHECK else None, "attested_by": attested_by,
                   "excludes": excludes, "basis": _line(raw.get("basis"), 120),
                   "custodian": _line(raw.get("custodian"), 120), "generation": _line(raw.get("generation"), 80),
                   "operation": _line(raw.get("operation"), 80)}
            row["id"] = make_id("rdg", tenant_id, run.record.id, stamp, canonical_json(row))
            accepted.append(row)
        return accepted, rejected

    def asset_key(self, view: View, case_id: str) -> str:
        """The register key of the asset this case is about."""
        record, _, _ = self._load(view, case_id)
        return record.body["asset_key"]

    def readings(self, ctx: AuthContext, case_id: str, collected_at: str, rows: list,
                 via: str | None = None) -> ReceiptsResult:
        """``via`` says a connected adapter read the source. The service sets it, never a caller."""
        result = self._readings(ctx, case_id, collected_at, rows, via)
        self.ws.notify.dispatch(ctx.tenant_id)      # a case that was reopened alerts its responder at once
        return result

    def _readings(self, ctx: AuthContext, case_id: str, collected_at: str, rows: list,
                  via: str | None = None) -> ReceiptsResult:
        """Import what the governing systems reported. Each receipt is weighed by the rules, never taken on trust."""
        view, an = self.ws._open(ctx, "retirement.manage")
        record, run, plans = self._load(view, case_id)
        if run.cancelled:
            raise NotPending("This case was cancelled. Open a new one if it is needed.")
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
        replayed = any(e.kind == "retirement_readings" and e.payload["collected_at"] == payload["collected_at"]
                       and e.payload["digest"] == payload["digest"] for e in record.events)
        if accepted and not replayed:
            self._replay(view, record, plans, view.now, _Pending("retirement_readings", payload, ctx.principal, now))
            self.inv.store.append_event(view.tenant.id, "retirement_readings", subject=record.id, actor=ctx.principal,
                                        at=now, payload=payload)
        return ReceiptsResult(status="replayed" if replayed else "imported", accepted=len(accepted),
                              rejected=rejected, case=self.status(ctx, case_id))

    # -- how a case ends --

    def sign(self, ctx: AuthContext, case_id: str, expected_revision: int, note: str) -> RetirementView:
        """An independent sign-off. Only on a verified retirement with nothing left outstanding."""
        said = self.ws.typed_text(note, "note", 300)

        def build(view, an, record, run, facts):
            if ctx.principal == record.by:
                raise SelfApproval("The person who drafted this case cannot sign it off. Someone else has to.")
            if facts.decision == "closed":
                raise NotPending("This case is already signed off.")
            if facts.decision == "retired_with_obligations":
                raise CaseRefused("obligations_open", "Something remains under a custodian. A case is signed off as "
                                                      "finished only when nothing is outstanding.")
            if facts.decision != "retired_verified_in_scope":
                raise CaseRefused("not_retired", "Only a retirement that is verified within its checked scope can "
                                                 "be signed off.")
            return {"note": said}
        return self._record_step(ctx, case_id, "retirement.review", "retirement_signed", build,
                                 expected_revision=expected_revision)

    def cancel(self, ctx: AuthContext, case_id: str, expected_revision: int, note: str) -> RetirementView:
        """Stop a case before anything was handed off. Afterwards nothing is put back automatically."""
        said = self.ws.typed_text(note, "note", 300)

        def build(view, an, record, run, facts):
            if run.handed_off:
                raise CaseRefused("changes_made", "Changes were handed off for this case. Stopping here needs its own "
                                                  "approved plan: nothing that was removed is put back automatically.")
            if run.retired_at is not None or run.signed:
                raise NotPending("This case is past the point of cancelling.")
            return {"note": said}
        return self._record_step(ctx, case_id, "retirement.manage", "retirement_cancelled", build,
                                 expected_revision=expected_revision)
