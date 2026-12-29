"""Preservation: a legal hold as its own record, across cases.

Counsel opens a matter and places a hold on an asset. From that moment nothing of that asset's is handed off for
disposal, a retry included, on any plan, until every hold on it has been released by someone who holds the legal
role. A hold returns nothing to service and approves nothing: stopping the asset and removing its access go on.

Two views of the same record, on purpose:

* Counsel reads the matter: its title, what each hold covers and, per custodian, whether preservation was
  requested, acknowledged, confirmed by the system itself, or is unknown.
* Everyone else reads one neutral sentence and a routing reference that is the same however many matters there
  are. A title, a count and a matter's identifier are not derivable from any other answer.

What a state means. *Acknowledged* is a custodian's word, recorded by counsel as that. *Confirmed* comes only
from a reading that the custodian's own system reported, imported as a file; no field lets a caller mark a hold
as applied. A custodian that has not answered is *unknown* and an escalation, never "preserved".

This is a simulation. DeputyGuard preserves nothing in any other system and tells nobody outside this console.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from pydantic import BaseModel

from .authz import AuthContext
from .domain import iso, make_id, parse_timestamp, sha256
from .errors import CaseRefused, InvalidRequest, NotFound, StaleRevision
from .projection import Agent
from .service import View, valid_id
from .workspace import WorkspaceRef

PRESERVE_TEXT = "Preservation required. Contact Legal."
RESPONSE_WINDOW = timedelta(hours=48)       # a fixture policy: how long a custodian has to answer
RESULTS = ("held", "not_held", "unreachable")
KINDS = ("matter_opened", "hold_placed", "hold_acknowledged", "hold_readings", "hold_released")
STATE_SAYS = {
    "requested": "Asked to preserve. No answer yet.",
    "acknowledged": "The custodian says it is preserved. Their own system has not confirmed it.",
    "confirmed": "The custodian's own system reported it as held.",
    "unknown": "Not known. This is not preserved until the custodian's system says so.",
}


class SystemRef(BaseModel):
    id: str
    key: str | None
    name: str | None
    lifecycle: str


class Reason(BaseModel):
    code: str                        # preservation_required | unresolved_copy
    text: str
    route: str
    reference: str | None = None     # a routing reference for the asset. Never a title, a count or a matter.


class Constraints(BaseModel):
    asset: SystemRef
    as_of: str
    blocked: bool
    reasons: list[Reason]
    says: str


class Binding(BaseModel):
    source: str
    custodian: str
    state: str                       # requested | acknowledged | confirmed | unknown
    requested_at: str
    acknowledged_at: str | None
    acknowledged_by: str | None
    confirmed_at: str | None
    last_reading: str | None
    escalated: bool
    says: str


class HoldView(BaseModel):
    id: str
    asset: SystemRef | None
    reference: str                   # what everyone else is given for this asset
    items: list[str]
    basis: str | None
    state: str                       # in_force | released
    placed_at: str
    placed_by: str
    released_at: str | None
    released_by: str | None
    release_reason: str | None
    bindings: list[Binding]
    applied: dict                    # {confirmed, of}
    says: str


class MatterView(BaseModel):
    id: str
    number: str
    reference: str | None            # the routing reference of the first asset it holds, as others see it
    title: str
    opened_at: str
    opened_by: str
    as_of: str
    revision: int
    holds: list[HoldView]
    history: list[dict]
    can: dict[str, bool]


class MattersPage(BaseModel):
    workspace: WorkspaceRef
    matters: list[MatterView]
    can_open: bool
    says: str


class HoldReadings(BaseModel):
    counted: int
    rejected: list[dict]
    matter: MatterView


def reference(tenant_id: str, asset_id: str) -> str:
    """One routing reference per asset. It does not number matters and does not change when one is released."""
    return "LR-" + sha256(f"{tenant_id}\x1f{asset_id}")[:6].upper()


# --- server-side fixture functions. No REST route and no MCP tool calls these. -----------------------------------

def open_matter(store, tenant_id: str, *, title: str, at: datetime, actor: str) -> str:
    number = len(store.events(tenant_id, "matter_opened")) + 1
    matter_id = make_id("mtr", tenant_id, str(number))
    store.append_event(tenant_id, "matter_opened", subject=matter_id, actor=actor, at=at,
                       payload={"title": title, "number": f"M-{number:04d}"})
    return matter_id


def place_hold(store, tenant_id: str, matter_id: str, *, asset_id: str, items: list[str], custodians: list[dict],
               at: datetime, actor: str, basis: str | None = None) -> str:
    count = len(store.events(tenant_id, "hold_placed")) + 1
    hold_id = make_id("hld", tenant_id, matter_id, str(count))
    store.append_event(tenant_id, "hold_placed", subject=matter_id, actor=actor, at=at, payload={
        "hold_id": hold_id, "asset_id": asset_id, "items": list(items), "custodians": list(custodians),
        "basis": basis})
    return hold_id


def replay(store, tenant_id: str, now: datetime) -> dict[str, dict]:
    """Every matter of a workspace with its holds, as of now. Counsel's view is built from this, and so is a block."""
    matters: dict[str, dict] = {}
    holds: dict[str, dict] = {}
    for event in store.events(tenant_id):
        if event.kind not in KINDS:
            continue
        p = event.payload
        if event.kind == "matter_opened":
            matters[event.subject] = {"id": event.subject, "title": p["title"], "number": p.get("number", "M-0001"),
                                      "at": event.at, "by": event.actor, "holds": [], "events": [event]}
            continue
        matter = matters.get(event.subject)
        if matter is None:
            continue
        matter["events"].append(event)
        if event.kind == "hold_placed":
            hold = {"id": p["hold_id"], "asset_id": p["asset_id"], "items": p["items"], "basis": p.get("basis"),
                    "at": event.at, "by": event.actor, "released": None,
                    "bindings": [{"source": c["source"], "custodian": c["custodian"], "ack": None, "reading": None}
                                 for c in p["custodians"]]}
            holds[hold["id"]] = hold
            matter["holds"].append(hold)
            continue
        hold = holds.get(p.get("hold_id")) if "hold_id" in p else None
        if event.kind == "hold_acknowledged" and hold:
            for b in hold["bindings"]:
                if b["source"] == p["source"]:
                    b["ack"] = {"by": p["by"], "at": event.at, "note": p.get("note")}
        elif event.kind == "hold_readings":
            for row in p["rows"]:
                target = holds.get(row["hold"])
                for b in (target["bindings"] if target else ()):
                    if b["source"] == row["source"] and (
                            b["reading"] is None or row["occurred_at"] >= b["reading"]["occurred_at"]):
                        b["reading"] = row
        elif event.kind == "hold_released" and hold:
            hold["released"] = {"by": event.actor, "at": event.at, "reason": p["reason"]}
    for hold in holds.values():
        for b in hold["bindings"]:
            reading = b["reading"]
            late = now - hold["at"] > RESPONSE_WINDOW
            if reading is not None:
                b["state"] = "confirmed" if reading["result"] == "held" else "unknown"
            elif b["ack"] is not None:
                b["state"] = "acknowledged"
            else:
                b["state"] = "unknown" if late else "requested"
            b["escalated"] = b["state"] == "unknown" and not hold["released"]
    return matters


def in_force(store, tenant_id: str, now: datetime) -> dict[str, list[dict]]:
    """Asset id to the holds on it that have not been released."""
    held: dict[str, list[dict]] = {}
    for matter in replay(store, tenant_id, now).values():
        for hold in matter["holds"]:
            if hold["released"] is None:
                held.setdefault(hold["asset_id"], []).append({**hold, "matter": matter["id"]})
    return held


class Preservation:
    def __init__(self, workspace) -> None:
        self.ws = workspace
        self.inv = workspace.inv
        self.store = workspace.inv.store

    # -- what every other service asks --

    def restricted(self, tenant_id: str, asset_id: str | None) -> bool:
        return bool(asset_id) and asset_id in in_force(self.store, tenant_id, self.inv.clock())

    def refuse_disposal(self, tenant_id: str, asset_id: str | None) -> None:
        """Called before anything of an asset's is handed off for disposal. The same on every plan."""
        if self.restricted(tenant_id, asset_id):
            raise CaseRefused("preservation_required",
                              f"{PRESERVE_TEXT} Nothing of this asset's is handed off for disposal, a retry "
                              "included. Stopping it and removing its access are not affected.")

    # -- shared --

    @staticmethod
    def _system(agent: Agent) -> SystemRef:
        from .compliance import Compliance
        return SystemRef(id=agent.id, key=agent.key, name=agent.display_name, lifecycle=Compliance._lifecycle(agent))

    def _hold(self, view: View, hold: dict) -> HoldView:
        agent = view.p.agents.get(hold["asset_id"])
        bindings = []
        for b in hold["bindings"]:
            reading = b["reading"]
            bindings.append(Binding(
                source=b["source"], custodian=b["custodian"], state=b["state"], requested_at=iso(hold["at"]),
                acknowledged_at=iso(b["ack"]["at"]) if b["ack"] else None,
                acknowledged_by=b["ack"]["by"] if b["ack"] else None,
                confirmed_at=reading["occurred_at"] if reading and reading["result"] == "held" else None,
                last_reading=reading["result"] if reading else None, escalated=b["escalated"],
                says=("No answer within the time allowed. Escalate to the custodian; this is not preserved."
                      if b["escalated"] and not reading else
                      "Its system could not be read. Not known." if reading and reading["result"] == "unreachable" else
                      "Its system reports it is not held." if reading and reading["result"] == "not_held" else
                      STATE_SAYS[b["state"]])))
        confirmed = sum(1 for b in bindings if b.state == "confirmed")
        if hold["released"]:
            says = "Released. Nothing was disposed of by the release, and nothing was approved by it."
        elif not bindings:
            says = "In force. No custodian is named, so nothing is confirmed."
        elif confirmed == len(bindings):
            says = f"In force. Confirmed by the system of each of {len(bindings)} custodians."
        else:
            says = (f"In force. Requested from {len(bindings)} custodians; {len(bindings) - confirmed} not confirmed "
                    "by their own system.")
        return HoldView(
            id=hold["id"], asset=self._system(agent) if agent and view.agent_visible(agent) else None,
            reference=reference(view.tenant.id, hold["asset_id"]), items=list(hold["items"]), basis=hold["basis"],
            state="released" if hold["released"] else "in_force", placed_at=iso(hold["at"]), placed_by=hold["by"],
            released_at=iso(hold["released"]["at"]) if hold["released"] else None,
            released_by=hold["released"]["by"] if hold["released"] else None,
            release_reason=hold["released"]["reason"] if hold["released"] else None,
            bindings=bindings, applied={"confirmed": confirmed, "of": len(bindings)}, says=says)

    def _matter(self, ctx: AuthContext, view: View, matter: dict) -> MatterView:
        holds = [self._hold(view, h) for h in matter["holds"]]
        words = {"matter_opened": "Matter opened", "hold_placed": "Hold placed",
                 "hold_acknowledged": "A custodian's acknowledgement recorded",
                 "hold_readings": "Readings imported", "hold_released": "Hold released"}
        manage = ctx.allows("matters.manage")
        return MatterView(
            id=matter["id"], number=matter["number"], reference=holds[0].reference if holds else None,
            title=matter["title"], opened_at=iso(matter["at"]), opened_by=matter["by"], as_of=iso(view.now),
            revision=len(matter["events"]), holds=holds,
            history=[{"at": iso(e.at), "by": e.actor, "text": words[e.kind]} for e in matter["events"]],
            can={"place_hold": manage, "record": manage and any(h.state == "in_force" for h in holds),
                 "release": manage and any(h.state == "in_force" for h in holds)} if not view.tenant.synthetic
            else {"place_hold": False, "record": False, "release": False})

    def _load(self, ctx: AuthContext, permission: str, matter_id) -> tuple[View, dict]:
        self.inv.require(ctx, permission)
        view = self.inv.view(ctx)
        matter = replay(self.store, view.tenant.id, view.now).get(matter_id) if valid_id(matter_id, "mtr") else None
        if matter is None:
            raise NotFound()
        return view, matter

    # -- reads --

    def constraints(self, ctx: AuthContext, asset_id: str) -> Constraints:
        view, an = self.ws._open(ctx)
        agent = self.ws._agent(view, asset_id)
        reasons = []
        if agent.id in in_force(self.store, view.tenant.id, view.now):
            # One reason and one reference, however many matters there are. Nothing here counts or names them.
            reasons.append(Reason(code="preservation_required", text=PRESERVE_TEXT, route="Legal",
                                  reference=reference(view.tenant.id, agent.id)))
        for item in an.exit_plan(agent).data_remaining:
            if item.observed_state == "not_observed":
                continue
            name = item.resource.display_name or item.resource.native.id
            reasons.append(Reason(code="unresolved_copy", route=item.resource.custodian or "Records",
                                  text=f"{name} can still be recovered and nobody has decided what happens to it."))
        return Constraints(
            asset=self._system(agent), as_of=iso(view.now), blocked=bool(reasons), reasons=reasons,
            says=("Nothing of this asset's may be disposed of while a reason is listed. Taking it out of service "
                  "and removing its access are not affected." if reasons else
                  "No restriction is recorded for this asset. That is not clearance to dispose of anything: "
                  "disposal has its own review."))

    def matters_list(self, ctx: AuthContext) -> MattersPage:
        self.inv.require(ctx, "matters.read")
        view = self.inv.view(ctx)
        rows = [self._matter(ctx, view, m) for m in replay(self.store, view.tenant.id, view.now).values()]
        return MattersPage(
            workspace=self.ws._workspace(view), matters=rows,
            can_open=ctx.allows("matters.manage") and not view.tenant.synthetic,
            says="Only counsel sees this list. Everyone else is told that preservation is required, with a routing "
                 "reference and nothing more. DeputyGuard preserves nothing itself: a hold here stops disposal in "
                 "this workspace and records what each custodian's system reported.")

    def matter_get(self, ctx: AuthContext, matter_id: str) -> MatterView:
        view, matter = self._load(ctx, "matters.read", matter_id)
        return self._matter(ctx, view, matter)

    # -- writes: counsel's, in the console or over REST, never an assistant's --

    def matter_open(self, ctx: AuthContext, title: str) -> MatterView:
        self.inv.require(ctx, "matters.manage")
        said = self.ws.typed_text(title, "title", 160)
        matter_id = open_matter(self.store, ctx.tenant_id, title=said, at=self.inv.clock(), actor=ctx.principal)
        return self.matter_get(ctx, matter_id)

    def hold_place(self, ctx: AuthContext, matter_id: str, asset_id: str, items: list, custodians: list,
                   basis: str | None = None) -> MatterView:
        view, matter = self._load(ctx, "matters.manage", matter_id)
        agent = self.ws._agent(view, asset_id)
        if not isinstance(items, list) or not 1 <= len(items) <= 8:
            raise InvalidRequest("Name between one and eight things to preserve.")
        kept = [self.ws.typed_text(i, "items", 80) for i in items]
        if not isinstance(custodians, list) or len(custodians) > 8:
            raise InvalidRequest("custodians must be a short list of {source, custodian}.")
        named, seen = [], set()
        for row in custodians:
            if not isinstance(row, dict) or set(row) != {"source", "custodian"}:
                raise InvalidRequest("Each custodian is {source, custodian}.")
            source = self.ws.typed_text(row["source"], "source", 80)
            if source in seen:
                raise InvalidRequest("Each system is named once.")
            seen.add(source)
            named.append({"source": source, "custodian": self.ws.typed_text(row["custodian"], "custodian", 80)})
        place_hold(self.store, view.tenant.id, matter["id"], asset_id=agent.id, items=kept, custodians=named,
                   at=self.inv.clock(), actor=ctx.principal,
                   basis=self.ws.typed_text(basis, "basis", 160, required=False))
        self.ws.notify.dispatch(view.tenant.id)
        return self.matter_get(ctx, matter_id)

    @staticmethod
    def _hold_of(matter: dict, hold_id) -> dict:
        hold = next((h for h in matter["holds"] if h["id"] == hold_id), None) if valid_id(hold_id, "hld") else None
        if hold is None:
            raise NotFound()
        return hold

    def hold_acknowledge(self, ctx: AuthContext, matter_id: str, hold_id: str, source: str, by: str,
                         note: str | None = None) -> MatterView:
        """What a custodian said. It is recorded as their word and never as a confirmation."""
        view, matter = self._load(ctx, "matters.manage", matter_id)
        hold = self._hold_of(matter, hold_id)
        if hold["released"]:
            raise CaseRefused("released", "This hold was released.")
        if source not in [b["source"] for b in hold["bindings"]]:
            raise InvalidRequest("That system is not named as a custodian of this hold.")
        self.store.append_event(view.tenant.id, "hold_acknowledged", subject=matter["id"], actor=ctx.principal,
                                at=self.inv.clock(), payload={
                                    "hold_id": hold["id"], "source": source,
                                    "by": self.ws.typed_text(by, "by", 80),
                                    "note": self.ws.typed_text(note, "note", 300, required=False)})
        return self.matter_get(ctx, matter_id)

    def hold_readings(self, ctx: AuthContext, matter_id: str, collected_at: str, rows: list) -> HoldReadings:
        """What each custodian's own system reported, imported as a file. Only that confirms a hold."""
        view, matter = self._load(ctx, "matters.manage", matter_id)
        try:
            collected = parse_timestamp(collected_at)
        except (ValueError, TypeError):
            raise InvalidRequest("collected_at must be an ISO 8601 timestamp with a timezone.") from None
        if collected > view.now:
            raise InvalidRequest("collected_at cannot be later than now.")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 200:
            raise InvalidRequest("rows must hold between 1 and 200 readings.")
        holds = {h["id"]: h for h in matter["holds"]}
        counted, rejected = [], []
        for index, row in enumerate(rows, start=1):
            def reject(reason: str) -> None:
                rejected.append({"row": index, "reason": reason})
            if not isinstance(row, dict) or not {"hold", "source", "result", "occurred_at"} <= set(row) \
                    or set(row) - {"hold", "source", "result", "occurred_at", "reported_by"}:
                reject("Not a reading: it needs hold, source, result and occurred_at.")
                continue
            hold = holds.get(row["hold"])
            if hold is None:
                reject("No hold with that identifier on this matter.")
                continue
            if row["source"] not in [b["source"] for b in hold["bindings"]]:
                reject("That system is not a custodian of this hold, so its reading counts for nothing here.")
                continue
            if row.get("reported_by", row["source"]) != row["source"]:
                reject("A reading counts only from the custodian's own system.")
                continue
            if row["result"] not in RESULTS:
                reject("result must be held, not_held or unreachable.")
                continue
            try:
                occurred = parse_timestamp(row["occurred_at"])
            except (ValueError, TypeError):
                reject("occurred_at must be an ISO 8601 timestamp with a timezone.")
                continue
            if occurred > collected or occurred < hold["at"]:
                reject("A reading from before the hold was placed, or from after it was collected, shows nothing.")
                continue
            counted.append({"hold": hold["id"], "source": row["source"], "result": row["result"],
                            "occurred_at": iso(occurred)})
        if counted:
            self.store.append_event(view.tenant.id, "hold_readings", subject=matter["id"], actor=ctx.principal,
                                    at=self.inv.clock(), payload={"collected_at": iso(collected), "rows": counted})
        return HoldReadings(counted=len(counted), rejected=rejected, matter=self.matter_get(ctx, matter_id))

    def hold_release(self, ctx: AuthContext, matter_id: str, hold_id: str, expected_revision: int,
                     reason: str) -> MatterView:
        """Counsel ends one hold, against the record as read. It disposes of nothing and approves nothing."""
        view, matter = self._load(ctx, "matters.manage", matter_id)
        hold = self._hold_of(matter, hold_id)
        if expected_revision != len(matter["events"]):
            raise StaleRevision()
        if hold["released"]:
            raise CaseRefused("released", "This hold was already released.")
        self.store.append_event(view.tenant.id, "hold_released", subject=matter["id"], actor=ctx.principal,
                                at=self.inv.clock(), payload={"hold_id": hold["id"],
                                                              "reason": self.ws.typed_text(reason, "reason", 300)})
        self.ws.notify.dispatch(view.tenant.id)
        return self.matter_get(ctx, matter_id)
