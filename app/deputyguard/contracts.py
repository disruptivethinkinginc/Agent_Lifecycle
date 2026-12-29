"""The retirement contract: how to turn an asset off, agreed while it is still running.

For every asset in the register the contract is rebuilt from evidence each time it is read: what
starts it, what it runs as, what it can reach and who else is on the same resource. Beside that
sit the answers only a person can give: who confirms that it has stopped, what the safe exit
action is for each binding, what happens to the data it leaves and when the contract is next
reviewed. Anything unanswered is a named gap. "Not known" is an answer that stays a gap.

A contract describes a shutdown. Recording one stops nothing, and nothing here is ever executed.
"""
from __future__ import annotations

from pydantic import BaseModel

from .analysis import Analysis, CapabilityView, OwnerSlot
from .authz import AuthContext
from .errors import InvalidRequest, NotFound, StaleRevision
from .findings import material
from .projection import Agent
from .requests import PersonName, capability_key
from .service import View
from .workspace import AssetName, Context, ContractBrief

STARTS = {"schedule": "A schedule", "person": "A person starts it", "event": "An event or a message",
          "another_system": "Another system calls it", "not_known": "Not known"}
RETENTION = {"none_kept": "It keeps no data of its own", "kept_under_policy": "Kept under the retention policy",
             "deleted_on_exit": "Deleted when it is retired", "handed_to_owner": "Handed to the owner",
             "not_known": "Not known"}
FIELDS = ("verifier_id", "starts", "runs_as", "retention", "review_on", "exits")


class Binding(BaseModel):
    key: str                         # names the binding in an answer; stable while the binding exists
    kind: str                        # trigger | identity | access
    text: str
    material: bool
    shared_with: list[str]           # other assets a source lists on the same thing
    exit_action: str | None          # what to do to this binding when the asset is retired
    exit_source: str | None          # contract: recorded here | request: carried by an approved access request
    current: bool                    # whether the source behind it is current
    evidence: list[str]


class Recorded(BaseModel):
    at: str
    by: str


class ContractView(BaseModel):
    context: Context
    asset: AssetName
    state: str                       # missing | incomplete | complete | needs_refresh
    revision: int
    recorded: Recorded | None
    owner: OwnerSlot
    backup: OwnerSlot
    verifier: PersonName | None      # who confirms that it has stopped
    starts: str | None               # the recorded answer, where no source shows a trigger
    runs_as: str | None
    retention: str | None
    review_on: str | None
    bindings: list[Binding]
    gaps: list[str]
    changed_since_recorded: list[str]    # material bindings a source lists now that were not there when recorded
    choices: dict[str, dict[str, str]]   # the fixed answers a form may offer
    can_record: bool


class ContractRow(BaseModel):
    asset: AssetName
    state: str
    gaps: int
    review_on: str | None


class ContractsPage(BaseModel):
    context: Context
    totals: dict[str, int]
    assets: list[ContractRow]


def says(capability: CapabilityView) -> str:
    name = capability.resource.display_name or capability.resource.native.id
    if capability.action == "send" and capability.external:
        return f"Sends to {name}, outside the company"
    return {"read": f"Reads {name}", "write": f"Writes to {name}", "delete": f"Deletes from {name}",
            "send": f"Sends to {name}", "query": f"Queries {name}", "sign_in": f"Signs in to {name}",
            "delegate": f"Uses {name}", "invoke": f"Calls {name}"}.get(capability.action,
                                                                         f"{capability.action} {name}")


class Contracts:
    def __init__(self, workspace) -> None:
        self.ws, self.inv = workspace, workspace.inv

    # -- what the evidence shows --

    @staticmethod
    def _others(view: View, node_id: str, agent: Agent) -> list[str]:
        node = view.p.nodes.get(node_id)
        if node is None:
            return []
        return sorted({c.agent_name or c.agent_key for c in view.consumers(node)[0]
                       if c.agent_id and c.agent_id != agent.id} - {None})

    def _bindings(self, view: View, an: Analysis, agent: Agent) -> list[Binding]:
        found: dict[str, Binding] = {}
        for deployment in an.deployments(agent):
            for trigger in an.triggers(deployment):
                name = trigger.resource.display_name or trigger.resource.native.id
                found.setdefault(f"trigger:{trigger.resource.native.id}", Binding(
                    key=f"trigger:{trigger.resource.native.id}", kind="trigger", text=f"Started by {name}",
                    material=False, shared_with=[], exit_action=None, exit_source=None, current=trigger.current,
                    evidence=trigger.evidence[:10]))
            for identity in an.identities(deployment):
                name = identity.resource.display_name or identity.resource.native.id
                found.setdefault(f"identity:{identity.resource.native.id}", Binding(
                    key=f"identity:{identity.resource.native.id}", kind="identity", text=f"Runs as {name}",
                    material=False, shared_with=self._others(view, identity.resource.id, agent), exit_action=None,
                    exit_source=None, current=identity.current, evidence=identity.evidence[:10]))
        for capability in an.capabilities(agent):
            if capability.certainty == "unknown":
                continue                # a proposed link is not a binding
            key = "access:" + capability_key(capability)
            found.setdefault(key, Binding(
                key=key, kind="access", text=says(capability), material=material(capability),
                shared_with=self._others(view, capability.resource.id, agent), exit_action=None, exit_source=None,
                current=capability.current, evidence=capability.evidence[:10]))
        order = {"trigger": 0, "identity": 1, "access": 2}
        return sorted(found.values(), key=lambda b: (order[b.kind], b.key))

    @staticmethod
    def _owner_gap(slot: OwnerSlot) -> str | None:
        who = f"The accountable owner, {slot.name},"
        return {
            "active": None, "on_leave": None,
            "unassigned": "No accountable owner.",
            "departed": f"{who} has left.",
            "leaving": f"{who} leaves on {slot.end_date}.",
            "not_on_roster": f"{who} is no longer on the roster.",
        }.get(slot.roster_status, f"{who} cannot be matched to the roster.")

    # -- the contract as a caller reads it --

    def _build(self, ctx: AuthContext, view: View, an: Analysis, agent: Agent) -> ContractView:
        recorded = an.decisions.contracts.get(agent.key) if an.decisions is not None else None
        answers = recorded or {}
        exits: dict[str, str] = dict(answers.get("exits", {}))
        # An approved request names how its access is taken away again. That instruction travels with the access.
        carried: dict[str, str] = {}
        for record in (an.decisions.requests.values() if an.decisions is not None else ()):
            if record.body["asset_key"] == agent.key and record.state == "approved":
                for operation in record.approved_operations:
                    carried[f"access:{operation}:{record.body['resource']}"] = record.body["exit_action"]
        bindings = []
        for binding in self._bindings(view, an, agent):
            if binding.key in exits:
                binding = binding.model_copy(update={"exit_action": exits[binding.key], "exit_source": "contract"})
            elif binding.key in carried:
                binding = binding.model_copy(update={"exit_action": carried[binding.key], "exit_source": "request"})
            bindings.append(binding)

        slots = {slot.role: slot for slot in an.owner_slots(agent)}
        owner, backup = slots["business"], slots["backup"]
        verifier = self.ws.requests._person(an, answers.get("verifier_ref"))
        review = self.ws._review(an, agent.key)
        gaps = []
        if self._owner_gap(owner):
            gaps.append(self._owner_gap(owner))
        if backup.roster_status not in ("active", "on_leave") or backup.person_id == owner.person_id:
            gaps.append("No backup owner has accepted.")
        if verifier is None:
            gaps.append("Nobody is named to confirm that it has stopped.")
        elif verifier.roster_status not in ("active", "on_leave"):
            gaps.append(f"The person named to confirm that it has stopped, {verifier.name or 'someone'}, is no "
                        "longer on the current roster.")
        if not any(b.kind == "trigger" for b in bindings) and answers.get("starts") in (None, "not_known"):
            gaps.append("What starts it is not known.")
        if not any(b.kind == "identity" for b in bindings) and not answers.get("runs_as"):
            gaps.append("The account it runs as is not known.")
        gaps += [f"No way to disconnect recorded for: {b.text}." for b in bindings if not b.exit_action]
        if answers.get("retention") in (None, "not_known"):
            gaps.append("What happens to the data it leaves is not stated.")
        if review is None:
            gaps.append("No review date.")
        elif review.overdue:
            gaps.append(f"The review date, {review.next_review}, has passed.")

        known = set(answers.get("bindings", []))
        changed = sorted(b.text for b in bindings if recorded and b.material and b.key not in known)
        if recorded is None:
            state = "missing"
        elif changed:
            state = "needs_refresh"     # what it can do changed since anyone last agreed how to turn it off
        else:
            state = "incomplete" if gaps else "complete"
        return ContractView(
            context=self.ws._context(view, f"/#/asset/{agent.id}"),
            asset=AssetName(id=agent.id, name=agent.display_name or agent.key), state=state,
            revision=answers.get("revision", 0),
            recorded=Recorded(at=recorded["at"], by=recorded["by"]) if recorded else None,
            owner=owner, backup=backup, verifier=verifier, starts=answers.get("starts"),
            runs_as=answers.get("runs_as"), retention=answers.get("retention"),
            review_on=review.next_review if review else None, bindings=bindings, gaps=gaps,
            changed_since_recorded=changed, choices={"starts": STARTS, "retention": RETENTION},
            can_record=ctx.allows("contracts.manage"))

    def _asset(self, view: View, asset_id) -> Agent:
        agent = self.ws._agent(view, asset_id)
        if agent.lifecycle != "registered" or not agent.key:
            raise NotFound()            # a contract belongs to an asset in the register
        return agent

    @staticmethod
    def _contracted(agent: Agent) -> bool:
        return (agent.lifecycle == "registered" and agent.asset_type in ("automation", "agent")
                and agent.declared_lifecycle not in ("retired", "removed"))

    def brief(self, view: View, an: Analysis, agent: Agent) -> ContractBrief | None:
        if agent.lifecycle != "registered" or not agent.key:
            return None
        contract = self._build(view.ctx, view, an, agent)
        return ContractBrief(state=contract.state, gaps=len(contract.gaps))

    def contract_get(self, ctx: AuthContext, asset_id: str) -> ContractView:
        view, an = self.ws._open(ctx)
        return self._build(ctx, view, an, self._asset(view, asset_id))

    def contracts_list(self, ctx: AuthContext) -> ContractsPage:
        """Every unattended asset in the register, with the state of its contract. One without a contract is listed
        as missing, with its gaps counted: nothing is left out because nobody has filled it in."""
        view, an = self.ws._open(ctx)
        rows = []
        for agent in sorted(self.ws._registered(view), key=lambda a: ((a.display_name or a.key or "").casefold(), a.id)):
            if not self._contracted(agent):
                continue
            contract = self._build(ctx, view, an, agent)
            rows.append(ContractRow(asset=contract.asset, state=contract.state, gaps=len(contract.gaps),
                                    review_on=contract.review_on))
        totals = {state: sum(1 for row in rows if row.state == state)
                  for state in ("complete", "incomplete", "missing", "needs_refresh")}
        return ContractsPage(context=self.ws._context(view, "/#/inventory/contracts"), totals={"assets": len(rows), **totals},
                             assets=rows)

    def contract_record(self, ctx: AuthContext, asset_id: str, expected_revision: int, **answers) -> ContractView:
        """Record the answers only a person can give. Each record replaces the one before it, whole."""
        view, an = self.ws._open(ctx, "contracts.manage")
        ws = self.ws
        starts, retention = answers.get("starts"), answers.get("retention")
        if starts is not None and starts not in STARTS:
            raise InvalidRequest("starts must be one of " + ", ".join(STARTS) + ".")
        if retention is not None and retention not in RETENTION:
            raise InvalidRequest("retention must be one of " + ", ".join(RETENTION) + ".")
        runs_as = ws.typed_text(answers.get("runs_as"), "runs_as", 120, required=False)
        review_on = ws.future_date(answers["review_on"], "review_on") if answers.get("review_on") is not None else None
        exits: dict[str, str] = {}
        for item in answers.get("exits") or []:
            if not isinstance(item, dict) or set(item) != {"binding", "action"} or not isinstance(item["binding"], str) \
                    or item["binding"] in exits:
                raise InvalidRequest("exits must be a list of {binding, action}, each binding once.")
            exits[item["binding"]] = ws.typed_text(item["action"], "action", 300)

        agent = self._asset(view, asset_id)
        verifier = ws.person_on_roster(view, an, answers["verifier_id"]) if answers.get("verifier_id") is not None else None
        current = self._bindings(view, an, agent)
        if not set(exits) <= {b.key for b in current}:
            raise InvalidRequest("exits names a binding this system does not have.")
        held = an.decisions.contracts.get(agent.key, {}).get("revision", 0)
        if expected_revision != held:
            raise StaleRevision()
        payload = {"revision": held + 1, "exits": exits, "bindings": sorted(b.key for b in current)}
        for name, value in (("verifier_ref", verifier.person_id if verifier else None), ("starts", starts),
                            ("runs_as", runs_as), ("retention", retention), ("review_on", review_on)):
            if value is not None:
                payload[name] = value
        self.inv.store.append_event(view.tenant.id, "contract_recorded", subject=agent.key, actor=ctx.principal,
                                    at=self.inv.clock(), payload=payload)
        return self.contract_get(ctx, asset_id)
