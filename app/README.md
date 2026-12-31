<img src="deputyguard/web/lockup.svg" alt="DeputyGuard" width="300">

**Every agent needs supervision.** AI agent management for IT generalists.

Find the AI your business uses. See what it can do. Turn it off safely when the work is done.

This folder is the DeputyGuard prototype at slice **DG-07**, with the three slices of the regulated
extension, **DG-01C**, **DG-02C** and **DG-03C**, and with what a usability pass with simulated
participants added to all of them. It has ten parts, and the changes from that pass are listed under
[Words, roles and screens after the usability pass](#words-roles-and-screens-after-the-usability-pass).

- **Sample workspaces** (DG-01): read-only, on synthetic fixtures. In five minutes they show a
  generalist why a departing contractor's invoice agent is not safe to dispose of, and why disabling
  the account it runs as would interrupt payroll.
- **Your own workspace** (DG-02): a local operator creates a workspace that is kept on this
  computer, imports files into it by explicit choice, proposes owners, compares imports and, on the
  Essentials sample plan and above, uses groups and a weekly digest preview.
- **Decisions about ownership and access** (DG-03): an owner's or a backup's answer is recorded, a
  keep decision takes a review date, every system on your systems list has an exit plan with its
  gaps named, and, on the Professional sample plan, access is requested, decided by someone other
  than the person who asked and compared with what a source actually lists. Requested, approved and
  actual access are three records that are never merged.
- **Out of service (quarantine), as a simulation** (DG-04): a preview of what stopping a system would involve, a
  draft case that a person confirms, hand-offs recorded for the named administrator of each check,
  reports imported from the system that governs each check, a technical clock and a business clock,
  and a release that is drafted by one person and approved by another. DeputyGuard contains
  nothing itself. No date that passes releases, retires or removes anything.
- **Retirement, as a simulation** (DG-05): a preview of what ending a system for good would involve,
  a draft plan that someone other than its author approves by its digest, hand-offs recorded for
  the named administrator of each check, and reports imported from the system that governs each
  check. Execution, access, data and coverage are four separate answers. What remains is listed
  with who holds it and until when, a hold stops any disposal, and evidence that contradicts a
  retirement opens a new generation and keeps the earlier record. DeputyGuard retires and removes
  nothing itself.
- **Disposal, as a simulation** (DG-06, Premium sample plan): a preview in four lists (dispose of,
  revoke or detach, preserve, cannot verify), a draft case over an exact disposal list, a clearance to
  begin by someone who did not ask for it, a task recorded for each custodian, proof of disposal
  imported from the system that governs each target, a recheck when a recovery window ends, an independent
  sign-off and a **sample** document scoped to one disposal list and one generation. A restored copy or
  new activity reopens the case and supersedes the sample. DeputyGuard disposes of nothing itself.
- **Connectors and pilot preparation, on scripted sources** (DG-07, Essentials sample plan and
  above): five read-only adapters from a fixed catalog, each with a metadata contract that refuses
  anything it does not name. Two read inventory, one reads AI-use signals, and a scheduler and an
  access authority give an out-of-service or a retirement case its own reports, independently of whoever
  made the change. A read that stops short raises a source task and shows nothing as gone. The
  work each connector did is counted in units, and a checklist lists what the fixtures have shown.
  Every source is a script on this computer. No customer system is connected.
- **A regulated sample, read by four roles** (DG-01C): a fictional insurer whose register is
  collected from a paged API fixture and from an approved read-only MCP inventory, then reconciled
  to seventeen distinct systems. A compliance officer asks which of twelve sampled decisions have
  their support on record and gets the same counts over MCP, REST and the console. IT is told that
  preservation is required and nothing about why. Every sign-in in it only reads.
- **Attention and preservation** (DG-02C): counsel's matters and holds, a neutral block for
  everyone else, simulated notification routes with a backup, frozen samples, a case per evidence
  gap and a document request list.
- **Clocks and report previews** (DG-03C): synthetic example rule sets that only counsel
  switches on, a named person's decision on which system a rule set reaches, incidents whose clocks run
  from facts recorded one by one, each due time given in its own zone and in UTC, and previews
  that are never final. Nothing is filed, and no deadline here is legal advice.

It is not a release and not a pilot. It connects to no live system, authenticates nobody, changes nothing outside
its own local data file, bills nothing, sends nothing to a model and issues no certificate: the
one document a disposal case draws is a sample and says so on its first line. The
product name is provisional.

## The next build, first iteration: structure

This is the newest part of the prototype. It follows a review of the whole console and changes where things are, not
what is recorded. The sections from Run it on were written earlier: where one says Today, Groups or People, read
Workbench, the conditions above the Systems table, and Inventory > People or Settings > Access. Every older address
still opens and is replaced by its new home.

- **Navigation.** Workbench, Inventory, Cases, Obligations, Assurance and Reports, with Settings in the footer, in the
  same order for every role and plan. Each section has tabs, shown by permission. The header always names the
  workspace, the person and the role.
- **Workbench.** Every role lands on one page worked out by one read, `GET /v1/me/workbench`: what needs you, what
  waits on others and what you are watching, one alerts strip, the role's own panels and quick actions. One row is one
  object and one ask, with one button. See it at `#/today?as=ins-cco` in a 1100x700 window.
- **Inventory.** One Systems table with a column picker. Conditions are counted chips, and the view lives in the
  address, so a copied link reopens it. People lists everyone named on a system and opens one record per person.
  Coverage states the population, the three measures and the scope table once.
- **One way of saying things.** Every screen writes a date as "Wed 30 Dec 2026, 09:30", in one time zone named once in
  the header. A sample uses its organisation's zone where it states one; your own workspace uses the zone chosen in
  Settings, or this computer's. The API and exported files keep ISO dates. Ages are whole days counted from the as-of
  time. Approved, assessed and reviewed are three separate measures, defined on Inventory > Coverage. People appear by
  name and role. `tests/test_nb_consistency.py` walks every sample role and fails on an ISO date, a raw sign-in key or
  counts that disagree.

Known limits: a row's button opens the object's page, not always the exact control on it. Going back restores your
place until the page is reloaded. The Cases list has no sorting or paging. An ISO date inside imported free text is
shown in the screen's date form, except where the text is an imported name.

## The next build, second iteration: lifecycle

Three workflows can now be followed from the first step to the last on the screens of a workspace of your own, each step
under the sign-in of the role that owns it: proposing and approving a new agent, deciding whether a rule set reaches a
system, and taking missing evidence to an exception case. Every sample is still read-only.

- **A new agent.** A business owner or IT proposes it at `#/propose`. It gets a tier under DeputyGuard's own example
  scheme. Its owner accepts, names a deputy and says where each piece of evidence is kept. Somebody who neither proposed
  nor owns it approves one version until a date. IT records the go-live, and the tier sets the review date. The owner
  attests under their own sign-in. A new version or a material access change puts the approval out of date, and an
  approval never covers something that changed while the approver was reading. What a source found gets one outcome:
  added, not AI, a duplicate or not allowed.
- **A system's record** opens with its facts, where its sources disagree and one next step for the role reading it. Tabs
  hold everything else. The Linked tab lists only what the role may open, filtered by the service.
- **Cases.** Every case opens with its next step: what is due, who does it, and the control when that is you. Rule-set
  decisions are recorded several at a time and checked by a second person. Missing evidence is given to a named person
  with a date; what cannot be supplied becomes an exception case that the risk owner accepts until a date or refuses,
  and somebody who had no part in it records the retest. A workbench row can be handed over, put off or commented on.

Everything here is a person's entry, not verified. A sign-in is a local stand-in with no password. An approval grants no
access, a go-live starts nothing, a reference to evidence is never opened or checked, DeputyGuard sends nothing, and no
decision here is a legal conclusion. Offboarding, retirement and disposal are simulations: nothing is switched off.

Known limits: where nobody holds the risk owner role, the compliance officer records the decision on a risk, even on a
case they opened. A staff list dated by day confirms a transfer only from the day after it was accepted. Gaps in sampled
decisions are assigned from the examination. The tiers, their review intervals and the kinds of evidence are examples of
DeputyGuard's own, not requirements.

`tests/test_nb_lifecycle.py`, `test_nb_agent.py` and `test_nb_casework.py` cover the three parts, and
`tests/test_nb_iteration2.py` what they say to each other.

## The next build, third iteration: practice copies, search and saved views

- **Practice copies.** A sample is read-only. It shows what each role could do, switched off, and offers a practice copy:
  a disposable copy in memory where one person plays every role under that role's real permissions. Each role is a
  separate principal, so nobody approves what they proposed. "Start again" replaces the copy with a fresh one, after
  saying how many entries go. A copy counts against no plan, is on no list of your workspaces and cannot be opened by
  another sign-in. The role switch is a demo control, not authentication. Try it at `#/workbench?as=ins-cco`.
- **Search** (Ctrl+K or Cmd+K) finds systems, people, cases, examinations, decisions, saved views and pages by name or
  reference, and only what the reader may open. What is typed is kept nowhere and is in no address.
- **Pins and saved views.** Up to seven pages, views or records can be pinned in the menu. On paid plans the systems
  table can be saved as a private or shared view. A view keeps the question, not the rows: each reader sees only what
  they may open.

Known limits: practice copies are lost when DeputyGuard stops, and MCP does not reach them. A role that the sample has no
person for is played unnamed. Search looks at names and references only and shows the first 20 results. The check that
keeps a restricted record out of a shared view's name matches whole titles and references, not a paraphrase.

`tests/test_nb_demo.py` and `test_nb_find.py` cover the two parts, and `tests/test_nb_iteration3.py` where they meet.

## The next build, last part: wording

A page opens with one sentence. Its limits, counting rules and disclaimers are in one panel, **About this data**, which
opens from the row above the page and prints in full. Known risks, source gaps, holds, "simulated" beside a control that
could be thought to act, and what a person typed without proof stay on the page itself.

One word is used for one thing in every screen, message and export, and the glossary holds 40 of them. A refused form
names the field by its label, beside the field, and moves to it. A table that is wider than its place says so and keeps
its first column in view.

`tests/test_nb_copy.py` walks every page of every sample sign-in, of a workspace of one's own, of an empty workspace and
of a practice copy, and fails on a second opening sentence, a build note, a dropped word, an internal name or a table
that is cut off without saying so.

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

## Words, roles and screens after the usability pass

Eleven simulated participants used the console with no explanation, a designer answered what they
reported, and every gap that came out of it was then built, simulated or ruled out. This section
says what changed. The sections after it were written slice by slice and still describe each slice.

### The words on screen

The console and the service's sentences now use plainer words. The REST and MCP interfaces keep
their own names for paths, fields and tools (`asset`, `quarantine`, `destruction`, `manifest`), and
the file layouts keep their column names, so nothing that calls them has to change.

| Was | Now |
|---|---|
| Passport | Record ("Open the record") |
| Asset, asset register | System, systems list |
| Baseline | First import |
| Retirement contract | Exit plan |
| Binding, exit action | Connection, how to disconnect it |
| Quarantine, verified quarantine | Out of service (quarantine), confirmed out of service |
| Destroy, destruction case, manifest | Dispose of what it leaves, disposal case, disposal list |
| Reading, receipt | Report from a system, proof of disposal |
| Weighed, counted | Accepted as evidence |
| Potential | Could do, not seen doing |
| Pack, activated | Rule set, switched on |
| Runtime, deployments | The place it runs, places they run |

**Glossary**, under Settings, lists 40 terms with one meaning each and explains each reference series
(DG-, C1 to C7, M1, LR-, INC- and the others).

### What was added

- **People and roles.** A person's name is kept with everything they record. An IT operator adds
  or removes a local stand-in in one role on **People**. Added roles: business owner, board or
  committee reader, records manager, privacy officer, risk owner, data steward and a read-only
  viewer. Someone who drafts a thing cannot approve it. There is no password and no sign-in to
  verify: one person can still pick two stand-ins, and the page says so.
- **Today.** One ranked list of what is waiting, on you or on others, ordered by legal due time,
  holds, consequence, due date and age. Each card says who it waits on, by when, how long it has
  been open and why it carries its level. A business owner answers for their own systems on
  **My systems**. A board reader opens the one-page brief and nothing else.
- **A system's record.** One verdict and a row of eight stages lead the page, drawn by one function so
  that no two screens can disagree. The page is read in parts (Overview, Connections, Activity,
  Exit plan, Evidence, History, Everything) and opens on the task you came for. Every statement
  carries one scale of how firmly it is known: read from the system itself (a scripted connection
  in this build), from an uploaded file, entered by a person and not verified, asked and not
  confirmed, not confirmed, or not known. A person can enter an approval, what stops if it is
  switched off, a version and a link to another system: each is what that person typed, and no script
  revision is read from a source. A leaver has one offboarding record, which starts no case by itself.
- **Adding lists.** Lists are read without staff numbers or system keys. A tool, a person or a
  leaving date can be typed in. Each list has "Where do I get this?" with steps, a request to copy
  and a sample file. What an import left out stays on Today until the whole list is in. **Compare
  plans** shows limits and features only: no price and no purchase.
- **Cases.** Requests opens on what waits on you, with a tab for each kind of case. An
  out-of-service case shows its checks by group, what is still exposed, who each check is with and
  one review date. A hand-off has a message to copy. Under a preservation hold the page says what
  to capture first and records IT's question and counsel's answer. An out-of-service case can cover
  one place a system runs. Its report for a reviewer carries a bundle whose entries each hold the
  hash of the one before, worked out when the bundle is read. A disposal clearance can cover part of a list, carry a condition, be refused or be
  withdrawn before work starts.
- **Retention.** A workspace keeps a retention rule set, record sets for each system and the copies
  someone else holds. A disposal case is blocked while a record set is still kept. The Retirement
  Evidence Record and a sample proof-of-disposal page open as stamped pages for the browser's print;
  no PDF file is generated.
- **Compliance and audit.** Reports is in tabs. A review keeps every sample and reports the one
  relied on, the sampling method is published with a worked example, and a closed exception case
  is retested by someone who had no part in it. Previews draws six documents, among them an
  examiner package and an annual review. An audit room limits an auditor to one review until a date.
- **Legal.** A hold starts at "Not yet sent" and counsel records each step by hand. A hold can
  cover several systems and things outside the inventory. Deadlines draws every date on one axis.
  Every role is told on Today that a legal date exists, and nothing about the incident behind it.
  The outbox holds messages a person copies and sends themselves, with what that person then
  records about them.
- **Kinds of organisation.** Four more read-only samples: a small studio, an investment adviser,
  a clinic group and an electric utility. A new workspace is asked once what kind of organisation
  it is. A workspace can state which lines of business or zones it does not assess, and a system
  inside one leads its verdict with "Not assessed, by choice" and is never shown as clear.

### What is simulated, and what was left out on purpose

- Nothing is sent. A notice, a digest, a hand-off and an outbox message are records in this
  workspace. A person copies the text and sends it themselves.
- A "connected source" is a scripted fixture. A read schedule says when a read is due and a person
  asks for it. No timer runs, and no live system is called.
- Nothing is taken out of service, restored, deleted or disposed of anywhere. Every gate records
  what people decided and what a file or a scripted source reported.
- A fingerprint or a linked bundle shows order and wording as stored here. It is not a signature
  and proves nothing about another system.
- Retention rules, approvals, outside copies, recovery plans, drills and an owner's answers are
  what a person typed. Each is shown as entered by that person and not verified.
- An example rule set is an example nobody's lawyer has reviewed. No output is a legal conclusion.
- Not built, because this prototype rules them out: a live connection to any system, real
  authentication, sending anything, and public hosting.

### What a second walk-through found and what was corrected

The finished console was walked through a second time by the same simulated readers. Seven things
met in that walk-through, or while preparing it, were wrong in a record or a page a person would
sign, print or send. Each was corrected with a test that failed first (`tests/test_gap_wiring.py`,
`tests/test_gap_legal.py`):

- A retirement plan that was rejected is recorded as rejected. It was written as approved by the
  person who rejected it, and the system's stage moved to "Being retired".
- When one of two holds with the same reference on a system is released, the release notice says
  the other is still in force. The block itself never lifted; the notice said the reference was
  released.
- A custodian typed with no place named is refused in the form, which says why. The hold was
  placed without them.
- Text that is too long is refused with its length and the limit. The answer was "note is not
  valid", and five reason fields declared 400 characters where the service accepts 300.
- An incident with no rule set answers the risk-assessment question plainly. The service failed
  behind the page.
- "Since you last looked" on Today counts what others recorded by subject, in plain words, and
  leaves out what the reader may not open.
- Who answers for a system. `GET /v1/agents` keeps `owners` as the systems list names them and
  adds `answers`: the person whose acceptance is recorded here, in front of the name on the list,
  with the staff list's word for them. The one-page brief, Today, the Inventory owner column and
  the map read it. A person who has left is shown as having left and answers for nothing, so that
  system counts as having no accountable owner.

The rest of what the second walk-through found is not built.

## Five-minute walkthrough

1. Open <http://127.0.0.1:8017/> and choose **Look around a sample instead**. The orange *Sample data*
   line names the workspace and its plan on every screen.
2. **Today** opens with one sentence naming the first decision: Morgan Ellis, a contractor, leaves
   on 2027-01-01 and is named on three systems. Choose **Preview the departure**. The coverage line
   is further down, under *What we can and cannot see*: *81 of 94 managed devices reported. We
   don’t know what ran on the other 13.*
3. The **departure preview** leads with the blocker and the next action. No check is confirmed for
   Invoice Assistant: an external schedule can still start it, laptop FIN-14 has not reported, and
   the delegated-access export is out of date. Under *Do not turn off*, Finance Automation is the
   account that Payroll Runner and Invoice Assistant both use. Press Esc or **Close preview** to
   return to where you were.
4. Open **Invoice Assistant** for its record. The systems list shows it as removed on 2026-12-22, and
   it ran on 2026-12-24: a removed row is an observation, not a verdict. Read the three questions
   in order.
   - *What can it do?* What it could reach, each route labelled, with what has been seen in use.
   - *What did it do?* Observed actions only.
   - *What else would break if removed?* Payroll Runner is an affected survivor. The original
     invoice files and the shared finance index are listed under *Keep in place*.
5. **How to turn this off** shows *Confirmed out of service (quarantine)* and *Dispose of what it leaves* both blocked, with a table of what
   is missing, which source would settle it, how far that source reaches and who is next.
6. Change the sample sign-in to **Same evidence · Premium plan**. The plan changes what is included.
   It does not change what the evidence says: both stay blocked on the same nine items.
7. **Inventory → Applications**: Perplexity is one decision with six device records. Microsoft 365
   Copilot is reported by count only, so no device is invented for it. **Automations and agents**:
   the reconciliation script carries an AI SDK and is labelled *AI capable*, nothing more; Payroll
   helper has a confirmed model response and is labelled *AI use observed*.
8. **Add information → Check one file in this browser** and choose
   `samples/example-application-counts.csv`. The preview lists
   recognized columns, ignored fields, the source time and rejected rows. **Clear preview** forgets
   it. `samples/untrusted-names.csv` shows hostile cell text rendered as plain text. A sample
   sign-in cannot import, so the file goes nowhere.
9. Change the sign-in to **Separate organization**. It has its own Invoice Assistant with the same
   external ID and name, and nothing from the sample workspace.

## First run, roles and pictures

This part of the console came out of simulated first-time sessions: eleven invented people, from an
office manager setting the tool up to a utility's internal auditor, each given no explanation and a
real browser. What they could not find or did not believe shaped these screens. None of it changes
what the service decides. It changes what is shown first, to whom, and in what form.

**Start.** `/` says what the product is for, asks for one thing (a workspace name) and shows live
figures from the sample beside it, with links that open a sample as IT, compliance, counsel or
internal audit. There is no password to invent, because there is no authentication in this build:
the sign-in is a local stand-in, and the screen says so.

**Add your lists.** After the name, one screen takes every list at once: drop or choose several CSV
files and each is recognised, counted and dated in the browser. Nothing is sent until **Import** is
pressed. If the plan does not fit (two inventory lists where the plan keeps one, thirty computers
where it covers twenty-five) the screen says so before the import and asks which to keep. A list
that is left out is named afterwards with the AI tools it would have shown, and is never dropped
silently.

~~~text
1. Open http://127.0.0.1:8017/ and type a name. Press Create workspace.
2. Choose these five files together from app/samples/:
   workspace-1-devices-week-1.csv  application-summary.csv  workspace-4-staff-roster.csv
   workspace-5-asset-register.csv  workspace-7-access-week-1.csv
3. The Free plan keeps one inventory list: choose which. Press Import.
4. Today opens with what was found, what it was counted from and what was left out.
~~~

**Today, by role.** The same page is arranged for whoever is looking: a first-visit card says what
this role can and cannot do here, one sentence says what matters most, *Everyone should know* shows
holds (by reference, never by a matter's title) and legal dates to every role, and one queue is
split into *Waiting on you*, *Waiting on others* and *Everything*. Compliance, counsel and audit
also get the work that sits in the records without a notice: evidence gaps with no exception case,
outstanding documents, custodians not yet confirmed and dates that are running. A sign-in is a
role, not a person, so work that names a person is listed as theirs. The arrangement grants
nothing: every list is what that sign-in may already read.

**Pictures, each with a table.** A record has a row of eight stages (proposed, assessed, approved, in service, under
review, out of service, retired, disposed) and a map of what starts the system, what it runs as and what it can reach.
**Inventory → Map** draws people, systems, accounts and what each can reach for the whole workspace.
A decision trace is drawn as lineage, a hold shows each custodian in three steps (asked,
acknowledged, confirmed by its own system), and dates are a strip in order of urgency. Every
picture has a **Table** button that shows the same facts, and on a narrow screen the table comes
first. The drawings are inline SVG built by `deputyguard/web/viz.js`, which reads nothing and
reaches nothing.

**One-page brief.** `#/brief` is a single page for someone who will never open the console: what
was found, who answers for what, what needs a decision, what is restricted, what it was counted
from and what it does not show. The browser prints it. The service produces no file and sends
nothing.

**Several workspaces.** A sign-in that works in more than one workspace is asked which, worst
first, and the choice is carried in the address and named at the top of every screen.

What this is not: there is still no account, password, invitation or email in this build, and the
plan limits are unchanged. The role arrangement is presentation. Authorisation is decided on the
server exactly as before.

## Your own workspace (DG-02)

The `samples/workspace-*.csv` files are numbered in the order used. This section uses the first
six. The headless browser test drives steps 1 to 7 and 11 with the same files; the service tests
cover the plan changes.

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
4. Import `workspace-4-staff-roster.csv`, then `workspace-5-asset-register.csv`. The systems list names
   no export date, so the import card asks for one. It starts at the day the file was last changed,
   never later than the server's own date.
5. **Today** now lists the automation whose owner has left and the one with no owner. Open
   **Timesheet reminder**, and under **Proposed owner** choose Ana Ruiz and **Propose this owner**.
   The item moves to *Waiting on acceptance* and stays open until their answer is recorded (next
   section). A proposed owner restores or grants no access.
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

## Requests, ownership and contracts (DG-03)

This continues in the workspace from the section above, with `workspace-7`, `-8` and `-9`. The
headless browser test drives steps 2 to 8 with the same files.

1. From a terminal, put the workspace on the Professional sample plan and add the reviewer sign-in.
   A reviewer reads the workspace and decides requests, and takes none of the plan's places.

   ~~~sh
   uv run --frozen python -m deputyguard.admin workspaces
   uv run --frozen python -m deputyguard.admin plan <workspace-id> Professional
   uv run --frozen python -m deputyguard.admin grant <workspace-id> reviewer reviewer
   ~~~

2. Import `workspace-7-access-week-1.csv`. An access export says what each system is permitted to do
   to which resource. This first one is the first import.
3. Open **Timesheet reminder**. Its **Exit plan** is *Missing*, with nine named gaps.
   Under **Ownership**, record Ana Ruiz's answer: say how she confirmed it, give the date of the next
   review and choose **Record acceptance**. You record it on her behalf and the record names you.
   The item leaves *Waiting on acceptance*. No access moved. Then open **Record the contract**, name
   who confirms that it has stopped, answer what starts it and what happens to its data, give an
   way to disconnect it for each connection and record it. The gaps fall to the one that is left: no backup.
4. **Requests → Draft a request**. Choose Timesheet reminder, resource `hr-timesheets`, *Write*, a
   purpose, an end date, who will confirm removal and the way to disconnect it. **Save draft**. The request
   shows three columns: *Requested*, *Approved* (nothing) and *Actual* (not in place). **Send for
   review**. You asked, so you are offered no decision, whatever role you hold.
5. Import `workspace-8-access-week-2.csv`. It lists a way for the reminder to send to *Outside
   recipients*, which nobody asked for. The request is now *Invalidated*, with the reason, and Today
   lists both the new access and the dead request. The reviewer sign-in is offered nothing to press
   on it: the reviewer was never shown that access.
6. On the record, **Review this change**: record that removal was asked for, or refer it to
   someone. Today moves it to *Waiting on a review*. It stays open until a source shows the access
   gone, or a reviewer accepts it until a date. An acceptance is a recorded decision, not evidence
   that the access is safe.
7. Draft the request again and send it for review. Change the sign-in to **Approver** and
   **Approve**. The state is *Approved*, and *Actual* reads *Approved is not the same as in place*.
8. As the operator, import `workspace-9-access-week-3.csv`. *Actual* now reads *In place as
   approved*, because a source lists it. Listed is not the same as used.
9. Set the plan back to `Free`. Every request stays readable and a material change still
   invalidates a pending one. Nothing new can be drafted or decided, and **Requests** says so with
   nothing to press.

An approval grants nothing and an import grants nothing. DeputyGuard changes no access anywhere:
it records what was asked and decided, and reads what a source reports.

## Out of service (quarantine) (DG-04)

Out of service (quarantine) takes an automation out of service without removing it: what starts it is stopped, its
access is contained, and everything is kept so that it can come back. In this build it is a
**simulation**. DeputyGuard stops and contains nothing. A case is a list of checks, the hand-offs
you record for whoever can make each change, and reports you import from the system that governs
each check. A check is *Confirmed* only by a current report from that system. A request, an
acknowledgment, a ticket and your own word never count.

This continues in the workspace from the sections above, on the Professional sample plan with the
reviewer added, using `workspace-10` and `workspace-11`. The headless browser test drives the same
screens on a second pair of systems.

1. Open **Invoice matcher**. Under **Record the contract**, answer *A schedule* for what starts it
   and `Finance Automation` for what it runs as, name Cy Okoro as the person who confirms it has
   stopped, and record it. A source shows neither fact, so a person has to say.
2. On the record choose **Preview taking it out of service**. Four panels say what would stop now, what is
   preserved, which other services are affected (Timesheet reminder shares the staff directory) and
   what cannot be verified yet (access already handed out can outlive the change). Below them are
   the seven checks and the system that has to confirm each. Looking records nothing.
3. **Draft a case**: give a reason and choose Ana Ruiz as the person who decides. Its owner has
   left, so nobody is assumed. **Save draft case**. A draft hands nothing off.
4. **Confirm this plan**. The case is *Open* and reads *Out of service asked for · 0 of 7 confirmed*.
   Each check now has one hand-off control. Record one: the headline does not move, because a
   hand-off confirms nothing.
5. Under **Import system reports** choose `workspace-10-quarantine-readings-1.csv` and import it. The
   case reads *Partly out of service · 5 of 7 confirmed*. Two checks are still open, and the technical
   clock says the earliest the access check can be confirmed: 15:00, an hour after the identity
   provider stopped handing out new access.
6. Stop the server and start it again an hour and ten minutes later, by the fixtures' clock:

   ~~~sh
   DEPUTYGUARD_CLOCK=2026-12-28T15:10:00Z uv run --frozen deputyguard-api
   ~~~

   The case is as you left it. Nothing was confirmed by the time passing. Import
   `workspace-11-quarantine-readings-2.csv`: the resource owner reports past the bound and the
   other service's owner reports it healthy. The case reads *Out of service · confirmed for the checks in its plan*,
   a verification record is listed under **Records**, and **Kept, and what remains** names a hold
   and a recoverable backup copy with who holds each.
7. **Draft a release plan** with how the reason was resolved and the owner who accepts it. You
   drafted it, so you are offered no decision. Change the sign-in to **Approver** and **Approve the
   release plan**. The steps are listed in order, what starts it last. The case counts as released
   only when reports taken after the approval show the downstream systems, the first cycle and
   the other service all passed; a failed one sends it back to containment review.
8. Or leave it. When the review date passes, Today lists the case as overdue and names who decides.
   Nothing is released or removed. **Extend the review** takes a reason, a date and an accountable
   person; **Close this case** stops tracking it and leaves every control as it is.

Every step in the preview and every check on a case says how it is reversed. **Download status
(text)** gives the case as a short report: what is confirmed, what is still open, which other
services were checked, what remains, what can be done next, and how many required checks still
stand between the case and any later disposal. The same text is the `status_report` field over REST
and MCP.

On the Free and Essentials sample plans the same screens work as a checklist: reports are shown as
*Reported*, the case reads *not independently verified* and no verification record is issued. A
contradiction, another service that failed its check and everything known to remain are shown on
every plan. Free keeps one case at a time.

A reports file has one row per report:

| Column | Meaning |
|---|---|
| Check | The check's reference on the case, such as `C4`. Empty for a row about the case as a whole. |
| Source | The system that reported it. It counts for a check only if it is the system named for that check. |
| Kind | `state` (the default), `change`, `block`, `unobservable`, `acknowledgment`, `denied`, `succeeded`, `copy`, `possible_copy`, `queued`, `hold`, `residual` or `release_check`. |
| Result | What it reported, such as `paused`, `blocked`, `contained`, `healthy` or `failed`. |
| Occurred at | When, in ISO 8601 with a timezone. |
| Covers through | How far the report reaches. An access check with old access still valid needs this to pass the bound. |
| Until, Item, Attributed | A review or recheck date; what a hold, a copy or queued work is about; `yes` if activity is tied to this system by a run-specific identifier. |

## Retirement (DG-05)

Retirement ends an automation for good: what starts it and what it runs on are removed, its access
is removed, and everything it leaves behind is decided. In this build it is a **simulation**.
DeputyGuard removes nothing. A case is a plan, an approval of that exact plan by someone who did
not draft it, the hand-offs you record for whoever can make each change, and receipts you import
from the system that governs each check.

A case never gives one answer where there are four:

| Answer | What it says |
|---|---|
| Execution | Whether every path that could start or run it is confirmed ended. |
| Access | Whether every access path is confirmed removed, including access already handed out. |
| Data | Whether everything declared as left behind is gone, transferred, or kept under a named custodian. |
| Coverage | Whether every system named in the plan has reported. Silence is not a result. |

This continues from the quarantine section above, steps 1 to 6, with the server still started at
15:10 by the fixtures' clock, using `workspace-12` to `workspace-15`. The headless browser test
drives the same screens on a second system.

1. Open **Invoice matcher** and choose **Preview a retirement**. Four panels say what ends for
   good, what is left behind to decide, which other services are affected and what cannot be
   verified yet. The second panel lists what the out-of-service case already keeps: a run history
   under a hold and a backup copy. Seeing them is not declaring them. Looking records nothing.
2. **Draft a retirement case**: give a reason and choose Ana Ruiz as the person who decides. **Save
   draft case**. The case is *DG-1043*, a draft with seven checks and no hand-off control.
3. Under **Import system reports** choose `workspace-12-retirement-declared.csv` and import it. It
   declares the run history and the backup copy, which no connected source lists. Each becomes a
   check, so the plan now has nine and a new digest.
4. You drafted the plan, so you are offered no approval. Change the sign-in to **Approver**, open
   the case from Requests and **Approve this plan**. Change back to **Operator**: each check now
   has one hand-off control. Record one. The headline does not move, because a hand-off confirms
   nothing.
5. Import `workspace-13-retirement-receipts-1.csv`. The case reads *Retirement incomplete · 5 of 9
   confirmed*. The four answers say why: execution is stopped within scope, access is not yet
   known, data needs a decision and coverage is incomplete.
6. Stop the server and start it again later, by the fixtures' clock:

   ~~~sh
   DEPUTYGUARD_CLOCK=2026-12-28T16:30:00Z uv run --frozen deputyguard-api
   ~~~

   Nothing was confirmed by the time passing. Import `workspace-14-retirement-receipts-2.csv`: the
   resource owner reports past the lifetime of access already handed out, the other service's
   owner reports it working, the records authority places a hold on the run history and confirms
   it is held, and the backup system reports the copy still recoverable with who holds it and when
   it is looked at again. The case reads *Retired · confirmed for the checks in its plan · 2 items remain*. A
   Retirement Evidence Record is listed under **Records**, and **What remains** names the hold and
   the recoverable backup. It is not signed off as finished while something remains, and nothing
   on the page says erased.
7. To see a recurrence (leave this step until the end of the destruction walkthrough below, if you
   mean to do that one: it reopens both cases), start the server again at
   `DEPUTYGUARD_CLOCK=2026-12-28T18:00:00Z` and import `workspace-15-retirement-activity.csv`: the scheduler reports a run attributed to the
   system after it was retired. The case reads *Activity returned after retirement. We reopened
   DG-1043 and preserved the earlier record.* It is generation 2, the earlier record is marked
   superseded and kept, and the plan has to be approved again before anything is handed off.

Things worth trying on a case:

- A receipt from a system that does not govern the check is listed as *Not counted*, with the
  reason. So is an acknowledgment, and an attestation offered for a check that takes a report.
- A receipt with `Kind` `unobservable` makes the check *Cannot be read*. That is never an absence.
- A hold on something left behind stops every hand-off for it, a retry included, and only the
  system that placed the hold can lift it. Two holds on one item are lifted one at a time.
- A review date that passes on something that remains marks it overdue on the case and on Today,
  and asks the person who decides. Nothing is assumed gone and nothing is accepted by default.
- While a system has a retirement case, no new access request for it can be approved.
- **Download status (text)** gives the case as a short report, the same text as the
  `status_report` field over REST and MCP.

On the Free and Essentials sample plans the same screens work as a checklist: receipts are shown as
*Reported*, a finished case reads *Checklist complete*, and no Retirement Evidence Record is
issued. Holds, a contradiction, another service that was affected and everything known to remain
are shown on every plan. Free keeps one retirement checklist being worked at a time.

A receipts file has one row per receipt:

| Column | Meaning |
|---|---|
| Check | The check's reference on the case, such as `R4`. Empty for a declaration and for activity. |
| Source | The system that reported it. It counts for a check only if it is the system named for that check. |
| Kind | `state` (the default), `change`, `inventory`, `unobservable`, `acknowledgment`, `hold`, `hold_released`, `residual`, `transfer`, `item` (a declaration), `succeeded`, `denied` or `restored`. |
| Result | What it reported, such as `removed`, `detached`, `revoked`, `held`, `recoverable` or `transferred`. For an `item`, what kind of thing it is: `credential`, `local_copy`, `entries`, `memory`, `transcripts`, `export`, `backup` or `other`. |
| Occurred at, Covers through | When, in ISO 8601 with a timezone, and how far the report reaches. An access check with old access still valid needs the second to pass the bound. |
| Until, Custodian, Basis | For a hold, a transfer or something still recoverable: its review date (within 90 days), who holds it and on what basis. |
| Evidence, Attested by, Excludes | `observation` (the default), `confirmation` or `attestation`. An attestation says who attests and what the statement leaves out, and never shows that something was removed. |
| Item, Items, Owned, Survivors | The name of a declared item; and for entries in a shared store, lists of identifiers separated by semicolons: its own, everyone else's, and what a complete inventory found. |
| Generation, Operation, Attributed | The version a report is about, a provider's operation identifier, and `yes` if activity is tied to this system by a run-specific identifier. |

## Disposal (DG-06)

Disposal gets rid of what a retired automation leaves behind: its definition and versions, what
starts it, its own entries in shared stores, its copies and its backups, and ends its use of the
accounts and access it had. In this build it is a **simulation**, on the Premium sample plan.
DeputyGuard disposes of nothing, calls no system and holds no credential. A case is a disposal list, a
clearance of that exact disposal list by someone who did not ask for it, a task you record for whoever
can dispose of each target, proof of disposal you import from the system that governs each target,
and a second person's sign-off.

Four things are kept apart on purpose:

| | What it is | What it is not |
|---|---|---|
| Clearance | Leave to begin, given for one disposal list digest, for seven days. | Proof of anything. A cleared case reads *nothing is disposed of yet*. |
| Task | A record of who was asked to dispose of what. Nothing is sent. | A receipt. |
| Receipt | What the governing system reported, with its own reference, read after the clearance and brought in within a day. | A person's word, a request, or a date passing. |
| Sample | A document naming the disposal list, generation, methods, receipts, times, approvals, exclusions and what was kept. | A certificate, a legal conclusion, or a statement about anything outside its scope. |

A preview and a case sort everything into four lists:

- **Dispose of**: disposed of by its custodian, in the custodian's own system.
- **Revoke or detach**: only this system's use ends. A shared account or a business folder stays.
- **Preserve**: source business records, shared infrastructure, anything under a hold, and what
  another service still needs. A service that shares something with it is read again at the end.
- **Cannot verify**: copies nobody declared, other entries in a shared store, and whatever a shared
  model learned. Deleting an agent says nothing about a shared model's weights, and the case says so.

This continues from the retirement section above, after its step 6 and before its step 7, with the
server last started at 16:30 by the fixtures' clock, using `workspace-16` and `workspace-17`.

1. Put the workspace on the Premium sample plan, from a terminal:

   ~~~sh
   uv run --frozen python -m deputyguard.admin plan <workspace-id> Premium
   ~~~

2. Open the retirement case *DG-1043* and choose **Disposal preview**. The checkpoint reads
   *verified*, from the out-of-service case. Nothing is restarted to repeat a check. *Preserve* starts
   with the invoice run history, which is under a hold; *Dispose of* includes the backup copy, which
   the retirement case reported recoverable. Looking records nothing.
3. **Draft a disposal case**: give a reason and **Save draft case**. The case is *DG-1044*. You
   asked for it, so you are offered no clearance and no task: only a way to stop it and its status
   to download.
4. Change the sign-in to **Approver**, open the case from Requests and **Clear this disposal list to
   begin**. The case reads *Cleared to begin · nothing is disposed of yet*. Change back to
   **Operator** and record a task for each target. The count of receipts does not move.
5. Stop the server and start it again at `DEPUTYGUARD_CLOCK=2026-12-28T18:00:00Z`. Import
   `workspace-16-destruction-receipts-1.csv`. Each system reports its own target gone, the archive
   reports the backup isolated and restorable until 16 January, and the other service that uses the
   shared account reports it is working. The case reads *Blocked · Invoice run history is under a
   hold and cannot be disposed of*, and **Can still be recovered** shows the backup with **19 days
   remaining**. Under **The sample document** the page lists why none is drawn.
6. Start the server again on day 19, `DEPUTYGUARD_CLOCK=2027-01-16T18:00:00Z`. The date passing
   disposed of nothing and proved nothing: the backup reads *Recheck due*. Import
   `workspace-17-destruction-receipts-2.csv`, in which the archive reports the copy purged. The
   backup is now reported gone. The clearance has lapsed in the meantime, so the reviewer clears
   the disposal list again. Signing is still refused: the record under a hold is still there, which is
   what a hold is for. No sample is drawn.
7. Now do step 7 of the retirement section: import `workspace-15-retirement-activity.csv` on the
   retirement case. Activity attributed to the system reopens *DG-1043*, and *DG-1044* with it, as
   generation 2. No earlier receipt counts for it, and nothing can be cleared until the system is
   verified retired again.

To see a sample drawn, use a case with no hold, as `tests/test_dg06.py` does on a second system. A
reviewer who did not ask for the case signs once every
target has its receipt and every preserved service has been read afterwards. The sample's first
line is *SAMPLE ONLY*, it can be downloaded as text or JSON, and its validity is *current* until
something supersedes it.

Things worth trying on a case:

- A receipt with no reference, from a system that does not govern the target, read before the
  clearance or brought in more than a day late is listed as *Not counted*, with the reason. So is
  an attestation.
- A receipt that says a preserved service failed stops the case: *Another service was affected*,
  and no further task is recorded.
- A hold placed on a target after clearance stops its task, a retry included. Counsel's hold
  (DG-02C) stops every task and every clearance for the system it covers, and says only that
  preservation is required.
- `restored` on a signed case, or activity attributed to the system, opens a new generation. The
  earlier sample is kept, marked *superseded*, and never edited.
- **Stop this case** cancels a case before anything is disposed of, records a *partial disposal*
  afterwards, and is refused while a task is out with no receipt.
- Put the workspace back on Professional. The case stays readable, with every warning and the
  earlier sample. Nothing more is drafted, cleared, handed off or signed, receipts can still be
  imported so that work already handed off is reconciled, and the page says monitoring has ended.

Every plan can read the preview and any case that exists. Only Premium drafts, clears, records
tasks and signs. No reviewer in the workspace means no clearance and no sign-off, however small the
workspace is. A reviewer takes none of the plan's places.

A destruction receipts file has one row per receipt:

| Column | Meaning |
|---|---|
| Item | The target's name on the disposal list, or its reference, such as `M4`. |
| Source | The system that reported it. It counts only if it is the system named for that target. |
| Kind | `state` (the default), `inventory`, `unobservable`, `restored`, `succeeded` or `denied`. |
| Result | What it reported, such as `deleted`, `purged`, `removed`, `detached`, `revoked`, `isolated`, `recoverable` or `healthy`. |
| Occurred at | When the system observed it, in ISO 8601 with a timezone. It has to be after the clearance. |
| Reference | The system's own receipt or ticket reference. A receipt without one is not counted. |
| Until | For a copy that can still be recovered: the day it ages out. A recheck is due that day. |
| Evidence, Attested by, Excludes | As for retirement. An attestation never shows that something is gone. |
| Items | For entries in a shared store: the identifiers a complete inventory found, separated by semicolons. |
| Attributed | `yes` if activity is tied to this system by a run-specific identifier. |

## Connectors and pilot preparation (DG-07)

A connector is an adapter from a fixed catalog that reads one source and nothing else. In this build
every source is a **scripted fixture**: a JSON file on this computer that says what the source
answers and from when. DeputyGuard reaches no network address, holds no credential and calls no
tool that a server lists. Nothing here reads by itself: every read is one you ask for.

| Connector | Reads | Able to |
|---|---|---|
| Model registry (API) | Systems and the deployments the registry lists, page by page. | Read. |
| Approved MCP inventory | One approved inventory resource. The server's tool listing is compared with the one on record. No listed tool is called. | Read. |
| Job scheduler | Whether the schedule that starts a system is enabled, paused or removed. | Read, and verify a case's trigger check as *Scheduler*. |
| Access authority | Whether a system's identity and access are present, contained or detached, and how far that report reaches. | Read, and verify a case's identity and access checks as *Resource owner*. |
| Endpoint signal export | Installed, started, attempted and completed signals, with no content. | Read. |

No connector restricts, pauses, releases or disposes of anything, and none is offered as an MCP tool.
Each has a contract: an item with a field the contract does not name, such as a prompt, a script
body or a `trusted` flag, is refused whole and nothing of it is kept. Whether a signal is trusted
comes from who produced it, never from a field on the event.

Connecting, reading and collecting for a case are part of the Essentials sample plan and above.
Looking at the catalog and disconnecting are on every plan.

### Read three sources, then see one stop short

This uses an operator workspace on the Essentials sample plan or above and the scripted sources in
`samples/`. What a source answers is set from a terminal and no other way: no request can say what
a source holds.

~~~sh
uv run --frozen python -m deputyguard.admin workspaces
uv run --frozen python -m deputyguard.admin source <workspace-id> registry_api samples/source-registry.json
uv run --frozen python -m deputyguard.admin source <workspace-id> mcp_inventory samples/source-mcp-inventory.json
uv run --frozen python -m deputyguard.admin source <workspace-id> endpoint_signals samples/source-endpoint-signals.json
~~~

1. Open **Settings**. Under **Connectors** there are five cards, each tagged *Read only*, each
   saying what it reads, what it never collects and how to disconnect it. All read *Not connected*.
2. **Connect** the model registry. It reads *Connected · never read*: connecting reads nothing.
   **Read now**. It reads *Complete*, and **Inventory** has three more systems, each with one
   deployment the registry lists.
3. Connect and read the approved MCP inventory and the endpoint signal export. Inventory gains two
   more systems. **AI-use signals** lists five products or workloads. An assistant installed on
   two devices and started on one is *Could be in use, not seen*. So is a script that declares an SDK, and a
   tool list that was read. A nightly job whose one completed response was reported twice is
   *Observed use* and counts once. An event from a producer nobody approved is *Not counted*. None
   of them is a confirmed agent, and no device that sent nothing is called clean.
4. **Connector workload** counts what each connector did: reads, requests, pages, items and bytes.
   These are units of work. No rate is held anywhere in this build.
5. Stop the server and start it a day later, by the fixtures' clock:

   ~~~sh
   DEPUTYGUARD_CLOCK=2026-12-29T14:10:00Z uv run --frozen deputyguard-api
   ~~~

   Read the registry again. Its second page does not arrive: *Incomplete · a page did not arrive ·
   last complete 2026-12-28 14:00 UTC*. A **source task** is on the same screen and on **Today**.
   All five systems are still on your systems list. The registry's three deployments are counted as
   *unknown*: not observed today, and not gone.
6. Read the MCP inventory again. Its server now lists a third tool, so the read is incomplete and a
   second task asks someone to look at what changed. No tool was called. **Approve the new
   listing**, read again, and that task closes. The registry's stays until a read reaches the end.
7. **Pilot preparation** lists six facts about these fixtures and marks each *Shown in fixtures* or
   *Not shown*. The last, a named customer integration, is never shown: none is enabled in this
   build, and each would need separate permission first. The list is not a readiness decision.
8. **Disconnect** a connector. What it read stays with its own dates and is stale from then on.
   Nothing is treated as deleted and no case is released.

### A scheduler and an access authority read an out-of-service case

This is the *Out of service (quarantine)* walkthrough above with two of its reports arriving from connected sources
in place of a file. Start with the case open at its step 4, *Out of service asked for · 0 of 7
confirmed*, on the Professional sample plan with the server's clock at the fixtures' fixed time.

~~~sh
uv run --frozen python -m deputyguard.admin source <workspace-id> scheduler samples/source-scheduler.json
uv run --frozen python -m deputyguard.admin source <workspace-id> access_authority samples/source-access-authority.json
~~~

1. Under **Settings**, connect the job scheduler and the access authority.
2. Open the case. A **Connected sources** card offers **Collect reports from connected sources**.
   Press it. The scheduler reports the schedule paused, so the trigger check is confirmed: *1 of 7
   confirmed*. The access authority still lists the access, so that check stays open with the
   reason *Resource owner reports present*. A report that disagrees is kept and shown.
3. Import `workspace-10-quarantine-readings-1.csv` as in the Out of service (quarantine) walkthrough: *5 of 7
   confirmed*. The identity provider's record that it stopped handing out access still arrives by
   file. A connector reports a state, never that a change was made.
4. Restart an hour and ten minutes later (`DEPUTYGUARD_CLOCK=2026-12-28T15:10:00Z`) and collect
   again. The access authority now reports the access contained, past the life of access already
   handed out: *6 of 7 confirmed*. Its report counts because it comes from the system that governs
   the check and not from whoever made the change.
5. Import `workspace-11-quarantine-readings-2.csv`. The case reads *Out of service · confirmed for
   the checks in its plan*, and under **System reports** each one says whether it was imported as a file or read by a
   connector.

The same control is on a retirement case, where the scheduler's and the authority's reports count
for the checks their systems govern. A file cannot claim to have come from a connector: a row or a
request that says so is refused.

### What a scripted source looks like

~~~json
{"spec": "deputyguard.fixture-source/1", "connector": "scheduler",
 "frames": [{"from": "2026-12-28T14:00:00Z",
             "pages": [[{"kind": "schedule", "id": "SCH-2291", "asset": "A-1",
                         "state": "paused", "observed_at": "2026-12-28T14:00:00Z"}]]}]}
~~~

A frame says what the source answers from a moment on. It can also leave a page out
(`"missing": [2]`), refuse the read (`"fault": "denied"`), expire or repeat its place in the listing
(`"stale_cursor"`, `"repeat_cursor"`) and, for an MCP inventory, name the tools its server lists.
The script stands in for the outside world. It is not something a read kept.

## The regulated sample (DG-01C)

IT stays the operator. This slice adds three readers of the same evidence: a compliance officer, a
counsel and an auditor. It is a **fixture demonstration**. The insurer, its people, its systems,
its decisions and its legal matter are invented, nothing here is a control in production, no row of
any audit register is treated as met, and no answer is a legal conclusion.

It proves both directions of MCP, and they are separate connections:

- **Collecting.** DeputyGuard is the MCP client. At start it reads one approved resource,
  `inventory://deployments`, from a local fixture server named `release-archive`, beside a paged
  API fixture standing in for a model registry. It lists the server's tools to record their names
  and a digest of their schemas, and it never calls one. A server with another name, a resource
  that is not listed, an item outside the contract or a page that does not arrive leaves the source
  incomplete, and an incomplete read clears nothing found before. No REST route and no MCP tool can
  start a collection or name a server, a resource, a URL or a path.
- **Answering.** DeputyGuard is the MCP server. An approved assistant acting for the compliance
  officer calls `evidence_gaps` and is given the same counts as the REST route and the console,
  with evidence references the caller may open. Permissions and restrictions are applied before
  anything is counted, so nothing an assistant receives can be worked back into what was withheld.

| Sign-in | Role | Reads beyond the inventory |
|---|---|---|
| `ins-it` | IT operator | Nothing more. Sees that preservation is required, with a routing reference. |
| `ins-cco` | Compliance officer | Review population, sampled decisions, decision traces. |
| `ins-counsel` | Counsel | The same, and the matter behind a restriction. |
| `ins-audit` | Internal audit | Review population, sampled decisions, decision traces. No matter. |

### Five-minute walkthrough

1. Start the server as in *Run it* and choose **Regulated sample · compliance officer**.
2. **Reports → Compliance workspace → EX-17.** The population reads *17 distinct systems*:
   fourteen in use, one in development and two retired, with eighteen deployments counted apart.
   Two systems are listed by both sources and counted once. Three are not in the model registry
   today and come from the archive; they are named. The sources behind the count are listed with
   how far each is complete.
3. Below it, the sample reads *9 of 12 sampled decisions have the support that was asked for*,
   then *Vendor score revision missing · 2* and *Notice reference missing · 1*. There is no rate
   and no score. Each incomplete decision names what is missing and who could supply it.
4. Open **UWD-0977**. The trace reads *Cannot reconstruct*: the decision was issued by Quote
   Assistant, which is retired now and was the issuer then, and the outside score's revision is
   not on record. Nothing is filled in. Open **UWD-0412** to see a decision whose links are all on
   record, as references to where each record is kept. The reason's words are not held here.
5. **Inventory → AI use.** One script could call a model, one nightly job was seen calling one,
   and four documented agents were seen doing both that and looping over tools. Six installations
   of a desktop assistant are one application under **Applications**, not six agents. Personal and
   unmanaged devices are listed as outside coverage, with no claim about them.
6. **Settings.** *Collected sources* shows both collections, what the archive server says of
   itself, three tools advertised and two bound to a deployment, and the line that a listed tool is
   not an agent.
7. Switch to **Regulated sample · IT operator** and open **Quote Assistant** in the inventory.
   Under *Disposal restrictions* it reads *Preservation required. Contact Legal.* with reference
   `LR-235DF3`, and a copy that can still be recovered. Reports offers no review and no matter,
   and `/#/matters` answers *Not available*.
8. Switch to **Regulated sample · counsel**, then **Reports → Legal matters and holds**. Only this
   sign-in sees the matter's title and what it holds.

Renewal Pricing Assistant and Payroll Class Rater run as the same service account. Open either
record: the other is listed as affected, and the account is never proposed for disabling.

### The same answers over REST and MCP

~~~sh
CCO="Authorization: Bearer local-fixture-ins-cco"
curl -s -H "$CCO" http://127.0.0.1:8017/v1/exams
curl -s -H "$CCO" http://127.0.0.1:8017/v1/exams/exm_faa5864fe8cda83a7366/population
curl -s -H "$CCO" http://127.0.0.1:8017/v1/exams/exm_faa5864fe8cda83a7366/gaps
curl -s -H "$CCO" http://127.0.0.1:8017/v1/decisions/dcn_a585c4ac14c28c1cb6a9/trace

IT="Authorization: Bearer local-fixture-ins-it"
curl -s -H "$IT" http://127.0.0.1:8017/v1/sources/coverage
curl -s -H "$IT" http://127.0.0.1:8017/v1/ai-use
curl -s -H "$IT" http://127.0.0.1:8017/v1/assets/agt_fd90bc30eb55a32fcf18/constraints
curl -s -H "$IT" http://127.0.0.1:8017/v1/exams          # 403: not this role
curl -s -H "$IT" http://127.0.0.1:8017/v1/matters        # 403: counsel only
~~~

For an assistant, start the MCP server as the compliance officer and call `exams_list`, then
`evidence_gaps` with the review's id:

~~~json
{
  "mcpServers": {
    "deputyguard": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/to/app", "run", "--frozen", "deputyguard-mcp"],
      "env": { "DEPUTYGUARD_FIXTURE_PRINCIPAL": "ins-cco" }
    }
  }
}
~~~

The fixture server DeputyGuard collects from can be run by itself, to see what an approved
inventory looks like: `uv run --frozen python -m deputyguard.fixture_sources`. It serves the
synthetic archive over stdio and nothing else.

| Read | Who | Plan |
|---|---|---|
| `source_coverage`, `ai_use_list`, `disposition_constraints` | Anyone who reads the inventory | Every plan. A source gap or a preservation block is never behind an upgrade. |
| `exams_list`, `audit_population`, `evidence_gaps`, `decision_trace` | Compliance officer, counsel, auditor | Professional sample plan and above |
| `GET /v1/matters` | Counsel | Every plan. Console and REST only; never an MCP tool. |

What this slice does not do: it reads no decision's content. A decision is a set of references.
Its reason, its score and the people involved stay in the business system. Holds, samples,
exception cases and routes are the next section; deadlines are the one after.

## Attention and preservation (DG-02C)

The second slice of the regulated extension, again a **fixture demonstration**. Counsel places a
hold while disposal is pending, IT and Legal read two different views of it, a company-chosen
route is simulated end to end, and a compliance officer and an auditor work a review:
a frozen sample, a case per evidence gap, and a document request list.

Read this first. DeputyGuard **sends nothing**: a route is a stand-in inside this process that
records what would have been delivered and answers as a provider would. It **preserves nothing**
in any other system: a hold stops disposal hand-offs in this workspace and records what each
custodian's system reported. It releases nothing, disposes of nothing and files nothing.
"Pending disposal" is the disposal hand-offs of a retirement case and the tasks and clearances of
a disposal case (DG-06), which is itself a simulation. None of this is a control in production, and no output is a legal conclusion.

| Who | Writes | Never |
|---|---|---|
| Counsel (`legal`) | Opens a matter, places a hold, records a custodian's acknowledgement, imports reports, releases a hold | Operates nothing. Not an MCP tool, on any plan. |
| IT (`technician`) | Chooses and tests notification routes, delivers what is due | Opens or reads a matter |
| Compliance officer (`compliance`) | Opens a review, assigns a gap, accepts a risk until a date, drafts and moves document requests, records a production | Marks a gap as passed |
| Auditor (`auditor`) | Freezes a sample | Edits anything operations own |
| Everyone with a role | Acknowledges a notice addressed to that role | Anything else from a notice |

The rules it holds, with tests in `tests/test_dg02c.py`:

- **A hold blocks disposal and nothing else.** Every hand-off that would dispose of something of
  the system's is refused with `preservation_required`, the first time, a repeat and a retry, on
  every plan and after a downgrade. Stopping the system and removing its access go on. The hold
  returns nothing to service and approves nothing.
- **Four states per custodian.** Requested, acknowledged (their word), confirmed (only by a report
  from their own system) and unknown. A vendor that does not answer in time becomes an escalation
  and is never reported as preserved. No field lets a caller mark a hold as applied.
- **Two holds.** When one of two holds on a system is released, the system stays restricted. A
  release disposes of nothing and approves nothing.
- **Two views.** Counsel reads the matter's title, its holds and each custodian. Everyone else
  reads *Preservation required. Contact Legal.* with one routing reference per system. The answer is
  the same for one matter or five: no count, no title, no reference that numbers them, in any read,
  export, search, MCP answer or notification preview. Counsel's own task is kept in the console
  and is posted to no route.
- **Routes are identifiers.** A route is a workspace or tenant identifier and a conversation
  identifier. A display name or a channel name is refused. A route is used only after a test to it
  was accepted, and the test line holds nothing sensitive.
- **Fallback, once.** When the primary route fails the backup is tried. An accepted notice is never
  delivered again, a replay adds nothing, retries are bounded, and a failure stays a failure.
  Accepted by a provider is not seen by a person, and seen is not done. Everything
  is also kept on Today, on every plan, whatever happens to a route.
- **Activity after retirement.** One fresh attributed success reopens the case and alerts the
  responder at once; an old event that arrives late is judged by when it happened. If nobody
  acknowledges, the backup is told, once.
- **A notice carries no more than its reader may open.** What a route receives about an exception
  case names no decision and no person.
- **A case per gap.** One gap of one decision is assigned once, to one person, with what protects
  the business meanwhile and a due date. Reminders escalate. An accepted risk is a decision until
  a date: the gap is still counted, and the case cannot be closed while the evidence is missing.
- **A frozen sample.** Population, filter, method, seed or rationale, exclusions, evidence
  versions and time are kept. Drawing again gives the same decisions; a later arrival is listed
  apart as a delta.
- **A document request list.** Each item has a scope, a responsible person, a due date, a status,
  an approved redaction and a delivery record. A production lists what was not produced beside
  what was, so a partial production says it is partial.

The fixture policies here are examples, not anyone's deadline: 48 hours for a custodian to answer,
5 minutes to acknowledge an immediate alert, a reminder 2 days before a due date, 3 attempts per
route.

### See it in the regulated sample

The sample is read-only, so its state is seeded: the casework below was done before today.

1. **Regulated sample · IT operator → Today.** *Waiting for your role* shows *Preservation
   required for Quote Assistant. Contact Legal.* with reference `LR-235DF3`, *accepted by slack
   (backup route)* and *Not yet marked as seen*. A sample sign-in is offered no button.
2. **Settings → Notification routes and deliveries.** Two routes, each tested. For the same notice
   the attempts read *Teams · failed: app not installed* then *Slack · accepted*. The notice about
   the exception case names no decision here.
3. **Regulated sample · counsel → Reports → Legal matters and holds → the matter.** One hold on
   Quote Assistant, in force, and three custodians: the underwriting system *Confirmed*, the
   archive vendor *Acknowledged* (their word only), the mail archive *Unknown* and marked
   *Escalate*. The page says what everyone else sees instead.
4. **Regulated sample · compliance officer → Reports.** EX-17 has a frozen sample, `EX-17:r1`, and
   one exception case, EXC-0001, for the missing vendor score revision of UWD-0977. Open the
   review: the sample still reads *9 of 12*, and *Document requests* shows a *Partial
   production · 1 produced, 2 missing*.

### Do it yourself

Writes need a workspace of your own and people in it. All of this is done on the computer that
holds the data, never through the page:

~~~sh
uv run --frozen python -m deputyguard.admin workspaces
uv run --frozen python -m deputyguard.admin plan <workspace-id> Professional
uv run --frozen python -m deputyguard.admin practice <workspace-id>     # an empty workspace only
uv run --frozen python -m deputyguard.admin grant <workspace-id> counsel legal
uv run --frozen python -m deputyguard.admin grant <workspace-id> compliance compliance
uv run --frozen python -m deputyguard.admin grant <workspace-id> auditor auditor
uv run --frozen python -m deputyguard.admin grant <workspace-id> security security
~~~

`practice` loads the synthetic insurer's sources into an empty workspace, so there are decisions
to sample. It creates no review, matter or route. Then, in the console:

1. **Your workspace · local operator → Settings → Notification routes.** Save a primary and a
   backup, for example Teams `9f3c1a52-7b1e-4a0e-9a55-0c2d6e7f8a91` / `19:finance-ops@thread.v2`
   and Slack `T04DEPUTY01` / `C07ONCALL22`, and test each.
2. **Counsel → Reports → Legal matters and holds.** Open a matter, then place a hold on a system
   and name its custodians. Record an acknowledgement, then import a report from a CSV file
   with the columns `source`, `result` and `occurred at`, and watch the two differ. The console
   takes a report only from a file: a custodian is never confirmed by a choice made on screen.
3. **Local operator.** The system's record reads *Preservation required. Contact Legal.*; the
   matter's page answers *Not available*; Today asks for an acknowledgement.
4. **Compliance officer → Reports → Open a review.** Then as the **auditor**, freeze a
   sample on its page: the auditor is offered that and nothing else.
5. **Compliance officer.** Assign a gap, accept its risk until a date and see the sample count
   unchanged. Draft two document requests, confirm them, receive and approve one, and record a
   production: it reads *Partial production · 1 produced, 1 missing*.

Over REST the same writes are `POST /v1/matters`, `/v1/matters/{id}/holds`, `/acknowledgements`,
`/readings` and `/release`; `/v1/notifications/routes`, `/routes/test` and `/dispatch`;
`/v1/me/attention/{id}/acknowledge`; `/v1/exams`, `/v1/exams/{id}/samples` and `/productions`;
`/v1/exceptions`, `/v1/exceptions/{id}/decision` and `/closure`; `/v1/evidence-requests/drafts`
and `/v1/evidence-requests/{id}/status`. Over MCP there are two additions and no more: every
caller can read `my_attention`, and an assistant acting for a compliance officer can call
`evidence_request_draft`, which records a draft that asks nobody for anything.

| Operation | Who | Plan |
|---|---|---|
| Matters, holds, their release, and the block they cause | Counsel; the block applies to everyone | Every plan. A restriction is never stranded by a plan. |
| `my_attention`, acknowledging, the delivery log | Every role | Every plan |
| Saving and testing a route | Technician | Professional sample plan and above |
| Reviews, samples, exception cases, document requests | Compliance officer; an auditor freezes samples | Professional sample plan and above |

What this slice does not do: it contacts no chat service, mail server or custodian; it computes no
deadline (that is the next section); it keeps no document, only where one is kept; it has one pair of
routes per workspace, not one per audience; and it has no trail of what an assistant read.


## Clocks and report previews (DG-03C)

The third slice of the regulated extension, again a **fixture demonstration**. A company records
what kind of entity it is, counsel activates an example rule pack, a named person says which
system the rule set reaches, and an incident's reporting clocks run from facts that people record,
each with its own time. A compliance officer draws a preview of an evidence appendix or of a
deadline record for a named reviewer.

Read this first. The four packs are **synthetic examples written for this demonstration**. Their
citations are labelled *example reading*, they are not legal advice, and they are not a statement
of what applies to any company. DeputyGuard **files nothing, certifies nothing and notifies nobody
outside the company**: a receipt is a person's record that something was done elsewhere, with
where the receipt is kept. A due time is arithmetic on a recorded fact, not a legal conclusion.
Every notification route is still simulated and sends nothing.

| Who | Writes | Never |
|---|---|---|
| Compliance officer (`compliance`) | The profile, which system a rule set reaches, an incident and what is known about it, a receipt, a report preview | Activates a rule set, reviews a calculation, decides that no notice is required |
| Counsel (`legal`) | Activates a rule set version, reviews a calculation, records the notice decision, settles an open applicability question | Records a fact or a count |
| Security lead (`security`) | Opens an incident and records what is known about it | Reads a legal matter |
| Auditor (`auditor`) | Agrees with, or disputes, somebody else's applicability decision | Anything else |
| IT (`technician`) | Nothing here | Reads an incident, a deadline or an obligation |

The rules it holds, with tests in `tests/test_dg03c.py`:

- **A profile switches nothing on.** An insurer in New York has no requirement in force until
  counsel activates a rule set version written for that kind of entity, naming a legal approver and an
  owner. No operation takes a rule, a citation, a number of hours or a link from a caller: a
  version comes from the catalogue or not at all. Activating a newer version keeps the earlier
  one as retired, and calculations already made keep the version they used.
- **Guidance is not a filing.** Each requirement is a rule, a rule on a condition, guidance or
  internal policy. Guidance and policy carry no legal due time and never become a clock.
- **Applicability is decided, never inferred.** Every system starts *not assessed*. A pack reaches
  a system only for a business activity the rule set covers, on a stated basis. *Not known* goes to
  counsel and nobody else settles it. A second person agrees or disputes; nobody reviews their own
  decision; a dispute goes to the profile's responsible official and neither party settles it.
- **Separate facts, separate clocks.** Occurrence, detection, discovery, a provider's awareness,
  the firm's own awareness, determination, payment, filing and acknowledgement are recorded one
  by one, each with its zone, its UTC time and whether it is confirmed. A provider's awareness and
  the firm's own start two clocks with two recipients.
- **A change is a new calculation.** Every recording is a numbered calculation and the earlier
  ones are kept. Anything stricter applies at once. Anything that would move a deadline later, or
  end a clock, waits for counsel's review, and until then the earlier time governs.
- **Uncertainty starts the clock.** An unconfirmed fact, a date with no time of day, an
  unclassified incident or counts nobody has recorded all start a clock *as a precaution* and ask
  for review at once. A date without a time is read as the first minute of that day there.
- **Time is the time there.** Hours are elapsed hours, across a daylight saving change. A calendar
  day is the day in the incident's zone, to the end of that day. A local time that never happened,
  or happened twice, is refused until its offset is given. Every due time is shown there and in
  UTC, and the legal due time and the internal target are two fields.
- **Counts, and only counts.** People potentially affected are the people in scope less those
  excluded on evidence. A missing log excludes nobody. Five hundred people across two states open
  the large path and not the media path; 501 in one state opens both; 499 opens neither and is due
  after the end of the year. No list of people is taken or kept.
- **Late stays late.** A receipt records when a person says it was done, against the due time in
  force at that moment. Nothing recorded afterwards makes a late action on time. A message to
  staff is never evidence that a person, a customer or an authority was told.
- **A short clock alerts at once.** A clock of 24 hours or less, or an uncertain one, goes to
  security and compliance immediately, without any assistant, and to the backup route when the
  primary fails. A changed deadline replaces its reminders and keeps the earlier ones on record.
- **The yearly filing covers the year before.** One cycle per covered year, due on a fixed date
  the year after. One year's receipt does not close another's.
- **A preview is never final.** Every preview has a number, a scope, a named reviewer, UTC and
  local times, a redaction profile, source references, what is unresolved, what was left out and
  what it replaces. `final`, `signed`, `released` and `submitted` are always false. The appendix
  reports testing evidence as *not held*, because DeputyGuard holds none, and its signatory
  checklist is always open: coverage of what DeputyGuard sees is never a statement about the
  whole company.

The fixture policies here are examples, not anyone's deadline: the internal targets inside each
pack, the 24-hour line for an immediate alert and the 5-minute acknowledgement window.

### See it in the regulated sample

The sample is read-only, so its state is seeded: the work below was done before today.

1. **Regulated sample · compliance officer → Reports → Obligations and scope.** The profile is an
   insurer in `America/New_York`, and the insurer example rule set is *Active*, version 2026.1, with
   its legal approver and its owner. Seven requirements are listed; the guidance and policy rows
   read *No legal due time*. Two systems are *Reviewed*, one is *Decided, not reviewed*, one is
   *With counsel*, and the rest are *Not assessed*.
2. **Reports → Deadlines and incidents.** INC-0001 has one running clock: the determination was
   recorded at 09:30 on 27 December there, so the notice is due at *2026-12-30 09:30
   (America/New_York)*, which is 14:30 UTC, and counsel confirmed the calculation. The two clocks
   that run from a payment read *Not started*. The yearly filing covering 2025 is *Done on time*
   with where its receipt is kept; the one covering 2026 is running.
3. **Open INC-0001.** Facts with their own times, every calculation as it was worked out, and no
   button: a sample sign-in records nothing.
4. **Reports → Report previews.** RP-0001 is the evidence appendix for EX-17 and RP-0002 the
   deadline record for INC-0001. Each reads *Preview · not final, not signed, not submitted*.
   The appendix says *17 systems* and *9 of 12*, reports testing evidence as *Not held* and lists
   signatures that stay *Open*.
5. **Regulated sample · IT operator.** No such card on Reports, and the incident answers *Not
   available*.

### Do it yourself

In a workspace of your own on the Professional sample plan, with the people from the DG-02C
section granted their roles on this computer:

1. **Compliance officer → Reports → Obligations and scope → Record the profile.** Kind of entity,
   a time zone such as `America/New_York`, jurisdictions as short codes, a responsible official.
   Nothing is in force afterwards.
2. **Counsel → Obligations and scope → Activate a version.** Choose the rule set written for that kind
   of entity, a legal approver and an owner.
3. **Compliance officer → Record a decision.** Say that the rule set applies to one system for an
   activity, with a basis. For another choose *Not known*: it is now with counsel. As the
   **auditor**, agree with the first.
4. **Compliance officer → Deadlines and incidents → Open an incident.** It starts no clock. On its
   page record the determination with a time: the clock runs, and the page shows the due time
   there and in UTC, *Awaiting counsel's review*.
5. **Counsel** confirms the calculation. Record a later time for the same fact as the compliance
   officer: a second calculation appears and the due time does not move until counsel confirms
   that one too. The first is marked *Superseded, kept*.
6. **Compliance officer → Record as done**, with when and where the receipt is kept. Then **Report
   previews → Draw a preview** of the deadline record.

The other three packs work the same way, each for its own kind of entity: an adviser's provider
and firm clocks with the affected population, a provider's counts by state, and a utility's
one-hour clock with its separate rule for an attempt.

Over REST the reads are `GET /v1/profile`, `/v1/obligations`, `/v1/incidents`,
`/v1/incidents/{id}`, `/v1/deadlines` (`before` takes a date), `/v1/reports/previews` and
`/v1/reports/previews/{id}`. The writes are `POST /v1/profile`, `/v1/obligations/packs`,
`/v1/applicability`, `/v1/applicability/{id}/review`, `/v1/incidents`,
`/v1/incidents/{id}/record` and `/review`, `/v1/deadlines/{id}/decision` and `/receipt`, and
`/v1/reports/previews`. Over MCP there are three additions and no more: `obligations_list`,
`deadlines_list` and `report_preview`, which draws a preview for a named reviewer. No tool
records a fact, classifies a system, reviews a calculation, decides or files.

| Operation | Who | Plan |
|---|---|---|
| Reading the profile, obligations, incidents, deadlines and previews | Compliance officer, counsel, auditor; incidents and deadlines also the security lead | Every plan |
| Recording on an open incident, reviewing a calculation, the notice decision, a receipt | As in the table above | Every plan. A running clock is never stranded by a plan. |
| The profile, activating a rule set, applicability, opening an incident, drawing a preview | As in the table above | Professional sample plan and above |

What this slice does not do: it submits nothing to an authority and sends no notice to anyone; it
holds no rule that a lawyer has reviewed; it takes no list of people, only counts; it keeps no
accounting of disclosures and no retention schedule; it exports no binder; and only the insurer
has a sample workspace, so the other three packs are reached in a workspace of your own.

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
curl -s -H "$AUTH" http://127.0.0.1:8017/v1/assets/agt_d23545638bd027bca388/quarantine-preview
curl -s -H "$AUTH" http://127.0.0.1:8017/v1/quarantines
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

Ten reads are MCP tools on a local stdio server for anyone who reads the inventory:
`findings_list`, `agents_list`, `agent_dependencies` (`agent_id`), `owner_impact` (`owner_id`),
`changes_list`, `change_compare`, `source_coverage`, `ai_use_list`, `disposition_constraints`
(`asset_id`) and `my_attention`. They return the same facts, blockers and scope as the REST routes
and the console. There is no approve, execute or delete tool. A compliance officer, counsel or
auditor is also offered `exams_list`, `audit_population`, `evidence_gaps` and `decision_trace`,
and a compliance officer `evidence_request_draft`, which records a draft. The same three roles read
`obligations_list` and `deadlines_list`, and a compliance officer can call `report_preview`. On the Professional sample plan an operator's workspace
also offers the case tools; for a retirement those are two reads, `retirement_preview` (`asset_id`)
and `case_status` (`case_id`). The sample workspaces answer over MCP on every plan; MCP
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
- the systems list, including the row that marks Invoice Assistant as removed;
- which sources exist, what each can report, how often each is expected and who owns it;
- the plan on each workspace record.

**Derived from that evidence by the service**, with the supporting records one click away:

- every item on Today, and its consequence and confidence labels;
- potential access versus observed actions, and the usage label on each system;
- shared accounts and resources, affected survivors and what to keep in place;
- which checks are confirmed, still in place or not confirmable, and why;
- whether a source is current, out of date or incomplete, recomputed on the server;
- the blocker, the next action and who is responsible for it.

A missing row, an offline device, a failed import or an out-of-date source is reported as unknown.
It never improves a result. No language model takes part in any of this.

## The file layouts

The preview runs in the browser. For a sample sign-in the file is never sent. For a local operator
only the recognized columns are sent, and only on **Import**; the server validates every row again.

| Layout | Needs | Example |
|---|---|---|
| Application counts | application name and a device count | `samples/example-application-counts.csv` |
| Device application records | device and application | `samples/workspace-1-devices-week-1.csv` |
| Staff roster | staff identifier and name | `samples/workspace-4-staff-roster.csv` |
| Systems list | system key, name and type | `samples/workspace-5-asset-register.csv` |
| Access export | system key, resource identifier and operation | `samples/workspace-7-access-week-1.csv` |

Column headings are matched loosely. An optional date column such as *Report date* is read as the
source time; an export more than eight days old is flagged as the last known state. A file with no
such column is imported under a date the operator states. Regenerate the sample files with
`uv run --frozen python -m deputyguard.smb_fixture samples`.

A sixth layout, the reports file, is read on an out-of-service case and nowhere else. It is described
in the Out of service (quarantine) section above; `samples/workspace-10-quarantine-readings-1.csv` is an example.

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
`tests/test_dg03.py` holds the DG-03 acceptance tests: the access export, drafts and their replay,
review by someone other than the requester, narrower approvals, invalidation by a new material
path, requested, approved and actual kept apart, the review of new access, owner and backup
acceptance, keep decisions and review dates, exit plans and their gaps, and the plan
check on REST, MCP and the console. `tests/test_regulated.py` holds the parts of the regulated
extension that fall on what is already built (see the last section).
`tests/test_dg04.py` holds the DG-04 acceptance tests: the preview, a draft that a person confirms,
Q01 to Q20 of the quarantine specification at the product's own surface, the two clocks, release
and its review, extension and closing, the plan rules, the same case over REST and MCP, a restart,
isolation between workspaces, and the console. `tests/test_quarantine.py` holds the same twenty
cases in the decision model, including the parts that turn on destruction, which the product reaches
through its own disposal cases (`tests/test_dg06.py`).
`tests/test_dg01c.py` holds the DG-01C acceptance tests: both collections into one register, a page
that does not arrive, a join made only on an explicit identifier, a collector that reads one
approved resource and never calls a tool, an item outside the contract, a real MCP client over
stdio, the stories S01, S02, S03, S05, S10, C01, C03 and I01, the twelve-decision question over
MCP, REST and the console, the neutral restriction, the role and plan rules, and isolation.
`tests/test_dg02c.py` holds the DG-02C acceptance tests: the stories L01 to L04, S04, S06 and C04
to C06, a hold placed while disposal is pending, the separate Legal and IT views, one chat service
accepting and the other failing, the backup delivering, acknowledgement and replay, isolation
between workspaces, that no sample sign-in can make any of the writes, that nothing is sent
anywhere, the local command that loads the practice sources, and the console.
`tests/test_dg03c.py` holds the DG-03C acceptance tests: the stories C02, L05, F01, F02, H01, E01
and E02, a rule set that only counsel activates, guidance that never becomes a filing, the clock
fixtures around daylight saving, midnight, 499, 500 and 501 people, an unconfirmed trigger, 24 and
72 hours and the prior-year filing, a late action that stays late, the alert that survives a route
outage, the two previews, the role and plan rules, that nothing submits anywhere, and the console.
`tests/test_dg05.py` holds the DG-05 acceptance tests: the preview, a draft approved by someone
else by its digest, the four answers, the seven snapshots of the kit's lab reproduced through the
product with their history kept across a restart, the twelve retirement failure cases, two holds
on one item, what remains and its review date, sign-off and cancelling, the freeze on new access,
the plan rules, the same case over REST and MCP, isolation between workspaces, the README
walkthrough on the sample files, and the console.
`tests/test_dg06.py` holds the DG-06 acceptance tests: the four-list preview on every plan, that
retirement and a verified checkpoint come first, a draft cleared by someone else, a workspace with
no reviewer, clearance that proves nothing, the backup with 19 days remaining and its recheck on
day 19, what the sample names, story S12 with a shared account, a held record and a recoverable
copy, counsel's hold, damage to a shared service, a restored copy and returned activity opening a
new generation, direct calls on Professional, a downgrade, a partial disposal, the four MCP tools,
isolation, reads that write nothing, a restart, the eight outcomes of the kit's lab reproduced
through the product, the README walkthrough on the sample files, and the console.

`tests/test_dg07.py` holds the DG-07 acceptance tests: the fixed catalog and what each connector is
able to do, story S01 (pages, a missing page, stable identities), a contract that refuses an item
whole, story S08 (a refused read, a stale or repeated cursor and a changed tool listing each raise
a source task and delete nothing), a system that drops out of a complete read staying in the
register, a scheduler and an access authority verifying a quarantine and a retirement, the issuer's
word not counting as the authority's, disconnecting, a downgrade, workload in units, the kit's
twelve endpoint contract cases through the service, story S10 (installed, started, attempted and
completed kept apart with their own counts), story S07 (two memberships and a same-named channel),
that no MCP tool reaches a connector, isolation, the checklist, a restart, both README walkthroughs
on the sample files, and the console.

Three kinds of check leave the Python process: a real MCP stdio handshake that calls the read
tools; the preview module's own tests under Node (`tests/test_web.py`); and one headless run of the
installed Chrome against a loopback server (`web-tests/browser-check.mjs`), shared by the
acceptance files. That run checks the keyboard path, a 360-pixel screen, every screen a sample
sign-in can reach, that a sample sign-in sends no write at all, and the operator path in the
DG-02 section from creating a workspace to the second operator seeing none of it. The test
fixture then puts that workspace on the Professional sample plan and adds the reviewer, on the
server's side, and a second run drives the DG-03 section. A third run drives the quarantine
screens, after the fixture has registered two more systems there, and a fourth retires one of them.
A fifth reads the regulated sample as each of its four roles. Another, with the workspace put on
the Premium sample plan for its length, previews and drafts a destruction of the retired system, has
the reviewer clear it, records the tasks and imports receipts in which one backup is still
recoverable. A sixth and a seventh drive DG-02C:
the operator saves and tests two routes, the fixture removes the chat app from one of them, and
counsel, IT, a compliance officer and an auditor do the rest in two workspaces. An eighth drives
DG-03C in the second of them, after the fixture has moved counsel there: the profile, counsel's
activation, applicability, an incident whose deadline loosens only on review, a receipt and two
previews.
Set
`DEPUTYGUARD_CHROME` to a browser path if Chrome is not in the usual place. Without Node or Chrome
those tests are skipped and reported as skipped. The tests never touch `app/var/`.

`tests/test_ux.py` holds the first-run and role tests, UX-01 to UX-12, driven in headless Chrome
over a disposable store: the start screen and its wording, a workspace from one field,
five lists read in the browser with the plan's limits shown before anything is sent, what Today
says after the import, Today as each of four roles, the hold strip, the record's parts, the map
and its table, the brief, a phone-width pass, the workspace chooser, and a guard that the drawing
code holds no network or markup-injection call.

`tests/test_gap_*.py` hold the tests for what the usability pass added, one file for each part of
that work and named after the gap they cover (`test_g029_…` is gap 29): `base` (the glossary and
the shared page parts), `setup`, `record`, `cases`, `disposal`, `compliance`, `legal`, `people` and
`industry`, with `test_gap_wiring.py` for the places where two parts meet. Each part also has a
browser phase in `web-tests/phase-<part>.mjs`, driven in headless Chrome over a disposable store,
and a list in `tests/pins_<part>.py` of every button and write it is allowed to add, which the
DG-01 crawl reads so that an undeclared control fails.

The baseline that must stay green, from the repository root:

~~~sh
(cd lab && python3 -m unittest -v && python3 engine.py && python3 destruction.py)
node endpoint-fixtures.mjs
(cd lab && uv sync --frozen && uv run --frozen python smoke.py)
~~~

## What is in this build, and what is not

| Area | State |
|---|---|
| Today, Inventory, agent record, departure preview, evidence drill-down | Built |
| Inventory CSV export | Built, on every plan |
| Browser-local file preview | Built, five layouts |
| Operator workspaces kept on disk, with explicit revocable memberships | Built. A sign-in creates one workspace. One that has been added to several by local command is asked in the console which to open. Plans and memberships change by local command only. |
| Importing a file into your own workspace | Built: explicit, repeatable, replay-safe. A late file cannot rewrite what a newer one established. |
| Free limits (25 managed devices, 5 tracked agents, one inventory source, one person) | Built. Applied when importing, never when reading. Above a limit you are shown totals and choose a subset; nothing is cut silently, and what was left out is reported as not assessed. |
| Plan checks | Built on REST, MCP and the console. Sample records only: nothing is charged. A downgrade pauses new use of what the plan lacks and deletes or hides nothing. |
| Proposing an owner or a backup, and recording their answer | Built. A member records the answer on the person's behalf, with a note, and the record names that member. The item stays open until acceptance. No access moves. |
| Keep decisions and review dates | Built. Keeping needs an accountable owner on the current roster and a date within a year. A date that passes is listed on Today and changes nothing. |
| Exit plans | Built, on every plan. Rebuilt from evidence for every automation and agent on your systems list, with the answers only a person can give beside it. Missing and incomplete are states with named gaps. Recording one stops nothing. |
| Access export | Built: a fifth import layout. What a source permits, never read as use. |
| Access requests and their review | Built, Professional and above. A draft, a review by someone who is not the requester, an approval that may cover less than was asked, and invalidation when a material path appears that the reviewer was not shown. Reading and withdrawing stay on every plan. |
| Requested, approved and actual | Built. Three records. Only a source's listing puts access in place; an approval, a ticket or a boolean from a caller never does. |
| Review of new access nobody asked for | Built, Professional and above. Record that removal or a review was asked for; a reviewer who did not route it may accept it until a date. The change itself is on Today on every plan. |
| Population count in the inventory | Built. Distinct systems by what the systems list says of each, retired and proposed included, with deployments counted separately and coverage stated. |
| Groups (five default rules, saved rules from fixed lists) | Built, Essentials and above |
| Comparing two imports of one source | Built, on every plan. Only complete imports with the same coverage are compared. |
| Weekly digest | Preview only, Essentials and above. Nothing is sent. |
| Out-of-service preview | Built, on every plan, for every sign-in that can read the system. What would stop, what is preserved, who else is affected and what cannot be verified yet. It records nothing. |
| Out-of-service cases | Built as a simulation. A draft with a frozen list of checks; a person confirms it; hand-offs are recorded for the named administrator and never sent; reports are imported from a file and count only from the system that governs the check. Kept in the workspace's append-only log and replayed through the decision model on every read. |
| Two questions, answered separately | Built. The technical clock waits for the resource to report past the time access already handed out could have run out. The business clock is a review date: when it passes, a named person is asked to decide, and nothing is released, retired or removed. |
| Release, extension and closing | Built. A release plan is drafted by one person and approved by another (Essentials and above); it completes only on reports taken after the approval. Extending and closing are on every plan and restore nothing. |
| Independent verification of a quarantine | Professional and above: the verification record and the release record. Below that the same reports are shown as reported and nothing is called verified. |
| Retirement preview | Built, on every plan, for every sign-in that can read the system. What ends for good, what is left behind to decide, who else is affected and what cannot be verified yet, with what its out-of-service case already keeps. It records nothing. |
| Retirement cases | Built as a simulation. A draft plan with a digest; someone who did not draft it approves that exact plan, and the approval lapses after seven days or when the plan or the evidence changes; hand-offs are recorded for the named administrator and never sent; receipts are imported from a file and count only from the system that governs the check. Kept in the workspace's append-only log and replayed on every read. |
| Four answers | Built. Execution, access, data and coverage are computed separately and never merged into one. An unreadable system is unknown, never clean. |
| What it leaves behind | Built. Declared on the case, since no connected source lists it. Entries in a shared store are compared identifier by identifier against a complete inventory, and everyone else's entries have to be intact. |
| Holds, and what remains | Built, on every plan. A hold stops every hand-off for the item and is lifted only by whoever placed it. Something kept, transferred or still recoverable is listed with its custodian and a review date; a date that passes escalates and assumes nothing. |
| Reopening | Built. Attributed activity after retirement, a restored copy or a contradicting reading opens a new generation, supersedes the earlier record and keeps it. |
| Independent verification of a retirement | Professional and above: the Retirement Evidence Record, and a reviewer's sign-off when nothing remains. Below that the same receipts are shown as reported and a finished case is a completed checklist. No certificate is issued on any plan. |
| Disposal, as a simulation (DG-06) | Built, Premium. A four-list preview on every plan; a draft over an exact disposal list; a checkpoint from a confirmed out of service case or from current reports, never from a restart; clearance and sign-off by someone who did not ask for the case; tasks recorded per target; receipts counted only from the governing system, with its reference, after clearance and while current; a recheck when a recovery window ends; a hold, a changed disposal list, a lapsed clearance or damage to a shared service each stop it. DeputyGuard disposes of nothing. |
| The sample document (DG-06) | Built as a **sample**, as JSON and as printable text. It names the disposal list and version, methods, receipts, observation times, approvals, exclusions, what was kept and its current validity, and it is superseded, never edited, when a copy is restored, activity returns or the retirement underneath is reopened. No PDF. It is never an actual certificate, and it makes no statement about a shared model's weights. |
| After a downgrade from Premium | Built. Cases, warnings, unresolved items and earlier samples stay readable; nothing new is drafted, cleared, handed off or signed; receipts for work already handed off are still read; the case says monitoring has ended. |
| REST, and thirty-one MCP tools | Built: six reads, four more that are open on every plan (`source_coverage`, `ai_use_list`, `disposition_constraints`, `my_attention`), four reads and one draft (`evidence_request_draft`) for the compliance role (Professional and above), two more reads (`obligations_list`, `deadlines_list`) and one preview (`report_preview`) for the same roles, `access_propose`, and eight case tools (Professional and above): five reads (`retirement_preview` and `case_status` among them), a draft out-of-service case, a draft release plan and a request for fresh reports, and four destruction tools (Premium): `destruction_preview`, `destruction_status`, `certificate_get`, which returns the sample or the reasons none is drawn, and `destruction_request`, which records a draft and nothing else. No MCP tool clears a disposal list, records a disposal task, imports a receipt for one or signs one off. No MCP tool drafts a retirement, sends for review, confirms or approves a plan, hands anything off, imports a report or a receipt, decides, signs off, closes, withdraws, records an owner's answer or a contract. |
| Collected sources (DG-01C) | Built as a fixture demonstration. In the regulated sample a paged API fixture and an approved read-only MCP inventory are read by the server at start, and no caller can start that. Since DG-07 an operator's workspace reads scripted sources through its connectors (next row). |
| Connectors (DG-07) | Built on scripted sources, Essentials and above. Five read-only adapters from a fixed catalog, each with a metadata contract; connect, read on request and disconnect; a read that stops short keeps earlier evidence with its date, marks coverage stale and raises a source task; a changed MCP tool listing waits for a person; nothing missing is treated as deleted. No connector restricts, pauses, releases or disposes, none is an MCP tool, and no address, path or tool name comes from a caller. |
| A scheduler and an access authority on a case (DG-07) | Built on scripted sources. The pair report a state for the trigger check and the identity and access checks of a quarantine or a retirement case, weighed by the case's ordinary rules. An adapter never reports a change, and a file cannot claim to be a connector. |
| AI-use signals (DG-07) | Built on a scripted export. Installed, configured, started, attempted and completed are kept apart; a completed response counts once per logical call; trust comes from the producer; potential use, observed use and a confirmed agent are three standings and a signal is never the third; four separate counts say what reported. No content is held. |
| Connector workload and the pilot checklist (DG-07) | Built. Workload is counted in units of work, with no rate and no bill. The checklist is six facts about fixtures and says it is not a readiness decision. |
| Compliance workspace reads (DG-01C) | Built: review population, sampled decisions with named gaps, a decision's chain as references, AI use in scripts and jobs, what each source covers, and a neutral disposal restriction. Reads only. |
| Example rule packs, applicability, incident clocks, report previews (DG-03C) | Built as a fixture demonstration: four synthetic packs that only counsel activates, applicability decided per system by a named person and reviewed by another, incidents whose clocks run from separately recorded facts in their own zone and in UTC, calculations that are kept and loosen only on counsel's review, receipts a person records, and previews that are never final. Nothing is filed and no deadline is legal advice. |
| Holds, exception cases, frozen samples, document requests (DG-02C) | Built as a fixture demonstration: counsel's matters and holds with four states per custodian, a block on disposal hand-offs on every plan, a neutral view for everyone else, frozen samples with rerun and delta, a case per gap, and a document request list with partial productions. |
| Notification routes (DG-02C) | Simulated. Routes bound to identifiers, a test before use, fallback, bounded retries, one delivery per event, acknowledgement, and an in-app queue on every plan. Nothing is sent anywhere. |
| Out of service (quarantine) decision model (`deputyguard/quarantine.py`) | The rules every out-of-service case is replayed through. Retirement has its own rules in `deputyguard/retirements.py` and destruction in `deputyguard/destructions.py`; neither copies the lab's simplified logic. |
| Containing or retiring anything in another system | Not built. DeputyGuard changes no schedule, account, grant, credential or stored data anywhere. A case records what people did and what systems reported. |
| Disposing of anything in another system; an actual certificate | Not built, and not planned for this prototype. A disposal case records proposals, what people cleared and what systems reported. Its document is a sample. |
| Granting, changing or removing access anywhere | Not built, and not planned for this prototype. |
| Authentication (every sign-in, an owner's included, is a local stand-in with no password), billing, sending a notification to any real service, scheduled or background collection, live connectors, any named vendor or customer integration, a pilot | Not built. A named integration needs separate permission first: a named sandbox, scoped identities, the fields to read and the specific action. |
| The regulated extension beyond its three slices: submitting or sending anything, rules a lawyer has reviewed, an accounting of disclosures | Not built. Added since as records a person types or as simulations, and described under *Words, roles and screens after the usability pass*: a retention rule set, an examiner package, a workspace log that includes what an assistant read, and a route for each role. |

How the plan wording was read, where it left a choice:

- *One manual source* on Free is one inventory source: device records or application counts, not
  both. The staff roster and the systems list are the workspace's own records and are not counted.
- The device limit applies to the devices kept from each import. The person limit counts every
  member of the workspace.
- Groups and the digest are Essentials features. Every item they would show stays on Today and
  What changed on every plan, as do warnings, source gaps, earlier evidence and exports.
- The console talks to the server over REST, so REST reads are not a paid feature. Only MCP reads
  of an operator's own workspace are.
- There are no background jobs in this build, so there is nothing asynchronous to check a plan in.
- This build has no sign-in for an owner. Acceptance is therefore recorded by a workspace member on
  the owner's behalf, with a note saying how it was confirmed. It is that member's statement.
- An owner named on your systems list who is on the current roster counts as accountable. An owner
  accepted in the workspace stands in front of the systems list.
- A reviewer is not counted against the plan's number of people, so a one-person workspace can have
  an independent reviewer.
- A request is invalidated while it is in review, or approved and not yet seen in place. Once a
  source has listed the approved access, a later, separate change is raised on its own and does not
  undo the approval. Access beyond what was approved is reported as *more than approved*.
- Drafting, sending for review, deciding and routing a change are Professional. Ownership, keep
  decisions, contracts, the access export, reading requests and withdrawing one are on every plan.
- *One manual checklist at a time* on Free is one out-of-service case that is a draft or open.
- *Guided quarantine tasks* on Essentials are the same case with a release plan and its review.
  *Confirmed out of service (quarantine)* on Professional is the weighing of reports as independent evidence, the
  verification and release records, and the case tools over MCP.
- A report enters as a row in a file that a workspace member imports. That stands in for a
  connector. It counts only when it names the system that governs the check, and the member's own
  statement is never a source. This is a simulation and proves nothing about a real system.
- Access already handed out is assumed able to last sixty minutes after the change. That figure is
  a fixture policy, not a property of any provider.
- A case is requested as a draft on every surface, and a person confirms the plan in the console
  or over REST. The preview is a read (a GET), so a sample sign-in can open it.
- What a case checks is frozen when it is drafted. A later import does not add to it; a report
  that reports a copy does, and the plan then has to be confirmed again.
- *Guided retirement tasks* on Essentials and *one manual checklist* on Free are the retirement case
  as a checklist: the same plan, approval, hand-offs, holds and list of what remains, with receipts
  shown as reported. Free keeps one retirement being worked at a time, counted apart from the one
  out-of-service case. The *Retirement Evidence Record* and the two MCP reads are Professional.
- A retirement plan is rebuilt from current evidence on every read and compared with the plan that
  was approved. A difference stops hand-offs until the plan is revised and approved again.
- The kit's lab waits a fixed 72 hours before it calls access gone. That figure is illustrative.
  Here the resource has to report past the time access already handed out could have lasted, and
  time passing proves nothing.
- An approval lasts seven days, a review date for something that remains is at most 90 days ahead,
  and a report is current for 24 hours while a case is being worked. These are fixture policies.
- A retirement that is recorded is not undone by its evidence growing old. It is reopened only by
  evidence against it.

Known limits of this slice:

- After an upgrade, items on devices that were outside the earlier subset are flagged as new since
  the first import. The import note says they are not necessarily new to the organization; the flag
  itself does not. Rows left out by a choice are never stored, so which devices they named is not
  known later.
- A workspace that holds more devices than the Free plan covers, after a downgrade, cannot take a
  new device import until the plan changes. What it holds stays visible and the source is then shown
  as out of date, not as clean.
- A register row missing from a later file is shown by the comparison as still on your systems list. It
  raises no finding.
- The console compares the two newest comparable imports of a source. The API also takes an
  explicit pair.
- A request names one resource by the granting system's own identifier. There is no catalogue of
  resources to choose from and no owner of a resource, so a draft goes to the workspace's reviewer,
  not to the resource's owner.
- A refusal for lack of permission is returned and not kept. Only an attempt by a requester to
  decide their own request is recorded on the request.
- What is in place is known only as far as the newest access export reaches. When that export is
  more than eight days old, *Actual* reads *Not known*.
- The out-of-service cases that turn on destruction work (Q13 to Q20) are reached through a destruction
  case. An out-of-service case itself still disposes of nothing and says where destruction is planned.
- A disposal case checks its checkpoint once, when it is drafted. A receipt that has been
  counted does not age; a clearance does, after seven days. Both figures, and the one day within
  which a receipt has to be brought in, are fixture policy.
- Proof of disposal is listed beside the retirement case it belongs with and settles nothing there.
  What remains on the retirement case is settled by importing the same report on that case.
- The sample document exists as JSON, as text and as a page for the browser's print. There is no PDF.
- No notification route is raised for a destruction event. Notices on a case are drafts on the
  page.
- System reports arrive as a file or from a scripted connected source. There is no form for a single report.
- An open out-of-service case shows under *Still watching* what the sources now show that it does not
  cover. That is worked out when the page is read: no timer runs, and the case's own list of checks
  does not grow.
- Ownership of a system in quarantine is transferred with the ownership screens of DG-03. The case
  shows the current owner beside the person who decides the case, and does not move by itself.
- The demo clock is fixed, so time moves only when the server is restarted with a later
  `DEPUTYGUARD_CLOCK`. No background job runs, which is also why no timer can act on a case.
- Receipts arrive only as a file, and returning activity reaches a retirement case only as a
  receipt. An operator workspace has no activity feed, so nothing reopens a case by itself.
- What a system leaves behind is known only as far as someone declares it. The preview shows what
  its out-of-service case keeps, and does not copy it into the retirement plan.
- A retirement case does not close the out-of-service case on the same system. That is closed by hand.
- There is no MCP tool that drafts a retirement. Drafting, approving, handing off, importing and
  signing off are done in the console or over REST.
- The holds here are records on a case. The legal-hold service of the regulated extension, with its
  own authority and release rules across cases, is a separate slice (DG-02C, described above).
- Cancelling is offered only before anything is handed off. Stopping a retirement part-way has no
  screen of its own: the case stays open and says what is still in place.

Assumptions that a production build would revisit:

- The store is SQLite behind one repository class: in memory for the samples, one file for operator
  workspaces. Workspace isolation is enforced in that class and tested there. It is not PostgreSQL
  row-level security, and these tests are not evidence of it.
- A fixture token names a seeded sign-in. It proves nothing about the caller.
- The console is static HTML, CSS and one script module, with no build step and no framework.
- The fixed clock makes the fixtures' freshness reproducible. With the system clock the fixture
  sources go out of date as time passes, which is the correct answer.

## The regulated extension

The design kit now carries a regulated extension: compliance, legal, security and audit as
co-users of the same evidence, two directions of MCP, company-chosen notification routes and
sector audit registers. It extends the DG sequence and replaces none of it. It is built in its own
slices, each on request, on synthetic fixtures, with no live integration, message, filing or legal
conclusion. A simulated gate is never described as a production control.

| Slice | What it would add | Depends on |
|---|---|---|
| DG-01C | **Built as a fixture demonstration** (see *The regulated sample* above). An approved read-only MCP inventory collected beside an API fixture and reconciled; a review sample answered the same way over MCP, REST and the console; restricted detail withheld from operations | DG-01 to DG-03 (built) |
| DG-02C | **Built as a fixture demonstration** (see *Attention and preservation* above). Preservation holds that block disposal without returning anything to service, separate legal and operations views, exception cases, frozen samples, document requests, simulated notification routes with fallback and replay | DG-04 to DG-06 (built). Disposal is the retirement case's hand-offs and the disposal case's tasks |
| DG-03C | **Built as a fixture demonstration** (see *Clocks and report previews* above). Synthetic example rule packs that only counsel activates, applicability decided per system, incident clocks with their separate starting facts, sector thresholds on counts, and previews of an evidence appendix and of a deadline record | DG-01C and DG-02C (built) |
| Pilot readiness | Not built. The remaining stories, and sandboxes that are separately authorized. DG-07 prepared for it on scripted sources only | DG-07 (built), and separate permission for each named integration |

What already holds in this build, with tests in `tests/test_regulated.py` and the acceptance files:

- The inventory states a denominator: every distinct system in view by what the systems list says of
  it, retired and proposed included, deployments counted separately, and never called complete
  while a source is missing or out of date. The same statement reaches an assistant over MCP.
- An installed application, a listed tool and an agent are different things. Six installations are
  one review, not six agents.
- A shared account is shown with everything else that uses it, and is never proposed for disabling.
- Requested, approved and actual access are separate, a changed scope voids a pending approval, and
  access beyond what was approved is flagged.
- One person can hold several roles and can never be on both sides of a decision. A reviewer from
  outside takes none of the plan's places.
- An accepted risk is recorded as a decision until a date, never as a passed check.
- No tool an assistant can reach decides, releases, files, notifies or destroys. The server computes
  counts and states, and tells a connecting assistant to keep observation, possibility and unknown
  apart and to cite the evidence it was given.

DG-01C adds, with tests in `tests/test_dg01c.py`:

- Two collected sources, an API page set and an approved MCP inventory, each with its last complete
  collection, its last attempt and what it could not join. A system listed by both is counted once,
  joined on an explicit identifier and never on a name.
- A review population with which source lists each system, and what the main register lacks today.
- A sample answered as counts with named gaps, and a decision's chain as references, including a
  decision issued by an agent that has since been retired. A missing link is reported as missing.
- Could be using AI, not seen doing so, observed AI use and documented agents as three separate lists.
- A restriction on disposal in neutral words for everyone, and the matter behind it for counsel.

DG-02C adds, with tests in `tests/test_dg02c.py`:

- A hold that blocks disposal hand-offs, retries included, on every plan, and nothing else.
- Requested, acknowledged, confirmed and unknown as four states per custodian.
- A matter for counsel, and one neutral sentence with one routing reference for everyone else.
- Simulated routes with a test before use, fallback, bounded retries and one delivery per event.
- A frozen sample that reruns to the same decisions, a case per gap in which an accepted risk is
  never a passed test, and a document request list whose productions name what is missing.

DG-03C adds, with tests in `tests/test_dg03c.py`:

- Example rule packs that stay inactive until counsel activates a version for the right kind of
  entity, with guidance and internal policy kept apart from rules and never given a due time.
- Applicability decided for each system by a named person, reviewed by another, and never inferred.
- Clocks that run from facts recorded separately, in the incident's zone and in UTC, with every
  calculation kept and nothing loosened until counsel has reviewed it.
- Counts of people, never lists; thresholds applied to the counts; a late action that stays late.
- Previews of an evidence appendix and of a deadline record that are never final, signed or
  submitted, and that certify nothing about the company.

The review and the matter in the regulated sample are supplied facts, and so is the casework
seeded on it. The rule packs are synthetic examples, not a register of anyone's obligations, and a
due time here is arithmetic on a recorded fact, not legal advice. No message leaves this build, and
no row of any audit register is marked as met.

## Brand files

`deputyguard/web/lockup.svg` (mark and wordmark), `mark.svg` (the badge, used as the tab icon) and
`mark-mono.svg` (one colour) are vector redraws of the supplied logo in the product's colour
tokens. Values are in `deputyguard/brand.py`. No font or other file is fetched from another server.
