"""The product's operations, declared once.

REST routes and MCP tools are both generated from this table, so the two interfaces
cannot disagree about names, inputs, permissions, plan checks or the service call behind
them. Most operations are reads. Those that write (an owner and their answer, a keep
decision, a saved group, an access request and its review, a retirement contract, a
quarantine case and what is recorded on it) write only to the workspace's own records. The
operations named in ``MCP_TOOLS`` are also MCP tools: the reads, and six that record a
draft or a list of readings to ask for and nothing else. Sending a draft for review,
confirming a plan, importing a reading, deciding, approving, closing and withdrawing are
never offered to an MCP caller.
Inputs are a closed list of bounded values. There is no tenant parameter and no plan
parameter anywhere: both come from the authenticated caller's workspace record.
"""
from __future__ import annotations

from typing import Any, Mapping

from .authz import AuthContext
from .errors import Forbidden, InvalidRequest, Unauthenticated

from .opkit import DATA_NOTICE, Operation, Param  # noqa: F401  (re-exported)


def bind(operation: Operation, raw: Mapping[str, Any]) -> dict:
    """Check caller-supplied arguments against the declared inputs. Unknown names are refused."""
    known = {p.name: p for p in operation.params}
    if not isinstance(raw, Mapping) or any(not isinstance(k, str) or k not in known for k in raw):
        raise InvalidRequest("Unknown parameter.")
    arguments = {}
    for name, value in raw.items():
        param = known[name]
        if param.type == "integer":
            if isinstance(value, str) and value.lstrip("-").isdigit() and len(value) <= 12:
                value = int(value)       # query strings arrive as text
            if isinstance(value, bool) or not isinstance(value, int):
                raise InvalidRequest(f"{name} must be an integer.")
        elif param.type == "list":
            if not isinstance(value, list) or len(value) > (param.maximum or 20):
                raise InvalidRequest(f"{name} is not valid.")
        elif param.type == "strings":
            if (not isinstance(value, list) or len(value) > (param.maximum or 8)
                    or not all(isinstance(item, str) and len(item) <= 40 for item in value)):
                raise InvalidRequest(f"{name} is not valid.")
        elif not isinstance(value, str):
            raise InvalidRequest(f"{name} is not valid.")
        elif len(value) > param.max_length:
            # The limit is said, and what was typed is never repeated back.
            raise InvalidRequest(f"{name} is too long: {len(value)} characters, and at most {param.max_length} characters fit.")
        arguments[name] = value
    if any(p.required and p.name not in arguments for p in operation.params):
        raise InvalidRequest("A required parameter is missing.", fields={"field": next(
            p.name for p in operation.params if p.required and p.name not in arguments)})
    return arguments


def admit(operation: Operation, service, ctx: AuthContext | None) -> None:
    """Who may ask, then whether the workspace's plan includes it. Both before any input is read."""
    if ctx is None:
        raise Unauthenticated()
    if not operation.allowed(ctx):
        raise Forbidden()
    service.plan_check(ctx, operation.feature)
    if ctx.client == "mcp" and operation.mcp_feature is not None:
        service.plan_check(ctx, operation.mcp_feature)


def execute(operation: Operation, service, ctx: AuthContext | None, raw: Mapping[str, Any]):
    """Permission, then plan, then inputs, then the service. The same order on every interface."""
    from .ext.people import logged       # the workspace log: operation, caller and outcome, never an input's content
    with logged(operation, service, ctx, raw):
        admit(operation, service, ctx)
        return operation.call(service, ctx, **bind(operation, raw))


OPERATIONS: tuple[Operation, ...] = (
    Operation(
        name="agents_list", path="/v1/agents", permission="inventory.read",
        title="List agents",
        description="List the agents this caller may see, with their deployments, owners, open reviews and "
                    "the coverage that bounds the answer. A total for the estate is given only when coverage "
                    "is complete.",
        call=lambda service, ctx, **a: service.agents_list(ctx, **a),
        params=(
            Param("environment_id", "Only agents deployed in this environment.", max_length=64),
            Param("cursor", "Opaque cursor from a previous page of the same listing."),
            Param("limit", "Page size.", type="integer", minimum=1, maximum=200),
        )),
    Operation(
        name="agent_dependencies", path="/v1/agents/{agent_id}/dependencies", permission="inventory.read",
        title="Show an agent's direct dependencies",
        description="For each deployment of one agent: what starts it, what it runs as, what it can reach and "
                    "what was observed, each with its evidence class. Shared resources list their other "
                    "consumers. Unresolved attribution is returned as open reviews, never as fact.",
        call=lambda service, ctx, **a: service.agent_dependencies(ctx, **a),
        params=(
            Param("agent_id", "Agent identifier from agents_list.", required=True, in_path=True, max_length=64),
            Param("as_of", "ISO 8601 timestamp with timezone. Answer from what had occurred by then.",
                  max_length=40),
        )),
    Operation(
        name="evidence_get", path="/v1/evidence/{evidence_id}", permission="evidence.read",
        title="Open one evidence record",
        description="Redacted metadata for one observation: source, times, subject, result and freshness. "
                    "Source bodies, prompts and credential values are never stored and never returned.",
        call=lambda service, ctx, **a: service.evidence_get(ctx, **a),
        params=(
            Param("evidence_id", "Evidence identifier from another response.", required=True, in_path=True,
                  max_length=64),
        )),
    Operation(
        name="workspace_get", path="/v1/workspace", permission=None,
        title="Show the active workspace",
        description="Which workspace this caller is in, what they may do there, and which sources accept an "
                    "explicit import. The workspace always comes from the caller; it cannot be chosen.",
        call=lambda service, ctx, **a: service.workspace.workspace_get(ctx, **a)),
    Operation(
        name="findings_list", path="/v1/findings", permission="inventory.read",
        title="Workbench: what needs a decision",
        description="The short queue from five rules (owner missing, AI not triaged, material access change, exit "
                    "incomplete, retired activity returned), ordered by consequence, deadline and confidence. "
                    "What was already present at the first import is grouped as one baseline review. Sources "
                    "that cannot be relied on are always listed.",
        call=lambda service, ctx, **a: service.workspace.findings_list(ctx, **a)),
    Operation(
        name="asset_get", path="/v1/assets/{asset_id}", permission="inventory.read",
        title="Open a system's record",
        description="One automation or agent: who owns it, where it runs, what it can do, what it has been "
                    "observed doing, and what turning it off would involve. Possible access, observed use and "
                    "unknowns are kept apart. Nothing is changed.",
        call=lambda service, ctx, **a: service.workspace.asset_get(ctx, **a),
        params=(
            Param("asset_id", "Asset identifier from agents_list or a finding.", required=True, in_path=True,
                  max_length=64),
        )),
    Operation(
        name="owners_list", path="/v1/owners", permission="inventory.read",
        title="List owners",
        description="People on the imported roster, with how many assets name each of them by staff reference.",
        call=lambda service, ctx, **a: service.workspace.owners_list(ctx, **a)),
    Operation(
        name="owner_impact", path="/v1/owners/{owner_id}/impact", permission="inventory.read",
        title="Preview an owner's departure",
        description="What one person is tied to: assets to transfer, retire or confirm, shared identities that "
                    "must not be disabled, name-only matches, activity that cannot be attributed, and the one "
                    "blocker and next action to lead with. A preview only: it records nothing and changes nothing.",
        call=lambda service, ctx, **a: service.workspace.owner_impact(ctx, **a),
        params=(
            Param("owner_id", "Owner identifier from a finding or from the owners list.", required=True,
                  in_path=True, max_length=64),
        )),
    Operation(
        name="products_list", path="/v1/products", permission="inventory.read",
        title="List applications",
        description="One entry per product, with its approval, its installations on named devices and any "
                    "device counts from aggregate sources. The two are shown side by side and never added. "
                    "Installed is not the same as used.",
        call=lambda service, ctx, **a: service.workspace.products_list(ctx, **a)),
    Operation(
        name="changes_list", path="/v1/changes", permission="inventory.read",
        title="Show what changed",
        description="Meaningful changes since each source's first complete import: a new application, new "
                    "access, a new or lost owner, a lifecycle change, activity after retirement. Repeat "
                    "sightings are collapsed.",
        call=lambda service, ctx, **a: service.workspace.changes_list(ctx, **a),
        params=(
            Param("since", "ISO 8601 timestamp with timezone. Only changes after it.", max_length=40),
        )),
    Operation(
        name="imports_list", path="/v1/imports", permission="inventory.read",
        title="List imports",
        description="Every import of each source, newest source time first: when it was collected and received, "
                    "whether it was complete, and how much of the file is in the workspace.",
        call=lambda service, ctx, **a: service.workspace.history.imports_list(ctx, **a)),
    Operation(
        name="change_compare", path="/v1/changes/compare", permission="inventory.read",
        title="Compare two imports of one source",
        description="What was added, no longer listed or changed between two complete imports of the same source "
                    "that covered the same thing. Anything else is reported as not comparable, with the reason. A "
                    "row that is no longer listed is an observation, not a verdict that something was removed.",
        call=lambda service, ctx, **a: service.workspace.history.change_compare(ctx, **a),
        params=(
            Param("source", "Source identifier from imports_list.", required=True, max_length=64),
            Param("base", "Import identifier. Default: the complete import before the target.", max_length=64),
            Param("target", "Import identifier. Default: the newest complete import.", max_length=64),
        )),
    Operation(
        name="digest_preview", path="/v1/digest/preview", permission="inventory.read", feature="digest",
        title="Preview the weekly digest",
        description="New, unresolved, resolved and unknown counts for the seven days to now, with the text a "
                    "manager would read. A preview only: nothing is sent and nothing is recorded.",
        call=lambda service, ctx, **a: service.workspace.history.digest_preview(ctx, **a)),
    Operation(
        name="groups_list", path="/v1/groups", permission="inventory.read", feature="groups",
        title="List groups",
        description="The five default groups, one per rule, and the groups saved in this workspace. Membership "
                    "is worked out from current evidence each time this is read.",
        call=lambda service, ctx, **a: service.workspace.groups.groups_list(ctx, **a)),
    Operation(
        name="group_save", path="/v1/groups", permission="groups.manage", feature="groups", method="POST",
        title="Save a group",
        description="Save a named view of the systems table: its conditions, filters, order and columns, for "
                    "everyone here or for the maker alone. An older rule over assets or applications, a short list of "
                    "field, operator and value from a fixed vocabulary, is still accepted. It selects what to show "
                    "and changes nothing else.",
        call=lambda service, ctx, **a: service.workspace.groups.group_save(ctx, **a),
        params=(
            Param("name", "Name of the view.", required=True, max_length=200),
            Param("subject", "asset or application, for a rule.", max_length=20),
            Param("all", "A rule: {field, op, value} each. All must hold.", type="list", maximum=20),
            Param("view_id", "A view of the caller's own to replace.", max_length=64),
            Param("conditions", "Keys of the table's conditions. All must hold.", type="strings", maximum=30),
            Param("text", "Words the table is filtered by.", max_length=80),
            Param("type", "A type of system.", max_length=40),
            Param("sort", "The column to sort by.", max_length=40),
            Param("direction", "asc or desc.", max_length=4),
            Param("grouping", "What rows are grouped by.", max_length=40),
            Param("columns", "The columns to show, beside the name.", type="strings", maximum=30),
            Param("visibility", "shared (the default) or private.", max_length=10),
        )),
    Operation(
        name="group_remove", path="/v1/groups/{group_id}/remove", permission="groups.manage", feature="groups",
        method="POST", title="Remove a saved view",
        description="Remove a saved view. The assets, applications and findings it showed are untouched.",
        call=lambda service, ctx, **a: service.workspace.groups.group_remove(ctx, **a),
        params=(
            Param("group_id", "Group identifier from groups_list.", required=True, in_path=True, max_length=64),
        )),
    Operation(
        name="owner_assign", path="/v1/assets/{asset_id}/owner", permission="ownership.assign", method="POST",
        title="Propose an owner or a deputy for a system",
        description="Record a person on the current roster as the proposed accountable owner, or as the backup. "
                    "The owner-missing item stays open until their acceptance is recorded. No access is granted, "
                    "restored or removed.",
        call=lambda service, ctx, **a: service.workspace.owner_assign(ctx, **a),
        params=(
            Param("asset_id", "Asset identifier.", required=True, in_path=True, max_length=64),
            Param("owner_id", "Owner identifier from the owners list.", required=True, max_length=64),
            Param("role", "owner (the default) or backup.", max_length=20),
        )),
    Operation(
        name="owner_respond", path="/v1/assets/{asset_id}/owner/response", permission="ownership.assign",
        method="POST", title="Record the proposed person's answer",
        description="Record that the proposed owner or backup accepted or declined, on their behalf, with a note "
                    "saying how that was confirmed. The record names the member who made it. An accountable "
                    "owner's acceptance takes the date of the next review. Accepting moves no access.",
        call=lambda service, ctx, **a: service.workspace.owner_respond(ctx, **a),
        params=(
            Param("asset_id", "Asset identifier.", required=True, in_path=True, max_length=64),
            Param("role", "owner or backup.", required=True, max_length=20),
            Param("response", "accept or decline.", required=True, max_length=20),
            Param("note", "How the answer was confirmed, in a sentence. Never a credential.", required=True,
                  max_length=400),
            Param("next_review", "YYYY-MM-DD, within a year. Required when an accountable owner accepts.",
                  max_length=10),
        )),
    Operation(
        name="asset_keep", path="/v1/assets/{asset_id}/keep", permission="ownership.assign", method="POST",
        title="Record a keep decision",
        description="Record that the accountable owner keeps the asset, with the date it is next reviewed. Refused "
                    "while the asset has no accountable owner on the current roster. Nothing else changes.",
        call=lambda service, ctx, **a: service.workspace.asset_keep(ctx, **a),
        params=(
            Param("asset_id", "Asset identifier.", required=True, in_path=True, max_length=64),
            Param("next_review", "YYYY-MM-DD, after today and within a year.", required=True, max_length=10),
        )),
    Operation(
        name="access_requests_list", path="/v1/access-requests", permission="inventory.read",
        title="List access requests",
        description="Every access request of this workspace, newest first, with what was requested, what was "
                    "approved and what a source lists as actually in place. The three are never merged.",
        call=lambda service, ctx, **a: service.workspace.requests.requests_list(ctx, **a)),
    Operation(
        name="access_propose", path="/v1/access-requests", permission="requests.propose", feature="approvals",
        method="POST", title="Draft an access request",
        description="Record a draft request for one asset to read, write, delete or send on one named resource, "
                    "with its purpose, an end date, the person who will confirm removal and the exit action. A "
                    "draft asks nobody for anything and changes no access: a person sends it for approval "
                    "elsewhere, and someone other than the requester decides it. The same operation_key with the "
                    "same body returns the original draft. Never include a token, password or key.",
        call=lambda service, ctx, **a: service.workspace.requests.propose(ctx, **a),
        params=(
            Param("operation_key", "Your own identifier for this draft, so a retry does not create a second one.",
                  required=True, max_length=64),
            Param("asset_id", "Asset identifier from agents_list.", required=True, max_length=64),
            Param("resource", "The granting system's identifier for the resource.", required=True, max_length=128),
            Param("resource_name", "What people call the resource.", max_length=300),
            Param("operations", "Any of read, write, delete, send; each at most once.", type="strings",
                  required=True, maximum=4),
            Param("purpose", "Why the asset needs it, in a sentence or two.", required=True, max_length=600),
            Param("data_sensitivity", "public, internal, confidential, restricted or unknown.", max_length=20),
            Param("expires_on", "YYYY-MM-DD, after today and within a year. Unbounded access is refused.",
                  required=True, max_length=10),
            Param("owner_id", "The accountable owner, from owners_list. Default: the asset's.", max_length=64),
            Param("backup_id", "A deputy, from owners_list.", max_length=64),
            Param("verifier_id", "Who will confirm the access is gone again, from owners_list.", required=True,
                  max_length=64),
            Param("exit_action", "What removes this access again, in a sentence.", required=True, max_length=400),
            Param("narrower_reason", "Why narrower access would not do.", max_length=400),
        )),
    Operation(
        name="access_request_get", path="/v1/access-requests/{request_id}", permission="inventory.read",
        title="Open an access request",
        description="One request: requested, approved and actual access side by side, how it compares with what "
                    "the asset already holds, and everything recorded about it.",
        call=lambda service, ctx, **a: service.workspace.requests.request_get(ctx, **a),
        params=(
            Param("request_id", "Request identifier.", required=True, in_path=True, max_length=64),
        )),
    Operation(
        name="access_request_submit", path="/v1/access-requests/{request_id}/submit", permission="requests.propose",
        feature="approvals", method="POST", title="Send a draft for a decision",
        description="Send a draft to review. What the asset can do at that moment is recorded with it: a material "
                    "path that appears afterwards invalidates the request.",
        call=lambda service, ctx, **a: service.workspace.requests.submit(ctx, **a),
        params=(
            Param("request_id", "Request identifier.", required=True, in_path=True, max_length=64),
            Param("expected_revision", "The revision that was read.", type="integer", required=True, minimum=0),
        )),
    Operation(
        name="access_request_decide", path="/v1/access-requests/{request_id}/decision", permission="requests.decide",
        feature="approvals", method="POST", title="Decide an access request",
        description="An approver approves, rejects or sends back a request that is waiting for a decision. The person who asked "
                    "can never decide it, whatever role they hold. An approval may cover less than was asked, "
                    "never more, and records a decision: it puts nothing in place.",
        call=lambda service, ctx, **a: service.workspace.requests.decide(ctx, **a),
        params=(
            Param("request_id", "Request identifier.", required=True, in_path=True, max_length=64),
            Param("expected_revision", "The revision that was read.", type="integer", required=True, minimum=0),
            Param("decision", "approve, reject or request_changes.", required=True, max_length=20),
            Param("operations", "With approve: the operations allowed, if fewer than were asked for.",
                  type="strings", maximum=4),
            Param("note", "Why. Required to reject or send back.", max_length=300),
        )),
    Operation(
        name="access_request_withdraw", path="/v1/access-requests/{request_id}/withdraw",
        permission="requests.propose", method="POST", title="Withdraw an access request",
        description="Close a request from the workspace's side. A withdrawn approval covers nothing from then on. "
                    "No access is removed by it.",
        call=lambda service, ctx, **a: service.workspace.requests.withdraw(ctx, **a),
        params=(
            Param("request_id", "Request identifier.", required=True, in_path=True, max_length=64),
            Param("expected_revision", "The revision that was read.", type="integer", required=True, minimum=0),
        )),
    Operation(
        name="change_route", path="/v1/findings/{finding_id}/route", permission="changes.route",
        feature="approvals", method="POST", title="Ask for new access to be removed or decided on",
        description="For a material access change: record that removal was asked for, or that a named person was "
                    "asked to review it. The item stays open until a source shows the access gone or an approver "
                    "decides.",
        call=lambda service, ctx, **a: service.workspace.requests.change_route(ctx, **a),
        params=(
            Param("finding_id", "Identifier of a material access change on the Workbench.", required=True, in_path=True,
                  max_length=64),
            Param("decision", "ask_removal or refer.", required=True, max_length=20),
            Param("expected", "The item's revision, as read.", required=True, max_length=32),
            Param("note", "What was asked, in a sentence.", max_length=300),
            Param("refer_to", "With refer: the person asked to decide, from owners_list.", max_length=64),
        )),
    Operation(
        name="change_approve", path="/v1/findings/{finding_id}/approval", permission="requests.decide",
        feature="approvals", method="POST", title="Accept new access for a stated time",
        description="An approver accepts access that a source already lists, until a date. It is raised again when "
                    "the date passes or the access changes further. Nothing is granted by it.",
        call=lambda service, ctx, **a: service.workspace.requests.change_approve(ctx, **a),
        params=(
            Param("finding_id", "Identifier of a material access change on the Workbench.", required=True, in_path=True,
                  max_length=64),
            Param("expected", "The item's revision, as read.", required=True, max_length=32),
            Param("until", "YYYY-MM-DD, after today and within a year.", required=True, max_length=10),
            Param("note", "Why it is acceptable.", max_length=300),
        )),
    Operation(
        name="contracts_list", path="/v1/contracts", permission="inventory.read",
        title="List exit plans",
        description="Every unattended asset in the register with the state of its exit plan: missing, "
                    "incomplete, complete or needing a refresh after a material change.",
        call=lambda service, ctx, **a: service.workspace.contracts.contracts_list(ctx, **a)),
    Operation(
        name="contract_get", path="/v1/assets/{asset_id}/contract", permission="inventory.read",
        title="Open a system's exit plan",
        description="How to turn this asset off: what starts it, what it runs as, each thing it can reach with who "
                    "else is on it and the exit action, who confirms it has stopped, what happens to its data and "
                    "when this is next reviewed. Rebuilt from evidence; anything unanswered is a named gap.",
        call=lambda service, ctx, **a: service.workspace.contracts.contract_get(ctx, **a),
        params=(
            Param("asset_id", "Asset identifier.", required=True, in_path=True, max_length=64),
        )),
    Operation(
        name="contract_record", path="/v1/assets/{asset_id}/contract", permission="contracts.manage", method="POST",
        title="Record an exit plan",
        description="Record the answers only a person can give. Each record replaces the one before it. It "
                    "describes a shutdown and performs none.",
        call=lambda service, ctx, **a: service.workspace.contracts.contract_record(ctx, **a),
        params=(
            Param("asset_id", "Asset identifier.", required=True, in_path=True, max_length=64),
            Param("expected_revision", "The revision that was read; 0 where none is recorded.", type="integer",
                  required=True, minimum=0),
            Param("verifier_id", "Who confirms that it has stopped, from owners_list.", max_length=64),
            Param("starts", "schedule, person, event, another_system or not_known.", max_length=20),
            Param("runs_as", "The name of the account it runs as. Never a credential.", max_length=160),
            Param("retention", "none_kept, kept_under_policy, deleted_on_exit, handed_to_owner or not_known.",
                  max_length=20),
            Param("review_on", "YYYY-MM-DD, after today and within a year.", max_length=10),
            Param("exits", "Exit actions, each {binding, action}.", type="list", maximum=50),
        )),
    Operation(
        name="quarantine_preview", path="/v1/assets/{asset_id}/quarantine-preview", permission="inventory.read",
        mcp_feature="case_tools", title="Preview a quarantine",
        description="What quarantining one asset would stop, what would be kept, which other services are affected "
                    "and what cannot be shown yet, with the system that would have to confirm each check. A "
                    "preview: it records nothing and changes nothing.",
        call=lambda service, ctx, **a: service.workspace.quarantines.preview(ctx, **a),
        params=(
            Param("asset_id", "Asset identifier from agents_list.", required=True, in_path=True, max_length=64),
        )),
    Operation(
        name="quarantines_list", path="/v1/quarantines", permission="inventory.read",
        title="List quarantine cases",
        description="Every quarantine case of this workspace, newest first, with its state and when it is next "
                    "reviewed. A simulation: DeputyGuard contains nothing itself.",
        call=lambda service, ctx, **a: service.workspace.quarantines.cases_list(ctx, **a)),
    Operation(
        name="quarantine_request", path="/v1/quarantines", permission="quarantine.manage", method="POST",
        mcp_feature="case_tools", title="Draft a quarantine case",
        description="Record a draft case for one asset with its reason, mode and the scope as it stands now. A "
                    "draft hands nothing off and approves nothing: a person confirms the plan elsewhere. The same "
                    "operation_key with the same body returns the original draft. Never include a credential.",
        call=lambda service, ctx, **a: service.workspace.quarantines.request(ctx, **a),
        params=(
            Param("operation_key", "Your own identifier for this draft, so a retry does not create a second one.",
                  required=True, max_length=64),
            Param("asset_id", "Asset identifier from agents_list.", required=True, max_length=64),
            Param("mode", "planned or emergency.", required=True, max_length=20),
            Param("reason", "Why it is being taken out of service, in a sentence or two.", required=True,
                  max_length=600),
            Param("decision_owner_id", "Who decides what happens to it, from owners_list. Default: its accountable "
                                       "owner.", max_length=64),
            Param("review_on", "YYYY-MM-DD, after today and within a year. Planned cases only; default seven days.",
                  max_length=10),
            Param("retrospective_reviewer_id", "Emergency cases: who reviews it afterwards, from owners_list.",
                  max_length=64),
            Param("expected_cycle", "The business cycle that would show whether it is still needed.", max_length=200),
        )),
    Operation(
        name="quarantine_status", path="/v1/quarantines/{case_id}", permission="inventory.read",
        mcp_feature="case_tools", title="Open a quarantine case",
        description="One case: operating state, assurance and disposition kept apart; each check with the reading "
                    "that confirms it or the reason it is open; other services affected; both clocks; what remains; "
                    "proposed hand-offs and every reading with whether it counted.",
        call=lambda service, ctx, **a: service.workspace.quarantines.status(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
        )),
    Operation(
        name="quarantine_confirm", path="/v1/quarantines/{case_id}/confirmation", permission="quarantine.manage",
        method="POST", title="Confirm a case's plan",
        description="A person confirms the exact scope that was read, at first and again whenever the scope has "
                    "changed. Until then nothing in it can be handed off.",
        call=lambda service, ctx, **a: service.workspace.quarantines.confirm(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("expected_scope_revision", "The scope revision that was read.", type="integer", required=True,
                  minimum=1),
        )),
    Operation(
        name="quarantine_task", path="/v1/quarantines/{case_id}/tasks", permission="quarantine.manage",
        method="POST", title="Record a hand-off for one check",
        description="Record that the change for one check was handed to its named administrator, or what came "
                    "back: acknowledged, or no response. Nothing is sent by DeputyGuard and nothing is verified by "
                    "this: only a reading from the check's own system does that. After no response, the current "
                    "state is read before anything is asked for again.",
        call=lambda service, ctx, **a: service.workspace.quarantines.task(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("control", "The check's reference, such as C3.", required=True, max_length=160),
            Param("operation_key", "Your own identifier for this hand-off, so a repeat is the same hand-off.",
                  required=True, max_length=64),
            Param("state", "requested (the default), acknowledged or no_response.", max_length=20),
        )),
    Operation(
        name="quarantine_readings", path="/v1/quarantines/{case_id}/readings", permission="quarantine.manage",
        method="POST", title="Import readings for a case",
        description="Import what the governing systems reported: one row per reading, each naming its source, when "
                    "it occurred and how far the report reaches. A reading counts for a check only when its source "
                    "is the system named for that check. Rows are weighed by the rules; none is taken on trust.",
        call=lambda service, ctx, **a: service.workspace.quarantines.readings(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("collected_at", "ISO 8601 timestamp with timezone: when these readings were taken. Not later than "
                                  "now.", required=True, max_length=40),
            Param("rows", "Readings, each {control, source, kind, result, occurred_at, covers_through, until, "
                          "attributed, item}.", type="list", required=True, maximum=500),
        )),
    Operation(
        name="quarantine_recheck", path="/v1/quarantines/{case_id}/rechecks", permission="quarantine.manage",
        method="POST", mcp_feature="case_tools", title="Ask for fresh readings",
        description="Record a request for fresh read-only readings of the checks named, or of every check that is "
                    "open. It lists who to ask for what. Nothing is collected by asking.",
        call=lambda service, ctx, **a: service.workspace.quarantines.recheck(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("controls", "Check references. Default: every check without a current reading.", type="strings",
                  maximum=60),
        )),
    Operation(
        name="quarantine_outcome", path="/v1/quarantines/{case_id}/outcomes", permission="quarantine.manage",
        method="POST", title="Record what happened to work in flight",
        description="For one item that was in flight when the asset stopped: completed and reconciled, cancelled, "
                    "held for review or handed to a substitute. Nothing is retried by recording it.",
        call=lambda service, ctx, **a: service.workspace.quarantines.outcome(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("item", "The item's identifier, as the reading named it.", required=True, max_length=160),
            Param("outcome", "completed_reconciled, canceled, held_for_review or handed_to_substitute.",
                  required=True, max_length=30),
        )),
    Operation(
        name="quarantine_match", path="/v1/quarantines/{case_id}/matches", permission="quarantine.manage",
        method="POST", title="Say whether a possible copy is the same workload",
        description="A name or a shared account is a lead, not a match. A person says whether a possible copy is "
                    "related. A related copy joins the scope, which then has to be confirmed again.",
        call=lambda service, ctx, **a: service.workspace.quarantines.match(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("match_id", "The possible copy's identifier.", required=True, max_length=64),
            Param("decision", "related or not_related.", required=True, max_length=20),
        )),
    Operation(
        name="quarantine_extend", path="/v1/quarantines/{case_id}/extension", permission="quarantine.manage",
        method="POST", title="Extend a case's review date",
        description="A reason, a later review date and the person accountable until then. Fresh readings are asked "
                    "for. Nothing is released or restored.",
        call=lambda service, ctx, **a: service.workspace.quarantines.extend(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("expected_revision", "The revision that was read.", type="integer", required=True, minimum=0),
            Param("reason", "Why more time is needed.", required=True, max_length=400),
            Param("review_on", "YYYY-MM-DD, after today and within a year.", required=True, max_length=10),
            Param("accountable_id", "Who is accountable until then, from owners_list.", required=True, max_length=64),
        )),
    Operation(
        name="quarantine_release_draft", path="/v1/quarantines/{case_id}/release-plans",
        permission="quarantine.manage", feature="guided_release", mcp_feature="case_tools", method="POST",
        title="Draft a release plan",
        description="A proposed return to service: how the original issue was resolved, the owner who accepts it, "
                    "and the order in which controls would come back, with schedules last. Every item in flight "
                    "must have an outcome and nothing is replayed unless named. A draft lifts nothing; someone who "
                    "did not draft it has to approve it.",
        call=lambda service, ctx, **a: service.workspace.quarantines.release_draft(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("resolution", "How the reason for quarantine was resolved, in a sentence or two.", required=True,
                  max_length=600),
            Param("owner_id", "The owner who accepts responsibility, from owners_list.", required=True,
                  max_length=64),
            Param("replay", "Items held for review that should run again. Default: none.", type="strings",
                  maximum=50),
        )),
    Operation(
        name="quarantine_release_decide", path="/v1/quarantines/{case_id}/release-plans/decision",
        permission="quarantine.review", feature="guided_release", method="POST", title="Review a release plan",
        description="An approver approves or rejects a release plan. The person who drafted it can never decide "
                    "it. An approval lists the steps for each administrator; the case counts as released only when "
                    "readings taken afterwards show every check passed.",
        call=lambda service, ctx, **a: service.workspace.quarantines.release_decide(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("expected_revision", "The revision that was read.", type="integer", required=True, minimum=0),
            Param("decision", "approve or reject.", required=True, max_length=20),
            Param("note", "Why. Required to reject.", max_length=300),
        )),
    Operation(
        name="quarantine_close", path="/v1/quarantines/{case_id}/closure", permission="quarantine.manage",
        method="POST", title="Close a case",
        description="Stop tracking a case, with a note and the person who looks after any control that stays in "
                    "place. Closing releases, restores and removes nothing.",
        call=lambda service, ctx, **a: service.workspace.quarantines.close(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("expected_revision", "The revision that was read.", type="integer", required=True, minimum=0),
            Param("note", "Why it is being closed.", required=True, max_length=300),
            Param("handover_id", "Who looks after what stays in place, from owners_list.", required=True,
                  max_length=64),
        )),
    Operation(
        name="quarantine_disposition_preview", path="/v1/quarantines/{case_id}/disposition",
        permission="inventory.read", mcp_feature="case_tools", title="Show what remains after quarantine",
        description="What is known to remain (holds, recoverable copies) and why nothing can be disposed of from "
                    "here. A read: it starts nothing, on any plan.",
        call=lambda service, ctx, **a: service.workspace.quarantines.disposition(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
        )),
    Operation(
        name="retirement_preview", path="/v1/assets/{asset_id}/retirement-preview", permission="inventory.read",
        mcp_feature="case_tools", title="Preview a retirement",
        description="What retiring one asset would end for good, what it leaves behind, which other services are "
                    "affected and what cannot be shown yet, with the system that would have to confirm each check "
                    "and the digest of that plan. A preview: it records nothing and changes nothing.",
        call=lambda service, ctx, **a: service.workspace.retirements.preview(ctx, **a),
        params=(
            Param("asset_id", "Asset identifier from agents_list.", required=True, in_path=True, max_length=64),
        )),
    Operation(
        name="retirements_list", path="/v1/retirements", permission="inventory.read",
        title="List retirement cases",
        description="Every retirement case of this workspace, newest first, with its decision. A simulation: "
                    "DeputyGuard retires nothing itself.",
        call=lambda service, ctx, **a: service.workspace.retirements.cases_list(ctx, **a)),
    Operation(
        name="retirement_request", path="/v1/retirements", permission="retirement.manage", method="POST",
        title="Draft a retirement case",
        description="Record a draft case for one asset with its reason and the plan as the sources show it now. A "
                    "draft hands nothing off: someone who did not draft it approves the exact plan first. The same "
                    "operation_key with the same body returns the original draft. Never include a credential.",
        call=lambda service, ctx, **a: service.workspace.retirements.request(ctx, **a),
        params=(
            Param("operation_key", "Your own identifier for this draft, so a retry does not create a second one.",
                  required=True, max_length=64),
            Param("asset_id", "Asset identifier from agents_list.", required=True, max_length=64),
            Param("reason", "Why it is being retired, in a sentence or two.", required=True, max_length=400),
            Param("decision_owner_id", "Who decides for this case, from owners_list. Default: its accountable owner.",
                  max_length=64),
        )),
    Operation(
        name="case_status", path="/v1/retirements/{case_id}", permission="inventory.read",
        mcp_feature="case_tools", title="Open a retirement case",
        description="One retirement case: the decision as computed from its evidence; execution, access, data and "
                    "coverage as four separate verdicts; each check with the receipt that confirms it or the reason "
                    "it is open; the plan, its digest and its approval; holds and what remains with who holds it; "
                    "other services affected; and every receipt with what it proves and what it does not.",
        call=lambda service, ctx, **a: service.workspace.retirements.status(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
        )),
    Operation(
        name="retirement_revise", path="/v1/retirements/{case_id}/revision", permission="retirement.manage",
        method="POST", title="Revise a case's plan",
        description="Take the plan to what the sources show now, or name someone on the roster who decides. An "
                    "approval of the earlier plan stops counting.",
        call=lambda service, ctx, **a: service.workspace.retirements.revise(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("expected_digest", "The current digest that was read.", required=True, max_length=80),
            Param("decision_owner_id", "Who decides for this case from now on, from owners_list.", max_length=64),
        )),
    Operation(
        name="retirement_decide", path="/v1/retirements/{case_id}/approval", permission="retirement.review",
        method="POST", title="Review a retirement plan",
        description="An approver approves or rejects the exact plan that was read, by its digest. The person who "
                    "drafted the case can never decide it. An approval lapses, and stops counting when the plan or "
                    "what the sources show changes.",
        call=lambda service, ctx, **a: service.workspace.retirements.decide(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("expected_digest", "The plan digest that was read.", required=True, max_length=80),
            Param("decision", "approve or reject.", required=True, max_length=20),
            Param("note", "Why. Required to reject.", max_length=300),
        )),
    Operation(
        name="retirement_task", path="/v1/retirements/{case_id}/tasks", permission="retirement.manage",
        method="POST", title="Record a hand-off for one check",
        description="Record that the change for one check was handed to its named administrator, or what came "
                    "back: acknowledged, or no response. Nothing is sent by DeputyGuard and nothing is verified by "
                    "this. It needs a current approval of the plan, and is refused for anything under a hold. After "
                    "no response, the current state is read before anything is asked for again.",
        call=lambda service, ctx, **a: service.workspace.retirements.task(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("control", "The check's reference, such as R3.", required=True, max_length=160),
            Param("operation_key", "Your own identifier for this hand-off, so a repeat is the same hand-off.",
                  required=True, max_length=64),
            Param("state", "requested (the default), acknowledged or no_response.", max_length=20),
        )),
    Operation(
        name="retirement_readings", path="/v1/retirements/{case_id}/readings", permission="retirement.manage",
        method="POST", title="Import receipts for a case",
        description="Import what the governing systems reported, one row per receipt: a state, a complete or partial "
                    "inventory of entries, a hold or its release, something that remains with its custodian, "
                    "activity, a restored copy, or a declaration of something the asset leaves behind. A receipt "
                    "counts for a check only from the system named for it; an attestation says who attests and "
                    "what it excludes. Rows are weighed by the rules; none is taken on trust.",
        call=lambda service, ctx, **a: service.workspace.retirements.readings(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("collected_at", "ISO 8601 timestamp with timezone: when these receipts were taken. Not later than "
                                  "now.", required=True, max_length=40),
            Param("rows", "Receipts, each {control, source, kind, result, occurred_at, ...}.", type="list",
                  required=True, maximum=500),
        )),
    Operation(
        name="retirement_sign", path="/v1/retirements/{case_id}/closure", permission="retirement.review",
        method="POST", title="Sign off a retirement",
        description="An independent sign-off of a retirement that is verified within its checked scope with "
                    "nothing left outstanding. Never the drafter's. It removes nothing and is not a certificate.",
        call=lambda service, ctx, **a: service.workspace.retirements.sign(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("expected_revision", "The revision that was read.", type="integer", required=True, minimum=0),
            Param("note", "What was checked before signing.", required=True, max_length=300),
        )),
    Operation(
        name="retirement_cancel", path="/v1/retirements/{case_id}/cancellation", permission="retirement.manage",
        method="POST", title="Cancel a retirement case",
        description="Stop a case before anything was handed off. Once a change has been handed off this is "
                    "refused: nothing that was removed is put back automatically.",
        call=lambda service, ctx, **a: service.workspace.retirements.cancel(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("expected_revision", "The revision that was read.", type="integer", required=True, minimum=0),
            Param("note", "Why it is being cancelled.", required=True, max_length=300),
        )),
    Operation(
        name="destruction_preview", path="/v1/assets/{asset_id}/destruction-preview", permission="inventory.read",
        mcp_feature="destroy", title="Preview a destruction",
        description="Four lists for one asset: what would be destroyed, what would be revoked or detached, what is "
                    "preserved, and what cannot be verified, with the system that would have to report each target "
                    "gone, the retirement case it is planned from, the checkpoint and what stands in the way of a "
                    "draft. A preview on every plan: it records nothing and changes nothing.",
        call=lambda service, ctx, **a: service.workspace.destructions.preview(ctx, **a),
        params=(
            Param("asset_id", "Asset identifier from agents_list.", required=True, in_path=True, max_length=64),
        )),
    Operation(
        name="destructions_list", path="/v1/destructions", permission="inventory.read",
        title="List destruction cases",
        description="Every destruction case of this workspace, newest first, with its decision. A simulation: "
                    "DeputyGuard disposes of nothing itself.",
        call=lambda service, ctx, **a: service.workspace.destructions.cases_list(ctx, **a)),
    Operation(
        name="destruction_request", path="/v1/destructions", permission="destruction.manage", method="POST",
        feature="destroy", mcp_feature="destroy", title="Draft a destruction case",
        description="Record a draft case for one retired asset with its reason and the manifest as the retirement "
                    "case shows it now. A draft hands nothing off: someone who did not ask for it clears the exact "
                    "manifest first. It needs a verified retirement and a verified quarantine case or current "
                    "evidence; nothing is restarted to repeat a check. The same operation_key with the same body "
                    "returns the original draft. Never include a credential.",
        call=lambda service, ctx, **a: service.workspace.destructions.request(ctx, **a),
        params=(
            Param("operation_key", "Your own identifier for this draft, so a retry does not create a second one.",
                  required=True, max_length=64),
            Param("asset_id", "Asset identifier from agents_list.", required=True, max_length=64),
            Param("reason", "Why what it leaves behind is to be disposed of, in a sentence or two.", required=True,
                  max_length=400),
        )),
    Operation(
        name="destruction_status", path="/v1/destructions/{case_id}", permission="inventory.read",
        mcp_feature="destroy", title="Open a destruction case",
        description="One destruction case: the decision as computed from its receipts; the manifest row by row "
                    "with the receipt that shows each target gone or the reason it is open; the clearance; copies "
                    "that can still be recovered with their custodian and recheck date; holds; other services "
                    "affected; and every receipt with whether it counted and why not.",
        call=lambda service, ctx, **a: service.workspace.destructions.status(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
        )),
    Operation(
        name="destruction_decide", path="/v1/destructions/{case_id}/approval", permission="destruction.review",
        method="POST", feature="destroy", title="Clear or reject a destruction manifest",
        description="An approver clears or rejects the exact manifest that was read, by its digest. The person who "
                    "asked for the case can never decide it. A clearance is leave to begin, never proof that "
                    "anything was disposed of; it lapses, and stops counting when the manifest changes.",
        call=lambda service, ctx, **a: service.workspace.destructions.decide(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("expected_digest", "The manifest digest that was read.", required=True, max_length=80),
            Param("decision", "approve or reject.", required=True, max_length=20),
            Param("note", "Why. Required to reject.", max_length=300),
        )),
    Operation(
        name="destruction_task", path="/v1/destructions/{case_id}/tasks", permission="destruction.manage",
        method="POST", feature="destroy", title="Record a disposal task for one target",
        description="Record that the disposal of one target was handed to its named custodian. Nothing is sent by "
                    "DeputyGuard and nothing is disposed of by this. It needs a current clearance of the manifest "
                    "as it stands, and is refused for anything under a hold or that is kept, a retry included.",
        call=lambda service, ctx, **a: service.workspace.destructions.task(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("item", "The target's reference in the manifest, such as M3.", required=True, max_length=160),
            Param("operation_key", "Your own identifier for this task, so a repeat is the same task.",
                  required=True, max_length=64),
        )),
    Operation(
        name="destruction_receipts", path="/v1/destructions/{case_id}/receipts", permission="destruction.manage",
        method="POST", title="Import receipts for a destruction case",
        description="Import what the governing systems reported, one row per receipt: a state, a complete or "
                    "partial inventory of entries, a restored copy, or activity. A receipt counts for a target "
                    "only from the system named for it, with that system's own reference, read after the work was "
                    "cleared and brought in while current. A receipt for something outside the manifest is "
                    "refused. On every plan, so that work already handed off is reconciled.",
        call=lambda service, ctx, **a: service.workspace.destructions.receipts(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("collected_at", "ISO 8601 timestamp with timezone: when these receipts were taken. Not later than "
                                  "now.", required=True, max_length=40),
            Param("rows", "Receipts, each {item, source, kind, result, occurred_at, ref, ...}.", type="list",
                  required=True, maximum=500),
        )),
    Operation(
        name="destruction_sign", path="/v1/destructions/{case_id}/sign-off", permission="destruction.review",
        method="POST", feature="destroy", title="Sign a destruction case",
        description="An independent sign-off of a manifest whose every target has its receipt, with a current "
                    "clearance. Never the requester's. It draws a sample document scoped to that manifest and "
                    "generation; it disposes of nothing and is not a legal conclusion.",
        call=lambda service, ctx, **a: service.workspace.destructions.sign(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("expected_digest", "The manifest digest that was read.", required=True, max_length=80),
            Param("note", "What was compared before signing.", required=True, max_length=300),
        )),
    Operation(
        name="destruction_cancel", path="/v1/destructions/{case_id}/cancellation",
        permission="destruction.manage", method="POST", title="Stop a destruction case",
        description="Stop a case. Before anything was disposed of it is cancelled. Afterwards it is recorded as a "
                    "partial disposal: nothing that was disposed of is put back. Refused while a task is out with "
                    "no receipt, until its outcome is known. On every plan.",
        call=lambda service, ctx, **a: service.workspace.destructions.cancel(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
            Param("expected_revision", "The revision that was read.", type="integer", required=True, minimum=0),
            Param("note", "Why it is being stopped.", required=True, max_length=300),
        )),
    Operation(
        name="certificate_get", path="/v1/destructions/{case_id}/certificate", permission="inventory.read",
        mcp_feature="destroy", title="Read a case's sample document",
        description="The current sample document of a destruction case if an independent approver has signed this "
                    "generation, the reasons none is drawn if not, and every superseded one. A read. The document "
                    "is a sample scoped to one manifest: never an actual certificate and not a legal conclusion.",
        call=lambda service, ctx, **a: service.workspace.destructions.certificate(ctx, **a),
        params=(
            Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),
        )),
    # --- DG-07: read-only connector adapters over scripted sources. None is an MCP tool. ---
    Operation(
        name="connectors_list", path="/v1/connectors", permission="inventory.read",
        title="List the connectors and what each reads",
        description="The fixed catalog of connector adapters: what each reads and never collects, its metadata "
                    "contract, how often it should read, what it is able to do (every one reads, two can verify a "
                    "check, none restricts, pauses, releases or disposes), how to disconnect it, whether this "
                    "workspace has connected it, what its newest read did and any task that read left. Every "
                    "source is simulated on this computer. Shown on every plan.",
        call=lambda service, ctx, **a: service.workspace.connectors.catalog(ctx, **a)),
    Operation(
        name="connector_enroll", path="/v1/connectors/{key}/enrollment", permission="connectors.manage",
        method="POST", feature="connectors", title="Connect a connector",
        description="Connect one connector from the catalog to this workspace, or approve the tool listing an MCP "
                    "inventory last showed. A caller chooses a catalog key and nothing else: no server, address, "
                    "path or resource can be named. Connecting reads nothing.",
        call=lambda service, ctx, **a: service.workspace.connectors.enroll(ctx, **a),
        params=(
            Param("key", "The connector's key in the catalog.", required=True, in_path=True, max_length=40),
            Param("approve_schema", "For an MCP inventory whose tool listing changed: the digest it last showed.",
                  max_length=80),
        )),
    Operation(
        name="connector_collect", path="/v1/connectors/{key}/collections", permission="connectors.manage",
        method="POST", feature="connectors", title="Ask a connector to read its source",
        description="Read a connected connector's source from the first page. An inventory connector imports what "
                    "its contract names through the ordinary import path. A read that does not reach the end is "
                    "recorded as incomplete and shows nothing as gone. A caller supplies nothing to the read.",
        call=lambda service, ctx, **a: service.workspace.connectors.collect(ctx, **a),
        params=(Param("key", "The connector's key in the catalog.", required=True, in_path=True, max_length=40),)),
    Operation(
        name="connector_disconnect", path="/v1/connectors/{key}/disconnection", permission="connectors.manage",
        method="POST", title="Disconnect a connector",
        description="Stop reading from a connector. What it read stays, with its own dates, and is stale from then "
                    "on. Nothing is treated as deleted and no case is released. Available on every plan.",
        call=lambda service, ctx, **a: service.workspace.connectors.disconnect(ctx, **a),
        params=(Param("key", "The connector's key in the catalog.", required=True, in_path=True, max_length=40),)),
    Operation(
        name="quarantine_collect", path="/v1/quarantines/{case_id}/collection", permission="quarantine.manage",
        method="POST", feature="connectors", title="Collect readings for a quarantine case",
        description="Ask each connected adapter that can verify for the checks of this case its own system governs, "
                    "and weigh what it reports by the case's ordinary rules. A scheduler reports what starts the "
                    "asset; an access authority reports its access, independently of whoever made the change. An "
                    "adapter reports a state, never a change. A caller supplies no row, source or time.",
        call=lambda service, ctx, **a: service.workspace.connectors.collect_for(
            ctx, service.workspace.quarantines, a["case_id"], "quarantine.manage"),
        params=(Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),)),
    Operation(
        name="retirement_collect", path="/v1/retirements/{case_id}/collection", permission="retirement.manage",
        method="POST", feature="connectors", title="Collect receipts for a retirement case",
        description="Ask each connected adapter that can verify for the checks of this case its own system governs, "
                    "and weigh what it reports by the case's ordinary rules. An adapter reports a state, never a "
                    "change. A caller supplies no row, source or time.",
        call=lambda service, ctx, **a: service.workspace.connectors.collect_for(
            ctx, service.workspace.retirements, a["case_id"], "retirement.manage"),
        params=(Param("case_id", "Case identifier.", required=True, in_path=True, max_length=64),)),
    Operation(
        name="workload_telemetry", path="/v1/telemetry/workload", permission="connectors.manage",
        title="Show connector workload in units of work",
        description="How much work each connector did: runs, requests, pages, items and bytes read. Counts kept "
                    "apart for internal analysis. Nothing is billed and no rate is held.",
        call=lambda service, ctx, **a: service.workspace.connectors.workload(ctx, **a)),
    Operation(
        name="ai_signals", path="/v1/ai-use/signals", permission="inventory.read",
        title="Show AI-use signals by what each one shows",
        description="Signals from the endpoint signal export, by product or workload: installed, configured, "
                    "started, attempted and completed kept apart, completed responses counted once per logical "
                    "call, and separate counts of what reported. A device that sent nothing is unknown.",
        call=lambda service, ctx, **a: service.workspace.connectors.signals(ctx, **a)),
    Operation(
        name="pilot_checklist", path="/v1/pilot-checklist", permission="inventory.read",
        title="Show the pilot preparation checklist",
        description="Facts about the fixtures in this workspace: connectors connected, complete reads, open source "
                    "tasks, whether a scheduler and an access authority have both reported on a case, and whether "
                    "an independent approver exists. Not a readiness decision. No named customer integration is "
                    "enabled.",
        call=lambda service, ctx, **a: service.workspace.connectors.checklist(ctx, **a)),
    Operation(
        name="source_coverage", path="/v1/sources/coverage", permission="inventory.read",
        title="Show what each source covers",
        description="Every source of this workspace: what it is permitted to assert, whether it is current, how far "
                    "its last complete collection reaches, what its last attempt did, and anything it listed that "
                    "could not be joined by an identifier. For an MCP source: the server's own account of itself and "
                    "how many tools it advertises. A listed tool is not an agent. Shown on every plan.",
        call=lambda service, ctx, **a: service.workspace.compliance.source_coverage(ctx, **a)),
    Operation(
        name="ai_use_list", path="/v1/ai-use", permission="inventory.read",
        title="Show AI use in scripts and jobs",
        description="Registered workloads by the strongest sign seen: could call a model, was seen calling one, or "
                    "is a documented agent seen doing both that and looping over tools. Each with when it was last "
                    "seen and the accountable team. No script, prompt or response is held. What is outside coverage "
                    "is listed as unknown.",
        call=lambda service, ctx, **a: service.workspace.compliance.ai_use_list(ctx, **a)),
    Operation(
        name="disposition_constraints", path="/v1/assets/{asset_id}/constraints", permission="inventory.read",
        title="Show what restricts disposal of a system",
        description="Whether anything of this asset's is blocked from disposal, in neutral words: that preservation "
                    "is required, with a routing reference, and any copy that can still be recovered. Never a "
                    "matter's title, contents or count. Taking the asset out of service is not affected. Shown on "
                    "every plan.",
        call=lambda service, ctx, **a: service.workspace.preservation.constraints(ctx, **a),
        params=(
            Param("asset_id", "Asset identifier from agents_list.", required=True, in_path=True, max_length=64),
        )),
    Operation(
        name="exams_list", path="/v1/exams", permission="compliance.read", feature="compliance",
        title="List examinations",
        description="The examinations and reviews recorded in this workspace, with the period each covers and how "
                    "many decisions were sampled.",
        call=lambda service, ctx, **a: service.workspace.compliance.exams_list(ctx, **a)),
    Operation(
        name="audit_population", path="/v1/exams/{exam_id}/population", permission="compliance.read",
        feature="compliance", title="Show the review population",
        description="Every distinct system the connected sources list, by lifecycle, with which source lists each, "
                    "where two sources listed the same one, and what the main register does not list today. "
                    "Deployments are counted separately. It is a count of what sources show, never called complete "
                    "while one is missing or out of date.",
        call=lambda service, ctx, **a: service.workspace.compliance.audit_population(ctx, **a),
        params=(
            Param("exam_id", "Examination identifier from exams_list.", required=True, in_path=True, max_length=64),
        )),
    Operation(
        name="evidence_gaps", path="/v1/exams/{exam_id}/gaps", permission="compliance.read", feature="compliance",
        title="Show which sampled decisions lack evidence",
        description="For an examination's sample: how many decisions have every reference that was asked for, and "
                    "what each of the others is missing, with evidence references the caller may open. Not a rate, "
                    "a score or a finding about compliance: relay the counts as given, and leave the conclusion to "
                    "a named person.",
        call=lambda service, ctx, **a: service.workspace.compliance.evidence_gaps(ctx, **a),
        params=(
            Param("exam_id", "Examination identifier from exams_list.", required=True, in_path=True, max_length=64),
        )),
    Operation(
        name="decision_trace", path="/v1/decisions/{decision_id}/trace", permission="compliance.read",
        feature="compliance", title="Trace one decision",
        description="The chain behind one decision as references: the deployment that issued it, as it was then, "
                    "the model revision, any outside score's revision, the review, the recorded reason and the "
                    "notice. A link that is not on record is reported as missing and the decision as one that "
                    "cannot be reconstructed. The reason's words are not held and are never composed.",
        call=lambda service, ctx, **a: service.workspace.compliance.decision_trace(ctx, **a),
        params=(
            Param("decision_id", "Decision identifier from evidence_gaps.", required=True, in_path=True,
                  max_length=64),
        )),
    Operation(
        name="matters_list", path="/v1/matters", permission="matters.read",
        title="List legal matters",
        description="For counsel only: each matter with its title, what it holds, and what each custodian's system "
                    "reported. Everyone else is told only that preservation is required. Not offered to an "
                    "assistant. Shown on every plan: a restriction is never stranded by a plan.",
        call=lambda service, ctx, **a: service.workspace.preservation.matters_list(ctx, **a)),
    Operation(
        name="matter_get", path="/v1/matters/{matter_id}", permission="matters.read",
        title="Show a legal matter",
        description="For counsel only: one matter, its holds, the state of each custodian and its history.",
        call=lambda service, ctx, **a: service.workspace.preservation.matter_get(ctx, **a),
        params=(Param("matter_id", "Matter identifier.", required=True, in_path=True, max_length=64),)),
    Operation(
        name="matter_open", path="/v1/matters", permission="matters.manage", method="POST",
        title="Open a legal matter",
        description="Counsel records a matter. Its title is shown to counsel and to nobody else, in no list, "
                    "count, search, notification or report.",
        call=lambda service, ctx, **a: service.workspace.preservation.matter_open(ctx, **a),
        params=(Param("title", "The matter's title. Counsel's eyes only.", required=True, max_length=160),)),
    Operation(
        name="hold_place", path="/v1/matters/{matter_id}/holds", permission="matters.manage", method="POST",
        title="Place a hold on a system's records",
        description="Counsel places a hold under a matter. From then on nothing of that asset's is handed off for "
                    "disposal in this workspace, a retry included, on every plan. Stopping the asset and removing "
                    "its access are not affected. Each custodian starts as requested: nothing is preserved "
                    "anywhere by this, and nothing is asked of anyone outside this console.",
        call=lambda service, ctx, **a: service.workspace.preservation.hold_place(ctx, **a),
        params=(
            Param("matter_id", "Matter identifier.", required=True, in_path=True, max_length=64),
            Param("asset_id", "Asset identifier from agents_list.", required=True, max_length=64),
            Param("items", "What is held, in a few words each.", type="strings", required=True, maximum=8),
            Param("custodians", "Who holds it, each {source, custodian}.", type="list", required=True, maximum=12),
            Param("basis", "A neutral note for counsel's own record.", max_length=200),
        )),
    Operation(
        name="hold_acknowledge", path="/v1/matters/{matter_id}/acknowledgements", permission="matters.manage",
        method="POST", title="Record a custodian's acknowledgement",
        description="Record that a custodian said they received the hold. It is their word, recorded as that. Only "
                    "a reading from the custodian's own system confirms a hold.",
        call=lambda service, ctx, **a: service.workspace.preservation.hold_acknowledge(ctx, **a),
        params=(
            Param("matter_id", "Matter identifier.", required=True, in_path=True, max_length=64),
            Param("hold_id", "Hold identifier.", required=True, max_length=64),
            Param("source", "The custodian's system, as named on the hold.", required=True, max_length=80),
            Param("by", "Who acknowledged it.", required=True, max_length=80),
            Param("note", "How it was acknowledged.", max_length=200),
        )),
    Operation(
        name="hold_readings", path="/v1/matters/{matter_id}/readings", permission="matters.manage", method="POST",
        title="Import what custodians' systems reported",
        description="Import readings of a hold, one row per system: held, not_held or unreachable. A row counts "
                    "only when it comes from the system named for that custodian. Anything else is rejected and "
                    "listed with the reason.",
        call=lambda service, ctx, **a: service.workspace.preservation.hold_readings(ctx, **a),
        params=(
            Param("matter_id", "Matter identifier.", required=True, in_path=True, max_length=64),
            Param("collected_at", "ISO 8601 timestamp with timezone: when these readings were taken. Not later "
                                  "than now.", required=True, max_length=40),
            Param("rows", "Readings, each {hold, source, result, occurred_at, reported_by?}.", type="list",
                  required=True, maximum=100),
        )),
    Operation(
        name="hold_release", path="/v1/matters/{matter_id}/release", permission="matters.manage", method="POST",
        title="Release a hold",
        description="Counsel releases one hold. It disposes of nothing and approves nothing: an asset under "
                    "another hold stays restricted, and any disposal still needs its own decision.",
        call=lambda service, ctx, **a: service.workspace.preservation.hold_release(ctx, **a),
        params=(
            Param("matter_id", "Matter identifier.", required=True, in_path=True, max_length=64),
            Param("hold_id", "Hold identifier.", required=True, max_length=64),
            Param("expected_revision", "The matter revision that was read.", type="integer", required=True,
                  minimum=0),
            Param("reason", "Why it is released, for counsel's record.", required=True, max_length=300),
        )),
    Operation(
        name="routes_get", path="/v1/notifications/routes", permission="inventory.read",
        title="Show notification routes",
        description="Where this workspace asks for attention outside the console: a primary and a backup route, "
                    "each bound to a workspace or tenant identifier and a conversation identifier, with its last "
                    "test. Simulated: DeputyGuard sends nothing. The in-app queue is on every plan.",
        call=lambda service, ctx, **a: service.workspace.notify.routes_get(ctx, **a)),
    Operation(
        name="routes_save", path="/v1/notifications/routes", permission="routes.manage", method="POST",
        feature="routes", title="Save notification routes",
        description="Choose a primary and an optional backup route by identifier, never by display name. A saved "
                    "route is not used until a test to it is accepted.",
        call=lambda service, ctx, **a: service.workspace.notify.routes_save(ctx, **a),
        params=(
            Param("expected_revision", "The revision that was read.", type="integer", required=True, minimum=0),
            Param("primary_service", "slack, teams or email.", max_length=12),
            Param("primary_workspace_ref", "The chat workspace or tenant identifier.", max_length=80),
            Param("primary_conversation_ref", "The conversation identifier, or a test mailbox.", max_length=120),
            Param("fallback_service", "slack, teams or email.", max_length=12),
            Param("fallback_workspace_ref", "The chat workspace or tenant identifier.", max_length=80),
            Param("fallback_conversation_ref", "The conversation identifier, or a test mailbox.", max_length=120),
        )),
    Operation(
        name="route_test", path="/v1/notifications/routes/test", permission="routes.manage", method="POST",
        feature="routes", title="Test a notification route",
        description="Deliver a fixed line with nothing sensitive in it to one route's simulated destination, and "
                    "record whether it was accepted. Nothing leaves DeputyGuard.",
        call=lambda service, ctx, **a: service.workspace.notify.route_test(ctx, **a),
        params=(Param("route", "primary or fallback.", required=True, max_length=12),)),
    Operation(
        name="deliveries_list", path="/v1/notifications/deliveries", permission="inventory.read",
        title="Show what was raised and whether a route took it",
        description="Each notice this caller's role may see, with every delivery attempt: queued, accepted by the "
                    "provider, failed and why, acknowledged by a person. Accepted is not acknowledged, and "
                    "acknowledged is not done. A notice to staff is not evidence that anyone outside was told.",
        call=lambda service, ctx, **a: service.workspace.notify.deliveries_list(ctx, **a)),
    Operation(
        name="deliveries_dispatch", path="/v1/notifications/dispatch", permission="routes.manage", method="POST",
        title="Deliver what is due",
        description="Work out what needs attention now and try each undelivered notice on the tested routes: the "
                    "backup when the primary fails, a bounded number of times, and never twice once accepted.",
        call=lambda service, ctx, **a: service.workspace.notify.deliveries_dispatch(ctx, **a)),
    Operation(
        name="my_attention", path="/v1/me/attention", permission="inventory.read",
        title="Show what is waiting for my role",
        description="What needs this caller's attention, by role, in neutral words, with where to open it in the "
                    "console and whether a route delivered it. Kept in the console on every plan, whatever happens "
                    "to an outside route. Never a matter's title, a record or a credential.",
        call=lambda service, ctx, **a: service.workspace.notify.my_attention(ctx, **a)),
    Operation(
        name="attention_acknowledge", path="/v1/me/attention/{notice_id}/acknowledge",
        permission="attention.acknowledge", method="POST", title="Acknowledge a notice",
        description="Say that you have seen a notice addressed to your role. It completes nothing, resolves "
                    "nothing and lifts nothing.",
        call=lambda service, ctx, **a: service.workspace.notify.attention_acknowledge(ctx, **a),
        params=(Param("notice_id", "Notice identifier.", required=True, in_path=True, max_length=64),)),
    Operation(
        name="exam_open", path="/v1/exams", permission="compliance.manage", method="POST", feature="compliance",
        title="Open an examination",
        description="Record an examination or review and the period it covers. It selects nothing: freeze a sample "
                    "next.",
        call=lambda service, ctx, **a: service.workspace.examinations.exam_open(ctx, **a),
        params=(
            Param("ref", "A short reference, such as EX-21.", required=True, max_length=24),
            Param("title", "What is being reviewed.", required=True, max_length=160),
            Param("period_start", "First day of the period (YYYY-MM-DD).", required=True, max_length=10),
            Param("period_end", "Last day of the period (YYYY-MM-DD).", required=True, max_length=10),
        )),
    Operation(
        name="sample_freeze", path="/v1/exams/{exam_id}/samples", permission="audit.sample", method="POST",
        feature="compliance", title="Freeze a sample",
        description="Freeze the decisions in scope and choose from them, at random from a seed or by judgment with "
                    "a rationale. The population, filter, method, exclusions, evidence versions and time are kept, "
                    "so the same draw can be made again and a later arrival is reported apart.",
        call=lambda service, ctx, **a: service.workspace.examinations.sample_freeze(ctx, **a),
        params=(
            Param("exam_id", "Examination identifier from exams_list.", required=True, in_path=True, max_length=64),
            Param("method", "random or judgment.", required=True, max_length=12),
            Param("size", "How many to draw, for a random sample.", type="integer", minimum=1, maximum=200),
            Param("seed", "The seed of a random sample.", max_length=64),
            Param("rationale", "Why these were chosen, for a judgment sample.", max_length=300),
            Param("selected", "The decision references chosen by judgment.", type="strings", maximum=200),
            Param("outcomes", "Keep only decisions with these outcomes.", type="strings", maximum=5),
            Param("system", "Keep only decisions issued by the system with this key.", max_length=64),
            Param("exclusions", "Decisions left out, each {ref, reason}.", type="list", maximum=50),
        )),
    Operation(
        name="sample_get", path="/v1/samples/{sample_id}", permission="compliance.read", feature="compliance",
        title="Show a frozen sample",
        description="A frozen sample: its population, how it was chosen, what was excluded, the same draw made "
                    "again, and whatever arrived or changed since, kept apart.",
        call=lambda service, ctx, **a: service.workspace.examinations.sample_get(ctx, **a),
        params=(Param("sample_id", "Sample identifier.", required=True, in_path=True, max_length=64),)),
    Operation(
        name="exceptions_list", path="/v1/exceptions", permission="compliance.read", feature="compliance",
        title="List exception cases",
        description="One case per evidence gap: who it is assigned to, what protects the business meanwhile, when "
                    "it is due and whether the risk was accepted until a date. An accepted risk is a decision, "
                    "never a passed test.",
        call=lambda service, ctx, **a: service.workspace.examinations.exceptions_list(ctx, **a)),
    Operation(
        name="exception_get", path="/v1/exceptions/{exception_id}", permission="compliance.read",
        feature="compliance", title="Show an exception case",
        description="One exception case, with its history and whether the missing evidence is on record now.",
        call=lambda service, ctx, **a: service.workspace.examinations.exception_get(ctx, **a),
        params=(Param("exception_id", "Exception case identifier.", required=True, in_path=True, max_length=64),)),
    Operation(
        name="exception_open", path="/v1/exceptions", permission="compliance.manage", method="POST",
        feature="compliance", title="Assign an evidence gap",
        description="Assign one gap in one decision to one person, with what protects the business meanwhile and a "
                    "due date. Asking again for the same gap returns the case that exists.",
        call=lambda service, ctx, **a: service.workspace.examinations.exception_open(ctx, **a),
        params=(
            Param("exam_id", "Examination identifier.", required=True, max_length=64),
            Param("decision_id", "Decision identifier from evidence_gaps.", required=True, max_length=64),
            Param("gap", "What is missing, as evidence_gaps names it.", required=True, max_length=40),
            Param("owner_id", "The person it is assigned to, from owners_list.", required=True, max_length=64),
            Param("interim_protection", "What protects the business until it is fixed.", required=True,
                  max_length=300),
            Param("due", "When it is due (YYYY-MM-DD).", required=True, max_length=10),
        )),
    Operation(
        name="exception_accept", path="/v1/exceptions/{exception_id}/decision", permission="desk.record",
        method="POST", feature="compliance", title="Accept a risk until a date, or refuse it",
        description="Record that the risk owner accepts the risk of a gap until a date, or refuses it. It supplies no "
                    "evidence: the gap is still counted as a gap, and the case reopens when the date passes. The "
                    "person who opened the case does not decide it. Where nobody holds the risk owner role, a "
                    "compliance officer records who decided.",
        call=lambda service, ctx, **a: service.workspace.examinations.exception_accept(ctx, **a),
        params=(
            Param("exception_id", "Exception case identifier.", required=True, in_path=True, max_length=64),
            Param("expected_revision", "The revision that was read.", type="integer", required=True, minimum=0),
            Param("outcome", "risk_accepted or risk_refused.", required=True, max_length=20),
            Param("until", "The date the acceptance ends (YYYY-MM-DD). Not for a refusal.", max_length=10),
            Param("note", "Who decided and why.", required=True, max_length=300),
            Param("retest_due", "When someone independent retests what the acceptance stands on (YYYY-MM-DD). The "
                                "day it ends, when left out.", max_length=10),
        )),
    Operation(
        name="exception_close", path="/v1/exceptions/{exception_id}/closure", permission="compliance.manage",
        method="POST", feature="compliance", title="Close an exception case",
        description="Close a case whose missing evidence is now on record. Refused while the record still lacks "
                    "it, whatever anyone says.",
        call=lambda service, ctx, **a: service.workspace.examinations.exception_close(ctx, **a),
        params=(
            Param("exception_id", "Exception case identifier.", required=True, in_path=True, max_length=64),
            Param("expected_revision", "The revision that was read.", type="integer", required=True, minimum=0),
            Param("note", "What was checked.", required=True, max_length=300),
        )),
    Operation(
        name="evidence_requests_list", path="/v1/exams/{exam_id}/requests", permission="compliance.read",
        feature="compliance", title="Show the document request list",
        description="Each requested item of an examination: scope, responsible person, due date, status, approved "
                    "redaction and delivery record, with every production and what it left out.",
        call=lambda service, ctx, **a: service.workspace.examinations.evidence_requests_list(ctx, **a),
        params=(
            Param("exam_id", "Examination identifier from exams_list.", required=True, in_path=True, max_length=64),
        )),
    Operation(
        name="evidence_request_draft", path="/v1/evidence-requests/drafts", permission="compliance.manage",
        method="POST", feature="compliance", title="Draft a document request",
        description="Draft one item for an examination's document request list: a scope, a responsible person and "
                    "a due date. It is a draft. Nothing is asked of anyone, approved or produced until a person "
                    "does that in the console.",
        call=lambda service, ctx, **a: service.workspace.examinations.evidence_request_draft(ctx, **a),
        params=(
            Param("exam_id", "Examination identifier from exams_list.", required=True, max_length=64),
            Param("scope", "What is asked for, in one line.", required=True, max_length=200),
            Param("assignee_id", "The responsible person, from owners_list.", required=True, max_length=64),
            Param("due", "When it is due (YYYY-MM-DD).", required=True, max_length=10),
            Param("operation_key", "Your own identifier for this draft, so a repeat is the same draft.",
                  required=True, max_length=64),
        )),
    Operation(
        name="evidence_request_status", path="/v1/evidence-requests/{request_id}/status",
        permission="compliance.manage", method="POST", feature="compliance", title="Move a document request on",
        description="Confirm a draft as requested, record where a received document is kept, approve it with its "
                    "redaction, or withdraw it. An item is produced only by recording a production.",
        call=lambda service, ctx, **a: service.workspace.examinations.evidence_request_status(ctx, **a),
        params=(
            Param("request_id", "Request identifier.", required=True, in_path=True, max_length=64),
            Param("expected_revision", "The revision that was read.", type="integer", required=True, minimum=0),
            Param("status", "requested, received, approved or withdrawn.", required=True, max_length=12),
            Param("reference", "Where the received document is kept. Never its content.", max_length=200),
            Param("redaction", "none, identifiers_removed or privileged_withheld.", max_length=24),
        )),
    Operation(
        name="production_record", path="/v1/exams/{exam_id}/productions", permission="compliance.manage",
        method="POST", feature="compliance", title="Record a production",
        description="Record that the approved items were handed over, to whom. Items still outstanding are listed "
                    "as missing in the same record, so a partial production says it is partial. Nothing is sent "
                    "by DeputyGuard.",
        call=lambda service, ctx, **a: service.workspace.examinations.production_record(ctx, **a),
        params=(
            Param("exam_id", "Examination identifier from exams_list.", required=True, in_path=True, max_length=64),
            Param("recipient", "Who it was handed to.", required=True, max_length=120),
            Param("note", "A note for the record.", max_length=300),
        )),
    # --- DG-03C: obligations, clocks and report previews -------------------------------------------------------------
    Operation(
        name="profile_get", path="/v1/profile", permission="compliance.read", title="Show the workspace's profile",
        description="What kind of entity this workspace is, where, and in which time zone its deadlines are read. "
                    "A profile activates nothing.",
        call=lambda service, ctx, **a: service.workspace.obligations.profile_get(ctx, **a)),
    Operation(
        name="profile_save", path="/v1/profile", permission="compliance.manage", method="POST", feature="compliance",
        title="Record the workspace's profile",
        description="Record the kind of entity, its time zone, its jurisdictions and its responsible official. No "
                    "requirement follows from a profile until counsel activates a pack.",
        call=lambda service, ctx, **a: service.workspace.obligations.profile_save(ctx, **a),
        params=(
            Param("expected_revision", "The revision that was read.", type="integer", required=True, minimum=0),
            Param("entity", "insurer, adviser, provider, utility or other.", required=True, max_length=16),
            Param("zone", "A time zone name such as America/New_York.", required=True, max_length=64),
            Param("jurisdictions", "Short codes such as US-NY.", type="strings", maximum=8),
            Param("responsible_official_id", "The responsible official, from owners_list.", max_length=64),
        )),
    Operation(
        name="obligations_list", path="/v1/obligations", permission="compliance.read",
        title="List the requirements in force",
        description="The requirements a named approver activated, from synthetic example packs: what kind each is "
                    "(a rule, a rule on a condition, guidance or internal policy), its source, its owner, who it "
                    "goes to and what starts its clock, and which systems a named person brought under each pack. "
                    "Nothing is inferred from a company's name, place or size. Guidance is never a filing "
                    "requirement. Not a legal conclusion.",
        call=lambda service, ctx, **a: service.workspace.obligations.obligations_list(ctx, **a),
        params=(
            Param("asset_id", "Only what a person brought this system under. From agents_list.", max_length=64),
        )),
    Operation(
        name="pack_activate", path="/v1/obligations/packs", permission="obligations.approve", method="POST",
        feature="compliance", title="Activate a version of an example pack",
        description="Counsel activates one catalogue version of a pack for this workspace, naming a legal approver "
                    "and an owner. The earlier version is kept, retired. Nothing can edit a requirement.",
        call=lambda service, ctx, **a: service.workspace.obligations.pack_activate(ctx, **a),
        params=(
            Param("pack", "The pack, from obligations_list.", required=True, max_length=40),
            Param("version", "The catalogue version.", required=True, max_length=16),
            Param("approver_id", "The named legal approver, from owners_list.", required=True, max_length=64),
            Param("owner_id", "Who owns these requirements here, from owners_list.", required=True, max_length=64),
        )),
    Operation(
        name="applicability_classify", path="/v1/applicability", permission="applicability.decide", method="POST",
        feature="compliance", title="Decide whether a pack reaches a system",
        description="Record that a pack applies to one system, does not, or that it is not known, for a business "
                    "activity and on a stated basis. Not knowing goes to counsel. A disputed decision is settled "
                    "in the responsible official's name by someone who was not a party to it.",
        call=lambda service, ctx, **a: service.workspace.obligations.applicability_classify(ctx, **a),
        params=(
            Param("asset_id", "Asset identifier from agents_list.", required=True, max_length=64),
            Param("pack", "The pack, from obligations_list.", required=True, max_length=40),
            Param("decision", "applies, does_not_apply or unknown.", required=True, max_length=16),
            Param("activity", "The business activity, from obligations_list.", max_length=32),
            Param("basis", "The evidence or reasoning, in one line. Never a record's content.", max_length=300),
            Param("decided_for_id", "The official in whose name a dispute is settled, from owners_list.",
                  max_length=64),
        )),
    Operation(
        name="applicability_review", path="/v1/applicability/{applicability_id}/review",
        permission="applicability.review", method="POST", feature="compliance",
        title="Make the second check of somebody else's applicability decision",
        description="Agree with a decision another person recorded, or dispute it. A dispute goes to the "
                    "responsible official the profile names.",
        call=lambda service, ctx, **a: service.workspace.obligations.applicability_review(ctx, **a),
        params=(
            Param("applicability_id", "Decision identifier from obligations_list.", required=True, in_path=True,
                  max_length=64),
            Param("expected_revision", "The revision that was read.", type="integer", required=True, minimum=0),
            Param("outcome", "agree or dispute.", required=True, max_length=8),
            Param("note", "Why, in one line. Required for a dispute.", max_length=300),
        )),
    Operation(
        name="incidents_list", path="/v1/incidents", permission="incidents.read", title="List incidents",
        description="The events a person recorded in this workspace, with how many clocks are running on each.",
        call=lambda service, ctx, **a: service.workspace.clocks.incidents_list(ctx, **a)),
    Operation(
        name="incident_get", path="/v1/incidents/{incident_id}", permission="incidents.read",
        title="Show an incident",
        description="One incident: its facts, each with its own time and zone, the counts of people, every "
                    "calculation as it was worked out, and its clocks.",
        call=lambda service, ctx, **a: service.workspace.clocks.incident_get(ctx, **a),
        params=(Param("incident_id", "Incident identifier.", required=True, in_path=True, max_length=64),)),
    Operation(
        name="incident_open", path="/v1/incidents", permission="incidents.manage", method="POST",
        feature="compliance", title="Open an incident",
        description="Record an event under an activated pack, in a time zone. It starts no clock: a clock starts "
                    "from a fact.",
        call=lambda service, ctx, **a: service.workspace.clocks.incident_open(ctx, **a),
        params=(
            Param("pack", "An activated pack, from obligations_list.", required=True, max_length=40),
            Param("title", "A working title. It stays in the console and is never put in a notice.", required=True,
                  max_length=160),
            Param("event", "How the event is classified, if it has been.", max_length=32),
            Param("zone", "A time zone name. The profile's zone when left out.", max_length=64),
        )),
    Operation(
        name="incident_record", path="/v1/incidents/{incident_id}/record", permission="incidents.manage",
        method="POST", title="Record facts, counts or a classification",
        description="Record what is now known about an incident. Every call is a new calculation and the earlier "
                    "ones are kept. A change that would move a due time later, or end a running clock, is a "
                    "proposal until counsel checks it.",
        call=lambda service, ctx, **a: service.workspace.clocks.incident_record(ctx, **a),
        params=(
            Param("incident_id", "Incident identifier.", required=True, in_path=True, max_length=64),
            Param("expected_revision", "The revision that was read.", type="integer", required=True, minimum=0),
            Param("reason", "Why this is being recorded, in one line.", required=True, max_length=300),
            Param("facts", "Facts: each {fact, at} with an optional zone, precision, confirmed and source.",
                  type="list", maximum=10),
            Param("event", "How the event is classified.", max_length=32),
            Param("in_scope", "How many people are in scope.", type="integer", minimum=0, maximum=50_000_000),
            Param("exclusions", "People excluded on evidence: each {count, evidence}.", type="list", maximum=20),
            Param("attributable", "How many can be tied to individual records.", type="integer", minimum=0,
                  maximum=50_000_000),
            Param("unlogged", "How many have no log either way. They stay in.", type="integer", minimum=0,
                  maximum=50_000_000),
            Param("by_state", "Counts by state: each {state, count}.", type="list", maximum=60),
        )),
    Operation(
        name="calculation_review", path="/v1/incidents/{incident_id}/review", permission="clocks.review",
        method="POST", title="Check a calculation",
        description="Counsel confirms the newest calculation, or sends it back. Until then nothing it would "
                    "loosen applies.",
        call=lambda service, ctx, **a: service.workspace.clocks.calculation_review(ctx, **a),
        params=(
            Param("incident_id", "Incident identifier.", required=True, in_path=True, max_length=64),
            Param("calculation", "The calculation's number.", type="integer", required=True, minimum=1),
            Param("outcome", "confirmed or returned.", required=True, max_length=12),
            Param("note", "A note for the record.", max_length=300),
        )),
    Operation(
        name="deadlines_list", path="/v1/deadlines", permission="incidents.read", title="List deadlines",
        description="Every clock in this workspace: what started it, who owns it, who it goes to, the legal due "
                    "time in the recorded zone and in UTC, the internal target, and what still waits for a named "
                    "person. Due times are worked out from facts a person recorded under example rules. Relay "
                    "them as given: not a legal conclusion, and nothing here was filed or sent to anyone.",
        call=lambda service, ctx, **a: service.workspace.clocks.deadlines_list(ctx, **a),
        params=(
            Param("before", "Only open clocks due before this date (YYYY-MM-DD).", max_length=10),
        )),
    Operation(
        name="notice_decision", path="/v1/deadlines/{clock_id}/decision", permission="clocks.review", method="POST",
        title="Record the decision to notify or not",
        description="Counsel records that a notice is to be given, or that none is required, with where the "
                    "reasoning is kept. It sends nothing.",
        call=lambda service, ctx, **a: service.workspace.clocks.notice_decision(ctx, **a),
        params=(
            Param("clock_id", "Clock identifier from deadlines_list.", required=True, in_path=True, max_length=64),
            Param("decision", "notice or no_notice.", required=True, max_length=12),
            Param("reason_ref", "Where the reasoning is kept. Never the reasoning itself.", max_length=200),
        )),
    Operation(
        name="clock_receipt", path="/v1/deadlines/{clock_id}/receipt", permission="desk.record", method="POST",
        title="Record that something was done",
        description="Record when a person gave the notice or made the filing, elsewhere, and where the receipt is "
                    "kept. Recorded by whoever manages incidents, or by the person named to send that notice. "
                    "DeputyGuard files nothing. An action recorded late stays late.",
        call=lambda service, ctx, **a: service.workspace.clocks.clock_receipt(ctx, **a),
        params=(
            Param("clock_id", "Clock identifier from deadlines_list.", required=True, in_path=True, max_length=64),
            Param("done_at", "When it was done, with its offset.", required=True, max_length=35),
            Param("reference", "Where the receipt is kept.", max_length=200),
            Param("covers_year", "For a yearly filing: the calendar year it covers.", type="integer", minimum=2000,
                  maximum=2100),
        )),
    Operation(
        name="reports_list", path="/v1/reports/previews", permission="compliance.read",
        title="List report previews",
        description="The report previews drawn in this workspace, newest first, each saying what it replaced.",
        call=lambda service, ctx, **a: service.workspace.reports.reports_list(ctx, **a)),
    Operation(
        name="report_get", path="/v1/reports/previews/{report_id}", permission="compliance.read",
        title="Show a report preview",
        description="One preview as it was drawn: its sections, what is unresolved, what was left out and who is "
                    "named to check it. Never final, signed, released or submitted.",
        call=lambda service, ctx, **a: service.workspace.reports.report_get(ctx, **a),
        params=(Param("report_id", "Preview identifier.", required=True, in_path=True, max_length=64),)),
    Operation(
        name="report_preview", path="/v1/reports/previews", permission="compliance.manage", method="POST",
        feature="compliance", title="Draw a report preview",
        description="Draw a preview for a named person to check. For one examination: the AI governance evidence "
                    "appendix, the examiner package or the annual review. For one incident: the deadline record. "
                    "For the workspace as a whole: the service provider accountability report or the records and "
                    "disposition manifest. It is a snapshot of what DeputyGuard holds, with what it does not hold "
                    "said plainly. Never a filing, a signed certification or a conclusion about compliance, and "
                    "nothing is sent to anyone.",
        call=lambda service, ctx, **a: service.workspace.reports.report_preview(ctx, **a),
        params=(
            Param("kind", "ai_governance_appendix, examiner_package, annual_review, deadline_record, "
                          "provider_accountability or records_disposition.", required=True, max_length=32),
            Param("reviewer_id", "The person named to check it, from owners_list.", required=True, max_length=64),
            Param("exam_id", "For the appendix, the examiner package and the annual review: the examination, from "
                             "exams_list.", max_length=64),
            Param("incident_id", "For the deadline record: the incident.", max_length=64),
            Param("redaction", "working or board.", max_length=12),
        )),
)

# What the gap packages add. Each declares its own operations beside its service; none is an MCP tool unless it
# is also named in MCP_TOOLS below.
from .ext import OPERATIONS as _PACKAGE_OPERATIONS  # noqa: E402  (after the core table, which it extends)

OPERATIONS = OPERATIONS + _PACKAGE_OPERATIONS
assert len({op.name for op in OPERATIONS}) == len(OPERATIONS), "two operations share a name"
assert len({(op.method, op.path) for op in OPERATIONS}) == len(OPERATIONS), "two operations share a route"

# The case tools. Quarantine: three reads, two drafts and a request for fresh readings. Retirement: two reads, and
# nothing that drafts. They need a plan that includes case tools. None confirms or approves a plan, imports a
# reading or a receipt, hands anything off, decides a release, signs off or closes a case.
CASE_TOOLS: tuple[str, ...] = ("quarantine_preview", "quarantine_request", "quarantine_status", "quarantine_recheck",
                               "quarantine_release_draft", "quarantine_disposition_preview",
                               "retirement_preview", "case_status")
# The MCP surface of this build: the reads, and tools that record a draft or a list of readings to ask for. No
# tool sends a draft for review, confirms, decides, approves, changes or removes anything.
# The regulated extension's tools. Four are for anyone who may read the inventory and are on every plan; the
# others are the compliance workspace's: four reads and one draft of a document request. The matter list is for
# counsel in the console and is never an assistant's, and no tool opens a matter, places or releases a hold,
# configures or tests a route, acknowledges a notice, freezes a sample, decides an exception or records a
# production.
OPEN_TOOLS: tuple[str, ...] = ("source_coverage", "ai_use_list", "disposition_constraints", "my_attention")
COMPLIANCE_TOOLS: tuple[str, ...] = (*OPEN_TOOLS, "exams_list", "audit_population", "evidence_gaps",
                                     "decision_trace", "evidence_request_draft")
# Clocks and reports: two reads and one draft. No tool opens an incident, records a fact, reviews a calculation,
# decides whether to notify, records a receipt, activates a pack or decides applicability, and nothing anywhere
# submits to an authority.
CLOCK_TOOLS: tuple[str, ...] = ("obligations_list", "deadlines_list", "report_preview")
# Destruction: three reads and one draft, on the Premium plan only. No tool clears a manifest, records a disposal
# task, imports a receipt, signs or stops a case, and nothing anywhere disposes of anything.
DESTRUCTION_TOOLS: tuple[str, ...] = ("destruction_preview", "destruction_request", "destruction_status",
                                      "certificate_get")
MCP_TOOLS: tuple[str, ...] = ("findings_list", "agents_list", "agent_dependencies", "owner_impact", "changes_list",
                              "change_compare", "access_propose", *CASE_TOOLS, *COMPLIANCE_TOOLS, *CLOCK_TOOLS,
                              *DESTRUCTION_TOOLS)
MCP_OPERATIONS: tuple[Operation, ...] = tuple(
    next(op for op in OPERATIONS if op.name == name) for name in MCP_TOOLS)
