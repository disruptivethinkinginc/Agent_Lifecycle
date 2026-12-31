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

Four more are assembled the same way, from what is on record, and each says what is missing:

* the **examiner package** for one review: its scope, the systems with what the register calls each and who
  answers for it, what is not covered, how the sample was drawn and from what, every sampled decision with every
  reference, the gaps with a person and a date, the sources with their dates, and what was handed over;
* the **annual review**: scope, population, sample, test, result, exceptions and a sign-off that is never ticked
  from here;
* the **service provider accountability report**, from the provider records a person typed in;
* the **records and disposition manifest**: across every retirement and destruction case, what is under a
  preservation restriction, what was kept and what a named system reported as disposed of.

Each section says whether what it describes is on record: supported, partial or unsupported. No preview is final,
signed, released or submitted, and DeputyGuard hands nothing to anyone: a person who hands a preview over records
that themselves, in a release record. A preview is refused when it would be drawn before one of its own sources
was last complete. No status is a finding about compliance and nothing is a legal conclusion.
"""
from __future__ import annotations

from functools import partial

from pydantic import BaseModel

from . import clocks, obligations as ob, preservation
from .authz import AuthContext
from .compliance import LIFECYCLE_ORDER, LIFECYCLE_WORDS
from .domain import canonical_json, iso, make_id, sha256
from .errors import CaseRefused, Forbidden, InvalidRequest, NotFound
from .examinations import GAP_WORDS
from .service import valid_id
from .workspace import WorkspaceRef

KINDS = {"ai_governance_appendix": "AI governance evidence appendix",
         "deadline_record": "Regulatory decision and deadline record",
         "examiner_package": "Examiner package",
         "annual_review": "Annual compliance review",
         "provider_accountability": "Service provider accountability report",
         "records_disposition": "Records and disposition list"}
# What each kind is drawn for: one review, one incident, or the workspace as a whole.
SUBJECTS = {"ai_governance_appendix": "exam", "examiner_package": "exam", "annual_review": "exam",
            "deadline_record": "incident", "provider_accountability": "workspace", "records_disposition": "workspace"}
# The four reports that are read together. Each preview lists the newest of the other three.
LINKED = ("annual_review", "provider_accountability", "deadline_record", "records_disposition")
KIND_SAYS = {
    "ai_governance_appendix": "What is on record for one examination, as a contribution to a yearly filing.",
    "deadline_record": "One incident: its facts, every calculation, the clocks, the decisions and the receipts.",
    "examiner_package": "One document for an examiner: scope, systems, what is not covered, the sample, every "
                        "sampled decision, the gaps with a person and a date, the sources and what was handed over.",
    "annual_review": "Scope, population, sample, test, result, exceptions and an open sign-off.",
    "provider_accountability": "Each provider: what it provides, its systems, contract, notice terms, due "
                               "diligence and incidents.",
    "records_disposition": "Across every case: what is under a preservation restriction, what was kept and "
                           "what was reported as disposed of.",
}
AI_WORDS = {"agent_candidate": "Seen calling a model and looping over tools",
            "ai_use_observed": "A call to a model was seen",
            "potential_ai_use": "Could call a model. Not seen doing so",
            "ai_capable": "Could call a model. Not seen doing so",
            "unknown": "No sign of AI use in what the sources show"}
REFERENCE_COLUMNS = (("deployment", "Issuing system"), ("model_revision", "Model revision"),
                     ("vendor_revision", "Outside score revision"), ("human_review", "Review record"),
                     ("reason", "Reason record"), ("notice_reference", "Notice record"))
REVIEW_SIGN_OFF = (
    ("Sign-off of this annual compliance review by the officer responsible for it", "Recorded outside DeputyGuard."),
    ("Any conclusion about whether the policies and procedures are adequate and effective",
     "A named person's. DeputyGuard draws none."),
    ("Everything the examination covers that no connected source lists", "Outside DeputyGuard."),
)
REDACTIONS = {"working": "Working copy: staff names and decision references are shown to people who may read them.",
              "board": "Board copy: no name of a member of staff and no decision reference."}
SAYS = ("A preview of the evidence DeputyGuard holds for the systems its connected sources list. It is not a filing, "
        "not a certification and not a conclusion about compliance, and it says nothing about the rest of the "
        "company. A named person checks it before it is used anywhere.")
SIGNATORIES = (
    ("Signature of the senior officer who certifies or acknowledges", "Recorded outside DeputyGuard."),
    ("Signature of the chief information security officer, or the alternative the rule allows where there is none",
     "Recorded outside DeputyGuard."),
    ("The entity-wide basis for the filing: every other system, programme and control of the whole company",
     "Outside DeputyGuard. This preview covers only the systems its connected sources list."),
    ("A legal check of this appendix before it is relied on", "A named person's, recorded outside DeputyGuard."),
)


class Section(BaseModel):
    key: str
    title: str
    state: str                       # supported | partial | unsupported: whether this is on record
    lines: list[str]
    table: dict | None = None        # {name, columns, rows}: what is handed over as a table, and as a spreadsheet
    missing: list[str] = []          # what this section would need and does not have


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
    released: bool                   # always false: DeputyGuard releases nothing
    submitted: bool
    says: str
    prepared_by_says: str = ""
    recorded_at: str | None = None
    subject_kind: str = "exam"       # exam | incident | workspace
    handed_over: list[dict] = []     # release records: that a named person handed this preview to someone
    linked: list[dict] = []          # the four linked reports, each with its newest preview if there is one


class ReportsPage(BaseModel):
    workspace: WorkspaceRef
    reports: list[ReportRow]
    kinds: list[dict]
    redactions: list[dict]
    can: dict[str, bool]
    plan_note: str | None
    says: str
    linked: list[dict] = []          # the four linked reports, each with its newest preview if there is one


def previews(store, tenant_id: str) -> list[dict]:
    """Every preview, oldest first, each knowing what it replaced and what replaced it."""
    out: list[dict] = []
    newest: dict[tuple, dict] = {}
    for event in store.events(tenant_id, "report_previewed"):
        row = {**event.payload, "id": event.subject, "prepared_by": event.actor, "supersedes": None,
               "superseded_by": None, "prepared_by_name": event.actor_name,
               "recorded_at": iso(event.recorded_at) if event.recorded_at else None}
        subject = (row["kind"], row["subject"])
        if subject in newest:
            row["supersedes"] = newest[subject]["number"]
            newest[subject]["superseded_by"] = row["number"]
        newest[subject] = row
        out.append(row)
    return out


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def _table(name: str, columns: list[str], rows: list[list]) -> dict:
    return {"name": name, "columns": columns, "rows": [["" if cell is None else str(cell) for cell in row]
                                                        for row in rows]}


class Reports:
    def __init__(self, workspace) -> None:
        self.ws = workspace
        self.inv = workspace.inv
        self.store = workspace.inv.store

    # -- the appendix --

    # -- shared tables --

    def _systems_table(self, view, an, board: bool) -> dict:
        """Every system the sources list: what the register calls it, the signs of AI use seen, and who answers."""
        rows = []
        for agent in sorted(view.agents(), key=lambda a: (a.key or "~", a.id)):
            slot = an.accountable(agent)
            row = [agent.key, agent.display_name or agent.key or agent.id,
                   LIFECYCLE_WORDS[self.ws.compliance._lifecycle(agent)], agent.asset_type or "Not stated",
                   AI_WORDS[an.usage(agent).code]]
            rows.append(row if board else [*row, slot.name if slot and slot.name else "Nobody named"])
        return _table("systems", ["Key", "System", "State in the inventory", "What the systems list calls it",
                                  "Signs of AI use seen", *([] if board else ["Accountable person"])], rows)

    @staticmethod
    def _decisions_table(gaps) -> dict:
        return _table("sampled-decisions",
                      ["Decision", "Outcome", "Decided", *(words for _, words in REFERENCE_COLUMNS), "Support",
                       "Gap is with", "Due"],
                      [[d.ref, d.outcome, d.decided_at[:10], *(d.references.get(key, "") for key, _ in REFERENCE_COLUMNS),
                        "Every reference asked for" if d.supported else "Incomplete",
                        "" if d.supported else d.assigned["name"] if d.assigned else "Nobody named",
                        d.assigned["due"] if d.assigned and not d.supported else ""] for d in gaps.decisions])

    def _assurance(self, view, area: str, board: bool) -> tuple[str, list[str], dict, list[str]]:
        """One area of the assurance register as a section: its state, lines, table and what is missing."""
        testing, oversight, _, scope_says = self.ws.ext("compliance").assurance_rows(view)
        rows = testing if area == "testing" else oversight
        on = sum(1 for r in rows if r["state"] == "on_record")
        asked = sum(1 for r in rows if r["state"] == "asked")
        nobody = len(rows) - on - asked
        state = "unsupported" if not on else "supported" if on == len(rows) else "partial"
        what = "evidence of testing" if area == "testing" else "evidence of oversight"
        lines = [f"{on} of {_plural(len(rows), 'piece')} of {what} asked about "
                 f"{'is' if on == 1 else 'are'} on record, as a reference to where each is kept. "
                 f"{asked} asked of a named person and not on record yet. {nobody} with nobody asked."
                 if rows else f"No system is listed for {what} yet. {scope_says}"]
        if area == "testing":
            lines.append(scope_says)
        lines.append("A reference is typed in by a person and is not verified. DeputyGuard holds no document, "
                     "tests nothing itself and decides nothing about whether a test was good enough.")
        table = _table(
            f"{area}-evidence",
            [*(["System"] if area == "testing" else []), "Kind of evidence", "On record", "Where it is kept", "Dated",
             *([] if board else ["Asked of"]), "Due"],
            [[*([r["asset"]["name"]] if area == "testing" else []), r["kind_says"],
              {"on_record": "On record", "asked": "Not on record: asked", "not_on_record": "Not on record"}[r["state"]],
              r["reference"], r["dated"], *([] if board else [r["asked"]["of"] if r["asked"] else ""]),
              r["asked"]["due"] if r["asked"] else ""] for r in rows])
        missing = ([f"{_plural(asked + nobody, 'piece')} of {what} "
                    f"{'is' if asked + nobody == 1 else 'are'} not on record: {asked} asked of a named person, "
                    f"{nobody} with nobody asked."] if asked + nobody else [])
        return state, lines, table, missing

    def _clock_lines(self, ctx: AuthContext, running) -> list[str]:
        """Every clock that is counted, listed: the yearly ones and those of an incident."""
        lines = []
        for c in running:
            if not c.legal_due_utc:
                continue
            closing = " Nothing is filed from here." if c.status in clocks.OPEN else ""
            if c.covers_year is not None:
                lines.append(f"{c.obligation['title']} covering {c.covers_year}: due {c.legal_due_local[:10]}, "
                             f"{c.status.replace('_', ' ')}.{closing}")
            else:
                number = c.incident["number"] if c.incident and ctx.allows("incidents.read") else "an incident"
                lines.append(f"{c.obligation['title']} for {number}: due {c.legal_due_local[:16].replace('T', ' ')} "
                             f"({c.zone}), {c.status.replace('_', ' ')}.{closing}")
        return lines

    # -- the appendix --

    def _appendix(self, ctx: AuthContext, view, an, exam_id, board: bool) -> tuple[dict, list[Section], list[str], list[str], list[str]]:
        tenant_id = view.tenant.id
        people = self.ws.compliance.audit_population(ctx, exam_id)
        gaps = self.ws.compliance.evidence_gaps(ctx, exam_id)
        unresolved: list[str] = []

        counts = ", ".join(f"{people.by_lifecycle[name]} {LIFECYCLE_WORDS[name]}" for name in LIFECYCLE_ORDER
                           if people.by_lifecycle.get(name))
        inventory = [f"{_plural(people.systems, 'system')} in the examination population: {counts}. "
                     f"Running in {_plural(people.deployments, 'place')}, counted separately.", people.statement]
        if people.registry_gap:
            inventory.append(f"{_plural(len(people.registry_gap), 'system')} come from a source other than the main "
                             "register.")
        behind = [s for s in people.scope if s.status != "fresh"]
        if behind:
            unresolved.append(f"{_plural(len(behind), 'source')} for the systems list "
                              f"{'is' if len(behind) == 1 else 'are'} missing or out of date: "
                              + ", ".join(s.label for s in behind) + ".")

        rows = [r for r in self.ws.obligations._rows(view)]
        by_state = {state: sum(1 for r in rows if r.state == state)
                    for state in ("decided", "reviewed", "with_counsel", "disputed", "not_assessed")}
        under = sum(1 for r in rows if r.decision == "applies" and r.state in ("decided", "reviewed"))
        outside = sum(1 for r in rows if r.decision == "does_not_apply" and r.state in ("decided", "reviewed"))
        if rows:
            applicability = [
                f"Of {_plural(len(rows), 'system')}: {under} brought under an example rule set that was switched on by a named "
                f"person, {outside} recorded as outside it, {by_state['with_counsel']} with counsel, "
                f"{by_state['disputed']} disputed and {by_state['not_assessed']} not assessed.",
                f"{by_state['reviewed']} of those decisions have had a second check.",
                "Nothing is inferred from the company's name, place or size."]
            open_rows = by_state["with_counsel"] + by_state["disputed"] + by_state["not_assessed"]
            if open_rows:
                unresolved.append(f"{_plural(open_rows, 'system')} have no settled applicability decision.")
        else:
            applicability = ["No example rule set is switched on in this workspace, so no applicability decision is recorded."]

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

        testing_state, testing, testing_table, testing_missing = self._assurance(view, "testing", board)
        testing += ["The evidence itself (a validation report, the results of testing for unfair outcomes or for "
                    "drift, monitoring output) stays in the systems that own it. DeputyGuard decides nothing "
                    "about actuarial validity."]
        oversight_state, oversight, oversight_table, oversight_missing = self._assurance(view, "oversight", board)
        unresolved += testing_missing + oversight_missing

        running = self.ws.clocks.rows(tenant_id, view.now)
        tally: dict[str, int] = {}
        for clock in running:
            if clock.legal_due_utc:
                tally[clock.status] = tally.get(clock.status, 0) + 1
        deadlines = ([", ".join(f"{n} {status.replace('_', ' ')}" for status, n in sorted(tally.items())) + "."]
                     if tally else ["No reporting clock is recorded in this workspace."])
        deadlines += self._clock_lines(ctx, running)
        if tally.get("overdue"):
            unresolved.append(f"{_plural(tally['overdue'], 'clock')} "
                              f"{'is' if tally['overdue'] == 1 else 'are'} past the legal due time with nothing "
                              "recorded as done.")
        waiting = [p for p in self.ws.clocks.pending(tenant_id)]
        if waiting:
            unresolved.append(f"{_plural(len(waiting), 'point')} on an incident "
                              f"{'waits' if len(waiting) == 1 else 'wait'} for a named person: a calculation "
                              "nobody else has checked, an unconfirmed fact or an unclassified event.")

        sections = [
            Section(key="inventory", title="Systems in the examination population",
                    state="supported" if people.complete else "partial", lines=inventory,
                    table=self._systems_table(view, an, board)),
            Section(key="applicability", title="Which systems the rule set applies to",
                    state="unsupported" if not rows else "supported" if not (
                        by_state["with_counsel"] + by_state["disputed"] + by_state["not_assessed"]) else "partial",
                    lines=applicability),
            Section(key="decisions", title="Sampled decisions and their support",
                    state="unsupported" if not gaps.sampled else "partial" if gaps.incomplete or gaps.not_found
                    else "supported", lines=decisions if gaps.sampled else ["No decision has been sampled yet."],
                    table=self._decisions_table(gaps) if gaps.sampled and not board else None),
            Section(key="exceptions", title="Exception cases", state="supported", lines=exceptions),
            Section(key="preservation", title="Preservation and retirement", state="supported", lines=keeping),
            Section(key="testing", title="Testing, validation and monitoring", state=testing_state, lines=testing,
                    table=testing_table, missing=testing_missing),
            Section(key="oversight", title="Oversight: policy approval, the yearly report and training",
                    state=oversight_state, lines=oversight, table=oversight_table, missing=oversight_missing),
            Section(key="deadlines", title="Reporting clocks", state="supported" if tally else "unsupported",
                    lines=deadlines),
        ]
        omissions = ["Consumers' names, prompts and the content of records are not kept by DeputyGuard and are not "
                     "in this preview.",
                     "Counsel's matters are not in this preview.",
                     "The evidence of testing and of oversight itself: DeputyGuard keeps a reference to where each "
                     "piece is kept, typed in by a person and not verified.",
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
        who = partial(self.ws.ext("base").who, view.tenant.id)
        facts = [f"{ob.FACTS[f['fact']].capitalize()}: {f['local']} ({f['zone']}), {f['utc']} in UTC; "
                 f"{'confirmed' if f['confirmed'] else 'not confirmed'}"
                 + ("; the day only" if f["precision"] == "date" else "")
                 + (f"; source: {f['source']}" if f["source"] else "") + "." for f in inc.facts]
        calcs = []
        for calc in inc.calculations:
            review = calc.review
            calcs.append(f"Calculation {calc.number}, recorded by {who(calc.by)} at {calc.at} under rule set version "
                         f"{calc.pack_version}: {calc.reason}. "
                         + (f"Second check: {review['outcome']} by {who(review['by'])} at {review['at']}." if review
                            else "Second check: awaiting counsel.")
                         + (" In force." if calc.in_force else " Kept as it was worked out."))
        started = [c for c in inc.clocks if c.legal_due_utc]
        lines = [f"{c.obligation['title']} ({c.obligation['citation']}): {c.status.replace('_', ' ')}; legal due "
                 f"{c.legal_due_local} ({c.zone}), {c.legal_due_utc} in UTC; from {c.trigger['words'].lower()}; "
                 f"calculation {c.calculation}, {c.review}." for c in started]
        lines += [f"{c.obligation['title']}: {c.status.replace('_', ' ')}. {c.says}" for c in inc.clocks
                  if not c.legal_due_utc]
        decided = [f"{c.obligation['title']}: {'notify' if c.decision['decision'] == 'notice' else 'no notice'}, "
                   f"recorded by {who(c.decision['by'])} at {c.decision['at']}; reasoning kept at "
                   f"{c.decision['reason_ref']}." for c in inc.clocks if c.decision]
        done = [f"{c.obligation['title']}: recorded as done at {c.receipt['done_at_local']} "
                f"({'late' if c.receipt['late'] else 'on time'} against {c.receipt['due_then_utc']}); receipt kept "
                f"at {c.receipt['reference']}; recorded by {who(c.receipt['recorded_by'])}." for c in inc.clocks if c.receipt]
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
                    lines=done or ["No proof of disposal is recorded. A message to staff is not proof, and DeputyGuard "
                                   "files nothing."]),
        ]
        omissions = ["The text of any notice and the submission itself are kept where they were made, not here.",
                     "The title a person gave this incident is left out.",
                     "No list of affected people exists in DeputyGuard: it keeps counts only."]
        sources = [f"{c.obligation['citation']}: {c.obligation['source_url']}" for c in inc.clocks
                   if c.obligation["source_url"]]
        return ({"incident": inc.number, "incident_id": inc.id, "pack": inc.pack}, sections, unresolved, omissions,
                sorted(set(sources)))

    # -- the examiner package and the annual review: one review, assembled from what is on record --

    def _review_parts(self, ctx: AuthContext, view, an, exam_id) -> dict:
        """Everything the two review documents are assembled from. Each part is the same read the console shows."""
        package = self.ws.ext("compliance")
        gaps = self.ws.compliance.evidence_gaps(ctx, exam_id)
        population = package.decision_population(ctx, exam_id)
        revisions = self.ws.examinations.sample_revisions(ctx, exam_id)
        relied = revisions.relied
        sample = self.ws.examinations.sample_get(ctx, relied["sample_id"]) if relied else None
        return {"gaps": gaps, "population": population, "revisions": revisions, "relied": relied, "sample": sample,
                "people": self.ws.compliance.audit_population(ctx, exam_id),
                "cases": [c for c in self.ws.examinations.exceptions_list(ctx).cases if c.exam and c.exam.id == exam_id],
                "requests": self.ws.examinations.evidence_requests_list(ctx, exam_id),
                "releases": [r for r in package.releases(view.tenant.id) if r.get("exam_id") == exam_id]}

    @staticmethod
    def _scope_section(parts: dict) -> Section:
        population, exam = parts["population"], parts["population"].exam
        stated, rec = population.stated, population.reconciliation
        lines = [f"Review {exam['ref']}: {exam['title']}. Period {population.period[0]} to {population.period[1]}."]
        missing = []
        if stated:
            lines.append(f"Covers, as stated: {stated['covers']} ({stated['basis']}).")
            lines += [f"Outside the examination, as stated: {row['what']}. {row['why']}" for row in stated["outside"]]
        else:
            missing.append("Nobody has stated what this examination covers and what is outside it.")
        lines.append(rec["says"])
        if rec["state"] != "matches":
            missing.append("The population is not reconciled to the business system's own count."
                           if rec["state"] == "not_recorded" else
                           "The population differs from the business system's own count.")
        return Section(key="scope", title="Scope of the examination",
                       state="supported" if not missing else "partial" if stated else "unsupported",
                       lines=lines, missing=missing)

    @staticmethod
    def _population_section(parts: dict) -> Section:
        population = parts["population"]
        lines = [population.rule,
                 f"{_plural(population.in_period, 'decision')} in the period, of {population.in_source} the source "
                 f"lists. {population.sampled} sampled, {population.not_sampled} not sampled.",
                 "By kind of business: " + ", ".join(f"{n} {kind}" for kind, n in population.by_activity.items()) + "."
                 if population.by_activity else "The source lists no decision in the period."]
        return Section(key="population", title="Where the decisions come from",
                       state="supported" if population.in_period and all(s["status"] == "fresh" for s in population.sources)
                       else "partial" if population.in_period else "unsupported",
                       lines=lines, table=_table("decision-sources", ["Source", "Owner", "State", "Last complete"],
                                                 [[s["label"], s["owner"], s["status"], s["last_complete_at"]]
                                                  for s in population.sources]))

    @staticmethod
    def _not_covered_section(parts: dict) -> Section:
        population, people = parts["population"], parts["people"]
        lines = list(population.outside)
        if not people.complete:
            lines.append(people.statement)
        return Section(key="not_covered", title="What is not covered", state="supported", lines=lines)

    @staticmethod
    def _sample_section(parts: dict) -> Section:
        sample, relied, revisions = parts["sample"], parts["relied"], parts["revisions"]
        if sample is None:
            return Section(key="sample", title="How the sample was drawn", state="unsupported",
                           lines=["No sample has been frozen for this examination."],
                           missing=["A frozen sample: without one there is no record of how the decisions were chosen."])
        how = (f"At random, by the published method ({sample.method_name}), with the sample label "
               f"\"{sample.seed}\"." if sample.method == "random" else
               f"Chosen by judgment. The reason given: {sample.rationale}")
        lines = [f"Sample {sample.snapshot}: {sample.size} of {sample.population['count']} decisions. {how}",
                 f"Frozen by {sample.frozen_by_says} at {sample.frozen_at}.",
                 sample.inclusion["rule"], sample.inclusion["excluded_rule"]]
        lines += [f"Left out: {row['ref']}. {row['reason']}" for row in sample.exclusions]
        lines.append(f"This is the sample the examination relies on: {relied['reason']}"
                     + (f" Marked by {relied['by_says']} at {relied['at']}." if relied["how"] == "marked" else ""))
        lines.append(f"{_plural(len(revisions.revisions), 'sample')} "
                     f"{'has' if len(revisions.revisions) == 1 else 'have'} been frozen for this examination. "
                     "Every one is kept.")
        if sample.method == "random":
            lines += [f"To draw it again outside DeputyGuard: step {n}. {step}"
                      for n, step in enumerate(sample.how_to_redraw, start=1)]
        lines.append(f"Fingerprint of the sample as frozen: {sample.digest}.")
        return Section(key="sample", title="How the sample was drawn", state="supported", lines=lines,
                       table=_table("sample-population", ["Decision", "In the sample"],
                                    [[ref, "Yes" if ref in sample.selected else "No"]
                                     for ref in sample.population["refs"]]))

    def _decisions_section(self, parts: dict) -> Section:
        gaps = parts["gaps"]
        if not gaps.sampled:
            return Section(key="decisions", title="Every sampled decision", state="unsupported",
                           lines=["No decision has been sampled yet."], missing=["A sample of decisions."])
        lines = [f"{gaps.supported} of {gaps.sampled} sampled decisions have every reference that was asked for. "
                 "This is a count for the decisions sampled, not a rate and not a finding about compliance.",
                 "Each cell is a reference to where a record is kept, \"missing\" or \"does not apply\". "
                 "DeputyGuard keeps the reference, never the record."]
        if gaps.not_found:
            lines.append("Not in the decision source at all: " + ", ".join(gaps.not_found) + ".")
        return Section(key="decisions", title="Every sampled decision",
                       state="partial" if gaps.incomplete or gaps.not_found else "supported", lines=lines,
                       table=self._decisions_table(gaps))

    @staticmethod
    def _gaps_section(parts: dict) -> Section:
        gaps, cases = parts["gaps"], {c.id: c for c in parts["cases"]}
        open_rows = [d for d in gaps.decisions if not d.supported]
        rows, nobody = [], 0
        for d in open_rows:
            case = cases.get(d.assigned["case_id"]) if d.assigned else None
            nobody += d.assigned is None
            rows.append([d.ref, ", ".join(GAP_WORDS.get(m, m) for m in d.missing),
                         d.assigned["name"] if d.assigned else "Nobody named",
                         d.assigned["due"] if d.assigned else "", d.assigned["case"] if d.assigned else "",
                         d.assigned["state"].replace("_", " ") if d.assigned else "No case opened",
                         case.interim_protection if case else ""])
        lines = ([f"{_plural(len(open_rows), 'sampled decision')} "
                  f"{'lacks' if len(open_rows) == 1 else 'lack'} a reference that was asked for. "
                  f"{len(open_rows) - nobody} with a named person and a date, {nobody} with nobody named."]
                 if open_rows else ["No sampled decision lacks a reference that was asked for."])
        lines.append("An accepted risk is a decision until a date. It is never a passed test, and the gap stays a gap.")
        return Section(key="gaps", title="Gaps, each with a person and a date",
                       state="supported" if not nobody else "partial", lines=lines,
                       table=_table("gaps", ["Decision", "What is missing", "With", "Due", "Case", "State",
                                             "What protects the business meanwhile"], rows) if rows else None,
                       missing=[f"{_plural(nobody, 'gap')} {'has' if nobody == 1 else 'have'} nobody named."]
                       if nobody else [])

    @staticmethod
    def _handed_over_section(parts: dict) -> Section:
        requests, releases = parts["requests"], parts["releases"]
        summary = requests.summary
        lines = [f"{summary['requested']} documents asked for, {summary['produced']} handed over, "
                 f"{summary['missing']} not handed over yet."]
        for production in requests.productions:
            lines.append(f"Set {production['number']} to {production['recipient']} at {production['at']}: "
                         f"{len(production['produced'])} handed over"
                         + (f", {len(production['missing'])} asked for and not in it." if production["missing"] else "."))
        lines += [f"{r['number']}: {r['title']} handed to {r['recipient']} by {r['by_says']} at {r['at']} "
                  f"({r['format_says'].lower()})." for r in releases]
        lines.append("DeputyGuard sent nothing. Each line records what a person handed over, elsewhere.")
        rows = [[i.scope, i.status, i.assignee.name or "Nobody named", i.due, i.reference or "",
                 (i.redaction or "").replace("_", " ")] for i in requests.items]
        return Section(key="handed_over", title="Documents asked for and handed over",
                       state="unsupported" if not requests.items and not releases else
                       "partial" if summary["missing"] else "supported", lines=lines,
                       table=_table("documents", ["Document", "State", "With", "Due", "Where it is kept", "Redaction"],
                                    rows) if rows else None,
                       missing=[f"{_plural(summary['missing'], 'document')} asked for "
                                f"{'is' if summary['missing'] == 1 else 'are'} not handed over."]
                       if summary["missing"] else [])

    def _review_scope(self, parts: dict) -> dict:
        people = parts["people"]
        return {"exam": people.exam.ref, "exam_id": people.exam.id, "snapshot": people.snapshot}

    def _examiner_package(self, ctx: AuthContext, view, an, exam_id) -> tuple:
        parts = self._review_parts(ctx, view, an, exam_id)
        people = parts["people"]
        sections = [
            self._scope_section(parts),
            Section(key="systems", title="Systems, what the systems list calls each, and who answers for it",
                    state="supported" if people.complete else "partial", lines=[people.statement],
                    table=self._systems_table(view, an, False)),
            self._not_covered_section(parts),
            self._population_section(parts),
            self._sample_section(parts),
            self._decisions_section(parts),
            self._gaps_section(parts),
            Section(key="sources", title="Sources and their dates",
                    state="supported" if all(s.status == "fresh" for s in people.scope) else "partial",
                    lines=["Each source is listed with when it was last complete. A count in this package is a count "
                           "of what these sources list."],
                    table=_table("sources", ["Source", "State", "Last complete"],
                                 [[s.label, s.status, s.last_complete_at] for s in people.scope])),
            self._handed_over_section(parts),
        ]
        unresolved = [line for section in sections for line in section.missing]
        omissions = ["The records themselves: each cell is a reference to where a record is kept.",
                     "Consumers' names, prompts and the content of records are not kept by DeputyGuard.",
                     "Counsel's matters are not in this package.",
                     "Everything outside the systems the connected sources list."]
        sources = [f"{s.label}: {s.status}" + (f", last complete {s.last_complete_at}" if s.last_complete_at else "")
                   for s in people.scope]
        return self._review_scope(parts), sections, unresolved, omissions, sources

    def _annual_review(self, ctx: AuthContext, view, an, exam_id) -> tuple:
        parts = self._review_parts(ctx, view, an, exam_id)
        gaps, cases, people = parts["gaps"], parts["cases"], parts["people"]
        states = {state: sum(1 for c in cases if c.state == state) for state in ("open", "risk_accepted", "closed")}
        retested = sum(1 for c in cases if c.retests)
        test = ["What was tested: for each sampled decision, whether every reference that was asked for is on "
                "record. The references asked for: the issuing system, the model revision, the outside score's "
                "revision where a score was used, the review record, the reason record, and the notice record "
                "where a notice was required.",
                "What was not tested: whether any decision was right, whether a model is valid, and anything in a "
                "record DeputyGuard does not keep."]
        result = ([gaps.statement] if gaps.sampled else ["No decision has been sampled, so there is no result."])
        exceptions = [f"{_plural(len(cases), 'exception case')}: {states['open']} open, {states['risk_accepted']} "
                      f"with a risk accepted until a date, {states['closed']} closed. {retested} retested by "
                      "someone independent." if cases else "No exception case is recorded for this examination."]
        exceptions += [f"{c.number}: {c.gap_says}, with {c.owner.name or 'nobody named'}, due {c.due}, "
                       f"{c.state.replace('_', ' ')}."
                       + (f" Retest: {c.retests[-1]['result']} by {c.retests[-1]['by_says']}." if c.retests else
                          " No retest recorded.") for c in cases]
        sections = [
            self._scope_section(parts), self._population_section(parts), self._sample_section(parts),
            Section(key="test", title="What was tested", state="supported" if gaps.sampled else "unsupported",
                    lines=test),
            Section(key="result", title="Result", state="unsupported" if not gaps.sampled else
                    "partial" if gaps.incomplete or gaps.not_found else "supported", lines=result,
                    table=self._decisions_table(gaps) if gaps.sampled else None),
            Section(key="exceptions", title="Exceptions",
                    state="supported" if not states["open"] else "partial", lines=exceptions,
                    missing=[f"{_plural(states['open'], 'exception case')} "
                             f"{'is' if states['open'] == 1 else 'are'} open."] if states["open"] else []),
            Section(key="sign_off", title="Sign-off", state="unsupported",
                    lines=["Nobody signs this examination in DeputyGuard. The checklist below is never ticked from here."],
                    missing=["The sign-off of the officer responsible, recorded outside DeputyGuard."]),
        ]
        unresolved = [line for section in sections for line in section.missing]
        omissions = ["Any conclusion about adequacy or effectiveness: that is a named person's.",
                     "Everything the examination covers that no connected source lists.",
                     "Consumers' names, prompts and the content of records are not kept by DeputyGuard."]
        sources = [f"{s.label}: {s.status}" + (f", last complete {s.last_complete_at}" if s.last_complete_at else "")
                   for s in people.scope]
        return self._review_scope(parts), sections, unresolved, omissions, sources

    # -- the two workspace-wide reports of the linked four --

    def _provider_accountability(self, ctx: AuthContext, view, an) -> tuple:
        rows, named = self.ws.ext("compliance").provider_rows(view, ctx)
        lacking = [row for row in rows if row["missing"]]
        table = _table("providers", ["Provider", "What it provides", "Systems that depend on it", "Contract kept in",
                                     "Incident-notice terms", "Last due diligence", "Due diligence kept in",
                                     "Incidents", "Entered by"],
                       [[r["name"], r["provides"], ", ".join(x["name"] for x in r["systems"]), r["contract_ref"],
                         r["notice_terms"], r["diligence_date"], r["diligence_ref"],
                         ", ".join(i["number"] for i in r["incidents"]), r["by_says"]] for r in rows])
        missing = [f"{r['name']}: not recorded: {', '.join(r['missing'])}." for r in lacking]
        missing += [f"{n['name']} is named by a source and has no provider record. {n['seen_as']}." for n in named]
        sections = [
            Section(key="providers", title="Providers on record",
                    state="unsupported" if not rows else "partial" if lacking else "supported",
                    lines=[f"{_plural(len(rows), 'provider')} on record. Everything in a row was typed in by a "
                           "person and is not verified. DeputyGuard holds no contract and contacts no provider."
                           if rows else "No provider is on record."],
                    table=table if rows else None, missing=[m for m in missing if "not recorded:" in m]),
            Section(key="not_recorded", title="Named by a source, with no provider record",
                    state="supported" if not named else "unsupported",
                    lines=[f"{n['name']}: {n['seen_as']} ({n['count']} seen)." for n in named]
                    or ["Every provider a source names has a record."],
                    missing=[m for m in missing if "has no provider record" in m]),
        ]
        omissions = ["The contracts and due diligence files themselves: only where each is kept.",
                     "Any judgment of a provider. This is a list of what a person recorded."]
        return ({"workspace": view.tenant.label}, sections, missing, omissions, [])

    def _records_disposition(self, ctx: AuthContext, view, an) -> tuple:
        tenant_id = view.tenant.id
        agents = {a.id: a for a in view.agents()}
        held = preservation.in_force(self.store, tenant_id, view.now)
        kept_rows = [[agents[i].display_name or agents[i].key, preservation.reference(tenant_id, i),
                      "Preservation required. Contact Legal."] for i in sorted(held) if i in agents]
        retirements = self.ws.retirements._rows(ctx, view, an)
        destructions = self.ws.destructions._rows(ctx, view, an)
        cases = [[v.number, v.asset.name, "Retirement", v.headline, v.retired_at or "",
                  sum(1 for c in v.checks if c["state"] == "verified"), len(v.checks)] for v in retirements]
        cases += [[v.number, v.asset.name, "Disposal", v.headline, "", len(v.receipts),
                   len(v.manifest.get("rows", []))] for v in destructions]
        ledger = []
        for v in retirements:
            for check in v.checks:
                if check.get("path") != "data":
                    continue
                ledger.append([v.number, v.asset.name, check["label"], (check.get("disposition") or "not decided"),
                               check["state"].replace("_", " "), "Held: nothing handed off" if check.get("held") else "",
                               check.get("verified_at") or ""])
        for v in destructions:
            for row in v.manifest.get("rows", []):
                ledger.append([v.number, v.asset.name, row.get("label", ""), (row.get("cls") or "").replace("_", " "),
                               str(row.get("state") or row.get("retirement") or "").replace("_", " "),
                               "Held: nothing handed off" if row.get("hold") else "", ""])
        samples = sum(1 for v in destructions if v.certificate_issued)
        sections = [
            Section(key="preservation", title="Under a preservation restriction",
                    state="supported",
                    lines=[f"{_plural(len(kept_rows), 'system')} "
                           f"{'is' if len(kept_rows) == 1 else 'are'} under a preservation restriction. Nothing of "
                           f"{'its' if len(kept_rows) == 1 else 'theirs'} is handed off for disposal.",
                           "The matters behind a restriction are counsel's and are not part of this disposal list."],
                    table=_table("preservation", ["System", "Routing reference", "What to do"], kept_rows)
                    if kept_rows else None),
            Section(key="cases", title="Retirement and disposal cases",
                    state="supported" if cases else "unsupported",
                    lines=[f"{_plural(len(retirements), 'retirement case')} and "
                           f"{_plural(len(destructions), 'disposal case')}."
                           if cases else "No retirement or disposal case is recorded in this workspace."],
                    table=_table("cases", ["Case", "System", "Kind", "Where it stands", "Retired at",
                                           "Confirmed", "Of"], cases) if cases else None),
            Section(key="disposition", title="Disposition ledger across cases",
                    state="unsupported" if not ledger else "supported",
                    lines=[f"{_plural(len(ledger), 'item')} that a case leaves behind or disposes of, each with what "
                           "was decided for it and what its own system reported. DeputyGuard disposes of nothing: "
                           "a row is a decision, a hand-off or a report, never an action taken from here."
                           if ledger else "No case has recorded anything to keep or dispose of."],
                    table=_table("disposition", ["Case", "System", "Item", "Decided", "State", "Restriction",
                                                 "Reported at"], ledger) if ledger else None),
            Section(key="certificates", title="Certificates",
                    state="unsupported",
                    lines=[f"{_plural(samples, 'disposal case')} "
                           f"{'has' if samples == 1 else 'have'} a current sample certificate. A sample is not a "
                           "certificate: no certificate of disposal is ever issued from here."]),
        ]
        omissions = ["The matters behind a preservation restriction.",
                     "The content of anything kept or disposed of: DeputyGuard holds none of it.",
                     "Anything a system outside the connected sources kept or disposed of."]
        unresolved = ([f"{_plural(len(kept_rows), 'system')} under a preservation restriction: nothing of "
                       f"{'its' if len(kept_rows) == 1 else 'theirs'} can be disposed of."] if kept_rows else [])
        return ({"workspace": view.tenant.label}, sections, unresolved, omissions, [])

    # -- operations --

    def _not_before_its_sources(self, ctx: AuthContext, view, now) -> None:
        """A preview is not drawn at a time before one of its own sources was last complete."""
        moment = iso(now)
        ahead = []
        for cfg in view.tenant.scopes:
            if not ctx.can_see(cfg.environment):
                continue
            state = view.states[cfg.key]
            last = state.watermark or state.last_success_at
            if last and last > moment:
                ahead.append(f"{cfg.label or cfg.key} ({last})")
        if ahead:
            raise CaseRefused("sources_newer",
                              f"This preview would be drawn at {moment}, before a source it reads was last "
                              f"complete: {', '.join(ahead)}. A preview cannot be older than its own sources.")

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
        now = self.inv.clock()
        self._not_before_its_sources(ctx, view, now)
        about = SUBJECTS[kind]
        if redaction == "board" and kind not in ("ai_governance_appendix", "deadline_record"):
            raise InvalidRequest(f"The {KINDS[kind].lower()} is a working document. It has no board copy.")
        if about == "exam":
            if incident_id is not None or exam_id is None:
                raise InvalidRequest(f"The {KINDS[kind].lower()} is drawn for an examination: give exam_id.")
            if kind == "ai_governance_appendix":
                built = self._appendix(ctx, view, an, exam_id, redaction == "board")
            elif kind == "examiner_package":
                built = self._examiner_package(ctx, view, an, exam_id)
            else:
                built = self._annual_review(ctx, view, an, exam_id)
            subject = built[0]["exam_id"]
        elif about == "incident":
            if exam_id is not None or incident_id is None:
                raise InvalidRequest("The deadline record is drawn for an incident: give incident_id.")
            built = self._deadline_record(ctx, view, incident_id)
            subject = built[0]["incident_id"]
        else:
            if exam_id is not None or incident_id is not None:
                raise InvalidRequest(f"The {KINDS[kind].lower()} covers the whole workspace: give neither exam_id "
                                     "nor incident_id.")
            built = (self._provider_accountability(ctx, view, an) if kind == "provider_accountability"
                     else self._records_disposition(ctx, view, an))
            subject = "workspace"
        scope, sections, unresolved, omissions, sources = built
        zone = ob.profile(self.store, tenant_id)["zone"] or "UTC"
        number = f"RP-{len(previews(self.store, tenant_id)) + 1:04d}"
        report_id = make_id("rpt", tenant_id, number)
        content = {"sections": [s.model_dump() for s in sections], "unresolved": unresolved, "omissions": omissions,
                   "sources": sources}
        self.store.append_event(tenant_id, "report_previewed", subject=report_id, actor=ctx.principal, at=now, payload={
            "number": number, "kind": kind, "subject": subject, "scope": scope, "redaction": redaction,
            "reviewer": {"id": person.id, "name": person.display_name}, "generated_at": iso(now),
            "generated_local": clocks.local(now, zone), "zone": zone, **content,
            "signatories": [{"what": what, "state": "open", "note": note}
                            for what, note in {"ai_governance_appendix": SIGNATORIES,
                                               "annual_review": REVIEW_SIGN_OFF}.get(kind, ())],
            "digest": "sha256:" + sha256(canonical_json(content))})
        return self.report_get(ctx, report_id)

    def _row(self, row: dict) -> dict:
        return {"id": row["id"], "number": row["number"], "snapshot": row["number"], "kind": row["kind"],
                "title": KINDS[row["kind"]], "scope": row["scope"], "reviewer": row["reviewer"],
                "prepared_by": row["prepared_by"], "generated_at": row["generated_at"], "redaction": row["redaction"],
                "supersedes": row["supersedes"], "superseded_by": row["superseded_by"]}

    def _readable(self, ctx: AuthContext, row: dict, scope: set | None = None) -> bool:
        if scope is not None and row["scope"].get("exam_id") not in scope:
            return False                     # a sign-in in an audit room reads the previews of its review only
        return row["kind"] != "deadline_record" or ctx.allows("incidents.read")

    def _linked(self, ctx: AuthContext, rows: list[dict], scope: set | None) -> list[dict]:
        newest: dict[str, dict] = {}
        for row in rows:
            if row["kind"] in LINKED and row["superseded_by"] is None and self._readable(ctx, row, scope):
                newest[row["kind"]] = row
        return [{"kind": kind, "title": KINDS[kind], "says": KIND_SAYS[kind],
                 "latest": {"id": newest[kind]["id"], "number": newest[kind]["number"],
                            "generated_at": newest[kind]["generated_at"]} if kind in newest else None}
                for kind in LINKED]

    def reports_list(self, ctx: AuthContext) -> ReportsPage:
        from . import entitlements
        self.inv.require(ctx, "compliance.read")
        view = self.inv.view(ctx)
        included = entitlements.includes(view.tenant.edition, "compliance")
        scope = self.ws.ext("compliance").room_scope(ctx, view.now)
        every = previews(self.store, view.tenant.id)
        rows = [r for r in every if self._readable(ctx, r, scope)]
        return ReportsPage(
            workspace=self.ws._workspace(view), reports=[ReportRow(**self._row(r)) for r in reversed(rows)],
            kinds=[{"kind": kind, "words": words, "subject": SUBJECTS[kind], "says": KIND_SAYS[kind]}
                   for kind, words in KINDS.items()],
            linked=self._linked(ctx, every, scope),
            redactions=[{"redaction": key, "words": words} for key, words in REDACTIONS.items()],
            can={"preview": ctx.allows("compliance.manage") and included and not view.tenant.synthetic},
            plan_note=None if included else entitlements.FEATURE_SAYS["compliance"], says=SAYS)

    def report_get(self, ctx: AuthContext, report_id: str) -> ReportView:
        self.inv.require(ctx, "compliance.read")
        view = self.inv.view(ctx)
        every = previews(self.store, view.tenant.id)
        row = next((r for r in every if r["id"] == report_id), None) if valid_id(report_id, "rpt") else None
        package = self.ws.ext("compliance")
        scope = package.room_scope(ctx, view.now)
        if row is None or not self._readable(ctx, row, scope):
            raise NotFound()
        tenant_id = view.tenant.id
        return ReportView(
            prepared_by_says=self.ws.ext("base").who(tenant_id, row["prepared_by"], row.get("prepared_by_name")),
            recorded_at=row.get("recorded_at"), subject_kind=SUBJECTS[row["kind"]],
            handed_over=package.released(tenant_id, row["id"]), linked=self._linked(ctx, every, scope),
            **self._row(row), workspace=self.ws._workspace(view), generated_local=row["generated_local"],
            zone=row["zone"], redaction_says=REDACTIONS[row["redaction"]],
            sections=[Section(**s) for s in row["sections"]], unresolved=row["unresolved"],
            omissions=row["omissions"], sources=row["sources"], signatories=row["signatories"], digest=row["digest"],
            final=False, signed=False, released=False, submitted=False, says=SAYS)
