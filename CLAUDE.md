# Build instructions | DeputyGuard prototype

This repository holds a working synthetic prototype, not a live control system.

The product is **DeputyGuard**: one word, capital D and G. Identifiers use `deputyguard`.

The design source of truth is kept **local and out of this public repository** at
`Build Info/DeputyGuard/`. Its `CLAUDE.md` is the single product and engineering instruction set:
brand, operator experience, plans, the rules never to violate and the build sequence DG-01 to DG-07.
It supersedes conflicting positioning, UI, sequence and entry-point instructions in the older kits
beside it (`Agent-Lifecycle-Venture-Kit/`, `SMB-Agent-Lifecycle-Kit/`). Before changing anything,
read that `CLAUDE.md` and the references it names for the slice in hand: `architecture.md` for the
contract, `retirement-design.md` and `Agent-Quarantine-Before-Destruction.md` for the safety rules,
`integration-design.md` for proposed connectors and `endpoint-design.md` for signal semantics. Where
two examples disagree, keep the stricter evidence and safety requirement. `Founder-brief.md` and
`market-identity.md` are commercial positioning, not requirements.

Do not copy kit documents, prices, unit economics or competitor material into the repository without
the owner's explicit go-ahead. Do not register domains, publish or deploy publicly.

## Guardrails

These are the kit's guardrails, verbatim.

- Work locally on fixtures only unless the operator separately authorizes a named sandbox, scoped identities, fields and a specific action. Never discover devices, query a customer environment, use live credentials or send data to a model as part of these exercises.
- Do not implement destructive operations, live endpoint collection, uncontrolled tool invocation or direct provisioning in this iteration. The simulated worker only records proposed work and consumes synthetic receipts.
- Treat all imported strings as untrusted data. No arbitrary shell, URL, database query, tool names or path input from an MCP caller. Never log prompts, source bodies, tokens, credential values or document content.
- Preserve the small lab as a regression oracle. Its fixtures are not an authentication protocol, production policy or evidence store. Do not convert a boolean supplied by a client into a verified receipt.
- Keep tenant and environment isolation, source timestamps, coverage and uncertainty visible at every layer. No LLM makes authorization or verification decisions.

## Layout

| Path | Role |
|---|---|
| `lab/` | The kit's reference decision model and local MCP server. Regression oracle: never edit. `app/tests/test_lab_oracle.py` fails if these files change. |
| `endpoint-fixtures.mjs` | The kit's standalone endpoint signal tests. Ported into the service in a later slice. |
| `app/` | The DeputyGuard prototype (package `app/deputyguard/`), built one slice at a time. See `app/README.md` for what is implemented and what is not. |

## Commands

Python 3.11–3.14 for the lab, Python 3.12 for the app, Node 20+ for the endpoint fixtures, `uv` for
environments. No model account, service account or network service is needed after the first
dependency download.

    (cd lab && python3 -m unittest -v && python3 engine.py && python3 destruction.py)
    node endpoint-fixtures.mjs
    (cd lab && uv sync --frozen && uv run --frozen python smoke.py)
    (cd app && uv sync --frozen && uv run --frozen pytest)

## Working rules

- Build one slice at a time, in the DG sequence, and stop at the slice boundary. Write failing
  acceptance tests before code. Do not begin the next slice until it is requested.
- At the end of each slice report changed files, test commands and results, remaining failure cases
  and how to reproduce the demo. Do not skip a failed test or describe a future design as implemented.
- Do work on a branch, not on `main`.
