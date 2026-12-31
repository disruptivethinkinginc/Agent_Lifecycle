"""MCP adapter over the shared operation table.

Each server instance is bound to one already-resolved caller. Tools are advertised only if
that caller may use them, every tool is read-only, and results carry the same JSON the REST
interface returns. A tool call can name an identifier and a few bounded options; it cannot
name a tenant, a URL, a path, a query or another tool.
"""
from __future__ import annotations

import json
import os
import sys

import anyio
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from .authz import AuthContext, context_for_principal
from .errors import NotFound, ServiceError
from .operations import DATA_NOTICE, MCP_OPERATIONS, execute

INSTRUCTIONS = (
    "DeputyGuard local server: reads of a synthetic workspace, a tool that records a draft access request, and "
    "tools that preview a quarantine, record a draft case or a draft release plan, and list the readings to ask "
    "for, and two reads of a retirement: its preview and a case's status. For an examination there are reads of what "
    "each source covers, of AI use in scripts and jobs, of what restricts disposal of an asset and, for a "
    "compliance officer, counsel or an auditor, of an examination population, a sample's evidence gaps and one "
    "decision's chain, with one tool that drafts a document request. The same three roles can read the "
    "requirements a named approver activated and the deadlines worked out from facts a person recorded, and a "
    "compliance officer can draw a report preview for a named person to check. Every caller can read what is waiting "
    "for their own role. Results describe what sources reported and how current that is; 'unknown' and "
    "'not_observed' are answers, not errors. " + DATA_NOTICE
    + " A draft asks nobody for anything and changes no access: a person confirms it or sends it for approval, and "
      "a different person decides it, elsewhere. A quarantine case is a simulation: this server contains nothing, "
      "and a check counts only from a reading by the system that governs it, which a person imports. A retirement "
      "case is the same: this server retires nothing, drafts no retirement and imports no receipt, and a case's "
      "decision is computed from the receipts on record, never from a caller's word. No tool here "
      "can submit, confirm, approve, change, contain, release, retire or remove anything, and no live system is "
      "queried. A sample answer is a count of decisions with their support on record, for the decisions that "
      "were sampled: relay it as that count, never as a rate, a score or a statement about compliance, and "
      "never supply a reason, a revision or a reference the answer reports as missing. A restriction on "
      "disposal is given in neutral words with a routing reference; what lies behind it is for counsel and is "
      "not available here. A notice is relayed in the words it is given, with where to open it in the console: "
      "this server delivers nothing, acknowledges nothing and tells nobody outside, and a notice to staff is not "
      "evidence that a person, a customer or an authority was told. A drafted document request asks nobody for "
      "anything until a person confirms it. A requirement comes from a synthetic example pack: it is not legal "
      "advice, and guidance and internal policy are never filing requirements. A deadline is given with the fact "
      "that started it, the zone it is read in, UTC, and whether counsel has checked the calculation: relay the "
      "legal due time and the internal target as two things, never work a date out yourself, and never say that "
      "a notice was made, that one is not required or that a requirement applies to a system: no tool here "
      "records a fact, classifies a system, checks a calculation, decides or files. A report preview is never "
      "final, signed or submitted, and it is a statement about what this workspace holds, never about the company. "
      "On the plan that includes it there are three reads of a destruction (its four lists, a case's status and "
      "its sample document) and one tool that records a draft case. This server disposes of nothing, clears no "
      "manifest, records no disposal task, imports no receipt and signs nothing. A sample document is scoped to "
      "one manifest and one generation: relay what it excludes and what cannot be verified, never call it proof "
      "that everything is gone, and say nothing about copies nobody declared or about what a shared model "
      "learned. A copy that can still be recovered is not gone because its date passed, and a clearance to begin "
      "is not a receipt. "
      "A tool another server lists is not an agent. "
      "When you relay an answer, keep what a source observed apart from what is only "
      "possible and from what is unknown, say what the stated coverage leaves out, and cite the evidence "
      "identifiers you were given. Counts, dates and states are worked out by this server: do not recompute "
      "them, and do not turn an answer into a legal or audit conclusion. That is for a named person.")


def _result(payload: dict, *, is_error: bool) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
        structuredContent=payload, isError=is_error)


def build_server(service, ctx: AuthContext) -> Server:
    server = Server("deputyguard", instructions=INSTRUCTIONS)
    by_name = {op.name: op for op in MCP_OPERATIONS}

    @server.list_tools()
    async def list_tools() -> list[types.Tool]:
        return [
            types.Tool(
                name=op.name, title=op.title, description=f"{op.description} {DATA_NOTICE}",
                inputSchema=op.input_schema(),
                # A tool that writes records a draft, or a list of readings to ask for, in the workspace's own log
                # and reaches no other system. Where it takes an operation key, a retry is the same record.
                annotations=types.ToolAnnotations(
                    title=op.title, readOnlyHint=op.method == "GET", destructiveHint=False, openWorldHint=False,
                    idempotentHint=op.method == "GET" or any(p.name == "operation_key" for p in op.params)))
            for op in MCP_OPERATIONS if op.allowed(ctx) and service.plan_allows(ctx, op.feature)
            and (op.mcp_feature is None or service.plan_allows(ctx, op.mcp_feature))
        ]

    # Inputs are checked by the shared binder so that a bad argument gets the same structured
    # error here as over REST.
    @server.call_tool(validate_input=False)
    async def call_tool(name: str, arguments: dict) -> types.CallToolResult:
        try:
            operation = by_name.get(name)
            if operation is None:
                raise NotFound()
            result = execute(operation, service, ctx, arguments or {})
        except ServiceError as error:
            return _result(error.body(), is_error=True)
        return _result(result.model_dump(mode="json"), is_error=False)

    return server


async def _serve(server: Server) -> None:
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def main() -> None:
    # The local stdio server acts for one fixture principal chosen by whoever launches it.
    # That is a stand-in for a verified caller; it is not an authentication protocol.
    key = os.environ.get("DEPUTYGUARD_FIXTURE_PRINCIPAL", "")
    if not key:
        print("Set DEPUTYGUARD_FIXTURE_PRINCIPAL to a fixture principal, for example acct-tech.", file=sys.stderr)
        raise SystemExit(2)
    from .runtime import demo
    world = demo()
    try:
        ctx = context_for_principal(world.store, key, client="mcp",
                                    workspace=os.environ.get("DEPUTYGUARD_WORKSPACE") or None)
    except ServiceError as error:
        print(error.message, file=sys.stderr)
        raise SystemExit(2) from None
    if ctx is None:
        print("DEPUTYGUARD_FIXTURE_PRINCIPAL does not name a fixture principal.", file=sys.stderr)
        raise SystemExit(2)
    anyio.run(_serve, build_server(world.service, ctx))


if __name__ == "__main__":
    main()
