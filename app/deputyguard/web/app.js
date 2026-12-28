// DeputyGuard console for the local prototype.
//
// It reads through one request helper, renders every imported string as text, keeps nothing in
// browser storage and loads nothing from another origin. It sends reads only. A file chosen for
// preview is parsed in this page and is never sent anywhere.

import { detectFormat, mapRows, parseCsv, sourceTime, summarize } from "./preview.js";

const PRODUCT = "DeputyGuard";
const DEFAULT_PRINCIPAL = "acct-tech";
// Sample sign-ins seeded on the server. Picking one is not authentication.
const PRINCIPALS = [
  { key: "acct-tech", label: "Sample workspace · Professional plan" },
  { key: "premium-tech", label: "Same evidence · Premium plan" },
  { key: "north-tech", label: "Separate organization · Essentials plan" },
  { key: "lab-tech", label: "Empty workspace · Free plan" },
];
const ID = /^(?:agt|per|prd|ev|fnd|res|dep)_[0-9a-f]{20}$/;
const CONSOLE_PATH = /^\/#(\/[a-z]+(?:\/[a-z]+)?(?:\/[a-z]+_[0-9a-f]{20})?)$/;
const FILE_LIMIT = 5 * 1024 * 1024;
// The two schemas this build previews. Other formats the server knows are not offered here.
const PREVIEW_FORMATS = ["aggregate_apps", "device_software"];

const state = {
  principal: DEFAULT_PRINCIPAL, ticket: 0, statics: null, preview: null, lastPath: null,
  current: null, previous: null, clicked: null, opener: null, focus: null, workspaces: {},
};

// --- requests ----------------------------------------------------------------------------------

class ApiError extends Error {
  constructor(status, code, message) {
    super(message || "The request failed.");
    this.status = status;
    this.code = code;
  }
}

async function call(path, { text = false, signed = true } = {}) {
  const headers = {};
  if (signed) headers.Authorization = `Bearer local-fixture-${state.principal}`;
  const response = await fetch(path, {
    method: "GET", headers, cache: "no-store", credentials: "omit", redirect: "error", referrerPolicy: "no-referrer",
  });
  if (text && response.ok) return response.text();
  let data = null;
  try { data = await response.json(); } catch { data = null; }
  if (!response.ok) {
    const error = data && data.error ? data.error : {};
    throw new ApiError(response.status, error.code || "http_error", error.message);
  }
  return data;
}

function get(path, params) {
  const query = new URLSearchParams(params || {}).toString();
  return call(query ? `${path}?${query}` : path);
}

async function statics() {
  if (!state.statics) {
    const [formats, catalog] = await Promise.all([
      call("/ui/formats.json", { signed: false }), call("/ui/catalog.json", { signed: false })]);
    state.statics = { formats: formats.formats.filter((f) => PREVIEW_FORMATS.includes(f.id)), catalog };
  }
  return state.statics;
}

async function workspace() {
  if (!state.workspaces[state.principal]) state.workspaces[state.principal] = await get("/v1/workspace");
  return state.workspaces[state.principal];
}

// --- small helpers -----------------------------------------------------------------------------

function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (name === "class") el.className = value;
    else if (typeof value === "function") el.addEventListener(name, value);
    else if (value === true) el.setAttribute(name, "");
    else el.setAttribute(name, String(value));
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

const when = (iso) => (iso ? iso.replace("T", " ").replace(/:\d\d(?:\.\d+)?Z$/, " UTC") : "not known");
const day = (iso) => (iso ? iso.slice(0, 10) : "");
const words = (code) => String(code === null || code === undefined ? "" : code).replace(/_/g, " ");
const cap = (text) => text.charAt(0).toUpperCase() + text.slice(1);
const count = (n, noun) => `${n} ${noun}${n === 1 ? "" : "s"}`;
const nm = (ref) => (ref ? ref.display_name || ref.native.id : "");

function link(path, extra) {
  const params = new URLSearchParams(extra || {});
  if (state.principal !== DEFAULT_PRINCIPAL) params.set("as", state.principal);
  const query = params.toString();
  return `#${path}${query ? `?${query}` : ""}`;
}

// A console link from a response is used only if it has the exact shape this console serves.
function fromConsole(value) {
  const match = typeof value === "string" ? CONSOLE_PATH.exec(value) : null;
  return match ? link(match[1]) : null;
}

const tag = (text, kind) => h("span", { class: `tag${kind ? ` ${kind}` : ""}` }, text);

function evidence(ids, label = "Evidence") {
  if (!ids || !ids.length) return null;
  const shown = ids.slice(0, 12);
  return h("details", { class: "evidence" },
    h("summary", {}, `${label} (${ids.length})`),
    h("ul", {},
      shown.map((id) => h("li", {}, ID.test(id) ? h("a", { class: "mono", href: link(`/evidence/${id}`) }, id) : h("span", { class: "mono" }, id))),
      ids.length > shown.length ? h("li", { class: "muted" }, `and ${ids.length - shown.length} more`) : null));
}

function table(columns, rows, emptyText) {
  if (!rows.length) return h("p", { class: "empty" }, emptyText || "Nothing to show.");
  return h("div", { class: "table-wrap" }, h("table", {},
    h("thead", {}, h("tr", {}, columns.map((c) => h("th", { scope: "col", class: c.num ? "num" : null }, c.label)))),
    h("tbody", {}, rows.map((row) => h("tr", {}, columns.map((c) => h("td", { class: c.num ? "num" : null }, c.cell(row))))))));
}

function head(title, lede, crumbs) {
  document.title = `${title} · ${PRODUCT}`;
  return [crumbs ? h("p", { class: "crumbs" }, crumbs) : null, h("h1", {}, title), lede ? h("p", { class: "lede" }, lede) : null];
}

function asOf(context) {
  const stale = context.sources.filter((s) => s.status !== "fresh");
  return `As of ${when(context.generated_at)} · ${context.sources.length - stale.length} of ${context.sources.length} sources current`
    + (stale.length ? ` · not current: ${stale.map((s) => s.label).join(", ")}` : "");
}

function about(context) {
  return h("details", { class: "card section" },
    h("summary", {}, "About this answer", h("span", { class: "hint" }, `${context.workspace.label} · ${asOf(context)}`)),
    context.unknowns.length
      ? [h("h4", {}, "What this does not show"), h("ul", { class: "unknowns" }, context.unknowns.map((u) => h("li", {}, u)))]
      : h("p", { class: "muted" }, "Every connected source is current and no boundary is unconnected."),
    h("h4", {}, "Sources"),
    table([
      { label: "Source", cell: (s) => s.label },
      { label: "Status", cell: (s) => tag(SOURCE[s.status] || words(s.status), s.status === "fresh" ? "ok" : "medium") },
      { label: "Last checked", cell: (s) => when(s.last_checked_at) },
      { label: "Covers up to", cell: (s) => when(s.last_observed_at) },
    ], context.sources, "No source is configured."));
}

const SOURCE = { fresh: "Current", stale: "Out of date", degraded: "Incomplete", never_collected: "Nothing received", not_connected: "Not connected" };
const CONFIDENCE = { confirmed: "Confirmed", potential: "Potential", unknown: "Unknown" };
const CERTAINTY = { confirmed: "Confirmed by a source", declared: "Declared by the owner", observed: "Observed", potential: "Potential", unknown: "Unknown" };
const ROSTER = {
  active: "Active", leaving: "Leaving", departed: "Left", on_leave: "On leave", not_on_roster: "No longer on the roster",
  not_matched: "Reference not on any roster", name_only: "Name only, no staff reference", unassigned: "Nobody named",
  roster_unavailable: "No roster imported",
};
const REGISTER = { active: "In the register", proposed: "Proposed", retiring: "Being retired", retired: "Recorded as retired", removed: "Removed from the register" };

// --- first visit -------------------------------------------------------------------------------

async function viewWelcome() {
  document.title = PRODUCT;
  return h("div", { class: "welcome" },
    h("h1", {}, "Find the AI tools and automations your team relies on."),
    h("p", { class: "pitch" }, "Find the AI your business uses. See what it can do. Turn it off safely when the work is done."),
    h("div", { class: "choices" },
      h("a", { class: "next", href: link("/today") }, "Try sample workspace"),
      h("a", { class: "next quiet", href: link("/preview") }, "Preview inventory file")),
    h("div", { class: "card" },
      h("h3", {}, "What you are looking at"),
      h("ul", { class: "unknowns" },
        h("li", {}, "The sample workspace is a fictional 94-person accounting firm. Its people, devices and systems are invented."),
        h("li", {}, "Supplied as demo facts: 94 managed devices, 81 of which reported; the staff roster; the asset register; the plan each workspace is on."),
        h("li", {}, "Worked out from the sample evidence: every item on Today, every passport, and the departure preview."),
        h("li", {}, "A file you preview is read in this browser and is not sent or saved. This build has no live connection to any system."))));
}

// --- Today -------------------------------------------------------------------------------------

// The button says where it goes. What to do next is stated in words beside it, because this build
// opens views and changes nothing.
function findingItem(f) {
  const action = f.next_actions.find((a) => fromConsole(a.console));
  const target = action ? fromConsole(action.console) : null;
  return h("li", { class: f.consequence },
    h("div", { class: "q-body" },
      h("div", { class: "q-title" }, target ? h("a", { href: target }, f.title) : f.title),
      h("p", { class: "q-detail" }, f.detail),
      h("div", { class: "row" },
        tag(`${cap(f.consequence)} consequence`, f.consequence === "low" ? "" : f.consequence),
        tag(CONFIDENCE[f.confidence] || words(f.confidence), "plain"),
        f.status === "cannot_recheck" ? tag("Cannot recheck: source not current", "medium") : null,
        f.due ? tag(`Due ${f.due}`, "plain") : null,
        h("span", { class: "muted small" }, count(f.supporting_records, "supporting record"),
          f.first_seen ? ` · first seen ${day(f.first_seen)}` : "")),
      h("p", { class: "q-step" }, h("strong", {}, "Next: "), f.next_step),
      f.unknowns.length ? h("ul", { class: "unknowns" }, f.unknowns.map((u) => h("li", {}, u))) : null,
      evidence(f.evidence)),
    target ? h("a", { class: "next q-next", href: target }, action.label) : null);
}

async function viewToday() {
  const page = await get("/v1/findings");
  const s = page.summary;
  const base = page.baseline_review;
  const empty = !page.needs_decision.length && !base && s.last_import_at === null;
  return h("div", {},
    head("Today", `${page.context.workspace.label}. Last import: ${when(s.last_import_at)}.`),
    h("dl", { class: "facts" },
      h("div", {}, h("dt", {}, "AI tools"), h("dd", { class: "num" }, s.ai_tools)),
      h("div", {}, h("dt", {}, "Automations"), h("dd", { class: "num" }, s.automations)),
      h("div", {}, h("dt", {}, "Agents"), h("dd", { class: "num" }, s.agents)),
      h("div", {}, h("dt", {}, "Not in the register"), h("dd", { class: "num" }, s.candidates)),
      h("div", {}, h("dt", {}, "Sources not current"), h("dd", { class: "num" }, s.sources_overdue))),
    h("p", { class: s.devices_managed !== null && s.devices_reporting < s.devices_managed ? "warning" : "muted" },
      s.coverage_note || "No device-level source has listed a device, so nothing here says how many devices are covered."),

    h("h2", {}, "Needs a decision"),
    page.needs_decision.length
      ? h("ol", { class: "queue" }, page.needs_decision.map(findingItem))
      : h("p", { class: "empty" }, empty
        ? "Nothing has been received for this workspace yet, so there is nothing to decide. Importing into a workspace comes in a later build; the sample workspace shows what this page looks like with evidence."
        : "Nothing needs a decision from current evidence. That is a statement about connected sources only."),

    base ? [
      h("h2", {}, "Baseline review"),
      h("details", { class: "card section" },
        h("summary", {}, base.title, h("span", { class: "hint" }, base.next_step)),
        h("p", { class: "muted" }, "These were already here at the first import, so they are not reported as changes. Unreviewed does not mean prohibited."),
        h("ul", { class: "queue plain" }, base.findings.map(findingItem))),
    ] : null,

    h("h2", {}, "Waiting for evidence"),
    page.waiting_for_evidence.length
      ? h("ul", { class: "queue plain" }, page.waiting_for_evidence.map((w) => h("li", { class: "medium" },
        h("div", { class: "q-body" },
          h("div", { class: "q-title" }, w.boundary),
          h("p", { class: "q-detail" }, w.detail),
          h("div", { class: "row" }, tag(SOURCE[w.status] || words(w.status), "medium"), h("span", { class: "muted small" }, `Next: ${w.next_step} · ${w.owner}`))),
        h("a", { class: "next quiet q-next", href: link("/sources") }, "See sources"))))
      : h("p", { class: "empty" }, "Every connected source is current."),

    h("h2", {}, "More"),
    h("div", { class: "row" },
      h("a", { class: "next quiet", href: link("/inventory/changes") }, "See what changed"),
      h("a", { class: "next quiet", href: link("/reports") }, "Export the inventory")),
    about(page.context));
}

// --- Inventory ---------------------------------------------------------------------------------

const TABS = [["assets", "Automations and agents"], ["applications", "Applications"], ["owners", "Owners"], ["changes", "What changed"]];

function filterBox(container) {
  const input = h("input", { type: "search", placeholder: "Filter this list", "aria-label": "Filter this list" });
  const status = h("span", { class: "muted small", role: "status" });
  input.addEventListener("input", () => {
    const needle = input.value.trim().toLowerCase();
    let shown = 0;
    const rows = container.querySelectorAll("tbody tr");
    for (const row of rows) {
      row.hidden = needle !== "" && !row.textContent.toLowerCase().includes(needle);
      if (!row.hidden) shown += 1;
    }
    status.textContent = needle === "" ? "" : `${shown} of ${rows.length} shown`;
  });
  return [status, input];
}

async function assetsTab() {
  const page = await get("/v1/agents", { limit: 200 });
  const total = page.total.estate === "unknown"
    ? `${page.total.returned} shown. The total for the whole organization is unknown while coverage is incomplete.`
    : `${page.total.returned} of ${page.total.estate}.`;
  return [h("p", { class: "muted small" }, total, page.next_cursor ? " More exist than this page shows." : ""),
    table([
      { label: "Name", cell: (a) => h("a", { href: link(`/asset/${a.id}`) }, a.display_name || a.key || "Unnamed runtime") },
      { label: "Key", cell: (a) => h("span", { class: "mono" }, a.key || "") },
      { label: "Type", cell: (a) => words(a.asset_type) },
      { label: "Register", cell: (a) => (a.lifecycle === "registered" ? (a.declared_lifecycle === "active" ? "In the register" : tag(REGISTER[a.declared_lifecycle] || words(a.declared_lifecycle), "medium")) : tag("Not in the register", "medium")) },
      { label: "Approval", cell: (a) => words(a.approval) },
      { label: "Owner", cell: (a) => a.owners.business || tag("No owner", "medium") },
      { label: "Runtimes", num: true, cell: (a) => a.deployments.length },
      { label: "Open reviews", num: true, cell: (a) => a.open_reviews },
    ], page.agents, "No automation or agent is in the register or listed by a connected source.")];
}

async function applicationsTab() {
  const page = await get("/v1/products");
  return [h("p", { class: "muted small" }, "Installed is not the same as used. Counts from a summary are shown beside device records and never added to them."),
    table([
      { label: "Application", cell: (p) => h("a", { href: link(`/product/${p.id}`) }, p.name) },
      { label: "AI capable", cell: (p) => (p.ai_capable ? tag("AI capable") : p.match === "ambiguous" ? tag("Unclear match", "plain") : "") },
      { label: "Approval", cell: (p) => [words(p.approval.status), p.approval.teams.length ? ` (${p.approval.teams.join(", ")})` : ""] },
      { label: "Devices", num: true, cell: (p) => p.installations.count },
      { label: "Reported (count only)", num: true, cell: (p) => p.reported.reduce((sum, r) => sum + r.device_count, 0) || "" },
      { label: "Teams", cell: (p) => Object.entries(p.installations.teams).map(([team, n]) => `${team} ${n}`).join(", ") },
      { label: "Since baseline", cell: (p) => (p.new_since_baseline ? tag(`New ${day(p.appeared_at)}`, "medium") : "") },
    ], page.products, "No application inventory has been received.")];
}

async function ownersTab() {
  const page = await get("/v1/owners");
  const owners = [...page.owners].sort((a, b) => b.owned_assets - a.owned_assets || a.display_name.localeCompare(b.display_name));
  return [h("p", { class: "muted small" }, "People are tied to assets by staff reference only. Open a person to preview what their departure involves."),
    table([
      { label: "Name", cell: (p) => [h("a", { href: link(`/owners/${p.id}`) }, p.display_name), p.name_shared ? [" ", tag("Shared name", "plain")] : null] },
      { label: "Staff ID", cell: (p) => h("span", { class: "mono" }, p.person_id) },
      { label: "Team", cell: (p) => [p.team || "", p.worker_type === "contractor" ? [" ", tag("Contractor", "plain")] : null] },
      { label: "Status", cell: (p) => tag(ROSTER[p.roster_status] || words(p.roster_status), p.roster_status === "active" ? "plain" : "medium") },
      { label: "End date", cell: (p) => p.end_date || "" },
      { label: "Named on", num: true, cell: (p) => (p.owned_assets ? count(p.owned_assets, "asset") : "") },
    ], owners, "No roster has been received. Owners cannot be checked against one.")];
}

const CHANGE = {
  product_appeared: "New application", access_added: "New access", access_removed: "Access removed", lifecycle_changed: "Register",
  owner_changed: "Owner", approval_changed: "Approval", runtime_missing: "Runtime missing", activity_after_retirement: "Ran after retirement",
};

function subjectLink(subject) {
  const route = { asset: "asset", product: "product", person: "owners" }[subject.type];
  return route && ID.test(subject.id || "") ? h("a", { href: link(`/${route}/${subject.id}`) }, subject.name || subject.id) : subject.name || "";
}

async function changesTab() {
  const page = await get("/v1/changes");
  return [h("p", { class: "muted small" }, "Measured against each source's first complete import. What was already there is not listed. Repeat sightings are collapsed."),
    table([
      { label: "When", cell: (c) => when(c.at) },
      { label: "Change", cell: (c) => tag(CHANGE[c.type] || words(c.type), c.material ? "medium" : "plain") },
      { label: "Subject", cell: (c) => subjectLink(c.subject) },
      { label: "What", cell: (c) => [c.text, evidence(c.evidence)] },
      { label: "Certainty", cell: (c) => CERTAINTY[c.certainty] || words(c.certainty) },
    ], page.changes, "Nothing has changed since the baseline import.")];
}

async function viewInventory(tab) {
  const current = TABS.some(([key]) => key === tab) ? tab : "assets";
  const body = h("div", {}, await { assets: assetsTab, applications: applicationsTab, owners: ownersTab, changes: changesTab }[current]());
  return h("div", {},
    head("Inventory", "What is here, who answers for it and what it can do."),
    h("div", { class: "tabs", role: "navigation", "aria-label": "Inventory views" },
      TABS.map(([key, label]) => h("a", { href: link(`/inventory/${key}`), "aria-current": key === current ? "page" : null }, label))),
    h("div", { class: "toolbar" }, filterBox(body)),
    body);
}

// --- agent passport ----------------------------------------------------------------------------

function canPhrase(c) {
  const name = nm(c.resource);
  if (c.action === "send" && c.external) return `Send outside the company (${name})`;
  const known = { read: `Read ${name}`, write: `Write to ${name}`, delete: `Delete from ${name}`, query: `Query ${name}`,
    send: `Send to ${name}`, sign_in: `Sign in to ${name}`, delegate: `Use ${name}`, invoke: `Call ${name}` };
  return known[c.action] || `${cap(words(c.action))} ${name}`;
}

const OBLIGATION = { execution: "What starts it", runtime: "Runtime record", access: "Access", credential: "Credential", data: "Data left behind", visibility: "Coverage" };
const CHECK = { open: ["Still in place", "high"], met: ["Confirmed", "ok"], unverified: ["Not confirmed", "medium"] };
const VERDICT = {
  open: ["Not off: items are still in place", "high", "At least one source currently shows something that can still start it or that it can still reach."],
  blocked: ["Cannot be confirmed: a source is not current", "medium", "Nothing is open in current sources, but at least one check cannot be made. This is not a clean result."],
  clear_in_scope: ["Clear within connected sources", "ok", "Every check is confirmed from current sources. This says nothing about systems that are not connected."],
};
const ROLE = { business: "Accountable owner", technical: "Technical owner", backup: "Deputy" };

function section(title, hint, open, ...children) {
  return h("details", { class: "card section", open }, h("summary", {}, title, hint ? h("span", { class: "hint" }, hint) : null), children);
}

function ownerRows(owners) {
  return table([
    { label: "Role", cell: (o) => ROLE[o.role] },
    { label: "Name", cell: (o) => (o.person_id && ID.test(o.person_id) ? h("a", { href: link(`/owners/${o.person_id}`) }, o.name) : o.name || "") },
    { label: "Roster", cell: (o) => tag(ROSTER[o.roster_status] || words(o.roster_status), o.roster_status === "active" ? "ok" : "medium") },
    { label: "End date", cell: (o) => o.end_date || "" },
  ], owners);
}

function stepList(steps) {
  return h("ol", { class: "steps" }, steps.map((s) => h("li", {},
    s.text,
    h("div", { class: "step-meta" }, `Responsible: ${s.responsible}`, s.verified_by ? ` · Confirmed by: ${s.verified_by}` : "",
      s.blocked ? [" · ", tag("Cannot be confirmed yet", "medium")] : null))));
}

function gateList(off) {
  const reasons = off.gates.length ? off.gates[0].reasons : [];
  return [
    off.gates.map((g) => h("div", { class: `verdict ${g.status === "blocked" ? "high" : "ok"}` },
      h("strong", {}, `${g.label}: ${g.status === "blocked" ? "blocked" : "nothing in connected sources stands in the way"}`),
      g.text, " ", g.plan_note)),
    reasons.length ? [h("h4", {}, "What is missing, and who is next"), table([
      { label: "Still to settle", cell: (r) => r.text },
      { label: "State", cell: (r) => tag(...(CHECK[r.status] || [words(r.status), ""])) },
      { label: "Source and how far it reaches", cell: (r) => (r.source ? `${r.source} · ${when(r.as_of)}` : "No single source") },
      { label: "Next responsible", cell: (r) => r.responsible },
    ], reasons)] : null,
  ];
}

async function viewAsset(id) {
  const card = await get(`/v1/assets/${id}`);
  const a = card.identity;
  const off = card.if_turned_off;
  const q = card.questions;
  const [verdict, verdictKind, verdictText] = VERDICT[off.verification] || [words(off.verification), "", ""];
  const name = a.name || a.key || "Unnamed runtime";
  const tools = card.can_do.filter((c) => c.action === "delegate" || c.action === "invoke");
  const accounts = card.runs_here.flatMap((r) => r.identities);
  const triggers = card.runs_here.flatMap((r) => r.triggers);
  const departure = card.context.next_actions.find((x) => x.action === "preview_departure");
  const departureLink = departure ? fromConsole(departure.console) : null;

  return h("div", {},
    head(name, a.purpose, h("a", { href: link("/inventory/assets") }, "Inventory")),
    h("div", { class: "row" },
      a.key ? h("span", { class: "mono" }, a.key) : null, tag(cap(words(a.asset_type))),
      tag(`Approval: ${words(a.approval)}`, "plain"),
      a.declared_lifecycle ? tag(`${REGISTER[a.declared_lifecycle] || cap(words(a.declared_lifecycle))} since ${day(a.lifecycle_since)}`, a.declared_lifecycle === "active" ? "plain" : "medium") : tag("Not in the register", "medium"),
      tag(`Usage evidence: ${a.usage.label}`, "plain")),
    h("p", { class: "muted small" }, asOf(card.context)),

    h("h2", {}, "In short"),
    h("div", { class: "card" }, h("ul", { class: "says" }, card.summary.map((s) => h("li", {},
      h("div", { class: "say-text" }, s.text),
      h("div", { class: "row small muted" }, CERTAINTY[s.certainty] || words(s.certainty), s.as_of ? ` · as of ${when(s.as_of)}` : " · no supporting record"),
      evidence(s.evidence))))),
    departureLink ? h("p", {}, h("a", { class: "next quiet", href: departureLink }, "Preview the owner's departure")) : null,

    card.findings.length ? [h("h2", {}, "Open on this asset"), h("ul", { class: "queue plain" }, card.findings.map(findingItem))] : null,

    h("h2", {}, "Passport"),
    section("Owner and deputy", null, true, ownerRows(a.owners)),

    section("Purpose, version and host", null, false,
      h("dl", { class: "kv" },
        h("dt", {}, "Purpose"), h("dd", {}, a.purpose || "Not recorded"),
        h("dt", {}, "Register"), h("dd", {}, a.declared_lifecycle ? `${REGISTER[a.declared_lifecycle] || words(a.declared_lifecycle)} since ${day(a.lifecycle_since)}` : "Not in the register",
          ` · risk class ${words(a.risk_class)} · review due ${a.review_due || "not set"}`),
        h("dt", {}, "Usage evidence"), h("dd", {}, `${a.usage.label}. ${a.usage.safe_decision}.`, a.usage.signals.length ? ` Signals: ${a.usage.signals.map(words).join(", ")}.` : "", evidence(a.usage.evidence))),
      card.runs_here.length ? card.runs_here.map((r) => [
        h("h4", {}, `${nm(r.deployment.runtime)} · ${r.deployment.environment === "prod" ? "production" : r.deployment.environment}`),
        h("dl", { class: "kv" },
          h("dt", {}, "Version"), h("dd", {}, r.deployment.revision_label || "Not recorded"),
          h("dt", {}, "Host"), h("dd", {}, h("span", { class: "mono" }, `${r.deployment.runtime.native.type} ${r.deployment.runtime.native.id}`),
            r.deployment.runtime.referenced_only ? " · never listed by a connected source" : ` · ${words(r.deployment.runtime.observed_state)}${r.deployment.runtime.state ? `, ${r.deployment.runtime.state}` : ""}`),
          h("dt", {}, "Tied to this asset"), h("dd", {}, `${words(r.deployment.attribution.status)} (${r.deployment.attribution.basis.join(", ") || "no basis"})`)),
      ]) : h("p", { class: "muted" }, "No runtime is mapped to this asset.")),

    section("Triggers", count(triggers.length, "known trigger"), false, triggers.length
      ? table([
        { label: "What starts it", cell: (t) => [nm(t.resource), evidence(t.evidence)] },
        { label: "State", cell: (t) => t.state || "Not reported" },
        { label: "How firmly known", cell: (t) => [CERTAINTY[t.certainty] || t.certainty, t.current ? "" : [" ", tag("Last known: source not current", "medium")]] },
      ], triggers)
      : h("p", { class: "muted" }, "Nothing is known to start it. That is not evidence that nothing does.")),

    section("Credentials by reference", count(accounts.length, "account"), false,
      h("p", { class: "muted small" }, "Accounts and credential references only. Secret values are never collected, stored or shown."),
      accounts.length
        ? table([
          { label: "Acts as", cell: (i) => [nm(i.resource), evidence(i.evidence)] },
          { label: "Shared", cell: (i) => (i.shared ? tag(`Shared with ${count(i.consumers - 1, "other")}`, "medium") : "No other user known") },
          { label: "How firmly known", cell: (i) => [CERTAINTY[i.certainty] || i.certainty, i.current ? "" : [" ", tag("Last known: source not current", "medium")]] },
        ], accounts)
        : h("p", { class: "muted" }, "No account or credential reference is listed by a connected source. That is not evidence that it holds none.")),

    section("Tool and MCP connections", count(tools.length, "connection"), false, tools.length
      ? table([
        { label: "Connection", cell: (c) => [nm(c.resource), evidence(c.evidence)] },
        { label: "Since baseline", cell: (c) => (c.new_since_baseline ? tag(`New ${day(c.appeared_at)}`, "medium") : "") },
        { label: "Seen in use", cell: (c) => (c.observed ? tag("Observed", "ok") : "Not observed") },
      ], tools)
      : h("p", { class: "muted" }, "No tool or MCP connection is listed by a connected source.")),

    section(q.can_do, `Potential access · ${count(card.can_do.length, "route")}`, false, table([
      { label: "It could", cell: (c) => [canPhrase(c), c.resource.classification ? [" ", tag(c.resource.classification, "plain")] : null, evidence(c.evidence)] },
      { label: "Through", cell: (c) => (c.via.length ? c.via.map(nm).join(" then ") : "Directly") },
      { label: "Label", cell: (c) => tag(c.label, c.observed ? "ok" : "plain") },
      { label: "How firmly known", cell: (c) => [CERTAINTY[c.certainty] || c.certainty, c.current ? "" : [" ", tag("Last known: source not current", "medium")]] },
      { label: "Since baseline", cell: (c) => (c.new_since_baseline ? tag(`New ${day(c.appeared_at)}`, "medium") : "") },
    ], card.can_do, "No access is known from connected sources. That is not evidence that it has none.")),

    section(q.has_done, `Observed actions · ${count(card.has_done.operations.length, "attributed operation type")}`, false,
      h("p", { class: "muted small" }, card.has_done.note),
      table([
        { label: "Operation", cell: (o) => [`${cap(words(o.action))} ${nm(o.resource)}`, evidence(o.evidence)] },
        { label: "Times", num: true, cell: (o) => o.count },
        { label: "First", cell: (o) => when(o.window.first) },
        { label: "Last", cell: (o) => when(o.window.last) },
      ], card.has_done.operations, "No successful operation has been attributed to it. That is not evidence that it does not run."),
      card.has_done.attempts.length ? [h("h4", {}, "Attempts that did not succeed"), table([
        { label: "Attempt", cell: (t) => [`${cap(words(t.action))} ${nm(t.resource)}`, evidence(t.evidence)] },
        { label: "Denied", num: true, cell: (t) => t.denied }, { label: "Error", num: true, cell: (t) => t.error }, { label: "Unknown", num: true, cell: (t) => t.unknown },
      ], card.has_done.attempts)] : null,
      card.has_done.unattributed.length ? [h("h4", {}, "Not attributed to any one asset"), card.has_done.unattributed.map((r) => h("div", { class: "verdict medium" },
        h("strong", {}, r.subjects.map(nm).join(" → ")), r.summary, ` Could be: ${r.candidates.map((c) => c.display_name || c.key).join(", ")}.`, evidence(r.evidence)))] : null),

    section(q.if_turned_off, `Affected survivors · ${off.survivors.length}`, true,
      off.survivors.length
        ? off.survivors.map((s) => h("div", { class: "verdict medium" },
          h("strong", {}, s.asset.id && ID.test(s.asset.id) ? h("a", { href: link(`/asset/${s.asset.id}`) }, s.asset.display_name || s.asset.key) : (s.asset.display_name || "A runtime with no register entry")),
          s.text, ` Shared: ${[s.shares, ...s.also_shares].map(nm).join(", ")}.`))
        : h("p", { class: "muted" }, "No other asset is known to depend on what this one is bound to. Coverage limits apply."),
      off.preserve.length ? [h("h4", {}, "Keep in place"), h("ul", { class: "unknowns" }, off.preserve.map((p) => h("li", {},
        h("strong", {}, `${nm(p.resource)} `), tag(p.reason === "shared_resource" ? "Shared" : "Business record", "plain"), ` ${p.text}`)))] : null,
      off.data_remaining.length ? [h("h4", {}, "Its own data, to decide about"), h("ul", { class: "unknowns" }, off.data_remaining.map((d) => h("li", {}, `${nm(d.resource)}${d.resource.classification ? ` (${d.resource.classification})` : ""}: ${words(d.observed_state)}`)))] : null),

    section("How to turn this off", verdict, true,
      h("div", { class: `verdict ${verdictKind}` }, h("strong", {}, verdict), verdictText,
        off.blocked_by.length ? ` Not current: ${off.blocked_by.join(", ")}.` : "", off.scope_limits.length ? ` Not covered at all: ${off.scope_limits.join(", ")}.` : ""),
      gateList(off),
      h("h4", {}, "Checks"),
      table([
        { label: "Check", cell: (c) => OBLIGATION[c.obligation] || words(c.obligation) },
        { label: "State", cell: (c) => tag(...(CHECK[c.status] || [words(c.status), ""])) },
        { label: "What the evidence says", cell: (c) => [c.text, evidence(c.evidence)] },
        { label: "Source", cell: (c) => (c.source ? `${c.source} · ${when(c.as_of)}` : "") },
      ], off.exit_checks),
      h("h4", {}, "Steps, for the people who hold the access"),
      h("p", { class: "muted small" }, "A checklist. DeputyGuard performs none of it in this build."),
      stepList(off.steps),
      h("h4", {}, "Planned, not in this build"),
      h("ul", { class: "unknowns" }, card.actions.map((x) => h("li", {}, h("strong", {}, `${x.label}: `), x.reason)))),

    section("History", `${card.history.length} ${card.history.length === 1 ? "entry" : "entries"}`, false, card.history.length
      ? h("ul", { class: "timeline" }, card.history.map((e) => h("li", {}, h("time", { datetime: e.at }, when(e.at)), h("div", {}, e.text, evidence(e.evidence)))))
      : h("p", { class: "muted" }, "No recorded change.")),
    about(card.context));
}

// --- application, departure preview, evidence --------------------------------------------------

async function viewProduct(id) {
  const [page, today] = await Promise.all([get("/v1/products"), get("/v1/findings")]);
  const p = page.products.find((x) => x.id === id);
  if (!p) throw new ApiError(404, "not_found", "Not found.");
  const finding = [...today.needs_decision, ...(today.baseline_review ? today.baseline_review.findings : [])].find((f) => f.id === p.finding_id);
  const reported = p.reported.reduce((sum, r) => sum + r.device_count, 0);
  return h("div", {},
    head(p.name, "One decision about the product. Its installations are listed underneath.", h("a", { href: link("/inventory/applications") }, "Inventory")),
    h("div", { class: "row" },
      p.ai_capable ? tag("AI capable") : tag(p.match === "ambiguous" ? "Unclear match" : "Not in the AI catalog", "plain"),
      tag(`Approval: ${words(p.approval.status)}${p.approval.teams.length ? ` for ${p.approval.teams.join(", ")}` : ""}`, "plain"),
      p.new_since_baseline ? tag(`New since baseline (${day(p.appeared_at)})`, "medium") : tag("Present at baseline", "plain"),
      p.current ? null : tag("Source not current", "medium")),
    finding ? [h("h2", {}, "Open review"), h("ul", { class: "queue plain" }, findingItem(finding))] : null,
    h("h2", {}, `Installed on ${count(p.installations.count, "named device")}`),
    p.installations.missing_unconfirmed ? h("p", { class: "muted" }, `${count(p.installations.missing_unconfirmed, "installation")} missing from the latest export. One export is not confirmation of removal.`) : null,
    table([
      { label: "Device", cell: (d) => h("span", { class: "mono" }, d.device) },
      { label: "Team", cell: (d) => d.team || "No team recorded" },
      { label: "Version", cell: (d) => d.version || "" },
      { label: "First seen", cell: (d) => day(d.first_seen) },
      { label: "Last seen", cell: (d) => day(d.last_seen) },
      { label: "Latest export", cell: (d) => (d.presence === "observed" ? "Listed" : tag("Missing once", "medium")) },
      { label: "Record", cell: (d) => (ID.test(d.evidence) ? h("a", { class: "mono", href: link(`/evidence/${d.evidence}`) }, "open") : "") },
    ], p.installations.devices, "No device-level source lists this product."),
    h("h2", {}, "Reported by count only"),
    reported
      ? [h("p", { class: "muted" }, "These sources name no device. The counts are not added to the device records above, and no device is assumed from them."),
        table([
          { label: "Source", cell: (r) => r.source.label }, { label: "Devices", num: true, cell: (r) => r.device_count },
          { label: "Reported", cell: (r) => when(r.reported_at) }, { label: "Record", cell: (r) => evidence(r.evidence, "Records") },
        ], p.reported)]
      : h("p", { class: "empty" }, "No summary source reports this product."),
    h("p", { class: "muted small" }, "Usage evidence: none connected. Installed is not the same as used."),
    about(page.context));
}

const RECOMMENDED = { transfer: ["Transfer", "medium"], retire: ["Turn off", "high"], confirm: ["Confirm first", "plain"] };

function closePreview() {
  const opener = state.opener || {};
  state.focus = opener.link || { href: location.hash, cls: null };
  const target = opener.hash && opener.hash !== location.hash ? opener.hash : link("/today");
  if (location.hash === target) render(); else location.hash = target;
}

async function viewOwner(id) {
  const page = await get(`/v1/owners/${id}/impact`);
  const p = page.person;
  const lead = page.headline;
  const who = p.worker_type === "contractor" ? "Contractor. " : "";
  const lede = p.roster_status === "leaving" ? `${who}Leaves on ${p.end_date}.` : `${who}${ROSTER[p.roster_status] || words(p.roster_status)}${p.end_date ? ` (${p.end_date})` : ""}.`;
  return h("div", {},
    head(`Departure preview: ${p.display_name}`, `${lede} A preview only: nothing is recorded and nothing is changed.`, h("a", { href: link("/inventory/owners") }, "Owners")),
    h("div", { class: "toolbar" },
      h("button", { type: "button", id: "close-preview", click: closePreview }, "Close preview"),
      h("span", { class: "muted small" }, "or press ", h("kbd", {}, "Esc"))),

    h("div", { class: "headline", role: "region", "aria-label": "Blocker and next action" },
      h("p", { id: "blocker" }, h("strong", {}, "Blocker:"), " ", lead.blocker),
      h("p", { id: "next-action" }, h("strong", {}, "Next action:"), " ", lead.next_action, " Responsible: ", lead.responsible, "."),
      h("p", { class: "muted small" }, asOf(page.context))),

    h("dl", { class: "facts" },
      h("div", {}, h("dt", {}, "Staff ID"), h("dd", { class: "mono" }, p.person_id)),
      h("div", {}, h("dt", {}, "Team"), h("dd", {}, p.team || "Not recorded")),
      h("div", {}, h("dt", {}, "Transfer"), h("dd", { class: "num" }, page.totals.transfer)),
      h("div", {}, h("dt", {}, "Turn off"), h("dd", { class: "num" }, page.totals.retire)),
      h("div", {}, h("dt", {}, "Confirm first"), h("dd", { class: "num" }, page.totals.confirm))),

    page.same_name.length ? h("div", { class: "verdict medium" }, h("strong", {}, "Same name, different person"),
      page.same_name.map((o) => `${o.display_name} (${o.person_id}${o.team ? `, ${o.team}` : ""})`).join("; "), ". Assets below are matched by staff reference, never by name.") : null,

    page.shared_identities.length ? [h("h2", {}, "Do not turn off"), page.shared_identities.map((s) => {
      const names = s.consumers.map((c) => c.agent_name || c.agent_key || "a runtime with no register entry");
      return h("div", { class: "verdict high" },
        h("strong", {}, nm(s.identity)),
        `${names.join(" and ")} use this account${s.consumers_omitted ? `, and ${s.consumers_omitted} more outside your access` : ""}. Turning it off would affect ${names.length === 2 ? "both workflows" : "all of them"}. Remove one asset's binding at most and leave the account in place.`);
    })] : null,

    h("h2", {}, "Assets tied to this person by staff reference"),
    page.assets.length ? page.assets.map((item) => {
      const [label, kind] = RECOMMENDED[item.recommended] || [words(item.recommended), ""];
      return h("div", { class: "card" },
        h("div", { class: "spread" },
          h("div", { class: "grow" },
            h("h3", {}, h("a", { href: link(`/asset/${item.asset.id}`) }, item.asset.display_name || item.asset.key)),
            h("p", { class: "muted" }, `Role: ${item.roles.map((r) => (ROLE[r] || r).toLowerCase()).join(", ")}. ${item.reason}`)),
          tag(label, kind)),
        item.successor_candidates.length ? h("p", {}, "Already named on it: ", item.successor_candidates.map((c) => `${c.name} (${(ROLE[c.role] || c.role).toLowerCase()}, ${(ROSTER[c.roster_status] || words(c.roster_status)).toLowerCase()})`).join("; "), ".") : null,
        stepList(item.steps),
        item.unknowns.length ? [h("h4", { class: "muted small" }, "Not known"), h("ul", { class: "unknowns" }, item.unknowns.map((u) => h("li", {}, u)))] : null);
    }) : h("p", { class: "empty" }, "No asset names this person by staff reference."),

    page.possible_matches.length ? [h("h2", {}, "Name matches only"),
      h("p", { class: "muted" }, "These assets name someone with this name and give no staff reference. A matching name is a possibility, not ownership."),
      table([{ label: "Asset", cell: (m) => h("a", { href: link(`/asset/${m.asset.id}`) }, m.asset.display_name || m.asset.key) }, { label: "Role named", cell: (m) => (ROLE[m.role] || words(m.role)) }], page.possible_matches)] : null,

    page.unattributed_activity.length ? [h("h2", {}, "Activity that belongs to no one asset"), page.unattributed_activity.map((r) => h("div", { class: "verdict medium" },
      h("strong", {}, r.subjects.map(nm).join(" → ")), r.summary, ` Could be: ${r.candidates.map((c) => c.display_name || c.key).join(", ")}.`, evidence(r.evidence)))] : null,
    about(page.context));
}

async function viewEvidence(id) {
  const e = await get(`/v1/evidence/${id}`);
  const party = (x) => (x ? `${x.display_name || (x.native ? x.native.id : x.id) || ""}${x.native ? ` (${x.native.type})` : ` (${x.type})`}` : "None");
  const back = state.previous && state.previous !== location.hash ? state.previous : link("/today");
  return h("div", {},
    head("Evidence record", "Metadata only. The source's content is never stored here.", h("a", { href: back }, "Back to where you were")),
    h("div", { class: "card" }, h("dl", { class: "kv" },
      h("dt", {}, "Record"), h("dd", { class: "mono" }, e.id),
      h("dt", {}, "Kind"), h("dd", {}, words(e.kind), e.basis ? ` · ${e.basis}` : ""),
      h("dt", {}, "Source"), h("dd", {}, `${e.source.label} (${e.source.connector})`),
      h("dt", {}, "Occurred"), h("dd", {}, when(e.occurred_at)),
      h("dt", {}, "Received"), h("dd", {}, when(e.received_at)),
      h("dt", {}, "Subject"), h("dd", {}, party(e.subject)),
      h("dt", {}, "Object"), h("dd", {}, party(e.object)),
      h("dt", {}, "Action and result"), h("dd", {}, `${words(e.action) || "none"} · ${words(e.result) || "none"}`),
      h("dt", {}, "Details"), h("dd", {}, Object.keys(e.details).length ? Object.entries(e.details).map(([k, v]) => h("div", {}, `${words(k)}: ${Array.isArray(v) ? v.join(", ") : typeof v === "object" && v !== null ? JSON.stringify(v) : v}`)) : "None"),
      h("dt", {}, "Still current"), h("dd", {}, tag(words(e.freshness.status), e.freshness.status === "current" ? "ok" : "medium"), ` source is ${SOURCE[e.freshness.source_status] ? SOURCE[e.freshness.source_status].toLowerCase() : words(e.freshness.source_status)}`, e.superseded_by ? " · a corrected version exists" : "", e.conflict_reported ? " · a conflicting copy was rejected" : ""),
      h("dt", {}, "Never stored"), h("dd", {}, e.redaction.withheld.map(words).join(", ")),
      h("dt", {}, "Source reference"), h("dd", {}, e.source_reference.status === "available" ? h("span", { class: "mono" }, `${e.source_reference.run_id} / ${e.source_reference.event_id} v${e.source_reference.event_version}`) : `Withheld (needs ${e.source_reference.requires})`),
      h("dt", {}, "Digest"), h("dd", { class: "mono" }, e.payload_digest))));
}

// --- Reports, Settings -------------------------------------------------------------------------

function planned(items) {
  return h("ul", { class: "unknowns" }, items.map(([name, text]) => h("li", {}, h("strong", {}, `${name}: `), text)));
}

async function viewReports() {
  const status = h("p", { class: "muted small", role: "status" });
  const button = h("button", { type: "button", class: "primary" }, "Download inventory (CSV)");
  button.addEventListener("click", async () => {
    button.disabled = true;
    status.textContent = "Preparing.";
    try {
      const text = await call("/v1/reports/inventory.csv", { text: true });
      const url = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
      const anchor = h("a", { href: url, download: "inventory.csv", hidden: true });
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      status.textContent = `Downloaded ${count(text.trim().split("\n").length - 1, "row")}.`;
    } catch (error) {
      status.textContent = `Could not export: ${error.message}`;
    }
    button.disabled = false;
  });
  return h("div", {},
    head("Reports", "What you can hand to a manager or an insurer."),
    h("div", { class: "card" },
      h("h3", {}, "Inventory"),
      h("p", { class: "muted" }, "Automations, agents and applications, stating the same facts as the screens: approval, register state, owner, usage evidence, device counts and whether the source is current. Cells a spreadsheet could read as a formula are written as text. Available on every plan."),
      button, status),
    h("h2", {}, "Planned, not in this build"),
    planned([
      ["Open obligations and change history", "Today and What changed are on screen only."],
      ["Departure record", "the departure preview records nothing, so there is nothing to export."],
      ["Retirement Evidence Record", "needs retirement cases, which come later."],
      ["Agent Destruction Certificate", "a Premium capability in a later build. Nothing here deletes anything or certifies that anything is gone."],
    ]));
}

async function viewSources() {
  const [page, space] = await Promise.all([get("/v1/agents", { limit: 1 }), workspace()]);
  const coverage = page.coverage;
  const missing = coverage.gaps.filter((g) => g.status === "not_connected");
  return h("div", {},
    head("Settings · Sources", `${coverage.boundaries.fresh} of ${coverage.boundaries.expected} expected sources are connected and current.`),
    table([
      { label: "Source", cell: (s) => [s.label, h("div", { class: "muted small mono" }, s.connector)] },
      { label: "Status", cell: (s) => [tag(SOURCE[s.status] || words(s.status), s.status === "fresh" ? "ok" : "medium"), s.reason_codes.length ? h("div", { class: "muted small" }, s.reason_codes.map(words).join(", ")) : null,
        s.expected_partitions.length ? h("div", { class: "muted small" }, `Reported: ${s.observed_partitions.length} of ${s.expected_partitions.length}`, s.expected_partitions.filter((x) => !s.observed_partitions.includes(x)).length ? ` · missing ${s.expected_partitions.filter((x) => !s.observed_partitions.includes(x)).join(", ")}` : "") : null] },
      { label: "Can tell us", cell: (s) => s.capabilities.join(", ") },
      { label: "Last complete", cell: (s) => when(s.last_success_at) },
      { label: "Expected every", cell: (s) => `${Math.round(s.freshness_seconds / 86400)} d` },
      { label: "Rejected rows", num: true, cell: (s) => s.quarantined_rows },
      { label: "Owner", cell: (s) => s.owner },
    ], coverage.scopes, "No source is configured."),
    missing.length ? [h("h2", {}, "Expected and not connected"), h("ul", { class: "unknowns" }, missing.map((g) => h("li", {}, `${g.boundary} (owner: ${g.owner}). Nothing is known about it, and no count here includes it.`)))] : null,
    h("h2", {}, "Plan"),
    h("div", { class: "card" },
      h("p", {}, h("strong", {}, `${space.plan.edition} plan. `), space.plan.note),
      h("p", { class: "muted small" }, "Sample plans only. This build has no billing, and no plan hides a warning, a source gap or an export.")),
    h("h2", {}, "Preview a file"),
    h("div", { class: "card" },
      h("p", {}, "A file is read in this browser and is never sent. Bringing a file into a workspace comes in a later build."),
      h("a", { class: "next quiet", href: link("/preview") }, "Preview inventory file")),
    h("h2", {}, "Planned, not in this build"),
    planned([["Sign-in", "the sample sign-in is not authentication."], ["Billing and memberships", "plans here are sample records; nothing is charged or enforced beyond what this page says."],
      ["Imports", "explicit imports into your own workspace, with limits by plan."], ["Live connections", "every source here is a fixture."]]));
}

// --- browser-local file preview ----------------------------------------------------------------

const SAMPLE_SCHEMAS = [
  ["Application counts", "One row per application with a count of devices. Names no device, so none is assumed.",
    "Application name,Publisher,Device count,Report date\nChatGPT,OpenAI,17,2026-12-22\nOtter.ai,Otter.ai Inc.,4,2026-12-22"],
  ["Device application records", "One row per application on one device.",
    "Device ID,Application,Publisher,Version,Department,Status,Report date\nFIN-02,ChatGPT,OpenAI,1.2026.330,Finance operations,reporting,2026-12-28\nADV-07,Perplexity,Perplexity AI,2.41.0,Advisory,reporting,2026-12-28"],
];

function previewPanel(preview) {
  const { name, parsed, detected, mapped, summary, time, modified } = preview;
  if (preview.blank) {
    return h("div", { class: "error" }, h("strong", {}, "This file is empty. "), "There is no heading row and no data to read. Nothing was sent.");
  }
  if (!detected.format) {
    return h("div", { class: "error" }, h("strong", {}, "This file does not fit a format this build reads. "),
      detected.missing.length ? `The closest is "${words(detected.closest)}", which also needs: ${detected.missing.map(words).join(", ")}.` : "No column matches application counts or device application records.",
      " Nothing was sent.");
  }
  const format = detected.format;
  const ignored = detected.unmapped.filter((column) => column !== time.column);
  const timeText = time.column
    ? (time.newest ? `${time.newest}, from the column "${time.column}"` : `the column "${time.column}" holds no readable date`)
    : `not stated in the file. File last modified ${modified}`;
  return h("div", { class: "stack" },
    time.stale ? h("div", { class: "warning" }, h("strong", {}, `This export is ${time.ageDays} days old. `), "Treat it as the last known state, not as what is installed today.") : null,
    time.future ? h("div", { class: "warning" }, h("strong", {}, "The export date is in the future. "), "Check the date column before relying on this file.") : null,
    time.column && time.unreadable ? h("div", { class: "warning" }, `${count(time.unreadable, "row")} had a date this build could not read. Dates are read as YYYY-MM-DD.`) : null,
    !mapped.rows.length ? h("div", { class: "warning" }, h("strong", {}, "No usable row. "), "The headings fit, but every row is missing a required value. Nothing was sent.") : null,

    h("div", { class: "card" },
      h("h3", {}, `${name}: ${format.label}`),
      h("p", { class: "muted" }, format.says),
      h("dl", { class: "facts" },
        h("div", {}, h("dt", {}, "Rows read"), h("dd", { class: "num" }, parsed.rows.length)),
        h("div", {}, h("dt", {}, "Rows usable"), h("dd", { class: "num" }, mapped.rows.length)),
        h("div", {}, h("dt", {}, "Rows rejected"), h("dd", { class: "num" }, mapped.errors.length)),
        summary.devices !== null ? h("div", {}, h("dt", {}, "Devices named"), h("dd", { class: "num" }, summary.devices)) : null,
        h("div", {}, h("dt", {}, "AI-capable products"), h("dd", { class: "num" }, summary.aiProducts)),
        h("div", {}, h("dt", {}, "Source time"), h("dd", {}, timeText))),
      parsed.truncated ? h("p", { class: "warning" }, "The file has more rows than this build reads at once. Only the first 5000 are shown, so this is not a complete list.") : null,
      h("ul", { class: "unknowns" }, summary.notes.map((n) => h("li", {}, n)))),

    h("div", { class: "card" },
      h("h3", {}, "Recognized columns"),
      table([{ label: "Field", cell: (f) => f.label }, { label: "Read from column", cell: (f) => f.column || h("span", { class: "muted" }, f.required ? "Missing" : "Not in this file") }],
        [...format.fields.map((f) => ({ label: f.label, required: f.required, column: detected.mapping[f.name] })),
          { label: "Source time", required: false, column: time.column }]),
      h("h3", {}, "Ignored fields"),
      ignored.length
        ? h("p", {}, `Not read into this preview: ${ignored.join(", ")}.`)
        : h("p", { class: "muted" }, "Every column in the file was recognized.")),

    mapped.errors.length || mapped.warnings.length ? h("div", { class: "card" },
      h("h3", {}, "Rejected rows"),
      table([
        { label: "Row", num: true, cell: (e) => e.row },
        { label: "Why", cell: (e) => ({ missing: "A required value is missing", invalid: "A value could not be read", unrecognised_value: "A value was not recognized; the row is kept without it" }[e.reason] || words(e.reason)) },
        { label: "Fields", cell: (e) => e.fields.map(words).join(", ") },
      ], [...mapped.errors, ...mapped.warnings].slice(0, 40)),
      mapped.errors.length + mapped.warnings.length > 40 ? h("p", { class: "muted small" }, "More rows have problems than are listed here.") : null) : null,

    summary.products.length ? h("div", { class: "card" },
      h("h3", {}, "Products in this file"),
      table([
        { label: "Product", cell: (p) => p.name },
        { label: "Catalog", cell: (p) => (p.aiCapable ? tag("AI capable") : p.match === "ambiguous" ? tag("Unclear match", "plain") : "") },
        { label: summary.grain === "device" ? "Devices" : "Reported devices", num: true, cell: (p) => (summary.grain === "device" ? p.devices : p.reportedDevices) },
        { label: "Teams", cell: (p) => Object.entries(p.teams).map(([team, n]) => `${team} ${n}`).join(", ") },
      ], summary.products)) : null,

    h("p", { class: "muted small" }, "Nothing has left this browser. This build has no way to save or send a previewed file."));
}

async function viewPreview() {
  const { formats, catalog } = await statics();
  const output = h("div", { class: "stack", id: "preview-output", role: "status", "aria-live": "polite" });
  const input = h("input", { type: "file", id: "file", accept: ".csv,text/csv" });
  const clear = h("button", { type: "button", id: "clear-preview" }, "Clear preview");
  const show = () => {
    output.replaceChildren(state.preview ? previewPanel(state.preview) : "");
    clear.hidden = !state.preview;
  };
  clear.addEventListener("click", () => {
    state.preview = null;
    input.value = "";
    show();
    input.focus();
  });
  input.addEventListener("change", async () => {
    const file = input.files[0];
    if (!file) return;
    if (file.size > FILE_LIMIT) {
      state.preview = null;
      show();
      output.replaceChildren(h("p", { class: "error" }, "That file is larger than this build previews (5 MB). Nothing was read or sent."));
      clear.hidden = false;
      return;
    }
    const text = await file.text();
    const parsed = parseCsv(text);
    const modified = new Date(file.lastModified).toISOString().slice(0, 10);
    if (text.trim() === "" || parsed.headers.every((header) => header === "")) {
      state.preview = { name: file.name, blank: true };
    } else {
      const detected = detectFormat(parsed.headers, formats);
      const mapped = detected.format ? mapRows(parsed, detected.format, detected.mapping) : { rows: [], errors: [], warnings: [] };
      const summary = detected.format ? summarize(detected.format, mapped.rows, catalog) : null;
      const time = detected.format ? sourceTime(parsed, detected.format, Date.now()) : null;
      state.preview = { name: file.name, parsed, detected, mapped, summary, time, modified };
    }
    show();
  });
  show();
  return h("div", {},
    head("Preview inventory file", "Reading, column matching and grouping happen in this browser. The file is not sent and not saved."),
    h("div", { class: "filebox" },
      h("div", { class: "field" }, h("label", { for: "file" }, "A CSV of application counts or of device application records"), input),
      h("div", { class: "row" }, clear, h("span", { class: "muted small" }, "Clear preview forgets the file. Leaving this page or reloading does the same."))),
    h("h2", {}, "Preview"),
    output,
    h("h2", {}, "The two layouts this build reads"),
    SAMPLE_SCHEMAS.map(([title, says, sample]) => h("div", { class: "card" },
      h("h3", {}, title), h("p", { class: "muted" }, says), h("pre", { class: "sample" }, sample))),
    h("p", { class: "muted small" }, "Column headings are matched loosely (for example Device, Hostname or Computer name). Sample files are in the samples folder of the repository."));
}

// --- routing -----------------------------------------------------------------------------------

const OWNER_ROUTE = /^\/owners\/(per_[0-9a-f]{20})$/;
const ROUTES = [
  [/^\/$/, viewWelcome, ""],
  [/^\/today$/, viewToday, "today"],
  [/^\/inventory(?:\/([a-z]+))?$/, viewInventory, "inventory"],
  [/^\/asset\/(agt_[0-9a-f]{20})$/, viewAsset, "inventory"],
  [/^\/product\/(prd_[0-9a-f]{20})$/, viewProduct, "inventory"],
  [OWNER_ROUTE, viewOwner, "inventory"],
  [/^\/evidence\/(ev_[0-9a-f]{20})$/, viewEvidence, "inventory"],
  [/^\/reports$/, viewReports, "reports"],
  [/^\/sources$/, viewSources, "settings"],
  [/^\/preview$/, viewPreview, "preview"],
];
const NAV = [["today", "Today", "/today"], ["inventory", "Inventory", "/inventory"], ["reports", "Reports", "/reports"],
  ["preview", "Preview a file", "/preview"], ["settings", "Settings", "/sources"]];

function failure(error) {
  const message = {
    401: "This sample sign-in is not known to the server.",
    403: "This sign-in is not permitted to see that.",
    404: "Not found in this workspace. It may belong to another workspace, or the link may be out of date.",
  }[error.status] || error.message || "Something went wrong.";
  document.title = `Not available · ${PRODUCT}`;
  return h("div", {}, h("h1", {}, "Not available"), h("div", { class: "error" }, message), h("p", {}, h("a", { href: link("/today") }, "Back to Today")));
}

const pathOf = (hash) => (hash ? hash.slice(1) : "/").split("?")[0];

async function render() {
  const ticket = ++state.ticket;
  const hash = location.hash;
  if (hash && !hash.startsWith("#/")) return;            // an in-page anchor such as the skip link
  const [path, queryText = ""] = (hash ? hash.slice(1) : "/").split("?");
  const as = new URLSearchParams(queryText).get("as");
  const wanted = PRINCIPALS.some((p) => p.key === as) ? as : DEFAULT_PRINCIPAL;
  if (wanted !== state.principal) { state.principal = wanted; state.preview = null; }
  document.getElementById("principal").value = state.principal;

  if (hash !== state.current) { state.previous = state.current; state.current = hash; }
  // Remember where a departure preview was opened from, so that closing it returns there.
  if (OWNER_ROUTE.test(path) && state.previous !== null && !/^\/(evidence|asset)\//.test(pathOf(state.previous)) && !OWNER_ROUTE.test(pathOf(state.previous))) {
    state.opener = { hash: state.previous, link: state.clicked && state.clicked.href === hash ? state.clicked : null };
  } else if (OWNER_ROUTE.test(path) && !state.opener) {
    state.opener = { hash: link("/today"), link: null };
  }

  const main = document.getElementById("main");
  const route = ROUTES.find(([pattern]) => pattern.test(path));
  const area = route ? route[2] : "";
  document.getElementById("brand").setAttribute("href", link("/"));
  const items = [];
  for (const [key, label, target] of NAV) {
    if (key === "preview") items.push(h("span", { class: "nav-gap" }));
    items.push(h("a", { href: link(target), "aria-current": key === area ? "page" : null }, label));
  }
  document.getElementById("nav").replaceChildren(...items);

  let node;
  try {
    if (!route) throw new ApiError(404, "not_found");
    const [space, view] = await Promise.all([workspace().catch(() => null), route[1](...route[0].exec(path).slice(1))]);
    node = view;
    if (ticket === state.ticket) {
      document.getElementById("workspace-name").textContent = space ? space.workspace.label : "Workspace not available";
      document.getElementById("workspace-plan").textContent = space ? ` · ${space.plan.edition} plan` : "";
    }
  } catch (error) {
    node = failure(error);
  }
  if (ticket !== state.ticket) return;                    // a newer navigation has replaced this one
  main.replaceChildren(node);

  let returned = null;
  if (state.focus) {
    const wantedLink = state.focus;
    state.focus = null;
    returned = Array.from(main.querySelectorAll("a")).find((a) => a.getAttribute("href") === wantedLink.href && (wantedLink.cls === null || a.className === wantedLink.cls)) || null;
  }
  if (returned) returned.focus();
  else if (state.lastPath !== path) { scrollTo(0, 0); main.focus({ preventScroll: true }); }
  state.lastPath = path;
}

function start() {
  const select = document.getElementById("principal");
  select.replaceChildren(...PRINCIPALS.map((p) => h("option", { value: p.key }, p.label)));
  select.addEventListener("change", () => {
    state.principal = select.value;
    state.preview = null;
    state.opener = null;
    const target = link("/today");
    if (location.hash === target) render(); else location.hash = target;
  });
  // Which link was used, so that focus can go back to it when a preview is closed.
  document.addEventListener("click", (event) => {
    const anchor = event.target instanceof Element ? event.target.closest("a") : null;
    state.clicked = anchor && (anchor.getAttribute("href") || "").startsWith("#/")
      ? { href: anchor.getAttribute("href"), cls: anchor.className } : null;
  }, true);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && OWNER_ROUTE.test(pathOf(location.hash))) { event.preventDefault(); closePreview(); }
  });
  addEventListener("hashchange", render);
  render();
}

start();
