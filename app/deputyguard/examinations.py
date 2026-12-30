"""Examinations: a frozen sample, a case for each exception, and a document request list.

A compliance officer opens an examination and works it; an auditor freezes a sample and edits nothing that
operations own; an assistant can draft a document request and do nothing else. Everything is written to the
workspace's own log and replayed on read.

* A **sample** is frozen with its population, its filter, how it was chosen, its seed or its rationale, what was
  excluded and why, the version of the evidence behind each decision, and the time. Drawing it again from the
  frozen population gives the same decisions. A decision that arrives later is not slipped in: it is listed
  apart, as a delta. Every sample frozen for a review is kept and listed. A new one replaces nothing: the review
  reports the sample that is relied on, which is the first one frozen until a compliance officer marks another,
  with a reason, and nobody marks a sample they drew themselves. A working sample is private to the person who
  drew it and changes nothing anyone else reads. How a random sample is drawn is published, step by step, so
  that it can be drawn again outside this product.
* An **exception case** assigns one gap in one decision to one person, once, with what protects the business
  meanwhile and a due date. Accepting the risk until a date is a decision. It supplies no evidence, the gap stays
  a gap, and the case cannot be closed as resolved while the record still lacks what was missing. A closed case
  can be retested by someone who neither opened nor closed it. A failed retest reopens it and the earlier
  closure stays in its history.
* A **document request** has a scope, a responsible person, a due date, a status, an approved redaction and a
  delivery record. A production lists what went and what did not, so a partial production cannot pass for a
  whole one. Nothing is sent to anyone: a production is a record of what a person handed over, elsewhere.

No status here is a finding about compliance, and nothing is a legal conclusion.
"""
from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel

from .authz import AuthContext
from .domain import canonical_json, iso, make_id, sha256
from .errors import CaseRefused, InvalidRequest, KeyConflict, NotFound, SelfApproval, StaleRevision
from .quarantines import KEY
from .service import View, valid_id
from .workspace import WorkspaceRef

GAP_WORDS = {
    "vendor_revision": "the vendor score's revision is missing", "notice_reference": "the notice reference is missing",
    "model_revision": "the model revision is missing", "human_review": "the review record is missing",
    "reason": "the recorded reason is missing", "deployment": "the issuing deployment is missing",
}
REDACTIONS = ("none", "identifiers_removed", "privileged_withheld")
STEPS = {"draft": ("requested", "withdrawn"), "requested": ("received", "withdrawn"),
         "received": ("approved", "withdrawn"), "approved": ("withdrawn",), "produced": (), "withdrawn": ()}
OUTCOMES = ("approved", "declined", "referred", "priced", "other")
MAX_SAMPLE = 200
SEPARATOR = "\x1f"
RETESTS = ("passed", "failed")
# How a random sample is drawn. Published so that anyone can draw it again with a spreadsheet or a few lines of
# code and get the same decisions. The wording follows _draw below, line for line.
METHOD_NAME = "Hash-ordered draw, version 1"
METHOD_STEPS = (
    "Take the frozen population: every decision reference the decision source lists in the examination's period, "
    "after the filter and the exclusions. It is kept with the sample, in ascending order of reference.",
    "For each reference, write the sample label, then the single character U+001F (unit separator), then the "
    "reference, as UTF-8 text.",
    "Take the SHA-256 of that text and write it as 64 lowercase hexadecimal characters.",
    "Sort the references by that value, ascending, compared as text. If two values were ever equal, the order "
    "of the population decides.",
    "The sample is the first N references in that order. It is listed in ascending order of reference.",
)
METHOD_NOTES = {
    "label": "The sample label is any text of 1 to 64 characters. The same label over the same population always "
             "gives the same sample, so the label is chosen and written down before the draw.",
    "stratification": "None. A filter by outcome or by issuing system narrows the population before the draw. It "
                      "does not weight the draw.",
    "judgment": "A hand-picked sample has no draw. It is kept exactly as chosen, with who chose it and why, and "
                "there is nothing to redraw.",
}


# --- models ---------------------------------------------------------------------------------------------------------

class ExamRef(BaseModel):
    id: str
    ref: str
    title: str


class SampleView(BaseModel):
    id: str
    exam: ExamRef
    snapshot: str
    method: str                      # random | judgment
    seed: str | None
    rationale: str | None
    size: int
    filter: dict
    exclusions: list[dict]
    population: dict                 # {count, refs}
    selected: list[str]
    evidence_digest: str
    frozen_at: str
    frozen_by: str
    rerun: dict                      # {matches, selected}: the same draw from the frozen population, made now
    delta: dict                      # {added, removed, evidence_changed}: what changed since, kept apart
    says: str
    private: bool = False            # a working sample: only the person who drew it can open it
    relied: bool = False             # whether this is the sample the review reports
    relied_mark: dict | None = None  # {how, by, by_says, at, recorded_at, reason} when it is
    frozen_by_says: str = ""         # the person, by name and role
    recorded_at: str | None = None   # when this computer stored it
    redraw: dict = {}                # {applies, matches, says}: a hand-picked sample has nothing to redraw
    result: dict = {}                # {sampled, supported, with_gaps, not_found}, as the record stands now
    method_name: str = ""
    how_to_redraw: list[str] = []
    inclusion: dict = {}             # the rule the population was built by, and the rule behind each exclusion
    decisions: list[dict] = []       # the selected decisions with what is on record for each
    digest: str = ""                 # a fingerprint of the sample as frozen


class SamplePreview(BaseModel):
    exam: ExamRef
    recorded: bool                   # always false: a preview stores nothing
    method: str
    seed: str | None
    rationale: str | None
    size: int
    filter: dict
    exclusions: list[dict]
    population: dict
    would_select: list[str]
    would_be: str                    # the label the sample would take, such as EX-21:r2
    private: bool
    changes_headline: bool
    says: str


class Revision(BaseModel):
    id: str
    snapshot: str
    method: str
    seed: str | None
    rationale: str | None
    size: int
    population: int
    frozen_at: str
    recorded_at: str | None
    frozen_by: str
    frozen_by_says: str
    private: bool
    relied: bool
    result: dict
    says: str


class RevisionsView(BaseModel):
    workspace: WorkspaceRef
    exam: ExamRef
    relied: dict | None              # {sample_id, snapshot, how, by, by_says, at, recorded_at, reason}
    revisions: list[Revision]        # every shared sample, oldest first
    working: list[Revision]          # the caller's own working samples and nobody else's
    marks: list[dict]                # every mark, oldest first
    can: dict[str, bool]
    says: str


class MethodView(BaseModel):
    name: str
    steps: list[str]
    notes: dict[str, str]
    check: dict                      # a worked example anyone can redo
    says: str


class PersonName(BaseModel):
    id: str | None
    name: str | None
    status: str


class ExceptionView(BaseModel):
    id: str
    number: str
    exam: ExamRef | None             # None for a case about evidence of testing or oversight: it has no sampled decision
    decision: dict | None            # {id, ref}
    evidence: dict | None = None     # {kind, asset_id, asset_name} where the case is about a piece of evidence
    about: dict                      # {text, href, label}: what the case is about, in words, and where it is read
    gap: str
    gap_says: str
    state: str                       # open | risk_accepted | closed
    owner: PersonName
    interim_protection: str
    due: str
    overdue: bool
    accepted_until: str | None
    accepted_by: str | None
    acceptance_note: str | None
    evidence_on_record: bool
    opened_at: str
    opened_by: str
    revision: int
    replayed: bool
    history: list[dict]
    can: dict[str, bool]
    says: str
    opened_by_says: str = ""
    recorded_at: str | None = None
    accepted_by_says: str | None = None
    closed: dict | None = None       # {by, by_says, at, note} of the closure that stands
    criteria: str | None = None      # what has to be true for the case to stay closed
    retest_due: str | None = None
    retests: list[dict] = []         # {at, recorded_at, by, by_says, result, note}
    reopened: dict | None = None     # the failed retest that reopened it, if one did
    refused: dict | None = None      # {by, by_says, at, note} while the risk owner's refusal stands
    answer: dict | None = None       # {response, note, by_says, at, says}: what the person it was given to said
    decider: dict = {}               # {role, says, named}: who decides on the risk here


class ExceptionsPage(BaseModel):
    workspace: WorkspaceRef
    cases: list[ExceptionView]
    says: str


class RequestItem(BaseModel):
    id: str
    exam: ExamRef
    scope: str
    assignee: PersonName
    due: str
    status: str                      # draft | requested | received | approved | produced | withdrawn
    sent: bool                       # always false: nothing is sent in this build
    reference: str | None            # where the received document is kept. Never its content.
    redaction: str | None
    approved_by: str | None
    delivery: dict | None
    requested_through: str
    revision: int
    replayed: bool = False
    next_steps: list[str]


class RequestsView(BaseModel):
    workspace: WorkspaceRef
    exam: ExamRef
    items: list[RequestItem]
    productions: list[dict]
    summary: dict
    can: dict[str, bool]
    says: str


# --- replay, from the store alone ---------------------------------------------------------------------------------

def _snap(event) -> dict:
    return {**event.payload, "at": event.at, "by": event.actor, "by_name": event.actor_name,
            "recorded_at": event.recorded_at}


def samples(store, tenant_id: str) -> dict[str, list[dict]]:
    """Every shared frozen sample, per examination, oldest first. A working sample is not among them."""
    out: dict[str, list[dict]] = {}
    for event in store.events(tenant_id, "sample_frozen"):
        if not event.payload.get("private"):
            out.setdefault(event.subject, []).append(_snap(event))
    return out


def working(store, tenant_id: str) -> dict[str, list[dict]]:
    """Every working sample, per examination, oldest first. Each belongs to the sign-in that drew it."""
    out: dict[str, list[dict]] = {}
    for event in store.events(tenant_id, "sample_frozen"):
        if event.payload.get("private"):
            out.setdefault(event.subject, []).append(_snap(event))
    return out


def marks(store, tenant_id: str) -> dict[str, list[dict]]:
    """Every time a person marked a sample as the one relied on, per examination, oldest first."""
    out: dict[str, list[dict]] = {}
    for event in store.events(tenant_id, "sample_relied"):
        out.setdefault(event.subject, []).append({**event.payload, "at": event.at, "by": event.actor,
                                                  "by_name": event.actor_name, "recorded_at": event.recorded_at})
    return out


def relied_index(store, tenant_id: str, exam_id: str, frozen: list[dict]) -> int:
    """Which shared sample the review reports: the one last marked, or the first frozen while nobody has marked one."""
    marked = marks(store, tenant_id).get(exam_id, [])
    if marked:
        for index, snap in enumerate(frozen):
            if snap["id"] == marked[-1]["sample_id"]:
                return index
    return 0


def exceptions(store, tenant_id: str, today: date) -> dict[str, dict]:
    cases: dict[str, dict] = {}
    for event in store.events(tenant_id):
        if event.kind == "exception_opened":
            cases[event.subject] = {**event.payload, "id": event.subject, "at": event.at, "by": event.actor,
                                    "by_name": event.actor_name, "recorded_at": event.recorded_at,
                                    "accepted": None, "closed": None, "criteria": None, "retest_due": None,
                                    "refused": None, "answer": None,
                                    "retests": [], "reopened": None, "closers": set(), "deciders": set(),
                                    "events": [event]}
        elif event.kind in EXCEPTION_STEPS and event.subject in cases:
            case = cases[event.subject]
            case["events"].append(event)
            if event.kind == "exception_decided":
                said = {"by": event.actor, "by_name": event.actor_name, "at": event.at, "note": event.payload["note"]}
                if event.payload["outcome"] == "risk_refused":      # a refusal ends an acceptance that stood
                    case["accepted"], case["refused"] = None, said
                else:
                    case["accepted"], case["refused"] = {**said, "until": event.payload["until"]}, None
                    case["retest_due"] = event.payload.get("retest_due") or case["retest_due"]
                case["deciders"].add(event.actor)
            elif event.kind == "exception_answered":
                case["answer"] = {**event.payload, "by": event.actor, "by_name": event.actor_name, "at": event.at}
            elif event.kind == "exception_closed":
                case["closed"] = {"by": event.actor, "by_name": event.actor_name, "at": event.at,
                                  "note": event.payload["note"]}
                case["closers"].add(event.actor)
                case["reopened"] = None
            elif event.kind == "exception_criteria":
                case["criteria"], case["retest_due"] = event.payload["criteria"], event.payload["retest_due"]
            else:
                retest = {"at": event.at, "recorded_at": event.recorded_at, "by": event.actor,
                          "by_name": event.actor_name, "result": event.payload["result"], "note": event.payload["note"]}
                case["retests"].append(retest)
                if retest["result"] == "failed":            # the closure stays in the history; it no longer stands
                    if case["closed"] is None:              # nor does an acceptance whose protection was not there
                        case["accepted"] = None
                    case["closed"], case["reopened"] = None, retest
    for case in cases.values():
        accepted = case["accepted"]
        case["state"] = ("closed" if case["closed"] else
                         "risk_accepted" if accepted and today <= date.fromisoformat(accepted["until"]) else "open")
    return cases


def by_gap(store, tenant_id: str, today: date) -> dict[tuple[str, str], dict]:
    """(decision id, gap) to its case."""
    return {(c["decision_id"], c["gap"]): c for c in exceptions(store, tenant_id, today).values()}


EXCEPTION_STEPS = ("exception_decided", "exception_closed", "exception_criteria", "exception_retested",
                   "exception_answered")


def gap_words(case: dict) -> str:
    """What a case is about being missing. Read by the case, its notices and the reports."""
    evidence = case.get("evidence")
    if evidence:
        said = evidence["kind_says"][0].lower() + evidence["kind_says"][1:]
        return f"{said} is not on record" + (f" for {evidence['asset_name']}" if evidence["asset_name"] else "")
    return GAP_WORDS[case["gap"]]


def about(case: dict, exam=None) -> dict:
    evidence = case.get("evidence")
    if not evidence:
        return {"text": f"{exam.ref}, decision {case['decision_ref']}" if exam else f"decision {case['decision_ref']}",
                "href": f"/decision/{case['decision_id']}", "label": "Open the decision's trace"}
    if evidence["asset_id"]:
        return {"text": f"Evidence of testing for {evidence['asset_name']}", "href": f"/asset/{evidence['asset_id']}",
                "label": f"Open {evidence['asset_name']}"}
    return {"text": "Evidence of oversight of the organisation", "href": "/assurance/evidence", "label": "Open the evidence list"}


class Examinations:
    def __init__(self, workspace) -> None:
        self.ws = workspace
        self.inv = workspace.inv
        self.store = workspace.inv.store

    # -- shared --

    @property
    def reads(self):
        return self.ws.compliance

    def _exam(self, view: View, exam_id) -> tuple[ExamRef, dict]:
        exam, payload = self.reads._exam(view, exam_id)
        return ExamRef(id=exam.id, ref=exam.ref, title=exam.title), payload

    def _person(self, view: View, an, ref: str | None, name: str | None) -> PersonName:
        person = an.people_by_ref.get(ref) if ref else None
        return PersonName(id=person.id if person else None, name=(person.display_name if person else None) or name,
                          status=an.person_state(person) if person else "not_on_roster")

    def _date(self, value, name: str) -> str:
        try:
            return date.fromisoformat(value).isoformat() if isinstance(value, str) and len(value) == 10 else 1 / 0
        except (ValueError, ZeroDivisionError):
            raise InvalidRequest(f"{name} must be a date (YYYY-MM-DD).") from None

    # -- examinations --

    def exam_open(self, ctx: AuthContext, ref: str, title: str, period_start: str, period_end: str):
        self.inv.require(ctx, "compliance.manage")
        view = self.inv.view(ctx)
        ref = self.ws.typed_text(ref, "ref", 24)
        if not all(ch.isalnum() or ch in "-_." for ch in ref):
            raise InvalidRequest("ref is a short reference such as EX-21: letters, digits, dash, dot or underscore.")
        start, end = self._date(period_start, "period_start"), self._date(period_end, "period_end")
        if start > end:
            raise InvalidRequest("The period ends before it starts.")
        exam_id = make_id("exm", view.tenant.id, ref)
        if exam_id in self.reads._exams(view.tenant.id):
            raise CaseRefused("exists", "An examination with that reference is already recorded.")
        self.store.append_event(view.tenant.id, "exam_opened", subject=exam_id, actor=ctx.principal,
                                at=self.inv.clock(), payload={
                                    "ref": ref, "title": self.ws.typed_text(title, "title", 160),
                                    "period_start": start, "period_end": end, "sample": [], "method": "not chosen yet",
                                    "rationale": None})
        return next(row for row in self.reads.exams_list(ctx).exams if row.id == exam_id)

    # -- samples --

    def _population(self, view: View, payload: dict, flt: dict, excluded: set[str]) -> dict[str, dict]:
        out = {}
        for ref, entry in self.reads._decisions(view).items():
            record = entry["record"]
            if not payload["period_start"] <= record.occurred_at[:10] <= payload["period_end"] or ref in excluded:
                continue
            if flt.get("outcomes") and record.result not in flt["outcomes"]:
                continue
            if flt.get("system"):
                agent, _ = self.reads._issuer(view, record)
                if agent is None or agent.key != flt["system"]:
                    continue
            out[ref] = entry
        return out

    @staticmethod
    def _draw(refs: list[str], seed: str, size: int) -> list[str]:
        return sorted(sorted(refs, key=lambda ref: sha256(f"{seed}{SEPARATOR}{ref}"))[:size])

    def _who(self, tenant_id: str, key: str, name: str | None = None) -> str:
        return self.ws.ext("base").who(tenant_id, key, name)

    def sampling_method(self, ctx: AuthContext) -> MethodView:
        """How a random sample is drawn, with a small worked example that can be redone by hand."""
        self.inv.require(ctx, "compliance.read")
        refs, label = ["A-1", "A-2", "A-3", "A-4"], "example"
        values = {ref: sha256(f"{label}{SEPARATOR}{ref}") for ref in refs}
        return MethodView(
            name=METHOD_NAME, steps=list(METHOD_STEPS), notes=dict(METHOD_NOTES),
            check={"label": label, "population": refs, "values": values, "size": 2,
                   "sample": self._draw(refs, label, 2)},
            says="Published so that a sample can be drawn again outside DeputyGuard. A sample that was drawn here "
                 "keeps its label, its population and this method's name, and those three are all a redraw needs.")

    def _result(self, view: View, refs: list[str]) -> tuple[dict, list]:
        rows, not_found, _, _ = self.reads._support(view, refs)
        supported = sum(1 for row in rows if row.supported)
        return ({"sampled": len(refs), "supported": supported, "with_gaps": len(rows) - supported,
                 "not_found": len(not_found)}, rows)

    def _label(self, exam: ExamRef, snap: dict, number: int) -> str:
        return f"{exam.ref}:{'w' if snap.get('private') else 'r'}{number}"

    def _inclusion(self, view: View, payload: dict, snap: dict) -> dict:
        sources = [view.scope_cfg[key].label or key for key in sorted(
            {entry["record"].scope_key for entry in self.reads._decisions(view).values()})]
        flt = snap["filter"]
        narrowed = []
        if flt.get("outcomes"):
            narrowed.append("outcome is " + " or ".join(flt["outcomes"]))
        if flt.get("system"):
            narrowed.append(f"issued by the system with key {flt['system']}")
        return {
            "rule": (f"Every decision reference that {' and '.join(sources) or 'the decision source'} lists with a "
                     f"decision date from {payload['period_start']} to {payload['period_end']}"
                     + (f", where {' and '.join(narrowed)}" if narrowed else "") + ", less the exclusions below."),
            "period": [payload["period_start"], payload["period_end"]], "sources": sources,
            "excluded_rule": ("Left out one by one by the person who froze the sample, each with the reason they "
                              "gave. No rule removes a decision automatically." if snap["exclusions"] else
                              "Nothing was left out. No rule removes a decision automatically: a decision is "
                              "left out only one by one, by the person freezing the sample, with a reason."),
        }

    def _sample(self, view: View, exam: ExamRef, payload: dict, snap: dict, number: int,
                relied: dict | None = None) -> SampleView:
        tenant_id = view.tenant.id
        frozen = snap["population"]
        flt, excluded = snap["filter"], {x["ref"] for x in snap["exclusions"]}
        now = self._population(view, payload, flt, excluded)
        random = snap["method"] == "random"
        rerun = self._draw(frozen, snap["seed"], snap["size"]) if random else list(snap["selected"])
        changed = sorted(ref for ref, evidence in snap["evidence"].items()
                         if ref in now and now[ref]["record"].id != evidence)
        result, rows = self._result(view, snap["selected"])
        matches = rerun == snap["selected"]
        redraw = ({"applies": True, "matches": matches,
                   "says": ("Drawn again from the frozen population with the same label: the same decisions."
                            if matches else "Drawn again from the frozen population with the same label: a "
                                            "different result. That should not happen and wants looking into.")}
                  if random else
                  {"applies": False, "matches": None,
                   "says": "Hand-picked: there is nothing to redraw. The list is kept exactly as it was chosen, "
                           "with who chose it and why."})
        mine = bool(relied and relied["sample_id"] == snap["id"])
        return SampleView(
            id=snap["id"], exam=exam, snapshot=self._label(exam, snap, number), method=snap["method"],
            seed=snap["seed"], rationale=snap["rationale"], size=snap["size"], filter=flt,
            exclusions=snap["exclusions"], population={"count": len(frozen), "refs": frozen},
            selected=snap["selected"], evidence_digest=snap["digest"], frozen_at=iso(snap["at"]),
            frozen_by=snap["by"], rerun={"matches": matches, "selected": rerun},
            delta={"added": sorted(set(now) - set(frozen)), "removed": sorted(set(frozen) - set(now)),
                   "evidence_changed": changed},
            says=("A working sample. Only the person who drew it can open it, and no figure anyone else reads "
                  "comes from it." if snap.get("private") else
                  "Frozen. Drawing it again from the frozen population gives the same decisions. Anything that "
                  "arrived or changed afterwards is listed as a delta and is not part of this sample."
                  if random else
                  "Frozen as it was chosen. Anything that arrived or changed afterwards is listed as a delta and "
                  "is not part of this sample."),
            private=bool(snap.get("private")), relied=mine, relied_mark=relied if mine else None,
            frozen_by_says=self._who(tenant_id, snap["by"], snap.get("by_name")),
            recorded_at=iso(snap["recorded_at"]) if snap.get("recorded_at") else None, redraw=redraw, result=result,
            method_name=METHOD_NAME if random else "Chosen by judgment",
            how_to_redraw=list(METHOD_STEPS) if random else [METHOD_NOTES["judgment"]],
            inclusion=self._inclusion(view, payload, snap),
            decisions=[{"id": row.id, "ref": row.ref, "outcome": row.outcome, "decided_at": row.decided_at,
                        "system": row.system, "supported": row.supported, "missing": row.missing,
                        "evidence": row.evidence} for row in rows],
            digest="sha256:" + sha256(canonical_json({k: snap[k] for k in (
                "id", "method", "seed", "rationale", "size", "filter", "exclusions", "population", "selected",
                "digest")})))

    def _planned(self, view: View, payload: dict, method: str, size, seed, rationale, selected, outcomes, system,
                 exclusions) -> dict:
        """Check what was asked for and work out the sample. Nothing is stored here."""
        if method not in ("random", "judgment"):
            raise InvalidRequest("method must be random or judgment.")
        flt: dict = {}
        if outcomes:
            if any(o not in OUTCOMES for o in outcomes):
                raise InvalidRequest(f"outcomes are among: {', '.join(OUTCOMES)}.")
            flt["outcomes"] = sorted(set(outcomes))
        if system:
            flt["system"] = self.ws.typed_text(system, "system", 64)
        left_out = []
        for row in exclusions or []:
            if not isinstance(row, dict) or set(row) != {"ref", "reason"}:
                raise InvalidRequest("Each exclusion is {ref, reason}.")
            left_out.append({"ref": self.ws.typed_text(row["ref"], "ref", 64),
                             "reason": self.ws.typed_text(row["reason"], "reason", 200)})
        population = self._population(view, payload, flt, {x["ref"] for x in left_out})
        refs = sorted(population)
        if method == "random":
            if selected or rationale:
                raise InvalidRequest("A random sample takes a size and a sample label, not a list or a rationale.")
            if not isinstance(size, int) or not 1 <= size <= min(MAX_SAMPLE, len(refs) or 1) or size > len(refs):
                raise InvalidRequest(f"size must be between 1 and the population in scope ({len(refs)}).")
            seed = self.ws.typed_text(seed, "seed", 64)
            chosen = self._draw(refs, seed, size)
        else:
            if seed or size:
                raise InvalidRequest("A judgment sample takes the chosen decisions and a rationale, not a sample label or a size.")
            rationale = self.ws.typed_text(rationale, "rationale", 300)
            if not isinstance(selected, list) or not 1 <= len(selected) <= MAX_SAMPLE \
                    or any(ref not in population for ref in selected) or len(set(selected)) != len(selected):
                raise InvalidRequest("selected must list decisions that are in the population in scope, each once.")
            chosen = sorted(selected)
        evidence = {ref: population[ref]["record"].id for ref in refs}
        return {"method": method, "seed": seed, "rationale": rationale, "size": len(chosen), "filter": flt,
                "exclusions": left_out, "population": refs, "selected": chosen, "evidence": evidence,
                "digest": "sha256:" + sha256(canonical_json(evidence))}

    def _next(self, tenant_id: str, exam_id: str, principal: str, private: bool) -> int:
        if private:
            return sum(1 for s in working(self.store, tenant_id).get(exam_id, []) if s["by"] == principal) + 1
        return len(samples(self.store, tenant_id).get(exam_id, [])) + 1

    def sample_preview(self, ctx: AuthContext, exam_id: str, method: str, size: int | None = None,
                       seed: str | None = None, rationale: str | None = None, selected: list | None = None,
                       outcomes: list | None = None, system: str | None = None,
                       exclusions: list | None = None, keep: str | None = None) -> SamplePreview:
        """What freezing with these choices would select. It stores nothing and nobody else can see it."""
        self.inv.require(ctx, "audit.sample")
        view = self.inv.view(ctx)
        exam, payload = self._exam(view, exam_id)
        if keep not in (None, "shared", "working"):
            raise InvalidRequest("keep must be shared or working.")
        private = keep == "working"
        plan = self._planned(view, payload, method, size, seed, rationale, selected, outcomes, system, exclusions)
        number = self._next(view.tenant.id, exam.id, ctx.principal, private)
        label = f"{exam.ref}:{'w' if private else 'r'}{number}"
        first = not private and number == 1
        if private:
            says = (f"This would be kept as {label}, a working sample only you can open. No figure anyone else "
                    "reads would change.")
        elif first:
            says = (f"This would be kept as {label}. It is the first sample frozen for this examination, so the examination "
                    "would report it until a compliance officer marks another as the one relied on.")
        else:
            says = (f"This would be kept as {label}, beside the samples already frozen. The examination's result would "
                    "not change: it follows the sample marked as relied on, and nobody marks a sample they drew "
                    "themselves.")
        return SamplePreview(
            exam=exam, recorded=False, method=plan["method"], seed=plan["seed"], rationale=plan["rationale"],
            size=plan["size"], filter=plan["filter"], exclusions=plan["exclusions"],
            population={"count": len(plan["population"])}, would_select=plan["selected"], would_be=label,
            private=private, changes_headline=first, says=says + " Nothing has been stored yet.")

    def sample_freeze(self, ctx: AuthContext, exam_id: str, method: str, size: int | None = None,
                      seed: str | None = None, rationale: str | None = None, selected: list | None = None,
                      outcomes: list | None = None, system: str | None = None,
                      exclusions: list | None = None, private: bool = False) -> SampleView:
        self.inv.require(ctx, "audit.sample")
        view = self.inv.view(ctx)
        exam, payload = self._exam(view, exam_id)
        plan = self._planned(view, payload, method, size, seed, rationale, selected, outcomes, system, exclusions)
        number = self._next(view.tenant.id, exam.id, ctx.principal, private)
        parts = ("w", ctx.principal, str(number)) if private else (str(number),)
        snap = {"id": make_id("smp", view.tenant.id, exam.id, *parts), **plan}
        if private:
            snap["private"] = True
        self.store.append_event(view.tenant.id, "sample_frozen", subject=exam.id, actor=ctx.principal,
                                at=self.inv.clock(), payload=snap)
        return self.sample_get(ctx, snap["id"])

    def sample_freeze_private(self, ctx: AuthContext, exam_id: str, **choices) -> SampleView:
        """Freeze a working sample. It is the drawer's own workpaper and changes nothing anyone else reads."""
        return self.sample_freeze(ctx, exam_id, private=True, **choices)

    def _relied(self, tenant_id: str, exam: ExamRef, frozen: list[dict]) -> dict | None:
        """Which shared sample the review reports, and on whose word."""
        if not frozen:
            return None
        marked = marks(self.store, tenant_id).get(exam.id, [])
        last = marked[-1] if marked else None
        index = next((i for i, snap in enumerate(frozen) if last and snap["id"] == last["sample_id"]), None)
        if index is not None:
            return {"sample_id": frozen[index]["id"], "snapshot": self._label(exam, frozen[index], index + 1),
                    "how": "marked", "by": last["by"], "by_says": self._who(tenant_id, last["by"], last.get("by_name")),
                    "at": iso(last["at"]),
                    "recorded_at": iso(last["recorded_at"]) if last.get("recorded_at") else None,
                    "reason": last["reason"]}
        return {"sample_id": frozen[0]["id"], "snapshot": self._label(exam, frozen[0], 1), "how": "first_frozen",
                "by": None, "by_says": None, "at": iso(frozen[0]["at"]), "recorded_at": None,
                "reason": "The first sample frozen for this examination. Nobody has marked another as the one relied on."}

    def sample_get(self, ctx: AuthContext, sample_id: str) -> SampleView:
        self.inv.require(ctx, "compliance.read")
        view = self.inv.view(ctx)
        if valid_id(sample_id, "smp"):
            tenant_id = view.tenant.id
            for exam_id, snaps in samples(self.store, tenant_id).items():
                for number, snap in enumerate(snaps, start=1):
                    if snap["id"] == sample_id:
                        exam, payload = self._exam(view, exam_id)
                        return self._sample(view, exam, payload, snap, number, self._relied(tenant_id, exam, snaps))
            for exam_id, snaps in working(self.store, tenant_id).items():
                own = [snap for snap in snaps if snap["by"] == ctx.principal]
                for number, snap in enumerate(own, start=1):
                    if snap["id"] == sample_id:
                        exam, payload = self._exam(view, exam_id)
                        return self._sample(view, exam, payload, snap, number)
        raise NotFound()

    def _revision(self, view: View, exam: ExamRef, snap: dict, number: int, relied: dict | None) -> Revision:
        result, _ = self._result(view, snap["selected"])
        mine = bool(relied and relied["sample_id"] == snap["id"])
        return Revision(
            id=snap["id"], snapshot=self._label(exam, snap, number), method=snap["method"], seed=snap["seed"],
            rationale=snap["rationale"], size=snap["size"], population=len(snap["population"]),
            frozen_at=iso(snap["at"]), recorded_at=iso(snap["recorded_at"]) if snap.get("recorded_at") else None,
            frozen_by=snap["by"], frozen_by_says=self._who(view.tenant.id, snap["by"], snap.get("by_name")),
            private=bool(snap.get("private")), relied=mine, result=result,
            says=(f"{result['supported']} of {result['sampled']} have the support that was asked for, as the "
                  "record stands now."))

    def sample_revisions(self, ctx: AuthContext, exam_id: str) -> RevisionsView:
        """Every sample frozen for one review, which of them the review reports, and on whose word."""
        self.inv.require(ctx, "compliance.read")
        view = self.inv.view(ctx)
        exam, _ = self._exam(view, exam_id)
        tenant_id = view.tenant.id
        frozen = samples(self.store, tenant_id).get(exam.id, [])
        relied = self._relied(tenant_id, exam, frozen)
        own = [snap for snap in working(self.store, tenant_id).get(exam.id, []) if snap["by"] == ctx.principal]
        by_id = {snap["id"]: self._label(exam, snap, n) for n, snap in enumerate(frozen, start=1)}
        own_workspace = not view.tenant.synthetic
        return RevisionsView(
            workspace=self.ws._workspace(view), exam=exam, relied=relied,
            revisions=[self._revision(view, exam, snap, n, relied) for n, snap in enumerate(frozen, start=1)],
            working=[self._revision(view, exam, snap, n, None) for n, snap in enumerate(own, start=1)],
            marks=[{"sample_id": m["sample_id"], "snapshot": by_id.get(m["sample_id"], ""), "by": m["by"],
                    "by_says": self._who(tenant_id, m["by"], m.get("by_name")), "at": iso(m["at"]),
                    "recorded_at": iso(m["recorded_at"]) if m.get("recorded_at") else None, "reason": m["reason"]}
                   for m in marks(self.store, tenant_id).get(exam.id, [])],
            can={"freeze": own_workspace and ctx.allows("audit.sample"),
                 "working": own_workspace and ctx.allows("audit.sample"),
                 "rely": own_workspace and ctx.allows("compliance.manage") and bool(frozen)},
            says="Every sample frozen for this examination is kept. A new one replaces nothing. The examination reports the "
                 "one that is relied on: the first one frozen, until a compliance officer marks another and says "
                 "why. Nobody marks a sample they drew themselves. A working sample is private to the person who "
                 "drew it.")

    def sample_rely(self, ctx: AuthContext, exam_id: str, sample_id: str, reason: str) -> RevisionsView:
        """Mark one shared sample as the one this review reports. The earlier mark stays in the record."""
        self.inv.require(ctx, "compliance.manage")
        view = self.inv.view(ctx)
        exam, _ = self._exam(view, exam_id)
        tenant_id = view.tenant.id
        frozen = samples(self.store, tenant_id).get(exam.id, [])
        snap = next((s for s in frozen if s["id"] == sample_id), None) if valid_id(sample_id, "smp") else None
        if snap is None:
            raise NotFound()                       # a working sample is not there to be marked, whoever asks
        why = self.ws.typed_text(reason, "reason", 300)
        if snap["by"] == ctx.principal:
            raise SelfApproval("The person who drew a sample does not mark it as the one relied on. Someone else "
                               "who may manage the examination marks it.")
        now = self._relied(tenant_id, exam, frozen)
        if now["how"] == "marked" and now["sample_id"] == snap["id"]:
            raise CaseRefused("already_relied", "That sample is already marked as the one this examination reports.")
        self.store.append_event(tenant_id, "sample_relied", subject=exam.id, actor=ctx.principal,
                                at=self.inv.clock(), payload={"sample_id": snap["id"], "reason": why})
        return self.sample_revisions(ctx, exam_id)

    # -- exception cases --

    def _case(self, ctx: AuthContext, view: View, an, case: dict, replayed: bool = False) -> ExceptionView:
        tenant_id, evidence = view.tenant.id, case.get("evidence")
        if evidence:
            exam = None
            if not self.ws.ext("compliance").room_allows(ctx, view.now, None):
                raise NotFound()                     # an audit room is for one examination, and this case is of none
            on_record = self.ws.ext("compliance").on_record(tenant_id, evidence["kind"], evidence["asset_id"])
        else:
            exam, _ = self._exam(view, case["exam_id"])
            entry = next((e for e in self.reads._decisions(view).values() if e["id"] == case["decision_id"]), None)
            missing = [l.link for l in self.reads._chain(view, entry["record"]) if l.state == "missing"] if entry else None
            on_record = missing is not None and case["gap"] not in missing
        today = view.now.date()
        state, accepted, closed, reopened = case["state"], case["accepted"], case["closed"], case["reopened"]
        own = not view.tenant.synthetic
        manage = own and ctx.allows("compliance.manage") and state != "closed"
        retests = [{"at": iso(r["at"]), "recorded_at": iso(r["recorded_at"]) if r.get("recorded_at") else None,
                    "by": r["by"], "by_says": self._who(tenant_id, r["by"], r.get("by_name")), "result": r["result"],
                    "note": r["note"]} for r in case["retests"]]
        passed = bool(retests and retests[-1]["result"] == "passed" and state == "closed")

        def words(event) -> str:
            if event.kind == "exception_retested":
                return ("Retested: passed. " if event.payload["result"] == "passed"
                        else "Retested: failed. The case is open again and the earlier closure stays here. ") \
                    + event.payload["note"]
            if event.kind == "exception_answered":
                return (f"Reference attached: {event.payload['note']}" if event.payload["response"] == "supplied"
                        else f"Said that it cannot be supplied: {event.payload['note']}")
            if event.kind == "exception_decided" and event.payload["outcome"] == "risk_refused":
                return f"Risk refused. The gap has to be closed: {event.payload['note']}"
            if event.kind == "exception_criteria":
                return "What has to be true for it to stay closed was recorded: " + event.payload["criteria"]
            return {"exception_opened": "Case opened", "exception_decided": "Risk accepted until a date",
                    "exception_closed": "Closed: the evidence is on record"}[event.kind]

        says = {"open": ("Open again. A retest after the fix failed, so the earlier closure no longer stands. "
                         "The gap is treated as a gap." if reopened else
                         "Open. The risk owner refused to accept the risk, so the gap has to be closed."
                         if case["refused"] else "Open. The gap is still a gap."),
                "risk_accepted": "The risk is accepted until a date. That is a decision: it supplies no evidence, "
                                 "and the gap is still counted as a gap.",
                "closed": ("Closed. What was missing is on record, and an independent retest passed." if passed else
                           "Closed. What was missing is on record. No independent retest has been recorded.")}[state]
        involved = {case["by"], *case["closers"], *case["deciders"]}
        named = self.ws.ext("people")._holders(tenant_id, "risk")
        # The risk owner decides. Where nobody holds that role here, the compliance officer records who decided.
        decides = ctx.allows("risk.accept") and ctx.principal != case["by"] or manage and not named
        answer = case["answer"]
        return ExceptionView(
            id=case["id"], number=case["number"], exam=exam,
            decision=None if evidence else {"id": case["decision_id"], "ref": case["decision_ref"]}, gap=case["gap"],
            evidence=evidence, about=about(case, exam), gap_says=gap_words(case), state=state,
            owner=self._person(view, an, case["owner_ref"], case["owner_name"]),
            interim_protection=case["interim_protection"], due=case["due"],
            overdue=state == "open" and today > date.fromisoformat(case["due"]),
            accepted_until=accepted["until"] if accepted else None, accepted_by=accepted["by"] if accepted else None,
            acceptance_note=accepted["note"] if accepted else None, evidence_on_record=on_record,
            opened_at=iso(case["at"]), opened_by=case["by"], revision=len(case["events"]), replayed=replayed,
            history=[{"at": iso(e.at), "by": e.actor, "text": words(e),
                      "by_says": self._who(tenant_id, e.actor, e.actor_name),
                      "recorded_at": iso(e.recorded_at) if e.recorded_at else None} for e in case["events"]],
            can={"accept_risk": own and state != "closed" and decides, "close": manage and on_record,
                 "set_criteria": own and ctx.allows("compliance.manage"),
                 "retest": own and state in ("closed", "risk_accepted") and ctx.allows("audit.retest")
                           and ctx.principal not in involved,
                 "answer": manage and state == "open" and not on_record},
            says=says, opened_by_says=self._who(tenant_id, case["by"], case.get("by_name")),
            recorded_at=iso(case["recorded_at"]) if case.get("recorded_at") else None,
            accepted_by_says=self._who(tenant_id, accepted["by"], accepted.get("by_name")) if accepted else None,
            closed={"by": closed["by"], "by_says": self._who(tenant_id, closed["by"], closed.get("by_name")),
                    "at": iso(closed["at"]), "note": closed["note"]} if closed else None,
            criteria=case["criteria"], retest_due=case["retest_due"], retests=retests,
            reopened=retests[-1] if reopened and retests else None,
            refused=None if not case["refused"] or state != "open" else {
                "by": case["refused"]["by"], "at": iso(case["refused"]["at"]), "note": case["refused"]["note"],
                "by_says": self._who(tenant_id, case["refused"]["by"], case["refused"].get("by_name"))},
            answer=None if not answer else {
                "response": answer["response"], "note": answer["note"], "at": iso(answer["at"]),
                "by_says": self._who(tenant_id, answer["by"], answer.get("by_name")),
                "says": f"Entered by {self._who(tenant_id, answer['by'], answer.get('by_name'))}"
                        f"{' for ' + answer['on_behalf_of'] if answer.get('on_behalf_of') else ''}, not verified"},
            decider={"role": "risk" if named else "compliance", "named": bool(named),
                     "says": " or ".join(h.says for h in named[:3]) if named else
                             "Compliance officer, because nobody holds the risk owner role here"})

    def exceptions_list(self, ctx: AuthContext) -> ExceptionsPage:
        view, an = self.ws._open(ctx, "compliance.read")
        cases = exceptions(self.store, view.tenant.id, view.now.date())
        rooms = self.ws.ext("compliance")            # a sign-in in an audit room lists the cases of its review only
        return ExceptionsPage(
            workspace=self.ws._workspace(view),
            cases=[self._case(ctx, view, an, c) for c in sorted(cases.values(), key=lambda c: c["at"], reverse=True)
                   if rooms.room_allows(ctx, view.now, c.get("exam_id"))],
            says="One case per gap. An accepted risk is a decision until a date, never a passed test.")

    def _load(self, ctx: AuthContext, permission: str, exception_id) -> tuple[View, object, dict]:
        view, an = self.ws._open(ctx, permission)
        case = exceptions(self.store, view.tenant.id, view.now.date()).get(exception_id) \
            if valid_id(exception_id, "exc") else None
        if case is None:
            raise NotFound()
        return view, an, case

    def exception_get(self, ctx: AuthContext, exception_id: str) -> ExceptionView:
        view, an, case = self._load(ctx, "compliance.read", exception_id)
        return self._case(ctx, view, an, case)

    def exception_open(self, ctx: AuthContext, exam_id: str, decision_id: str, gap: str, owner_id: str,
                       interim_protection: str, due: str) -> ExceptionView:
        """Assign one gap in one decision to one person. Asking again returns the case that already exists."""
        view, an = self.ws._open(ctx, "compliance.manage")
        exam, _ = self._exam(view, exam_id)
        if gap not in GAP_WORDS:
            raise InvalidRequest(f"gap is one of: {', '.join(GAP_WORDS)}.")
        protection = self.ws.typed_text(interim_protection, "interim_protection", 300)
        when = self.ws.future_date(due, "due")
        owner = self.ws.person_on_roster(view, an, owner_id)
        entry = next((e for e in self.reads._decisions(view).values() if e["id"] == decision_id), None) \
            if valid_id(decision_id, "dcn") else None
        if entry is None:
            raise NotFound()
        case_id = make_id("exc", view.tenant.id, exam.id, entry["id"], gap)
        existing = exceptions(self.store, view.tenant.id, view.now.date()).get(case_id)
        if existing is not None:
            return self._case(ctx, view, an, existing, replayed=True)
        if gap not in [l.link for l in self.reads._chain(view, entry["record"]) if l.state == "missing"]:
            raise CaseRefused("no_such_gap", "That is not missing from this decision's record, so there is nothing "
                                             "to assign.")
        number = len(self.store.events(view.tenant.id, "exception_opened")) + 1
        self.store.append_event(view.tenant.id, "exception_opened", subject=case_id, actor=ctx.principal,
                                at=self.inv.clock(), payload={
                                    "number": f"EXC-{number:04d}", "exam_id": exam.id, "decision_id": entry["id"],
                                    "decision_ref": entry["ref"], "gap": gap, "owner_ref": owner.person_id,
                                    "owner_name": owner.display_name, "interim_protection": protection, "due": when})
        self.ws.notify.dispatch(view.tenant.id)
        return self.exception_get(ctx, case_id)

    def exception_accept(self, ctx: AuthContext, exception_id: str, expected_revision: int, outcome: str,
                         until: str | None = None, note: str | None = None,
                         retest_due: str | None = None) -> ExceptionView:
        """Accept the risk until a date, or refuse it. Nothing here marks a gap as passed."""
        self.inv.require(ctx, "risk.accept" if ctx.allows("risk.accept") else "compliance.manage")
        view, an, case = self._load(ctx, "compliance.read", exception_id)
        if outcome not in ("risk_accepted", "risk_refused"):
            raise InvalidRequest("outcome must be risk_accepted or risk_refused. A gap closes only when the evidence "
                                 "is on record.")
        if not ctx.allows("risk.accept") and self.ws.ext("people")._holders(view.tenant.id, "risk"):
            raise CaseRefused("risk_owner_decides", "The risk owner of this workspace accepts or refuses the risk. "
                                                    "The person who opened the case does not.")
        if ctx.allows("risk.accept") and ctx.principal == case["by"]:
            raise SelfApproval("The person who opened a case does not decide on its risk. Someone else has to.")
        if expected_revision != len(case["events"]):
            raise StaleRevision()
        if case["state"] == "closed":
            raise CaseRefused("closed", "This case is closed.")
        accepted = outcome == "risk_accepted"
        if not accepted and (until or retest_due):
            raise InvalidRequest("A refusal has no end date and no retest date.")
        ends = self.ws.future_date(until, "until") if accepted else None
        retest = self.ws.future_date(retest_due, "retest_due") if retest_due else None
        if retest and retest > ends:
            raise InvalidRequest("The retest is due on or before the day the acceptance ends.")
        self.store.append_event(view.tenant.id, "exception_decided", subject=case["id"], actor=ctx.principal,
                                at=self.inv.clock(), payload={
                                    "outcome": outcome, "until": ends,
                                    # With no date given, the retest is due on the day the acceptance ends.
                                    "retest_due": (retest or case["retest_due"] or ends) if accepted else None,
                                    "note": self.ws.typed_text(note, "note", 300)})
        self.ws.notify.dispatch(view.tenant.id)
        return self.exception_get(ctx, exception_id)

    def exception_close(self, ctx: AuthContext, exception_id: str, expected_revision: int, note: str) -> ExceptionView:
        view, an, case = self._load(ctx, "compliance.manage", exception_id)
        if expected_revision != len(case["events"]):
            raise StaleRevision()
        if case["state"] == "closed":
            raise CaseRefused("closed", "This case is already closed.")
        if not self._case(ctx, view, an, case).evidence_on_record:
            raise CaseRefused("evidence_missing", "The record still lacks what was missing. A case closes when the "
                                                  "evidence is on record, not when someone says it is.")
        self.store.append_event(view.tenant.id, "exception_closed", subject=case["id"], actor=ctx.principal,
                                at=self.inv.clock(), payload={"note": self.ws.typed_text(note, "note", 300)})
        self.ws.notify.dispatch(view.tenant.id)
        return self.exception_get(ctx, exception_id)

    def exception_criteria(self, ctx: AuthContext, exception_id: str, expected_revision: int, criteria: str,
                           retest_due: str | None = None) -> ExceptionView:
        """Say what has to be true for the case to stay closed, and by when someone independent retests it."""
        view, an, case = self._load(ctx, "compliance.manage", exception_id)
        if expected_revision != len(case["events"]):
            raise StaleRevision()
        self.store.append_event(view.tenant.id, "exception_criteria", subject=case["id"], actor=ctx.principal,
                                at=self.inv.clock(), payload={
                                    "criteria": self.ws.typed_text(criteria, "criteria", 300),
                                    "retest_due": self.ws.future_date(retest_due, "retest_due") if retest_due else None})
        return self.exception_get(ctx, exception_id)

    def exception_retest(self, ctx: AuthContext, exception_id: str, expected_revision: int, result: str,
                         note: str) -> ExceptionView:
        """Record an independent retest of a closed case, or of what an accepted risk stands on. A failed one reopens
        the case and keeps what was recorded before."""
        view, an, case = self._load(ctx, "audit.retest", exception_id)
        if result not in RETESTS:
            raise InvalidRequest(f"result must be one of: {', '.join(RETESTS)}.")
        what = self.ws.typed_text(note, "note", 300)
        if expected_revision != len(case["events"]):
            raise StaleRevision()
        if case["state"] == "open":
            raise CaseRefused("not_closed", "A retest is of a fix, or of what protects the business while a risk is "
                                            "accepted. This case is open, so there is nothing to retest yet.")
        if ctx.principal in {case["by"], *case["closers"], *case["deciders"]}:
            raise SelfApproval("The person who opened, decided or closed a case does not sign its independent "
                               "retest. Someone else has to.")
        self.store.append_event(view.tenant.id, "exception_retested", subject=case["id"], actor=ctx.principal,
                                at=self.inv.clock(), payload={"result": result, "note": what})
        self.ws.notify.dispatch(view.tenant.id)
        return self.exception_get(ctx, exception_id)

    # -- the document request list --

    def _requests(self, tenant_id: str) -> tuple[dict[str, dict], dict[str, list[dict]]]:
        items: dict[str, dict] = {}
        productions: dict[str, list[dict]] = {}
        for event in self.store.events(tenant_id):
            p = event.payload
            if event.kind == "evidence_request_drafted":
                items[event.subject] = {**p, "id": event.subject, "status": "draft", "reference": None,
                                        "redaction": None, "approved_by": None, "delivery": None, "revision": 1,
                                        "by": event.actor}
            elif event.kind == "evidence_request_status" and event.subject in items:
                item = items[event.subject]
                item["status"], item["revision"] = p["status"], item["revision"] + 1
                if p.get("reference"):
                    item["reference"] = p["reference"]
                if p["status"] == "approved":
                    item["redaction"], item["approved_by"] = p["redaction"], event.actor
            elif event.kind == "production_recorded":
                manifest = {**p, "at": iso(event.at), "by": event.actor, "sent": False}
                productions.setdefault(event.subject, []).append(manifest)
                for produced in p["produced"]:
                    item = items.get(produced["id"])
                    if item:
                        item["status"], item["revision"] = "produced", item["revision"] + 1
                        item["delivery"] = {"recipient": p["recipient"], "at": iso(event.at), "by": event.actor,
                                            "production": p["number"], "sent": False}
        return items, productions

    def _item(self, view: View, an, exam: ExamRef, item: dict, replayed: bool = False) -> RequestItem:
        return RequestItem(
            id=item["id"], exam=exam, scope=item["scope"],
            assignee=self._person(view, an, item["assignee_ref"], item["assignee_name"]), due=item["due"],
            status=item["status"], sent=False, reference=item["reference"], redaction=item["redaction"],
            approved_by=item["approved_by"], delivery=item["delivery"], requested_through=item["client"],
            revision=item["revision"], replayed=replayed, next_steps=list(STEPS[item["status"]]))

    def evidence_requests_list(self, ctx: AuthContext, exam_id: str) -> RequestsView:
        view, an = self.ws._open(ctx, "compliance.read")
        exam, _ = self._exam(view, exam_id)
        items, productions = self._requests(view.tenant.id)
        mine = [self._item(view, an, exam, i) for i in items.values() if i["exam_id"] == exam.id]
        live = [i for i in mine if i.status not in ("draft", "withdrawn")]
        produced = sum(1 for i in live if i.status == "produced")
        manage = ctx.allows("compliance.manage")
        return RequestsView(
            workspace=self.ws._workspace(view), exam=exam, items=mine, productions=productions.get(exam.id, []),
            summary={"requested": len(live), "produced": produced, "missing": len(live) - produced},
            can={"draft": manage, "step": manage, "produce": manage and any(i.status == "approved" for i in mine)},
            says="A draft asks nobody. A production is a record of what a person handed over, elsewhere: DeputyGuard "
                 "sends nothing and holds no document, only where each one is kept.")

    def evidence_request_draft(self, ctx: AuthContext, exam_id: str, scope: str, assignee_id: str, due: str,
                               operation_key: str) -> RequestItem:
        """Propose one document request. It is a draft: nothing is asked of anyone until a person confirms it."""
        view, an = self.ws._open(ctx, "compliance.manage")
        exam, _ = self._exam(view, exam_id)
        if not isinstance(operation_key, str) or not KEY.fullmatch(operation_key):
            raise InvalidRequest("operation_key is not valid.")
        body = {"exam_id": exam.id, "scope": self.ws.typed_text(scope, "scope", 200),
                "due": self.ws.future_date(due, "due")}
        person = self.ws.person_on_roster(view, an, assignee_id)
        body.update(assignee_ref=person.person_id, assignee_name=person.display_name)
        item_id = make_id("erq", view.tenant.id, exam.id, operation_key)
        items, _ = self._requests(view.tenant.id)
        if item_id in items:
            if any(items[item_id][k] != v for k, v in body.items()):
                raise KeyConflict()
            return self._item(view, an, exam, items[item_id], replayed=True)
        self.store.append_event(view.tenant.id, "evidence_request_drafted", subject=item_id, actor=ctx.principal,
                                at=self.inv.clock(), payload={**body, "client": ctx.client})
        items, _ = self._requests(view.tenant.id)
        return self._item(view, an, exam, items[item_id])

    def evidence_request_status(self, ctx: AuthContext, request_id: str, expected_revision: int, status: str,
                                reference: str | None = None, redaction: str | None = None) -> RequestItem:
        view, an = self.ws._open(ctx, "compliance.manage")
        items, _ = self._requests(view.tenant.id)
        item = items.get(request_id) if valid_id(request_id, "erq") else None
        if item is None:
            raise NotFound()
        if status not in ("requested", "received", "approved", "withdrawn"):
            raise InvalidRequest("status must be requested, received, approved or withdrawn. An item is produced "
                                 "only by recording a production.")
        if expected_revision != item["revision"]:
            raise StaleRevision()
        if status not in STEPS[item["status"]]:
            raise CaseRefused("not_that_step", f"An item that is {item['status']} cannot become {status}.")
        payload: dict = {"status": status}
        if status == "received":
            payload["reference"] = self.ws.typed_text(reference, "reference", 200)
        if status == "approved":
            if redaction not in REDACTIONS:
                raise InvalidRequest(f"Approving an item needs its redaction: one of {', '.join(REDACTIONS)}.")
            payload["redaction"] = redaction
        self.store.append_event(view.tenant.id, "evidence_request_status", subject=item["id"], actor=ctx.principal,
                                at=self.inv.clock(), payload=payload)
        exam, _ = self._exam(view, item["exam_id"])
        items, _ = self._requests(view.tenant.id)
        return self._item(view, an, exam, items[item["id"]])

    def production_record(self, ctx: AuthContext, exam_id: str, recipient: str, note: str | None = None) -> RequestsView:
        """Record what was handed over. What was not stays listed as missing, in the same record."""
        view, an = self.ws._open(ctx, "compliance.manage")
        exam, _ = self._exam(view, exam_id)
        items, productions = self._requests(view.tenant.id)
        mine = [i for i in items.values() if i["exam_id"] == exam.id]
        ready = [i for i in mine if i["status"] == "approved"]
        if not ready:
            raise CaseRefused("nothing_to_produce", "No item is approved for production.")
        missing = [i for i in mine if i["status"] in ("requested", "received")]
        produced = [{"id": i["id"], "scope": i["scope"], "redaction": i["redaction"], "reference": i["reference"]}
                    for i in ready]
        left = [{"id": i["id"], "scope": i["scope"], "status": i["status"]} for i in missing]
        number = len(productions.get(exam.id, [])) + 1
        self.store.append_event(view.tenant.id, "production_recorded", subject=exam.id, actor=ctx.principal,
                                at=self.inv.clock(), payload={
                                    "number": number, "recipient": self.ws.typed_text(recipient, "recipient", 120),
                                    "note": self.ws.typed_text(note, "note", 300, required=False),
                                    "partial": bool(left), "produced": produced, "missing": left,
                                    "digest": "sha256:" + sha256(canonical_json({"produced": produced, "missing": left}))})
        return self.evidence_requests_list(ctx, exam_id)
