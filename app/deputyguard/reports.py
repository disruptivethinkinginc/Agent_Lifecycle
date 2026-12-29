"""Report previews: what DeputyGuard holds, laid out for a named person to review. Never a filing.

A preview is a snapshot. It is worked out once, from the same reads the console shows, and kept with a number, a
digest, its scope, who prepared it, the person named to review it, the time in UTC and in the workspace's zone,
and what was left out. A later preview of the same thing is a new snapshot: the earlier one is kept and says what
replaced it.

Two kinds:

* the **AI governance evidence appendix**: the systems the connected sources list, which of them a person brought
  under the activated pack, what a sample of decisions supports, the open exception cases, what is under a
  preservation restriction and what clocks are running. It says where it holds nothing: DeputyGuard holds no
  evidence of testing and decides nothing about actuarial validity. Its signatory checklist is never ticked from
  here, and it is one contribution to a filing that covers a whole company;
* the **deadline record** of one incident: its facts, every calculation, the clocks, counsel's decisions and the
  receipts a person recorded.

Each section says whether DeputyGuard holds what it describes: supported, partial or unsupported. No preview is
final, signed, released or submitted. No status is a finding about compliance and nothing is a legal conclusion.
"""
from __future__ import annotations

from pydantic import BaseModel

from . import clocks, obligations as ob, preservation
from .authz import AuthContext
from .compliance import LIFECYCLE_ORDER, LIFECYCLE_WORDS
from .domain import canonical_json, iso, make_id, sha256
from .errors import Forbidden, InvalidRequest, NotFound
from .examinations import GAP_WORDS
from .service import valid_id
from .workspace import WorkspaceRef

KINDS = {"ai_governance_appendix": "AI governance evidence appendix",
         "deadline_record": "Regulatory decision and deadline record"}
REDACTIONS = {"working": "Working copy: staff names and decision references are shown to people who may read them.",
              "board": "Board copy: no name of a member of staff and no decision reference."}
SAYS = ("A preview of the evidence DeputyGuard holds for the systems its connected sources list. It is not a filing, "
        "not a certification and not a conclusion about compliance, and it says nothing about the rest of the "
        "company. A named person reviews it before it is used anywhere.")
SIGNATORIES = (
    ("Signature of the senior officer who certifies or acknowledges", "Recorded outside DeputyGuard."),
    ("Signature of the chief information security officer, or the alternative the rule allows where there is none",
     "Recorded outside DeputyGuard."),
    ("The entity-wide basis for the filing: every other system, programme and control of the whole company",
     "Outside DeputyGuard. This preview covers only the systems its connected sources list."),
    ("Legal review of this appendix before it is relied on", "A named person's, recorded outside DeputyGuard."),
)


class Section(BaseModel):
    key: str
    title: str
    state: str                       # supported | partial | unsupported: whether DeputyGuard holds this
    lines: list[str]


class ReportRow(BaseModel):
    id: str
    number: str
    snapshot: str
    kind: str
    title: str
    scope: dict
    reviewer: ob.Named
    prepared_by: str
    generated_at: str
    redaction: str
    supersedes: str | None
    superseded_by: str | None


class ReportView(ReportRow):
    workspace: WorkspaceRef
    generated_local: str
    zone: str
    redaction_says: str
    sections: list[Section]
    unresolved: list[str]
    omissions: list[str]
    sources: list[str]
    signatories: list[dict]
    digest: str
    final: bool
    signed: bool
    released: bool
    submitted: bool
    says: str


class ReportsPage(BaseModel):
    workspace: WorkspaceRef
    reports: list[ReportRow]
    kinds: list[dict]
    redactions: list[dict]
    can: dict[str, bool]
    plan_note: str | None
    says: str


def previews(store, tenant_id: str) -> list[dict]:
    """Every preview, oldest first, each knowing what it replaced and what replaced it."""
    out: list[dict] = []
    newest: dict[tuple, dict] = {}
    for event in store.events(tenant_id, "report_previewed"):
        row = {**event.payload, "id": event.subject, "prepared_by": event.actor, "supersedes": None,
               "superseded_by": None}
        subject = (row["kind"], row["subject"])
        if subject in newest:
            row["supersedes"] = newest[subject]["number"]
            newest[subject]["superseded_by"] = row["number"]
        newest[subject] = row
        out.append(row)
    return out


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


class Reports:
    def __init__(self, workspace) -> None:
        self.ws = workspace
        self.inv = workspace.inv
        self.store = workspace.inv.store

    # -- the appendix --

    def _appendix(self, ctx: AuthContext, view, exam_id, board: bool) -> tuple[dict, list[Section], list[str], list[str], list[str]]:
        tenant_id = view.tenant.id
        people = self.ws.compliance.audit_population(ctx, exam_id)
        gaps = self.ws.compliance.evidence_gaps(ctx, exam_id)
        unresolved: list[str] = []

        counts = ", ".join(f"{people.by_lifecycle[name]} {LIFECYCLE_WORDS[name]}" for name in LIFECYCLE_ORDER
                           if people.by_lifecycle.get(name))
        inventory = [f"{_plural(people.systems, 'system')} in the review population: {counts}. "
                     f"{_plural(people.deployments, 'deployment')}, counted separately.", people.statement]
        if people.registry_gap:
            inventory.append(f"{_plural(len(people.registry_gap), 'system')} come from a source other than the main "
                             "register.")
        behind = [s for s in people.scope if s.status != "fresh"]
        if behind:
            unresolved.append(f"{_plural(len(behind), 'source')} for the register "
                              f"{'is' if len(behind) == 1 else 'are'} missing or out of date: "
                              + ", ".join(s.label for s in behind) + ".")

        rows = [r for r in self.ws.obligations._rows(view)]
        by_state = {state: sum(1 for r in rows if r.state == state)
                    for state in ("decided", "reviewed", "with_counsel", "disputed", "not_assessed")}
        under = sum(1 for r in rows if r.decision == "applies" and r.state in ("decided", "reviewed"))
        outside = sum(1 for r in rows if r.decision == "does_not_apply" and r.state in ("decided", "reviewed"))
        if rows:
            applicability = [
                f"Of {_plural(len(rows), 'system')}: {under} brought under an activated example pack by a named "
                f"person, {outside} recorded as outside it, {by_state['with_counsel']} with counsel, "
                f"{by_state['disputed']} disputed and {by_state['not_assessed']} not assessed.",
                f"{by_state['reviewed']} of those decisions have been reviewed by a second person.",
                "Nothing is inferred from the company's name, place or size."]
            open_rows = by_state["with_counsel"] + by_state["disputed"] + by_state["not_assessed"]
            if open_rows:
                unresolved.append(f"{_plural(open_rows, 'system')} have no settled applicability decision.")
        else:
            applicability = ["No example pack is active in this workspace, so no applicability decision is recorded."]

        decisions = [f"{gaps.supported} of {gaps.sampled} sampled decisions have every reference that was asked "
                     "for. This is a count for the decisions sampled, not a rate and not a finding about compliance."]
        for gap in gaps.gaps:
            decisions.append(f"{_plural(gap.count, 'decision')}: {GAP_WORDS.get(gap.type, gap.type)}.")
        if not board:
            decisions += [f"{d.ref}: {', '.join(GAP_WORDS.get(m, m) for m in d.missing)}."
                          for d in gaps.decisions if not d.supported]
        if gaps.incomplete:
            unresolved.append(f"{_plural(gaps.incomplete, 'sampled decision')} "
                              f"{'lacks' if gaps.incomplete == 1 else 'lack'} a reference that was asked for.")
        if gaps.not_found:
            unresolved.append(f"{_plural(len(gaps.not_found), 'sampled reference')} could not be found in the "
                              "decision source.")

        cases = self.ws.examinations.exceptions_list(ctx).cases
        states = {state: sum(1 for c in cases if c.state == state) for state in ("open", "risk_accepted", "closed")}
        exceptions = [f"{_plural(len(cases), 'exception case')}: {states['open']} open, {states['risk_accepted']} "
                      f"with a risk accepted until a date, {states['closed']} closed."
                      if cases else "No exception case is recorded."]
        if not board:
            exceptions += [f"{c.number}: {c.gap_says}, owner {c.owner.name or 'not named'}, due {c.due}, "
                           f"{c.state.replace('_', ' ')}." for c in cases]
        exceptions.append("An accepted risk is a decision until a date. It is never a passed test.")
        if states["open"]:
            unresolved.append(f"{_plural(states['open'], 'exception case')} "
                              f"{'is' if states['open'] == 1 else 'are'} open.")

        held = preservation.in_force(self.store, tenant_id, view.now)
        retired = people.by_lifecycle.get("retired", 0) + people.by_lifecycle.get("being_retired", 0)
        keeping = [f"{_plural(len(held), 'system')} "
                   f"{'is' if len(held) == 1 else 'are'} under a preservation restriction. Nothing of "
                   f"{'its' if len(held) == 1 else 'theirs'} is handed off for disposal.",
                   f"{_plural(retired, 'system')} in the population {'is' if retired == 1 else 'are'} retired or "
                   "being retired.",
                   "The matters behind a restriction are counsel's and are not part of this preview."]

        testing = ["DeputyGuard holds no evidence of validation, of bias or drift testing, or of monitoring for "
                   "these systems. It keeps a reference to such evidence when a source supplies one and decides "
                   "nothing about actuarial validity.",
                   "Vendor standards, change approvals and test results are kept in the systems that own them."]
        unresolved.append("Evidence of testing and monitoring is not held here: collect it from its owners.")

        running = self.ws.clocks.rows(tenant_id, view.now)
        tally: dict[str, int] = {}
        for clock in running:
            if clock.legal_due_utc:
                tally[clock.status] = tally.get(clock.status, 0) + 1
        deadlines = ([", ".join(f"{n} {status.replace('_', ' ')}" for status, n in sorted(tally.items())) + "."]
                     if tally else ["No reporting clock is recorded in this workspace."])
        deadlines += [f"{c.obligation['title']} covering {c.covers_year}: due {c.legal_due_local[:10]}, "
                      f"{c.status}. {'Nothing is filed from here.' if c.status in clocks.OPEN else ''}".strip()
                      for c in running if c.covers_year is not None]
        if tally.get("overdue"):
            unresolved.append(f"{_plural(tally['overdue'], 'clock')} "
                              f"{'is' if tally['overdue'] == 1 else 'are'} past the legal due time with nothing "
                              "recorded as done.")
        waiting = [p for p in self.ws.clocks.pending(tenant_id)]
        if waiting:
            unresolved.append(f"{_plural(len(waiting), 'point')} on an incident "
                              f"{'waits' if len(waiting) == 1 else 'wait'} for a named person: an unreviewed "
                              "calculation, an unconfirmed fact or an unclassified event.")

        sections = [
            Section(key="inventory", title="Systems in the review population",
                    state="supported" if people.complete else "partial", lines=inventory),
            Section(key="applicability", title="Which systems the activated pack reaches",
                    state="unsupported" if not rows else "supported" if not (
                        by_state["with_counsel"] + by_state["disputed"] + by_state["not_assessed"]) else "partial",
                    lines=applicability),
            Section(key="decisions", title="Sampled decisions and their support",
                    state="unsupported" if not gaps.sampled else "partial" if gaps.incomplete or gaps.not_found
                    else "supported", lines=decisions if gaps.sampled else ["No decision has been sampled yet."]),
            Section(key="exceptions", title="Exception cases", state="supported", lines=exceptions),
            Section(key="preservation", title="Preservation and retirement", state="supported", lines=keeping),
            Section(key="testing", title="Testing, validation and monitoring", state="unsupported", lines=testing),
            Section(key="deadlines", title="Reporting clocks", state="supported" if tally else "unsupported",
                    lines=deadlines),
        ]
        omissions = ["Consumers' names, prompts and the content of records are not held by DeputyGuard and are not "
                     "in this preview.",
                     "Counsel's matters are not in this preview.",
                     "Evidence of testing, validation and monitoring is not held.",
                     "Everything outside the systems the connected sources list: this is one contribution, not the "
                     "company's filing."]
        if board:
            omissions.append("Names of staff and decision references are left out of the board copy.")
        sources = [f"{s.label}: {s.status}" + (f", last complete {s.last_complete_at}" if s.last_complete_at else "")
                   for s in people.scope]
        scope = {"exam": people.exam.ref, "exam_id": people.exam.id, "snapshot": people.snapshot,
                 "packs": [p for p in ob.activations(self.store, tenant_id)]}
        return scope, sections, unresolved, omissions, sources

    # -- the deadline record --

    def _deadline_record(self, ctx: AuthContext, view, incident_id) -> tuple[dict, list[Section], list[str], list[str], list[str]]:
        if not ctx.allows("incidents.read"):
            raise Forbidden()
        inc = self.ws.clocks.incident_get(ctx, incident_id)
        facts = [f"{ob.FACTS[f['fact']].capitalize()}: {f['local']} ({f['zone']}), {f['utc']} in UTC; "
                 f"{'confirmed' if f['confirmed'] else 'not confirmed'}"
                 + ("; the day only" if f["precision"] == "date" else "")
                 + (f"; source: {f['source']}" if f["source"] else "") + "." for f in inc.facts]
        calcs = []
        for calc in inc.calculations:
            review = calc.review
            calcs.append(f"Calculation {calc.number}, recorded by {calc.by} at {calc.at} under pack version "
                         f"{calc.pack_version}: {calc.reason}. "
                         + (f"Review: {review['outcome']} by {review['by']} at {review['at']}." if review
                            else "Review: awaiting counsel.")
                         + (" In force." if calc.in_force else " Kept as it was worked out."))
        started = [c for c in inc.clocks if c.legal_due_utc]
        lines = [f"{c.obligation['title']} ({c.obligation['citation']}): {c.status.replace('_', ' ')}; legal due "
                 f"{c.legal_due_local} ({c.zone}), {c.legal_due_utc} in UTC; from {c.trigger['words'].lower()}; "
                 f"calculation {c.calculation}, {c.review}." for c in started]
        lines += [f"{c.obligation['title']}: {c.status.replace('_', ' ')}. {c.says}" for c in inc.clocks
                  if not c.legal_due_utc]
        decided = [f"{c.obligation['title']}: {'notify' if c.decision['decision'] == 'notice' else 'no notice'}, "
                   f"recorded by {c.decision['by']} at {c.decision['at']}; reasoning kept at "
                   f"{c.decision['reason_ref']}." for c in inc.clocks if c.decision]
        done = [f"{c.obligation['title']}: recorded as done at {c.receipt['done_at_local']} "
                f"({'late' if c.receipt['late'] else 'on time'} against {c.receipt['due_then_utc']}); receipt kept "
                f"at {c.receipt['reference']}; recorded by {c.receipt['recorded_by']}." for c in inc.clocks if c.receipt]
        unresolved = [p["says"] for p in self.ws.clocks.pending(view.tenant.id) if p["incident"]["id"] == inc.id]
        unresolved += [f"{c.obligation['title']}: no decision by counsel is recorded." for c in started
                       if not c.decision and c.status in clocks.OPEN]
        sections = [
            Section(key="facts", title="Facts, each with its own time", state="supported" if facts else "unsupported",
                    lines=facts or ["No fact has been recorded."]),
            Section(key="calculations", title="Every calculation, as it was worked out",
                    state="supported" if calcs else "unsupported", lines=calcs or ["Nothing has been worked out yet."]),
            Section(key="clocks", title="Clocks", state="supported" if started else "unsupported", lines=lines),
            Section(key="decisions", title="Decisions to notify or not", state="supported" if decided else "unsupported",
                    lines=decided or ["No decision is recorded. The decision is counsel's."]),
            Section(key="receipts", title="Receipts", state="supported" if done else "unsupported",
                    lines=done or ["No receipt is recorded. A message to staff is not a receipt, and DeputyGuard "
                                   "files nothing."]),
        ]
        omissions = ["The text of any notice and the submission itself are kept where they were made, not here.",
                     "The title a person gave this incident is left out.",
                     "No list of affected people exists in DeputyGuard: it keeps counts only."]
        sources = [f"{c.obligation['citation']}: {c.obligation['source_url']}" for c in inc.clocks
                   if c.obligation["source_url"]]
        return ({"incident": inc.number, "incident_id": inc.id, "pack": inc.pack}, sections, unresolved, omissions,
                sorted(set(sources)))

    # -- operations --

    def report_preview(self, ctx: AuthContext, kind: str, reviewer_id: str, exam_id: str | None = None,
                       incident_id: str | None = None, redaction: str = "working") -> ReportView:
        view, an = self.ws._open(ctx, "compliance.manage")
        tenant_id = view.tenant.id
        if kind not in KINDS:
            raise InvalidRequest(f"kind must be one of: {', '.join(KINDS)}. There is no filing and no certification "
                                 "among them.")
        if redaction not in REDACTIONS:
            raise InvalidRequest(f"redaction must be one of: {', '.join(REDACTIONS)}.")
        person = self.ws.person_on_roster(view, an, reviewer_id)
        if kind == "ai_governance_appendix":
            if incident_id is not None or exam_id is None:
                raise InvalidRequest("The appendix is drawn for an examination: give exam_id.")
            scope, sections, unresolved, omissions, sources = self._appendix(ctx, view, exam_id, redaction == "board")
            subject = scope["exam_id"]
        else:
            if exam_id is not None or incident_id is None:
                raise InvalidRequest("The deadline record is drawn for an incident: give incident_id.")
            scope, sections, unresolved, omissions, sources = self._deadline_record(ctx, view, incident_id)
            subject = scope["incident_id"]
        now = self.inv.clock()
        zone = ob.profile(self.store, tenant_id)["zone"] or "UTC"
        number = f"RP-{len(previews(self.store, tenant_id)) + 1:04d}"
        report_id = make_id("rpt", tenant_id, number)
        content = {"sections": [s.model_dump() for s in sections], "unresolved": unresolved, "omissions": omissions,
                   "sources": sources}
        self.store.append_event(tenant_id, "report_previewed", subject=report_id, actor=ctx.principal, at=now, payload={
            "number": number, "kind": kind, "subject": subject, "scope": scope, "redaction": redaction,
            "reviewer": {"id": person.id, "name": person.display_name}, "generated_at": iso(now),
            "generated_local": clocks.local(now, zone), "zone": zone, **content,
            "signatories": [{"what": what, "state": "open", "note": note} for what, note in SIGNATORIES]
            if kind == "ai_governance_appendix" else [],
            "digest": "sha256:" + sha256(canonical_json(content))})
        return self.report_get(ctx, report_id)

    def _row(self, row: dict) -> dict:
        return {"id": row["id"], "number": row["number"], "snapshot": row["number"], "kind": row["kind"],
                "title": KINDS[row["kind"]], "scope": row["scope"], "reviewer": row["reviewer"],
                "prepared_by": row["prepared_by"], "generated_at": row["generated_at"], "redaction": row["redaction"],
                "supersedes": row["supersedes"], "superseded_by": row["superseded_by"]}

    def _readable(self, ctx: AuthContext, row: dict) -> bool:
        return row["kind"] != "deadline_record" or ctx.allows("incidents.read")

    def reports_list(self, ctx: AuthContext) -> ReportsPage:
        from . import entitlements
        self.inv.require(ctx, "compliance.read")
        view = self.inv.view(ctx)
        included = entitlements.includes(view.tenant.edition, "compliance")
        rows = [r for r in previews(self.store, view.tenant.id) if self._readable(ctx, r)]
        return ReportsPage(
            workspace=self.ws._workspace(view), reports=[ReportRow(**self._row(r)) for r in reversed(rows)],
            kinds=[{"kind": kind, "words": words} for kind, words in KINDS.items()],
            redactions=[{"redaction": key, "words": words} for key, words in REDACTIONS.items()],
            can={"preview": ctx.allows("compliance.manage") and included and not view.tenant.synthetic},
            plan_note=None if included else entitlements.FEATURE_SAYS["compliance"], says=SAYS)

    def report_get(self, ctx: AuthContext, report_id: str) -> ReportView:
        self.inv.require(ctx, "compliance.read")
        view = self.inv.view(ctx)
        row = next((r for r in previews(self.store, view.tenant.id) if r["id"] == report_id), None) \
            if valid_id(report_id, "rpt") else None
        if row is None or not self._readable(ctx, row):
            raise NotFound()
        return ReportView(
            **self._row(row), workspace=self.ws._workspace(view), generated_local=row["generated_local"],
            zone=row["zone"], redaction_says=REDACTIONS[row["redaction"]],
            sections=[Section(**s) for s in row["sections"]], unresolved=row["unresolved"],
            omissions=row["omissions"], sources=row["sources"], signatories=row["signatories"], digest=row["digest"],
            final=False, signed=False, released=False, submitted=False, says=SAYS)
