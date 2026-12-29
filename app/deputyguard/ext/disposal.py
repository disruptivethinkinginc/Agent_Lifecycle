"""Retirement and disposal cases, what records a system leaves and how long they are kept.

Gap package ``disposal``. Clearances that can be given in part or withdrawn, one recoverable-until date, retention and copies held elsewhere, recipes, restore drills, more kinds of resource, and the documents a case can produce. Nothing is disposed of: the worker records proposed work and reads synthetic receipts.

What is kept here, as events in the workspace's own log and nowhere else:

* a rule set: retention rules a member typed, each a synthetic example until someone checks it. Not legal advice;
* per system, the records it leaves: what, where it is kept, who holds it, under which rule and until when;
* copies: what was made from what and where it went, and copies a vendor or an AI provider holds, with who holds
  each, until when and on what evidence. A holder's statement is kept as a statement, never as proof;
* a recovery plan for a retirement case, its review by somebody else, and restore drills a person reports;
* recipes for a retirement plan, the cohorts drafted from one, and what replaced a retired system.

Everything a member types is shown as entered by that person and not verified. Nothing here deletes, restores,
sends or reaches another system.
"""
from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel

from .. import entitlements
from ..authz import AuthContext
from ..domain import canonical_json, iso, make_id, sha256
from ..errors import CaseRefused, InvalidRequest, NotFound, NotPending, SelfApproval
from ..opkit import Operation, Param, Setting  # noqa: F401  (what a package declares with)
from ..quarantines import KEY, _names
from ..retirements import DATA_THINGS, KIND_WORDS, KINDS_NOT_ADDED, MORE_DATA_THINGS, MORE_THINGS, THINGS, plan_sentence
from ..service import valid_id
from ..workspace import AssetName, Context

OWN_ID = re.compile(r"^(rul|rec|cpy|rcp|coh)_[0-9a-f]{20}$")       # identifiers of this package's own records


def own_id(value, prefix: str) -> bool:
    return isinstance(value, str) and value.startswith(prefix + "_") and bool(OWN_ID.match(value))

NAME = "disposal"
# An IT operator keeps the retention record where a small firm has no records manager. What is typed is shown as
# entered and not verified, and whoever asked for a disposal case cannot change a record that blocks it.
GRANTS: dict[str, frozenset[str]] = {"technician": frozenset({"records.manage"})}
SETTINGS: tuple[Setting, ...] = ()           # workspace settings this package keeps

NOT_ADVICE = ("Retention rules here are what a member typed, or synthetic examples. They are not legal advice and "
              "nobody has checked them against a law, a contract or a regulator.")
NOT_VERIFIED = "Entered by {by}, not verified."
PROTOTYPE = ("This prototype disposes of nothing and retires nothing itself. Its gates are simulated: each change is "
             "a proposal for a named person, and each proof was brought in by a member from fixtures.")
RELATIONS = {"derived_from": "made from", "replicated_to": "copied to", "restorable_from": "can be restored from",
             "held_by": "held by"}
HOLDERS = {"inside": "Inside the organisation", "vendor": "A vendor", "ai_provider": "An AI provider"}
EVIDENCE = {"contract_term": "a term of the contract", "holder_statement": "what its holder said",
            "system_report": "a report from its own system", "none": "nothing"}
STATEMENTS = ("deleted", "retained", "no_answer")
# Synthetic examples a person can start a rule set from. Each says so, and none is legal advice.
EXAMPLE_RULES = (
    {"name": "Client work files", "covers": "Documents and messages made while working for a client",
     "period": "7 years", "trigger": "after the engagement ends", "basis": "Synthetic example, not a real policy"},
    {"name": "Customer conversations", "covers": "Chat and call transcripts with customers",
     "period": "2 years", "trigger": "after the conversation", "basis": "Synthetic example, not a real policy"},
    {"name": "Operational backups", "covers": "Backups kept only to recover a system",
     "period": "35 days", "trigger": "after the backup is taken", "basis": "Synthetic example, not a real policy"},
)


class RulesPage(BaseModel):
    context: Context
    rules: list[dict]
    examples: list[dict]
    note: str
    can_manage: bool


class SystemRecords(BaseModel):
    context: Context
    asset: AssetName
    records: list[dict]
    copies: list[dict]
    links: dict                          # {nodes, edges}: what was made from what and where it went
    leaves: list[dict]                   # what the sources and its retirement case say it leaves behind
    kept_in_choices: list[str]
    blocks: list[dict]                   # the records that stop a disposal today, each saying by what
    says: str
    note: str
    can_manage: bool


class Document(BaseModel):
    context: Context
    kind: str                            # retirement_evidence_record | sample_proof_of_disposal
    title: str
    banner: str
    available: bool
    why_not: list[str]
    stamp: dict                          # {as_of, prepared_for, fingerprint, case, system}
    sections: list[dict]                 # [{heading, lines, table: {columns, rows} | None}]
    limits: list[str]
    text: str


class ListExport(BaseModel):
    context: Context
    filename: str
    columns: list[str]
    rows: list[list]
    csv: str
    stamp: dict
    limits: list[str]


class Ledger(BaseModel):
    context: Context
    rows: list[dict]
    counts: dict
    filename: str
    csv: str
    stamp: dict
    limits: list[str]
    says: str


class Recovery(BaseModel):
    context: Context
    case: str
    needed: bool
    why: str
    plan: dict | None
    drills: list[dict]
    standing: str
    can: dict
    simulation: str


class Collected(BaseModel):
    status: str                          # collected | replayed
    accepted: int
    rejected: list[dict]
    source: list[dict]
    not_connected: list[dict]
    case: dict

    def model_dump(self, **kw):          # "from" is the field's public name, and a reserved word here
        out = super().model_dump(**kw)
        out["from"] = out.pop("source")
        return out


class Recipes(BaseModel):
    context: Context
    recipes: list[dict]
    cohorts: list[dict]
    can_manage: bool
    says: str


class CohortResult(BaseModel):
    context: Context
    recipe: str
    drafted: list[dict]
    refused: list[dict]
    says: str


class Replacements(BaseModel):
    context: Context
    asset: AssetName
    recorded: dict | None
    suggestions: list[dict]
    says: str


class Kinds(BaseModel):
    context: Context
    kinds: list[dict]
    added: list[str]
    not_added: list[dict]
    filename: str
    sample_csv: str
    says: str


def _day(value, name: str, *, required: bool = False) -> str | None:
    if value in (None, "") and not required:
        return None
    try:
        return date.fromisoformat(value).isoformat() if isinstance(value, str) and len(value) == 10 else _bad(name)
    except ValueError:
        _bad(name)


def _bad(name: str):
    raise InvalidRequest(f"{name} must be a date written as YYYY-MM-DD.")


def _cell(value) -> str:
    """One CSV cell. Imported text is data: it never becomes a formula in somebody's spreadsheet."""
    text = "" if value is None else str(value)
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        text = "'" + text
    return '"' + text.replace('"', '""') + '"' if any(c in text for c in ',"\n\r') else text


def to_csv(columns: list[str], rows: list[list]) -> str:
    return "\r\n".join(",".join(_cell(v) for v in row) for row in [columns, *rows]) + "\r\n"


def _fingerprint(content) -> str:
    return "sha256:" + sha256(canonical_json(content))


class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace                  # the workspace service: views, analysis, the other parts
        self.inv = workspace.inv             # the inventory service: store, clock, plan checks

    # -- shared --

    def _who(self, tenant_id: str, event) -> str:
        return self.ws.ext("base").who(tenant_id, event.actor, event.actor_name)

    def _text(self, value, name: str, limit: int = 160, required: bool = True) -> str | None:
        return self.ws.typed_text(value, name, limit, required=required)

    def _append(self, ctx: AuthContext, tenant_id: str, kind: str, subject: str, payload: dict) -> None:
        self.inv.store.append_event(tenant_id, kind, subject=subject, actor=ctx.principal, at=self.inv.clock(),
                                    payload=payload)

    def _stamp(self, ctx: AuthContext, view, content, **more) -> dict:
        """What makes a printed page checkable: when, for whom, and a fingerprint of exactly what it says."""
        return {"as_of": iso(view.now), "prepared_for": self.ws.ext("base").who(view.tenant.id, ctx.principal),
                "fingerprint": _fingerprint(content), "workspace": view.tenant.label,
                "synthetic": True, **more}

    # -- the rule set (G-065) --

    def _rules(self, tenant_id: str) -> dict[str, dict]:
        rules: dict[str, dict] = {}
        for e in self.inv.store.events(tenant_id, "retention_rule_set"):
            rules[e.subject] = {"id": e.subject, **e.payload, "entered_by": self._who(tenant_id, e),
                                "entered_at": iso(e.at),
                                "says": f"{e.payload['name']}: {e.payload['period']}"
                                        + (f" {e.payload['trigger']}" if e.payload.get("trigger") else "") + ". "
                                        + NOT_VERIFIED.format(by=self._who(tenant_id, e))}
        return rules

    def rule_says(self, tenant_id: str, basis: str | None) -> str:
        """What can honestly be said about the reason a holder gave for keeping something."""
        if not basis:
            return "No rule is named for keeping it."
        rule = next((r for r in self._rules(tenant_id).values() if r["name"].casefold() == basis.casefold()), None)
        if rule is not None:
            return f"Rule: {rule['says']}"
        return (f"\"{basis}\" is the reason its holder gave. It is not a retention rule in this workspace's rule "
                "set, so no rule says how long it is kept.")

    def rules(self, ctx: AuthContext) -> RulesPage:
        view, _ = self.ws._open(ctx)
        return RulesPage(context=self.ws._context(view, "/#/retention"),
                         rules=sorted(self._rules(view.tenant.id).values(), key=lambda r: r["name"].casefold()),
                         examples=[dict(e) for e in EXAMPLE_RULES], note=NOT_ADVICE,
                         can_manage=ctx.allows("records.manage") and not view.tenant.synthetic)

    def rule_save(self, ctx: AuthContext, name: str, covers: str, period: str, counted_from: str | None = None,
                  basis: str | None = None) -> RulesPage:
        view, _ = self.ws._open(ctx, "records.manage")
        payload = {"name": self._text(name, "name", 80), "covers": self._text(covers, "covers", 200),
                   "period": self._text(period, "period", 60),
                   "trigger": self._text(counted_from, "counted_from", 120, required=False),
                   "basis": self._text(basis, "basis", 200, required=False)}
        # A rule is known by its name: saving the same name again replaces what it says, and the log keeps both.
        self._append(ctx, view.tenant.id, "retention_rule_set",
                     make_id("rul", view.tenant.id, payload["name"].casefold()), payload)
        return self.rules(ctx)

    # -- what records a system leaves, and copies of them (G-065, G-066, G-114) --

    def _records(self, tenant_id: str) -> dict[str, dict]:
        records: dict[str, dict] = {}
        for e in self.inv.store.events(tenant_id, "retention_record_set"):
            records[e.subject] = {"id": e.subject, **e.payload, "by": e.actor,
                                  "entered_by": self._who(tenant_id, e), "entered_at": iso(e.at)}
        return records

    def kept(self, tenant_id: str, asset_key: str | None, today: date) -> list[dict]:
        """The records one system leaves, each with whether it stops a disposal today and what says so."""
        rules = self._rules(tenant_id)
        out = []
        for r in self._records(tenant_id).values():
            if r["asset_key"] != asset_key:
                continue
            rule = rules.get(r.get("rule_id") or "")
            under = f" under the rule \"{rule['name']}\" ({rule['period']})" if rule else ", and no rule is named"
            until = r.get("keep_until")
            entered = NOT_VERIFIED.format(by=r["entered_by"])
            if until is None:
                blocks = True
                says = (f"Nobody has said until when \"{r['what']}\" is kept{under}. Not known is not the same as "
                        f"free to dispose of. {r['holder']} holds it. {entered}")
            elif date.fromisoformat(until) > today:
                blocks = True
                says = f"\"{r['what']}\" is kept until {until}{under}. {r['holder']} holds it. {entered}"
            else:
                blocks = False
                says = (f"The date \"{r['what']}\" was kept until, {until}, has passed{under}. This rule no longer "
                        f"blocks disposal. That is not an instruction to dispose of it. {entered}")
            out.append({"id": r["id"], "what": r["what"], "series": r.get("series"), "kept_in": r["kept_in"],
                        "holder": r["holder"], "rule": rule["name"] if rule else None, "rule_id": r.get("rule_id"),
                        "period": rule["period"] if rule else None, "keep_until": until,
                        "trigger": r.get("trigger"), "blocks": blocks, "entered_by": r["entered_by"],
                        "entered_at": r["entered_at"], "says": says})
        return sorted(out, key=lambda r: (r["kept_in"].casefold(), r["what"].casefold()))

    def _copies(self, tenant_id: str, asset_key: str | None) -> list[dict]:
        copies: dict[str, dict] = {}
        for e in self.inv.store.events(tenant_id):
            if e.kind == "copy_recorded":
                copies[e.subject] = {"id": e.subject, **e.payload, "entered_by": self._who(tenant_id, e),
                                     "entered_at": iso(e.at), "statements": []}
            elif e.kind == "copy_statement" and e.subject in copies:
                copies[e.subject]["statements"].append({**e.payload, "entered_by": self._who(tenant_id, e),
                                                        "entered_at": iso(e.at)})
        out = []
        for c in copies.values():
            if c["asset_key"] != asset_key:
                continue
            last = c["statements"][-1] if c["statements"] else None
            entered = NOT_VERIFIED.format(by=(last or c)["entered_by"])
            if last is None:
                state = "not_asked"
                says = (f"Kept until {c['until']}, on the evidence of {EVIDENCE[c['evidence']]}." if c.get("until")
                        else "Until when it is kept is not known.") + f" Nobody has asked {c['holder']}. {entered}"
            elif last["says"] == "deleted":
                state = "stated_deleted"
                says = (f"{c['holder']} said on {last['said_on']} that it was deleted. That is a statement, not "
                        f"proof of disposal, and nothing here was checked. {entered}")
            elif last["says"] == "retained":
                state = "retained"
                says = (f"{c['holder']} said on {last['said_on']} that it still keeps it"
                        + (f" until {c['until']}" if c.get("until") else "") + f". {entered}")
            else:
                state = "unresolved"
                says = (f"{c['holder']} was asked on {last['said_on']} and has not answered. No answer is "
                        f"unresolved. It is not a deletion. {entered}")
            out.append({**c, "state": state, "says": says, "relation_says": RELATIONS[c["relation"]],
                        "holder_says": HOLDERS[c["holder_kind"]],
                        "outside": c["holder_kind"] in ("vendor", "ai_provider")})
        return sorted(out, key=lambda c: c["what"].casefold())

    def outside(self, tenant_id: str, asset_key: str | None) -> list[dict]:
        """Copies a vendor or an AI provider holds. Never part of a disposal list: nothing here can reach them."""
        return [{"id": c["id"], "what": c["what"], "holder": c["holder"], "holder_kind": c["holder_kind"],
                 "until": c.get("until"), "state": c["state"], "says": c["says"]}
                for c in self._copies(tenant_id, asset_key) if c["outside"]]

    @staticmethod
    def _links(name: str, copies: list[dict]) -> dict:
        """What was made from what, as nodes and edges. A picture of what was typed, not of what exists."""
        nodes = [{"id": "system", "label": name, "kind": "system"}]
        edges = []
        seen = {"system"}

        def node(label: str, kind: str) -> str:
            key = f"{kind}:{label.casefold()}"
            if key not in seen:
                seen.add(key)
                nodes.append({"id": key, "label": label, "kind": kind})
            return key

        for c in copies:
            source = node(c["source"], "source") if c.get("source") else "system"
            if source != "system" and not any(e["from"] == "system" and e["to"] == source for e in edges):
                edges.append({"from": "system", "to": source, "label": "keeps"})
            made = node(c["what"], "copy")
            edges.append({"from": source, "to": made, "label": c["relation_says"],
                          "detail": " · ".join(x for x in (c.get("source_version") and f"version {c['source_version']}",
                                                           c.get("run") and f"run {c['run']}") if x)})
            edges.append({"from": made, "to": node(c["holder"], "holder"), "label": "held by",
                          "detail": f"until {c['until']}" if c.get("until") else "until: not known"})
        return {"nodes": nodes, "edges": edges}

    def system(self, ctx: AuthContext, asset_id: str) -> SystemRecords:
        view, an = self.ws._open(ctx)
        agent = self.ws._agent(view, asset_id)
        tid, name = view.tenant.id, agent.display_name or agent.key or "Unnamed system"
        records = self.kept(tid, agent.key, view.now.date())
        copies = self._copies(tid, agent.key)
        leaves = []
        for item in an.exit_plan(agent).data_remaining:
            leaves.append({"name": item.resource.display_name or item.resource.native.id,
                           "holder": item.resource.custodian, "from": "what its sources list",
                           "state": item.observed_state})
        ret = self.ws.destructions._retirement(view, an, agent) if agent.key else None
        if ret is not None:
            record, run, _ = ret
            have = {x["name"].casefold() for x in leaves}
            for spec in run.specs():
                if spec["path"] == "data" and (spec.get("name") or spec["label"]).casefold() not in have:
                    leaves.append({"name": spec.get("name") or spec["label"], "holder": spec["administrator"],
                                   "from": f"retirement case {record.number}", "state": "declared"})
        blocks = [r for r in records if r["blocks"]]
        if not records:
            says = ("No records are listed for this system. That is not the same as none: nobody has said what "
                    "records it leaves or how long they are kept.")
        elif blocks:
            says = (f"{len(blocks)} of {len(records)} listed record sets are still kept, so what holds them is not "
                    "disposed of yet. Each says by which rule and until when.")
        else:
            says = "Every listed record set is past the date it was kept until. Nothing here blocks disposal."
        return SystemRecords(
            context=self.ws._context(view, f"/#/retention/system/{agent.id}"),
            asset=AssetName(id=agent.id, name=name), records=records, copies=copies,
            links=self._links(name, copies), leaves=leaves,
            kept_in_choices=sorted({x["name"] for x in leaves}), blocks=blocks, says=says, note=NOT_ADVICE,
            can_manage=ctx.allows("records.manage") and not view.tenant.synthetic)

    def _asking(self, view, an, asset_key: str, principal: str) -> str | None:
        """The open disposal case on this system that this person asked for, if there is one."""
        d = self.ws.destructions
        cases, plans = d._log(view.tenant.id)
        for record in cases.values():
            if record.body["asset_key"] == asset_key and record.by == principal \
                    and d._replay(view, record, plans).stopped is None:
                return record.number
        return None

    def record_save(self, ctx: AuthContext, asset_id: str, what: str, kept_in: str, holder: str,
                    series: str | None = None, rule_id: str | None = None, keep_until: str | None = None,
                    depends_on: str | None = None) -> SystemRecords:
        view, an = self.ws._open(ctx, "records.manage")
        agent = self.ws._agent(view, asset_id)
        if not agent.key:
            raise InvalidRequest("Only a system on your systems list has a retention record.")
        tid = view.tenant.id
        if rule_id is not None and rule_id not in self._rules(tid):
            raise NotFound()
        payload = {"asset_key": agent.key, "what": self._text(what, "what", 120),
                   "kept_in": self._text(kept_in, "kept_in", 120), "holder": self._text(holder, "holder", 120),
                   "series": self._text(series, "series", 80, required=False), "rule_id": rule_id,
                   "keep_until": _day(keep_until, "keep_until"),
                   "trigger": self._text(depends_on, "depends_on", 160, required=False)}
        record_id = make_id("rec", tid, agent.key, payload["what"].casefold(), payload["kept_in"].casefold())
        before = self._records(tid).get(record_id)
        asked = self._asking(view, an, agent.key, ctx.principal)
        if before is not None and asked:
            # Whoever asked for the disposal does not move the date that blocks it. Somebody else does.
            raise SelfApproval(f"You asked for disposal case {asked} on this system, so you cannot change a "
                               "retention record that may block it. Someone else who keeps the records has to.")
        self._append(ctx, tid, "retention_record_set", record_id, payload)
        return self.system(ctx, asset_id)

    def copy_save(self, ctx: AuthContext, asset_id: str, what: str, relation: str, holder: str, holder_kind: str,
                  evidence: str, source: str | None = None, source_version: str | None = None,
                  run: str | None = None, destination: str | None = None, until: str | None = None,
                  depends_on: str | None = None, reference: str | None = None) -> SystemRecords:
        view, _ = self.ws._open(ctx, "records.manage")
        agent = self.ws._agent(view, asset_id)
        if not agent.key:
            raise InvalidRequest("Only a system on your systems list has copies recorded for it.")
        if relation not in RELATIONS or holder_kind not in HOLDERS or evidence not in EVIDENCE:
            raise InvalidRequest("relation is one of " + ", ".join(RELATIONS) + "; holder_kind one of "
                                 + ", ".join(HOLDERS) + "; evidence one of " + ", ".join(EVIDENCE) + ".")
        payload = {"asset_key": agent.key, "what": self._text(what, "what", 120), "relation": relation,
                   "holder": self._text(holder, "holder", 120), "holder_kind": holder_kind, "evidence": evidence,
                   "source": self._text(source, "source", 120, required=False),
                   "source_version": self._text(source_version, "source_version", 60, required=False),
                   "run": self._text(run, "run", 60, required=False),
                   "destination": self._text(destination, "destination", 120, required=False),
                   "until": _day(until, "until"), "trigger": self._text(depends_on, "depends_on", 160, required=False),
                   "reference": self._text(reference, "reference", 120, required=False)}
        self._append(ctx, view.tenant.id, "copy_recorded",
                     make_id("cpy", view.tenant.id, agent.key, payload["what"].casefold(),
                             payload["holder"].casefold()), payload)
        return self.system(ctx, asset_id)

    def copy_statement(self, ctx: AuthContext, copy_id: str, says: str, said_on: str,
                       reference: str | None = None, note: str | None = None) -> SystemRecords:
        """What a holder said about a copy. Kept as a statement a member typed: it is never proof of disposal."""
        view, _ = self.ws._open(ctx, "records.manage")
        tid = view.tenant.id
        made = next((e for e in self.inv.store.events(tid, "copy_recorded") if e.subject == copy_id), None) \
            if own_id(copy_id, "cpy") else None
        if made is None:
            raise NotFound()
        if says not in STATEMENTS:
            raise InvalidRequest("says is one of " + ", ".join(STATEMENTS) + ".")
        day = _day(said_on, "said_on", required=True)
        if day > view.now.date().isoformat():
            raise InvalidRequest("said_on is in the future. A statement cannot be recorded before it is made.")
        self._append(ctx, tid, "copy_statement", copy_id, {
            "says": says, "said_on": day, "reference": self._text(reference, "reference", 120, required=False),
            "note": self._text(note, "note", 300, required=False)})
        agent_id = make_id("agt", tid, "key", made.payload["asset_key"])
        return self.system(ctx, agent_id)

    # -- a clearance: all of the list, part of it, refused, or withdrawn (G-025, G-068) --

    def clearance(self, ctx: AuthContext, case_id: str, decision: str, expected_digest: str | None = None,
                  items: list | None = None, only_if: str | None = None, note: str | None = None):
        if decision != "withdraw" and not expected_digest:
            raise InvalidRequest("expected_digest is the fingerprint of the list that was read. It is needed to "
                                 "clear or refuse.")
        return self.ws.destructions.decide(ctx, case_id, expected_digest, decision, note, items=items or None,
                                           condition=only_if)

    # -- collected reports for a disposal case (G-104) --

    def collect(self, ctx: AuthContext, case_id: str) -> Collected:
        """Ask each connected adapter for the items of one disposal case its own system governs.

        The rows go through the case's ordinary import, so the same rules decide what counts. A caller supplies
        nothing: not a row, not a source, not a time. An adapter reports a state, never a change."""
        from ..connectors import CATALOG, NotEnrolled, ScheduleItem, _public

        view, _ = self.ws._open(ctx, "destruction.manage")
        d, conn = self.ws.destructions, self.ws.connectors
        opened = d.status(ctx, case_id)
        tid = view.tenant.id
        states = conn._states(tid)
        mine = [m for m in CATALOG if m.authority]
        connected = [m for m in mine if conn._connected(states[m.key])]
        if not connected:
            raise NotEnrolled()
        record, _ = d._load(view, case_id)
        asset_key, now = record.body["asset_key"], self.inv.clock()
        by_key = {r["key"]: r for r in opened.manifest["rows"] if r["authority"]}
        have = {(r["item"], r["source"], r["result"], r["occurred_at"], r["ref"]) for r in opened.receipts
                if r.get("via")}
        accepted, rejected, sources, fresh = 0, [], [], False
        for manifest in connected:
            items, run = conn._read_items(tid, manifest, states[manifest.key], now, ctx.principal)
            rows, unmatched = [], 0
            for item in items:
                if isinstance(item, ScheduleItem):
                    target = by_key.get("start")
                elif getattr(item, "resource", None) is not None:
                    target = by_key.get(f"access:{item.resource}")
                else:
                    target = by_key.get("identity")
                if item.asset != asset_key or target is None:
                    unmatched += 1
                    continue
                # The item's own identifier in its system is the reference the proof is found again by.
                rows.append({"item": target["ref"], "source": manifest.authority, "kind": "state",
                             "result": item.state, "occurred_at": item.observed_at, "ref": item.id})
            new = [r for r in rows if (r["item"], r["source"], r["result"], r["occurred_at"], r["ref"]) not in have]
            if new:
                result = d.receipts(ctx, case_id, iso(now), new, via=f"connector:{manifest.key}")
                accepted += result.accepted
                rejected += [{**r, "connector": manifest.key} for r in result.rejected]
                fresh = fresh or result.status == "imported"
            sources.append({"connector": manifest.key, "title": manifest.title, "rows": len(rows),
                            "unmatched": unmatched, "run": _public(run)})
        return Collected(
            status="collected" if fresh else "replayed", accepted=accepted, rejected=rejected, source=sources,
            not_connected=[{"connector": m.key, "title": m.title,
                            "says": "Not connected, so nothing was read from it. Its items keep what they had."}
                           for m in mine if m not in connected],
            case=d.status(ctx, case_id).model_dump())

    # -- documents and exports (G-051, G-052, G-059) --

    @staticmethod
    def _plain_text(title: str, banner: str, stamp: dict, sections: list[dict], limits: list[str]) -> str:
        lines = [banner, title, f"As of {stamp['as_of']} · prepared for {stamp['prepared_for']}",
                 f"Fingerprint {stamp['fingerprint']}", ""]
        for s in sections:
            lines.append(s["heading"].upper())
            lines += [f"  {line}" for line in s.get("lines") or []]
            table = s.get("table")
            if table:
                lines.append("  " + " | ".join(table["columns"]))
                lines += ["  " + " | ".join("" if v is None else str(v) for v in row) for row in table["rows"]]
            lines.append("")
        return "\n".join(lines + ["LIMITS"] + [f"  {text}" for text in limits])

    def _document(self, ctx, view, console: str, kind: str, title: str, banner: str, available: bool,
                  why_not: list[str], sections: list[dict], limits: list[str], **stamp) -> Document:
        made = self._stamp(ctx, view, {"kind": kind, "sections": sections, "limits": limits, "why_not": why_not},
                           **stamp)
        return Document(context=self.ws._context(view, console), kind=kind, title=title, banner=banner,
                        available=available, why_not=why_not, stamp=made, sections=sections, limits=limits,
                        text=self._plain_text(title, banner, made, sections, limits))

    def retirement_document(self, ctx: AuthContext, case_id: str) -> Document:
        """The Retirement Evidence Record of a case as a page that can be printed, stamped with when it was made,
        for whom, and a fingerprint of what it says. A record of fixtures: not a certificate of anything."""
        view, an = self.ws._open(ctx)
        v = self.ws.retirements.status(ctx, case_id)
        records = [r for r in v.records if r["kind"] == "retirement_evidence_record"]
        current = next((r for r in reversed(records) if r["validity"] == "current"), None)
        shown = current or (records[-1] if records else None)
        why_not = []
        if shown is None:
            why_not.append("No Retirement Evidence Record exists for this case. One is made when every check is "
                           "confirmed by its own system under an approved plan.")
            why_not.append(v.plan_sentence)
            why_not += [f"{c['label']}: {c['reason']}" for c in v.checks
                        if c["state"] not in ("verified", "reported") and c["reason"]][:8]
        elif current is None:
            why_not.append("The record below was superseded: the case was reopened or a check is no longer "
                           "confirmed. It is kept, and it is not the present state of the case.")
        people = v.people
        sections = []
        if shown is not None:
            sections.append({"heading": "What this record says", "table": None, "lines": [
                f"System: {v.asset.name}. Case {v.number}, version {shown['generation']}.",
                f"Standing of this record: {shown['validity']}. Made as of {shown['as_of']}.", shown["statement"],
                f"Plan fingerprint: {shown['plan_digest']}."]})
        sections.append({"heading": "Who", "table": None, "lines": [
            f"Asked for by: {people['asked']}.", f"Decides for the system: {people['decides']}.",
            f"Plan approved by: {people['approved'] or 'nobody yet'}.",
            f"Signed off by: {people['signed'] or 'nobody yet'}.", people["says"]]})
        sections.append({"heading": "Checks", "lines": [], "table": {
            "columns": ["Ref", "Check", "Standing", "Confirmed by", "Kind of evidence", "Last confirmed"],
            "rows": [[c["ref"], c["label"], c["decided"] or c["state"].replace("_", " "), c["authority"],
                      c["evidence_class"] or "none", c["last_confirmed_at"] or "never"] for c in v.checks]}})
        sections.append({"heading": "What remains, who holds it and until when", "lines": (
            [] if v.obligations else ["Nothing is recorded as remaining. That covers what was declared, and "
                                      "nothing else."]), "table": {
            "columns": ["Item", "Standing", "Holder", "Until", "Source of that date", "Rule"],
            "rows": [[o["item"], o["kind"], o["custodian"],
                      (o["recoverable_until"] or {}).get("date") or o["review_on"],
                      (o["recoverable_until"] or {}).get("says") or "the review date recorded on this case",
                      o["rule_says"]] for o in v.obligations]} if v.obligations else None})
        if v.asset.id:
            system = self.system(ctx, v.asset.id)
            sections.append({"heading": "Records and retention", "lines": [system.says] + [r["says"] for r in system.records],
                             "table": None})
            sections.append({"heading": "Copies held elsewhere", "table": None, "lines": (
                [f"{c['what']}, {c['relation_says']} {c.get('source') or 'this system'}, held by {c['holder']} "
                 f"({c['holder_says'].lower()}). {c['says']}" for c in system.copies]
                or ["No copy held by a vendor, an AI provider or another team is recorded. That is not the same "
                    "as none."])})
        recovery = self.recovery(ctx, case_id)
        sections.append({"heading": "Recovery plan and restore drill", "lines": [recovery.standing], "table": None})
        sections.append({"heading": "Not covered", "table": None,
                         "lines": [f"{c['label']}: {c['why']}" for c in v.cannot_verify_yet]})
        limits = [PROTOTYPE, "A record of what each system reported within the checked scope. It is not erasure, "
                             "not a certificate and not a legal conclusion or a regulatory filing.",
                  "It says nothing about copies or backups nobody declared, or about what a shared model learned.",
                  "Names typed by a member are shown as entered and are not verified."]
        return self._document(ctx, view, f"/#/retention/record/{v.id}", "retirement_evidence_record",
                              "Retirement Evidence Record", "SYNTHETIC RECORD · made from fixtures · not a certificate",
                              shown is not None, why_not, sections, limits, case=v.number, system=v.asset.name)

    def _list_rows(self, v) -> tuple[list[str], list[list]]:
        columns = ["Case", "System", "Ref", "Item", "List", "Kind", "Holder", "Governing system", "Standing",
                   "Proof reference", "Proof source", "Proof seen at", "Recoverable until", "Source of that date",
                   "Retention", "Cleared", "Cleared by", "List fingerprint"]
        words = {"destroy": "Dispose of", "revoke_or_detach": "Revoke or detach", "preserve": "Keep",
                 "hold": "Held, not disposed of", "excluded": "Outside the list"}
        rows = []
        for r in v.manifest["rows"]:
            proof = r["receipt"] or {}
            dated = r["recoverable_until"] or {}
            rows.append([v.number, v.asset.name, r["ref"], r["label"], words[r["class"]], r["kind"], r["custodian"],
                         r["authority"], r["state"].replace("_", " "), proof.get("ref"), proof.get("source"),
                         proof.get("observed_at"), dated.get("date"), dated.get("says"),
                         " ".join(r["retention"]) or None, "yes" if r["cleared"] else "no",
                         v.approval["by_says"] if r["cleared"] else None, v.manifest["digest"]])
        return columns, rows

    def list_export(self, ctx: AuthContext, case_id: str) -> ListExport:
        """The disposal list as rows for a disposition log, with what it is and is not said beside it."""
        view, _ = self.ws._open(ctx)
        v = self.ws.destructions.status(ctx, case_id)
        columns, rows = self._list_rows(v)
        limits = [PROTOTYPE, "The list is the retirement case's own list. It says nothing about copies nobody "
                             "declared, or about copies a vendor or an AI provider holds.",
                  "A standing of disposed means the system that governs the item reported it gone, with its own "
                  "reference, after the work was cleared. Nothing else is called disposed.",
                  "Not a certificate, not a legal conclusion and not a regulatory filing."]
        return ListExport(context=self.ws._context(view, f"/#/destruction/{v.id}"),
                          filename=f"disposal-list-{v.number}.csv", columns=columns, rows=rows,
                          csv=to_csv(columns, rows),
                          stamp=self._stamp(ctx, view, {"columns": columns, "rows": rows}, case=v.number,
                                            system=v.asset.name), limits=limits)

    def disposal_document(self, ctx: AuthContext, case_id: str) -> Document:
        """A sample proof-of-disposal document for a signed case, or why none can be made. Always a sample."""
        view, _ = self.ws._open(ctx)
        d = self.ws.destructions
        v = d.status(ctx, case_id)
        answer = d.certificate(ctx, case_id)
        sample = answer.certificate
        sections = [{"heading": "What has happened", "lines": [v.plain["stage"], *v.plain["account"],
                                                               v.plain["nothing_done_here"]], "table": None},
                    {"heading": "Who", "table": None, "lines": [
                        f"Asked for by: {v.people['asked']}.",
                        *[f"{c['decision'].replace('_', ' ').capitalize()} by {c['by_says']} at {c['at']}. List "
                          f"fingerprint {c['fingerprint']}."
                          + (f" Items: {_names(c['items'])}." if c["items"] else "")
                          + (f" Condition: {c['condition']}" if c["condition"] else "") for c in v.clearances],
                        f"Signed by: {v.people['signed'] or 'nobody yet'}.", v.people["says"]]}]
        if sample is not None:
            sections.append({"heading": "Items and the proof for each", "lines": [], "table": {
                "columns": ["Ref", "Item", "Outcome", "Proof source", "Proof reference", "Seen at", "How"],
                "rows": [[t["item"], t["label"], t["outcome"], t["source"], t["receipt"], t["observed_at"],
                          t["method"]] for t in sample["targets"]]}})
            sections.append({"heading": "Kept, and still working", "table": None, "lines": [
                f"{s['name']}: {s['status']}, reported by {s['source']} at {s['observed_at']}."
                for s in sample["survivors"]] or ["Nothing shared was recorded."]})
            if sample["recovery_checks"]:
                sections.append({"heading": "Copies that could be recovered for a time", "table": None, "lines": [
                    f"{c['item']}: could be recovered until {c['could_be_recovered_until']}; reported gone at "
                    f"{c['reported_gone_at']}." for c in sample["recovery_checks"]]})
            sections.append({"heading": "Outside this document", "lines": list(sample["exclusions"]), "table": None})
            sections.append({"heading": "Statement", "lines": [sample["statement"]], "table": None})
        else:
            columns, rows = self._list_rows(v)
            keep = [2, 3, 4, 6, 8, 12]
            sections.append({"heading": "The list as it stands", "lines": [], "table": {
                "columns": [columns[i] for i in keep], "rows": [[row[i] for i in keep] for row in rows]}})
        if v.outside_copies:
            sections.append({"heading": "Copies held by vendors and AI providers", "table": None,
                             "lines": [f"{c['what']}, held by {c['holder']}. {c['says']}" for c in v.outside_copies]})
        limits = [PROTOTYPE, "A sample document. It is never an actual certificate, and nothing in it is a legal "
                             "conclusion or a regulatory filing.",
                  "Scoped to the list named here. It says nothing about copies nobody declared, about copies a "
                  "vendor or an AI provider holds, or about what a shared model learned.",
                  "Names typed by a member are shown as entered and are not verified."]
        return self._document(
            ctx, view, f"/#/retention/proof/{v.id}", "sample_proof_of_disposal", "Sample proof-of-disposal document",
            "SAMPLE ONLY · not an actual certificate · this prototype disposes of nothing", sample is not None,
            [] if sample is not None else ["No sample document can be made yet.", *answer.withheld_because],
            sections, limits, case=v.number, system=v.asset.name, list_fingerprint=v.manifest["digest"])

    def ledger(self, ctx: AuthContext) -> Ledger:
        """What is kept, held, still recoverable and disposed of across every case: one disposition list."""
        view, an = self.ws._open(ctx)
        tid, ws = view.tenant.id, self.ws
        rows = []
        d_views = ws.destructions._rows(ctx, view, an)
        planned = {v.retirement["id"] for v in d_views if v.decision != "cancelled"}
        for v in d_views:
            if v.decision == "cancelled":
                continue
            for r in v.manifest["rows"]:
                if r["class"] == "preserve":
                    continue
                state = r["state"]
                dated = r["recoverable_until"] or {}
                # A copy its holder can still bring back is listed as that, whether or not work on it has begun.
                kind = ("disposed" if state in ("disposed", "confirmed") else "held" if r["class"] == "hold"
                        else "transferred" if r["class"] == "excluded" else
                        "recoverable" if state in ("recoverable", "recheck_due") or dated.get("date") else "not_yet")
                rows.append({"system": v.asset.name, "case": v.number, "case_kind": "disposal",
                             "console": f"/#/destruction/{v.id}", "item": r["label"], "disposition": kind,
                             "holder": r["custodian"], "until": r["until"] or dated.get("date"),
                             "says": (dated.get("says") if kind == "recoverable" and state == "pending" else None)
                                     or r["says"] or r["reason"] or r["why"]})
        for v in ws.retirements._rows(ctx, view, an):
            if v.decision == "cancelled" or v.id in planned:
                continue
            for c in v.checks:
                if c["path"] != "data":
                    continue
                o = next((o for o in v.obligations if o["check"] == c["ref"]), None)
                kind = ({"hold": "held", "recoverable": "recoverable", "transfer": "transferred"}[o["kind"]] if o
                        else "removed" if c["state"] in ("verified", "reported") else "not_yet")
                until = ((o.get("recoverable_until") or {}).get("date") or o["review_on"]) if o else None
                rows.append({"system": v.asset.name, "case": v.number, "case_kind": "retirement",
                             "console": f"/#/retirement/{v.id}", "item": c["target"] or c["label"],
                             "disposition": kind, "holder": o["custodian"] if o else c["administrator"],
                             "until": until, "says": c["decided"] or c["reason"] or c["label"]})
        today = view.now.date()
        by_key = {a.key: a for a in view.p.agents.values() if a.key and view.agent_visible(a)}
        for key, agent in sorted(by_key.items()):
            name = agent.display_name or key
            for r in self.kept(tid, key, today):
                rows.append({"system": name, "case": None, "case_kind": "retention",
                             "console": f"/#/retention/system/{agent.id}", "item": f"{r['what']} (in {r['kept_in']})",
                             "disposition": "kept" if r["blocks"] else "retention_passed", "holder": r["holder"],
                             "until": r["keep_until"], "says": r["says"]})
            for c in self.outside(tid, key):
                rows.append({"system": name, "case": None, "case_kind": "copy",
                             "console": f"/#/retention/system/{agent.id}", "item": c["what"],
                             "disposition": "outside", "holder": c["holder"], "until": c["until"], "says": c["says"]})
            if ws.preservation.restricted(tid, agent.id):
                # One line and no detail: who may see the matter decides what else is said, not this list.
                rows.append({"system": name, "case": None, "case_kind": "preservation", "console": None,
                             "item": "Everything of this system's", "disposition": "preserve", "holder": "Legal",
                             "until": None, "says": "Preservation required. Contact Legal. Nothing of this system's "
                                                    "is handed off for disposal."})
        words = {"disposed": "Proof of disposal on record", "removed": "Reported removed", "held": "Held",
                 "recoverable": "Still recoverable", "transferred": "Custody handed over", "not_yet": "Not decided or not done",
                 "kept": "Kept under retention", "retention_passed": "Retention date passed",
                 "outside": "Copy held outside", "preserve": "Preservation required"}
        for r in rows:
            r["disposition_says"] = words[r["disposition"]]
        counts = {k: sum(1 for r in rows if r["disposition"] == k) for k in words}
        columns = ["System", "Case", "Item", "Disposition", "Holder", "Until", "What is on record"]
        table = [[r["system"], r["case"], r["item"], r["disposition_says"], r["holder"], r["until"], r["says"]]
                 for r in rows]
        limits = [PROTOTYPE, "It lists what was declared or typed. A copy nobody declared is not here, and that is "
                             "not evidence that there is none.",
                  NOT_ADVICE, "A hold never counts as erasure, and a date that has passed proves nothing by itself."]
        return Ledger(context=ws._context(view, "/#/retention/ledger"), rows=rows, counts=counts,
                      filename="disposition-log.csv", csv=to_csv(columns, table),
                      stamp=self._stamp(ctx, view, {"columns": columns, "rows": table}), limits=limits,
                      says=(f"{len(rows)} lines across every retirement case, disposal case, retention record and "
                            "recorded copy in this workspace." if rows else
                            "Nothing is recorded yet: no retirement or disposal case, no retention record and no copy."))

    # -- recovery plan and restore drill (G-113) --

    def _case(self, ctx: AuthContext, case_id: str, permission: str = "inventory.read"):
        view, an = self.ws._open(ctx, permission)
        return view, self.ws.retirements.status(ctx, case_id)       # not found for another workspace's case

    def recovery(self, ctx: AuthContext, case_id: str) -> Recovery:
        view, v = self._case(ctx, case_id)
        tid = view.tenant.id
        plan, drills = None, []
        for e in self.inv.store.events(tid):
            if e.subject != v.id:
                continue
            if e.kind == "recovery_plan_set":
                plan = {**e.payload, "by": e.actor, "written_by": self._who(tid, e), "written_at": iso(e.at),
                        "review": None, "seq": e.seq}
            elif e.kind == "recovery_plan_reviewed" and plan is not None and e.payload["plan"] == plan["seq"]:
                plan["review"] = {"decision": e.payload["decision"], "note": e.payload.get("note"),
                                  "by_says": self._who(tid, e), "at": iso(e.at)}
            elif e.kind == "restore_drill_recorded":
                p = e.payload
                ok = p["in_isolation"] == "yes" and p["dispositions_reapplied"] == "yes"
                drills.append({**p, "entered_by": self._who(tid, e), "entered_at": iso(e.at), "meets_the_rule": ok,
                               "says": (f"Drill on {p['held_on']}: restored in isolation: {p['in_isolation']}; what "
                                        f"was already removed was removed again before release: "
                                        f"{p['dispositions_reapplied']}. {p['result']} "
                                        + NOT_VERIFIED.format(by=self._who(tid, e)))})
        backups = [o for o in v.obligations if o["kind"] == "recoverable"]
        needed = bool(backups)
        why = (f"{_names([o['item'] for o in backups])} can still be restored. A restore would bring back what was "
               "removed, so a restore is done in isolation and what was removed is removed again before anything is "
               "released." if needed else
               "Nothing on this case is recorded as still recoverable, so no restore is expected. A plan can still "
               "be written.")
        if plan is None:
            standing = "No recovery plan is recorded." + (" One is needed: see why." if needed else "")
        elif plan["review"] is None:
            standing = (f"A recovery plan was written by {plan['written_by']}. Nobody else has reviewed it, so it "
                        "is a draft.")
        elif plan["review"]["decision"] == "approve":
            standing = (f"The recovery plan written by {plan['written_by']} was reviewed and accepted by "
                        f"{plan['review']['by_says']} at {plan['review']['at']}.")
        else:
            standing = (f"The recovery plan was reviewed by {plan['review']['by_says']} and sent back: "
                        f"{plan['review']['note']}")
        good = [x for x in drills if x["meets_the_rule"]]
        standing += (f" Last drill that met the rule: {good[-1]['held_on']}, as entered and not verified."
                     if good else " No restore drill that met the rule is recorded."
                     if drills else " No restore drill is recorded.")
        if plan is not None:
            plan = {k: x for k, x in plan.items() if k not in ("seq", "by")}
        return Recovery(context=self.ws._context(view, f"/#/retention/recovery/{v.id}"), case=v.number, needed=needed, why=why,
                        plan=plan, drills=drills, standing=standing,
                        can={"write": ctx.allows("retirement.manage") and not view.tenant.synthetic,
                             "review": ctx.allows("retirement.review") and not view.tenant.synthetic},
                        simulation="Simulation. DeputyGuard restores nothing and tests nothing. A plan and a drill "
                                   "are what a person typed about work done elsewhere.")

    def recovery_plan(self, ctx: AuthContext, case_id: str, summary: str, isolation: str, reapply: str) -> Recovery:
        view, v = self._case(ctx, case_id, "retirement.manage")
        self._append(ctx, view.tenant.id, "recovery_plan_set", v.id, {
            "summary": self._text(summary, "summary", 400), "isolation": self._text(isolation, "isolation", 300),
            "reapply": self._text(reapply, "reapply", 300)})
        return self.recovery(ctx, case_id)

    def recovery_review(self, ctx: AuthContext, case_id: str, decision: str, note: str | None = None) -> Recovery:
        view, v = self._case(ctx, case_id, "retirement.review")
        if decision not in ("approve", "reject"):
            raise InvalidRequest("decision must be approve or reject.")
        said = self._text(note, "note", 300, required=decision == "reject")
        plans = [e for e in self.inv.store.events(view.tenant.id, "recovery_plan_set") if e.subject == v.id]
        if not plans:
            raise NotPending("No recovery plan is recorded for this case, so there is nothing to review.")
        if plans[-1].actor == ctx.principal:
            raise SelfApproval("The person who wrote a recovery plan cannot review it. Someone else has to.")
        self._append(ctx, view.tenant.id, "recovery_plan_reviewed", v.id,
                     {"decision": decision, "plan": plans[-1].seq, **({"note": said} if said else {})})
        return self.recovery(ctx, case_id)

    def restore_drill(self, ctx: AuthContext, case_id: str, held_on: str, in_isolation: str,
                      dispositions_reapplied: str, result: str, reference: str | None = None) -> Recovery:
        """A restore drill somebody ran elsewhere, as they report it. A typed yes is never turned into evidence."""
        view, v = self._case(ctx, case_id, "retirement.manage")
        if in_isolation not in ("yes", "no") or dispositions_reapplied not in ("yes", "no"):
            raise InvalidRequest("in_isolation and dispositions_reapplied are each yes or no.")
        day = _day(held_on, "held_on", required=True)
        if day > view.now.date().isoformat():
            raise InvalidRequest("held_on is in the future. A drill is recorded after it is run.")
        self._append(ctx, view.tenant.id, "restore_drill_recorded", v.id, {
            "held_on": day, "in_isolation": in_isolation, "dispositions_reapplied": dispositions_reapplied,
            "result": self._text(result, "result", 300),
            "reference": self._text(reference, "reference", 120, required=False)})
        return self.recovery(ctx, case_id)

    # -- recipes, cohorts and what replaced a system (G-108) --

    def _recipes(self, tenant_id: str) -> dict[str, dict]:
        return {e.subject: {"id": e.subject, **e.payload, "saved_by": self._who(tenant_id, e), "saved_at": iso(e.at)}
                for e in self.inv.store.events(tenant_id, "recipe_saved")}

    def recipes(self, ctx: AuthContext) -> Recipes:
        view, _ = self.ws._open(ctx)
        tid = view.tenant.id
        cohorts = [{"id": e.subject, **e.payload, "drafted_by": self._who(tid, e), "at": iso(e.at)}
                   for e in self.inv.store.events(tid, "cohort_drafted")]
        return Recipes(context=self.ws._context(view, "/#/retention/recipes"),
                       recipes=sorted(self._recipes(tid).values(), key=lambda r: r["name"].casefold()),
                       cohorts=cohorts, can_manage=ctx.allows("retirement.manage") and not view.tenant.synthetic,
                       says="A recipe is the reason and the list of declared items of a retirement case, kept to "
                            "start the next one from. A draft made from a recipe is an ordinary draft: its plan is "
                            "worked out from that system's own sources, and somebody else approves it.")

    def recipe_save(self, ctx: AuthContext, name: str, case_id: str) -> Recipes:
        view, an = self.ws._open(ctx, "retirement.manage")
        ret = self.ws.retirements
        record, run, _ = ret._load(view, case_id)
        payload = {"name": self._text(name, "name", 80), "reason": record.body["reason"], "from_case": record.number,
                   "items": [{"name": i["spec"]["name"], "kind": i["spec"]["kind"], "source": i["spec"]["authority"]}
                             for i in run.items]}
        self._append(ctx, view.tenant.id, "recipe_saved",
                     make_id("rcp", view.tenant.id, payload["name"].casefold()), payload)
        return self.recipes(ctx)

    def cohort(self, ctx: AuthContext, recipe_id: str, asset_ids: list, operation_key: str,
               decision_owner_id: str | None = None) -> CohortResult:
        """Draft one retirement case for each chosen system from a recipe. Each is its own case with its own
        plan, and each needs its own approval from somebody else. Nothing is approved or handed off here."""
        view, an = self.ws._open(ctx, "retirement.manage")
        tid = view.tenant.id
        recipe = self._recipes(tid).get(recipe_id) if own_id(recipe_id, "rcp") else None
        if recipe is None:
            raise NotFound()
        if not isinstance(operation_key, str) or not KEY.fullmatch(operation_key) or len(operation_key) > 40:
            raise InvalidRequest("operation_key must be 1 to 40 letters, digits, dots, colons, underscores or hyphens.")
        if not asset_ids or len(set(asset_ids)) != len(asset_ids):
            raise InvalidRequest("Choose at least one system, each once.")
        ret, drafted, refused = self.ws.retirements, [], []
        for n, asset_id in enumerate(asset_ids):
            agent = view.p.agents.get(asset_id) if valid_id(asset_id, "agt") else None
            name = (agent.display_name or agent.key) if agent is not None and view.agent_visible(agent) else None
            if name is None:
                refused.append({"asset_id": asset_id, "name": None, "reason": "Not a system of this workspace."})
                continue
            try:
                made = ret.request(ctx, operation_key=f"{operation_key}.{n}", asset_id=asset_id,
                                   reason=recipe["reason"],
                                   **({"decision_owner_id": decision_owner_id} if decision_owner_id else {}))
            except (CaseRefused, InvalidRequest, entitlements.LimitExceeded, entitlements.PlanRequired) as refusal:
                refused.append({"asset_id": asset_id, "name": name, "reason": str(refusal)})
                continue
            declared = {c["key"] for c in made.checks}
            now = iso(self.inv.clock())
            rows = [{"kind": "item", "item": i["name"], "result": i["kind"], "source": i["source"],
                     "occurred_at": now} for i in recipe["items"]
                    if f"item:{_slug(i['name'])}" not in declared and i["kind"] != "entries"]
            if rows:
                ret.readings(ctx, made.id, now, rows)
            skipped = [i["name"] for i in recipe["items"] if i["kind"] == "entries"]
            drafted.append({"asset_id": asset_id, "name": name, "case": made.number, "id": made.id,
                            "console": f"/#/retirement/{made.id}", "declared": len(rows),
                            "says": "Drafted. Its plan was worked out from its own sources and still needs "
                                    "approval from someone else."
                                    + (f" Not carried over: {_names(skipped)}. Entries in something shared are "
                                       "listed for each system on its own." if skipped else "")})
        cohort_id = make_id("coh", tid, ctx.principal, operation_key)
        if drafted and not any(e.subject == cohort_id for e in self.inv.store.events(tid, "cohort_drafted")):
            self._append(ctx, tid, "cohort_drafted", cohort_id,
                         {"recipe": recipe["name"], "drafted": [d["case"] for d in drafted],
                          "refused": len(refused)})
        return CohortResult(
            context=self.ws._context(view, "/#/retention/recipes"), recipe=recipe["name"], drafted=drafted,
            refused=refused,
            says=f"{len(drafted)} drafted and {len(refused)} refused. Nothing was approved, handed off or changed "
                 "in any other system. Each draft waits for its own approval.")

    def replacements(self, ctx: AuthContext, asset_id: str) -> Replacements:
        """What might take over from a system that is being retired: a suggestion from what the sources list,
        and what a person recorded. A suggestion decides nothing."""
        view, an = self.ws._open(ctx)
        agent = self.ws._agent(view, asset_id)
        tid = view.tenant.id
        recorded = None
        for e in self.inv.store.events(tid, "replacement_recorded"):
            if e.payload["asset_key"] == agent.key:
                recorded = {**e.payload, "entered_by": self._who(tid, e), "entered_at": iso(e.at),
                            "says": f"Replaced by {e.payload['name']}. " + NOT_VERIFIED.format(by=self._who(tid, e))}
        retiring = self.ws.retirements
        suggestions = []
        owner = an.accountable(agent)
        for other in view.p.agents.values():
            if other.id == agent.id or not other.key or not view.agent_visible(other):
                continue
            if retiring.retiring(view, an, other):
                continue
            if other.lifecycle != "registered":
                continue                                   # only a system somebody has registered is suggested
            reasons = []
            theirs = an.accountable(other)
            if agent.asset_type != "unclassified" and other.asset_type == agent.asset_type:
                reasons.append(f"it is the same type of system ({agent.asset_type.replace('_', ' ')})")
            if owner is not None and theirs is not None and owner.person_id == theirs.person_id:
                reasons.append(f"it has the same accountable owner, {theirs.name}")
            if agent.technical_owner and other.technical_owner == agent.technical_owner:
                reasons.append(f"it has the same technical owner, {agent.technical_owner}")
            if len(reasons) >= 2:
                suggestions.append({"id": other.id, "name": other.display_name or other.key,
                                    "console": f"/#/asset/{other.id}", "score": len(reasons),
                                    "because": "Suggested because " + _names(reasons) + "."})
        suggestions.sort(key=lambda s: (-s["score"], s["name"].casefold()))
        return Replacements(
            context=self.ws._context(view, f"/#/asset/{agent.id}"),
            asset=AssetName(id=agent.id, name=agent.display_name or agent.key or "Unnamed system"),
            recorded=recorded, suggestions=suggestions[:5],
            says="A suggestion is worked out from what the sources list about owners, products and kinds. It is "
                 "not a recommendation to buy or use anything, and a person decides.")

    def replacement(self, ctx: AuthContext, case_id: str, name: str, note: str | None = None,
                    asset_id: str | None = None) -> Replacements:
        view, v = self._case(ctx, case_id, "retirement.manage")
        if asset_id is not None:
            self.ws._agent(view, asset_id)                         # not found for a system that is not here
        if not v.asset.id:
            raise NotFound()
        record, _, _ = self.ws.retirements._load(view, case_id)
        self._append(ctx, view.tenant.id, "replacement_recorded", v.id, {
            "asset_key": record.body["asset_key"], "name": self._text(name, "name", 120), "asset_id": asset_id,
            "note": self._text(note, "note", 300, required=False), "case": v.number})
        return self.replacements(ctx, v.asset.id)

    # -- the kinds of thing a retirement case can hold (G-112) --

    def kinds(self, ctx: AuthContext) -> Kinds:
        view, _ = self.ws._open(ctx)
        rows = []
        for kind, (path, desired, policy, label, action) in THINGS.items():
            rows.append({"kind": kind, "name": KIND_WORDS[kind], "path": path, "wants": desired,
                         "check": label.format(name="[name]"), "asks": action.format(name="[name]"),
                         "evidence": "A report from the system that governs it. A statement is not enough."
                         if policy == "machine" else "A report from its system, or a named person's statement where "
                                                     "the kind allows it.",
                         "added": kind in MORE_THINGS})
        for kind in DATA_THINGS:
            rows.append({"kind": kind, "name": KIND_WORDS[kind], "path": "data", "wants": "decided",
                         "check": "[name] decided",
                         "asks": "Decide what happens to it: kept under a named rule or hold, handed over, or put "
                                 "through your own disposal process. Nothing is assumed gone.",
                         "evidence": "A report from its system, or a named person's statement that says what it "
                                     "leaves out.", "added": kind in MORE_DATA_THINGS})
        added = sorted([*MORE_THINGS, *MORE_DATA_THINGS])
        stamp = iso(view.now)
        sample = [["kind", "item", "result", "source", "occurred_at"]] + [
            ["item", f"Example {KIND_WORDS[k].lower()}", k, "Example system", stamp] for k in added]
        return Kinds(context=self.ws._context(view, "/#/retention/kinds"), kinds=rows, added=added,
                     not_added=[{"what": what, "why": why} for what, why in KINDS_NOT_ADDED],
                     filename="declare-more-kinds-sample.csv", sample_csv=to_csv(sample[0], sample[1:]),
                     says="Each kind becomes one check on a retirement case when a member declares it. The check is "
                          "read from what its own system reports in a file a member brings in. Nothing is discovered "
                          "and nothing is changed from here. " + plan_sentence(view.tenant.edition))


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-") or "item"


def _svc(method: str):
    return lambda service, ctx, **a: getattr(service.workspace.ext(NAME), method)(ctx, **a)


_CASE = Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64)
_ASSET = Param("asset_id", "The system's identifier.", required=True, in_path=True, max_length=64)

OPERATIONS: tuple[Operation, ...] = (
    Operation(
        name="retention_rules", path="/v1/retention/rules", permission="inventory.read",
        title="Show the workspace's retention rule set",
        description="The retention rules members have typed, with synthetic examples to start from. Not legal "
                    "advice: each rule is shown as entered and not verified.",
        call=_svc("rules")),
    Operation(
        name="retention_rule_save", path="/v1/retention/rules", permission="records.manage", method="POST",
        title="Add or replace a retention rule",
        description="Store one rule of this workspace's rule set by its name. It is kept as what a member typed. "
                    "Changes nothing outside this workspace's own records.",
        call=_svc("rule_save"),
        params=(Param("name", "The rule's name.", required=True, max_length=80),
                Param("covers", "Which records it covers.", required=True, max_length=200),
                Param("period", "How long they are kept, in words.", required=True, max_length=60),
                Param("counted_from", "What the period counts from.", max_length=120),
                Param("basis", "Where the rule comes from: a policy, a contract, a reference.", max_length=200))),
    Operation(
        name="retention_system", path="/v1/retention/systems/{asset_id}", permission="inventory.read",
        title="Show the records one system leaves and copies of them",
        description="What records a system creates, where each is kept, who holds it, how long and under which "
                    "named rule; copies made from them and copies a vendor or an AI provider holds; and which of "
                    "these stop a disposal today.",
        call=_svc("system"), params=(_ASSET,)),
    Operation(
        name="retention_record_save", path="/v1/retention/systems/{asset_id}/records", permission="records.manage",
        method="POST", title="Record a set of records a system leaves",
        description="Store what records a system leaves, where they are kept, who holds them, under which rule and "
                    "until when. While that date has not passed, or is not known, what holds them is not handed "
                    "off for disposal. Whoever asked for a disposal case on the system cannot change it.",
        call=_svc("record_save"),
        params=(_ASSET, Param("what", "What the records are.", required=True, max_length=120),
                Param("kept_in", "The item that holds them, as its case names it.", required=True, max_length=120),
                Param("holder", "Who holds them.", required=True, max_length=120),
                Param("series", "The record series, if the organisation names one.", max_length=80),
                Param("rule_id", "A rule from the workspace's rule set.", max_length=64),
                Param("keep_until", "The date they are kept until, YYYY-MM-DD. Leave out if not known.", max_length=10),
                Param("depends_on", "What the date depends on, if it is not known yet.", max_length=160))),
    Operation(
        name="retention_copy_save", path="/v1/retention/systems/{asset_id}/copies", permission="records.manage",
        method="POST", title="Record a copy made from a system's records",
        description="Store a copy: what it was made from and by which run, where it went, who holds it, until when "
                    "and on what evidence. A copy held by a vendor or an AI provider is never part of a disposal "
                    "list. Changes nothing outside this workspace's own records.",
        call=_svc("copy_save"),
        params=(_ASSET, Param("what", "What the copy is.", required=True, max_length=120),
                Param("relation", "derived_from, replicated_to, restorable_from or held_by.", required=True, max_length=20),
                Param("holder", "Who holds it.", required=True, max_length=120),
                Param("holder_kind", "inside, vendor or ai_provider.", required=True, max_length=20),
                Param("evidence", "contract_term, holder_statement, system_report or none.", required=True, max_length=20),
                Param("source", "What it was made from.", max_length=120),
                Param("source_version", "The version of the source.", max_length=60),
                Param("run", "The run that made it.", max_length=60),
                Param("destination", "Where it went.", max_length=120),
                Param("until", "The date it is kept until, YYYY-MM-DD. Leave out if not known.", max_length=10),
                Param("depends_on", "What that date depends on.", max_length=160),
                Param("reference", "A contract clause, ticket or report reference.", max_length=120))),
    Operation(
        name="retention_copy_statement", path="/v1/retention/copies/{copy_id}/statements",
        permission="records.manage", method="POST", title="Record what a holder said about a copy",
        description="Store what the holder of a copy said: deleted, retained, or no answer. It is kept as a "
                    "statement a member typed. It is never proof of disposal, and no answer is unresolved.",
        call=_svc("copy_statement"),
        params=(Param("copy_id", "Copy identifier.", required=True, in_path=True, max_length=64),
                Param("says", "deleted, retained or no_answer.", required=True, max_length=20),
                Param("said_on", "The day it was said or asked, YYYY-MM-DD.", required=True, max_length=10),
                Param("reference", "The holder's own reference, if any.", max_length=120),
                Param("note", "Anything else.", max_length=300))),
    Operation(
        name="destruction_clearance", path="/v1/destructions/{case_id}/clearances", permission="destruction.review",
        method="POST", feature="destroy", title="Clear all or part of a disposal list, refuse it, or withdraw",
        description="A reviewer clears the exact list that was read, by its fingerprint: all of it or the items "
                    "named, with a condition if there is one; refuses it with a reason; or withdraws a clearance "
                    "before any work has started. The person who asked for the case can never decide it. A "
                    "clearance is permission to begin, never proof that anything was disposed of.",
        call=_svc("clearance"),
        params=(_CASE, Param("decision", "approve, reject or withdraw.", required=True, max_length=20),
                Param("expected_digest", "The fingerprint of the list that was read.", max_length=80),
                Param("items", "For a clearance in part: the references of the items cleared, such as M3.",
                      type="strings", maximum=60),
                Param("only_if", "A condition the clearance carries.", max_length=300),
                Param("note", "Why. Required to refuse or withdraw.", max_length=300))),
    Operation(
        name="destruction_collect", path="/v1/destructions/{case_id}/collection", permission="destruction.manage",
        method="POST", feature="connectors", title="Collect reports for a disposal case",
        description="Ask each connected adapter that can verify for the items of this case its own system governs, "
                    "and weigh what it reports by the case's ordinary rules. An adapter reports a state, never a "
                    "change. A caller supplies no row, source or time.",
        call=_svc("collect"), params=(_CASE,)),
    Operation(
        name="destruction_list_export", path="/v1/destructions/{case_id}/disposal-list", permission="inventory.read",
        title="Export a disposal list for a disposition log",
        description="The disposal list of one case as rows and as CSV text, stamped with when it was made, for "
                    "whom and a fingerprint, with its limits stated.",
        call=_svc("list_export"), params=(_CASE,)),
    Operation(
        name="destruction_document", path="/v1/destructions/{case_id}/document", permission="inventory.read",
        title="Show the sample proof-of-disposal document of a case",
        description="A sample document for a signed case, or why none can be made yet. Always a sample: never an "
                    "actual certificate. It states that this prototype disposes of nothing.",
        call=_svc("disposal_document"), params=(_CASE,)),
    Operation(
        name="retirement_document", path="/v1/retirements/{case_id}/document", permission="inventory.read",
        title="Show the Retirement Evidence Record of a case as a document",
        description="The Retirement Evidence Record as a page that can be printed, stamped with when it was made, "
                    "for whom and a fingerprint, or why there is none. A synthetic record, not a certificate.",
        call=_svc("retirement_document"), params=(_CASE,)),
    Operation(
        name="disposal_ledger", path="/v1/retention/ledger", permission="inventory.read",
        title="Show what is kept, held and disposed of across every case",
        description="One disposition list across retirement cases, disposal cases, retention records and recorded "
                    "copies, as rows and as CSV text. A legal hold shows as one line with no detail.",
        call=_svc("ledger")),
    Operation(
        name="retirement_recovery", path="/v1/retirements/{case_id}/recovery", permission="inventory.read",
        title="Show the recovery plan and restore drills of a retirement case",
        description="Whether a restore could bring back what was removed, the recovery plan and who reviewed it, "
                    "and the restore drills people reported. DeputyGuard restores nothing.",
        call=_svc("recovery"), params=(_CASE,)),
    Operation(
        name="retirement_recovery_plan", path="/v1/retirements/{case_id}/recovery-plan", permission="retirement.manage",
        method="POST", title="Write the recovery plan of a retirement case",
        description="Store how a restore would be done in isolation and how what was removed is removed again "
                    "before release. It is a draft until somebody else reviews it.",
        call=_svc("recovery_plan"),
        params=(_CASE, Param("summary", "What would be restored and when.", required=True, max_length=400),
                Param("isolation", "Where it is restored, apart from service.", required=True, max_length=300),
                Param("reapply", "How what was removed is removed again before release.", required=True, max_length=300))),
    Operation(
        name="retirement_recovery_review", path="/v1/retirements/{case_id}/recovery-plan/review",
        permission="retirement.review", method="POST", title="Review a recovery plan",
        description="Somebody other than its author accepts a recovery plan or sends it back with a reason.",
        call=_svc("recovery_review"),
        params=(_CASE, Param("decision", "approve or reject.", required=True, max_length=20),
                Param("note", "Why. Required to send it back.", max_length=300))),
    Operation(
        name="retirement_recovery_drill", path="/v1/retirements/{case_id}/recovery-drills",
        permission="retirement.manage", method="POST", title="Record a restore drill somebody ran",
        description="Store a restore drill as a person reports it: when, whether it was in isolation and whether "
                    "what was removed was removed again before release. Kept as entered, never as evidence.",
        call=_svc("restore_drill"),
        params=(_CASE, Param("held_on", "The day it was run, YYYY-MM-DD.", required=True, max_length=10),
                Param("in_isolation", "yes or no.", required=True, max_length=3),
                Param("dispositions_reapplied", "yes or no.", required=True, max_length=3),
                Param("result", "What happened.", required=True, max_length=300),
                Param("reference", "A ticket or report reference.", max_length=120))),
    Operation(
        name="disposal_recipes", path="/v1/retention/recipes", permission="inventory.read",
        title="List retirement recipes and the cohorts drafted from them",
        description="Recipes saved from retirement cases, and each cohort of drafts made from one.",
        call=_svc("recipes")),
    Operation(
        name="disposal_recipe_save", path="/v1/retention/recipes", permission="retirement.manage", method="POST",
        title="Save a retirement case as a recipe",
        description="Keep the reason and the declared items of a retirement case under a name, to start the next "
                    "one from.",
        call=_svc("recipe_save"),
        params=(Param("name", "The recipe's name.", required=True, max_length=80),
                Param("case_id", "The retirement case to save.", required=True, max_length=64))),
    Operation(
        name="disposal_cohort", path="/v1/retention/cohorts", permission="retirement.manage", method="POST",
        title="Draft retirement cases for several systems from a recipe",
        description="Draft one retirement case per chosen system. Each is an ordinary draft with a plan worked out "
                    "from its own sources, and each needs its own approval from somebody else. Nothing is approved "
                    "or handed off.",
        call=_svc("cohort"),
        params=(Param("recipe_id", "The recipe.", required=True, max_length=64),
                Param("asset_ids", "The systems, up to eight.", type="strings", required=True, maximum=8),
                Param("operation_key", "A key of your own, so that a repeat drafts nothing twice.", required=True,
                      max_length=40),
                Param("decision_owner_id", "Who decides, if not each system's accountable owner.", max_length=64))),
    Operation(
        name="disposal_replacements", path="/v1/retention/replacements/{asset_id}", permission="inventory.read",
        title="Show what might replace a system, and what was recorded",
        description="Suggestions worked out from what the sources list, each saying why, and the replacement a "
                    "person recorded. A suggestion decides nothing.",
        call=_svc("replacements"), params=(_ASSET,)),
    Operation(
        name="retirement_replacement", path="/v1/retirements/{case_id}/replacement", permission="retirement.manage",
        method="POST", title="Record what replaced a retired system",
        description="Store what took over from the system a case retires, as a person says. Kept as entered.",
        call=_svc("replacement"),
        params=(_CASE, Param("name", "What replaced it.", required=True, max_length=120),
                Param("asset_id", "The replacing system, if it is in this workspace.", max_length=64),
                Param("note", "Anything else.", max_length=300))),
    Operation(
        name="disposal_kinds", path="/v1/retention/kinds", permission="inventory.read",
        title="List the kinds of thing a retirement case can hold",
        description="Every kind a member can declare, the check it becomes and what counts as evidence for it; "
                    "which kinds this build added and which it did not; and a sample file of declarations.",
        call=_svc("kinds")),
)
