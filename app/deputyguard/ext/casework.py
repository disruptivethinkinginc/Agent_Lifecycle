"""The work inside a case: who owes the next step, and the control for it.

Package ``casework`` of the next build (owner's review, LIF-3, QUE-4 to QUE-6, workflows W3, W5, W6, W7 and W8).
Most steps of these workflows already had an operation. What this module adds is what was missing between them:

* a **rule-set decision** recorded for several systems at once, and its second check, each whole or not at all;
  "Applies" asks a named person, by a date, for each kind of evidence the register expects of a system;
* **who owes** each piece of evidence, and the answer of the person who was asked: a reference, or that it cannot
  be supplied. A gap that cannot be filled becomes an exception case for the risk owner;
* one **outcome** for each system of a person who is leaving;
* the **next step** of every kind of case, worked out from the case's own view (``casework_next``);
* **snooze, reassign and comment** on a row of the workbench (``casework_items``).

Every rule about who may do what is checked here or in the module that owns the record, never on the page. The
answer of a person who was asked is recorded under their own name as entered, not verified. Nothing is sent to
anyone, nothing is met by default, no output is a legal conclusion and no other system is changed.
"""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict

from .. import examinations
from ..authz import AuthContext
from ..domain import Capability, iso, make_id, parse_timestamp
from ..errors import CaseRefused, Forbidden, InvalidRequest, NotFound
from ..opkit import Operation, Param, Setting
from . import casework_items, casework_next
from .compliance import OVERSIGHT, TESTING, owed_at

NAME = "casework"
# What anybody at work here may record because a record names them: an answer they were asked for, a notice they were
# named to send, a note on a row of their own workbench. The service checks that the record does name them. A sample's
# people hold no permission that records, and this is one.
GRANTS: dict[str, frozenset[str]] = {role: frozenset({"desk.record"}) for role in (
    "technician", "security", "compliance", "legal", "auditor", "owner", "risk", "reviewer", "records", "privacy",
    "steward", "viewer")}
SETTINGS: tuple[Setting, ...] = ()
READ_ONLY = "This sample is read-only. Create a workspace of your own to do this."
OUTCOMES = {"transfer": "Transfer to a new owner", "turn_off": "Turn it off", "confirm_first": "Confirm first"}


class Answer(BaseModel):
    """One answer of this package. Its fields are those the method that made it sets."""

    model_config = ConfigDict(extra="allow")


def _items(items, needed: set[str], optional: set[str] = frozenset()) -> list[dict]:
    if not isinstance(items, list) or not items:
        raise InvalidRequest("Tick at least one row.")
    for item in items:
        if not isinstance(item, dict) or not needed <= set(item) <= needed | optional:
            raise InvalidRequest(f"Each row holds {', '.join(sorted(needed))}"
                                 f"{' and may add ' + ', '.join(sorted(optional)) if optional else ''}.")
    return items


class Service(casework_next.Steps, casework_items.Items):
    def __init__(self, workspace) -> None:
        self.ws = workspace
        self.inv = workspace.inv
        self.store = workspace.inv.store

    @property
    def register(self):
        return self.ws.ext("compliance")

    def _own(self, view) -> None:
        """For a write a link authorises instead of a permission: a sample is read-only for everybody in it."""
        if view.tenant.synthetic:
            raise Forbidden()

    def me(self, view, an, ctx: AuthContext):
        """The person on the staff list this sign-in is, as an IT operator recorded, or None."""
        return self.ws.ext("record").linked_person(view, an, ctx.principal)

    # -- W3: rule-set decisions, several at a time ---------------------------------------------------------------

    def applicability_decide(self, ctx: AuthContext, items: list, pack: str, decision: str, activity: str | None = None,
                             basis: str | None = None, evidence_due: str | None = None,
                             evidence_owner_id: str | None = None) -> Answer:
        """Record one decision for each system in the list, all or none. "Applies" also asks a named person, by the
        date given, for each kind of evidence of testing that is not on record and was not asked for yet."""
        view, an = self.ws._open(ctx, "applicability.decide")
        assets = list(dict.fromkeys(item["asset_id"] for item in _items(items, {"asset_id"})))
        decided = [self.ws.obligations.classification(ctx, view, an, asset_id, pack, decision, activity, basis)
                   for asset_id in assets]
        asks = []
        if decision == "applies":
            due = self.ws.future_date(evidence_due, "evidence_due")
            chosen = self.ws.person_on_roster(view, an, evidence_owner_id) if evidence_owner_id else None
            for asset_id in assets:
                agent = self.ws._agent(view, asset_id)
                kinds = [k for k in TESTING if not self.register.on_record(view.tenant.id, k, agent.id)
                         and self.register.asked(view.tenant.id, k, agent.id) is None]
                if not kinds:
                    continue
                who = chosen or self._accountable(an, agent)
                if who is None:
                    raise CaseRefused("nobody_to_ask", f"{agent.display_name or agent.key} has no accountable owner on "
                                                       "the staff list. Choose who supplies its evidence.")
                asks += [(kind, agent, who, due) for kind in kinds]
        elif evidence_due or evidence_owner_id:
            raise InvalidRequest("Evidence is asked for only when the rule set applies.")
        self.ws.obligations.keep_classifications(ctx, decided)
        for ask in asks:
            self._ask(ctx, *ask)
        return Answer(recorded=len(decided), evidence_requests=len(asks), decision=decision,
                      says="Nothing was sent to anyone, and nothing is met until a person records where it is kept.")

    @staticmethod
    def _accountable(an, agent):
        slot = next((s for s in an.owner_slots(agent) if s.role == "business"), None)
        if slot is None or not slot.person_id or slot.roster_status not in ("active", "on_leave"):
            return None
        return next((p for p in an.people_by_ref.values() if p.id == slot.person_id), None)

    def _ask(self, ctx: AuthContext, kind: str, agent, owner, due: str) -> None:
        self.store.append_event(ctx.tenant_id, "assurance_asked", actor=ctx.principal, at=self.inv.clock(),
                                subject=f"{kind}|{agent.id if agent else 'organisation'}", payload={
                                    "kind": kind, "asset_id": agent.id if agent else None, "owner_ref": owner.person_id,
                                    "owner_name": owner.display_name, "due": due})

    def applicability_check(self, ctx: AuthContext, items: list) -> Answer:
        """Agree with each decision in the list, all or none. Never by the person who made one of them."""
        view, _ = self.ws._open(ctx, "applicability.review")
        checked = [(item["id"], self.ws.obligations.second_check(ctx, view, item["id"], item["revision"], "agree"))
                   for item in _items(items, {"id", "revision"})]
        if len({key for key, _ in checked}) != len(checked):
            raise InvalidRequest("The same decision is in the list twice.")
        self.ws.obligations.keep_checks(ctx, checked)
        return Answer(recorded=len(checked), says="A second check is a second person's reading. It is not a legal "
                                                  "conclusion.")

    # -- W6: who owes each piece of evidence, their answer, and the exception case --------------------------------

    def evidence_assign(self, ctx: AuthContext, items: list) -> Answer:
        """Record who owes each piece of evidence in the list and by when, all or none."""
        view, an = self.ws._open(ctx, "compliance.manage")
        asks = []
        for item in _items(items, {"kind", "owner_id", "due"}, {"asset_id"}):
            agent = self.register._assurance_subject(view, item["kind"], item.get("asset_id"))
            asks.append((item["kind"], agent, self.ws.person_on_roster(view, an, item["owner_id"]),
                         self.ws.future_date(item["due"], "due")))
        for ask in asks:
            self._ask(ctx, *ask)
        return Answer(recorded=len(asks), says="Nothing was sent to them: tell each person yourself. They also see it "
                                               "on their own workbench once IT says which sign-in is theirs.")

    def _answered_by(self, ctx: AuthContext, view, an, owner_ref: str, owner_name: str) -> str | None:
        """Who may answer for something a person was asked for: that person, or a compliance officer who writes
        down what they said. The name to record it for, or None when it is the person's own answer."""
        self._own(view)
        person = self.me(view, an, ctx)
        if person is not None and person.person_id == owner_ref:
            return None
        if not ctx.allows("compliance.manage"):
            raise Forbidden()
        return owner_name

    def evidence_answer(self, ctx: AuthContext, kind: str, response: str, asset_id: str | None = None,
                        reference: str | None = None, dated: str | None = None, covers: str | None = None,
                        reason: str | None = None):
        """The answer of the person asked: where it is kept, or that it cannot be supplied and why."""
        view, an = self.ws._open(ctx)
        self._own(view)
        ask = None
        if kind in TESTING or kind in OVERSIGHT:
            ask = self.register.asked(view.tenant.id, kind, asset_id)
        if ask is None:
            if ctx.allows("compliance.manage"):
                self.register._assurance_subject(view, kind, asset_id)
                raise CaseRefused("not_asked", "Nobody is asked for this, or it is on record. Record who owes it first.")
            raise Forbidden()
        behalf = self._answered_by(ctx, view, an, ask.payload["owner_ref"], ask.payload["owner_name"])
        agent = self.register._assurance_subject(view, kind, asset_id)
        if response == "supplied":
            self.register.keep_reference(ctx, view, kind, agent, reference, dated, covers)
        elif response == "cannot_supply":
            self.store.append_event(view.tenant.id, "assurance_declined", subject=ask.subject, actor=ctx.principal,
                                    at=self.inv.clock(), payload={
                                        "kind": kind, "asset_id": asset_id, "on_behalf_of": behalf,
                                        "reason": self.ws.typed_text(reason, "reason", 300)})
        else:
            raise InvalidRequest("response is supplied or cannot_supply.")
        self.ws.notify.dispatch(view.tenant.id)
        return self.register.assurance_evidence_list(ctx) if ctx.allows("compliance.read") else self.me_asked(ctx)

    def evidence_exception(self, ctx: AuthContext, kind: str, owner_id: str, interim_protection: str, due: str,
                           asset_id: str | None = None):
        """Open an exception case for evidence that the person asked said cannot be supplied, or that is overdue."""
        view, an = self.ws._open(ctx, "compliance.manage")
        tenant_id, reviews = view.tenant.id, self.ws.examinations
        agent = self.register._assurance_subject(view, kind, asset_id)
        protection = self.ws.typed_text(interim_protection, "interim_protection", 300)
        owner, when = self.ws.person_on_roster(view, an, owner_id), self.ws.future_date(due, "due")
        case_id = make_id("exc", tenant_id, "evidence", kind, agent.id if agent else "organisation")
        existing = examinations.exceptions(self.store, tenant_id, view.now.date()).get(case_id)
        if existing is not None:
            return reviews._case(ctx, view, an, existing, replayed=True)
        ask = self.register.asked(tenant_id, kind, asset_id)
        overdue = ask is not None and view.now.date() > date.fromisoformat(ask.payload["due"])
        if ask is None or not overdue and self.register._cannot(tenant_id, ask) is None:
            raise CaseRefused("still_asked", "An exception case is for evidence that cannot be supplied or is overdue. "
                                             "Ask a person for this first, and record what they answer.")
        number = len(self.store.events(tenant_id, "exception_opened")) + 1
        self.store.append_event(tenant_id, "exception_opened", subject=case_id, actor=ctx.principal, at=self.inv.clock(),
                                payload={"number": f"EXC-{number:04d}", "exam_id": None, "decision_id": None,
                                         "decision_ref": None, "gap": kind, "owner_ref": owner.person_id,
                                         "owner_name": owner.display_name, "interim_protection": protection, "due": when,
                                         "evidence": {"kind": kind, "kind_says": {**TESTING, **OVERSIGHT}[kind],
                                                      "asset_id": agent.id if agent else None,
                                                      "asset_name": (agent.display_name or agent.key) if agent else None}})
        self.ws.notify.dispatch(tenant_id)
        return reviews.exception_get(ctx, case_id)

    def exception_answer(self, ctx: AuthContext, exception_id: str, response: str, note: str, dated: str | None = None):
        """What the person an exception case was given to answered: where the evidence is kept, or why there is none."""
        view, an = self.ws._open(ctx)
        self._own(view)
        case = examinations.exceptions(self.store, view.tenant.id, view.now.date()).get(exception_id) \
            if isinstance(exception_id, str) else None
        if case is None:
            if ctx.allows("compliance.read"):
                raise NotFound()
            raise Forbidden()
        behalf = self._answered_by(ctx, view, an, case["owner_ref"], case["owner_name"])
        if case["state"] == "closed":
            raise CaseRefused("closed", "This case is closed.")
        if response not in ("supplied", "cannot_supply"):
            raise InvalidRequest("response is supplied or cannot_supply.")
        said, evidence = self.ws.typed_text(note, "note", 200), case.get("evidence")
        if evidence and response == "supplied":
            agent = self.register._assurance_subject(view, evidence["kind"], evidence["asset_id"])
            self.register.keep_reference(ctx, view, evidence["kind"], agent, said, dated)
        self.store.append_event(view.tenant.id, "exception_answered", subject=case["id"], actor=ctx.principal,
                                at=self.inv.clock(), payload={"response": response, "note": said, "on_behalf_of": behalf})
        self.ws.notify.dispatch(view.tenant.id)
        return self.ws.examinations.exception_get(ctx, exception_id) if ctx.allows("compliance.read") else self.me_asked(ctx)

    # -- W7: one outcome for each system of a person who is leaving ------------------------------------------------

    def _staff_list(self, view) -> tuple[object, str | None]:
        """When a staff list was last brought in whole."""
        read = [view.states[cfg.key].last_success_at for cfg in view.tenant.scopes
                if Capability.ROSTER in cfg.capabilities and view.states.get(cfg.key) and view.states[cfg.key].last_success_at]
        latest = max((parse_timestamp(at) if isinstance(at, str) else at for at in read), default=None)
        return latest, iso(latest) if latest else None

    def off_systems(self, view, an, events: list, by_key: dict, leaver, name: str) -> list[dict]:
        """The systems of an offboarding record, each with the outcome a person chose and where it stands. An owner's
        acceptance is their own. A staff list brought in after it, not a tick, confirms that the change holds."""
        chosen = {}
        for event in events:
            if event.kind == "offboarding_outcome":
                chosen[event.payload["asset_key"]] = event
        read_at, read_says = self._staff_list(view)
        base, out = self.ws.ext("base"), []
        for system in events[0].payload["systems"]:
            agent = by_key.get(system["key"])
            if agent is None:
                continue
            row = {"asset": {"id": agent.id, "key": agent.key, "name": agent.display_name or agent.key},
                   "roles": system["roles"], "outcome": None, "waits_on": None, "case": None, "confirmed": False,
                   "settled": False, "staff_list_at": read_says, "says": "No outcome is chosen yet."}
            event = chosen.get(agent.key)
            if event is not None:
                p = event.payload
                row["outcome"] = {"outcome": p["outcome"], "says": OUTCOMES[p["outcome"]], "note": p["note"],
                                  "new_owner": p["new_owner"], "recorded": base.recorded(view.tenant.id, event).model_dump()}
                getattr(self, f"_off_{p['outcome']}")(view, an, agent, system["roles"], p, event, leaver, name, read_at, row)
            out.append(row)
        return out

    def _off_transfer(self, view, an, agent, roles, p, event, leaver, name, read_at, row) -> None:
        slot, who = p["slot"], p["new_owner"]
        if slot == "technical":                 # the systems list says who looks after it: there is no acceptance to ask for
            at, row["settled"] = event.at, True
        else:
            held = self.ws._assignments(an, slot).get(agent.key)
            if held is None or held.owner.id != p["person_id"]:
                row["says"] = f"{who} is no longer the person proposed. Choose the outcome again."
                return
            if held.state != "accepted":
                row["waits_on"] = who if held.state == "awaiting_acceptance" else None
                row["says"] = {"awaiting_acceptance": f"{who} was asked and has not answered.",
                               "declined": f"{who} declined. Choose somebody else.",
                               "lapsed": f"{who} can no longer take it. Choose somebody else."}[held.state]
                if held.question:
                    row["says"] += " They asked a question first: read it on the system's record."
                return
            at, row["settled"] = parse_timestamp(held.recorded_at), True
        person = next((x for x in an.people_by_ref.values() if x.id == p["person_id"]), None)
        gone = leaver is None or an.person_state(leaver) in ("departed", "leaving", "not_on_roster")
        took = f"{who} accepted" if slot != "technical" else f"{who} is named to look after it"
        if read_at is None or read_at <= at:
            row["says"] = f"{took}. No staff list has been brought in since then, so nothing confirms it yet."
        elif person is None or an.person_state(person) not in ("active", "on_leave"):
            row["says"] = f"{took}, and the newer staff list no longer shows {who} as working here. Choose somebody else."
            row["settled"] = False
        elif not gone:
            row["says"] = f"{took}. The newer staff list still shows {name} with no last day."
        else:
            row["confirmed"] = True
            row["says"] = f"{took}, and a staff list brought in since then shows {who} here and {name} leaving or gone."

    def _off_turn_off(self, view, an, agent, roles, p, event, leaver, name, read_at, row) -> None:
        case = self.ws.retirements.brief(view, an, agent)
        if case is None:
            row["says"] = "Planned to be turned off. No retirement case is open yet, and nothing is switched off from here."
            return
        row["case"], row["settled"] = {"number": case.number, "href": case.console[2:]}, True
        row["confirmed"] = case.state in ("retired_verified_in_scope", "retired_with_obligations", "closed")
        row["says"] = f"Followed on {case.number}: {case.headline}"

    def _off_confirm_first(self, view, an, agent, roles, p, event, leaver, name, read_at, row) -> None:
        row["says"] = f"To confirm first: {p['note']}"

    def offboarding_outcome(self, ctx: AuthContext, offboarding_id: str, asset_id: str, outcome: str,
                            new_owner_id: str | None = None, note: str | None = None):
        """Choose what happens to one system of a person who is leaving. A transfer proposes the new owner, who then
        accepts or declines under their own name. Turning it off plans nothing by itself and switches nothing off."""
        view, an = self.ws._open(ctx, "ownership.assign")
        record = self.ws.ext("record")
        events = record._one(view, offboarding_id)
        if events[-1].kind == "offboarding_closed":
            raise CaseRefused("offboarding_closed", "This offboarding record is closed. Open a new one to add to it.")
        agent = self.ws._agent(view, asset_id)
        system = next((s for s in events[0].payload["systems"] if s["key"] == agent.key), None)
        if system is None:
            raise NotFound()
        if outcome not in OUTCOMES:
            raise InvalidRequest(f"outcome is one of: {', '.join(OUTCOMES)}.")
        said = self.ws.typed_text(note, "note", 300, required=outcome == "confirm_first")
        payload = {"asset_key": agent.key, "outcome": outcome, "note": said, "person_id": None, "new_owner": None, "slot": None}
        if outcome == "transfer":
            if not new_owner_id:
                raise InvalidRequest("Choose who is asked to take it over.")
            person = self.ws.person_on_roster(view, an, new_owner_id)
            if person.person_id == events[0].payload["person_ref"]:
                raise InvalidRequest("Choose somebody other than the person who is leaving.")
            slot = next(r for r in ("business", "backup", "technical") if r in system["roles"])
            held = self.ws._assignments(an, slot).get(agent.key) if slot != "technical" else None
            if slot != "technical" and not (held and held.owner.id == person.id
                                            and held.state in ("awaiting_acceptance", "accepted")):
                self.ws.owner_assign(ctx, agent.id, person.id, "owner" if slot == "business" else "backup")
            payload.update(person_id=person.id, new_owner=person.display_name, slot=slot)
        elif new_owner_id:
            raise InvalidRequest("A new owner goes with a transfer.")
        self.store.append_event(view.tenant.id, "offboarding_outcome", subject=offboarding_id, actor=ctx.principal,
                                at=self.inv.clock(), payload=payload)
        return record.offboarding_get(ctx, offboarding_id)

    # -- what is asked of the person this sign-in is, whatever their role ------------------------------------------

    def asked_of(self, view, person) -> list[dict]:
        """Evidence they owe, a notice they are named to give and an exception case given to them. Only what they
        need in order to answer: no incident's title, no examination and no other person's work is in it."""
        if person is None:
            return []
        out = []
        for row in self.register.owed_by(view, person):
            asset, ask = row["asset"], row["asked"]
            out.append({
                "type": "evidence", "id": row["at"].replace("owed-", "asked-", 1), "kind": row["kind"], "asset": asset,
                "clock_id": None, "case_id": None, "title": f"{row['kind_says']}{' for ' + asset['name'] if asset else ''}",
                "why": f"Asked by {ask['by_says']}. Say where it is kept, or that it cannot be supplied.",
                "due": ask["due"], "due_local": None, "zone": None, "overdue": ask["overdue"], "answered": row["cannot"]})
        for clock in self.ws.clocks.notices_to_give(view, person):
            out.append({
                "type": "notice", "id": f"asked-{clock.id.replace('_', '-')}", "kind": None, "asset": None,
                "clock_id": clock.id, "case_id": clock.incident["id"] if clock.incident else None,
                "number": clock.incident["number"] if clock.incident else None, "title": clock.obligation["title"],
                "why": f"To {clock.recipient or 'a recipient not recorded'}. You are named to send it. DeputyGuard sends "
                       "nothing: send it yourself, then record when it went and its reference.",
                "due": clock.legal_due_utc, "due_local": clock.legal_due_local, "zone": clock.zone,
                "target_local": clock.internal_target_local, "overdue": clock.status == "overdue", "answered": None})
        for case in examinations.exceptions(self.store, view.tenant.id, view.now.date()).values():
            if case["owner_ref"] != person.person_id or case["state"] != "open":
                continue
            evidence, answer = case.get("evidence"), case["answer"]
            if evidence and self.register.on_record(view.tenant.id, evidence["kind"], evidence["asset_id"]):
                continue
            who = self.ws.ext("base").who(view.tenant.id, answer["by"], answer.get("by_name")) if answer else None
            out.append({
                "type": "exception", "id": f"asked-{case['id'].replace('_', '-')}", "kind": case["gap"], "asset": None,
                "clock_id": None, "case_id": case["id"], "number": case["number"], "evidence": bool(evidence),
                "title": f"{case['number']}: {examinations.gap_words(case)}",
                "why": f"Given to you. Meanwhile: {case['interim_protection']}. Say where it is kept, or that it cannot "
                       "be supplied.",
                "due": case["due"], "due_local": None, "zone": None,
                "overdue": view.now.date() > date.fromisoformat(case["due"]),
                "answered": None if not answer else {"reason": answer["note"], "by_says": who, "at": iso(answer["at"]),
                                                     "says": f"Entered by {who}, not verified"}})
        return sorted(out, key=lambda a: (a["type"] != "notice", a["due"] or "9999", a["id"]))

    def me_asked(self, ctx: AuthContext) -> Answer:
        view, an = self.ws._open(ctx)
        person = self.me(view, an, ctx)
        return Answer(as_of=iso(view.now), items=self.asked_of(view, person),
                      person=person.display_name if person else None,
                      can={"answer": person is not None and not view.tenant.synthetic},
                      says="What you are asked for by name. Your answer is recorded as your own: entered by you, not "
                           "verified. Nothing is sent to anyone.")


_call = lambda method: (lambda service, ctx, **a: getattr(service.workspace.ext(NAME), method)(ctx, **a))  # noqa: E731
_KIND = Param("kind", "The kind of evidence, as assurance_evidence_list names it.", required=True, max_length=40)
_ASSET = Param("asset_id", "The system, for evidence of testing. Left out for evidence of oversight.", max_length=64)

OPERATIONS: tuple[Operation, ...] = (
    Operation(
        name="applicability_assess", path="/v1/applicability/decisions", permission="applicability.decide", method="POST",
        feature="compliance", title="Assess several systems against a rule set",
        description="Record one decision, applies, does_not_apply or unknown (sent to counsel), for each system in the "
                    "list, with its basis. All are recorded or none. Applies also records who is asked for each kind of "
                    "evidence of testing and by when. No decision is a legal conclusion and nothing is met by default.",
        call=_call("applicability_decide"),
        params=(Param("items", "Systems: [{asset_id}].", type="list", required=True, maximum=200),
                Param("pack", "The rule set.", required=True, max_length=64),
                Param("decision", "applies, does_not_apply or unknown.", required=True, max_length=20),
                Param("activity", "The activity the systems carry out. Not needed for unknown.", max_length=40),
                Param("basis", "On what basis this was decided.", required=True, max_length=300),
                Param("evidence_due", "For applies: when the evidence is due (YYYY-MM-DD).", max_length=10),
                Param("evidence_owner_id", "For applies: who supplies it. Each system's accountable owner when left out.",
                      max_length=64))),
    Operation(
        name="applicability_check", path="/v1/applicability/second-checks", permission="applicability.review",
        method="POST", feature="compliance", title="Second-check several rule-set decisions",
        description="Agree with each decision in the list, all or none. The person who made a decision never checks it. "
                    "A disagreement is recorded one decision at a time, with its reason.",
        call=_call("applicability_check"),
        params=(Param("items", "Decisions: [{id, revision}].", type="list", required=True, maximum=200),)),
    Operation(
        name="evidence_assign", path="/v1/evidence-owed/assignments", permission="compliance.manage", method="POST",
        feature="compliance", title="Record who owes each piece of evidence",
        description="For each item, the person asked and the date. All are recorded or none. Nothing is sent to anyone.",
        call=_call("evidence_assign"),
        params=(Param("items", "Evidence: [{kind, asset_id?, owner_id, due}].", type="list", required=True, maximum=100),)),
    Operation(
        name="evidence_answer", path="/v1/evidence-owed/answers", permission="desk.record", method="POST",
        feature="compliance", title="Answer for evidence you were asked for",
        description="The person asked says where the evidence is kept, or that it cannot be supplied and why. Recorded "
                    "under their name as entered, not verified. A compliance officer may write down what they said, and "
                    "the record says so.",
        call=_call("evidence_answer"),
        params=(_KIND, Param("response", "supplied or cannot_supply.", required=True, max_length=20), _ASSET,
                Param("reference", "Where it is kept.", max_length=200),
                Param("dated", "The date on it (YYYY-MM-DD).", max_length=10),
                Param("covers", "The period or version it covers.", max_length=120),
                Param("reason", "Why it cannot be supplied.", max_length=300))),
    Operation(
        name="evidence_exception", path="/v1/evidence-owed/exceptions", permission="compliance.manage", method="POST",
        feature="compliance", title="Open an exception case for evidence that cannot be supplied",
        description="Opens one case for one piece of evidence of testing or oversight, once the person asked has said "
                    "that it cannot be supplied or it is overdue. The risk owner then accepts the risk until a date or "
                    "refuses it. The evidence stays missing until it is on record.",
        call=_call("evidence_exception"),
        params=(_KIND, _ASSET, Param("owner_id", "Who works on it.", required=True, max_length=64),
                Param("interim_protection", "What protects the business meanwhile.", required=True, max_length=300),
                Param("due", "When it is due (YYYY-MM-DD).", required=True, max_length=10))),
    Operation(
        name="exception_answer", path="/v1/exceptions/{exception_id}/answers", permission="desk.record", method="POST",
        feature="compliance", title="Answer for an exception case you were given",
        description="The person the case was given to says where the evidence is kept, or that it cannot be supplied. "
                    "Recorded as entered, not verified. It closes nothing: a case closes when the evidence is on record.",
        call=_call("exception_answer"),
        params=(Param("exception_id", "Case identifier.", required=True, in_path=True, max_length=64),
                Param("response", "supplied or cannot_supply.", required=True, max_length=20),
                Param("note", "Where it is kept, or why it cannot be supplied.", required=True, max_length=200),
                Param("dated", "For evidence of testing or oversight: the date on it (YYYY-MM-DD).", max_length=10))),
    Operation(
        name="incident_notice_plan", path="/v1/incidents/{incident_id}/notice-plan", permission="incidents.manage",
        method="POST", feature="compliance", title="Name who gives the notice, and an internal target",
        description="Records the person who gives the notice and this workspace's own earlier date for a clock. The legal "
                    "date stays as it was calculated. DeputyGuard sends nothing and notifies nobody.",
        call=lambda service, ctx, **a: service.workspace.clocks.incident_notice_plan(ctx, **a),
        params=(Param("incident_id", "Incident identifier.", required=True, in_path=True, max_length=64),
                Param("sender_id", "The person who gives the notice.", max_length=64),
                Param("targets", "Internal targets: [{clock_id, at}].", type="list", maximum=10))),
    Operation(
        name="offboarding_outcome", path="/v1/offboardings/{offboarding_id}/outcomes", permission="ownership.assign",
        method="POST", title="Choose what happens to one system of a person who is leaving",
        description="transfer proposes a new owner, who accepts or declines under their own name; turn_off is followed on "
                    "a retirement case of its own; confirm_first keeps what has to be known before choosing. Nothing is "
                    "sent and no access is moved.",
        call=_call("offboarding_outcome"),
        params=(Param("offboarding_id", "Offboarding record identifier.", required=True, in_path=True, max_length=64),
                Param("asset_id", "One of the record's systems.", required=True, max_length=64),
                Param("outcome", "transfer, turn_off or confirm_first.", required=True, max_length=20),
                Param("new_owner_id", "For a transfer: who is asked to take it.", max_length=64),
                Param("note", "What has to be confirmed first, or a reason.", max_length=300))),
    Operation(
        name="me_asked", path="/v1/me/asked", permission="inventory.read", title="What I am asked for by name",
        description="Evidence the caller owes, notices they are named to give and exception cases given to them, once "
                    "an IT operator has recorded which person their sign-in is. No incident's title and nobody else's "
                    "work is in the answer.",
        call=_call("me_asked")),
    *casework_next.operations(_call),
    *casework_items.operations(_call),
)
