"""One system's record: what its header says, and what other records are linked to it.

Next build, package ``agent``. Two reads and no write.

The header gives the facts a person needs before anything else: where the system stands, its risk tier, who answers
for it, its approval, the rule sets that reach it, its next review and its open items. Each carries the source it
rests on, a date and how firmly it is known. Where two sources state different things, or a claim has no evidence
behind it, that is named beside them. What a source says about risk or approval is that source's claim: it never
becomes this product's own tier or an approval. One next step is worked out for the role that is reading.

What is linked is gathered from each other part's own read, under that part's own permission and plan checks and
before anything is counted. A kind of record a role may not open is left out for every system alike, whether or not
there is anything in it, so that its absence says nothing. A hold is a reference to everybody but counsel.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict

from .. import preservation
from ..authz import ROLE_PERMISSIONS, ROLE_TITLES, AuthContext, permissions_for
from ..domain import iso, normalize_name
from ..known import known
from ..opkit import Operation, Param

NAME = "agent"
GRANTS: dict[str, frozenset[str]] = {}
SETTINGS: tuple = ()

NOT_SET, NOT_RECORDED = "Not set", "Not recorded"
TYPES = {"agent": "Agent", "automation": "Automation", "tool": "AI tool", "unclassified": "Type not recorded"}
RISK_ORDER = {"low": 0, "medium": 1, "high": 2}
GONE = {"departed": "has left", "leaving": "is leaving", "not_matched": "is not on the staff list"}
APPLIES = {"applies": "applies", "does_not_apply": "does not apply", "unknown": "not known"}
MISSING = {"vendor_revision": "the outside score's revision", "notice_reference": "a reference to the notice",
           "model_revision": "the model revision", "human_review": "a review record",
           "reason": "a reference to the recorded reason", "deployment": "the system that issued it"}
CLOCK_OPEN = ("running", "overdue", "waiting")
CASE_WORD = {"quarantine": "Out of service", "retirement": "Retirement", "destruction": "Disposal"}


class Page(BaseModel):
    """A plain answer. Each field is named where it is built."""

    model_config = ConfigDict(extra="allow")


def _n(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else many or one + 's'}"


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}" if items else ""


class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace
        self.inv = workspace.inv

    # -- shared --

    def _role(self, ctx: AuthContext) -> str | None:
        return self.ws.ext("inventory")._role(ctx)                                             # noqa: SLF001

    def _read(self, name: str, ctx: AuthContext, **arguments) -> dict | None:
        """Another part's read, under its own permission and plan checks. None where this caller may not have it."""
        return self.ws.ext("people")._read(name, ctx, **arguments)                             # noqa: SLF001

    def _declared(self, view, agent) -> list[dict]:
        """The newest thing each source this caller can see says about the system, in the order the record keeps:
        newest first, and of two at the same moment the one that lists it first."""
        wanted = [e for e in view.evidence_ids(agent.evidence) if e in view.p.evidence]
        payloads = {o.evidence_id: o.payload for o in self.inv.store.observations(view.tenant.id)
                    if o.kind == "agent_declared"} if wanted else {}
        found: dict[str, dict] = {}
        for evidence_id in wanted:
            record = view.p.evidence[evidence_id]
            if record.scope_key in found or evidence_id not in payloads:
                continue
            cfg = view.scope_cfg[record.scope_key]
            found[record.scope_key] = {"source": cfg.label or cfg.key, "at": record.occurred_at,
                                       "evidence": evidence_id, "says": payloads[evidence_id]}
        return list(found.values())

    def _known(self, view, rows: list[dict]) -> tuple[dict | None, list[str]]:
        evidence = [r["evidence"] for r in rows]
        held = self.ws.ext("record").known_of(view, evidence) if evidence else known("unknown")
        return held.model_dump(), evidence

    # -- the header (AGT-1, AGT-2, AGT-3) --

    def header(self, ctx: AuthContext, asset_id: str) -> Page:
        view, an = self.ws._open(ctx)                                                          # noqa: SLF001
        agent = self.ws._agent(view, asset_id)                                                 # noqa: SLF001
        inventory, record = self.ws.ext("inventory"), self.ws.ext("record")
        declared = self._declared(view, agent)
        verdict = record.verdict_of(view, an, agent)
        findings = [f for f in self.ws.findings(an) if f.subject.type == "asset" and f.subject.id == agent.id]
        slots = {s.role: s for s in an.owner_slots(agent)}
        stated, stated_evidence = self._known(view, declared[:1])

        cells = self._cells(ctx, view, an, agent)
        entry = record._approval(ctx, view, an, agent)                                         # noqa: SLF001
        approval = dict(cells["approval"]) if cells else self._approval(entry)
        claims = [d for d in declared if d["says"].get("approval") in ("approved", "restricted")]
        held, evidence = self._known(view, claims[:1]) if approval["state"] == "claimed" else (None, [])
        approval.update(known=entry.known.model_dump() if entry.known else held, evidence=evidence)

        review = inventory._review_cell(an, agent, inventory._asked(view), view.tenant.id)     # noqa: SLF001
        kept = self.ws._review(an, agent.key)                                                  # noqa: SLF001
        if kept is not None:
            review["known"] = known("person", by=self.ws.ext("base").who(view.tenant.id, kept.recorded_by),
                                    at=kept.recorded_at).model_dump()
        elif review["date"]:
            review["known"], review["evidence"] = stated, stated_evidence

        facts: dict[str, Any] = {
            "stage": {"says": verdict.stage_says, "stage": verdict.stage, "since": agent.lifecycle_since,
                      "note": verdict.remains_says, "known": verdict.known.model_dump(), "evidence": stated_evidence},
            "tier": self._tier(view, declared),
            "accountable": self._owner(view, an, agent, slots["business"], declared),
            "technical": self._owner(view, an, agent, slots["technical"], declared),
            "approval": approval,
            "rules": self._rules(ctx, view, agent),
            "next_review": review,
            "open_items": {"says": _n(len(findings), "open item") if findings else "None", "count": len(findings),
                           "items": [{"id": f.id, "title": f.title} for f in findings]},
        }
        if cells:
            facts["stage"].update(says=cells["stage"]["says"], stage=cells["stage"]["stage"], since=cells["stage"]["since"])
            if cells["tier"]:
                facts["tier"].update({k: cells["tier"][k] for k in ("says", "tier", "reason")})
        # A sampled decision with no support is not an open item of the workbench. "None" beside it would still mislead.
        sampled = self._exams(ctx, view, agent)
        lacking = None if sampled is None else len({d["id"] for _, ds in sampled for d in ds if not d["supported"]})
        facts["open_items"]["gaps"] = lacking
        if lacking and not findings:
            facts["open_items"]["says"] = _n(lacking, "decision lacks evidence", "decisions lack evidence")
        role = self._role(ctx)
        return Page(
            asset={"id": agent.id, "name": agent.display_name, "key": agent.key, "purpose": agent.purpose,
                   "type": agent.asset_type, "type_says": TYPES.get(agent.asset_type, agent.asset_type)},
            as_of=iso(view.now), sample=view.tenant.synthetic, role=role, facts=facts,
            conflicts=self._conflicts(view, an, agent, declared, approval, verdict, slots),
            next_step=self._next(ctx, view, an, agent, role, facts, findings, verdict))

    def _cells(self, ctx, view, an, agent) -> dict | None:
        """Stage, tier and approval as the lifecycle package words them, or None where that package is not here."""
        from . import BY_NAME                                    # late: the list of packages imports this one

        return self.ws.ext("lifecycle").cells(ctx, view, an, agent) if "lifecycle" in BY_NAME else None

    @staticmethod
    def _approval(held) -> dict:
        cell = {"approver": held.approver, "at": held.at, "version": held.version, "detail": held.says}
        if held.state == "on_record":
            return {"state": "out_of_date", "says": "Approval out of date", **cell} if held.in_place.matches == "no" \
                else {"state": "approved", "says": "Approved", **cell}
        if held.register_says in ("approved", "restricted"):
            return {"state": "claimed", "says": "Approval claimed, no record", **cell}
        return {"state": "none", "says": "No approval on record", **cell}

    def _tier(self, view, declared: list[dict]) -> dict:
        """No tier is worked out here. A source's risk class is shown as what that source says, and named."""
        said = [d for d in declared if d["says"].get("risk_class") in RISK_ORDER]
        said.sort(key=lambda d: -RISK_ORDER[d["says"]["risk_class"]])            # where sources differ, the higher one
        cell = {"says": NOT_SET, "tier": None, "reason": None, "claim": None, "known": None, "evidence": []}
        if said:
            top = said[0]
            value = top["says"]["risk_class"]
            cell["claim"] = {"value": value, "source": top["source"], "at": top["at"],
                             "says": f"{top['source']} says risk class {value}",
                             "also": [d["source"] for d in said[1:] if d["says"]["risk_class"] == value]}
            cell["known"], cell["evidence"] = self._known(view, [top])
        return cell

    def _owner(self, view, an, agent, slot, declared: list[dict]) -> dict:
        field = {"business": "business_owner", "technical": "technical_owner", "backup": "deputy"}[slot.role]
        cell = {"says": slot.name or "Nobody", "name": slot.name, "person_id": slot.person_id,
                "state": slot.roster_status, "end_date": slot.end_date, "basis": slot.basis,
                "note": GONE.get(slot.roster_status) if slot.name else None, "proposed": None,
                "known": None, "evidence": []}
        taken = None if slot.role == "technical" else self.ws._assignments(an, slot.role).get(agent.key)  # noqa: SLF001
        if taken is not None and taken.state == "awaiting_acceptance":
            cell["proposed"] = taken.owner.name                  # asked, and not yet their answer
        if slot.basis == "accepted":
            if taken is not None and taken.recorded_at:
                cell["known"] = known("person", by=self.ws.ext("base").who(view.tenant.id, taken.recorded_by),
                                      at=taken.recorded_at).model_dump()
        elif slot.name:
            naming = [d for d in declared if d["says"].get(field) or d["says"].get(f"{field}_ref")]
            cell["known"], cell["evidence"] = self._known(view, naming[:1])
        return cell

    def _rows(self, ctx: AuthContext, view, agent) -> list | None:
        """The rule-set rows of one system, or None for a role or a plan that does not read them."""
        if not ctx.allows("compliance.read") or not self.inv.plan_allows(ctx, "compliance"):
            return None
        return [r for r in self.ws.obligations._rows(view) if r.asset["id"] == agent.id]        # noqa: SLF001

    @staticmethod
    def _title(pack: str) -> str:
        from ..obligations import CATALOGUE

        return CATALOGUE[pack]["title"] if pack in CATALOGUE else pack

    def _rules(self, ctx: AuthContext, view, agent) -> dict | None:
        rows = self._rows(ctx, view, agent)
        if rows is None:
            return None
        sets = [{"id": r.id, "pack": r.pack, "title": self._title(r.pack), "decision": r.decision, "state": r.state,
                 "says": r.says, "at": r.reviewed_at or r.decided_at, "basis": r.basis} for r in rows]
        applies = [s for s in sets if s["decision"] == "applies"]
        if not sets:
            says = "No rule set switched on"
        elif applies:
            says = f"{_n(len(applies), 'rule set')} {'applies' if len(applies) == 1 else 'apply'}"
        elif all(s["state"] == "not_assessed" for s in sets):
            says = "Not assessed"
        elif all(s["decision"] == "does_not_apply" for s in sets):
            says = "None applies"
        else:
            says = "Not settled"
        first = next((r for r in rows if r.decided_by), None)
        by = self.ws.ext("base").who(view.tenant.id, first.decided_by) if first else None
        return {"says": says, "sets": sets, "evidence": [],
                "known": known("person", source="Rule-set decisions here", by=by, at=first.decided_at).model_dump()
                if first else None}

    # -- where records disagree --

    def _conflicts(self, view, an, agent, declared, approval, verdict, slots) -> list[dict]:
        found: list[dict] = []

        def add(key: str, says: str, readings: list[tuple], why: str, governs: str | None = None, at: str | None = None):
            found.append({"key": key, "says": says, "why": why, "governs": governs, "at": at,
                          "readings": [{"source": s, "says": t, "at": when} for s, t, when in readings]})

        claims = [(d["source"], f"lists it as {d['says']['approval']}", d["at"]) for d in declared
                  if d["says"].get("approval") in ("approved", "restricted")]
        if approval["state"] == "claimed":
            add("approval", approval["says"], [claims[0] if claims else ("The systems list", "lists it as approved", None),
                                               ("Approval records here", "no approval is on record", None)],
                "A list saying so is a claim. Nobody has entered who approved it, when or for which version.",
                "Approval records here", "approval")
        elif approval["state"] == "out_of_date":
            add("approval", approval["says"],
                [("Approval records here", f"version {approval['version']} was approved" if approval["version"]
                  else "an approval was entered", approval["at"]),
                 ("What stands now", approval["detail"], None)],
                "The approval on record no longer covers the system as it is now.", None, "approval")
        if verdict.disagrees is not None:
            d = verdict.disagrees
            said = "".join(f"{r.source} says: {r.says}. " for r in d.readings)
            add("stage", d.says, [(r.source, r.says, r.at) for r in d.readings], d.why.removeprefix(said),
                d.governs, "records-disagree")
        for key, says, field, word, silent in (
                ("risk", "Sources disagree on its risk class", "risk_class", "risk class", ("unclassified",)),
                ("prohibited", "Sources disagree on its approval", "approval", "listed as", ("unreviewed",)),
                ("status", "Sources disagree on whether it is in use", "lifecycle", "listed as", ())):
            values = [d for d in declared if d["says"].get(field) and d["says"][field] not in silent]
            if len({d["says"][field] for d in values}) > 1:
                add(key, says, [(d["source"], f"{word} {str(d['says'][field]).replace('_', ' ')}", d["at"]) for d in values],
                    "The higher class is the one shown here." if key == "risk" else
                    f"The newest is the one shown here: {values[0]['source']}.")
        for role, key, field, word in (("business", "owner", "business_owner", "accountable owner"),
                                       ("technical", "technical", "technical_owner", "technical owner")):
            slot = slots[role]
            if slot.basis != "accepted":
                named = [d for d in declared if d["says"].get(field)]
                if len({d["says"].get(f"{field}_ref") or normalize_name(d["says"][field]) for d in named}) > 1:
                    add(key, f"Sources name a different {word}",
                        [(d["source"], f"names {d['says'][field]}", d["at"]) for d in named],
                        f"The newest is the one shown here: {named[0]['source']}.", None, "assignment")
                    continue
            if slot.name and slot.roster_status == "departed":
                says = f"Its {word} has left"
                add(key, says, [(named[0]["source"] if slot.basis != "accepted" and named else "Owner records here",
                                 f"names {slot.name}", None),
                                ("The staff list", "says they have left", slot.end_date)],
                    "Somebody who has left cannot answer for it.", "The staff list", "assignment")
        return found

    # -- the one next step (AGT-3) --

    def _next(self, ctx, view, an, agent, role, facts, findings, verdict) -> dict:
        """The first thing on this record that the reading role does. Disposal is never it: that is reached from the
        retirement of a system and is not offered as the way forward here."""
        held = permissions_for(role) if role in ROLE_PERMISSIONS else ctx.permissions
        sample, listed = view.tenant.synthetic, bool(agent.key) and agent.lifecycle == "registered"
        title = ROLE_TITLES.get(role, "reader")

        def step(key: str, label: str, why: str, *, needs: str | None = None, at: str | None = None,
                 card: str | None = None, href: str | None = None, kind: str = "do") -> dict:
            """``at`` is the control. Where this sign-in is not given the control, ``card`` is where it would be."""
            can = kind == "read" or (needs is None or ctx.allows(needs)) and not sample
            refused = None
            if kind == "do" and not can:
                refused = ("This sample is read-only. In a workspace of your own, this is where it is done." if sample
                           else f"The {title} role does not do this.")
            return {"key": key, "kind": kind, "label": label, "why": why, "can": can, "refused": refused,
                    "at": (at if can or not card else card) if href is None else None, "href": href}

        change = next((f for f in findings if f.rule == "material_access_change" and f.revision), None)
        if listed and "ownership.assign" in held:
            proposal = self.ws._assignments(an).get(agent.key)                                  # noqa: SLF001
            if change is not None and "changes.route" in held and self.inv.plan_allows(ctx, "approvals"):
                return step("change", "Decide on the new access", "It gained access that nobody approved.",
                            needs="changes.route", at="change-review", card="open-here")
            if proposal is not None and proposal.state == "awaiting_acceptance":
                return step("answer", "Record the owner's answer",
                            f"{proposal.owner.name or 'Somebody'} was proposed and has not answered.",
                            needs="ownership.assign", at="owner-note", card="assignment")
            if an.accountable(agent) is None:
                return step("owner", "Assign an owner", "Nobody who can answer for it is named.",
                            needs="ownership.assign", at="assignment", card="assignment")
            case = self._open_case(view, an, agent)
            if case is not None:
                return step("case", f"Open {case[0]}", case[1], href=case[2], kind="read")
            if facts["approval"]["state"] in ("claimed", "out_of_date") and "record.annotate" in held:
                return step("approval", "Record the approval", {
                    "claimed": "A list calls it approved and no approval is on record.",
                    "out_of_date": "The approval on record names another version."}[facts["approval"]["state"]],
                            needs="record.annotate", at="approval-form", card="approval")
            if verdict.stage in ("found", "owned") and any("exit plan" in r.lower() for r in verdict.remains):
                return step("exit_plan", "Record the exit plan", "Nobody has agreed how to turn it off.",
                            needs="contracts.manage", at="contract-form", card="contract")
            if facts["next_review"]["date"] is None or facts["next_review"]["overdue"]:
                return step("review", "Set the next review", "Its review date has passed."
                            if facts["next_review"]["date"] else "No review date is recorded.",
                            needs="ownership.assign", at="keep-review", card="keep")
        elif not agent.key and "inventory.import" in held:
            return step("register", "Add it to your systems list", "It was found running and nobody has listed it.",
                        needs="inventory.import", href="/add?at=typed-tool")
        if role == "owner":
            mine = self._own_step(ctx, view, an, agent, facts, step)
            if mine is not None:
                return mine
        if "requests.decide" in held and change is not None:
            return step("decide", "Decide on the new access", "It gained access that nobody approved.",
                        needs="requests.decide", at="change-review", card="open-here")
        if "compliance.manage" in held:
            sets = (facts["rules"] or {}).get("sets") or []
            if any(s["state"] == "not_assessed" for s in sets):
                return step("assess", "Assess it against a rule set", "Nobody has said whether one applies to it.",
                            needs="applicability.decide", href="/obligations?show=not_assessed&at=assess-form")
            gap = self._gap(ctx, view, agent)
            if gap is not None:
                exam, decision = gap
                return step("gap", f"Assign the evidence gap on {decision['ref']}",
                            f"{exam['ref']} sampled it and {self._lacks(decision)} is missing.",
                            needs="compliance.manage", href=f"/exam/{exam['id']}?at={'gap-list' if sample else 'assign-gap'}")
        if "applicability.review" in held and "compliance.manage" not in held:
            sets = (facts["rules"] or {}).get("sets") or []
            if any(s["state"] == "decided" for s in sets):
                return step("second_check", "Give the second check", "A rule-set decision has had one person's word.",
                            needs="applicability.review", href="/obligations?show=decided&at=second-check-form")
        if role == "security":
            return step("reach", "See what it can reach", "Nothing on this record waits on the security lead.",
                        at="connections-top", kind="read")
        if listed and "ownership.assign" in held:
            return step("exit", "Read how to turn it off", f"Nothing on this record waits on the {title}.",
                        at="contract", kind="read")
        return step("read", "See what is linked to it", f"Nothing on this record waits on {self._the(title)}.",
                    at="linked", kind="read")

    @staticmethod
    def _the(title: str) -> str:
        return title.lower() if title in ("Counsel", "Internal audit") else f"the {title if title[:2] == 'IT' else title.lower()}"

    def _open_case(self, view, an, agent) -> tuple[str, str, str] | None:
        """The open out-of-service or retirement case. A disposal case is reached from the retirement."""
        for case in (self.ws.retirements.brief(view, an, agent), self.ws.quarantines.brief(view, an, agent)):
            if case is not None and case.console:
                return case.number, f"{case.headline}.".replace("..", "."), case.console.removeprefix("/#")
        return None

    def _own_step(self, ctx, view, an, agent, facts, step) -> dict | None:
        """What this record asks of the person themselves, once an IT operator has said which person they are."""
        me = self.ws.ext("record").linked_person(view, an, ctx.principal)
        if me is None or not agent.key:
            return None
        proposal = self.ws._assignments(an).get(agent.key)                                      # noqa: SLF001
        if proposal is not None and proposal.owner.id == me.id and proposal.state == "awaiting_acceptance":
            return step("own_answer", "Say whether you will own it", "You were proposed as its accountable owner.",
                        needs="ownership.answer", href="/mine")
        owner = an.accountable(agent)
        review = facts["next_review"]
        if owner is not None and owner.person_id == me.id and (review["date"] is None or review["overdue"] or review["asked"]):
            return step("own_review", "Record your review", "You answer for it and its review is due.",
                        needs="ownership.answer", href=f"/owners/{me.id}?at=attest")
        return None

    # -- what is linked (AGT-7) --

    def _exams(self, ctx: AuthContext, view, agent) -> list[tuple[dict, list[dict]]] | None:
        """Each examination this caller may open that sampled a decision of this system, with those decisions."""
        page = self._read("exams_list", ctx)
        if page is None:
            return None
        reads = self.ws.compliance
        mine = {e["id"] for e in reads._decisions(view).values()                                # noqa: SLF001
                if getattr(reads._issuer(view, e["record"])[0], "id", None) == agent.id}        # noqa: SLF001
        found = []
        for exam in page["exams"] if mine else ():
            gaps = self._read("evidence_gaps", ctx, exam_id=exam["id"])
            sampled = [d for d in (gaps or {}).get("decisions", ()) if d["id"] in mine]
            if sampled:
                found.append((exam, sampled))
        return found

    @staticmethod
    def _lacks(decision: dict) -> str:
        return _and([MISSING.get(m, m.replace("_", " ")) for m in decision["missing"]])

    def _gap(self, ctx: AuthContext, view, agent) -> tuple[dict, dict] | None:
        return next(((exam, d) for exam, sampled in self._exams(ctx, view, agent) or ()
                     for d in sampled if not d["supported"] and d["missing"] and not d["exception"]), None)

    def linked(self, ctx: AuthContext, asset_id: str) -> Page:
        view, an = self.ws._open(ctx)                                                          # noqa: SLF001
        agent = self.ws._agent(view, asset_id)                                                 # noqa: SLF001
        groups: list[dict] = []

        def put(key: str, title: str, items: list[dict], none: str) -> None:
            groups.append({"key": key, "title": title, "items": items, "none": none})

        def item(label: str, says: str, *, href: str | None = None, state: str | None = None, due: str | None = None,
                 due_local: str | None = None, zone: str | None = None, id: str | None = None) -> dict:
            return {"id": id, "label": label, "says": says, "href": href, "state": state, "due": due,
                    "due_local": due_local, "zone": zone}

        rows = self._rows(ctx, view, agent)
        if rows is not None:
            put("rules", "Obligations", [
                item(self._title(r.pack), "Not assessed yet" if r.state == "not_assessed" else
                     f"{APPLIES.get(r.decision, 'decided').capitalize()}. {r.says}", id=r.id, state=r.state,
                     href="/obligations?at=applicability") for r in rows], "No rule set is switched on here.")

        exams = self._exams(ctx, view, agent)
        if exams is not None:
            put("examinations", "Examinations", [
                item(f"{e['ref']}: {e['title']}", f"{_n(len(ds), 'decision')} of this system "
                     f"{'is' if len(ds) == 1 else 'are'} in its sample", href=f"/exam/{e['id']}", id=e["id"],
                     state="missing" if any(not d["supported"] for d in ds) else "supported") for e, ds in exams],
                "No examination has sampled a decision of this system.")
            sampled = {d["id"]: (e, d) for e, ds in exams for d in ds}
            put("decisions", "Sampled decisions", [
                item(d["ref"], f"Supported, in {e['ref']}" if d["supported"] else
                     f"Missing {self._lacks(d)}, in {e['ref']}", href=f"/decision/{d['id']}", id=d["id"],
                     state="supported" if d["supported"] else "missing")
                for e, d in sorted(sampled.values(), key=lambda x: (x[1]["supported"], x[1]["ref"]))],
                "No decision of this system is in a sample.")
            exceptions = self._read("exceptions_list", ctx)
            if exceptions is not None:
                visible = {e["id"] for e, _ in exams}

                def about_it(c: dict) -> bool:
                    """A case is about one sampled decision, or about evidence of testing for one system."""
                    if c["evidence"]:
                        return c["evidence"]["asset_id"] == agent.id
                    return c["exam"]["id"] in visible and c["decision"]["id"] in sampled

                put("exceptions", "Exception cases", [
                    item(f"{c['number']}: {c['decision']['ref'] if c['decision'] else c['about']['text']}",
                         f"{c['gap_says'][:1].upper()}{c['gap_says'][1:]}. {c['says']}",
                         href=f"/exception/{c['id']}", id=c["id"], state=c["state"], due=c["due"])
                    for c in exceptions["cases"] if about_it(c)], "No exception case is about this system.")

        incidents = self._read("incidents_list", ctx)
        if incidents is not None:
            named: dict[str, dict] = {}
            for row in incidents["incidents"]:
                full = self._read("incident_get", ctx, incident_id=row["id"]) or {}
                systems = {s["id"] for s in (full.get("account") or {}).get("systems", ())}
                if agent.id in systems or (full.get("origin") or {}).get("asset_id") == agent.id:
                    named[row["id"]] = row
            put("incidents", "Incidents", [
                item(f"{r['number']}: {r['title']}", f"{r['event_words']}. " + (
                    f"{_n(r['open_clocks'], 'legal date')} running" if r["open_clocks"] else "No legal date is running"),
                     href=f"/incident/{i}", id=i, state="open" if r["open_clocks"] else "quiet")
                for i, r in named.items()], "No incident names this system.")
            deadlines = self._read("deadlines_list", ctx)
            if deadlines is not None:
                packs = {r.pack for r in rows or () if r.decision == "applies"}
                due = []
                for c in deadlines["clocks"]:
                    if c["status"] not in CLOCK_OPEN or not c["legal_due_local"]:
                        continue
                    incident, pack = c["incident"], c["obligation"]["id"].split("/")[0]
                    if incident is not None and incident["id"] in named:
                        says, href = f"Set by {incident['number']}", f"/incident/{incident['id']}"
                    elif incident is None and pack in packs:
                        says, href = "Set by a rule set that applies to it", "/obligations/deadlines"
                    else:
                        continue
                    due.append(item(c["obligation"]["title"], says, href=href, id=c["id"], state=c["status"],
                                    due=c["legal_due_utc"], due_local=c["legal_due_local"], zone=c["zone"]))
                put("deadlines", "Deadlines", sorted(due, key=lambda d: d["due"]),
                    "No legal date is tied to this system.")

        asked = self._read("access_requests_list", ctx) or {"requests": []}
        cases = self.ws.ext("cases").cases_joined(ctx, agent.id).model_dump(mode="json")["cases"]
        put("requests", "Requests and cases", [
            *(item(f"Access to {r['resource']}", f"{r['state'].replace('_', ' ').capitalize()}. Asked for by "
                   f"{self.ws.ext('base').who(view.tenant.id, r['requested_by'])}", href=f"/requests/{r['id']}",
                   id=r["id"], state=r["state"]) for r in asked["requests"] if r["asset"]["id"] == agent.id),
            *(item(f"{c['number']}: {CASE_WORD[c['kind']]}", c["headline"], href=c["href"].removeprefix("/#"), id=c["id"],
                   state="open" if c["open"] else "closed") for c in cases)],
            "No access request and no case is about this system.")
        put("holds", "Holds", self._holds(ctx, view, agent, item), "No hold is in force for this system.")
        return Page(asset={"id": agent.id, "name": agent.display_name}, as_of=iso(view.now), groups=groups)

    def _holds(self, ctx: AuthContext, view, agent, item) -> list[dict]:
        """Counsel reads each matter by its title. Everybody else reads the one reference the constraint already
        gives them, however many matters there are."""
        if ctx.allows("matters.read"):
            page = self._read("asset_matters", ctx, asset_id=agent.id) or {"matters": []}
            return [item(f"{m['number']}: {m['title']}", m["why"], href=f"/matter/{m['id']}", id=m["id"], state="hold")
                    for m in page["matters"]]
        if agent.id not in preservation.in_force(self.inv.store, view.tenant.id, view.now):
            return []
        return [item(preservation.reference(view.tenant.id, agent.id), preservation.PRESERVE_TEXT, state="hold")]


def _call(method: str):
    return lambda service, ctx, **a: getattr(service.workspace.ext(NAME), method)(ctx, **a)


_ASSET = Param("asset_id", "The system, from agents_list.", required=True, in_path=True, max_length=64)

OPERATIONS: tuple[Operation, ...] = (
    Operation(name="asset_header", path="/v1/assets/{asset_id}/header", permission="inventory.read",
              title="Show the facts at the top of a system's record",
              description="Stage, risk tier, accountable and technical owner, approval, rule sets, next review and "
                          "open items, each with its source, date and how firmly it is known. Names each conflict "
                          "between sources, or between a claim and its evidence, and one next step for this role. "
                          "A source's risk class or approval is that source's claim.",
              call=_call("header"), params=(_ASSET,)),
    Operation(name="asset_linked", path="/v1/assets/{asset_id}/linked", permission="inventory.read",
              title="List the records linked to a system",
              description="Obligations, examinations, sampled decisions, exception cases, incidents, deadlines, "
                          "requests and holds that are about one system. Only kinds this role may open are listed. "
                          "A hold is a reference unless the caller is counsel.",
              call=_call("linked"), params=(_ASSET,)),
)
