"""Who decides and by when, who an exit-plan item is given to, the owner's own answer, and one offboarding record.

Gap package ``record`` (G-004, G-021, G-022, G-029). Everything here is a record of this workspace: a date, a
name against an item, an answer, a tick. Nothing is sent to anyone and nothing changes in another system. A
business owner's sign-in is tied to a person on the staff list by what an IT operator says; that is a statement,
not a verified identity, and a sign-in in this build is still a stand-in.
"""
from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel

from ..decisions import OWNER_ROLE
from ..domain import iso, make_id, parse_timestamp, sha256
from ..errors import CaseRefused, Forbidden, InvalidRequest, NotFound, NothingProposed
from ..findings import Decider, Finding, Subject
from ..known import Verdict
from ..service import valid_id
from ..workspace import AssetName, Context, HistoryEntry, OwnerAssignment, OwnerChoice
from .base import PersonSays, Recorded

OFF_ID = re.compile(r"^off_[0-9a-f]{20}$")
DECIDES = "technician"               # the role that decides an item on Today unless a person is named for it
ROLE_HELD = {"business": "accountable owner", "technical": "technical owner", "backup": "deputy"}
# Who an exit-plan gap falls to, by how the gap begins. Anything else falls to the IT operator.
GAP_ROLE = (("No backup owner", "Accountable owner"), ("Nobody is named to confirm", "Accountable owner"),
            ("The person named to confirm", "Accountable owner"), ("What happens to the data", "Accountable owner"),
            ("No review date", "Accountable owner"), ("The review date", "Accountable owner"))
LINK_NOTE = ("Recorded that this sign-in is this person. That is what a workspace member said, not a verified "
             "identity: a sign-in in this build is a stand-in, not authentication.")
OFF_NOTE = ("Nothing was sent to anyone and nothing was changed in any other system. Copy the text into your own "
            "mail or ticket, or print this page. A tick is a person's word: no source is checked by it.")


class Assignee(BaseModel):
    id: str
    name: str | None
    says: str


class WorkItem(BaseModel):
    key: str
    kind: str                        # gap: an unanswered part of the exit plan | step: something to do to turn it off
    text: str
    role: str                        # the role the item falls to when nobody is named
    assignee: Assignee | None
    due: str | None
    overdue: bool
    assigned: Recorded | None
    mine: bool                       # given to the person this sign-in is


class WorkPage(BaseModel):
    context: Context
    asset: AssetName
    items: list[WorkItem]
    can_assign: bool
    people: list[OwnerChoice]
    note: str


class LinkedPerson(BaseModel):
    id: str
    display_name: str


class OwnerLink(BaseModel):
    person: LinkedPerson
    member: PersonSays
    recorded: Recorded
    note: str


class Ask(BaseModel):
    kind: str                        # accept_ownership
    asset: AssetName
    role: str                        # owner | backup
    text: str
    asked_at: str
    asked_by: str                    # who proposed them, in words
    question: dict | None            # what they asked before answering, if they did
    can_answer: bool
    needs_review: bool               # accepting needs a date: a proposed system gets one from its tier at go-live
    console: str


class MySystem(BaseModel):
    asset: AssetName
    roles: list[str]
    verdict: Verdict
    decisions: list[HistoryEntry]    # what was decided about it, newest first
    work: list[WorkItem]             # exit-plan items given to this person
    console: str


class MySystems(BaseModel):
    context: Context
    person: LinkedPerson | None
    asks: list[Ask]
    systems: list[MySystem]
    note: str


class Done(BaseModel):
    by: str
    by_says: str
    at: str
    recorded_at: str | None
    note: str | None


class OffTask(BaseModel):
    key: str
    text: str
    asset: AssetName | None
    assignee: Assignee | None
    due: str | None
    overdue: bool
    done: Done | None
    now: str | None                  # what the workspace's records show today, beside the tick


class Branch(BaseModel):
    asset: AssetName
    roles: list[str]
    verdict: str
    touches: list[str]


class Picture(BaseModel):
    centre: str
    branches: list[Branch]


class Leaver(BaseModel):
    id: str | None
    name: str
    roster_status: str | None
    end_date: str | None


class Offboarding(BaseModel):
    context: Context
    id: str
    state: str                       # open | closed
    person: Leaver
    last_day: str
    opened: Recorded
    closed: Done | None
    tasks: list[OffTask]
    progress: dict[str, int]
    picture: Picture
    message: str                     # the record as text, to copy into a mail or a ticket
    note: str
    can_change: bool
    people: list[OwnerChoice]
    console: str
    systems: list[dict] = []         # one outcome for each system: transfer, turn off or confirm first (casework)


class OffboardingRow(BaseModel):
    id: str
    state: str
    person: Leaver
    last_day: str
    progress: dict[str, int]
    opened: Recorded
    console: str


class OffboardingsPage(BaseModel):
    context: Context
    offboardings: list[OffboardingRow]
    note: str


def _days(count: int) -> str:
    return f"{count} day{'' if count == 1 else 's'}"


class Work:
    """Mixed into the package's service beside ``Verdicts`` and ``Notes``."""

    # -- who decides, by when (G-022) --

    def _default_decider(self, tenant_id: str) -> Decider:
        base = self.ws.ext("base")
        held = [(key, name) for key, (name, role) in base._known(tenant_id).items() if role == DECIDES]
        names = list(dict.fromkeys(name for _, name in held if name))
        if not names:
            return Decider(says=base.person(tenant_id, held[0][0]).says if held
                           else "the IT operator role, no person recorded", named=False, role=DECIDES)
        key = next(key for key, name in held if name == names[0])
        title = base.person(tenant_id, key).title or "IT operator"
        return Decider(says=f"{' or '.join(names)}, {title}", named=True, role=DECIDES)

    def _plans(self, view) -> dict[str, dict]:
        """What members set on a decision: a named person, a date, or both. A later entry adds to an earlier one."""
        plans: dict[str, dict] = {}
        for event in self.inv.store.events(view.tenant.id, "decision_planned"):
            if event.at <= view.now:
                plans.setdefault(event.subject, {}).update(event.payload)
        return plans

    def decided(self, an, findings: list[Finding]) -> list[Finding]:
        """Each item with who decides it, when it is due and how long it has been open."""
        view = an.v
        plans, default, today = self._plans(view), self._default_decider(view.tenant.id), date.fromisoformat(an.today)
        out = []
        for finding in findings:
            plan = plans.get(finding.id, {})
            person = an.people_by_ref.get(plan.get("decider_ref") or "")
            decider = Decider(says=person.display_name, named=True, role=None) if person else default
            due, basis = (plan["due"], "set") if plan.get("due") else (finding.due, "evidence" if finding.due else None)
            says = "No date set"
            if due:
                left = (date.fromisoformat(due) - today).days
                says = f"Due {due}, " + (f"in {_days(left)}" if left > 0 else "today" if left == 0
                                         else f"{_days(-left)} overdue")
            opened = (view.now - parse_timestamp(finding.first_seen)).days if finding.first_seen else None
            out.append(finding.model_copy(update={
                "decider": decider, "due": due, "due_basis": basis, "due_says": says,
                "open_days": max(opened, 0) if opened is not None else None, "action": finding.next_step}))
        return out

    def decision_plan(self, ctx, finding_id: str, decider_id: str | None = None, due: str | None = None) -> Finding:
        """Name who decides an item on Today, the date it is due, or both. A record: nobody is told by it."""
        view, an = self.ws._open(ctx, "ownership.assign")
        if decider_id is None and due is None:
            raise InvalidRequest("Give the person who decides, a date, or both.")
        payload = {}
        if due is not None:
            payload["due"] = self.ws.future_date(due, "due")
        if not valid_id(finding_id, "fnd") or not any(f.id == finding_id for f in self.ws.findings(an)):
            raise NotFound()
        if decider_id is not None:
            payload["decider_ref"] = self.ws.person_on_roster(view, an, decider_id).person_id
        self.inv.store.append_event(view.tenant.id, "decision_planned", subject=finding_id, actor=ctx.principal,
                                    at=self.inv.clock(), payload=payload)
        after = self.ws.analysis(self.inv.view(ctx))
        return next(f for f in self.ws.findings(after) if f.id == finding_id)

    # -- exit-plan items given to a named person (G-021) --

    def _assignee(self, an, ref: str | None) -> Assignee | None:
        if not ref:
            return None
        person = an.people_by_ref.get(ref)
        if person is None:
            return Assignee(id=make_id("per", an.v.tenant.id, ref), name=None, says="Someone no longer on the staff list")
        gone = an.person_state(person) not in ("active", "on_leave")
        return Assignee(id=person.id, name=person.display_name,
                        says=person.display_name + (" (has left or is leaving)" if gone else ""))

    def _items(self, view, an, agent, me=None) -> list[WorkItem]:
        found: list[tuple[str, str, str, str]] = []
        if agent.key and agent.lifecycle == "registered" and self.ws.contracts._contracted(agent):
            for gap in self.ws.contracts._build(view.ctx, view, an, agent).gaps:
                role = next((role for start, role in GAP_ROLE if gap.startswith(start)), "IT operator")
                found.append(("gap:" + sha256(gap)[:12], "gap", gap, role))
        for step in an.exit_plan(agent).steps:
            key = "step:" + sha256(f"{step.kind}|{step.target or ''}|{step.text}")[:12]
            found.append((key, "step", step.text, step.responsible or "IT operator"))
        given: dict[str, object] = {}
        for event in (self.inv.store.events(view.tenant.id, "work_assigned") if agent.key else []):
            if event.subject == agent.key and event.at <= view.now:
                given[event.payload["item"]] = event
        items, seen = [], set()
        for key, kind, text, role in found:
            if key in seen:
                continue
            seen.add(key)
            event = given.get(key)
            assignee = self._assignee(an, event.payload["person_ref"]) if event else None
            due = event.payload.get("due") if event else None
            items.append(WorkItem(
                key=key, kind=kind, text=text, role=role, assignee=assignee, due=due,
                overdue=bool(due) and due < an.today,
                assigned=self.ws.ext("base").recorded(view.tenant.id, event) if event else None,
                mine=bool(me is not None and assignee is not None and assignee.id == me.id)))
        return items

    def _work(self, ctx, view, an, agent) -> WorkPage:
        may = ctx.allows("ownership.assign") and bool(agent.key)
        return WorkPage(
            context=self.ws._context(view, f"/#/asset/{agent.id}"), asset=self._name(agent),
            items=self._items(view, an, agent, self.linked_person(view, an, ctx.principal)), can_assign=may,
            people=self.ws._choices(view, an) if may else [],
            note="An item names the role it falls to until somebody gives it to a person. Giving it to someone is "
                 "a record here: nobody is told by it, and nothing changes in any other system.")

    def work_get(self, ctx, asset_id: str) -> WorkPage:
        view, an = self.ws._open(ctx)
        return self._work(ctx, view, an, self.ws._agent(view, asset_id))

    def work_assign(self, ctx, asset_id: str, item: str | None = None, assignee_id: str | None = None,
                    due: str | None = None) -> WorkPage:
        """Give one exit-plan item of a system to a named person, with the date it is due."""
        view, an = self.ws._open(ctx, "ownership.assign")
        when = self.ws.future_date(due, "due")
        agent = self._in_register(view, asset_id)
        if item not in {i.key for i in self._items(view, an, agent)}:
            raise InvalidRequest("item is not an open item of this system's exit plan.")
        person = self.ws.person_on_roster(view, an, assignee_id)
        self.inv.store.append_event(view.tenant.id, "work_assigned", subject=agent.key, actor=ctx.principal,
                                    at=self.inv.clock(),
                                    payload={"item": item, "person_ref": person.person_id, "due": when})
        return self.work_get(ctx, asset_id)

    # -- the business owner's own sign-in (G-004) --

    def _links(self, view) -> dict[str, str]:
        """Which person on the staff list each sign-in was said to be. One sign-in per person, one person per sign-in."""
        links: dict[str, str] = {}
        for event in self.inv.store.events(view.tenant.id, "owner_linked"):
            if event.at > view.now:
                continue
            links = {member: ref for member, ref in links.items() if ref != event.subject}
            links[event.payload["member"]] = event.subject
        return links

    def linked_person(self, view, an, principal: str):
        if view.tenant.synthetic:
            # A sample sign-in stands for a role. It is a person on the staff list only where the fixture says which.
            ref = next((p.staff for p in view.tenant.principals if p.key == principal), None)
            return next((p for p in self.ws._visible_people(view) if ref is not None and p.person_id == ref), None)
        ref = self._links(view).get(principal)
        if ref is None or self.inv.store.members(view.tenant.id).get(principal) is None:
            return None
        return next((p for p in self.ws._visible_people(view) if p.person_id == ref), None)

    def _person(self, view, owner_id):
        person = next((p for p in self.ws._visible_people(view) if p.id == owner_id), None) \
            if valid_id(owner_id, "per") else None
        if person is None:
            raise NotFound()
        return person

    def owner_link(self, ctx, owner_id: str, member: str | None = None) -> OwnerLink:
        """Say which person on the staff list a business owner's sign-in is, so that they are asked about their
        own systems and their answers are recorded as their own."""
        view, an = self.ws._open(ctx, "ownership.assign")
        person = self._person(view, owner_id)
        if not isinstance(member, str) or self.inv.store.members(view.tenant.id).get(member) != "owner":
            raise InvalidRequest("member must be a sign-in of this workspace that holds the business owner role.")
        self.inv.store.append_event(view.tenant.id, "owner_linked", subject=person.person_id, actor=ctx.principal,
                                    at=self.inv.clock(), payload={"member": member})
        event = self.inv.store.events(view.tenant.id, "owner_linked")[-1]
        base = self.ws.ext("base")
        return OwnerLink(person=LinkedPerson(id=person.id, display_name=person.display_name),
                         member=base.person(view.tenant.id, member, viewer=ctx.principal),
                         recorded=base.recorded(view.tenant.id, event), note=LINK_NOTE)

    def signed_in_as(self, view, person) -> PersonSays | None:
        """The sign-in an IT operator said this person is, if any. For the person's own page."""
        member = next((m for m, ref in self._links(view).items() if ref == person.person_id), None)
        if member is None or self.inv.store.members(view.tenant.id).get(member) is None:
            return None
        return self.ws.ext("base").person(view.tenant.id, member, viewer=view.ctx.principal)

    def my_systems(self, ctx) -> MySystems:
        """What is addressed to the person this sign-in is: questions waiting for them, and their systems."""
        view, an = self.ws._open(ctx)
        context = self.ws._context(view, "/#/mine")
        person = self.linked_person(view, an, ctx.principal)
        if person is None:
            note = ("A sample sign-in stands for a role, not for a person on the staff list, so nothing is addressed "
                    "to it. In a workspace of your own, an IT operator says which person a business owner's sign-in "
                    "is." if view.tenant.synthetic or view.tenant.practice_of else
                    "An IT operator has not said which person on the staff list this sign-in is, so nothing can be "
                    "addressed to it yet. They record that on the person's page, under Inventory, Owners.")
            return MySystems(context=context, person=None, asks=[], systems=[], note=note)
        base, by_key = self.ws.ext("base"), {a.key: a for a in self.ws._registered(view) if a.key}
        asks = []
        for (key, slot), proposal in (an.decisions.proposals if an.decisions is not None else {}).items():
            agent = by_key.get(key)
            if agent is None or proposal.person_ref != person.person_id:
                continue
            held = self.ws._assignment(an, proposal)
            if held.state != "awaiting_acceptance":
                continue
            name = agent.display_name or agent.key
            asks.append(Ask(
                kind="accept_ownership", asset=self._name(agent), role=held.role,
                text=(f"Will you be accountable for {name}?" if slot == "business"
                      else f"Will you be the backup owner of {name}?"),
                asked_at=held.assigned_at, asked_by=base.who(view.tenant.id, proposal.by), question=held.question,
                can_answer=ctx.allows("ownership.answer"),
                needs_review=held.role == "owner" and agent.declared_lifecycle != "proposed", console=f"/#/asset/{agent.id}"))
        systems = []
        for agent in sorted(by_key.values(), key=lambda a: ((a.display_name or a.key).casefold(), a.id)):
            roles = an.roles_of(agent, person)
            if not roles:
                continue
            systems.append(MySystem(
                asset=self._name(agent), roles=roles, verdict=self.verdict_of(view, an, agent),
                decisions=[h for h in self.ws._asset_history(an, agent) if h.kind == "decision"],
                work=[i for i in self._items(view, an, agent, person) if i.mine], console=f"/#/asset/{agent.id}"))
        return MySystems(
            context=context, person=LinkedPerson(id=person.id, display_name=person.display_name),
            asks=sorted(asks, key=lambda a: (a.asked_at, a.asset.name or "")), systems=systems,
            note="These are the systems that name you and what is being asked of you. Your answer is recorded as "
                 "your own. Accepting a system grants or restores no access.")

    def owner_answer(self, ctx, asset_id: str, role: str | None = None, response: str | None = None,
                     note: str | None = None, next_review: str | None = None) -> OwnerAssignment:
        """The proposed person's own answer: accept, decline, or ask a question first. Only for a system that
        names them. Accepting moves no access."""
        view, an = self.ws._open(ctx, "ownership.answer")
        if role not in OWNER_ROLE or response not in ("accept", "decline", "question"):
            raise InvalidRequest("role must be owner or backup, and response accept, decline or question.")
        slot = OWNER_ROLE[role]
        said = self.ws.typed_text(note, "note", 300, required=response != "accept")
        review = None
        if next_review is None and self.ws._agent(view, asset_id).declared_lifecycle == "proposed":
            pass                    # a proposed system gets its review date from its tier, when it goes live
        elif response == "accept" and slot == "business":
            review = self.ws.future_date(next_review, "next_review")
        elif next_review is not None:
            raise InvalidRequest("next_review is recorded only when an accountable owner accepts.")
        agent = self._in_register(view, asset_id)
        person = self.linked_person(view, an, ctx.principal)
        proposal = an.decisions.proposals.get((agent.key, slot)) if an.decisions is not None else None
        if person is None or proposal is None or proposal.person_ref != person.person_id:
            raise Forbidden()           # an owner answers for a system that names them, and for no other
        held = self.ws._assignments(an, slot).get(agent.key)
        if held is None or held.state != "awaiting_acceptance":
            raise NothingProposed()
        if response == "question":
            kind, payload = "owner_asked", {"role": slot, "text": said}
        else:
            kind = "owner_responded"
            payload = {"role": slot, "response": response, "own": True, **({"note": said} if said else {}),
                       **({"next_review": review} if review else {})}
        self.inv.store.append_event(view.tenant.id, kind, subject=agent.key, actor=ctx.principal,
                                    at=self.inv.clock(), payload=payload)
        done = self.ws._assignments(self.ws.analysis(self.inv.view(ctx)), slot)[agent.key]
        return OwnerAssignment(asset=Subject(type="asset", id=agent.id, name=agent.display_name or agent.key),
                               **done.model_dump())

    # -- one offboarding record (G-029) --

    def _off_events(self, view) -> dict[str, list]:
        found: dict[str, list] = {}
        for kind in ("offboarding_opened", "offboarding_task", "offboarding_outcome", "offboarding_closed"):
            for event in self.inv.store.events(view.tenant.id, kind):
                if event.at <= view.now:
                    found.setdefault(event.subject, []).append(event)
        for events in found.values():
            events.sort(key=lambda e: e.seq)
        return {key: events for key, events in found.items() if events[0].kind == "offboarding_opened"}

    def _touches(self, view, an, agent) -> list[str]:
        touches = []
        for deployment in an.deployments(agent):
            for identity in an.identities(deployment):
                touches.append(f"runs as {identity.resource.display_name or identity.resource.native.id}")
        account, _ = self.same_account(view, an, agent)
        if account and not touches:
            touches.append(f"runs as {account} (a person's answer)")
        phrases = dict.fromkeys(self.ws._capability_phrase(c) for c in an.capabilities(agent) if c.certainty != "unknown")
        touches += [f"can {phrase}" for phrase in list(phrases)[:6]]
        if len(phrases) > 6:
            touches.append(f"and {len(phrases) - 6} more")
        return touches or ["nothing a connected source lists"]

    def _offboarding(self, ctx, view, an, off_id: str, events: list) -> Offboarding:
        base, tenant = self.ws.ext("base"), view.tenant.id
        opened, held = events[0], events[0].payload
        person = an.people_by_ref.get(held["person_ref"])
        visible = person is not None and person in self.ws._visible_people(view)
        name = person.display_name if visible else held["name"]
        by_key = {a.key: a for a in view.agents() if a.key}
        state: dict[str, dict] = {}
        closed = None
        for event in events[1:]:
            if event.kind == "offboarding_closed":
                closed = Done(**base.recorded(tenant, event).model_dump(), note=event.payload.get("note"))
                continue
            if event.kind == "offboarding_outcome":
                continue                 # read with the systems below
            entry, payload = state.setdefault(event.payload["task"], {}), event.payload
            if "person_ref" in payload:
                entry["person_ref"] = payload["person_ref"]
            if "due" in payload:
                entry["due"] = payload["due"]
            if payload.get("state") == "done":
                entry["done"] = Done(**base.recorded(tenant, event).model_dump(), note=payload.get("note"))
            elif payload.get("state") == "open":
                entry.pop("done", None)
        tasks = []
        for task in held["tasks"]:
            entry, agent = state.get(task["key"], {}), by_key.get(task.get("asset_key") or "")
            now = None
            if agent is not None and task["key"].startswith("owner:"):
                slot = next(s for s in an.owner_slots(agent) if s.role == "business")
                now = (f"{slot.name} is now recorded as accountable." if slot.person_id and person is not None
                       and slot.person_id != person.id and slot.roster_status in ("active", "on_leave")
                       else f"{name} is still recorded as accountable.")
            due = entry.get("due")
            tasks.append(OffTask(
                key=task["key"], text=task["text"], asset=self._name(agent) if agent is not None else None,
                assignee=self._assignee(an, entry.get("person_ref")), due=due,
                overdue=bool(due) and due < an.today and "done" not in entry, done=entry.get("done"), now=now))
        branches = []
        for system in held["systems"]:
            agent = by_key.get(system["key"])
            if agent is not None:
                branches.append(Branch(asset=self._name(agent), roles=system["roles"],
                                       verdict=self.verdict_of(view, an, agent).line,
                                       touches=self._touches(view, an, agent)))
        done = sum(t.done is not None for t in tasks)
        lines = [f"Offboarding: {name}, last day {held['last_day']}.", ""]
        if branches:
            lines.append("What they answer for:")
            lines += [f"- {b.asset.name} ({', '.join(ROLE_HELD[r] for r in b.roles)})" for b in branches]
            lines.append("")
        lines.append(f"To do ({done} of {len(tasks)} ticked):")
        for task in tasks:
            who = task.assignee.says if task.assignee else "nobody named"
            lines.append(f"- [{'x' if task.done else ' '}] {task.text} ({who}{', by ' + task.due if task.due else ''})")
        lines += ["", f"Prepared in DeputyGuard on {iso(view.now)[:10]}. Nothing here was sent to anyone or changed in "
                      "any other system."]
        may = ctx.allows("ownership.assign") and closed is None
        systems = self.ws.ext("casework").off_systems(view, an, events, by_key, person, name)
        return Offboarding(
            context=self.ws._context(view, f"/#/offboarding/{off_id}"), id=off_id,
            state="closed" if closed else "open",
            person=Leaver(id=person.id if visible else None, name=name,
                          roster_status=an.person_state(person) if visible else None,
                          end_date=person.end_date if visible else None),
            last_day=held["last_day"], opened=base.recorded(tenant, opened), closed=closed, tasks=tasks,
            progress={"done": done, "total": len(tasks)}, picture=Picture(centre=name, branches=branches),
            message="\n".join(lines), note=OFF_NOTE, can_change=may,
            people=self.ws._choices(view, an) if may else [], console=f"/#/offboarding/{off_id}", systems=systems)

    def _one(self, view, offboarding_id) -> list:
        events = self._off_events(view).get(offboarding_id) if isinstance(offboarding_id, str) \
            and OFF_ID.match(offboarding_id) else None
        if events is None:
            raise NotFound()
        return events

    def offboarding_get(self, ctx, offboarding_id: str) -> Offboarding:
        view, an = self.ws._open(ctx)
        return self._offboarding(ctx, view, an, offboarding_id, self._one(view, offboarding_id))

    def offboardings_list(self, ctx) -> OffboardingsPage:
        view, an = self.ws._open(ctx)
        rows = []
        for off_id, events in self._off_events(view).items():
            full = self._offboarding(ctx, view, an, off_id, events)
            rows.append(OffboardingRow(id=off_id, state=full.state, person=full.person, last_day=full.last_day,
                                       progress=full.progress, opened=full.opened, console=full.console))
        rows.sort(key=lambda r: (r.state != "open", r.last_day, r.person.name.casefold(), r.id))
        return OffboardingsPage(
            context=self.ws._context(view, "/#/offboardings"), offboardings=rows,
            note="One record per person who is leaving: what they answer for, who takes each thing over and by "
                 "when. " + OFF_NOTE)

    def offboarding_open(self, ctx, owner_id: str, last_day: str | None = None) -> Offboarding:
        """Open the one offboarding record for a person who is leaving. Asking again gives the open one back."""
        view, an = self.ws._open(ctx, "ownership.assign")
        person = self._person(view, owner_id)
        for off_id, events in self._off_events(view).items():
            if events[0].payload["person_ref"] == person.person_id and events[-1].kind != "offboarding_closed":
                return self._offboarding(ctx, view, an, off_id, events)
        today, chosen = self.inv.clock().date(), None
        try:
            given = last_day if last_day is not None else person.end_date
            chosen = date.fromisoformat(given) if isinstance(given, str) and len(given) == 10 else None
        except ValueError:
            chosen = None
        if chosen is None or abs((chosen - today).days) > 366:
            raise InvalidRequest("last_day must be a date (YYYY-MM-DD) within a year of today. The staff list gives "
                                 "none for this person, so say it here.")
        day, name = chosen.isoformat(), person.display_name
        systems, tasks = [], []
        for agent in sorted(self.ws._registered(view), key=lambda a: ((a.display_name or a.key or "").casefold(), a.id)):
            roles = an.roles_of(agent, person)
            if not roles or not agent.key:
                continue
            system = agent.display_name or agent.key
            systems.append({"key": agent.key, "roles": roles})
            if "business" in roles:
                tasks.append({"key": f"owner:{agent.key}", "asset_key": agent.key,
                              "text": f"Agree who becomes accountable for {system}, and record their acceptance "
                                      f"before {day}."})
            if "technical" in roles:
                tasks.append({"key": f"technical:{agent.key}", "asset_key": agent.key,
                              "text": f"Name who looks after {system} technically from {day}, and update the systems list."})
            if "backup" in roles:
                tasks.append({"key": f"backup:{agent.key}", "asset_key": agent.key,
                              "text": f"Name a new backup owner for {system}, and record their acceptance."})
            tasks.append({"key": f"handover:{agent.key}", "asset_key": agent.key,
                          "text": f"Get from {name} what only they know about {system}: what starts it, the account "
                                  "it runs as and who relies on it. Record it in its exit plan."})
        tasks.append({"key": "accounts", "text": f"Ask whoever runs your sign-in system to close {name}'s own "
                                                  f"accounts on {day}. No connected source shows whether a system "
                                                  f"depends on them, so ask {name} first."})
        tasks.append({"key": "recheck", "text": "After the last day, bring in a fresh staff list and systems list, and "
                                                "check that each change above shows in them."})
        earlier = sum(e[0].payload["person_ref"] == person.person_id for e in self._off_events(view).values())
        off_id = make_id("off", view.tenant.id, person.person_id, str(earlier))
        self.inv.store.append_event(view.tenant.id, "offboarding_opened", subject=off_id, actor=ctx.principal,
                                    at=self.inv.clock(), payload={"person_ref": person.person_id, "name": name,
                                                                  "last_day": day, "systems": systems, "tasks": tasks})
        return self.offboarding_get(ctx, off_id)

    def offboarding_task(self, ctx, offboarding_id: str, task: str | None = None, assignee_id: str | None = None,
                         due: str | None = None, state: str | None = None, note: str | None = None) -> Offboarding:
        """Give one task of an offboarding record to a named person, date it, tick it, or untick it."""
        view, an = self.ws._open(ctx, "ownership.assign")
        events = self._one(view, offboarding_id)
        if events[-1].kind == "offboarding_closed":
            raise CaseRefused("offboarding_closed", "This offboarding record is closed. Open a new one to add to it.")
        if task not in {t["key"] for t in events[0].payload["tasks"]}:
            raise InvalidRequest("task is not a task of this record.")
        if assignee_id is None and due is None and state is None:
            raise InvalidRequest("Give a person, a date or a state.")
        if state not in (None, "done", "open") or (note is not None and state is None):
            raise InvalidRequest("state must be done or open, and a note goes with a state.")
        payload: dict = {"task": task}
        if assignee_id is not None:
            payload["person_ref"] = self.ws.person_on_roster(view, an, assignee_id).person_id
        if due is not None:
            payload["due"] = self.ws.future_date(due, "due")
        if state is not None:
            payload["state"] = state
            said = self.ws.typed_text(note, "note", 300, required=False)
            if said:
                payload["note"] = said
        self.inv.store.append_event(view.tenant.id, "offboarding_task", subject=offboarding_id, actor=ctx.principal,
                                    at=self.inv.clock(), payload=payload)
        return self.offboarding_get(ctx, offboarding_id)

    def offboarding_close(self, ctx, offboarding_id: str, note: str | None = None) -> Offboarding:
        """Close an offboarding record once every task is ticked. The record is kept as it was."""
        view, an = self.ws._open(ctx, "ownership.assign")
        events = self._one(view, offboarding_id)
        current = self._offboarding(ctx, view, an, offboarding_id, events)
        if current.state == "closed":
            raise CaseRefused("offboarding_closed", "This offboarding record is already closed.")
        if current.progress["done"] < current.progress["total"]:
            raise CaseRefused("tasks_open", "Tasks are still open. Tick each one, or say why it is done, before closing.")
        waiting = [s["asset"]["name"] for s in current.systems if not s["settled"]]
        if waiting:
            raise CaseRefused("outcomes_open", f"Each system needs its outcome before this closes. Still open: "
                                               f"{', '.join(waiting[:4])}.")
        said = self.ws.typed_text(note, "note", 300, required=False)
        self.inv.store.append_event(view.tenant.id, "offboarding_closed", subject=offboarding_id, actor=ctx.principal,
                                    at=self.inv.clock(), payload={"note": said} if said else {})
        return self.offboarding_get(ctx, offboarding_id)

