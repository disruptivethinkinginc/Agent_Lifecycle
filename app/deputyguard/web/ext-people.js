// DeputyGuard console: gap package "people".
//
// Who is here, what waits on them, and how the workspace looks from each seat.
//
// A package reads with kit.get and writes with kit.send, which opens only for a path listed in WRITES below.
// It reaches no network itself, keeps nothing in the browser and renders every imported string as text.

// The paths this package's own records are written through. Each is a record of this workspace and nothing else:
// a person added or removed, a mark a person leaves for themselves, and a pilot score's counts. A person is removed
// by the key of one of this build's local stand-ins, spelled out here, and by nothing else.
export const WRITES = [/^\/v1\/people$/,
  /^\/v1\/people\/(operator|operator-2|reviewer|compliance|counsel|auditor|security|owner|board|records|privacy|risk|steward)\/removal$/,
  /^\/v1\/me\/marks$/, /^\/v1\/pilot\/scores$/];

const FIGURES = [["open_decisions", "Open decisions"], ["high_decisions", "Of them, high consequence"], ["overdue", "Overdue"],
  ["sources_out_of_date", "Sources out of date"], ["unowned", "Systems with no accountable owner"], ["systems", "Systems on the list"]];

export function install(kit) {
  const { h } = kit;
  const can = (space, permission) => Boolean(space) && space.principal.permissions.includes(permission);

  // --- People ------------------------------------------------------------------------------------
  async function viewPeople() {
    const page = await kit.get("/v1/people");
    const title = (m) => m.name || "No name given";
    const rows = page.members.map((m) => h("tr", {},
      h("td", { "data-label": "Person" }, h("strong", {}, title(m)), m.you ? [" ", kit.tag("You", "yours")] : null,
        h("div", { class: "muted small", "data-sign-in": true }, page.demo ? `Stand-in: ${m.key}` : `Signs in as ${m.sign_in || "a local sign-in"}`),
        m.person ? h("div", { class: "small", "data-person": true }, "On the staff list as ", h("a", { href: kit.link(`/owners/${m.person.id}`) }, m.person.name))
          : m.proposed && page.can_link ? h("div", { class: "small", "data-proposed": true }, `${m.proposed.says} `,
            kit.recorder(`same-${m.key}`, "Yes, the same person", false, () => ({ sign_in: m.key }), `/v1/people/records/${m.proposed.id}/access`)) : null),
      h("td", { "data-label": "Role" }, m.title || "No role"),
      h("td", { "data-label": "Here since" }, m.since ? kit.when(m.since) : "Part of the sample",
        m.recorded_at ? h("div", { class: "muted small" }, `Stored ${kit.timeWords(m.recorded_at, { seconds: true })}`) : null),
      h("td", { "data-label": "Added by" }, m.added_by || "Not recorded"),
      h("td", { "data-label": "Takes a place" }, m.takes_place ? "Yes" : "No"),
      page.can_manage ? h("td", { "data-label": "Change" }, m.you ? h("span", { class: "muted small" }, "Another IT operator removes you")
        : kit.risky(`remove-${m.key}`, "Remove", `This will record that ${title(m)} (${m.title}) no longer works here. What they recorded stays, with their name as it was. Nothing is sent to them.`,
          kit.recorder(`confirm-remove-${m.key}`, `Remove ${title(m)}`, false, () => ({}), `/v1/people/${m.key}/removal`))) : null));
    const who = h("select", { id: "add-who" }, h("option", { value: "" }, "Choose a local sign-in"),
      page.candidates.map((c) => h("option", { value: c.key }, c.name ? `${c.name} · ${c.label}` : c.label)));
    const role = h("select", { id: "add-role" }, h("option", { value: "" }, "Choose a role"),
      page.roles.map((r) => h("option", { value: r.role }, `${r.title}${r.takes_place ? " · takes a place" : ""}${r.fits ? "" : " · does not fit the plan"}`)));
    const says = h("p", { id: "add-says", class: "muted", role: "status" }, "Choose a local sign-in and a role.");
    const add = h("div", { class: "row", id: "add-go", hidden: true }, kit.recorder("person-add", "Add this person", true, () => ({ sign_in: who.value, role: role.value }), "/v1/people"));
    const choose = () => {
      const chosen = page.roles.find((r) => r.role === role.value);
      const person = page.candidates.find((c) => c.key === who.value);
      add.hidden = !(chosen && person && chosen.fits);
      says.className = chosen && !chosen.fits ? "warning" : "muted";
      says.textContent = !chosen || !person ? (chosen ? `${chosen.does}${chosen.fits ? "" : ` ${chosen.why_not}`}` : "Choose a local sign-in and a role.")
        : !chosen.fits ? `Not possible on this plan. ${chosen.why_not} A business owner, a board reader or a reviewer can read here without taking a place.`
          : `This will record: ${person.name || person.label} works here as ${chosen.title}. ${chosen.does} Nothing is sent to them: tell them yourself that their sign-in is "${person.label}".`;
    };
    who.addEventListener("change", choose);
    role.addEventListener("change", choose);
    return h("div", { id: "people-page" },
      kit.head("People", "Who is meant to work in this workspace, in which role, since when and who added them."),
      h("div", { class: "notice-plain", id: "people-rules" },
        h("strong", {}, "No password here. "), page.rules[0],
        h("details", {}, h("summary", {}, "The rules that hold"), h("ul", {}, page.rules.slice(1).map((line) => h("li", {}, line))))),
      h("p", { id: "places" }, page.places.says),
      h("div", { class: "table-wrap" }, h("table", { class: "stack", id: "members" },
        h("thead", {}, h("tr", {}, ["Person", "Role", "Here since", "Added by", "Takes a place", page.can_manage ? "Change" : null].filter(Boolean).map((label) => h("th", { scope: "col" }, label)))),
        h("tbody", {}, rows))),
      h("p", { class: "muted small" }, page.says),
      page.can_manage ? h("div", { class: "card", id: "add-person" },
        h("h2", {}, "Give a sign-in a role"),
        h("p", { class: "muted" }, "One of this computer's local sign-ins is given one role here. No invitation or email is sent. To add somebody to the staff list, use ",
          h("a", { href: kit.link("/inventory/people", { add: "1" }), id: "to-add-person" }, "People in Inventory"), "."),
        h("div", { class: "form-grid" }, kit.field("add-who", "Who", who), kit.field("add-role", "Their role here", role)),
        says, add) : null,
      page.history.length ? kit.section("Who was added and removed", `${page.history.length} recorded`, false,
        h("ul", { class: "plain-list" }, page.history.map((x) => h("li", {}, `${kit.cap(x.what)} ${x.who}${x.role ? ` as ${x.role}` : ""} · ${kit.when(x.at)} · by ${x.by}`)))) : null);
  }

  // --- The workspace log, and counters of use ----------------------------------------------------
  const LOG_FILTERS = [["", "All", "all"], ["reads", "Reads", "reads"], ["writes", "Writes", "writes"], ["refused", "Refused", "refused"], ["assistant", "By an assistant", "assistant"]];
  async function viewLog() {
    const body = h("div", { id: "log-body" });
    const buttons = LOG_FILTERS.map(([only, label]) => h("button", { type: "button", class: "seg", id: `log-${only || "all"}` }, label));
    const show = async (only) => {
      const page = await kit.get("/v1/log", only ? { only, limit: 200 } : { limit: 200 });
      buttons.forEach((button, i) => {
        button.setAttribute("aria-pressed", String(LOG_FILTERS[i][0] === only));
        button.textContent = `${LOG_FILTERS[i][1]} (${page.counts[LOG_FILTERS[i][2]]})`;
      });
      kit.fill(body,
        page.entries.length ? h("div", { class: "table-wrap" }, h("table", { class: "stack", id: "log-table" },
          h("thead", {}, h("tr", {}, ["When", "Who", "Through", "Did", "Outcome"].map((label) => h("th", { scope: "col" }, label)))),
          h("tbody", {}, page.entries.map((e) => h("tr", {},
            h("td", { "data-label": "When" }, kit.timeWords(e.recorded_at, { seconds: true })),
            h("td", { "data-label": "Who" }, e.by_says),
            h("td", { "data-label": "Through" }, kit.cap(e.through)),
            h("td", { "data-label": "Did" }, e.did, e.subject ? [" ", h("span", { class: "mono small" }, e.subject)] : e.subject_withheld ? h("span", { class: "muted small" }, " · a record this role may not open") : null),
            h("td", { "data-label": "Outcome" }, e.refused ? kit.tag(`Refused: ${kit.words(e.outcome)}`, "medium") : kit.tag(e.kind === "write" ? "Recorded" : "Read", "plain")))))))
          : h("p", { class: "empty" }, "Nothing of this kind is in the log yet."),
        h("p", { class: "muted small" }, `Showing the newest ${page.shown}. ${page.says}`));
    };
    buttons.forEach((button, i) => button.addEventListener("click", () => show(LOG_FILTERS[i][0])));
    await show("");
    const usage = await kit.get("/v1/usage").catch(() => null);
    const csv = usage ? h("button", { type: "button", id: "usage-csv", class: "quiet-button", click: () => kit.download(usage.csv, "text/csv", "product-use.csv") }, "Download the counts (CSV)") : null;
    return h("div", { id: "log-page" },
      kit.head("Workspace log", "Who asked for what, in DeputyGuard or through an assistant, and whether it was refused."),
      h("div", { class: "segs", role: "group", "aria-label": "Which lines to show" }, buttons),
      body,
      usage ? kit.section("How the product was used, as counts", `${usage.counters.length} rows`, false,
        h("p", { class: "muted" }, usage.says),
        kit.table([{ label: "Day", cell: (c) => c.day }, { label: "Person (a code)", cell: (c) => h("span", { class: "mono" }, c.person) }, { label: "Role", cell: (c) => c.role },
          { label: "Part of the product", cell: (c) => kit.words(c.area) }, { label: "Calls", num: true, cell: (c) => c.calls }, { label: "Writes", num: true, cell: (c) => c.writes },
          { label: "Refused", num: true, cell: (c) => c.refused }], usage.counters.slice(-40), "Nothing has been counted yet."),
        h("div", { class: "row" }, csv)) : null);
  }

  // --- The pilot's paperwork ---------------------------------------------------------------------
  const OUTCOME = { found: ["Found", "ok"], missed: ["Missed", "high"], correctly_absent: ["Correctly absent", "ok"], unexpected: ["Listed, and should not be", "medium"] };
  function scoreCard(result, id) {
    return h("div", { class: "card", id },
      h("p", { class: "display" }, `${result.counts.found} found, ${result.counts.missed} missed, ${result.counts.unexpected} unexpected, ${result.counts.extra} extra.`),
      h("p", {}, result.says),
      kit.table([{ label: "Kind", cell: (r) => (r.kind === "ai_tool" ? "AI tool" : "System") }, { label: "Name", cell: (r) => kit.named(r.name) },
        { label: "Evaluator expected", cell: (r) => kit.cap(r.expected) }, { label: "Result", cell: (r) => kit.tag(...(OUTCOME[r.outcome] || [r.outcome, "plain"])) }], result.rows, "No row was scored."),
      result.extras.length ? [h("h4", {}, "Listed here, not on the evaluator's list"),
        h("ul", { class: "plain-list" }, result.extras.map((x) => h("li", {}, `${x.kind === "ai_tool" ? "AI tool" : "System"}: `, kit.named(x.name))))] : null,
      result.recorded ? h("p", { class: "muted small" }, kit.recordedLine(result.recorded, "Counts recorded")) : null);
  }
  function truthRows(text) {
    return text.split(/\r?\n/).map((line) => line.trim()).filter((line) => line && !/^kind\s*,/i.test(line)).map((line) => {
      const cells = line.split(",").map((cell) => cell.trim());
      return { kind: (cells[0] || "").toLowerCase(), name: cells.slice(1, -1).join(", "), expected: (cells[cells.length - 1] || "").toLowerCase() };
    });
  }
  async function viewPilot() {
    const page = await kit.get("/v1/pilot");
    const out = h("div", { id: "score-out" });
    const box = h("textarea", { id: "truth", rows: "6", spellcheck: "false", placeholder: "system,Invoice matcher,present" });
    const status = h("span", { class: "muted small", role: "status" });
    const go = h("button", { type: "button", class: "primary", id: "score-go" }, "Score against this list");
    go.addEventListener("click", async () => {
      const rows = truthRows(box.value);
      if (!rows.length) { status.textContent = "Paste at least one row: kind, name, expected."; return; }
      status.textContent = "Scoring.";
      try {
        const result = await kit.send("/v1/pilot/scores", { rows });
        status.textContent = "Scored. The counts are recorded; the rows are not kept.";
        kit.fill(out, scoreCard(result, "score-result"));
      } catch (error) { status.textContent = `Not scored: ${error.message}`; }
    });
    return h("div", { id: "pilot-page" },
      kit.head("Pilot workbook", "For someone evaluating DeputyGuard: what to write down first, how the result is scored, and what a dry run is here."),
      h("h2", {}, "The workbook"),
      page.workbook.map((sheet, i) => h("div", { class: "card", id: `sheet-${i}` },
        h("h3", {}, sheet.name), h("p", {}, sheet.purpose), h("pre", { class: "sample" }, sheet.csv),
        h("button", { type: "button", class: "quiet-button", click: () => kit.download(sheet.csv, "text/csv", sheet.name) }, "Download template (CSV)"))),
      h("h2", {}, "Scoring against what you already know"),
      h("ol", { class: "steps" }, page.scoring.map((line) => h("li", {}, line))),
      page.can_score ? h("div", { class: "card", id: "score-form" },
        kit.field("truth", "Rows from ground-truth.csv: kind, name, expected", box),
        h("p", { class: "muted small" }, "This will record: the counts of the result, with your name and the time. The rows you paste are compared and not kept."),
        h("div", { class: "row" }, go, status)) : null,
      out,
      page.example ? [h("h3", {}, "A worked example"), h("p", { class: "muted" }, page.example.note), scoreCard(page.example, "score-example")] : null,
      page.scores.length ? [h("h3", {}, "Scores recorded so far"), h("ul", { class: "plain-list", id: "scores" }, page.scores.map((sc) => h("li", {},
        `${sc.counts.found} found, ${sc.counts.missed} missed, ${sc.counts.unexpected} unexpected, ${sc.counts.extra} extra, from ${kit.count(sc.rows, "row")}. `, kit.recordedLine(sc))))] : null,
      h("h2", {}, "Dry run"),
      h("div", { class: "card", id: "dry-run" }, kit.tag("Not built as a switch", "medium"), h("p", {}, page.dry_run.says), h("ol", { class: "steps" }, page.dry_run.steps.map((line) => h("li", {}, line)))));
  }

  // --- Leaving DeputyGuard -----------------------------------------------------------------------
  async function viewLeaving() {
    const page = await kit.get("/v1/leaving");
    const status = h("span", { class: "muted small", role: "status" });
    const go = h("button", { type: "button", class: "primary", id: "export-go" }, "Download the export (JSON)");
    go.addEventListener("click", async () => {
      status.textContent = "Preparing.";
      try {
        const doc = await kit.get("/v1/leaving/export");
        kit.download(JSON.stringify(doc, null, 2), "application/json", "deputyguard-export.json");
        status.textContent = `Downloaded ${kit.count(doc.events.length, "entry", "entries")}. Records held by ${kit.list(doc.not_included)} are not in it.`;
      } catch (error) { status.textContent = `Not exported: ${error.message}`; }
    });
    return h("div", { id: "leaving-page" },
      kit.head("Leaving DeputyGuard", page.says),
      h("h2", {}, "What you take with you"),
      kit.table([{ label: "In the export", cell: (r) => r.what }, { label: "How many", num: true, cell: (r) => r.count }, { label: "What it is", cell: (r) => r.note }], page.export_holds),
      page.can_export ? h("div", { class: "row" }, go, status)
        : h("p", { class: "muted", id: "no-export" }, page.workspace.synthetic ? "A sample holds nothing of yours, so there is no export here. In a workspace of your own its IT operator downloads one from this page."
          : "The workspace's IT operator downloads the export. This role reads what it would hold."),
      h("h2", {}, "What still has to be managed by somebody"),
      h("div", { class: "table-wrap" }, h("table", { class: "stack", id: "remains" },
        h("thead", {}, h("tr", {}, ["What", "Now", "Who manages it afterwards"].map((label) => h("th", { scope: "col" }, label)))),
        h("tbody", {}, page.remains.map((r) => h("tr", {}, h("td", { "data-label": "What" }, r.what),
          h("td", { "data-label": "Now", class: "num" }, r.count === null ? "Not counted here" : r.count), h("td", { "data-label": "Afterwards" }, r.after)))))),
      h("h2", {}, "In this order"),
      h("ol", { class: "steps" }, page.steps.map((line) => h("li", {}, line))));
  }

  // --- A trend across periods --------------------------------------------------------------------
  async function viewTrend() {
    const page = await kit.get("/v1/trend");
    const columns = [...page.periods.map((p) => ({ label: `${kit.day(p.at)}${p.sample_label ? " (sample label)" : ""}`, figures: p.figures })), { label: "Now", figures: page.now }];
    const most = Math.max(1, ...columns.map((c) => c.figures.open_decisions || 0));
    return h("div", { id: "trend-page" },
      kit.head("Trend", "Whether open items, overdue items and coverage are better or worse than in the periods kept before."),
      h("ul", { class: "plain-list", id: "trend-says" }, page.says.map((line) => h("li", {}, line))),
      h("div", { class: "card" }, h("h3", {}, "Open decisions, period by period"),
        h("div", { class: "graph-scroll plain" }, kit.viz.bars({ label: "Open decisions in each period kept, and now", rows: columns.map((c) => ({ label: c.label, value: c.figures.open_decisions || 0, of: most,
          tone: c.label === "Now" ? "ok" : "warn", note: kit.count(c.figures.open_decisions || 0, "open decision") })) }))),
      h("div", { class: "table-wrap" }, h("table", { id: "trend-table" },
        h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Figure"), columns.map((c) => h("th", { scope: "col", class: "num" }, c.label)))),
        h("tbody", {}, FIGURES.map(([key, label]) => h("tr", {}, h("th", { scope: "row" }, label),
          columns.map((c) => h("td", { class: "num" }, c.figures[key] === undefined || c.figures[key] === null ? "Not kept" : c.figures[key]))))))),
      page.periods.length ? h("p", { class: "muted small" }, `Kept by: ${[...new Set(page.periods.map((p) => p.by))].join("; ")}.`) : null,
      h("p", { class: "muted small", id: "trend-note" }, page.note),
      h("p", {}, h("a", { class: "next quiet", href: kit.link("/brief") }, "Open the one-page brief")));
  }

  kit.routes.push([/^\/people$/, viewPeople, "people", "people"], [/^\/log$/, viewLog, "settings", "log"],
    [/^\/pilot$/, viewPilot, "settings", "pilot"], [/^\/leaving$/, viewLeaving, "settings", "leaving"], [/^\/trend$/, viewTrend, "reports", "trend"]);
  kit.nav.splice(Math.max(0, kit.nav.findIndex(([key]) => key === "settings")), 0, ["people", "People", "/people"]);

  // Reports: the brief and the trend are one press away.
  kit.extend("reports.top", ({ space }) => (can(space, "inventory.read") ? h("div", { class: "card", id: "brief-links" },
    h("h2", {}, "For a reader who will not open DeputyGuard"),
    h("p", { class: "muted" }, "One page that says what is not covered, what waits for a decision and who decides it, with a copy that leaves staff names out."),
    h("div", { class: "row" }, h("a", { class: "next", id: "open-brief", href: kit.link("/brief") }, "Open the one-page brief"),
      h("a", { class: "next quiet", id: "open-trend", href: kit.link("/trend") }, "Compare with earlier periods")),
    h("p", { class: "muted small" }, "The brief has a switch for the board copy. A board or committee reader added on People opens straight onto that copy and sees nothing else.")) : null));

  // Settings: the people of the workspace, its log, the pilot's paperwork and the way out.
  kit.extend("sources.end", ({ space }) => h("section", { class: "card", id: "people-links" },
    h("h2", {}, "People, log and leaving"),
    h("ul", { class: "plain-list" },
      h("li", {}, h("a", { href: kit.link("/people") }, "People"), ": who works here, in which role, and adding or removing a person."),
      can(space, "log.read") ? h("li", {}, h("a", { href: kit.link("/log") }, "Workspace log"), ": who asked for what and what was refused, with counts of use.") : null,
      can(space, "inventory.read") ? h("li", {}, h("a", { href: kit.link("/pilot") }, "Pilot workbook"), ": templates and scoring for someone evaluating DeputyGuard.") : null,
      can(space, "inventory.read") ? h("li", {}, h("a", { href: kit.link("/leaving") }, "Leaving DeputyGuard"), ": what you take with you and what still has to be managed.") : null)));

  kit.contribute("glossary", () => [
    { term: "Place", means: "A person who counts against the plan's limit on people. An IT operator, a viewer and a security lead take a place; roles that only answer, read or decide do not." },
    { term: "Board copy", means: "The one-page brief with staff given by role and not by name." },
    { term: "Weekly check", means: "A mark a person leaves to say they looked through a workspace this week. It also keeps that period's figures for the trend." },
    { term: "Period", means: "The figures kept at one weekly check. The trend compares periods; nothing is worked out for a period nobody kept." },
    { term: "Workspace log", means: "One line per call: who asked, in DeputyGuard or through an assistant, for which operation, and how it ended. No question, answer or content." },
    { term: "Waiting on you", means: "Work that is your role's to do next, or that names you. Everything else is Waiting on others." },
  ]);
}
