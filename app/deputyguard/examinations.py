"""Examinations: a frozen sample, a case for each exception, and a document request list.

A compliance officer opens an examination and works it; an auditor freezes a sample and edits nothing that
operations own; an assistant can draft a document request and do nothing else. Everything is written to the
workspace's own log and replayed on read.

* A **sample** is frozen with its population, its filter, how it was chosen, its seed or its rationale, what was
  excluded and why, the version of the evidence behind each decision, and the time. Drawing it again from the
  frozen population gives the same decisions. A decision that arrives later is not slipped in: it is listed
  apart, as a delta.
* An **exception case** assigns one gap in one decision to one person, once, with what protects the business
  meanwhile and a due date. Accepting the risk until a date is a decision. It supplies no evidence, the gap stays
  a gap, and the case cannot be closed as resolved while the record still lacks what was missing.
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
from .errors import CaseRefused, InvalidRequest, KeyConflict, NotFound, StaleRevision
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


class PersonName(BaseModel):
    id: str | None
    name: str | None
    status: str


class ExceptionView(BaseModel):
    id: str
    number: str
    exam: ExamRef
    decision: dict                   # {id, ref}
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

def samples(store, tenant_id: str) -> dict[str, list[dict]]:
    """Every frozen sample, per examination, oldest first."""
    out: dict[str, list[dict]] = {}
    for event in store.events(tenant_id, "sample_frozen"):
        out.setdefault(event.subject, []).append({**event.payload, "at": event.at, "by": event.actor})
    return out


def exceptions(store, tenant_id: str, today: date) -> dict[str, dict]:
    cases: dict[str, dict] = {}
    for event in store.events(tenant_id):
        if event.kind == "exception_opened":
            cases[event.subject] = {**event.payload, "id": event.subject, "at": event.at, "by": event.actor,
                                    "accepted": None, "closed": None, "events": [event]}
        elif event.kind in ("exception_decided", "exception_closed") and event.subject in cases:
            case = cases[event.subject]
            case["events"].append(event)
            if event.kind == "exception_decided":
                case["accepted"] = {"until": event.payload["until"], "by": event.actor, "note": event.payload["note"]}
            else:
                case["closed"] = {"by": event.actor, "at": event.at, "note": event.payload["note"]}
    for case in cases.values():
        accepted = case["accepted"]
        case["state"] = ("closed" if case["closed"] else
                         "risk_accepted" if accepted and today <= date.fromisoformat(accepted["until"]) else "open")
    return cases


def by_gap(store, tenant_id: str, today: date) -> dict[tuple[str, str], dict]:
    """(decision id, gap) to its case."""
    return {(c["decision_id"], c["gap"]): c for c in exceptions(store, tenant_id, today).values()}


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
        return sorted(sorted(refs, key=lambda ref: sha256(f"{seed}\x1f{ref}"))[:size])

    def _sample(self, view: View, exam: ExamRef, payload: dict, snap: dict, number: int) -> SampleView:
        frozen = snap["population"]
        flt, excluded = snap["filter"], {x["ref"] for x in snap["exclusions"]}
        now = self._population(view, payload, flt, excluded)
        rerun = self._draw(frozen, snap["seed"], snap["size"]) if snap["method"] == "random" else list(snap["selected"])
        changed = sorted(ref for ref, evidence in snap["evidence"].items()
                         if ref in now and now[ref]["record"].id != evidence)
        return SampleView(
            id=snap["id"], exam=exam, snapshot=f"{exam.ref}:r{number}", method=snap["method"], seed=snap["seed"],
            rationale=snap["rationale"], size=snap["size"], filter=flt, exclusions=snap["exclusions"],
            population={"count": len(frozen), "refs": frozen}, selected=snap["selected"],
            evidence_digest=snap["digest"], frozen_at=iso(snap["at"]), frozen_by=snap["by"],
            rerun={"matches": rerun == snap["selected"], "selected": rerun},
            delta={"added": sorted(set(now) - set(frozen)), "removed": sorted(set(frozen) - set(now)),
                   "evidence_changed": changed},
            says="Frozen. Drawing it again from the frozen population gives the same decisions. Anything that "
                 "arrived or changed afterwards is listed as a delta and is not part of this sample.")

    def sample_freeze(self, ctx: AuthContext, exam_id: str, method: str, size: int | None = None,
                      seed: str | None = None, rationale: str | None = None, selected: list | None = None,
                      outcomes: list | None = None, system: str | None = None,
                      exclusions: list | None = None) -> SampleView:
        self.inv.require(ctx, "audit.sample")
        view = self.inv.view(ctx)
        exam, payload = self._exam(view, exam_id)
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
                raise InvalidRequest("A random sample takes a size and a seed, not a list or a rationale.")
            if not isinstance(size, int) or not 1 <= size <= min(MAX_SAMPLE, len(refs) or 1) or size > len(refs):
                raise InvalidRequest(f"size must be between 1 and the population in scope ({len(refs)}).")
            seed = self.ws.typed_text(seed, "seed", 64)
            chosen = self._draw(refs, seed, size)
        else:
            if seed or size:
                raise InvalidRequest("A judgment sample takes the chosen decisions and a rationale, not a seed or a size.")
            rationale = self.ws.typed_text(rationale, "rationale", 300)
            if not isinstance(selected, list) or not 1 <= len(selected) <= MAX_SAMPLE \
                    or any(ref not in population for ref in selected) or len(set(selected)) != len(selected):
                raise InvalidRequest("selected must list decisions that are in the population in scope, each once.")
            chosen = sorted(selected)
        number = len(samples(self.store, view.tenant.id).get(exam.id, [])) + 1
        evidence = {ref: population[ref]["record"].id for ref in refs}
        snap = {"id": make_id("smp", view.tenant.id, exam.id, str(number)), "method": method, "seed": seed,
                "rationale": rationale, "size": len(chosen), "filter": flt, "exclusions": left_out,
                "population": refs, "selected": chosen, "evidence": evidence,
                "digest": "sha256:" + sha256(canonical_json(evidence))}
        self.store.append_event(view.tenant.id, "sample_frozen", subject=exam.id, actor=ctx.principal,
                                at=self.inv.clock(), payload=snap)
        return self.sample_get(ctx, snap["id"])

    def sample_get(self, ctx: AuthContext, sample_id: str) -> SampleView:
        self.inv.require(ctx, "compliance.read")
        view = self.inv.view(ctx)
        if valid_id(sample_id, "smp"):
            for exam_id, snaps in samples(self.store, view.tenant.id).items():
                for number, snap in enumerate(snaps, start=1):
                    if snap["id"] == sample_id:
                        exam, payload = self._exam(view, exam_id)
                        return self._sample(view, exam, payload, snap, number)
        raise NotFound()

    # -- exception cases --

    def _case(self, ctx: AuthContext, view: View, an, case: dict, replayed: bool = False) -> ExceptionView:
        exam, _ = self._exam(view, case["exam_id"])
        entry = next((e for e in self.reads._decisions(view).values() if e["id"] == case["decision_id"]), None)
        missing = [l.link for l in self.reads._chain(view, entry["record"]) if l.state == "missing"] if entry else None
        on_record = missing is not None and case["gap"] not in missing
        today = view.now.date()
        state, accepted = case["state"], case["accepted"]
        manage = ctx.allows("compliance.manage") and state != "closed"
        words = {"exception_opened": "Case opened", "exception_decided": "Risk accepted until a date",
                 "exception_closed": "Closed: the evidence is on record"}
        says = {"open": "Open. The gap is still a gap.",
                "risk_accepted": "The risk is accepted until a date. That is a decision: it supplies no evidence, "
                                 "and the gap is still counted as a gap.",
                "closed": "Closed. What was missing is on record."}[state]
        return ExceptionView(
            id=case["id"], number=case["number"], exam=exam,
            decision={"id": case["decision_id"], "ref": case["decision_ref"]}, gap=case["gap"],
            gap_says=GAP_WORDS[case["gap"]], state=state,
            owner=self._person(view, an, case["owner_ref"], case["owner_name"]),
            interim_protection=case["interim_protection"], due=case["due"],
            overdue=state == "open" and today > date.fromisoformat(case["due"]),
            accepted_until=accepted["until"] if accepted else None, accepted_by=accepted["by"] if accepted else None,
            acceptance_note=accepted["note"] if accepted else None, evidence_on_record=on_record,
            opened_at=iso(case["at"]), opened_by=case["by"], revision=len(case["events"]), replayed=replayed,
            history=[{"at": iso(e.at), "by": e.actor, "text": words[e.kind]} for e in case["events"]],
            can={"accept_risk": manage, "close": manage and on_record}, says=says)

    def exceptions_list(self, ctx: AuthContext) -> ExceptionsPage:
        view, an = self.ws._open(ctx, "compliance.read")
        cases = exceptions(self.store, view.tenant.id, view.now.date())
        return ExceptionsPage(
            workspace=self.ws._workspace(view),
            cases=[self._case(ctx, view, an, c) for c in sorted(cases.values(), key=lambda c: c["at"], reverse=True)],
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
                         until: str | None = None, note: str | None = None) -> ExceptionView:
        """Accept the risk until a date. The only decision there is: nothing here marks a gap as passed."""
        view, an, case = self._load(ctx, "compliance.manage", exception_id)
        if outcome != "risk_accepted":
            raise InvalidRequest("outcome must be risk_accepted. A gap closes only when the evidence is on record.")
        if expected_revision != len(case["events"]):
            raise StaleRevision()
        if case["state"] == "closed":
            raise CaseRefused("closed", "This case is closed.")
        self.store.append_event(view.tenant.id, "exception_decided", subject=case["id"], actor=ctx.principal,
                                at=self.inv.clock(), payload={
                                    "outcome": outcome, "until": self.ws.future_date(until, "until"),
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
