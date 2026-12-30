"""Preservation: a legal hold as its own record, across cases.

Counsel opens a matter and places a hold on an asset. From that moment nothing of that asset's is handed off for
disposal, a retry included, on any plan, until every hold on it has been released by someone who holds the legal
role. A hold returns nothing to service and approves nothing: stopping the asset and removing its access go on.

Two views of the same record, on purpose:

* Counsel reads the matter: its title, what each hold covers and, per custodian, whether preservation was
  requested, acknowledged, confirmed by the system itself, or is unknown.
* Everyone else reads one neutral sentence and a routing reference that is the same however many matters there
  are. A title, a count and a matter's identifier are not derivable from any other answer.

What a state means. A new hold starts at *not yet sent* for every custodian, because DeputyGuard tells nobody:
counsel copies the notice, sends it themselves and records that they did, how and when. *Told* and
*acknowledged* are what a person typed, shown as "entered by [name], not verified". *Confirmed* comes only from
a report that the custodian's own system made, imported as a file, and is shown with the file's name and who
uploaded it; no field lets a caller mark a hold as applied. A custodian that was told and has not answered is
*unknown* and an escalation, never "preserved".

A hold can cover several systems of this workspace and things that are not in its inventory at all: a person, a
mailbox, a vendor's logs. Only the systems are restricted here, because only they are in this workspace. A
matter can carry the date counsel learned of it, a description for counsel's own record and links to incidents.

This is a simulation. DeputyGuard preserves nothing in any other system, cannot stop deletion in another system
and tells nobody outside this console.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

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
KINDS = ("matter_opened", "hold_placed", "hold_acknowledged", "hold_readings", "hold_released", "hold_step",
         "matter_detailed", "matter_linked")
STATE_SAYS = {
    "not_sent": "Not yet sent. DeputyGuard sends nothing: copy the notice, send it yourself, then record that you "
                "did. Until then this custodian has not been told.",
    "requested": "Told, by a person's record. No answer yet.",
    "acknowledged": "The custodian says it is preserved. That is their word, entered by a person and not verified: "
                    "their own system has not confirmed it.",
    "confirmed": "Confirmed from an uploaded file: the custodian's own system reported it as held.",
    "unknown": "Not known. This is not preserved until the custodian's system says so.",
}
# How a person says they told somebody, or were told. A word from this list, never free text.
METHODS = {"email": "by email", "chat": "by chat message", "phone": "by phone", "in_person": "in person",
           "letter": "by letter", "ticket": "through a ticket", "other": "another way"}
STEPS = ("told", "acknowledged", "release_told")
# What a hold can name besides a system of this workspace. Nothing here is looked up anywhere.
SCOPE_KINDS = {"person": "Person", "mailbox": "Mailbox", "vendor_logs": "A vendor's logs", "messages": "Messages",
               "shared_folder": "Shared folder", "recipient_copy": "A recipient's copy", "other": "Something else"}
NOTHING_SENT = "DeputyGuard sent nothing and told nobody."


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
    contact: str | None = None       # where counsel reaches them, as counsel typed it. Nothing is sent to it.
    state: str                       # not_sent | requested | acknowledged | confirmed | unknown
    requested_at: str | None         # when a person says the custodian was told, if anyone has recorded it
    acknowledged_at: str | None
    acknowledged_by: str | None
    confirmed_at: str | None
    last_reading: str | None
    escalated: bool
    says: str
    # Each step as its own dated entry: who, how and when, and who recorded it. A typed entry is not verified.
    told: dict | None = None
    acknowledged: dict | None = None
    confirmed: dict | None = None
    release_told: dict | None = None
    notice: dict | None = None           # {key, text}: the hold notice to copy and send, while the hold is in force
    release_notice: dict | None = None   # {key, text}: the release notice to copy and send, once it is released


class HeldSystem(SystemRef):
    reference: str                   # what everyone else is given for this system


class HoldView(BaseModel):
    id: str
    asset: SystemRef | None          # the first system it covers, if it covers one this caller may see
    reference: str | None            # what everyone else is given for that system
    assets: list[HeldSystem] = []    # every system of this workspace it covers
    outside_view: int = 0            # systems it covers that this caller's view does not include
    scope: list[dict] = []           # what else it names: {kind, kind_words, name}
    covers_from: str | None = None
    covers_to: str | None = None
    instruction: str | None = None
    items: list[str]
    basis: str | None
    state: str                       # in_force | released
    placed_at: str
    placed_by: str
    placed: dict | None = None       # who placed it and when this computer stored it
    released_at: str | None
    released_by: str | None
    released: dict | None = None
    release_reason: str | None
    bindings: list[Binding]
    applied: dict                    # {confirmed, of}
    told: dict = {}                  # {told, of}
    others_see: str = ""
    says: str


class MatterView(BaseModel):
    id: str
    number: str
    reference: str | None            # the routing reference of the first asset it holds, as others see it
    title: str
    learned_on: str | None = None    # the day counsel learned of it, as counsel recorded it
    description: str | None = None   # for counsel's own record. Shown to counsel and to nobody else.
    incidents: list[dict] = []       # incidents counsel linked: {id, number}
    opened_at: str
    opened_by: str
    opened: dict | None = None
    as_of: str
    revision: int
    holds: list[HoldView]
    history: list[dict]
    chronology: list[dict] = []
    methods: list[dict] = []
    scope_kinds: list[dict] = []
    systems: list[dict] = []         # for the hold form: each system counsel may hold, with its purpose
    can: dict[str, bool]


class MatterLinks(BaseModel):
    as_of: str
    matters: list[dict]              # {id, number, title, holds_in_force, why}
    says: str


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


def place_hold(store, tenant_id: str, matter_id: str, *, asset_id: str | None, items: list[str],
               custodians: list[dict], at: datetime, actor: str, basis: str | None = None,
               asset_ids: list[str] | None = None, scope: list[dict] | None = None, covers_from: str | None = None,
               covers_to: str | None = None, instruction: str | None = None) -> str:
    count = len(store.events(tenant_id, "hold_placed")) + 1
    hold_id = make_id("hld", tenant_id, matter_id, str(count))
    systems = list(asset_ids) if asset_ids is not None else ([asset_id] if asset_id else [])
    store.append_event(tenant_id, "hold_placed", subject=matter_id, actor=actor, at=at, payload={
        "hold_id": hold_id, "asset_id": systems[0] if systems else None, "asset_ids": systems,
        "items": list(items), "custodians": list(custodians), "basis": basis, "scope": list(scope or []),
        "covers_from": covers_from, "covers_to": covers_to, "instruction": instruction})
    return hold_id


def _step(event) -> dict:
    """One step a person recorded about a custodian, with who stored it and when."""
    p = event.payload
    return {"step": p.get("step", "acknowledged"), "who": p.get("by"), "method": p.get("method"),
            "stated_at": p.get("stated_at"), "note": p.get("note"), "at": event.at, "event": event}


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
                                      "at": event.at, "by": event.actor, "holds": [], "events": [event],
                                      "learned_on": None, "description": None, "incidents": []}
            continue
        matter = matters.get(event.subject)
        if matter is None:
            continue
        matter["events"].append(event)
        if event.kind == "matter_detailed":
            matter["learned_on"], matter["description"] = p.get("learned_on"), p.get("description")
            continue
        if event.kind == "matter_linked":
            if p["incident_id"] not in matter["incidents"]:
                matter["incidents"].append(p["incident_id"])
            continue
        if event.kind == "hold_placed":
            systems = p.get("asset_ids")
            systems = list(systems) if systems is not None else ([p["asset_id"]] if p.get("asset_id") else [])
            hold = {"id": p["hold_id"], "asset_id": systems[0] if systems else None, "asset_ids": systems,
                    "items": p["items"], "basis": p.get("basis"), "scope": p.get("scope") or [],
                    "covers_from": p.get("covers_from"), "covers_to": p.get("covers_to"),
                    "instruction": p.get("instruction"), "event": event,
                    "at": event.at, "by": event.actor, "released": None,
                    "bindings": [{"source": c["source"], "custodian": c["custodian"], "contact": c.get("contact"),
                                  "told": None, "ack": None, "reading": None, "release_told": None}
                                 for c in p["custodians"]]}
            holds[hold["id"]] = hold
            matter["holds"].append(hold)
            continue
        hold = holds.get(p.get("hold_id")) if "hold_id" in p else None
        if event.kind in ("hold_acknowledged", "hold_step") and hold:
            entry = _step(event)
            for b in hold["bindings"]:
                if b["source"] == p["source"]:
                    b[{"told": "told", "acknowledged": "ack", "release_told": "release_told"}[entry["step"]]] = entry
        elif event.kind == "hold_readings":
            for row in p["rows"]:
                target = holds.get(row["hold"])
                for b in (target["bindings"] if target else ()):
                    if b["source"] == row["source"] and (
                            b["reading"] is None or row["occurred_at"] >= b["reading"]["occurred_at"]):
                        b["reading"] = {**row, "event": event}
        elif event.kind == "hold_released" and hold:
            hold["released"] = {"by": event.actor, "at": event.at, "reason": p["reason"], "event": event}
    for hold in holds.values():
        for b in hold["bindings"]:
            reading = b["reading"]
            told_at = _told_at(b)
            late = told_at is not None and now - told_at > RESPONSE_WINDOW
            if reading is not None:
                b["state"] = "confirmed" if reading["result"] == "held" else "unknown"
            elif b["ack"] is not None:
                b["state"] = "acknowledged"
            elif b["told"] is None:
                b["state"] = "not_sent"
            else:
                b["state"] = "unknown" if late else "requested"
            # Nobody told within the time allowed is as much an escalation as nobody answering.
            unsent_late = b["state"] == "not_sent" and now - hold["at"] > RESPONSE_WINDOW
            b["escalated"] = (b["state"] == "unknown" or unsent_late) and not hold["released"]
    return matters


def _told_at(binding: dict) -> datetime | None:
    """When a person says this custodian was told: the time they gave, or failing that when they recorded it."""
    told = binding["told"]
    if told is None:
        return None
    return parse_timestamp(told["stated_at"]) if told["stated_at"] else told["at"]


def in_force(store, tenant_id: str, now: datetime) -> dict[str, list[dict]]:
    """Asset id to the holds on it that have not been released."""
    held: dict[str, list[dict]] = {}
    for matter in replay(store, tenant_id, now).values():
        for hold in matter["holds"]:
            if hold["released"] is None:
                for asset_id in hold["asset_ids"]:
                    held.setdefault(asset_id, []).append({**hold, "matter": matter["id"]})
    return held


def notice_reference(tenant_id: str, hold: dict) -> str:
    """What a notice quotes: the reference everyone else is given, or one of the hold's own where it names no system."""
    if hold["asset_ids"]:
        return reference(tenant_id, hold["asset_ids"][0])
    return "HR-" + sha256(f"{tenant_id}\x1f{hold['id']}")[:6].upper()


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
                              f"{PRESERVE_TEXT} Nothing of this system's is handed off for disposal, a retry "
                              "included. Stopping it and removing its access are not affected.")

    # -- shared --

    @staticmethod
    def _system(agent: Agent) -> SystemRef:
        from .compliance import Compliance
        return SystemRef(id=agent.id, key=agent.key, name=agent.display_name, lifecycle=Compliance._lifecycle(agent))

    def _recorded(self, tenant_id: str, event) -> dict:
        return self.ws.ext("base").recorded(tenant_id, event).model_dump()

    def _entry(self, tenant_id: str, step: dict | None) -> dict | None:
        """One step a person typed. It says who typed it, and that nothing checked it."""
        if step is None:
            return None
        recorded = self._recorded(tenant_id, step["event"])
        return {"who": step["who"], "method": step["method"], "how": METHODS.get(step["method"]),
                "stated_at": step["stated_at"], "note": step["note"], "recorded": recorded, "verified": False,
                "says": f"Entered by {recorded['by_says']}, not verified."}

    @staticmethod
    def notice_key(hold: dict, source: str, release: bool = False) -> str:
        """What the message is filed under among the messages a person sends by hand."""
        return f"hold-{'release' if release else 'notice'}:{hold['id']}:{sha256(source)[:10]}"

    def notice_text(self, view: View, hold: dict, binding: dict, release: bool = False) -> str:
        """The words counsel copies and sends. The matter's title is never in them: a custodian needs the
        reference, what to keep and where, and nothing about why."""
        ref = notice_reference(view.tenant.id, hold)
        names = [a.display_name for a in (view.p.agents.get(i) for i in hold["asset_ids"])
                 if a is not None and view.agent_visible(a)]
        lines = [f"To: {binding['custodian']} ({binding['source']})", f"Reference: {ref}", ""]
        if release:
            # Everyone is given one reference for a system, so another hold still in force on the same system
            # carries the same one. This notice must not read as the end of that one.
            others = {h["id"] for i in hold["asset_ids"]
                      for h in in_force(self.store, view.tenant.id, view.now).get(i, []) if h["id"] != hold["id"]}
            if others:
                lines += [f"One preservation notice with reference {ref} is released as of "
                          f"{iso(hold['released']['at'])[:10]}. Another notice with the same reference is still in "
                          "force: keep everything that notice names, and do not treat the reference as released.",
                          "This release covers only what is listed here, where no other notice names it:"]
            else:
                lines += [f"The preservation notice with reference {ref} is released as of "
                          f"{iso(hold['released']['at'])[:10]}.",
                          "Your usual retention rules apply again to what it covered:"]
        else:
            lines += ["Please keep the following exactly as it is. Do not delete, overwrite or change it, and "
                      "pause any automatic deletion that would remove it:"]
        lines += [f"- {item}" for item in hold["items"]]
        if names:
            lines.append("Systems: " + "; ".join(names) + ".")
        if hold["scope"]:
            lines.append("Also covered: " + "; ".join(f"{SCOPE_KINDS[x['kind']]}: {x['name']}"
                                                       for x in hold["scope"]) + ".")
        if hold["covers_from"] or hold["covers_to"]:
            lines.append(f"Period covered: {hold['covers_from'] or 'the start'} to {hold['covers_to'] or 'today and onward'}.")
        if release:
            lines += ["", "This release approves no deletion. Please reply to say you have received it."]
        else:
            if hold["instruction"]:
                lines.append(f"Instruction: {hold['instruction']}")
            lines += ["", "Please reply to say you have received this and what you have done. The notice stays in "
                          "force until you are told in writing that it has been released."]
        return "\n".join(lines)

    def _held(self, tenant_id: str, agent: Agent) -> HeldSystem:
        return HeldSystem(**self._system(agent).model_dump(), reference=reference(tenant_id, agent.id))

    def _hold(self, view: View, hold: dict) -> HoldView:
        tenant_id = view.tenant.id
        found = [view.p.agents.get(i) for i in hold["asset_ids"]]
        systems = [self._held(tenant_id, a) for a in found if a is not None and view.agent_visible(a)]
        first = view.p.agents.get(hold["asset_id"]) if hold["asset_id"] else None
        released = hold["released"]
        bindings = []
        for b in hold["bindings"]:
            reading = b["reading"]
            told_at = _told_at(b)
            confirmed = None
            if reading and reading["result"] == "held":
                recorded = self._recorded(tenant_id, reading["event"])
                file = reading["event"].payload.get("file")
                confirmed = {"occurred_at": reading["occurred_at"], "file": file, "recorded": recorded,
                             "verified": True,
                             "says": (f"Confirmed from an uploaded file, {file}, uploaded by {recorded['by_says']}."
                                      if file else
                                      f"Confirmed from a report of the custodian's own system, imported by "
                                      f"{recorded['by_says']}. No file name was kept with it.")}
            if b["escalated"] and not reading and b["state"] == "not_sent":
                says = ("Nobody has recorded telling this custodian, and the time allowed has passed. This is not "
                        "preserved. " + STATE_SAYS["not_sent"])
            elif b["escalated"] and not reading:
                says = "No answer within the time allowed. Escalate to the custodian; this is not preserved."
            elif reading and reading["result"] == "unreachable":
                says = "Its system could not be read. Not known."
            elif reading and reading["result"] == "not_held":
                says = "Its system reports it is not held."
            else:
                says = STATE_SAYS[b["state"]]
            bindings.append(Binding(
                source=b["source"], custodian=b["custodian"], contact=b.get("contact"), state=b["state"],
                requested_at=iso(told_at) if told_at else None,
                acknowledged_at=iso(b["ack"]["at"]) if b["ack"] else None,
                acknowledged_by=b["ack"]["who"] if b["ack"] else None,
                confirmed_at=reading["occurred_at"] if reading and reading["result"] == "held" else None,
                last_reading=reading["result"] if reading else None, escalated=b["escalated"], says=says,
                told=self._entry(tenant_id, b["told"]), acknowledged=self._entry(tenant_id, b["ack"]),
                confirmed=confirmed, release_told=self._entry(tenant_id, b["release_told"]),
                notice=None if released else {"key": self.notice_key(hold, b["source"]),
                                              "text": self.notice_text(view, hold, b)},
                release_notice={"key": self.notice_key(hold, b["source"], True),
                                "text": self.notice_text(view, hold, b, True)} if released else None))
        confirmed = sum(1 for b in bindings if b.state == "confirmed")
        told = sum(1 for b in bindings if b.told is not None)
        if released:
            says = "Released. Nothing was disposed of by the release, and nothing was approved by it."
            waiting = sum(1 for b in bindings if b.release_told is None)
            if waiting:
                says += (f" {waiting} of {len(bindings)} custodians have no record of being told it is released: "
                         "copy the release notice, send it yourself and record that you did.")
        elif not bindings:
            says = "In force. No custodian is named, so nothing is confirmed."
        elif confirmed == len(bindings):
            says = f"In force. Confirmed by the system of each of {len(bindings)} custodians."
        else:
            says = (f"In force. {told} of {len(bindings)} custodians told, by a person's record; "
                    f"{len(bindings) - confirmed} not confirmed by their own system.")
        if hold["asset_ids"]:
            others = (f"Everyone else sees one sentence on each system this hold covers: \"{PRESERVE_TEXT}\" with a "
                      "reference. They do not see this matter, its title or how many matters there are.")
        else:
            others = ("This hold names no system of this workspace, so it restricts nothing in DeputyGuard. It is "
                      "counsel's record of what was asked of whom.")
        return HoldView(
            id=hold["id"], asset=self._system(first) if first and view.agent_visible(first) else None,
            reference=reference(tenant_id, hold["asset_id"]) if hold["asset_id"] else None,
            assets=systems, outside_view=len(hold["asset_ids"]) - len(systems),
            scope=[{"kind": x["kind"], "kind_words": SCOPE_KINDS[x["kind"]], "name": x["name"]}
                   for x in hold["scope"]],
            covers_from=hold["covers_from"], covers_to=hold["covers_to"], instruction=hold["instruction"],
            items=list(hold["items"]), basis=hold["basis"],
            state="released" if released else "in_force", placed_at=iso(hold["at"]), placed_by=hold["by"],
            placed=self._recorded(tenant_id, hold["event"]),
            released_at=iso(released["at"]) if released else None,
            released_by=released["by"] if released else None,
            released=self._recorded(tenant_id, released["event"]) if released else None,
            release_reason=released["reason"] if released else None,
            bindings=bindings, applied={"confirmed": confirmed, "of": len(bindings)},
            told={"told": told, "of": len(bindings)}, others_see=others, says=says)

    def _chronology(self, view: View, matter: dict) -> list[dict]:
        """Everything recorded on a matter, oldest first, each with who stored it and when."""
        tenant_id = view.tenant.id
        holds = {h["id"]: h for h in matter["holds"]}
        numbers = self._incident_numbers(tenant_id)
        rows = []

        def what(hold: dict) -> str:
            names = [a.display_name for a in (view.p.agents.get(i) for i in hold["asset_ids"])
                     if a is not None and view.agent_visible(a)]
            names += [x["name"] for x in hold["scope"]]
            return ", ".join(names) or "systems outside your view"

        for event in matter["events"]:
            p = event.payload
            recorded = self._recorded(tenant_id, event)
            row = {"at": recorded["at"], "who": recorded["by_says"], "recorded_at": recorded["recorded_at"],
                   "source": None, "href": None}
            hold = holds.get(p.get("hold_id"))
            if event.kind == "matter_opened":
                row.update(kind="decision", text=f"Matter {matter['number']} opened.")
            elif event.kind == "matter_detailed":
                row.update(kind="fact", text="Counsel recorded when they learned of the matter and a description.")
            elif event.kind == "matter_linked":
                row.update(kind="fact", text=f"Linked to incident {numbers.get(p['incident_id'], 'on record')}.",
                           href=f"/incident/{p['incident_id']}")
            elif event.kind == "hold_placed" and hold:
                row.update(kind="decision", text=f"Hold placed on {what(hold)}.")
            elif event.kind in ("hold_step", "hold_acknowledged") and hold:
                step = p.get("step", "acknowledged")
                custodian = next((b["custodian"] for b in hold["bindings"] if b["source"] == p["source"]), p["source"])
                how = METHODS.get(p.get("method"))
                said = {"told": f"{custodian} ({p['source']}) was told of the hold{', ' + how if how else ''}",
                        "acknowledged": f"{custodian} ({p['source']}) said it is preserved{', ' + how if how else ''}",
                        "release_told": f"{custodian} ({p['source']}) was told the hold is released"
                                        f"{', ' + how if how else ''}"}[step]
                row.update(kind="handoff" if step != "acknowledged" else "fact",
                           text=f"{said}. Entered by a person, not verified.", source="a person's record")
                if p.get("stated_at"):
                    row["at"] = p["stated_at"]
            elif event.kind == "hold_readings":
                file = p.get("file")
                held = sum(1 for r in p["rows"] if r["result"] == "held")
                row.update(kind="evidence", source=f"uploaded file {file}" if file else "an imported report",
                           text=f"Reports from custodians' systems imported: {len(p['rows'])} counted, {held} "
                                "reporting the material held.")
            elif event.kind == "hold_released" and hold:
                row.update(kind="decision", text=f"Hold on {what(hold)} released. Reason given: {p['reason']}")
            else:
                continue
            rows.append(row)
        if matter["learned_on"]:
            rows.append({"at": f"{matter['learned_on']}T12:00:00Z", "kind": "fact", "who": None, "href": None,
                         "text": "The day counsel learned of the matter, as counsel recorded it. No time of day "
                                 "was recorded.", "source": "counsel's record", "recorded_at": None})
        for hold in matter["holds"]:
            if hold["released"]:
                continue
            for b in hold["bindings"]:
                told_at = _told_at(b)
                if b["state"] in ("requested", "unknown") and told_at and not b["reading"] and not b["ack"]:
                    rows.append({"at": iso(told_at + RESPONSE_WINDOW), "kind": "due", "who": None, "href": None,
                                 "text": f"An answer from {b['custodian']} ({b['source']}) is due by this "
                                         "workspace's own rule of 48 hours. Not a legal deadline.",
                                 "source": None, "recorded_at": None})
        rows.sort(key=lambda r: r["at"])
        return rows

    def _incident_numbers(self, tenant_id: str) -> dict[str, str]:
        from . import clocks
        return {i: inc["number"] for i, inc in clocks.incidents(self.store, tenant_id).items()}

    def _matter(self, ctx: AuthContext, view: View, matter: dict) -> MatterView:
        holds = [self._hold(view, h) for h in matter["holds"]]
        words = {"matter_opened": "Matter opened", "hold_placed": "Hold placed",
                 "hold_acknowledged": "A custodian's acknowledgement recorded",
                 "hold_step": "A step with a custodian recorded", "matter_detailed": "Details recorded",
                 "matter_linked": "Linked to an incident",
                 "hold_readings": "System reports imported", "hold_released": "Hold released"}
        manage = ctx.allows("matters.manage") and not view.tenant.synthetic
        numbers = self._incident_numbers(view.tenant.id)
        return MatterView(
            id=matter["id"], number=matter["number"],
            reference=next((h.reference for h in holds if h.reference), None),
            title=matter["title"], learned_on=matter["learned_on"], description=matter["description"],
            incidents=[{"id": i, "number": numbers[i]} for i in matter["incidents"] if i in numbers],
            opened_at=iso(matter["at"]), opened_by=matter["by"],
            opened=self._recorded(view.tenant.id, matter["events"][0]), as_of=iso(view.now),
            revision=len(matter["events"]), holds=holds,
            history=[{"at": iso(e.at), "by": e.actor, "text": words[e.kind]} for e in matter["events"]],
            chronology=self._chronology(view, matter),
            methods=[{"key": k, "words": v} for k, v in METHODS.items()],
            scope_kinds=[{"key": k, "words": v} for k, v in SCOPE_KINDS.items()],
            systems=[{"id": a.id, "key": a.key, "name": a.display_name or a.key, "purpose": a.purpose}
                     for a in sorted(view.agents(), key=lambda a: ((a.display_name or a.key or "").casefold(), a.id))
                     if a.key] if manage else [],
            can={"place_hold": manage, "record": manage and bool(holds),
                 "release": manage and any(h.state == "in_force" for h in holds), "detail": manage,
                 "link": manage and ctx.allows("incidents.read")})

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
            says=("Nothing of this system's may be disposed of while a reason is listed. Taking it out of service "
                  "and removing its access are not affected." if reasons else
                  "No restriction is recorded for this system. That is not clearance to dispose of anything: "
                  "disposal has its own decision."))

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

    def _things(self, items) -> list[str]:
        if not isinstance(items, list) or not 1 <= len(items) <= 8:
            raise InvalidRequest("Name between one and eight things to preserve.")
        return [self.ws.typed_text(i, "items", 80) for i in items]

    def _custodians(self, custodians, limit: int = 8) -> list[dict]:
        if not isinstance(custodians, list) or len(custodians) > limit:
            raise InvalidRequest("custodians must be a short list of {source, custodian}.")
        named, seen = [], set()
        for row in custodians:
            if not isinstance(row, dict) or not {"source", "custodian"} <= set(row) \
                    or set(row) - {"source", "custodian", "contact"}:
                raise InvalidRequest("Each custodian is {source, custodian}, with a contact if you have one.")
            source = self.ws.typed_text(row["source"], "source", 80)
            if source in seen:
                raise InvalidRequest("Each system is named once.")
            seen.add(source)
            named.append({"source": source, "custodian": self.ws.typed_text(row["custodian"], "custodian", 80),
                          "contact": self.ws.typed_text(row.get("contact"), "contact", 120, required=False)})
        return named

    def hold_place(self, ctx: AuthContext, matter_id: str, asset_id: str, items: list, custodians: list,
                   basis: str | None = None) -> MatterView:
        view, matter = self._load(ctx, "matters.manage", matter_id)
        agent = self.ws._agent(view, asset_id)
        kept = self._things(items)
        named = self._custodians(custodians)
        place_hold(self.store, view.tenant.id, matter["id"], asset_id=agent.id, items=kept, custodians=named,
                   at=self.inv.clock(), actor=ctx.principal,
                   basis=self.ws.typed_text(basis, "basis", 160, required=False))
        self.ws.notify.dispatch(view.tenant.id)
        return self.matter_get(ctx, matter_id)

    @staticmethod
    def _day(value, name: str) -> str | None:
        if value in (None, ""):
            return None
        try:
            return date.fromisoformat(value).isoformat() if isinstance(value, str) and len(value) == 10 else 1 / 0
        except (ValueError, ZeroDivisionError):
            raise InvalidRequest(f"{name} must be a date such as 2026-11-30.") from None

    def hold_place_scoped(self, ctx: AuthContext, matter_id: str, items: list, custodians: list,
                          asset_ids: list | None = None, scope: list | None = None, covers_from: str | None = None,
                          covers_to: str | None = None, instruction: str | None = None,
                          basis: str | None = None) -> MatterView:
        """A hold over several systems, and over things this workspace has no record of: a person, a mailbox, a
        vendor's logs. Only the systems are restricted here. Everything else is counsel's record of what was asked."""
        view, matter = self._load(ctx, "matters.manage", matter_id)
        if not isinstance(asset_ids or [], list) or len(asset_ids or []) > 12:
            raise InvalidRequest("asset_ids must be a list of at most twelve systems.")
        systems = []
        for asset_id in asset_ids or []:
            agent = self.ws._agent(view, asset_id)
            if agent.id not in systems:
                systems.append(agent.id)
        if not isinstance(scope or [], list) or len(scope or []) > 12:
            raise InvalidRequest("scope must be a list of at most twelve named things.")
        named_scope = []
        for row in scope or []:
            if not isinstance(row, dict) or set(row) != {"kind", "name"} or row["kind"] not in SCOPE_KINDS:
                raise InvalidRequest("Each scope item is {kind, name}; kind is one of "
                                     + ", ".join(SCOPE_KINDS) + ".")
            named_scope.append({"kind": row["kind"], "name": self.ws.typed_text(row["name"], "name", 120)})
        if not systems and not named_scope:
            raise InvalidRequest("Name at least one system, or one thing outside this workspace's inventory.")
        start, finish = self._day(covers_from, "covers_from"), self._day(covers_to, "covers_to")
        if start and finish and start > finish:
            raise InvalidRequest("covers_from cannot be later than covers_to.")
        place_hold(self.store, view.tenant.id, matter["id"], asset_id=None, asset_ids=systems,
                   items=self._things(items), custodians=self._custodians(custodians, 12), at=self.inv.clock(),
                   actor=ctx.principal, basis=self.ws.typed_text(basis, "basis", 160, required=False),
                   scope=named_scope, covers_from=start, covers_to=finish,
                   instruction=self.ws.typed_text(instruction, "instruction", 400, required=False))
        self.ws.notify.dispatch(view.tenant.id)
        return self.matter_get(ctx, matter_id)

    def custodian_step(self, ctx: AuthContext, matter_id: str, hold_id: str, source: str, step: str,
                       by: str | None = None, method: str | None = None, at: str | None = None,
                       note: str | None = None) -> MatterView:
        """A person records that a custodian was told, answered, or was told of the release: who, how and when.
        It is their word. Nothing was sent by DeputyGuard, and no step here confirms that anything is preserved."""
        view, matter = self._load(ctx, "matters.manage", matter_id)
        hold = self._hold_of(matter, hold_id)
        if step not in STEPS:
            raise InvalidRequest("step must be told, acknowledged or release_told.")
        binding = next((b for b in hold["bindings"] if b["source"] == source), None)
        if binding is None:
            raise InvalidRequest("That system is not named as a custodian of this hold.")
        if step == "release_told" and not hold["released"]:
            raise CaseRefused("in_force", "This hold is in force. A release is told only after counsel releases it.")
        if step != "release_told" and hold["released"]:
            raise CaseRefused("released", "This hold was released.")
        if step == "acknowledged" and binding["told"] is None:
            raise CaseRefused("not_told", "Nobody has recorded telling this custodian. Record that first, with who "
                                          "told them, how and when.")
        if method not in METHODS:
            raise InvalidRequest("method must be one of " + ", ".join(METHODS) + ".")
        stated = None
        if at not in (None, ""):
            try:
                when = parse_timestamp(at)
            except (ValueError, TypeError):
                raise InvalidRequest("at must be an ISO 8601 timestamp with a timezone.") from None
            if when > view.now:
                raise InvalidRequest("at cannot be later than now.")
            stated = iso(when)
        who = self.ws.typed_text(by, "by", 80, required=False) or \
            (binding["custodian"] if step == "acknowledged" else self.ws.ext("base").who(view.tenant.id, ctx.principal))
        self.store.append_event(view.tenant.id, "hold_step", subject=matter["id"], actor=ctx.principal,
                                at=self.inv.clock(), payload={
                                    "hold_id": hold["id"], "source": source, "step": step, "by": who,
                                    "method": method, "stated_at": stated,
                                    "note": self.ws.typed_text(note, "note", 300, required=False)})
        return self.matter_get(ctx, matter_id)

    def matter_detail(self, ctx: AuthContext, matter_id: str, learned_on: str | None = None,
                      description: str | None = None) -> MatterView:
        """When counsel learned of the matter, and a description for counsel's own record. Counsel reads both;
        nobody else is shown either."""
        view, matter = self._load(ctx, "matters.manage", matter_id)
        day = self._day(learned_on, "learned_on")
        if day and day > view.now.date().isoformat():
            raise InvalidRequest("learned_on cannot be later than today.")
        said = self.ws.typed_text(description, "description", 600, required=False)
        if day is None and said is None:
            raise InvalidRequest("Give the date you learned of the matter, a description, or both.")
        self.store.append_event(view.tenant.id, "matter_detailed", subject=matter["id"], actor=ctx.principal,
                                at=self.inv.clock(), payload={
                                    "learned_on": day or matter["learned_on"],
                                    "description": said or matter["description"]})
        return self.matter_get(ctx, matter_id)

    def matter_link(self, ctx: AuthContext, matter_id: str, incident_id: str) -> MatterView:
        """Counsel ties a matter to an incident. The link is counsel's: the incident shows nothing of it to
        anybody who cannot read matters."""
        view, matter = self._load(ctx, "matters.manage", matter_id)
        self.inv.require(ctx, "incidents.read")
        if not valid_id(incident_id, "inc") or incident_id not in self._incident_numbers(view.tenant.id):
            raise NotFound()
        if incident_id in matter["incidents"]:
            raise CaseRefused("linked", "This matter is already linked to that incident.")
        self.store.append_event(view.tenant.id, "matter_linked", subject=matter["id"], actor=ctx.principal,
                                at=self.inv.clock(), payload={"incident_id": incident_id})
        return self.matter_get(ctx, matter_id)

    def _brief(self, view: View, matter: dict, reason: str) -> dict:
        in_force = sum(1 for h in matter["holds"] if not h["released"])
        return {"id": matter["id"], "number": matter["number"], "title": matter["title"],
                "holds_in_force": in_force, "why": reason}

    def incident_matters(self, ctx: AuthContext, incident_id: str) -> MatterLinks:
        """The matters counsel linked to an incident. Counsel only: for everyone else the answer is a refusal
        that is the same whether a link exists or not."""
        self.inv.require(ctx, "matters.read")
        view = self.inv.view(ctx)
        if not valid_id(incident_id, "inc") or incident_id not in self._incident_numbers(view.tenant.id):
            raise NotFound()
        found = [self._brief(view, m, "Linked by counsel")
                 for m in replay(self.store, view.tenant.id, view.now).values() if incident_id in m["incidents"]]
        return MatterLinks(as_of=iso(view.now), matters=found,
                           says="Only counsel sees this. Nobody else is told whether an incident has a matter.")

    def asset_matters(self, ctx: AuthContext, asset_id: str) -> MatterLinks:
        """The matters whose holds cover a system, in force or released. Counsel only."""
        self.inv.require(ctx, "matters.read")
        view, _ = self.ws._open(ctx)
        agent = self.ws._agent(view, asset_id)
        found = []
        for matter in replay(self.store, view.tenant.id, view.now).values():
            holds = [h for h in matter["holds"] if agent.id in h["asset_ids"]]
            if holds:
                live = sum(1 for h in holds if not h["released"])
                found.append(self._brief(view, matter, f"{live} hold{'s' if live != 1 else ''} in force on this "
                                                       "system" if live else "A released hold covered this system"))
        return MatterLinks(as_of=iso(view.now), matters=found,
                           says="Only counsel sees this. Everyone else sees one sentence and a reference on the "
                                "system, however many matters there are.")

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
        # The older path. It keeps working, and reads as what it is: a custodian's word that somebody typed.
        self.store.append_event(view.tenant.id, "hold_acknowledged", subject=matter["id"], actor=ctx.principal,
                                at=self.inv.clock(), payload={
                                    "hold_id": hold["id"], "source": source,
                                    "by": self.ws.typed_text(by, "by", 80),
                                    "note": self.ws.typed_text(note, "note", 300, required=False)})
        return self.matter_get(ctx, matter_id)

    def hold_readings(self, ctx: AuthContext, matter_id: str, collected_at: str, rows: list,
                      file: str | None = None) -> HoldReadings:
        """What each custodian's own system reported, imported as a file. Only that confirms a hold. ``file`` is
        the name of the file it was read from, kept so the confirmation can say where it came from."""
        view, matter = self._load(ctx, "matters.manage", matter_id)
        name = self.ws.typed_text(file, "file", 120, required=False)
        try:
            collected = parse_timestamp(collected_at)
        except (ValueError, TypeError):
            raise InvalidRequest("collected_at must be an ISO 8601 timestamp with a timezone.") from None
        if collected > view.now:
            raise InvalidRequest("collected_at cannot be later than now.")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 200:
            raise InvalidRequest("rows must hold between 1 and 200 reports.")
        holds = {h["id"]: h for h in matter["holds"]}
        counted, rejected = [], []
        for index, row in enumerate(rows, start=1):
            def reject(reason: str) -> None:
                rejected.append({"row": index, "reason": reason})
            if not isinstance(row, dict) or not {"hold", "source", "result", "occurred_at"} <= set(row) \
                    or set(row) - {"hold", "source", "result", "occurred_at", "reported_by"}:
                reject("Not a report from a system: it needs hold, source, result and occurred_at.")
                continue
            hold = holds.get(row["hold"])
            if hold is None:
                reject("No hold with that identifier on this matter.")
                continue
            if row["source"] not in [b["source"] for b in hold["bindings"]]:
                reject("That system is not a custodian of this hold, so its report counts for nothing here.")
                continue
            if row.get("reported_by", row["source"]) != row["source"]:
                reject("A report counts only from the custodian's own system.")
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
                reject("A report from before the hold was placed, or from after it was collected, shows nothing.")
                continue
            counted.append({"hold": hold["id"], "source": row["source"], "result": row["result"],
                            "occurred_at": iso(occurred)})
        if counted:
            self.store.append_event(view.tenant.id, "hold_readings", subject=matter["id"], actor=ctx.principal,
                                    at=self.inv.clock(), payload={"collected_at": iso(collected), "rows": counted,
                                                                  "file": name})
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
