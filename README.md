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
| `app/` | The DeputyGuard prototype at slice DG-07 with DG-01C, DG-02C and DG-03C of the regulated extension: a first-run screen that makes a workspace from one field and takes every list at once, a Today page arranged by role, and relationship maps with a table for each; read-only sample workspaces, plus a workspace of your own kept on this computer, with explicit imports, sample plan limits, owner and backup acceptance, exit plans, access requests decided by someone other than the requester, groups, import comparison, a digest preview, out-of-service cases as a simulation (a preview, a confirmed plan, reports imported from the system that governs each check, two clocks and a reviewed release) and retirement cases as a simulation (a plan approved by someone other than its author, reports imported from the system that governs each check, four separate answers, holds, what remains and reopening) and, on the Premium sample plan, disposal cases as a simulation (a four-list preview, an exact disposal list cleared and signed by someone who did not ask for it, proof of disposal from the system that governs each target, a recheck when a recovery window ends, and a sample document that is superseded when a copy is restored or activity returns; nothing is disposed of). A regulated sample is collected from an API fixture and an approved read-only MCP inventory and read by four roles: review population, sampled decisions, decision traces and a neutral disposal restriction. In an operator's own workspace counsel places and releases holds that block disposal, notification routes are simulated with fallback and replay (nothing is sent), and a compliance officer and an auditor work a review: a frozen sample, a case per evidence gap and a document request list. Counsel switches on synthetic example rule sets, a named person decides which system each reaches, incident clocks run from separately recorded facts in their own zone and in UTC, and report previews are drawn for a named reviewer: nothing is filed, and no deadline here is legal advice. Since DG-07 an operator's workspace has five read-only connectors over scripted sources on this computer: two read inventory, one reads AI-use signals, and a scheduler and an access authority give an out-of-service or a retirement case its own reports; a read that stops short raises a source task and shows nothing as gone, workload is counted in units, and a checklist lists what the fixtures have shown. No customer system is connected and none of this is a pilot. After a usability pass with simulated participants the console uses plainer words (a system's record, out of service, disposal), keeps a person's name with what they record, adds seven roles and four more read-only samples, and gives each role one ranked Today; what that pass added and what it only simulates is listed in [app/README.md](app/README.md). The newest work, on branch `next-build`, replaces Today with a Workbench and arranges everything under six fixed sections and Settings. REST and thirty-one MCP tools, whose paths, fields and tool names are unchanged: twenty-four reads, five that record a draft, one that draws a report preview and one that lists reports to ask for. Start with [app/README.md](app/README.md). |
| `lab/` | Dependency-free reference decision model over synthetic retirement snapshots, with a local MCP stdio server. Kept unchanged as a regression oracle. |
| `endpoint-fixtures.mjs` | Twelve synthetic contract tests for endpoint AI-use signal semantics. Kept unchanged; the service runs the same twelve cases through its own reducer (`app/deputyguard/signals.py`). |

Nothing here connects to a live system, scans an endpoint, authenticates a user, grants, changes or
removes access, changes or deletes anything outside its own local data file, bills anyone, sends a
message, sends data to a model, reaches a legal conclusion or issues a certificate (the one document a disposal case draws is a sample and says so). Every organization, person, identifier and observation in the fixtures is fictional.

## Run the prototype

Python 3.12, Node 20 or later and [uv](https://docs.astral.sh/uv/).

~~~sh
cd app
uv sync --frozen
uv run --frozen deputyguard-api     # http://127.0.0.1:8017, loopback only
uv run --frozen pytest              # the acceptance tests
~~~

[app/README.md](app/README.md) has a five-minute walkthrough of the sample workspace, a second one
for a workspace of your own, a third for requests, ownership and contracts, one for the regulated
sample, sample requests, a list of what is built and what is not, and the regulated extension.

## Run the baseline checks

~~~sh
(cd lab && python3 -m unittest -v && python3 engine.py && python3 destruction.py)
node endpoint-fixtures.mjs
(cd lab && uv sync --frozen && uv run --frozen python smoke.py)
~~~

The stdio servers are local and intended only for these fixtures. Do not expose them on a network.
