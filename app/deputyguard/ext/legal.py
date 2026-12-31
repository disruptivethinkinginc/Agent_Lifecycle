"""Matters and holds, incidents, deadlines, simulated notices, rule sets and industry samples.

Gap package ``legal``. Hold steps that start at not yet sent, wider holds, linked matters and incidents, notice
routes a person can read, and the outbox: messages a person copies and sends themselves, with the states that
person records afterwards. Notification routes are simulated and send nothing. Nothing here sends anything
either, preserves anything in another system, or reaches a legal conclusion.
"""
from __future__ import annotations

import re

from pydantic import BaseModel

from ..authz import AuthContext
from ..domain import iso, make_id, parse_timestamp, sha256
from ..errors import CaseRefused, Forbidden, InvalidRequest
from ..opkit import Operation, Param, Setting  # noqa: F401  (what a package declares with)
from ..preservation import METHODS

NAME = "legal"
# Anyone who works a record may note that they sent a message about it. A board reader, a viewer and an
# auditor record nothing here, and a sample sign-in is no member, so it holds none of this.
_SENDERS = ("technician", "reviewer", "compliance", "legal", "security", "owner", "records", "privacy", "risk",
            "steward")
GRANTS: dict[str, frozenset[str]] = {role: frozenset({"outbox.record"}) for role in _SENDERS}


def _everyday(value) -> str:
    if value not in ("each", "daily", "weekly"):
        raise InvalidRequest("notice_everyday must be each, daily or weekly.")
    return value


def _quiet(value) -> str:
    if value in (None, ""):
        return ""
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d-(?:[01]\d|2[0-3]):[0-5]\d", value) \
            or value[:5] == value[6:]:
        raise InvalidRequest("notice_quiet_hours must be two different times such as 22:00-07:00, or empty for none.")
    return value


def _days(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 365:
        raise InvalidRequest("notice_retest_days must be a whole number of days from 0 to 365. 0 never asks.")
    return value


def _backup(value) -> str:
    if value not in ("technician", "security", "compliance"):
        raise InvalidRequest("notice_backup_role must be technician, security or compliance.")
    return value


SETTINGS: tuple[Setting, ...] = (
    Setting("notice_everyday", "What happens to an everyday notice, such as an overdue review: each (handed to the "
                               "routes as it arises), daily or weekly (kept in DeputyGuard for a digest). Simulated: "
                               "no digest is sent.", _everyday, "daily"),
    Setting("notice_quiet_hours", "Hours in the workspace's time zone during which a notice that is not urgent is "
                                  "held, such as 22:00-07:00. Empty for none. An urgent notice is never held.",
            _quiet, ""),
    Setting("notice_retest_days", "After how many days a route's accepted test is marked as due again. 0 never "
                                  "asks.", _days, 30, "integer"),
    Setting("notice_backup_role", "Which role takes an urgent alert that nobody marked as seen in five minutes: "
                                  "technician, security or compliance.", _backup, "technician"),
)

OUTBOX_STEPS = ("prepared", "sent", "seen", "done")
RESTRICTIONS = ("matters.read", "incidents.read", "compliance.read")
KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9:_.\-]{0,159}")
OUTBOX_SAYS = ("DeputyGuard sends nothing and tells nobody. A message here is text for a person to copy and send "
               "themselves. Each state is what a person recorded afterwards: entered by them, not verified.")


class OutboxMessage(BaseModel):
    id: str
    key: str
    to: str | None
    about: str | None
    state: str                       # not_recorded | prepared | sent | seen | done
    state_words: str
    steps: list[dict]                # {step, who, method, how, stated_at, note, recorded, verified, says}
    text_sha256: str | None          # the fingerprint of the text that was prepared. The text itself is not kept.
    text_length: int | None
    restricted_to: str | None        # the permission a reader needs, where the message concerns a restricted record
    sent_by_deputyguard: bool        # always false: nothing is sent in this build
    next: list[str]                  # the steps that can be recorded now


class OutboxPage(BaseModel):
    workspace: dict
    as_of: str
    messages: list[OutboxMessage]
    methods: list[dict]
    can_record: bool
    simulated: bool
    says: str


class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace                  # the workspace service: views, analysis, the other parts
        self.inv = workspace.inv             # the inventory service: store, clock, plan checks
        self.store = workspace.inv.store

    # -- the outbox: messages a person sends by hand --------------------------------------------------------------

    def _messages(self, tenant_id: str) -> dict[str, dict]:
        found: dict[str, dict] = {}
        for event in self.store.events(tenant_id, "outbox_step"):
            p = event.payload
            message = found.setdefault(p["key"], {"id": event.subject, "key": p["key"], "to": None, "about": None,
                                                  "sha": None, "length": None, "restricted_to": None, "steps": []})
            for name, kept in (("to", "to"), ("about", "about"), ("text_sha256", "sha"), ("text_length", "length"),
                               ("restricted_to", "restricted_to")):
                if p.get(name) is not None:
                    message[kept] = p[name]
            message["steps"].append(event)
        return found

    @staticmethod
    def _state(message: dict | None) -> str:
        done = {e.payload["step"] for e in message["steps"]} if message else set()
        return next((step for step in reversed(OUTBOX_STEPS) if step in done), "not_recorded")

    def _message(self, tenant_id: str, key: str, message: dict | None) -> OutboxMessage:
        base = self.ws.ext("base")
        steps, words = [], "Nothing is recorded yet. DeputyGuard has sent nothing: copy the text and send it yourself."
        for event in (message["steps"] if message else ()):
            p = event.payload
            recorded = base.recorded(tenant_id, event).model_dump()
            how = METHODS.get(p.get("method"))
            when = f" at {p['stated_at']}" if p.get("stated_at") else ""
            said = {"prepared": f"Prepared by {recorded['by_says']}. Not sent.",
                    "sent": f"Sent by {recorded['by_says']}{' ' + how if how else ''}{when}.",
                    "seen": f"Seen by {message['to'] or 'the recipient'}{when}, as {recorded['by_says']} recorded it.",
                    "done": f"Done{when}, as {recorded['by_says']} recorded it."}[p["step"]]
            steps.append({"step": p["step"], "who": recorded["by_says"], "method": p.get("method"), "how": how,
                          "stated_at": p.get("stated_at"), "note": p.get("note"), "recorded": recorded,
                          "verified": False, "says": f"{said} Entered by {recorded['by_says']}, not verified."})
        state = self._state(message)
        if steps:
            latest = next(s for s in reversed(steps) if s["step"] == state)
            words = latest["says"]
        following = {"not_recorded": ["prepared", "sent"], "prepared": ["prepared", "sent"], "sent": ["seen", "done"],
                     "seen": ["done"], "done": []}[state]
        return OutboxMessage(
            id=message["id"] if message else make_id("msg", tenant_id, key), key=key,
            to=message["to"] if message else None, about=message["about"] if message else None, state=state,
            state_words=words, steps=steps, text_sha256=message["sha"] if message else None,
            text_length=message["length"] if message else None,
            restricted_to=message["restricted_to"] if message else None, sent_by_deputyguard=False, next=following)

    def outbox_list(self, ctx: AuthContext, key: str | None = None) -> OutboxPage:
        """The messages people of this workspace recorded sending by hand, or one of them by its key. A message
        about a restricted record is listed only for somebody who may read that record."""
        self.inv.require(ctx, "inventory.read")
        view = self.inv.view(ctx)
        tenant = view.tenant
        found = self._messages(tenant.id)
        if key is not None:
            if not isinstance(key, str) or not KEY.fullmatch(key):
                raise InvalidRequest("key must be 1 to 160 letters, digits, dots, colons, underscores or hyphens.")
            one = found.get(key)
            if one and one["restricted_to"] and not ctx.allows(one["restricted_to"]):
                one = None                           # the same answer as for a message nobody has recorded
            rows = [self._message(tenant.id, key, one)]
        else:
            rows = [self._message(tenant.id, k, m) for k, m in found.items()
                    if not m["restricted_to"] or ctx.allows(m["restricted_to"])]
            rows.sort(key=lambda m: m.steps[-1]["recorded"]["at"], reverse=True)
        return OutboxPage(
            workspace={"id": tenant.id, "label": tenant.label, "synthetic": tenant.synthetic},
            as_of=iso(view.now), messages=rows, methods=[{"key": k, "words": v} for k, v in METHODS.items()],
            can_record=ctx.allows("outbox.record") and not tenant.synthetic, simulated=True, says=OUTBOX_SAYS)

    def outbox_note(self, tenant_id: str, actor: str, key: str, step: str, *, to: str, about: str, text: str | None,
                    method: str | None, stated_at: str | None, note: str | None, restricted_to: str | None) -> None:
        """Store one step. Used by ``outbox_record`` and by a record that mirrors its own step here."""
        self.store.append_event(tenant_id, "outbox_step", subject=make_id("msg", tenant_id, key), actor=actor,
                                at=self.inv.clock(), payload={
                                    "key": key, "step": step, "to": to, "about": about,
                                    "text_sha256": sha256(text) if text else None,
                                    "text_length": len(text) if text else None, "method": method,
                                    "stated_at": stated_at, "note": note, "restricted_to": restricted_to})

    def outbox_record(self, ctx: AuthContext, key: str, step: str, to: str | None = None, about: str | None = None,
                      text: str | None = None, method: str | None = None, at: str | None = None,
                      note: str | None = None, restricted_to: str | None = None) -> OutboxPage:
        """A person records that they prepared or sent a message, or that the recipient saw it or did it.

        It is their word, kept with their name and both times. Nothing is sent by this call, the text is not kept
        (only its fingerprint and length), and no state here is evidence that anybody outside was told."""
        self.inv.require(ctx, "outbox.record")
        view = self.inv.view(ctx)
        tenant_id = view.tenant.id
        if not isinstance(key, str) or not KEY.fullmatch(key):
            raise InvalidRequest("key must be 1 to 160 letters, digits, dots, colons, underscores or hyphens.")
        if step not in OUTBOX_STEPS:
            raise InvalidRequest("step must be prepared, sent, seen or done.")
        message = self._messages(tenant_id).get(key)
        limit = (message or {}).get("restricted_to") or restricted_to
        if restricted_to is not None and restricted_to not in RESTRICTIONS:
            raise InvalidRequest("restricted_to must be one of " + ", ".join(RESTRICTIONS) + ".")
        if message and restricted_to and message["restricted_to"] != restricted_to:
            raise InvalidRequest("Who may read this message was set when it was first recorded.")
        if limit and not ctx.allows(limit):
            raise Forbidden()
        state = self._state(message)
        if step not in {"not_recorded": ("prepared", "sent"), "prepared": ("prepared", "sent"),
                        "sent": ("seen", "done"), "seen": ("done",), "done": ()}[state]:
            raise CaseRefused("out_of_order", {
                "not_recorded": "Nothing is recorded as sent. Record that you sent it first.",
                "prepared": "Nothing is recorded as sent. Record that you sent it first.",
                "sent": "This message is already recorded as sent.",
                "seen": "This message is already recorded as seen.",
                "done": "This message is recorded as done. Nothing more is recorded on it."}[state])
        who = self.ws.typed_text(to, "to", 120, required=False) or (message or {}).get("to")
        what = self.ws.typed_text(about, "about", 160, required=False) or (message or {}).get("about")
        if not who or not what:
            raise InvalidRequest("Say who the message is to and what it is about.")
        if text is not None and (not isinstance(text, str) or not 1 <= len(text) <= 6000):
            raise InvalidRequest("text must be 1 to 6000 characters.")
        if step == "prepared" and not text:
            raise InvalidRequest("text is needed to record a message as prepared.")
        if step == "sent" and method not in METHODS:
            raise InvalidRequest("Say how you sent it: one of " + ", ".join(METHODS) + ".")
        if step != "sent" and method is not None and method not in METHODS:
            raise InvalidRequest("method must be one of " + ", ".join(METHODS) + ".")
        stated = None
        if at not in (None, ""):
            try:
                moment = parse_timestamp(at)
            except (ValueError, TypeError):
                raise InvalidRequest("at must be an ISO 8601 timestamp with a timezone.") from None
            if moment > view.now:
                raise InvalidRequest("at cannot be later than now.")
            stated = iso(moment)
        self.outbox_note(tenant_id, ctx.principal, key, step, to=who, about=what,
                         text=text if step in ("prepared", "sent") else None, method=method, stated_at=stated,
                         note=self.ws.typed_text(note, "note", 300, required=False), restricted_to=limit)
        return self.outbox_list(ctx, key)

    # -- G-095: everyday notices, worked out for the notice service ---------------------------------------------

    def everyday(self, view, an, ctx: AuthContext, add, retirements: list) -> None:
        """Everyday notices: the things Today lists that had no notice of their own. Each is worked out from the
        record it is about, names the system, and is kept in DeputyGuard unless the workspace chose otherwise."""
        from ..notify import SOON

        ws, now = self.ws, view.now
        midnight = lambda day: parse_timestamp(f"{day[:10]}T00:00:00Z")            # noqa: E731

        for due in ws._reviews_due(view, an):                                       # noqa: SLF001
            add("review_due", "technician", due.asset.id, due.next_review, 0,
                f"The review of {due.asset.name} was due {due.next_review[:10]} and none has been recorded since. "
                "Open its record.", midnight(due.next_review), "normal", f"/asset/{due.asset.id}",
                everyday=True, asset=due.asset.id)
        for row in ws._waiting(view):                                               # noqa: SLF001
            if row.status in ("stale", "degraded"):
                add("source_stale", "technician", f"{row.boundary}:{row.scope_id}", row.last_success_at or "never", 0,
                    f"{row.boundary} is {'out of date' if row.status == 'stale' else 'incomplete'}: {row.detail} "
                    "What it reported before is still shown, marked as old.",
                    parse_timestamp(row.last_success_at) if row.last_success_at else now, "normal", "/sources",
                    everyday=True)
        for note in ws.requests.notes(view, an):
            where = f"/requests/{note.id}"          # the screen's own address, so that the notice opens it and folds into its row
            if note.state == "in_review":
                add("request_waiting", "reviewer", note.id, 1, 0, f"Waiting for an approver: {note.title}.", now,
                    "normal", where, everyday=True, asset=note.asset.id)
            elif note.state in ("in_place_without_approval", "still_in_place_after_expiry", "broader_than_approved"):
                add("access_changed", "technician", note.id, note.state, 0, f"{note.title}. {note.next_step}.", now,
                    "normal", where, everyday=True, asset=note.asset.id)
        for _, case in ws.quarantines._rows(ctx, view, an):                         # noqa: SLF001
            if case.state != "open":
                continue
            business = case.clocks["business"]
            day = business.get("review_on") or business.get("review_due")
            try:
                review = midnight(day) if day else None
            except (ValueError, TypeError):
                review = None
            if business["state"] == "overdue":
                add("quarantine_review", "security", case.id, str(day), 1,
                    f"{case.number} · {case.asset.name} is out of service (quarantine) and its check-back date was "
                    f"{str(day)[:10]}. Nothing was released or removed. Extend it, draft a release or close the case.",
                    review or now, "high", f"/quarantine/{case.id}", everyday=True, asset=case.asset.id)
            elif review is not None and review - now <= SOON:
                add("quarantine_review", "security", case.id, str(day), 0,
                    f"{case.number} · {case.asset.name} is out of service (quarantine) and its check-back date is "
                    f"{str(day)[:10]}.", review - SOON, "normal", f"/quarantine/{case.id}", everyday=True,
                    asset=case.asset.id)
        for case in retirements:
            if case.decision in ("cancelled", "closed", "reopened"):
                continue
            overdue = [o for o in case.obligations if o["overdue"]]
            if overdue:
                add("handoff_waiting", "technician", case.id, f"{case.generation}:overdue", 1,
                    f"{case.number} · {case.asset.name}: the check of {overdue[0]['item']} was due "
                    f"{overdue[0]['review_on']}. Nothing was assumed gone. Ask its custodian what happened to it.",
                    now, "high", f"/retirement/{case.id}", everyday=True, asset=case.asset.id)
            elif case.decision == "incomplete":
                add("handoff_waiting", "technician", case.id, f"{case.generation}:incomplete", 0,
                    f"{case.number} · {case.asset.name}: a hand-off has no report from its system yet. Ask for the "
                    "reports that are missing.", now, "normal", f"/retirement/{case.id}", everyday=True,
                    asset=case.asset.id)
        if ws.destructions.has_cases(view.tenant.id):
            for note in ws.destructions.notes(ctx, view, an):
                if note.state in ("draft", "blocked", "reopened"):
                    add("disposal_case", "reviewer" if note.state == "draft" else "technician", note.id, note.state,
                        0, f"{note.title}. {note.detail}", now, "high" if note.state == "reopened" else "normal",
                        f"/destruction/{note.id}", everyday=True, asset=note.asset.id)

    # -- holds: a step with a custodian, mirrored into the outbox -------------------------------------------------

    def custodian_step(self, ctx: AuthContext, matter_id: str, hold_id: str, source: str, step: str,
                       by: str | None = None, method: str | None = None, at: str | None = None,
                       note: str | None = None):
        pres = self.ws.preservation
        after = pres.custodian_step(ctx, matter_id, hold_id, source, step, by=by, method=method, at=at, note=note)
        if step in ("told", "release_told"):
            hold = next(h for h in after.holds if h.id == hold_id)
            binding = next(b for b in hold.bindings if b.source == source)
            entry = binding.told if step == "told" else binding.release_told
            notice = binding.notice if step == "told" else binding.release_notice
            if notice is not None:
                reference = hold.reference or "a hold"
                self.outbox_note(ctx.tenant_id, ctx.principal, notice["key"], "sent",
                                 to=f"{binding.custodian} ({binding.source})",
                                 about=("Release of preservation notice " if step == "release_told"
                                        else "Preservation notice ") + reference,
                                 text=notice["text"], method=method, stated_at=entry["stated_at"], note=None,
                                 restricted_to="matters.read")
        return after


# An operation's own parameters may be called ``service``, so the two the table passes are positional only.
def _legal(name: str):
    return lambda inventory, ctx, /, **a: getattr(inventory.workspace.ext("legal"), name)(ctx, **a)


def _preservation(name: str):
    return lambda inventory, ctx, /, **a: getattr(inventory.workspace.preservation, name)(ctx, **a)


def _clocks(name: str):
    return lambda inventory, ctx, /, **a: getattr(inventory.workspace.clocks, name)(ctx, **a)


def _obligations(name: str):
    return lambda inventory, ctx, /, **a: getattr(inventory.workspace.obligations, name)(ctx, **a)


def _notify(name: str):
    return lambda inventory, ctx, /, **a: getattr(inventory.workspace.notify, name)(ctx, **a)


_MATTER = Param("matter_id", "The matter's identifier.", required=True, in_path=True)
_HOW = "How: one of " + ", ".join(METHODS) + "."

OPERATIONS: tuple[Operation, ...] = (
    # -- G-090: the outbox --
    Operation(
        name="outbox_list", path="/v1/outbox", permission="inventory.read",
        title="List the messages people sent by hand",
        description="Messages a person copied out of DeputyGuard and sent themselves, with the states that person "
                    "recorded: prepared, sent, seen, done. DeputyGuard sent none of them. Name a key to read one.",
        call=_legal("outbox_list"),
        params=(Param("key", "The key one message is filed under.", max_length=160),)),
    Operation(
        name="outbox_record", path="/v1/outbox", permission="outbox.record", method="POST",
        title="Record a step on a message you sent by hand",
        description="Records that you prepared or sent a message, or that its recipient saw it or did what it "
                    "asked. Your word, with your name: nothing is sent and nothing is verified.",
        call=_legal("outbox_record"),
        params=(Param("key", "The key the message is filed under.", required=True, max_length=160),
                Param("step", "prepared, sent, seen or done.", required=True),
                Param("to", "Who the message is to.", max_length=120),
                Param("about", "What it is about.", max_length=160),
                Param("text", "The text you prepared or sent. Only its fingerprint and length are kept.",
                      max_length=6000),
                Param("method", _HOW), Param("at", "When, if not now: an ISO 8601 timestamp with a timezone."),
                Param("note", "Anything else worth keeping, in a line.", max_length=300),
                Param("restricted_to", "The permission a reader needs, for a message about a restricted record: "
                                       + ", ".join(RESTRICTIONS) + "."))),
    # -- G-060, G-061, G-064: holds and matters --
    Operation(
        name="hold_custodian_step", path="/v1/matters/{matter_id}/custodian-steps", permission="matters.manage",
        method="POST", title="Record a step with a custodian",
        description="Records that a custodian was told of a hold, answered, or was told of its release: who, how "
                    "and when. A person's word, shown as entered and not verified. DeputyGuard told nobody, and "
                    "no step here confirms that anything is preserved.",
        call=_legal("custodian_step"),
        params=(_MATTER, Param("hold_id", "The hold.", required=True),
                Param("source", "The custodian's system, as named on the hold.", required=True, max_length=80),
                Param("step", "told, acknowledged or release_told.", required=True),
                Param("by", "Who told them, or who answered. Left out: you, or the custodian.", max_length=80),
                Param("method", _HOW, required=True),
                Param("at", "When it happened, if not now: an ISO 8601 timestamp with a timezone."),
                Param("note", "Anything else worth keeping, in a line.", max_length=300))),
    Operation(
        name="hold_place_scoped", path="/v1/matters/{matter_id}/scoped-holds", permission="matters.manage",
        method="POST", title="Place a hold over several systems and named things",
        description="A hold over any number of this workspace's systems and over things it has no record of: a "
                    "person, a mailbox, a vendor's logs. With a period and a written instruction. Only the systems "
                    "are restricted in DeputyGuard, which cannot stop deletion in another system.",
        call=_preservation("hold_place_scoped"),
        params=(_MATTER,
                Param("asset_ids", "The systems of this workspace it covers.", type="list", maximum=12),
                Param("scope", "What else it covers: {kind, name} each.", type="list", maximum=12),
                Param("items", "What is to be preserved, one to eight things.", type="list", required=True, maximum=8),
                Param("custodians", "Who holds it: {source, custodian, contact} each.", type="list", required=True,
                      maximum=12),
                Param("covers_from", "The first day of the period covered."),
                Param("covers_to", "The last day of the period covered."),
                Param("instruction", "The written instruction to custodians, in a line.", max_length=400),
                Param("basis", "Why, in counsel's words.", max_length=160))),
    Operation(
        name="hold_reports", path="/v1/matters/{matter_id}/reports", permission="matters.manage", method="POST",
        title="Import reports from custodians' systems, with the file's name",
        description="As the reports import, and keeps the name of the file the rows were read from, so that a "
                    "confirmation says which uploaded file it came from and who uploaded it.",
        call=_preservation("hold_readings"),
        params=(_MATTER, Param("collected_at", "When the file was collected.", required=True),
                Param("rows", "The rows: {hold, source, result, occurred_at, reported_by}.", type="list",
                      required=True, maximum=200),
                Param("file", "The file's name.", required=True, max_length=120))),
    Operation(
        name="matter_detail", path="/v1/matters/{matter_id}/details", permission="matters.manage", method="POST",
        title="Record when counsel learned of a matter, and a description",
        description="The day counsel learned of the matter and a description for counsel's own record. Shown to "
                    "counsel and to nobody else.",
        call=_preservation("matter_detail"),
        params=(_MATTER, Param("learned_on", "The day counsel learned of it."),
                Param("description", "A description, in counsel's words.", max_length=600))),
    Operation(
        name="matter_link", path="/v1/matters/{matter_id}/links", permission="matters.manage", method="POST",
        title="Link a matter to an incident",
        description="Counsel ties a matter to an incident. The incident shows nothing of it to anybody who cannot "
                    "read matters.",
        call=_preservation("matter_link"),
        params=(_MATTER, Param("incident_id", "The incident.", required=True))),
    Operation(
        name="incident_matters", path="/v1/incidents/{incident_id}/matters", permission="matters.read",
        title="List the matters linked to an incident",
        description="Counsel only. Everyone else is refused, whether a link exists or not.",
        call=_preservation("incident_matters"),
        params=(Param("incident_id", "The incident.", required=True, in_path=True),)),
    Operation(
        name="asset_matters", path="/v1/assets/{asset_id}/matters", permission="matters.read",
        title="List the matters whose holds cover a system",
        description="Counsel only. Everyone else sees one sentence and a reference on the system.",
        call=_preservation("asset_matters"),
        params=(Param("asset_id", "The system.", required=True, in_path=True),)),
    # -- G-088, G-092 to G-094: incidents and the next legal date --
    Operation(
        name="legal_date_next", path="/v1/legal-dates/next", permission=None,
        title="Say whether a legal date is running, and when",
        description="For every member, whatever their role: that a legal date is running in this workspace, when "
                    "it falls and who is named to see it done. Nothing about the incident or requirement it "
                    "belongs to.",
        call=_clocks("legal_date_next")),
    Operation(
        name="incident_report", path="/v1/incident-reports", permission="incidents.manage", method="POST",
        title="Open an incident with an account of what happened",
        description="Opens an incident from a person's account: what happened, a provider's name, the systems "
                    "affected, whether client information was involved, and the case it came from. Without a "
                    "rule set it is a plain record with no clocks. Nobody is notified.",
        call=_clocks("incident_report"),
        params=(Param("title", "A short title. It stays in DeputyGuard.", required=True, max_length=160),
                Param("what_happened", "What happened, in a sentence or two.", required=True, max_length=600),
                Param("pack", "An active rule set to open it under. Left out: no rule set and no clocks.",
                      max_length=40),
                Param("event", "The kind of event, under that rule set.", max_length=40),
                Param("zone", "The time zone its times are read in.", max_length=64),
                Param("provider", "The provider whose incident this is, if it is one.", max_length=120),
                Param("provider_told_at", "When the provider told you: an ISO 8601 timestamp with a timezone."),
                Param("asset_ids", "The systems affected.", type="list", maximum=12),
                Param("client_information", "Whether client information was involved: yes, no or not_known."),
                Param("sender_id", "The person who would send any notice.", max_length=64),
                Param("from_kind", "The kind of case it is opened from: quarantine, retirement or destruction."),
                Param("from_case_id", "That case.", max_length=64))),
    Operation(
        name="incident_account", path="/v1/incidents/{incident_id}/account", permission="incidents.manage",
        method="POST", title="Record or correct the account of an incident",
        description="What happened, the provider, the systems, whether client information was involved and who "
                    "would send any notice. What is left out keeps what was recorded. An incident with no rule "
                    "set can be put under an active one.",
        call=_clocks("incident_account"),
        params=(Param("incident_id", "The incident.", required=True, in_path=True),
                Param("what_happened", "What happened, in a sentence or two.", max_length=600),
                Param("provider", "The provider whose incident this is.", max_length=120),
                Param("provider_told_at", "When the provider told you: an ISO 8601 timestamp with a timezone."),
                Param("asset_ids", "The systems affected.", type="list", maximum=12),
                Param("client_information", "yes, no or not_known."),
                Param("sender_id", "The person who would send any notice.", max_length=64),
                Param("pack", "An active rule set to put it under, if it has none.", max_length=40))),
    # -- G-085: rule sets --
    Operation(
        name="exemption_record", path="/v1/obligations/exemptions", permission="obligations.approve", method="POST",
        feature="compliance", title="Record that a requirement is treated as exempt",
        description="Counsel records that a requirement is treated as exempt, with where the basis is kept and a "
                    "date to look again, or withdraws that record. A record and nothing more: it stops no clock "
                    "and is not a legal conclusion.",
        call=_obligations("exemption_record"),
        params=(Param("pack", "The rule set.", required=True, max_length=40),
                Param("key", "The requirement's key.", required=True, max_length=60),
                Param("basis_ref", "Where the basis is kept: a reference, not the reasoning.", max_length=200),
                Param("review_by", "A date to look at it again."),
                Param("state", "recorded (the default) or withdrawn.", max_length=12))),
    Operation(
        name="pack_validate", path="/v1/obligations/validations", permission="obligations.approve", method="POST",
        feature="compliance", title="Record that a version was checked against the current rule",
        description="Counsel records having checked a version of a rule set against the current rule, and where "
                    "the note of that check is kept. DeputyGuard checks nothing itself.",
        call=_obligations("pack_validate"),
        params=(Param("pack", "The rule set.", required=True, max_length=40),
                Param("version", "The version checked.", required=True, max_length=20),
                Param("checked_ref", "Where the note of the check is kept.", required=True, max_length=200))),
    # -- G-096, G-097: routes --
    Operation(
        name="audience_route_save", path="/v1/notifications/audience-routes", permission="routes.manage",
        method="POST", feature="routes", title="Give an audience a route of its own",
        description="A simulated route for one audience, tried before the workspace's routes. Leave the three "
                    "fields out to remove it. Counsel never has one. Nothing is sent.",
        call=_notify("audience_route_save"),
        params=(Param("audience", "technician, security, compliance or reviewer.", required=True),
                Param("service", "slack, teams or email."),
                Param("workspace_ref", "The identifier a provider issued for the team."),
                Param("conversation_ref", "The identifier a provider issued for the conversation."))),
    Operation(
        name="audience_route_test", path="/v1/notifications/audience-routes/test", permission="routes.manage",
        method="POST", feature="routes", title="Test an audience's own route",
        description="Hands one fixed line with nothing sensitive in it to the stand-in for that audience's route "
                    "and records whether it was accepted. Nothing leaves DeputyGuard.",
        call=lambda inventory, ctx, /, audience: inventory.workspace.notify.route_test(ctx, f"for_{audience}"),
        params=(Param("audience", "technician, security, compliance or reviewer.", required=True, max_length=12),)),
    Operation(
        name="route_name", path="/v1/notifications/route-names", permission="routes.manage", method="POST",
        feature="routes", title="Record what a route's team and channel are called",
        description="Names a person typed for a destination, kept as typed and shown as entered, not verified. "
                    "Nothing is looked up at a provider.",
        call=_notify("route_name"),
        params=(Param("route", "primary, fallback, or for_ and an audience.", required=True),
                Param("team_name", "What the team is called.", required=True, max_length=80),
                Param("channel_name", "What the channel or mailbox is called.", required=True, max_length=80))),
    Operation(
        name="routes_all", path="/v1/notifications/routes/all", permission="routes.manage",
        title="List the routes of every workspace you administer",
        description="One list of routes across the workspaces you administer, with a destination used by more "
                    "than one of them marked. A workspace you are not a member of is never named.",
        call=_notify("routes_all")),
)
