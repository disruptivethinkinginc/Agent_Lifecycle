from mcp.server.fastmcp import FastMCP
from engine import SCENARIOS, evaluate, snapshot, exposure, classify

app = FastMCP("Agent retirement lab")

@app.tool()
def list_cases() -> list[str]:
    """List synthetic snapshots, not live systems."""
    return list(SCENARIOS)

@app.tool()
def review_retirement(stage: str) -> dict:
    """Read simulated evidence and proposed next steps. Never changes a resource."""
    return evaluate(snapshot(stage))

@app.tool()
def explain_reach() -> dict:
    """Return potential paths in the pre-deletion fixture, not actual access."""
    return exposure()

@app.tool()
def triage_usage(signals: list[str]) -> str:
    """Toy labels: sdk, mcp_config, tool_loop, attributed_inference. Not a scanner."""
    return classify(signals)

if __name__ == "__main__":
    app.run(transport="stdio")
