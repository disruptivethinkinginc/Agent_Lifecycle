<img src="app/deputyguard/web/lockup.svg" alt="DeputyGuard" width="320">

**Every agent needs supervision.** AI agent management for IT generalists.

Find the AI your business uses. See what it can do. Turn it off safely when the work is done.

Working prototype on synthetic data. Not a production release. The product name is provisional.

The principle: an agent is retired only to the extent that its execution paths, access rights and
data obligations have been independently accounted for. A deleted register row is an observation,
not a verdict, and missing evidence never improves a result.

## What is here

| Path | What it is |
|---|---|
| `app/` | The DeputyGuard prototype at slice DG-01: a read-only console, REST reads and four MCP read tools over a synthetic sample workspace. Start with [app/README.md](app/README.md). |
| `lab/` | Dependency-free reference decision model over synthetic retirement snapshots, with a local MCP stdio server. Kept unchanged as a regression oracle. |
| `endpoint-fixtures.mjs` | Twelve synthetic contract tests for endpoint AI-use signal semantics. |

Nothing here connects to a live system, scans an endpoint, authenticates a user, changes or deletes
anything, bills anyone, sends data to a model or issues a certificate. Every organization, person,
identifier and observation is fictional.

## Run the prototype

Python 3.12, Node 20 or later and [uv](https://docs.astral.sh/uv/).

~~~sh
cd app
uv sync --frozen
uv run --frozen deputyguard-api     # http://127.0.0.1:8017, loopback only
uv run --frozen pytest              # the acceptance tests
~~~

[app/README.md](app/README.md) has a five-minute walkthrough, sample requests and a list of what is
supplied as a demo fact and what is derived from evidence.

## Run the baseline checks

~~~sh
(cd lab && python3 -m unittest -v && python3 engine.py && python3 destruction.py)
node endpoint-fixtures.mjs
(cd lab && uv sync --frozen && uv run --frozen python smoke.py)
~~~

The stdio servers are local and intended only for these fixtures. Do not expose them on a network.
