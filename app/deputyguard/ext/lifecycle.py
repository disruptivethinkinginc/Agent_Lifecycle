"""The lifecycle of a system: proposed, assessed, approved, in service, reviewed, and what happens to a found item.

Next build, package ``lifecycle`` (LIF-1, LIF-2, LIF-4, LIF-5, LIF-6, LIF-8, AGT-6; workflows W1, W2, W4). Where a
system stands is worked out in ``lifecycle_state``; the stages, the example risk scheme and its tables are in
``lifecycle_scheme``. This module records what a person does and says who may do it.

Records other parts keep are used as they are: a proposed owner and their answer, a deputy, an owner's review, an
answer on whether something is AI, a rule-set decision, an exit plan. What is new here is an intake, a tier, evidence
by reference, an approver's decision about one version, a go-live and the outcome of a found item. Whoever proposed
a system never approves it, and neither does its owner: the service refuses it, whatever a page offers.

Everything is a local, synthetic record. An approval grants no access anywhere, a go-live starts nothing, nothing is
sent, and a sign-in is a stand-in with no password. No document is taken in: evidence is where it is kept, in words.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict

from .. import entitlements
from ..authz import ROLE_TITLES, AuthContext
from ..domain import iso, normalize_name
from ..errors import CaseRefused, Conflict, Forbidden, InvalidRequest, NotFound, SelfApproval, StaleRevision
from ..opkit import Operation, Param, Setting
from ..service import valid_id
from . import lifecycle_scheme as scheme
from .lifecycle_state import NO_ACCESS, State, _join
from .setup import name_key

NAME = "lifecycle"
# Proposing belongs to a business owner or IT; approving to a reviewer or the risk owner, by tier; going live and
# sorting found items to IT. None of these reaches another system, and no sample sign-in holds any of them.
GRANTS: dict[str, frozenset[str]] = {
    "owner": frozenset({"agents.propose", "agents.tier", "agents.review"}),
    "technician": frozenset({"agents.propose", "agents.tier", "agents.review", "agents.golive", "agents.triage"}),
    "compliance": frozenset({"agents.tier"}),
    "reviewer": frozenset({"agents.approve"}),
    "risk": frozenset({"agents.approve"}),
}
SETTINGS: tuple[Setting, ...] = ()
REMIND = timedelta(days=14)          # an attestation is asked for this long before its date
LOOK_BACK = timedelta(days=31)       # a go-live is recorded within a month of the day it happened
FOUND_VARIANTS = ("new_product", "baseline_product", "unregistered_runtime")
AI_ANSWERS = {"ai": "AI", "not_ai": "Not AI", "not_sure": "Not sure yet"}


class Page(BaseModel):
    """A plain answer. Each field is named where it is built."""

    model_config = ConfigDict(extra="allow")


def _n(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else many or one + 's'}"


class Service(State):
    def __init__(self, workspace) -> None:
        self.ws = workspace
        self.inv = workspace.inv
        self.store = workspace.inv.store

    # -- shared --

    def _own(self, ctx: AuthContext, permission: str):
        """Open a workspace for a write of this package. A sample workspace is read-only whoever asks."""
        view, an = self.ws._open(ctx, permission)
        if view.tenant.synthetic:
            raise NotFound()
        return view, an

    def _listed(self, view, asset_id):
        agent = self.ws._agent(view, asset_id)
        if agent.lifecycle != "registered" or not agent.key:
            raise InvalidRequest("Only a system on your list can carry this record. Triage it first.")
        return agent

    def _append(self, ctx, kind: str, subject: str, payload: dict) -> None:
        self.store.append_event(ctx.tenant_id, kind, subject=subject, actor=ctx.principal, at=self.inv.clock(),
                                payload=payload)

    @staticmethod
    def _name(agent) -> str:
        return agent.display_name or agent.key or "A system with no name"

    def _me(self, view, an, principal: str):
        return self.record.linked_person(view, an, principal)

    def _owns(self, view, an, agent, principal: str) -> bool:
        person, owner = self._me(view, an, principal), an.accountable(agent)
        return person is not None and owner is not None and owner.person_id == person.id

    def _answers_for(self, ctx, view, an, agent) -> None:
        """A business owner writes on a system they are accountable for or proposed, and on no other."""
        if ctx.role != "owner" or self._owns(view, an, agent, ctx.principal):
            return
        intake = self._last(view, agent, "asset_proposed")
        if intake is None or intake.actor != ctx.principal:
            raise Forbidden()

    def _answers(self, given: dict[str, Any]) -> dict[str, str]:
        for key, allowed in scheme.ANSWERS.items():
            if given.get(key) not in allowed:
                label = next(q["label"] for q in scheme.QUESTIONS if q["key"] == key)
                raise InvalidRequest(f'Answer "{label}". If nobody knows, choose "Not sure".')
        return {key: given[key] for key in scheme.ANSWERS}

    def _moment(self, tenant_id: str) -> str:
        """Now, a hair later for every typed entry already held: two entries in one instant keep their order."""
        entries = len(self.store.events(tenant_id, "typed_entry"))
        return iso(self.inv.clock() + timedelta(microseconds=entries + 1))

    def _declare(self, ctx, view, key: str, name: str, *, lifecycle: str, what: str, asset_type: str = "agent",
                 purpose: str | None = None, runtimes: tuple = (), agent=None, approval: str | None = None) -> None:
        """Write what a person said about one system through the workspace's typed source, as every typed entry is."""
        kept = {} if agent is None else {
            "business_owner": agent.business_owner, "business_owner_ref": agent.business_owner_ref,
            "technical_owner": agent.technical_owner, "technical_owner_ref": agent.technical_owner_ref,
            "deputy": agent.deputy, "deputy_ref": agent.deputy_ref, "review_due": agent.review_due,
            "risk_class": agent.risk_class, "approval": agent.approval}
        if approval:
            kept["approval"] = approval
        rows = [{"kind": "agent_declared", "agent_key": key, "display_name": name, "purpose": purpose,
                 "asset_type": asset_type, "lifecycle": lifecycle, **{"risk_class": "unclassified", **kept}}]
        # A copy a source already sees running is tied to the entry by a person's explicit word, never by its name.
        rows += [{"kind": "deployment_mapped", "agent_key": key, "subject": {
            "type": n.native.type, "id": n.native.id, "generation": n.native.generation,
            "instance": n.native.instance, "environment": n.native.environment}} for n in runtimes]
        self.ws.ext("setup")._typed_run(ctx, view.tenant, rows, self._moment(view.tenant.id),
                                        {"what": what, "key": key, "name": name, "lifecycle": lifecycle})

    def _room(self, view) -> None:
        registered, cap = self.ws._registered(view), entitlements.limit(view.tenant.edition, "tracked_agents")
        if cap is not None and len(registered) >= cap:
            raise entitlements.exceeded(
                view.tenant.edition, "tracked_agents",
                f"This workspace tracks {_n(len(registered), 'system')} and the {view.tenant.edition} plan covers {cap}. "
                "Nothing was added.", already=len(registered))

    def _key_for(self, view, name: str, found=None) -> str:
        if any(normalize_name(self._name(a)) == normalize_name(name) or a.key == name_key(name)
               for a in self.ws._registered(view)):
            raise Conflict("Something with this name is already on your list. Open it, or choose another name.")
        return found.key if found is not None and found.key else name_key(name)

    def _after(self, ctx, key: str):
        view = self.inv.view(ctx)
        return view, next(a for a in view.agents() if a.key == key)

    # -- proposing a system (LIF-1) and its tier (LIF-2) --

    def tier_preview(self, ctx: AuthContext, **answers) -> Page:
        """What a set of answers comes to. It records nothing."""
        self.inv.view(ctx)
        given = {k: v for k, v in answers.items() if v}
        left = [q["label"] for q in scheme.QUESTIONS if q["key"] not in given]
        if left:
            return Page(tier=None, label="Not set", reason=f"Still to answer: {_join(left)}.", evidence=[],
                        approver=None, review=None, basis=scheme.SCHEME["title"])
        return Page(**scheme.tier_of(self._answers(given)))

    def proposal_form(self, ctx: AuthContext, from_id: str | None = None) -> Page:
        """What the intake form asks, who can be named as owner, and what a found item already says of itself."""
        view, an = self.ws._open(ctx)
        may = ctx.allows("agents.propose") and not view.tenant.synthetic
        item = self._item(view, from_id) if from_id is not None else None
        me = self._me(view, an, ctx.principal)
        return Page(
            can_propose=may, synthetic=view.tenant.synthetic,
            why_not=None if may else (
                "This is a sample workspace and it is read-only. In a workspace of your own, a business owner or the "
                "IT operator proposes a system here." if view.tenant.synthetic else
                f"The {ROLE_TITLES.get(ctx.role, 'This')} role does not propose a system. A business owner or the IT "
                "operator does."),
            questions=scheme.questions(), scheme=scheme.SCHEME, types=[{"value": k, "label": v} for k, v in scheme.TYPES.items()],
            people=[c.model_dump() for c in self.ws._choices(view, an)] if may else [],
            me=me.id if me is not None else None, can_add_person=may and ctx.allows("inventory.import"),
            triages=may and ctx.allows("agents.triage"),
            found=None if item is None else {k: item[k] for k in ("id", "type", "name", "says", "source", "vendor", "kind", "purpose")},
            says="Nothing starts, and no access is given, by proposing a system.")

    def propose(self, ctx: AuthContext, name: str, purpose: str, owner_id: str, business_unit: str | None = None,
                vendor: str | None = None, model: str | None = None, version: str | None = None,
                data_touched: str | None = None, decisions: str | None = None, go_live: str | None = None,
                type: str = "agent", from_id: str | None = None, is_ai: str | None = None, **answers) -> Page:
        view, an = self._own(ctx, "agents.propose")
        text = self.ws.typed_text
        said = {"name": text(name, "name", 120), "purpose": text(purpose, "purpose", 300),
                "business_unit": text(business_unit, "business_unit", 80), "vendor": text(vendor, "vendor", 120),
                "model": text(model, "model", 120), "version": text(version, "version", 40, required=False),
                "data_touched": text(data_touched, "data_touched", 300), "decisions": text(decisions, "decisions", 300),
                "go_live": self.ws.future_date(go_live, "go_live")}
        if type not in scheme.TYPES:
            raise InvalidRequest("type must be agent, automation or tool.")
        given = self._answers(answers)
        owner = self.ws.person_on_roster(view, an, owner_id)
        item = None
        if from_id is not None:
            self.inv.require(ctx, "agents.triage")
            item = self._open_item(view, from_id)
            if is_ai not in ("ai", "not_sure"):
                raise InvalidRequest("Say whether it is AI: ai or not_sure. Something that is not AI is triaged as not AI.")
        self._room(view)
        found = item["agent"] if item else None
        key = self._key_for(view, said["name"], found)
        self._declare(ctx, view, key, said["name"], lifecycle="proposed", what="proposal", asset_type=type,
                      purpose=said["purpose"], runtimes=self._runtimes(view, found))
        worked = scheme.tier_of(given)
        self._append(ctx, "asset_proposed", key, {**{k: v for k, v in said.items() if v}, "type": type,
                                                  "owner_ref": owner.person_id, "from": item["id"] if item else None})
        self._append(ctx, "asset_tiered", key, {"answers": given, "tier": worked["tier"], "reason": worked["reason"],
                                                "scheme": scheme.SCHEME["id"]})
        # The existing record of a proposed owner: they answer it for themselves, as for any other system.
        self._append(ctx, "owner_assigned", key, {"person_id": owner.person_id, "role": "business"})
        if item:
            self._settle(ctx, item, "add", is_ai, None, key)
            self._answer_ai(ctx, key, is_ai, "Answered when it was added from what a source found.")
        view, agent = self._after(ctx, key)
        return Page(status="recorded", asset={"id": agent.id, "name": said["name"]}, stage="Proposed",
                    tier=worked, console=f"/#/asset/{agent.id}",
                    says=f"{said['name']} is on your list as Proposed. {worked['reason']} {owner.display_name} is asked to "
                         "accept it. Nothing was sent.")

    def tier_set(self, ctx: AuthContext, asset_id: str, **answers) -> Page:
        view, an = self._own(ctx, "agents.tier")
        agent = self._listed(view, asset_id)
        self._answers_for(ctx, view, an, agent)
        given = self._answers(answers)
        worked, before = scheme.tier_of(given), self.tier_of(view, agent)
        if before is not None and before["answers"] == given:
            raise Conflict("Those are the answers already recorded. Nothing was changed.")
        self._append(ctx, "asset_tiered", agent.key, {"answers": given, "tier": worked["tier"],
                                                      "reason": worked["reason"], "scheme": scheme.SCHEME["id"]})
        return self._done(ctx, asset_id, f"The tier is {worked['label'].lower()}. {worked['reason']}")

    # -- the owner's part: a deputy and the evidence --

    def deputy_name(self, ctx: AuthContext, asset_id: str, person_id: str) -> Page:
        """The accountable owner names who stands in for them. The deputy still answers for themselves."""
        view, an = self._own(ctx, "agents.review")
        agent = self._listed(view, asset_id)
        if ctx.role == "owner" and not self._owns(view, an, agent, ctx.principal):
            raise Forbidden()
        owner = an.accountable(agent)
        if owner is None:
            raise CaseRefused("owner_required", "Nobody has accepted this system yet. Its owner names the deputy.")
        person = self.ws.person_on_roster(view, an, person_id)
        if person.id == owner.person_id:
            raise InvalidRequest("The accountable owner cannot also be the deputy. Choose someone else.")
        self._append(ctx, "owner_assigned", agent.key, {"person_id": person.person_id, "role": "backup"})
        return self._done(ctx, asset_id, f"{person.display_name} is asked to be the deputy. Nothing was sent.")

    def evidence_add(self, ctx: AuthContext, asset_id: str, item: str, reference: str, note: str | None = None) -> Page:
        """Say where one piece of evidence is kept. No document is taken in, opened or checked."""
        view, an = self._own(ctx, "agents.propose")
        agent = self._listed(view, asset_id)
        self._answers_for(ctx, view, an, agent)
        if item not in scheme.EVIDENCE:
            raise InvalidRequest("item is not a piece of evidence this record keeps.")
        payload = {"item": item, "reference": self.ws.typed_text(reference, "where_it_is_kept", 300)}
        said, version = self.ws.typed_text(note, "note", 300, required=False), self.version_of(view, agent)["version"]
        payload.update({k: v for k, v in (("note", said), ("version", version)) if v})
        self._append(ctx, "asset_evidence_added", agent.key, payload)
        return self._done(ctx, asset_id, f"{scheme.EVIDENCE[item][0]}: where it is kept is recorded. Nobody opened or checked it.")

    # -- the approver's decision (LIF-4) --

    def blocks(self, view, an, agent, st: dict) -> list[dict]:
        """What stands between a system and an approval, each with who can settle it."""
        out = []
        if an.accountable(agent) is None:
            out.append({"key": "owner", "says": "No owner has accepted it", "who": "The proposed owner"})
        if st["tier"] is None:
            out.append({"key": "tier", "says": "Its tier is not set", "who": "Its owner, IT or the compliance officer"})
        if not st["rules"]["settled"]:
            out.append({"key": "rules", "says": "A rule-set decision is still open", "who": "The compliance officer"})
        missing = self.evidence_of(view, an, agent, st["tier"])["missing"]
        if missing:
            out.append({"key": "evidence", "says": f"Not attached: {_join(missing)}", "who": "Its owner"})
        return out

    def _party(self, view, an, agent, principal: str) -> str | None:
        """Why this sign-in may not decide on this system: they proposed it, or they answer for it."""
        intake = self._last(view, agent, "asset_proposed")
        if intake is not None and intake.actor == principal:
            return "You proposed this system. Somebody else decides on it."
        me = self._me(view, an, principal)
        if me is None:
            return None
        if intake is not None and (them := self._me(view, an, intake.actor)) is not None and them.id == me.id:
            return "You proposed this system. Somebody else decides on it."
        owner = next(s for s in an.owner_slots(agent) if s.role == "business")
        asked = self.ws._assignments(an).get(agent.key)
        if owner.person_id == me.id or (asked is not None and asked.state == "awaiting_acceptance" and asked.owner.id == me.id):
            return "You are the owner of this system. Somebody else decides on it."
        return None

    def decide(self, ctx: AuthContext, asset_id: str, decision: str, seen: int, version: str | None = None,
               conditions: str | None = None, expires_on: str | None = None, kept_in: str | None = None,
               note: str | None = None) -> Page:
        view, an = self._own(ctx, "agents.approve")
        agent = self._listed(view, asset_id)
        party = self._party(view, an, agent, ctx.principal)
        if party:
            raise SelfApproval(party)
        if decision not in ("approve", "refuse", "more"):
            raise InvalidRequest("decision must be approve, refuse or more.")
        st, text = self.standing(ctx, view, an, agent), self.ws.typed_text
        if st["stage"] in ("out_of_service", "retired", "disposed"):
            raise Conflict(f"{self._name(agent)} is {st['label'].lower()}. There is nothing to approve.")
        tier = st["tier"]
        if tier is not None and ctx.role not in scheme.APPROVERS[tier["tier"]]:
            raise Forbidden(f"A {tier['tier']} tier is decided by the risk owner.")
        if seen != self.revision(view, an, agent):
            raise StaleRevision("Something was recorded on this system after you opened it. Read it again, then decide.")
        payload: dict[str, Any] = {"decision": decision}
        if decision != "approve":
            payload["note"] = text(note, "reason", 300)
        else:
            stop = self.blocks(view, an, agent, st)
            if stop:
                raise CaseRefused("not_ready", "It cannot be approved yet. " + " ".join(f"{b['says']}." for b in stop))
            wanted, now = text(version, "version", 40), self.version_of(view, agent)
            if now["every"] and now["every"] != [wanted]:
                raise StaleRevision(f"The version on record is {now['version']}, not {wanted}. An approval names the version "
                                    "that will run.")
            payload.update(version=wanted, tier=tier["tier"], expires_on=self.ws.future_date(expires_on, "expires_on"),
                           kept_in=text(kept_in, "kept_in", 300), access=sorted(self.reaches(an, agent)))
            for key, value in (("conditions", conditions), ("note", note)):
                if kept := text(value, key, 300, required=False):
                    payload[key] = kept
        self._append(ctx, "approval_decided", agent.key, payload)
        who = self.base.who(view.tenant.id, ctx.principal)
        return self._done(ctx, asset_id, {
            "approve": f"Version {payload.get('version')} is approved by {who} until {payload.get('expires_on')}. {NO_ACCESS}",
            "refuse": f"Refused by {who}. The reason is on the record.",
            "more": f"{who} asked for more. The owner sees the question on their workbench."}[decision])

    # -- going live --

    def go_live(self, ctx: AuthContext, asset_id: str, on: str) -> Page:
        """IT records that an approved system was put to use. Nothing is started here: it already was, or will be."""
        view, an = self._own(ctx, "agents.golive")
        agent = self._listed(view, asset_id)
        st = self.standing(ctx, view, an, agent)
        if st["running"]:
            raise Conflict(f"{self._name(agent)} is already in service.")
        if st["stage"] != "approved":
            why = " ".join(f"{w}." for w in st["approval"]["why"]) or "No approval is on record."
            raise CaseRefused("approval_required", f"Go-live needs an approval of this version that stands. {why}")
        if an.accountable(agent) is None:
            raise CaseRefused("owner_required", "Nobody on the current staff list answers for it. Name an owner first.")
        today = self.inv.clock().date()
        try:
            day = date.fromisoformat(on) if isinstance(on, str) and len(on) == 10 else None
        except ValueError:
            day = None
        if day is None or not today - LOOK_BACK <= day <= today:
            raise InvalidRequest("on must be the day it went live (YYYY-MM-DD), today or in the last 31 days.")
        if day.isoformat() < st["approval"]["at"][:10]:
            raise InvalidRequest("It was approved after that day. Give the day it went live under this approval.")
        due = scheme.next_review(st["tier"]["tier"], day)
        self._declare(ctx, view, agent.key, self._name(agent), lifecycle="active", what="go_live",
                      asset_type=agent.asset_type, purpose=agent.purpose, agent=agent)
        self._append(ctx, "asset_went_live", agent.key, {"on": day.isoformat(), "version": st["approval"]["version"],
                                                         "tier": st["tier"]["tier"], "next_review": due})
        return self._done(ctx, asset_id, f"{self._name(agent)} is in service. Its next review is on {due}, "
                                         f"{scheme.REVIEW_SAYS[st['tier']['tier']]} for a {st['tier']['tier']} tier.")

    # -- the review (LIF-6) --

    def within_tier(self, view, agent, when: str) -> None:
        """A review date somebody chooses is never later than the tier's own."""
        tier = self.tier_of(view, agent)
        if tier is None:
            return
        last = scheme.next_review(tier["tier"], self.inv.clock().date())
        if when > last:
            raise InvalidRequest(f"A {tier['tier']} tier is reviewed {scheme.REVIEW_SAYS[tier['tier']]}. Choose {last} or "
                                 "an earlier date.")

    def review(self, ctx: AuthContext, asset_id: str, confirms: list, note: str | None = None,
               next_review: str | None = None) -> Page:
        """The owner's attestation under their own sign-in, or IT's entry of what the owner told them."""
        view, an = self._own(ctx, "agents.review")
        agent = self._listed(view, asset_id)
        owner = an.accountable(agent)
        if ctx.role == "owner" and not self._owns(view, an, agent, ctx.principal):
            raise Forbidden()
        if owner is None:
            raise CaseRefused("owner_required", "Nobody on the current staff list answers for it. Name an owner first.")
        st = self.standing(ctx, view, an, agent)
        if not st["running"] or st["stage"] in ("out_of_service", "retired", "disposed"):
            raise Conflict("Only a system in service is reviewed.")
        wanted = [key for key, _ in scheme.CONFIRMS]
        if not isinstance(confirms, list) or sorted(confirms) != sorted(wanted):
            raise InvalidRequest("Confirm each line. Where one is not right, correct the record first, or ask for the "
                                 "system to be taken out of service.")
        own = ctx.role == "owner"
        said = self.ws.typed_text(note, "note", 300, required=not own)
        tier = st["tier"]
        if next_review is not None:
            due = self.ws.future_date(next_review, "next_review")
            self.within_tier(view, agent, due)
        elif tier is None:
            raise InvalidRequest("Its tier is not set, so no date follows from it. Give the next review date, or set the "
                                 "tier first.")
        else:
            due = scheme.next_review(tier["tier"], self.inv.clock().date())
        self._append(ctx, "asset_kept", agent.key, {
            "next_review": due, "confirms": wanted, **({"note": said} if said else {}),
            **({"own": True, "name": owner.name} if own else {"for": owner.name})})
        who = self.base.who(view.tenant.id, ctx.principal)
        says = (f"Attested by {owner.name} under their own sign-in." if own else f"Entered by {who} for {owner.name}, not verified.")
        if st["approval"]["state"] == "out_of_date":
            says += " Its approval is still out of date and waits for an approver."
        return self._done(ctx, asset_id, f"{says} Next review {due}.")

    # -- what a source found (LIF-5, W2) --

    @staticmethod
    def _runtimes(view, found) -> tuple:
        """The running copies to tie to a new entry. One a source already ties to a key needs no word of ours."""
        if found is None or found.key:
            return ()
        return tuple(view.p.nodes[d.runtime_id] for d in view.deployments_of(found)[0])

    def _items(self, view) -> list[dict]:
        out = []
        for agent in view.agents():
            if agent.lifecycle == "registered":
                continue
            found = self._found(view, agent)
            name = agent.display_name or agent.key or "Something with no name"
            out.append({"id": agent.id, "type": "asset", "name": name, "agent": agent, "source": _join(found["sources"]),
                        "since": found["at"], "vendor": None, "kind": "agent", "purpose": None,
                        "says": f"{name}, {_n(found['places'], 'running copy', 'running copies')}",
                        "console": f"/#/asset/{agent.id}"})
        for product in self.ws._visible_products(view):
            if not product.ai_capable or product.approval != "unreviewed":
                continue
            devices = max(sum(1 for i in product.installations if i.active and view.node_visible(i.device_id)),
                          sum(a.device_count for a in product.aggregates))
            if not devices:
                continue
            vendor = next((p for i in (*product.installations, *product.aggregates) if (p := getattr(i, "publisher", None))), None)
            out.append({"id": product.id, "type": "product", "name": product.name, "agent": None, "vendor": vendor,
                        "source": _join(sorted({view.scope_cfg[k].label or k for k in product.scope_keys})),
                        "since": product.first_seen_at, "kind": "tool", "purpose": None,
                        "says": f"{product.name}, {_n(devices, 'device')}", "console": f"/#/product/{product.id}"})
        return out

    def _item(self, view, item_id) -> dict:
        found = next((i for i in self._items(view) if i["id"] == item_id), None) if isinstance(item_id, str) else None
        if found is None:
            raise NotFound()
        return found

    def _open_item(self, view, item_id) -> dict:
        item = self._item(view, item_id)
        if item["id"] in self._triaged(view):
            raise Conflict("An outcome is already recorded for this item. Nothing was changed.")
        return item

    def _outcome(self, view, event) -> dict:
        p = event.payload
        target = next((a for a in view.agents() if a.key and a.key == p.get("key")), None)
        says = scheme.OUTCOMES[p["outcome"]][1]
        if target is not None and p["outcome"] in ("duplicate", "add"):
            says = f"Duplicate of {self._name(target)}" if p["outcome"] == "duplicate" else f"Added as {self._name(target)}"
        return {"outcome": p["outcome"], "says": says, "ai": AI_ANSWERS[p["is_ai"]], "reason": p.get("reason"),
                "asset": {"id": target.id, "name": self._name(target)} if target else None, **self._entered(view, event)}

    def _settle(self, ctx, item: dict, outcome: str, is_ai: str, reason: str | None, key: str | None) -> None:
        self._append(ctx, "asset_triaged", item["id"], {
            "outcome": outcome, "is_ai": is_ai, "type": item["type"], "name": item["name"],
            **{k: v for k, v in (("reason", reason), ("key", key)) if v}})

    def _answer_ai(self, ctx, subject: str, answer: str, reason: str) -> None:
        self._append(ctx, "ai_decision", subject, {"answer": answer, "reason": reason})

    def triage_list(self, ctx: AuthContext) -> Page:
        view, _ = self.ws._open(ctx)
        done = self._triaged(view)
        rows = [{k: item[k] for k in ("id", "type", "name", "says", "source", "since", "console")}
                | {"outcome": self._outcome(view, done[item["id"]]) if item["id"] in done else None}
                for item in self._items(view)]
        rows.sort(key=lambda r: (r["outcome"] is not None, r["name"].casefold(), r["id"]))
        waiting = sum(r["outcome"] is None for r in rows)
        may = ctx.allows("agents.triage") and not view.tenant.synthetic
        return Page(
            items=rows, waiting=waiting, can_triage=may,
            why_not=None if may else ("This is a sample workspace and it is read-only. In a workspace of your own, the IT "
                                      "operator gives each found item an outcome." if view.tenant.synthetic else
                                      "The IT operator gives each found item an outcome."),
            outcomes=[{"value": k, "label": label} for k, (label, _) in scheme.OUTCOMES.items()],
            targets=[{"id": a.id, "name": self._name(a)} for a in
                     sorted(self.ws._registered(view), key=lambda a: self._name(a).casefold())] if may else [],
            says=f"{_n(waiting, 'found item')} {'waits' if waiting == 1 else 'wait'} for an outcome." if waiting else
                 "Every found item has an outcome." if rows else "No source has found anything that is not on the list.")

    def triage(self, ctx: AuthContext, item_id: str, outcome: str, reason: str, is_ai: str | None = None,
               target_id: str | None = None) -> Page:
        """One step for one found item. Adding it goes through the intake form, which records the same outcome."""
        view, an = self._own(ctx, "agents.triage")
        item = self._open_item(view, item_id)
        if outcome not in ("not_ai", "duplicate", "not_allowed"):
            raise InvalidRequest("outcome must be not_ai, duplicate or not_allowed. To add it, propose it from this item.")
        why = self.ws.typed_text(reason, "reason", 300)
        if outcome == "not_ai":
            is_ai = "not_ai"
        elif is_ai not in AI_ANSWERS:
            raise InvalidRequest("Say whether it is AI: ai, not_ai or not_sure.")
        agent, key, says = item["agent"], None, ""
        console = item["console"]
        if outcome == "not_ai":
            says = f"{item['name']} is recorded as not AI."
        elif outcome == "duplicate":
            target = self._listed(view, target_id)
            key, console = target.key, f"/#/asset/{target.id}"
            says = (f"{item['name']} is recorded as a duplicate of {self._name(target)}. The two records stay apart: "
                    "nothing a source reported was joined.")
            if target.key not in self.ws.ext("setup")._decisions(view.tenant.id):
                self._answer_ai(ctx, target.key, is_ai, why)
        else:
            # The out-of-service case needs a record to stand on: the entry says in so many words it is not allowed.
            self._room(view)
            key = self._key_for(view, item["name"], agent)
            self._declare(ctx, view, key, item["name"], lifecycle="active", what="not_allowed", approval="prohibited",
                          asset_type=item["kind"], runtimes=self._runtimes(view, agent))
            self._answer_ai(ctx, key, is_ai, why)
        if agent is not None and outcome != "not_allowed":
            self._answer_ai(ctx, agent.key or agent.id, is_ai, why)
        self._settle(ctx, item, outcome, is_ai, why, key)
        made = None
        if outcome == "not_allowed":
            _, made = self._after(ctx, key)
            console = f"/#/quarantine/new/{made.id}"
            says = (f"{item['name']} is recorded as not allowed. The security lead is asked to take it out of service. "
                    "Nothing has been stopped yet.")
        return Page(status="recorded", outcome=outcome, says=says, console=console,
                    asset={"id": made.id, "name": item["name"]} if made else None)

    def triaged(self, an, findings: list) -> list:
        """An open item about something found closes once somebody gave it an outcome, whoever then acts on it."""
        done = self._triaged(an.v)
        if not done:
            return findings
        return [f for f in findings if not (f.rule == "unreviewed_ai" and f.variant in FOUND_VARIANTS and f.subject.id in done)]

    # -- who is next --

    def _member_for(self, view, person_id: str | None) -> str | None:
        person = next((p for p in view.p.people.values() if p.id == person_id), None) if person_id else None
        if person is None or view.tenant.synthetic:
            return None
        members = self.store.members(view.tenant.id)
        return next((m for m, ref in self.record._links(view).items() if ref == person.person_id and m in members), None)

    def steps(self, ctx, view, an, agent) -> list[dict]:
        """What is waiting on this system, each for one person or one role, and the control that settles it."""
        out: list[dict] = []
        name, st = self._name(agent), self.standing(ctx, view, an, agent)

        def ask(key: str, says: str, why: str, *, role: str | None = None, person=None, at: str | None = None,
                due: str | None = None, since: str | None = None, consequence: str = "medium", href: str | None = None,
                action: str = "Open", queue: bool = True) -> None:
            member = self._member_for(view, person.id) if person is not None else None
            if person is not None and member is None:
                # Nobody signs in as them, so IT enters what they say, and the record tells the two apart.
                why, role = f"{why} {person.name} has no sign-in here, so IT enters their answer for them.", "technician"
                at = {"lc-accept": "assignment", "lc-deputy": "backup-assignment"}.get(at, at)      # today's own forms
            out.append({"key": key, "ask": says, "why": why, "role": role if member is None else None,
                        "person": {"id": person.id, "name": person.name, "member": member} if person is not None else None,
                        "at": at, "due": due, "since": since, "consequence": consequence, "action": action,
                        "href": href or f"/asset/{agent.id}", "queue": queue})

        if st["stage"] == "found":
            if agent.id not in self._triaged(view):
                ask("triage", f"Decide what {name} is", f"{_join(st['found']['sources']) or 'A source'} found it. It is on no list.",
                    role="technician", at="lc-triage", since=st["since"], action="Triage it")
            return out
        if st["stage"] in ("out_of_service", "retired", "disposed"):
            return out
        stopped = next((e for e in self._triaged(view).values()
                        if e.payload["outcome"] == "not_allowed" and e.payload.get("key") == agent.key), None)
        if stopped is not None:
            if not any(c.state in ("draft", "open") for c in self.record.cases_of(view, an, agent)["quarantine"]):
                holder = "security" if "security" in self.store.members(view.tenant.id).values() else "technician"
                ask("not_allowed", f"Take {name} out of service", f"{self._who(view, stopped)} recorded it as not allowed: "
                    f"{stopped.payload['reason']}", role=holder, since=iso(stopped.at), consequence="high",
                    href=f"/quarantine/new/{agent.id}", action="Open the case")
            return out
        intake = self._last(view, agent, "asset_proposed")
        planned = intake.payload.get("go_live") if intake is not None and not st["running"] else None
        people = {c.id: c for c in self.ws._choices(view, an)}
        owner = an.accountable(agent)
        holder = people.get(owner.person_id) if owner is not None else None
        approval, evidence = st["approval"], self.evidence_of(view, an, agent, st["tier"])
        refused = approval["state"] == "none" and approval["last"] and approval["last"]["decision"] == "refuse"
        reapprove = st["running"] and approval["state"] == "out_of_date"
        if (intake is not None and not st["running"] and not refused and approval["state"] != "approved") or reapprove:
            asked = self.ws._assignments(an).get(agent.key)
            if owner is None:
                if asked is not None and asked.state == "awaiting_acceptance":
                    ask("accept", f"Will you be accountable for {name}?", "You were named as its owner when it was proposed.",
                        person=people.get(asked.owner.id), at="lc-accept", since=asked.assigned_at, due=planned, action="Answer")
                else:
                    ask("owner", f"Name another owner for {name}", "The person asked did not accept, or has left.",
                        role="technician", at="assignment", action="Name an owner")
            if st["tier"] is None:
                ask("tier", f"Set the tier of {name}", "The approver decides by tier, and it says which evidence is needed.",
                    role="technician", at="lc-tier", action="Answer the questions")
            if not st["rules"]["settled"]:
                # One already sent to counsel waits on counsel, whose row the rule sets themselves make.
                ask("rules", f"Decide which rule sets reach {name}", "Every active rule set needs a decision before approval.",
                    role="compliance", queue=st["rules"]["not_assessed"] > 0, action="Assess it",
                    href="/obligations?show=not_assessed&at=assess-form")
            if holder is not None and evidence["missing"]:
                ask("evidence", f"Attach {_n(len(evidence['missing']), 'piece')} of evidence for {name}",
                    f"Still to attach by reference: {_join(evidence['missing'])}.", person=holder, at="lc-evidence", due=planned,
                    action="Attach it")
            elif holder is not None and approval["asked"]:
                ask("more", f"Answer the approver's question about {name}", approval["asked"]["note"], person=holder,
                    at="lc-evidence", since=approval["asked"]["at"], due=planned, action="Answer it")
            if not self.blocks(view, an, agent, st) and not approval["asked"]:
                role = "risk" if st["tier"]["tier"] == "high" else "reviewer"
                ask("approve", f"Approve {name} again" if reapprove else f"Approve or refuse {name}",
                    f"{'. '.join(approval['why'])}." if reapprove else st["tier"]["reason"], role=role, at="lc-approve",
                    since=approval["since"] if reapprove else None, consequence="high" if reapprove else "medium",
                    due=planned, action="Decide")
        if intake is not None and holder is not None and not st["running"] and not refused:
            slots = {s.role: s for s in an.owner_slots(agent)}
            backup = self.ws._assignments(an, "backup").get(agent.key)
            if not slots["backup"].name and (backup is None or backup.state != "awaiting_acceptance"):
                ask("deputy", f"Name a deputy for {name}", "Somebody who can answer for it when you cannot.", person=holder,
                    at="lc-deputy", consequence="low", due=planned, action="Name a deputy")
        if st["stage"] == "approved" and not st["running"]:
            ask("golive", f"Record the go-live of {name}", "It is approved. Record the day it is put to use.", role="technician",
                at="lc-golive", due=planned, since=approval["at"],
                action="Record go-live")
        due = st["review"]["next"]
        if st["running"] and holder is not None and due and date.fromisoformat(due) <= view.now.date() + REMIND:
            ask("review", f"Attest {name}", "Confirm its purpose, owner, deputy and access, and that it is still needed.",
                person=holder, at="lc-review", due=due, since=due if st["review"]["come"] else None,
                consequence="high" if st["review"]["overdue"] else "medium", action="Attest")
        return out

    def queue(self, ctx: AuthContext) -> list[dict]:
        """Every step waiting in this workspace, for the workbench. A sample has recorded none."""
        view, an = self.ws._open(ctx)
        if view.tenant.synthetic:
            return []
        rows = []
        for agent in view.agents():
            for step in self.steps(ctx, view, an, agent):
                if step["queue"]:
                    rows.append({**step, "asset": {"id": agent.id, "name": self._name(agent)}})
        return rows

    def waiting_items(self, ctx: AuthContext) -> dict[str, dict]:
        """Found items with no outcome yet, by identifier, for the rows the workbench already draws about them."""
        view = self.inv.view(ctx)
        if view.tenant.synthetic:
            return {}
        done = self._triaged(view)
        return {i["id"]: i for i in self._items(view) if i["id"] not in done}

    # -- the reads --

    @staticmethod
    def _slots(st: dict) -> dict:
        """The three shapes other parts are given: stage, tier and approval record."""
        a, tier = st["approval"], st["tier"]
        return {
            "stage": {"stage": st["stage"], "label": st["label"], "since": st["since"], "basis": st["basis"],
                      "stages": [{"key": s["key"], "label": s["label"], "reached_at": s["reached_at"]} for s in st["stages"]]},
            "tier": {"tier": tier["tier"], "reason": tier["reason"], "basis": tier["basis"]} if tier else None,
            "approval": {k: a[k] for k in ("state", "approver", "at", "version", "expiry", "kept_in")}}

    def lifecycle_list(self, ctx: AuthContext) -> Page:
        """Stage, tier and approval of every system, in one read."""
        view, an = self.ws._open(ctx)
        return Page(as_of=iso(view.now), systems=[
            {"id": agent.id, "name": self._name(agent), **self._slots(self.standing(ctx, view, an, agent))}
            for agent in view.agents()])

    def lifecycle_get(self, ctx: AuthContext, asset_id: str) -> Page:
        view, an = self.ws._open(ctx)
        agent = self.ws._agent(view, asset_id)
        st = self.standing(ctx, view, an, agent)
        write = not view.tenant.synthetic and agent.lifecycle == "registered" and bool(agent.key)
        me = self._me(view, an, ctx.principal)
        intake = self._last(view, agent, "asset_proposed")
        mine = ctx.role != "owner" or self._owns(view, an, agent, ctx.principal) \
            or (intake is not None and intake.actor == ctx.principal)
        owns = ctx.role != "owner" or self._owns(view, an, agent, ctx.principal)
        steps = self.steps(ctx, view, an, agent) if not view.tenant.synthetic else []
        waits = {s["key"] for s in steps}
        ended = st["stage"] in ("out_of_service", "retired", "disposed")
        party = self._party(view, an, agent, ctx.principal) if write and ctx.allows("agents.approve") else None
        tier, asked = st["tier"], self.ws._assignments(an).get(agent.key) if agent.key else None
        deciding = write and ctx.allows("agents.approve") and not ended and (intake is not None or st["approval"]["basis"] == "decided")
        right_role = tier is None or ctx.role in scheme.APPROVERS[tier["tier"]]
        done = self._triaged(view).get(agent.id)
        can = {
            # An answer IT enters for somebody else has its form on the record already, under "Ownership".
            "accept": "accept" in waits and me is not None and asked is not None and asked.owner.id == me.id
                      and ctx.allows("ownership.answer"),
            "deputy": write and ctx.role == "owner" and owns and "deputy" in waits and ctx.allows("agents.review"),
            "tier": write and mine and not ended and ctx.allows("agents.tier"),
            "evidence": write and mine and not ended and tier is not None and ctx.allows("agents.propose"),
            "approve": deciding and party is None and right_role,
            "golive": write and "golive" in waits and ctx.allows("agents.golive"),
            "review": write and owns and st["running"] and not ended and an.accountable(agent) is not None
                      and ctx.allows("agents.review") and (ctx.role == "owner" or tier is not None),
            "triage": st["stage"] == "found" and done is None and ctx.allows("agents.triage") and not view.tenant.synthetic}
        why = party if deciding and party else None if not deciding or right_role else "The risk owner decides on a high tier."
        fields = ("purpose", "business_unit", "vendor", "model", "version", "data_touched", "decisions", "go_live")
        slots = {s.role: s for s in an.owner_slots(agent)}
        return Page(
            asset={"id": agent.id, "name": self._name(agent)}, as_of=iso(view.now), synthetic=view.tenant.synthetic,
            **self._slots(st), line=st["stages"], says=st["says"], found=st["found"],
            tier_detail=tier, source_tier=({"tier": agent.risk_class, "says": f"The systems list says {agent.risk_class}. "
                                            "That is the source's word, not this scheme's tier."}
                                           if agent.risk_class in scheme.TIERS else None),
            approval_detail=st["approval"], review=st["review"], rules={"settled": st["rules"]["settled"], "says": st["rules"]["says"]},
            intake=None if intake is None else {**{f: intake.payload.get(f) for f in fields}, **self._entered(view, intake)},
            owner={"name": slots["business"].name, "accepted": an.accountable(agent) is not None,
                   "asked": asked.owner.name if asked is not None and asked.state == "awaiting_acceptance" else None},
            deputy=slots["backup"].name, evidence=self.evidence_of(view, an, agent, tier), version=self.version_of(view, agent),
            blocks=self.blocks(view, an, agent, st) if intake is not None or st["approval"]["state"] == "out_of_date" else [],
            steps=[{k: s[k] for k in ("key", "ask", "why", "at", "due", "href", "action")}
                   | {"who": s["person"]["name"] if s["role"] is None else f"{ROLE_TITLES[s['role']]} role",
                      "mine": (s["person"]["member"] == ctx.principal if s["role"] is None else s["role"] == ctx.role)}
                   for s in steps],
            can=can, why_not=why, revision=self.revision(view, an, agent),
            outcome=self._outcome(view, done) if done is not None else None,
            people=[c.model_dump() for c in self.ws._choices(view, an)] if can["deputy"] else [],
            questions=scheme.questions() if can["tier"] else [], confirms=[
                {"key": k, "label": f"{slots['business'].name} is still the right owner" if k == "owner" and ctx.role != "owner"
                 else "No deputy is named, and that is still right" if k == "deputy" and not slots["backup"].name else v}
                for k, v in scheme.CONFIRMS],
            evidence_choices=[{"value": k, "label": v[0]} for k, v in scheme.EVIDENCE.items()] if can["evidence"] else [],
            expiry_hint=scheme.next_review(tier["tier"], view.now.date()) if tier else None,
            scheme=scheme.SCHEME, no_access=NO_ACCESS)

    def _done(self, ctx, asset_id: str, says: str) -> Page:
        page = self.lifecycle_get(ctx, asset_id)
        return Page(status="recorded", message=says, **page.model_dump())

    # -- what the inventory shows --

    def cells(self, ctx, view, an, agent) -> dict:
        """Stage, tier, approval and next review of one inventory row, from the same place the record reads."""
        st = self.standing(ctx, view, an, agent)
        a = st["approval"]
        out: dict[str, Any] = {
            "stage": {"stage": st["stage"], "says": st["label"], "since": st["since"], "line": f"{st['label']}. {st['says']}",
                      "rail": [s["state"] for s in st["stages"]], "marks": [s["mark"] for s in st["stages"]], "disagrees": st["disagrees"]},
            "approval": {"state": a["state"], "says": {"approved": "Approved", "out_of_date": "Approval out of date",
                                                       "claimed": "Approval claimed, no record"}.get(a["state"], "No approval on record"),
                         "approver": a["approver"], "at": a["at"][:10] if a["at"] else None, "version": a["version"],
                         "detail": a["says"]},
            "tier": None, "outcome": None}
        if st["tier"]:
            out["tier"] = {"tier": st["tier"]["tier"], "says": st["tier"]["label"], "basis": st["tier"]["basis"],
                           "reason": st["tier"]["reason"]}
        done = self._triaged(view).get(agent.id)
        if done is not None and agent.lifecycle != "registered":
            out["outcome"] = self._outcome(view, done)["says"]
        return out


def _call(method: str):
    return lambda service, ctx, **a: getattr(service.workspace.ext(NAME), method)(ctx, **a)


_ONLY_HERE = " Recorded in this workspace's own log. Nothing is sent and no other system is changed."
_ASSET = Param("asset_id", "The system, from agents_list.", required=True, in_path=True, max_length=64)
_TIERING = tuple(Param(q["key"], f"{q['asks']} One of: {', '.join(o[0] for o in q['options'])}.", max_length=20)
                 for q in scheme.QUESTIONS)

OPERATIONS: tuple[Operation, ...] = (
    Operation(name="lifecycle_get", path="/v1/assets/{asset_id}/lifecycle", permission="inventory.read",
              title="Show where one system stands in the lifecycle",
              description="Eight stages with when each was reached and on whose word, the tier with its reason, the "
                          "approval, the next review, the evidence by reference and who is next.",
              call=_call("lifecycle_get"), params=(_ASSET,)),
    Operation(name="lifecycle_list", path="/v1/lifecycle", permission="inventory.read",
              title="Show the stage, tier and approval of every system",
              description="The same three answers lifecycle_get gives, for every system in one read.",
              call=_call("lifecycle_list")),
    Operation(name="proposal_form", path="/v1/proposals/form", permission="inventory.read",
              title="Show what the intake form asks",
              description="The tiering questions of the example scheme, who can be named as owner and, for a found "
                          "item, what its source says of it.",
              call=_call("proposal_form"),
              params=(Param("from_id", "A found item, from triage_list.", max_length=64),)),
    Operation(name="tier_preview", path="/v1/proposals/tier", permission="inventory.read",
              title="Work out a risk tier from a set of answers",
              description="The tier, its reason in one sentence, the evidence it requires and who approves, under the "
                          "example scheme. Records nothing.",
              call=_call("tier_preview"), params=_TIERING),
    Operation(name="agent_propose", path="/v1/proposals", permission="agents.propose", method="POST",
              title="Propose a system",
              description="Put a new system on the list as Proposed, with its intake, its tier and the person asked to "
                          "own it." + _ONLY_HERE,
              call=_call("propose"),
              params=(Param("name", "What it is called.", required=True, max_length=120),
                      Param("purpose", "What it is for.", required=True, max_length=300),
                      Param("owner_id", "The person asked to own it, from owners_list.", required=True, max_length=64),
                      Param("business_unit", "The business unit it works for.", required=True, max_length=80),
                      Param("vendor", "Who makes it.", required=True, max_length=120),
                      Param("model", "The model it uses.", required=True, max_length=120),
                      Param("version", "The version proposed, if it has one.", max_length=40),
                      Param("data_touched", "What data it touches.", required=True, max_length=300),
                      Param("decisions", "Which decisions it makes or informs.", required=True, max_length=300),
                      Param("go_live", "The planned go-live date, YYYY-MM-DD.", required=True, max_length=10),
                      Param("type", "agent, automation or tool.", max_length=20), *_TIERING,
                      Param("from_id", "The found item it is added from.", max_length=64),
                      Param("is_ai", "For a found item: ai or not_sure.", max_length=10))),
    Operation(name="tier_set", path="/v1/assets/{asset_id}/tier", permission="agents.tier", method="POST",
              title="Answer the tiering questions for a system",
              description="Set the example scheme's tier from the answers. A higher tier puts an approval out of date."
                          + _ONLY_HERE, call=_call("tier_set"), params=(_ASSET, *_TIERING)),
    Operation(name="deputy_name", path="/v1/assets/{asset_id}/deputy", permission="agents.review", method="POST",
              title="Name a deputy for a system I own",
              description="The accountable owner proposes a deputy, who answers for themselves." + _ONLY_HERE,
              call=_call("deputy_name"),
              params=(_ASSET, Param("person_id", "The person, from owners_list.", required=True, max_length=64))),
    Operation(name="evidence_attach", path="/v1/assets/{asset_id}/evidence", permission="agents.propose", method="POST",
              title="Say where a piece of evidence is kept",
              description="Attach evidence by reference: where it is kept, in words. No document is taken in or opened."
                          + _ONLY_HERE, call=_call("evidence_add"),
              params=(_ASSET, Param("item", f"One of: {', '.join(scheme.EVIDENCE)}.", required=True, max_length=20),
                      Param("reference", "Where it is kept.", required=True, max_length=300),
                      Param("note", "Anything the approver should know.", max_length=300))),
    Operation(name="approval_decide", path="/v1/assets/{asset_id}/decision", permission="agents.approve", method="POST",
              title="Approve, refuse or ask for more on a proposed system",
              description="An approver who neither proposed the system nor owns it decides on one version. An approval "
                          "is a record and grants no access." + _ONLY_HERE, call=_call("decide"),
              params=(_ASSET, Param("decision", "approve, refuse or more.", required=True, max_length=10),
                      Param("seen", "The revision the decision was made on, from lifecycle_get.", type="integer",
                            required=True, minimum=0),
                      Param("version", "The version approved. Needed to approve.", max_length=40),
                      Param("conditions", "What the approval is on condition of.", max_length=300),
                      Param("expires_on", "When it runs out, YYYY-MM-DD. Needed to approve.", max_length=10),
                      Param("kept_in", "Where the approval is kept. Needed to approve.", max_length=300),
                      Param("note", "The reason, or the question. Needed to refuse or to ask.", max_length=300))),
    Operation(name="golive_record", path="/v1/assets/{asset_id}/go-live", permission="agents.golive", method="POST",
              title="Record that an approved system went live",
              description="The stage becomes In service and the next review date is set from the tier. It starts "
                          "nothing." + _ONLY_HERE, call=_call("go_live"),
              params=(_ASSET, Param("on", "The day it went live, YYYY-MM-DD.", required=True, max_length=10))),
    Operation(name="review_record", path="/v1/assets/{asset_id}/review", permission="agents.review", method="POST",
              title="Attest a system, or enter its owner's attestation",
              description="Under the owner's own sign-in it is their attestation. Entered by IT it says so and is not "
                          "verified. The next date follows the tier." + _ONLY_HERE, call=_call("review"),
              params=(_ASSET, Param("confirms", f"All of: {', '.join(k for k, _ in scheme.CONFIRMS)}.", type="strings",
                                    required=True),
                      Param("note", "Needed when IT enters it: how the owner confirmed.", max_length=300),
                      Param("next_review", "An earlier date than the tier's, or the date where no tier is set.", max_length=10))),
    Operation(name="triage_list", path="/v1/triage", permission="inventory.read",
              title="List what sources found and what was decided about each",
              description="Everything a source found that is not on the list, with its source and count, and the outcome "
                          "with who chose it.", call=_call("triage_list")),
    Operation(name="triage_record", path="/v1/triage", permission="agents.triage", method="POST",
              title="Give a found item an outcome",
              description="Not AI, a duplicate of a named record, or not allowed. Not allowed asks the security lead to "
                          "take it out of service." + _ONLY_HERE, call=_call("triage"),
              params=(Param("item_id", "The found item, from triage_list.", required=True, max_length=64),
                      Param("outcome", "not_ai, duplicate or not_allowed.", required=True, max_length=20),
                      Param("reason", "Why, in one line.", required=True, max_length=300),
                      Param("is_ai", "ai, not_ai or not_sure.", max_length=10),
                      Param("target_id", "For a duplicate: the record it duplicates.", max_length=64))),
)
