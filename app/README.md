<img src="deputyguard/web/lockup.svg" alt="DeputyGuard" width="300">

**Every agent needs supervision.** AI agent management for IT generalists.

Find the AI your business uses. See what it can do. Turn it off safely when the work is done.

This folder is the DeputyGuard prototype at slice **DG-02**. It has two parts.

- **Sample workspaces** (DG-01): read-only, on synthetic fixtures. In five minutes they show a
  generalist why a departing contractor's invoice agent is not safe to destroy, and why disabling
  the account it runs as would interrupt payroll.
- **Your own workspace** (DG-02): a local operator creates a workspace that is kept on this
  computer, imports files into it by explicit choice, proposes owners, compares imports and, on the
  Essentials sample plan and above, uses groups and a weekly digest preview.

It is not a release. It connects to no live system, authenticates nobody, changes nothing outside
its own local data file, bills nothing, sends nothing to a model and issues no certificate. The
product name is provisional.

## Run it

Python 3.12, [uv](https://docs.astral.sh/uv/) and, for the browser tests, Node 20 or later and a
local Chrome or Chromium. After the first dependency download nothing needs the network.

~~~sh
cd app
uv sync --frozen
uv run --frozen deputyguard-api        # console and REST API on http://127.0.0.1:8017
~~~

The server binds to loopback only. Stop it with Ctrl-C.

**Where data is kept.** The sample workspaces are rebuilt in memory from the fixtures at each start
and are never written to disk. A workspace you create is kept in one SQLite file, by default
`app/var/deputyguard.db`, which git ignores. It holds what you imported and what you decided, as
append-only records, and no token or file content beyond the recognized columns. The console keeps
nothing in browser storage.

**Clean reset.** Stop the server and delete `app/var/deputyguard.db`. To keep nothing at all, start
with `DEPUTYGUARD_DATA=memory`. A data file written by a newer build is refused at start, not
guessed at.

| Setting | Default | Meaning |
|---|---|---|
| `DEPUTYGUARD_PORT` | `8017` | Port on 127.0.0.1. |
| `DEPUTYGUARD_DATA` | `app/var/deputyguard.db` | File that holds operator workspaces, or `memory` to keep nothing after the server stops. |
| `DEPUTYGUARD_CLOCK` | the fixtures' fixed time, 2026-12-28 14:00 UTC | "Now" for freshness decisions. `system` uses the real clock, so the fixture sources age as the real date moves on. An import cannot claim to be collected after this time. |
| `DEPUTYGUARD_FIXTURE_PRINCIPAL` | none | Which sign-in the MCP server acts for. |
| `DEPUTYGUARD_WORKSPACE` | none | Which workspace the MCP server reads, when the sign-in belongs to more than one. |

## Five-minute walkthrough

1. Open <http://127.0.0.1:8017/> and choose **Try sample workspace**. The orange *Sample data*
   line names the workspace and its plan on every screen.
2. **Today** opens with the coverage line: *81 of 94 managed devices reported. We don’t know what
   ran on the other 13.* The first decision is that Morgan Ellis, a contractor, leaves on
   2027-01-01 and is named on three assets. Choose **Preview the departure**.
3. The **departure preview** leads with the blocker and the next action. No check is confirmed for
   Invoice Assistant: an external schedule can still start it, laptop FIN-14 has not reported, and
   the delegated-access export is out of date. Under *Do not turn off*, Finance Automation is the
   account that Payroll Runner and Invoice Assistant both use. Press Esc or **Close preview** to
   return to where you were.
4. Open **Invoice Assistant** for its passport. The register shows it as removed on 2026-12-22, and
   it ran on 2026-12-24: a removed row is an observation, not a verdict. Read the three questions
   in order.
   - *What can it do?* Potential access, each route labelled, with what has been seen in use.
   - *What did it do?* Observed actions only.
   - *What else would break if removed?* Payroll Runner is an affected survivor. The original
     invoice files and the shared finance index are listed under *Keep in place*.
5. **How to turn this off** shows verified quarantine and destroy both blocked, with a table of what
   is missing, which source would settle it, how far that source reaches and who is next.
6. Change the sample sign-in to **Same evidence · Premium plan**. The plan changes what is included.
   It does not change what the evidence says: both stay blocked on the same nine items.
7. **Inventory → Applications**: Perplexity is one decision with six device records. Microsoft 365
   Copilot is reported by count only, so no device is invented for it. **Automations and agents**:
   the reconciliation script carries an AI SDK and is labelled *AI capable*, nothing more; Payroll
   helper has a confirmed model response and is labelled *AI use observed*.
8. **Preview a file** and choose `samples/example-application-counts.csv`. The preview lists
   recognized columns, ignored fields, the source time and rejected rows. **Clear preview** forgets
   it. `samples/untrusted-names.csv` shows hostile cell text rendered as plain text. A sample
   sign-in cannot import, so the file goes nowhere.
9. Change the sign-in to **Separate organization**. It has its own Invoice Assistant with the same
   external ID and name, and nothing from the sample workspace.

## Your own workspace (DG-02)

The six `samples/workspace-*.csv` files are numbered in the order used here. The headless browser
test drives steps 1 to 7 and 11 with the same files; the service tests cover the plan changes.

1. Change the sign-in to **Your workspace · local operator**. The first screen is **Create your
   workspace**. Name it and choose **Create free workspace**. The banner changes from *Sample data*
   to *Local workspace*.
2. **Import a file** and choose `workspace-1-devices-week-1.csv`. The preview is still local to the
   browser. Choose **Import 30 rows**. The file names 30 devices and the Free sample plan covers
   25, so nothing is stored and you are asked which devices to keep. Nothing is ticked for you.
   Tick 25 (the team buttons help) and import. The result, and Today afterwards, say that *25 of
   the 30 devices in this file are in this workspace. The other 5 were not assessed.* Importing the
   same file and the same choice again reports *Already imported* and adds nothing.
3. Import `workspace-2-devices-week-2.csv` and `workspace-3-devices-week-3.csv`. Both fit the plan.
4. Import `workspace-4-staff-roster.csv`, then `workspace-5-asset-register.csv`. The register names
   no export date, so the import card asks for one. It starts at the day the file was last changed,
   never later than the server's own date.
5. **Today** now lists the automation whose owner has left and the one with no owner. Open
   **Timesheet reminder**, and under **Proposed owner** choose Ana Ruiz and **Propose this owner**.
   The item moves to *Waiting on acceptance* and stays open. Accepting is not in this build, and a
   proposed owner restores or grants no access.
6. **Inventory → What changed → Compare imports**, source *Device software inventory*. Weeks two
   and three each cover their whole file, so they are compared: Perplexity on D-004 was added, and
   ChatGPT on D-003 is *no longer listed*, which is reported as an observation and not as removal.
   Week one covered 25 of 30 devices, so it is never compared with a file that covered everything.
7. **Groups** and the digest on **Reports** say they are part of the Essentials plan and offer no
   control. Everything they would show is already on Today and What changed. **Settings** states
   the plan's limits, what the workspace uses and every import received.
8. Import `workspace-6-devices-week-4.csv`, which names 30 devices again. The 23 devices the
   workspace already manages are ticked and have to stay: leaving one out would make it look gone.
   There is room for two more. Leave this one unimported.
9. Change the plan from a terminal. This is the only way a plan changes; no request can do it.

   ~~~sh
   uv run --frozen python -m deputyguard.admin workspaces          # shows the workspace id
   uv run --frozen python -m deputyguard.admin plan <workspace-id> Essentials
   ~~~

   Reload the page. Nothing imported or decided has changed. Import week four again: all 30
   devices go in, and the note says the devices that were not here before are new to this
   workspace, not necessarily new to the organization. **Groups** now lists five default groups
   and lets you save your own rule from fixed lists. **Reports** shows the weekly digest preview
   with *new*, *unresolved*, *resolved* and *unknown* counted separately.
10. Set the plan back to `Free`. Nothing is deleted or hidden: all 30 devices stay visible, a
    saved group and its definition are kept and paused, every warning and export stays, and
    Settings lists what was paused. A new import above the Free limit is refused with the reason.
11. Change the sign-in to **Second local operator**. It is asked to create its own workspace and can
    see nothing of the first. Stop and restart the server: the first workspace is as you left it.

## Sample requests

A sign-in is a bearer token of the form `local-fixture-<sign-in>`. It is a stand-in for a verified
caller, not authentication. Sample sign-ins, all read-only: `acct-tech` (sample workspace,
Professional), `premium-tech` (same evidence, Premium), `north-tech` (separate organization,
Essentials), `lab-tech` (empty workspace, Free). Local operators: `operator` and `operator-2`, each
with no workspace until they create one. The plan is read from the workspace record on the server;
no request can supply or override it.

~~~sh
AUTH="Authorization: Bearer local-fixture-acct-tech"
curl -s -H "$AUTH" http://127.0.0.1:8017/v1/findings
curl -s -H "$AUTH" "http://127.0.0.1:8017/v1/agents?limit=50"
curl -s -H "$AUTH" http://127.0.0.1:8017/v1/owners                      # find a person's id
curl -s -H "$AUTH" http://127.0.0.1:8017/v1/agents/agt_d23545638bd027bca388/dependencies
curl -s -H "$AUTH" http://127.0.0.1:8017/v1/owners/per_f4562fe6a6fe9eef1b73/impact
~~~

The two ids above are Invoice Assistant and Morgan Ellis in the sample workspace. Ids are opaque and
differ in every workspace; another workspace's id returns the same 404 as one that does not exist.

An operator's own workspace, after it has been created in the console:

~~~sh
MINE="Authorization: Bearer local-fixture-operator"
curl -s -H "$MINE" http://127.0.0.1:8017/v1/account                    # sign-in and memberships
curl -s -H "$MINE" http://127.0.0.1:8017/v1/workspace                  # plan, limits, usage, what may be imported
curl -s -H "$MINE" http://127.0.0.1:8017/v1/imports                    # every import, per source
curl -s -H "$MINE" "http://127.0.0.1:8017/v1/changes/compare?source=<source-id-from-imports>"
~~~

The writes are `POST /v1/workspaces`, `/v1/imports`, `/v1/assets/{id}/owner`, `/v1/groups` and
`/v1/groups/{id}/remove`. Each one changes only the caller's own workspace records, and every sample
sign-in is refused on all five. Refusals come in a fixed order: who you are (401), what you may do
(403 `forbidden`), what the plan includes (403 `plan_required`), whether the request is well formed
(400), and only then whether the thing exists (404, the same for missing, foreign and malformed
ids). An import above a plan limit answers 409 `limit_exceeded` with the totals and stores nothing
until the request names a subset.

Six reads are MCP tools on a local stdio server: `findings_list`, `agents_list`,
`agent_dependencies` (`agent_id`), `owner_impact` (`owner_id`), `changes_list` and `change_compare`.
They return the same facts, blockers and scope as the REST routes and the console. There is no
write, approve, execute or delete tool. The sample workspaces answer over MCP on every plan; MCP
reads of an operator's own workspace are part of the Essentials sample plan.

~~~json
{
  "mcpServers": {
    "deputyguard": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/to/app", "run", "--frozen", "deputyguard-mcp"],
      "env": { "DEPUTYGUARD_FIXTURE_PRINCIPAL": "acct-tech" }
    }
  }
}
~~~

Plans and memberships change only through a command run on this computer:

~~~sh
uv run --frozen python -m deputyguard.admin workspaces
uv run --frozen python -m deputyguard.admin plan <workspace-id> <Free|Essentials|Professional|Premium>
uv run --frozen python -m deputyguard.admin grant <workspace-id> <sign-in> <technician|viewer>
uv run --frozen python -m deputyguard.admin revoke <workspace-id> <sign-in>
~~~

The kit's original lab server and its four tools are untouched in `../lab/`.

## What is supplied and what is derived

In an operator's own workspace every fact is supplied by the files that operator imports, and the
same derivations apply. For the sample workspaces:

**Supplied demo facts**, written into the fixtures in `deputyguard/smb_fixture.py`:

- the firm, its people, teams, devices, accounts and systems, all invented;
- that 94 devices are managed, and which 81 reported;
- the staff roster, including the contractor's end date;
- the asset register, including the row that marks Invoice Assistant as removed;
- which sources exist, what each can report, how often each is expected and who owns it;
- the plan on each workspace record.

**Derived from that evidence by the service**, with the supporting records one click away:

- every item on Today, and its consequence and confidence labels;
- potential access versus observed actions, and the usage label on each asset;
- shared accounts and resources, affected survivors and what to keep in place;
- which checks are confirmed, still in place or not confirmable, and why;
- whether a source is current, out of date or incomplete, recomputed on the server;
- the blocker, the next action and who is responsible for it.

A missing row, an offline device, a failed import or an out-of-date source is reported as unknown.
It never improves a result. No language model takes part in any of this.

## The four file layouts

The preview runs in the browser. For a sample sign-in the file is never sent. For a local operator
only the recognized columns are sent, and only on **Import**; the server validates every row again.

| Layout | Needs | Example |
|---|---|---|
| Application counts | application name and a device count | `samples/example-application-counts.csv` |
| Device application records | device and application | `samples/workspace-1-devices-week-1.csv` |
| Staff roster | staff identifier and name | `samples/workspace-4-staff-roster.csv` |
| Asset register | asset key, name and type | `samples/workspace-5-asset-register.csv` |

Column headings are matched loosely. An optional date column such as *Report date* is read as the
source time; an export more than eight days old is flagged as the last known state. A file with no
such column is imported under a date the operator states. Regenerate the sample files with
`uv run --frozen python -m deputyguard.smb_fixture samples`.

## Tests

~~~sh
cd app
uv run --frozen pytest
~~~

`tests/test_dg01.py` holds the DG-01 acceptance tests, DG01-01 to DG01-10, and the brand contract.
`tests/test_dg02.py` holds the DG-02 acceptance tests, DG02-01 to DG02-12: persistence across a
restart, two isolated operator workspaces on a file and in memory, inert imported text, replay and
late-arriving files, the Free limits and explicit subsets, plan checks on REST, MCP and the console,
proposed owners, groups, the comparison, the digest preview, an upgrade that loses nothing and a
downgrade that hides nothing.

Three kinds of check leave the Python process: a real MCP stdio handshake that calls the read
tools; the preview module's own tests under Node (`tests/test_web.py`); and one headless run of the
installed Chrome against a loopback server (`web-tests/browser-check.mjs`), shared by both
acceptance files. That run checks the keyboard path, a 360-pixel screen, every screen a sample
sign-in can reach, that a sample sign-in sends no write at all, and the operator path in the
section above from creating a workspace to the second operator seeing none of it. Set
`DEPUTYGUARD_CHROME` to a browser path if Chrome is not in the usual place. Without Node or Chrome
those tests are skipped and reported as skipped. The tests never touch `app/var/`.

The baseline that must stay green, from the repository root:

~~~sh
(cd lab && python3 -m unittest -v && python3 engine.py && python3 destruction.py)
node endpoint-fixtures.mjs
(cd lab && uv sync --frozen && uv run --frozen python smoke.py)
~~~

## What is in this build, and what is not

| Area | State |
|---|---|
| Today, Inventory, agent passport, departure preview, evidence drill-down | Built |
| Inventory CSV export | Built, on every plan |
| Browser-local file preview | Built, four layouts |
| Operator workspaces kept on disk, with explicit revocable memberships | Built. One workspace per sign-in; plans and memberships change by local command only. |
| Importing a file into your own workspace | Built: explicit, repeatable, replay-safe. A late file cannot rewrite what a newer one established. |
| Free limits (25 managed devices, 5 tracked agents, one inventory source, one person) | Built. Applied when importing, never when reading. Above a limit you are shown totals and choose a subset; nothing is cut silently, and what was left out is reported as not assessed. |
| Plan checks | Built on REST, MCP and the console. Sample records only: nothing is charged. A downgrade pauses new use of what the plan lacks and deletes or hides nothing. |
| Proposing an owner | Built. The item stays open until acceptance, and acceptance is DG-03. |
| Groups (five default rules, saved rules from fixed lists) | Built, Essentials and above |
| Comparing two imports of one source | Built, on every plan. Only complete imports with the same coverage are compared. |
| Weekly digest | Preview only, Essentials and above. Nothing is sent. |
| REST reads and the six MCP read tools | Built |
| Quarantine decision model (`deputyguard/quarantine.py`) | A simulation over its own fixtures, written ahead of sequence for DG-04. Not connected to the console, the API or MCP. |
| Accepting ownership, backup owners, transfers, approvals, access proposals, retirement contracts | Not built (DG-03) |
| Quarantine, retirement, destruction, certificates | Not built. The console lists them as planned and offers no control for them. |
| Sign-in, billing, notifications, scheduled or background collection, team ownership, live connectors | Not built |

How the plan wording was read, where it left a choice:

- *One manual source* on Free is one inventory source: device records or application counts, not
  both. The staff roster and the asset register are the workspace's own records and are not counted.
- The device limit applies to the devices kept from each import. The person limit counts every
  member of the workspace.
- Groups and the digest are Essentials features. Every item they would show stays on Today and
  What changed on every plan, as do warnings, source gaps, earlier evidence and exports.
- The console talks to the server over REST, so REST reads are not a paid feature. Only MCP reads
  of an operator's own workspace are.
- There are no background jobs in this build, so there is nothing asynchronous to check a plan in.

Known limits of this slice:

- After an upgrade, items on devices that were outside the earlier subset are flagged as new since
  the baseline. The import note says they are not necessarily new to the organization; the flag
  itself does not. Rows left out by a choice are never stored, so which devices they named is not
  known later.
- A workspace that holds more devices than the Free plan covers, after a downgrade, cannot take a
  new device import until the plan changes. What it holds stays visible and the source is then shown
  as out of date, not as clean.
- A register row missing from a later file is shown by the comparison as still in the register. It
  raises no finding.
- The console compares the two newest comparable imports of a source. The API also takes an
  explicit pair.

Assumptions that a production build would revisit:

- The store is SQLite behind one repository class: in memory for the samples, one file for operator
  workspaces. Workspace isolation is enforced in that class and tested there. It is not PostgreSQL
  row-level security, and these tests are not evidence of it.
- A fixture token names a seeded sign-in. It proves nothing about the caller.
- The console is static HTML, CSS and one script module, with no build step and no framework.
- The fixed clock makes the fixtures' freshness reproducible. With the system clock the fixture
  sources go out of date as time passes, which is the correct answer.

## Brand files

`deputyguard/web/lockup.svg` (mark and wordmark), `mark.svg` (the badge, used as the tab icon) and
`mark-mono.svg` (one colour) are vector redraws of the supplied logo in the product's colour
tokens. Values are in `deputyguard/brand.py`. No font or other file is fetched from another server.
