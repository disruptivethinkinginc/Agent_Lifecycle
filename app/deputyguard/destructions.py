"""Destruction cases in a workspace: planning the disposal of what a retired asset leaves behind, and saying
exactly what was shown to be gone.

This is a simulation. DeputyGuard disposes of nothing: a case is

* a manifest worked out from the asset's retirement case, in four lists: what would be destroyed, what is
  revoked or detached, what is preserved, and what cannot be verified;
* a clearance of that exact manifest, by its digest, from someone who did not ask for it;
* proposed disposal tasks for the named custodian of each target, which are recorded and never sent;
* receipts a member imports from the system that governs each target, each with that system's own reference;
* a sign-off by an independent reviewer, which draws a sample document and never a certificate.

Clearance to begin is not proof that anything was disposed of. A target counts as gone only on a current
receipt from its own system, read after the work was cleared. A copy that can still be recovered is tracked to
its date, and the date passing asks for a recheck: it proves nothing. A hold, damage to something shared, a
missing receipt, a changed manifest or a lapsed clearance each withhold the sample. A copy that comes back, or
activity attributed to the asset, supersedes the sample and opens a linked generation; the earlier one is kept.

The manifest is never narrowed by a caller: it is the retirement case's own list, and a receipt for anything
else is refused and reported. Nothing here claims anything about copies nobody declared, or about what a shared
model learned.

Every case is kept as events in the workspace's append-only log and replayed each time it is read.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from pydantic import BaseModel

from . import entitlements
from .authz import AuthContext
from .domain import canonical_json, iso, make_id, parse_timestamp, sha256
from .errors import CaseRefused, InvalidRequest, KeyConflict, NotFound, NotPending, SelfApproval, StaleRevision
from .preservation import PRESERVE_TEXT
from .projection import Agent
from .quarantines import KEY, _line, _names, _Pending, _stamp, next_number
from .redaction import screen
from .retirements import MORE_THINGS, one_date, plan_sentence
from .service import View, valid_id
from .workspace import AssetName, CaseBrief, CaseNote, Context

SIMULATION = ("Simulation. DeputyGuard disposed of nothing in any other system: each task is a proposal for the "
              "named custodian, and each proof of disposal was brought in by a member.")
POLICY = "fixture-destruction-policy-1"
FRESH = timedelta(hours=24)            # how old a receipt may be when it is brought in: a fixture policy
APPROVAL_LIFE = timedelta(days=7)      # how long a clearance lasts: a fixture policy
MAX_IDS = 5000
ENTRY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,79}")
ROW_FIELDS = {"item", "source", "kind", "result", "occurred_at", "ref", "until", "evidence", "attested_by",
              "excludes", "items", "attributed"}
ON_A_ROW = ("state", "inventory", "unobservable")
ABOUT_THE_CASE = ("restored", "succeeded", "denied")
EVIDENCE = ("observation", "confirmation", "attestation")
RETIRED = ("retired_verified_in_scope", "retired_with_obligations", "closed")
WORDS = {
    "disposed": {"disposed", "disposed of", "destroyed", "purged", "deleted", "removed", "gone", "absent",
                 "aged out"},
    "detached": {"detached", "unbound", "removed"},
    "revoked": {"revoked", "disabled", "expired", "removed"},
    "removed": {"removed", "revoked", "deleted", "absent", "gone"},
    "healthy": {"healthy", "working", "ok", "passed"},
    "failed": {"failed", "broken", "not working"},
    "recoverable": {"recoverable", "soft-deleted", "soft deleted", "isolated", "in the recycle bin"},
    "held": {"held", "sealed", "retained", "preserved"},
}
OUTSIDE = [
    {"label": "Copies nobody declared",
     "why": "A copy, export or backup that nobody declared is outside this disposal list. The disposal list is the "
            "retirement case's own list and nothing else."},
    {"label": "What a shared model learned, its adapters and fine-tuning artifacts",
     "why": "Removing a system does not remove what a shared model learned from its data. No provider evidence "
            "about that is held and no claim about it is made. An adapter or tuned copy that exists is declared "
            "on the retirement case like anything else it leaves behind."},
]
NEVER_DONE_HERE = [
    "Nothing is deleted, disposed of, expired or wiped by DeputyGuard. A custodian does the work in their own system.",
    "No credential value is copied, recorded or archived. A credential is revoked at its issuer.",
    "Nothing that is shared is disabled or removed. Only this system's use of it ends.",
    "Nothing is restarted to repeat a check, and nothing that was disposed of is put back from here.",
]
PLAN_NOTE = ("Disposal planning, the disposal list, recovery-window tracking and the sample certificate are part of "
             "the Premium plan. What is known to remain is shown on every plan, and a case that is already open "
             "stays readable and can still be reconciled.")
STATEMENT = ("Each target named here was reported gone, revoked or detached within the checked scope, by the system "
             "that governs it, after the work was cleared. This is scoped to the disposal list named above: it is not a "
             "universal guarantee, it says nothing about copies nobody declared or about what a shared model "
             "learned, and it is not a legal conclusion or a regulatory filing.")
NEXT_WORDS = {"clear": "Have a reviewer clear the disposal list", "hand_off": "Hand each target to its custodian",
              "request_evidence": "Ask each system for current proof of disposal", "wait_for_recheck": "Recheck on the date shown",
              "sign_off": "Have an independent reviewer sign it", "resolve_hold": "Ask whoever placed the hold",
              "check_other_services": "Check the affected service with its owner", "retire_again": "Verify the retirement again",
              "investigate": "See what came back", "export_status": "Export the status"}
HISTORY = {"destruction_requested": "Case drafted", "destruction_decided": "Disposal list reviewed",
           "destruction_task": "Disposal task recorded", "destruction_receipts": "Proof of disposal imported",
           "destruction_signed": "Signed by an independent reviewer", "destruction_cancelled": "Case stopped"}
NOTE_ORDER = {"reopened": 0, "blocked": 1, "recheck_due": 2, "ready_for_sign_off": 3, "draft": 4, "cleared": 5,
              "disposing": 6, "awaiting_recovery_window": 7}
LISTS = ("destroy", "revoke_or_detach", "preserve", "cannot_verify")


class DestructionPreview(BaseModel):
    context: Context
    asset: AssetName
    destroy: list[dict]
    revoke_or_detach: list[dict]
    preserve: list[dict]
    cannot_verify: list[dict]
    manifest_digest: str
    retirement: CaseBrief | None
    checkpoint: dict                     # {state: verified | not_verified, basis, case, verified_at, text}
    blockers: list[str]                  # what stands in the way of a draft, whatever the plan
    open_case: CaseBrief | None
    route: str                           # destruction_planning | premium_required
    can_request: bool
    plan_note: str | None
    never_done_here: list[str]
    changes_nothing: bool
    plan_sentence: str = ""
    simulation: str


class DestructionRow(BaseModel):
    id: str
    number: str
    asset: AssetName
    decision: str
    headline: str
    generation: int
    console: str


class DestructionsPage(BaseModel):
    context: Context
    cases: list[DestructionRow]
    can_request: bool
    plan_note: str | None
    simulation: str


class DestructionView(BaseModel):
    context: Context
    id: str
    number: str
    revision: int
    asset: AssetName
    reason: str
    requested_by: str
    requested_at: str
    requested_through: str
    decision: str                        # draft | cleared | disposing | awaiting_recovery_window | recheck_due |
    disposition: str | None              #   ready_for_sign_off | certified_sample | blocked | reopened |
    assurance: str                       #   partial_disposal | cancelled
    generation: int
    previous_generations: list[int]
    headline: str
    summary: str
    as_of: str
    route: str
    monitoring: dict
    retirement: dict
    checkpoint: dict
    manifest: dict
    approval: dict
    blocked_by: list[dict]
    recovery: list[dict]
    collateral_impact: list[dict]
    cannot_verify: list[dict]
    never_done_here: list[str]
    withheld_because: list[str]
    handoffs: list[dict]
    notices: list[dict]
    receipts: list[dict]
    activity: list[dict]
    investigate: list[str]
    history: list[dict]
    milestones: list[dict]
    records: list[dict]
    certificate_issued: bool             # whether a current sample exists. No certificate is ever issued here.
    next_actions: list[str]
    can: dict[str, bool]
    offers: list[str]
    status_report: str
    plan_sentence: str                   # the one thing a case says about the subscription
    plain: dict                          # what has happened and what has not, in order, in plain sentences
    clearances: list[dict]               # every decision on the list: who, when, the list they saw, any condition
    people: dict                         # who asked, who cleared, who signed: by name
    retention: list[dict]                # records this system leaves that a retention rule still keeps
    outside_copies: list[dict]           # copies a vendor or an AI provider holds: outside this list
    chronology: list[dict]               # in order of when each thing happened, with when it was stored
    simulation: str


class DestructionReceipts(BaseModel):
    status: str                          # imported | replayed
    accepted: int
    rejected: list[dict]
    case: DestructionView


class CertificateAnswer(BaseModel):
    context: Context
    id: str
    number: str
    issued: bool                         # whether a current sample exists for this generation
    withheld_because: list[str]
    certificate: dict | None
    earlier: list[dict]                  # superseded samples, kept
    monitoring: dict
    simulation: str


@dataclass
class CaseRecord:
    id: str
    number: str
    key: str
    digest: str
    body: dict
    checkpoint: dict
    by: str
    client: str
    at: datetime
    seq: int
    events: list = field(default_factory=list)


@dataclass
class _Turn:
    """The retirement case under this one was reopened: shaped like an event so it sorts into the timeline."""

    seq: int
    at: datetime
    text: str
    kind: str = "retirement_reopened"


@dataclass
class _Run:
    """One case replayed from its events as far as a given moment."""

    record: CaseRecord
    edition: str
    approvals: list = field(default_factory=list)
    cleared_at: datetime | None = None   # the first clearance of this generation
    cleared_full: datetime | None = None  # when the whole list was first cleared, this generation
    cleared_part: dict = field(default_factory=dict)   # item key -> when it was first cleared on its own
    tasks: dict = field(default_factory=dict)
    keys: dict = field(default_factory=dict)
    handoffs: list = field(default_factory=list)
    receipts: list = field(default_factory=list)
    row_floor: dict = field(default_factory=dict)
    floor: int = 0                       # receipts before this one belong to an earlier generation
    generation: int = 1
    previous: list = field(default_factory=list)
    reopened: dict | None = None
    signed: dict | None = None
    records: list = field(default_factory=list)
    stopped: dict | None = None
    notices: list = field(default_factory=list)
    activity: list = field(default_factory=list)
    investigate: list = field(default_factory=list)
    milestones: list = field(default_factory=list)
    ended_at: datetime | None = None     # when the plan stopped including this, if it has

    def certified(self) -> bool:
        return self.signed is not None and self.signed["generation"] == self.generation

    def since(self, key: str | None) -> datetime | None:
        """When work on one item was cleared to begin, or None. A clearance of part of the list covers that part."""
        times = [t for t in (self.cleared_full, self.cleared_part.get(key)) if t is not None]
        return min(times) if times else None


def _last(items):
    out = None
    for item in items:
        out = item
    return out


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-") or "item"


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _canon(expects: str, word: str) -> str:
    """What a governing system might call the outcome this target is waiting for."""
    said = word.casefold()
    if expects == "disposed":
        if said.startswith("recoverable") or said in WORDS["recoverable"]:
            return "recoverable"
        return next((c for c in ("disposed", "held") if said in WORDS[c]), word)
    if expects == "healthy":
        return next((c for c in ("healthy", "failed") if said in WORDS[c]), word)
    return expects if said in WORDS.get(expects, {expects}) else word


class Destructions:
    def __init__(self, workspace) -> None:
        self.ws, self.inv = workspace, workspace.inv

    # -- the retirement case under it --

    def _retirement(self, view: View, an, agent: Agent | None, case_id: str | None = None):
        """The retirement case a destruction is planned from: (record, run, facts), or None. Never its view."""
        ret = self.ws.retirements
        cases, plans = ret._log(view.tenant.id)
        if case_id is not None:
            chosen = [cases[case_id]] if case_id in cases else []
        else:
            chosen = [r for r in sorted(cases.values(), key=lambda r: r.seq, reverse=True)
                      if agent is not None and r.body["asset_key"] == agent.key]
        for record in chosen:
            run = ret._replay(view, record, plans, view.now)
            if run.cancelled is None or case_id is not None:
                return record, run, ret._facts(view, an, record, run)
        return None

    # -- the manifest: four lists --

    def _manifest(self, view: View, an, agent: Agent | None, ret, name: str) -> dict:
        """What would be destroyed, revoked or detached and preserved, and what cannot be verified."""
        if ret is not None:
            record, run, facts = ret
            specs, base, states = run.specs(), run.base, facts.states
            holds, residuals, transfers = run.holds, run.residuals, run.transfers
            under = {"number": record.number, "generation": run.generation}
        else:
            base = self.ws.retirements._base(view, an, agent)
            specs = [dict(c) for c in base["checks"]]
            states, holds, residuals, transfers, under = {}, {}, {}, {}, None
        rows, kept, n = [], [], 0
        for spec in specs:
            kind, key = spec["kind"], spec["key"]
            if kind == "queue":
                continue                             # work in flight is settled by retirement; nothing of it is left
            n += 1
            state = states.get(key)
            label = spec["label"]
            for suffix in (" removed", " revoked", " decided", " settled"):
                if label.endswith(suffix):
                    label = label[:-len(suffix)]
            row = {"ref": f"M{n}", "key": key, "label": label, "kind": kind, "authority": spec["authority"],
                   "custodian": (residuals.get(key) or {}).get("custodian") or spec["administrator"],
                   "entries": None, "retirement": self._recorded(spec, state, residuals.get(key)), "hold": None,
                   "residual": residuals.get(key), "name": spec.get("name")}
            if spec.get("survivor"):
                thing = spec["survivor"]
                row.update(label=thing, cls="preserve", expects="healthy", method=None,
                           custodian=base["survivor_owners"].get(thing) or spec["administrator"],
                           why=f"{thing} shares something with {name}. It is read again after everything else is "
                               "done, and it has to be working.")
            elif kind in ("identity", "binding"):
                thing = label[len("Its use of "):] if label.startswith("Its use of ") else label
                sharers = [a["name"] for a in base["affected"] if thing in a.get("because", "")]
                row.update(cls="revoke_or_detach", expects="detached",
                           method=f"Remove only {name}'s connection to {thing}. The account or service itself stays.",
                           why=(f"{thing} is shared with {_names(sharers)}. Only {name}'s use of it ends."
                                if sharers else f"Only {name}'s use of {thing} ends."))
                if sharers:
                    kept.append((thing, f"Shared with {_names(sharers)}. It stays; only {name}'s use of it ends."))
            elif kind == "access":
                row.update(cls="revoke_or_detach", expects="removed", method=spec["native_action"],
                           why="The resource stays where it is. Only this system's access to it ends.")
            elif kind == "credential":
                row.update(cls="revoke_or_detach", expects="revoked",
                           method="Revoke it at its issuer. Its value is never copied, recorded or archived.",
                           why="A reference only. The secret itself is never read here.")
            elif kind in MORE_THINGS and spec["path"] == "access":
                # A declared way in: an app registration, a role, a membership, a tool. Its use ends; nothing
                # that others share is disposed of.
                row.update(cls="revoke_or_detach", expects=spec["desired"], method=spec["native_action"],
                           why="Only this system's own use ends. Whatever it reached stays where it is.")
            else:
                row.update(cls="destroy", expects="disposed", why=None,
                           method=f"Dispose of it through {spec['authority']}'s own process, and report its "
                                  "reference for the disposal.")
                if kind == "launch":
                    row["label"] = "What runs, its definition and its versions"
                    row["why"] = "Its entry on the systems list and its history are kept."
                if spec.get("manifest"):
                    m = spec["manifest"]
                    row["entries"] = {"owned": len(m["owned"]), "survivors": len(m["survivors"]), "digest": m["digest"]}
                    row["method"] = ("Remove only the entries listed as its own, then report a complete inventory. "
                                     "What is left is compared entry by entry, never by count.")
                    row["why"] = "Everything else in it belongs to others and stays."
                placed = holds.get(key) or []
                transfer = transfers.get(key) or {}
                if placed:
                    bases = _names(sorted({h["basis"] or "no basis recorded" for h in placed}))
                    keeper = placed[0]["custodian"] or placed[0]["placed_by"]
                    row.update(cls="hold", custodian=keeper,
                               hold={"bases": bases, "custodian": keeper, "review_on": placed[0].get("review_on")},
                               why=f"Under a hold ({bases}), placed by {placed[0]['placed_by']}; {keeper} holds it. A "
                                   "held item is never disposed of.")
                elif transfer.get("complete"):
                    row.update(cls="excluded", why=f"Its custody was transferred to {transfer['custodian']}. It is "
                                                   "theirs to keep or dispose of, and outside this disposal list.")
            rows.append(row)
        for text in base["preserve"]:
            if ": " in text:
                thing, why = text.split(": ", 1)
                why = why[0].upper() + why[1:]
            elif " is shared. " in text:
                thing, why = text.split(" is shared. ", 1)[0], text
            elif " holds business records " in text:
                thing, why = text.split(" holds business records ", 1)[0], text
            else:
                thing, why = text.rstrip("."), "Kept as it is."
            kept.append((thing, why))
        kept.append(("Source business records and the audit history", "Never part of a disposal list."))
        seen = {r["label"]: r for r in rows}
        for thing, why in kept:
            if thing in seen:
                if seen[thing]["kind"] == "kept" and why not in seen[thing]["why"]:
                    seen[thing]["why"] += " " + why
                continue
            seen[thing] = {"ref": None, "key": f"keep:{_slug(thing)}", "label": thing, "kind": "kept",
                           "authority": None, "custodian": None, "entries": None, "retirement": None, "hold": None,
                           "cls": "preserve", "expects": None, "method": None, "why": why}
            rows.append(seen[thing])
        cannot = [{"label": c["label"], "why": c["why"]} for c in base["cannot_verify"]
                  if c["label"] != "What it leaves behind" or ret is None]
        if ret is not None and agent is not None:
            for k in self.ws.retirements._undeclared(view, an, agent, ret[1]):
                word = "held" if k["kind"] == "hold" else "still recoverable"
                cannot.append({"label": k["item"], "undeclared": True,
                               "why": f"Out-of-service case {k['case']} records it as {word}, and it is not declared on "
                                      f"{ret[0].number}. Declare it there so that it is decided and not forgotten."})
        cannot += [dict(c) for c in OUTSIDE]
        digest = "sha256:" + sha256(canonical_json({
            "policy": POLICY, "retirement": under,
            "rows": sorted(({"key": r["key"], "label": r["label"], "class": r["cls"], "authority": r["authority"],
                             "expects": r["expects"], "entries": (r["entries"] or {}).get("digest")} for r in rows),
                           key=lambda r: r["key"])}))
        return {"rows": rows, "cannot": cannot, "digest": digest}

    @staticmethod
    def _recorded(spec: dict, state: dict | None, residual: dict | None) -> str | None:
        """What the retirement case says about this item, in a few words."""
        if state is None:
            return None
        said = state["disposition"]
        if said == "recoverable":
            return f"recoverable until {residual['review_on']}" if residual and residual.get("review_on") else "recoverable"
        if said == "retained_under_hold":
            return "held"
        if said == "transferred":
            return "custody transferred"
        if state["state"] == "verified":
            return "reported removed" if spec["path"] == "data" else f"confirmed {spec['desired']}"
        return "not confirmed"

    def _checkpoint(self, view: View, an, agent: Agent | None, ret) -> dict:
        """A verified quarantine case, or current evidence that it is stopped and cut off. Never a restart."""
        q = self.ws.quarantines
        if agent is not None and agent.key:
            cases, plans = q._log(view.tenant.id)
            for record in sorted(cases.values(), key=lambda r: r.seq, reverse=True):
                if record.body["asset_key"] != agent.key:
                    continue
                run = q._replay(view, record, plans, view.now)
                if q._state(run) != "open":
                    continue
                v = q._view(view.ctx, view, an, record, run)
                if v.operating_state == "quarantined" and v.assurance == "verified_in_scope":
                    return {"state": "verified", "basis": "quarantine_case", "case": v.number,
                            "verified_at": _stamp(view.now),
                            "text": f"Out-of-service case {v.number} reads out of service and confirmed within its checked "
                                    "scope. Nothing was restarted to check it."}
                break
        if ret is not None:
            record, run, facts = ret
            stops = [facts.states[s["key"]] for s in run.specs() if s["path"] in ("execution", "access")]
            if stops and all(s["state"] == "verified" and s["last_confirmed_at"]
                             and view.now - parse_timestamp(s["last_confirmed_at"]) <= FRESH for s in stops):
                return {"state": "verified", "basis": "current_evidence", "case": record.number,
                        "verified_at": min(s["last_confirmed_at"] for s in stops),
                        "text": f"Every check on {record.number} that it is stopped and cut off was read from its own "
                                "system within the last day. Nothing was restarted to check it."}
            return {"state": "not_verified", "basis": None, "case": record.number, "verified_at": None,
                    "text": f"The reports on {record.number} that showed it stopped and cut off are older than a day, "
                            "or some are missing. Ask each system for a current report and import it there. Never "
                            "restart it to repeat a check."}
        return {"state": "not_verified", "basis": None, "case": None, "verified_at": None,
                "text": "Nothing shows it stopped and cut off: no out-of-service case with its checks confirmed, and no retirement case "
                        "with current reports. Never restart it to repeat a check."}

    def _blockers(self, ret, plan: dict, checkpoint: dict) -> list[tuple[str, str]]:
        """What stands in the way of a draft: (code, text). The same on every plan."""
        out = []
        if ret is None:
            out.append(("retire_first", "Retire it first. A disposal is planned from a retirement case that is "
                                        "verified within its checked scope."))
            return out
        record, _, facts = ret
        if facts.decision not in RETIRED:
            out.append(("retire_first", f"Retire it first. {record.number} is not retired within its checked scope."))
        for c in plan["cannot"]:
            if c.get("undeclared"):
                out.append(("declare_first", f"{c['label']}: {c['why']}"))
        if checkpoint["state"] != "verified" and facts.decision in RETIRED:
            out.append(("checkpoint_not_verified", checkpoint["text"]))
        return out

    @staticmethod
    def _public(row: dict) -> dict:
        return {"ref": row["ref"], "key": row["key"], "label": row["label"], "class": row["cls"], "kind": row["kind"],
                "authority": row["authority"], "custodian": row["custodian"], "expects": row["expects"],
                "method": row["method"], "why": row["why"], "entries": row["entries"],
                "retirement": row["retirement"], "hold": row["hold"]}

    def _plan_note(self, view: View) -> str | None:
        return None if entitlements.includes(view.tenant.edition, "destroy") else PLAN_NOTE

    def preview(self, ctx: AuthContext, asset_id: str) -> DestructionPreview:
        """The four lists for one asset, and what stands in the way of a draft. Nothing is recorded by asking."""
        view, an = self.ws._open(ctx)
        agent = self.ws._agent(view, asset_id)
        name = agent.display_name or agent.key or "this system"
        ret = self._retirement(view, an, agent) if agent.key else None
        plan = self._manifest(view, an, agent, ret, name)
        checkpoint = self._checkpoint(view, an, agent, ret)
        blockers = self._blockers(ret, plan, checkpoint)
        open_case = self.brief(view, an, agent) if agent.key else None
        premium = entitlements.includes(view.tenant.edition, "destroy")
        rows = [self._public(r) for r in plan["rows"]]
        retirement = None
        if ret is not None:
            record, run, facts = ret
            retirement = CaseBrief(id=record.id, number=record.number, state=facts.decision,
                                   headline=f"{record.number} · {facts.decision.replace('_', ' ')}",
                                   console=f"/#/retirement/{record.id}")
        return DestructionPreview(
            context=self.ws._context(view, f"/#/destruction/new/{agent.id}"),
            asset=AssetName(id=agent.id, name=agent.display_name or agent.key or "Unnamed system"),
            destroy=[r for r in rows if r["class"] == "destroy"],
            revoke_or_detach=[r for r in rows if r["class"] == "revoke_or_detach"],
            preserve=[r for r in rows if r["class"] == "hold"] + [r for r in rows if r["class"] == "excluded"]
            + [r for r in rows if r["class"] == "preserve"],
            cannot_verify=[{"label": c["label"], "why": c["why"]} for c in plan["cannot"]],
            manifest_digest=plan["digest"], retirement=retirement, checkpoint=checkpoint,
            blockers=[text for _, text in blockers], open_case=open_case,
            route="destruction_planning" if premium else "premium_required",
            can_request=(ctx.allows("destruction.manage") and premium and bool(agent.key) and not blockers
                         and open_case is None),
            plan_note=self._plan_note(view), never_done_here=list(NEVER_DONE_HERE), changes_nothing=True,
            plan_sentence=plan_sentence(view.tenant.edition), simulation=SIMULATION)

    # -- the log, and one case replayed from it --

    def _log(self, tenant_id: str) -> tuple[dict[str, CaseRecord], list]:
        cases: dict[str, CaseRecord] = {}
        plans = []
        for event in self.inv.store.events(tenant_id):
            if event.kind == "plan_set":
                plans.append(event)
            elif event.kind == "destruction_requested":
                p = event.payload
                cases[event.subject] = CaseRecord(
                    id=event.subject, number=p["number"], key=p["key"], digest=p["digest"], body=p["body"],
                    checkpoint=p["checkpoint"], by=event.actor, client=p["client"], at=event.at, seq=event.seq,
                    events=[event])
            elif event.kind.startswith("destruction_") and event.subject in cases:
                cases[event.subject].events.append(event)
        return cases, plans

    def _turns(self, view: View, record: CaseRecord) -> list[_Turn]:
        """Each time the retirement case under this one was reopened after this case was drafted."""
        ret = self.ws.retirements
        cases, plans = ret._log(view.tenant.id)
        under = cases.get(record.body["retirement_id"])
        if under is None:
            return []
        run = ret._replay(view, under, plans, view.now)
        return [_Turn(seq=seq, at=at, text=text) for seq, at, text in run.turns if seq > record.seq]

    def _reopen(self, run: _Run, at: datetime, kind: str, text: str, floor: int) -> None:
        superseded = False
        for sample in run.records:
            if sample["validity"] == "current":
                sample["validity"], superseded = "superseded", True
        if not superseded:
            # Work was under way. Whoever has a task in hand is told to stop; what was recorded stays on the record.
            for hand in run.handoffs:
                if hand["generation"] == run.generation:
                    run.notices.append({"kind": "stop", "to": hand["to"], "at": _stamp(at), "sent": False,
                                        "text": f"Stop: do not go on with \"{hand['subject']}\". {run.record.number} "
                                                "was reopened, and nothing is cleared until it is read again."})
        run.previous.append(run.generation)
        run.generation += 1
        run.floor, run.row_floor, run.tasks, run.cleared_at, run.signed = floor, {}, {}, None, None
        run.cleared_full, run.cleared_part = None, {}
        run.reopened = {"kind": kind, "text": text, "at": _stamp(at), "superseded": superseded}
        run.notices.append({"kind": "alert", "to": run.record.body["owner_name"], "at": _stamp(at), "sent": False,
                            "text": f"{run.record.number} was reopened" + (
                                " and its sample certificate superseded" if superseded else "") + f". {text}"})
        run.milestones.append({"at": _stamp(at), "what": "reopened", "generation": run.generation, "text": text})

    def _apply(self, run: _Run, event) -> None:
        kind, at = event.kind, event.at
        if kind == "destruction_requested" or run.stopped and kind != "destruction_receipts":
            return
        if kind == "retirement_reopened":
            if run.stopped is None:
                self._reopen(run, at, "retirement",
                             f"{run.record.body['retirement_number']} was reopened: {event.text}", len(run.receipts))
            return
        p = event.payload
        if kind == "plan_set":
            had, run.edition = entitlements.includes(run.edition, "destroy"), p["edition"]
            has = entitlements.includes(run.edition, "destroy")
            run.ended_at = at if (had and not has) else None if has else run.ended_at
        elif kind == "destruction_decided":
            run.approvals.append({"decision": p["decision"], "digest": p["digest"], "by": event.actor, "at": at,
                                  "generation": run.generation, "note": p.get("note"), "items": p.get("items"),
                                  "condition": p.get("condition"), "seen": p.get("seen"),
                                  "name": getattr(event, "actor_name", None),
                                  "recorded_at": getattr(event, "recorded_at", None)})
            if p["decision"] == "approve":
                run.cleared_at = run.cleared_at or at
                if p.get("items"):
                    for key in p["items"]:
                        run.cleared_part.setdefault(key, at)
                else:
                    run.cleared_full = run.cleared_full or at
                run.reopened = None
            elif p["decision"] == "withdraw":
                # Withdrawn before any work started: nothing was handed off under it, so nothing counts from it.
                run.cleared_at, run.cleared_full, run.cleared_part = None, None, {}
        elif kind == "destruction_task":
            run.tasks[p["item"]] = "requested"
            run.keys[p["key"]] = p["item"]
            run.handoffs.append({"kind": "disposal_task", "item": p["ref"], "subject": p["label"], "to": p["to"],
                                 "native_action": p["method"], "at": _stamp(at), "sent": False,
                                 "generation": run.generation})
        elif kind == "destruction_receipts":
            collected = parse_timestamp(p["collected_at"])
            first = len(run.receipts)
            for row in p["rows"]:
                self._ingest(run, row, collected, at)
            for entry in run.receipts[first:]:      # who brought it in, and when that was stored
                entry.update(by=event.actor, by_name=getattr(event, "actor_name", None), recorded_at=_stamp(at),
                             via=p.get("via"))
        elif kind == "destruction_signed":
            run.signed = {"by": event.actor, "at": _stamp(at), "note": p["note"], "generation": run.generation}
            run.records.append({**p["certificate"], "validity": "current"})
            run.milestones.append({"at": _stamp(at), "what": "signed", "generation": run.generation,
                                   "text": f"Signed by {event.actor}. A sample document was drawn."})
        elif kind == "destruction_cancelled":
            run.stopped = {"by": event.actor, "at": _stamp(at), "note": p["note"], "disposition": p["disposition"],
                           "disposed": p["disposed"], "of": p["of"]}

    def _ingest(self, run: _Run, row: dict, collected: datetime, at: datetime) -> None:
        kind, source, key = row["kind"], row["source"], row.get("key")
        seq = len(run.receipts)
        entry = {**row, "seq": seq, "collected": collected, "collected_at": _stamp(collected),
                 "generation": run.generation, "counted": True, "why": None}
        occurred = parse_timestamp(row["occurred_at"])

        def uncounted(why: str | None) -> None:
            entry.update(counted=False, why=why)

        if kind in ON_A_ROW:
            authority = row["authority"]
            # Something that is kept is read after any cleared work; a target only once it was itself cleared.
            since = run.cleared_at if row.get("cls") == "preserve" else run.since(key)
            if row.get("evidence") == "attestation":
                uncounted(f"{row.get('attested_by')} attests to it. A statement is not proof of disposal from {authority}.")
            elif source.casefold() != (authority or "").casefold():
                uncounted(f"{source} does not govern this target. Its proof of disposal comes from {authority}.")
            elif kind != "unobservable" and not row.get("ref"):
                uncounted(f"It carries no reference of {authority}'s own, so the disposal cannot be found again.")
            elif run.cleared_at is None:
                uncounted("Nothing was cleared to begin when this was brought in. It can show what was there, not "
                          "what the work did.")
            elif since is None:
                uncounted("This item was not in the part of the list that was cleared when this was brought in. It "
                          "can show what was there, not what the work did.")
            elif occurred < since:
                uncounted("It was read before the work was cleared to begin, so it cannot show what the work did.")
            elif at - collected > FRESH:
                uncounted("It was taken more than a day before it was brought in. Its proof of disposal has to be current.")
            elif kind == "inventory" and not row["by_entry"]:
                uncounted("This target is not compared entry by entry.")
            elif kind == "state" and row["by_entry"] and row["result"] != "held":
                uncounted("This target is compared entry by entry. A status or a count is not a comparison.")
        elif kind in ("succeeded", "denied"):
            uncounted(None)
            what = {"at": _stamp(occurred), "what": row["result"], "source": source, "evidence": row["id"]}
            if kind == "denied":
                run.investigate.append(f"A refused attempt at {_stamp(occurred)} shows something still tries to start "
                                       "it. Find what.")
            elif row.get("attributed") != "yes":
                run.investigate.append(f"Activity at {_stamp(occurred)} ({row['result']}) cannot be tied to this "
                                       "system. A shared account or a name is a lead, not a match.")
            else:
                run.activity.append(what)
                run.investigate.append(f"Activity tied to it at {_stamp(occurred)}: {row['result']}. Bring the "
                                       f"same report to {run.record.body['retirement_number']}, so that its "
                                       "retirement is weighed again.")
                if (run.certified() or run.cleared_at is not None) and run.stopped is None:
                    self._reopen(run, at, "activity", f"{row['result']} at {_stamp(occurred)}, tied to it.", seq)
        elif kind == "restored":
            uncounted(None)
            text = f"{source} reports a copy restored for {row['label']}."
            if run.certified() and run.stopped is None:
                self._reopen(run, at, "restored", text, seq)
            else:
                run.row_floor[key] = seq
                run.tasks.pop(key, None)
                run.notices.append({"kind": "alert", "to": run.record.body["owner_name"], "at": _stamp(at),
                                    "sent": False, "text": f"{text} Its earlier proof of disposal no longer counts."})
        run.receipts.append(entry)

    def _replay(self, view: View, record: CaseRecord, plans: list, pending=None) -> _Run:
        before = [e for e in plans if e.seq < record.seq]
        run = _Run(record=record, edition=before[-1].payload["edition"] if before else view.tenant.edition)
        timeline = sorted([*record.events, *(e for e in plans if e.seq > record.seq), *self._turns(view, record)],
                          key=lambda e: e.seq)
        for event in timeline:
            self._apply(run, event)
        if pending is not None:
            self._apply(run, pending)
        return run

    def _load(self, view: View, case_id, pending=None) -> tuple[CaseRecord, _Run]:
        cases, plans = self._log(view.tenant.id)
        record = cases.get(case_id) if valid_id(case_id, "dst") else None
        if record is None:
            raise NotFound()
        return record, self._replay(view, record, plans, pending)

    def _agent(self, view: View, record: CaseRecord) -> Agent | None:
        return view.p.agents.get(make_id("agt", view.tenant.id, "key", record.body["asset_key"]))

    # -- weighing the receipts --

    def _state(self, run: _Run, row: dict, today: date, last_change: int) -> dict:
        key, cls, authority = row["key"], row["cls"], row["authority"]
        out = {"state": "pending", "reason": None, "receipt": None, "until": None, "days_remaining": None,
               "task": run.tasks.get(key, "not_started"), "manifest": None, "latest": None, "recovered_until": None,
               "dated": None}
        if cls == "excluded":
            out.update(state="excluded", reason=row["why"])
            return out
        if authority is None:
            out.update(state="preserved", reason=row["why"])
            return out
        floor = max(run.floor, run.row_floor.get(key, 0))
        counted = [x for x in run.receipts if x.get("key") == key and x["seq"] >= floor and x["kind"] in ON_A_ROW
                   and x["counted"]]
        latest = _last(counted)
        out["latest"] = latest["seq"] if latest else None
        earlier = _last(x for x in counted if x["kind"] == "state" and x["result"] == "recoverable" and x.get("until"))
        was = self._dated(run, row, earlier) if earlier else None
        out["recovered_until"] = was["date"] if was else None

        def proof(reading: dict) -> dict:
            return {"ref": reading.get("ref"), "source": reading["source"], "observed_at": reading["occurred_at"],
                    "collected_at": reading["collected_at"], "result": reading["result"], "id": reading["id"]}

        if cls == "hold":
            out.update(state="held", reason=row["why"])
            if latest is not None and latest["kind"] == "state" and latest["result"] == "disposed":
                out.update(state="conflict", receipt=proof(latest),
                           reason=f"{authority} reports it disposed of while it is under a hold "
                                  f"({row['hold']['bases']}). A held item is never disposed of: tell "
                                  f"{row['hold']['custodian']}.")
            return out
        if latest is None:
            out["state"] = ("unverified" if cls == "preserve" else
                            "handed_off" if out["task"] != "not_started" else "pending")
            out["reason"] = (f"No report from {authority} yet. It is read once everything else is done."
                             if cls == "preserve" else f"No proof of disposal from {authority} yet.")
            if cls == "destroy":
                out["dated"] = self._dated(run, row, None)       # what the retirement case was told, until it reports
            return out
        if latest["kind"] == "unobservable":
            out.update(state="unknown", reason=f"{latest['source']} could not be read: {latest['result']}. That is "
                                               "not an absence.")
            return out
        result = latest["result"]
        if cls == "preserve":
            if result != "healthy":
                out.update(state="failed", receipt=proof(latest),
                           reason=f"{authority} reports {result} after a change. Stop and tell its owner.")
            elif latest["seq"] < last_change:
                out.update(state="unverified", reason="It was read before the last change. It is read again once "
                                                      "everything else is done.")
            else:
                out.update(state="healthy", receipt=proof(latest))
            return out
        if cls == "revoke_or_detach":
            if result == row["expects"]:
                out.update(state="confirmed", receipt=proof(latest))
            else:
                out.update(state="contradicted", receipt=proof(latest), reason=f"{authority} reports {result}.")
            return out
        if row["entries"]:
            if result != "complete":
                out.update(state="unknown", reason="The inventory was partial. An entry missing from a partial page "
                                                   "is not an absence.")
                return out
            present, owned, others = set(latest["items"]), set(row["owned"]), set(row["others"])
            remaining, missing = sorted(owned & present), sorted(others - present)
            unlisted = sorted(present - owned - others)
            out["manifest"] = {"remaining": remaining[:20], "missing_survivors": missing[:20], "unlisted": unlisted[:20],
                               "removed": len(owned) - len(remaining), "others_intact": len(others & present)}
            if missing:
                out.update(state="collateral", receipt=proof(latest),
                           reason=f"{_plural(len(missing), 'entry that belongs', 'entries that belong')} to others "
                                  f"{'is' if len(missing) == 1 else 'are'} missing: {', '.join(missing[:5])}. Stop and "
                                  "tell its owner.")
            elif remaining:
                out.update(state="contradicted", receipt=proof(latest),
                           reason=f"{len(owned) - len(remaining)} of {len(owned)} removed. Still present: "
                                  f"{', '.join(remaining[:5])}{' and more' if len(remaining) > 5 else ''}.")
            elif unlisted:
                out.update(state="unknown", reason=f"{_plural(len(unlisted), 'entry is', 'entries are')} in neither "
                                                   "list. The disposal list has to be reviewed.")
            else:
                out.update(state="disposed", receipt=proof(latest))
            return out
        if result == "disposed":
            out.update(state="disposed", receipt=proof(latest))
        elif result == "recoverable":
            dated = self._dated(run, row, latest)
            until = dated["date"] if dated else None
            out.update(state="recoverable", receipt=proof(latest), until=until, dated=dated)
            if until:
                left = (date.fromisoformat(until) - today).days
                out["days_remaining"] = max(left, 0)
                if left <= 0:
                    out.update(state="recheck_due",
                               reason=f"It could be recovered until {until}. The date passing proves nothing: "
                                      f"{authority} has to report it gone.")
                elif dated["disagree"]:
                    out["reason"] = (f"{authority} reports it can still be recovered. {dated['says']} A soft "
                                     "delete is not a disposal.")
                else:
                    out["reason"] = (f"{authority} reports it can still be recovered until {until}. A soft delete "
                                     "is not a disposal.")
            else:
                out["reason"] = (f"{authority} reports it can still be recovered and names no date. Ask when it "
                                 "ages out.")
        elif result == "held":
            out.update(state="contradicted", receipt=proof(latest),
                       reason=f"{authority} reports it held, and no hold is recorded for it on "
                              f"{run.record.body['retirement_number']}.")
        else:
            out.update(state="contradicted", receipt=proof(latest), reason=f"{authority} reports {result}.")
        return out

    @staticmethod
    def _dated(run: _Run, row: dict, reading: dict | None) -> dict | None:
        """The one recoverable-until date for a copy: what the retirement case recorded and what its own system
        reported here, each with its source. Where they differ, the later date governs."""
        reports = []
        kept = row.get("residual")
        if kept and kept.get("review_on"):
            reports.append({"date": kept["review_on"], "source": kept["placed_by"],
                            "where": run.record.body["retirement_number"]})
        if reading and reading.get("until"):
            reports.append({"date": reading["until"], "source": reading["source"], "where": run.record.number})
        return one_date(reports)

    def until_reports(self, view: View, retirement_id: str) -> dict[str, list[dict]]:
        """What the disposal case planned from a retirement case was told about each copy that can still be
        recovered: item key -> reports. The retirement case shows the same one date from it."""
        cases, plans = self._log(view.tenant.id)
        out: dict[str, list[dict]] = {}
        for record in sorted(cases.values(), key=lambda r: r.seq):
            if record.body["retirement_id"] != retirement_id:
                continue
            run = self._replay(view, record, plans)
            if run.stopped and run.stopped["disposition"] == "cancelled":
                continue
            latest: dict[str, dict] = {}
            for x in run.receipts:
                key = x.get("key")
                if key and x["counted"] and x["kind"] in ON_A_ROW and x["seq"] >= max(run.floor,
                                                                                     run.row_floor.get(key, 0)):
                    latest[key] = x
            out = {key: [{"date": x["until"], "source": x["source"], "where": record.number}]
                   for key, x in latest.items() if x["kind"] == "state" and x["result"] == "recoverable"
                   and x.get("until")}
        return out

    def _weigh(self, view: View, an, record: CaseRecord, run: _Run) -> dict:
        """Everything the view, the gates and the sample are worked out from."""
        now = view.now
        agent = self._agent(view, record)
        ret = self._retirement(view, an, agent, record.body["retirement_id"])
        name = record.body["asset_name"]
        plan = self._manifest(view, an, agent, ret, name)
        specs = {s["key"]: s for s in ret[1].specs()} if ret is not None else {}
        for row in plan["rows"]:
            m = (specs.get(row["key"]) or {}).get("manifest") or {}
            row["owned"], row["others"] = m.get("owned", []), m.get("survivors", [])
        targets = [r for r in plan["rows"] if r["cls"] in ("destroy", "revoke_or_detach")]
        keys = {r["key"] for r in targets}
        changes = [x["seq"] for x in run.receipts if x.get("key") in keys and x["counted"] and x["seq"] >= run.floor
                   and x["kind"] in ("state", "inventory")]
        last_change = max(changes) if changes else -1
        states = {r["key"]: self._state(run, r, now.date(), last_change) for r in plan["rows"]}
        digest = plan["digest"]
        a = _last(run.approvals)
        covered: dict[str, dict] = {}        # item key -> the clearance that covers it, as the list stands now
        for x in run.approvals:
            if x["generation"] != run.generation:
                continue
            if x["decision"] != "approve":
                covered = {}
            elif x["digest"] == digest:
                covered.update({key: x for key in (x.get("items") or keys)})
        if a is None:
            approval = {"state": "none", "by": None, "at": None, "expires_at": None, "digest": None,
                        "generation": None, "note": None, "partial": False, "cleared": [], "not_cleared": [],
                        "condition": None, "name": None}
            covered = {}
        else:
            expires = a["at"] + APPROVAL_LIFE
            state = ("rejected" if a["decision"] == "reject" else "withdrawn" if a["decision"] == "withdraw" else
                     "stale" if (a["digest"] != digest or a["generation"] != run.generation) else
                     "expired" if now > expires else "current")
            if state != "current":
                covered = {}
            approval = {"state": state, "by": a["by"], "at": _stamp(a["at"]), "expires_at": _stamp(expires),
                        "digest": a["digest"], "generation": a["generation"], "note": a["note"],
                        "partial": state == "current" and any(r["key"] not in covered for r in targets),
                        "cleared": [r["ref"] for r in targets if r["key"] in covered],
                        "not_cleared": [r["ref"] for r in targets if r["key"] not in covered] if state == "current"
                        else [], "condition": a.get("condition") if state == "current" else None,
                        "name": a.get("name")}
        # Records a retention rule still keeps: a named rule and a date, or a date nobody knows. Never a guess.
        kept_records = self.ws.ext("disposal").kept(view.tenant.id, record.body["asset_key"], now.date())
        retention = []
        for row in plan["rows"]:
            if row["cls"] != "destroy" or states[row["key"]]["state"] == "disposed":
                continue
            names = {row["label"].casefold(), (row.get("name") or "").casefold()}
            for item in kept_records:
                if item["blocks"] and item["kept_in"].casefold() in names:
                    retention.append({**item, "item": row["ref"], "label": row["label"], "key": row["key"]})
        retired = ret is not None and ret[2].decision in RETIRED
        preserved = self.ws.preservation.restricted(view.tenant.id, agent.id if agent else None)
        collateral = []
        for row in plan["rows"]:
            s = states[row["key"]]
            if s["state"] == "collateral":
                thing = row["label"][len("Its entries in "):] if row["label"].startswith("Its entries in ") else row["label"]
                collateral.append({"name": thing, "item": row["ref"], "to": row["authority"],
                                   "text": f"{thing}: {s['reason']}"})
            elif s["state"] == "failed":
                collateral.append({"name": row["label"], "item": row["ref"], "to": row["custodian"],
                                   "text": f"{row['label']} failed its check after a change."})
        holds = [r for r in plan["rows"] if r["cls"] == "hold"]
        done = {"destroy": "disposed", "revoke_or_detach": "confirmed", "preserve": "healthy"}
        open_rows = [r for r in plan["rows"] if r["cls"] in done and r["authority"]
                     and states[r["key"]]["state"] != done[r["cls"]]]
        waiting = [r for r in open_rows if states[r["key"]]["state"] in ("recoverable", "recheck_due")]
        recovery = [{"item": r["label"], "ref": r["ref"], "custodian": r["custodian"], "authority": r["authority"],
                     "until": states[r["key"]]["until"], "days_remaining": states[r["key"]]["days_remaining"],
                     "source": (states[r["key"]]["dated"] or {}).get("source"),
                     "sources": (states[r["key"]]["dated"] or {}).get("sources", []),
                     "disagree": bool((states[r["key"]]["dated"] or {}).get("disagree")),
                     "says": (states[r["key"]]["dated"] or {}).get("says")
                     or "It can still be recovered and no system has given a date. Ask when it ages out.",
                     "recheck": ("undated" if not states[r["key"]]["until"] else
                                 "due" if states[r["key"]]["state"] == "recheck_due" else "scheduled")}
                    for r in waiting]
        members = self.inv.store.members(view.tenant.id)
        reviewer = any(role == "reviewer" and who != record.by for who, role in members.items())
        withheld = []
        if run.stopped:
            withheld.append("The case was stopped. Nothing more is signed on it.")
        if run.reopened:
            withheld.append(("A copy that was reported disposed of is back. " if run.reopened["kind"] == "restored"
                             else "") + run.reopened["text"])
        if not retired:
            withheld.append(f"{record.body['retirement_number']} is not retired within its checked scope.")
        if preserved:
            withheld.append(f"{PRESERVE_TEXT} Nothing of this system's is disposed of.")
        for row in holds:
            withheld.append(f"{row['label']} is under a hold ({row['hold']['bases']}). A held item is never disposed "
                            "of, so the disposal list cannot be completed.")
        withheld += [harm["text"] for harm in collateral]
        for row in open_rows:
            s = states[row["key"]]
            if s["state"] in ("collateral", "failed"):
                continue
            if s["state"] in ("recoverable", "recheck_due") and s["until"]:
                withheld.append(f"{row['label']} can still be recovered until {s['until']}; {row['custodian']} holds "
                                "it." if s["state"] == "recoverable" else f"{row['label']}: {s['reason']}")
            else:
                withheld.append(f"{row['label']}: {s['reason']}")
        withheld += [f"{x['label']} is blocked by retention. {x['says']}" for x in retention]
        blocked = bool(withheld)
        if not blocked and not run.certified():
            if approval["state"] != "current":
                withheld.append({"none": "The disposal list has not been cleared.",
                                 "stale": "The disposal list changed after it was cleared.",
                                 "expired": "The clearance has lapsed. It is given again before anyone signs.",
                                 "rejected": "The disposal list was rejected.",
                                 "withdrawn": "The clearance was withdrawn before any work started."}[approval["state"]])
            elif approval["partial"]:
                withheld.append("Only part of the list is cleared. Not cleared: "
                                + _names(approval["not_cleared"]) + ".")
            else:
                withheld.append("No independent sign-off is recorded yet.")
        if run.stopped:
            decision = run.stopped["disposition"]
        elif run.certified():
            decision = "certified_sample"
        elif run.reopened is not None:
            decision = "reopened"
        elif not run.approvals and run.generation == 1:
            decision = "draft"
        elif collateral or holds or preserved or not retired or retention or any(
                states[r["key"]]["state"] == "conflict" for r in plan["rows"]):
            decision = "blocked"
        elif waiting and len(waiting) == len(open_rows):
            decision = "recheck_due" if any(w["recheck"] == "due" for w in recovery) else "awaiting_recovery_window"
        elif not open_rows:
            decision = ("ready_for_sign_off" if approval["state"] == "current" and not approval["partial"]
                        else "blocked")
        elif approval["state"] != "current":
            decision = "blocked"
        else:
            started = bool(run.tasks) or any(x["counted"] and x["seq"] >= run.floor for x in run.receipts)
            decision = "disposing" if started else "cleared"
        return {"agent": agent, "ret": ret, "plan": plan, "states": states, "digest": digest, "approval": approval,
                "retired": retired, "preserved": preserved, "collateral": collateral, "holds": holds,
                "open_rows": open_rows, "waiting": waiting, "recovery": recovery, "reviewer": reviewer,
                "withheld": withheld, "certifiable": not blocked, "decision": decision, "targets": targets,
                "covered": covered, "retention": retention, "kept_records": kept_records}

    # -- the view --

    def _who(self, tenant_id: str, key: str | None, name: str | None = None) -> str | None:
        """A person by name and title, or the role with no person recorded. Never a bare sign-in key."""
        return self.ws.ext("base").who(tenant_id, key, name) if key else None

    def _sample(self, record: CaseRecord, run: _Run, w: dict, by: str, at: datetime, tenant_id: str) -> dict:
        """The sample document, as it is frozen when an independent reviewer signs."""
        plan, states = w["plan"], w["states"]
        targets = []
        for row in w["targets"]:
            s = states[row["key"]]
            receipt = s["receipt"] or {}
            entries = ({"removed": s["manifest"]["removed"], "others_intact": s["manifest"]["others_intact"]}
                       if s["manifest"] else None)
            targets.append({"item": row["ref"], "label": row["label"], "class": row["cls"],
                            "outcome": "disposed" if row["cls"] == "destroy" else row["expects"],
                            "method": row["method"], "source": receipt.get("source"), "receipt": receipt.get("ref"),
                            "observed_at": receipt.get("observed_at"), "entries": entries})
        survivors = [{"name": r["label"], "status": states[r["key"]]["state"],
                      "observed_at": (states[r["key"]]["receipt"] or {}).get("observed_at"),
                      "source": r["authority"]}
                     for r in plan["rows"] if r["cls"] == "preserve" and r["authority"]]
        checks = [{"item": r["label"], "could_be_recovered_until": states[r["key"]]["recovered_until"],
                   "reported_gone_at": (states[r["key"]]["receipt"] or {}).get("observed_at")}
                  for r in w["targets"] if states[r["key"]]["recovered_until"]]
        exclusions = [f"{r['label']}: {r['why']}" for r in plan["rows"]
                      if r["cls"] in ("excluded", "hold") or (r["cls"] == "preserve" and not r["authority"])]
        exclusions += [f"{c['label']}: {c['why']}" for c in plan["cannot"]]
        exclusions += [f"{c['what']}, held by {c['holder']}: outside this list. {c['says']}"
                       for c in self.ws.ext("disposal").outside(tenant_id, record.body["asset_key"])]
        approvals = [{"by": a["by"], "at": _stamp(a["at"]), "digest": a["digest"],
                      "by_says": self._who(tenant_id, a["by"], a.get("name")), "condition": a.get("condition"),
                      "items": ([r["ref"] for r in w["targets"] if r["key"] in a["items"]] if a.get("items")
                                else None)}
                     for a in run.approvals
                     if a["decision"] == "approve" and a["generation"] == run.generation and a["digest"] == w["digest"]]
        name = record.body["asset_name"]
        return {"kind": "sample_agent_destruction_certificate", "synthetic": True, "label": f"SAMPLE ONLY: {name}",
                "title": "Sample disposal certificate", "case": record.number, "generation": run.generation,
                "asset": name, "manifest_digest": w["digest"], "policy": POLICY,
                "retirement": record.body["retirement_number"], "checkpoint": dict(record.checkpoint),
                "requested_by": record.by, "approvals": approvals, "signed_by": by, "signed_at": _stamp(at),
                "requested_by_says": self._who(tenant_id, record.by, getattr(record.events[0], "actor_name", None)),
                "signed_by_says": self._who(tenant_id, by),
                "as_of": _stamp(at), "targets": targets, "survivors": survivors, "recovery_checks": checks,
                "exclusions": exclusions, "issued_on": run.edition, "statement": STATEMENT}

    @staticmethod
    def _text(sample: dict, monitoring: dict) -> str:
        """The sample as plain text that can be printed or kept. Its first line says what it is."""
        old = sample["validity"] == "superseded"
        lines = [f"SAMPLE ONLY{' · SUPERSEDED' if old else ''} · {sample['title']} · not an actual certificate",
                 f"{sample['case']} · version {sample['generation']} · {sample['asset']}",
                 f"Disposal list {sample['manifest_digest']} · policy {sample['policy']}",
                 f"Validity: {sample['validity']} as of {sample['as_of']}",
                 f"Retirement case {sample['retirement']} · checks: {sample['checkpoint']['basis']} "
                 f"({sample['checkpoint']['case']})",
                 f"Requested by {sample.get('requested_by_says') or sample['requested_by']} · cleared by "
                 f"{_names(sorted({a.get('by_says') or a['by'] for a in sample['approvals']}))} · signed by "
                 f"{sample.get('signed_by_says') or sample['signed_by']} at {sample['signed_at']}"]
        lines += [f"Condition of the clearance: {a['condition']}" for a in sample["approvals"] if a.get("condition")]
        lines += ["", "TARGETS"]
        for t in sample["targets"]:
            extra = (f" · {t['entries']['removed']} of its own removed, {t['entries']['others_intact']} of others "
                     "intact, compared by identifier") if t["entries"] else ""
            lines.append(f"  {t['item']} {t['label']}: {t['outcome']} · {t['source']} {t['receipt']} · observed "
                         f"{t['observed_at']}{extra}")
            lines.append(f"      method: {t['method']}")
        lines += ["", "SURVIVORS"] + [f"  {s['name']}: {s['status']} · {s['source']} · observed {s['observed_at']}"
                                      for s in sample["survivors"]]
        if sample["recovery_checks"]:
            lines += ["", "RECOVERY CHECKS"] + [
                f"  {c['item']}: could be recovered until {c['could_be_recovered_until']}; reported gone at "
                f"{c['reported_gone_at']}" for c in sample["recovery_checks"]]
        lines += ["", "EXCLUDED FROM THIS SCOPE"] + [f"  {e}" for e in sample["exclusions"]]
        lines += ["", sample["statement"]]
        if not monitoring["active"]:
            lines += ["", monitoring["text"]]
        lines += ["", SIMULATION]
        return "\n".join(lines)

    @staticmethod
    def _monitoring(view: View, run: _Run) -> dict:
        active = entitlements.includes(view.tenant.edition, "destroy")
        ended = _stamp(run.ended_at) if run.ended_at and not active else None
        text = ("Tracked on this plan. Each time the case is read it is worked out again from the proof of disposal on record."
                if active else
                f"Tracking of this case ended{' at ' + ended if ended else ''}, when this workspace's subscription "
                f"moved to the {view.tenant.edition} plan. That is the subscription, not the retirement plan, which "
                "did not change. What is shown is the last state the proof of disposal on record supports. Nothing was "
                "lifted: holds and warnings stay, proof of disposal can still be brought in, and proof that contradicts the "
                "record still reopens the case.")
        return {"active": active, "ended_at": ended, "text": text}

    def _headline(self, tenant_id: str, record: CaseRecord, run: _Run, w: dict) -> str:
        decision, plan, states = w["decision"], w["plan"], w["states"]
        destroy = [r for r in plan["rows"] if r["cls"] == "destroy"]
        revoke = [r for r in plan["rows"] if r["cls"] == "revoke_or_detach"]
        if decision == "cancelled":
            return "Cancelled · nothing was disposed of"
        if decision == "partial_disposal":
            return f"Partial disposal · stopped after {run.stopped['disposed']} of {run.stopped['of']} was disposed of"
        if decision == "certified_sample":
            signer = self._who(tenant_id, run.signed["by"])
            return (f"Disposed of, for the items on its list · sample certificate signed by {signer} at "
                    f"{run.signed['at']}")
        if decision == "reopened":
            tail = (f"We reopened {record.number} and superseded the sample certificate."
                    if run.reopened["superseded"] else
                    f"We reopened {record.number}; nothing counts until every target is read again.")
            if run.reopened["kind"] == "restored":
                return f"A disposed copy is back. {tail}"
            if run.reopened["kind"] == "activity":
                return f"Activity returned after disposal. {tail}"
            return f"{record.body['retirement_number']} was reopened. {tail}"
        if decision == "draft":
            return (f"Draft · {len(destroy)} to dispose of, {len(revoke)} to revoke or detach · not cleared")
        if w["collateral"]:
            return f"Stopped · {w['collateral'][0]['name']} was affected by a change"
        if decision == "blocked":
            if w["holds"]:
                return f"Blocked · {w['holds'][0]['label']} is under a hold and cannot be disposed of"
            if w["preserved"]:
                return "Blocked · preservation required · contact Legal"
            if w["retention"]:
                x = w["retention"][0]
                return (f"Blocked · {x['label']} holds records kept until {x['keep_until']}" if x["keep_until"]
                        else f"Blocked · nobody has said how long the records in {x['label']} are kept")
            if not w["retired"]:
                return f"Blocked · {record.body['retirement_number']} is no longer retired within its checked scope"
            conflict = next((r for r in plan["rows"] if states[r["key"]]["state"] == "conflict"), None)
            if conflict:
                return f"Blocked · {conflict['label']} was reported disposed of while under a hold"
            return {"stale": "Blocked · the disposal list changed after it was cleared",
                    "expired": "Blocked · the clearance has lapsed",
                    "withdrawn": "Blocked · the clearance was withdrawn before any work started",
                    "rejected": "Blocked · the disposal list was rejected"}.get(w["approval"]["state"], "Blocked")
        if decision == "awaiting_recovery_window":
            first = min((x for x in w["recovery"] if x["until"]), key=lambda x: x["until"], default=None)
            n = len(w["recovery"])
            return (f"Disposal pending · {_plural(n, 'copy', 'copies')} can still be recovered · " + (
                f"recheck on {first['until']}" if first else "no date is recorded"))
        if decision == "recheck_due":
            due = next(x for x in w["recovery"] if x["recheck"] == "due")
            return f"Recheck due · {due['item']} could be recovered until {due['until']}"
        if decision == "ready_for_sign_off":
            return "Every target has its proof of disposal · waiting for an independent sign-off"
        if decision == "cleared":
            if w["approval"]["partial"]:
                return (f"Cleared in part · {len(w['approval']['cleared'])} of {len(w['targets'])} items · nothing "
                        "is disposed of yet")
            return "Cleared to begin · nothing is disposed of yet"
        done = sum(1 for r in w["targets"] if states[r["key"]]["state"] in ("disposed", "confirmed"))
        return f"Disposal in progress · {done} of {len(w['targets'])} targets have proof of disposal"

    def _view(self, ctx: AuthContext, view: View, an, record: CaseRecord, run: _Run) -> DestructionView:
        w = self._weigh(view, an, record, run)
        now, plan, states, decision, approval = view.now, w["plan"], w["states"], w["decision"], w["approval"]
        premium = entitlements.includes(view.tenant.edition, "destroy")
        tid = view.tenant.id
        names = {e.actor: e.actor_name for e in record.events if getattr(e, "actor_name", None)}

        def says(key: str | None) -> str | None:
            return self._who(tid, key, names.get(key))

        rows = []
        for row in plan["rows"]:
            s = states[row["key"]]
            rows.append({**self._public(row), "state": s["state"], "task": s["task"], "reason": s["reason"],
                         "receipt": ({k: v for k, v in s["receipt"].items() if k != "id"} if s["receipt"] else None),
                         "until": s["until"], "days_remaining": s["days_remaining"], "comparison": s["manifest"],
                         "recoverable_until": s["dated"], "says": self._row_says(run, row, s, w["covered"]),
                         "cleared": row["key"] in w["covered"],
                         "retention": [x["says"] for x in w["retention"] if x["key"] == row["key"]]})
        ret = w["ret"]
        retirement = {"id": record.body["retirement_id"], "number": record.body["retirement_number"],
                      "decision": ret[2].decision if ret else None, "retired": w["retired"],
                      "console": f"/#/retirement/{record.body['retirement_id']}"}
        blocked = []
        live = decision not in ("cancelled", "partial_disposal", "certified_sample")
        if live and not w["reviewer"]:
            blocked.append({"reason": "No reviewer other than the person who asked is a member of this workspace. "
                                      "Nothing irreversible starts without one. A reviewer needs no operator seat.",
                            "resolver": "A workspace administrator"})
        if live and not w["retired"]:
            blocked.append({"reason": f"{retirement['number']} is not retired within its checked scope. Verify the "
                                      "retirement again first.", "resolver": "A workspace technician"})
        if live and w["preserved"]:
            blocked.append({"reason": f"{PRESERVE_TEXT} Nothing of this system's is handed off for disposal.",
                            "resolver": "Legal"})
        if live:
            blocked += [{"reason": f"{x['label']} is blocked by retention. {x['says']}",
                         "resolver": x["holder"] or "Whoever keeps the records"} for x in w["retention"]]
        if live and approval["state"] in ("stale", "expired", "rejected", "withdrawn"):
            blocked.append({"reason": {"stale": "The disposal list, or the retirement case under it, changed after this "
                                                "was cleared. It is cleared again as it stands now.",
                                       "withdrawn": "The clearance was withdrawn before any work started. Nothing "
                                                    "is handed off until the list is cleared again.",
                                       "expired": "The clearance has lapsed. It is given again before anything "
                                                  "more is handed off or signed.",
                                       "rejected": "The disposal list was rejected."}[approval["state"]],
                            "resolver": "A reviewer who did not ask for it"})
        if live:
            for harm in w["collateral"]:
                blocked.append({"reason": harm["text"], "resolver": harm["to"] or f"{harm['name']} owner"})
            for row in plan["rows"]:
                s = states[row["key"]]
                if row["cls"] == "hold":
                    blocked.append({"reason": f"{row['label']}: {s['reason']}", "resolver": row["hold"]["custodian"]})
                elif s["state"] in ("unknown", "contradicted", "recheck_due"):
                    blocked.append({"reason": f"{row['label']}: {s['reason']}", "resolver": row["custodian"]})
        notices = list(run.notices)
        in_hand = [r for r in plan["rows"] if states[r["key"]]["state"] == "handed_off"]
        if live and in_hand and (approval["state"] in ("stale", "expired", "rejected") or w["collateral"]
                                 or w["preserved"] or not w["retired"]):
            for row in in_hand:
                notices.append({"kind": "stop", "to": row["custodian"], "at": _stamp(now), "sent": False,
                                "text": f"Stop: do not go on with \"{row['label']}\". {record.number} is no longer "
                                        "cleared as it was when this was handed off."})
        if live:
            for harm in w["collateral"]:
                notices.append({"kind": "escalation", "to": harm["to"], "at": _stamp(now), "sent": False,
                                "text": harm["text"]})
            for x in w["recovery"]:
                if x["recheck"] == "due":
                    notices.append({"kind": "recheck", "to": x["custodian"], "at": _stamp(now), "sent": False,
                                    "text": f"{x['item']} could be recovered until {x['until']}. Ask {x['authority']} "
                                            "for current proof of disposal. The date passing confirms nothing."})
        labels = {r["key"]: r for r in plan["rows"]}
        public = ("id", "source", "kind", "result", "occurred_at", "collected_at", "ref", "until", "evidence",
                  "attested_by", "excludes", "attributed", "counted", "why", "generation", "via", "recorded_at")
        receipts = [{**{k: r.get(k) for k in public},
                     "item": labels[r["key"]]["ref"] if r.get("key") in labels else None, "label": r.get("label"),
                     "entries": len(r["items"]) if r.get("items") is not None else None} for r in run.receipts]
        base = self.ws.ext("base")
        history = []
        for e in record.events:
            made = base.recorded(tid, e)
            history.append({"at": iso(e.at), "type": e.kind, "by": e.actor, "by_says": made.by_says,
                            "recorded_at": made.recorded_at, "text": self._told(e),
                            "rows": ([self._receipt_says(r, labels) for r in e.payload["rows"]]
                                     if e.kind == "destruction_receipts" else [])})
        refs = {r["key"]: r["ref"] for r in plan["rows"]}
        last = _last(run.approvals) or {}
        approval = {**{k: v for k, v in approval.items() if k != "name"},
                    "by_says": self._who(tid, approval["by"], approval["name"]), "fingerprint": approval["digest"],
                    "list": last.get("seen")}
        clearances = [{
            "decision": {"approve": "cleared_in_part" if a.get("items") else "cleared", "reject": "refused",
                         "withdraw": "withdrawn"}[a["decision"]],
            "by": a["by"], "by_says": self._who(tid, a["by"], a.get("name")), "at": _stamp(a["at"]),
            "recorded_at": iso(a["recorded_at"]) if a.get("recorded_at") else None, "fingerprint": a["digest"],
            "same_list_as_now": a["digest"] == w["digest"] and a["generation"] == run.generation,
            "items": [refs.get(k, k) for k in a["items"]] if a.get("items") else None, "list": a.get("seen"),
            "condition": a.get("condition"), "note": a.get("note"), "generation": a["generation"]}
            for a in run.approvals]
        people = {"asked": says(record.by), "cleared": approval["by_says"] if approval["state"] == "current" else None,
                  "signed": says(run.signed["by"]) if run.signed else None,
                  "says": "A reviewer clears the list and signs. The reviewer is never the person who asked."}
        kinds = {"destruction_requested": "fact", "destruction_decided": "decision", "destruction_task": "handoff",
                 "destruction_signed": "decision", "destruction_cancelled": "decision"}
        chronology = [{"at": h["at"], "kind": kinds[h["type"]], "text": h["text"], "who": h["by_says"],
                       "source": None, "recorded_at": h["recorded_at"]} for h in history if h["type"] in kinds]
        chronology += [{"at": r["occurred_at"], "kind": "evidence", "text": self._receipt_says(r, labels),
                        "who": says(r.get("by")), "source": r["source"], "recorded_at": r.get("recorded_at")}
                       for r in run.receipts]
        chronology += [{"at": f"{x['until']}T00:00:00Z", "kind": "due", "who": None, "source": x["authority"],
                        "recorded_at": None,
                        "text": f"Ask {x['authority']} whether {x['item']} is gone. The date passing proves nothing."}
                       for x in w["recovery"] if x["until"]]
        chronology.sort(key=lambda r: r["at"])
        started = bool([h for h in run.handoffs if h["generation"] == run.generation]) or any(
            x["counted"] and x["seq"] >= run.floor for x in run.receipts)
        monitoring = self._monitoring(view, run)
        records = [{"kind": s["kind"], "case": s["case"], "generation": s["generation"], "validity": s["validity"],
                    "as_of": s["as_of"], "signed_by": s["signed_by"], "manifest_digest": s["manifest_digest"]}
                   for s in run.records]
        manage, review = ctx.allows("destruction.manage"), ctx.allows("destruction.review")
        offers: list[str] = []
        ended = decision in ("cancelled", "partial_disposal")
        if manage:
            if premium and live and approval["state"] == "current" and not w["collateral"] and not w["preserved"] \
                    and w["retired"] and any(states[r["key"]]["state"] == "pending" and r["key"] in w["covered"]
                                             for r in w["targets"]):
                offers.append("hand_off")
            if decision != "cancelled":
                offers.append("receipts")
            if premium and live and approval["state"] == "current" \
                    and entitlements.includes(view.tenant.edition, "connectors") \
                    and self.ws.connectors.verifying(view.tenant.id):
                offers.append("collect")             # a connected adapter can report on the items its system governs
            if live:
                offers.append("cancel")
        if review and premium and live and ctx.principal != record.by:
            if (approval["state"] != "current" or approval["partial"]) and w["retired"] and not w["preserved"]:
                offers.append("clear")
            if approval["state"] == "current" and not started and not run.certified():
                offers.append("withdraw")
            if decision == "ready_for_sign_off":
                offers.append("sign")
        if ended or decision == "certified_sample":
            nexts = ["export_status"]
        elif w["collateral"]:
            nexts = ["check_other_services", "export_status"]
        elif not w["retired"]:
            nexts = ["retire_again", "export_status"]
        elif decision == "reopened":
            nexts = ["investigate", "clear", "request_evidence"]
        elif w["preserved"]:
            nexts = ["resolve_hold", "export_status"]
        else:
            if decision == "recheck_due":
                nexts = ["request_evidence"] + ([] if approval["state"] == "current" else ["clear"])
            elif decision == "draft" or approval["state"] != "current":
                nexts = ["clear"]
            elif decision == "awaiting_recovery_window":
                nexts = ["wait_for_recheck"]
            elif decision == "ready_for_sign_off":
                nexts = ["sign_off"]
            else:
                nexts = ["hand_off", "request_evidence"] + (["clear"] if approval["partial"] else [])
            nexts += (["resolve_hold"] if w["holds"] else []) + ["export_status"]
        done = sum(1 for r in w["targets"] if states[r["key"]]["state"] in ("disposed", "confirmed"))
        if decision == "draft":
            summary = (f"Draft. {len(w['targets'])} targets and {len(w['holds'])} held. Nothing is handed off until "
                       "someone who did not ask for it clears this disposal list.")
        elif decision == "certified_sample":
            summary = ("Every target in the disposal list has proof of disposal from its own system, and an independent reviewer "
                       "signed. Scoped to this disposal list; it says nothing about copies nobody declared.")
        else:
            summary = (f"{done} of {len(w['targets'])} targets have proof of disposal from their own system. "
                       + (f"{_plural(len(w['recovery']), 'copy', 'copies')} can still be recovered. "
                          if w["recovery"] else "")
                       + ("A hold keeps part of the disposal list from being completed." if w["holds"] else "")).strip()
        out = dict(
            context=self.ws._context(view, f"/#/destruction/{record.id}"), id=record.id, number=record.number,
            revision=len(record.events), asset=AssetName(id=w["agent"].id if w["agent"] else None,
                                                         name=record.body["asset_name"]),
            reason=record.body["reason"], requested_by=record.by, requested_at=iso(record.at),
            requested_through=record.client, decision=decision,
            disposition=run.stopped["disposition"] if run.stopped else None,
            assurance=("contradicted" if decision == "reopened" else
                       "verified_in_scope" if decision == "certified_sample" else "not_verified"),
            generation=run.generation, previous_generations=list(run.previous),
            headline=self._headline(view.tenant.id, record, run, w), summary=summary, as_of=_stamp(now),
            route="destruction_planning" if premium else "premium_required", monitoring=monitoring,
            retirement=retirement, checkpoint=dict(record.checkpoint),
            manifest={"digest": w["digest"], "policy": POLICY, "rows": rows,
                      "counts": {name: sum(1 for r in rows if r["class"] == name)
                                 for name in ("destroy", "revoke_or_detach", "preserve", "hold", "excluded")}},
            approval=approval, blocked_by=blocked, recovery=[{k: v for k, v in x.items() if k != "authority"}
                                                             for x in w["recovery"]],
            plan_sentence=plan_sentence(view.tenant.edition), clearances=clearances, people=people,
            plain=self._plain(record, run, w, approval, says, monitoring),
            retention=[{**x, "item": next((r["item"] for r in w["retention"] if r["id"] == x["id"]), None)}
                       for x in w["kept_records"]],
            outside_copies=self.ws.ext("disposal").outside(tid, record.body["asset_key"]), chronology=chronology,
            collateral_impact=[{"name": h["name"], "item": h["item"], "text": h["text"]} for h in w["collateral"]],
            cannot_verify=[{"label": c["label"], "why": c["why"]} for c in plan["cannot"]],
            never_done_here=list(NEVER_DONE_HERE), withheld_because=[] if run.certified() else w["withheld"],
            handoffs=list(run.handoffs), notices=notices, receipts=receipts, activity=list(run.activity),
            investigate=list(run.investigate), history=history, milestones=list(run.milestones), records=records,
            certificate_issued=run.certified() and run.stopped is None, next_actions=nexts,
            can={"manage": manage, "review": review}, offers=offers, status_report="", simulation=SIMULATION)
        out["status_report"] = self._report(out)
        return DestructionView(**out)

    @staticmethod
    def _told(event) -> str:
        p = event.payload
        if event.kind == "destruction_requested":
            return f"Drafted: {p['body']['reason']}"
        if event.kind == "destruction_decided":
            if p["decision"] == "withdraw":
                return f"Clearance withdrawn before any work started: {p['note']}"
            part = f" for {_plural(len(p['items']), 'item', 'items')} of the list" if p.get("items") else ""
            return (f"Disposal list cleared to begin{part}" if p["decision"] == "approve" else "Disposal list rejected") + (
                f": {p['note']}" if p.get("note") else ".") + (
                f" Condition: {p['condition']}" if p.get("condition") else "")
        if event.kind == "destruction_task":
            return f"Disposal task for \"{p['label']}\" recorded for {p['to']}. Nothing was sent."
        if event.kind == "destruction_receipts":
            return (f"{_plural(len(p['rows']), 'receipt', 'receipts')} "
                    f"{'collected through ' + p['via'] if p.get('via') else 'imported'}, taken at "
                    f"{p['collected_at']}.")
        if event.kind == "destruction_signed":
            return f"Signed: {p['note']}"
        if event.kind == "destruction_cancelled":
            return ("Stopped after part of it was disposed of" if p["disposition"] == "partial_disposal"
                    else "Cancelled") + f": {p['note']}"
        return HISTORY.get(event.kind, event.kind)

    @staticmethod
    def _row_says(run: _Run, row: dict, s: dict, covered: dict) -> str | None:
        """Where one item stands, in a sentence that says what is on record and what is not."""
        state, proof = s["state"], s["receipt"]
        if state == "disposed":
            return f"Proof of disposal is on record: {proof['source']} {proof['ref']}, seen {proof['observed_at']}."
        if state == "confirmed":
            return (f"{row['expects'].capitalize()}, and its own system said so: {proof['source']} {proof['ref']}, "
                    f"seen {proof['observed_at']}.")
        if state == "healthy":
            return f"Still working: {proof['source']} reported it healthy at {proof['observed_at']}, after the last change."
        if state == "recoverable":
            dated = s["dated"]
            return ((dated["says"] if dated else "It can still be recovered, and no system has given a date.")
                    + f" It is not disposed of until {row['authority']} reports it gone.")
        if state == "handed_off":
            hand = _last(h for h in run.handoffs if h["item"] == row["ref"] and h["generation"] == run.generation)
            return (f"A task for {row['custodian']} was recorded{' at ' + hand['at'] if hand else ''}. DeputyGuard "
                    "sent nothing: a person passes it on. No proof of disposal has come back yet.")
        if state == "pending":
            return (f"Cleared. Nothing has been asked of {row['custodian']} yet." if row["key"] in covered else
                    "Not cleared, so nothing can be asked of anyone yet.")
        return s["reason"]

    @staticmethod
    def _receipt_says(r: dict, labels: dict) -> str:
        """One imported row in a sentence: which item, which system, what it said."""
        row = labels.get(r.get("key"))
        name = f"{row['ref']} {row['label']}" if row and row["ref"] else (r.get("label") or "The case")
        if r["kind"] == "inventory":
            return f"{name}: {r['source']} gave a {r['result']} list of {len(r.get('items') or [])} entries."
        if r["kind"] == "unobservable":
            return f"{name}: {r['source']} could not be read ({r['result']})."
        if r["kind"] == "restored":
            return f"{name}: {r['source']} reports a copy restored."
        if r["kind"] in ("succeeded", "denied"):
            return f"{r['source']} reported activity: {r['result']}."
        return (f"{name}: checked, and it was {r['result']}"
                + (f" until {r['until']}" if r.get("until") else "") + f". Reported by {r['source']}"
                + (f", reference {r['ref']}." if r.get("ref") else ", with no reference of its own."))

    def _plain(self, record: CaseRecord, run: _Run, w: dict, approval: dict, says, monitoring: dict) -> dict:
        """What has happened on this case and what has not, as one account in order. One stage, never three."""
        decision, states, targets = w["decision"], w["states"], w["targets"]
        total = len(targets)
        proved = sum(1 for r in targets if states[r["key"]]["state"] in ("disposed", "confirmed"))
        asked = sum(1 for r in targets if states[r["key"]]["task"] != "not_started")
        account = [f"{says(record.by)} asked for this case at {_stamp(record.at)}."]
        state, who = approval["state"], approval["by_says"]
        if state == "none":
            account.append("Nobody has cleared the list yet, so nothing has been handed to anyone.")
        elif state == "current" and approval["partial"]:
            account.append(f"{who} cleared {len(approval['cleared'])} of {total} items at {approval['at']}. "
                           f"Not cleared: {_names(approval['not_cleared'])}.")
        elif state == "current":
            account.append(f"{who} cleared the whole list at {approval['at']}. Clearing it is permission to begin. "
                           "It is not proof that anything was disposed of.")
        else:
            account.append({"rejected": f"{who} refused the list at {approval['at']}: {approval['note']}",
                            "withdrawn": f"{who} withdrew the clearance at {approval['at']}, before any work "
                                         f"started: {approval['note']}",
                            "stale": f"{who} cleared a list at {approval['at']} that has changed since. It has to "
                                     "be cleared again as it stands now.",
                            "expired": f"{who} cleared the list at {approval['at']} and that clearance has lapsed. "
                                       "It is given again before anything more is done."}[state])
        if state == "current" and approval["condition"]:
            account.append(f"The clearance carries a condition: {approval['condition']}")
        if run.cleared_at is not None:
            account.append(f"{_plural(asked, 'item has', 'items have')} a task recorded for its custodian, out of "
                           f"{total}. DeputyGuard sent nothing: a person passes each task on.")
            account.append(f"{_plural(proved, 'item has', 'items have')} proof from the system that governs it, out "
                           f"of {total}.")
        for x in w["recovery"]:
            account.append(f"{x['item']} can still be recovered. {x['says']} It is not disposed of until "
                           f"{x['authority']} reports it gone.")
        for row in w["holds"]:
            account.append(f"{row['label']} is under a hold and is not disposed of.")
        for x in w["retention"]:
            account.append(f"{x['label']} is blocked by retention. {x['says']}")
        if w["preserved"]:
            account.append(f"{PRESERVE_TEXT} Nothing of this system's is handed off for disposal.")
        if run.certified():
            account.append(f"{says(run.signed['by'])} signed at {run.signed['at']}. A sample document was made. It "
                           "is a sample, not a certificate.")
        if run.stopped:
            account.append(f"{says(run.stopped['by'])} stopped the case at {run.stopped['at']}: "
                           f"{run.stopped['note']}")
        if not monitoring["active"]:
            account.append(monitoring["text"])
        stage = {
            "draft": "Not cleared yet. Nothing has been handed to anyone.",
            "cleared": ("Cleared in part. Nothing has been handed to anyone yet." if approval["partial"]
                        else "Cleared to begin. Nothing has been handed to anyone yet."),
            "disposing": f"Work is under way: {proved} of {total} items have proof from their own system.",
            "awaiting_recovery_window": (f"Waiting: {proved} of {total} items have proof, and "
                                         f"{_plural(len(w['recovery']), 'copy', 'copies')} can still be recovered."),
            "recheck_due": "A recoverable-until date has passed. Its system has to be asked again; nothing is assumed.",
            "ready_for_sign_off": "Every item has proof from its own system. It waits for an independent sign-off.",
            "certified_sample": "Signed. A sample document was made. It is a sample, not a certificate.",
            "blocked": "Blocked. " + (w["withheld"][0] if w["withheld"] else "See what stands in the way."),
            "reopened": "Reopened. Nothing counts until every item is read again.",
            "partial_disposal": "Stopped after part of the list was disposed of.",
            "cancelled": "Cancelled before anything was disposed of.",
        }[decision]
        return {"stage": stage, "account": account,
                "nothing_done_here": "DeputyGuard disposed of nothing and sent nothing. Each task is a proposal for "
                                     "a named person, and each proof was brought in by a member.",
                "why_no_sample": [] if run.certified() else list(w["withheld"])}

    @staticmethod
    def _report(v: dict) -> str:
        lines = [f"{v['number']} · {v['asset'].name} · disposal · version {v['generation']}", v["headline"],
                 f"As of {v['as_of']}. Disposal list {v['manifest']['digest']}. Clearance: {v['approval']['state']}.",
                 f"Retirement case {v['retirement']['number']}. Checks: {v['checkpoint']['basis']}.", ""]
        names = {"destroy": "DESTROY", "revoke_or_detach": "REVOKE OR DETACH", "hold": "HELD, NOT DISPOSED OF",
                 "preserve": "PRESERVE", "excluded": "OUTSIDE THE MANIFEST"}
        for cls, title in names.items():
            rows = [r for r in v["manifest"]["rows"] if r["class"] == cls]
            if not rows:
                continue
            lines.append(title)
            for r in rows:
                proof = f" · {r['receipt']['source']} {r['receipt']['ref']}" if r["receipt"] else ""
                lines.append(f"  {r['ref'] or '--'} {r['label']}: {r['state'].replace('_', ' ')}{proof}"
                             + (f" · {r['reason']}" if r["reason"] and r["state"] not in ("preserved",) else ""))
        lines += ["CANNOT VERIFY"] + [f"  {c['label']}: {c['why']}" for c in v["cannot_verify"]]
        if v["withheld_because"]:
            lines += ["", "NO SAMPLE DOCUMENT CAN BE MADE YET BECAUSE"] + [f"  {text}" for text in v["withheld_because"]]
        lines += ["", "NEXT: " + " | ".join(NEXT_WORDS.get(a, a.replace("_", " ")) for a in v["next_actions"])]
        if not v["monitoring"]["active"]:
            lines += [v["monitoring"]["text"]]
        lines += ["", SIMULATION]
        return "\n".join(lines)

    # -- reads --

    def status(self, ctx: AuthContext, case_id: str) -> DestructionView:
        view, an = self.ws._open(ctx)
        record, run = self._load(view, case_id)
        return self._view(ctx, view, an, record, run)

    def certificate(self, ctx: AuthContext, case_id: str) -> CertificateAnswer:
        """The current sample if there is one, why there is none if not, and every superseded one. A read."""
        view, an = self.ws._open(ctx)
        record, run = self._load(view, case_id)
        monitoring = self._monitoring(view, run)
        shown = [{**s, "text": self._text(s, monitoring)} for s in run.records]
        current = next((s for s in shown if s["validity"] == "current"), None) if run.certified() else None
        withheld = [] if current else self._weigh(view, an, record, run)["withheld"]
        return CertificateAnswer(
            context=self.ws._context(view, f"/#/destruction/{record.id}"), id=record.id, number=record.number,
            issued=current is not None, withheld_because=withheld, certificate=current,
            earlier=[s for s in shown if s["validity"] != "current"], monitoring=monitoring, simulation=SIMULATION)

    def _rows(self, ctx: AuthContext, view: View, an) -> list[DestructionView]:
        cases, plans = self._log(view.tenant.id)
        return [self._view(ctx, view, an, record, self._replay(view, record, plans))
                for record in sorted(cases.values(), key=lambda r: r.seq, reverse=True)]

    def cases_list(self, ctx: AuthContext) -> DestructionsPage:
        view, an = self.ws._open(ctx)
        rows = [DestructionRow(id=v.id, number=v.number, asset=v.asset, decision=v.decision, headline=v.headline,
                               generation=v.generation, console=f"/#/destruction/{v.id}")
                for v in self._rows(ctx, view, an)]
        return DestructionsPage(context=self.ws._context(view, "/#/requests"), cases=rows,
                                can_request=ctx.allows("destruction.manage")
                                and entitlements.includes(view.tenant.edition, "destroy"),
                                plan_note=self._plan_note(view), simulation=SIMULATION)

    def brief(self, view: View, an, agent: Agent) -> CaseBrief | None:
        """The newest case on this asset that was not cancelled before anything was disposed of."""
        cases, plans = self._log(view.tenant.id)
        for record in sorted(cases.values(), key=lambda r: r.seq, reverse=True):
            if record.body["asset_key"] != agent.key:
                continue
            v = self._view(view.ctx, view, an, record, self._replay(view, record, plans))
            if v.decision != "cancelled":
                return CaseBrief(id=v.id, number=v.number, state=v.decision, headline=v.headline,
                                 console=f"/#/destruction/{v.id}")
        return None

    def has_cases(self, tenant_id: str) -> bool:
        return any(e.kind == "destruction_requested" for e in self.inv.store.events(tenant_id))

    def notes(self, ctx: AuthContext, view: View, an) -> list[CaseNote]:
        notes = []
        for v in self._rows(ctx, view, an):
            if v.decision in ("cancelled", "partial_disposal", "certified_sample"):
                continue
            step = NEXT_WORDS.get(v.next_actions[0], v.next_actions[0].replace("_", " ")) if v.next_actions else "Open it"
            if v.decision == "reopened":
                detail = v.milestones[-1]["text"] if v.milestones else "The earlier record is kept and superseded."
            elif v.decision == "blocked":
                detail = v.blocked_by[0]["reason"] if v.blocked_by else v.summary
            elif v.recovery:
                x = v.recovery[0]
                detail = (f"{x['item']} could be recovered until {x['until']}. The date passing confirms nothing."
                          if x["recheck"] == "due" else
                          f"{x['item']} can still be recovered until {x['until']}; {x['custodian']} holds it.")
            elif v.decision == "draft":
                detail = "Drafted. Nothing is handed off until someone else clears the disposal list."
            else:
                detail = v.summary
            notes.append(CaseNote(id=v.id, number=v.number, state=v.decision,
                                  title=f"{v.number} · {v.asset.name}: {v.headline}", detail=detail, next_step=step,
                                  asset=v.asset, console=f"/#/destruction/{v.id}"))
        return sorted(notes, key=lambda n: (NOTE_ORDER.get(n.state, 9), n.number))

    # -- a draft and its clearance --

    def request(self, ctx: AuthContext, **raw) -> DestructionView:
        """Record a draft case with its manifest. Nothing is handed off until someone else clears that manifest."""
        view, an = self.ws._open(ctx, "destruction.manage")
        ws = self.ws
        key = raw.get("operation_key")
        if not isinstance(key, str) or not KEY.fullmatch(key):
            raise InvalidRequest("operation_key must be 1 to 64 letters, digits, dots, colons, underscores or hyphens.")
        case_id = make_id("dst", view.tenant.id, ctx.principal, key)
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
            raise InvalidRequest("Only a system on your systems list can have a disposal case.")
        ret = self._retirement(view, an, agent)
        name = agent.display_name or agent.key
        plan = self._manifest(view, an, agent, ret, name)
        checkpoint = self._checkpoint(view, an, agent, ret)
        blockers = self._blockers(ret, plan, checkpoint)
        retire = next((text for code, text in blockers if code == "retire_first"), None)
        if retire:
            raise CaseRefused("retire_first", retire)
        for record in cases.values():
            if record.body["asset_key"] == agent.key:
                stopped = self._replay(view, record, plans).stopped
                if stopped is None or stopped["disposition"] != "cancelled":
                    raise CaseRefused("case_open", "This system already has a disposal case. Evidence that "
                                                   "something came back reopens that case; a second one is never "
                                                   "opened beside it.")
        if blockers:
            raise CaseRefused(*blockers[0])
        record, run, _ = ret
        now = self.inv.clock()
        body = {"asset_key": agent.key, "asset_name": name, "reason": reason, "retirement_id": record.id,
                "retirement_number": record.number, "owner_name": run.owner_name}
        self.inv.store.append_event(
            view.tenant.id, "destruction_requested", subject=case_id, actor=ctx.principal, at=now,
            payload={"key": key, "digest": digest, "client": ctx.client,
                     "number": next_number(self.inv.store, view.tenant.id), "body": body, "checkpoint": checkpoint,
                     "manifest_digest": plan["digest"]})
        return self.status(ctx, case_id)

    def _record_step(self, ctx: AuthContext, case_id: str, permission: str, kind: str, build, *,
                     expected_revision: int | None = None):
        """Check a step against the case as it stands now, and record it only if it is allowed."""
        view, an = self.ws._open(ctx, permission)
        record, run = self._load(view, case_id)
        if run.stopped:
            raise NotPending("This case was stopped. Nothing more is cleared, handed off or signed on it.")
        if expected_revision is not None and expected_revision != len(record.events):
            raise StaleRevision()
        payload = build(view, record, run, self._weigh(view, an, record, run))
        if payload is None:
            return self._view(ctx, view, an, record, run)
        self.inv.store.append_event(view.tenant.id, kind, subject=record.id, actor=ctx.principal,
                                    at=self.inv.clock(), payload=payload)
        return self.status(ctx, case_id)

    def decide(self, ctx: AuthContext, case_id: str, expected_digest: str | None, decision: str,
               note: str | None = None, items: list | None = None, condition: str | None = None):
        """A reviewer clears the exact list that was read, all of it or the items named, refuses it with a reason,
        or withdraws a clearance before any work has started. Never the requester, never an MCP caller."""
        if decision not in ("approve", "reject", "withdraw"):
            raise InvalidRequest("decision must be approve, reject or withdraw.")
        said = self.ws.typed_text(note, "note", 300, required=decision in ("reject", "withdraw"))
        terms = self.ws.typed_text(condition, "condition", 300, required=False) if condition is not None else None
        if decision != "approve" and (items or terms):
            raise InvalidRequest("Only a clearance names items or carries a condition.")

        def build(view, record, run, w):
            if ctx.principal == record.by:
                raise SelfApproval("The person who asked for this cannot clear it. Someone else has to.")
            if run.certified():
                raise NotPending("This version of the list is already signed.")
            if decision == "withdraw":
                if w["approval"]["state"] != "current":
                    raise NotPending("No clearance is in force, so there is nothing to withdraw.")
                started = [h["subject"] for h in run.handoffs if h["generation"] == run.generation]
                if started or any(x["counted"] and x["seq"] >= run.floor for x in run.receipts):
                    raise CaseRefused("work_started", "Work has started under this clearance"
                                      + (f": a task for {_names(started[:3])} is with its custodian" if started
                                         else "") + ". A clearance is withdrawn before work starts. To stop now, "
                                      "stop the case: what was done stays on the record.")
                return {"decision": "withdraw", "digest": w["digest"], "note": said}
            if not w["retired"]:
                raise CaseRefused("retire_first", f"{record.body['retirement_number']} is not retired within its "
                                                  "checked scope. Verify the retirement again first.")
            if w["preserved"] and decision == "approve":
                raise CaseRefused("preservation_required", f"{PRESERVE_TEXT} Nothing of this system's is cleared for "
                                                           "disposal.")
            if expected_digest != w["digest"]:
                raise StaleRevision()
            chosen = None
            if items:
                rows = [self._row(w["plan"], name) for name in items]
                if any(r is None or r["cls"] not in ("destroy", "revoke_or_detach") for r in rows):
                    raise InvalidRequest("A clearance in part names items from the two lists of work: what is "
                                         "disposed of and what is revoked or detached. Use the reference beside "
                                         "each, such as M3.")
                chosen = sorted({r["key"] for r in rows})
                if len(chosen) == len(w["targets"]):
                    chosen = None                               # every item named: the whole list
            # What was on the list they read, kept with the decision: the exact list, not a later one.
            seen = [{"ref": r["ref"], "label": r["label"], "class": r["cls"]} for r in w["plan"]["rows"]]
            return {"decision": decision, "digest": expected_digest, "seen": seen,
                    **({"note": said} if said else {}), **({"items": chosen} if chosen else {}),
                    **({"condition": terms} if terms else {})}
        return self._record_step(ctx, case_id, "destruction.review", "destruction_decided", build)

    def task(self, ctx: AuthContext, case_id: str, item: str, operation_key: str) -> DestructionView:
        """Record a disposal task for the named custodian of one target. Nothing is sent and nothing is disposed of."""
        if not isinstance(operation_key, str) or not KEY.fullmatch(operation_key):
            raise InvalidRequest("operation_key is not valid.")

        def build(view, record, run, w):
            row = self._row(w["plan"], item)
            if row is None:
                raise NotFound()
            if w["preserved"]:
                # Before every other rule, on every plan, and for a retry as for a first request.
                raise CaseRefused("preservation_required",
                                  f"{PRESERVE_TEXT} Nothing of this system's is handed off for disposal, a retry "
                                  "included.")
            if row["cls"] == "hold":
                raise CaseRefused("held", f"\"{row['label']}\" is under a hold. Nothing is handed off for it, a retry "
                                          "included, until whoever placed the hold lifts it.")
            if row["cls"] not in ("destroy", "revoke_or_detach"):
                raise CaseRefused("not_disposable", f"\"{row['label']}\" is kept. Nothing is handed off for it.")
            if operation_key in run.keys:
                return None                                  # delivered twice: the original stands
            state = w["approval"]["state"]
            if state == "stale":
                raise CaseRefused("manifest_changed", "The disposal list, or the retirement case under it, changed after "
                                                      "this was cleared. It is cleared again as it stands now.")
            if state == "expired":
                raise CaseRefused("approval_expired", "The clearance has lapsed. It is given again first.")
            if state != "current":
                raise CaseRefused("not_approved", "Nothing is handed off until someone who did not ask for this has "
                                                  "cleared the disposal list as it stands.")
            if row["key"] not in w["covered"]:
                raise CaseRefused("not_cleared", f"\"{row['label']}\" is not in the part of the list that was "
                                                 f"cleared. Cleared: {_names(w['approval']['cleared'])}. Nothing is "
                                                 "handed off for it until a reviewer clears it too.")
            kept = next((x for x in w["retention"] if x["key"] == row["key"]), None)
            if kept:
                raise CaseRefused("retention_not_passed", f"\"{row['label']}\" is blocked by retention. "
                                                          f"{kept['says']} Nothing is handed off for it, a retry "
                                                          "included.")
            if not w["retired"]:
                raise CaseRefused("retire_first", f"{record.body['retirement_number']} is not retired within its "
                                                  "checked scope. Verify the retirement again first.")
            if w["collateral"]:
                raise CaseRefused("collateral_impact", "Another service was affected by a change. Nothing more is "
                                                       "handed off until its owner has looked.")
            return {"item": row["key"], "ref": row["ref"], "label": row["label"], "to": row["custodian"],
                    "method": row["method"], "key": operation_key}
        return self._record_step(ctx, case_id, "destruction.manage", "destruction_task", build)

    @staticmethod
    def _row(plan: dict, name) -> dict | None:
        if not isinstance(name, str):
            return None
        said = name.strip().casefold()
        return next((r for r in plan["rows"] if said in ((r["ref"] or "").casefold(), r["label"].casefold())
                     and said), None)

    # -- receipts --

    def _clean_rows(self, record: CaseRecord, plan: dict, tenant_id: str, collected: datetime, rows: list):
        accepted, rejected = [], []
        stamp = iso(collected)
        for number, raw in enumerate(rows, start=1):
            if not isinstance(raw, dict) or not set(raw) <= ROW_FIELDS:
                raise InvalidRequest("A row of proof of disposal takes " + ", ".join(sorted(ROW_FIELDS)) + ", and nothing else.")
            if screen({k: v for k, v in raw.items() if k != "items"}):
                raise InvalidRequest("Proof of disposal never carries a credential.")

            def reject(reason: str) -> None:
                rejected.append({"row": number, "reason": reason})

            kind = raw.get("kind") or "state"
            if kind not in ON_A_ROW + ABOUT_THE_CASE:
                reject("unknown_kind")
                continue
            source, result = _line(raw.get("source"), 80), _line(raw.get("result"), 200)
            if not source or not result:
                reject("source_and_result_required")
                continue
            try:
                occurred = parse_timestamp(raw.get("occurred_at"))
            except (ValueError, TypeError):
                reject("bad_timestamp")
                continue
            if occurred > collected:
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
            items = raw.get("items")
            if items is not None and (not isinstance(items, list) or len(items) > MAX_IDS
                                      or len(set(map(str, items))) != len(items)
                                      or not all(isinstance(v, str) and ENTRY.fullmatch(v) for v in items)):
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
            row = None
            if kind in ON_A_ROW + ("restored",):
                row = self._row(plan, raw.get("item"))
                if row is None:
                    reject("not_in_manifest")              # the manifest is never widened or narrowed by a receipt
                    continue
                if row["authority"] is None:
                    reject("kept_not_a_target")
                    continue
            if kind == "inventory":
                if items is None or result.casefold() not in ("complete", "partial"):
                    reject("inventory_needs_items_and_complete_or_partial")
                    continue
                result = result.casefold()
            elif kind == "state":
                result = _canon(row["expects"], result)
            clean = {"key": row["key"] if row else None, "label": row["label"] if row else None,
                     "authority": row["authority"] if row else None, "by_entry": bool(row and row["entries"]),
                     "source": source, "kind": kind, "result": result, "occurred_at": iso(occurred), "until": until,
                     "ref": _line(raw.get("ref"), 120), "items": items, "attributed": raw.get("attributed", "no"),
                     "evidence": evidence if kind in ON_A_ROW else None, "attested_by": attested_by,
                     "excludes": excludes}
            clean["id"] = make_id("rdg", tenant_id, record.id, stamp, canonical_json(clean))
            clean["cls"] = row["cls"] if row else None
            accepted.append(clean)
        return accepted, rejected

    def receipts(self, ctx: AuthContext, case_id: str, collected_at: str, rows: list,
                 via: str | None = None) -> DestructionReceipts:
        """Import what the governing systems reported. Each receipt is weighed by the rules, never taken on trust.

        ``via`` says a connected adapter read the source. The service sets it, never a caller."""
        view, an = self.ws._open(ctx, "destruction.manage")
        record, run = self._load(view, case_id)
        if run.stopped and run.stopped["disposition"] == "cancelled":
            raise NotPending("This case was cancelled before anything was disposed of.")
        now = self.inv.clock()
        try:
            collected = parse_timestamp(collected_at)
        except (ValueError, TypeError):
            raise InvalidRequest("collected_at must be an ISO 8601 timestamp with a timezone.") from None
        if collected > now:
            raise InvalidRequest("collected_at is in the future. Proof of disposal cannot be claimed for a time that has not "
                                 "come.")
        agent = self._agent(view, record)
        ret = self._retirement(view, an, agent, record.body["retirement_id"])
        plan = self._manifest(view, an, agent, ret, record.body["asset_name"])
        accepted, rejected = self._clean_rows(record, plan, view.tenant.id, collected, rows)
        payload = {"collected_at": iso(collected), "rows": accepted, "digest": sha256(canonical_json(accepted))}
        if via is not None:
            payload["via"] = via
        replayed = any(e.kind == "destruction_receipts" and e.payload["collected_at"] == payload["collected_at"]
                       and e.payload["digest"] == payload["digest"] for e in record.events)
        if accepted and not replayed:
            cases, plans = self._log(view.tenant.id)
            self._replay(view, record, plans, _Pending("destruction_receipts", payload, ctx.principal, now))
            self.inv.store.append_event(view.tenant.id, "destruction_receipts", subject=record.id,
                                        actor=ctx.principal, at=now, payload=payload)
        return DestructionReceipts(status="replayed" if replayed else "imported", accepted=len(accepted),
                                   rejected=rejected, case=self.status(ctx, case_id))

    # -- how a case ends --

    def sign(self, ctx: AuthContext, case_id: str, expected_digest: str, note: str) -> DestructionView:
        """An independent sign-off of a manifest whose every target has its receipt. It draws a sample, no more."""
        said = self.ws.typed_text(note, "note", 300)

        def build(view, record, run, w):
            if ctx.principal == record.by:
                raise SelfApproval("The person who asked for this cannot sign it. Someone else has to.")
            if run.certified():
                raise NotPending("This version of the list is already signed.")
            if expected_digest != w["digest"]:
                raise StaleRevision()
            if not w["certifiable"]:
                raise CaseRefused("not_certifiable", "Nothing is signed while something stands open. "
                                  + w["withheld"][0])
            state = w["approval"]["state"]
            if state == "expired":
                raise CaseRefused("approval_expired", "The clearance has lapsed. It is given again before anyone "
                                                      "signs.")
            if state != "current":
                raise CaseRefused("not_approved", "The disposal list as it stands has not been cleared.")
            if w["approval"]["partial"]:
                raise CaseRefused("not_approved", "Only part of the list is cleared. Not cleared: "
                                  + _names(w["approval"]["not_cleared"]) + ".")
            return {"note": said, "digest": expected_digest,
                    "certificate": self._sample(record, run, w, ctx.principal, self.inv.clock(),
                                                view.tenant.id)}
        return self._record_step(ctx, case_id, "destruction.review", "destruction_signed", build)

    def cancel(self, ctx: AuthContext, case_id: str, expected_revision: int, note: str) -> DestructionView:
        """Stop a case. Before anything was disposed of it is cancelled; afterwards it is a partial disposal."""
        said = self.ws.typed_text(note, "note", 300)

        def build(view, record, run, w):
            if run.certified():
                raise NotPending("This case is signed. Evidence that contradicts it reopens it; it is not cancelled.")
            in_hand = [r["label"] for r in w["targets"] if w["states"][r["key"]]["state"] == "handed_off"]
            if in_hand:
                raise CaseRefused("reconcile_first", f"A task is out for {_names(in_hand[:3])} and nobody knows what "
                                                     "came of it. Bring in current proof of disposal first.")
            destroy = [r for r in w["plan"]["rows"] if r["cls"] == "destroy"]
            disposed = sum(1 for r in destroy if w["states"][r["key"]]["state"] == "disposed")
            return {"note": said, "disposition": "partial_disposal" if disposed else "cancelled",
                    "disposed": disposed, "of": len(destroy)}
        return self._record_step(ctx, case_id, "destruction.manage", "destruction_cancelled", build,
                                 expected_revision=expected_revision)
