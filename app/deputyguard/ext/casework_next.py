"""The next step of a case: what is due, who does it, and the control that records it (QUE-6).

Worked out from the case's own view, taken under that case's own permission, so a reader learns no more here than
on the page. A step is somebody's: a named person once one is named, a role until then. ``mine`` says that the
reader is that person, and ``control`` names the element on the case's page that records it. In a read-only sample
no control is named, and the reason is given. The list is guidance: every rule it speaks of is checked where the
step is recorded, and nothing here is carried out, sent or decided.
"""
from __future__ import annotations

from ..authz import ROLE_TITLES, AuthContext
from ..domain import iso
from ..errors import InvalidRequest
from ..opkit import Operation, Param
from .workbench import _date_words

SAMPLE = "This sample is read-only. Create a workspace of your own to do this."
OPEN_CLOCK = ("running", "precautionary", "overdue")
KINDS = {"request": "Access request", "incident": "Incident", "exception": "Exception case", "matter": "Matter",
         "quarantine": "Out-of-service case", "retirement": "Retirement case", "destruction": "Disposal case",
         "offboarding": "Offboarding record"}


def _names(items: list[str], limit: int = 3) -> str:
    items = list(dict.fromkeys(i for i in items if i))
    shown = ", ".join(items[:limit])
    return f"{shown} and {len(items) - limit} more" if len(items) > limit else shown


def _n(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


class _Case:
    """The steps of one case for one reader."""

    def __init__(self, service, ctx: AuthContext, view, an) -> None:
        self.s, self.ctx, self.view, self.an = service, ctx, view, an
        self.own = not view.tenant.synthetic
        self.role = service.ws.ext("people")._role(ctx)
        self.person = service.me(view, an, ctx)
        self.steps: list[dict] = []
        self.done: str | None = None

    def holders(self, *roles: str) -> dict:
        """Who a step falls to while nobody is named for it: the people who hold the role here."""
        people = self.s.ws.ext("people")
        for role in roles:
            held = people._holders(self.view.tenant.id, role)
            if held:
                return {"says": " or ".join(h.says for h in held[:2]), "person": False, "role": role}
        title = ROLE_TITLES.get(roles[0], roles[0])
        return {"says": f"{title}. Nobody holds that role here yet: an IT operator adds one under Members",
                "person": False, "role": roles[0]}

    @staticmethod
    def named(name: str | None) -> dict:
        return {"says": name or "Nobody named", "person": bool(name), "role": None}

    def step(self, key: str, ask: str, who: dict, *, can: bool, control: str | None = None, place: str = "move",
             why: str = "", due: str | None = None, due_local: str | None = None, zone: str | None = None,
             legal: bool = False, href: str | None = None, mine: bool | None = None) -> None:
        """``can``: this reader may record it, as the case itself says. ``mine``: it falls to this reader."""
        falls = can if mine is None else mine
        if not self.own:                # a sample's own people hold no permission: the role says whose it would be
            falls, can = who.get("role") is not None and who["role"] == self.role, False
        self.steps.append({"key": key, "ask": ask, "who": who, "mine": bool(falls), "can": bool(can),
                           "control": control if can and not href else None, "place": place, "why": why, "due": due,
                           "due_local": due_local, "zone": zone, "legal": legal,
                           "href": href if can or not control else None,
                           "why_not": SAMPLE if falls and not self.own else None})

    # -- each kind --

    def request(self, case_id: str) -> dict:
        r = self.s.ws.requests.request_get(self.ctx, case_id)
        base = self.s.ws.ext("base")
        if r.state == "draft":
            self.step("submit", "Send this request for review", self.named(base.who(self.view.tenant.id, r.requested.by)),
                      can=r.can.submit, control="submit", why="Nobody is asked to decide it until it is sent.")
        elif r.state == "in_review":
            self.step("decide", "Approve, refuse or send back this request", self.holders("reviewer"), can=r.can.decide,
                      control="decide", why="The person who asked never decides it. An approval puts nothing in place.")
        elif r.state == "approved":
            status, until = r.actual.status, r.approved.until
            if status in ("not_in_place", "partly_in_place", "unknown"):
                self.step("put_in_place", f"Have the access put in place on {r.resource.name}, then bring in a fresh list",
                          self.holders("technician"), can=r.can.put_in_place, control="in-place-form",
                          why="An administrator of that system does it there. Only its own list shows that it was done.",
                          due=until)
            elif status in ("broader_than_approved", "in_place_without_approval", "still_in_place_after_expiry"):
                self.step("narrow", f"Have the access beyond the approval taken away on {r.resource.name}",
                          self.holders("technician"), can=self.ctx.allows("requests.propose"), control="three", place="jump",
                          why=r.actual.statement)
            else:
                self.done = f"Nothing is due. The access is in place as approved, and the approval ends on {_date_words(until)}."
        else:
            self.done = {"changes_requested": "Sent back for changes. Draft it again with what the reviewer asked for.",
                         "rejected": "Refused. Nothing is due.", "withdrawn": "Withdrawn. Nothing is due.",
                         "expired": "The approval has ended. Draft a renewal if the access is still needed.",
                         "invalidated": "The access changed while this was open, so it can no longer be decided. Draft it "
                                        "again if it is still needed."}.get(r.state, "Nothing is due.")
        return {"number": None}

    def incident(self, case_id: str) -> dict:
        inc = self.s.ws.clocks.incident_get(self.ctx, case_id)
        lead = self.holders("compliance", "security", "privacy")
        clocks = sorted((c for c in inc.clocks if c.status in OPEN_CLOCK), key=lambda c: c.legal_due_utc)
        first = clocks[0] if clocks else None
        when = dict(due=first.legal_due_utc, due_local=first.legal_due_local, zone=first.zone, legal=True) if first else {}
        if inc.account is None and not inc.pack:
            self.step("account", "Record what happened", lead, can=inc.can["account"], control="account-form",
                      why="In a sentence or two. It is kept as your account, not verified.")
        if inc.pack and not inc.calculations:
            self.step("facts", "Record the facts that start its clocks", lead, can=inc.can["record"], control="record",
                      why="A clock starts from a fact with its own time. None is recorded yet.")
        unsure = [f for f in inc.facts if not f["confirmed"]]
        if clocks and not inc.sender:
            self.step("sender", "Name who sends the notice, and your own target before the legal date", lead,
                      can=inc.can.get("plan", False), control="notice-plan", why="DeputyGuard sends nothing: a person does.",
                      **when)
        newest = inc.calculations[-1] if inc.calculations else None
        if clocks and newest and newest.review is None:
            self.step("review", f"Confirm calculation {newest.number}, or send it back", self.holders("legal"),
                      can=inc.can["review"] and newest.by != self.ctx.principal, control="review-row",
                      why="A second person checks how the dates were worked out. The dates stand meanwhile.", **when)
        if clocks and inc.sender:
            mine = self.person is not None and self.person.id == inc.sender["id"]
            self.step("send", "Send the notice, then record that it went", self.named(inc.sender["name"]),
                      can=inc.can["receipt"] or mine, mine=mine or inc.can["receipt"], control="notice-receipt",
                      why=f"{first.obligation['title']}, to {first.recipient or 'a recipient not recorded'}. DeputyGuard sends "
                          "nothing. Record when it went and where its receipt is kept.", **when)
        if unsure:
            self.step("confirm_facts", f"Confirm {_n(len(unsure), 'fact')} recorded as not confirmed", lead,
                      can=inc.can["record"], control="record", why="The clocks run from them as a precaution until then.")
        if not self.steps:
            self.done = inc.no_rule_set or "Every clock of this incident is closed. Nothing is due on it."
        return {"number": inc.number}

    def exception(self, case_id: str) -> dict:
        e = self.s.ws.examinations.exception_get(self.ctx, case_id)
        officer, owner = self.holders("compliance"), e.owner.name
        given = self.person is not None and self.person.id == e.owner.id
        passed = bool(e.retests) and e.retests[-1]["result"] == "passed"
        if e.state == "open" and e.evidence_on_record:
            self.step("close", "Close the case: what was missing is on record now", officer, can=e.can["close"],
                      control="close-exception", due=e.due)
        elif e.state == "open":
            if e.refused:
                self.step("supply", "Get the evidence: the risk owner refused to accept the gap", officer, can=e.can["answer"],
                          control="case-answer", why=f"Refused by {e.refused['by_says']}: {e.refused['note']}", due=e.due)
            if e.can["accept_risk"] or not e.refused:
                self.step("decide", "Accept the risk until a date, or refuse it",
                          self.holders("risk") if e.decider.get("named") else officer, can=e.can["accept_risk"],
                          control="accept-risk", why="An accepted risk is a decision until a date. It supplies no evidence.",
                          due=e.due)
            if not e.answer or e.answer["response"] != "cannot_supply":
                self.step("answer", "Say where it is kept, or that it cannot be supplied", self.named(owner),
                          can=given or e.can["answer"], mine=given or (e.can["answer"] and not e.refused), control="case-answer",
                          why=f"Meanwhile: {e.interim_protection}.", due=e.due)
        elif e.state == "risk_accepted" and not passed or e.state == "closed" and not passed:
            self.step("retest", "Retest what protects the business meanwhile" if e.state == "risk_accepted" else
                      "Retest the fix", self.holders("auditor"), can=e.can["retest"], control="retest-form",
                      why="Recorded by someone who did not open, decide or close this case.", due=e.retest_due)
        if e.state == "risk_accepted":
            self.done = f"The risk is accepted until {_date_words(e.accepted_until)}. On the day after, the case opens again by itself."
        elif not self.steps:
            self.done = "Closed, and retested by somebody else. Nothing is due."
        return {"number": e.number}

    def matter(self, case_id: str) -> dict:
        m = self.s.ws.preservation.matter_get(self.ctx, case_id)
        counsel = self.holders("legal")
        live = [hold for hold in m.holds if hold.state == "in_force"]
        for hold in live:
            for q in self.s.ws.ext("cases")._questions(self.view.tenant.id):
                if q["answer"] is None and q["asset_id"] in {a.id for a in hold.assets}:
                    self.step("question", "Answer IT's question about what the hold allows", counsel,
                              can=self.ctx.allows("hold_questions.answer"), why=q["question"],
                              href=f"/asset/{q['asset_id']}?at=hold-questions")
        untold = [(hold, b) for hold in live for b in hold.bindings if not b.told]
        waiting = [(hold, b) for hold in live for b in hold.bindings if b.told and b.state != "confirmed"]
        released = [(hold, b) for hold in m.holds if hold.state == "released" for b in hold.bindings if b.told and not b.release_told]
        at = lambda pairs: f"hold-notices-{pairs[0][0].id.split('_')[1][:12]}"            # noqa: E731
        can = bool(m.can.get("record"))
        if not live:
            self.step("place", "Place a hold", counsel, can=bool(m.can.get("place_hold")), control="place-hold",
                      why="Until one is placed, this matter stops nothing from being handed off for disposal.")
        if untold:
            self.step("tell", f"Tell {_names([b.custodian for _, b in untold])}, and record that you did", counsel, can=can,
                      control=at(untold), why="Until a custodian is told, nothing asks them to keep what the hold covers. "
                                              "DeputyGuard sends nothing.")
        if waiting:
            self.step("confirm", f"Bring in what each custodian's own system reports: {_names([b.source for _, b in waiting])}",
                      counsel, can=can, control=at(waiting), place="jump",
                      why="A custodian's word is entered by a person and is not a confirmation.")
        if released:
            self.step("release_told", f"Tell {_names([b.custodian for _, b in released])} that the hold is released", counsel,
                      can=can, control=at(released), why="DeputyGuard sends nothing: copy each notice and send it.")
        if not self.steps:
            self.done = ("Every custodian's own system reports that it is held. Nothing is due until the hold is released."
                         if any(hold.bindings for hold in live) else
                         "The hold names no custodian, so nothing can be told or confirmed. Disposal is stopped here all the "
                         "same.")
        return {"number": m.number}

    def quarantine(self, case_id: str) -> dict:
        c = self.s.ws.quarantines.status(self.ctx, case_id)
        lead, offers = self.holders("security", "technician"), set(c.offers)
        manage = c.can["manage"]
        due = c.review.get("on")
        if c.state == "draft":
            self.step("confirm", "Confirm the plan, or close the draft", lead, can="confirm" in offers, control="confirm",
                      why="Nothing is handed to an administrator until the plan is confirmed.")
        elif c.state == "open":
            open_ = [k for k in c.checks if k["state"] not in ("verified", "reported")]
            release = c.release or {}
            if c.collateral_impact:
                self.step("collateral", f"Check {_names([x['name'] for x in c.collateral_impact])} with its owner", lead,
                          can=manage, control="case-checks", place="jump",
                          why="It failed its check after a control changed. DeputyGuard puts nothing back.")
            if "confirm" in offers or (not manage and c.scope["approval"] != "current"):
                self.step("confirm", "Confirm the revised plan", lead, can="confirm" in offers, control="confirm",
                          why="The scope changed, so nothing more is handed off until it is confirmed again.")
            if release.get("state") == "draft":
                self.step("release", "Approve or refuse the release plan", self.holders("reviewer"),
                          can="decide_release" in offers, control="release-decide",
                          why="By someone who did not draft it. Approving lifts nothing by itself.")
            if c.clocks["business"]["state"] == "overdue":
                self.step("overdue", "Decide what happens next: the review date has passed", lead, can="extend" in offers,
                          control="extend", why="Extend it, draft a release or close the case. A date passing changes nothing.",
                          due=due)
            unasked = [k for k in open_ if k["task"] == "open_native_control"]
            if unasked and c.scope["approval"] == "current":
                self.step("hand_off", f"Ask each administrator to make their change ({len(unasked)} to ask)", lead,
                          can="hand_off" in offers, control="case-checks", place="jump",
                          why="Copy each message, send it yourself and record that you did.")
            asked = [k for k in open_ if k["task"] != "open_native_control"]
            if asked:
                self.step("readings", f"Bring in what each system reports for {_n(len(asked), 'check')}", lead,
                          can="readings" in offers, control="case-readings", place="jump",
                          why=f"Waiting on {_names([k['authority'] for k in asked])}. Only the governing system confirms a check.")
            if not open_ and not release:
                self.step("after", "Every check is confirmed. Draft a release, or plan its retirement", lead,
                          can="draft_release" in offers, control="release-form", due=due,
                          why=f"The review is due on {_date_words(due)}." if due else "")
        else:
            self.done = "Released and confirmed. Nothing is due." if c.state == "released" else \
                "Closed. What was put in place stays as it was, and nothing is due here."
        return {"number": c.number}

    def retirement(self, case_id: str) -> dict:
        c = self.s.ws.retirements.status(self.ctx, case_id)
        it, offers = self.holders("technician"), set(c.offers)
        approver = self.holders("reviewer", "records")
        first = c.next_actions[0] if c.next_actions else None
        open_ = [k for k in c.checks if k["state"] not in ("verified", "reported")]
        if first in ("revise_plan", "name_decision_owner"):
            self.step("revise", "Revise the plan to what the sources show now" if first == "revise_plan" else
                      "Name who decides for this case", it, can="revise" in offers, control="revise",
                      why="An approval of the earlier plan stops counting.")
        elif first == "check_other_services":
            self.step("collateral", f"Check {_names([x.get('name') or 'the other service' for x in c.collateral_impact])} with its owner",
                      it, can=c.can["manage"], control="checks", place="jump",
                      why="Another service was affected, so nothing more is handed off.")
        elif first in ("approve_plan", "investigate_activity"):
            if first == "investigate_activity":
                self.step("investigate", "Look into the activity that opened this case again", it, can=c.can["manage"],
                          control="activity", place="jump", why=c.headline)
            self.step("approve", "Approve or refuse the plan", approver, can="approve" in offers, control="approve",
                      why="By someone who did not ask for the case. Approving retires nothing by itself.")
        elif first == "hand_off":
            unasked = [k for k in open_ if k["task"] == "not_started"]
            if unasked:
                self.step("hand_off", f"Ask each administrator to make their change ({len(unasked)} to ask)", it,
                          can="hand_off" in offers, control="checks", place="jump",
                          why="DeputyGuard switches nothing off. It records who was asked.")
            waiting = [k for k in open_ if k not in unasked]
            if waiting:
                self.step("readings", f"Bring in what each system reports for {_n(len(waiting), 'check')}", it,
                          can="readings" in offers, control="case-readings", place="jump",
                          why=f"Waiting on {_names([k['authority'] for k in waiting])}. Only the governing system confirms a check.")
        elif first == "sign_off":
            self.step("sign", "Read the record and sign it off", approver, can="sign" in offers, control="sign",
                      why="By someone who did not ask for the case.")
        elif first == "review_obligations":
            o = min(c.obligations, key=lambda o: o.get("review_on") or "9999")
            self.step("obligations", f"Review what remains: {_names([x['item'] for x in c.obligations])}",
                      self.named(o.get("custodian")) if o.get("custodian") else it, can=c.can["manage"], mine=c.can["manage"],
                      control="remains", place="jump", due=o.get("review_on"),
                      why="A date passing never means that it is gone. Its system has to report it.")
        retired = c.decision in ("retired_verified_in_scope", "retired_with_obligations", "closed")
        case = c.destruction.get("case")
        if retired and not case and c.asset.id and self.ctx.allows("destruction.manage"):
            self.step("dispose", "Plan its disposal, if anything of it is to go", it, can=c.destruction["available"],
                      href=f"/destruction/new/{c.asset.id}", why="A hold stops disposal. It does not stop this retirement.")
        if not self.steps:
            self.done = "Cancelled. Nothing is due." if c.decision == "cancelled" else (
                f"Retired. Its disposal is followed on {case['number']}." if case else "Retired. Nothing is due on this case.")
        return {"number": c.number, "related": {"href": case["console"][2:], "label": case["number"]} if case else None}

    def destruction(self, case_id: str) -> dict:
        c = self.s.ws.destructions.status(self.ctx, case_id)
        it, offers = self.holders("technician"), set(c.offers)
        reviewer = self.holders("reviewer", "records")
        nexts = c.next_actions
        rows = c.manifest["rows"]
        if "resolve_hold" in nexts or any(r["class"] == "hold" for r in rows) and c.decision not in ("cancelled", "partial_disposal"):
            held = [r["label"] for r in rows if r["class"] == "hold"]
            self.step("hold", f"Wait for the hold to be lifted{' on ' + _names(held) if held else ''}",
                      {"says": "Whoever placed the hold", "person": False, "role": None}, can=False,
                      why="A held item is never handed off for disposal. Out-of-service and retirement steps are not affected.")
        if "check_other_services" in nexts:
            self.step("collateral", f"Check {_names([x['name'] for x in c.collateral_impact])} with its owner", it,
                      can=c.can["manage"], control="manifest", place="jump",
                      why="Another service was affected, so nothing more is handed off.")
        if "retire_again" in nexts:
            self.step("retire", "Finish the retirement first", it, can=c.can["manage"],
                      href=c.retirement["console"][2:] if c.retirement.get("console") else None,
                      why="Nothing is disposed of while the system is not retired with its checks confirmed.")
        if "clear" in nexts:
            self.step("clear", "Clear the disposal list, or refuse it", reviewer, can="clear" in offers, control="clear",
                      why="By someone who did not ask for the case, on the exact list. Clearing disposes of nothing.")
        if "hand_off" in nexts:
            pending = [r for r in rows if r["state"] == "pending" and r["class"] in ("destroy", "revoke_or_detach")]
            handed = [r for r in rows if r["state"] == "handed_off"]
            if pending:
                self.step("hand_off", f"Record a task for each custodian ({len(pending)} to ask)", it, can="hand_off" in offers,
                          control="manifest", place="jump", why="Each custodian disposes of it in their own system. Nothing is sent.")
            if handed:
                self.step("receipts", f"Bring in the proof of disposal for {_n(len(handed), 'item')}", it,
                          can="receipts" in offers, control="case-readings", place="jump",
                          why=f"Waiting on {_names([r['custodian'] for r in handed])}. A request is not proof.")
        if "request_evidence" in nexts and "hand_off" not in nexts or "wait_for_recheck" in nexts:
            soon = min(c.recovery, key=lambda x: x["until"] or "9999", default=None)
            due = soon["until"] if soon else None
            self.step("recheck", f"Ask {soon['custodian']} for current proof that {soon['item']} is gone" if soon else
                      "Bring in current proof from each system", it, can="receipts" in offers, control="case-readings",
                      place="jump", due=due, why="A copy can be recovered until its date. The date passing proves nothing.")
        if "sign_off" in nexts:
            self.step("sign", "Compare the list with the proof, and sign", reviewer, can="sign" in offers, control="sign",
                      why="By someone who did not ask for the case. It draws a sample document and disposes of nothing.")
        if not self.steps:
            self.done = {"cancelled": "Cancelled. Nothing is due.", "partial_disposal": "Stopped part way. What is gone is not "
                         "put back, and nothing more is due here."}.get(c.decision, "Every item has its proof of disposal and "
                         "somebody else signed. Nothing is due.")
        return {"number": c.number}

    def offboarding(self, case_id: str) -> dict:
        o = self.s.ws.ext("record").offboarding_get(self.ctx, case_id)
        it, day = self.holders("technician"), o.last_day
        if o.state == "closed":
            self.done = "Closed. Nothing is due."
            return {"number": None}
        waiting = [b for b in o.systems if b["outcome"] is None]
        if waiting:
            self.step("outcomes", f"Choose what happens to {_names([b['asset']['name'] for b in waiting])}", it,
                      can=o.can_change, control="off-outcomes", due=day,
                      why="One outcome for each system: transfer it, turn it off or confirm something first.")
        asked = [b for b in o.systems if b["waits_on"]]
        for b in asked:
            self.step("accept", f"Accept or decline {b['asset']['name']}", self.named(b["waits_on"]), can=False, due=day,
                      why="Their answer is their own, from their own workbench. Nobody accepts for them.")
        first = [b for b in o.systems if b["outcome"] and b["outcome"]["outcome"] == "confirm_first"]
        if first:
            self.step("confirm_first", f"Confirm first: {_names([b['asset']['name'] for b in first])}, then choose its outcome",
                      it, can=o.can_change, control="off-outcomes", due=day, why="; ".join(b["outcome"]["note"] for b in first))
        unread = [b for b in o.systems if b["outcome"] and b["outcome"]["outcome"] == "transfer" and not b["waits_on"]
                  and not b["confirmed"]]
        if unread:
            self.step("import", "Bring in a fresh list that shows the change", it, can=self.ctx.allows("inventory.import"),
                      href="/add", why=f"{_names([b['asset']['name'] for b in unread])}: accepted here, and no list brought in "
                                       "since then shows it.")
        off = [b for b in o.systems if b["outcome"] and b["outcome"]["outcome"] == "turn_off" and not b["confirmed"]]
        for b in off:
            self.step("turn_off", f"Follow {b['case']['number']} to its end" if b["case"] else f"Plan the retirement of {b['asset']['name']}",
                      it, can=o.can_change, href=b["case"]["href"] if b["case"] else f"/retirement/new/{b['asset']['id']}", due=day,
                      why="DeputyGuard switches nothing off. Its own systems confirm each step.")
        left = o.progress["total"] - o.progress["done"]
        if left and not waiting:
            self.step("tasks", f"Finish the {_n(left, 'task')} still open", it, can=o.can_change, control="off-tasks", place="jump",
                      due=day, why="A tick is a person's word: no source is checked by it.")
        if not self.steps:
            self.step("close", "Close this record", it, can=o.can_change, control="off-close-row",
                      why="Every system has its outcome, and every task is ticked.")
        return {"number": None}


class Steps:
    """Mixed into the package's service."""

    def next_step(self, ctx: AuthContext, kind: str, case_id: str):
        if kind not in KINDS:
            raise InvalidRequest(f"kind is one of: {', '.join(KINDS)}.")
        view, an = self.ws._open(ctx)
        case = _Case(self, ctx, view, an)
        about = getattr(case, kind)(case_id)
        # What this reader can do comes first. The order of the rest is the order of the work.
        steps = sorted(case.steps, key=lambda s: not s["mine"])
        from .casework import Answer
        return Answer(kind=kind, case_id=case_id, kind_says=KINDS[kind], as_of=iso(view.now), steps=steps[:4],
                      more=max(0, len(steps) - 4), done=case.done, related=about.get("related"),
                      read_only=view.tenant.synthetic, says="Worked out from this case. Nothing is done from here by itself.")


def operations(call) -> tuple[Operation, ...]:
    return (Operation(
        name="case_next_step", path="/v1/cases/next-step", permission="inventory.read",
        title="What is due on a case, and who does it",
        description="For one case the caller may read: the next steps in order, whose each is, its date, and the control "
                    "that records it where that is the caller. Read under the case's own permission.",
        call=call("next_step"),
        params=(Param("kind", f"One of: {', '.join(KINDS)}.", required=True, max_length=20),
                Param("case_id", "The case's identifier.", required=True, max_length=64))),)
