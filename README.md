# Agent lifecycle management | Prototype

Working prototype on synthetic data. Not a production release.

The principle: an agent is retired only to the extent that its execution paths, access rights and
data obligations have been independently accounted for.

## What is here

| Path | What it is |
|---|---|
| `lab/` | Dependency-free reference decision model over seven synthetic retirement snapshots, with a local MCP stdio server. Kept unchanged as a regression oracle. |
| `endpoint-fixtures.mjs` | Twelve synthetic contract tests for endpoint AI-use signal semantics. |

Nothing here connects to a live system, scans an endpoint, authenticates a user, deletes anything or
issues a destruction certificate. Every tenant, person, identifier and observation is fictional.

## Run the baseline checks

Python 3.11–3.14, Node 20 or later and [uv](https://docs.astral.sh/uv/).

~~~sh
(cd lab && python3 -m unittest -v && python3 engine.py && python3 engine.py deleted)
node endpoint-fixtures.mjs
(cd lab && uv sync --frozen && uv run --frozen python smoke.py)
~~~

The stdio server is local and intended only for these fixtures. Do not expose it on a network.
