"""Access requests, and the review of new access nobody asked for.

Three records are kept for every request and never merged into one another:

* **requested**: what a member asked for, exactly as it was drafted;
* **approved**: what a reviewer who is not that member allowed, which may be less;
* **actual**: what a connected source lists today.

An approval is a record of a decision. It grants nothing, and it is never read as evidence that
access is in place: only a source's own listing says that. A request that was sent for review
describes the asset as it stood then, so a material path that appears afterwards invalidates
it, whether it was still waiting for a decision or approved and not yet in place.

Proposing writes a draft and nothing else, which is why it is also offered as an MCP tool.
Sending for review, deciding and withdrawing are for a person at the console or the REST
interface. No model decides anything here.
"""
from __future__ import annotations

import re

from pydantic import BaseModel

from .analysis import SENSITIVE, Analysis, CapabilityView
from .authz import AuthContext
from .decisions import OPERATIONS, PENDING, RequestRecord, path_key
from .domain import Capability, ResourceKind, canonical_json, iso, make_id, sha256
from .errors import (ApprovalInvalidated, CaseRefused, InvalidRequest, KeyConflict, NotFound, NotPending, OwnerRequired,
                     SelfApproval, StaleRevision)
from .findings import Finding, material, paths_revision
from .projection import Agent
from .redaction import screen
from .service import View, valid_id
from .workspace import AssetName, Context, RequestNote, _join

KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}")
RESOURCE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}")
SENSITIVITY = ("public", "internal", "confidential", "restricted", "unknown")
DECISIONS = ("approve", "reject", "request_changes")
NOT_A_RESOURCE = (ResourceKind.AGENT_RUNTIME, ResourceKind.ENDPOINT)
NEEDS = "A decision by an independent approver: someone other than the person who asked."
PLAN_NOTE = ("Access requests and approvals are part of the Professional plan. Requests already recorded stay "
             "readable, and a material change still invalidates one that is pending. New access is shown on "
             "the Workbench on every plan.")
STATE_ORDER = {"in_place_without_approval": 0, "still_in_place_after_expiry": 1, "broader_than_approved": 2,
               "invalidated": 3, "in_review": 4}


class PersonName(BaseModel):
    id: str | None
    name: str | None
    roster_status: str


class ResourceName(BaseModel):
    ref: str                         # the granting system's own identifier
    name: str
    known: bool                      # whether a connected source lists it
    external: bool


class Requested(BaseModel):
    operations: list[str]
    expires_on: str
    by: str
    client: str                      # rest | mcp: the surface that acted for that person
    at: str


class Approved(BaseModel):
    operations: list[str]
    by: str
    at: str
    until: str
    note: str | None


class Actual(BaseModel):
    """What a source lists today. Never inferred from a request, an approval or a ticket."""

    operations: list[str]            # everything the asset is listed as able to do to this resource
    status: str                      # not_in_place | in_place | partly_in_place | broader_than_approved |
    statement: str                   #   in_place_without_approval | still_in_place_after_expiry | unknown
    source: str | None
    as_of: str | None
    current: bool
    in_use: list[str]                # operations with an attributed, successful use on record
    evidence: list[str]


class Evaluation(BaseModel):
    additional: list[str]            # asked for, and not held when it was proposed
    already_held: list[str]
    shared_with: list[str]           # other assets a source lists on the same resource
    material: bool
    needs: str
    notes: list[str]


class Invalidation(BaseModel):
    at: str
    reasons: list[str]


class HistoryLine(BaseModel):
    at: str
    type: str
    by: str
    text: str


class Can(BaseModel):
    """What this caller could do next, given their role, the workspace's plan and the request's state."""

    submit: bool
    decide: bool
    withdraw: bool
    put_in_place: bool = False       # record an administrator's word that approved access was put in place
    renew: bool = False              # draft the same access again until a later date


class RequestView(BaseModel):
    context: Context
    id: str
    state: str                       # draft | in_review | approved | rejected | changes_requested | withdrawn |
    revision: int                    #   invalidated | expired
    replayed: bool = False           # the same operation key and body were received before; nothing new was stored
    asset: AssetName
    resource: ResourceName
    purpose: str
    data_sensitivity: str
    narrower_reason: str | None
    owner: PersonName | None
    backup: PersonName | None
    verifier: PersonName
    exit_action: str
    requested: Requested
    approved: Approved | None
    actual: Actual
    evaluation: Evaluation
    invalidated: Invalidation | None
    history: list[HistoryLine]
    can: Can
    asks: dict = {}                  # who is asked: reviewers by name, and the owner of the resource where a source names one
    handoff_text: str | None = None  # the message for the administrator once it is approved. A person sends it
    proofs: dict = {}                # two proofs kept apart: an administrator's word, and a source's own listing
    renewal: dict | None = None      # where this draft renews an earlier request: which, and what differs
    renewed_by: list[dict] = []      # later drafts that renew this one


class RequestRow(BaseModel):
    id: str
    state: str
    asset: AssetName
    resource: str
    requested: list[str]
    approved: list[str] | None
    actual: list[str]
    actual_status: str
    expires_on: str
    requested_by: str
    requested_at: str


class RequestsPage(BaseModel):
    context: Context
    requests: list[RequestRow]
    can_propose: bool
    can_decide: bool
    plan_note: str | None            # why nothing new can be proposed or decided, when the plan is the reason


class ChangeApproval(BaseModel):
    asset: AssetName
    paths: list[str]
    until: str
    approved_by: str
    note: str


def can_now(capability: CapabilityView) -> str:
    name = capability.resource.display_name or capability.resource.native.id
    if capability.action == "send" and capability.external:
        return f"send to {name}, outside the company"
    return {"read": f"read {name}", "write": f"write to {name}", "delete": f"delete from {name}",
            "send": f"send to {name}", "query": f"query {name}", "delegate": f"use {name}",
            "invoke": f"call {name}"}.get(capability.action, f"{capability.action} {name}")


def capability_key(capability: CapabilityView) -> str:
    return path_key(capability.action, capability.resource.native.id)


class Requests:
    def __init__(self, workspace) -> None:
        self.ws, self.inv = workspace, workspace.inv

    # -- shared --

    @staticmethod
    def _agent(view: View, record: RequestRecord) -> Agent | None:
        return view.p.agents.get(make_id("agt", view.tenant.id, "key", record.body["asset_key"]))

    @staticmethod
    def _on(an: Analysis, agent: Agent | None, ref: str) -> list[CapabilityView]:
        """What a source lists the asset as able to do to one resource. A proposed link is not access."""
        if agent is None:
            return []
        return [c for c in an.capabilities(agent)
                if c.resource.native.id == ref and c.action in OPERATIONS and c.certainty != "unknown"]

    @staticmethod
    def _material_now(an: Analysis, agent: Agent | None) -> dict[str, CapabilityView]:
        if agent is None:
            return {}
        return {capability_key(c): c for c in an.capabilities(agent) if material(c)}

    def _record(self, an: Analysis, request_id) -> RequestRecord:
        record = an.decisions.requests.get(request_id) if valid_id(request_id, "req") else None
        if record is None:
            raise NotFound()
        return record

    def _person(self, an: Analysis, ref: str | None) -> PersonName | None:
        if not ref:
            return None
        person = an.people_by_ref.get(ref)
        if person is None:
            return PersonName(id=None, name=None, roster_status="not_matched")
        return PersonName(id=person.id, name=person.display_name, roster_status=an.person_state(person))

    def _resource(self, view: View, agent: Agent | None, body: dict) -> tuple[ResourceName, list[str]]:
        nodes = [n for n in view.p.nodes.values()
                 if n.native.id == body["resource"] and n.kind not in NOT_A_RESOURCE and view.node_visible(n.id)]
        named = next((n.display_name for n in nodes if n.display_name), None)
        shared = {c.agent_name or c.agent_key for n in nodes for c in view.consumers(n)[0]
                  if c.agent_id and (agent is None or c.agent_id != agent.id)} - {None}
        return ResourceName(ref=body["resource"], name=named or body.get("resource_name") or body["resource"],
                            known=bool(nodes), external=any(n.kind is ResourceKind.EXTERNAL_PARTY for n in nodes)
                            ), sorted(shared)

    # -- who is asked, what the administrator is told, and the two proofs --

    def _side(self, view: View) -> dict:
        """What is recorded beside the requests themselves: an administrator's word, and which draft renews which."""
        found = view.__dict__.get("_request_side")
        if found is None:
            found = {"in_place": {}, "renews": {}, "renewed_by": {}}
            for event in self.inv.store.events(view.tenant.id):
                if event.kind == "request_put_in_place":
                    found["in_place"].setdefault(event.subject, []).append(event)
                elif event.kind == "request_renewal":
                    found["renews"][event.subject] = event.payload["of"]
                    found["renewed_by"].setdefault(event.payload["of"], []).append(event.subject)
            view.__dict__["_request_side"] = found
        return found

    def _asks(self, view: View, an: Analysis, record: RequestRecord, state: str, resource: ResourceName,
              says) -> dict:
        """Who decides this request and who owns what it asks for, by name where one is known."""
        from .authz import ROLE_PERMISSIONS, permissions_for

        base = self.ws.ext("base")
        known = base._known(view.tenant.id)                                 # noqa: SLF001
        reviewers = [{"key": key, "says": base.person(view.tenant.id, key, known=known).says}
                     for key, (_, role) in sorted(known.items())
                     if role in ROLE_PERMISSIONS and "requests.decide" in permissions_for(role) and key != record.by]
        nodes = [n for n in view.p.nodes.values()
                 if n.native.id == record.body["resource"] and n.kind not in NOT_A_RESOURCE and view.node_visible(n.id)]
        ref = next((n.owner_ref for n in nodes if n.owner_ref is not None), None)
        person = an.people_by_ref.get(ref.id) if ref is not None else None
        if person is not None:
            owner = {"named": True, "name": person.display_name, "id": person.id,
                     "says": f"{person.display_name}, named by the source that lists {resource.name}"}
        elif ref is not None:
            owner = {"named": False, "name": None, "id": None,
                     "says": f"The source that lists {resource.name} names {ref.type.replace('_', ' ')} {ref.id} as "
                             "its owner. That is not a person on the roster."}
        else:
            owner = {"named": False, "name": None, "id": None,
                     "says": f"No source names an owner for {resource.name}. Ask who looks after it before it is "
                             "approved."}
        who = _join([r["says"] for r in reviewers])
        if state == "draft":
            text = ("Nobody has been asked yet. " + (
                f"When you send it for approval, it goes to {who}." if reviewers else
                "When you send it for approval it waits for an approver, and nobody in this workspace holds that role "
                "yet: add one under Settings, Access."))
        elif state == "in_review":
            text = (f"Waiting on {who}." if reviewers else
                    "Waiting for an approver, and nobody in this workspace holds that role: add one under Settings, Access.")
        elif state == "approved":
            text = "Approved. The administrator of the granting system is asked next, by a person: nothing was sent."
        else:
            text = "Nobody is being asked: this request is " + state.replace("_", " ") + "."
        return {"reviewers": reviewers, "resource_owner": owner, "says": text,
                "note": "Someone other than the person who asked decides it. DeputyGuard notifies nobody: an approver "
                        "sees it on their own page."}

    def _handoff(self, record: RequestRecord, decision: dict | None, asset: str, resource: ResourceName,
                 verifier: PersonName, says) -> str | None:
        """The message for the administrator of the granting system. Only an approval that stands has one."""
        if decision is None:
            return None
        body = record.body
        return "\n".join([
            f"To: the administrator of the system that grants access to {resource.name}",
            f"About: access for {asset}",
            f"Please allow {asset} to {_join(sorted(decision['operations']))} {resource.name} ({resource.ref}), "
            f"until {body['expires_on']} and no longer.",
            f"Why: {body['purpose']}",
            f"Approved by {says(decision['by'])} on {decision['at'][:10]}. Asked for by {says(record.by)}.",
            f"When it ends: {body['exit_action']}",
            f"Who checks it: {verifier.name or 'the verifier named on the request'}. Tell them when it is done; the "
            "next access export is what shows it in place.",
            "DeputyGuard sent nothing and changed nothing. This message is for a person to send.",
        ])

    def _proofs(self, view: View, record: RequestRecord, actual: Actual, says) -> dict:
        """Putting access in place and seeing it in place are two things, and are never merged."""
        words = [{"administrator": e.payload["administrator"], "note": e.payload.get("note"),
                  "at": iso(e.at), "by": e.actor,
                  "entered_by": says(e.actor, e.actor_name),
                  "says": f"{e.payload['administrator']} says it was put in place. Entered by "
                          f"{says(e.actor, e.actor_name)}, not verified."}
                 for e in self._side(view)["in_place"].get(record.id, [])]
        seen = record.seen_in_place_at
        listed = actual.status in ("in_place", "broader_than_approved", "partly_in_place")
        verified = {"state": "listed" if listed else "not_listed" if actual.current else "unknown",
                    "source": actual.source, "as_of": actual.as_of,
                    "first_seen_at": iso(seen) if seen else None,
                    "evidence": actual.evidence, "says": actual.statement}
        return {"put_in_place": words[-1] if words else None, "put_in_place_all": words, "verified": verified,
                "says": "Two separate things. An administrator's word that access was put in place is a person's "
                        "statement. Only the granting system's own listing shows that it is in place."}

    def _renewal(self, view: View, an: Analysis, record: RequestRecord) -> tuple[dict | None, list[dict]]:
        side = self._side(view)
        later = [{"id": rid, "state": an.decisions.requests[rid].effective_state(an.today),
                  "expires_on": an.decisions.requests[rid].body["expires_on"]}
                 for rid in side["renewed_by"].get(record.id, []) if rid in an.decisions.requests]
        original = an.decisions.requests.get(side["renews"].get(record.id) or "")
        if original is None:
            return None, later
        was, now = original.body, record.body
        differs = []
        if was["expires_on"] != now["expires_on"]:
            differs.append({"field": "expires_on", "was": was["expires_on"], "now": now["expires_on"],
                            "says": f"Ends {now['expires_on']}, where the original ended {was['expires_on']}."})
        if was["operations"] != now["operations"]:
            more, less = sorted(set(now["operations"]) - set(was["operations"])), sorted(
                set(was["operations"]) - set(now["operations"]))
            differs.append({"field": "operations", "was": was["operations"], "now": now["operations"],
                            "says": _join([*(f"adds {m}" for m in more), *(f"drops {x}" for x in less)]).capitalize()
                                    + "."})
        for name, title in (("purpose", "Purpose"), ("exit_action", "What happens when it ends"),
                            ("data_sensitivity", "Data sensitivity")):
            if was[name] != now[name]:
                differs.append({"field": name, "was": was[name], "now": now[name], "says": f"{title} was reworded."})
        approved = original.approved_operations
        beyond = sorted(set(now["operations"]) - set(approved)) if approved else []
        return {"of": original.id, "original_state": original.effective_state(an.today),
                "original_approved": approved, "original_expires_on": was["expires_on"], "differs": differs,
                "same_access": was["operations"] == now["operations"] and was["resource"] == now["resource"],
                "says": ("A renewal of an earlier request. " + (
                    "It asks for the same access. " if was["operations"] == now["operations"] else "")
                    + (f"It asks for more than was approved then: {_join(beyond)}. " if beyond else "")
                    + "A renewal is decided like any other request: nothing carries over from the earlier "
                      "approval.")}, later

    def _foreign(self, an: Analysis, agent: Agent | None, record: RequestRecord) -> list[CapabilityView]:
        """Material paths the asset has now that were neither there when the request was sent for review nor
        part of what it asks for. The reviewer was not shown them."""
        allowed = set(record.baseline) | {path_key(op, record.body["resource"]) for op in record.body["operations"]}
        return [c for key, c in sorted(self._material_now(an, agent).items()) if key not in allowed]

    def _invalidate(self, tenant_id: str, agent: Agent, record: RequestRecord, foreign: list[CapabilityView]) -> None:
        name = agent.display_name or agent.key
        reasons = sorted({f"{name} can now {can_now(c)}." for c in foreign})
        self.inv.store.append_event(
            tenant_id, "request_invalidated", subject=record.id, actor="system", at=self.inv.clock(),
            payload={"reasons": reasons, "paths": sorted({capability_key(c) for c in foreign})})

    # -- what is actually in place --

    def _actual(self, view: View, an: Analysis, agent: Agent | None, record: RequestRecord, state: str) -> Actual:
        body = record.body
        listed = self._on(an, agent, body["resource"])
        actual = {c.action for c in listed}
        operations = sorted(actual)
        evidence = list(dict.fromkeys(e for c in listed for e in c.evidence))[:20]
        in_use = sorted({c.action for c in listed if c.observed})
        keys = [k for k, cfg in view.scope_cfg.items()
                if cfg.has(Capability.RELATIONS) and view.ctx.can_see(cfg.environment)]
        if not keys:
            return Actual(operations=operations, status="unknown", source=None, as_of=None, current=False,
                          in_use=in_use, evidence=evidence,
                          statement="No source that reports access is connected, so what is in place is not known.")
        source = _join([view.scope_cfg[k].label or k for k in keys])
        reached = [view.states[k].watermark or view.states[k].last_success_at for k in keys]
        as_of = min(reached) if all(reached) else None
        on = f"{source} of {as_of[:10]}" if as_of else source
        common = dict(operations=operations, source=source, as_of=as_of, in_use=in_use, evidence=evidence)
        if not view.fresh(keys):
            return Actual(status="unknown", current=False, **common,
                          statement=f"{source} is out of date"
                                    + (f" (it reaches {as_of[:10]})" if as_of else "")
                                    + ". What it listed is the last known state, not confirmation of what is in "
                                      "place now.")
        held, requested, approved = set(record.held), set(body["operations"]), set(record.approved_operations)
        if state == "approved":
            beyond = actual - approved - held
            if beyond:
                status = "broader_than_approved"
                text = (f"More is in place than was approved: {on} also lists {_join(sorted(beyond))}. "
                        f"Approved: {_join(sorted(approved))}.")
            elif approved <= actual:
                status = "in_place"
                text = (f"In place as approved: {on} lists {_join(sorted(approved))}. Listed is not the same as "
                        "used.")
            elif (approved - held) & actual:
                status = "partly_in_place"
                text = (f"Partly in place: {on} lists {_join(sorted(approved & actual))} of the approved "
                        f"{_join(sorted(approved))}.")
            else:
                status = "not_in_place"
                text = f"Approved is not the same as in place. {on} does not list this access."
        elif state == "expired" and approved and (approved - held) & actual:
            status = "still_in_place_after_expiry"
            text = (f"The approval ran out on {body['expires_on']} and {on} still lists "
                    f"{_join(sorted((approved - held) & actual))}.")
        elif (requested - held) & actual and state not in ("approved", "expired"):
            status = "in_place_without_approval"
            text = (f"In place without an approval that stands: {on} lists "
                    f"{_join(sorted((requested - held) & actual))}, and this request is {state.replace('_', ' ')}.")
        else:
            status = "not_in_place"
            text = f"Not in place: {on} does not list the access asked for."
        return Actual(status=status, current=True, statement=text, **common)

    # -- one request, as a caller reads it --

    def _view(self, ctx: AuthContext, view: View, an: Analysis, record: RequestRecord, *,
              replayed: bool = False) -> RequestView:
        body, agent = record.body, self._agent(view, record)
        state = record.effective_state(an.today)
        resource, shared = self._resource(view, agent, body)
        held, requested = set(record.held), set(body["operations"])
        additional = sorted(requested - held)
        is_material = (bool(set(additional) & {"write", "delete", "send"}) or resource.external
                       or body["data_sensitivity"] in SENSITIVE)
        notes = []
        accountable = an.accountable(agent) if agent is not None else None
        named = an.people_by_ref.get(body.get("owner_ref") or "")
        if accountable is None:
            notes.append("This system has no accountable owner on the current roster. A request for it cannot be "
                         "approved until one has accepted.")
        elif named is not None and named.id != accountable.person_id:
            notes.append(f"The request names {named.display_name} as owner. The system's accountable owner is "
                         f"{accountable.name}.")
        if is_material and not body.get("narrower_reason"):
            notes.append("No reason is given why narrower access would not do.")
        if not resource.known:
            notes.append("No connected source lists this resource yet, so who else uses it is not known.")
        for rule in self.ws.ext("cases").prohibited(view, an, agent, sorted(requested), body["resource"]):
            notes.append(f"A rule in force prohibits this: {rule['says']} Set by {rule['set_by_says']} on "
                         f"{rule['set_at'][:10]}. A person decides; the rule refuses nothing by itself.")
        decision = record.decision if record.decision and record.decision["decision"] == "approve" else None
        plan = self.inv.plan_allows(ctx, "approvals")
        base = self.ws.ext("base")
        known = view.__dict__.get("_request_known")
        if known is None:
            known = view.__dict__["_request_known"] = base._known(view.tenant.id)        # noqa: SLF001
        says = lambda key, name=None: base.person(view.tenant.id, key, name=name, known=known).says   # noqa: E731
        asset_name = (agent.display_name or agent.key) if agent else body["asset_key"]
        actual = self._actual(view, an, agent, record, state)
        verifier = self._person(an, body["verifier_ref"])
        renewal, renewed_by = self._renewal(view, an, record)
        return RequestView(
            asks=self._asks(view, an, record, state, resource, says),
            handoff_text=self._handoff(record, decision if state == "approved" else None, asset_name, resource,
                                       verifier, says),
            proofs=self._proofs(view, record, actual, says), renewal=renewal, renewed_by=renewed_by,
            context=self.ws._context(view, f"/#/requests/{record.id}"), id=record.id, state=state,
            revision=record.revision, replayed=replayed,
            asset=AssetName(id=agent.id if agent else None,
                            name=(agent.display_name or agent.key) if agent else body["asset_key"]),
            resource=resource, purpose=body["purpose"], data_sensitivity=body["data_sensitivity"],
            narrower_reason=body.get("narrower_reason"), owner=self._person(an, body.get("owner_ref")),
            backup=self._person(an, body.get("backup_ref")), verifier=verifier,
            exit_action=body["exit_action"],
            requested=Requested(operations=sorted(requested), expires_on=body["expires_on"], by=record.by,
                                client=record.client, at=record.history[0]["at"]),
            approved=Approved(operations=sorted(decision["operations"]), by=decision["by"], at=decision["at"],
                              until=body["expires_on"], note=decision.get("note")) if decision else None,
            actual=actual,
            evaluation=Evaluation(additional=additional, already_held=sorted(requested & held), shared_with=shared,
                                  material=is_material, needs=NEEDS, notes=notes),
            invalidated=Invalidation(at=record.invalidated["at"], reasons=record.invalidated["reasons"])
            if record.invalidated else None,
            history=[HistoryLine(**line) for line in record.history],
            can=Can(submit=plan and state == "draft" and ctx.allows("requests.propose"),
                    decide=plan and state == "in_review" and ctx.allows("requests.decide")
                    and ctx.principal != record.by,
                    withdraw=ctx.allows("requests.propose")
                    and record.state not in ("withdrawn", "rejected"),
                    put_in_place=plan and state == "approved" and ctx.allows("requests.propose")
                    and not view.tenant.synthetic,
                    renew=plan and state in ("approved", "expired") and ctx.allows("requests.propose")
                    and not view.tenant.synthetic))

    # -- reads --

    def requests_list(self, ctx: AuthContext) -> RequestsPage:
        view, an = self.ws._open(ctx)
        rows = []
        for record in sorted(an.decisions.requests.values(), key=lambda r: (r.at, r.id), reverse=True):
            full = self._view(ctx, view, an, record)
            rows.append(RequestRow(
                id=full.id, state=full.state, asset=full.asset, resource=full.resource.name,
                requested=full.requested.operations, approved=full.approved.operations if full.approved else None,
                actual=full.actual.operations, actual_status=full.actual.status, expires_on=full.requested.expires_on,
                requested_by=full.requested.by, requested_at=full.requested.at))
        plan = self.inv.plan_allows(ctx, "approvals")
        unknowns = ["An approval is a record of a decision. Only a source's own listing shows what is in place."]
        return RequestsPage(context=self.ws._context(view, "/#/requests", unknowns), requests=rows,
                            can_propose=plan and ctx.allows("requests.propose"),
                            can_decide=plan and ctx.allows("requests.decide"), plan_note=None if plan else PLAN_NOTE)

    def request_get(self, ctx: AuthContext, request_id: str) -> RequestView:
        view, an = self.ws._open(ctx)
        return self._view(ctx, view, an, self._record(an, request_id))

    def notes(self, view: View, an: Analysis) -> list[RequestNote]:
        """Requests that need someone today: waiting for a reviewer, invalidated, or not matching what is in place."""
        notes = []
        for record in an.decisions.requests.values():
            agent, state = self._agent(view, record), record.effective_state(an.today)
            if state == "withdrawn":
                continue
            actual = self._actual(view, an, agent, record, state)
            what = f"{_join(sorted(record.body['operations']))} on " \
                   f"{self._resource(view, agent, record.body)[0].name}"
            name = (agent.display_name or agent.key) if agent else record.body["asset_key"]
            if actual.status in ("in_place_without_approval", "still_in_place_after_expiry", "broader_than_approved"):
                kind, detail = actual.status, actual.statement
                step = {"in_place_without_approval": "Ask for it to be removed, or propose it and have it decided",
                        "still_in_place_after_expiry": "Ask for it to be removed, or propose a renewal",
                        "broader_than_approved": "Ask for the extra access to be removed"}[kind]
                title = {"in_place_without_approval": f"{name} has access that was not approved: {what}",
                         "still_in_place_after_expiry": f"{name} still has access after its approval ran out: {what}",
                         "broader_than_approved": f"{name} has more access than was approved: {what}"}[kind]
            elif state == "invalidated":
                kind, title = "invalidated", f"A request for {name} was invalidated by a change: {what}"
                detail = " ".join(record.invalidated["reasons"])
                step = "Decide on the new access first. Propose it again if it is still needed, or withdraw it."
            elif state == "in_review":
                kind, title = "in_review", f"A request for {name} is waiting for an approver: {what}"
                detail = f"Asked for by {self.ws.ext('base').who(view.tenant.id, record.by)}. Someone else has to decide it."
                step = "Decide the request"
            else:
                continue
            notes.append(RequestNote(id=record.id, state=kind, title=title, detail=detail, next_step=step,
                                     asset=AssetName(id=agent.id if agent else None, name=name),
                                     console=f"/#/requests/{record.id}"))
        return sorted(notes, key=lambda n: (STATE_ORDER[n.state], n.title, n.id))

    # -- a draft --

    def _validated(self, view: View, an: Analysis, raw: dict) -> tuple[Agent, dict]:
        """Shape first, then what it names. Nothing is stored unless every part is valid."""
        ws = self.ws
        if screen(raw):
            raise InvalidRequest("A request never carries a credential. Describe the access, not the secret.")
        operations = raw.get("operations")
        if (not isinstance(operations, list) or not 1 <= len(operations) <= len(OPERATIONS)
                or len(set(operations)) != len(operations) or not set(operations) <= set(OPERATIONS)):
            raise InvalidRequest("operations must name each of read, write, delete or send at most once.")
        resource = raw.get("resource")
        if not isinstance(resource, str) or not RESOURCE.fullmatch(resource):
            raise InvalidRequest("resource must be the granting system's identifier for one resource.")
        sensitivity = raw.get("data_sensitivity", "unknown")
        if sensitivity not in SENSITIVITY:
            raise InvalidRequest("data_sensitivity must be one of " + ", ".join(SENSITIVITY) + ".")
        body = {
            "resource": resource, "resource_name": ws.typed_text(raw.get("resource_name"), "resource_name", 200,
                                                                 required=False),
            "operations": sorted(operations), "purpose": ws.typed_text(raw.get("purpose"), "purpose", 500),
            "data_sensitivity": sensitivity,
            # Unbounded access is not something a reviewer can approve, so a draft without an end is refused.
            "expires_on": ws.future_date(raw.get("expires_on"), "expires_on"),
            "exit_action": ws.typed_text(raw.get("exit_action"), "exit_action", 300),
            "narrower_reason": ws.typed_text(raw.get("narrower_reason"), "narrower_reason", 300, required=False),
        }
        agent = ws._agent(view, raw.get("asset_id"))
        if agent.lifecycle != "registered" or not agent.key:
            raise InvalidRequest("Only a registered system can be the subject of a request.")
        accountable = an.accountable(agent)
        owner = ws.person_on_roster(view, an, raw["owner_id"]) if raw.get("owner_id") is not None else None
        backup = ws.person_on_roster(view, an, raw["backup_id"]) if raw.get("backup_id") is not None else None
        verifier = ws.person_on_roster(view, an, raw.get("verifier_id"))
        refs = {p.id: p.person_id for p in view.p.people.values()}
        body.update(asset_key=agent.key, verifier_ref=verifier.person_id,
                    owner_ref=owner.person_id if owner else (refs.get(accountable.person_id) if accountable else None),
                    backup_ref=backup.person_id if backup else None)
        return agent, body

    def propose(self, ctx: AuthContext, **raw) -> RequestView:
        """Record a draft. Nothing is asked of anyone, and no access changes, until a person sends it for review."""
        view, an = self.ws._open(ctx, "requests.propose")
        key = raw.get("operation_key")
        if not isinstance(key, str) or not KEY.fullmatch(key):
            raise InvalidRequest("operation_key must be 1 to 64 letters, digits, dots, colons, underscores or hyphens.")
        request_id = make_id("req", view.tenant.id, ctx.principal, key)
        digest = "sha256:" + sha256(canonical_json(raw))
        existing = an.decisions.requests.get(request_id)
        if existing is not None:
            # The same key and the same body is the same proposal. The same key with another body is refused.
            if existing.digest != digest:
                raise KeyConflict()
            return self._view(ctx, view, an, existing, replayed=True)
        agent, body = self._validated(view, an, raw)
        held = sorted({c.action for c in self._on(an, agent, body["resource"])})
        self.inv.store.append_event(
            view.tenant.id, "request_proposed", subject=request_id, actor=ctx.principal, at=self.inv.clock(),
            payload={"key": key, "digest": digest, "client": ctx.client, "body": body, "held": held})
        return self.request_get(ctx, request_id)

    # -- review --

    def submit(self, ctx: AuthContext, request_id: str, expected_revision: int) -> RequestView:
        view, an = self.ws._open(ctx, "requests.propose")
        record = self._record(an, request_id)
        if record.effective_state(an.today) != "draft":
            raise NotPending("Only a draft can be sent for approval.")
        if expected_revision != record.revision:
            raise StaleRevision()
        # What the asset can do now is what the reviewer is shown. Anything material beyond it, later, is a change.
        baseline = sorted(self._material_now(an, self._agent(view, record)))
        self.inv.store.append_event(view.tenant.id, "request_submitted", subject=record.id, actor=ctx.principal,
                                    at=self.inv.clock(), payload={"baseline": baseline})
        return self.request_get(ctx, request_id)

    def decide(self, ctx: AuthContext, request_id: str, expected_revision: int, decision: str,
               operations: list | None = None, note: str | None = None) -> RequestView:
        """A reviewer's decision. Never the requester's, and never a model's: this is not an MCP tool."""
        view, an = self.ws._open(ctx, "requests.decide")
        if decision not in DECISIONS:
            raise InvalidRequest("decision must be approve, reject or request_changes.")
        said = self.ws.typed_text(note, "note", 300, required=False)
        if decision != "approve" and (operations is not None or said is None):
            raise InvalidRequest("Rejecting or sending back takes a note saying why, and no list of operations.")
        record = self._record(an, request_id)
        if ctx.principal == record.by:
            # Whatever role they hold by now. The attempt is kept on the request.
            self.inv.store.append_event(view.tenant.id, "request_decision_refused", subject=record.id,
                                        actor=ctx.principal, at=self.inv.clock(), payload={"reason": "self_approval"})
            raise SelfApproval()
        state = record.effective_state(an.today)
        if state == "invalidated":
            raise ApprovalInvalidated()
        if state != "in_review":
            raise NotPending("Only a request that is waiting for a decision can be decided.")
        if expected_revision != record.revision:
            raise StaleRevision()
        approved: list[str] = []
        if decision == "approve":
            requested = set(record.body["operations"])
            approved = sorted(requested) if operations is None else operations
            if (not isinstance(approved, list) or not approved or len(set(approved)) != len(approved)
                    or not all(isinstance(op, str) for op in approved) or not set(approved) <= requested):
                raise InvalidRequest("An approval can cover what was asked for or less, never more.")
            agent = self._agent(view, record)
            if self.ws.retirements.retiring(view, an, agent):
                raise CaseRefused("retiring", "This system has a retirement case. No new access is approved for it; "
                                              "withdraw the request, or cancel the retirement first.")
            foreign = self._foreign(an, agent, record)
            if agent is None or foreign:
                if agent is not None:
                    self._invalidate(view.tenant.id, agent, record, foreign)
                raise ApprovalInvalidated()
            if an.accountable(agent) is None:
                raise OwnerRequired()
        self.inv.store.append_event(
            view.tenant.id, "request_decided", subject=record.id, actor=ctx.principal, at=self.inv.clock(),
            payload={"decision": decision, "operations": sorted(approved), **({"note": said} if said else {})})
        return self.request_get(ctx, request_id)

    def withdraw(self, ctx: AuthContext, request_id: str, expected_revision: int) -> RequestView:
        """Close a request from the workspace's side. An approval that is withdrawn covers nothing from then on."""
        view, an = self.ws._open(ctx, "requests.propose")
        record = self._record(an, request_id)
        if record.state in ("withdrawn", "rejected"):
            raise NotPending("This request is already closed.")
        if expected_revision != record.revision:
            raise StaleRevision()
        self.inv.store.append_event(view.tenant.id, "request_withdrawn", subject=record.id, actor=ctx.principal,
                                    at=self.inv.clock())
        return self.request_get(ctx, request_id)

    def in_place(self, ctx: AuthContext, request_id: str, administrator: str, note: str | None = None) -> RequestView:
        """Record a person's word that the administrator put approved access in place.

        Entered by a person, not verified. It is never read as evidence that access is in place: only a
        source's own listing says that, and the two are kept as separate proofs."""
        view, an = self.ws._open(ctx, "requests.propose")
        record = self._record(an, request_id)
        who = self.ws.typed_text(administrator, "administrator", 120)
        said = self.ws.typed_text(note, "note", 300, required=False)
        if record.effective_state(an.today) != "approved":
            raise NotPending("Only an approval that stands can be put in place.")
        self.inv.store.append_event(view.tenant.id, "request_put_in_place", subject=record.id, actor=ctx.principal,
                                    at=self.inv.clock(),
                                    payload={"administrator": who, **({"note": said} if said else {})})
        return self.request_get(ctx, request_id)

    def renew(self, ctx: AuthContext, request_id: str, operation_key: str, expires_on: str,
              purpose: str | None = None) -> RequestView:
        """Draft the same access again until a later date, linked to the original and compared with it.

        A draft like any other: it asks nobody for anything until it is sent for review, and nothing carries
        over from the earlier approval."""
        view, an = self.ws._open(ctx, "requests.propose")
        original = self._record(an, request_id)
        agent = self._agent(view, original)
        if agent is None:
            raise NotFound()
        body = original.body
        ids = {p.person_id: p.id for p in view.p.people.values()}
        made = self.propose(
            ctx, operation_key=operation_key, asset_id=agent.id, resource=body["resource"],
            resource_name=body.get("resource_name"), operations=list(body["operations"]),
            purpose=purpose if purpose is not None else body["purpose"], data_sensitivity=body["data_sensitivity"],
            expires_on=expires_on, exit_action=body["exit_action"], narrower_reason=body.get("narrower_reason"),
            owner_id=ids.get(body.get("owner_ref") or ""), backup_id=ids.get(body.get("backup_ref") or ""),
            verifier_id=ids.get(body["verifier_ref"]))
        if made.id == original.id:
            raise InvalidRequest("A renewal takes an operation key of its own.")
        if self._side(view)["renews"].get(made.id) is None:
            self.inv.store.append_event(view.tenant.id, "request_renewal", subject=made.id, actor=ctx.principal,
                                        at=self.inv.clock(), payload={"of": original.id})
        return self.request_get(ctx, made.id)

    def after_import(self, ctx: AuthContext) -> None:
        """Weigh every pending request against what the sources now list. Called once per import.

        A request that was sent for review describes the asset as it stood then. A material path beyond that
        and beyond what it asks for invalidates it, unless its approved access was already seen in place: an
        approval that has been carried out is not undone by a later, separate change, which is raised on its own.
        """
        view = self.inv.view(ctx)
        an = self.ws.analysis(view)
        for record in an.decisions.requests.values():
            if record.effective_state(an.today) not in PENDING or record.seen_in_place_at is not None:
                continue
            agent = self._agent(view, record)
            if agent is None:
                continue
            foreign = self._foreign(an, agent, record)
            if foreign:
                self._invalidate(view.tenant.id, agent, record, foreign)
            elif record.state == "approved":
                actual = self._actual(view, an, agent, record, "approved")
                if actual.status == "in_place":
                    self.inv.store.append_event(view.tenant.id, "request_seen_in_place", subject=record.id,
                                                actor="system", at=self.inv.clock(), payload={"as_of": actual.as_of})

    # -- new access nobody asked for --

    def _change(self, view: View, an: Analysis, finding_id) -> tuple[Finding, Agent, list[CapabilityView]]:
        """The open material-change item with this identifier, its asset and the exact paths it is about."""
        finding = next((f for f in self.ws.findings(an) if f.id == finding_id), None) \
            if valid_id(finding_id, "fnd") else None
        if finding is None or finding.rule != "material_access_change":
            raise NotFound()
        agent = view.p.agents[finding.subject.id]
        paths = [c for c in an.capabilities(agent)
                 if c.new_since_baseline and material(c) and not an.covered(agent, c)]
        return finding, agent, paths

    def change_route(self, ctx: AuthContext, finding_id: str, decision: str, expected: str, note: str | None = None,
                     refer_to: str | None = None) -> Finding:
        """Record that removal was asked for, or that someone was asked to review. The item stays open."""
        view, an = self.ws._open(ctx, "changes.route")
        if decision not in ("ask_removal", "refer"):
            raise InvalidRequest("decision must be ask_removal or refer.")
        said = self.ws.typed_text(note, "note", 300, required=False)
        if (decision == "refer") != (refer_to is not None):
            raise InvalidRequest("refer names the person asked to decide. ask_removal names nobody.")
        finding, agent, _ = self._change(view, an, finding_id)
        person = self.ws.person_on_roster(view, an, refer_to) if decision == "refer" else None
        if expected != finding.revision:
            raise StaleRevision("The access this item is about has changed. Read it again.")
        self.inv.store.append_event(
            view.tenant.id, "change_routed", subject=agent.key, actor=ctx.principal, at=self.inv.clock(),
            payload={"decision": decision, "revision": finding.revision, **({"note": said} if said else {}),
                     **({"refer_to": person.person_id} if person else {})})
        after = self.ws.analysis(self.inv.view(ctx))
        return next(f for f in self.ws.findings(after) if f.id == finding.id)

    def change_approve(self, ctx: AuthContext, finding_id: str, expected: str, until: str,
                       note: str | None = None) -> ChangeApproval:
        """A reviewer accepts access that a source already lists, for a stated time. Nothing is granted by it."""
        view, an = self.ws._open(ctx, "requests.decide")
        date = self.ws.future_date(until, "until")
        said = self.ws.typed_text(note, "note", 300, required=False)
        finding, agent, paths = self._change(view, an, finding_id)
        if expected != finding.revision:
            raise StaleRevision("The access this item is about has changed. Read it again.")
        routed = an.decisions.routed.get(agent.key)
        if routed is not None and routed["revision"] == finding.revision and routed["by"] == ctx.principal:
            raise SelfApproval("The person who referred this cannot be the one to accept it.")
        if an.accountable(agent) is None:
            raise OwnerRequired()
        keys = sorted({capability_key(c) for c in paths})
        says = sorted({can_now(c) for c in paths})
        if paths_revision(keys) != finding.revision:
            raise StaleRevision("The access this item is about has changed. Read it again.")
        self.inv.store.append_event(
            view.tenant.id, "change_approved", subject=agent.key, actor=ctx.principal, at=self.inv.clock(),
            payload={"paths": keys, "says": says, "until": date, "revision": finding.revision,
                     **({"note": said} if said else {})})
        return ChangeApproval(
            asset=AssetName(id=agent.id, name=agent.display_name or agent.key), paths=says, until=date,
            approved_by=ctx.principal,
            note="Recorded as accepted until that date. Nothing was granted or changed in any other system; when "
                 "the date passes, or the access changes again, it is a decision again.")
