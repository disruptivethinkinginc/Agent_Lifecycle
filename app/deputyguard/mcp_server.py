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
    "DeputyGuard sample server: a read-only view of a synthetic workspace. Results describe what sources "
    "reported and how current that is; 'unknown' and 'not_observed' are answers, not errors. " + DATA_NOTICE
    + " No tool here can approve, change, quarantine or remove anything, and no live system is queried.")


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
                annotations=types.ToolAnnotations(title=op.title, readOnlyHint=True, destructiveHint=False,
                                                  idempotentHint=True, openWorldHint=False))
            for op in MCP_OPERATIONS if op.allowed(ctx) and service.plan_allows(ctx, op.feature)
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
