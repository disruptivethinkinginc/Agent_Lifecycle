"""The compliance workspace: the same evidence, read for a compliance officer, counsel and an auditor.

IT stays the operator. Nothing here operates anything: these are reads over the workspace's observations and its
own event log, for people who have to answer for what an agent did after it stopped running.

What these answers are, and are not:

* A population is a count of what the connected sources list, with which source lists each system. It is never
  called complete while a source is missing or out of date.
* A sample answer says how many sampled decisions have every reference that was asked for, and names what each of
  the others is missing. It is not a rate, a score or a finding about compliance, and nothing is supplied where
  the record holds nothing.
* A decision trace is a chain of references to where each supporting record is kept. The reason's words, a score
  and a person's name are not held here, so they cannot be shown or composed.
* A restriction is reported to everyone in the same neutral words, with one routing reference. The matter behind
  it is for counsel alone: its title, its count and its contents are not derivable from any other answer.

None of this is a legal conclusion, no register row is treated as met, and no simulated gate is a production
control. The examination and the matter in the sample workspace are supplied fixture facts.
"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from .authz import AuthContext
from .domain import Capability, iso, make_id
from .errors import NotFound
from .projection import Agent
from .service import View, valid_id
from .workspace import NO_TEAM, WorkspaceRef

LIFECYCLE = {"active": "in_use", "proposed": "in_development", "retiring": "being_retired", "retired": "retired",
             "removed": "removed_from_register"}
LIFECYCLE_ORDER = ("in_use", "in_development", "being_retired", "retired", "removed_from_register", "not_in_register")
LIFECYCLE_WORDS = {"in_use": "in use", "in_development": "in development", "being_retired": "being retired",
                   "retired": "retired", "removed_from_register": "removed from the register",
                   "not_in_register": "listed by a source and not in any register"}
# The links of a decision's chain, in the order an examiner asks for them.
LINKS = ("deployment", "model_revision", "vendor_revision", "human_review", "reason", "notice_reference")
GAP_ORDER = ("deployment", "model_revision", "vendor_revision", "human_review", "reason", "notice_reference")
NEXT_STEP = {
    "deployment": ("Model owner", "Identify which deployment issued the decision from the business system's own record."),
    "model_revision": ("Model owner", "Ask for the model revision that was in service on the decision date."),
    "vendor_revision": ("Vendor manager", "Ask the score's provider which revision was in force on the decision date."),
    "human_review": ("Underwriting operations", "Locate the review record, or record that no review took place."),
    "reason": ("Underwriting operations", "Locate where the reason given was recorded."),
    "notice_reference": ("Underwriting operations", "Locate the notice record, or record that none was sent."),
}
PRESERVE_TEXT = "Preservation required. Contact Legal."
TOOLS_NOTE = ("A tool the server lists is something it offers. A listed tool is not an agent, and a listing does "
              "not show that anything used it.")


# --- models --------------------------------------------------------------------------------------------------


class Attempt(BaseModel):
    at: str
    complete: bool
    reasons: list[str]
    pages_received: int
    pages_expected: int | None
    items_received: int
    items_rejected: int


class ServerSeen(BaseModel):
    name: str
    version: str | None
    protocol: str | None
    resource: str | None
    tools_advertised: int
    tools_bound: int
    schema_digest: str


class Unresolved(BaseModel):
    item: str
    name: str | None
    basis: str                   # name_only
    certainty: str               # uncertain
    says: str


class SourceCoverage(BaseModel):
    key: str
    label: str
    connector: str
    owner: str
    permitted: list[str]         # what the workspace lets this source assert
    status: str                  # fresh | stale | degraded | never_collected
    reasons: list[str]
    last_complete_at: str | None
    last_attempt_at: str | None
    last_attempt: Attempt | None     # collected sources only
    server: ServerSeen | None        # an MCP source only
    unresolved: list[Unresolved]
    rejected_rows: int
    note: str | None


class SourcesCoverage(BaseModel):
    workspace: WorkspaceRef
    as_of: str
    sources: list[SourceCoverage]
    not_connected: list[str]
    complete: bool
    statement: str


class UseRow(BaseModel):
    id: str
    key: str | None
    name: str
    basis: list[str]             # the kinds of sign seen, such as sdk or attributed_inference
    last_observed: str | None
    accountable_team: str
    owner: str | None
    current: bool                # whether the source of these signs is current
    evidence: list[str]


class AiUse(BaseModel):
    workspace: WorkspaceRef
    as_of: str
    potential_use: list[UseRow]
    observed_use: list[UseRow]
    agent_candidates: list[UseRow]
    confirmed_agents: list[UseRow]
    outside_coverage: list[str]
    says: dict[str, str]


class ExamRef(BaseModel):
    id: str
    ref: str
    title: str


class ExamRow(ExamRef):
    period_start: str
    period_end: str
    sampled: int
    method: str
    opened_at: str


class ExamsPage(BaseModel):
    workspace: WorkspaceRef
    exams: list[ExamRow]


class BridgeRow(BaseModel):
    id: str
    key: str | None
    name: str | None
    lifecycle: str
    sources: list[str]
    deployments: int


class ScopeRow(BaseModel):
    key: str
    label: str
    status: str
    last_complete_at: str | None


class PopulationView(BaseModel):
    exam: ExamRef
    snapshot: str
    as_of: str
    frozen: bool
    systems: int
    by_lifecycle: dict[str, int]
    deployments: int
    duplicates_resolved: int
    primary_source: str | None
    registry_gap: list[BridgeRow]        # systems the primary register does not list today
    bridge: list[BridgeRow]
    scope: list[ScopeRow]
    complete: bool
    statement: str


class GapCount(BaseModel):
    type: str
    count: int


class SampledDecision(BaseModel):
    id: str
    ref: str
    outcome: str
    decided_at: str
    system: str | None
    supported: bool
    missing: list[str]
    responsible: str | None
    next_step: str | None
    evidence: list[str]


class GapsView(BaseModel):
    exam: ExamRef
    snapshot: str
    as_of: str
    scope: str
    sampled: int
    supported: int
    incomplete: int
    gaps: list[GapCount]
    coverage: str                    # complete | partial
    decisions: list[SampledDecision]
    not_found: list[str]             # sampled references the decision source does not list
    evidence_refs: list[str]
    allowed_next: list[str]
    destination: str
    disposition: str
    statement: str


class SystemRef(BaseModel):
    id: str
    key: str | None
    name: str | None
    lifecycle: str


class Link(BaseModel):
    link: str
    state: str                       # on_record | missing | not_applicable
    reference: str | None
    says: str
    evidence: list[str]
    system: SystemRef | None = None
    historical: bool | None = None
    revision: str | None = None


class TraceView(BaseModel):
    id: str
    ref: str
    outcome: str
    decided_at: str
    as_of: str
    chain: list[Link]
    unresolved: list[str]
    reconstruction: str              # complete | cannot_reconstruct
    statement: str
    source: str


class Reason(BaseModel):
    code: str                        # preservation_required | unresolved_copy
    text: str
    route: str
    reference: str | None = None     # a routing reference. Never a title.


class Constraints(BaseModel):
    asset: SystemRef
    as_of: str
    blocked: bool
    reasons: list[Reason]
    says: str


class HoldView(BaseModel):
    asset: SystemRef | None
    items: list[str]
    placed_at: str


class MatterView(BaseModel):
    id: str
    reference: str
    title: str
    opened_at: str
    opened_by: str
    holds: list[HoldView]


class MattersPage(BaseModel):
    workspace: WorkspaceRef
    matters: list[MatterView]
    says: str


# --- server-side fixture functions ------------------------------------------------------------------------------
# No REST route and no MCP tool calls these. They put supplied demo facts into a workspace's own log.


def record_exam(store, tenant_id: str, *, ref: str, title: str, period: tuple[str, str], sample: list[str],
                method: str, rationale: str, at: datetime, actor: str) -> str:
    exam_id = make_id("exm", tenant_id, ref)
    store.append_event(tenant_id, "exam_opened", subject=exam_id, actor=actor, at=at, payload={
        "ref": ref, "title": title, "period_start": period[0], "period_end": period[1], "sample": list(sample),
        "method": method, "rationale": rationale})
    return exam_id


def record_matter(store, tenant_id: str, *, title: str, asset_key: str, items: list[str], at: datetime,
                  actor: str) -> str:
    number = len(store.events(tenant_id, "matter_opened")) + 1
    reference = f"LR-{number:04d}"
    matter_id = make_id("mtr", tenant_id, reference)
    store.append_event(tenant_id, "matter_opened", subject=matter_id, actor=actor, at=at,
                       payload={"reference": reference, "title": title})
    store.append_event(tenant_id, "hold_placed", subject=matter_id, actor=actor, at=at, payload={
        "asset_id": make_id("agt", tenant_id, "key", asset_key), "items": list(items)})
    return matter_id


# --- the service ---------------------------------------------------------------------------------------------------


class Compliance:
    def __init__(self, workspace) -> None:
        self.ws = workspace
        self.inv = workspace.inv
        self.store = workspace.inv.store

    # -- shared --

    def _view(self, ctx: AuthContext, permission: str) -> View:
        self.inv.require(ctx, permission)
        return self.inv.view(ctx)

    @staticmethod
    def _lifecycle(agent: Agent) -> str:
        if agent.lifecycle != "registered":
            return "not_in_register"
        return LIFECYCLE.get(agent.declared_lifecycle or "active", "in_use")

    def _system(self, agent: Agent) -> SystemRef:
        return SystemRef(id=agent.id, key=agent.key, name=agent.display_name, lifecycle=self._lifecycle(agent))

    def _collections(self, tenant_id: str) -> dict[str, tuple[dict, str]]:
        """The newest collection of each collected source: what the collector recorded, and when."""
        latest: dict[str, tuple[dict, str]] = {}
        for event in self.store.events(tenant_id, "source_collected"):
            latest[event.subject] = (event.payload, iso(event.at))
        return latest

    # -- sources --

    def source_coverage(self, ctx: AuthContext) -> SourcesCoverage:
        view = self._view(ctx, "inventory.read")
        collected = self._collections(view.tenant.id)
        sources = []
        for cfg in view.tenant.scopes:
            if not ctx.can_see(cfg.environment):
                continue
            state = view.states[cfg.key]
            payload, at = collected.get(cfg.key, (None, None))
            server = payload.get("server") if payload else None
            unresolved = []
            if cfg.connector == "mcp.inventory":
                for node in sorted(view.p.nodes.values(), key=lambda n: n.native.id):
                    if node.native.type == "mcp.inventory_item" and cfg.key in node.scope_keys \
                            and view.node_visible(node.id) and view.observed_state(node) == "observed":
                        unresolved.append(Unresolved(
                            item=node.native.id, name=node.display_name, basis="name_only", certainty="uncertain",
                            says="The source gave a name and no identifier for the deployment, so it is not joined "
                                 "to anything. A matching name is a lead for a person to check."))
            sources.append(SourceCoverage(
                key=cfg.key, label=cfg.label or cfg.key, connector=cfg.connector, owner=cfg.owner,
                permitted=[c.value for c in cfg.capabilities], status=state.status.value,
                reasons=list(state.reason_codes), last_complete_at=state.watermark or state.last_success_at,
                last_attempt_at=state.last_attempt_at,
                last_attempt=Attempt(at=at, **{k: payload[k] for k in (
                    "complete", "reasons", "pages_received", "pages_expected", "items_received",
                    "items_rejected")}) if payload else None,
                server=ServerSeen(name=server["name"], version=server.get("version"),
                                  protocol=server.get("protocol"), resource=server.get("resource"),
                                  tools_advertised=server.get("tools_advertised", 0),
                                  tools_bound=server.get("tools_bound", 0),
                                  schema_digest=server.get("schema_digest", "")) if server else None,
                unresolved=unresolved, rejected_rows=view.p.quarantined.get(cfg.key, 0),
                note=TOOLS_NOTE if cfg.connector == "mcp.inventory" else None))
        missing = [b.label for b in view.tenant.boundaries]
        behind = [s.label for s in sources if s.status != "fresh"]
        if not sources:
            statement = "No source is connected to this workspace yet."
        elif behind or missing:
            parts = []
            if behind:
                parts.append("Not current or incomplete: " + ", ".join(behind) + ".")
            if missing:
                parts.append("Not connected at all: " + ", ".join(missing) + ".")
            statement = "What the connected sources show is not everything the organization runs. " + " ".join(parts)
        else:
            statement = "Every expected source is connected and current."
        return SourcesCoverage(workspace=self.ws._workspace(view), as_of=iso(view.now), sources=sources,
                               not_connected=missing, complete=view.coverage.complete, statement=statement)

    # -- AI use in scripts and jobs --

    def ai_use_list(self, ctx: AuthContext) -> AiUse:
        view, an = self.ws._open(ctx)
        lists: dict[str, list[UseRow]] = {"potential_use": [], "observed_use": [], "agent_candidates": [],
                                          "confirmed_agents": []}
        for agent in view.agents():
            usage = an.usage(agent)
            if usage.code == "unknown":
                continue
            slot = an.accountable(agent)
            person = view.p.people.get(slot.person_id) if slot and slot.person_id else None
            seen = [view.p.evidence[e].occurred_at for e in usage.evidence if e in view.p.evidence]
            row = UseRow(id=agent.id, key=agent.key, name=agent.display_name or agent.key or agent.id,
                         basis=usage.signals, last_observed=max(seen) if seen else None,
                         accountable_team=(person.team if person and person.team else NO_TEAM),
                         owner=slot.name if slot else None, current=usage.current,
                         evidence=view.evidence_ids(usage.evidence))
            if usage.code == "agent_candidate":
                # Documented in a register as an agent, and seen both calling a model and looping over tools.
                documented = agent.lifecycle == "registered" and agent.asset_type == "agent"
                lists["confirmed_agents" if documented else "agent_candidates"].append(row)
            elif usage.code == "ai_use_observed":
                lists["observed_use"].append(row)
            else:
                lists["potential_use"].append(row)
        for rows in lists.values():
            rows.sort(key=lambda r: (r.name.casefold(), r.id))
        return AiUse(
            workspace=self.ws._workspace(view), as_of=iso(view.now), **lists,
            outside_coverage=[b.label for b in view.tenant.boundaries],
            says={
                "potential_use": "It declares an AI library or names a model in its configuration. That shows it "
                                 "could call a model. It does not show that it has. Ask the owner what it is for.",
                "observed_use": "A call to a model was seen and tied to this workload. That shows use. It does not "
                                "show a breach of policy, and it does not show that anything acts on its own.",
                "agent_candidates": "Seen calling a model and looping over tools, and no register documents it as an "
                                    "agent. Confirm what it does, who owns it and what it can reach.",
                "confirmed_agents": "Documented in a register as an agent, and seen calling a model and looping over "
                                    "tools.",
                "outside_coverage": "Nothing is collected from these, so DeputyGuard cannot say what runs there.",
            })

    # -- examinations --

    def _exams(self, tenant_id: str) -> dict[str, tuple[dict, str]]:
        return {e.subject: (e.payload, iso(e.at)) for e in self.store.events(tenant_id, "exam_opened")}

    def _exam(self, view: View, exam_id) -> tuple[ExamRef, dict]:
        found = self._exams(view.tenant.id).get(exam_id) if valid_id(exam_id, "exm") else None
        if found is None:
            raise NotFound()
        return ExamRef(id=exam_id, ref=found[0]["ref"], title=found[0]["title"]), found[0]

    def exams_list(self, ctx: AuthContext) -> ExamsPage:
        view = self._view(ctx, "compliance.read")
        rows = [ExamRow(id=exam_id, ref=p["ref"], title=p["title"], period_start=p["period_start"],
                        period_end=p["period_end"], sampled=len(p["sample"]), method=p["method"], opened_at=at)
                for exam_id, (p, at) in self._exams(view.tenant.id).items()]
        return ExamsPage(workspace=self.ws._workspace(view), exams=sorted(rows, key=lambda r: r.opened_at, reverse=True))

    def audit_population(self, ctx: AuthContext, exam_id: str) -> PopulationView:
        view = self._view(ctx, "compliance.read")
        exam, _ = self._exam(view, exam_id)
        declaring: dict[str, set[str]] = {}
        rows = []
        for agent in view.agents():
            sources = sorted({view.p.evidence[e].scope_key for e in agent.evidence
                              if e in view.p.evidence and view.p.evidence[e].kind == "agent_declared"})
            for key in sources:
                declaring.setdefault(key, set()).add(agent.id)
            rows.append(BridgeRow(id=agent.id, key=agent.key, name=agent.display_name,
                                  lifecycle=self._lifecycle(agent), sources=sources,
                                  deployments=len(view.deployments_of(agent)[0])))
        rows.sort(key=lambda r: (r.key or "~", r.id))
        counts = {name: sum(1 for r in rows if r.lifecycle == name) for name in LIFECYCLE_ORDER}
        counts = {name: n for name, n in counts.items() if n}
        # The register the others are compared with is the one that lists the most systems.
        primary = max(sorted(declaring), key=lambda k: len(declaring[k])) if declaring else None
        gap = [r for r in rows if primary and primary not in r.sources and r.sources]
        words = [f"{n} {LIFECYCLE_WORDS[name]}" for name, n in counts.items()]
        listed = words[0] if len(words) == 1 else ", ".join(words[:-1]) + f" and {words[-1]}" if words else "none"
        deployments = sum(r.deployments for r in rows)
        duplicates = sum(1 for r in rows if len(r.sources) > 1)
        statement = (f"{len(rows)} distinct systems: {listed}. {deployments} deployments, counted separately. "
                     f"{duplicates} listed by more than one source and counted once.")
        if gap:
            statement += (f" {len(gap)} are not in {view.scope_cfg[primary].label or primary} today and come from "
                          "another source.")
        statement += (" Every expected source is connected and current." if view.coverage.complete else
                      " This is a count of what the connected sources show, not of everything the organization "
                      "runs.")
        scope = [ScopeRow(key=cfg.key, label=cfg.label or cfg.key, status=view.states[cfg.key].status.value,
                          last_complete_at=view.states[cfg.key].watermark or view.states[cfg.key].last_success_at)
                 for cfg in view.tenant.scopes
                 if ctx.can_see(cfg.environment) and (cfg.has(Capability.REGISTRY) or cfg.has(Capability.INVENTORY))]
        return PopulationView(
            exam=exam, snapshot=f"{exam.ref}:r1", as_of=iso(view.now), frozen=False, systems=len(rows),
            by_lifecycle=counts, deployments=deployments, duplicates_resolved=duplicates, primary_source=primary,
            registry_gap=gap, bridge=rows, scope=scope, complete=view.coverage.complete, statement=statement)

    # -- decisions --

    def _decisions(self, view: View) -> dict[str, dict]:
        """Every decision reference this caller may see, by its own reference. The newest record of each wins."""
        found: dict[str, dict] = {}
        for record in sorted(view.p.evidence.values(), key=lambda r: (r.occurred_at, r.id)):
            if record.kind != "decision_recorded" or record.superseded_by or not view.evidence_visible(record):
                continue
            ref = record.details.get("decision_ref")
            found[ref] = {"id": make_id("dcn", view.tenant.id, record.scope_key, ref), "ref": ref, "record": record}
        return found

    def _issuer(self, view: View, record) -> tuple[Agent | None, str | None]:
        """The system whose deployment issued the decision, as the register now describes it."""
        deployment_id = view.p.deployment_of.get(record.subject_node_id)
        deployment = view.p.deployments.get(deployment_id) if deployment_id else None
        if deployment is None or deployment.status != "established" or len(deployment.agent_ids) != 1:
            return None, None
        return view.p.agents.get(deployment.agent_ids[0]), deployment.revision_label

    def _chain(self, view: View, record) -> list[Link]:
        d, evidence = record.details, view.evidence_ids([record.id])
        agent, revision = self._issuer(view, record)

        def link(name: str, reference, says_found: str, says_missing: str, applies: bool = True, **more) -> Link:
            if not applies:
                return Link(link=name, state="not_applicable", reference=None, says=says_missing, evidence=[])
            if reference is None:
                return Link(link=name, state="missing", reference=None, says=says_missing, evidence=[])
            return Link(link=name, state="on_record", reference=str(reference), says=says_found, evidence=evidence,
                        **more)

        system = self._system(agent) if agent else None
        retired = bool(system and system.lifecycle in ("retired", "removed_from_register", "being_retired"))
        chain = [
            link("deployment", system.key or system.id if system else None,
                 (f"Issued by {system.name}" + (f", revision {revision}" if revision else "")
                  + (". That system is retired now; it was the issuer then." if retired else ".")) if system else "",
                 "The deployment that issued this decision cannot be tied to a system in the register.",
                 system=system, historical=retired, revision=revision),
            link("model_revision", d.get("model_revision"), "The model revision in service is on record.",
                 "No model revision is on record for this decision."),
            link("vendor_revision", d.get("score_revision"),
                 "The outside score's revision is on record.",
                 "An outside score was used and its revision is not on record." if d.get("score_source") else
                 "No outside score was used.", applies=bool(d.get("score_source"))),
            link("human_review", d.get("human_review_ref"), "A review record is referenced.",
                 "No review record is referenced."),
            link("reason", d.get("reason_ref"),
                 "The reason given is recorded in the business system under this reference. Its words are not held "
                 "here.", "No reference to a recorded reason."),
            link("notice_reference", d.get("notice_ref"), "A notice record is referenced.",
                 "A notice was required and no reference to one is on record." if d.get("notice_required") else
                 "No notice was required for this outcome.", applies=bool(d.get("notice_required"))),
        ]
        return chain

    def evidence_gaps(self, ctx: AuthContext, exam_id: str) -> GapsView:
        view = self._view(ctx, "compliance.read")
        exam, payload = self._exam(view, exam_id)
        known = self._decisions(view)
        rows, missing_refs, tally = [], [], dict.fromkeys(GAP_ORDER, 0)
        for ref in payload["sample"]:
            entry = known.get(ref)
            if entry is None:
                missing_refs.append(ref)
                continue
            record = entry["record"]
            chain = self._chain(view, record)
            missing = [link.link for link in chain if link.state == "missing"]
            for name in missing:
                tally[name] += 1
            agent, _ = self._issuer(view, record)
            first = missing[0] if missing else None
            rows.append(SampledDecision(
                id=entry["id"], ref=ref, outcome=record.result, decided_at=record.occurred_at,
                system=agent.display_name if agent else None, supported=not missing, missing=missing,
                responsible=NEXT_STEP[first][0] if first else None, next_step=NEXT_STEP[first][1] if first else None,
                evidence=view.evidence_ids([record.id])))
        supported = sum(1 for r in rows if r.supported)
        sampled = len(payload["sample"])
        gaps = [GapCount(type=name, count=n) for name, n in tally.items() if n]
        gaps.sort(key=lambda g: (-g.count, GAP_ORDER.index(g.type)))
        words = {"vendor_revision": "the outside score's revision", "notice_reference": "a reference to the notice",
                 "model_revision": "the model revision", "human_review": "a review record",
                 "reason": "a reference to the recorded reason", "deployment": "the issuing deployment"}
        detail = "; ".join(f"{g.count} missing {words[g.type]}" for g in gaps)
        statement = f"{supported} of {sampled} sampled decisions have the support that was asked for."
        if detail:
            statement += f" Of the rest: {detail}."
        if missing_refs:
            statement += f" {len(missing_refs)} sampled references are not in the decision source at all."
        statement += (" This describes the sample and what is on record for it. It is not a finding about the "
                      "book of business, and it is for a named person to conclude from.")
        decisions_scope = [cfg.key for cfg in view.tenant.scopes if cfg.has(Capability.RECORDS)]
        return GapsView(
            exam=exam, snapshot=f"{exam.ref}:r1", as_of=iso(view.now),
            scope=f"{sampled} selected decisions, not the entire book", sampled=sampled, supported=supported,
            incomplete=sampled - supported, gaps=gaps,
            coverage="complete" if decisions_scope and view.fresh(decisions_scope) and not missing_refs else "partial",
            decisions=rows, not_found=missing_refs,
            evidence_refs=[e for r in rows for e in r.evidence], allowed_next=[],
            destination=f"/exam/{exam.id}", disposition="human review required", statement=statement)

    def decision_trace(self, ctx: AuthContext, decision_id: str) -> TraceView:
        view = self._view(ctx, "compliance.read")
        entry = next((e for e in self._decisions(view).values() if e["id"] == decision_id), None) \
            if valid_id(decision_id, "dcn") else None
        if entry is None:
            raise NotFound()
        record = entry["record"]
        chain = self._chain(view, record)
        unresolved = [link.link for link in chain if link.state == "missing"]
        names = {"vendor_revision": "the outside score's revision", "notice_reference": "the notice reference",
                 "model_revision": "the model revision", "human_review": "the review record",
                 "reason": "the recorded reason", "deployment": "the issuing deployment"}
        if unresolved:
            statement = ("Cannot reconstruct this decision from what is on record: "
                         + ", ".join(names[u] for u in unresolved) + (" is" if len(unresolved) == 1 else " are")
                         + " missing. Nothing has been filled in.")
        else:
            statement = ("Every link that applies to this decision is on record, as a reference to where each "
                         "record is kept.")
        return TraceView(
            id=entry["id"], ref=entry["ref"], outcome=record.result, decided_at=record.occurred_at,
            as_of=iso(view.now), chain=chain, unresolved=unresolved,
            reconstruction="cannot_reconstruct" if unresolved else "complete", statement=statement,
            source=view.scope_cfg[record.scope_key].label or record.scope_key)

    # -- preservation, as everyone sees it --

    def _holds(self, tenant_id: str) -> list[dict]:
        """Holds in force, oldest first, with the matter each belongs to."""
        matters = {e.subject: e.payload for e in self.store.events(tenant_id, "matter_opened")}
        return [{"matter": e.subject, "reference": matters[e.subject]["reference"], "at": iso(e.at), **e.payload}
                for e in self.store.events(tenant_id, "hold_placed") if e.subject in matters]

    def disposition_constraints(self, ctx: AuthContext, asset_id: str) -> Constraints:
        view, an = self.ws._open(ctx)
        agent = self.ws._agent(view, asset_id)
        reasons = []
        held = [h for h in self._holds(view.tenant.id) if h["asset_id"] == agent.id]
        if held:
            # One reason and one routing reference, however many matters there are. Nothing here counts them.
            reasons.append(Reason(code="preservation_required", text=PRESERVE_TEXT, route="Legal",
                                  reference=held[0]["reference"]))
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

    # -- the matter, for counsel --

    def matters_list(self, ctx: AuthContext) -> MattersPage:
        view = self._view(ctx, "matters.read")
        holds = self._holds(view.tenant.id)
        rows = []
        for event in self.store.events(view.tenant.id, "matter_opened"):
            mine = []
            for hold in holds:
                if hold["matter"] != event.subject:
                    continue
                agent = view.p.agents.get(hold["asset_id"])
                mine.append(HoldView(asset=self._system(agent) if agent and view.agent_visible(agent) else None,
                                     items=list(hold["items"]), placed_at=hold["at"]))
            rows.append(MatterView(id=event.subject, reference=event.payload["reference"],
                                   title=event.payload["title"], opened_at=iso(event.at), opened_by=event.actor,
                                   holds=mine))
        return MattersPage(
            workspace=self.ws._workspace(view), matters=rows,
            says="Only counsel sees this list. Everyone else is told that preservation is required, with a routing "
                 "reference and nothing more.")
