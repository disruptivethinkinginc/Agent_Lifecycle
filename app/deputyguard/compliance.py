"""The compliance workspace: the same evidence, read for a compliance officer, counsel and an auditor.

IT stays the operator. Nothing here operates anything: these are reads over the workspace's observations and its
own event log, for people who have to answer for what an agent did after it stopped running.

What these answers are, and are not:

* A population is a count of what the connected sources list, with which source lists each system. It is never
  called complete while a source is missing or out of date.
* A sample answer says how many sampled decisions have every reference that was asked for, and names what each of
  the others is missing. It is not a rate, a score or a finding about compliance, and nothing is supplied where
  the record holds nothing. It is always the answer for the sample the review relies on: the first one frozen,
  until a compliance officer marks another. Freezing a new sample changes no answer.
* A decision trace is a chain of references to where each supporting record is kept. The reason's words, a score
  and a person's name are not held here, so they cannot be shown or composed. What a person looked up in the
  business system and typed in is shown beside the link as entered by that person, not verified: it never turns
  a missing link into one that is on record.
* A restriction is reported to everyone in the same neutral words, with one routing reference. The matter behind
  it is for counsel alone: its title, its count and its contents are not derivable from any other answer.

None of this is a legal conclusion, no register row is treated as met, and no simulated gate is a production
control. The examination and the matter in the sample workspace are supplied fixture facts.
"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from .authz import AuthContext
from .domain import Capability, canonical_json, iso, make_id, sha256
from .errors import NotFound
from .projection import Agent
from .service import View, valid_id
from .workspace import NO_TEAM, WorkspaceRef

LIFECYCLE = {"active": "in_use", "proposed": "in_development", "retiring": "being_retired", "retired": "retired",
             "removed": "removed_from_register"}
LIFECYCLE_ORDER = ("in_use", "in_development", "being_retired", "retired", "removed_from_register", "not_in_register")
LIFECYCLE_WORDS = {"in_use": "in use", "in_development": "in development", "being_retired": "being retired",
                   "retired": "retired", "removed_from_register": "removed from the systems list",
                   "not_in_register": "listed by a source and not on any systems list"}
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
    snapshot: str | None             # the frozen sample the review relies on, if one was frozen
    sample_id: str | None
    opened_at: str
    revisions: int = 0               # how many samples have been frozen for it, all of them kept
    relied_how: str | None = None    # marked | first_frozen


class ExamsPage(BaseModel):
    workspace: WorkspaceRef
    exams: list[ExamRow]
    can: dict[str, bool]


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
    exception: dict | None           # {id, state} of the case this gap was assigned to, if any
    evidence: list[str]
    assigned: dict | None = None     # the named person the gap is with: {name, since, due, case, case_id, state}
    references: dict = {}            # every reference of the chain: a value, "missing" or "does not apply"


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
    kept_in: str | None = None       # the system that keeps the record this link points to
    lookup: dict | None = None       # what a person looked up there and typed in: entered, not verified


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
    system: SystemRef | None = None  # the system that issued it, as the register now describes it
    reviews: list[dict] = []         # the reviews whose relied-on sample holds this decision: {id, ref, title}
    inputs: list[dict] = []          # what the decision rested on, as far as the source says
    sheet: list[str] = []            # the same facts as plain sentences, for a one-page hand-out
    digest: str = ""                 # a fingerprint of the chain as shown


# --- server-side fixture functions ------------------------------------------------------------------------------
# No REST route and no MCP tool calls these. They put supplied demo facts into a workspace's own log.


def record_exam(store, tenant_id: str, *, ref: str, title: str, period: tuple[str, str], sample: list[str],
                method: str, rationale: str, at: datetime, actor: str) -> str:
    exam_id = make_id("exm", tenant_id, ref)
    store.append_event(tenant_id, "exam_opened", subject=exam_id, actor=actor, at=at, payload={
        "ref": ref, "title": title, "period_start": period[0], "period_end": period[1], "sample": list(sample),
        "method": method, "rationale": rationale})
    return exam_id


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
                "agent_candidates": "Seen calling a model and looping over tools, and no systems list describes it as an "
                                    "agent. Confirm what it does, who owns it and what it can reach.",
                "confirmed_agents": "Described in a systems list as an agent, and seen calling a model and looping over "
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
        # A sign-in that was let in through an audit room reads the review it was opened for, until its date.
        self.ws.ext("compliance").room_admits(view.ctx, view.now, exam_id)
        return ExamRef(id=exam_id, ref=found[0]["ref"], title=found[0]["title"]), found[0]

    def _relied(self, tenant_id: str, exam_id: str, frozen: list[dict]) -> int:
        from .examinations import relied_index
        return relied_index(self.store, tenant_id, exam_id, frozen)

    def _sampled(self, tenant_id: str, exam_id: str, payload: dict) -> tuple[list[str], str, str, int]:
        """The decisions under review, how they were chosen, and which frozen sample that is.

        It is the sample the review relies on, never simply the newest: freezing another changes nothing here.
        """
        frozen = self._frozen(tenant_id, exam_id)
        if frozen:
            index = self._relied(tenant_id, exam_id, frozen)
            return frozen[index]["selected"], frozen[index]["method"], f"{payload['ref']}:r{index + 1}", len(frozen)
        return payload["sample"], payload["method"], f"{payload['ref']}:r1", 0

    def _frozen(self, tenant_id: str, exam_id: str) -> list[dict]:
        from .examinations import samples
        return samples(self.store, tenant_id).get(exam_id, [])

    def exams_list(self, ctx: AuthContext) -> ExamsPage:
        view = self._view(ctx, "compliance.read")
        from .examinations import marks
        rows = []
        rooms = self.ws.ext("compliance")
        marked = marks(self.store, view.tenant.id)
        for exam_id, (p, at) in self._exams(view.tenant.id).items():
            if not rooms.room_allows(ctx, view.now, exam_id):
                continue                             # outside this sign-in's audit room: not listed at all
            refs, method, label, frozen = self._sampled(view.tenant.id, exam_id, p)
            snaps = self._frozen(view.tenant.id, exam_id)
            relied = snaps[self._relied(view.tenant.id, exam_id, snaps)] if snaps else None
            rows.append(ExamRow(id=exam_id, ref=p["ref"], title=p["title"], period_start=p["period_start"],
                                period_end=p["period_end"], sampled=len(refs), method=method,
                                snapshot=label if frozen else None, sample_id=relied["id"] if relied else None,
                                opened_at=at, revisions=frozen,
                                relied_how=None if not relied else "marked" if any(
                                    m["sample_id"] == relied["id"] for m in marked.get(exam_id, [])[-1:])
                                else "first_frozen"))
        own = not view.tenant.synthetic
        return ExamsPage(workspace=self.ws._workspace(view), exams=sorted(rows, key=lambda r: r.opened_at, reverse=True),
                         can={"open": own and ctx.allows("compliance.manage"),
                              "freeze": own and ctx.allows("audit.sample")})

    def audit_population(self, ctx: AuthContext, exam_id: str) -> PopulationView:
        view = self._view(ctx, "compliance.read")
        exam, payload = self._exam(view, exam_id)
        _, _, label, frozen = self._sampled(view.tenant.id, exam.id, payload)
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
        statement = (f"{len(rows)} distinct systems: {listed}. They run in {deployments} places, counted separately. "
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
            exam=exam, snapshot=label, as_of=iso(view.now), frozen=bool(frozen), systems=len(rows),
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
                 "The deployment that issued this decision cannot be tied to a system on your systems list.",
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

    def _references(self, chain: list[Link]) -> dict:
        """Every reference of a decision's chain as one row of a table: a value, or that it is missing."""
        return {link.link: ((link.system.key or link.system.name) if link.system else link.reference)
                if link.state == "on_record" else "missing" if link.state == "missing" else "does not apply"
                for link in chain}

    def _support(self, view: View, refs: list[str], assigned: dict | None = None):
        """What is on record for each of these decisions. Used for the sample a review relies on and for any other."""
        assigned = assigned or {}
        known = self._decisions(view)
        rows, missing_refs, tally, accepted = [], [], dict.fromkeys(GAP_ORDER, 0), 0
        for ref in refs:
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
            case = next((assigned[(entry["id"], gap)] for gap in missing if (entry["id"], gap) in assigned), None)
            accepted += bool(case and case["state"] == "risk_accepted")
            rows.append(SampledDecision(
                id=entry["id"], ref=ref, outcome=record.result, decided_at=record.occurred_at,
                system=agent.display_name if agent else None, supported=not missing, missing=missing,
                responsible=NEXT_STEP[first][0] if first else None, next_step=NEXT_STEP[first][1] if first else None,
                exception={"id": case["id"], "state": case["state"]} if case else None,
                evidence=view.evidence_ids([record.id]),
                # The person the gap is with, when a case names one. A role alone is nobody to telephone.
                assigned={"name": case["owner_name"], "since": iso(case["at"]), "due": case["due"],
                          "case": case["number"], "case_id": case["id"], "state": case["state"]} if case else None,
                references=self._references(chain)))
        return rows, missing_refs, tally, accepted

    def evidence_gaps(self, ctx: AuthContext, exam_id: str) -> GapsView:
        view = self._view(ctx, "compliance.read")
        from .examinations import by_gap
        exam, payload = self._exam(view, exam_id)
        refs, _, label, _ = self._sampled(view.tenant.id, exam.id, payload)
        rows, missing_refs, tally, accepted = self._support(
            view, refs, by_gap(self.store, view.tenant.id, view.now.date()))
        supported = sum(1 for r in rows if r.supported)
        sampled = len(refs)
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
        if accepted:
            statement += (f" For {accepted} of the gaps the risk is accepted until a date. An accepted risk is a "
                          "decision, not support: the gap is still counted.")
        if not sampled:
            statement = "No decision has been sampled yet. Freeze a sample first."
        statement += (" This describes the sample and what is on record for it. It is not a finding about the "
                      "book of business, and it is for a named person to conclude from.")
        decisions_scope = [cfg.key for cfg in view.tenant.scopes if cfg.has(Capability.RECORDS)]
        return GapsView(
            exam=exam, snapshot=label, as_of=iso(view.now),
            scope=f"{sampled} selected decisions, not the entire book", sampled=sampled, supported=supported,
            incomplete=sampled - supported, gaps=gaps,
            coverage="complete" if decisions_scope and view.fresh(decisions_scope) and not missing_refs else "partial",
            decisions=rows, not_found=missing_refs,
            evidence_refs=[e for r in rows for e in r.evidence],
            allowed_next=["evidence_request_draft"] if ctx.allows("compliance.manage") else [],
            destination=f"/exam/{exam.id}", disposition="human review required", statement=statement)

    def _kept_in(self, view: View, record, link: Link) -> str | None:
        """The system that keeps what a link points to. DeputyGuard keeps the reference, never the record."""
        if link.state == "not_applicable":
            return None
        source = view.scope_cfg[record.scope_key]
        business = f"the business system behind {source.label or source.key}"
        if link.link == "deployment":
            return "the systems list that lists the system"
        if link.link == "vendor_revision":
            return f"the score's provider ({record.details.get('score_source')})"
        if link.link == "model_revision":
            return "the model's own release record"
        return business

    def decision_trace(self, ctx: AuthContext, decision_id: str) -> TraceView:
        view = self._view(ctx, "compliance.read")
        entry = next((e for e in self._decisions(view).values() if e["id"] == decision_id), None) \
            if valid_id(decision_id, "dcn") else None
        if entry is None:
            raise NotFound()
        record = entry["record"]
        package = self.ws.ext("compliance")
        # A sign-in in an audit room reads a decision only if it falls in the period of the room's review.
        package.room_admits_decision(view, record.occurred_at[:10])
        looked_up = package.lookups(view.tenant.id).get(entry["id"], {})
        chain = [link.model_copy(update={"kept_in": self._kept_in(view, record, link),
                                         "lookup": looked_up.get(link.link)})
                 for link in self._chain(view, record)]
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
        agent, revision = self._issuer(view, record)
        d = record.details
        inputs = [{"name": "The model that issued it", "state": "on_record" if d.get("model_revision") else "missing",
                   "value": d.get("model_revision"), "kept_in": "the model's own release record"}]
        if d.get("score_source"):
            inputs.append({"name": f"A score from outside the company ({d['score_source']})",
                           "state": "on_record" if d.get("score_revision") else "missing",
                           "value": d.get("score_revision"), "kept_in": f"the score's provider ({d['score_source']})"})
        else:
            inputs.append({"name": "A score from outside the company", "state": "not_applicable", "value": None,
                           "kept_in": None})
        inputs.append({"name": "The application or record the decision was about", "state": "not_held",
                       "value": None, "kept_in": f"the business system behind "
                                                 f"{view.scope_cfg[record.scope_key].label or record.scope_key}"})
        reviews = []
        for exam_id, (payload, _) in self._exams(view.tenant.id).items():
            if package.room_allows(ctx, view.now, exam_id) and \
                    entry["ref"] in self._sampled(view.tenant.id, exam_id, payload)[0]:
                reviews.append({"id": exam_id, "ref": payload["ref"], "title": payload["title"]})
        system = self._system(agent) if agent else None
        said = {"on_record": "is on record as a reference", "missing": "is missing",
                "not_applicable": "does not apply to this decision"}
        sheet = [f"Decision {entry['ref']} was {record.result} on {record.occurred_at[:10]}."]
        sheet.append((f"It was issued by {system.name}" + (f", version {revision}" if revision else "") + "."
                      + (" That system has since been retired." if chain[0].historical else ""))
                     if system else "The system that issued it cannot be tied to a system on your systems list.")
        for link in chain[1:]:
            line = f"{names[link.link][0].upper()}{names[link.link][1:]} {said[link.state]}"
            if link.state == "on_record":
                line += f" ({link.reference}), and the record itself is kept in {link.kept_in}"
            sheet.append(line + ".")
            if link.lookup:
                sheet.append(f"Looked up there and typed in by {link.lookup['by_says']}, not verified: "
                             f"{link.lookup['found']}")
        sheet.append("DeputyGuard keeps references to where each record is kept. It does not hold the reason's "
                     "words, a score or the application, and it has filled nothing in.")
        return TraceView(
            id=entry["id"], ref=entry["ref"], outcome=record.result, decided_at=record.occurred_at,
            as_of=iso(view.now), chain=chain, unresolved=unresolved,
            reconstruction="cannot_reconstruct" if unresolved else "complete", statement=statement,
            source=view.scope_cfg[record.scope_key].label or record.scope_key, system=system, reviews=reviews,
            inputs=inputs, sheet=sheet,
            digest="sha256:" + sha256(canonical_json([link.model_dump(mode="json") for link in chain])))
