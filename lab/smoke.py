import asyncio, sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    cfg = StdioServerParameters(command=sys.executable, args=["server.py"])
    async with stdio_client(cfg) as streams:
        async with ClientSession(*streams) as session:
            await session.initialize()
            names = sorted(t.name for t in (await session.list_tools()).tools)
            assert names == ["explain_reach","list_cases","review_retirement","triage_usage"]
            for name,args,want in [("list_cases",{},"deleted"),("explain_reach",{},"mailer"),
                    ("triage_usage",{"signals":["sdk"]},"capability only"),
                    ("review_retirement",{"stage":"deleted"},"BLOCKED"),
                    ("review_retirement",{"stage":"returned"},"REOPENED")]:
                result=await session.call_tool(name,args)
                assert not result.isError and want in str(result.content), result
            print("MCP stdio handshake and all four tools passed")

asyncio.run(main())
