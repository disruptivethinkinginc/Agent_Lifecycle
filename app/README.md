<img src="deputyguard/web/lockup.svg" alt="DeputyGuard" width="300">

**Every agent needs supervision.** AI agent management for IT generalists.

Find the AI your business uses. See what it can do. Turn it off safely when the work is done.

This folder is the DeputyGuard prototype at slice **DG-01**: a local, read-only build on synthetic
fixtures. In five minutes it should show a generalist why a departing contractor's invoice agent is
not safe to destroy, and why disabling the account it runs as would interrupt payroll.

It is not a release. It connects to no live system, authenticates nobody, changes nothing, bills
nothing, sends nothing to a model and issues no certificate. The product name is provisional.

## Run it

Python 3.12, [uv](https://docs.astral.sh/uv/) and, for the browser tests, Node 20 or later and a
local Chrome or Chromium. After the first dependency download nothing needs the network.

~~~sh
cd app
uv sync --frozen
uv run --frozen deputyguard-api        # console and REST API on http://127.0.0.1:8017
~~~

The server binds to loopback only. Stop it with Ctrl-C.

**Clean reset.** Restart the server. The store is an in-memory database rebuilt from the fixtures
at each start, the console keeps nothing in browser storage, and a previewed file is never sent or
saved. There is nothing else to clear.

| Setting | Default | Meaning |
|---|---|---|
| `DEPUTYGUARD_PORT` | `8017` | Port on 127.0.0.1. |
| `DEPUTYGUARD_CLOCK` | the fixtures' fixed time, 2026-12-28 14:00 UTC | "Now" for freshness decisions. `system` uses the real clock, so the fixture sources age as the real date moves on. |
| `DEPUTYGUARD_FIXTURE_PRINCIPAL` | none | Which sample sign-in the MCP server acts for. |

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
   it. `samples/untrusted-names.csv` shows hostile cell text rendered as plain text.
9. Change the sign-in to **Separate organization**. It has its own Invoice Assistant with the same
   external ID and name, and nothing from the sample workspace.

## Sample requests

A sample sign-in is a bearer token of the form `local-fixture-<sign-in>`. It is a stand-in for a
verified caller, not authentication. Sign-ins: `acct-tech` (sample workspace, Professional),
`premium-tech` (same evidence, Premium), `north-tech` (separate organization, Essentials),
`lab-tech` (empty workspace, Free). The plan is read from the workspace record on the server; no
request can supply or override it.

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

The same four reads are MCP tools on a local stdio server: `findings_list`, `agents_list`,
`agent_dependencies` (`agent_id`) and `owner_impact` (`owner_id`). They return the same facts,
blockers and scope as the REST routes and the console. There is no write, approve, execute or
delete tool.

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

The kit's original lab server and its four tools are untouched in `../lab/`.

## What is supplied and what is derived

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

## The two file layouts the preview reads

The preview runs in the browser. The file is not uploaded and not saved.

| Layout | Needs | Example |
|---|---|---|
| Application counts | application name and a device count | `samples/example-application-counts.csv` |
| Device application records | device and application | `samples/example-device-application-records.csv` |

Column headings are matched loosely. An optional date column such as *Report date* is read as the
source time; an export more than eight days old is flagged as the last known state. Regenerate the
sample files with `uv run --frozen python -m deputyguard.smb_fixture samples`.

## Tests

~~~sh
cd app
uv run --frozen pytest
~~~

`tests/test_dg01.py` holds the DG-01 acceptance tests, DG01-01 to DG01-10, and the brand contract.
Two of its checks leave the Python process: a real MCP stdio handshake that calls the four read
tools, and a headless run of the installed Chrome against a loopback server
(`web-tests/browser-check.mjs`), which checks the keyboard path, a 360-pixel screen, every screen
the console links to and that a file preview sends nothing. `tests/test_web.py` runs the preview
module's own tests under Node. Set `DEPUTYGUARD_CHROME` to a browser path if Chrome is not in the
usual place. Without Node or Chrome those tests are skipped and reported as skipped.

The baseline that must stay green, from the repository root:

~~~sh
(cd lab && python3 -m unittest -v && python3 engine.py && python3 destruction.py)
node endpoint-fixtures.mjs
(cd lab && uv sync --frozen && uv run --frozen python smoke.py)
~~~

## What is in this build, and what is not

| Area | State |
|---|---|
| Today, Inventory, agent passport, departure preview, evidence drill-down | Built, read-only |
| Inventory CSV export | Built, on every plan |
| Browser-local file preview | Built |
| REST reads and the four MCP read tools | Built |
| Sample plans (Free, Essentials, Professional, Premium) | Server-side fixtures that explain what a plan includes. Nothing is enforced, charged or hidden. |
| Importing a file into a workspace | Written earlier, switched off. Served only when the app is built with `imports_enabled=True`, which the tests do and the server does not. Planned for DG-02. |
| Quarantine decision model (`deputyguard/quarantine.py`) | A simulation over its own fixtures, written ahead of sequence for DG-04. Not connected to the console, the API or MCP. |
| Requests, transfers, quarantine, retirement, destruction, certificates | Not built. The console lists them as planned and offers no control for them. |
| Sign-in, memberships, billing, notifications, scheduled collection, live connectors | Not built |

Assumptions that a production build would revisit:

- The store is SQLite in memory behind one repository class. Workspace isolation is enforced in
  that class and tested, not by database row-level security.
- A fixture token names a seeded sign-in. It proves nothing about the caller.
- The console is static HTML, CSS and one script module, with no build step and no framework.
- The fixed clock makes the fixtures' freshness reproducible. With the system clock the fixture
  sources go out of date as time passes, which is the correct answer.

## Brand files

`deputyguard/web/lockup.svg` (mark and wordmark), `mark.svg` (the badge, used as the tab icon) and
`mark-mono.svg` (one colour) are vector redraws of the supplied logo in the product's colour
tokens. Values are in `deputyguard/brand.py`. No font or other file is fetched from another server.
