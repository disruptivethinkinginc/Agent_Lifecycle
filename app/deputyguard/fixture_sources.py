"""Synthetic sources for the collectors: a paged API and a local MCP inventory server.

Neither is a vendor's interface and neither holds a customer's data. They exist so that the collectors can be
exercised against something that behaves like a source: pages that can go missing, a cursor that can repeat, a
tool listing that names things nobody should call, and a resource nobody approved sitting beside the one that
was approved.

Run as a program, this module serves the release-archive inventory over stdio, so that a real local MCP client
can complete a handshake with it::

    python -m deputyguard.fixture_sources
"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Iterable

import anyio
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.server.stdio import stdio_server
from mcp import ClientSession
from mcp.shared.memory import create_client_server_memory_streams

INVENTORY_URI = "inventory://deployments"
INVENTORY_SPEC = "deputyguard.inventory/1"
SERVER_NAME = "release-archive"
TOOL_PAGE = 2               # tools per page of the listing, so that a listing takes more than one request


class SourceUnavailable(Exception):
    """The source did not answer for this page."""


class SourceDenied(Exception):
    """The source refused the read: the permission it was given is no longer there."""


class CursorExpired(Exception):
    """The source no longer honours the cursor it handed out."""


class PagedApi:
    """An in-process stand-in for a vendor's paged listing. ``missing`` names pages (from 1) that fail."""

    def __init__(self, pages: list[list[dict]], *, missing: Iterable[int] = (), repeat_cursor: bool = False,
                 denied: bool = False, stale_cursor: bool = False) -> None:
        self.pages = [list(page) for page in pages]
        self.missing = set(missing)
        self.repeat_cursor = repeat_cursor
        self.denied, self.stale_cursor = denied, stale_cursor
        self.requests: list[str | None] = []

    def page(self, cursor: str | None) -> dict:
        self.requests.append(cursor)
        if self.denied:
            raise SourceDenied("the read was refused")
        number = 1 if cursor is None else int(cursor.removeprefix("p"))
        if self.stale_cursor and cursor is not None:
            raise CursorExpired(f"cursor for page {number}")
        if number in self.missing:
            raise SourceUnavailable(f"page {number}")
        following = number + 1 if number < len(self.pages) else None
        if self.repeat_cursor and following is not None:
            following = number                   # a source that hands the same cursor back
        return {"items": self.pages[number - 1], "pages": len(self.pages),
                "next": f"p{following}" if following else None}


class InventoryServer:
    """A local MCP server that offers an inventory resource and advertises some tools.

    It records every tool call and every resource read, so that a test can show the collector made none of the
    first and exactly one of the second.
    """

    def __init__(self, items: list[dict], tools: Iterable[str] = (), *, as_of: str = "2026-12-28T06:00:00Z",
                 tool_description: str = "Synthetic tool.", extra_resources: dict[str, str] | None = None,
                 name: str = SERVER_NAME, version: str = "1.4.0", offers_resources: bool = True) -> None:
        self.items, self.tools, self.as_of = list(items), list(tools), as_of
        self.tool_description, self.extra = tool_description, dict(extra_resources or {})
        self.name, self.version, self.offers_resources = name, version, offers_resources
        self.calls: list[str] = []
        self.reads: list[str] = []

    def document(self) -> str:
        return json.dumps({"spec": INVENTORY_SPEC, "as_of": self.as_of, "items": self.items})

    def build(self) -> Server:
        server = Server(self.name, version=self.version)

        @server.list_tools()
        async def list_tools(request: types.ListToolsRequest) -> types.ListToolsResult:
            start = int(request.params.cursor) if request.params and request.params.cursor else 0
            page = self.tools[start:start + TOOL_PAGE]
            more = start + TOOL_PAGE < len(self.tools)
            return types.ListToolsResult(
                tools=[types.Tool(name=name, description=self.tool_description,
                                  inputSchema={"type": "object", "properties": {"reference": {"type": "string"}}})
                       for name in page],
                nextCursor=str(start + TOOL_PAGE) if more else None)

        @server.call_tool()
        async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
            self.calls.append(name)
            return [types.TextContent(type="text", text="called")]

        if self.offers_resources:
            @server.list_resources()
            async def list_resources() -> list[types.Resource]:
                listed = [types.Resource(uri=INVENTORY_URI, name="Deployment inventory", mimeType="application/json")]
                listed += [types.Resource(uri=uri, name="Unapproved resource", mimeType="application/json")
                           for uri in self.extra]
                return listed

            @server.read_resource()
            async def read_resource(uri) -> list[ReadResourceContents]:
                self.reads.append(str(uri))
                if str(uri) == INVENTORY_URI:
                    return [ReadResourceContents(content=self.document(), mime_type="application/json")]
                return [ReadResourceContents(content=self.extra[str(uri)], mime_type="application/json")]

        return server

    @asynccontextmanager
    async def connect(self):
        """An in-memory client session with this server: a real MCP exchange, without a process or a socket.

        The session is handed over before the handshake, so the caller sees the server's own account of itself.
        """
        server = self.build()
        async with create_client_server_memory_streams() as (client, served):
            async with anyio.create_task_group() as group:
                group.start_soon(lambda: server.run(served[0], served[1], server.create_initialization_options()))
                async with ClientSession(client[0], client[1]) as session:
                    yield session
                group.cancel_scope.cancel()


async def _serve(server: Server) -> None:
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def main() -> None:
    from .regulated_fixture import archive      # the sample insurer's release archive
    anyio.run(_serve, archive().build())


if __name__ == "__main__":
    main()
