// DeputyGuard console: gap package "setup".
//
// Getting lists in, the inventory, plans, settings and sources.
//
// A package reads with kit.get and writes with kit.send, which opens only for a path listed in WRITES below.
// It reaches no network itself, keeps nothing in the browser and renders every imported string as text.
import { addHere } from "./ext-agent.js";

// The paths this package's own records are written through. Each is a record of this workspace and nothing else.
export const WRITES = [
  /^\/v1\/typed\/tools$/, /^\/v1\/typed\/people$/, /^\/v1\/typed\/people\/per_[0-9a-f]{20}\/leaving$/,
  /^\/v1\/products\/owners$/, /^\/v1\/assets\/agt_[0-9a-f]{20}\/ai-decision$/, /^\/v1\/assets\/agt_[0-9a-f]{20}\/marks$/,
  /^\/v1\/ai-use\/signals\/team$/,
  /^\/v1\/connectors\/(registry_api|mcp_inventory|scheduler|access_authority|endpoint_signals)\/schedule$/,
  /^\/v1\/schedules\/run$/,
];

// The kit, kept at install so that the screens this package owns in app.js can use the builders below.
let K = null;

const SIGN_TONE = { model_called: "medium", agent_seen: "medium", could_call: "plain", listed_ai: "plain", no_sign: "plain", ai_app: "plain" };
const MARK_WORDS = { sensitive: "Sensitive", out_of_scope: "Out of scope", operational_technology: "Operational technology" };
const SECTIONS = [["sources", "Sources"], ["connections", "Connections"], ["signals", "AI-use signals"], ["plan", "Plan"],
  ["rules", "Data rules"], ["imports", "Imports"]];

const quiet = (promise) => promise.catch((error) => { if (error && (error.status === 403 || error.status === 404)) return null; throw error; });
const by = (entry, verb = "Recorded") => (entry ? K.recordedLine(entry, verb) : null);

// A key worked out from a name is shown as what it is, never as a code somebody has to recognise.
export function keyWords(identifier) {
  return String(identifier || "").startsWith("name-") ? "identified by name" : identifier;
}

// What the inventory download holds, said beside every button that makes one (G-057).
export async function downloadSays() {
  const page = await quiet(K.get("/v1/inventory/everything"));
  return page ? page.download : null;
}

// --- Inventory: AI or not, for every system (G-074) --------------------------------------------------------------

export async function aiOrNot() {
  const { h, get, link, table, tag, named } = K;
  const page = await get("/v1/ai-or-not");
  const answer = (r) => (r.decision
    ? [h("strong", {}, r.decision.says), ` because ${r.decision.reason}`, h("div", { class: "muted small" }, by(r.decision.recorded, "Entered"), ". Not verified.")]
    : h("span", { class: "muted" }, "No answer recorded"));
  let form = null;
  if (page.can_decide && page.rows.length) {
    const which = h("select", { id: "ai-system" }, page.rows.map((r) => h("option", { value: r.id }, r.name)));
    const what = h("select", { id: "ai-answer" }, page.answers.map((a) => h("option", { value: a.answer }, a.says)));
    const why = h("input", { type: "text", id: "ai-reason", maxlength: "400" });
    const status = h("span", { class: "muted small", role: "status", id: "ai-status" });
    const go = h("button", { type: "button", id: "ai-record" }, "Record the answer");
    go.addEventListener("click", async () => {
      if (!why.value.trim()) { status.textContent = "Give the reason. Nothing was recorded."; return; }
      status.textContent = "Recording.";
      try { await K.send(`/v1/assets/${which.value}/ai-decision`, { answer: what.value, reason: why.value.trim() }); K.render(); } catch (error) { status.textContent = `Not recorded: ${error.message}`; }
    });
    form = h("div", { class: "card", id: "ai-decide" }, h("h3", {}, "Record an answer"), h("p", { class: "muted small" }, page.note),
      h("div", { class: "row" }, K.field("ai-system", "System", which), K.field("ai-answer", "Is it AI?", what), K.field("ai-reason", "Because", why), go, status));
  }
  return h("div", { class: "card", id: "ai-or-not" },
    h("h3", {}, "How much AI"),
    h("p", { id: "ai-says" }, page.says),
    page.systems ? h("div", { class: "graph-scroll plain", id: "ai-bar" }, K.viz.bars({ label: "How much AI: every system by the strongest sign a source has seen",
      rows: page.bars.map((b) => ({ label: b.label, value: b.count, of: page.systems, tone: b.code === "no_sign" || b.code === "listed_ai" ? "plain" : "warn", note: `${b.count} of ${page.systems}` })) })) : null,
    h("p", { class: "muted small", id: "ai-apps-say" }, page.apps_say),
    h("p", { class: "muted small", id: "ai-people-say" }, page.people_say),
    h("div", { id: "ai-every-system" }, table([
      { label: "System", cell: (r) => h("a", { href: link(`/asset/${r.id}`) }, named(r.name)) },
      { label: "Type", cell: (r) => r.kind_says },
      { label: "What sources show", cell: (r) => [tag(r.sign.says, SIGN_TONE[r.sign.code] || "plain"), r.sign.current || r.sign.code === "no_sign" || r.sign.code === "listed_ai" ? null : h("div", { class: "muted small" }, "Last known: its source is out of date")] },
      // Where nobody has answered for any system, the line above says so once and the column is left out.
      ...(page.rows.some((r) => r.decision) ? [{ label: "A person's answer", cell: answer }] : []),
      { label: "Owner", cell: (r) => (r.owner ? named(r.owner) : tag("Nobody named", "medium")) },
    ], page.rows, "No system is in this workspace yet.")),
    form);
}

// --- Inventory: who uses what (G-012) ----------------------------------------------------------------------------

export async function whoUses() {
  const { h, get, link, table, tag, named, count } = K;
  const page = await get("/v1/people/uses");
  return h("div", { class: "card", id: "who-uses" },
    h("h3", {}, "Who uses what"),
    h("p", { class: "muted small" }, page.says),
    page.people.length ? table([
      { label: "Main user", cell: (p) => named(p.user) },
      { label: "Computers", cell: (p) => p.computers.map((c) => h("div", {}, c.name ? [named(c.name), h("span", { class: "muted small mono" }, ` ${c.device}`)] : h("span", { class: "mono" }, c.device))) },
      { label: "AI apps", cell: (p) => (p.ai_apps ? p.apps.filter((a) => a.ai).map((a) => h("div", {}, h("a", { href: link(`/product/${a.product_id}`) }, named(a.name)))) : h("span", { class: "muted" }, "None named")) },
      { label: "Other applications", num: true, cell: (p) => p.apps.length - p.ai_apps },
    ], page.people) : (page.computers ? h("p", { class: "empty" }, "The computer lists name no main user, so nothing can be shown by person. Add a column for the main user to see this.") : null));
}

// --- Add information: where a list comes from (G-009) ------------------------------------------------------------

let guides = null;
export async function loadGuides() {
  if (!guides) guides = await K.get("/v1/import-guides");
  return guides;
}

// The steps for one list, a request a person can send, and a sample file. Nothing here sends anything.
export function guideFor(format, page) {
  const { h } = K;
  const guide = page ? page.guides.find((g) => g.format === format) : null;
  if (!guide) return null;
  const sample = h("button", { type: "button", class: "quiet-button", id: `sample-${format}` }, "Download a sample file");
  sample.addEventListener("click", () => K.download(guide.sample, "text/csv", `sample-${format.replace(/_/g, "-")}.csv`));
  return h("div", { class: "guide", id: `guide-${format}` },
    h("p", {}, h("strong", {}, "Who has it. "), guide.who),
    h("p", {}, h("strong", {}, "What it needs. "), guide.needs),
    guide.products.map((p) => h("div", { class: "guide-product" }, h("h4", {}, p.product), h("ol", {}, p.steps.map((step) => h("li", {}, step))))),
    h("p", { class: "muted small" }, page.notice),
    h("details", {}, h("summary", {}, "A request you can send to whoever has it"), h("pre", { class: "sample", id: `ask-${format}` }, guide.ask),
      h("div", { class: "row" }, K.copyButton(`copy-ask-${format}`, "Copy the request", guide.ask))),
    h("div", { class: "row" }, sample, h("span", { class: "muted small" }, "A small made-up file in the layout this page reads.")));
}

// --- Plans side by side (G-017, G-019) ---------------------------------------------------------------------------

// A closed disclosure that loads the comparison when it is opened. No price, no purchase and no trial exist here.
export function comparePlans(id = "compare-plans") {
  const { h, table } = K;
  const body = h("div", { class: "compare-body" });
  const box = h("details", { class: "compare-plans", id }, h("summary", {}, "Compare plans"), body);
  let loaded = false;
  box.addEventListener("toggle", async () => {
    if (!box.open || loaded) return;
    loaded = true;
    body.replaceChildren(h("p", { class: "muted" }, "Loading."));
    const page = await K.get("/v1/plans").catch(() => null);
    if (!page) { loaded = false; body.replaceChildren(h("p", { class: "error" }, "The comparison could not be read just now.")); return; }
    const cell = (plan, value) => (value === null ? "No limit" : String(value));
    body.replaceChildren(
      h("div", { id: `${id}-limits` }, table([{ label: "Limit", cell: (l) => l.says },
        ...page.plans.map((p) => ({ label: p.current ? `${p.edition} (this workspace)` : p.edition, num: true, cell: (l) => cell(p, p.limits[l.name]) }))], page.limits)),
      h("div", { id: `${id}-features` }, table([{ label: "Included", cell: (f) => f.says },
        ...page.plans.map((p) => ({ label: p.edition, cell: (f) => (p.includes[f.name] ? "Yes" : "") }))], page.features)),
      h("p", { class: "muted small" }, `On every plan: ${page.always.join("; ")}.`),
      h("p", { class: "muted small", id: `${id}-note` }, page.note));
  });
  return box;
}

// --- Add information: typing a tool, a person or a leaving date (G-011) ------------------------------------------

export async function typedForms() {
  const { h, field } = K;
  const [owners, space] = await Promise.all([quiet(K.get("/v1/owners")), quiet(K.workspace())]);
  const adds = Boolean(space && space.operations.includes("person_record_add"));
  const people = owners ? owners.owners.filter((p) => p.roster_status === "active" || p.roster_status === "on_leave" || p.roster_status === "leaving") : [];
  const result = h("p", { class: "muted small", id: "typed-result", role: "status" });
  const record = (id, label, build, path, done) => {
    const button = h("button", { type: "button", id }, label);
    button.addEventListener("click", async () => {
      result.textContent = "Recording.";
      try {
        const made = await K.send(typeof path === "function" ? path() : path, build());
        if (done && made.asset && K.ID.test(made.asset.id || "")) { done(made); return; }
        K.state.typed = made.says;
        K.render();
      } catch (error) {
        result.textContent = `Not recorded: ${error.message}`;
      }
    });
    return button;
  };
  const toolName = h("input", { type: "text", id: "typed-tool-name", maxlength: "120" });
  const toolType = h("select", { id: "typed-tool-type" }, [["tool", "An AI tool"], ["automation", "An automation"], ["agent", "An agent"]].map(([v, l]) => h("option", { value: v }, l)));
  const toolFor = h("input", { type: "text", id: "typed-tool-purpose", maxlength: "300" });
  const toolOwner = h("select", { id: "typed-tool-owner" }, h("option", { value: "" }, "Nobody yet"), people.filter((p) => p.roster_status !== "leaving").map((p) => h("option", { value: p.id }, p.display_name)));
  const leaver = h("select", { id: "typed-leaver" }, h("option", { value: "" }, "Choose a person"), people.map((p) => h("option", { value: p.id }, p.display_name)));
  const lastDay = h("input", { type: "date", id: "typed-last-day" });
  if (K.state.typed) { result.textContent = K.worded(K.state.typed); K.state.typed = null; }
  const clean = (body) => Object.fromEntries(Object.entries(body).filter(([, v]) => v !== "" && v !== null));
  return h("div", { class: "card", id: "typed-forms" },
    h("h2", {}, "No file? Type it in"),
    h("p", { class: "muted" }, "For one tool, one person or one leaving date. What is typed is kept apart from what a file says, with the name of whoever typed it, and a newer file has the last word."),
    result,
    h("details", { id: "typed-tool" }, h("summary", {}, "Add a tool, an automation or an agent"),
      h("div", { class: "row" }, field("typed-tool-name", "What it is called", toolName), field("typed-tool-type", "It is", toolType)),
      h("div", { class: "row" }, field("typed-tool-purpose", "What it is for (optional)", toolFor), field("typed-tool-owner", "Who answers for it", toolOwner)),
      h("div", { class: "row" }, record("typed-tool-add", "Add to your list", () => clean({ name: toolName.value.trim(), type: toolType.value, purpose: toolFor.value.trim(), owner_id: toolOwner.value }), "/v1/typed/tools",
        // Adding one system ends on its record, which says that it worked and what comes next.
        (made) => { K.state.arrived = { id: made.asset.id, says: made.says }; location.hash = K.link(`/asset/${made.asset.id}`); }),
      adds ? addHere(toolOwner, { id: "tool-owner", then: "Add the system to keep it." }) : null)),
    h("p", { id: "typed-person" }, "To add one person: ", h("a", { href: K.link("/inventory/people", { add: "1" }) }, "People in Inventory"),
      ". It looks for somebody of the same name first."),
    people.length ? h("details", { id: "typed-leaving" }, h("summary", {}, "Record that somebody is leaving"),
      h("p", { class: "muted small" }, "Their last day, without importing the staff list again. What they answer for then shows as needing a new owner."),
      h("div", { class: "row" }, field("typed-leaver", "Who", leaver), field("typed-last-day", "Their last day", lastDay)),
      h("div", { class: "row" }, record("typed-leaving-add", "Record the last day", () => ({ end_date: lastDay.value }), () => `/v1/typed/people/${leaver.value}/leaving`))) : null);
}

// --- Settings in sections (G-105), with one count of sources (G-038) ---------------------------------------------

// Each part of Settings is one section. All of them stay in the page; one is shown at a time and each has its
// own address, so a link can open the part it means and the back button returns to the part before.
export function settingsSections(current, parts) {
  const { h, link } = K;
  const open = SECTIONS.some(([key]) => key === current) ? current : "sources";
  const tab = (key, label) => {
    const button = h("button", { type: "button", role: "tab", id: `settings-tab-${key}`, "aria-selected": key === open ? "true" : "false", "aria-controls": `settings-${key}` }, label);
    button.addEventListener("click", () => { location.hash = link(`/sources/${key}`); });
    return button;
  };
  return [
    h("div", { class: "tabs", id: "settings-sections", role: "tablist", "aria-label": "Parts of Settings" },
      SECTIONS.filter(([key]) => parts[key]).map(([key, label]) => tab(key, label))),
    SECTIONS.filter(([key]) => parts[key]).map(([key, label]) =>
      h("section", { class: "settings-section", id: `settings-${key}`, "data-section": key, hidden: key !== open, role: "tabpanel", "aria-label": label }, parts[key])),
  ];
}

export async function sourceAccount() {
  const { h, table, tag, named, when } = K;
  const page = await K.get("/v1/sources/account");
  return [
    h("p", { class: "counts-lead", id: "source-count" }, page.count.says),
    h("p", { class: "muted small" }, page.says),
    h("div", { id: "sources-account" }, table([
      { label: "Source", cell: (s) => named(s.label) },
      { label: "State", cell: (s) => [tag(s.status_says, s.status === "fresh" ? "ok" : "medium"), s.reasons.map((r) => h("div", { class: "muted small" }, r.says))] },
      { label: "How what it holds arrived", cell: (s) => [s.arrived.says, s.arrived.by && s.arrived.how === "typed" ? h("div", { class: "muted small" }, by(s.arrived.by, "Last typed")) : null] },
      { label: "Last complete", cell: (s) => (s.last_success_at ? when(s.last_success_at) : h("span", { class: "muted" }, "Never")) },
      { label: "Who looks after it", cell: (s) => named(s.owner) },
    ], page.sources, "No source is expected yet. Import a list to add one.")),
  ];
}

// --- Settings: data rules (G-106, G-107) --------------------------------------------------------------------------

export async function dataRules() {
  const { h, table, field } = K;
  const page = await K.get("/v1/data-rules");
  const f = page.file_only;
  const toggle = page.can_change ? K.recorder("file-only-save", f.on ? "Allow connections again" : "Take files only", false, () => ({ file_only: f.on ? "off" : "on" }), "/v1/settings") : null;
  const days = h("input", { type: "number", id: "signal-days", min: "0", max: "730", value: String(page.signals.retention_days) });
  const group = h("input", { type: "number", id: "signal-group", min: "0", max: "20", value: String(page.signals.min_group) });
  return [
    h("div", { class: `card${f.on ? " medium" : ""}`, id: "file-only" },
      h("h3", {}, "Files only"),
      h("p", { id: "file-only-says" }, h("strong", {}, f.on ? "On. " : "Off. "), f.says),
      h("p", { class: "muted small" }, f.connected_says),
      f.recorded ? h("p", { class: "muted small", id: "file-only-by" }, by(f.recorded, f.on ? "Turned on" : "Turned off")) : h("p", { class: "muted small" }, "Nobody has changed this setting."),
      toggle ? h("div", { class: "row" }, toggle) : null),
    h("div", { class: "card", id: "fields-taken" },
      h("h3", {}, "What is taken from a file, and where it is kept"),
      h("p", {}, page.fields_say),
      h("p", { class: "muted" }, page.stored.where, " ", page.stored.files),
      h("details", {}, h("summary", {}, "The columns taken from each list"),
        table([{ label: "List", cell: (r) => r.label }, { label: "Columns taken", cell: (r) => r.taken.map((x) => K.words(x)).join(", ") }], page.fields))),
    h("div", { class: "card", id: "signal-rules" },
      h("h3", {}, "Rules for AI-use signals"),
      h("p", { id: "signal-rules-says" }, page.signals.says),
      page.can_change ? h("div", { class: "row" }, field("signal-days", "Count a signal for this many days (0 for no rule)", days),
        field("signal-group", "Smallest group of computers to show (0 for no rule)", group),
        K.recorder("signal-rules-save", "Save signal rules", false, () => ({ signal_retention_days: Number(days.value), signal_min_group: Number(group.value) }), "/v1/settings")) : null),
    h("div", { class: "card", id: "marks-summary" },
      h("h3", {}, "Marks on systems"),
      h("p", { class: "muted" }, "A person can mark a system on its own page. A mark changes what is shown and counted here and nothing about the system."),
      h("ul", { class: "plain-list" }, page.marks.choices.map((m) => h("li", {}, `${page.marks.counts[m.mark]} marked. `, m.says)))),
  ];
}

// --- Settings: read schedules (G-102) -----------------------------------------------------------------------------

export async function schedules() {
  const { h, table, tag, when } = K;
  const page = await quiet(K.get("/v1/schedules"));
  if (!page || !page.schedules.length) return null;
  const tone = { due: "medium", backing_off: "medium", stopped: "high", waiting: "ok" };
  const status = h("span", { class: "muted small", role: "status", id: "schedule-status" });
  const pick = h("select", { id: "schedule-key" }, page.schedules.map((s) => h("option", { value: s.key }, s.title)));
  const hours = h("input", { type: "number", id: "schedule-hours", min: "0", max: "168", value: "24" });
  const save = h("button", { type: "button", id: "schedule-save" }, "Save the schedule");
  save.addEventListener("click", async () => {
    status.textContent = "Recording.";
    try { await K.send(`/v1/connectors/${pick.value}/schedule`, { every_hours: Number(hours.value) }); K.render(); } catch (error) { status.textContent = `Not recorded: ${error.message}`; }
  });
  const run = h("button", { type: "button", id: "schedule-run" }, "Read what is due now");
  run.addEventListener("click", async () => {
    status.textContent = "Reading.";
    try { const made = await K.send("/v1/schedules/run", {}); K.state.scheduleSaid = made.says; K.render(); } catch (error) { status.textContent = `Not read: ${error.message}`; }
  });
  if (K.state.scheduleSaid) { status.textContent = K.worded(K.state.scheduleSaid); K.state.scheduleSaid = null; }
  return [
    h("h2", { id: "schedules-head" }, "Read schedules"),
    h("p", { class: "muted", id: "schedules-simulation" }, page.simulation),
    h("p", { class: "muted small" }, page.rules),
    h("div", { id: "schedules" }, table([
      { label: "Connection", cell: (s) => s.title },
      { label: "Read every", cell: (s) => (s.every_hours ? K.count(s.every_hours, "hour") : "No schedule") },
      { label: "Now", cell: (s) => [tone[s.state] ? tag(K.cap(K.words(s.state)), tone[s.state]) : null, " ", s.says] },
      { label: "Last read", cell: (s) => (s.last_read_at ? when(s.last_read_at) : "Never") },
      { label: "Next due", cell: (s) => (s.next_due_at ? when(s.next_due_at) : "") },
    ], page.schedules)),
    page.can_manage ? h("div", { class: "row" }, K.field("schedule-key", "Connection", pick), K.field("schedule-hours", "Hours between reads (0 for none)", hours), save, run, status) : null,
  ];
}

// The workspace's rules for signal data, said beside the signals they shape, and a team a person may name.
export function signalRules(signals) {
  const { h } = K;
  if (!signals || !signals.rules) return null;
  const unnamed = signals.rows.filter((r) => r.team_basis !== "source");
  let form = null;
  if (signals.rules.can_name_team && unnamed.length) {
    const which = h("select", { id: "signal-team-row" }, unnamed.map((r) => h("option", { value: r.catalog }, r.catalog)));
    const team = h("input", { type: "text", id: "signal-team-name", maxlength: "80" });
    form = h("div", { class: "row" }, K.field("signal-team-row", "Product or workload", which), K.field("signal-team-name", "Team that answers for it", team),
      K.recorder("signal-team-save", "Name the team", false, () => ({ catalog: which.value, ...(team.value.trim() ? { team: team.value.trim() } : {}) }), "/v1/ai-use/signals/team"));
  }
  return h("div", { class: "card", id: "signal-rules-here" },
    h("p", { class: "muted small", id: "signal-rules-note" }, signals.rules.says, " ", h("a", { href: K.link("/sources/rules") }, "Change the rules")),
    form ? [h("p", { class: "muted small" }, "Where the source names no team, a person can. It is shown as named by a person."), form] : null);
}

// How a signal row says who answers for it: the source, or the person who named a team here.
export function teamCell(r) {
  const { h, named } = K;
  if (!r.accountable_team) return h("span", { class: "muted" }, "Not named by the source");
  return [named(r.accountable_team), r.team_basis === "person" ? h("div", { class: "muted small" }, `Named by ${r.team_named_by.by_says}, not by the source`) : null];
}

// --- blocks on other packages' screens ----------------------------------------------------------------------------

async function summary() {
  return quiet(K.get("/v1/setup/summary"));
}

function notIncluded(page) {
  const { h, when } = K;
  if (!page || !page.left_out.length) return null;
  return h("div", { class: "card medium", id: "not-included" },
    h("h2", {}, "Not included"),
    h("ul", { class: "unknowns" }, page.left_out.map((item) => h("li", {}, item.says,
      item.names && item.names.length ? ` Left out: ${item.names.map((n) => String(n)).join(", ")}${item.names_omitted ? ` and ${item.names_omitted} more` : ""}.` : "",
      item.recorded ? h("div", { class: "muted small" }, by(item.recorded, "Imported")) : null))),
    h("p", { class: "muted small" }, "Left out means not in this workspace and not assessed. It does not mean clean. ",
      h("a", { href: K.link("/sources/plan") }, "See the plan's limits")));
}

// What no source covers, and how the figures on the workbench relate to the inventory. The measures themselves are
// stated once, on Inventory > Coverage, and the sentence about sources is the one every screen gives (INF-1 to INF-3).
function coverageNote(page, measures) {
  const { h } = K;
  if (!page) return null;
  const c = page.coverage;
  return h("div", { class: "card", id: "coverage-number" },
    measures ? h("p", { id: "coverage-headline" }, h("span", { id: "today-source-count" }, measures.coverage.detail), " ", h("a", { href: K.link("/inventory/coverage") }, "How this is counted")) : null,
    h("details", { id: "no-source-for" }, h("summary", {}, "What no source here covers at all"),
      h("ul", { class: "unknowns" }, c.no_source_for.map((line) => h("li", {}, line))),
      h("p", { class: "muted small" }, "Nothing here says these are clean, and their size is not known.")),
    h("details", { id: "today-counts" }, h("summary", {}, "How the figures on this page relate to the inventory"),
      h("p", {}, page.counts.says.systems), h("p", {}, page.counts.says.today), h("p", { class: "muted" }, page.counts.says.deployments)));
}

function notCovered(id) {
  return async () => {
    const [page, measures] = await Promise.all([quiet(K.get("/v1/coverage/summary")), K.slot("measures")]);
    if (!page) return null;
    const { h } = K;
    const said = measures ? [measures.assessed, measures.reviewed].filter((m) => m.figure !== null).map((m) => `${m.says}.`).join(" ") : "";
    return h("div", { class: "card", id },
      h("h2", {}, "What this does not cover"),
      said ? h("p", {}, said) : null,
      h("ul", { class: "unknowns" }, page.no_source_for.map((line) => h("li", {}, line)), page.gaps.map((line) => h("li", {}, line))),
      h("p", { class: "muted small" }, "No source in this workspace covers the first of these. Nothing here says they are clean, and their size is not known."));
  };
}

async function marksBlock(context) {
  const { h, tag } = K;
  if (!context.id) return null;
  const page = await quiet(K.get(`/v1/assets/${context.id}/marks`));
  if (!page || (!page.marks.length && !page.can_mark)) return null;
  let form = null;
  if (page.can_mark) {
    const which = h("select", { id: "mark-which" }, page.choices.map((c) => h("option", { value: c.mark }, MARK_WORDS[c.mark])));
    const why = h("input", { type: "text", id: "mark-reason", maxlength: "300" });
    const status = h("span", { class: "muted small", role: "status", id: "mark-status" });
    const act = (id, label, on) => {
      const button = h("button", { type: "button", id }, label);
      button.addEventListener("click", async () => {
        status.textContent = "Recording.";
        try { await K.send(`/v1/assets/${context.id}/marks`, { mark: which.value, on, ...(why.value.trim() ? { reason: why.value.trim() } : {}) }); K.render(); } catch (error) { status.textContent = `Not recorded: ${error.message}`; }
      });
      return button;
    };
    form = h("details", { id: "mark-form" }, h("summary", {}, "Mark this system"),
      h("p", { class: "muted small" }, page.says),
      h("div", { class: "row" }, K.field("mark-which", "Mark", which), K.field("mark-reason", "Because", why), act("mark-on", "Put the mark on", "on"), act("mark-off", "Take the mark off", "off"), status));
  }
  return h("div", { class: "card", id: "asset-marks" },
    page.marks.length ? h("ul", { class: "plain-list", id: "asset-marks-list" }, page.marks.map((m) => h("li", {}, tag(MARK_WORDS[m.mark], "medium"), ` ${m.says} Reason: ${m.reason}. `,
      h("span", { class: "muted small" }, by(m.recorded, "Marked"))))) : h("p", { class: "muted small" }, "No mark is on this system."),
    form);
}

export function install(kit) {
  K = kit;
  const { h } = kit;

  // Settings has a part for each section, each with its own address.
  const sources = kit.routes.find((route) => route[3] === "sources");
  if (sources) kit.routes.push([/^\/sources\/([a-z]+)$/, sources[1], sources[2], "sources"]);

  // Today: what an import left out, kept until the whole list is in (G-013), and coverage as one number (G-075).
  kit.extend("today.top", async () => {
    const [page, measures] = await Promise.all([summary(), kit.slot("measures")]);
    return [notIncluded(page), coverageNote(page, measures)];
  });
  // Reports: the coverage every report is counted from, and what the inventory download holds (G-057).
  kit.extend("reports.top", async () => {
    const [d, measures] = await Promise.all([downloadSays(), kit.slot("measures")]);
    return [measures ? h("p", { id: "reports-coverage" }, `${measures.coverage.says}. `, h("a", { href: kit.link("/inventory/coverage") }, "How this is counted")) : null,
      d ? h("p", { class: "muted", id: "download-says" }, d.says, ` As of ${kit.when(d.as_of)}.`) : null];
  });
  // A system's page: what a person marked it as (G-106).
  kit.extend("asset.top", marksBlock);
  // The review and the report that leave the building name what no source covers (G-075).
  kit.extend("exam.end", notCovered("exam-not-covered"));
  kit.extend("report.end", notCovered("report-not-covered"));

  // One count of sources and one account of the inventory counts, for any screen that states either (G-037, G-038).
  kit.provide("sourceCount", async () => { const page = await summary(); return page ? page.sources : null; });
  kit.provide("inventoryCounts", async () => { const page = await summary(); return page ? page.counts : null; });
  kit.provide("comparePlans", (id) => comparePlans(id));

  // The one-page brief: coverage as a figure, and the limits a reader must know.
  kit.contribute("brief", async ({ measures }) => {
    const page = await summary();
    // The same two measures for every reader, each under its own name. What is not assessed is the brief's own line.
    const shown = measures ? [measures.approved, measures.reviewed].filter((m) => m && m.of > 0) : [];
    return [
      ...shown.map((m) => ({ part: "tile", text: `${m.of === 1 ? "system" : "systems"} ${m.label.toLowerCase()}`, figure: m.figure, of: m.of, who: null, due: null })),
      ...(page ? page.left_out : []).map((item) => ({ part: "limit", text: item.says, figure: item.left, of: item.in_file, who: null, due: null })),
      ...(page ? [{ part: "limit", text: page.coverage.not_covered_says, figure: null, of: null, who: null, due: null }] : []),
    ];
  });
  kit.contribute("glossary", () => [
    { term: "Your list", means: "The automations, agents and tools you imported or typed in yourself. A registry export and what a connection reads are separate sources." },
    { term: "AI app", means: "An application with AI features that a computer list or an application summary names. It is not a system on your list until somebody adds it." },
    { term: "Left out", means: "Named by a file and not kept because of a plan limit. It is not assessed, which is not the same as clean." },
    { term: "No sign of AI seen", means: "No connected source showed a sign of AI for this system. It does not mean the system is not AI." },
    { term: "Identified by name", means: "The file had no staff number or key, so the name itself tells this person or system apart. Two with the same name cannot be told apart." },
    { term: "Files only", means: "A workspace setting that refuses every connection. Lists come in as files a person chooses." },
    { term: "Read schedule", means: "How often a connection is to be read. In this build a read happens when a person asks for what is due." },
    { term: "Mark", means: "What a person recorded about a system: sensitive, out of scope or operational technology. It changes what is shown here and nothing about the system." },
  ]);
}
