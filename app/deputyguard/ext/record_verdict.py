"""Where a system stands, from one function, and how firmly anything is known.

Gap package ``record`` (G-030, G-033, G-034, G-146). A system's page, its cases and the inventory used to work
out a status each for themselves, and could disagree. ``Verdicts.verdict_of`` is the only place a verdict is
made: it reads the system's own record and every out-of-service, retirement and disposal case on it, and gives
one line, stage · how firmly known · what remains. Where two records say different things it says "Evidence
disagrees", names both, and lets the more cautious one govern.

It reads the other services and changes nothing. No case is closed, superseded or altered by a verdict.
"""
from __future__ import annotations

from pydantic import BaseModel

from ..domain import parse_timestamp
from ..known import (MARK, STAGE_ORDER, STAGES, CaseLine, Disagreement, Known, RailStage, Reading, arrived,
                     SystemName, Verdict, VerdictRow, known)

from ..workspace import Context

BROUGHT_BY = ("import_coverage", "file_imported", "source_collected")
RETIRED = ("retired_with_obligations", "retired_verified_in_scope", "closed")
DISPOSED = ("certified_sample",)
REPORTS = {"quarantine": "quarantine_readings", "retirement": "retirement_readings",
           "destruction": "destruction_receipts"}
CASE_WORDS = {"quarantine": "Out-of-service case", "retirement": "Retirement case", "destruction": "Disposal case"}
REMAINING = {"hold": "under a hold", "recoverable": "still recoverable", "transfer": "custody transferred"}
REGISTER = {"active": "in use", "proposed": "proposed", "retiring": "being retired", "retired": "retired",
            "removed": "removed"}


class VerdictsPage(BaseModel):
    context: Context
    verdicts: list[VerdictRow]


def _day(value: str | None) -> str:
    return (value or "")[:10] or "a date that was not recorded"


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


class Verdicts:
    """Mixed into the package's service. ``self.ws`` is the workspace service, ``self.inv`` the inventory's."""

    # -- how a record reached this workspace --

    def _brought(self, view) -> dict:
        """For each import or collection: the entry that says who brought it in. Kept on the view, per request."""
        held = getattr(view, "_record_brought", None)
        if held is None:
            held = {}
            for event in self.inv.store.events(view.tenant.id):
                if event.kind in BROUGHT_BY and "run_id" in event.payload:
                    held[(event.subject, event.payload["run_id"])] = event
            view._record_brought = held
        return held

    def imported(self, ctx, scope_key: str, run_id: str, collected_at: str, stored: bool) -> None:
        """Keep who brought one file in. Called once per import; an import that stored nothing new keeps nothing."""
        if stored:
            self.inv.store.append_event(ctx.tenant_id, "file_imported", subject=scope_key, actor=ctx.principal,
                                        at=self.inv.clock(), payload={"run_id": run_id, "collected_at": collected_at})

    @staticmethod
    def kind_of(view, scope_key: str) -> str:
        """A source read over a connection is a system's own answer, a typed entry a person's word, the rest a file."""
        return arrived(view.scope_cfg[scope_key].connector)

    def who_brought(self, view, scope_key: str, run_id: str):
        """Who brought one import in, as words and as the stored entry. Nothing is invented where none was kept."""
        event = self._brought(view).get((scope_key, run_id))
        base = self.ws.ext("base")
        if event is not None:
            return base.who(view.tenant.id, event.actor, event.actor_name), event
        if view.tenant.synthetic:
            return base.who(view.tenant.id, "fixture"), None
        return None, None

    def known_of(self, view, evidence_ids, certainty: str = "confirmed") -> Known:
        """The scale for a statement resting on these evidence records. No record, or no certainty, is "not known"."""
        records = [view.p.evidence[e] for e in evidence_ids if e in view.p.evidence]
        if certainty == "unknown" or not records:
            return known("unknown")
        if certainty == "potential":
            return known("open")
        newest = max(records, key=lambda r: (parse_timestamp(r.occurred_at), r.id))
        cfg = view.scope_cfg[newest.scope_key]
        return known(self.kind_of(view, newest.scope_key), source=cfg.label or cfg.key,
                     by=self.who_brought(view, newest.scope_key, newest.run_id)[0], at=newest.occurred_at)

    # -- the cases on a system --

    def _all_cases(self, view, an) -> dict[str, dict[str, list]]:
        """Every case of the three kinds, by system, newest first. Read once per request."""
        held = getattr(view, "_record_cases", None)
        if held is None:
            held = {}

            def put(kind: str, case) -> None:
                held.setdefault(case.asset.id, {"quarantine": [], "retirement": [], "destruction": []})[kind].append(case)

            for _, case in self.ws.quarantines._rows(view.ctx, view, an):
                put("quarantine", case)
            for case in self.ws.retirements._rows(view.ctx, view, an):
                put("retirement", case)
            if self.ws.destructions.has_cases(view.tenant.id):
                for case in self.ws.destructions._rows(view.ctx, view, an):
                    put("destruction", case)
            view._record_cases = held
        return held

    def cases_of(self, view, an, agent) -> dict[str, list]:
        return self._all_cases(view, an).get(agent.id, {"quarantine": [], "retirement": [], "destruction": []})

    def _reports_by(self, view, kind: str, case_id: str) -> str | None:
        last = None
        for event in self.inv.store.events(view.tenant.id, REPORTS[kind]):
            if event.subject == case_id and event.at <= view.now:
                last = event
        return self.ws.ext("base").who(view.tenant.id, last.actor, last.actor_name) if last else None

    # -- the verdict --

    def verdict_of(self, view, an, agent) -> Verdict:
        """The one verdict for one system. Every screen and every answer that states a status reads it from here."""
        name = agent.display_name or agent.key or "A system with no name"
        mine = self.cases_of(view, an, agent)
        plan = an.exit_plan(agent)
        business = next(s for s in an.owner_slots(agent) if s.role == "business")
        owned = business.roster_status in ("active", "on_leave")
        declared = agent.declared_lifecycle
        contract = self.ws.contracts.brief(view, an, agent) if self.ws.contracts._contracted(agent) else None
        recorded = an.decisions.contracts.get(agent.key) if an.decisions is not None and agent.key else None
        register = view.p.evidence.get(agent.evidence[0]) if agent.evidence else None
        register_name = (view.scope_cfg[register.scope_key].label if register else None) or "The systems list"

        q_now = next((c for c in mine["quarantine"] if c.state in ("draft", "open")), None)
        q_last = mine["quarantine"][0] if mine["quarantine"] else None
        r_now = next((c for c in mine["retirement"] if c.decision != "cancelled"), None)
        d_now = next((c for c in mine["destruction"] if c.decision != "cancelled"), None)
        q_verified = q_now is not None and q_now.state == "open" and q_now.assurance == "verified_in_scope"
        q_left = [c for c in q_now.checks if c.get("state") != "verified"] if q_now is not None else []
        r_left = [c for c in r_now.checks if c.get("state") not in ("verified", "reported")] if r_now is not None else []

        # Each stage, from its own record. Nothing here is guessed from a neighbouring stage.
        states = {"found": "done" if declared else "now", "owned": "done" if owned else "open",
                  "exit_plan": "none", "out_of_service": "none", "retired": "none", "disposed": "none"}
        says = {
            "found": (f"Registered as {REGISTER.get(declared, declared)} since {_day(agent.lifecycle_since)}"
                      if declared else "Seen running and not registered."),
            "owned": (f"{business.name} is accountable" if owned else
                      f"{business.name} is named and cannot answer for it now" if business.name else
                      "No accountable owner is named"),
            "exit_plan": "No exit plan is recorded", "out_of_service": "No out-of-service case",
            "retired": "No retirement case", "disposed": "No disposal case"}
        links: dict[str, tuple[str, str]] = {}
        if contract is not None and contract.state == "complete":
            states["exit_plan"], says["exit_plan"] = "done", "Recorded, with no gap"
        elif contract is not None and contract.state != "missing":
            states["exit_plan"] = "now"
            says["exit_plan"] = ("Recorded. What it can reach has changed since" if contract.state == "needs_refresh"
                                 else f"Recorded, with {_plural(contract.gaps, 'gap')} open")
        if q_now is not None:
            links["out_of_service"] = (q_now.number, f"/#/quarantine/{q_now.id}")
            says["out_of_service"] = q_now.headline
            states["out_of_service"] = ("none" if q_now.state == "draft" else "done" if q_verified else
                                        "disputed" if q_now.assurance == "contradicted" else "now")
        elif q_last is not None:
            links["out_of_service"] = (q_last.number, f"/#/quarantine/{q_last.id}")
            says["out_of_service"] = f"{q_last.headline} (case {q_last.state})"
        if r_now is not None:
            links["retired"] = (r_now.number, f"/#/retirement/{r_now.id}")
            says["retired"] = r_now.headline
            # A plan nobody has approved, or one a reviewer rejected, has started nothing unless a check is
            # already confirmed by its own system.
            unapproved = r_now.plan["approval"]["state"] in ("none", "rejected") and not any(
                c.get("state") in ("verified", "reported") for c in r_now.checks)
            states["retired"] = ("done" if r_now.decision in RETIRED else "disputed" if r_now.decision == "reopened"
                                 else "none" if r_now.decision == "draft" or unapproved else "now")
        elif declared in ("retired", "removed"):
            states["retired"] = "done"
            says["retired"] = (f"Listed as {declared} on the systems list since {_day(agent.lifecycle_since)}. "
                               "No retirement case.")
        elif declared == "retiring":
            states["retired"] = "now"
            says["retired"] = f"Listed as being retired on the systems list since {_day(agent.lifecycle_since)}."
        if d_now is not None:
            links["disposed"] = (d_now.number, f"/#/destruction/{d_now.id}")
            says["disposed"] = d_now.headline
            states["disposed"] = ("done" if d_now.decision in DISPOSED else "disputed" if d_now.decision == "reopened"
                                  else "none" if d_now.decision == "draft" else "now")

        # Where two records say different things, both are named and the more cautious one governs.
        disagrees, governing = None, None
        open_checks = [c for c in plan.checks if c.status == "open"]

        def disagree(first: Reading, second: Reading, why: str) -> Disagreement:
            return Disagreement(readings=[first, second], governs=second.source,
                                why=f"{first.source} says: {first.says}. {second.source} says: {second.says}. {why}")

        top = (d_now.as_of if states["disposed"] == "done" else
               r_now.retired_at if states["retired"] == "done" and r_now is not None else
               q_now.verified_as_of if states["out_of_service"] == "done" else None)
        newer = [c for c in open_checks if top and c.as_of and parse_timestamp(c.as_of) > parse_timestamp(top)]
        if r_now is not None and states["retired"] == "done" and q_now is not None and q_now.state == "open" \
                and not q_verified:
            disagrees = disagree(
                Reading(source=f"{CASE_WORDS['retirement']} {r_now.number}", says=r_now.headline, at=r_now.retired_at),
                Reading(source=f"{CASE_WORDS['quarantine']} {q_now.number}", says=q_now.headline, at=q_now.as_of),
                "The out-of-service case still waits for reports, so it governs.")
            governing = known("open" if len(q_left) < len(q_now.checks) else "asked", source=disagrees.governs)
            states["retired"] = "disputed"
            if states["disposed"] == "done":
                states["disposed"] = "disputed"
        elif r_now is not None and r_now.decision == "reopened":
            disagrees = disagree(
                Reading(source=f"{CASE_WORDS['retirement']} {r_now.number}, as signed", says="Recorded as retired",
                        at=r_now.retired_at),
                Reading(source=f"{CASE_WORDS['retirement']} {r_now.number}, reopened", says=r_now.headline, at=r_now.as_of),
                "Something was seen after it was signed, so the reopening governs.")
            governing = known("open", source=disagrees.governs)
        elif newer:
            disputed = "disposed" if states["disposed"] == "done" else "retired" if states["retired"] == "done" \
                else "out_of_service"
            case, kind = {"disposed": (d_now, "destruction"), "retired": (r_now, "retirement"),
                          "out_of_service": (q_now, "quarantine")}[disputed]
            first = newer[0]
            disagrees = disagree(
                Reading(source=f"{CASE_WORDS[kind]} {case.number}", says=case.headline, at=top),
                Reading(source=first.source or "A connected source", says=first.text, at=first.as_of),
                "The source reported after the case did, so it governs.")
            governing = self.known_of(view, first.evidence)
            for key in ("out_of_service", "retired", "disposed"):
                if states[key] == "done":
                    states[key] = "disputed"
        elif q_now is not None and q_now.assurance == "contradicted":
            disagrees = disagree(
                Reading(source=f"{CASE_WORDS['quarantine']} {q_now.number}, as asked", says="Each stop was asked for"),
                Reading(source=f"{CASE_WORDS['quarantine']} {q_now.number}, as reported", says=q_now.headline,
                        at=q_now.as_of),
                "A report contradicts what was asked for, so the report governs.")
            governing = known("open", source=disagrees.governs)
        elif r_now is None and declared in ("retired", "removed") and open_checks:
            first = open_checks[0]
            other = first.source or "A connected source"
            disagrees = disagree(
                Reading(source=register_name, says=f"Lists {name} as {declared} since {_day(agent.lifecycle_since)}",
                        at=agent.lifecycle_since),
                Reading(source=other if other != register_name else f"{other}, in what it lists as in place",
                        says=first.text, at=first.as_of),
                "An entry on the systems list records an intention. What a source still lists governs.")
            governing = self.known_of(view, first.evidence)
            states["retired"] = "disputed"

        # It stands at the furthest stage a record puts it at and nothing disputes. A case under way moves it; an
        # exit plan with gaps does not, and is said under what remains.
        order = [key for key, _, _ in STAGES]
        stage = next((key for key in reversed(order) if states[key] == "done"
                      or (states[key] == "now" and key in ("out_of_service", "retired", "disposed"))), "found")
        reached = states[stage] == "done"
        stage_says = next(done if reached else doing for key, done, doing in STAGES if key == stage)

        # How firmly the stage it stands at is known. Where records disagree, as firmly as the one that governs.
        if governing is not None:
            firm = governing
        elif stage == "disposed":
            firm = self._case_known(view, "destruction", d_now, d_now.as_of) if reached else known("open")
        elif stage == "retired" and r_now is not None:
            firm = self._case_known(view, "retirement", r_now, r_now.retired_at) if reached else known("open")
        elif stage == "out_of_service":
            if reached:
                firm = self._case_known(view, "quarantine", q_now, q_now.verified_as_of)
            else:
                firm = known("open" if len(q_left) < len(q_now.checks) else "asked",
                             source=f"{CASE_WORDS['quarantine']} {q_now.number}")
        elif stage == "exit_plan":
            who = self.ws.ext("base").who(view.tenant.id, recorded["by"]) if recorded else None
            firm = known("person", source="The exit plan recorded here", by=who, at=recorded["at"] if recorded else None)
        elif stage == "owned" and business.basis == "accepted":
            held = an.decisions.accepted.get((agent.key, "business")) if an.decisions is not None else None
            who = self.ws.ext("base").who(view.tenant.id, held.responded_by) if held and held.responded_by else None
            firm = known("person", source="An acceptance recorded here", by=who,
                         at=held.responded_at.strftime("%Y-%m-%dT%H:%M:%SZ") if held and held.responded_at else None)
        else:
            firm = self.known_of(view, agent.evidence[:1], "declared")

        # What remains, the most pressing first.
        remains: list[str] = []
        running = STAGE_ORDER[stage] < STAGE_ORDER["out_of_service"]
        if running and not owned:
            proposal = self.ws._assignments(an).get(agent.key) if agent.key else None
            remains.append(f"{proposal.owner.name or 'The proposed owner'} was proposed as owner and has not accepted"
                           if proposal is not None and proposal.state == "awaiting_acceptance"
                           else "No accountable owner")
        if running and contract is not None and contract.state != "complete":
            # A reference to a plan kept elsewhere is one record, the exit plan kept here is another: said together.
            elsewhere = self.ws.ext("lifecycle").plan_reference(view, agent)
            remains.append({"missing": "No exit plan is recorded" + (
                                " here. The one attached as evidence is a reference to a document kept elsewhere, "
                                "a separate record" if elsewhere else ""),
                            "needs_refresh": "Exit plan out of date: what it can reach has changed"}.get(
                contract.state, f"Exit plan: {_plural(contract.gaps, 'gap')} open"))
        if q_now is not None and q_now.state == "draft":
            remains.append(f"Out-of-service case {q_now.number} is a draft: nothing has been asked yet")
        elif q_now is not None and q_left:
            remains.append(f"{len(q_left)} of {len(q_now.checks)} checks not confirmed on out-of-service case "
                           f"{q_now.number}")
        if r_now is not None and r_now.decision == "draft":
            remains.append(f"Retirement case {r_now.number} is a draft: nobody has approved it yet")
        elif r_now is not None and r_now.decision == "reopened":
            remains.append(f"Retirement case {r_now.number} was reopened")
        elif r_now is not None and states["retired"] in ("now",) and r_left:
            remains.append(f"{len(r_left)} of {len(r_now.checks)} checks not confirmed on retirement case {r_now.number}")
        if r_now is not None and r_now.decision in RETIRED:
            for item in r_now.obligations:
                remains.append(f"{item['item']}: {REMAINING.get(item['kind'], item['kind'])}"
                               + (f" until {item['review_on']}" if item.get("review_on") else "")
                               + (f", with {item['custodian']}" if item.get("custodian") else ""))
        if d_now is not None and d_now.decision not in DISPOSED:
            remains.append(f"Disposal case {d_now.number}: {d_now.headline}")
        if top and disagrees is None:
            older = sorted({c.source for c in open_checks if c.source})
            for source in older:
                first = next(c for c in open_checks if c.source == source)
                remains.append(f"{source} of {_day(first.as_of)} is older than the reports this rests on and still "
                               f"lists {_plural(sum(c.source == source for c in open_checks), 'thing')} in place: "
                               "bring in a fresh one")
        if r_now is None and states["retired"] == "done":
            remains.append("No retirement case: this rests on the entry on the systems list alone")
            absent = sum(c.nothing_known for c in plan.checks)
            if absent:
                remains.append(f"{_plural(absent, 'check')} rest{'s' if absent == 1 else ''} on nothing being listed, "
                               "which is not the same as switched off")
        if STAGE_ORDER[stage] >= STAGE_ORDER["out_of_service"] and reached and declared == "active":
            remains.append(f"{register_name} still lists it as in use: update it there and bring it in again")
        # A part of the organisation a named person left out of this workspace: said first, and never as clear.
        outside = self._outside(view).get(agent.id)
        if outside is not None:
            remains.insert(0, f"{outside['says']}. What is shown here is not a finding that it is clear")
        remains_says = ("Nothing open" if not remains else remains[0] if len(remains) == 1
                        else f"{remains[0]}, and {len(remains) - 1} more")

        cases: list[CaseLine] = []
        retired_number = r_now.number if r_now is not None and r_now.decision in RETIRED and disagrees is None else None
        for kind, held, state_of, path in (("quarantine", mine["quarantine"], lambda c: c.state, "quarantine"),
                                           ("retirement", mine["retirement"], lambda c: c.decision, "retirement"),
                                           ("destruction", mine["destruction"], lambda c: c.decision, "destruction")):
            newest = {"quarantine": q_now or q_last, "retirement": r_now, "destruction": d_now}[kind]
            for case in held:
                current = newest is not None and case.id == newest.id
                by = None
                if not current and newest is not None:
                    by = f"{CASE_WORDS[kind].lower()} {newest.number}"
                elif current and kind == "quarantine" and retired_number:
                    by = f"retirement case {retired_number}"
                cases.append(CaseLine(
                    kind=kind, id=case.id, number=case.number, state=state_of(case), current=current,
                    says=f"Superseded by {by}" if by else case.headline,
                    superseded_by=by.rsplit(" ", 1)[1] if by else None, console=f"/#/{path}/{case.id}"))

        rail = [RailStage(key=key, name=done, state=states[key], mark=MARK[states[key]], says=says[key],
                          ref=links[key][0] if key in links else None, href=links[key][1] if key in links else None)
                for key, done, _ in STAGES]
        line = " · ".join(([outside["says"]] if outside is not None else [])
                          + ([disagrees.says] if disagrees is not None else []) + [stage_says, firm.says, remains_says])
        return Verdict(asset=SystemName(id=agent.id, name=name), stage=stage, stage_says=stage_says, known=firm,
                       remains=remains, remains_says=remains_says, line=line, disagrees=disagrees, cases=cases,
                       rail=rail, as_of=view.now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                       not_assessed=outside["says"] if outside is not None else None)

    def _outside(self, view) -> dict:
        """What the organisation's stated boundary leaves out, read once for a view and kept while it is in hand."""
        held = getattr(self, "_outside_for", None)
        if held is None or held[0] is not view:
            held = (view, self.ws.ext("industry").outside(view.tenant.id))
            self._outside_for = held
        return held[1]

    def _case_known(self, view, kind: str, case, at: str | None) -> Known:
        """A stage a case has reached rests on the reports somebody brought in for it."""
        return known("file", source=f"Reports on {CASE_WORDS[kind].lower()} {case.number}",
                     by=self._reports_by(view, kind, case.id), at=at)

    # -- as operations --

    def asset_verdict(self, ctx, asset_id: str) -> Verdict:
        view, an = self.ws._open(ctx)
        return self.verdict_of(view, an, self.ws._agent(view, asset_id))

    def verdicts_list(self, ctx) -> VerdictsPage:
        view, an = self.ws._open(ctx)
        rows = []
        for agent in view.agents():
            v = self.verdict_of(view, an, agent)
            rows.append(VerdictRow(asset=v.asset, stage=v.stage, stage_says=v.stage_says, known=v.known.basis,
                                   line=v.line, disagrees=v.disagrees is not None,
                                   rail=[s.state for s in v.rail], console=f"/#/asset/{agent.id}"))
        rows.sort(key=lambda r: ((r.asset.name or "").casefold(), r.asset.id or ""))
        return VerdictsPage(context=self.ws._context(view, "/#/inventory"), verdicts=rows)
