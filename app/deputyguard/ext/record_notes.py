"""Evidence by name, where an extract came from, and what only a person can say about a system.

Gap package ``record`` (G-036, G-046, G-047, G-048, G-077, G-116). An approval, what stops if a system is switched
off, a version and a link between two systems are entries a person makes. Each is kept in the workspace's own log
with who entered it, is worded "entered by a person, not verified", and is never stored as evidence: no check
turns green because of one.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from pydantic import BaseModel

from ..domain import iso, normalize_name, parse_timestamp
from ..errors import CaseRefused, Forbidden, InvalidRequest, NotFound
from ..known import Brought, Known, Provenance, known
from ..workspace import AssetName, HistoryEntry
from .base import Recorded

ANY_ID = re.compile(r"^[a-z]{2,4}_[0-9a-f]{20}$")
MAX_NAMES = 60
LOOK_BACK_DAYS = 3660                # an approval or a version change dated further back than this is refused
KIND_SAYS = {"system": "A system's own answer, read over a simulated connection",
             "file": "An uploaded file", "person": "Entered by a person, not verified"}
FINGERPRINT_OF = ("A fingerprint of what was kept from this extract: the rows as they were stored here, with the "
                  "extract's time and whether it was complete. It is not a fingerprint of the original file, which "
                  "is not kept.")
# A link between two systems, as it reads from each end.
RELATIONS = {"replaces": ("Replaces {other}", "Replaced by {other}"),
             "replaced_by": ("Replaced by {other}", "Replaces {other}"),
             "derived_from": ("Copied or adapted from {other}", "Copied or adapted into {other}"),
             "split_from": ("Split out of {other}", "{other} was split out of it")}
ENTERED = "Entered by a person, not verified. Nothing was changed in any other system."


class EvidenceName(BaseModel):
    id: str
    source: str                      # the source it came from, by name
    at: str                          # when the source says it happened
    says: str                        # what the record says, in a sentence, with no identifier in it
    known: Known


class EvidenceNames(BaseModel):
    records: list[EvidenceName]
    missing: int                     # asked for and not in this workspace, or not this caller's to read


class ApprovalEntry(BaseModel):
    approver: str
    at: str                          # the date the approver gave it
    version: str | None
    kept_in: str | None
    recorded: Recorded


class InPlace(BaseModel):
    versions: list[str]              # what a source reports as in place
    matches: str                     # yes | no | unknown
    says: str


class ApprovalView(BaseModel):
    asset: AssetName
    state: str                       # on_record | not_on_record
    register_says: str               # the one word the register carries
    approver: str | None
    at: str | None
    version: str | None
    kept_in: str | None
    known: Known | None
    recorded: Recorded | None
    in_place: InPlace
    earlier: list[ApprovalEntry]
    says: str
    can_record: bool
    note: str


class PurposeView(BaseModel):
    asset: AssetName
    state: str                       # on_record | not_on_record
    does: str | None
    volume: str | None
    fallback: str | None
    restore: str | None
    sentence: str                    # "If this is switched off: ..."
    register_purpose: str | None
    also_affected: list[str]         # who else leans on the same account or resource
    known: Known | None
    recorded: Recorded | None
    can_record: bool
    note: str


class VersionLine(BaseModel):
    label: str
    current: bool                    # a source reports it as the one in place now
    entered: bool                    # a person entered it; no source reported it
    source: str | None
    first_seen: str | None           # the first report that names it, or the date a person gave for the change
    what_changed: str | None
    known: Known
    recorded: Recorded | None


class LineageLine(BaseModel):
    relation: str
    says: str
    other: AssetName
    note: str | None
    known: Known
    recorded: Recorded


class VersionsView(BaseModel):
    asset: AssetName
    versions: list[VersionLine]
    lineage: list[LineageLine]
    says: str
    can_record: bool
    relations: dict[str, str]        # the links a form may offer
    note: str


def _lower(text: str) -> str:
    return text[:1].lower() + text[1:]


class Notes:
    """Mixed into the package's service beside ``Verdicts``."""

    # -- shared --

    def _recorded(self, view, event) -> Recorded:
        return self.ws.ext("base").recorded(view.tenant.id, event)

    def _entries(self, view, kind: str, subject: str | None) -> list:
        """What was entered about one subject, oldest first, as of the view's moment."""
        return [e for e in self.inv.store.events(view.tenant.id, kind) if e.subject == subject and e.at <= view.now]

    def _entered(self, view, event) -> Known:
        return known("person", source="An entry in this workspace", at=iso(event.at),
                     by=self.ws.ext("base").who(view.tenant.id, event.actor, event.actor_name))

    def _in_register(self, view, asset_id):
        agent = self.ws._agent(view, asset_id)
        if agent.lifecycle != "registered" or not agent.key:
            raise InvalidRequest("Only a registered system can carry this record.")
        return agent

    def _own_only(self, ctx, view, an, agent) -> bool:
        """A business owner enters these for the systems they answer for, and for no others."""
        if ctx.role != "owner":
            return True
        person = self.linked_person(view, an, ctx.principal)
        return person is not None and bool(an.roles_of(agent, person))

    def _may_enter(self, ctx, view, an, agent) -> bool:
        return (ctx.allows("record.annotate") and agent.lifecycle == "registered" and bool(agent.key)
                and self._own_only(ctx, view, an, agent))

    def _annotate(self, ctx, asset_id: str):
        view, an = self.ws._open(ctx, "record.annotate")
        agent = self._in_register(view, asset_id)
        if not self._own_only(ctx, view, an, agent):
            raise Forbidden()
        return view, an, agent

    def _past_date(self, value, name: str) -> str:
        """A date somebody gives for something that already happened: today or earlier, and not ancient."""
        today = self.inv.clock().date()
        try:
            chosen = date.fromisoformat(value) if isinstance(value, str) and len(value) == 10 else None
        except ValueError:
            chosen = None
        if chosen is None or not today - timedelta(days=LOOK_BACK_DAYS) <= chosen <= today:
            raise InvalidRequest(f"{name} must be a date (YYYY-MM-DD), today or earlier.")
        return chosen.isoformat()

    @staticmethod
    def _name(agent) -> AssetName:
        return AssetName(id=agent.id, name=agent.display_name or agent.key)

    def same_account(self, view, an, agent) -> tuple[str | None, list[str]]:
        """The account a person recorded it as running as, and the other systems recorded as running as the same."""
        contracts = an.decisions.contracts if an.decisions is not None else {}
        account = (contracts.get(agent.key) or {}).get("runs_as") if agent.key else None
        if not account:
            return None, []
        same = sorted({other.display_name or other.key for other in self.ws._registered(view)
                       if other.id != agent.id and other.key
                       and normalize_name((contracts.get(other.key) or {}).get("runs_as") or "") == normalize_name(account)})
        return account, same

    # -- evidence by name (G-046) and where it came from (G-047) --

    @staticmethod
    def _party(party) -> str:
        if party is None:
            return "an unnamed record"
        return party.display_name or (party.native.id if party.native else None) or "an unnamed record"

    def _says(self, view, record) -> str:
        """One evidence record as a sentence. Names in it are imported data, shown as text."""
        shown = view.evidence(record)
        subject, other, details = self._party(shown.subject), self._party(shown.object), record.details
        if record.kind == "object_seen":
            state = f", state {details['state']}" if details.get("state") else ""
            return f"Lists {subject}{state}."
        if record.kind == "relation_asserted":
            return f"Lists that {subject} {(record.action or 'relates to').replace('_', ' ')} {other}."
        if record.kind == "activity_observed":
            return f"Reports that {subject} did {record.action or 'something'} on {other}: {record.result or 'no result given'}."
        if record.kind == "agent_declared":
            return (f"Systems list entry for {subject}: lifecycle {details.get('lifecycle', 'not stated')}, "
                    + {"approved": "approval claimed", "unreviewed": "no approval claimed", None: "approval not stated"}.get(
                        details.get("approval"), f"listed as {details.get('approval')}") + ".")
        if record.kind == "deployment_mapped":
            version = f", version {details['revision_label']}" if details.get("revision_label") else ""
            return f"Maps {subject}, where it runs, to {other}{version}."
        if record.kind == "person_listed":
            return f"Staff list entry for {subject}: {record.result or 'status not given'}."
        if record.kind == "software_reported":
            return f"Reports {subject} on {details.get('device_count', 'an unstated number of')} devices."
        if record.kind == "installation_seen":
            return f"Lists {subject} as installed on one device."
        if record.kind == "product_reviewed":
            return f"Review of {subject}: {record.result or 'not stated'}."
        if record.kind == "usage_signal":
            return f"Usage signal for {subject}: {(record.result or 'not stated').replace('_', ' ')}."
        if record.kind == "decision_recorded":
            return f"Reference to a recorded decision: {record.result or 'outcome not stated'}."
        return f"A record of kind {record.kind.replace('_', ' ')}."

    def evidence_names(self, ctx, ids: str) -> EvidenceNames:
        """Name evidence records by their source and date, so that a list of them need not be a list of codes."""
        self.inv.require(ctx, "evidence.read")
        asked = [part.strip() for part in ids.split(",") if part.strip()]
        if not asked or len(asked) > MAX_NAMES or not all(ANY_ID.match(part) for part in asked):
            raise InvalidRequest(f"ids must be one to {MAX_NAMES} record identifiers, separated by commas.")
        view = self.inv.view(ctx)
        records, missing = [], 0
        for evidence_id in dict.fromkeys(asked):
            record = view.p.evidence.get(evidence_id)
            if record is None or not view.evidence_visible(record):
                missing += 1
                continue
            cfg = view.scope_cfg[record.scope_key]
            records.append(EvidenceName(id=record.id, source=cfg.label or cfg.key, at=record.occurred_at,
                                        says=self._says(view, record), known=self.known_of(view, [record.id])))
        return EvidenceNames(records=records, missing=missing)

    def _runs(self, view) -> dict:
        held = getattr(view, "_record_runs", None)
        if held is None:
            held = {(run.scope_key, run.run_id): run for run in self.inv.store.runs(view.tenant.id)}
            view._record_runs = held
        return held

    def provenance(self, view, record) -> Provenance:
        """Which extract one evidence record came from: the source, when, how much, whether whole, who brought it."""
        cfg, kind = view.scope_cfg[record.scope_key], self.kind_of(view, record.scope_key)
        run = self._runs(view).get((record.scope_key, record.run_id))
        words, event = self.who_brought(view, record.scope_key, record.run_id)
        brought = None
        if words:
            brought = Brought(by=event.actor if event else "fixture", by_says=words,
                              at=iso(event.at) if event else None,
                              recorded_at=iso(event.recorded_at) if event and event.recorded_at else None)
        return Provenance(
            source=cfg.label or cfg.key, kind=kind, kind_says=KIND_SAYS[kind],
            extract_at=iso(run.watermark or run.ended_at) if run else None,
            rows=run.rows_received if run else None, complete=run.complete if run else None,
            fingerprint=run.manifest_digest if run else None, fingerprint_of=FINGERPRINT_OF, brought=brought)

    # -- approval records (G-048) --

    def _versions_in_place(self, view, agent) -> list[str]:
        return sorted({d.revision_label for d in view.deployments_of(agent)[0] if d.revision_label})

    def _approval(self, ctx, view, an, agent) -> ApprovalView:
        entries = self._entries(view, "approval_recorded", agent.key) if agent.key else []
        made = [ApprovalEntry(approver=e.payload["approver"], at=e.payload["approved_on"],
                              version=e.payload.get("version"), kept_in=e.payload.get("kept_in"),
                              recorded=self._recorded(view, e)) for e in entries]
        # An approver's own decision here (package "lifecycle") is the same kind of entry, and the newer one leads.
        lifecycle = self.ws.ext("lifecycle")
        decided = lifecycle.standing_approval(view, agent)
        if decided is not None:
            made.append(ApprovalEntry(approver=lifecycle._who(view, decided), at=iso(decided.at)[:10],
                                      version=decided.payload["version"], kept_in=decided.payload["kept_in"],
                                      recorded=self._recorded(view, decided)))
            entries = [*entries, decided]
        latest, event = (made[-1], entries[-1]) if made else (None, None)
        register = agent.approval or "not stated"
        in_place = self._versions_in_place(view, agent)
        listed = " and ".join(in_place)
        if not in_place:
            matches = "unknown"
            compared = ("No source reports a version for it, so what was approved cannot be compared with what is "
                        "in place.")
        elif latest is None:
            matches, compared = "unknown", f"A source reports {listed} in place. No approval is on record to compare it with."
        elif not latest.version:
            matches = "unknown"
            compared = f"A source reports {listed} in place. The approval names no version, so the two cannot be compared."
        elif in_place == [latest.version]:
            matches, compared = "yes", f"The version a source reports in place, {listed}, is the one the approval names."
        else:
            matches = "no"
            compared = (f"The approval names {latest.version}. A source reports {listed} in place. By their labels, "
                        "what is in place is not what was approved.")
        if latest is not None:
            says = (f"Approved by {latest.approver} on {latest.at}"
                    + (f", version {latest.version}. " if latest.version else ", with no version recorded. ")
                    + (f"Kept in: {latest.kept_in}. " if latest.kept_in else "Where it is kept was not recorded. ")
                    + ("Decided under their own sign-in." if event is decided else
                       f"Entered by {latest.recorded.by_says}, not verified."))
        elif register in ("approved", "restricted"):
            says = (f"The systems list lists it as {register}, with no approver, date, version or place where the "
                    "approval is kept on record here.")
        else:
            says = f"No approval is on record here. The systems list lists it as {register}."
        return ApprovalView(
            asset=self._name(agent), state="on_record" if latest else "not_on_record", register_says=register,
            approver=latest.approver if latest else None, at=latest.at if latest else None,
            version=latest.version if latest else None, kept_in=latest.kept_in if latest else None,
            known=self._entered(view, event) if event else None, recorded=latest.recorded if latest else None,
            in_place=InPlace(versions=in_place, matches=matches, says=compared), earlier=list(reversed(made[:-1])),
            says=says, can_record=self._may_enter(ctx, view, an, agent) and not lifecycle.proposed_here(view, agent),
            note=ENTERED)

    def approval_get(self, ctx, asset_id: str) -> ApprovalView:
        view, an = self.ws._open(ctx)
        return self._approval(ctx, view, an, self.ws._agent(view, asset_id))

    def approval_record(self, ctx, asset_id: str, approver: str | None = None, approved_on: str | None = None,
                        version: str | None = None, kept_in: str | None = None) -> ApprovalView:
        """Enter who approved a system, when, which version and where the approval is kept. A person's word."""
        view, an, agent = self._annotate(ctx, asset_id)
        ws = self.ws
        if ws.ext("lifecycle").proposed_here(view, agent):
            raise CaseRefused("decision_needed", "This system was proposed here. Its approver decides under their own "
                                                 "sign-in, on this record.")
        payload = {"approver": ws.typed_text(approver, "approver", 120),
                   "approved_on": self._past_date(approved_on, "approved_on")}
        for name, value, limit in (("version", version, 40), ("kept_in", kept_in, 300)):
            text = ws.typed_text(value, name, limit, required=False)
            if text:
                payload[name] = text
        self.inv.store.append_event(view.tenant.id, "approval_recorded", subject=agent.key, actor=ctx.principal,
                                    at=self.inv.clock(), payload=payload)
        return self.approval_get(ctx, asset_id)

    # -- what stops if it is switched off (G-077) --

    def _also_affected(self, view, an, agent) -> list[str]:
        out = []
        for shared in an.exit_plan(agent).shared:
            names = sorted({c.agent_name or c.agent_key for c in shared.consumers
                            if c.agent_id and c.agent_id != agent.id} - {None})
            thing = shared.resource.display_name or shared.resource.native.id
            hidden = f" and {shared.consumers_omitted} more that your role cannot see" if shared.consumers_omitted else ""
            if names or hidden:
                listed = " and ".join(names) if names else "Other systems"
                out.append(f"{listed}{hidden} also use{'s' if len(names) == 1 and not hidden else ''} {thing}, by "
                           "what a source lists. Switching that off would affect them.")
        account, same = self.same_account(view, an, agent)
        if same:
            out.append(f"{' and '.join(same)} {'is' if len(same) == 1 else 'are'} recorded as running as the same "
                       f"account ({account}), by a person's answer. Switching that account off would stop "
                       f"{'it' if len(same) == 1 else 'them'} too.")
        return out

    def _purpose(self, ctx, view, an, agent) -> PurposeView:
        entries = self._entries(view, "purpose_recorded", agent.key) if agent.key else []
        event = entries[-1] if entries else None
        held = event.payload if event else {}
        if event is None:
            sentence = "If this is switched off: what stops is not known. Nobody has entered what it does, how much, " \
                       "what people do meanwhile or how to turn it back on."
            if agent.purpose:
                sentence += f" The systems list gives its purpose as: {agent.purpose.rstrip(". ")}."
        else:
            sentence = (f"If this is switched off: this work stops: {held['does']}. "
                        f"How much: {held.get('volume') or 'not entered'}. "
                        f"Meanwhile: {held.get('fallback') or 'no fallback entered'}. "
                        f"To turn it back on: {held.get('restore') or 'not entered'}.")
        return PurposeView(
            asset=self._name(agent), state="on_record" if event else "not_on_record", does=held.get("does"),
            volume=held.get("volume"), fallback=held.get("fallback"), restore=held.get("restore"), sentence=sentence,
            register_purpose=agent.purpose, also_affected=self._also_affected(view, an, agent),
            known=self._entered(view, event) if event else None,
            recorded=self._recorded(view, event) if event else None,
            can_record=self._may_enter(ctx, view, an, agent), note=ENTERED)

    def purpose_get(self, ctx, asset_id: str) -> PurposeView:
        view, an = self.ws._open(ctx)
        return self._purpose(ctx, view, an, self.ws._agent(view, asset_id))

    def purpose_record(self, ctx, asset_id: str, does: str | None = None, volume: str | None = None,
                       fallback: str | None = None, restore: str | None = None) -> PurposeView:
        """Enter what work stops if a system is switched off, how much, the fallback and how to turn it back on."""
        view, an, agent = self._annotate(ctx, asset_id)
        payload = {"does": self.ws.typed_text(does, "does", 300)}
        for name, value in (("volume", volume), ("fallback", fallback), ("restore", restore)):
            text = self.ws.typed_text(value, name, 300, required=False)
            if text:
                payload[name] = text
        self.inv.store.append_event(view.tenant.id, "purpose_recorded", subject=agent.key, actor=ctx.principal,
                                    at=self.inv.clock(), payload=payload)
        return self.purpose_get(ctx, asset_id)

    # -- version history and lineage (G-116) --

    def _reported_versions(self, view, agent) -> list[VersionLine]:
        """Each version label a source has reported, with the first report that named it."""
        current = set(self._versions_in_place(view, agent))
        first: dict[str, object] = {}
        for deployment in view.deployments_of(agent)[0]:
            for evidence_id in deployment.evidence:
                record = view.p.evidence.get(evidence_id)
                label = record.details.get("revision_label") if record is not None else None
                if not label or not view.evidence_visible(record):
                    continue
                held = first.get(label)
                if held is None or parse_timestamp(record.occurred_at) < parse_timestamp(held.occurred_at):
                    first[label] = record
        lines = []
        for label, record in first.items():
            cfg = view.scope_cfg[record.scope_key]
            lines.append(VersionLine(label=label, current=label in current, entered=False, source=cfg.label or cfg.key,
                                     first_seen=record.occurred_at, what_changed=None,
                                     known=self.known_of(view, [record.id], "declared"), recorded=None))
        return lines

    def _lineage(self, view, agent) -> list[LineageLine]:
        by_key = {a.key: a for a in view.agents() if a.key}
        lines = []
        for event in self.inv.store.events(view.tenant.id, "lineage_recorded"):
            if event.at > view.now or agent.key not in (event.subject, event.payload["other_key"]):
                continue
            forward = event.subject == agent.key
            other = by_key.get(event.payload["other_key"] if forward else event.subject)
            if other is None:
                continue                # the other system is not this caller's to see
            words = RELATIONS[event.payload["relation"]][0 if forward else 1]
            lines.append(LineageLine(
                relation=event.payload["relation"], says=words.format(other=other.display_name or other.key),
                other=self._name(other), note=event.payload.get("note"), known=self._entered(view, event),
                recorded=self._recorded(view, event)))
        return lines

    def _versions(self, ctx, view, an, agent) -> VersionsView:
        reported = self._reported_versions(view, agent)
        entered = [VersionLine(label=e.payload["version"], current=False, entered=True, source=None,
                               first_seen=e.payload["changed_on"], what_changed=e.payload.get("what_changed"),
                               known=self._entered(view, e), recorded=self._recorded(view, e))
                   for e in (self._entries(view, "version_recorded", agent.key) if agent.key else [])]
        lines = sorted(reported + entered, key=lambda line: ((line.first_seen or "")[:10], line.label), reverse=True)
        if reported and len(reported) == 1 and not entered:
            says = (f"{reported[0].source} reports version {reported[0].label}. Earlier versions are not on record: a "
                    "source reports the version in place and nobody has entered a change.")
        elif reported:
            says = (f"{len(lines)} versions are on record. A source reports the one in place; a line a person entered "
                    "says so.")
        elif entered:
            says = "No source reports a version for it. What is listed was entered by a person and is not verified."
        else:
            says = "No source reports a version for it, and nobody has entered one."
        return VersionsView(
            asset=self._name(agent), versions=lines, lineage=self._lineage(view, agent) if agent.key else [],
            says=says, can_record=self._may_enter(ctx, view, an, agent),
            relations={key: words[0].format(other="another system") for key, words in RELATIONS.items()},
            note=ENTERED)

    def versions_get(self, ctx, asset_id: str) -> VersionsView:
        view, an = self.ws._open(ctx)
        return self._versions(ctx, view, an, self.ws._agent(view, asset_id))

    def version_record(self, ctx, asset_id: str, version: str | None = None, changed_on: str | None = None,
                       what_changed: str | None = None) -> VersionsView:
        """Enter a version of a system and when it changed. A person's word: no source reported it."""
        view, an, agent = self._annotate(ctx, asset_id)
        payload = {"version": self.ws.typed_text(version, "version", 40),
                   "changed_on": self._past_date(changed_on, "changed_on")}
        text = self.ws.typed_text(what_changed, "what_changed", 300, required=False)
        if text:
            payload["what_changed"] = text
        self.inv.store.append_event(view.tenant.id, "version_recorded", subject=agent.key, actor=ctx.principal,
                                    at=self.inv.clock(), payload=payload)
        return self.versions_get(ctx, asset_id)

    def lineage_record(self, ctx, asset_id: str, relation: str | None = None, other_asset_id: str | None = None,
                       note: str | None = None) -> VersionsView:
        """Enter a link between two systems of this workspace: one replaces, or was made from, the other."""
        view, an, agent = self._annotate(ctx, asset_id)
        if relation not in RELATIONS:
            raise InvalidRequest("relation must be one of " + ", ".join(RELATIONS) + ".")
        try:
            other = self._in_register(view, other_asset_id)
        except NotFound:
            raise InvalidRequest("other_asset_id must be another system on this workspace's systems list.") from None
        if other.id == agent.id:
            raise InvalidRequest("A system cannot be linked to itself.")
        payload = {"relation": relation, "other_key": other.key}
        text = self.ws.typed_text(note, "note", 300, required=False)
        if text:
            payload["note"] = text
        self.inv.store.append_event(view.tenant.id, "lineage_recorded", subject=agent.key, actor=ctx.principal,
                                    at=self.inv.clock(), payload=payload)
        return self.versions_get(ctx, asset_id)

    # -- history lines (G-036) --

    def history_lines(self, an, agent) -> list[HistoryEntry]:
        """What this package adds to a system's history: each check a case confirmed, each case step, each entry."""
        view = an.v
        base = self.ws.ext("base")
        lines: list[HistoryEntry] = []
        words = {"quarantine": "out-of-service case", "retirement": "retirement case", "destruction": "disposal case"}
        for kind, cases in self.cases_of(view, an, agent).items():
            for case in cases:
                for check in getattr(case, "checks", []) or []:
                    if check.get("state") != "verified" or not check.get("verified_at"):
                        continue
                    label, desired = check.get("label") or "A check", check.get("desired") or ""
                    source = check.get("authority") or "its source"
                    if desired and label.lower().endswith(" " + desired.lower()):
                        said = f"Checked, and it was {desired}: {_lower(label[:-len(desired) - 1])}."
                    else:
                        said = f"Checked, and confirmed: {_lower(label)}."
                    lines.append(HistoryEntry(
                        at=check["verified_at"], type="check_confirmed", evidence=[], kind="evidence", source=source,
                        check=label, text=f"{said} Report from {source} on {words[kind]} {case.number}."))
                for step in case.history:
                    lines.append(HistoryEntry(
                        at=step["at"], type="case", evidence=[], kind="case",
                        who=base.who(view.tenant.id, step["by"]) if step.get("by") else None,
                        text=f"{words[kind].capitalize()} {case.number}: {step['text']}"))
        if not agent.key:
            return lines

        def entered(event, kind: str, text: str, reason: str | None = None) -> None:
            lines.append(HistoryEntry(
                at=iso(event.at), type=kind, text=text, evidence=[], kind="entry", reason=reason,
                who=base.who(view.tenant.id, event.actor, event.actor_name),
                recorded_at=iso(event.recorded_at) if event.recorded_at else None))

        for event in self._entries(view, "approval_recorded", agent.key):
            p = event.payload
            entered(event, "approval_entered", f"Approval entered: by {p['approver']} on {p['approved_on']}"
                    + (f", version {p['version']}" if p.get("version") else "") + ". Not verified.")
        for event in self._entries(view, "purpose_recorded", agent.key):
            entered(event, "purpose_entered", "What stops if it is switched off was entered. Not verified.")
        for event in self._entries(view, "version_recorded", agent.key):
            p = event.payload
            entered(event, "version_entered", f"Version {p['version']} entered, changed on {p['changed_on']}. "
                    "Not verified.", p.get("what_changed"))
        for line in self._lineage(view, agent):
            lines.append(HistoryEntry(at=line.recorded.at, type="lineage_entered", evidence=[], kind="entry",
                                      text=f"Link entered: {line.says}. Not verified.", reason=line.note,
                                      who=line.recorded.by_says, recorded_at=line.recorded.recorded_at))
        return lines

