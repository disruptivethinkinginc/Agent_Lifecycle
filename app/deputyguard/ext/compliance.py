"""Reviews, samples, evidence gaps and what is handed to an examiner.

Gap package ``compliance``. The sampling, the retest and the richer trace live in the modules they extend
(``examinations``, ``compliance``, ``reports``). This module keeps the records that are new:

* where a review's **population** comes from, what a person stated is outside it, and a count from the business
  system that a person typed in to reconcile against. A typed count is "entered by [name], not verified";
* what a person **looked up** behind a decision's reference and typed in. It is shown beside the link and never
  turns a missing link into one that is on record;
* an **assurance evidence** register: where the evidence of testing and of oversight is kept, who owes what is not
  on record yet, and by when. It holds a reference to each document and never the document;
* a **service provider** record: what each provides, where its contract is kept, its incident-notice terms as a
  person read them, and its last due diligence;
* a **release record**: that a named person handed something over, to whom, in what form, with a fingerprint of
  what DeputyGuard held then. DeputyGuard sends nothing: the record is of what a person did;
* a time-bound **audit room**: an auditor's sign-in reads one review until a date and nothing of the others.

Nothing here is a legal conclusion, no row of a register is met by default, nothing is sent to anyone and no
simulated gate is a production control.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime

from pydantic import BaseModel

from ..authz import AuthContext
from ..domain import Capability, canonical_json, iso, make_id, sha256
from ..errors import CaseRefused, Forbidden, InvalidRequest, NotFound
from ..opkit import Operation, Param, Setting  # noqa: F401  (what a package declares with)
from ..service import valid_id

NAME = "compliance"
# An internal auditor signs the independent retest of a fix. Nobody who opened, decided or closed the case can.
GRANTS: dict[str, frozenset[str]] = {"auditor": frozenset({"audit.retest"})}
SETTINGS: tuple[Setting, ...] = ()

LOOKUP_LINKS = ("model_revision", "vendor_revision", "human_review", "reason", "notice_reference")
REVIEW_OUTCOMES = {"agreed": "agreed with the system", "changed": "changed the outcome",
                   "overrode": "overrode the system"}
# What is asked for about one system, and about the organisation's own oversight. Names of kinds of evidence,
# not requirements: which of them a rule asks for is for a named person to decide.
TESTING = {"validation": "Validation before release", "bias_testing": "Testing for unfair outcomes",
           "drift_monitoring": "Monitoring for drift and performance"}
OVERSIGHT = {"policy_approval": "Approval of the policy by the senior governing body",
             "annual_report": "The yearly report to the board or senior officer",
             "training": "Training completed by staff"}
RELEASE_KINDS = {"report": "Report preview", "sample": "Frozen sample", "review": "Review",
                 "decision": "Decision sheet"}
RELEASE_FORMATS = {"print": "Printed", "pdf": "Saved as PDF from the browser", "csv": "Spreadsheet (CSV)",
                   "text": "Text file"}
NOT_VERIFIED = "Entered by {who}, not verified"


def owed_at(kind: str, asset_id: str | None) -> str:
    """The control for one piece of evidence on the evidence page: what a link to it lands on."""
    return f"owed-{kind.replace('_', '-')}-{asset_id.split('_')[1][:12] if asset_id else 'organisation'}"


ROOM_ID = re.compile(r"arm_[0-9a-f]{20}")         # this package's own identifier, checked here


# --- models ---------------------------------------------------------------------------------------------------------

class Space(BaseModel):
    id: str
    label: str
    synthetic: bool


class DecisionPopulation(BaseModel):
    workspace: Space
    exam: dict
    as_of: str
    rule: str                        # how a decision comes to be in the population, in one sentence
    period: list[str]
    sources: list[dict]              # {label, owner, status, last_complete_at}
    in_source: int
    in_period: int
    outside_period: int
    sampled: int
    not_sampled: int
    snapshot: str | None
    by_activity: dict[str, int]
    by_outcome: dict[str, int]
    by_system: list[dict]            # {name, key, decisions}
    silent_systems: list[dict]       # in the register, with no decision in the period: {name, key, lifecycle}
    outside: list[str]               # what this count does not cover, worked out from the sources
    stated: dict | None              # what a person stated is covered and is outside: entered, not verified
    reconciliation: dict             # {state: not_recorded | matches | differs, ...}
    can: dict[str, bool]
    says: str


class AssetDecisions(BaseModel):
    workspace: Space
    asset: dict
    as_of: str
    total: int
    matching: int
    decisions: list[dict]
    readable: bool
    says: str


class AssurancePage(BaseModel):
    workspace: Space
    as_of: str
    testing: list[dict]
    oversight: list[dict]
    owed: list[dict]                 # every row that is not on record: who owes it, by when, or that nobody was asked
    summary: dict
    kinds: dict
    systems: list[dict]
    scope_says: str
    can: dict[str, bool]
    says: str


class ProvidersPage(BaseModel):
    workspace: Space
    as_of: str
    providers: list[dict]
    named_by_sources: list[dict]     # named by a source, with no provider record yet
    can: dict[str, bool]
    says: str


class ReleasesPage(BaseModel):
    workspace: Space
    releases: list[dict]
    kinds: dict
    formats: dict
    can: dict[str, bool]
    says: str


class RoomsPage(BaseModel):
    workspace: Space
    as_of: str
    rooms: list[dict]
    auditors: list[dict]             # sign-ins that could be given a room: members with the auditor's role
    mine: dict | None                # for a sign-in that is in a room: what it may read, and until when
    can: dict[str, bool]
    says: str


# --- the service ----------------------------------------------------------------------------------------------------

class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace                  # the workspace service: views, analysis, the other parts
        self.inv = workspace.inv             # the inventory service: store, clock, plan checks
        self.store = workspace.inv.store

    # -- shared --

    @property
    def reads(self):
        return self.ws.compliance

    def _space(self, view) -> Space:
        return Space(id=view.tenant.id, label=view.tenant.label, synthetic=view.tenant.synthetic)

    def _who(self, tenant_id: str, key: str, name: str | None = None) -> str:
        return self.ws.ext("base").who(tenant_id, key, name)

    def _stamp(self, tenant_id: str, event) -> dict:
        return {"by": event.actor, "by_says": self._who(tenant_id, event.actor, event.actor_name),
                "at": iso(event.at), "recorded_at": iso(event.recorded_at) if event.recorded_at else None}

    def _entered(self, tenant_id: str, event) -> dict:
        stamp = self._stamp(tenant_id, event)
        return {**stamp, "basis": NOT_VERIFIED.format(who=stamp["by_says"])}

    @staticmethod
    def _past_date(value, name: str, today: date) -> str:
        try:
            chosen = date.fromisoformat(value) if isinstance(value, str) and len(value) == 10 else None
        except ValueError:
            chosen = None
        if chosen is None or chosen > today:
            raise InvalidRequest(f"{name} must be a date (YYYY-MM-DD) that is not in the future.")
        return chosen.isoformat()

    # -- audit rooms: an auditor's sign-in, one review, until a date ---------------------------------------------

    def _rooms(self, tenant_id: str, today: date) -> list[dict]:
        rooms: dict[str, dict] = {}
        for event in self.store.events(tenant_id):
            if event.kind == "audit_room_opened":
                rooms[event.subject] = {**event.payload, "id": event.subject, "opened": event, "closed": None}
            elif event.kind == "audit_room_closed" and event.subject in rooms:
                rooms[event.subject]["closed"] = event
        for room in rooms.values():
            room["state"] = ("closed" if room["closed"] else
                             "ended" if today > date.fromisoformat(room["ends_on"]) else "open")
        return list(rooms.values())

    def _mine(self, ctx: AuthContext, today: date) -> list[dict]:
        return [room for room in self._rooms(ctx.tenant_id, today) if room["member"] == ctx.principal]

    def room_allows(self, ctx: AuthContext, now: datetime, exam_id: str) -> bool:
        """Whether this sign-in may read this review. A sign-in that was never given a room is not limited by one."""
        mine = self._mine(ctx, now.date())
        return not mine or any(room["exam_id"] == exam_id and room["state"] == "open" for room in mine)

    def room_admits(self, ctx: AuthContext, now: datetime, exam_id: str) -> None:
        mine = self._mine(ctx, now.date())
        if not mine or any(room["exam_id"] == exam_id and room["state"] == "open" for room in mine):
            return
        over = [room for room in mine if room["exam_id"] == exam_id]
        if over:
            last = over[-1]
            raise Forbidden(f"The audit room for this examination {'was closed' if last['closed'] else 'ended'} on "
                            f"{iso(last['closed'].at)[:10] if last['closed'] else last['ends_on']}. Ask the "
                            "compliance officer to open another.")
        raise NotFound()                     # a review outside the room looks the same as one that does not exist

    def room_admits_decision(self, view, day: str) -> None:
        mine = self._mine(view.ctx, view.now.date())
        if not mine:
            return
        exams = self.reads._exams(view.tenant.id)
        for room in mine:
            payload = exams.get(room["exam_id"], ({}, None))[0]
            if room["state"] == "open" and payload and payload["period_start"] <= day <= payload["period_end"]:
                return
        raise NotFound()

    def room_scope(self, ctx: AuthContext, now: datetime) -> set[str] | None:
        """The reviews a sign-in in a room may read, or None for a sign-in no room limits."""
        mine = self._mine(ctx, now.date())
        return {room["exam_id"] for room in mine if room["state"] == "open"} if mine else None

    def _room_row(self, tenant_id: str, room: dict, exams: dict) -> dict:
        payload = exams.get(room["exam_id"], ({}, None))[0]
        closed = room["closed"]
        return {"id": room["id"], "number": room["number"], "member": room["member"],
                "member_says": self._who(tenant_id, room["member"]),
                "exam": {"id": room["exam_id"], "ref": payload.get("ref"), "title": payload.get("title")},
                "ends_on": room["ends_on"], "state": room["state"], "opened": self._stamp(tenant_id, room["opened"]),
                "closed": self._stamp(tenant_id, closed) if closed else None,
                "says": {"open": f"Open. Reading ends after {room['ends_on']}.",
                         "ended": f"Ended on {room['ends_on']}. This sign-in reads no examination now.",
                         "closed": "Closed early by a person. This sign-in reads no examination now."}[room["state"]]}

    def audit_rooms_list(self, ctx: AuthContext) -> RoomsPage:
        view = self.reads._view(ctx, "compliance.read")
        tenant_id, today = view.tenant.id, view.now.date()
        exams = self.reads._exams(tenant_id)
        manage = ctx.allows("compliance.manage")
        every = self._rooms(tenant_id, today)
        own = [room for room in every if room["member"] == ctx.principal]
        shown = every if manage else own
        live = [room for room in own if room["state"] == "open"]
        members = self.store.members(tenant_id)
        return RoomsPage(
            workspace=self._space(view), as_of=iso(view.now),
            rooms=[self._room_row(tenant_id, room, exams) for room in reversed(shown)],
            auditors=[{"key": key, "says": self._who(tenant_id, key)} for key, role in sorted(members.items())
                      if role == "auditor"] if manage else [],
            mine=None if not own else {
                "reviews": [exams[room["exam_id"]][0]["ref"] for room in live if room["exam_id"] in exams],
                "until": max((room["ends_on"] for room in live), default=None),
                "says": ("You are reading through an audit room: " + ", ".join(
                    f"{exams[room['exam_id']][0]['ref']} until {room['ends_on']}" for room in live
                    if room["exam_id"] in exams) + ". The other examinations of this workspace are not shown to you.")
                if live else "Your audit room has ended. Ask the compliance officer to open another."},
            can={"open": manage and not view.tenant.synthetic},
            says="An audit room lets an auditor's sign-in read one examination until a date. Inside it they read that "
                 "examination, its samples, its decisions, its cases and its previews. After the date, or when a person "
                 "closes the room, that sign-in reads no examination at all. The inventory stays readable, as for every "
                 "member. A sign-in is still a local stand-in here, not authentication.")

    def audit_room_open(self, ctx: AuthContext, member: str, exam_id: str, ends_on: str) -> RoomsPage:
        view = self.reads._view(ctx, "compliance.manage")
        tenant_id = view.tenant.id
        self.reads._exam(view, exam_id)
        if self.store.members(tenant_id).get(member) != "auditor":
            raise InvalidRequest("member must be a sign-in that is in this workspace as an auditor.")
        until = self.ws.future_date(ends_on, "ends_on")
        number = len(self.store.events(tenant_id, "audit_room_opened")) + 1
        self.store.append_event(tenant_id, "audit_room_opened", actor=ctx.principal, at=self.inv.clock(),
                                subject=make_id("arm", tenant_id, str(number)),
                                payload={"number": f"AR-{number:03d}", "member": member, "exam_id": exam_id,
                                         "ends_on": until})
        return self.audit_rooms_list(ctx)

    def audit_room_close(self, ctx: AuthContext, room_id: str) -> RoomsPage:
        view = self.reads._view(ctx, "compliance.manage")
        room = next((r for r in self._rooms(view.tenant.id, view.now.date()) if r["id"] == room_id), None) \
            if isinstance(room_id, str) and ROOM_ID.fullmatch(room_id) else None
        if room is None:
            raise NotFound()
        if room["state"] != "open":
            raise CaseRefused("not_open", "That audit room is not open.")
        self.store.append_event(view.tenant.id, "audit_room_closed", actor=ctx.principal, at=self.inv.clock(),
                                subject=room["id"], payload={})
        return self.audit_rooms_list(ctx)

    # -- where a review's population comes from, and what is outside it ---------------------------------------

    def _scope_stated(self, tenant_id: str, exam_id: str) -> dict | None:
        events = [e for e in self.store.events(tenant_id, "review_scope") if e.subject == exam_id]
        if not events:
            return None
        last = events[-1]
        return {**last.payload, **self._entered(tenant_id, last), "revisions": len(events)}

    def decision_population(self, ctx: AuthContext, exam_id: str) -> DecisionPopulation:
        view = self.reads._view(ctx, "compliance.read")
        exam, payload = self.reads._exam(view, exam_id)
        tenant_id = view.tenant.id
        start, end = payload["period_start"], payload["period_end"]
        known = self.reads._decisions(view)
        inside = {ref: e for ref, e in known.items() if start <= e["record"].occurred_at[:10] <= end}
        refs, _, label, frozen = self.reads._sampled(tenant_id, exam.id, payload)
        sampled = [ref for ref in refs if ref in inside]
        activity = Counter(e["record"].details.get("business_activity") or "not stated" for e in inside.values())
        outcome = Counter(e["record"].result for e in inside.values())
        issued: Counter = Counter()
        names: dict[str, dict] = {}
        for entry in inside.values():
            agent, _ = self.reads._issuer(view, entry["record"])
            key = agent.id if agent else ""
            issued[key] += 1
            names[key] = ({"name": agent.display_name or agent.key, "key": agent.key} if agent
                          else {"name": "Not tied to a registered system", "key": None})
        silent = [{"name": a.display_name or a.key, "key": a.key, "lifecycle": self.reads._lifecycle(a)}
                  for a in view.agents() if a.id not in issued and a.lifecycle == "registered"]
        sources = [{"label": cfg.label or cfg.key, "owner": cfg.owner, "status": view.states[cfg.key].status.value,
                    "last_complete_at": view.states[cfg.key].watermark or view.states[cfg.key].last_success_at}
                   for cfg in view.tenant.scopes if cfg.has(Capability.RECORDS) and ctx.can_see(cfg.environment)]
        listed = " and ".join(s["label"] for s in sources) or "no decision source"
        outside = []
        if len(known) - len(inside):
            outside.append(f"{len(known) - len(inside)} decisions in the source are dated outside {start} to {end} "
                           "and are not in this population.")
        if sources:
            kinds = sorted(k for k in activity if k != "not stated")
            outside.append(
                ("The decision source lists these kinds of business only: " + ", ".join(kinds) + ". "
                 if kinds else "The decision source does not say what kind of business each decision belongs to. ")
                + "Any other kind of business has no decision source connected here, so a decision of that kind "
                  "cannot be in this population or in any sample drawn from it.")
        else:
            outside.append("No decision source is connected, so this examination has no population of decisions.")
        behind = [s["label"] for s in sources if s["status"] != "fresh"]
        if behind:
            outside.append("Out of date or incomplete, so later decisions may be missing: " + ", ".join(behind) + ".")
        if silent:
            outside.append(f"{len(silent)} registered systems issued no decision that the source lists in this "
                           "period. That is what the source shows, not proof that they issued none.")
        outside.append("How many decisions the business system itself holds is not known to DeputyGuard. It holds "
                       "the references a source exported. Reconcile against the business system's own count below.")
        stated = self._scope_stated(tenant_id, exam.id)
        if stated and stated.get("control_total") is not None:
            entered, counted = stated["control_total"], len(inside)
            reconciliation = {
                "state": "matches" if entered == counted else "differs", "entered": entered, "counted": counted,
                "difference": entered - counted, "source": stated["control_source"], "basis": stated["basis"],
                "at": stated["at"],
                "says": (f"The count typed in from {stated['control_source']} is {entered}. This population holds "
                         f"{counted}. " + ("They match." if entered == counted else
                                           f"They differ by {abs(entered - counted)}: find out which decisions "
                                           "before relying on a sample."))}
        else:
            reconciliation = {"state": "not_recorded",
                              "says": "Nobody has typed in the business system's own count for this period, so "
                                      "this population is not reconciled to anything outside DeputyGuard."}
        return DecisionPopulation(
            workspace=self._space(view), exam=exam.model_dump(), as_of=iso(view.now),
            rule=f"Every decision reference that {listed} lists with a decision date from {start} to {end}. One "
                 "row per reference: where a reference was exported twice, the newer record is used.",
            period=[start, end], sources=sources, in_source=len(known), in_period=len(inside),
            outside_period=len(known) - len(inside), sampled=len(sampled), not_sampled=len(inside) - len(sampled),
            snapshot=label if frozen else None, by_activity=dict(sorted(activity.items())),
            by_outcome=dict(sorted(outcome.items())),
            by_system=sorted(({**names[key], "decisions": n} for key, n in issued.items()),
                             key=lambda row: (-row["decisions"], row["name"])),
            silent_systems=silent, outside=outside, stated=stated, reconciliation=reconciliation,
            can={"state_scope": ctx.allows("compliance.manage") and not view.tenant.synthetic},
            says="Where this examination's decisions come from and what cannot be in them. A count here is a count of "
                 "what the connected source lists. It is not a count of the book of business.")

    def review_scope_record(self, ctx: AuthContext, exam_id: str, covers: str, outside: list | None = None,
                            control_total: int | None = None, control_source: str | None = None) -> DecisionPopulation:
        """State what a review covers and what is outside it, and type in the business system's own count."""
        view = self.reads._view(ctx, "compliance.manage")
        exam, _ = self.reads._exam(view, exam_id)
        left_out = []
        for row in outside or []:
            if not isinstance(row, dict) or set(row) != {"what", "why"}:
                raise InvalidRequest("Each thing outside the examination is {what, why}.")
            left_out.append({"what": self.ws.typed_text(row["what"], "what", 80),
                             "why": self.ws.typed_text(row["why"], "why", 200)})
        if (control_total is None) != (control_source is None):
            raise InvalidRequest("A count from the business system needs both control_total and control_source: "
                                 "the number, and the system it was read from.")
        if control_total is not None and not 0 <= control_total <= 10_000_000:
            raise InvalidRequest("control_total must be a count of decisions.")
        self.store.append_event(view.tenant.id, "review_scope", actor=ctx.principal, at=self.inv.clock(),
                                subject=exam.id, payload={
                                    "covers": self.ws.typed_text(covers, "covers", 200), "outside": left_out,
                                    "control_total": control_total,
                                    "control_source": self.ws.typed_text(control_source, "control_source", 120,
                                                                         required=False)})
        return self.decision_population(ctx, exam_id)

    # -- what stands behind a decision ----------------------------------------------------------------------------

    def lookups(self, tenant_id: str) -> dict[str, dict[str, dict]]:
        """Decision id to link to the newest thing a person looked up and typed in about it."""
        found: dict[str, dict[str, dict]] = {}
        for event in self.store.events(tenant_id, "decision_lookup"):
            p = event.payload
            found.setdefault(event.subject, {})[p["link"]] = {
                "found": p["found"], "kept_in": p["kept_in"], "reviewer": p["reviewer"], "outcome": p["outcome"],
                "outcome_says": REVIEW_OUTCOMES.get(p["outcome"]) if p["outcome"] else None, "dated": p["dated"],
                **self._entered(tenant_id, event)}
        return found

    def decision_lookup_record(self, ctx: AuthContext, decision_id: str, link: str, found: str,
                               kept_in: str | None = None, reviewer: str | None = None,
                               outcome: str | None = None, dated: str | None = None):
        """Record what a person read behind one reference. Entered, not verified: the link's state does not change."""
        view = self.reads._view(ctx, "compliance.manage")
        entry = next((e for e in self.reads._decisions(view).values() if e["id"] == decision_id), None) \
            if valid_id(decision_id, "dcn") else None
        if entry is None:
            raise NotFound()
        if link not in LOOKUP_LINKS:
            raise InvalidRequest(f"link is one of: {', '.join(LOOKUP_LINKS)}.")
        if (reviewer or outcome) and link != "human_review":
            raise InvalidRequest("reviewer and outcome belong to the human review only.")
        if outcome is not None and outcome not in REVIEW_OUTCOMES:
            raise InvalidRequest(f"outcome is one of: {', '.join(REVIEW_OUTCOMES)}.")
        self.store.append_event(view.tenant.id, "decision_lookup", actor=ctx.principal, at=self.inv.clock(),
                                subject=entry["id"], payload={
                                    "link": link, "found": self.ws.typed_text(found, "found", 300),
                                    "kept_in": self.ws.typed_text(kept_in, "kept_in", 120, required=False),
                                    "reviewer": self.ws.typed_text(reviewer, "reviewer", 80, required=False),
                                    "outcome": outcome,
                                    "dated": self._past_date(dated, "dated", view.now.date()) if dated else None})
        return self.reads.decision_trace(ctx, decision_id)

    def asset_decisions(self, ctx: AuthContext, asset_id: str, q: str | None = None,
                        limit: int = 50) -> AssetDecisions:
        """The decisions the decision source ties to one system, searched by reference."""
        view = self.reads._view(ctx, "inventory.read")
        agent = self.ws._agent(view, asset_id)
        asset = {"id": agent.id, "key": agent.key, "name": agent.display_name or agent.key}
        if not ctx.allows("compliance.read"):
            return AssetDecisions(workspace=self._space(view), asset=asset, as_of=iso(view.now), total=0, matching=0,
                                  decisions=[], readable=False,
                                  says="Decisions are read by a compliance officer, counsel or an auditor. This "
                                       "sign-in is none of those.")
        wanted = (q or "").strip().casefold()
        scope = self.room_scope(ctx, view.now)
        exams = self.reads._exams(view.tenant.id)
        periods = [(exams[e][0]["period_start"], exams[e][0]["period_end"]) for e in (scope or ()) if e in exams]
        mine = []
        for entry in self.reads._decisions(view).values():
            issuer, _ = self.reads._issuer(view, entry["record"])
            day = entry["record"].occurred_at[:10]
            if issuer is None or issuer.id != agent.id:
                continue
            if scope is not None and not any(start <= day <= end for start, end in periods):
                continue
            mine.append(entry)
        hits = [e for e in mine if wanted in e["ref"].casefold()]
        rows, _, _, _ = self.reads._support(view, sorted(e["ref"] for e in hits)[:max(1, min(limit, 200))])
        return AssetDecisions(
            workspace=self._space(view), asset=asset, as_of=iso(view.now), total=len(mine), matching=len(hits),
            decisions=[{"id": r.id, "ref": r.ref, "outcome": r.outcome, "decided_at": r.decided_at,
                        "supported": r.supported, "missing": r.missing} for r in rows],
            readable=True,
            says=(f"{len(mine)} decisions in the decision source were issued by this system. These are references "
                  "a source exported, not the business system's own count." if mine else
                  "The decision source lists no decision issued by this system. That is what the source shows, "
                  "not proof that it issued none."))

    # -- evidence of testing and of oversight: where it is kept, and who owes what is not on record -----------

    def _assurance(self, tenant_id: str) -> tuple[dict, dict]:
        recorded: dict[tuple, list] = {}
        asked: dict[tuple, list] = {}
        for event in self.store.events(tenant_id):
            if event.kind == "assurance_recorded":
                recorded.setdefault((event.payload["kind"], event.payload["asset_id"]), []).append(event)
            elif event.kind == "assurance_asked":
                asked.setdefault((event.payload["kind"], event.payload["asset_id"]), []).append(event)
        return recorded, asked

    def _cannot(self, tenant_id: str, ask) -> dict | None:
        """What was said about the newest ask: that it cannot be supplied, by whom and why. A later ask clears it."""
        said = next((e for e in reversed(self.store.events(tenant_id, "assurance_declined"))
                     if e.subject == ask.subject), None)
        if said is None or said.seq < ask.seq:
            return None
        who, on = self._who(tenant_id, said.actor, said.actor_name), said.payload["on_behalf_of"]
        return {"reason": said.payload["reason"], "by_says": who, "at": iso(said.at),
                "says": f"Entered by {who}{f' for {on}' if on else ''}, not verified"}

    def on_record(self, tenant_id: str, kind: str, asset_id: str | None) -> bool:
        return (kind, asset_id) in self._assurance(tenant_id)[0]

    def asked(self, tenant_id: str, kind: str, asset_id: str | None):
        """The newest ask for one piece of evidence that is not on record, or None."""
        recorded, asked = self._assurance(tenant_id)
        return None if (kind, asset_id) in recorded else (asked.get((kind, asset_id)) or [None])[-1]

    def owed_by(self, view, person) -> list[dict]:
        """What this person was asked for and is not on record."""
        if person is None:
            return []
        recorded, asked = self._assurance(view.tenant.id)
        agents = {a.id: a for a in view.agents()}
        words = {**TESTING, **OVERSIGHT}
        return [self._assurance_row(view, kind, words[kind], agents.get(asset_id), recorded, asked)
                for (kind, asset_id), asks in asked.items()
                if (kind, asset_id) not in recorded and asks[-1].payload["owner_ref"] == person.person_id
                and (asset_id is None or asset_id in agents)]

    def _assured_systems(self, view) -> tuple[list, str]:
        """The systems evidence of testing is asked about: those a person brought under a rule set, else those
        that issued a decision. Never every system the sources list."""
        rows = self.ws.obligations._rows(view)
        under = {r.asset["id"] for r in rows if r.decision == "applies" and r.state in ("decided", "reviewed")}
        agents = {a.id: a for a in view.agents()}
        if under:
            return ([agents[i] for i in sorted(under, key=lambda i: agents[i].key or "") if i in agents],
                    "The systems a named person brought under an active rule set.")
        issuers = set()
        for entry in self.reads._decisions(view).values():
            agent, _ = self.reads._issuer(view, entry["record"])
            if agent:
                issuers.add(agent.id)
        if issuers:
            return ([agents[i] for i in sorted(issuers, key=lambda i: agents[i].key or "") if i in agents],
                    "No rule set is active, so these are the systems that issued a decision the decision source "
                    "lists.")
        return [], "No rule set is active and no decision source is connected, so no system is listed here yet."

    def _assurance_row(self, view, kind: str, words: str, agent, recorded: dict, asked: dict) -> dict:
        tenant_id = view.tenant.id
        key = (kind, agent.id if agent else None)
        have, want = recorded.get(key, []), asked.get(key, [])
        last, ask = (have[-1] if have else None), (want[-1] if want else None)
        row = {"kind": kind, "kind_says": words,
               "asset": {"id": agent.id, "key": agent.key, "name": agent.display_name or agent.key} if agent else None,
               "reference": None, "dated": None, "covers": None, "entered": None, "asked": None, "cannot": None,
               "at": owed_at(kind, agent.id if agent else None)}
        if ask:
            due = ask.payload["due"]
            row["asked"] = {"of": ask.payload["owner_name"], "due": due, **self._stamp(tenant_id, ask),
                            "overdue": view.now.date() > date.fromisoformat(due) and not (last and last.seq > ask.seq)}
        if last:
            row.update(state="on_record", reference=last.payload["reference"], dated=last.payload["dated"],
                       covers=last.payload["covers"], entered=self._entered(tenant_id, last),
                       says=f"On record: a reference to where it is kept. {NOT_VERIFIED.format(who=self._who(tenant_id, last.actor, last.actor_name))}.")
        elif ask:
            row.update(state="asked", cannot=self._cannot(tenant_id, ask),
                       says=f"Asked of {ask.payload['owner_name']}, due {ask.payload['due']}. Not on record yet.")
        else:
            row.update(state="not_on_record", says="Not on record. Nobody has been asked for it.")
        return row

    def assurance_rows(self, view) -> tuple[list[dict], list[dict], list, str]:
        recorded, asked = self._assurance(view.tenant.id)
        systems, scope_says = self._assured_systems(view)
        testing = [self._assurance_row(view, kind, words, agent, recorded, asked)
                   for agent in systems for kind, words in TESTING.items()]
        oversight = [self._assurance_row(view, kind, words, None, recorded, asked) for kind, words in OVERSIGHT.items()]
        return testing, oversight, systems, scope_says

    def assurance_evidence_list(self, ctx: AuthContext) -> AssurancePage:
        view = self.reads._view(ctx, "compliance.read")
        testing, oversight, systems, scope_says = self.assurance_rows(view)
        from .. import examinations
        cases = {(c["evidence"]["kind"], c["evidence"]["asset_id"]): c
                 for c in examinations.exceptions(self.store, view.tenant.id, view.now.date()).values() if c.get("evidence")}
        case = lambda row: cases.get((row["kind"], row["asset"]["id"] if row["asset"] else None))       # noqa: E731
        owed = [{"area": area, "kind_says": row["kind_says"], "asset": row["asset"], "state": row["state"],
                 "who": row["asked"]["of"] if row["asked"] else None, "due": row["asked"]["due"] if row["asked"] else None,
                 "overdue": bool(row["asked"] and row["asked"]["overdue"]), "kind": row["kind"],
                 "at": row["at"], "cannot": row["cannot"],
                 "case": {"id": case(row)["id"], "number": case(row)["number"], "state": case(row)["state"]} if case(row) else None}
                for area, rows in (("testing", testing), ("oversight", oversight)) for row in rows
                if row["state"] != "on_record"]
        count = lambda rows, state: sum(1 for row in rows if row["state"] == state)       # noqa: E731
        manage = ctx.allows("compliance.manage") and not view.tenant.synthetic
        return AssurancePage(
            workspace=self._space(view), as_of=iso(view.now), testing=testing, oversight=oversight, owed=owed,
            summary={area: {"asked_for": len(rows), "on_record": count(rows, "on_record"), "asked": count(rows, "asked"),
                            "nobody_asked": count(rows, "not_on_record")}
                     for area, rows in (("testing", testing), ("oversight", oversight))},
            kinds={"testing": TESTING, "oversight": OVERSIGHT},
            systems=[{"id": a.id, "key": a.key, "name": a.display_name or a.key} for a in systems],
            scope_says=scope_says, can={"record": manage, "ask": manage},
            says="Where the evidence of testing and of oversight is kept, and who owes what is not on record. "
                 "DeputyGuard keeps a reference to each document, with who typed it in. It holds no document, "
                 "tests nothing itself and decides nothing about whether a test was good enough. These are kinds "
                 "of evidence, not requirements: which of them a rule asks of you is for a named person to decide.")

    def _assurance_subject(self, view, kind: str, asset_id: str | None):
        if kind in TESTING:
            if asset_id is None:
                raise InvalidRequest("Evidence of testing is about one system: give asset_id.")
            return self.ws._agent(view, asset_id)
        if kind in OVERSIGHT:
            if asset_id is not None:
                raise InvalidRequest("Evidence of oversight is about the organisation, not one system.")
            return None
        raise InvalidRequest(f"kind is one of: {', '.join((*TESTING, *OVERSIGHT))}.")

    def assurance_evidence_record(self, ctx: AuthContext, kind: str, reference: str, dated: str,
                                  asset_id: str | None = None, covers: str | None = None) -> AssurancePage:
        """Record where one piece of evidence is kept. The reference is typed by a person and is not verified."""
        view = self.reads._view(ctx, "compliance.manage")
        agent = self._assurance_subject(view, kind, asset_id)
        self.keep_reference(ctx, view, kind, agent, reference, dated, covers)
        return self.assurance_evidence_list(ctx)

    def keep_reference(self, ctx: AuthContext, view, kind: str, agent, reference, dated, covers=None) -> None:
        """Append one reference. The caller has already decided who may."""
        self.store.append_event(view.tenant.id, "assurance_recorded", actor=ctx.principal, at=self.inv.clock(),
                                subject=f"{kind}|{agent.id if agent else 'organisation'}", payload={
                                    "kind": kind, "asset_id": agent.id if agent else None,
                                    "reference": self.ws.typed_text(reference, "reference", 200),
                                    "dated": self._past_date(dated, "dated", view.now.date()),
                                    "covers": self.ws.typed_text(covers, "covers", 120, required=False)})

    def assurance_evidence_ask(self, ctx: AuthContext, kind: str, owner_id: str, due: str,
                               asset_id: str | None = None) -> AssurancePage:
        """Record who owes one piece of evidence and by when. Nothing is sent to them: tell them yourself."""
        view, an = self.ws._open(ctx, "compliance.manage")
        agent = self._assurance_subject(view, kind, asset_id)
        owner = self.ws.person_on_roster(view, an, owner_id)
        self.store.append_event(view.tenant.id, "assurance_asked", actor=ctx.principal, at=self.inv.clock(),
                                subject=f"{kind}|{agent.id if agent else 'organisation'}", payload={
                                    "kind": kind, "asset_id": agent.id if agent else None,
                                    "owner_ref": owner.person_id, "owner_name": owner.display_name,
                                    "due": self.ws.future_date(due, "due")})
        return self.assurance_evidence_list(ctx)

    # -- service providers --------------------------------------------------------------------------------------------

    def provider_rows(self, view, ctx: AuthContext) -> tuple[list[dict], list[dict]]:
        tenant_id = view.tenant.id
        agents = {a.id: a for a in view.agents()}
        latest: dict[str, tuple] = {}
        counts: Counter = Counter()
        for event in self.store.events(tenant_id, "provider_recorded"):
            latest[event.subject] = (event.payload, event)
            counts[event.subject] += 1
        incidents = {}
        if ctx.allows("incidents.read"):
            from .. import clocks
            incidents = {inc["id"]: inc["number"] for inc in clocks.incidents(self.store, tenant_id).values()}
        rows = []
        for provider_id, (p, event) in sorted(latest.items(), key=lambda item: item[1][0]["name"].casefold()):
            missing = [words for field, words in (("contract_ref", "where the contract is kept"),
                                                  ("notice_terms", "its incident-notice terms"),
                                                  ("diligence_date", "the date of the last due diligence"))
                       if not p[field]]
            rows.append({
                "id": provider_id, "name": p["name"], "provides": p["provides"], "contract_ref": p["contract_ref"],
                "notice_terms": p["notice_terms"], "diligence_date": p["diligence_date"],
                "diligence_ref": p["diligence_ref"],
                "systems": [{"id": i, "key": agents[i].key, "name": agents[i].display_name or agents[i].key}
                            for i in p["asset_ids"] if i in agents],
                "incidents": [{"id": i, "number": incidents[i]} for i in p["incident_ids"] if i in incidents],
                "incidents_recorded": len(p["incident_ids"]), "revisions": counts[provider_id],
                "missing": missing, **self._entered(tenant_id, event)})
        known = {row["name"].casefold() for row in rows}
        named: dict[str, dict] = {}
        for entry in self.reads._decisions(view).values() if ctx.allows("compliance.read") else ():
            source = entry["record"].details.get("score_source")
            if source and source.casefold() not in known:
                named.setdefault(source, {"name": source, "seen_as": "An outside score used in decisions", "count": 0})
                named[source]["count"] += 1
        for product in self.ws._visible_products(view):
            if product.ai_capable and product.name.casefold() not in known and product.installations:
                named[product.name] = {"name": product.name, "seen_as": "An AI app installed on your computers. Its "
                                                                         "maker is a provider.",
                                       "count": len(product.installations)}
        return rows, sorted(named.values(), key=lambda row: row["name"].casefold())

    def providers_list(self, ctx: AuthContext) -> ProvidersPage:
        view = self.reads._view(ctx, "compliance.read")
        rows, named = self.provider_rows(view, ctx)
        return ProvidersPage(
            workspace=self._space(view), as_of=iso(view.now), providers=rows, named_by_sources=named,
            can={"record": ctx.allows("compliance.manage") and not view.tenant.synthetic},
            says="One row per service provider: what it provides, which systems depend on it, where its contract "
                 "is kept, its incident-notice terms as a person read them, and its last due diligence. Everything "
                 "here was typed in by a person and is not verified. DeputyGuard holds no contract and contacts no "
                 "provider.")

    def provider_record(self, ctx: AuthContext, name: str, provides: str, contract_ref: str | None = None,
                        notice_terms: str | None = None, diligence_date: str | None = None,
                        diligence_ref: str | None = None, asset_ids: list | None = None,
                        incident_ids: list | None = None) -> ProvidersPage:
        view = self.reads._view(ctx, "compliance.manage")
        tenant_id = view.tenant.id
        label = self.ws.typed_text(name, "name", 80)
        systems = [self.ws._agent(view, asset_id).id for asset_id in dict.fromkeys(asset_ids or [])]
        linked = []
        if incident_ids:
            if not ctx.allows("incidents.read"):
                raise Forbidden()
            from .. import clocks
            known = clocks.incidents(self.store, tenant_id)
            for incident_id in dict.fromkeys(incident_ids):
                if incident_id not in known:
                    raise NotFound()
                linked.append(incident_id)
        self.store.append_event(tenant_id, "provider_recorded", actor=ctx.principal, at=self.inv.clock(),
                                subject=make_id("prv", tenant_id, label.casefold()), payload={
                                    "name": label, "provides": self.ws.typed_text(provides, "provides", 200),
                                    "contract_ref": self.ws.typed_text(contract_ref, "contract_ref", 200, required=False),
                                    "notice_terms": self.ws.typed_text(notice_terms, "notice_terms", 200, required=False),
                                    "diligence_date": self._past_date(diligence_date, "diligence_date", view.now.date())
                                    if diligence_date else None,
                                    "diligence_ref": self.ws.typed_text(diligence_ref, "diligence_ref", 200, required=False),
                                    "asset_ids": systems, "incident_ids": linked})
        return self.providers_list(ctx)

    # -- release records: that a named person handed something over ---------------------------------------------

    def releases(self, tenant_id: str) -> list[dict]:
        return [{"number": f"RL-{n:04d}", **event.payload, "kind_says": RELEASE_KINDS[event.payload["kind"]],
                 "format_says": RELEASE_FORMATS[event.payload["format"]], "sent_by_deputyguard": False,
                 **self._stamp(tenant_id, event)}
                for n, event in enumerate(self.store.events(tenant_id, "release_recorded"), start=1)]

    def releases_list(self, ctx: AuthContext) -> ReleasesPage:
        view = self.reads._view(ctx, "compliance.read")
        scope = self.room_scope(ctx, view.now)
        rows = [r for r in self.releases(view.tenant.id) if scope is None or r.get("exam_id") in scope]
        return ReleasesPage(
            workspace=self._space(view), releases=list(reversed(rows)), kinds=RELEASE_KINDS, formats=RELEASE_FORMATS,
            can={"record": ctx.allows("compliance.manage") and not view.tenant.synthetic},
            says="A release record says that a named person checked something and handed it over: what, to whom, "
                 "in what form and when, with a fingerprint of what DeputyGuard held at that moment. DeputyGuard "
                 "sent nothing and filed nothing. A print or a download is a convenience copy, not a records "
                 "archive.")

    def release_record(self, ctx: AuthContext, kind: str, subject_id: str, recipient: str, format: str,
                       note: str | None = None) -> ReleasesPage:
        view = self.reads._view(ctx, "compliance.manage")
        if kind not in RELEASE_KINDS:
            raise InvalidRequest(f"kind is one of: {', '.join(RELEASE_KINDS)}.")
        if format not in RELEASE_FORMATS:
            raise InvalidRequest(f"format is one of: {', '.join(RELEASE_FORMATS)}.")
        to = self.ws.typed_text(recipient, "recipient", 120)
        exam_id = None
        if kind == "report":
            seen = self.ws.reports.report_get(ctx, subject_id)
            title, fingerprint, exam_id = f"{seen.number} · {seen.title}", seen.digest, seen.scope.get("exam_id")
            extra = {"prepared_by": seen.prepared_by, "same_person": seen.prepared_by == ctx.principal,
                     "named_reviewer": seen.reviewer.name}
        elif kind == "sample":
            seen = self.ws.examinations.sample_get(ctx, subject_id)
            if seen.private:
                raise CaseRefused("working_sample", "A working sample is the drawer's own workpaper. It is not "
                                                    "released from here.")
            title, fingerprint, exam_id, extra = f"Frozen sample {seen.snapshot}", seen.digest, seen.exam.id, {}
        elif kind == "decision":
            seen = self.reads.decision_trace(ctx, subject_id)
            title, fingerprint, extra = f"Decision {seen.ref}", seen.digest, {}
        else:
            gaps = self.reads.evidence_gaps(ctx, subject_id)
            title, exam_id, extra = f"{gaps.exam.ref} · {gaps.exam.title}", gaps.exam.id, {}
            fingerprint = "sha256:" + sha256(canonical_json(gaps.model_dump(mode="json")))
        self.store.append_event(view.tenant.id, "release_recorded", actor=ctx.principal, at=self.inv.clock(),
                                subject=subject_id, payload={
                                    "kind": kind, "subject_id": subject_id, "title": title, "recipient": to,
                                    "format": format, "note": self.ws.typed_text(note, "note", 300, required=False),
                                    "fingerprint": fingerprint, "exam_id": exam_id, **extra})
        return self.releases_list(ctx)

    def released(self, tenant_id: str, subject_id: str) -> list[dict]:
        return [row for row in self.releases(tenant_id) if row["subject_id"] == subject_id]

    # -- supplied facts of the regulated sample. No REST route and no MCP tool calls this. ---------------------

    def seed_sample(self, tenant_id: str, exam_id: str, *, compliance: AuthContext, people: dict,
                    incident_id: str | None = None) -> None:
        """The mark on the sample relied on, the review's stated scope, where two pieces of evidence are kept, who
        owes a third, one looked-up review and one provider.

        Called by the sample's own set-up, through the same methods a person would use. Everything is invented,
        and none of it is a finding about anyone.
        """
        from ..examinations import samples

        exams = self.ws.examinations
        first = samples(self.store, tenant_id)[exam_id][0]
        exams.sample_rely(compliance, exam_id, first["id"],
                          "The examiner chose these twelve. It is the sample the request letter refers to.")
        self.review_scope_record(
            compliance, exam_id, "Underwriting and pricing decisions issued in 2026",
            outside=[{"what": "Claims", "why": "No decision source is connected for claims. The only claims system "
                                               "in the inventory is in development."}],
            control_total=20, control_source="Underwriting system, decisions issued in 2026")
        view = self.inv.view(compliance)
        systems = {a.key: a.id for a in view.agents()}
        self.assurance_evidence_record(compliance, "validation", "DOC-7781 in the document system", "2026-03-18",
                                       asset_id=systems["UW-07"], covers="Version V7, before release")
        self.assurance_evidence_ask(compliance, "drift_monitoring", people["Dana Okafor"], "2027-01-15",
                                    asset_id=systems["UW-07"])
        self.assurance_evidence_record(compliance, "policy_approval", "Board minutes 2026-02, item 6", "2026-02-24",
                                       covers="2026")
        self.provider_record(compliance, "credit-score-vendor", "The outside credit score used in underwriting",
                             contract_ref="Contract CT-2025-031 in the contract register",
                             notice_terms="Tells us of an incident within 72 hours of becoming aware (clause 14.2)",
                             diligence_date="2026-05-12", diligence_ref="Vendor review VR-2026-07",
                             asset_ids=[systems["UW-15"], systems["UW-07"]],
                             incident_ids=[incident_id] if incident_id else None)
        decision = next(e for e in self.reads._decisions(view).values() if e["ref"] == "UWD-0412")
        self.decision_lookup_record(compliance, decision["id"], "human_review",
                                    "Reviewed by a second underwriter, who agreed with the decline.",
                                    kept_in="Underwriting system", reviewer="A second underwriter (name in the file)",
                                    outcome="agreed", dated="2026-03-11")


def _own(method: str):
    return lambda service, ctx, **a: getattr(service.workspace.ext(NAME), method)(ctx, **a)


def _exams(method: str):
    return lambda service, ctx, **a: getattr(service.workspace.examinations, method)(ctx, **a)


_EXAM = Param("exam_id", "Examination identifier from exams_list.", required=True, in_path=True, max_length=64)
_CHOICES = (
    Param("method", "random or judgment.", required=True, max_length=12),
    Param("size", "How many to draw, for a random sample.", type="integer", minimum=1, maximum=200),
    Param("seed", "The sample label of a random sample. The same label gives the same sample.", max_length=64),
    Param("rationale", "Why these were chosen, for a judgment sample.", max_length=300),
    Param("selected", "The decision references chosen by judgment.", type="strings", maximum=200),
    Param("outcomes", "Keep only decisions with these outcomes.", type="strings", maximum=5),
    Param("system", "Keep only decisions issued by the system with this key.", max_length=64),
    Param("exclusions", "Decisions left out, each {ref, reason}.", type="list", maximum=50),
)

OPERATIONS: tuple[Operation, ...] = (
    Operation(
        name="sampling_method", path="/v1/sampling-method", permission="compliance.read", feature="compliance",
        title="Show how a random sample is drawn",
        description="The published method: the ordering, the hash and the steps, with a small worked example, so "
                    "that a sample drawn here can be drawn again outside DeputyGuard.",
        call=_exams("sampling_method")),
    Operation(
        name="sample_revisions", path="/v1/exams/{exam_id}/sample-revisions", permission="compliance.read",
        feature="compliance", title="List every sample frozen for an examination",
        description="Every sample frozen for one examination, with who drew it, when, how and its result, which one the "
                    "examination relies on and on whose word, and the caller's own working samples. A new sample "
                    "replaces nothing.",
        call=_exams("sample_revisions"), params=(_EXAM,)),
    Operation(
        name="sample_preview", path="/v1/exams/{exam_id}/sample-previews", permission="audit.sample", method="POST",
        feature="compliance", title="Preview a sample before freezing it",
        description="What freezing with these choices would select and what it would be called. It stores "
                    "nothing: no record of the workspace changes.",
        call=_exams("sample_preview"),
        params=(_EXAM, *_CHOICES, Param("keep", "shared or working: what it would be frozen as.", max_length=8))),
    Operation(
        name="sample_freeze_private", path="/v1/exams/{exam_id}/working-samples", permission="audit.sample",
        method="POST", feature="compliance", title="Freeze a working sample",
        description="Freeze a sample as the caller's own workpaper. Only the person who drew it can open it, it "
                    "takes no revision number and no figure anyone else reads comes from it.",
        call=_exams("sample_freeze_private"), params=(_EXAM, *_CHOICES)),
    Operation(
        name="sample_rely", path="/v1/exams/{exam_id}/relied-sample", permission="compliance.manage", method="POST",
        feature="compliance", title="Mark the sample an examination relies on",
        description="Mark one shared sample as the one the examination reports, with a reason. The person who drew a "
                    "sample cannot mark it. Every earlier mark is kept.",
        call=_exams("sample_rely"),
        params=(_EXAM, Param("sample_id", "Sample identifier from sample_revisions.", required=True, max_length=64),
                Param("reason", "Why this sample is the one relied on.", required=True, max_length=300))),
    Operation(
        name="decision_population", path="/v1/exams/{exam_id}/decision-population", permission="compliance.read",
        feature="compliance", title="Show where an examination's decisions come from",
        description="The rule a decision is in the population by, the sources behind it with their dates, what is "
                    "outside it, what a person stated the examination covers, and whether the count was reconciled to "
                    "a count from the business system.",
        call=_own("decision_population"), params=(_EXAM,)),
    Operation(
        name="review_scope_record", path="/v1/exams/{exam_id}/scope", permission="compliance.manage", method="POST",
        feature="compliance", title="State what an examination covers",
        description="Record what an examination covers and what is outside it, each with a reason, and optionally the "
                    "business system's own count of decisions to reconcile against. Entered by a person, not "
                    "verified.",
        call=_own("review_scope_record"),
        params=(_EXAM, Param("covers", "What the examination covers, in a sentence.", required=True, max_length=200),
                Param("outside", "What is outside it, each {what, why}.", type="list", maximum=20),
                Param("control_total", "The business system's own count of decisions in the period.", type="integer",
                      minimum=0, maximum=10_000_000),
                Param("control_source", "The system that count was read from.", max_length=120))),
    Operation(
        name="exception_criteria", path="/v1/exceptions/{exception_id}/criteria", permission="compliance.manage",
        method="POST", feature="compliance", title="Say what keeps a case closed",
        description="Record what has to be true for an exception case to stay closed, and the date by which "
                    "someone independent retests it.",
        call=_exams("exception_criteria"),
        params=(Param("exception_id", "Case identifier.", required=True, in_path=True, max_length=64),
                Param("expected_revision", "The revision this was read at.", type="integer", required=True, minimum=1),
                Param("criteria", "What has to be true for it to stay closed.", required=True, max_length=300),
                Param("retest_due", "The date a retest is due (YYYY-MM-DD).", max_length=10))),
    Operation(
        name="exception_retest", path="/v1/exceptions/{exception_id}/retests", permission="audit.retest",
        method="POST", feature="compliance", title="Record an independent retest",
        description="Record the result of retesting a closed case, by someone who did not open, decide or close "
                    "it. A failed retest reopens the case and the earlier closure stays in its history.",
        call=_exams("exception_retest"),
        params=(Param("exception_id", "Case identifier.", required=True, in_path=True, max_length=64),
                Param("expected_revision", "The revision this was read at.", type="integer", required=True, minimum=1),
                Param("result", "passed or failed.", required=True, max_length=8),
                Param("note", "What was tested and what was found.", required=True, max_length=300))),
    Operation(
        name="asset_decisions", path="/v1/assets/{asset_id}/decisions", permission="inventory.read",
        title="Search the decisions one system issued",
        description="The decision references the decision source ties to one system, searched by reference, each "
                    "with whether its support is on record. Read by a compliance officer, counsel or an auditor.",
        call=_own("asset_decisions"),
        params=(Param("asset_id", "System identifier.", required=True, in_path=True, max_length=64),
                Param("q", "Part of a decision reference.", max_length=64),
                Param("limit", "How many to return.", type="integer", minimum=1, maximum=200))),
    Operation(
        name="decision_lookup_record", path="/v1/decisions/{decision_id}/lookups", permission="compliance.manage",
        method="POST", feature="compliance", title="Record what was looked up behind a reference",
        description="Record what a person read in the business system behind one of a decision's references: who "
                    "reviewed and whether they agreed, the reason or the notice in a sentence, where it is kept. "
                    "Entered by a person, not verified, and it never changes whether the link is on record.",
        call=_own("decision_lookup_record"),
        params=(Param("decision_id", "Decision identifier from evidence_gaps.", required=True, in_path=True,
                      max_length=64),
                Param("link", "model_revision, vendor_revision, human_review, reason or notice_reference.",
                      required=True, max_length=24),
                Param("found", "What the record there says, in a sentence.", required=True, max_length=300),
                Param("kept_in", "The system it was read in.", max_length=120),
                Param("reviewer", "For the human review: who reviewed.", max_length=80),
                Param("outcome", "For the human review: agreed, changed or overrode.", max_length=12),
                Param("dated", "The date on that record (YYYY-MM-DD).", max_length=10))),
    Operation(
        name="assurance_evidence_list", path="/v1/assurance-evidence", permission="compliance.read",
        feature="compliance", title="List evidence of testing and of oversight",
        description="For each system brought under a rule set and for the organisation's own oversight: where each "
                    "kind of evidence is kept, or who owes it and by when, or that nobody has been asked.",
        call=_own("assurance_evidence_list")),
    Operation(
        name="assurance_evidence_record", path="/v1/assurance-evidence", permission="compliance.manage",
        method="POST", feature="compliance", title="Record where a piece of evidence is kept",
        description="Record a reference to where evidence of testing or of oversight is kept, with its date. "
                    "DeputyGuard holds the reference, never the document, and the entry is not verified.",
        call=_own("assurance_evidence_record"),
        params=(Param("kind", "The kind of evidence, from assurance_evidence_list.", required=True, max_length=24),
                Param("reference", "Where it is kept.", required=True, max_length=200),
                Param("dated", "The date on it (YYYY-MM-DD).", required=True, max_length=10),
                Param("asset_id", "The system it is about, for evidence of testing.", max_length=64),
                Param("covers", "The period or version it covers.", max_length=120))),
    Operation(
        name="assurance_evidence_ask", path="/v1/assurance-evidence/requests", permission="compliance.manage",
        method="POST", feature="compliance", title="Record who owes a piece of evidence",
        description="Record who was asked for a piece of evidence and by when. Nothing is sent to them.",
        call=_own("assurance_evidence_ask"),
        params=(Param("kind", "The kind of evidence, from assurance_evidence_list.", required=True, max_length=24),
                Param("owner_id", "The person asked, from owners_list.", required=True, max_length=64),
                Param("due", "When it is due (YYYY-MM-DD).", required=True, max_length=10),
                Param("asset_id", "The system it is about, for evidence of testing.", max_length=64))),
    Operation(
        name="providers_list", path="/v1/providers", permission="compliance.read", feature="compliance",
        title="List service providers",
        description="Each recorded provider with what it provides, the systems that depend on it, where its "
                    "contract is kept, its incident-notice terms and its last due diligence, and the providers a "
                    "source names that have no record yet.",
        call=_own("providers_list")),
    Operation(
        name="provider_record", path="/v1/providers", permission="compliance.manage", method="POST",
        feature="compliance", title="Record a service provider",
        description="Record or update one provider. Recording the same name again replaces what is shown and "
                    "keeps the earlier entry in the log. Contacts nobody.",
        call=_own("provider_record"),
        params=(Param("name", "The provider's name.", required=True, max_length=80),
                Param("provides", "What it provides.", required=True, max_length=200),
                Param("contract_ref", "Where the contract is kept.", max_length=200),
                Param("notice_terms", "Its incident-notice terms, as a person read them.", max_length=200),
                Param("diligence_date", "The date of the last due diligence (YYYY-MM-DD).", max_length=10),
                Param("diligence_ref", "Where that due diligence is kept.", max_length=200),
                Param("asset_ids", "The systems that depend on it.", type="strings", maximum=20),
                Param("incident_ids", "Incidents that involved it.", type="strings", maximum=20))),
    Operation(
        name="releases_list", path="/v1/releases", permission="compliance.read", feature="compliance",
        title="List what was handed over",
        description="Every release record: what a named person handed over, to whom, in what form and when, with "
                    "a fingerprint of what DeputyGuard held then. DeputyGuard sent nothing.",
        call=_own("releases_list")),
    Operation(
        name="release_record", path="/v1/releases", permission="compliance.manage", method="POST",
        feature="compliance", title="Record that something was handed over",
        description="Record that the caller checked a report preview, a frozen sample, an examination or a decision "
                    "sheet and handed it to someone as a file or a print. Sends nothing and files nothing.",
        call=_own("release_record"),
        params=(Param("kind", "report, sample, review (an examination) or decision.", required=True, max_length=12),
                Param("subject_id", "The identifier of what was handed over.", required=True, max_length=64),
                Param("recipient", "Who it was handed to.", required=True, max_length=120),
                Param("format", "print, pdf, csv or text.", required=True, max_length=8),
                Param("note", "Anything to add.", max_length=300))),
    Operation(
        name="audit_rooms_list", path="/v1/audit-rooms", permission="compliance.read", feature="compliance",
        title="List audit rooms",
        description="Audit rooms of this workspace: which auditor's sign-in reads which examination, and until when.",
        call=_own("audit_rooms_list")),
    Operation(
        name="audit_room_open", path="/v1/audit-rooms", permission="compliance.manage", method="POST",
        feature="compliance", title="Open an audit room",
        description="Let an auditor's sign-in read one examination until a date. From then on that sign-in reads only "
                    "the examinations it has an open room for. A local membership record: nothing is sent to anyone.",
        call=_own("audit_room_open"),
        params=(Param("member", "The auditor's sign-in, from audit_rooms_list.", required=True, max_length=64),
                Param("exam_id", "The examination, from exams_list.", required=True, max_length=64),
                Param("ends_on", "The last day it can be read (YYYY-MM-DD).", required=True, max_length=10))),
    Operation(
        name="audit_room_close", path="/v1/audit-rooms/{room_id}/closure", permission="compliance.manage",
        method="POST", feature="compliance", title="Close an audit room early",
        description="End an audit room before its date. The sign-in reads no examination afterwards.",
        call=_own("audit_room_close"),
        params=(Param("room_id", "Room identifier.", required=True, in_path=True, max_length=64),)),
)
