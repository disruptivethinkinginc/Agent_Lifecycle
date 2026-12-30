// DeputyGuard console for the local prototype.
//
// It talks to the server through one request helper, renders every imported string as text, keeps
// nothing in browser storage and loads nothing from another origin. A sample sign-in only reads. A
// local operator can also write to their own workspace's records, through the short list of paths
// in WRITES and nothing else. A file chosen for preview is parsed in this page and is sent only
// when the operator presses Import. Nothing here grants, changes or removes access anywhere: a
// request is a draft, an approval is a record, and only a source's own listing says what is in place.

import { buildImportRequest, detectFormat, fitFormat, mapRows, matchProduct, parseCsv, sourceTime, summarize } from "./preview.js";
import { axis, bars, flow, icon, mindmap, sample, useNamespace } from "./viz.js";
// The gap packages. Each module adds screens, blocks on existing screens and the writes its own records need.
import * as extBase from "./ext-base.js";
import * as extSetup from "./ext-setup.js";
import * as extRecord from "./ext-record.js";
import * as extCases from "./ext-cases.js";
import * as extDisposal from "./ext-disposal.js";
import * as extCompliance from "./ext-compliance.js";
import * as extLegal from "./ext-legal.js";
import * as extPeople from "./ext-people.js";
import * as extIndustry from "./ext-industry.js";
// The next build. "nav" places every screen: the sections, their tabs and the new home of each older address.
import * as extNav from "./ext-nav.js";

const PACKAGES = [extBase, extSetup, extRecord, extCases, extDisposal, extCompliance, extLegal, extPeople, extIndustry, extNav];

const PRODUCT = "DeputyGuard";
const DEFAULT_PRINCIPAL = "acct-tech";
// Sign-ins seeded on the server: four read-only samples, four more for the regulated sample (one per
// role, all read-only), two local operators, and five people who work in someone else's workspace once
// a local command has added them: a reviewer, a compliance officer, counsel, an auditor and a security
// lead. Picking one is not authentication.
const OPERATOR = "operator";
const REVIEWER = "reviewer";
// Sign-ins that are added to a workspace and never create one, with the role each is given.
const ADDED = { [REVIEWER]: "reviewer", compliance: "compliance", counsel: "legal", auditor: "auditor", security: "security",
  owner: "owner", board: "board", records: "records", privacy: "privacy", risk: "risk", steward: "steward" };
// Each stand-in says whose view it is. They are grouped by what they open: a workspace of your own, a
// person added to one, or a read-only sample.
const PRINCIPALS = [
  { key: OPERATOR, group: "Your own workspace", label: "IT operator · your workspace" },
  { key: "operator-2", group: "Your own workspace", label: "IT operator · a second workspace" },
  { key: REVIEWER, group: "People added to a workspace", label: "Reviewer · approves what someone else asked for" },
  { key: "security", group: "People added to a workspace", label: "Security lead · containment" },
  { key: "compliance", group: "People added to a workspace", label: "Compliance officer · assembles the record" },
  { key: "counsel", group: "People added to a workspace", label: "Counsel · matters and holds" },
  { key: "auditor", group: "People added to a workspace", label: "Internal audit · reads and samples" },
  { key: "owner", group: "People added to a workspace", label: "Business owner · answers for their systems" },
  { key: "board", group: "People added to a workspace", label: "Board or committee reader · the brief" },
  { key: "records", group: "People added to a workspace", label: "Records manager · retention and disposal" },
  { key: "privacy", group: "People added to a workspace", label: "Privacy officer · records and incidents" },
  { key: "risk", group: "People added to a workspace", label: "Risk owner · accepts or refuses a risk" },
  { key: "steward", group: "People added to a workspace", label: "Data steward · the retention record" },
  { key: "acct-tech", group: "Sample: accounting firm, read-only", label: "IT operator · Professional plan" },
  { key: "premium-tech", group: "Sample: accounting firm, read-only", label: "IT operator · Premium plan" },
  { key: "ins-it", group: "Sample: insurer, read-only", label: "IT operator" },
  { key: "ins-cco", group: "Sample: insurer, read-only", label: "Compliance officer" },
  { key: "ins-counsel", group: "Sample: insurer, read-only", label: "Counsel" },
  { key: "ins-audit", group: "Sample: insurer, read-only", label: "Internal audit" },
  { key: "ins-sec", group: "Sample: insurer, read-only", label: "Security lead" },
  { key: "north-tech", group: "Other samples, read-only", label: "A separate organization · Essentials plan" },
  { key: "lab-tech", group: "Other samples, read-only", label: "An empty workspace · Free plan" },
];
// The only writes this console makes. Each goes to the signed-in operator's own workspace records.
const WRITES = [/^\/v1\/workspaces$/, /^\/v1\/imports$/, /^\/v1\/groups$/, /^\/v1\/groups\/grp_[0-9a-f]{20}\/remove$/,
  /^\/v1\/assets\/agt_[0-9a-f]{20}\/owner$/, /^\/v1\/assets\/agt_[0-9a-f]{20}\/owner\/response$/,
  /^\/v1\/assets\/agt_[0-9a-f]{20}\/keep$/, /^\/v1\/assets\/agt_[0-9a-f]{20}\/contract$/,
  /^\/v1\/access-requests$/, /^\/v1\/access-requests\/req_[0-9a-f]{20}\/submit$/,
  /^\/v1\/access-requests\/req_[0-9a-f]{20}\/decision$/, /^\/v1\/access-requests\/req_[0-9a-f]{20}\/withdraw$/,
  /^\/v1\/findings\/fnd_[0-9a-f]{20}\/route$/, /^\/v1\/findings\/fnd_[0-9a-f]{20}\/approval$/,
  /^\/v1\/quarantines$/, /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/confirmation$/, /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/tasks$/,
  /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/readings$/, /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/rechecks$/,
  /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/outcomes$/, /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/matches$/,
  /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/extension$/, /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/release-plans$/,
  /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/release-plans\/decision$/, /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/closure$/,
  /^\/v1\/retirements$/, /^\/v1\/retirements\/ret_[0-9a-f]{20}\/revision$/, /^\/v1\/retirements\/ret_[0-9a-f]{20}\/approval$/,
  /^\/v1\/retirements\/ret_[0-9a-f]{20}\/tasks$/, /^\/v1\/retirements\/ret_[0-9a-f]{20}\/readings$/,
  /^\/v1\/retirements\/ret_[0-9a-f]{20}\/closure$/, /^\/v1\/retirements\/ret_[0-9a-f]{20}\/cancellation$/,
  /^\/v1\/destructions$/, /^\/v1\/destructions\/dst_[0-9a-f]{20}\/approval$/, /^\/v1\/destructions\/dst_[0-9a-f]{20}\/tasks$/,
  /^\/v1\/destructions\/dst_[0-9a-f]{20}\/receipts$/, /^\/v1\/destructions\/dst_[0-9a-f]{20}\/sign-off$/,
  /^\/v1\/destructions\/dst_[0-9a-f]{20}\/cancellation$/,
  // Connectors (DG-07): a key from the fixed catalog and nothing else. A read is asked for; nothing is sent to it.
  /^\/v1\/connectors\/(registry_api|mcp_inventory|scheduler|access_authority|endpoint_signals)\/enrollment$/,
  /^\/v1\/connectors\/(registry_api|mcp_inventory|scheduler|access_authority|endpoint_signals)\/collections$/,
  /^\/v1\/connectors\/(registry_api|mcp_inventory|scheduler|access_authority|endpoint_signals)\/disconnection$/,
  /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/collection$/, /^\/v1\/retirements\/ret_[0-9a-f]{20}\/collection$/,
  // The regulated extension (DG-02C): counsel's matters and holds, simulated routes, an acknowledgement,
  // examinations, frozen samples, exception cases, document requests and productions.
  /^\/v1\/matters$/, /^\/v1\/matters\/mtr_[0-9a-f]{20}\/holds$/, /^\/v1\/matters\/mtr_[0-9a-f]{20}\/acknowledgements$/,
  /^\/v1\/matters\/mtr_[0-9a-f]{20}\/readings$/, /^\/v1\/matters\/mtr_[0-9a-f]{20}\/release$/,
  /^\/v1\/notifications\/routes$/, /^\/v1\/notifications\/routes\/test$/, /^\/v1\/notifications\/dispatch$/,
  /^\/v1\/me\/attention\/ntc_[0-9a-f]{20}\/acknowledge$/,
  /^\/v1\/exams$/, /^\/v1\/exams\/exm_[0-9a-f]{20}\/samples$/, /^\/v1\/exams\/exm_[0-9a-f]{20}\/productions$/,
  /^\/v1\/exceptions$/, /^\/v1\/exceptions\/exc_[0-9a-f]{20}\/decision$/, /^\/v1\/exceptions\/exc_[0-9a-f]{20}\/closure$/,
  /^\/v1\/evidence-requests\/drafts$/, /^\/v1\/evidence-requests\/erq_[0-9a-f]{20}\/status$/,
  // Clocks and reports (DG-03C): a profile, counsel's activation of an example pack, applicability decisions,
  // incidents and their facts, reviews, decisions, receipts a person records, and report previews. Nothing is
  // submitted to anyone.
  /^\/v1\/profile$/, /^\/v1\/obligations\/packs$/, /^\/v1\/applicability$/, /^\/v1\/applicability\/apd_[0-9a-f]{20}\/review$/,
  /^\/v1\/incidents$/, /^\/v1\/incidents\/inc_[0-9a-f]{20}\/record$/, /^\/v1\/incidents\/inc_[0-9a-f]{20}\/review$/,
  /^\/v1\/deadlines\/clk_[0-9a-f]{20}\/decision$/, /^\/v1\/deadlines\/clk_[0-9a-f]{20}\/receipt$/,
  /^\/v1\/reports\/previews$/];
const ID = /^(?:agt|per|prd|ev|fnd|res|dep|req|qtn|ret|exm|dcn|mtr|hld|exc|smp|erq|ntc|inc|clk|apd|rpt|dst)_[0-9a-f]{20}$/;
const CONSOLE_PATH = /^\/#(\/[a-z]+(?:\/[a-z]+)?(?:\/[a-z]+_[0-9a-f]{20})?)$/;
const SCREEN = /^\/[a-z]+(?:\/[a-z]+)?(?:\/[a-z]+_[0-9a-f]{20})?$/;
const FILE_LIMIT = 5 * 1024 * 1024;
const PREVIEW_FORMATS = ["aggregate_apps", "device_software", "roster", "asset_register", "access_grants", "model_registry", "scheduler_jobs", "platform_agents"];
const NO_TEAM = "No team recorded";

const state = {
  principal: DEFAULT_PRINCIPAL, ticket: 0, statics: null, preview: null, lastPath: null,
  current: null, previous: null, clicked: null, opener: null, focus: null, workspaces: {}, query: new URLSearchParams(),
  space: null, accounts: {}, lens: null, greeted: {}, recordTab: {}, queue: "mine", adding: null, found: null,
  people: {}, settings: {}, zone: null, hello: false, switched: null, context: null,
};
// A workspace identifier as the server makes them. Anything else in the address is ignored.
const WORKSPACE_ID = /^ws-[0-9a-f]{16}$/;
// Sign-ins that work in a workspace kept on this computer, as opposed to the read-only samples.
const LOCAL_SIGN_INS = new Set(["operator", "operator-2", "reviewer", "compliance", "counsel", "auditor", "security",
  "owner", "board", "records", "privacy", "risk", "steward"]);
const cacheKey = () => `${state.principal}|${state.space || ""}`;

// --- requests ----------------------------------------------------------------------------------

class ApiError extends Error {
  constructor(status, code, message, data) {
    super(message || "The request failed.");
    this.status = status;
    this.code = code;
    this.data = data || null;
  }
}

async function call(path, { text = false, signed = true, body = null, space = state.space, who = state.principal } = {}) {
  const headers = {};
  if (signed) headers.Authorization = `Bearer local-fixture-${who}`;
  // Someone who works in several workspaces says which one. The server refuses one they are not a member of.
  if (signed && space && WORKSPACE_ID.test(space)) headers["X-DeputyGuard-Workspace"] = space;
  if (body !== null) headers["Content-Type"] = "application/json";
  const response = await fetch(path, {
    method: body === null ? "GET" : "POST", headers, body: body === null ? undefined : JSON.stringify(body),
    cache: "no-store", credentials: "omit", redirect: "error", referrerPolicy: "no-referrer",
  });
  if (text && response.ok) return response.text();
  let data = null;
  try { data = await response.json(); } catch { data = null; }
  if (!response.ok) {
    const error = data && data.error ? data.error : {};
    throw new ApiError(response.status, error.code || "http_error", error.message, data);
  }
  return data;
}

// A write: only to a path in WRITES, and only with a body this page built.
function send(path, body) {
  if (!WRITES.some((pattern) => pattern.test(path)) && !PACKAGES.some((m) => m.WRITES.some((pattern) => pattern.test(path)))) throw new Error("DeputyGuard does not write there.");
  delete state.workspaces[cacheKey()];             // what the workspace holds and offers may have changed
  delete state.accounts[state.principal];
  delete state.people[cacheKey()];
  delete state.settings[cacheKey()];
  return call(path, { body });
}

// Store the zone for a workspace that was just made and is not yet the one in view.
function zoneSave(space, zone) {
  const before = state.space;
  state.space = space;
  try { return send("/v1/settings", { time_zone: zone }); } finally { state.space = before; }
}

function download(text, type, name) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const anchor = h("a", { href: url, download: name, hidden: true });
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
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
  const key = cacheKey();
  if (!state.workspaces[key]) state.workspaces[key] = await get("/v1/workspace");
  return state.workspaces[key];
}

// Which role's work a screen opens with. It arranges the page and grants nothing: what a sign-in may read or
// record is decided by the server, whatever this says. The role is the one this person holds in the workspace
// that is open, as the server lists its members. It is never guessed from the stand-in's own name, and never taken
// from an answer read before the person was added.
const SAMPLE_LENS = { "ins-cco": "compliance", "ins-counsel": "legal", "ins-audit": "auditor", "ins-sec": "security" };
async function lens(space) {
  if (SAMPLE_LENS[state.principal]) return SAMPLE_LENS[state.principal];
  const folks = await people().catch(() => null);
  const me = folks ? folks.list.find((p) => p.you) || folks.get(state.principal) : null;
  if (me && me.role && me.role !== "sample") return me.role;
  const standIn = PRINCIPALS.find((p) => p.key === state.principal);
  if (standIn && standIn.role && !LOCAL_SIGN_INS.has(state.principal)) return standIn.role;
  const held = (who) => { const mine = who ? who.workspaces.find((w) => w.id === space.workspace.id) : null; return mine ? mine.role : null; };
  let role = held(await account().catch(() => null));
  if (!role) {                                           // what was read earlier may be older than the membership
    delete state.accounts[state.principal];
    role = held(await account().catch(() => null));
  }
  // A sample's own reader is its IT operator. Anyone else whose role is not known is shown the reader's screens.
  return role === "sample" ? "technician" : role || "viewer";
}

// Who is signed in and which workspaces they belong to. Asked without naming a workspace.
async function account() {
  const who = state.principal;
  if (!state.accounts[who]) state.accounts[who] = await call("/v1/account", { space: null });
  return state.accounts[who];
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

// A moment in words, in the zone the workspace chose or, failing that, this computer's. The zone is always named.
const zoneOf = () => state.zone || Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
const zoneWords = (zone) => (/^(?:Etc\/)?UTC$/.test(zone) ? "UTC" : `${zone.split("/").pop().replace(/_/g, " ")} time`);
function timeWords(iso, { seconds = false } = {}) {
  const at = new Date(iso);
  if (!iso || Number.isNaN(at.getTime())) return "not known";
  const zone = zoneOf();
  const part = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone: zone, weekday: "short", day: "numeric", month: "short",
    year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }).formatToParts(at).map((x) => [x.type, x.value]));
  return `${part.weekday} ${part.day} ${part.month} ${part.year}, ${part.hour}:${part.minute}${seconds ? `:${part.second}` : ""} ${zoneWords(zone)}`;
}
const when = (iso) => (iso ? timeWords(iso) : "not known");
const day = (iso) => (iso ? iso.slice(0, 10) : "");
const words = (code) => String(code === null || code === undefined ? "" : code).replace(/_/g, " ");
const cap = (text) => text.charAt(0).toUpperCase() + text.slice(1);
const count = (n, noun, plural) => `${n} ${n === 1 ? noun : plural || `${noun}s`}`;
const nm = (ref) => (ref ? ref.display_name || ref.native.id : "");

function link(path, extra) {
  const params = new URLSearchParams(extra || {});
  if (state.principal !== DEFAULT_PRINCIPAL) params.set("as", state.principal);
  if (state.space && !params.has("ws")) params.set("ws", state.space);
  const query = params.toString();
  return `#${path}${query ? `?${query}` : ""}`;
}

// A console link from a response is used only if it has the exact shape this console serves.
function fromConsole(value) {
  const match = typeof value === "string" ? CONSOLE_PATH.exec(value) : null;
  return match ? link(match[1]) : null;
}

// A screen named by a notice is opened only if it has the exact shape of a screen this console serves.
const toScreen = (value) => (typeof value === "string" && SCREEN.test(value) ? link(value) : null);

const tag = (text, kind) => h("span", { class: `tag${kind ? ` ${kind}` : ""}` }, text);
const list = (items) => (items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`);
const field = (id, label, control) => h("div", { class: "field" }, h("label", { for: id }, label), control);
const options = (people, first) => [first ? h("option", { value: "" }, first) : null, people.map((p) => h("option", { value: p.id }, p.name || "Unnamed"))];

// One recorded action: a button, a status line beside it, and the screen drawn again when it is stored.
function recorder(id, label, primary, build, path, done) {
  const status = h("span", { class: "muted small", role: "status" });
  const button = h("button", { type: "button", id, class: primary ? "primary" : null }, label);
  button.addEventListener("click", async () => {
    status.textContent = "Recording.";
    try {
      const made = await send(path, build());
      if (done) done(made); else render();
    } catch (error) {
      status.textContent = `Not recorded: ${error.message}`;
    }
  });
  return [button, status];
}

// Evidence is shown as named sources with dates, not as codes. The list is the record package's.
function evidence(ids, label = "Evidence") {
  return extRecord.evidenceNames(ids, label);
}

function fill(el, ...children) {
  el.replaceChildren(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false).map((c) => (c instanceof Node ? c : document.createTextNode(String(c)))));
  return el;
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
  state.context = context;                           // the bar above the page says how old this answer is
  const stale = context.sources.filter((s) => s.status !== "fresh");
  return `As of ${when(context.generated_at)} · ${context.sources.length - stale.length} of ${context.sources.length} connected sources up to date`
    + (stale.length ? ` · out of date: ${stale.map((s) => s.label).join(", ")}` : "");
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
const CONFIDENCE = { confirmed: "Listed by a source", potential: "Could do, not seen doing", unknown: "Unknown" };
const CERTAINTY = { confirmed: "Confirmed by a source", declared: "Declared by the owner", observed: "Observed", potential: "Could do, not seen doing", unknown: "Unknown" };
const ROSTER = {
  active: "Active", leaving: "Leaving", departed: "Left", on_leave: "On leave", not_on_roster: "No longer on the roster",
  not_matched: "Reference not on any roster", name_only: "Name only, no staff reference", unassigned: "Nobody named",
  roster_unavailable: "No roster imported",
};
const REGISTER = { active: "On your systems list", proposed: "Proposed", retiring: "Being retired", retired: "Recorded as retired", removed: "Removed from the systems list" };

// --- first visit -------------------------------------------------------------------------------

// The first screen. One field and one press make a workspace; the other half shows the product itself, on the
// sample, through each role's eyes. The form acts as the local operator and writes nothing to any sample.
const SAMPLE_VIEWS = [["IT", "acct-tech", "/today"], ["Compliance", "ins-cco", "/today"], ["Counsel", "ins-counsel", "/today"],
  ["Internal audit", "ins-audit", "/today"], ["A one-page brief", "ins-cco", "/brief"]];
function createForm(after) {
  const input = h("input", { type: "text", id: "new-workspace-name", maxlength: "80", autocomplete: "off", placeholder: "Your business or team" });
  const person = h("input", { type: "text", id: "your-name", maxlength: "80", autocomplete: "off", placeholder: "First and last name" });
  const status = h("p", { class: "muted small", role: "status" });
  const button = h("button", { type: "button", class: "primary", id: "create-workspace" }, "Create workspace");
  const create = async () => {
    status.textContent = "Creating.";
    try {
      // Making a workspace from a sample view changes who is acting: say so before anything is stored.
      const switched = state.principal !== OPERATOR && !(state.principal in ADDED) && state.principal !== "operator-2";
      if (switched) {
        state.principal = OPERATOR;
        state.space = null;
        state.switched = "You are now viewing as the IT operator stand-in of this computer, in the workspace you just made. The sample you were looking at is as it was.";
      }
      // A name is kept first, so that the very first entry of the new workspace can carry it.
      if (person.value.trim()) await send("/v1/account/name", { name: person.value });
      const made = await send("/v1/workspaces", { name: input.value });
      // Times are shown in the zone of the computer that made the workspace, until somebody chooses another.
      const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
      if (zone && made.workspace) await zoneSave(made.workspace.id, zone).catch(() => null);
      state.adding = null;
      const target = link(after);
      if (location.hash === target) render(); else location.hash = target;
    } catch (error) {
      status.textContent = `Not created: ${error.message}`;
    }
  };
  button.addEventListener("click", create);
  for (const box of [input, person]) box.addEventListener("keydown", (event) => { if (event.key === "Enter") create(); });
  const viewing = state.principal !== OPERATOR && !(state.principal in ADDED) && state.principal !== "operator-2";
  return h("div", { class: "start-form" },
    h("label", { for: "new-workspace-name" }, "Name your workspace"), input,
    h("label", { for: "your-name" }, "Your name"), person,
    h("p", { class: "muted small", id: "your-name-help" }, "Shown on what you record. Leave it empty and a record will say \"the IT operator role, no person recorded\"."),
    viewing ? h("p", { class: "muted small", id: "create-as" }, "You are looking at a sample. Creating a workspace switches you to the IT operator stand-in of this computer: the sample is left as it is.") : null,
    button, status,
    h("p", { class: "terms" }, "The Free plan covers 25 computers, 5 automations or agents, 1 inventory list and 1 person, with no end date. No password and no card: this build has no real sign-in, and the workspace is kept in a file on this computer."));
}

async function viewWelcome() {
  document.title = PRODUCT;
  // Whether the local operator already has a workspace, asked as that stand-in and of nobody else.
  const mine = await call("/v1/account", { who: OPERATOR, space: null }).then((a) => a.workspaces).catch(() => []);
  const sample = await call("/v1/findings", { who: DEFAULT_PRINCIPAL, space: null }).catch(() => null);
  const s = sample ? sample.summary : null;
  // Opening a workspace of your own from a sample view changes who is acting. The next screen says so, once.
  const leaving = () => { if (state.principal !== OPERATOR) state.switched = "You are now viewing as the IT operator stand-in of this computer, in a workspace of your own. The sample you were looking at is as it was."; };
  return h("div", { class: "start" },
    h("div", {},
      h("p", { class: "kicker" }, "Simulation build. Runs on this computer."),
      h("h1", { class: "display" }, "See every AI tool and automation your team uses, and who answers for each."),
      h("p", { class: "pitch" }, "Add the lists you already have. DeputyGuard reads them in your browser and shows what you have, who owns it, what it can reach and what to do first. It changes nothing in any other system."),
      mine.length
        ? h("div", { class: "card", id: "continue-own" },
          h("h3", {}, mine.length === 1 ? "Your workspace is here" : "Your workspaces are here"),
          h("p", { class: "muted" }, "Kept in a file on this computer. It holds only what you imported."),
          h("div", { class: "row" }, mine.length === 1
            ? h("a", { class: "next big", id: "open-own", href: `#/today?as=${OPERATOR}`, click: leaving }, `Open ${mine[0].label}${state.principal === OPERATOR ? "" : " as its IT operator"}`)
            : h("a", { class: "next big", id: "open-own", href: `#/workspaces?as=${OPERATOR}`, click: leaving }, "Choose a workspace")),
          state.principal === OPERATOR ? null : h("p", { class: "muted small", id: "open-own-as" }, "Opening it switches you from the sample to the IT operator stand-in of this computer. The screen says so once."))
        : createForm("/add"),
      h("div", { class: "row", id: "start-actions" }, h("a", { class: "next quiet", id: "look-around", href: link("/today") }, "Look around a sample instead"),
        h("a", { class: "next quiet", id: "preview-first", href: link("/preview") }, "Preview a file before adding it")),
      h("p", { class: "muted small" }, "The sample is a fictional accounting firm, read-only. A previewed file is read in this browser and is not sent or saved.")),
    h("div", { class: "card start-sample", id: "start-sample" },
      h("div", { class: "row" }, h("h3", {}, "What you will see"), tag("Sample", "plain")),
      s ? [
        h("p", { class: "display" }, `${count(s.ai_tools, "AI tool")}, ${count(s.automations + s.agents, "automation")} and ${count(sample.needs_decision.length, "decision")} waiting.`),
        h("p", { class: "muted small" }, `Counted from the sample accounting firm's lists, as of ${when(sample.context.generated_at)}. Its people, computers and systems are invented.`),
        h("ul", { class: "queue plain" }, sample.needs_decision.slice(0, 2).map((f) => h("li", { class: f.consequence },
          h("div", { class: "q-body" }, h("div", { class: "q-title" }, f.title), h("div", { class: "q-detail" }, f.detail),
            h("div", { class: "q-step" }, h("strong", {}, "Next: "), f.next_step))))),
      ] : h("p", { class: "muted" }, "The sample could not be read just now."),
      h("h4", {}, "View a sample as"),
      h("div", { class: "view-as" }, SAMPLE_VIEWS.map(([label, who, path]) => h("a", { class: "next quiet", href: `#${path}?as=${who}` }, label))),
      h("p", { class: "muted small" }, "Each opens a read-only sample as that role would see it. A file you add is read in this browser and sent only when you press Import in a workspace of your own. This build has no live connection to any system.")));
}

// --- Today -------------------------------------------------------------------------------------

const REQUEST_NOTE = {
  in_place_without_approval: ["In place without approval", "high"], still_in_place_after_expiry: ["Still in place after its approval ran out", "high"],
  broader_than_approved: ["More in place than was approved", "high"], invalidated: ["Invalidated by a change", "medium"],
  in_review: ["Waiting for a reviewer", "medium"],
};

// The button says where it goes. What to do next is stated in words beside it, because this build
// opens views and changes nothing.
function findingItem(f) {
  const action = f.next_actions.find((a) => fromConsole(a.console));
  const where = action ? CONSOLE_PATH.exec(action.console)[1] : null;
  // A card that leads to a system's record says which task it led there for, so that the record puts it first.
  const target = !where ? null : /^\/asset\//.test(where) && ID.test(f.id) ? link(where, { task: f.id }) : link(where);
  const here = where !== null && where === pathOf(location.hash);
  const space = state.workspaces[cacheKey()];
  return h("li", { class: f.consequence, "data-finding": f.id },
    h("div", { class: "q-body" },
      h("div", { class: "q-title" }, target && !here ? h("a", { href: target }, f.title) : f.title),
      h("p", { class: "q-detail" }, f.detail),
      h("div", { class: "row" },
        tag(`${cap(f.consequence)} consequence`, f.consequence === "low" ? "" : f.consequence),
        tag(CONFIDENCE[f.confidence] || words(f.confidence), "plain"),
        f.status === "cannot_recheck" ? tag("Cannot recheck: source out of date", "medium") : null,
        f.status === "awaiting_acceptance" ? tag("Owner proposed, not yet accepted", "medium") : null,
        f.status === "awaiting_removal" ? tag("Removal asked for, not yet shown by a source", "medium") : null,
        f.status === "referred" ? tag("Referred for review, not yet decided", "medium") : null,
        h("span", { class: "muted small" }, count(f.supporting_records, "supporting record"),
          f.first_seen ? ` · first seen ${day(f.first_seen)}` : "")),
      f.consequence_says ? h("p", { class: "muted small q-why" }, f.consequence_says) : null,
      h("p", { class: "q-who" }, h("strong", {}, "Who decides: "), f.decider ? flaggedName(f.decider.says) : "Nobody named",
        h("strong", {}, " · By when: "), f.due_says || (f.due ? `Due ${f.due}` : "No date set"),
        f.due_basis === "evidence" ? " (the date comes from a source)" : f.due_basis === "set" ? " (a member set the date)" : "",
        f.open_days === null || f.open_days === undefined ? "" : [h("strong", {}, " · Open: "), count(f.open_days, "day")]),
      h("p", { class: "q-step" }, h("strong", {}, "Next: "), f.next_step),
      f.unknowns.length ? h("ul", { class: "unknowns" }, f.unknowns.map((u) => h("li", {}, u))) : null,
      evidence(f.evidence),
      space && space.operations.includes("decision_plan") && ID.test(f.id) ? extRecord.planForm(f) : null),
    // The button says what to do next, not where it goes.
    target && !here ? h("a", { class: "next q-next", href: target }, f.action || action.label) : null);
}

const NOTICE = {
  preservation_restriction: "Preservation", restricted_task: "Restricted task", recurrence: "Activity after retirement",
  missing_evidence: "Missing evidence", short_clock: "Reporting clock", deadline: "Deadline",
  calculation_review: "Calculation to review", applicability_question: "Applicability question",
  applicability_dispute: "Disputed classification",
};
// A legal deadline is never tagged "Normal": it carries its own tag. An everyday notice carries no priority tag.
const PRIORITY = { immediate: ["Immediate", "high"], high: ["High", "high"], legal_deadline: ["Legal deadline", "high"], normal: ["Routine", "plain"] };

// --- One-page brief -------------------------------------------------------------------------------
// What a person who will never open this console needs: one page, counted by the server from what this reader
// may see, that says what it does not show. A reader who holds only the brief gets the copy without staff names.
// Printed by the browser. Nothing is produced or sent by the service.
async function viewBrief() {
  const asked = state.query.get("copy") === "board";
  const [page, space] = await Promise.all([get("/v1/brief", asked ? { copy: "board" } : undefined), workspace()]);
  const reads = space.principal.permissions.includes("inventory.read");
  const role = state.lens || "viewer";
  const [held, trend, desk, more] = await Promise.all([reads ? restrictions(null) : [], get("/v1/trend").catch(() => null),
    role === "board" ? get("/v1/me/desk").catch(() => null) : null, kit.collect("brief", { space, role, board: page.board_copy })]);
  const added = (part) => more.filter((item) => item && item.part === part && item.text);
  const c = page.coverage;
  const most = Math.max(1, c.devices_managed || 0, ...page.tools.map((t) => t.computers));
  const printIt = h("button", { type: "button", class: "primary", id: "print-brief" }, "Print or save as PDF");
  printIt.addEventListener("click", () => print());
  // The same page with staff given by role. A reader who may see names chooses; one who may not is not offered them.
  const swap = reads ? h("button", { type: "button", id: "board-copy" }, page.board_copy ? "Full copy, with names" : "Board copy, without staff names") : null;
  if (swap) swap.addEventListener("click", () => { location.hash = link(page.board_copy ? "/reports/brief" : "/reports/board"); });
  const dueWords = (d) => `${localWords(d.legal_due_local, true)}${d.zone ? `, ${d.zone.replace(/_/g, " ")} time` : ""}`;
  const left = (hours) => (hours < 0 ? `overdue by ${-hours} h` : hours < 72 ? `in ${hours} h` : `in ${Math.floor(hours / 24)} days`);
  return h("div", {},
    role === "board" ? helloCard(role, space, desk, null) : null,
    h("div", { class: "row no-print", id: "brief-bar" }, head("One-page brief", "For someone who will not open DeputyGuard. Your browser prints it. Nothing is sent."), printIt, swap),
    h("article", { class: "brief", id: "brief" },
      h("p", { class: "kicker" }, `DeputyGuard brief · as of ${when(page.as_of)} · ${page.read_as}`),
      h("h2", { class: "brief-name" }, space.workspace.label),
      space.workspace.synthetic ? h("p", {}, tag("Sample data", "medium"), " An invented organisation. Not a real record of anything.") : null,
      page.board_copy ? h("p", { id: "brief-copy" }, tag("Board copy", "plain"), " Staff are given by role, not by name.") : null,
      h("p", { class: "display", id: "brief-headline" }, page.headline),
      tiles(page, "brief-tiles"),
      added("tile").length ? h("ul", { class: "brief-list", id: "brief-more-tiles" }, added("tile").map((item) => h("li", {}, item.figure !== undefined && item.figure !== null ? h("strong", {}, `${item.figure}${item.of ? ` of ${item.of}` : ""} `) : null, item.text))) : null,
      c.sources || c.systems ? h("div", { class: "graph-scroll plain" }, bars({ label: "What is covered, as counted from the connected sources", rows: [
        ...(c.sources ? [{ label: "Sources up to date", value: c.sources_fresh, of: c.sources, tone: c.sources_fresh === c.sources ? "ok" : "warn", note: `${c.sources_fresh} of ${c.sources} connected` }] : []),
        ...(c.devices_managed ? [{ label: "Computers that reported", value: c.devices_reporting, of: c.devices_managed, tone: c.devices_reporting === c.devices_managed ? "ok" : "warn", note: `${c.devices_reporting} of ${c.devices_managed} listed` }] : []),
        ...(c.systems ? [{ label: "Systems with an accountable owner", value: c.systems - c.unowned, of: c.systems, tone: c.unowned ? "warn" : "ok", note: `${c.systems - c.unowned} of ${c.systems} on the list` }] : [])] })) : null,
      h("p", { class: "small", id: "brief-not-assessed" }, h("strong", {}, "Not assessed against a rule set: "), page.not_assessed.says),

      h("h2", {}, "Needs a decision first"),
      page.decisions.length || added("decision").length ? h("ol", { class: "brief-list", id: "brief-decisions" },
        page.decisions.map((d) => h("li", {}, h("strong", {}, d.title), d.next_step ? `. Next: ${d.next_step}` : ".",
          h("div", { class: "brief-who" }, `Decides: ${d.decider} · ${d.due ? `due ${d.due}` : "No date set"}${d.open_days === null || d.open_days === undefined ? "" : d.open_days ? ` · open for ${count(d.open_days, "day")}` : " · opened today"}`))),
        added("decision").map((item) => h("li", {}, h("strong", {}, item.text), h("div", { class: "brief-who" }, `Decides: ${item.who || "nobody named"} · ${item.due ? `due ${item.due}` : "No date set"}`))),
        page.more_decisions ? h("li", { class: "muted" }, `and ${page.more_decisions} more`) : null)
        : h("p", { class: "muted", id: "brief-decisions" }, "Nothing needs a decision from what the connected sources show."),

      h("h2", {}, "Legal dates"),
      page.dates.length || added("date").length ? h("ul", { class: "due-strip", id: "brief-dates" },
        page.dates.map((d) => h("li", { class: `due ${d.hours_left < 24 ? "high" : d.hours_left < 72 ? "medium" : ""}` },
          h("div", {}, h("div", { class: "due-when" }, dueWords(d)), h("div", { class: "due-left" }, left(d.hours_left))),
          h("div", { class: "due-what" }, h("div", { class: "due-kind" }, d.incident ? `Legal due · ${d.incident}` : "Legal due"), d.title),
          h("div", { class: "small" }, d.who))),
        added("date").map((item) => h("li", { class: "due" }, h("div", { class: "due-when" }, item.due || "No date set"), h("div", { class: "due-what" }, item.text), h("div", { class: "small" }, item.who || "Nobody named"))))
        : null,
      h("p", { class: "muted small", id: "brief-dates-says" }, page.dates_says),

      h("h2", {}, "Changed this period"),
      page.changed.length || added("changed").length ? h("ul", { class: "brief-list", id: "brief-changed" },
        page.changed.map((x) => h("li", {}, `${day(x.at)}: ${x.text}`, x.material ? [" ", tag("Needs a look", "medium")] : null)),
        added("changed").map((item) => h("li", {}, item.text))) : null,
      h("p", { class: "muted small", id: "brief-changed-says" }, page.changed_says),
      trend && trend.says.length ? h("ul", { class: "brief-list", id: "brief-trend" }, trend.says.slice(0, 4).map((line) => h("li", {}, line))) : null,

      h("h2", {}, "Who answers for what"),
      page.owners.length ? h("ul", { class: "brief-list", id: "brief-owners" },
        page.owners.map((o) => h("li", {}, h("strong", {}, `${o.who}: `), o.systems.join(", "))))
        : h("p", { class: "muted" }, "No automation or agent is on the list."),
      page.tools.length ? [h("h2", {}, "AI tools found"), h("div", { class: "graph-scroll plain" }, bars({ label: "AI tools found, by computers", rows: page.tools.map((t) => ({ label: t.name, value: t.computers, of: most,
        tone: t.approval === "approved" ? "ok" : "warn", note: `${count(t.computers, "computer")} · ${words(t.approval)}` })) }))] : null,
      held.length ? [h("h2", {}, "Restrictions in force"), h("ul", { class: "brief-list", id: "brief-held" }, held.map(({ a, c: limits }) => h("li", {}, h("strong", {}, a.display_name || a.key), `: ${limits.reasons.map((r) => `${r.text}${r.reference ? ` (${r.reference})` : ""}`).join(" ")}`)))] : null,

      h("h2", {}, "What this is counted from"),
      page.sources.length ? h("ul", { class: "brief-list", id: "brief-sources" }, page.sources.map((src) => h("li", {}, `${src.label}: ${src.status === "fresh" ? "up to date" : words(src.status)}, last read ${day(src.last_observed_at) || "not known"}`)))
        : h("p", { class: "muted", id: "brief-sources" }, "No source is connected."),
      h("p", { class: "small" }, c.note),
      h("h2", {}, "What this does not show"),
      h("ul", { class: "brief-list small", id: "brief-limits" }, page.limits.map((line) => h("li", {}, line)), added("limit").map((item) => h("li", {}, item.text)))),
    h("p", { class: "no-print" }, role === "board" ? h("a", { class: "next quiet", href: link("/trend") }, "Compare with earlier periods")
      : [h("a", { class: "next quiet", href: link("/today") }, "Back to the workbench"), " ", h("a", { class: "next quiet", href: link("/trend") }, "Compare with earlier periods")]));
}

// --- Today: built for whoever is looking --------------------------------------------------------
// One page, arranged by role. The arrangement decides what is shown first and grants nothing: every list
// below is what this sign-in may read, as the server returned it.

const MINE = {
  technician: ["decide", "baseline", "requests", "quarantine", "sources", "destruction", "retirement", "due", "role", "evidence"],
  reviewer: ["role", "review", "requests", "work"],
  security: ["role", "quarantine", "work"],
  compliance: ["role", "work"],
  legal: ["role", "work"],
  auditor: ["role"],
  owner: ["role", "acceptance", "work"],
  records: ["role", "work"],
  privacy: ["role", "work"],
  risk: ["role", "work"],
  steward: ["role", "work"],
  viewer: ["role"],
};
const HELLO = {
  technician: ["You run this workspace", ["You add lists, name owners and open and work cases.", "DeputyGuard records and checks. It changes nothing in any other system."]],
  reviewer: ["You are the reviewer here", ["You decide what someone else asked for, never your own request.", "You do not add lists or open cases."]],
  security: ["You lead containment here", ["You open and work out-of-service cases and record incidents.", "A check counts only when the system that governs it reports it."]],
  compliance: ["You assemble the record here", ["You open reviews, freeze samples, record incidents and decide which rule sets apply.", "You decide nothing legal here, and nothing is filed for you."]],
  legal: ["You are counsel here", ["Only you see matter titles. Everyone else sees a reference and is told to contact Legal.", "DeputyGuard preserves nothing itself and cannot stop deletion in another system."]],
  auditor: ["You read and sample here", ["You can read every review and the evidence behind it, and freeze a sample of your own.", "You cannot edit, decide or import. Notices reach you to read, not to act on."]],
  owner: ["You answer for the systems you are named on", ["You can read the inventory and each system's record.", "You do not add lists, open cases or decide requests."]],
  board: ["You read the one-page brief", ["It holds counts, dates and who decides, with staff given by role and not by name.", "You cannot open a record, a case or a list. Ask the IT operator for anything behind a figure."]],
  records: ["You look after retention and disposal here", ["You read the inventory and review a retirement or disposal plan that someone else asked for.", "DeputyGuard deletes nothing itself."]],
  privacy: ["You are the privacy officer here", ["You read the compliance record and record an incident's facts.", "Nothing is filed for you, and nothing here is a legal conclusion."]],
  risk: ["You are a risk owner here", ["You read the compliance record, with each exception case and who accepted its risk.", "An accepted risk is a decision. It is never a passed check."]],
  steward: ["You are a data steward here", ["You read the inventory and the evidence behind it.", "You do not open cases or decide requests."]],
  viewer: ["You read this workspace", ["You can read the inventory and the evidence behind it.", "You cannot record anything."]],
};
const ROLE_NAME = { technician: "IT operator", reviewer: "Reviewer", security: "Security lead", compliance: "Compliance officer", legal: "Counsel", auditor: "Internal audit",
  viewer: "Viewer", owner: "Business owner", board: "Board or committee reader", records: "Records manager", privacy: "Privacy officer", risk: "Risk owner", steward: "Data steward" };
const WEEKDAY = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTH = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
// "Wed 30 Dec, 09:30" from a local timestamp as the service wrote it, without moving it to this browser's zone.
function localWords(stamp, year = false) {
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/.exec(stamp || "");
  if (!m) return stamp || "";
  const weekday = WEEKDAY[new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]))).getUTCDay()];
  return `${weekday} ${Number(m[3])} ${MONTH[Number(m[2]) - 1]}${year ? ` ${m[1]}` : ""}${m[4] ? `, ${m[4]}:${m[5]}` : ""}`;
}
// How long until a time, counted from the workspace's own clock and never from this computer's.
function until(dueUtc, asOf) {
  const hours = (Date.parse(dueUtc) - Date.parse(asOf)) / 3600000;
  if (Number.isNaN(hours)) return ["", ""];
  if (hours < 0) return [`overdue by ${hours > -48 ? `${Math.ceil(-hours)} h` : `${Math.floor(-hours / 24)} days`}`, "high"];
  if (hours < 24) return [`in ${Math.max(1, Math.floor(hours))} h`, "high"];
  if (hours < 72) return [`in ${Math.floor(hours)} h`, "medium"];
  return [`in ${Math.floor(hours / 24)} days`, ""];
}

// Dates that are due, one row each: when, how long is left, what, and whose it is.
function dueStrip(clocks, asOf, id) {
  // What is still running comes first, soonest at the top. What is finished follows.
  const rows = clocks.filter((c) => c.legal_due_utc).sort((a, b) => (a.status !== "running") - (b.status !== "running") || a.legal_due_utc.localeCompare(b.legal_due_utc));
  if (!rows.length) return h("p", { class: "empty", id }, "No date is running in this workspace.");
  return h("ul", { class: "due-strip", id }, rows.map((c) => {
    const done = c.status !== "running";
    const [left, tone] = done ? ["", ""] : until(c.legal_due_utc, asOf);
    const target = c.incident ? link(`/incident/${c.incident.id}`) : link("/deadlines");
    return h("li", { class: `due ${done ? "done" : tone}` },
      h("div", {}, h("div", { class: "due-when" }, localWords(c.legal_due_local, true)), h("div", { class: "due-left" }, done ? cap(words(c.status)) : left)),
      h("div", { class: "due-what" }, h("div", { class: "due-kind" }, c.incident ? `Legal due · ${c.incident.number}` : "Legal due"),
        h("a", { href: target }, c.obligation.title),
        h("div", { class: "muted small" }, `${c.zone ? `${c.zone.replace(/_/g, " ")} time. ` : ""}${c.internal_target_local ? `Internal target ${localWords(c.internal_target_local, true)}. ` : ""}To: ${c.recipient || "not recorded"}.`)),
      h("div", {}, c.owner && c.owner.name ? h("span", { class: "small" }, c.owner.name) : tag("Nobody named", "medium")));
  }));
}

// What the people who assemble, advise on or audit the record have open, read from the records themselves,
// so that an empty notice list is never mistaken for no work.
async function roleWork(role, space) {
  const can = (p) => space.principal.permissions.includes(p);
  const out = { items: [], clocks: null, asOf: space.as_of, exams: [], matters: null };
  if (can("incidents.read")) out.clocks = await get("/v1/deadlines").then((d) => { out.asOf = d.as_of; return d.clocks; }).catch(() => null);
  for (const c of (out.clocks || []).filter((x) => x.status === "running")) {
    const [left, tone] = until(c.legal_due_utc, out.asOf);
    out.items.push({ kind: "Deadline", tone: tone || "plain", title: `${c.obligation.title}${c.incident ? ` · ${c.incident.number}` : ""}`,
      detail: `To: ${c.recipient || "not recorded"}.${c.internal_target_local ? ` Internal target ${localWords(c.internal_target_local, true)}.` : ""}`,
      due: `Legal due ${localWords(c.legal_due_local, true)}${c.zone ? `, ${c.zone.replace(/_/g, " ")} time` : ""}, ${left}`, who: c.owner && c.owner.name ? c.owner.name : null,
      href: c.incident ? link(`/incident/${c.incident.id}`) : link("/deadlines"), sort: c.legal_due_utc, open: "Open" });
  }
  if (can("compliance.read") && role !== "legal") {
    const exams = await get("/v1/exams").then((e) => e.exams.slice(0, 3)).catch(() => []);
    for (const e of exams) {
      const [gaps, req] = await Promise.all([get(`/v1/exams/${e.id}/gaps`).catch(() => null), get(`/v1/exams/${e.id}/requests`).catch(() => null)]);
      out.exams.push({ e, gaps, req });
      for (const d of gaps ? gaps.decisions.filter((x) => !x.supported && !x.exception) : []) {
        out.items.push({ kind: "Evidence gap", tone: "medium", title: `${e.ref}: decision ${d.ref} is missing support and has no exception case`,
          detail: `Missing: ${d.missing.map((m) => GAP[m] || words(m)).join("; ").toLowerCase()}.`, who: d.responsible || null, href: link(`/decision/${d.id}`), sort: "5", open: "Open the decision" });
      }
      for (const r of req ? req.items.filter((x) => x.status !== "produced") : []) {
        out.items.push({ kind: "Document", tone: "medium", title: `${e.ref}: a requested document is outstanding`, detail: `${r.scope}. Due ${r.due}.`,
          who: r.assignee && r.assignee.name ? r.assignee.name : null, href: link(`/exam/${e.id}`), sort: `${r.due}`, open: "Open the review" });
      }
    }
  }
  if (can("matters.read")) {
    out.matters = await get("/v1/matters").then((m) => m.matters).catch(() => null);
    for (const m of out.matters || []) for (const hold of m.holds.filter((x) => x.state === "in_force")) {
      const open = hold.bindings.filter((b) => b.state !== "confirmed");
      if (!open.length && hold.bindings.length) continue;
      out.items.push({ kind: "Hold", tone: "hold", title: `${m.number}: hold on ${hold.asset ? hold.asset.name || hold.asset.key : "a system"}`,
        detail: hold.bindings.length ? `${open.length} of ${count(hold.bindings.length, "custodian")} not confirmed by their own system: ${list(open.map((b) => b.custodian))}.` : "No custodian is named, so nothing can be confirmed.",
        who: null, yours: true, href: link(`/matter/${m.id}`), sort: "1", open: "Open the matter" });
    }
  }
  out.items.sort((a, b) => String(a.sort).localeCompare(String(b.sort)));
  return out;
}

// What nobody should miss, whoever they are: the same lines for every role that can open this workspace.
// Every asset that something stops from being handed off for disposal, with the reason as each role may read it.
async function restrictions(agents) {
  const all = agents || (await get("/v1/agents", { limit: 200 }).catch(() => ({ agents: [] }))).agents;
  return (await Promise.all(all.slice(0, 40).map((a) => get(`/v1/assets/${a.id}/constraints`)
    .then((c) => (c.blocked ? { a, c } : null)).catch(() => null)))).filter(Boolean);
}
const legalHold = (c) => c.reasons.some((r) => r.code === "preservation_required");

async function everyoneStrip(clocks, asOf, held) {
  const soon = (clocks || []).filter((c) => c.status === "running" && (Date.parse(c.legal_due_utc) - Date.parse(asOf)) < 7 * 86400000);
  if (!held.length && !soon.length) return null;
  return h("div", { class: "strip", id: "everyone", role: "region", "aria-label": "Everyone should know" },
    h("h2", {}, "Everyone should know"),
    held.map(({ a, c }) => h("div", { class: `strip-item ${legalHold(c) ? "hold" : "medium"}` },
      legalHold(c) ? tag("Legal hold", "hold") : tag("Disposal restricted", "medium"),
      h("span", {}, h("a", { href: link(`/asset/${a.id}`) }, a.display_name || a.key), `: ${c.reasons.map((r) => r.text).join(" ")} `,
        c.reasons.filter((r) => r.reference).map((r) => h("span", { class: "mono small" }, `${r.reference} `)),
        "Nothing of it may be handed off for disposal. Taking it out of service is not affected."))),
    soon.map((c) => {
      const [left, tone] = until(c.legal_due_utc, asOf);
      return h("div", { class: `strip-item ${tone || "medium"}` }, tag("Legal due", tone === "high" ? "high" : "medium"),
        h("span", {}, h("a", { href: c.incident ? link(`/incident/${c.incident.id}`) : link("/deadlines") }, c.obligation.title),
          ` · ${localWords(c.legal_due_local)}${c.zone ? `, ${c.zone.replace(/_/g, " ")} time` : ""} · ${left} · ${c.owner && c.owner.name ? c.owner.name : "nobody named"}`));
    }));
}

// The first thing said: a sentence built from what is open now.
function headline(role, page, work, mine) {
  const s = page.summary;
  if (role === "auditor") {
    const x = work.exams[0];
    return x && x.gaps && x.gaps.sampled ? `Read-only. ${x.e.ref}: ${x.gaps.supported} of ${x.gaps.sampled} sampled decisions have their support on record.` : "Read-only. No review has a frozen sample yet.";
  }
  if (role === "legal") {
    const holds = (work.matters || []).flatMap((m) => m.holds).filter((x) => x.state === "in_force");
    const running = (work.clocks || []).filter((c) => c.status === "running");
    return `${count(holds.length, "hold")} in force. ${count(running.length, "date")} running${running.length ? `: the next is ${localWords(running.slice().sort((a, b) => a.legal_due_utc.localeCompare(b.legal_due_utc))[0].legal_due_local)}` : ""}.`;
  }
  if (role === "compliance") {
    const next = (work.clocks || []).filter((c) => c.status === "running").sort((a, b) => a.legal_due_utc.localeCompare(b.legal_due_utc))[0];
    if (next) return `${next.obligation.title} is due ${localWords(next.legal_due_local)}, ${until(next.legal_due_utc, work.asOf)[0]}. ${next.owner && next.owner.name ? `${next.owner.name} is named for it.` : "Nobody is named for it."}`;
    return mine ? `${count(mine, "thing")} ${mine === 1 ? "is" : "are"} waiting on you.` : "Nothing is waiting on you from what this workspace holds.";
  }
  if (role === "security") {
    const open = page.quarantines;
    return open.length ? `${count(open.length, "out-of-service case")} ${open.length === 1 ? "is" : "are"} open. ${open[0].title.replace(/^DG-\d+ · /, "")}.` : "No out-of-service case is open.";
  }
  if (role === "reviewer") return mine ? `${count(mine, "item")} ${mine === 1 ? "is" : "are"} waiting on you.` : "Nothing is waiting on your decision.";
  // A role that reads or answers, and runs nothing: what waits on it, and never an invitation to import.
  if (role !== "technician") return mine ? `${count(mine, "thing")} ${mine === 1 ? "is" : "are"} waiting on you.` : "Nothing is waiting on you from what this workspace holds.";
  if (s.last_import_at === null && !page.needs_decision.length) return "Nothing is here yet. Add a list to see what you have.";
  const top = page.needs_decision[0];
  return page.needs_decision.length ? `${count(page.needs_decision.length, "thing")} ${page.needs_decision.length === 1 ? "needs" : "need"} a decision. First: ${top.title}.`
    : "Nothing needs a decision from what the connected sources show.";
}

// Shown once after lists are added: what was found, counted from what, and what was left out.
function foundPanel(found, page, space, products, agents) {
  const s = page.summary;
  const tools = products.filter((p) => p.ai_capable);
  const owned = agents.filter((a) => answerable(a).answering).length;
  const out = found.results.filter((r) => !r.ok);
  const partial = found.results.filter((r) => r.ok && r.kept !== null && r.kept < r.inFile);
  const inv = page.context.sources.filter((src) => /device|application/i.test(src.label)).map((src) => src.label);
  return h("div", { class: "card", id: "found" },
    stepper(3),
    h("p", { class: "display", id: "found-headline" }, `${space.workspace.label} uses ${count(s.ai_tools, "AI tool")}${s.devices_managed ? ` on ${count(s.devices_managed, "computer")}` : ""} and runs ${count(agents.length, "automation")}. ${agents.length - owned} ${agents.length - owned === 1 ? "needs" : "need"} an owner.`),
    h("div", { class: "statline" },
      h("div", { class: "stat" }, h("span", { class: "stat-figure" }, String(s.ai_tools)), h("span", { class: "stat-says" }, s.ai_tools === 1 ? "AI tool found" : "AI tools found"),
        h("span", { class: "stat-from" }, inv.length ? `Counted from: ${inv.join(", ")}` : "No inventory list was imported, so none can be counted")),
      h("div", { class: `stat ${agents.length - owned ? "medium" : "ok"}` }, h("span", { class: "stat-figure" }, String(agents.length - owned)), h("span", { class: "stat-says" }, "with no accountable owner"),
        h("span", { class: "stat-from" }, `Of ${count(agents.length, "automation")} on your list`)),
      h("div", { class: `stat ${out.length || partial.length ? "medium" : "ok"}` }, h("span", { class: "stat-figure" }, String(out.length + partial.length)), h("span", { class: "stat-says" }, out.length + partial.length === 1 ? "thing not included" : "things not included"),
        h("span", { class: "stat-from" }, out.length || partial.length ? "Listed below, with what each names" : "Every list you added was imported in full"))),
    h("h3", {}, "What was imported"),
    h("ul", { class: "plain-list", id: "found-results" }, found.results.map((r) => h("li", {}, r.ok
      ? [tag("Imported", "ok"), ` ${r.list}: ${r.says || (r.replayed ? "already imported, nothing added." : `${count(r.stored, "new record")} stored.`)}`,
        !r.says && r.kept !== null && r.kept < r.inFile ? ` ${r.kept} of ${r.inFile} ${r.noun}s kept; the other ${r.inFile - r.kept} show as not assessed, never as clear.` : ""]
      : [tag("Not imported", "medium"), ` ${r.list}: ${r.why}`, r.names && r.names.length ? ` It names ${list(r.names)}. ${r.names.length === 1 ? "That is" : "Those are"} not counted here.` : ""]))),
    h("div", { class: "row" }, h("a", { class: "next quiet", id: "found-brief", href: link("/brief") }, "Open a one-page summary to print"),
      h("a", { class: "next quiet", href: link("/inventory/map") }, "See how it is connected")));
}

// AI tools as bars, and who answers for what: the two pictures a first look needs.
function firstPictures(page, products, agents) {
  const tools = products.filter((p) => p.ai_capable).sort((a, b) => b.installations.count - a.installations.count).slice(0, 8);
  const most = Math.max(1, page.summary.devices_managed || 0, ...tools.map((t) => t.installations.count));
  const byOwner = new Map();
  for (const a of agents) {
    const who = answerable(a).says;
    if (!byOwner.has(who)) byOwner.set(who, []);
    byOwner.get(who).push(a);
  }
  const owners = [...byOwner].sort((a, b) => (a[0] === "" ? -1 : b[0] === "" ? 1 : a[0].localeCompare(b[0])));
  return h("div", { class: "two", id: "first-pictures" },
    h("div", { class: "card" }, h("h3", {}, "AI tools found"),
      tools.length ? [h("div", { class: "graph-scroll plain" }, bars({ label: "AI tools found, by computers", rows: tools.map((t) => ({ label: t.name, value: t.installations.count, of: most,
        tone: t.approval.status === "approved" ? "ok" : "warn", note: `${count(t.installations.count, "computer")} · ${words(t.approval.status)}` })) })),
        h("p", { class: "muted small" }, `Bars are measured against ${page.summary.devices_managed ? `the ${page.summary.devices_managed} computers listed` : "the largest count"}. Installed is not the same as used. `,
          h("a", { href: link("/inventory/applications") }, "See all applications"))]
        : h("p", { class: "muted" }, "No AI tool is named by a connected source. That is not evidence that none is in use.")),
    h("div", { class: "card" }, h("h3", {}, "Who answers for what"),
      owners.length ? h("ul", { class: "plain-list" }, owners.map(([who, list]) => h("li", { class: "owner-line" },
        who ? h("strong", {}, who) : tag("Nobody named", "medium"), " ", list.map((a, i) => [i ? ", " : "", h("a", { href: link(`/asset/${a.id}`) }, a.display_name || a.key)]))))
        : h("p", { class: "muted" }, "No automation or agent is on your list yet."),
      h("p", { class: "muted small" }, h("a", { href: link("/inventory/map") }, "Open the connection map"), " to see what each can reach.")));
}

// One card for every kind of work. What it is, one line of detail, two chips at most, who it waits on, when it
// is due and how long it has been open, and the next step as its one action.
const QUEUE_KIND = { decide: "Decision", baseline: "First import", acceptance: "Waiting on acceptance", review: "Waiting on a review",
  requests: "Access request", quarantine: "Out of service", sources: "Source", destruction: "Disposal", retirement: "Retirement",
  due: "Review due", role: "Notice", evidence: "Evidence", more: "To do" };
// What a card handed over by another part of the product is called. A kind not listed here is shown in plain words.
const HANDED_KIND = { access_request: "Access request", access_draft: "Access request", release_plan: "Out of service", draft_case: "Out of service",
  overdue_review: "Out of service", case_changed: "Out of service", evidence: "Evidence", retest: "Retest", setup: "Setting up", ownership: "Ownership",
  exit_plan_item: "Exit plan", owner_missing: "Owner missing" };
// Each kind's first card keeps the anchor its section had when Today was a stack of sections.
const QUEUE_ANCHOR = { acceptance: "awaiting", review: "reviewing", requests: "request-notes", quarantine: "quarantine-cases", sources: "source-tasks-today",
  destruction: "destruction-cases", retirement: "retirement-cases", due: "reviews-due", work: "role-work", named: "named-work" };
// Whose move each kind is, when nobody is named on the item itself.
const QUEUE_ROLE = { decide: "technician", baseline: "technician", review: "reviewer", sources: "technician", destruction: "technician",
  retirement: "technician", due: "technician", evidence: "technician" };
const CONSEQUENCE_RANK = { high: 0, medium: 1, low: 2 };

function openFor(since, asOf) {
  const days = Math.floor((Date.parse(asOf) - Date.parse(since)) / 86400000);
  if (!since || Number.isNaN(days) || days < 0) return null;
  return days === 0 ? "Opened today" : `Open for ${count(days, "day")}`;
}

// Legal due time first, then anything a hold touches, then consequence, then the nearer due date, then age.
function queueOrder(a, b) {
  const legal = (x) => (x.legal && x.due ? 0 : 1);
  const stamp = (value) => (value && !Number.isNaN(Date.parse(value)) ? Date.parse(value) : Number.MAX_SAFE_INTEGER);
  return (a.done - b.done) || legal(a) - legal(b) || (legal(a) === 0 ? stamp(a.due) - stamp(b.due) : 0)
    || (a.held ? 0 : 1) - (b.held ? 0 : 1)
    || (CONSEQUENCE_RANK[a.consequence] ?? 1) - (CONSEQUENCE_RANK[b.consequence] ?? 1)
    || stamp(a.due) - stamp(b.due) || stamp(a.since) - stamp(b.since);
}

function queueCard(item, asOf, firstOfKey) {
  const tone = item.tone || (item.held ? "hold" : item.consequence === "high" ? "high" : item.consequence === "low" ? "" : "medium");
  const due = item.dueSays ? item.dueSays : item.due ? (item.legal ? `Legal due ${/T/.test(item.due) ? when(item.due) : item.due}${until(item.due, asOf)[0] ? `, ${until(item.due, asOf)[0]}` : ""}` : `Due ${/T/.test(item.due) ? when(item.due) : item.due}`) : "No date set";
  const age = openFor(item.since, asOf);
  const who = item.mine ? [tag("Waiting on you", "yours")]
    : item.who && item.who.says ? [h("span", {}, `Waiting on: ${item.who.says}`)]
      : [tag("Nobody named", "medium")];
  return h("li", { class: `today-group q-card ${tone}`, "data-key": item.key, "data-mine": String(Boolean(item.mine)) },
    h("div", { class: "q-body" },
      h("div", { class: "q-kind", id: firstOfKey ? QUEUE_ANCHOR[item.key] || null : null }, item.kind),
      h("div", { class: "q-title" }, item.href ? h("a", { href: item.href }, item.title) : item.title),
      item.detail ? h("p", { class: "q-detail" }, item.detail) : null,
      (item.chips || []).length ? h("div", { class: "row q-chips" }, item.chips.slice(0, 2)) : null,
      h("div", { class: "q-who" }, who, h("span", { class: "q-due" }, due), age ? h("span", { class: "q-age" }, age) : null),
      item.step ? h("p", { class: "q-step" }, h("strong", {}, "Next: "), item.step) : null,
      item.extra || null),
    item.href ? h("a", { class: `next ${item.mine ? "" : "quiet "}q-next`, href: item.href }, item.action || "Open") : null);
}

// Since you last looked, and the weekly check: tied to the person, kept on the server for a member of a workspace.
function sinceCard(desk) {
  if (!desk) return null;
  const entries = desk.since.entries.slice(0, 6);
  return h("div", { class: "card", id: "since-looked" },
    h("h3", {}, desk.looked ? `Since you last looked, ${when(desk.looked.at)}` : "Since you last looked"),
    desk.can_mark
      ? [h("p", {}, entries.length ? `${count(desk.since.total, "entry", "entries")} by other people: ${list(entries.map((x) => `${x.count} ${x.says}`))}.` : "Nobody else has recorded anything.",
        h("span", { class: "muted small" }, ` ${desk.since.says}`)),
      h("p", { class: "muted small", id: "weekly-check" }, desk.weekly_check ? recordedLine(desk.weekly_check, "Weekly check marked done") : "No weekly check has been marked done by you in this workspace.", ` ${desk.week.says}`),
      h("div", { class: "row" }, recorder("mark-looked", "Mark as looked at", false, () => ({ mark: "looked" }), "/v1/me/marks"),
        recorder("mark-weekly", "Weekly check done", false, () => ({ mark: "weekly_check" }), "/v1/me/marks")),
      h("p", { class: "muted small" }, "This will record: that you looked, with your name and the time. A weekly check also keeps this period's figures for the trend. Recorded here only.")]
      : [h("p", { class: "muted" }, desk.week.says), h("p", { class: "muted small" }, "A sample is read-only, so it keeps no mark of who looked. In a workspace of your own this card says what other people recorded since you last looked, and you can mark a weekly check as done.")],
    h("p", { class: "small" }, h("a", { href: link("/trend") }, "Compare with earlier periods")));
}

// The three figures a reader asks for first: what is not covered, what waits for a decision, and the next legal
// date as this role may see it. Counted by the server, on Today and on the brief alike.
function tiles(page, id) {
  if (!page || !page.tiles || !page.tiles.length) return null;
  return h("div", { class: "statline tiles", id }, page.tiles.map((t) => h("div", { class: `stat tile ${t.tone === "plain" ? "" : t.tone}`, "data-key": t.key },
    h("span", { class: "stat-figure" }, t.key === "next_legal_date" && t.zone ? localWords(t.figure) : t.figure, t.of ? h("span", { class: "stat-of" }, ` of ${t.of}`) : null),
    h("span", { class: "stat-says" }, t.label, t.key === "next_legal_date" && t.zone ? ` · ${t.zone.replace(/_/g, " ")} time · ${t.hours_left < 0 ? `overdue by ${-t.hours_left} h` : t.hours_left < 72 ? `in ${t.hours_left} h` : `in ${Math.floor(t.hours_left / 24)} days`}` : ""),
    h("span", { class: "stat-from" }, t.from))));
}

// Said once to each person in each role they hold: who they are here and what they can do. "Got it" is kept on the
// server for a member of a workspace; a sample keeps it while the page stays open. "Viewing as" shows it again.
function helloCard(role, space, desk, mine) {
  const [helloTitle, helloLines] = HELLO[role] || HELLO.viewer;
  const greetKey = `${state.principal}|${space.workspace.id}|${role}`;
  const greeted = !state.hello && (state.greeted[greetKey] || Boolean(desk && desk.greeted.includes(role)));
  state.hello = false;
  if (greeted) return null;
  const got = h("button", { type: "button", id: "hello-got-it" }, "Got it");
  got.addEventListener("click", () => {
    state.greeted[greetKey] = true;
    got.closest(".hello").remove();
    if (desk && desk.can_mark) send("/v1/me/marks", { mark: "greeted" }).catch(() => null);
  });
  return h("div", { class: "hello no-print", id: "hello" },
    h("div", {}, h("strong", {}, helloTitle), " ", tag(ROLE_NAME[role] || cap(words(role)), "yours"),
      h("ul", {}, helloLines.map((line) => h("li", {}, line)),
        space.workspace.synthetic ? h("li", {}, "This is a read-only sample, so nothing can be recorded in it.") : null,
        mine === null ? null : h("li", {}, role === "auditor" ? `${count(mine, "notice")} routed to audit to read.`
          : mine ? `${count(mine, "thing")} ${mine === 1 ? "is" : "are"} waiting on you now.` : "Nothing is waiting on you now."))),
    got);
}

async function viewToday() {
  const [page, space, waiting, desk, folks] = await Promise.all([get("/v1/findings"), workspace(), get("/v1/me/attention"),
    get("/v1/me/desk").catch(() => null), people()]);
  const s = page.summary;
  const base = page.baseline_review;
  const empty = !page.needs_decision.length && !base && s.last_import_at === null;
  const role = state.lens || "technician";
  const technician = role === "technician";
  const [work, products, agents] = await Promise.all([roleWork(role, space),
    technician ? get("/v1/products").then((x) => x.products).catch(() => []) : [],
    technician ? get("/v1/agents", { limit: 200 }).then((x) => x.agents).catch(() => []) : []]);
  const held = await restrictions(technician ? agents : null);
  const strip = await everyoneStrip(work.clocks, work.asOf, held);
  const heldAssets = new Set(held.filter(({ c }) => legalHold(c)).map(({ a }) => a.id));
  const found = state.found && state.found.space === space.workspace.id ? state.found : null;
  state.found = null;
  const asOf = space.as_of;

  // Who a kind of work waits on: the people who hold that role here, by name where one was given.
  const holders = (wanted) => folks.list.filter((p) => p.role === wanted);
  const roleWho = (wanted) => {
    const found_ = holders(wanted);
    if (!found_.length) return null;
    return { key: found_[0].key, says: found_.length === 1 ? found_[0].says : `${found_[0].says} and ${count(found_.length - 1, "other")}` };
  };
  const waitsOn = (wanted) => roleWho(wanted) || { key: null, says: `the ${ROLE_WORDS[wanted] || wanted} role, which nobody holds here` };
  const mineKeys = new Set(MINE[role] || MINE.viewer);
  const items = [];
  const add = (key, item) => items.push({ key, kind: QUEUE_KIND[key] || item.kind, done: 0, ...item,
    mine: item.mine === undefined ? mineKeys.has(key) : item.mine,
    who: item.who === undefined ? waitsOn(QUEUE_ROLE[key] || "technician") : item.who });
  const action = (f) => f.next_actions.find((a) => fromConsole(a.console));
  const me = folks.get(state.principal);
  const finding = (key, f, extra = {}) => {
    const next = action(f);
    // Who decides and by when, where a member set either: a person somebody chose is named on the card, and the
    // date says whether a member set it or a source gave it. Otherwise the card waits on the role that decides.
    const chosen = f.decider && f.decider.named && f.decider.role === null ? f.decider : null;
    const planned = chosen ? { who: { key: null, says: chosen.says }, mine: Boolean(me && me.name && me.name === chosen.says) } : {};
    const dueSays = f.due && f.due_says && f.due_says !== "No date set"
      ? `${f.due_says}${f.due_basis === "evidence" ? " (the date comes from a source)" : f.due_basis === "set" ? " (a member set the date)" : ""}` : null;
    const rests = f.unknowns.length || f.evidence.length ? h("details", { class: "q-more" }, h("summary", {}, `What this rests on (${count(f.supporting_records, "supporting record")})`),
      f.unknowns.length ? h("ul", { class: "unknowns" }, f.unknowns.map((u) => h("li", {}, u))) : null, evidence(f.evidence)) : null;
    const plan = space.operations.includes("decision_plan") && ID.test(f.id) ? extRecord.planForm(f) : null;
    add(key, { title: f.title, detail: f.detail, consequence: f.consequence, due: f.due, dueSays, since: f.first_seen, step: f.next_step,
      held: f.subject.type === "asset" && heldAssets.has(f.subject.id),
      // A card that leads to a system's record says which task it led there for, so that the record puts it first.
      href: !next ? null : /^\/asset\//.test(CONSOLE_PATH.exec(next.console)[1]) && ID.test(f.id) ? link(CONSOLE_PATH.exec(next.console)[1], { task: f.id }) : fromConsole(next.console),
      action: next ? f.action || next.label : null,                // the next step, not where the button leads
      chips: [tag(`${cap(f.consequence)} consequence`, f.consequence === "low" ? "" : f.consequence),
        f.status === "cannot_recheck" ? tag("Cannot recheck: source out of date", "medium")
          : f.status === "awaiting_acceptance" ? tag("Owner proposed, not yet accepted", "medium")
            : f.status === "awaiting_removal" ? tag("Removal asked for, not yet shown by a source", "medium")
              : f.status === "referred" ? tag("Referred for review, not yet decided", "medium")
                : tag(CONFIDENCE[f.confidence] || words(f.confidence), "plain")],
      extra: [f.consequence_says ? h("p", { class: "muted small q-why" }, f.consequence_says) : null, rests, plan],
      ...extra, ...planned });
  };
  for (const f of page.needs_decision) finding("decide", f);
  if (base) {
    add("baseline", { title: base.title, detail: "These were already here at the first import, so they are not reported as changes. Unreviewed does not mean prohibited.",
      consequence: "low", step: base.next_step, extra: h("details", { class: "q-more" }, h("summary", {}, `Show all ${base.findings.length}`), h("ul", { class: "queue plain" }, base.findings.map(findingItem))) });
  }
  for (const f of page.awaiting_acceptance) finding("acceptance", f, { who: { key: null, says: "the proposed owner, whose answer is recorded on the system's record" }, mine: mineKeys.has("acceptance") });
  for (const f of page.awaiting_review) finding("review", f);
  // What other parts of the product hand to the queue. Read first: where one of them names the reader's own next
  // step on a case or a request, that card stands for it, and the general note about the same screen is not
  // drawn a second time.
  const handed = (await kit.collect("queue", { space, role, asOf })).filter((item) => item && item.title);
  const handedTo = new Set(handed.filter((item) => item.mine && item.href).map((item) => item.href));
  const note = (key, n, map, label, whoRole) => {
    if (handedTo.has(fromConsole(n.console))) return;
    const [words_, kind] = pair(map, n.state);
    add(key, { title: n.title, detail: n.detail, step: n.next_step, consequence: kind === "high" ? "high" : kind === "ok" ? "low" : "medium",
      held: Boolean(n.asset && heldAssets.has(n.asset.id)), href: fromConsole(n.console), action: label, chips: [tag(words_, kind)], who: waitsOn(whoRole),
      mine: n.state === "in_review" ? role === "reviewer" : mineKeys.has(key) });
  };
  for (const n of page.access_requests) note("requests", n, REQUEST_NOTE, "Open the request", n.state === "in_review" ? "reviewer" : "technician");
  for (const n of page.quarantines) note("quarantine", n, CASE_NOTE, "Open the case", holders("security").length ? "security" : "technician");
  for (const t of page.source_tasks || []) add("sources", { title: t.title, step: t.next_step, since: t.since, consequence: "medium", href: link("/sources"), action: "Open sources",
    chips: [tag("A read did not finish", "medium")], detail: "What it read before is kept with its own date, and nothing is treated as gone." });
  for (const n of page.destructions) note("destruction", n, DESTROY_DECISION, "Open the case", "technician");
  for (const n of page.retirements) note("retirement", n, RETIRE_NOTE, "Open the case", "technician");
  for (const d of page.reviews_due) add("due", { title: `${d.asset.name || "A system"}: its review date has passed`, due: d.next_review, since: d.next_review, consequence: "medium",
    detail: `That date was recorded on ${day(d.recorded_at)} by ${d.recorded_by}. Nothing is changed, paused or released when a date passes.`,
    step: "Ask the accountable owner whether it is still needed, then record a keep decision with a new date or plan its retirement.",
    href: fromConsole(d.console), action: "Open the record", held: Boolean(d.asset.id && heldAssets.has(d.asset.id)) });
  for (const item of waiting.items) {
    add("role", { title: item.text, kind: `Notice · ${item.kind_words || NOTICE[item.event] || cap(words(item.event))}`, due: item.deadline, legal: Boolean(item.deadline) && /clock|deadline/.test(item.event),
      consequence: item.priority === "normal" ? "medium" : "high", tone: item.acknowledged ? "" : item.priority === "normal" ? "medium" : "high", done: item.acknowledged ? 1 : 0,
      mine: true, who: null, href: toScreen(item.destination), action: "Open",
      // A routine notice carries no priority tag, and a notice is "seen", which is all that marking it does.
      chips: [item.priority === "normal" ? null : h("span", { class: `tag ${pair(PRIORITY, item.priority)[1]} attention-priority` }, item.priority_words || pair(PRIORITY, item.priority)[0]),
        h("span", { class: `tag ${item.acknowledged ? "ok" : "medium"} attention-state` }, item.state_words ? `${item.state_words}${item.seen_at ? `, ${when(item.seen_at)}` : ""}` : item.acknowledged ? "Seen" : "Not yet marked as seen"),
        item.channel_state ? h("span", { class: "muted small" }, cap(item.channel_state)) : null],
      extra: item.can_acknowledge && !item.acknowledged ? h("div", { class: "row" }, recorder(`ack-${item.id}`, "Mark as seen", false, () => ({}), `/v1/me/attention/${item.id}/acknowledge`)) : null });
  }
  for (const item of work.items) {
    const yours = item.yours || !item.who;
    add(yours ? "work" : "named", { kind: item.kind, title: item.title, detail: item.detail, tone: item.tone === "plain" ? "" : item.tone, legal: item.kind === "Deadline",
      due: item.kind === "Deadline" ? item.sort : null, dueSays: item.due || null, held: item.kind === "Hold", consequence: item.tone === "high" ? "high" : "medium",
      mine: Boolean(item.yours) || (!item.who && mineKeys.has("work")), who: item.who ? { key: null, says: item.who } : null, href: item.href, action: item.open });
  }
  for (const w of page.waiting_for_evidence) add("evidence", { title: w.boundary, detail: w.detail, step: w.next_step, since: w.last_success_at, consequence: "medium",
    who: { key: null, says: w.owner }, href: link("/sources"), action: "See sources", chips: [tag(SOURCE[w.status] || words(w.status), "medium")] });
  for (const item of handed) add("more", { ...item, kind: HANDED_KIND[item.kind] || cap(words(String(item.kind || "To do"))), mine: Boolean(item.mine), who: item.who || null });
  items.sort(queueOrder);

  const seenKeys = new Set();
  const cards = items.map((item) => { const first = !seenKeys.has(item.key); seenKeys.add(item.key); return { item, el: queueCard(item, asOf, first) }; });
  // Said in words where a list is empty, so that an empty list is never read as "no work".
  const noteLine = (key, mine, text, extra) => ({ item: { key, mine }, note: true, el: h("li", { class: "today-group q-note", "data-key": key, "data-mine": String(mine) }, h("p", { class: "empty" }, text), extra || null) });
  const notes = [];
  if (!page.needs_decision.length) {
    notes.push(noteLine("decide", mineKeys.has("decide"), empty
      ? (space.imports.allowed ? "Nothing has been imported into this workspace yet, so there is nothing to decide. Import a file to start."
        : "Nothing has been received for this sample workspace, so there is nothing to decide. It is read-only; the other sample workspace shows this page with evidence.")
      : "Nothing needs a decision from current evidence. That is a statement about connected sources only.",
    empty && space.imports.allowed ? h("p", {}, h("a", { class: "next big", id: "add-first", href: link("/add") }, "Add your lists")) : null));
  }
  if (!waiting.items.length) notes.push(noteLine("role", true, work.items.length ? `No notice has been routed to your role. ${count(work.items.length, "open item")} found in the records ${work.items.length === 1 ? "is" : "are"} in this queue.` : "No notice has been routed to your role."));
  if (!page.waiting_for_evidence.length) notes.push(noteLine("evidence", mineKeys.has("evidence"), page.context.sources.length ? "Every connected source is current." : "No source is connected yet, so there is nothing to wait for."));
  const all = [...cards, ...notes];
  const mine = cards.filter((c) => c.item.mine && !c.item.done).length;
  const others = cards.filter((c) => !c.item.mine).length;
  const nothingMine = h("p", { class: "empty", id: "nothing-mine" }, role === "auditor" ? "Audit reads. Nothing is assigned to it. The other tab shows what the people who run this workspace have open."
    : "Nothing is waiting on you from what this workspace holds. The other tab shows what is waiting on other people.");
  const tabs = [["mine", `${role === "auditor" ? "For you to read" : "Waiting on you"} (${mine})`], ["others", `Waiting on others (${others})`], ["all", `Everything (${cards.length})`]].map(([key, label]) => {
    const button = h("button", { type: "button", class: "seg", id: `queue-${key}` }, label);
    button.addEventListener("click", () => { state.queue = key; show(); });
    return [key, button];
  });
  const show = () => {
    const which = state.queue;
    for (const c of all) c.el.hidden = !(which === "all" || (which === "mine") === Boolean(c.item.mine));
    nothingMine.hidden = !(which === "mine" && !cards.some((c) => c.item.mine));
    for (const [key, button] of tabs) button.setAttribute("aria-pressed", String(key === which));
  };
  show();

  const hello = helloCard(role, space, desk, mine);
  const audit = role === "auditor" ? h("div", { class: "card", id: "can-cannot" }, h("div", { class: "can-cannot" },
    h("div", {}, h("h3", {}, "You can"), h("ul", {}, h("li", {}, "Read every review, sample, decision trace and the evidence behind it"), h("li", {}, space.principal.permissions.includes("audit.sample") ? "Freeze a sample of your own. Every sample is kept beside the others, and a review's result changes only when a compliance officer marks another sample as the one relied on. A working sample is private to you." : "Read frozen samples"),
      space.principal.permissions.includes("audit.retest") ? h("li", {}, "Record the retest of a closed exception case you had no part in") : null,
      h("li", {}, "Read the dates that are running and the incidents behind them"), h("li", {}, "Read the workspace log: who asked for what, and what was refused"))),
    h("div", {}, h("h3", {}, "You cannot"), h("ul", {}, h("li", {}, "Edit, decide, import or assign anything"), h("li", {}, "See matter titles: those are counsel's"))))) : null;
  const sources = page.context.sources;
  const fresh = sources.filter((src) => src.status === "fresh").length;

  return h("div", {},
    hello,
    found ? foundPanel(found, page, space, products, agents) : null,
    head("Today", `${page.context.workspace.label}. Last import: ${when(s.last_import_at)}.`),
    h("p", { class: "display", id: "today-headline" }, headline(role, page, work, mine)),
    tiles(desk, "today-tiles"),
    strip,
    audit,
    (role === "compliance" || role === "legal") && work.clocks ? [h("h2", {}, "Dates that are running"), dueStrip(work.clocks, work.asOf, "today-dates"),
      h("p", { class: "muted small" }, `Counted from ${when(work.asOf)}. An example interpretation of each rule, not legal advice.`)] : null,
    work.exams.length ? [h("h2", {}, "Reviews"), work.exams.map(({ e, gaps }) => h("div", { class: "card", id: `review-${e.id}` },
      h("h3", {}, h("a", { href: link(`/exam/${e.id}`) }, `${e.ref} · ${e.title}`)),
      gaps && gaps.sampled ? [h("div", { class: "graph-scroll plain" }, bars({ label: `${e.ref}: sampled decisions and their support`, rows: [
        { label: "Sampled decisions", value: gaps.sampled, of: gaps.sampled, note: `${gaps.sampled} · ${cap(e.method)}, ${gaps.snapshot}` },
        { label: "Support on record", value: gaps.supported, of: gaps.sampled, tone: "ok", note: `${gaps.supported} of ${gaps.sampled}` },
        { label: "Support incomplete", value: gaps.incomplete, of: gaps.sampled, tone: gaps.incomplete ? "warn" : "ok", note: `${gaps.incomplete} of ${gaps.sampled}` }] })),
        h("p", { class: "muted small" }, `Scope: ${gaps.scope}. Counts only: no rate, score or conclusion is given.`)]
        : h("p", { class: "muted" }, "No sample is frozen for this review yet.")))] : null,
    h("div", { class: "row", id: "queue-switch" }, h("h2", {}, "Your queue"), h("div", { class: "segs", role: "group", "aria-label": "Which work to show" }, tabs.map(([, button]) => button))),
    h("p", { class: "muted small", id: "queue-order" }, "One list, in this order: a legal due time, then anything a hold touches, then consequence, then the nearer date, then the oldest."),
    nothingMine,
    h("ol", { class: "queue ranked", id: "queue" }, all.map((c) => c.el)),
    h("p", { class: "muted small", id: "attention-says" }, waiting.says),
    sinceCard(desk),
    technician && (products.length || agents.length) ? [h("h2", {}, "What is here"), firstPictures(page, products, agents)] : null,
    h("h2", {}, "What we can and cannot see"),
    h("div", { class: "card", id: "coverage-card" },
      h("dl", { class: "facts" },
        h("div", {}, h("dt", {}, "AI tools"), h("dd", { class: "num" }, s.ai_tools)),
        h("div", {}, h("dt", {}, "Automations"), h("dd", { class: "num" }, s.automations)),
        h("div", {}, h("dt", {}, "Agents"), h("dd", { class: "num" }, s.agents)),
        h("div", {}, h("dt", {}, "Running but not on your list"), h("dd", { class: "num" }, s.candidates)),
        h("div", {}, h("dt", {}, "Devices listed"), h("dd", { class: "num", id: "devices-listed" }, s.devices_managed === null ? "Not known" : s.devices_managed)),
        h("div", {}, h("dt", {}, "Sources out of date"), h("dd", { class: "num" }, s.sources_overdue))),
      h("p", { id: "coverage", class: s.devices_managed !== null && s.devices_reporting < s.devices_managed ? "warning" : "muted" },
        s.coverage_note || "No device-level source has listed a device, so nothing here says how many devices are covered."),
      sources.length ? h("div", { class: "graph-scroll plain" }, bars({ label: "What the connected sources cover", rows: [
        { label: "Sources up to date", value: fresh, of: sources.length, tone: fresh === sources.length ? "ok" : "warn", note: `${fresh} of ${sources.length} connected` },
        ...(s.devices_managed ? [{ label: "Computers that reported", value: s.devices_reporting, of: s.devices_managed, tone: s.devices_reporting === s.devices_managed ? "ok" : "warn", note: `${s.devices_reporting} of ${s.devices_managed} listed` }] : [])] })) : null,
      space.plan.limits.inventory_sources !== null && sources.some((src) => /device|application/i.test(src.label))
        ? h("p", { class: "muted small", id: "one-list" }, `The ${space.plan.edition} plan keeps ${count(space.plan.limits.inventory_sources, "computer list")}.`,
          sources.some((src) => /device/i.test(src.label)) ? ` This workspace's is: ${sources.filter((src) => /device/i.test(src.label)).map((src) => src.label).join(", ")}.` : " This workspace has none yet.",
          sources.some((src) => /application/i.test(src.label)) ? " An application summary with counts only is kept beside it and is not counted against that." : "") : null,
      h("p", { class: "muted small" }, "Personal and unmanaged devices are not covered by any source here. Their size is not known. ", h("a", { href: link("/sources") }, "See every source"))),

    h("h2", {}, "More"),
    h("div", { class: "row" },
      h("a", { class: "next quiet", href: link("/inventory/changes") }, "See what changed"),
      h("a", { class: "next quiet", href: link("/brief") }, "Open the one-page brief"),
      h("a", { class: "next quiet", href: link("/reports") }, "Export the inventory")),
    about(page.context));
}

// --- Inventory ---------------------------------------------------------------------------------

const TABS = [["everything", "Everything"], ["assets", "Automations and agents"], ["map", "Map"], ["applications", "Applications"], ["owners", "Owners"], ["contracts", "Exit plans"],
  ["aiuse", "AI use"], ["changes", "What changed"]];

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
  // The denominator for a review: retired and proposed systems stay in it, and deployments are counted beside it.
  return [h("p", { id: "population" }, h("strong", {}, "Population: "), page.population.statement),
    h("p", { class: "muted small" }, total, page.next_cursor ? " More exist than this page shows." : ""),
    table([
      { label: "Name", cell: (a) => h("a", { href: link(`/asset/${a.id}`) }, flaggedName(a.display_name || a.key || "A system with no name")) },
      { label: "Key", cell: (a) => h("span", { class: "mono" }, extSetup.keyWords(a.key || "")) },
      { label: "Type", cell: (a) => words(a.asset_type) },
      { label: "On your list", cell: (a) => (a.lifecycle === "registered" ? (a.declared_lifecycle === "active" ? "On your list" : tag(ON_LIST[a.declared_lifecycle] || words(a.declared_lifecycle), "medium")) : tag("Found by a source, not on your list", "medium")) },
      { label: "Approval", cell: (a) => words(a.approval) },
      { label: "Owner", cell: (a) => { const o = answerable(a); return o.name ? [flaggedName(o.name), o.gone ? [" ", tag(o.gone === "has left" ? "Left" : "Not on the staff list", "medium")] : null] : tag("No owner", "medium"); } },
      { label: "Places it runs", num: true, cell: (a) => a.deployments.length },
      { label: "Open reviews", num: true, cell: (a) => a.open_reviews },
    ], page.agents, "No automation or agent is on your list or listed by a connected source.")];
}
// What a system on your list is recorded as, where that is not simply in use.
const ON_LIST = { proposed: "On your list, proposed", retiring: "On your list, being retired", retired: "On your list, recorded as retired", removed: "Taken off your list" };

async function applicationsTab() {
  const page = await get("/v1/products");
  const picked = new Set();
  // Somebody who may name an owner names one person for several applications at once.
  let assign = null;
  if (page.can_assign_owner) {
    const who = h("select", { id: "app-owner" }, options(page.people, "Choose a person"));
    const status = h("span", { class: "muted small", role: "status", id: "app-owner-status" });
    const go = h("button", { type: "button", id: "app-owner-go" }, "Name as owner of the ticked applications");
    go.addEventListener("click", async () => {
      if (!who.value || !picked.size) { status.textContent = "Tick at least one application and choose a person. Nothing was recorded."; return; }
      status.textContent = "Recording.";
      try { await send("/v1/products/owners", { products: [...picked], owner_id: who.value }); render(); } catch (error) { status.textContent = `Not recorded: ${error.message}`; }
    });
    assign = h("div", { class: "card", id: "app-owner-card" }, h("h3", {}, "Name an owner for applications"),
      h("p", { class: "muted small" }, page.people.length
        ? "Tick applications in the list, choose a person and record it. It is a name on a record: they are not asked and nothing is sent."
        : "Nobody on a staff list can be named yet. Add a staff list, or type a person in under Add information."),
      page.people.length ? h("div", { class: "row" }, field("app-owner", "Owner", who), go, status) : null);
  }
  return [h("p", { class: "muted small" }, "Installed is not the same as used. Counts from a summary are shown beside device records and never added to them."),
    table([
      ...(assign && page.people.length ? [{ label: "Pick", cell: (p) => {
        const box = h("input", { type: "checkbox", "aria-label": `Pick ${p.name}`, "data-pick": p.id });
        box.addEventListener("change", () => { if (box.checked) picked.add(p.id); else picked.delete(p.id); });
        return box;
      } }] : []),
      { label: "Application", cell: (p) => h("a", { href: link(`/product/${p.id}`) }, flaggedName(p.name)) },
      { label: "AI capable", cell: (p) => (p.ai_capable ? tag("AI capable") : p.match === "ambiguous" ? tag("Unclear match", "plain") : "") },
      { label: "Owner", cell: (p) => (p.owner && p.owner.name ? [flaggedName(p.owner.name), p.owner.state && p.owner.state !== "active" ? h("div", { class: "muted small" }, ROSTER[p.owner.state] || words(p.owner.state)) : null]
        : p.ai_capable ? tag("Nobody named", "medium") : h("span", { class: "muted" }, "Nobody named")) },
      { label: "Approval", cell: (p) => [words(p.approval.status), p.approval.teams.length ? ` (${p.approval.teams.join(", ")})` : ""] },
      { label: "Devices", num: true, cell: (p) => p.installations.count },
      { label: "Reported (count only)", num: true, cell: (p) => p.reported.reduce((sum, r) => sum + r.device_count, 0) || "" },
      { label: "Teams", cell: (p) => Object.entries(p.installations.teams).map(([team, n]) => `${team} ${n}`).join(", ") },
      { label: "Since the first import", cell: (p) => (p.new_since_baseline ? tag(`New ${day(p.appeared_at)}`, "medium") : "") },
    ], page.products, "No application inventory has been received."), assign];
}

async function ownersTab() {
  const page = await get("/v1/owners");
  const owners = [...page.owners].sort((a, b) => b.owned_assets - a.owned_assets || a.display_name.localeCompare(b.display_name));
  const named = owners.filter((p) => p.owned_assets > 0);
  const idle = owners.length - named.length;
  const all = h("input", { type: "checkbox", id: "show-everyone", checked: state.everyone === true });
  all.addEventListener("change", () => { state.everyone = all.checked; render(); });
  const shown = state.everyone || !named.length ? owners : named;
  return [h("p", { class: "muted small" }, "People are tied to systems by staff reference, or by name where the staff list has no staff numbers. Open a person to preview what their departure involves."),
    idle && named.length ? h("p", { class: "row", id: "people-shown" }, h("label", { for: "show-everyone" }, all, ` Also show the ${count(idle, "person", "people")} who ${idle === 1 ? "is" : "are"} named on nothing`)) : null,
    table([
      { label: "Name", cell: (p) => [h("a", { href: link(`/owners/${p.id}`) }, flaggedName(p.display_name)), p.name_shared ? [" ", tag("Shared name", "plain")] : null] },
      { label: "Staff ID", cell: (p) => h("span", { class: "mono" }, extSetup.keyWords(p.person_id)) },
      { label: "Team", cell: (p) => [p.team || "", p.worker_type === "contractor" ? [" ", tag("Contractor", "plain")] : null] },
      { label: "Status", cell: (p) => tag(ROSTER[p.roster_status] || words(p.roster_status), p.roster_status === "active" ? "plain" : "medium") },
      { label: "End date", cell: (p) => p.end_date || "" },
      { label: "Named on", num: true, cell: (p) => (p.owned_assets ? count(p.owned_assets, "system") : "") },
    ], shown, "No staff list has been received. Owners cannot be checked against one."),
    await extSetup.whoUses()];
}

const CHANGE = {
  product_appeared: "New application", access_added: "New access", access_removed: "Access removed", lifecycle_changed: "Systems list",
  owner_changed: "Owner", approval_changed: "Approval", runtime_missing: "No longer listed where it ran", activity_after_retirement: "Ran after retirement",
};

function subjectLink(subject) {
  const route = { asset: "asset", product: "product", person: "owners" }[subject.type];
  return route && ID.test(subject.id || "") ? h("a", { href: link(`/${route}/${subject.id}`) }, flaggedName(subject.name || subject.id)) : flaggedName(subject.name || "");
}

function comparison(c) {
  if (!c.comparable) {
    return h("div", { class: "warning" }, h("strong", {}, "Not comparable. "), "Nothing is concluded from these two imports.",
      h("ul", {}, c.reasons.map((r) => h("li", {}, r))));
  }
  const list = (title, items) => [h("h4", {}, `${title} (${items.length})`),
    items.length ? h("ul", {}, items.map((i) => h("li", {}, h("strong", {}, i.name), ` · ${i.kind} · ${i.detail}`))) : h("p", { class: "muted small" }, "None.")];
  return h("div", {},
    h("p", {}, h("strong", {}, c.source.label), ` · ${when(c.base.collected_at)} to ${when(c.target.collected_at)} · ${count(c.unchanged, "item")} unchanged`),
    list("Added", c.added), list("No longer listed", c.removed), list("Changed", c.changed),
    h("ul", { class: "unknowns" }, c.notes.map((n) => h("li", {}, n))));
}

function compareCard(sources) {
  const usable = sources.filter((s) => s.imports.length);
  if (!usable.length) return null;
  const select = h("select", { id: "compare-source" }, usable.map((s) => h("option", { value: s.source.scope_id }, `${s.source.label} · ${count(s.imports.length, "import")}`)));
  const output = h("div", { id: "compare-output", class: "stack", role: "status", "aria-live": "polite" });
  const button = h("button", { type: "button", id: "compare" }, "Compare imports");
  button.addEventListener("click", async () => {
    try {
      output.replaceChildren(comparison(await get("/v1/changes/compare", { source: select.value })));
    } catch (error) {
      output.replaceChildren(h("p", { class: "error" }, error.message));
    }
  });
  return h("div", { class: "card" },
    h("h3", {}, "Compare the two newest complete imports of a source"),
    h("p", { class: "muted" }, "Only complete imports that covered the same thing are compared. Something that is no longer listed is reported as that, not as removed."),
    h("div", { class: "row" }, h("label", { for: "compare-source" }, "Source"), select, button), output);
}

async function changesTab() {
  const [page, imports] = await Promise.all([get("/v1/changes"), get("/v1/imports")]);
  return [compareCard(imports.sources), h("h3", {}, "Since the first import"), h("p", { class: "muted small" }, "Measured against each source's first complete import. What was already there is not listed. Repeat sightings are collapsed."),
    page.says ? h("p", { class: "muted", id: "changes-says" }, page.says) : null,
    table([
      { label: "When", cell: (c) => when(c.at) },
      { label: "Change", cell: (c) => tag(CHANGE[c.type] || words(c.type), c.material ? "medium" : "plain") },
      { label: "Subject", cell: (c) => subjectLink(c.subject) },
      { label: "What", cell: (c) => [c.text, evidence(c.evidence)] },
      { label: "Certainty", cell: (c) => CERTAINTY[c.certainty] || words(c.certainty) },
    ], page.changes, "Nothing has changed since the first import.")];
}

const CONTRACT = { missing: ["Missing", "high"], incomplete: ["Incomplete", "medium"], complete: ["Complete", "ok"], needs_refresh: ["Needs a refresh", "medium"] };

// Every unattended asset in the register is listed, with or without a contract. Missing is a state, not an omission.
async function contractsTab() {
  const page = await get("/v1/contracts");
  const t = page.totals;
  return [h("p", { class: "muted small" }, "How each automation or agent would be turned off, agreed while it is still running. A contract describes a shutdown. Recording one stops nothing."),
    h("dl", { class: "facts" },
      h("div", {}, h("dt", {}, "On your systems list"), h("dd", { class: "num" }, t.assets)),
      ["complete", "incomplete", "needs_refresh", "missing"].map((k) => h("div", {}, h("dt", {}, CONTRACT[k][0]), h("dd", { class: "num" }, t[k])))),
    table([
      { label: "System", cell: (r) => (r.asset.id && ID.test(r.asset.id) ? h("a", { href: link(`/asset/${r.asset.id}`) }, r.asset.name || "Unnamed") : (r.asset.name || "Unnamed")) },
      { label: "Contract", cell: (r) => tag(...(CONTRACT[r.state] || [words(r.state), ""])) },
      { label: "Gaps", num: true, cell: (r) => r.gaps },
      { label: "Next review", cell: (r) => r.review_on || "Not set" },
    ], page.assets, "No automation or agent is on your systems list yet, so there is no exit plan to keep.")];
}

// Potential use, observed use and a documented agent are three different statements. None is a finding.
const SIGN_WORDS = { attributed_inference: "a call to a model was tied to it", tool_loop: "it used tools in a loop", ci_callsite: "its code calls a model",
  sdk: "it declares an AI library", mcp_config: "it is set up to use outside tools" };
async function aiUseTab() {
  const page = await get("/v1/ai-use");
  const rows = (items, emptyText) => table([
    { label: "System", cell: (r) => [h("a", { href: link(`/asset/${r.id}`) }, flaggedName(r.name)), r.key ? h("div", { class: "muted small mono" }, extSetup.keyWords(r.key)) : null, evidence(r.evidence)] },
    { label: "What a source saw", cell: (r) => [r.basis.map((b) => SIGN_WORDS[b] || words(b)).join(", "), r.current ? null : [" ", tag("Last known: source out of date", "medium")]] },
    { label: "Last seen", cell: (r) => when(r.last_observed) },
    { label: "Team that answers for it", cell: (r) => [flaggedName(r.accountable_team), r.owner ? h("div", { class: "muted small" }, flaggedName(r.owner)) : null] },
  ], items, emptyText);
  const part = (id, title, items, says, emptyText) => h("div", { class: "card", id },
    h("h3", {}, `${title} · ${items.length}`), h("p", { class: "muted" }, says), rows(items, emptyText));
  return [
    await extSetup.aiOrNot(),
    h("h3", {}, "By the strongest sign a source has seen"),
    h("p", { class: "muted" }, "Scripts, jobs and automations on your list, by the strongest sign a connected source has seen. No script, prompt or response is held here."),
    part("use-observed", "Seen calling a model", page.observed_use, page.says.observed_use, "No connected source has tied a model call to a system on your list."),
    part("use-potential", "Could call a model", page.potential_use, page.says.potential_use, "No system on your list declares an AI library or names a model."),
    page.agent_candidates.length ? part("use-candidates", "Looks like an agent, not documented as one", page.agent_candidates, page.says.agent_candidates, "") : null,
    part("use-agents", "Documented agents seen running", page.confirmed_agents, page.says.confirmed_agents, "No documented agent has been seen both calling a model and looping over tools."),
    h("div", { class: "card", id: "use-outside" }, h("h3", {}, `Outside coverage · ${page.outside_coverage.length}`),
      page.outside_coverage.length
        ? [h("ul", { class: "unknowns" }, page.outside_coverage.map((name) => h("li", {}, name))), h("p", { class: "muted" }, page.says.outside_coverage)]
        : h("p", { class: "muted" }, "No boundary is recorded as unconnected.")),
  ];
}

// The whole workspace as one picture: who answers for each asset, what it runs as and what it can reach.
// Anything two assets lean on is marked, because that is what breaks when one of them is switched off.
const REACH = { READS: "reads", QUERIES: "reads", WRITES: "writes to", SENDS_TO: "sends to", DELEGATES_TO: "hands work to", INVOKES: "uses", RUNS_AS: "runs as" };
async function mapTab() {
  const page = await get("/v1/agents", { limit: 200 });
  const shown = page.agents.slice(0, 40);
  const deps = await Promise.all(shown.map((a) => get(`/v1/agents/${a.id}/dependencies`).catch(() => null)));
  const people = new Map();
  const systems = [];
  const accounts = new Map();
  const things = new Map();
  const edges = [];
  const rows = [];
  let unread = 0;
  let drawn = 0;
  // The map can be narrowed to what a reader came to find: what leaves the company, what is shared, what nobody answers for.
  const only = MAP_ONLY.some(([key]) => key === state.mapFilter) ? state.mapFilter : "all";
  const narrow = h("select", { id: "map-filter" }, MAP_ONLY.map(([key, label]) => h("option", { value: key, selected: key === only }, label)));
  narrow.addEventListener("change", () => { state.mapFilter = narrow.value; render(); });
  shown.forEach((a, i) => {
    const name = a.display_name || a.key || "A system with no name";
    const answers = answerable(a);
    const who = answers.says;
    const out = deps[i] ? deps[i].deployments.flatMap((dep) => dep.dependencies).filter((e) => e.direction === "outbound") : [];
    const has = { all: true, nobody: !who, outside: out.some((e) => e.resource.kind === "external_party"),
      shared: out.some((e) => e.resource.ownership_mode === "shared" || (e.resource.consumers || []).length > 1) };
    if (!has[only]) return;
    drawn += 1;
    const pid = who ? `p:${who}` : "p:none";
    if (!people.has(pid)) people.set(pid, who ? { id: pid, kind: "person", label: who, sub: answers.gone ? "Named on the list" : "Business owner", n: 0 } : { id: pid, kind: "unknown", tone: "unknown", label: "Nobody named", sub: "No business owner", n: 0 });
    people.get(pid).n += 1;
    const sid = `s:${a.id}`;
    const retired = a.declared_lifecycle === "retired" || a.declared_lifecycle === "removed";
    systems.push({ id: sid, kind: "asset", tone: who ? (retired ? "quiet" : "plain") : "warn", label: name, href: link(`/asset/${a.id}`),
      sub: `${cap(words(a.asset_type))} · ${a.declared_lifecycle ? words(a.declared_lifecycle) : "not on the systems list"}` });
    edges.push({ from: pid, to: sid, tone: who ? "plain" : "unknown" });
    const d = deps[i];
    if (!d) { unread += 1; return; }
    const seen = new Set();
    for (const dep of d.deployments) for (const e of dep.dependencies) {
      if (e.direction !== "outbound") continue;
      const r = e.resource;
      const shared = r.ownership_mode === "shared" || (r.consumers || []).length > 1;
      const others = Math.max(0, (r.consumers || []).length - 1);
      const outside = r.kind === "external_party";
      const account = e.predicate === "RUNS_AS";
      const key = `${account ? "a" : "t"}:${r.id}`;
      const store = account ? accounts : things;
      if (!store.has(key)) store.set(key, { id: key, kind: account ? "account" : outside ? "outside" : "resource", tone: shared || outside ? "warn" : "plain", label: nm(r),
        sub: outside ? "Outside the company" : shared ? `Shared by ${count(others + 1, "system")}` : account ? "Used by this system only, as far as known" : cap(words(r.kind)) });
      if (seen.has(`${key}|${e.predicate}`)) continue;
      seen.add(`${key}|${e.predicate}`);
      edges.push({ from: sid, to: key, tone: shared || outside ? "warn" : "plain", inferred: e.attribution.status !== "established", label: REACH[e.predicate] || words(e.predicate) });
      rows.push({ asset: a, name, owner: who, verb: REACH[e.predicate] || words(e.predicate).toLowerCase(), what: nm(r), shared, others, outside, firm: e.attribution.status });
    }
    if (!seen.size) rows.push({ asset: a, name, owner: who, verb: "", what: "Nothing listed by a connected source", none: true });
  });
  // A resource is laid out beside what reaches it: accounts next to systems, everything else to the right.
  const order = (map) => [...map.values()].sort((x, y) => (x.tone === "warn" ? 0 : 1) - (y.tone === "warn" ? 0 : 1) || x.label.localeCompare(y.label));
  const owners = [...people.values()].sort((x, y) => (x.kind === "unknown" ? 0 : 1) - (y.kind === "unknown" ? 0 : 1) || x.label.localeCompare(y.label))
    .map((p) => ({ ...p, sub: `${p.sub} · ${count(p.n, "system")}` }));
  const columns = [
    { title: "Answerable", nodes: owners },
    { title: "Systems", nodes: systems, empty: "No system on your systems list" },
    ...(accounts.size ? [{ title: "Runs as", nodes: order(accounts) }] : []),
    { title: "Can reach", nodes: order(things), empty: "No access listed" },
  ];
  const sharedCount = [...accounts.values(), ...things.values()].filter((x) => /^Shared by/.test(x.sub)).length;
  const outsideCount = [...things.values()].filter((x) => x.kind === "outside").length;
  const nobody = people.has("p:none") ? people.get("p:none").n : 0;
  return [
    h("div", { class: "row", id: "map-narrow" }, field("map-filter", "Show", narrow),
      only === "all" ? null : h("span", { class: "muted small", id: "map-narrowed", role: "status" }, `${drawn} of ${count(shown.length, "system")} shown. The others are left off the picture, not out of the inventory.`)),
    h("div", { class: "statline", id: "map-facts" },
      stat(count(drawn, "system"), "drawn from the systems list and connected sources"),
      stat(String(nobody), nobody === 1 ? "has no business owner named" : "have no business owner named", nobody ? "medium" : "ok"),
      stat(String(sharedCount), sharedCount === 1 ? "account or resource is shared between systems" : "accounts or resources are shared between systems", sharedCount ? "medium" : "ok"),
      stat(String(outsideCount), outsideCount === 1 ? "destination is outside the company" : "destinations are outside the company", outsideCount ? "medium" : "ok")),
    diagram("estate-map", {
      title: "How everything here is connected",
      lede: "Read left to right: the person answerable, the system, the account it runs as and what it can reach. Orange marks what is shared or leaves the company. Point at anything to trace everything that leans on it.",
      picture: flow({ columns, edges, label: "Map of people, systems, accounts and what each system can reach. The table shows the same facts." }),
      key: [["person", "plain", "Person"], ["asset", "plain", "System"], ["account", "plain", "Account it runs as"], ["resource", "plain", "Something it can reach"],
        ["resource", "warn", "Shared between systems"], ["outside", "warn", "Outside the company"], ["unknown", "unknown", "Not known"]],
      facts: table([
        { label: "System", cell: (r) => h("a", { href: link(`/asset/${r.asset.id}`) }, r.name) },
        { label: "Answerable", cell: (r) => r.owner || tag("Nobody named", "medium") },
        { label: "It", cell: (r) => r.verb },
        { label: "What", cell: (r) => (r.none ? h("span", { class: "muted" }, r.what) : r.what) },
        { label: "Shared or outside", cell: (r) => (r.none ? "" : r.outside ? tag("Outside the company", "medium") : r.shared ? tag(`Shared with ${count(r.others, "other")}`, "medium") : "Not known to be shared") },
        { label: "How firmly known", cell: (r) => (r.none ? "" : cap(words(r.firm))) },
      ], rows, "No system is in view."),
    }),
    page.agents.length > shown.length ? h("p", { class: "muted small" }, `The map draws the first ${shown.length} of ${page.agents.length} systems. The Systems tab lists all of them.`) : null,
    unread ? h("p", { class: "warning small" }, `What ${count(unread, "system")} can reach could not be read just now, so the map shows less than is on record for ${unread === 1 ? "it" : "them"}.`) : null,
    h("p", { class: "muted small" }, "The map shows what connected sources list. Something missing from it has not been shown to be absent."),
  ];
}
const MAP_ONLY = [["all", "Everything"], ["outside", "Can send outside the company"], ["shared", "Shares an account or a resource"], ["nobody", "Nobody named as owner"]];
const stat = (figure, says, kind) => h("div", { class: `stat${kind ? ` ${kind}` : ""}` }, h("span", { class: "stat-figure" }, figure), h("span", { class: "stat-says" }, says));

async function viewInventory(tab) {
  const current = TABS.some(([key]) => key === tab) ? tab : "everything";
  const tabs = { everything: extSetup.everythingTab, assets: assetsTab, map: mapTab, applications: applicationsTab, owners: ownersTab, contracts: contractsTab, aiuse: aiUseTab, changes: changesTab };
  const body = h("div", {}, tabs[current] ? await tabs[current]() : null);
  return h("div", {},
    head("Inventory", "What is here, who answers for it and what it can do."),
    h("div", { class: "tabs", role: "navigation", "aria-label": "Inventory views" },
      TABS.map(([key, label]) => h("a", { href: link(`/inventory/${key}`), "aria-current": key === current ? "page" : null }, label))),
    h("div", { class: "toolbar" }, filterBox(body), current === "everything" ? inventoryDownload() : null),
    body);
}

// What an inventory download holds, said once it is made: how many rows, of what, and as of when. The count is
// taken from the file itself, and the breakdown is given only when it agrees with it.
function downloadedSays(text, says) {
  const rows = Math.max(0, text.trim().split("\n").length - 1);
  return says && says.rows === rows
    ? `Downloaded ${count(rows, "row")} as of ${when(says.as_of)}: ${count(says.systems, "system")} and ${count(says.applications, "application")}. A row is one system or one application.`
    : `Downloaded ${count(rows, "row")}.`;
}

// The inventory as a file, with what its rows are and as of when said once it is made.
function inventoryDownload(id = "inventory-download") {
  const status = h("span", { class: "muted small", role: "status", id: `${id}-status` });
  const button = h("button", { type: "button", id, class: "quiet-button" }, "Download inventory (CSV)");
  button.addEventListener("click", async () => {
    status.textContent = "Preparing the file.";
    try {
      const [text, says] = await Promise.all([call("/v1/reports/inventory.csv", { text: true }), extSetup.downloadSays()]);
      download(text, "text/csv", "deputyguard-inventory.csv");
      status.textContent = downloadedSays(text, says);
    } catch (error) {
      status.textContent = `Not downloaded: ${error.message}`;
    }
  });
  return [button, status];
}

// --- agent passport ----------------------------------------------------------------------------

function canPhrase(c) {
  const name = nm(c.resource);
  if (c.action === "send" && c.external) return `Send outside the company (${name})`;
  const known = { read: `Read ${name}`, write: `Write to ${name}`, delete: `Delete from ${name}`, query: `Query ${name}`,
    send: `Send to ${name}`, sign_in: `Sign in to ${name}`, delegate: `Use ${name}`, invoke: `Call ${name}` };
  return known[c.action] || `${cap(words(c.action))} ${name}`;
}

const OBLIGATION = { execution: "What starts it", runtime: "The place it runs", access: "Access", credential: "Credential", data: "Data left behind", visibility: "Coverage" };
const CHECK = { open: ["Still in place", "high"], met: ["Confirmed", "ok"], unverified: ["Not confirmed", "medium"] };
const VERDICT = {
  open: ["Not off: items are still in place", "high", "At least one source currently shows something that can still start it or that it can still reach."],
  blocked: ["Cannot be confirmed: a source is out of date", "medium", "Nothing is open in current sources, but at least one check cannot be made. This is not a clean result."],
  clear_in_scope: ["Clear within connected sources", "ok", "Every check is confirmed from current sources. This says nothing about systems that are not connected."],
};
const ROLE = { business: "Accountable owner", technical: "Technical owner", backup: "Deputy" };

function section(title, hint, open, ...children) {
  return h("details", { class: "card section", open }, h("summary", {}, title, hint ? h("span", { class: "hint" }, hint) : null), children);
}

function ownerRows(owners) {
  return table([
    { label: "Role", cell: (o) => ROLE[o.role] },
    { label: "Name", cell: (o) => (o.person_id && ID.test(o.person_id) ? h("a", { href: link(`/owners/${o.person_id}`) }, flaggedName(o.name)) : flaggedName(o.name || "")) },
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

function gateList(off, limits) {
  const reasons = off.gates.length ? off.gates[0].reasons : [];
  const held = Boolean(limits && limits.blocked);
  return [
    // "Blocked" always says by what: open checks, a hold or a restriction on disposal, or both. A hold stands in
    // the way of disposal only, and it does so even where every check is met.
    off.gates.map((g) => {
      const byHold = held && g.action === "destroy";
      const by = [g.status === "blocked" ? count(g.reasons.length, "open check") : null,
        byHold ? (legalHold(limits) ? "a legal hold" : "a restriction on disposal") : null].filter(Boolean);
      return h("div", { class: `verdict ${by.length ? "high" : "ok"}` },
        h("strong", {}, `${g.label}: ${by.length ? `blocked by ${list(by)}` : "nothing in connected sources stands in the way"}`),
        g.status === "blocked" || !byHold ? g.text : "",
        byHold ? ` ${limits.reasons.map((r) => r.text).join(" ")} Taking it out of service is not affected.` : "");
    }),
    reasons.length ? [h("h4", {}, "What is missing, and who is next"), table([
      { label: "Still to settle", cell: (r) => r.text },
      { label: "State", cell: (r) => tag(...(CHECK[r.status] || [words(r.status), ""])) },
      { label: "Source and how far it reaches", cell: (r) => (r.source ? `${r.source} · ${when(r.as_of)}` : "No single source") },
      { label: "Next responsible", cell: (r) => r.responsible },
    ], reasons)] : null,
  ];
}

// Ownership is recorded in the workspace and nowhere else. A proposal, an acceptance and a keep decision
// grant and restore no access. This build has no sign-in for an owner, so a member records their answer.
const PROPOSAL = { awaiting_acceptance: ["Not yet accepted", "medium"], accepted: ["Accepted", "ok"], declined: ["Declined", "medium"], lapsed: ["No longer holds", "medium"] };

function proposalCard(card, space, role) {
  const owner = role === "owner";
  const held = owner ? card.assignment : card.backup_assignment;
  const slot = card.identity.owners.find((o) => o.role === (owner ? "business" : "backup"));
  const canAssign = space.operations.includes("owner_assign") && card.identity.declared_lifecycle;
  const path = `/v1/assets/${card.asset.id}/owner`;
  const pre = owner ? "owner" : "backup";
  const parts = [h("h3", {}, owner ? "Accountable owner" : "Backup owner"),
    h("p", {}, slot && slot.name ? [h("strong", {}, flaggedName(slot.name)), " · ", tag(ROSTER[slot.roster_status] || words(slot.roster_status), slot.roster_status === "active" ? "ok" : "medium"),
      h("span", { class: "muted small" }, slot.basis === "accepted" ? " · accepted in this workspace" : " · named in the systems list")]
      : h("span", { class: "muted" }, owner ? "Nobody answers for this system." : "No backup is named."))];
  if (held) {
    parts.push(h("p", {}, "Proposed: ", h("strong", {}, flaggedName(held.owner.name || "Someone no longer on the roster")),
      ` · recorded ${day(held.assigned_at)} by ${held.assigned_by} · `, tag(...(PROPOSAL[held.state] || [words(held.state), ""]))));
    if (held.recorded_at) {
      parts.push(h("p", {}, `${held.state === "accepted" ? "Acceptance" : "Their answer"} recorded ${day(held.recorded_at)} by ${held.recorded_by}: `,
        h("q", {}, held.said || ""), held.next_review ? ` Next review ${held.next_review}.` : ""));
    }
    if (held.question && held.state === "awaiting_acceptance") {
      parts.push(h("p", { class: "asked-first" }, "They asked first: ", h("q", {}, held.question.text || ""), " Answer them yourself: nothing is sent from here."));
    }
    parts.push(h("p", { class: "muted" }, held.note));
  } else if (canAssign) {
    parts.push(h("p", { class: "muted" }, `No ${owner ? "owner" : "backup"} has been proposed in this workspace.`));
  }
  if (canAssign && held && held.state === "awaiting_acceptance" && space.operations.includes("owner_respond")) {
    const note = h("input", { type: "text", id: `${pre}-note`, maxlength: "300", autocomplete: "off" });
    const review = owner ? h("input", { type: "date", id: `${pre}-review` }) : null;
    const answer = (response) => () => {
      const payload = { role, response, note: note.value };
      if (owner && response === "accept" && review.value) payload.next_review = review.value;
      return payload;
    };
    parts.push(h("div", { class: "answer" },
      h("h4", {}, "Record their answer"),
      h("p", { class: "muted small" }, "You record it on their behalf, and the record names you. Say how they told you. Never paste a password or a key."),
      field(`${pre}-note`, "How they confirmed it, for example by email on a date", note),
      owner ? field(`${pre}-review`, "Date of the next review, within a year (needed to accept)", review) : null,
      h("div", { class: "row" }, recorder(`${pre}-accept`, "Record acceptance", true, answer("accept"), `${path}/response`)),
      // A refusal recorded for someone else asks twice, like releasing a hold.
      risky(`${pre}-decline`, "Record that they declined",
        `This records a refusal on their behalf, under your name. ${owner ? "The system then has nobody proposed as accountable owner" : "The system then has no backup proposed"} until someone else is proposed. Record it?`,
        recorder(`${pre}-decline-confirm`, "Yes, record that they declined", false, answer("decline"), `${path}/response`))));
  }
  if (canAssign && card.people.length) {
    const select = h("select", { id: `${pre}-select` }, options(card.people));
    parts.push(h("div", { class: "row" }, h("label", { for: `${pre}-select` }, "Someone on the current roster"), select,
      recorder(`assign-${pre}`, held ? `Propose a different ${owner ? "owner" : "backup"}` : `Propose this ${owner ? "owner" : "backup"}`, false,
        () => ({ owner_id: select.value, role }), path)));
  } else if (canAssign) {
    parts.push(h("p", { class: "muted" }, "Bring in a staff roster first. An owner is chosen from the people on it, by staff identifier."));
  }
  return h("div", { class: "card", id: owner ? "assignment" : "backup-assignment" }, parts);
}

function keepCard(card, space) {
  const keep = card.actions.find((x) => x.action === "keep");
  const transfer = card.actions.find((x) => x.action === "transfer");
  const review = card.review;
  const date = h("input", { type: "date", id: "keep-review" });
  return h("div", { class: "card", id: "keep" },
    h("h3", {}, "Keep, and review again"),
    review
      ? h("p", {}, "Next review: ", h("strong", {}, review.next_review), ` · recorded ${day(review.recorded_at)} by ${review.recorded_by} `, review.overdue ? tag("Overdue", "medium") : null)
      : h("p", { class: "muted" }, "No review date has been recorded."),
    h("p", { class: "muted small", id: "keep-says" }, keep ? keep.reason : "",
      // "Above" is said only where the form to propose an owner is drawn above.
      transfer ? `${space.operations.includes("owner_assign") && card.people.length ? " To transfer it, propose a new owner above." : ""} ${transfer.reason}` : ""),
    keep && keep.available && space.operations.includes("asset_keep")
      ? [field("keep-review", "Date of the next review, within a year", date),
        h("div", { class: "row" }, recorder("keep-asset", "Record keep decision", false, () => ({ next_review: date.value }), `/v1/assets/${card.asset.id}/keep`))]
      : null);
}

function ownershipCards(card, space) {
  if (!card.identity.declared_lifecycle) return null;        // only an asset in the register has an owner to record
  return [h("h2", {}, "Ownership"), proposalCard(card, space, "owner"), proposalCard(card, space, "backup"), keepCard(card, space)];
}

// The retirement contract: rebuilt from evidence each time, with the answers only a person can give beside it.
function contractCard(card, contract, space) {
  if (!contract) return null;
  const today = space.as_of.slice(0, 10);
  const form = [];
  if (contract.can_record && space.operations.includes("contract_record")) {
    const choice = (id, map, current) => h("select", { id }, h("option", { value: "" }, "Not answered"),
      Object.entries(map).map(([value, label]) => h("option", { value, selected: value === current }, label)));
    const verifier = h("select", { id: "contract-verifier" }, h("option", { value: "" }, "Nobody named"),
      card.people.map((p) => h("option", { value: p.id, selected: Boolean(contract.verifier && contract.verifier.id === p.id) }, p.name || "Unnamed")));
    const starts = choice("contract-starts", contract.choices.starts, contract.starts);
    const retention = choice("contract-retention", contract.choices.retention, contract.retention);
    const runsAs = h("input", { type: "text", id: "contract-runs-as", maxlength: "120", autocomplete: "off", value: contract.runs_as || "" });
    const review = h("input", { type: "date", id: "contract-review", value: contract.review_on && contract.review_on > today ? contract.review_on : "" });
    const exits = contract.bindings.map((b, i) => ({ binding: b.key, input: h("input", { type: "text", id: `exit-${i}`, maxlength: "300", autocomplete: "off",
      value: b.exit_source === "contract" ? b.exit_action : "" }), label: b.text, carried: b.exit_source === "request" }));
    const build = () => {
      const payload = { expected_revision: contract.revision, exits: exits.filter((e) => e.input.value.trim()).map((e) => ({ binding: e.binding, action: e.input.value })) };
      if (verifier.value) payload.verifier_id = verifier.value;
      if (starts.value) payload.starts = starts.value;
      if (runsAs.value.trim()) payload.runs_as = runsAs.value;
      if (retention.value) payload.retention = retention.value;
      if (review.value) payload.review_on = review.value;
      return payload;
    };
    form.push(h("details", { class: "section", id: "contract-form" },
      h("summary", {}, contract.recorded ? "Record it again" : "Record the contract", h("span", { class: "hint" }, "each record replaces the one before it")),
      h("p", { class: "muted small" }, "Answer what you know. Anything left unanswered stays a named gap. Name accounts and actions, never a password, key or token."),
      field("contract-verifier", "Who confirms that it has stopped", verifier),
      field("contract-starts", "What starts it, where no source shows a trigger", starts),
      field("contract-runs-as", "The account it runs as, by name, where no source shows one", runsAs),
      field("contract-retention", "What happens to the data it leaves", retention),
      field("contract-review", "When this is next reviewed, within a year", review),
      exits.map((e, i) => field(`exit-${i}`, `How to disconnect: ${e.label}${e.carried ? " (one is already carried by an approved request)" : ""}`, e.input)),
      h("div", { class: "row" }, recorder("record-contract", "Record contract", false, build, `/v1/assets/${card.asset.id}/contract`))));
  }
  return [h("h2", {}, "Exit plan"),
    h("div", { class: "card", id: "contract" },
      h("p", {}, h("span", { id: "contract-state", class: `tag ${(CONTRACT[contract.state] || ["", ""])[1]}` }, (CONTRACT[contract.state] || [words(contract.state)])[0]),
        " How to turn this off, agreed while it is still running. Recording it stops nothing."),
      h("p", { class: "muted small" }, contract.recorded ? `Last recorded ${day(contract.recorded.at)} by ${contract.recorded.by}.` : "Nothing has been recorded yet. What follows is rebuilt from evidence."),
      contract.changed_since_recorded.length ? h("div", { class: "verdict medium" }, h("strong", {}, "Changed since it was recorded"),
        `${list(contract.changed_since_recorded)}. Nobody has agreed how to turn that off.`) : null,
      h("h4", {}, `Gaps (${contract.gaps.length})`),
      contract.gaps.length ? h("ul", { class: "unknowns", id: "contract-gaps" }, contract.gaps.map((g) => h("li", {}, g)))
        : h("p", { class: "muted", id: "contract-gaps" }, "No gap. That is a statement about connected sources and recorded answers only."),
      h("h4", {}, "What it is connected to"),
      table([
        { label: "Connection", cell: (b) => [b.text, b.material ? [" ", tag("Material", "medium")] : null, evidence(b.evidence)] },
        { label: "Others on it", cell: (b) => (b.shared_with.length ? list(b.shared_with) : "Nobody else known") },
        { label: "How to disconnect it", cell: (b) => (b.exit_action ? [b.exit_action, h("div", { class: "muted small" }, b.exit_source === "request" ? "carried by an approved access request" : "recorded here")] : tag("Not agreed", "medium")) },
        { label: "Source", cell: (b) => (b.current ? "Current" : tag("Last known: source out of date", "medium")) },
      ], contract.bindings, "No trigger, account or access is listed by a connected source. That is not evidence that it has none."),
      h("dl", { class: "kv" },
        h("dt", {}, "Confirms it has stopped"), h("dd", {}, contract.verifier ? `${contract.verifier.name || "Someone not on the roster"} (${(ROSTER[contract.verifier.roster_status] || words(contract.verifier.roster_status)).toLowerCase()})` : "Nobody named"),
        h("dt", {}, "Starts it"), h("dd", {}, contract.starts ? contract.choices.starts[contract.starts] || words(contract.starts) : "Not answered"),
        h("dt", {}, "Runs as"), h("dd", {}, contract.runs_as || "Not answered"),
        h("dt", {}, "Data it leaves"), h("dd", {}, contract.retention ? contract.choices.retention[contract.retention] || words(contract.retention) : "Not answered"),
        h("dt", {}, "Next review"), h("dd", {}, contract.review_on || "Not set")),
      form)];
}

// New access nobody asked for. Asking for its removal or a review records that someone asked; only a source
// or a reviewer who did not route it closes the item, and a reviewer's acceptance is a decision, not evidence.
function changeCard(finding, card, space) {
  const base = `/v1/findings/${finding.id}`;
  const parts = [h("h3", {}, "Review this change"),
    h("p", { class: "muted" }, "A source lists access that no approved request covers. Asking for removal or for a review records that you asked. The item stays open until a source shows the access gone, or a reviewer accepts it until a date. An acceptance is a recorded decision, not evidence that the access is safe, and it grants nothing.")];
  if (space.operations.includes("change_route")) {
    const note = h("input", { type: "text", id: "route-note", maxlength: "300", autocomplete: "off" });
    const person = h("select", { id: "refer-to" }, options(card.people));
    const routed = (decision) => () => {
      const payload = { decision, expected: finding.revision };
      if (note.value.trim()) payload.note = note.value;
      if (decision === "refer") payload.refer_to = person.value;
      return payload;
    };
    parts.push(field("route-note", "What you asked, in a sentence (optional)", note),
      h("div", { class: "row" }, recorder("ask-removal", "Record that removal was asked for", false, routed("ask_removal"), `${base}/route`)),
      card.people.length ? h("div", { class: "row" }, h("label", { for: "refer-to" }, "Or ask this person to review it"), person,
        recorder("refer-change", "Refer for review", false, routed("refer"), `${base}/route`)) : null);
  }
  if (space.operations.includes("change_approve")) {
    const until = h("input", { type: "date", id: "accept-until" });
    const why = h("input", { type: "text", id: "accept-note", maxlength: "300", autocomplete: "off" });
    parts.push(h("h4", {}, "A reviewer's decision"),
      h("p", { class: "muted small" }, "Not offered to the person who referred it. It needs an accountable owner on the current roster, and it is raised again when the date passes or the access changes further."),
      field("accept-until", "Accept until, within a year", until), field("accept-note", "Why it is acceptable (optional)", why),
      h("div", { class: "row" }, recorder("accept-change", "Accept until this date", false, () => {
        const payload = { expected: finding.revision, until: until.value };
        if (why.value.trim()) payload.note = why.value;
        return payload;
      }, `${base}/approval`)));
  }
  return h("div", { class: "card", id: "change-review" }, parts);
}

// --- pictures --------------------------------------------------------------------------------------
// A picture and a table of the same facts, one press apart. On a narrow screen the table comes first.

function diagram(id, { title, lede, picture, key, facts }) {
  const narrow = window.matchMedia("(max-width: 760px)").matches;
  const map = h("div", { class: "graph-scroll", id: `${id}-map`, tabindex: "0", role: "region", "aria-label": `${title}, drawn as a map. It scrolls sideways.` }, picture);
  const legend = key && key.length ? h("ul", { class: "graph-legend", id: `${id}-key`, "aria-label": "Key" }, key.map(([kind, tone, label]) => h("li", {}, sample(kind, tone), label))) : null;
  const tab = h("div", { class: "graph-table", id: `${id}-table` }, facts);
  const asMap = h("button", { type: "button", class: "seg", id: `${id}-as-map` }, "Map");
  const asTable = h("button", { type: "button", class: "seg", id: `${id}-as-table` }, "Table");
  const set = (which) => {
    map.hidden = which !== "map";
    if (legend) legend.hidden = which !== "map";
    tab.hidden = which !== "table";
    asMap.setAttribute("aria-pressed", String(which === "map"));
    asTable.setAttribute("aria-pressed", String(which === "table"));
  };
  asMap.addEventListener("click", () => set("map"));
  asTable.addEventListener("click", () => set("table"));
  set(narrow ? "table" : "map");
  return h("section", { class: "card diagram", id },
    h("div", { class: "diagram-head" },
      h("div", {}, h("h3", {}, title), lede ? h("p", { class: "muted small" }, lede) : null),
      h("div", { class: "segs", role: "group", "aria-label": `Show ${title} as` }, asMap, asTable)),
    map, legend, tab);
}

// Where a system stands is the one verdict the server makes for it. The rail, the map and every case draw
// from the same answer, so no two of them can say different things.
function standing(card) {
  const v = card.verdict;
  return [v.stage_says, v.disagrees ? "medium" : v.stage === "found" ? "plain" : "ok", `the one verdict for this system (${v.line})`];
}

function lifecycleRail(card) {
  return extRecord.rail(card.verdict);
}

function assetMap(card) {
  const a = card.identity;
  const off = card.if_turned_off;
  const name = a.name || a.key || "A system with no name";
  const ROLE = { business: "Business owner", technical: "Technical owner", backup: "Deputy" };
  const firm = (x) => (x.known ? x.known.says : CERTAINTY[x.certainty] || words(x.certainty || "unknown"));
  const owners = a.owners.map((o, i) => {
    const gone = o.roster_status === "departed";
    const none = !o.name;
    return { id: `own-${i}`, kind: none ? "unknown" : "person", tone: none ? "unknown" : gone ? "danger" : o.end_date ? "warn" : "plain",
      label: none ? `No ${ROLE[o.role].toLowerCase()}` : o.name, sub: none ? "Nobody is named" : `${ROLE[o.role]}${gone ? ` · left ${o.end_date || ""}` : o.end_date ? ` · leaves ${o.end_date}` : ""}`,
      href: o.person_id && ID.test(o.person_id) ? link(`/owners/${o.person_id}`) : null, detail: none ? "Not named" : gone ? "Has left" : cap(words(o.roster_status)) };
  });
  const triggers = card.runs_here.flatMap((r) => r.triggers).map((t, i) => ({ id: `trg-${i}`, kind: "trigger", tone: t.current ? "plain" : "warn",
    label: nm(t.resource), sub: `${t.state || "State not reported"} · ${firm(t)}`, detail: firm(t) }));
  const accounts = card.runs_here.flatMap((r) => r.identities).map((x, i) => ({ id: `acc-${i}`, kind: "account", tone: x.shared ? "warn" : "plain",
    label: nm(x.resource), sub: x.shared ? `Shared with ${count(x.consumers - 1, "other")}` : "No other user known", detail: firm(x) }));
  const hosts = card.runs_here.map((r, i) => ({ id: `run-${i}`, kind: "place", tone: r.deployment.runtime.referenced_only ? "unknown" : "plain",
    label: nm(r.deployment.runtime) || r.deployment.runtime.native.id, sub: `${r.deployment.environment === "prod" ? "production" : r.deployment.environment} · ${words(r.deployment.runtime.observed_state || "not seen")}`,
    detail: words(r.deployment.attribution.status) }));
  const reach = (c, i) => ({ id: `can-${i}`, kind: c.external ? "outside" : "resource", tone: c.external ? "warn" : c.new_since_baseline ? "warn" : "plain", inferred: c.certainty !== "confirmed",
    label: `${cap(words(c.action))} · ${nm(c.resource)}`, sub: `${c.observed ? "Seen in use" : "Could, not seen doing"}${c.new_since_baseline ? " · new" : ""}${c.via_shared ? " · via shared account" : ""}`, detail: firm(c) });
  const all = card.can_do.map(reach);
  const inside = all.filter((x) => x.kind === "resource");
  const outside = all.filter((x) => x.kind === "outside");
  const shares = off.survivors.map((sv, i) => ({ id: `shr-${i}`, kind: "asset", tone: "warn", label: sv.asset.display_name || sv.asset.key || "Something running that nobody listed",
    sub: `Also uses ${nm(sv.shares)}`, href: sv.asset.id && ID.test(sv.asset.id) ? link(`/asset/${sv.asset.id}`) : null, detail: "Would be affected" }));
  const keep = off.preserve.map((pz, i) => ({ id: `kep-${i}`, kind: "record", tone: "plain", label: nm(pz.resource), sub: pz.reason === "shared_resource" ? "Shared: leave in place" : "Business record: keep", detail: "Keep" }));
  const left = off.data_remaining.map((d, i) => ({ id: `rem-${i}`, kind: "record", tone: "warn", label: nm(d.resource), sub: `Its own data · ${words(d.observed_state)}`, detail: "To decide about" }));
  const [state, , from] = standing(card);
  const cap6 = (branch) => (branch.leaves.length > 6
    ? { ...branch, leaves: branch.leaves.slice(0, 5), more: `${branch.leaves.length - 5} more in the table` } : branch);
  const lefts = [
    { id: "b-owners", label: "Answerable for it", leaves: owners, empty: "No owner is named", tone: owners.some((o) => o.tone === "danger" || o.tone === "unknown") ? "warn" : "plain" },
    { id: "b-starts", label: "Started by", leaves: triggers, empty: "No trigger known" },
    { id: "b-accounts", label: "Runs as", leaves: accounts, empty: "No account is listed", tone: accounts.some((x) => x.tone === "warn") ? "warn" : "plain" },
    { id: "b-hosts", label: "Runs on", leaves: hosts, empty: "No place it runs is known" },
  ];
  const rights = [
    { id: "b-inside", label: "Can reach", leaves: inside, empty: "No access is known" },
    { id: "b-outside", label: "Can send outside", leaves: outside, empty: "Nothing known to leave", tone: outside.length ? "warn" : "plain" },
    { id: "b-shares", label: "Shares with", leaves: shares, empty: "No other system known", tone: shares.length ? "warn" : "plain" },
    ...(keep.length ? [{ id: "b-keep", label: "Must stay in place", leaves: keep }] : []),
    ...(left.length ? [{ id: "b-left", label: "Leaves behind", leaves: left, tone: "warn" }] : []),
  ];
  const rows = [...lefts, ...rights].flatMap((b) => (b.leaves.length ? b.leaves.map((leaf) => ({ branch: b.label, ...leaf })) : [{ branch: b.label, label: b.empty, sub: "That is not evidence that there is none.", detail: "Not known", tone: "unknown" }]));
  return diagram("asset-map", {
    title: `What ${name} is connected to`,
    lede: "Left: who answers for it and what makes it run. Right: what it can touch and what else leans on the same things. Point at anything to trace it. Dashed lines are inferred, not confirmed.",
    picture: mindmap({ centre: { id: "centre", label: name, sub: `${cap(words(a.asset_type))}${a.key ? ` · ${a.key}` : ""}`, state: clipText(state, 30), kind: "asset" },
      left: lefts.map(cap6), right: rights.map(cap6), label: `Map of what ${name} is connected to. The table shows the same facts.` }),
    key: [["person", "plain", "Person"], ["trigger", "plain", "Starts it"], ["account", "plain", "Account it runs as"], ["place", "plain", "Where it runs"], ["resource", "plain", "Something inside it can reach"],
      ["outside", "warn", "Outside the company"], ["asset", "warn", "Another system sharing something"], ["record", "plain", "Record or data"], ["unknown", "unknown", "Not known"]],
    facts: [table([
      { label: "Relationship", cell: (r) => r.branch },
      { label: "What", cell: (r) => (r.href ? h("a", { href: r.href }, r.label) : r.label) },
      { label: "Detail", cell: (r) => r.sub || "" },
      { label: "How firmly known", cell: (r) => r.detail || "" },
    ], rows), h("p", { class: "muted small" }, `Where it stands is read from: ${from}.`)],
  });
}
const clipText = (text, max) => (text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text);

// The parts of a system's record, one at a time. "Everything" shows every part.
const RECORD_PARTS = [["overview", "Overview"], ["connections", "Connections"], ["activity", "Activity"], ["exit", "Exit plan"],
  ["evidence", "Evidence"], ["history", "History"], ["all", "Everything"]];
// A name is flagged once, beside the title, where it holds markup characters.
const unusual = (text) => { const out = flaggedName(text); return Array.isArray(out) ? out[2] : null; };
const nmf = (ref) => flaggedName(nm(ref));

async function viewAsset(id) {
  const [card, space, limits, versions, work] = await Promise.all([get(`/v1/assets/${id}`), workspace(), get(`/v1/assets/${id}/constraints`),
    get(`/v1/assets/${id}/versions`).catch(() => null), get(`/v1/assets/${id}/work`).catch(() => null)]);
  const contract = card.contract ? await get(`/v1/assets/${id}/contract`) : null;
  const systems = versions && versions.can_record ? await get("/v1/agents", { limit: 200 }).then((page) => page.agents).catch(() => []) : [];
  // The task a Today card led here for is put first, with the form that settles it directly underneath.
  const task = state.query.get("task");
  const findings = [...card.findings].sort((x, y) => Number(y.id === task) - Number(x.id === task));
  const change = findings.find((f) => f.rule === "material_access_change" && f.revision);
  const ownerTask = findings.length > 0 && /owner/.test(findings[0].rule);
  const mayDraft = space.operations.includes("access_propose") && card.identity.declared_lifecycle;
  const a = card.identity;
  const off = card.if_turned_off;
  const q = card.questions;
  const [verdict, verdictKind, verdictText] = VERDICT[off.verification] || [words(off.verification), "", ""];
  const name = a.name || a.key || "A system with no name";
  const tools = card.can_do.filter((c) => c.action === "delegate" || c.action === "invoke");
  const accounts = card.runs_here.flatMap((r) => r.identities);
  const triggers = card.runs_here.flatMap((r) => r.triggers);
  const departure = card.context.next_actions.find((x) => x.action === "preview_departure");
  const departureLink = departure ? fromConsole(departure.console) : null;
  const firm = (x) => extRecord.chip(x.known) || CERTAINTY[x.certainty] || words(x.certainty);

  // One part at a time, so that the page answers one question. Nothing is removed: "Everything" shows every part.
  const asked = state.query.get("part");
  if ((task || asked) && state.recordFrom !== location.hash) {
    state.recordFrom = location.hash;
    state.recordTab[id] = RECORD_PARTS.some(([key]) => key === asked) ? asked : "overview";
  }
  const panes = [];
  const pane = (key, ...children) => { const el = h("section", { class: "record-pane", "data-pane": key }, children); panes.push([key, el]); return el; };
  const tabs = RECORD_PARTS.map(([key, label]) => {
    const button = h("button", { type: "button", class: "seg", id: `part-${key}` }, label);
    button.addEventListener("click", () => { state.recordTab[id] = key; showPart(); });
    return [key, button];
  });
  const showPart = () => {
    const which = RECORD_PARTS.some(([key]) => key === state.recordTab[id]) ? state.recordTab[id] : "overview";
    for (const [key, el] of panes) el.hidden = !(which === "all" || which === key);
    for (const [key, button] of tabs) button.setAttribute("aria-pressed", String(key === which));
  };
  const nextSteps = [
    mayDraft ? h("p", {}, h("a", { class: "next quiet", id: "draft-for-asset", href: link("/requests/new", { asset: card.asset.id }) }, "Draft an access request for this system")) : null,
    card.quarantine && fromConsole(card.quarantine.console)
      ? h("div", { class: "verdict medium", id: "case-on-asset" }, h("strong", {}, "An out-of-service case is open on this system"),
        h("a", { id: "case-link", href: fromConsole(card.quarantine.console) }, `${card.quarantine.number}: ${card.quarantine.headline}`))
      : h("p", {}, h("a", { class: "next quiet", id: "preview-quarantine", href: link(`/quarantine/new/${card.asset.id}`) }, "Preview taking it out of service"),
        h("span", { class: "muted small" }, " What stopping it would involve. Looking records nothing.")),
    card.retirement && fromConsole(card.retirement.console)
      ? h("div", { class: "verdict medium", id: "retirement-on-asset" }, h("strong", {}, "This system has a retirement case"),
        h("a", { id: "retirement-link", href: fromConsole(card.retirement.console) }, `${card.retirement.number}: ${card.retirement.headline}`))
      : h("p", {}, h("a", { class: "next quiet", id: "preview-retirement", href: link(`/retirement/new/${card.asset.id}`) }, "Preview a retirement"),
        h("span", { class: "muted small" }, " What ending it for good would involve. Looking records nothing.")),
    card.destruction && fromConsole(card.destruction.console)
      ? h("div", { class: "verdict medium", id: "destruction-on-asset" }, h("strong", {}, "This system has a disposal case"),
        h("a", { id: "destruction-link", href: fromConsole(card.destruction.console) }, `${card.destruction.number}: ${card.destruction.headline}`))
      : null];

  const page = h("div", {},
    head(name, a.purpose, h("a", { href: link("/inventory/assets") }, "Inventory")),
    h("div", { class: "row" },
      a.key ? h("span", { class: "mono" }, a.key) : null, tag(cap(words(a.asset_type))), unusual(name),
      tag(`Systems list lists it as ${words(a.approval)}`, "plain"),
      a.declared_lifecycle ? tag(`Systems list: ${(REGISTER[a.declared_lifecycle] || cap(words(a.declared_lifecycle))).toLowerCase()} since ${day(a.lifecycle_since)}`, a.declared_lifecycle === "active" ? "plain" : "medium") : tag("Not on your systems list", "medium"),
      tag(`Usage evidence: ${a.usage.label}`, "plain")),
    // The one verdict: the same line the inventory, a case and a report show for this system.
    extRecord.verdictLine(card.verdict),
    h("p", { class: "muted small" }, asOf(card.context)),

    limits.blocked ? h("div", { class: `verdict ${legalHold(limits) ? "hold" : "medium"}`, id: "held-banner" },
      h("strong", {}, legalHold(limits) ? "Legal hold" : "Disposal restricted"),
      h("span", {}, ` ${limits.reasons.map((r) => r.text).join(" ")} `, limits.reasons.filter((r) => r.reference).map((r) => h("span", { class: "mono small" }, `${r.reference} `)),
        "Nothing of it may be handed off for disposal. Taking it out of service is not affected.")) : null,
    h("div", { class: "segs record-tabs", role: "group", "aria-label": "Parts of this record" }, tabs.map(([, button]) => button)),

    pane("overview",
    findings.length ? [h("h2", { id: "task-first" }, task && findings[0].id === task ? "What you came here to do" : "Open on this system"),
      h("ul", { class: "queue plain", id: "open-here" }, findings.map(findingItem)),
      change ? changeCard(change, card, space) : null,
      ownerTask ? ownershipCards(card, space) : null] : null,

    h("h2", {}, "Where it stands"),
    lifecycleRail(card),

    h("h2", {}, "If it is switched off"),
    extRecord.stopsCard(card),

    h("h2", {}, "In short"),
    h("div", { class: "card" }, h("ul", { class: "says" }, card.summary.map((s) => h("li", {},
      h("div", { class: "say-text" }, s.text),
      h("div", { class: "row small" }, extRecord.chip(s.known)),
      evidence(s.evidence))))),
    departureLink ? h("p", {}, h("a", { class: "next quiet", href: departureLink }, "Preview the owner's departure")) : null,
    ownerTask ? null : ownershipCards(card, space),
    nextSteps),

    pane("connections", h("h2", {}, "Connections"), assetMap(card),
    section("Owner and deputy", null, true, ownerRows(a.owners)),

    section("Credentials by reference", count(accounts.length, "account"), false,
      h("p", { class: "muted small" }, "Accounts and credential references only. Secret values are never collected, stored or shown."),
      accounts.length
        ? table([
          { label: "Acts as", cell: (i) => [nmf(i.resource), evidence(i.evidence)] },
          { label: "Shared", cell: (i) => (i.shared ? tag(`Shared with ${count(i.consumers - 1, "other")}`, "medium") : "No other user known") },
          { label: "How firmly known", cell: (i) => [firm(i), i.current ? "" : [" ", tag("Last known: source out of date", "medium")]] },
        ], accounts)
        : h("p", { class: "muted" }, "No account or credential reference is listed by a connected source. That is not evidence that it holds none.")),

    section("Tool and MCP connections", count(tools.length, "connection"), false, tools.length
      ? table([
        { label: "Connection", cell: (c) => [nmf(c.resource), evidence(c.evidence)] },
        { label: "Since the first import", cell: (c) => (c.new_since_baseline ? tag(`New ${day(c.appeared_at)}`, "medium") : "") },
        { label: "Seen in use", cell: (c) => (c.observed ? tag("Observed", "ok") : "Not observed") },
      ], tools)
      : h("p", { class: "muted" }, "No tool or MCP connection is listed by a connected source.")),

    section(q.can_do, `Could reach it, not seen doing so · ${count(card.can_do.length, "route")}`, false, table([
      { label: "It could", cell: (c) => [canPhrase(c), unusual(nm(c.resource)), c.resource.classification ? [" ", tag(c.resource.classification, "plain")] : null, evidence(c.evidence)] },
      { label: "Through", cell: (c) => (c.via.length ? c.via.map(nm).join(" then ") : "Directly") },
      { label: "Label", cell: (c) => tag(c.label, c.observed ? "ok" : "plain") },
      { label: "How firmly known", cell: (c) => [firm(c), c.current ? "" : [" ", tag("Last known: source out of date", "medium")]] },
      { label: "Since the first import", cell: (c) => (c.new_since_baseline ? tag(`New ${day(c.appeared_at)}`, "medium") : "") },
    ], card.can_do, "No access is known from connected sources. That is not evidence that it has none."))),

    pane("activity",
    h("h2", {}, "Activity"),
    section(q.has_done, `Observed actions · ${count(card.has_done.operations.length, "kind of action")}`, true,
      h("p", { class: "muted small" }, card.has_done.note),
      table([
        { label: "Operation", cell: (o) => [`${cap(words(o.action))} `, nmf(o.resource), evidence(o.evidence)] },
        { label: "Times", num: true, cell: (o) => o.count },
        { label: "First", cell: (o) => when(o.window.first) },
        { label: "Last", cell: (o) => when(o.window.last) },
      ], card.has_done.operations, "No successful run can be tied to it. That is not evidence that it does not run."),
      card.has_done.attempts.length ? [h("h4", {}, "Attempts that did not succeed"), table([
        { label: "Attempt", cell: (t) => [`${cap(words(t.action))} `, nmf(t.resource), evidence(t.evidence)] },
        { label: "Denied", num: true, cell: (t) => t.denied }, { label: "Error", num: true, cell: (t) => t.error }, { label: "Unknown", num: true, cell: (t) => t.unknown },
      ], card.has_done.attempts)] : null,
      card.has_done.unattributed.length ? [h("h4", {}, "Not tied to any one system"), card.has_done.unattributed.map((r) => h("div", { class: "verdict medium" },
        h("strong", {}, r.subjects.map(nm).join(" → ")), r.summary, ` Could be: ${r.candidates.map((c) => c.display_name || c.key).join(", ")}.`, evidence(r.evidence)))] : null),

    section("Triggers", count(triggers.length, "known trigger"), true, triggers.length
      ? table([
        { label: "What starts it", cell: (t) => [nmf(t.resource), evidence(t.evidence)] },
        { label: "State", cell: (t) => t.state || "Not reported" },
        { label: "How firmly known", cell: (t) => [firm(t), t.current ? "" : [" ", tag("Last known: source out of date", "medium")]] },
      ], triggers)
      : h("p", { class: "muted" }, "Nothing is known to start it. That is not evidence that nothing does.")),

    h("h2", {}, "Versions"),
    extRecord.versionsCard(card, versions, systems)),

    pane("exit",
    contractCard(card, contract, space),
    h("h2", {}, "Who does what, and by when"),
    extRecord.workCard(card, work),

    section(q.if_turned_off, `Affected survivors · ${off.survivors.length}`, true,
      off.survivors.length
        ? off.survivors.map((s) => h("div", { class: "verdict medium" },
          h("strong", {}, s.asset.id && ID.test(s.asset.id) ? h("a", { href: link(`/asset/${s.asset.id}`) }, flaggedName(s.asset.display_name || s.asset.key)) : flaggedName(s.asset.display_name || "Something running that is on no systems list")),
          s.text, ` Shared: ${[s.shares, ...s.also_shares].map(nm).join(", ")}.`))
        : h("p", { class: "muted" }, "No other system is known to depend on what this one is connected to. Coverage limits apply."),
      off.preserve.length ? [h("h4", {}, "Keep in place"), h("ul", { class: "unknowns" }, off.preserve.map((p) => h("li", {},
        h("strong", {}, nmf(p.resource), " "), tag(p.reason === "shared_resource" ? "Shared" : "Business record", "plain"), ` ${p.text}`)))] : null,
      off.data_remaining.length ? [h("h4", {}, "Its own data, to decide about"), h("ul", { class: "unknowns" }, off.data_remaining.map((d) => h("li", {}, `${nm(d.resource)}${d.resource.classification ? ` (${d.resource.classification})` : ""}: ${words(d.observed_state)}`)))] : null),

    section("How to turn this off", verdict, true,
      h("div", { class: `verdict ${verdictKind}` }, h("strong", {}, verdict), verdictText,
        off.blocked_by.length ? ` Not current: ${off.blocked_by.join(", ")}.` : "", off.scope_limits.length ? ` Not covered at all: ${off.scope_limits.join(", ")}.` : ""),
      gateList(off, limits),
      h("h4", {}, "Checks"),
      table([
        { label: "Check", cell: (c) => OBLIGATION[c.obligation] || words(c.obligation) },
        // An absence of information is never worded "Confirmed".
        { label: "State", cell: (c) => (c.nothing_known ? tag("Nothing known", "unknown") : tag(...(CHECK[c.status] || [words(c.status), ""]))) },
        { label: "What the evidence says", cell: (c) => [c.text, c.nothing_known ? h("div", { class: "muted small" }, "Nothing is listed, which is not the same as switched off.") : null, evidence(c.evidence)] },
        { label: "How firmly known", cell: (c) => extRecord.chip({ basis: c.known, source: c.source, at: c.as_of }) },
      ], off.exit_checks),
      h("h4", {}, "Steps, for the people who hold the access"),
      h("p", { class: "muted small" }, "A checklist. DeputyGuard performs none of it in this build."),
      stepList(off.steps),
      h("h4", {}, "After retirement"),
      h("ul", { class: "unknowns", id: "destroy-note" }, card.actions.filter((x) => x.action === "destroy").map((x) => h("li", {}, h("strong", {}, `${x.label}: `), x.reason, " ",
        h("a", { id: "preview-destruction", href: link(`/destruction/new/${card.asset.id}`) }, "Open the disposal preview"))))),

    section("Disposal restrictions", limits.blocked ? count(limits.reasons.length, "reason") : "None recorded", limits.blocked,
      h("div", { id: "constraints" },
        limits.reasons.map((r) => h("div", { class: "verdict medium restriction" }, h("strong", {}, r.text),
          ` Ask: ${r.route}.`, r.reference ? [" Reference ", h("span", { class: "mono" }, r.reference), "."] : null)),
        h("p", { class: "muted small" }, limits.says)))),

    pane("evidence",
    h("h2", {}, "Evidence"),
    h("h3", {}, "Approval"),
    extRecord.approvalCard(card),
    h("h3", {}, "What each statement rests on"),
    h("div", { class: "card", id: "rests-on" }, table([
      { label: "Statement", cell: (s) => s.text },
      { label: "How firmly known", cell: (s) => extRecord.chip(s.known) },
      { label: "Evidence", cell: (s) => evidence(s.evidence) || h("span", { class: "muted" }, "No supporting record") },
    ], card.summary, "No statement is made about this system.")),
    section("Purpose, version and host", "what the systems list and the sources give", true,
      h("dl", { class: "kv" },
        h("dt", {}, "Purpose"), h("dd", {}, a.purpose ? flaggedName(a.purpose) : "Not recorded"),
        h("dt", {}, "Systems list"), h("dd", {}, a.declared_lifecycle ? `${REGISTER[a.declared_lifecycle] || words(a.declared_lifecycle)} since ${day(a.lifecycle_since)}` : "Not on your systems list",
          ` · risk class ${words(a.risk_class)} · review due ${a.review_due || "not set"}`),
        h("dt", {}, "Usage evidence"), h("dd", {}, `${a.usage.label}. ${a.usage.safe_decision}.`, a.usage.signals.length ? ` Signals: ${a.usage.signals.map(words).join(", ")}.` : "", evidence(a.usage.evidence))),
      card.runs_here.length ? card.runs_here.map((r) => [
        h("h4", {}, nmf(r.deployment.runtime), ` · ${r.deployment.environment === "prod" ? "production" : r.deployment.environment}`),
        h("dl", { class: "kv" },
          h("dt", {}, "Version"), h("dd", {}, r.deployment.revision_label || "Not recorded"),
          h("dt", {}, "Host"), h("dd", {}, h("span", { class: "mono" }, `${r.deployment.runtime.native.type} ${r.deployment.runtime.native.id}`),
            r.deployment.runtime.referenced_only ? " · never listed by a connected source" : ` · ${words(r.deployment.runtime.observed_state)}${r.deployment.runtime.state ? `, ${r.deployment.runtime.state}` : ""}`),
          h("dt", {}, "Tied to this system"), h("dd", {}, `${words(r.deployment.attribution.status)} (${r.deployment.attribution.basis.join(", ") || "no basis"})`)),
      ]) : h("p", { class: "muted" }, "No source shows where this system runs."))),

    pane("history",
    section("History", `${card.history.length} ${card.history.length === 1 ? "entry" : "entries"}`, true,
      h("p", { class: "muted small" }, "Each line says where it comes from: a source's report, a member's decision, a step of a case, or a person's entry."),
      extRecord.historyList(card, card.context.generated_at))),
    about(card.context));
  showPart();
  return page;
}

// --- application, departure preview, evidence --------------------------------------------------

async function viewProduct(id) {
  const [page, today] = await Promise.all([get("/v1/products"), get("/v1/findings")]);
  const p = page.products.find((x) => x.id === id);
  if (!p) throw new ApiError(404, "not_found", "Not found.");
  const finding = [...today.needs_decision, ...(today.baseline_review ? today.baseline_review.findings : [])].find((f) => f.id === p.finding_id);
  const reported = p.reported.reduce((sum, r) => sum + r.device_count, 0);
  // Who answers for the application: a name a member recorded, or nobody. Somebody who may name one can, here.
  const ownerPick = h("select", { id: "product-owner" }, options(page.people || [], "Nobody"));
  const owner = h("div", { class: "card", id: "product-owner-card" },
    h("p", {}, h("strong", {}, "Owner: "), p.owner && p.owner.name ? [flaggedName(p.owner.name), p.owner.state && p.owner.state !== "active" ? ` (${ROSTER[p.owner.state] || words(p.owner.state)})` : ""] : "Nobody named.",
      p.owner && p.owner.recorded ? [" ", h("span", { class: "muted small" }, recordedLine(p.owner.recorded, "Named"))] : null),
    h("p", { class: "muted small" }, "An owner of an application is a name on a record. They are not asked and nothing is sent."),
    page.can_assign_owner && (page.people || []).length ? h("div", { class: "row" }, field("product-owner", "Name as owner", ownerPick),
      recorder("product-owner-save", "Record the owner", false, () => ({ products: [p.id], ...(ownerPick.value ? { owner_id: ownerPick.value } : {}) }), "/v1/products/owners")) : null);
  return h("div", {},
    head(p.name, "One decision about the product. Its installations are listed underneath.", h("a", { href: link("/inventory/applications") }, "Inventory")),
    h("div", { class: "row" },
      [].concat(flaggedName(p.name)).slice(1),
      p.ai_capable ? tag("AI capable") : tag(p.match === "ambiguous" ? "Unclear match" : "Not in the AI catalog", "plain"),
      tag(`Approval: ${words(p.approval.status)}${p.approval.teams.length ? ` for ${p.approval.teams.join(", ")}` : ""}`, "plain"),
      p.new_since_baseline ? tag(`New since the first import (${day(p.appeared_at)})`, "medium") : tag("There at the first import", "plain"),
      p.current ? null : tag("Source out of date", "medium")),
    owner,
    finding ? [h("h2", {}, "Open review"), h("ul", { class: "queue plain" }, findingItem(finding))] : null,
    h("h2", {}, `Installed on ${count(p.installations.count, "named device")}`),
    p.installations.missing_unconfirmed ? h("p", { class: "muted" }, `${count(p.installations.missing_unconfirmed, "installation")} missing from the latest export. One export is not confirmation of removal.`) : null,
    table([
      { label: "Computer", cell: (d) => (d.name ? [flaggedName(d.name), h("div", { class: "muted small mono" }, d.device)] : h("span", { class: "mono" }, d.device)) },
      { label: "Main user", cell: (d) => (d.user ? flaggedName(d.user) : h("span", { class: "muted" }, "Not named by the list")) },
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
          { label: "Source", cell: (r) => flaggedName(r.source.label) }, { label: "Devices", num: true, cell: (r) => r.device_count },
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
  const [page, space, offboardings, members] = await Promise.all([get(`/v1/owners/${id}/impact`), workspace(),
    get("/v1/offboardings").then((found) => found.offboardings).catch(() => []), people().then((found) => found.list).catch(() => [])]);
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
    unusual(p.display_name) ? h("p", {}, unusual(p.display_name)) : null,
    extRecord.ownerBlocks(page, space, offboardings, members),

    h("dl", { class: "facts" },
      h("div", {}, h("dt", {}, "Staff ID"), h("dd", { class: "mono" }, p.person_id)),
      h("div", {}, h("dt", {}, "Team"), h("dd", {}, p.team || "Not recorded")),
      h("div", {}, h("dt", {}, "Transfer"), h("dd", { class: "num" }, page.totals.transfer)),
      h("div", {}, h("dt", {}, "Turn off"), h("dd", { class: "num" }, page.totals.retire)),
      h("div", {}, h("dt", {}, "Confirm first"), h("dd", { class: "num" }, page.totals.confirm))),

    page.same_name.length ? h("div", { class: "verdict medium" }, h("strong", {}, "Same name, different person"),
      page.same_name.map((o) => `${o.display_name} (${o.person_id}${o.team ? `, ${o.team}` : ""})`).join("; "), ". Systems below are matched by staff reference, never by name.") : null,

    page.shared_identities.length ? [h("h2", {}, "Do not turn off"), page.shared_identities.map((s) => {
      const names = s.consumers.map((c) => c.agent_name || c.agent_key || "something running that is on no systems list");
      return h("div", { class: "verdict high" },
        h("strong", {}, nm(s.identity)),
        `${names.join(" and ")} use this account${s.consumers_omitted ? `, and ${s.consumers_omitted} more outside your access` : ""}. Turning it off would affect ${names.length === 2 ? "both workflows" : "all of them"}. Remove one system's connection at most and leave the account in place.`);
    })] : null,

    h("h2", {}, "Systems tied to this person by staff reference"),
    page.assets.length ? page.assets.map((item) => {
      const [label, kind] = RECOMMENDED[item.recommended] || [words(item.recommended), ""];
      return h("div", { class: "card" },
        h("div", { class: "spread" },
          h("div", { class: "grow" },
            h("h3", {}, h("a", { href: link(`/asset/${item.asset.id}`) }, flaggedName(item.asset.display_name || item.asset.key))),
            h("p", { class: "muted" }, `Role: ${item.roles.map((r) => (ROLE[r] || r).toLowerCase()).join(", ")}. ${item.reason}`)),
          tag(label, kind)),
        item.successor_candidates.length ? h("p", {}, "Already named on it: ", item.successor_candidates.map((c) => `${c.name} (${(ROLE[c.role] || c.role).toLowerCase()}, ${(ROSTER[c.roster_status] || words(c.roster_status)).toLowerCase()})`).join("; "), ".") : null,
        stepList(item.steps),
        item.unknowns.length ? [h("h4", { class: "muted small" }, "Not known"), h("ul", { class: "unknowns" }, item.unknowns.map((u) => h("li", {}, u)))] : null);
    }) : h("p", { class: "empty" }, "No system names this person by staff reference."),

    page.possible_matches.length ? [h("h2", {}, "Name matches only"),
      h("p", { class: "muted" }, "These systems name someone with this name and give no staff reference. A matching name is a possibility, not ownership."),
      table([{ label: "System", cell: (m) => h("a", { href: link(`/asset/${m.asset.id}`) }, flaggedName(m.asset.display_name || m.asset.key)) }, { label: "Role named", cell: (m) => (ROLE[m.role] || words(m.role)) }], page.possible_matches)] : null,

    page.unattributed_activity.length ? [h("h2", {}, "Activity that belongs to no one system"), page.unattributed_activity.map((r) => h("div", { class: "verdict medium" },
      h("strong", {}, r.subjects.map(nm).join(" → ")), r.summary, ` Could be: ${r.candidates.map((c) => c.display_name || c.key).join(", ")}.`, evidence(r.evidence)))] : null,
    about(page.context));
}

async function viewEvidence(id) {
  const e = await get(`/v1/evidence/${id}`);
  const party = (x) => (x ? [flaggedName(x.display_name || (x.native ? x.native.id : x.id) || ""), x.native ? ` (${x.native.type})` : ` (${x.type})`] : "None");
  const back = state.previous && state.previous !== location.hash ? state.previous : link("/today");
  const reference = e.source_reference;
  return h("div", {},
    head("Evidence record", "Metadata only. The source's content is never stored here.", h("a", { href: back }, "Back to where you were")),
    h("div", { class: "card" }, h("dl", { class: "kv" },
      h("dt", {}, "Source"), h("dd", {}, flaggedName(e.source.label), ` (${e.source.connector})`),
      h("dt", {}, "How firmly known"), h("dd", {}, extRecord.chip(e.known) || "Not known"),
      h("dt", {}, "Kind"), h("dd", {}, words(e.kind), e.basis ? ` · ${e.basis}` : ""),
      h("dt", {}, "Occurred"), h("dd", {}, when(e.occurred_at)),
      h("dt", {}, "Received"), h("dd", {}, when(e.received_at)),
      h("dt", {}, "Subject"), h("dd", {}, party(e.subject)),
      h("dt", {}, "Object"), h("dd", {}, party(e.object)),
      h("dt", {}, "Action and result"), h("dd", {}, `${words(e.action) || "none"} · ${words(e.result) || "none"}`),
      h("dt", {}, "Details"), h("dd", {}, Object.keys(e.details).length ? Object.entries(e.details).map(([k, v]) => h("div", {}, `${words(k)}: ${Array.isArray(v) ? v.join(", ") : typeof v === "object" && v !== null ? JSON.stringify(v) : v}`)) : "None"),
      h("dt", {}, "Still current"), h("dd", {}, tag(words(e.freshness.status), e.freshness.status === "current" ? "ok" : "medium"), ` source is ${SOURCE[e.freshness.source_status] ? SOURCE[e.freshness.source_status].toLowerCase() : words(e.freshness.source_status)}`, e.superseded_by ? " · a corrected version exists" : "", e.conflict_reported ? " · a conflicting copy was rejected" : ""),
      h("dt", {}, "Never stored"), h("dd", {}, e.redaction.withheld.map(words).join(", ")),
      // The reference is the row's place in the extract. Whoever keeps or audits the records may read it.
      h("dt", {}, "Source reference"), h("dd", { id: "source-reference" }, reference.status === "available"
        ? [h("span", { class: "mono" }, `${reference.run_id} / ${reference.event_id} v${reference.event_version}`), h("div", { class: "muted small" }, "The import it arrived in, the row's own identifier and its version.")]
        : "Not shown to this sign-in. The compliance officer and the internal auditor of a workspace can read it."),
      h("dt", {}, "Record"), h("dd", { class: "mono" }, e.id),
      h("dt", {}, "Digest"), h("dd", { class: "mono" }, e.payload_digest))),
    extRecord.provenanceCard(e));
}

// --- access requests ---------------------------------------------------------------------------
//
// Three records, never merged: what was asked for, what a reviewer who is not the requester allowed,
// and what a source lists today. A control is drawn only where the server says this caller can use it.

const REQUEST_STATE = {
  draft: ["Draft", "plain"], in_review: ["In review", "medium"], approved: ["Approved", "ok"], rejected: ["Rejected", "plain"],
  changes_requested: ["Sent back", "medium"], withdrawn: ["Withdrawn", "plain"], invalidated: ["Invalidated", "high"], expired: ["Expired", "medium"],
};
const ACTUAL = {
  not_in_place: ["Not in place", "plain"], in_place: ["In place as approved", "ok"], partly_in_place: ["Partly in place", "medium"],
  broader_than_approved: ["More than approved", "high"], in_place_without_approval: ["In place without approval", "high"],
  still_in_place_after_expiry: ["Still in place after expiry", "high"], unknown: ["Not known", "medium"],
};
const SENSITIVITY = { unknown: "Not known", public: "Public", internal: "Internal", confidential: "Confidential", restricted: "Restricted" };
const OPERATION = { read: "Read", write: "Write", delete: "Remove records", send: "Send" };
const ops = (items) => (items.length ? list(items.map((o) => (OPERATION[o] || cap(words(o))).toLowerCase())) : "nothing");
const person = (p, none) => (p ? `${p.name || "Someone not on the roster"} (${(ROSTER[p.roster_status] || words(p.roster_status)).toLowerCase()})` : none);

function requestGate(note) {
  return h("div", { class: "card", id: "plan-gate" },
    h("h3", {}, "Access requests: not part of this workspace's plan"),
    h("p", {}, note),
    h("p", { class: "muted small" }, "Plans here are sample records. Nothing is charged, and no plan hides a warning, a source gap, an export or anything already recorded."));
}

// Requests opens on what waits on the person signed in. Each list keeps an address of its own, and every list
// stays on the page whichever is in view, so a search of the page finds a case under any of them.
const REQUEST_LISTS = [["waiting", "Waiting on you"], ["access", "Access requests"], ["service", "Out of service"], ["retirement", "Retirement"], ["disposal", "Disposal"]];
async function viewRequests(tab) {
  const [page, cases, retirements, destructions, desk] = await Promise.all([get("/v1/access-requests"), get("/v1/quarantines"), get("/v1/retirements"), get("/v1/destructions"),
    kit.slot("casesDesk")]);
  const current = REQUEST_LISTS.some(([key]) => key === tab) ? tab : "waiting";
  const counts = { access: page.requests.length, service: cases.cases.length, retirement: retirements.cases.length, disposal: destructions.cases.length };
  const panel = (key, ...children) => h("div", { class: "tab-panel", id: `panel-${key}`, hidden: key !== current }, children);
  return h("div", {},
    head("Requests", "What waits on you comes first. Then what was asked for, what a reviewer allowed and what a source lists as in place. The three are kept apart."),
    page.plan_note ? requestGate(page.plan_note) : null,
    h("div", { class: "tabs", role: "navigation", "aria-label": "Lists of requests", id: "request-tabs" },
      REQUEST_LISTS.map(([key, label]) => h("a", { href: link(key === "waiting" ? "/requests" : `/requests/${key}`), "aria-current": key === current ? "page" : null },
        key in counts ? `${label} (${counts[key]})` : label))),
    page.can_propose ? h("p", {}, h("a", { class: "next", id: "new-request", href: link("/requests/new") }, "Draft a request")) : null,
    panel("waiting", desk),
    panel("access",
      table([
        { label: "System", cell: (r) => h("a", { href: link(`/requests/${r.id}`) }, r.asset.name || "Unnamed") },
        { label: "Resource", cell: (r) => r.resource },
        { label: "Requested", cell: (r) => ops(r.requested) },
        { label: "Approved", cell: (r) => (r.approved ? ops(r.approved) : h("span", { class: "muted" }, "Nothing")) },
        { label: "Actual", cell: (r) => [tag(...(ACTUAL[r.actual_status] || [words(r.actual_status), ""])), r.actual.length ? h("div", { class: "muted small" }, `listed: ${ops(r.actual)}`) : null] },
        { label: "State", cell: (r) => tag(...(REQUEST_STATE[r.state] || [words(r.state), ""])) },
        { label: "Ends", cell: (r) => r.expires_on },
        { label: "Asked by", cell: (r) => `${r.requested_by} · ${day(r.requested_at)}` },
      ], page.requests, page.can_propose
        ? "No access request has been recorded in this workspace yet."
        : "No access request has been recorded in this workspace. This sign-in cannot draft one."),
      h("p", { class: "muted small" }, "A request asks for access and grants none. An approval is a record of a decision. Only a source's own listing shows what is in place, and listed is not the same as used.")),
    panel("service",
      h("h2", { id: "cases" }, "Out of service (quarantine) cases"),
      h("p", { class: "muted small" }, "Taking a system out of service without removing it. A case lists what has to stop and reads each check from its own system. ", cases.simulation),
      caseRows(cases.cases, cases.can_request
        ? "No out-of-service case has been opened in this workspace. Open one from a system's own page."
        : "No out-of-service case has been opened in this workspace.")),
    panel("retirement",
      h("h2", { id: "retirements" }, "Retirement cases"),
      h("p", { class: "muted small" }, "Ending an automation for good. A case lists what has to end and what it leaves behind, and reads each check from its own system. ", retirements.simulation),
      retirementRows(retirements.cases, retirements.can_request
        ? "No retirement case has been drafted in this workspace. Draft one from a system's record."
        : "No retirement case has been drafted in this workspace.")),
    panel("disposal",
      h("h2", { id: "destructions" }, "Disposal cases"),
      h("p", { class: "muted small" }, "Planning the disposal of what a retired automation leaves behind. A case is a disposal list, a clearance by someone else, proposed tasks and proof of disposal from each system. ", destructions.simulation),
      destructionRows(destructions.cases, destructions.can_request
        ? "No disposal case has been drafted in this workspace. Draft one from a retirement case, once it is verified."
        : "No disposal case has been drafted in this workspace."),
      casePlanNote(destructions.plan_note)),
    about(page.context));
}

async function viewRequestNew() {
  const space = await workspace();
  const crumbs = h("a", { href: link("/requests") }, "Requests");
  if (!space.operations.includes("access_propose")) {
    return h("div", {}, head("Draft a request", null, crumbs),
      space.plan.includes.approvals
        ? h("p", { class: "empty" }, "This sign-in cannot draft an access request.")
        : requestGate("Access requests and approvals are part of the Professional plan. Requests already recorded stay readable, and new access is shown on the Workbench on every plan."));
  }
  const [assets, owners] = await Promise.all([get("/v1/agents", { limit: 200 }), get("/v1/owners")]);
  const registered = assets.agents.filter((a) => a.key && a.lifecycle === "registered");
  const people = owners.owners.filter((p) => p.roster_status === "active" || p.roster_status === "on_leave").map((p) => ({ id: p.id, name: p.display_name }));
  if (!registered.length || !people.length) {
    return h("div", {}, head("Draft a request", null, crumbs),
      h("p", { class: "empty" }, "A request names a system on your systems list and people on the current roster. Bring in a staff roster and a systems list first."),
      h("p", {}, h("a", { class: "next quiet", href: link("/preview") }, "Preview and bring in a file")));
  }
  const wanted = state.query.get("asset");
  const asset = h("select", { id: "req-asset" }, registered.map((a) => h("option", { value: a.id, selected: a.id === wanted }, `${a.display_name || a.key} · ${a.key}`)));
  const text = (id, max) => h("input", { type: "text", id, maxlength: String(max), autocomplete: "off" });
  const resource = text("req-resource", 128);
  const resourceName = text("req-resource-name", 200);
  const purpose = text("req-purpose", 500);
  const exit = text("req-exit", 300);
  const narrower = text("req-narrower", 300);
  const expires = h("input", { type: "date", id: "req-expires" });
  const sensitivity = h("select", { id: "req-sensitivity" }, Object.entries(SENSITIVITY).map(([value, label]) => h("option", { value }, label)));
  const boxes = Object.entries(OPERATION).map(([value, label]) => {
    const box = h("input", { type: "checkbox", id: `req-op-${value}`, value });
    return { box, node: h("label", { for: `req-op-${value}` }, box, ` ${label}`) };
  });
  const owner = h("select", { id: "req-owner" }, options(people, "The system's accountable owner"));
  const backup = h("select", { id: "req-backup" }, options(people, "Nobody"));
  const verifier = h("select", { id: "req-verifier" }, options(people));
  // One key for this form, so pressing twice, or a retry after a lost answer, stores one draft.
  const key = `console-${Array.from(crypto.getRandomValues(new Uint8Array(10)), (b) => b.toString(16).padStart(2, "0")).join("")}`;
  const build = () => {
    const payload = { operation_key: key, asset_id: asset.value, resource: resource.value.trim(), operations: boxes.filter((b) => b.box.checked).map((b) => b.box.value),
      purpose: purpose.value, data_sensitivity: sensitivity.value, expires_on: expires.value, verifier_id: verifier.value, exit_action: exit.value };
    if (resourceName.value.trim()) payload.resource_name = resourceName.value;
    if (narrower.value.trim()) payload.narrower_reason = narrower.value;
    if (owner.value) payload.owner_id = owner.value;
    if (backup.value) payload.backup_id = backup.value;
    return payload;
  };
  const opened = (made) => { location.hash = link(`/requests/${made.id}`); };
  return h("div", {},
    head("Draft a request", "For one system to do named things to one resource, for a stated time. A draft asks nobody for anything and changes no access.", crumbs),
    h("div", { class: "card", id: "request-form" },
      field("req-asset", "System, from the systems list", asset),
      field("req-resource", "Resource: the granting system's own identifier for it", resource),
      field("req-resource-name", "What people call it (optional)", resourceName),
      h("fieldset", { class: "field" }, h("legend", {}, "What it needs to do there"), h("div", { class: "row" }, boxes.map((b) => b.node))),
      field("req-purpose", "Why it needs this, in a sentence or two", purpose),
      field("req-sensitivity", "How sensitive the data there is", sensitivity),
      field("req-narrower", "Why narrower access would not do (optional; a reviewer will ask if it can change, remove or send)", narrower),
      field("req-expires", "Ends on, within a year. Access with no end date is not something a reviewer can approve.", expires),
      field("req-owner", "Accountable owner", owner),
      field("req-backup", "Backup owner (optional)", backup),
      field("req-verifier", "Who will confirm that the access is gone again", verifier),
      field("req-exit", "How to disconnect it: what removes this access again", exit),
      h("p", { class: "muted small" }, "Describe the access. Never paste a password, a key or a token: a request that looks like it carries one is refused."),
      h("div", { class: "row" }, recorder("save-draft", "Save draft", true, build, "/v1/access-requests", opened))));
}

async function viewRequest(id) {
  const r = await get(`/v1/access-requests/${id}`);
  const base = `/v1/access-requests/${r.id}`;
  const expected = () => ({ expected_revision: r.revision });
  const requested = r.requested;
  const controls = [];
  if (r.can.submit) {
    controls.push(h("div", { class: "card", id: "submit" },
      h("p", { class: "muted" }, "Sending it for review records what the system can do at this moment. A material change after that invalidates the request, and someone other than you decides it."),
      h("div", { class: "row" }, recorder("submit-request", "Send for review", true, expected, `${base}/submit`))));
  }
  if (r.can.decide) {
    const boxes = requested.operations.map((o) => {
      const box = h("input", { type: "checkbox", id: `allow-${o}`, value: o, checked: true });
      return { box, node: h("label", { for: `allow-${o}` }, box, ` ${OPERATION[o] || cap(words(o))}`) };
    });
    const note = h("input", { type: "text", id: "decide-note", maxlength: "300", autocomplete: "off" });
    const decided = (decision) => () => {
      const payload = { expected_revision: r.revision, decision };
      const allowed = boxes.filter((b) => b.box.checked).map((b) => b.box.value);
      if (decision === "approve" && allowed.length !== boxes.length) payload.operations = allowed;
      if (note.value.trim()) payload.note = note.value;
      return payload;
    };
    controls.push(h("div", { class: "card", id: "decide" },
      h("h3", {}, "Your decision"),
      h("p", { class: "muted" }, "An approval can cover what was asked for or less, never more. It records a decision. It puts nothing in place and is never evidence that access exists."),
      h("fieldset", { class: "field" }, h("legend", {}, "Allow"), h("div", { class: "row" }, boxes.map((b) => b.node))),
      field("decide-note", "Why (needed to reject or to send back)", note),
      h("div", { class: "row" }, recorder("approve-request", "Approve", true, decided("approve"), `${base}/decision`),
        recorder("send-back-request", "Send back for changes", false, decided("request_changes"), `${base}/decision`),
        recorder("reject-request", "Reject", false, decided("reject"), `${base}/decision`))));
  } else if (r.state === "in_review") {
    controls.push(h("p", { class: "muted", id: "awaiting-reviewer" }, `Waiting for a reviewer. ${r.evaluation.needs} The person who asked can never decide it, whatever role they hold.`));
  }
  if (r.can.withdraw) {
    controls.push(h("div", { class: "row", id: "withdraw" }, recorder("withdraw-request", "Withdraw this request", false, expected, `${base}/withdraw`),
      h("span", { class: "muted small" }, "Closes it here. A withdrawn approval covers nothing from then on, and no access is removed by it.")));
  }
  const a = r.actual;
  const e = r.evaluation;
  return h("div", {},
    head(`Access request: ${r.asset.name || "a system"}`, r.purpose, h("a", { href: link("/requests") }, "Requests")),
    h("div", { class: "row" },
      h("span", { id: "request-state", class: `tag ${(REQUEST_STATE[r.state] || ["", ""])[1]}` }, (REQUEST_STATE[r.state] || [words(r.state)])[0]),
      e.material ? tag("Material: it can change, remove, send or reach sensitive data", "medium") : tag("Read only, not sensitive", "plain"),
      tag(`Ends ${requested.expires_on}`, "plain"), r.replayed ? tag("Already recorded: nothing new was stored", "plain") : null),
    h("p", { class: "muted small" }, asOf(r.context)),
    r.invalidated ? h("div", { class: "verdict high", id: "invalidated" }, h("strong", {}, `Invalidated on ${day(r.invalidated.at)}`),
      r.invalidated.reasons.join(" "), " The reviewer was not shown that access, so this request cannot be decided or relied on. Review the new access first, then draft the request again if it is still needed.") : null,

    h("div", { class: "three", id: "three" },
      h("div", { class: "card" }, h("h3", {}, "Requested"),
        h("p", {}, h("strong", {}, cap(ops(requested.operations))), ` on ${r.resource.name}, until ${requested.expires_on}.`),
        h("p", { class: "muted small" }, `Asked by ${requested.by} on ${day(requested.at)}${requested.client === "mcp" ? ", through an assistant, as a draft" : ""}.`)),
      h("div", { class: "card" }, h("h3", {}, "Approved"),
        r.approved
          ? [h("p", {}, h("strong", {}, cap(ops(r.approved.operations))), ` until ${r.approved.until}.`),
            h("p", { class: "muted small" }, "Decided by ", h("span", { id: "approved-by" }, r.approved.by), ` on ${day(r.approved.at)}.`, r.approved.note ? ` Note: ${r.approved.note}` : ""),
            h("p", { class: "muted small" }, "A record of a decision. It granted nothing.")]
          : h("p", { class: "muted" }, "Nothing has been approved.")),
      h("div", { class: "card" }, h("h3", {}, "Actual"),
        h("p", { id: "actual-statement" }, a.statement),
        h("p", { class: "muted small" }, a.operations.length ? `A source lists: ${ops(a.operations)}.` : "No source lists this system on this resource.",
          a.source ? ` Source: ${a.source}${a.as_of ? `, reaching ${when(a.as_of)}` : ""}.` : "",
          a.in_use.length ? ` Seen in use: ${ops(a.in_use)}.` : " No use is on record. Listed is not the same as used."),
        evidence(a.evidence))),

    controls,

    h("h2", {}, "What it asks, beside what the system already has"),
    h("div", { class: "card" }, h("dl", { class: "kv" },
      h("dt", {}, "New with this request"), h("dd", {}, e.additional.length ? cap(ops(e.additional)) : "Nothing it does not already hold"),
      h("dt", {}, "Already held"), h("dd", {}, e.already_held.length ? cap(ops(e.already_held)) : "None of it"),
      h("dt", {}, "Others on this resource"), h("dd", {}, e.shared_with.length ? list(e.shared_with) : "No other system known"),
      h("dt", {}, "Needs"), h("dd", {}, e.needs)),
      e.notes.length ? h("ul", { class: "unknowns" }, e.notes.map((n) => h("li", {}, n))) : null),

    h("h2", {}, "The request"),
    h("div", { class: "card" }, h("dl", { class: "kv" },
      h("dt", {}, "System"), h("dd", {}, r.asset.id && ID.test(r.asset.id) ? h("a", { href: link(`/asset/${r.asset.id}`) }, r.asset.name) : (r.asset.name || "Not in view")),
      h("dt", {}, "Resource"), h("dd", {}, r.resource.name, " ", h("span", { class: "mono" }, r.resource.ref),
        r.resource.known ? "" : [" ", tag("Not listed by a connected source", "medium")], r.resource.external ? [" ", tag("Outside the company", "medium")] : null),
      h("dt", {}, "Data sensitivity"), h("dd", {}, SENSITIVITY[r.data_sensitivity] || words(r.data_sensitivity)),
      h("dt", {}, "Why not narrower"), h("dd", {}, r.narrower_reason || "Not stated"),
      h("dt", {}, "Accountable owner"), h("dd", {}, person(r.owner, "Nobody named")),
      h("dt", {}, "Backup owner"), h("dd", {}, person(r.backup, "Nobody named")),
      h("dt", {}, "Confirms removal"), h("dd", {}, person(r.verifier, "Nobody named")),
      h("dt", {}, "How to disconnect it"), h("dd", {}, r.exit_action))),

    h("h2", {}, "History"),
    h("ul", { class: "timeline" }, r.history.map((line) => h("li", {}, h("time", { datetime: line.at }, when(line.at)), h("div", {}, line.text, h("span", { class: "muted small" }, ` · ${line.by}`))))),
    about(r.context));
}

// --- quarantine cases --------------------------------------------------------------------------
//
// A case is a record in this workspace. The console never contains anything: it shows what would have to
// stop, records who a change was handed to, and reads each check from what its own system reported.

const CASE_STATE = { draft: ["Draft", "medium"], open: ["Open", "plain"], released: ["Released", "ok"], closed: ["Closed", "plain"] };
const OPERATING = { active: ["In service", "plain"], restricted: ["Restricted", "medium"], quarantined: ["Out of service", "ok"] };
const ASSURANCE = {
  unknown: ["Nothing confirmed", "medium"], partial: ["Partly confirmed", "medium"], verified_in_scope: ["Confirmed for the checks in its plan", "ok"],
  stale: ["Evidence out of date", "medium"], contradicted: ["Contradicted", "high"], not_verified: ["Not independently verified", "medium"],
};
const DISPOSITION = { undecided: "No decision yet", release_proposed: "Release proposed", retention_required: "Something has to be kept" };
const CHECK_STATE = {
  verified: ["Confirmed", "ok"], reported: ["Reported", "plain"], open: ["Open", "medium"], stale: ["Out of date", "medium"],
  unknown: ["Cannot be read", "medium"], contradicted: ["Contradicted", "high"],
};
const HANDOFF = {
  not_started: "Nothing is handed off until the plan is confirmed.", open_native_control: "Not handed off yet.",
  change_requested: "Handed off. No answer recorded.", provider_acknowledged: "Acknowledged. An acknowledgment is not a report of the result.",
  uncertain: "No response, so the outcome is not known. Read the current state before asking again.", verified: "",
};
const CASE_NOTE = {
  contradicted: ["Contradicted", "high"], collateral_impact: ["Another service affected", "high"], overdue: ["Review overdue", "high"],
  draft: ["Draft", "medium"], not_verified: ["Not yet confirmed", "medium"], release_proposed: ["Release proposed", "medium"],
  verified: ["Confirmed for the checks in its plan", "ok"],
};
const OUTCOME = { completed_reconciled: "Completed and reconciled", canceled: "Cancelled", held_for_review: "Held for review", handed_to_substitute: "Handed to a substitute" };
const EFFECT = { pause: "Pause", block: "Block", restrict: "Restrict", detach: "Detach", protect: "Protect", reconcile: "Reconcile", check: "Check" };
const READING_COLUMNS = {
  control: ["check", "control", "check ref", "ref"], source: ["source", "system", "reported by"], kind: ["kind", "type"],
  result: ["result", "state", "reading"], occurred_at: ["occurred at", "occurred", "as of", "time"],
  covers_through: ["covers through", "covers up to", "complete through"], until: ["until", "review on", "recheck on"],
  attributed: ["attributed", "attributed to it"], item: ["item", "subject"],
};
const newKey = () => `console-${Array.from(crypto.getRandomValues(new Uint8Array(10)), (b) => b.toString(16).padStart(2, "0")).join("")}`;
const pair = (map, code) => map[code] || [cap(words(code)), ""];
const roster = (owners) => owners.owners.filter((p) => p.roster_status === "active" || p.roster_status === "on_leave").map((p) => ({ id: p.id, name: p.display_name }));

function casePlanNote(note) {
  return note ? h("p", { class: "muted small", id: "case-plan-note" }, note, " Plans here are sample records. Nothing is charged.") : null;
}

async function viewQuarantineNew(id) {
  const page = await get(`/v1/assets/${id}/quarantine-preview`);
  const name = page.asset.name || "this system";
  const open = page.open_case ? fromConsole(page.open_case.console) : null;
  let form = null;
  if (page.can_request && !page.open_case) {
    const people = roster(await get("/v1/owners"));
    const mode = h("select", { id: "case-mode" }, h("option", { value: "planned" }, "Planned: reviewed on a date you set"), h("option", { value: "emergency" }, "Emergency: reviewed within the hour, by a named person"));
    const reason = h("input", { type: "text", id: "case-reason", maxlength: "400", autocomplete: "off" });
    const owner = h("select", { id: "case-owner" }, options(people, "Its accountable owner"));
    const review = h("input", { type: "date", id: "case-review" });
    const reviewer = h("select", { id: "case-reviewer" }, options(people, "Choose a person"));
    const cycle = h("input", { type: "text", id: "case-cycle", maxlength: "160", autocomplete: "off" });
    const planned = field("case-review", "Review on (default: seven days from now). Nothing is released or removed when the date passes.", review);
    const emergency = field("case-reviewer", "Who reviews this afterwards", reviewer);
    emergency.hidden = true;
    mode.addEventListener("change", () => { planned.hidden = mode.value !== "planned"; emergency.hidden = mode.value !== "emergency"; });
    const key = newKey();
    // Where a source tells deployments apart a case may cover one of them, and a template fills in a review
    // date and how often fresh reports are asked for. Neither decides anything.
    const [scope, templates] = await Promise.all([kit.slot("deploymentChoice", page.asset.id), kit.slot("caseTemplates")]);
    if (templates) templates.pick.addEventListener("change", () => {
      const chosen = templates.page.templates.find((t) => t.key === templates.pick.value);
      templates.says.textContent = chosen ? chosen.says : templates.page.says;
      if (chosen) { review.value = chosen.review_on; cycle.value = chosen.cycle; }
    });
    const saved = h("span", { class: "muted small", role: "status" });
    const save = h("button", { type: "button", id: "save-case", class: "primary" }, "Save draft case");
    save.addEventListener("click", async () => {
      saved.textContent = "Recording.";
      try {
        const payload = build();
        const one = scope && scope.pick ? scope.pick.value : "";
        if (one) { delete payload.asset_id; payload.deployment_id = one; }
        const made = await send(one ? `/v1/assets/${page.asset.id}/deployment-cases` : "/v1/quarantines", payload);
        location.hash = link(`/quarantine/${made.id}`);
      } catch (error) {
        saved.textContent = `Not recorded: ${error.message}`;
      }
    });
    const build = () => {
      const payload = { operation_key: key, asset_id: page.asset.id, mode: mode.value, reason: reason.value };
      if (owner.value) payload.decision_owner_id = owner.value;
      if (mode.value === "planned" && review.value) payload.review_on = review.value;
      if (mode.value === "emergency" && reviewer.value) payload.retrospective_reviewer_id = reviewer.value;
      if (cycle.value.trim()) payload.expected_cycle = cycle.value;
      return payload;
    };
    form = [h("h2", {}, "Draft a case"),
      h("div", { class: "card", id: "case-form" },
        h("p", { class: "muted" }, "A draft freezes the list of checks above and hands nothing off. You confirm the plan on the next screen."),
        scope ? scope.node : null,
        templates ? templates.node : null,
        field("case-mode", "Mode", mode),
        field("case-reason", "Why it is being taken out of service, in a sentence or two", reason),
        field("case-owner", "Who decides what happens to it", owner),
        planned, emergency,
        field("case-cycle", "The business cycle that would show whether it is still needed (optional)", cycle),
        h("p", { class: "muted small" }, "Describe the reason. Never paste a password, a key or a token: a case that looks like it carries one is refused."),
        h("div", { class: "row" }, save, saved))];
  }
  const stop = page.stop_now;
  return h("div", {},
    head(`Out-of-service preview: ${name}`, "What stopping it would involve, before anything is decided. Asking records nothing and changes nothing.",
      ID.test(page.asset.id) ? h("a", { href: link(`/asset/${page.asset.id}`) }, name) : null),
    h("p", { class: "muted small" }, page.simulation),
    open ? h("div", { class: "verdict medium", id: "open-case" }, h("strong", {}, "A case is already open on this system"),
      h("a", { href: open }, `${page.open_case.number}: ${page.open_case.headline}`)) : null,
    h("div", { class: "four", id: "preview-panels" },
      h("div", { class: "card" }, h("h3", {}, "Stop now"),
        stop.length ? h("ul", { class: "steps" }, stop.map((s) => h("li", {}, h("strong", {}, s.label), h("div", {}, s.native_control),
          h("div", { class: "muted small" }, `${EFFECT[s.effect] || cap(words(s.effect))} · changed by ${s.who_can_change_it} · confirmed by ${s.confirmed_by}`),
          h("div", { class: "muted small" }, `To reverse: ${s.how_to_reverse}`),
          s.hold_note ? h("div", { class: "hold-note" }, s.hold_note) : null)))
          : h("p", { class: "muted" }, "No source shows anything to stop.")),
      h("div", { class: "card" }, h("h3", {}, "Preserve"),
        h("ul", { class: "unknowns" }, page.preserve.map((p) => h("li", {}, p)))),
      h("div", { class: "card", id: "preview-affected" }, h("h3", {}, "Other services affected"),
        page.other_services_affected.length
          ? page.other_services_affected.map((a) => h("div", { class: "verdict medium" }, h("strong", {}, a.name), a.because))
          : h("p", { class: "muted" }, "No other system is known to depend on what this one is connected to. Coverage limits apply.")),
      h("div", { class: "card" }, h("h3", {}, "Cannot verify yet"),
        page.cannot_verify_yet.length
          ? h("ul", { class: "unknowns" }, page.cannot_verify_yet.map((c) => h("li", {}, h("strong", {}, `${c.label}: `), c.why)))
          : h("p", { class: "muted" }, "Every check has a system that can confirm it. Reports still have to arrive."))),
    h("h2", {}, "Checks a case would have to confirm"),
    table([
      { label: "Ref", cell: (c) => h("span", { class: "mono" }, c.ref) },
      { label: "Check", cell: (c) => c.label },
      { label: "Confirmed by", cell: (c) => c.confirmed_by },
    ], page.required_checks, "Nothing to check."),
    h("p", { class: "muted small" }, "A check counts only from a current report by the system named for it. A request, an acknowledgment and a person's own word never count."),
    h("h2", {}, "Not authorized from here"),
    h("ul", { class: "unknowns" }, page.not_authorized_here.map((n) => h("li", {}, n))),
    casePlanNote(page.plan_note),
    form,
    about(page.context));
}

function caseRows(cases, emptyText) {
  return table([
    { label: "Case", cell: (c) => h("a", { href: link(`/quarantine/${c.id}`) }, c.number) },
    { label: "System", cell: (c) => [c.asset.name || "A system with no name", c.deployment ? h("div", { class: "muted small" }, `One place it runs: ${c.deployment}`) : null] },
    { label: "State", cell: (c) => tag(...pair(CASE_STATE, c.state)) },
    { label: "Where it stands", cell: (c) => [c.headline, c.waits_on ? h("div", { class: "muted small" }, c.waits_on) : null] },
    { label: "Review", cell: (c) => [c.review_on || day(c.review_due), c.overdue ? [" ", tag("Overdue", "high")] : null] },
  ], cases, emptyText);
}

const READINGS = {
  title: "Import reports", noun: "report", file: "Reports file", columns: READING_COLUMNS, lists: [], endpoint: "reports", named: true,
  lede: "A CSV of what each system reported: Check, Source, Result and Occurred at, with Kind, Covers through, Until, Attributed and Item where they apply. A report counts for a check only when its source is the system named for that check. The file's name and who brought it in are kept with each report.",
  taken: "When these reports were taken (ISO 8601, UTC). Not later than now.",
};

const SAFE_FILE = /^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,119}$/;
// Readings and receipts come from a file the operator chose. It is read in this page and sent only when Import
// is pressed.
function readingsCard(c, base, kind = READINGS) {
  const input = h("input", { type: "file", id: "readings-file", accept: ".csv,text/csv" });
  const collected = h("input", { type: "text", id: "readings-collected", maxlength: "40", autocomplete: "off", placeholder: "2026-12-28T14:15:00Z" });
  const output = h("div", { class: "stack", id: "readings-preview", role: "status", "aria-live": "polite" });
  input.addEventListener("change", async () => {
    const file = input.files[0];
    if (!file) return;
    if (file.size > FILE_LIMIT) { output.replaceChildren(h("p", { class: "error" }, "That file is larger than this build reads (5 MB). Nothing was read or sent.")); return; }
    const parsed = parseCsv(await file.text());
    const normal = (v) => String(v).toLowerCase().replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();
    const at = {};
    for (const [name, names] of Object.entries(kind.columns)) {
      const index = parsed.headers.findIndex((header) => names.includes(normal(header)));
      if (index >= 0) at[name] = index;
    }
    const stamp = parsed.headers.findIndex((header) => ["collected at", "collected", "report time"].includes(normal(header)));
    const missing = ["source", "result", "occurred_at"].filter((name) => !(name in at));
    if (missing.length || !parsed.rows.length) {
      output.replaceChildren(h("p", { class: "error" }, missing.length
        ? `This file has no column for ${list(missing.map(words))}. Nothing was sent.` : "This file has no rows. Nothing was sent."));
      return;
    }
    const rows = parsed.rows.map((cells) => {
      const row = {};
      for (const [name, index] of Object.entries(at)) {
        const cell = (cells[index] || "").trim();
        if (cell !== "") row[name] = kind.lists.includes(name) ? cell.split(/[;\s]+/).filter(Boolean) : cell;
      }
      return row;
    });
    if (stamp >= 0 && !collected.value) collected.value = parsed.rows.map((cells) => (cells[stamp] || "").trim()).filter(Boolean).sort().pop() || "";
    const status = h("span", { class: "muted small", role: "status" });
    const button = h("button", { type: "button", class: "primary", id: "import-readings" }, `Import ${count(rows.length, kind.noun, kind.nouns)}`);
    button.addEventListener("click", async () => {
      status.textContent = "Importing.";
      try {
        const body = { collected_at: collected.value.trim(), rows };
        // A name this build can store is kept with the reports. Any other is left out, and the import still goes in.
        if (kind.named && SAFE_FILE.test(file.name) && !file.name.includes("..")) body.file_name = file.name;
        const made = await send(`${base}/${kind.endpoint || "readings"}`, body);
        const refused = made.rejected.map((r) => `row ${r.row} (${words(r.reason)})`);
        state.caseNote = { id: c.id, text: `${made.status === "replayed" ? "Already imported: nothing new was stored." : `${count(made.accepted, kind.noun, kind.nouns)} imported.`}`
          + (refused.length ? ` Not taken: ${list(refused)}.` : "") };
        render();
      } catch (error) {
        status.textContent = `Not imported: ${error.message}`;
      }
    });
    output.replaceChildren(
      table([
        ...(kind.target
          ? [{ label: "Target", cell: (r) => r.item || "" }, { label: "Source", cell: (r) => r.source || "" }, { label: "Kind", cell: (r) => r.kind || "state" },
            { label: "Result", cell: (r) => r.result || "" }, { label: "Occurred", cell: (r) => r.occurred_at || "" }, { label: "Reference", cell: (r) => r.ref || "" },
            { label: "Until", cell: (r) => r.until || "" }]
          : [{ label: "Check", cell: (r) => r.control || "" }, { label: "Source", cell: (r) => r.source || "" }, { label: "Kind", cell: (r) => r.kind || "state" },
            { label: "Result", cell: (r) => r.result || "" }, { label: "Occurred", cell: (r) => r.occurred_at || "" }, { label: "Covers through", cell: (r) => r.covers_through || "" },
            { label: "Item", cell: (r) => r.item || "" }]),
        ...kind.lists.map((name) => ({ label: cap(name), num: true, cell: (r) => (r[name] ? r[name].length : "") })),
      ], rows.slice(0, 20)),
      rows.length > 20 ? h("p", { class: "muted small" }, `and ${rows.length - 20} more`) : null,
      h("div", { class: "row" }, button, status));
  });
  return h("div", { class: "card", id: "readings-import" },
    h("h3", {}, kind.title),
    h("p", { class: "muted" }, kind.lede),
    h("div", { class: "filebox" },
      field("readings-file", kind.file, input),
      field("readings-collected", kind.taken, collected)),
    output);
}

async function viewQuarantine(id) {
  const c = await get(`/v1/quarantines/${id}`);
  const base = `/v1/quarantines/${c.id}`;
  const offers = new Set(c.offers);
  const people = c.offers.length ? roster(await get("/v1/owners")) : [];
  const revision = () => ({ expected_revision: c.revision });
  const note = state.caseNote && state.caseNote.id === c.id ? state.caseNote.text : null;
  state.caseNote = null;
  const done = (k) => k.state === "verified" || k.state === "reported";
  const open = c.checks.filter((k) => !done(k));
  const text = (elementId, max) => h("input", { type: "text", id: elementId, maxlength: String(max), autocomplete: "off" });
  const independent = c.verification.in_plan;
  // One verdict for the system, how each check's result is known, and a way to open an incident from here:
  // each comes from the package that owns it, and is left out when none offers it.
  const [verdict, incident, watch] = await Promise.all([kit.slot("verdict", c.asset.id),
    kit.slot("incidentFrom", { kind: "quarantine", caseId: c.id, assetId: c.asset.id }), kit.slot("caseWatch", c)]);
  const known = new Map();
  for (const k of c.checks) known.set(k.ref, await kit.slot("howKnown", k.basis));
  const TONE = { verified: "ok", reported: "ok", open: "medium", stale: "medium", unknown: "unknown", contradicted: "high" };
  const groupTitle = Object.fromEntries((c.answers || []).map((a) => [a.group, a.title]));
  const strip = checkStrip((c.answers || []).map((a) => ({ title: a.title,
    checks: c.checks.filter((k) => k.group === a.group).map((k) => ({ label: k.label, state: pair(CHECK_STATE, k.state)[0], tone: TONE[k.state] || "plain" })) })), "Checks, group by group");
  // What is being cut: the system, each connection a step stops, and the system that confirms it.
  const cutting = c.checks.filter((k) => ["pause", "block", "detach", "restrict"].includes(k.effect));
  const confirmers = [...new Set(cutting.map((k) => k.authority))];
  const cutMap = cutting.length ? h("div", { class: "diagram", id: "cut-map" }, h("div", { class: "graph-scroll" }, flow({ wide: true,
    label: `What taking ${c.asset.name || "this system"} out of service cuts, and which system confirms each cut. The table of checks below gives the same facts.`,
    columns: [
      { title: "System", nodes: [{ id: "sys", label: c.asset.name || "Unnamed", sub: pair(OPERATING, c.operating_state)[0], kind: "asset" }] },
      { title: "What is being cut", nodes: cutting.map((k) => ({ id: `k-${k.ref}`, label: `${k.ref} ${k.label}`, sub: `${EFFECT[k.effect] || cap(words(k.effect))} · ${pair(CHECK_STATE, k.state)[0]}`,
        kind: done(k) ? "check" : "unknown", tone: done(k) ? "ok" : "warn" })) },
      { title: "Confirmed by", nodes: confirmers.map((name, i) => ({ id: `a-${i}`, label: name, sub: "Its own system", kind: "resource", tone: "plain" })) }],
    edges: [...cutting.map((k) => ({ from: "sys", to: `k-${k.ref}`, tone: done(k) ? null : "warn", inferred: !done(k) })),
      ...cutting.map((k) => ({ from: `k-${k.ref}`, to: `a-${confirmers.indexOf(k.authority)}`, tone: done(k) ? null : "warn", inferred: !done(k) }))] }))) : null;

  // Who a check is with: a person on the roster and a day to answer by. A record of who was named, and no more.
  const naming = (k) => {
    if (!offers.has("hand_off") || done(k)) return null;
    const who = h("select", { id: `assign-${k.ref}`, "aria-label": `Who ${k.label} is with` }, options(people, "Choose a person"));
    const due = h("input", { type: "date", id: `assign-due-${k.ref}`, "aria-label": `Answer due for ${k.label}` });
    return h("details", { class: "evidence naming" }, h("summary", {}, k.who ? "Name someone else" : "Name who this is with"),
      h("div", { class: "row" }, who, due, recorder(`assign-go-${k.ref}`, "Name", false, () => {
        const payload = { control: k.ref, person_id: who.value };
        if (due.value) payload.due_on = due.value;
        return payload;
      }, `${base}/assignments`)));
  };
  // The message for an administrator is copied, never sent: through the outbox where a package offers one.
  const messages = new Map();
  if (offers.has("hand_off")) {
    for (const k of c.checks.filter((x) => !done(x) && x.handoff_text)) {
      const to = (k.person && (k.person.name || k.person)) || k.administrator;
      messages.set(k.ref, (await kit.slot("outbox", { to, about: `${c.number} ${k.ref} ${k.label}`, text: k.handoff_text, id: `${c.id}:${k.ref}` }))
        || h("div", { class: "row" }, copyButton(`copy-${k.ref}`, "Copy message", k.handoff_text)));
    }
  }
  const unasked = c.checks.filter((k) => !done(k) && k.task === "open_native_control");
  const allKey = newKey();
  const latest = (k) => (k.reports && k.reports.length ? k.reports[k.reports.length - 1] : null);
  const report = (r) => [h("div", {}, `${r.source} reported ${r.result}`), h("div", { class: "muted small" }, `${when(r.occurred_at)} · ${r.how_says}`),
    r.file ? h("div", { class: "muted small" }, `File: ${r.file}`) : null,
    h("div", { class: "muted small" }, `${r.brought_by_says ? `Brought in by ${r.brought_by_says}. ` : ""}${r.accepted_says || ""}${r.why ? `: ${r.why}` : ""}`)];

  // One hand-off control for each check that is still open. It records who was asked, and confirms nothing.
  const handoff = (k) => {
    if (!offers.has("hand_off") || done(k)) return null;
    const choices = k.task === "open_native_control" ? [["requested", `Handed to ${k.administrator}`]]
      : k.task === "uncertain" ? [["requested", "Hand it off again"]]
        : [["acknowledged", "They acknowledged it"], ["no_response", "No response"]];
    const what = h("select", { id: `task-${k.ref}`, "aria-label": `What to record for ${k.label}` }, choices.map(([value, label]) => h("option", { value }, label)));
    const status = h("span", { class: "muted small", role: "status" });
    const button = h("button", { type: "button", class: "task-control", id: `record-${k.ref}` }, "Record");
    const key = newKey();
    button.addEventListener("click", async () => {
      status.textContent = "Recording.";
      try {
        await send(`${base}/tasks`, { control: k.ref, operation_key: key, state: what.value });
        render();
      } catch (error) {
        status.textContent = error.code === "reconcile_first" ? error.message : `Not recorded: ${error.message}`;
      }
    });
    return h("div", { class: "row" }, what, button, status);
  };

  const t = c.clocks.technical;
  const b = c.clocks.business;
  const release = c.release;
  const passed = (value) => (value === true ? tag("Passed", "ok") : value === false ? tag("Failed", "high") : tag("No report yet", "medium"));
  const held = c.work_in_flight.filter((i) => i.outcome && i.outcome.outcome === "held_for_review");

  let extend = null;
  if (offers.has("extend")) {
    const why = text("extend-reason", 300);
    const until = h("input", { type: "date", id: "extend-date" });
    const who = h("select", { id: "extend-person" }, options(people));
    extend = h("details", { class: "evidence", id: "extend" }, h("summary", {}, "Extend the review"),
      h("p", { class: "muted small" }, "A reason, a later date and who is accountable until then. Fresh reports are asked for. Nothing is released or restored."),
      field("extend-reason", "Why more time is needed", why), field("extend-date", "New review date", until), field("extend-person", "Accountable until then", who),
      h("div", { class: "row" }, recorder("extend-review", "Extend the review", false, () => ({ expected_revision: c.revision, reason: why.value, review_on: until.value, accountable_id: who.value }), `${base}/extension`)));
  }

  let releaseControls = null;
  if (offers.has("draft_release")) {
    const how = text("release-resolution", 400);
    const who = h("select", { id: "release-owner" }, options(people));
    const boxes = held.map((i) => {
      const box = h("input", { type: "checkbox", id: `replay-${i.id}`, value: i.id });
      return { box, node: h("label", { for: `replay-${i.id}` }, box, ` ${i.id}`) };
    });
    releaseControls = h("div", { class: "card", id: "release-form" },
      h("h3", {}, "Draft a release plan"),
      h("p", { class: "muted" }, "A proposal to bring it back: how the reason was resolved and which owner accepts it. Controls come back in a set order, what starts it last. A draft lifts nothing, and someone who did not draft it has to approve it."),
      field("release-resolution", "How the reason for taking it out of service was resolved", how),
      field("release-owner", "The owner who accepts responsibility", who),
      boxes.length ? h("fieldset", { class: "field" }, h("legend", {}, "Run again (held items only; nothing runs again unless ticked)"), h("div", { class: "row" }, boxes.map((x) => x.node))) : null,
      h("div", { class: "row" }, recorder("draft-release", "Draft release plan", false, () => {
        const payload = { resolution: how.value, owner_id: who.value };
        const again = boxes.filter((x) => x.box.checked).map((x) => x.box.value);
        if (again.length) payload.replay = again;
        return payload;
      }, `${base}/release-plans`)));
  } else if (offers.has("decide_release")) {
    const why = text("release-note", 300);
    const decided = (decision) => () => {
      const payload = { expected_revision: c.revision, decision };
      if (why.value.trim()) payload.note = why.value;
      return payload;
    };
    releaseControls = h("div", { class: "card", id: "release-decide" },
      h("h3", {}, "Your review"),
      h("p", { class: "muted" }, "Approving lists the steps for each administrator. It lifts nothing by itself: the case counts as released only when reports taken afterwards show every check passed."),
      field("release-note", "Why (needed to reject)", why),
      h("div", { class: "row" }, recorder("approve-release", "Approve the release plan", true, decided("approve"), `${base}/release-plans/decision`),
        recorder("reject-release", "Reject", false, decided("reject"), `${base}/release-plans/decision`)));
  }

  let close = null;
  if (offers.has("close")) {
    const why = text("close-note", 300);
    const who = h("select", { id: "close-person" }, options(people));
    close = h("details", { class: "card section", id: "close" }, h("summary", {}, "Close this case", h("span", { class: "hint" }, "Stops tracking it here")),
      h("p", { class: "muted" }, "Closing releases, restores and removes nothing. Any control that was put in place stays as it is, and the person named here looks after it."),
      field("close-note", "Why it is being closed", why), field("close-person", "Who looks after what stays in place", who),
      h("div", { class: "row" }, recorder("close-case", "Close this case", false, () => ({ expected_revision: c.revision, note: why.value, handover_id: who.value }), `${base}/closure`)));
  }

  const activity = c.attempts_denied.length + c.successful_actions.length + c.historical_activity.length + c.uncertain_matches.length;
  const says = (o) => `${o.result || o.name || ""}${o.source ? ` · ${o.source}` : ""}${o.occurred_at ? ` · ${when(o.occurred_at)}` : ""}`;
  const statusButton = h("button", { type: "button", id: "download-status" }, "Download status (text)");
  statusButton.addEventListener("click", () => download(c.status_report, "text/plain", `${c.number}-status.txt`));

  return h("div", {},
    head(`${c.number} · ${c.asset.name || "a system"}`, c.reason, h("a", { href: link("/requests") }, "Requests")),
    h("div", { class: "row" },
      h("span", { id: "case-state", class: `tag ${pair(CASE_STATE, c.state)[1]}` }, pair(CASE_STATE, c.state)[0]),
      tag(c.mode === "emergency" ? "Emergency" : "Planned", "plain"),
      tag(...pair(OPERATING, c.operating_state)), tag(...pair(ASSURANCE, c.assurance)), tag(DISPOSITION[c.disposition] || cap(words(c.disposition)), "plain")),
    h("p", { class: "case-headline", id: "case-headline" }, c.headline),
    h("p", { id: "case-summary" }, c.summary),
    verdict ? h("div", { id: "case-verdict" }, verdict) : null,
    h("div", { id: "check-strip" }, strip, h("p", { class: "muted small", id: "count-says" }, c.count_says)),
    c.still_exposed ? h("p", { class: "still-exposed", id: "still-exposed" }, c.still_exposed) : null,
    c.waits_on.length ? h("div", { class: "waits-on", id: "waits-on" }, h("strong", {}, "Waiting on"),
      h("ul", { class: "unknowns" }, c.waits_on.map((w) => h("li", {}, w.says)))) : null,
    h("p", { id: "review-line" }, c.review.says),
    c.deployment ? h("p", { id: "case-deployment-says" }, `This case covers one deployment: ${c.deployment.label}. Outside it: ${c.deployment.outside.length ? list(c.deployment.outside) : "nothing listed"}.`) : null,
    incident ? h("div", { id: "incident-from" }, incident) : null,
    h("p", { class: "muted small" }, `As of ${when(c.as_of)} · asked by ${c.requested_by} on ${day(c.requested_at)}${c.requested_through === "mcp" ? " through an assistant, as a draft" : ""}`,
      ` · decided by ${c.decision_owner.name || "nobody named"}`,
      c.asset.id && ID.test(c.asset.id) ? [" · ", h("a", { href: link(`/asset/${c.asset.id}`) }, "Open the record")] : null),
    h("p", { class: "muted small", id: "simulation" }, c.simulation),
    note ? h("div", { class: "verdict", id: "case-note" }, note) : null,
    casePlanNote(c.verification.note),

    c.collateral_impact.map((x) => h("div", { class: "verdict high" }, h("strong", {}, `${x.name} failed its check after a control change`),
      "Check it with its owner before anything else. DeputyGuard puts nothing back.")),
    c.assurance === "contradicted" ? h("div", { class: "verdict high", id: "contradicted" }, h("strong", {}, "Activity tied to it was reported after containment"),
      "The earlier record is kept and marked, not replaced. ", c.investigate.join(" ")) : null,

    offers.has("confirm") ? h("div", { class: "card", id: "confirm" },
      h("p", {}, c.state === "draft"
        ? "This is a draft. Read the checks below: confirming the plan lets each one be handed to its administrator. DeputyGuard sends nothing."
        : "The scope changed after the plan was confirmed. Read the checks again: nothing more can be handed off until the revised plan is confirmed."),
      h("div", { class: "row" }, recorder("confirm-plan", c.state === "draft" ? "Confirm this plan" : "Confirm the revised plan", true, () => ({ expected_scope_revision: c.scope.revision }), `${base}/confirmation`))) : null,

    watch,
    cutMap ? [h("h2", {}, "What is being cut"), cutMap] : null,
    h("h2", {}, `Checks · ${independent ? c.controls.verified : c.checks.filter(done).length} of ${c.controls.required} ${independent ? "confirmed" : "reported"}`),
    h("div", { id: "case-checks" }, table([
      { label: "Ref", cell: (k) => h("span", { class: "mono" }, k.ref) },
      { label: "Check", cell: (k) => [h("strong", {}, k.label), h("div", { class: "muted small" }, `${groupTitle[k.group] || cap(words(k.group))} · ${EFFECT[k.effect] || cap(words(k.effect))}`),
        k.hold_note ? h("div", { class: "hold-note" }, k.hold_note) : null,
        h("details", { class: "evidence" }, h("summary", {}, "How it is changed"), h("div", { class: "small" }, k.native_control),
          h("div", { class: "muted small" }, `Changed by ${k.administrator}.`), k.how_to_reverse ? h("div", { class: "muted small" }, `To reverse: ${k.how_to_reverse}`) : null)] },
      { label: "Result", cell: (k) => [tag(...pair(CHECK_STATE, k.state)), k.reason ? h("div", { class: "muted small" }, k.reason) : null] },
      { label: "Source, time and how it arrived", cell: (k) => [latest(k) ? report(latest(k)) : h("div", { class: "muted" }, `No report yet. ${k.authority} confirms it.`),
        k.residual_minutes ? h("div", { class: "muted small" }, `Counts after ${k.change_source} reports the change, and past ${k.residual_minutes} minutes of access already handed out.`) : null,
        h("div", { class: "small how" }, known.get(k.ref)),
        k.reports && k.reports.length > 1 ? h("details", { class: "evidence" }, h("summary", {}, `All ${k.reports.length} reports`), k.reports.slice(0, -1).reverse().map((r) => h("div", { class: "earlier-report" }, report(r)))) : null,
        evidence(k.evidence, "Evidence")] },
      { label: "With", cell: (k) => [h("div", { class: "small" }, k.who_says), k.who && k.who.due_on ? h("div", { class: "muted small" }, `Answer due ${k.who.due_on}`) : null, naming(k)] },
      { label: "Hand-off", cell: (k) => [HANDOFF[k.task] ? h("div", { class: "muted small" }, HANDOFF[k.task]) : null, handoff(k), messages.get(k.ref) || null] },
    ], c.checks)),
    offers.has("hand_off") && unasked.length > 1 ? h("div", { class: "row", id: "record-all-row" },
      recorder("record-all", `Record all ${unasked.length} as asked`, false, () => ({ operation_key: allKey }), `${base}/tasks/all`),
      h("span", { class: "muted small" }, "For when you have sent every message yourself. It records that each administrator was asked, and confirms nothing.")) : null,

    open.length && c.state !== "draft" ? h("div", { class: "card", id: "still-open-card" },
      h("h3", {}, "Still open"),
      h("ul", { class: "unknowns", id: "still-open" }, open.map((k) => h("li", {}, h("strong", {}, k.label), `: ${k.reason || "No current report."} Ask ${k.authority}.`))),
      c.asked_for ? h("div", { class: "verdict plain", id: "asked-for" }, h("strong", {}, `Fresh reports were asked for ${when(c.asked_for.at)} by ${c.asked_for.by_says}.`),
        " Nothing was sent or collected by asking. Ask these people yourself:",
        h("ul", { class: "unknowns" }, c.asked_for.items.map((x) => h("li", {}, h("span", { class: "mono" }, x.ref), ` ${x.label}: a report from ${x.from}. ${x.who}.`)))) : null,
      offers.has("recheck") ? h("div", { class: "row" }, recorder("ask-readings", "Ask for fresh reports", false, () => ({}), `${base}/rechecks`),
        offers.has("collect") ? recorder("ask-sources", "Ask, and read the connected sources", false, () => ({}), `${base}/rechecks/sources`, (made) => { state.caseNote = { id: c.id, text: made.says }; render(); }) : null,
        h("span", { class: "muted small" }, "Lists who to ask for what. Asking collects nothing: a connected source is read only when you say so.")) : null) : null,

    offers.has("collect") ? collectCard(c, base, "readings") : null,
    offers.has("readings") ? readingsCard(c, base) : null,

    h("h2", {}, "Two questions, answered separately"),
    h("div", { class: "two", id: "clocks" },
      h("div", { class: "card" }, h("h3", {}, "Technical: is it contained?"),
        h("p", {}, tag(cap(words(t.state)), t.state === "verified" ? "ok" : "medium"), " ", t.text),
        t.waiting_until ? h("p", { class: "muted small", id: "waiting-until" }, `Earliest the open access check can be confirmed: ${when(t.waiting_until)}.`) : null,
        t.verified_as_of ? h("p", { class: "muted small" }, `Verified as of ${when(t.verified_as_of)}.`) : null),
      h("div", { class: "card" }, h("h3", {}, "Business: is it still needed?"),
        h("p", {}, tag(cap(words(b.state)), b.state === "overdue" ? "high" : "plain"), " ", b.text),
        h("p", { class: "muted small" }, `Review due ${b.review_on || when(b.review_due)}.`, b.expected_cycle ? ` Watching: ${b.expected_cycle}.` : "",
          c.retrospective_reviewer ? ` Reviewed afterwards by ${c.retrospective_reviewer.name}.` : ""),
        extend)),

    h("h2", {}, "Other services"),
    c.other_services_affected.length
      ? c.other_services_affected.map((a) => {
        const now = c.survivors.find((s) => s.name === a.name);
        return h("div", { class: "verdict medium" }, h("strong", {}, a.name, now ? ` · ${words(now.status)}` : ""), a.because);
      })
      : h("p", { class: "muted" }, "No other system is known to depend on what this one is connected to. Coverage limits apply."),

    activity ? [h("h2", {}, "Activity since containment"),
      h("div", { class: "card", id: "activity" },
        c.successful_actions.length ? [h("h4", {}, "Ran after containment"), h("ul", { class: "unknowns" }, c.successful_actions.map((o) => h("li", {}, says(o))))] : null,
        c.attempts_denied.length ? [h("h4", {}, "Tried and was refused"), h("ul", { class: "unknowns" }, c.attempts_denied.map((o) => h("li", {}, says(o))))] : null,
        c.historical_activity.length ? [h("h4", {}, "Reported late, from before containment"), h("ul", { class: "unknowns" }, c.historical_activity.map((o) => h("li", {}, says(o))))] : null,
        c.uncertain_matches.length ? [h("h4", {}, "Possible copies"),
          h("p", { class: "muted small" }, "A name or a shared account is a lead, not a match. A related copy joins the scope, which then has to be confirmed again."),
          c.uncertain_matches.map((m) => h("div", { class: "row" }, h("span", {}, `${m.name} · ${m.source}`),
            offers.has("match") ? [recorder(`match-yes-${m.id}`, "Same workload", false, () => ({ match_id: m.id, decision: "related" }), `${base}/matches`),
              recorder(`match-no-${m.id}`, "Not related", false, () => ({ match_id: m.id, decision: "not_related" }), `${base}/matches`)] : null))] : null)] : null,

    c.work_in_flight.length ? [h("h2", {}, "Work in flight"),
      h("div", { class: "card", id: "work-in-flight" },
        h("p", { class: "muted small" }, "What it had started and not finished. Each item needs an outcome before a release can be drafted, and nothing runs again unless a release plan names it."),
        c.work_in_flight.map((i) => {
          if (i.outcome) return h("div", { class: "row" }, h("span", { class: "mono" }, i.id), i.note, tag(OUTCOME[i.outcome.outcome] || cap(words(i.outcome.outcome)), "plain"), h("span", { class: "muted small" }, `by ${i.outcome.by}`));
          const what = h("select", { id: `outcome-${i.id}`, "aria-label": `Outcome for ${i.id}` }, Object.entries(OUTCOME).map(([value, label]) => h("option", { value }, label)));
          return h("div", { class: "row" }, h("span", { class: "mono" }, i.id), i.note,
            offers.has("outcome") ? [what, recorder(`record-outcome-${i.id}`, "Record outcome", false, () => ({ item: i.id, outcome: what.value }), `${base}/outcomes`)] : tag("No outcome yet", "medium"));
        }))] : null,

    h("h2", {}, "Kept, and what remains"),
    h("div", { class: "card", id: "remains" },
      h("h4", {}, "Kept in place"), h("ul", { class: "unknowns" }, c.preserve.map((p) => h("li", {}, p))),
      c.holds.length ? [h("h4", {}, "Under a hold"), h("ul", { class: "unknowns" }, c.holds.map((x) => h("li", {}, h("strong", {}, x.item), ` · held by ${x.custodian}${x.review_on ? ` · review ${x.review_on}` : ""}. ${x.note}`)))] : null,
      c.residuals.length ? [h("h4", {}, "Still recoverable elsewhere"), h("ul", { class: "unknowns" }, c.residuals.map((x) => h("li", {}, h("strong", {}, x.item), ` · ${x.custodian} · ${x.state}${x.next_recheck ? ` · check again ${x.next_recheck}` : ""}`)))] : null,
      h("p", { class: "muted small", id: "no-destruction" }, c.destruction.reason, " Taking a system out of service (quarantine) can be undone and keeps the evidence: nothing here deletes or disposes of anything.")),

    release || releaseControls || c.state === "open" ? h("h2", {}, "Release") : null,
    release ? h("div", { class: "card", id: "release" },
      h("div", { class: "row" }, tag(cap(words(release.state)), release.state === "complete" ? "ok" : release.state === "failed" || release.state === "rejected" ? "high" : "medium"),
        h("span", { class: "muted small" }, `Drafted by ${release.author}${release.approver ? ` · approved by ${release.approver}` : ""} · accepted by ${release.owner}`)),
      release.resolution ? h("p", {}, release.resolution) : null,
      release.note ? h("p", { class: "muted" }, `Reviewer's note: ${release.note}`) : null,
      h("h4", {}, "Order of return"),
      h("ol", { class: "steps" }, release.steps.map((s) => h("li", {}, h("span", { class: "mono" }, s.control), ` ${s.label} · ${s.who}`))),
      h("p", { class: "muted small" }, release.access, " ", release.replay.length ? `Runs again: ${list(release.replay)}.` : "Nothing runs again.", " ", release.rollback),
      release.checks ? [h("h4", {}, "Checks after the approval"),
        h("dl", { class: "kv" }, h("dt", {}, "Downstream systems"), h("dd", {}, passed(release.checks.downstream)), h("dt", {}, "First cycle"), h("dd", {}, passed(release.checks.first_cycle)),
          h("dt", {}, "Other services"), h("dd", {}, passed(release.checks.survivors))),
        h("p", { class: "muted small" }, "Each is read from reports taken after the approval. If one fails, the case goes back to containment review.")] : null) : null,
    releaseControls,
    !release && !releaseControls && c.state === "open" ? h("p", { class: "muted", id: "no-release" }, "No release plan has been drafted. Nothing returns to service by itself: a date passing releases nothing.") : null,

    c.closure ? [h("h2", {}, "Closed"), h("div", { class: "card", id: "closure" }, h("p", {}, c.closure.statement),
      h("p", { class: "muted small" }, `Closed by ${c.closure.by} on ${day(c.closure.at)}. ${c.closure.handover.name || "Someone"} looks after what stays in place. ${c.closure.note}`))] : null,
    close,

    section("Proposed hand-offs", `${c.handoffs.length} · none sent by DeputyGuard`, false,
      c.handoffs.length ? h("ul", { class: "unknowns" }, c.handoffs.map((x) => h("li", {}, h("strong", {}, `${cap(words(x.kind))}: `), `${x.subject} · for ${x.to} · ${when(x.at)}`, x.native_control ? h("div", {}, x.native_control) : null)))
        : h("p", { class: "muted" }, "Nothing has been handed off."),
      c.notices.length ? [h("h4", {}, "Notices this would raise"), h("p", { class: "muted small" }, "Simulated. Nothing is sent to anyone."),
        h("ul", { class: "unknowns" }, c.notices.map((n) => h("li", {}, `${n.to || "Someone"}: ${n.text || words(n.kind || "")}`)))] : null),

    section("All reports brought in", `${c.readings.length} received`, false,
      table([
        { label: "Report", cell: (r) => (r.id ? h("a", { class: "mono small", href: link(`/proofs/${r.id}`) }, r.id) : "") },
        { label: "Check", cell: (r) => (r.check ? [h("span", { class: "mono" }, r.check), ` ${r.label}`] : (r.item || "The case")) },
        { label: "Source", cell: (r) => [r.source, h("div", { class: "muted small arrived" }, arrived(r)),
          r.how_says ? h("div", { class: "muted small" }, `${r.how_says}${r.file ? ` File: ${r.file}.` : ""}${r.brought_by_says ? ` Brought in by ${r.brought_by_says}.` : ""}`) : null] },
        { label: "Report from the system", cell: (r) => `${r.kind === "state" ? "" : `${words(r.kind)}: `}${r.result}` },
        { label: "Occurred", cell: (r) => when(r.occurred_at) },
        { label: "Accepted as evidence", cell: (r) => (r.counted ? tag("Accepted as evidence", "plain") : [tag("Not accepted", "medium"), h("div", { class: "muted small" }, r.why)]) },
      ], c.readings, "No report has been imported.")),

    c.records.length ? section("Records", `${c.records.length}`, false,
      c.records.map((r) => h("div", { class: "card" }, h("h4", {}, cap(words(r.kind))),
        h("p", {}, r.claim || `Recorded as of ${r.as_of}.`),
        h("p", { class: "muted small" }, `As of ${r.as_of} · scope revision ${r.scope_revision || c.scope.revision} · ${words(r.validity)}${r.claims_destruction === false ? " · claims nothing was disposed of" : ""}`)))) : null,

    h("h2", {}, "What happened, in order"),
    h("div", { id: "case-chronology" }, chronology(c.chronology || [], { now: c.as_of, label: "What happened on this case, in order" })),
    h("div", { class: "row" }, statusButton, h("span", { class: "muted small" }, "A plain-text summary of this page, made in this browser. Nothing is sent."),
      h("a", { id: "case-report-link", href: link(`/quarantine/report/${c.id}`) }, "Open the report for a reviewer, with the linked bundle")),
    about(c.context));
}

// --- Retirement (DG-05) ------------------------------------------------------------------------
//
// A retirement case is a record in this workspace too. The console retires nothing: it shows the plan, records
// who approved it and who each change was handed to, and reads every check from what its own system reported.

const DECISION = {
  draft: ["Draft", "medium"], incomplete: ["Incomplete", "medium"], observing: ["Waiting on old access", "medium"],
  checklist_complete: ["Checklist complete", "plain"], retired_with_obligations: ["Retired · confirmed for the checks in its plan · items remain", "ok"],
  retired_verified_in_scope: ["Retired · confirmed for the checks in its plan", "ok"], reopened: ["Reopened", "high"], closed: ["Signed off", "plain"],
  cancelled: ["Cancelled", "plain"],
};
const RETIRE_CHECK = {
  verified: ["Confirmed", "ok"], reported: ["Reported", "plain"], open: ["Open", "medium"], stale: ["Out of date", "medium"],
  unknown: ["Cannot be read", "medium"], waiting: ["Waiting on old access", "medium"], changed: ["Not the approved target", "high"],
  conflict: ["Conflicts with a hold", "high"], collateral: ["Others affected", "high"],
};
const RETIRE_TASK = {
  requested: "Handed off. No answer recorded.", acknowledged: "Acknowledged. An acknowledgment is not a report of the result.",
  outcome_unknown: "No response, so the outcome is not known. The current state is read before anything is asked again.",
  applied: "The earlier request had been applied. Nothing was asked again.",
};
const RETIRE_NOTE = {
  collateral_impact: ["Another service affected", "high"], reopened: ["Reopened", "high"], obligation_overdue: ["Review overdue", "high"],
  plan_changed: ["Plan out of date", "medium"], draft: ["Draft", "medium"], incomplete: ["Incomplete", "medium"],
  observing: ["Waiting on old access", "medium"], retired: ["Retired · confirmed for the checks in its plan", "ok"],
};
const APPROVAL = {
  none: ["Not approved", "medium"], current: ["Approved", "ok"], stale: ["Approval out of date", "medium"],
  expired: ["Approval lapsed", "medium"], rejected: ["Rejected", "high"],
};
const REMAINS = { hold: "Under a hold", recoverable: "Still recoverable", transfer: "Custody transferred" };
const VERDICTS = [["execution", "Execution"], ["access", "Access"], ["data", "Data"], ["coverage", "Coverage"]];
const EVIDENCE_CLASS = { observation: "Report from a system", confirmation: "Provider's confirmation", attestation: "Attestation", record: "Record" };
const RECEIPTS = {
  title: "Import system reports", noun: "report", file: "System reports file",
  lede: "A CSV of what each system reported: Check, Source, Result and Occurred at, with Kind, Covers through, Until, Item, Evidence, Attested by, Excludes, Basis, Custodian, Generation and Operation where they apply. Lists of entries (Items, Owned, Survivors) are separated by semicolons. A report counts for a check only from the system named for it.",
  taken: "When these reports were taken (ISO 8601, UTC). Not later than now.",
  columns: {
    ...READING_COLUMNS, evidence: ["evidence", "evidence class"], attested_by: ["attested by"], excludes: ["excludes"],
    basis: ["basis"], custodian: ["custodian", "held by"], generation: ["generation", "incarnation"], operation: ["operation", "operation id"],
    items: ["items", "entries present"], owned: ["owned", "its entries"], survivors: ["survivors", "other entries"],
  },
  lists: ["items", "owned", "survivors"],
};

async function viewRetirementNew(id) {
  const page = await get(`/v1/assets/${id}/retirement-preview`);
  const name = page.asset.name || "this system";
  const open = page.open_case ? fromConsole(page.open_case.console) : null;
  const quarantine = page.quarantine ? fromConsole(page.quarantine.console) : null;
  let form = null;
  if (page.can_request && !page.open_case) {
    const people = roster(await get("/v1/owners"));
    const reason = h("input", { type: "text", id: "case-reason", maxlength: "400", autocomplete: "off" });
    const owner = h("select", { id: "case-owner" }, options(people, "Its accountable owner"));
    const key = newKey();
    const build = () => {
      const payload = { operation_key: key, asset_id: page.asset.id, reason: reason.value };
      if (owner.value) payload.decision_owner_id = owner.value;
      return payload;
    };
    form = [h("h2", {}, "Draft a retirement case"),
      h("div", { class: "card", id: "case-form" },
        h("p", { class: "muted" }, "A draft records the plan above and hands nothing off. Someone who did not draft it approves the exact plan before any change is handed to an administrator."),
        field("case-reason", "Why it is being retired, in a sentence or two", reason),
        field("case-owner", "Who decides for this case", owner),
        h("p", { class: "muted small" }, "Describe the reason. Never paste a password, a key or a token: a case that looks like it carries one is refused."),
        h("div", { class: "row" }, recorder("save-case", "Save draft case", true, build, "/v1/retirements", (made) => { location.hash = link(`/retirement/${made.id}`); })))];
  }
  const steps = (items) => h("ul", { class: "steps" }, items.map((s) => h("li", {}, h("strong", {}, s.label), h("div", {}, s.native_action),
    h("div", { class: "muted small" }, `${s.who_can_change_it ? `changed by ${s.who_can_change_it} · ` : ""}confirmed by ${s.confirmed_by}`))));
  return h("div", {},
    head(`Retirement preview: ${name}`, "What ending it for good would involve, before anything is decided. Asking records nothing and changes nothing.",
      ID.test(page.asset.id) ? h("a", { href: link(`/asset/${page.asset.id}`) }, name) : null),
    h("p", { class: "muted small" }, page.simulation),
    open ? h("div", { class: "verdict medium", id: "open-case" }, h("strong", {}, "This system already has a retirement case"),
      h("a", { href: open }, `${page.open_case.number}: ${page.open_case.headline}`)) : null,
    quarantine ? h("div", { class: "verdict", id: "quarantine-first" }, h("strong", {}, "It is out of service"),
      h("a", { href: quarantine }, `${page.quarantine.number}: ${page.quarantine.headline}`)) : null,
    h("div", { class: "four", id: "preview-panels" },
      h("div", { class: "card" }, h("h3", {}, "Ends for good"),
        page.end_for_good.length ? steps(page.end_for_good) : h("p", { class: "muted" }, "No source shows anything to end.")),
      h("div", { class: "card" }, h("h3", {}, "Left behind, to decide"),
        page.left_behind.length ? steps(page.left_behind) : h("p", { class: "muted" }, "No connected source lists anything it leaves behind. That is not the same as nothing: declare memory, copies, credentials, exports and backups on the case."),
        inQuarantine(page.recorded_in_quarantine),
        h("h4", {}, "Stays where it is"), h("ul", { class: "unknowns" }, page.preserve.map((p) => h("li", {}, p)))),
      h("div", { class: "card", id: "preview-affected" }, h("h3", {}, "Other services affected"),
        page.other_services_affected.length
          ? page.other_services_affected.map((a) => h("div", { class: "verdict medium" }, h("strong", {}, a.name), a.because))
          : h("p", { class: "muted" }, "No other system is known to depend on what this one is connected to. Coverage limits apply.")),
      h("div", { class: "card" }, h("h3", {}, "Cannot verify yet"),
        h("ul", { class: "unknowns" }, page.cannot_verify_yet.map((c) => h("li", {}, h("strong", {}, `${c.label}: `), c.why))))),
    h("h2", {}, "Checks a case would have to confirm"),
    table([
      { label: "Ref", cell: (c) => h("span", { class: "mono" }, c.ref) },
      { label: "Check", cell: (c) => c.label },
      { label: "Confirmed by", cell: (c) => c.confirmed_by },
    ], page.required_checks, "Nothing to check."),
    h("p", { class: "muted small" }, "A check counts only from a current report by the system named for it. A request, an acknowledgment and a person's own word never count. ",
      h("span", { class: "mono" }, `Plan ${page.plan_digest.slice(0, 19)}…`)),
    h("h2", {}, "Never done from here"),
    h("ul", { class: "unknowns" }, page.never_done_here.map((n) => h("li", {}, n))),
    casePlanNote(page.plan_sentence),
    form,
    about(page.context));
}

// What its quarantine case already records as kept. Seeing it here is not declaring it on this case.
function inQuarantine(items) {
  if (!items.length) return null;
  return [h("h4", {}, `On out-of-service case ${items[0].case}`),
    h("ul", { class: "unknowns", id: "in-quarantine" }, items.map((k) => h("li", {}, h("strong", {}, k.item),
      ` · ${REMAINS[k.kind] || cap(words(k.kind))} · ${k.custodian}${k.review_on ? ` · review ${k.review_on}` : ""}`))),
    h("p", { class: "muted small" }, "Declare each one on the retirement case, so that it is decided there and not forgotten.")];
}

function retirementRows(cases, emptyText) {
  return table([
    { label: "Case", cell: (c) => h("a", { href: link(`/retirement/${c.id}`) }, c.number) },
    { label: "System", cell: (c) => c.asset.name || "Unnamed" },
    { label: "Decision", cell: (c) => [tag(...pair(DECISION, c.decision)), c.generation > 1 ? h("div", { class: "muted small" }, `version ${c.generation}`) : null] },
    { label: "Where it stands", cell: (c) => c.headline },
  ], cases, emptyText);
}

// --- destruction: a manifest, a clearance by someone else, proposed tasks and receipts ---------------------

const DESTROY_DECISION = {
  draft: ["Draft", "medium"], cleared: ["Cleared to begin", "plain"], disposing: ["Disposal in progress", "medium"],
  awaiting_recovery_window: ["A copy can still be recovered", "medium"], recheck_due: ["Recheck due", "high"],
  ready_for_sign_off: ["Waiting for sign-off", "medium"], certified_sample: ["Signed · sample drawn", "ok"],
  blocked: ["Blocked", "high"], reopened: ["Reopened", "high"], partial_disposal: ["Partial disposal", "high"],
  cancelled: ["Cancelled", "plain"],
};
const DESTROY_ROW = {
  pending: ["No proof of disposal", "medium"], handed_off: ["Handed off · no proof of disposal yet", "medium"], disposed: ["Reported gone", "ok"],
  confirmed: ["Confirmed", "ok"], recoverable: ["Still recoverable", "medium"], recheck_due: ["Recheck due", "high"],
  unknown: ["Cannot be read", "medium"], contradicted: ["Not as expected", "high"], collateral: ["Others affected", "high"],
  conflict: ["Conflicts with a hold", "high"], held: ["Under a hold", "medium"], healthy: ["Working", "ok"],
  failed: ["Failed", "high"], unverified: ["Not read yet", "medium"], preserved: ["Kept", "plain"], excluded: ["Outside the disposal list", "plain"],
};
const CLEARANCE = {
  none: ["Not cleared", "medium"], current: ["Cleared to begin", "ok"], stale: ["Clearance out of date", "medium"],
  expired: ["Clearance lapsed", "medium"], rejected: ["Rejected", "high"],
};
const DESTRUCTION_RECEIPTS = {
  title: "Import proof of disposal", noun: "item of proof", nouns: "items of proof", file: "Proof-of-disposal file", endpoint: "receipts", target: true,
  lede: "A CSV of what each system reported: Item, Source, Result, Occurred at and Reference, with Kind, Until, Evidence, Attested by, Excludes, Items and Attributed where they apply. Proof of disposal counts for a target only from the system named for it, with that system's own reference, read after the disposal list was cleared and brought in while it is current.",
  taken: "When this proof was taken (ISO 8601, UTC). Not later than now.",
  columns: {
    item: ["item", "target", "subject"], source: ["source", "system", "reported by"], kind: ["kind", "type"],
    result: ["result", "state", "reading"], occurred_at: ["occurred at", "occurred", "as of", "time"],
    ref: ["reference", "receipt", "receipt reference"], until: ["until", "recoverable until", "recheck on"],
    attributed: ["attributed", "attributed to it"], evidence: ["evidence", "evidence class"], attested_by: ["attested by"],
    excludes: ["excludes"], items: ["items", "entries present"],
  },
  lists: ["items"],
};
const FOUR_LISTS = [["destroy", "Dispose of"], ["revoke_or_detach", "Revoke or detach"], ["preserve", "Preserve"], ["cannot_verify", "Cannot verify"]];

function destructionRows(cases, emptyText) {
  return table([
    { label: "Case", cell: (c) => h("a", { href: link(`/destruction/${c.id}`) }, c.number) },
    { label: "System", cell: (c) => c.asset.name || "Unnamed" },
    { label: "Decision", cell: (c) => [tag(...pair(DESTROY_DECISION, c.decision)), c.generation > 1 ? h("div", { class: "muted small" }, `version ${c.generation}`) : null] },
    { label: "Where it stands", cell: (c) => c.headline },
  ], cases, emptyText);
}

// One entry of a manifest list: what it is, who would report it gone and why it sits in this list.
function manifestItem(m) {
  return h("li", {}, h("strong", {}, m.label),
    m.authority ? h("div", { class: "muted small" }, `reported by ${m.authority}${m.custodian ? ` · held by ${m.custodian}` : ""}${m.expects ? ` · has to read "${m.expects}"` : ""}`) : null,
    m.entries ? h("div", { class: "muted small" }, `${m.entries.owned} of its own entries among ${m.entries.owned + m.entries.survivors}, compared by identifier`) : null,
    m.retirement ? h("div", { class: "muted small" }, `on the retirement case: ${m.retirement}`) : null,
    m.why ? h("div", { class: "muted small" }, m.why) : null);
}

async function viewDestructionNew(id) {
  const page = await get(`/v1/assets/${id}/destruction-preview`);
  const name = page.asset.name || "this system";
  const open = page.open_case ? fromConsole(page.open_case.console) : null;
  const retirement = page.retirement ? fromConsole(page.retirement.console) : null;
  let form = null;
  if (page.can_request) {
    const reason = h("input", { type: "text", id: "case-reason", maxlength: "400", autocomplete: "off" });
    const key = newKey();
    form = [h("h2", {}, "Draft a disposal case"),
      h("div", { class: "card", id: "case-form" },
        h("p", { class: "muted" }, "A draft records the disposal list above and hands nothing off. Someone who did not ask for it clears the exact disposal list before any task is recorded for a custodian, and signs at the end."),
        field("case-reason", "Why what it leaves behind is to be disposed of, in a sentence or two", reason),
        h("p", { class: "muted small" }, "Describe the reason. Never paste a password, a key or a token: a case that looks like it carries one is refused."),
        h("div", { class: "row" }, recorder("save-case", "Save draft case", false, () => ({ operation_key: key, asset_id: page.asset.id, reason: reason.value }),
          "/v1/destructions", (made) => { location.hash = link(`/destruction/${made.id}`); })))];
  }
  const lists = { destroy: page.destroy, revoke_or_detach: page.revoke_or_detach, preserve: page.preserve };
  const empty = { destroy: "Nothing is listed to dispose of.", revoke_or_detach: "Nothing is listed to revoke or detach.", preserve: "Nothing is listed to preserve." };
  return h("div", {},
    head(`Disposal preview: ${name}`, "What disposing of what it leaves behind would involve, in four lists. Asking records nothing and changes nothing.",
      ID.test(page.asset.id) ? h("a", { href: link(`/asset/${page.asset.id}`) }, name) : null),
    h("p", { class: "muted small", id: "simulation" }, page.simulation),
    open ? h("div", { class: "verdict medium", id: "open-case" }, h("strong", {}, "This system already has a disposal case"),
      h("a", { href: open }, `${page.open_case.number}: ${page.open_case.headline}`)) : null,
    retirement ? h("p", { id: "from-retirement" }, "Planned from retirement case ", h("a", { href: retirement }, page.retirement.number), ".") : null,
    h("div", { class: `verdict ${page.checkpoint.state === "verified" ? "" : "medium"}`, id: "checkpoint" },
      h("strong", {}, page.checkpoint.state === "verified" ? "Checks confirmed" : "Checks not confirmed"), page.checkpoint.text),
    page.blockers.length ? h("div", { class: "card", id: "blockers" }, h("h3", {}, "Before a case can be drafted"),
      h("ul", { class: "unknowns" }, page.blockers.map((b) => h("li", {}, b)))) : null,
    h("div", { class: "four", id: "preview-panels" },
      FOUR_LISTS.slice(0, 3).map(([key, title]) => h("div", { class: "card" }, h("h3", {}, title),
        lists[key].length ? h("ul", { class: "steps" }, lists[key].map(manifestItem)) : h("p", { class: "muted" }, empty[key]))),
      h("div", { class: "card" }, h("h3", {}, "Cannot verify"),
        h("ul", { class: "unknowns" }, page.cannot_verify.map((c) => h("li", {}, h("strong", {}, `${c.label}: `), c.why))))),
    h("p", { class: "muted small" }, "A target counts as gone only on current proof of disposal from the system named for it. A clearance, a request, a date passing and a person's own word never count. ",
      h("span", { class: "mono" }, `Disposal list ${page.manifest_digest.slice(0, 19)}…`)),
    h("h2", {}, "Never done from here"),
    h("ul", { class: "unknowns" }, page.never_done_here.map((n) => h("li", {}, n))),
    casePlanNote(page.plan_sentence),
    form,
    about(page.context));
}

async function viewDestruction(id) {
  const [c, answer] = await Promise.all([get(`/v1/destructions/${id}`), get(`/v1/destructions/${id}/certificate`)]);
  const base = `/v1/destructions/${c.id}`;
  const offers = new Set(c.offers);
  const note = state.caseNote && state.caseNote.id === c.id ? state.caseNote.text : null;
  state.caseNote = null;
  const text = (elementId, max) => h("input", { type: "text", id: elementId, maxlength: String(max), autocomplete: "off" });
  const approval = c.approval;
  const rows = c.manifest.rows;
  const targets = rows.filter((m) => m.class === "destroy" || m.class === "revoke_or_detach");
  const settled = targets.filter((m) => m.state === "disposed" || m.state === "confirmed");

  // One control for each target with no task yet. It records who was asked, and disposes of nothing.
  const handoff = (m) => {
    if (!offers.has("hand_off") || m.state !== "pending" || !(m.class === "destroy" || m.class === "revoke_or_detach")) return null;
    const status = h("span", { class: "muted small", role: "status" });
    const button = h("button", { type: "button", class: "task-control", id: `record-${m.ref}` }, `Record a task for ${m.custodian}`);
    const key = newKey();
    button.addEventListener("click", async () => {
      status.textContent = "Recording.";
      try {
        await send(`${base}/tasks`, { item: m.ref, operation_key: key });
        render();
      } catch (error) {
        status.textContent = `Not recorded: ${error.message}`;
      }
    });
    return h("div", { class: "row" }, button, status);
  };

  let clear = null;
  if (offers.has("clear")) {
    const why = text("approval-note", 300);
    const decided = (decision) => () => {
      const payload = { expected_digest: c.manifest.digest, decision };
      if (why.value.trim()) payload.note = why.value;
      return payload;
    };
    // A clearance can cover the whole list or only the items ticked, and can carry a condition.
    const terms = text("clearance-condition", 300);
    const boxes = targets.map((m) => h("label", { class: "pick" }, h("input", { type: "checkbox", class: "clear-item", value: m.ref, checked: !m.cleared, disabled: m.cleared }), ` ${m.ref} ${m.label}`, m.cleared ? h("span", { class: "muted small" }, " · already cleared") : null));
    const part = () => {
      const payload = decided("approve")();
      const chosen = boxes.map((b) => b.querySelector("input")).filter((i) => i.checked && !i.disabled).map((i) => i.value);
      if (chosen.length) payload.items = chosen;
      if (terms.value.trim()) payload.only_if = terms.value;
      return payload;
    };
    clear = h("div", { id: "clear" },
      h("p", { class: "muted" }, "Clearing lets a task be recorded for each custodian. It is permission to begin and proves nothing: an item counts as gone only on proof from its own system. Your name, the time and the exact list you are looking at are kept with your decision."),
      field("approval-note", "Why (needed to refuse)", why),
      h("div", { class: "row" }, recorder("clear-manifest", "Clear this disposal list to begin", false, decided("approve"), `${base}/approval`),
        recorder("reject-manifest", "Reject", false, decided("reject"), `${base}/approval`)),
      h("details", { class: "evidence", id: "clear-part" }, h("summary", {}, "Clear only part of the list, or add a condition"),
        h("p", { class: "muted small" }, "Tick what you clear. Work can be handed off only for those items, and nothing is signed until the whole list is cleared."),
        h("div", { class: "picks", id: "clear-items" }, boxes),
        field("clearance-condition", "A condition this clearance carries (optional)", terms),
        h("div", { class: "row" }, recorder("clear-part-button", "Clear the ticked items", false, part, `${base}/clearances`))));
  } else if (approval.state !== "current" && !["cancelled", "partial_disposal", "certified_sample"].includes(c.decision)) {
    clear = h("p", { class: "muted", id: "awaiting-clearance" }, c.route === "premium_required"
      ? "Nothing more is cleared, handed off or signed on this case as the workspace stands. The sentence about the plan, above, says why."
      : "Someone who did not ask for this case clears the disposal list. Nothing is handed off before that.");
  }
  let withdraw = null;
  if (offers.has("withdraw")) {
    const why = text("withdraw-note", 300);
    withdraw = h("details", { class: "evidence", id: "withdraw" }, h("summary", {}, "Withdraw this clearance"),
      h("p", { class: "muted small" }, "A clearance can be withdrawn while no task has been handed to anyone. After that, stop the case instead."),
      field("withdraw-note", "Why it is withdrawn", why),
      h("div", { class: "row" }, recorder("withdraw-clearance", "Withdraw the clearance", false, () => ({ decision: "withdraw", note: why.value }), `${base}/clearances`)));
  }
  let sign = null;
  if (offers.has("sign")) {
    const why = text("sign-note", 300);
    sign = h("div", { class: "card", id: "sign" }, h("h3", {}, "Your sign-off"),
      h("p", { class: "muted" }, "An independent sign-off of a disposal list whose every target has its proof of disposal. It draws a sample document scoped to this disposal list and version. It disposes of nothing and is not a legal conclusion."),
      field("sign-note", "What you compared before signing", why),
      h("div", { class: "row" }, recorder("sign-off", "Sign and draw the sample", true, () => ({ expected_digest: c.manifest.digest, note: why.value }), `${base}/sign-off`)));
  }
  let cancel = null;
  if (offers.has("cancel")) {
    const why = text("cancel-note", 300);
    cancel = h("details", { class: "card section", id: "cancel" }, h("summary", {}, "Stop this case", h("span", { class: "hint" }, "Nothing that was disposed of is put back")),
      h("p", { class: "muted" }, "Before anything is disposed of, stopping cancels the case. Afterwards it is recorded as a partial disposal. While a task is out with no proof of disposal it is refused, until its outcome is known."),
      field("cancel-note", "Why it is being stopped", why),
      h("div", { class: "row" }, recorder("cancel-case", "Cancel the case", false, () => ({ expected_revision: c.revision, note: why.value }), `${base}/cancellation`)));
  }
  const statusButton = h("button", { type: "button", id: "download-status" }, "Download status (text)");
  statusButton.addEventListener("click", () => download(c.status_report, "text/plain", `${c.number}-status.txt`));
  const sampleCard = (sample) => {
    const save = h("button", { type: "button", class: "sample-download" }, "Download the sample (text)");
    save.addEventListener("click", () => download(sample.text, "text/plain", `${sample.case}-generation-${sample.generation}-SAMPLE.txt`));
    const json = h("button", { type: "button", class: "sample-download" }, "Download the sample (JSON)");
    json.addEventListener("click", () => download(JSON.stringify(sample, null, 2), "application/json", `${sample.case}-generation-${sample.generation}-SAMPLE.json`));
    return h("div", { class: "card record sample" },
      h("h4", {}, `${sample.label} · version ${sample.generation}`, " ", tag(sample.validity === "current" ? "Sample · current" : "Sample · superseded", sample.validity === "current" ? "plain" : "high")),
      h("p", {}, sample.statement),
      h("p", { class: "muted small" }, `As of ${when(sample.as_of)} · ${count(sample.targets.length, "target")} · signed by ${sample.signed_by_says || sample.signed_by} · disposal list ${sample.manifest_digest.slice(0, 19)}… · a sample document, never an actual certificate`),
      h("details", { class: "evidence" }, h("summary", {}, "Read the sample"), h("pre", { class: "sample-text" }, sample.text)),
      h("div", { class: "row" }, save, json));
  };
  const manifestSection = (cls, title, lede) => {
    const mine = rows.filter((m) => m.class === cls);
    if (!mine.length) return null;
    return [h("h3", {}, `${title} · ${mine.length}`), lede ? h("p", { class: "muted small" }, lede) : null,
      table([
        { label: "Ref", cell: (m) => h("span", { class: "mono" }, m.ref || "") },
        { label: "Item", cell: (m) => [h("strong", {}, m.label), m.method ? h("div", { class: "muted small" }, m.method) : null,
          m.why ? h("div", { class: "muted small" }, m.why) : null,
          m.entries ? h("div", { class: "muted small" }, `${m.entries.owned} of its own entries among ${m.entries.owned + m.entries.survivors}`
            + (m.comparison ? ` · ${m.comparison.removed} removed · ${m.comparison.others_intact} of ${m.entries.survivors} others intact` : "")) : null] },
        { label: "Reported by", cell: (m) => (m.authority ? [m.authority, m.custodian ? h("div", { class: "muted small" }, `held by ${m.custodian}`) : null] : "") },
        { label: "State", cell: (m) => [tag(...pair(DESTROY_ROW, m.state)),
          m.until ? h("div", { class: "muted small" }, `until ${m.until}${m.days_remaining !== null ? ` · ${count(m.days_remaining, "day")} left` : ""}`) : null,
          m.recoverable_until && !m.until ? h("div", { class: "muted small date-source" }, m.recoverable_until.says) : null,
          m.says && m.state !== "preserved" && m.state !== "excluded" ? h("div", { class: "muted small row-says" }, m.says) : null,
          m.retention.map((line) => h("div", { class: "muted small retention-block" }, `Blocked by retention. ${line}`)),
          approval.partial && ["destroy", "revoke_or_detach"].includes(m.class) ? h("div", { class: "muted small" }, m.cleared ? "Cleared." : "Not cleared.") : null] },
        { label: "Task", cell: (m) => [m.task === "requested" ? h("div", { class: "muted small" }, "Recorded for its custodian. Nothing was sent.") : null, handoff(m)] },
      ], mine)];
  };
  // One recoverable-until date for each copy, with the source of that date beside it.
  const recovery = c.recovery.map((x) => [`${x.item} · ${x.custodian} · ${x.until ? `until ${x.until} · ${count(x.days_remaining, "day")} remaining` : "no date recorded"} · ${x.recheck === "due" ? "recheck due now" : x.recheck === "undated" ? "ask when it ages out" : `recheck on ${x.until}`}`,
    h("div", { class: `muted small date-source${x.disagree ? " disagree" : ""}` }, x.disagree ? tag("Two dates on record", "medium") : null, x.disagree ? " " : null, x.says)]);

  return h("div", {},
    head(`${c.number} · ${c.asset.name || "a system"}`, c.reason, h("a", { href: link("/requests") }, "Requests")),
    h("div", { class: "row" },
      h("span", { id: "case-state", class: `tag ${pair(DESTROY_DECISION, c.decision)[1]}` }, pair(DESTROY_DECISION, c.decision)[0]),
      tag(`Version ${c.generation}`, "plain"),
      c.monitoring.active ? null : tag("Tracking ended with the subscription", "medium")),
    h("p", { class: "case-headline", id: "case-headline" }, c.headline),
    h("p", { id: "case-summary" }, c.summary),
    // One account of what has happened and what has not, in order, in place of three states side by side.
    h("div", { class: "card plain-account", id: "plain-account" }, h("h3", {}, "Where this case stands"),
      h("p", { id: "plain-stage" }, h("strong", {}, c.plain.stage)),
      h("ol", { class: "account", id: "plain-steps" }, c.plain.account.map((line) => h("li", {}, line))),
      h("p", { class: "muted small" }, c.plain.nothing_done_here)),
    h("p", { class: "muted small" }, `As of ${when(c.as_of)} · asked for by ${c.people.asked} on ${day(c.requested_at)} · planned from `,
      fromConsole(c.retirement.console) ? h("a", { href: fromConsole(c.retirement.console) }, c.retirement.number) : c.retirement.number,
      c.asset.id && ID.test(c.asset.id) ? [" · ", h("a", { href: link(`/asset/${c.asset.id}`) }, "Open the record")] : null),
    h("p", { class: "muted small", id: "simulation" }, c.simulation),
    casePlanNote(c.plan_sentence),
    note ? h("div", { class: "verdict", id: "case-note" }, note) : null,
    c.monitoring.active ? null : h("div", { class: "verdict medium", id: "monitoring" }, h("strong", {}, "Tracking of this case has ended"), c.monitoring.text),
    c.collateral_impact.map((x) => h("div", { class: "verdict high" }, h("strong", {}, "Another service was affected. Nothing more is handed off."), x.text)),
    c.decision === "reopened" ? h("div", { class: "verdict high", id: "reopened" }, h("strong", {}, `Version ${c.generation} opened`),
      "Nothing from the earlier version of the list counts for this one. An earlier sample is kept and marked superseded, not replaced. ",
      c.milestones.length ? c.milestones[c.milestones.length - 1].text : "") : null,
    c.blocked_by.length ? h("div", { class: "card", id: "blocked-by" }, h("h3", {}, "Waiting on"),
      h("ul", { class: "unknowns" }, c.blocked_by.map((b) => h("li", {}, b.reason, h("strong", {}, ` ${b.resolver}.`))))) : null,

    h("h2", {}, "Clearance to begin"),
    h("div", { class: "card", id: "clearance" },
      h("p", {}, h("span", { class: "mono" }, `${c.manifest.digest.slice(0, 19)}…`), " · ", tag(...pair(CLEARANCE, approval.state)),
        approval.by ? h("span", { class: "muted small", id: "cleared-by" }, ` ${{ rejected: "refused by", withdrawn: "withdrawn by" }[approval.state] || (approval.partial ? "cleared in part by" : "cleared by")} ${approval.by_says} on ${day(approval.at)}${approval.state === "current" ? ` · lasts until ${day(approval.expires_at)}` : ""}`) : null),
      approval.partial ? h("p", { id: "cleared-part" }, `Cleared: ${list(approval.cleared)}. Not cleared: ${list(approval.not_cleared)}.`) : null,
      approval.condition ? h("p", { id: "clearance-condition-says" }, h("strong", {}, "Condition: "), approval.condition) : null,
      approval.note ? h("p", { class: "muted" }, `Reviewer's note: ${approval.note}`) : null,
      h("p", { class: "muted small" }, `Checks: ${c.checkpoint.text}`),
      clear, withdraw,
      // Every decision on the list: who, when, the exact list they saw and any condition.
      c.clearances.length ? h("details", { class: "evidence", id: "clearances" }, h("summary", {}, `Who decided, and the list each saw · ${c.clearances.length}`),
        c.clearances.map((x) => h("div", { class: "clearance-record" },
          h("p", {}, h("strong", {}, `${cap(words(x.decision))} by ${x.by_says}`), ` · ${when(x.at)}`, x.same_list_as_now ? null : [" · ", tag("An earlier list", "plain")]),
          x.items ? h("p", { class: "muted small" }, `Items cleared: ${list(x.items)}.`) : null,
          x.condition ? h("p", { class: "muted small" }, `Condition: ${x.condition}`) : null,
          x.note ? h("p", { class: "muted small" }, `Reason given: ${x.note}`) : null,
          h("p", { class: "muted small" }, "Fingerprint of the list they saw: ", h("span", { class: "mono" }, x.fingerprint)),
          x.list ? h("details", {}, h("summary", {}, `The list they saw · ${x.list.length} lines`),
            h("ul", { class: "unknowns" }, x.list.map((line) => h("li", {}, `${line.ref || "kept"} ${line.label} · ${words(line.class)}`)))) : h("p", { class: "muted small" }, "The list itself was not kept with decisions recorded before this was added. Its fingerprint was.")))) : null),

    h("h2", { id: "manifest-title" }, `The disposal list · ${settled.length} of ${targets.length} targets have proof of disposal`),
    h("div", { id: "manifest" },
      manifestSection("destroy", "Dispose of", "Each is disposed of by its custodian, in the custodian's own system."),
      manifestSection("revoke_or_detach", "Revoke or detach", "Only this system's use ends. What it was connected to stays."),
      manifestSection("hold", "Under a hold: not disposed of", "A held item is never handed off. It keeps the disposal list from being completed until whoever placed the hold lifts it."),
      manifestSection("preserve", "Preserve", "Kept. A service that shares something with it is read again once everything else is done."),
      manifestSection("excluded", "Outside the disposal list", null),
      h("h3", {}, "Cannot verify"),
      h("ul", { class: "unknowns", id: "cannot-verify" }, c.cannot_verify.map((x) => h("li", {}, h("strong", {}, `${x.label}: `), x.why)))),

    c.recovery.length ? h("div", { class: "card", id: "recovery" }, h("h3", {}, "Can still be recovered"),
      h("ul", { class: "unknowns", id: "recovery-list" }, recovery.map((line) => h("li", {}, line))),
      h("p", { class: "muted small" }, "The date passing disposes of nothing and proves nothing. On that day a recheck is due: its system has to report it gone.")) : null,

    offers.has("collect") ? collectCard(c, base, "reports from each system") : null,
    offers.has("receipts") ? readingsCard(c, base, DESTRUCTION_RECEIPTS) : null,

    h("h2", {}, "Records, retention and copies held elsewhere"),
    h("div", { class: "card", id: "case-retention" },
      c.retention.length ? h("ul", { class: "unknowns", id: "retention-list" }, c.retention.map((x) => h("li", {}, tag(x.blocks ? (x.item ? "Blocks this list" : "Still kept") : "No longer blocks", x.blocks ? "medium" : "plain"), ` ${x.says}`)))
        : h("p", { class: "muted", id: "no-retention" }, "No record set is listed for this system, so no retention rule is known to apply. That is not the same as none."),
      h("h4", {}, "Copies a vendor or an AI provider holds"),
      c.outside_copies.length ? h("ul", { class: "unknowns", id: "outside-copies" }, c.outside_copies.map((x) => h("li", {}, h("strong", {}, `${x.what} · ${x.holder}`), ` · ${x.says}`)))
        : h("p", { class: "muted", id: "no-outside-copies" }, "None is recorded. That is not the same as none."),
      h("p", { class: "muted small" }, "These copies are never on the list above. Nothing here can reach them, and what a holder says about one is a statement, not proof."),
      c.asset.id && ID.test(c.asset.id) ? h("p", {}, h("a", { id: "retention-system", href: link(`/retention/system/${c.asset.id}`) }, "Records, retention and copies for this system")) : null),

    h("h2", {}, "The sample document"),
    h("p", {}, h("a", { id: "proof-document", href: link(`/retention/proof/${c.id}`) }, "Open the sample proof-of-disposal document as a page to print"), " · with the disposal list as a file (CSV)."),
    h("div", { id: "sample" },
      answer.certificate ? sampleCard(answer.certificate)
        : h("div", { class: "card", id: "sample-withheld" }, h("h3", {}, "Why no sample document can be made yet"),
          h("ul", { class: "unknowns" }, answer.withheld_because.map((w) => h("li", {}, w)))),
      answer.earlier.map(sampleCard)),
    sign,

    c.handoffs.length ? [h("h2", {}, "Tasks recorded"),
      h("ul", { class: "unknowns", id: "handoffs" }, c.handoffs.map((x) => h("li", {}, h("strong", {}, x.subject), ` · for ${x.to} · ${when(x.at)} · not sent`, h("div", { class: "muted small" }, x.native_action))))] : null,
    c.notices.length ? [h("h2", {}, "Notices drafted"),
      h("ul", { class: "unknowns", id: "notices" }, c.notices.map((n) => h("li", {}, h("strong", {}, `${cap(words(n.kind))} for ${n.to || "nobody named"}`), ` · not sent · ${n.text}`)))] : null,
    c.investigate.length ? [h("h2", {}, "To look into"), h("ul", { class: "unknowns", id: "investigate" }, c.investigate.map((x) => h("li", {}, x)))] : null,

    h("h2", {}, "Proof of disposal"),
    h("div", { id: "receipts" }, table([
      { label: "Target", cell: (r) => [r.item ? h("span", { class: "mono" }, r.item) : "", r.label ? ` ${r.label}` : ""] },
      { label: "Source", cell: (r) => r.source },
      { label: "Says", cell: (r) => [`${cap(words(r.kind))}: ${r.result}`, r.until ? h("div", { class: "muted small" }, `until ${r.until}`) : null,
        r.entries !== null ? h("div", { class: "muted small" }, `${r.entries} ${r.entries === 1 ? "entry" : "entries"}`) : null] },
      { label: "Reference", cell: (r) => h("span", { class: "mono" }, r.ref || "") },
      { label: "Observed", cell: (r) => when(r.occurred_at) },
      { label: "Accepted as evidence", cell: (r) => [tag(r.counted ? "Accepted" : "Not accepted", r.counted ? "ok" : "plain"), r.why ? h("div", { class: "muted small" }, r.why) : null] },
    ], c.receipts, "No proof of disposal has been imported.")),

    h("h2", {}, "Never done from here"),
    h("ul", { class: "unknowns" }, c.never_done_here.map((n) => h("li", {}, n))),
    cancel,
    h("h2", {}, "What happened, in order"),
    h("div", { id: "case-chronology" }, chronology(c.chronology, { now: c.as_of })),
    h("h2", {}, "History"),
    h("ul", { class: "unknowns", id: "history" }, c.history.map((x) => h("li", {}, `${when(x.at)} · ${x.by_says} · ${x.text}`,
      x.rows.length ? h("ul", { class: "history-rows" }, x.rows.map((line) => h("li", { class: "muted small" }, line))) : null))),
    h("div", { class: "row" }, statusButton),
    about(c.context));
}

async function viewRetirement(id) {
  const c = await get(`/v1/retirements/${id}`);
  const base = `/v1/retirements/${c.id}`;
  const offers = new Set(c.offers);
  const people = offers.has("revise") ? roster(await get("/v1/owners")) : [];
  const note = state.caseNote && state.caseNote.id === c.id ? state.caseNote.text : null;
  state.caseNote = null;
  const done = (k) => k.state === "verified" || k.state === "reported";
  const open = c.checks.filter((k) => !done(k));
  const text = (elementId, max) => h("input", { type: "text", id: elementId, maxlength: String(max), autocomplete: "off" });
  const independent = c.verification.in_plan;
  const approval = c.plan.approval;

  // One hand-off control for each check that is still open. It records who was asked, and confirms nothing.
  const handoff = (k) => {
    if (!offers.has("hand_off") || done(k)) return null;
    const choices = k.task === "not_started" || k.task === "applied" ? [["requested", `Handed to ${k.administrator}`]]
      : k.task === "outcome_unknown" ? [["requested", "Hand it off again"]]
        : [["acknowledged", "They acknowledged it"], ["no_response", "No response"]];
    const what = h("select", { id: `task-${k.ref}`, "aria-label": `What to record for ${k.label}` }, choices.map(([value, label]) => h("option", { value }, label)));
    const status = h("span", { class: "muted small", role: "status" });
    const button = h("button", { type: "button", class: "task-control", id: `record-${k.ref}` }, "Record");
    const key = newKey();
    button.addEventListener("click", async () => {
      status.textContent = "Recording.";
      try {
        await send(`${base}/tasks`, { control: k.ref, operation_key: key, state: what.value });
        render();
      } catch (error) {
        status.textContent = error.code === "reconcile_first" ? error.message : `Not recorded: ${error.message}`;
      }
    });
    return h("div", { class: "row" }, what, button, status);
  };

  let plan = null;
  if (offers.has("approve")) {
    const why = text("approval-note", 300);
    const decided = (decision) => () => {
      const payload = { expected_digest: c.plan.digest, decision };
      if (why.value.trim()) payload.note = why.value;
      return payload;
    };
    plan = h("div", { id: "approve" },
      h("p", { class: "muted" }, "Approving lets each change be handed to its administrator. It retires nothing by itself: the case counts as retired only when every check is confirmed by its own system."),
      field("approval-note", "Why (needed to reject)", why),
      h("div", { class: "row" }, recorder("approve-plan", "Approve this plan", true, decided("approve"), `${base}/approval`),
        recorder("reject-plan", "Reject", false, decided("reject"), `${base}/approval`)));
  } else if (approval.state !== "current" && c.decision !== "cancelled" && c.decision !== "closed") {
    plan = h("p", { class: "muted", id: "awaiting-approval" }, c.plan.changed
      ? "The plan has to be revised to what the sources show now before anyone can approve it."
      : "Someone who did not draft this case approves the plan. Nothing is handed off before that.");
  }
  let revise = null;
  if (offers.has("revise")) {
    const who = h("select", { id: "revise-owner" }, options(people, "Keep who decides now"));
    revise = h("div", { id: "revise" },
      field("revise-owner", "Who decides for this case", who),
      h("div", { class: "row" }, recorder("revise-plan", "Revise the plan to what the sources show now", false, () => {
        const payload = { expected_digest: c.plan.current_digest };
        if (who.value) payload.decision_owner_id = who.value;
        return payload;
      }, `${base}/revision`), h("span", { class: "muted small" }, "An approval of the earlier plan stops counting.")));
  }

  let sign = null;
  if (offers.has("sign")) {
    const why = text("sign-note", 300);
    sign = h("div", { class: "card", id: "sign" }, h("h3", {}, "Your sign-off"),
      h("p", { class: "muted" }, "An independent sign-off of a retirement that is verified within its checked scope with nothing outstanding. It removes nothing and is not a certificate."),
      field("sign-note", "What you checked before signing", why),
      h("div", { class: "row" }, recorder("sign-off", "Sign off this retirement", true, () => ({ expected_revision: c.revision, note: why.value }), `${base}/closure`)));
  }
  let cancel = null;
  if (offers.has("cancel")) {
    const why = text("cancel-note", 300);
    cancel = h("details", { class: "card section", id: "cancel" }, h("summary", {}, "Cancel this case", h("span", { class: "hint" }, "Only before anything is handed off")),
      h("p", { class: "muted" }, "Cancelling stops the case. Once a change has been handed off it is refused: nothing that was removed is put back automatically."),
      field("cancel-note", "Why it is being cancelled", why),
      h("div", { class: "row" }, recorder("cancel-case", "Cancel this case", false, () => ({ expected_revision: c.revision, note: why.value }), `${base}/cancellation`)));
  }

  const says = (o) => `${o.what} · ${o.source} · ${when(o.at)}`;
  const activity = c.activity.after_retirement.length + c.activity.before_retirement.length + c.activity.denied.length + c.investigate.length;
  const statusButton = h("button", { type: "button", id: "download-status" }, "Download status (text)");
  statusButton.addEventListener("click", () => download(c.status_report, "text/plain", `${c.number}-status.txt`));
  const coverage = c.verdicts.coverage;

  return h("div", {},
    head(`${c.number} · ${c.asset.name || "a system"}`, c.reason, h("a", { href: link("/requests") }, "Requests")),
    h("div", { class: "row" },
      h("span", { id: "case-state", class: `tag ${pair(DECISION, c.decision)[1]}` }, pair(DECISION, c.decision)[0]),
      tag(`Version ${c.generation}`, "plain"), tag(...pair(APPROVAL, approval.state)),
      independent ? null : tag("Not independently verified", "medium")),
    h("p", { class: "case-headline", id: "case-headline" }, c.headline),
    h("p", { id: "case-summary" }, c.summary),
    h("p", { class: "muted small" }, `As of ${when(c.as_of)} · asked for by ${c.people.asked} on ${day(c.requested_at)} · ${c.people.decides || "nobody named"} decides for this system`,
      c.asset.id && ID.test(c.asset.id) ? [" · ", h("a", { href: link(`/asset/${c.asset.id}`) }, "Open the record")] : null),
    h("p", { class: "muted small", id: "simulation" }, c.simulation),
    note ? h("div", { class: "verdict", id: "case-note" }, note) : null,
    casePlanNote(c.plan_sentence),

    c.collateral_impact.map((x) => h("div", { class: "verdict high" }, h("strong", {}, "Another service was affected. Nothing more is handed off."), x.text)),
    c.decision === "reopened" ? h("div", { class: "verdict high", id: "reopened" }, h("strong", {}, `Version ${c.generation} opened`),
      "The earlier record is kept and marked superseded, not replaced. ", c.milestones.length ? c.milestones[c.milestones.length - 1].text : "") : null,
    c.suppression ? h("div", { class: "verdict high", id: "suppression" }, h("strong", {}, `${c.suppression.reported_by} reports a restored copy`),
      `${c.suppression.text} ${c.suppression.entries} ${c.suppression.entries === 1 ? "entry is" : "entries are"} on the list already removed.`) : null,
    c.blocked_by.length ? h("div", { class: "card", id: "blocked-by" }, h("h3", {}, "Waiting on"),
      h("ul", { class: "unknowns" }, c.blocked_by.map((b) => h("li", {}, b.reason, h("strong", {}, ` ${b.resolver}.`))))) : null,

    h("h2", {}, "Four answers, never one"),
    h("ul", { class: "verdicts", id: "verdicts" }, VERDICTS.map(([key, label]) => h("li", {}, h("strong", {}, `${label}: `), `${cap(words(c.verdicts[key].state))}. ${c.verdicts[key].text}`))),
    h("p", { class: "muted small", id: "coverage" }, coverage.scope,
      coverage.silent.length ? ` Not yet heard from: ${list(coverage.silent)}.` : ""),

    h("h2", {}, "The plan"),
    h("div", { class: "card", id: "plan" },
      h("p", {}, h("span", { class: "mono" }, `${c.plan.digest.slice(0, 19)}…`), ` · revision ${c.plan.revision} · `, tag(...pair(APPROVAL, approval.state)),
        approval.by ? h("span", { class: "muted small", id: "approved-by" }, ` ${approval.state === "rejected" ? "by" : "approved by"} ${approval.by_says || approval.by} on ${day(approval.at)}${approval.state === "current" ? ` · lasts until ${day(approval.expires_at)}` : ""}`) : null),
      approval.note ? h("p", { class: "muted" }, `Reviewer's note: ${approval.note}`) : null,
      c.plan.changed ? h("div", { class: "verdict medium", id: "plan-changed" }, h("strong", {}, "What the sources show has changed since this plan was written"),
        h("ul", { class: "unknowns" }, c.plan.changes.map((x) => h("li", {}, x)))) : null,
      c.escalated_to ? h("p", { class: "muted" }, `${c.decision_owner.name} has left. ${c.escalated_to.name ? `${c.escalated_to.name}, the backup owner, is asked to take it.` : "Nobody is named to take it."}`) : null,
      revise, plan),

    h("h2", {}, `Checks · ${c.checks.filter(done).length} of ${c.checks.length} ${independent ? "confirmed" : "reported"}`),
    h("div", { id: "checks" }, table([
      { label: "Ref", cell: (k) => h("span", { class: "mono" }, k.ref) },
      { label: "Check", cell: (k) => [h("strong", {}, k.label), h("div", { class: "muted small" }, k.native_action),
        h("div", { class: "muted small" }, `changed by ${k.administrator}${k.generation ? ` · copy ${k.generation}` : ""}`),
        k.manifest ? h("div", { class: "muted small" }, `${k.manifest.owned} of its own entries among ${k.manifest.owned + k.manifest.survivors}`
          + (k.manifest.remaining ? ` · ${k.manifest.remaining.length} still present · ${k.manifest.survivors_intact} of ${k.manifest.survivors} others intact` : "")) : null] },
      { label: "Confirmed by", cell: (k) => [k.authority, k.residual_minutes ? h("div", { class: "muted small" }, `after ${k.change_source} reports the change, and past ${k.residual_minutes} minutes of access already handed out`) : null,
        k.evidence_policy === "machine" ? null : h("div", { class: "muted small" }, "or an attestation that says who attests and what it leaves out")] },
      { label: "State", cell: (k) => [tag(...pair(RETIRE_CHECK, k.state)), k.held ? [" ", tag("Under a hold", "medium")] : null,
        k.reason ? h("div", { class: "muted small" }, k.reason) : null,
        k.decided ? h("div", { class: "muted small check-decided" }, k.decided) : null,
        k.evidence_class ? h("div", { class: "muted small" }, `${EVIDENCE_CLASS[k.evidence_class] || cap(words(k.evidence_class))}${k.last_confirmed_at ? ` · ${when(k.last_confirmed_at)}` : ""}`) : null,
        evidence(k.evidence, "System reports"),
        k.history.length ? h("details", { class: "evidence check-history" }, h("summary", {}, `Each time it was read (${k.history.length})`),
          h("ul", {}, k.history.map((x) => h("li", {}, `${when(x.observed_at)} · ${x.source} reported ${words(x.result || x.kind)} · ${x.accepted ? "counted" : `not counted: ${x.why_not || "no reason recorded"}`} · brought in by ${x.brought_in_by}${x.via ? ` through ${words(x.via.replace(":", " "))}` : ""}`)))) : null] },
      { label: "Hand-off", cell: (k) => [RETIRE_TASK[k.task] ? h("div", { class: "muted small" }, RETIRE_TASK[k.task]) : null, handoff(k)] },
    ], c.checks)),

    open.length && c.decision !== "draft" && c.decision !== "cancelled" ? h("div", { class: "card", id: "still-open-card" },
      h("h3", {}, "Still open"),
      h("ul", { class: "unknowns", id: "still-open" }, open.map((k) => h("li", {}, h("strong", {}, k.label), `: ${k.reason || "No current report."} Ask ${k.authority}.`)))) : null,

    offers.has("collect") ? collectCard(c, base, "receipts") : null,
    offers.has("readings") ? readingsCard(c, base, RECEIPTS) : null,

    h("h2", {}, "What remains"),
    h("div", { class: "card", id: "remains" },
      c.obligations.length
        ? h("ul", { class: "unknowns", id: "remains-list" }, c.obligations.map((o) => h("li", {}, h("strong", {}, o.item), ` · ${REMAINS[o.kind] || cap(words(o.kind))} · ${o.custodian}${o.basis ? ` · ${o.basis}` : ""} · review ${o.review_on}`,
          o.recoverable_until ? h("div", { class: `muted small date-source${o.recoverable_until.disagree ? " disagree" : ""}` }, o.recoverable_until.disagree ? [tag("Two dates on record", "medium"), " "] : null, o.recoverable_until.says) : null,
          h("div", { class: "muted small rule-says" }, o.rule_says),
          o.overdue ? [" ", tag("Review overdue", "high"), ` Nothing was assumed gone. ${o.escalated_to || "A named person"} decides what happens next.`] : null)))
        : h("p", { class: "muted", id: "nothing-remains" }, "Nothing is recorded as remaining. That covers what was declared, and nothing else."),
      c.holds.length ? [h("h4", {}, "Holds"), h("ul", { class: "unknowns", id: "holds" }, c.holds.map((x) => h("li", {}, h("strong", {}, x.item),
        ` · ${x.basis || "no basis recorded"} · placed by ${x.placed_by}${x.custodian ? ` · ${x.custodian}` : ""}${x.review_on ? ` · review ${x.review_on}` : ""} · ${x.applied === "confirmed" ? "confirmed held by its system" : x.applied === "unknown" ? "its system could not be read" : "not yet confirmed by its system"}`,
        x.complete ? null : ` · missing: ${list(x.missing)}`)))] : null,
      inQuarantine(c.recorded_in_quarantine),
      h("h4", {}, "Stays where it is"), h("ul", { class: "unknowns" }, c.preserve.map((p) => h("li", {}, p))),
      h("p", { class: "muted small", id: "no-destruction" }, c.destruction.reasons.join(" ")),
      c.destruction.case && fromConsole(c.destruction.case.console)
        ? h("p", { id: "destruction-case" }, "Disposal case: ", h("a", { href: fromConsole(c.destruction.case.console) }, `${c.destruction.case.number}: ${c.destruction.case.headline}`))
        : c.asset.id && ID.test(c.asset.id) ? h("p", {}, h("a", { class: "next quiet", id: "preview-destruction", href: link(`/destruction/new/${c.asset.id}`) }, "Disposal preview"),
          h("span", { class: "muted small" }, " Four lists: dispose of, revoke or detach, preserve, cannot verify. Looking records nothing.")) : null),

    c.records.length ? [h("h2", {}, "Records"),
      h("div", { id: "records" }, c.records.map((r) => h("div", { class: "card record" }, h("h4", {}, `Retirement Evidence Record · version ${r.generation}`),
        h("p", {}, r.statement),
        h("p", { class: "muted small" }, `As of ${when(r.as_of)} · ${count(r.checks, "check")}${r.attested_checks ? ` · ${r.attested_checks} by attestation` : ""} · ${words(r.validity)}${r.signed_by ? ` · signed off by ${c.people.signed || r.signed_by}` : ""} · not a certificate and not a statement that anything was erased`))))] : null,
    sign,

    h("h2", {}, "Other services"),
    c.other_services_affected.length
      ? c.other_services_affected.map((a) => {
        const now = c.survivors.find((s) => s.name === a.name);
        return h("div", { class: "verdict medium" }, h("strong", {}, a.name, now ? ` · ${words(now.status)}` : ""), a.because);
      })
      : h("p", { class: "muted" }, "No other system is known to depend on what this one is connected to. Coverage limits apply."),

    c.frozen_requests.length ? [h("h2", {}, "Access requests frozen"),
      h("div", { class: "card", id: "frozen" }, c.frozen_requests.map((r) => h("p", {}, fromConsole(r.console) ? h("a", { href: fromConsole(r.console) }, `A request ${words(r.state)}`) : `A request ${words(r.state)}`, `: ${r.next_step}`)))] : null,

    activity ? [h("h2", {}, "Activity"),
      h("div", { class: "card", id: "activity" },
        c.activity.after_retirement.length ? [h("h4", {}, "Ran after it was retired"), h("ul", { class: "unknowns" }, c.activity.after_retirement.map((o) => h("li", {}, says(o))))] : null,
        c.activity.denied.length ? [h("h4", {}, "Tried and was refused"), h("ul", { class: "unknowns" }, c.activity.denied.map((o) => h("li", {}, says(o))))] : null,
        c.activity.before_retirement.length ? [h("h4", {}, "Reported from before it was retired"), h("ul", { class: "unknowns" }, c.activity.before_retirement.map((o) => h("li", {}, says(o))))] : null,
        c.investigate.length ? [h("h4", {}, "To look into"), h("ul", { class: "unknowns" }, c.investigate.map((x) => h("li", {}, x)))] : null)] : null,

    section("Proposed hand-offs", `${c.handoffs.length} · none sent by DeputyGuard`, false,
      c.handoffs.length ? h("ul", { class: "unknowns" }, c.handoffs.map((x) => h("li", {}, h("strong", {}, `${cap(words(x.kind))}: `), `${x.subject} · for ${x.to} · ${when(x.at)}`, h("div", {}, x.native_action))))
        : h("p", { class: "muted" }, "Nothing has been handed off."),
      c.notices.length ? [h("h4", {}, "Notices this would raise"), h("p", { class: "muted small" }, "Simulated. Nothing is sent to anyone."),
        h("ul", { class: "unknowns" }, c.notices.map((n) => h("li", {}, `${n.to || "Someone"}: ${n.text}`)))] : null),

    section("System reports", `${c.readings.length} received`, false,
      table([
        { label: "Check", cell: (r) => (r.check ? [h("span", { class: "mono" }, r.check), ` ${r.label}`] : (r.item || "The case")) },
        { label: "Source", cell: (r) => [r.source, r.attested_by ? h("div", { class: "muted small" }, `attested by ${r.attested_by}`) : null, h("div", { class: "muted small arrived" }, arrived(r))] },
        { label: "Report from the system", cell: (r) => [`${r.kind === "state" ? "" : `${words(r.kind)}: `}${r.result || ""}${r.entries !== null && r.entries !== undefined ? ` · ${r.entries} entries listed` : ""}`,
          h("div", { class: "muted small" }, EVIDENCE_CLASS[r.evidence] || cap(words(r.evidence || "record")))] },
        { label: "Occurred", cell: (r) => when(r.occurred_at) },
        { label: "What it shows", cell: (r) => [r.counted ? tag("Accepted as evidence", "plain") : (r.why ? [tag("Not accepted", "medium"), h("div", { class: "muted small" }, r.why)] : tag("Recorded", "plain")),
          r.proves ? h("div", { class: "muted small" }, `Shows: ${r.proves}`) : null, r.does_not_prove ? h("div", { class: "muted small" }, `Does not show: ${r.does_not_prove}`) : null] },
      ], c.readings, "No system report has been imported.")),

    section("Never done from here", null, false, h("ul", { class: "unknowns" }, c.never_done_here.map((n) => h("li", {}, n)))),

    h("h2", {}, "Documents and recovery"),
    h("div", { class: "card", id: "case-documents" },
      h("p", {}, h("a", { id: "record-document", href: link(`/retention/record/${c.id}`) }, "Open the Retirement Evidence Record as a page to print"), c.records.length ? " · stamped with when it was made, for whom and a fingerprint." : " · none exists yet, and the page says why."),
      h("p", {}, h("a", { id: "recovery-link", href: link(`/retention/recovery/${c.id}`) }, "Recovery plan, restore drill, replacement and recipe")),
      h("p", { class: "muted small", id: "people-says" }, `Asked for by ${c.people.asked}. ${c.people.plan_says} Signed off by ${c.people.signed || "nobody yet"}. ${c.people.says}`)),
    h("h2", {}, "What happened, in order"),
    h("div", { id: "case-chronology" }, chronology(c.chronology, { now: c.as_of })),
    h("h2", {}, "History"),
    h("ul", { class: "timeline", id: "history" }, c.history.map((line) => h("li", {}, h("time", { datetime: line.at }, when(line.at)), h("div", {}, line.text, h("span", { class: "muted small" }, ` · ${line.by_says || line.by}`),
      line.rows.length ? h("ul", { class: "history-rows" }, line.rows.map((row) => h("li", { class: "muted small" }, row))) : null)))),
    cancel,
    h("div", { class: "row" }, statusButton, h("span", { class: "muted small" }, "A plain-text summary of this page, made in this browser. Nothing is sent.")),
    about(c.context));
}

// --- Reports, Settings -------------------------------------------------------------------------

// --- compliance workspace: the same evidence, read for compliance, counsel and audit --------------
// Reads only. A count here is a count of what the connected sources show. Nothing on these screens is
// a rate, a score, a finding or a legal conclusion, and a link that is not on record is shown as missing.

const LIFE = {
  in_use: "In use", in_development: "In development", being_retired: "Being retired", retired: "Retired",
  removed_from_register: "Removed from the systems list", not_in_register: "Not on any systems list",
};
const GAP = {
  vendor_revision: "Vendor score revision missing", notice_reference: "Notice reference missing", model_revision: "Model revision missing",
  human_review: "Review record missing", reason: "Recorded reason missing", deployment: "Issuing deployment missing",
};
const CHAIN = {
  deployment: "Issued by", model_revision: "Model revision", vendor_revision: "Vendor score revision", human_review: "Human review",
  reason: "Reason given", notice_reference: "Notice",
};
const CHAIN_STATE = { on_record: ["On record", "ok"], missing: ["Missing", "high"], not_applicable: ["Does not apply", "plain"] };

const EXC_STATE = { open: ["Open", "medium"], risk_accepted: ["Risk accepted", "medium"], closed: ["Closed", "ok"] };
const REQUEST_STEP = {
  draft: ["Draft", "plain"], requested: ["Requested", "medium"], received: ["Received", "medium"], approved: ["Approved for production", "ok"],
  produced: ["Produced", "ok"], withdrawn: ["Withdrawn", "plain"],
};
const REDACTION = { none: "Nothing removed", identifiers_removed: "Identifiers removed", privileged_withheld: "Privileged material withheld" };
const text = (id, attrs) => h("input", { type: "text", id, autocomplete: "off", ...(attrs || {}) });
const date = (id) => h("input", { type: "date", id });
const choice = (id, pairs) => h("select", { id }, pairs.map(([value, label]) => h("option", { value }, label)));
const pieces = (value) => value.split(/[,\n]/).map((part) => part.trim()).filter(Boolean);
const goTo = (path) => { const target = link(path); if (location.hash === target) render(); else location.hash = target; };

// What the review screens are built from. The compliance module draws them, with these labels and cards of
// this file handed over so that one screen and the next say the same words.
function reviewParts() {
  return { GAP, CHAIN, CHAIN_STATE, LIFE, EXC_STATE, SOURCE, REPORT_KIND, SECTION_STATE, requestsCard, assignCard, planGate, planned,
    regulatoryCard, inventoryCard, there, named };
}

// One requested document: what can be done next with it, by a compliance officer, and nothing for anyone else.
function requestActions(item) {
  const act = (id, label, body) => recorder(`${id}-${item.id}`, label, false,
    () => ({ expected_revision: item.revision, ...body() }), `/v1/evidence-requests/${item.id}/status`);
  if (item.status === "draft") return h("div", { class: "row" }, act("confirm", "Confirm request", () => ({ status: "requested" })));
  if (item.status === "requested") {
    const where = text(`where-${item.id}`, { maxlength: "200", placeholder: "Where the document is kept", "aria-label": "Where the received document is kept" });
    return h("div", { class: "row" }, where, act("receive", "Record as received", () => ({ status: "received", reference: where.value })));
  }
  if (item.status === "received") {
    const redaction = h("select", { id: `redaction-${item.id}`, "aria-label": "Redaction" }, Object.entries(REDACTION).map(([value, label]) => h("option", { value }, label)));
    return h("div", { class: "row" }, redaction, act("approve", "Approve for production", () => ({ status: "approved", redaction: redaction.value })));
  }
  return null;
}

function requestsCard(id, req, people) {
  const scope = text("request-scope", { maxlength: "200" });
  const who = h("select", { id: "request-owner" }, options(people, "Choose a person"));
  const due = date("request-due");
  const recipient = text("production-recipient", { maxlength: "120" });
  const note = text("production-note", { maxlength: "300" });
  const last = req.productions[req.productions.length - 1];
  return h("div", { class: "card", id: "requests" },
    h("h3", {}, "Document requests"),
    h("p", { class: "muted" }, req.says),
    h("p", { id: "request-summary" }, `${req.summary.requested} requested · ${req.summary.produced} produced · ${req.summary.missing} not produced`),
    table([
      { label: "Requested", cell: (i) => [i.scope, i.reference ? h("div", { class: "muted small" }, `Kept at: ${i.reference}`) : null] },
      { label: "Responsible", cell: (i) => i.assignee.name || "Nobody on the roster" },
      { label: "Due", cell: (i) => i.due },
      { label: "Status", cell: (i) => tag(...pair(REQUEST_STEP, i.status)) },
      { label: "Redaction", cell: (i) => (i.redaction ? REDACTION[i.redaction] || words(i.redaction) : "") },
      { label: "Delivery", cell: (i) => (i.delivery ? `Handed to ${i.delivery.recipient} on ${day(i.delivery.at)}` : "") },
      ...(req.can.step ? [{ label: "Next", cell: requestActions }] : []),
    ], req.items, "Nothing has been requested for this review."),
    req.productions.length ? [h("h4", {}, "Documents handed over"),
      h("p", { id: "production-summary" }, h("strong", {}, `${last.partial ? "Partial production" : "Production"} · ${last.produced.length} produced, ${last.missing.length} missing`)),
      h("ul", { class: "unknowns" }, req.productions.map((p) => h("li", {},
        `Production ${p.number} to ${p.recipient}, recorded ${when(p.at)}: ${list(p.produced.map((x) => x.scope)) || "nothing"}.`,
        p.missing.length ? ` Still missing: ${list(p.missing.map((x) => x.scope))}.` : " Nothing outstanding.",
        h("div", { class: "muted small mono" }, p.digest))))] : null,
    req.can.draft ? h("details", { class: "evidence", id: "draft-request" },
      h("summary", {}, "Draft a request"),
      field("request-scope", "What is asked for", scope), field("request-owner", "Responsible person", who), field("request-due", "Due", due),
      h("div", { class: "row" }, recorder("request-draft", "Draft request", false,
        () => ({ exam_id: id, scope: scope.value, assignee_id: who.value, due: due.value, operation_key: newKey() }), "/v1/evidence-requests/drafts"))) : null,
    req.can.produce ? h("details", { class: "evidence", id: "record-production" },
      h("summary", {}, "Record a production"),
      h("p", { class: "muted small" }, "Records what a person handed over, elsewhere. Every approved item is included. What is still outstanding is listed as missing in the same record."),
      field("production-recipient", "Handed to", recipient), field("production-note", "Note", note),
      h("div", { class: "row" }, recorder("production-record", "Record production", false,
        () => ({ recipient: recipient.value, ...(note.value ? { note: note.value } : {}) }), `/v1/exams/${id}/productions`))) : null);
}

function assignCard(id, gaps, people) {
  const open = gaps.decisions.flatMap((d) => (d.exception ? [] : d.missing.map((m) => [`${d.id}|${m}`, `${d.ref} · ${GAP[m] || cap(words(m))}`])));
  if (!open.length) return null;
  const which = choice("exception-gap", open);
  const who = h("select", { id: "exception-owner" }, options(people, "Choose a person"));
  const protection = text("exception-protection", { maxlength: "300" });
  const due = date("exception-due");
  return h("details", { class: "evidence", id: "assign-gap" },
    h("summary", {}, "Assign a gap"),
    field("exception-gap", "Which gap", which), field("exception-owner", "Assigned to", who),
    field("exception-protection", "What protects the business meanwhile", protection), field("exception-due", "Due", due),
    h("div", { class: "row" }, recorder("exception-open", "Assign", false, () => {
      const [decision, gap] = which.value.split("|");
      return { exam_id: id, decision_id: decision, gap, owner_id: who.value, interim_protection: protection.value, due: due.value };
    }, "/v1/exceptions", (made) => goTo(`/exception/${made.id}`))));
}

const viewExam = (id) => extCompliance.viewExam(reviewParts(), id);
const viewSample = (id) => extCompliance.viewSample(reviewParts(), id);
const viewException = (id) => extCompliance.viewException(reviewParts(), id);
const viewDecision = (id) => extCompliance.viewDecision(reviewParts(), id);

const HOLD_STATE = { in_force: ["In force", "medium"], released: ["Released", "plain"] };
// What each custodian's state is called. "Not yet sent" is where every hold starts: DeputyGuard tells nobody.
const BINDING = { not_sent: ["Not yet sent", "medium"], requested: ["Told, no answer yet", "medium"], acknowledged: ["Acknowledged", "medium"], confirmed: ["Confirmed from a file", "ok"], unknown: ["Not known", "high"] };
const factPair = (label, value, id) => h("div", {}, h("dt", {}, label), h("dd", id ? { id } : {}, value));
const heldNames = (hold) => [...hold.assets.map((a) => a.name || a.key), ...hold.scope.map((s) => s.name)];

async function viewMatters() {
  const page = await get("/v1/matters");
  const title = text("matter-title", { maxlength: "160" });
  return h("div", {},
    head("Legal matters", page.says, h("a", { href: link("/reports") }, "Reports")),
    page.matters.length ? page.matters.map((m) => h("div", { class: "card matter" },
      h("h3", {}, h("a", { href: link(`/matter/${m.id}`) }, m.title)),
      h("p", { class: "muted small" }, `${m.number} · opened ${when(m.opened_at)}`, m.learned_on ? ` · learned of on ${m.learned_on}` : "",
        m.reference ? ` · everyone else sees reference ${m.reference}` : "", m.incidents.length ? ` · linked to ${m.incidents.map((i) => i.number).join(", ")}` : ""),
      table([
        { label: "Held", cell: (x) => (x.assets.length || x.scope.length ? [x.assets.map((a, i) => [i ? ", " : "", h("a", { href: link(`/asset/${a.id}`) }, a.name || a.key)]),
          x.scope.length ? `${x.assets.length ? "; and " : ""}${x.scope.map((s) => `${s.kind_words.toLowerCase()}: ${s.name}`).join(", ")}` : ""] : "A system outside this view") },
        { label: "What must be kept", cell: (x) => x.items.join("; ") },
        { label: "State", cell: (x) => tag(...pair(HOLD_STATE, x.state)) },
        { label: "Custodians told", cell: (x) => `${x.told.told} of ${x.told.of}` },
        { label: "Confirmed from a file", cell: (x) => `${x.applied.confirmed} of ${x.applied.of}` },
        { label: "Placed", cell: (x) => when(x.placed_at) },
      ], m.holds, "No hold is recorded under this matter.")))
      : h("p", { class: "empty" }, "No matter is recorded in this workspace."),
    page.can_open ? h("div", { class: "card", id: "open-matter" },
      h("h3", {}, "Open a matter"),
      h("p", { class: "muted small" }, "The title is shown to counsel and to nobody else: not in a list, a count, a search, a notice or a report."),
      field("matter-title", "Title", title),
      h("div", { class: "row" }, recorder("matter-open", "Open matter", true, () => ({ title: title.value }), "/v1/matters",
        (made) => goTo(`/matter/${made.id}`)))) : null);
}

// A hold is confirmed only by what a custodian's own system reported, and that arrives as a file the custodian's
// system exported. Nothing here offers a result to pick: the file says what was reported, and when. The file's
// name is kept with the report, so a confirmation says which uploaded file it came from and who uploaded it.
const HOLD_COLUMNS = { source: ["source", "system"], result: ["result", "state", "reported"], occurred_at: ["occurred at", "occurred", "as of", "time"], reported_by: ["reported by"] };
function holdReadings(m, hold, base) {
  const input = h("input", { type: "file", id: `read-file-${hold.id}`, accept: ".csv,text/csv" });
  const collected = h("input", { type: "text", id: `read-collected-${hold.id}`, maxlength: "40", autocomplete: "off", placeholder: "2026-12-28T14:15:00Z" });
  const output = h("div", { class: "stack", id: `read-preview-${hold.id}`, role: "status", "aria-live": "polite" });
  input.addEventListener("change", async () => {
    const file = input.files[0];
    if (!file) return;
    if (file.size > FILE_LIMIT) { output.replaceChildren(h("p", { class: "error" }, "That file is larger than this build reads (5 MB). Nothing was read or sent.")); return; }
    const parsed = parseCsv(await file.text());
    const normal = (v) => String(v).toLowerCase().replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();
    const at = {};
    for (const [name, names] of Object.entries(HOLD_COLUMNS)) {
      const index = parsed.headers.findIndex((header) => names.includes(normal(header)));
      if (index >= 0) at[name] = index;
    }
    const stamp = parsed.headers.findIndex((header) => ["collected at", "collected", "report time"].includes(normal(header)));
    const missing = ["source", "result", "occurred_at"].filter((name) => !(name in at));
    if (missing.length || !parsed.rows.length) {
      output.replaceChildren(h("p", { class: "error" }, missing.length
        ? `This file has no column for ${list(missing.map(words))}. Nothing was sent.` : "This file has no rows. Nothing was sent."));
      return;
    }
    const rows = parsed.rows.slice(0, 100).map((cells) => {
      const row = { hold: hold.id };
      for (const [name, index] of Object.entries(at)) {
        const cell = (cells[index] || "").trim();
        if (cell !== "") row[name] = name === "result" ? normal(cell).replace(/ /g, "_") : cell;
      }
      return row;
    });
    if (stamp >= 0 && !collected.value) collected.value = parsed.rows.map((cells) => (cells[stamp] || "").trim()).filter(Boolean).sort().pop() || "";
    const status = h("span", { class: "muted small", role: "status" });
    const button = h("button", { type: "button", class: "primary", id: `read-import-${hold.id}` }, `Import ${count(rows.length, "report")}`);
    button.addEventListener("click", async () => {
      status.textContent = "Importing.";
      try {
        const made = await send(`${base}/reports`, { collected_at: collected.value.trim(), rows, file: file.name.slice(0, 120) });
        const refused = made.rejected.map((r) => `row ${r.row}: ${r.reason}`);
        state.matterNote = { id: m.id, text: `${count(made.counted, "report")} from ${file.name} counted.` + (refused.length ? ` Not counted: ${refused.join(" ")}` : "") };
        render();
      } catch (error) {
        status.textContent = `Not imported: ${error.message}`;
      }
    });
    output.replaceChildren(
      table([
        { label: "System", cell: (r) => r.source || "" },
        { label: "It reported", cell: (r) => (r.result ? words(r.result) : "") },
        { label: "At", cell: (r) => r.occurred_at || "" },
        { label: "Reported by", cell: (r) => r.reported_by || "the system itself" },
      ], rows.slice(0, 20)),
      parsed.rows.length > 100 ? h("p", { class: "warning small" }, `This file has ${parsed.rows.length} rows. Only the first 100 would be sent.`) : null,
      h("div", { class: "row" }, button, status));
  });
  return h("div", { class: "stack", id: `read-import-box-${hold.id}` },
    h("h4", {}, "What the custodians' systems reported"),
    h("p", { class: "muted small" }, "Choose the file a custodian's system exported: one row per system, with columns for the system, what it reported (held, not held or unreachable) and when. It is read in this browser first. Nothing is recorded until you import it, and a row counts only when it comes from the system named for that custodian. Only this confirms a hold: nothing typed does."),
    h("div", { class: "filebox" },
      field(`read-file-${hold.id}`, "Report file (CSV)", input),
      field(`read-collected-${hold.id}`, "When the file was collected", collected)),
    output);
}

// A step that is hard to take back is asked for first and confirmed second, with what it does said in between.
function risky(id, label, says, confirm) {
  const ask = h("button", { type: "button", class: "risky", id }, label);
  const [button, status] = confirm;
  button.classList.add("confirm-risk");
  const keep = h("button", { type: "button" }, "No, leave it");
  const box = h("div", { class: "confirm-box", hidden: true }, h("p", {}, says), h("div", { class: "row" }, button, keep, status));
  ask.addEventListener("click", () => { box.hidden = false; ask.hidden = true; });
  keep.addEventListener("click", () => { box.hidden = true; ask.hidden = false; });
  return h("div", {}, ask, box);
}

// What one dated entry on a custodian says: who, how and when, then who typed it. A typed entry is not verified.
const entryWords = (entry) => `${entry.who || "Somebody not named"}${entry.how ? `, ${entry.how}` : ""}, ${when(entry.stated_at || entry.recorded.at)}`;

// Each custodian, in three steps: told, said yes, and confirmed from a file their own system exported. A hold
// starts with nobody told, because DeputyGuard sends nothing.
function custodyStrip(hold) {
  return h("div", { class: "custody", id: `custody-${hold.id}` }, hold.bindings.map((b) => {
    const steps = [["Told", Boolean(b.told), b.told ? entryWords(b.told) : "Not yet sent", "Not yet sent"],
      ["Acknowledged", Boolean(b.acknowledged), b.acknowledged ? entryWords(b.acknowledged) : "no word yet", "Not yet"],
      ["Confirmed from a file", Boolean(b.confirmed), b.confirmed ? `${b.confirmed.file || "a report with no file name"}, ${when(b.confirmed.occurred_at)}` : b.last_reading ? `last report: ${words(b.last_reading)}` : "no report from its system", "Not yet"]];
    const first = steps.findIndex(([, done]) => !done);
    return h("div", { class: "custody-row" },
      h("div", { class: "custody-who" }, h("strong", {}, b.source), h("span", { class: "muted small" }, b.custodian)),
      h("ol", { class: "rail three" }, steps.map(([name, done, says, notYet], i) => h("li", { class: `stage ${done ? "done" : i === first ? "open" : "none"}` },
        h("span", { class: "stage-dot", "aria-hidden": "true" }), h("span", { class: "stage-name" }, name),
        h("span", { class: "stage-word" }, done ? "Done" : notYet), h("span", { class: "stage-says" }, says)))));
  }));
}

// The notice for one custodian, to copy and send, and the record of what happened after: told, answered, told
// of the release. Each is a person's word with who, how and when. DeputyGuard sends none of it.
function custodianNotice(m, hold, b, index) {
  const base = `/v1/matters/${m.id}`;
  const name = `${hold.id}-${index}`;
  const released = hold.state === "released";
  const notice = released ? b.release_notice : b.notice;
  const steps = released ? (b.release_told ? [] : [["release_told", "I told them it is released"]])
    : [b.told ? null : ["told", "I told them of the hold"], b.told && !b.acknowledged ? ["acknowledged", "They answered that it is preserved"] : null].filter(Boolean);
  const kind = choice(`step-kind-${name}`, steps);
  const by = text(`step-by-${name}`, { maxlength: "80" });
  const how = h("select", { id: `step-how-${name}` }, m.methods.map((x) => h("option", { value: x.key }, cap(x.words))));
  const at = h("input", { type: "datetime-local", id: `step-at-${name}` });
  const note = text(`step-note-${name}`, { maxlength: "300" });
  const instant = () => { const moment = at.value ? new Date(at.value) : null; return moment && !Number.isNaN(moment.getTime()) ? moment.toISOString().replace(/\.\d{3}Z$/, "Z") : null; };
  return h("div", { class: "custodian-notice", id: `notice-${name}` },
    h("h4", {}, `${b.custodian} · ${b.source}`, b.contact ? h("span", { class: "muted small" }, ` · reach them at ${b.contact}`) : null),
    notice ? [h("pre", { class: "outbox-text", id: `notice-text-${name}`, tabindex: "0" }, notice.text),
      h("div", { class: "row" }, copyButton(`notice-copy-${name}`, released ? "Copy release notice" : "Copy notice", notice.text))] : null,
    m.can.record && steps.length ? h("div", { class: "row notice-record" },
      field(`step-kind-${name}`, "What happened", kind), field(`step-by-${name}`, "Who (left empty: you, or the custodian)", by),
      field(`step-how-${name}`, "How", how), field(`step-at-${name}`, "When, if not now", at), field(`step-note-${name}`, "Note (optional)", note),
      recorder(`step-record-${name}`, "Record this", false, () => {
        const body = { hold_id: hold.id, source: b.source, step: kind.value, method: how.value };
        if (by.value.trim()) body.by = by.value.trim();
        if (instant()) body.at = instant();
        if (note.value.trim()) body.note = note.value.trim();
        return body;
      }, `${base}/custodian-steps`)) : null);
}

function holdCard(m, hold) {
  const base = `/v1/matters/${m.id}`;
  const reason = text(`release-reason-${hold.id}`, { maxlength: "300" });
  const live = hold.state === "in_force" && m.can.record && hold.bindings.length;
  const names = heldNames(hold);
  const entries = (b) => [["Told", b.told], ["Acknowledged", b.acknowledged], ["Told of the release", b.release_told]].filter(([, e]) => e);
  return h("div", { class: "card hold", id: `hold-${hold.id}` },
    h("h3", {}, hold.assets.length ? hold.assets.map((a, i) => [i ? ", " : "", h("a", { href: link(`/asset/${a.id}`) }, a.name || a.key)]) : names.length ? "Outside this workspace's inventory" : "A system outside this view",
      hold.outside_view ? ` and ${count(hold.outside_view, "system")} outside this view` : "",
      " ", h("span", { class: `tag ${pair(HOLD_STATE, hold.state)[1]} hold-state` }, pair(HOLD_STATE, hold.state)[0])),
    h("p", {}, hold.says),
    hold.scope.length ? h("p", { class: "hold-scope" }, h("strong", {}, "Also covers: "), hold.scope.map((s) => `${s.kind_words}: ${s.name}`).join("; "), ". DeputyGuard holds no record of these and restricts nothing about them: this is what the custodians were asked to keep.") : null,
    h("dl", { class: "facts hold-facts" },
      factPair("To be kept", hold.items.join("; ")),
      hold.covers_from || hold.covers_to ? factPair("Period covered", `${hold.covers_from || "the start"} to ${hold.covers_to || "today and onward"}`) : null,
      hold.instruction ? factPair("Written instruction", hold.instruction) : null,
      hold.basis ? factPair("Basis", hold.basis) : null),
    h("p", { class: "muted small" }, recordedLine(hold.placed, "Placed"), hold.released ? [" ", recordedLine(hold.released, "Released"), ` Reason: ${hold.release_reason}`] : null),
    h("div", { class: "verdict plain others-see" }, h("strong", {}, hold.state === "in_force" ? "What everyone else sees: " : "What everyone else sees now: "),
      hold.state === "in_force" ? hold.others_see : "nothing from this hold. It no longer restricts disposal. Another hold on the same system still would.",
      hold.assets.length ? [" Reference", hold.assets.length > 1 ? "s" : "", ": ", h("span", { class: "mono" }, hold.assets.map((a) => a.reference).join(", ")), "."] : null),
    hold.bindings.length ? custodyStrip(hold) : null,
    table([
      { label: "System", cell: (b) => b.source },
      { label: "Custodian", cell: (b) => [b.custodian, b.contact ? h("div", { class: "muted small" }, b.contact) : null] },
      { label: "State", cell: (b) => [h("span", { class: `tag ${pair(BINDING, b.state)[1]} binding-state` }, pair(BINDING, b.state)[0]), b.escalated ? [" ", tag("Escalate", "high")] : null] },
      { label: "What that means", cell: (b) => b.says },
      { label: "Who, how and when", cell: (b) => h("ul", { class: "plain-list small binding-record" },
        entries(b).length ? entries(b).map(([label, e]) => h("li", {}, `${label}: ${entryWords(e)}. ${e.says}`, e.note ? ` Note: ${e.note}` : ""))
          : h("li", { class: "muted" }, "Nothing recorded: not yet sent"),
        b.confirmed ? h("li", {}, b.confirmed.says, ` Its system reported held at ${when(b.confirmed.occurred_at)}.`)
          : h("li", { class: "muted" }, b.last_reading ? `Last report from its system: ${words(b.last_reading)}` : "No report from its system")) },
    ], hold.bindings, "No custodian is named, so nothing can be confirmed."),
    hold.bindings.length ? h("details", { class: "evidence hold-notices", open: hold.bindings.some((b) => (hold.state === "in_force" ? !b.told : !b.release_told)) },
      h("summary", {}, hold.state === "in_force" ? "Notices to copy and send, and what you record afterwards" : "Release notices to copy and send"),
      h("p", { class: "muted small" }, "DeputyGuard sends nothing and tells nobody. Copy each notice, send it yourself, then record that you did: who, how and when. What you record is shown as entered by you, not verified. The matter's title is never in a notice."),
      hold.bindings.map((b, index) => custodianNotice(m, hold, b, index))) : null,
    live ? h("details", { class: "evidence" },
      h("summary", {}, "Import what the custodians' systems reported"),
      holdReadings(m, hold, base)) : null,
    hold.state === "in_force" && m.can.release ? h("details", { class: "evidence" },
      h("summary", {}, "Release this hold"),
      h("p", { class: "muted small" }, "A release disposes of nothing and approves nothing. A system under another hold stays restricted. After it you get a release notice for each custodian to copy and send."),
      field(`release-reason-${hold.id}`, "Reason, for counsel's record", reason),
      risky(`release-ask-${hold.id}`, "Release this hold", "From then on this hold no longer stops disposal of what it covers in this workspace. It cannot be put back: a new hold would have to be placed.",
        recorder(`release-${hold.id}`, "Yes, release the hold", false,
          () => ({ hold_id: hold.id, expected_revision: m.revision, reason: reason.value }), `${base}/release`))) : null);
}

async function viewMatter(id) {
  const m = await get(`/v1/matters/${id}`);
  const assets = m.systems.map((a) => [a.id, `${a.name} (${a.key})${a.purpose ? ` · ${a.purpose}` : ""}`]);
  const asset = choice("hold-asset", [["", "No system of this workspace"], ...assets]);
  if (assets.length) asset.value = assets[0][0];
  const more = h("select", { id: "hold-assets-more", multiple: true, size: String(Math.min(6, Math.max(2, assets.length))) }, assets.map(([value, label]) => h("option", { value }, label)));
  const items = text("hold-items", { maxlength: "300" });
  const rows = [1, 2, 3].map((n) => [text(`hold-source-${n}`, { maxlength: "80" }), text(`hold-custodian-${n}`, { maxlength: "80" }), text(`hold-contact-${n}`, { maxlength: "120" })]);
  const scope = [1, 2, 3].map((n) => [choice(`hold-scope-kind-${n}`, m.scope_kinds.map((k) => [k.key, k.words])), text(`hold-scope-name-${n}`, { maxlength: "120" })]);
  const from = date("hold-from");
  const to = date("hold-to");
  const instruction = text("hold-instruction", { maxlength: "400" });
  const basis = text("hold-basis", { maxlength: "160" });
  const learned = date("matter-learned");
  if (m.learned_on) learned.value = m.learned_on;
  const description = h("textarea", { id: "matter-description", maxlength: "600", rows: "3" }, m.description || "");
  const note = state.matterNote && state.matterNote.id === m.id ? state.matterNote.text : null;
  state.matterNote = null;
  const incidents = m.can.link ? await get("/v1/incidents").then((page) => page.incidents.filter((i) => !m.incidents.some((x) => x.id === i.id))).catch(() => []) : [];
  const incident = choice("matter-incident", incidents.map((i) => [i.id, `${i.number} · ${i.title}`]));
  const ask = `Counsel asks that an incident be opened so that what happened is recorded with its times and any deadlines can be worked out. Please open one under Obligations, Deadlines and tell counsel its number (${m.number} is counsel's own reference and is not for the incident record).`;
  const asked = await kit.slot("outbox", { id: `matter-incident:${m.id}`, to: "Compliance officer or security lead", about: "Please open an incident", text: ask, restricted: "matters.read" });
  return h("div", {},
    head(m.title, `${m.number}. Counsel's eyes only. DeputyGuard preserves nothing itself and cannot stop deletion in another system: a hold stops disposal in this workspace and records what each custodian's system reported.`,
      [h("a", { href: link("/reports") }, "Reports"), " / ", h("a", { href: link("/matters") }, "Legal matters")]),
    note ? h("p", { class: "verdict plain", id: "matter-note", role: "status" }, note) : null,
    h("div", { class: "card", id: "matter-details" },
      h("h3", {}, "About this matter"),
      h("dl", { class: "facts" },
        factPair("Learned of on", m.learned_on || "Not recorded", "matter-learned-on"),
        factPair("Description", m.description || "Not recorded", "matter-described"),
        factPair("Opened", recordedLine(m.opened, "Opened")),
        factPair("Linked incidents", m.incidents.length ? m.incidents.map((i, n) => [n ? ", " : "", h("a", { href: link(`/incident/${i.id}`) }, i.number)]) : "None. An incident shows nothing of this matter to anybody else.", "matter-incidents")),
      m.can.detail ? h("details", { class: "evidence" },
        h("summary", {}, "Record when you learned of it, and a description"),
        h("p", { class: "muted small" }, "Both are shown to counsel and to nobody else. A description is one or two sentences for your own record, not the file."),
        field("matter-learned", "The day counsel learned of the matter", learned), field("matter-description", "Description", description),
        h("div", { class: "row" }, recorder("matter-detail-save", "Save", false, () => {
          const body = {};
          if (learned.value) body.learned_on = learned.value;
          if (description.value.trim()) body.description = description.value.trim();
          return body;
        }, `/v1/matters/${id}/details`))) : null,
      m.can.link && incidents.length ? h("details", { class: "evidence" },
        h("summary", {}, "Link an incident that is already recorded"),
        field("matter-incident", "Incident", incident),
        h("div", { class: "row" }, recorder("matter-link", "Link this incident", false, () => ({ incident_id: incident.value }), `/v1/matters/${id}/links`))) : null,
      asked ? h("details", { class: "evidence", id: "matter-ask-incident" },
        h("summary", {}, "Ask for an incident to be opened"),
        h("p", { class: "muted small" }, "Counsel does not open incidents: a compliance officer or the security lead does. This is a message for you to send them. It says nothing of the matter's title."),
        asked) : null),
    m.holds.length ? m.holds.map((hold) => holdCard(m, hold)) : h("p", { class: "empty" }, "No hold is placed under this matter yet."),
    m.can.place_hold ? h("div", { class: "card", id: "place-hold" },
      h("h3", {}, "Place a hold"),
      h("p", { class: "muted small" }, "From then on nothing of the systems named here is handed off for disposal in this workspace, on any plan, a retry included. Stopping a system and removing its access are not affected. Every custodian starts at \"Not yet sent\": you copy the notice, send it and record that you did."),
      h("fieldset", { class: "hold-part" }, h("legend", {}, "What it covers"),
        field("hold-asset", "System of this workspace", asset),
        assets.length > 1 ? field("hold-assets-more", "More systems (hold Ctrl or Command to choose several)", more) : null,
        h("p", { class: "muted small" }, "Things outside this workspace's inventory: a person, a mailbox, a vendor's logs. DeputyGuard records that they were named and restricts nothing about them."),
        scope.map(([kind, name], n) => h("div", { class: "row" }, field(`hold-scope-kind-${n + 1}`, `Kind ${n + 1}`, kind), field(`hold-scope-name-${n + 1}`, `Name ${n + 1}`, name))),
        field("hold-items", "What must be kept, separated by commas", items),
        h("div", { class: "row" }, field("hold-from", "Period covered: from", from), field("hold-to", "to", to))),
      h("fieldset", { class: "hold-part" }, h("legend", {}, "Custodians: who holds it"),
        h("p", { class: "muted small" }, "One row for each place it is kept. \"System\" is where it is kept (a system, a mailbox, a shared folder); the custodian is who looks after that place. The system chosen above is not carried down here."),
        rows.map(([source, custodian, contact], n) => h("div", { class: "row" },
          field(`hold-source-${n + 1}`, `System ${n + 1}`, source), field(`hold-custodian-${n + 1}`, `Custodian ${n + 1}`, custodian),
          field(`hold-contact-${n + 1}`, `Where you reach them ${n + 1} (optional)`, contact)))),
      h("fieldset", { class: "hold-part" }, h("legend", {}, "What they are told"),
        field("hold-instruction", "Written instruction, in a line (optional)", instruction),
        field("hold-basis", "Basis, for counsel's record (optional)", basis)),
      h("div", { class: "row" }, recorder("hold-place", "Place hold", true, () => {
        const chosen = [asset.value, ...Array.from(more.selectedOptions).map((o) => o.value)].filter(Boolean);
        // A custodian typed with no place named is never dropped quietly: a hold placed without them would look complete.
        rows.forEach(([source, custodian, contact], n) => {
          if (!source.value.trim() && (custodian.value.trim() || contact.value.trim())) {
            throw new Error(`Custodian ${n + 1} has no place named. Say where they keep it (a system, a mailbox, a shared folder) in "System ${n + 1}", or clear that row.`);
          }
        });
        const body = {
          asset_ids: [...new Set(chosen)], items: pieces(items.value),
          scope: scope.filter(([, name]) => name.value.trim()).map(([kind, name]) => ({ kind: kind.value, name: name.value.trim() })),
          custodians: rows.filter(([source]) => source.value.trim()).map(([source, custodian, contact]) => (contact.value.trim()
            ? { source: source.value, custodian: custodian.value, contact: contact.value.trim() } : { source: source.value, custodian: custodian.value })),
        };
        if (from.value) body.covers_from = from.value;
        if (to.value) body.covers_to = to.value;
        if (instruction.value.trim()) body.instruction = instruction.value.trim();
        if (basis.value.trim()) body.basis = basis.value.trim();
        return body;
      }, `/v1/matters/${id}/scoped-holds`))) : null,
    h("div", { class: "card", id: "matter-chronology" },
      h("h3", {}, "What happened, in order"),
      h("p", { class: "muted small" }, "Every step recorded on this matter, with who stored it. A time a person gave is where the step sits; the time this computer stored it is shown beside it when the two differ."),
      chronology(m.chronology.map((row) => ({ ...row, href: row.href ? link(row.href) : null })), { now: m.as_of, label: "This matter, in order" })));
}

// --- notifications: simulated routes and what they took ------------------------------------------------

const DELIVERY = { queued: ["Waiting", "plain"], accepted: ["Delivered to a route (simulated)", "ok"], failed: ["Not delivered", "high"], acknowledged: ["Marked as seen", "ok"], held: ["Held for quiet hours", "plain"], digest: ["Kept for the digest", "plain"] };
const AUDIENCE = { technician: "IT", security: "Security", compliance: "Compliance", legal: "Legal", reviewer: "Reviewer", auditor: "Audit" };
const attempt = (a) => `${cap(a.service)} · ${a.state}${a.reason ? `: ${words(a.reason)}` : ""}`;
const ROUTE_TONE = { "Tested and accepted": "ok", "Last delivery failed": "high", "Last test failed": "high" };
const routeTag = (route, id) => h("span", { class: `tag ${ROUTE_TONE[route.mark] || "medium"} route-mark`, ...(id ? { id } : {}) }, route.mark);
const outcome = (label, entry) => `${label} ${when(entry.at)}: ${entry.state}${entry.reason ? ` (${words(entry.reason)})` : ""}.`;

// A destination in words: the workspace it belongs to, then the team and channel as a person typed them, with the
// identifiers a provider issued beneath. A name is never looked up, so it is shown as entered and not verified.
function routeWords(route) {
  return [h("div", { class: "route-named" }, h("strong", {}, route.client), ` · ${cap(route.service)} · `,
    route.team_name ? `${route.team_name} · ${route.channel_name}` : "team and channel not named"),
  h("div", { class: "mono small route-ids" }, `${route.workspace_ref} · ${route.conversation_ref}`)];
}

function routeFlags(route) {
  return [
    route.failing ? h("p", { class: "verdict high route-failing" }, h("strong", {}, "Last delivery failed. "), route.says) : h("p", { class: "muted small" }, route.says),
    h("p", { class: "muted small" }, route.last_test ? outcome("Last test", route.last_test) : "No test has been sent.", " ",
      route.last_delivery ? outcome("Last notice handed to it", route.last_delivery) : "No notice has been handed to it yet."),
    route.clash ? h("p", { class: "verdict high route-clash" }, h("strong", {}, "Used by two workspaces. "), route.clash.says) : null,
    h("p", { class: "muted small route-names" }, route.name_says)];
}

function routeNames(name, route) {
  const team = text(`${name}-team`, { maxlength: "80", value: route.team_name });
  const channel = text(`${name}-channel`, { maxlength: "80", value: route.channel_name });
  return h("details", { class: "evidence" },
    h("summary", {}, "Name its team and channel"),
    h("p", { class: "muted small" }, "Type what your team calls them. They are shown as entered by you, not verified: DeputyGuard looks nothing up at a provider."),
    h("div", { class: "row" }, field(`${name}-team`, "Team, as you call it", team), field(`${name}-channel`, "Channel or mailbox, as you call it", channel),
      recorder(`${name}-name`, "Save names", false, () => ({ route: name, team_name: team.value.trim(), channel_name: channel.value.trim() }), "/v1/notifications/route-names")));
}

function routeCard(name, label, route, can) {
  const service = h("select", { id: `${name}-service` }, [["", "None"], ["slack", "Slack"], ["teams", "Teams"], ["email", "Email"]]
    .map(([value, text_]) => h("option", { value, selected: route && route.service === value }, text_)));
  const space = text(`${name}-workspace`, { maxlength: "80", value: route ? route.workspace_ref : null });
  const conversation = text(`${name}-conversation`, { maxlength: "120", value: route ? route.conversation_ref : null });
  return { inputs: { service, space, conversation }, node: h("div", { class: "route", id: `route-${name}` },
    h("h4", {}, label, " ", route ? routeTag(route, `${name}-verified`) : tag("Not set", "plain")),
    route ? [routeWords(route), routeFlags(route)] : null,
    can ? [field(`${name}-service`, "Service", service), field(`${name}-workspace`, "Workspace or tenant identifier", space),
      field(`${name}-conversation`, "Conversation identifier", conversation)] : null,
    can && route ? h("div", { class: "row" }, recorder(`${name}-test`, `Test the ${label.toLowerCase()}`, false, () => ({ route: name }), "/v1/notifications/routes/test")) : null,
    can && route ? routeNames(name, route) : null) };
}

// Who a notice is for, which route is tried, and where it always ends up. The table beneath says the same.
function routePicture(routes) {
  const tone = (route) => (route.mark === "Tested and accepted" ? "ok" : route.mark === "Not tested" ? "unknown" : "danger");
  const own = routes.audience_routes.filter((a) => a.route);
  const tried = [...own.map((a) => ({ id: `r-${a.audience}`, label: `${a.words}'s own`, sub: a.route.mark, tone: tone(a.route) })),
    ...(routes.primary ? [{ id: "r-primary", label: "Primary route", sub: routes.primary.mark, tone: tone(routes.primary) }] : []),
    ...(routes.fallback ? [{ id: "r-fallback", label: "Backup route", sub: routes.fallback.mark, tone: tone(routes.fallback) }] : [])];
  const first = routes.primary ? "r-primary" : routes.fallback ? "r-fallback" : null;
  const edges = [];
  for (const a of routes.audience_routes) {
    edges.push({ from: `a-${a.audience}`, to: "today" });
    if (a.audience === "legal") continue;
    if (a.route) edges.push({ from: `a-${a.audience}`, to: `r-${a.audience}` }, ...(first ? [{ from: `r-${a.audience}`, to: first, inferred: true, label: "if it fails" }] : []));
    else if (first) edges.push({ from: `a-${a.audience}`, to: first });
  }
  if (routes.primary && routes.fallback) edges.push({ from: "r-primary", to: "r-fallback", inferred: true, label: "if it fails" });
  return flow({ wide: true, label: `Which route a notice of ${routes.workspace.label} is tried on, by the role it is for. The table shows the same.`, edges, columns: [
    { title: "A notice for", nodes: routes.audience_routes.map((a) => ({ id: `a-${a.audience}`, label: a.words,
      sub: a.audience === "legal" ? "never handed to a route" : a.holders ? `${a.holders} here now` : "nobody holds it now", tone: a.holders ? null : "unknown" })) },
    ...(tried.length ? [{ title: "Is tried on (simulated)", nodes: tried }] : []),
    { title: "And is always kept", nodes: [{ id: "today", label: "Workbench, in DeputyGuard", sub: "whatever a route does" }] }] });
}

async function viewNotifications() {
  const quiet = (promise) => promise.catch(() => null);
  const [routes, sent, prefs, messages] = await Promise.all([get("/v1/notifications/routes"), get("/v1/notifications/deliveries"),
    quiet(get("/v1/settings")), quiet(get("/v1/outbox"))]);
  const all = routes.can_change ? await quiet(get("/v1/notifications/routes/all")) : null;
  const primary = routeCard("primary", "Primary route", routes.primary, routes.can_change);
  const fallback = routeCard("fallback", "Backup route", routes.fallback, routes.can_change);
  const body = () => {
    const out = { expected_revision: routes.revision };
    for (const [name, card] of [["primary", primary], ["fallback", fallback]]) {
      if (!card.inputs.service.value) continue;
      out[`${name}_service`] = card.inputs.service.value;
      out[`${name}_workspace_ref`] = card.inputs.space.value.trim();
      out[`${name}_conversation_ref`] = card.inputs.conversation.value.trim();
    }
    return out;
  };
  // A route of one role's own, tried before the workspace's two.
  const role = choice("audience-role", routes.audience_routes.filter((a) => a.audience !== "legal").map((a) => [a.audience, a.words]));
  const roleService = choice("audience-service", [["", "None: remove this role's own route"], ["slack", "Slack"], ["teams", "Teams"], ["email", "Email"]]);
  const roleSpace = text("audience-workspace", { maxlength: "80" });
  const roleConversation = text("audience-conversation", { maxlength: "120" });
  const listed = [["Primary", routes.primary], ["Backup", routes.fallback], ...routes.audience_routes.map((a) => [`${a.words}'s own`, a.route])].filter(([, route]) => route);
  // The workspace's own choices about notices. They are settings, kept with who chose them.
  const set = routes.settings;
  const everyday = choice("notice-everyday", [["each", "Hand each one to the routes as it arises"], ["daily", "Keep them for a daily digest"], ["weekly", "Keep them for a weekly digest"]]);
  everyday.value = set.notice_everyday;
  const hours = text("notice-quiet", { maxlength: "11", placeholder: "22:00-07:00", value: set.notice_quiet_hours || "" });
  const retest = h("input", { type: "number", id: "notice-retest", min: "0", max: "365", value: String(set.notice_retest_days) });
  const backup = choice("notice-backup", [["technician", "IT"], ["security", "Security"], ["compliance", "Compliance"]]);
  backup.value = set.notice_backup_role;
  return h("div", {},
    head("Settings · Notifications", routes.says, h("a", { href: link("/sources") }, "Settings")),
    h("div", { class: "card", id: "routes" },
      h("h3", {}, "Routes"),
      h("p", { class: "verdict plain", id: "routes-belong" }, routes.belongs_to),
      h("p", { class: "muted" }, "A destination is an identifier a provider issued, never a display name: a channel can be renamed or reused. Everything that needs someone is also kept on the Workbench, on every plan, whatever happens to a route."),
      h("p", { class: "muted small" }, routes.lookup_says),
      routes.plan_note ? h("p", { class: "muted", id: "routes-plan" }, routes.plan_note) : null,
      primary.node, fallback.node,
      routes.can_change ? h("div", { class: "row" }, recorder("routes-save", "Save routes", true, body, "/v1/notifications/routes")) : null),
    h("div", { class: "card", id: "audience-routes" },
      h("h3", {}, "A route of one role's own"),
      h("p", { class: "muted" }, "Tried first for a notice meant for that role, before the workspace's two routes. A task for counsel is never handed to a route: it is kept in DeputyGuard only."),
      table([
        { label: "Role", cell: (a) => [a.words, h("div", { class: "muted small" }, a.holders_says)] },
        { label: "Its own route", cell: (a) => (a.route ? routeWords(a.route) : a.audience === "legal" ? "Never handed to a route. A task for counsel is kept in DeputyGuard only." : "None. The workspace's routes are used.") },
        { label: "State", cell: (a) => (a.route ? [routeTag(a.route, `for_${a.audience}-verified`), a.route.clash ? [" ", tag("Used by two workspaces", "high")] : null, h("div", { class: "muted small" }, a.route.says)] : "") },
        ...(routes.can_change ? [{ label: "Test", cell: (a) => (a.route ? recorder(`for_${a.audience}-test`, "Send a test", false, () => ({ audience: a.audience }), "/v1/notifications/audience-routes/test") : "") }] : []),
      ], routes.audience_routes),
      routes.can_change ? h("details", { class: "evidence", id: "audience-form" },
        h("summary", {}, "Set or remove a role's own route"),
        h("div", { class: "row" }, field("audience-role", "Role", role), field("audience-service", "Service", roleService),
          field("audience-workspace", "Workspace or tenant identifier", roleSpace), field("audience-conversation", "Conversation identifier", roleConversation)),
        h("div", { class: "row" }, recorder("audience-save", "Save this role's route", false, () => (roleService.value
          ? { audience: role.value, service: roleService.value, workspace_ref: roleSpace.value.trim(), conversation_ref: roleConversation.value.trim() }
          : { audience: role.value }), "/v1/notifications/audience-routes"))) : null),
    h("div", { class: "card", id: "route-picture" },
      h("h3", {}, "Which route a notice is tried on"),
      h("div", { class: "diagram" }, h("div", { class: "graph-scroll" }, routePicture(routes))),
      table([
        { label: "Route", cell: ([label]) => label },
        { label: "Belongs to", cell: ([, route]) => route.client },
        { label: "Destination", cell: ([, route]) => [`${cap(route.service)} · ${route.team_name ? `${route.team_name} · ${route.channel_name}` : "team and channel not named"}`, h("div", { class: "mono small" }, `${route.workspace_ref} · ${route.conversation_ref}`)] },
        { label: "State", cell: ([, route]) => [h("span", { class: `tag ${ROUTE_TONE[route.mark] || "medium"}` }, route.mark), route.clash ? [" ", tag("Used by two workspaces", "high")] : null] },
        { label: "Last notice handed to it", cell: ([, route]) => (route.last_delivery ? `${cap(route.last_delivery.state)}, ${when(route.last_delivery.at)}` : "None yet") },
      ], listed, "No route is set. Every notice is kept on the Workbench, in DeputyGuard.")),
    all && all.workspaces.length > 1 || (all && (all.clashes || all.elsewhere)) ? h("div", { class: "card", id: "all-routes" },
      h("h3", {}, "Every route of the workspaces you administer"),
      h("p", { class: all.clashes || all.elsewhere ? "verdict high" : "muted", id: "all-routes-says" }, all.says),
      all.workspaces.map((space) => [h("h4", {}, space.label, space.here ? [" ", tag("This workspace", "plain")] : null),
        table([
          { label: "Route", cell: (r) => r.words },
          { label: "Destination", cell: (r) => routeWords(r.route) },
          { label: "State", cell: (r) => [h("span", { class: `tag ${ROUTE_TONE[r.route.mark] || "medium"}` }, r.route.mark), r.route.clash ? h("div", { class: "small" }, r.route.clash.says) : null] },
        ], space.routes, "No route is set in this workspace.")])) : null,
    h("div", { class: "card", id: "notice-settings" },
      h("h3", {}, "When a notice is held, and who is next"),
      h("ul", { class: "plain-list", id: "notice-settings-says" }, set.says.map((line) => h("li", {}, line))),
      set.quiet_now ? h("p", { class: "verdict plain" }, "Quiet hours are running now. A notice that is not urgent is being held.") : null,
      prefs && prefs.can_change ? h("details", { class: "evidence", id: "notice-settings-form" },
        h("summary", {}, "Change these"),
        h("div", { class: "row" }, field("notice-everyday", "Everyday notices, such as an overdue review", everyday),
          field("notice-quiet", "Quiet hours, as HH:MM-HH:MM in the workspace's time zone (empty for none)", hours)),
        h("div", { class: "row" }, field("notice-retest", "Ask for a route to be tested again after this many days (0 never asks)", retest),
          field("notice-backup", "Who takes an urgent alert nobody marked as seen", backup)),
        h("div", { class: "row" }, recorder("notice-settings-save", "Save these settings", false, () => ({
          notice_everyday: everyday.value, notice_quiet_hours: hours.value.trim(), notice_retest_days: Number(retest.value || 0), notice_backup_role: backup.value }), "/v1/settings"))) : null),
    h("div", { class: "card", id: "deliveries" },
      h("h3", {}, "What was raised, and what happened to it"),
      h("p", { class: "muted" }, sent.says),
      table([
        { label: "Notice", cell: (n) => [n.text, h("div", { class: "muted small" }, `${n.kind_words || NOTICE[n.event] || cap(words(n.event))} · raised ${when(n.created_at)}${n.stage ? ` · escalation ${n.stage}` : ""}`)] },
        { label: "For", cell: (n) => [n.audience_words || AUDIENCE[n.audience] || cap(n.audience), n.nobody_holds ? h("div", { class: "small" }, tag("Nobody holds this role now", "high")) : null] },
        { label: "What happened", cell: (n) => [tag(...pair(DELIVERY, n.state)), n.resolved ? [" ", tag("No longer applies", "plain")] : null, h("div", { class: "small notice-state" }, n.state_words)] },
        { label: "Attempts (simulated)", cell: (n) => (n.attempts.length ? h("ul", { class: "attempts" }, n.attempts.map((a) => h("li", { class: "attempt" }, attempt(a))))
          : h("span", { class: "muted small" }, "None")) },
        { label: "Seen", cell: (n) => (n.acknowledged_by ? `Seen by ${n.acknowledged_by}, ${when(n.acknowledged_at)}` : "Not yet marked as seen") },
      ], sent.notices, "Nothing has been raised for this sign-in's role."),
      routes.can_change ? h("div", { class: "row" }, recorder("dispatch", "Deliver what is due", false, () => ({}), "/v1/notifications/dispatch")) : null),
    messages && messages.messages.length ? h("div", { class: "card", id: "messages-by-hand" },
      h("h3", {}, "Messages people sent by hand"),
      h("p", { class: "muted" }, messages.says),
      table([
        { label: "About", cell: (m) => [m.about || "Not said", h("div", { class: "muted small" }, `To: ${m.to || "nobody named"}`)] },
        { label: "State", cell: (m) => [tag(m.state === "not_recorded" ? "Not sent" : cap(m.state), m.state === "done" ? "ok" : "plain"), h("div", { class: "small" }, m.state_words)] },
        { label: "Steps recorded", cell: (m) => h("ul", { class: "plain-list small" }, m.steps.map((step) => h("li", {}, step.says))) },
      ], messages.messages)) : null);
}

function planned(items) {
  return h("ul", { class: "unknowns" }, items.map(([name, text]) => h("li", {}, h("strong", {}, `${name}: `), text)));
}

// --- clocks and reports (DG-03C) ---------------------------------------------------------------------------

const PACK_STATE = { available: ["Not switched on", "plain"], active: ["Active", "ok"] };
const AUTHORITY = { rule: ["Rule", "plain"], conditional_rule: ["Rule, on a condition", "plain"], guidance: ["Guidance", "medium"], policy: ["Internal policy", "medium"] };
const APPLIES = { applies: "Applies", does_not_apply: "Does not apply", unknown: "Not known" };
const APPLY_STATE = {
  not_assessed: ["Not assessed", "plain"], decided: ["Decided, not reviewed", "medium"], reviewed: ["Reviewed", "ok"],
  with_counsel: ["With counsel", "medium"], disputed: ["Disputed", "high"],
};
const CLOCK = {
  waiting: ["Not started", "plain"], not_opened: ["Not opened", "plain"], running: ["Running", "medium"],
  precautionary: ["Running as a precaution", "high"], overdue: ["Overdue", "high"], met: ["Done on time", "ok"],
  late: ["Done late", "high"], no_notice: ["No notice required", "plain"],
};
const SECTION_STATE = { supported: ["On record", "ok"], partial: ["Partly on record", "medium"], unsupported: ["Not on record", "high"] };
const REPORT_KIND = { ai_governance_appendix: "AI governance evidence appendix", deadline_record: "Decision and deadline record" };
const there = (local, zone) => (local ? `${local.slice(0, 10)} ${local.slice(11, 16)} (${zone})` : "");
const named = (who) => (who && who.name ? who.name : "Nobody named");

// What a sign-in may read of the regulated record beyond examinations: requirements, clocks and previews.
async function regulatoryCard() {
  const quiet = (promise) => promise.catch((error) => { if (error.status !== 403) throw error; return null; });
  const [duties, clocks] = await Promise.all([quiet(get("/v1/obligations")), quiet(get("/v1/deadlines"))]);
  if (!duties && !clocks) return null;
  const open = clocks ? clocks.clocks.filter((c) => ["running", "precautionary", "overdue"].includes(c.status)) : [];
  const active = duties ? duties.packs.filter((p) => p.state === "active") : [];
  return h("div", { class: "card", id: "regulatory" },
    h("h3", {}, "Obligations, deadlines and report previews"),
    h("p", { class: "muted" }, "Requirements of a rule set a named approver switched on, the clocks that run from facts a person recorded, and previews for a named person to review. The rules are synthetic examples. Nothing here is a legal conclusion and nothing is filed or sent."),
    h("dl", { class: "facts" },
      duties ? h("div", {}, h("dt", {}, "Example rule sets active"), h("dd", { class: "num" }, active.length)) : null,
      clocks ? h("div", {}, h("dt", {}, "Clocks running"), h("dd", { class: "num", id: "clocks-open" }, open.length)) : null,
      clocks && open.length ? h("div", {}, h("dt", {}, "Next legal due time"), h("dd", {}, there(open[0].legal_due_local, open[0].zone))) : null),
    h("p", {},
      duties ? [h("a", { class: "next quiet", id: "obligations-link", href: link("/obligations") }, "Obligations and scope"), " "] : null,
      clocks ? [h("a", { class: "next quiet", id: "deadlines-link", href: link("/deadlines") }, "Deadlines and incidents"), " "] : null,
      duties ? h("a", { class: "next quiet", id: "previews-link", href: link("/previews") }, "Report previews") : null));
}

async function viewObligations() {
  const [page, owners] = await Promise.all([get("/v1/obligations"), get("/v1/owners")]);
  const people = roster(owners);
  const me = state.principal;
  const prof = page.profile;
  const entity = choice("profile-entity", [["insurer", "Insurer"], ["adviser", "Investment adviser"], ["provider", "Healthcare provider"], ["utility", "Electric utility"], ["other", "Something else"]]);
  if (prof.entity) entity.value = prof.entity;
  const zone = text("profile-zone", { maxlength: "64", placeholder: "America/New_York", value: prof.zone || "" });
  const places = text("profile-places", { maxlength: "80", placeholder: "US-NY", value: prof.jurisdictions.join(", ") });
  const official = h("select", { id: "profile-official" }, options(people, "Nobody named"));
  // The form opens on what is on record, so that recording one field cannot quietly clear another.
  if (prof.responsible_official && people.some((p) => p.id === prof.responsible_official.id)) official.value = prof.responsible_official.id;
  // G-045: what saving would change, said before it is saved. A field left as it is keeps its saved value.
  const changes = h("ul", { class: "unknowns", id: "profile-changes", role: "status", "aria-live": "polite" });
  const entityWords = (value) => (Array.from(entity.options).find((o) => o.value === value) || { textContent: "Not recorded" }).textContent;
  const officialWords = (value) => (people.find((x) => x.id === value) || { name: "Nobody named" }).name;
  const willChange = () => {
    const rows = [];
    if (entity.value !== (prof.entity || "")) rows.push(`Kind of entity: ${prof.entity_words || "Not recorded"} becomes ${entityWords(entity.value)}.`);
    if (zone.value.trim() !== (prof.zone || "")) rows.push(`Time zone: ${prof.zone || "Not recorded"} becomes ${zone.value.trim() || "nothing (this is refused: a zone is needed)"}.`);
    const now = pieces(places.value).join(", ");
    if (now !== prof.jurisdictions.join(", ")) rows.push(`Jurisdictions: ${prof.jurisdictions.join(", ") || "none"} becomes ${now || "none: every jurisdiction is removed"}.`);
    const before = prof.responsible_official ? prof.responsible_official.id : "";
    if (official.value !== before) rows.push(`Responsible official: ${named(prof.responsible_official)} becomes ${official.value ? officialWords(official.value) : "nobody: the named official is removed"}.`);
    fill(changes, rows.length ? rows.map((row) => h("li", {}, row)) : h("li", { class: "muted" }, "Nothing will change: every field is as it was saved."));
  };
  for (const input of [entity, zone, places, official]) { input.addEventListener("input", willChange); input.addEventListener("change", willChange); }
  willChange();
  const next = page.next_step;
  const asked = next && !next.can_you ? await kit.slot("outbox", { id: next.message.key, to: next.message.to, about: next.message.about, text: next.message.text }) : null;
  const versions = page.packs.flatMap((p) => p.versions.map((v) => [`${p.id}|${v}`, `${p.title} · version ${v}`]));
  const which = choice("pack-version", versions);
  const approver = h("select", { id: "pack-approver" }, options(people, "Choose the legal approver"));
  const owner = h("select", { id: "pack-owner" }, options(people, "Choose the owner"));
  const live = page.packs.filter((p) => p.state === "active");
  // G-085: counsel's own records on a rule set: that a version was checked, and that a requirement is treated as exempt.
  const checked = choice("validate-pack", live.map((p) => [`${p.id}|${p.version}`, `${p.title} · version ${p.version}`]));
  const checkedRef = text("validate-ref", { maxlength: "200", placeholder: "Legal file LF-2026-118" });
  const exemptable = page.obligations.filter((o) => !o.exemption);
  const exemptWhich = choice("exempt-which", exemptable.map((o) => [`${o.pack}|${o.key}`, o.title]));
  const exemptBasis = text("exempt-basis", { maxlength: "200", placeholder: "Legal file LF-2026-120" });
  const exemptReview = date("exempt-review");
  const systems = [...new Map(page.applicability.map((a) => [a.asset.id, a.asset])).values()];
  const asset = h("select", { id: "apply-asset" }, systems.map((a) => h("option", { value: a.id }, `${a.key || ""} ${a.name || ""}`.trim())));
  const pack = choice("apply-pack", live.map((p) => [p.id, p.title]));
  const decision = choice("apply-decision", Object.entries(APPLIES));
  const activity = choice("apply-activity", page.activities.map((a) => [a.activity, a.words]));
  const basis = text("apply-basis", { maxlength: "300" });
  const forWhom = h("select", { id: "apply-for" }, options(people, "Not a disputed decision"));
  const review = (row) => {
    if (!page.can.review || row.state !== "decided" || row.decided_by === me) return null;
    const note = text(`note-${row.id}`, { maxlength: "300", placeholder: "Why, if you dispute it", "aria-label": "Why, if you dispute it" });
    const act = (id, label, outcome) => recorder(`${id}-${row.id}`, label, false,
      () => ({ expected_revision: row.revision, outcome, ...(note.value ? { note: note.value } : {}) }), `/v1/applicability/${row.id}/review`);
    return h("div", { class: "row" }, act("agree", "Agree", "agree"), note, act("dispute", "Dispute", "dispute"));
  };
  return h("div", {},
    head("Obligations", page.says, [h("a", { href: link("/reports") }, "Reports"), " / Obligations"]),
    h("div", { class: "card", id: "profile" },
      h("h3", {}, "Profile"),
      h("dl", { class: "facts" },
        h("div", {}, h("dt", {}, "Kind of entity"), h("dd", { id: "profile-kind" }, prof.entity_words || "Not recorded")),
        h("div", {}, h("dt", {}, "Time zone"), h("dd", {}, prof.zone || "Not recorded")),
        h("div", {}, h("dt", {}, "Jurisdictions"), h("dd", {}, prof.jurisdictions.join(", ") || "None recorded")),
        h("div", {}, h("dt", {}, "Responsible official"), h("dd", {}, named(prof.responsible_official)))),
      h("p", { class: "muted small" }, "A profile switches nothing on. No requirement follows from it until counsel switches a rule set on.",
        prof.saved ? [" ", recordedLine(prof.saved, "Last saved")] : null),
      page.can.profile ? h("details", { class: "evidence", id: "profile-form" },
        h("summary", {}, "Record the profile"),
        field("profile-entity", "Kind of entity", entity), field("profile-zone", "Time zone its deadlines are read in", zone),
        field("profile-places", "Jurisdictions, as short codes", places), field("profile-official", "Responsible official", official),
        h("h4", {}, "This will change"), changes,
        h("p", { class: "muted small" }, prof.keeps),
        h("div", { class: "row" }, recorder("profile-save", "Record profile", false, () => ({
          expected_revision: prof.revision, entity: entity.value, zone: zone.value, jurisdictions: pieces(places.value),
          // Choosing nobody where an official is saved removes them, and says so above. It is never done by leaving a field out.
          ...(official.value ? { responsible_official_id: official.value } : prof.responsible_official ? { responsible_official_id: "none" } : {}) }), "/v1/profile"))) : null),
    next ? h("div", { class: "card", id: "rule-set-next" },
      h("h3", {}, "A rule set that matches this profile is not switched on"),
      h("p", { class: "verdict medium" }, next.says),
      next.can_you ? h("p", {}, "You hold the counsel role here. Switch a version on below, after checking it against the current rule.")
        : asked ? [h("p", { class: "muted small" }, "You cannot switch it on. This is a message for you to send counsel yourself:"), asked] : null) : null,
    h("div", { class: "card", id: "packs" },
      h("h3", {}, "Example rule sets"),
      h("p", { class: "muted" }, page.packs[0].says),
      table([
        { label: "Rule set", cell: (p) => [p.title, p.note ? h("div", { class: "muted small" }, p.note) : null] },
        { label: "Written for", cell: (p) => [p.entity_words, p.matches_profile ? h("div", { class: "small" }, tag("Matches the profile's kind", "plain")) : null,
          h("div", { class: "muted small place-match" }, `${p.places.length ? `Written around: ${p.places.join(", ")}. ` : ""}${p.place_match}`)] },
        { label: "State", cell: (p) => [h("span", { class: `tag ${pair(PACK_STATE, p.state)[1]} pack-state` }, pair(PACK_STATE, p.state)[0]), p.review_due ? [" ", tag("Review overdue", "high")] : null] },
        { label: "Version", cell: (p) => [p.version || `Available: ${p.versions.join(", ")}`, p.earlier.length ? h("div", { class: "muted small" }, `Earlier, kept: ${p.earlier.map((e) => `${e.version}, retired ${day(e.retired_at)}`).join("; ")}`) : null] },
        { label: "Legal approver", cell: (p) => (p.approver ? p.approver.name : "") },
        { label: "Owner", cell: (p) => (p.owner ? p.owner.name : "") },
        { label: "Review by", cell: (p) => p.review_by || "" },
        { label: "Checked by counsel", cell: (p) => [p.validation ? [tag("Checked", "ok"), h("div", { class: "small" }, recordedLine(p.validation.recorded, "Checked"), ` Note kept at: ${p.validation.checked_ref}.`)] : p.state === "active" ? tag("Not checked", "medium") : "",
          p.validation_says ? h("div", { class: "muted small validation-says" }, p.validation_says) : null] },
      ], page.packs),
      page.can.activate ? h("details", { class: "evidence", id: "activate-form" },
        h("summary", {}, "Switch on a version"),
        h("p", { class: "muted small" }, "Counsel switches on a catalogue version for the kind of entity it was written for, naming a legal approver and an owner. Nothing can edit a requirement, and the earlier version is kept."),
        field("pack-version", "Rule set and version", which), field("pack-approver", "Legal approver", approver), field("pack-owner", "Owner", owner),
        h("div", { class: "row" }, recorder("pack-activate", "Switch on", false, () => {
          const [id, version] = which.value.split("|");
          return { pack: id, version, approver_id: approver.value, owner_id: owner.value };
        }, "/v1/obligations/packs"))) : null,
      page.can.validate && live.length ? h("details", { class: "evidence", id: "validate-form" },
        h("summary", {}, "Record that you checked a version against the current rule"),
        h("p", { class: "muted small" }, "Your own record that you compared the version in force with the rule as it stands, and where your note is kept. DeputyGuard checks nothing, and this is not legal advice from it."),
        field("validate-pack", "Rule set and the version in force", checked), field("validate-ref", "Where your note of the check is kept", checkedRef),
        h("div", { class: "row" }, recorder("pack-validate", "Record the check", false, () => {
          const [id, version] = checked.value.split("|");
          return { pack: id, version, checked_ref: checkedRef.value.trim() };
        }, "/v1/obligations/validations"))) : null),
    h("div", { class: "card", id: "requirements" },
      h("h3", {}, "Requirements in force"),
      table([
        { label: "Requirement", cell: (o) => [o.title, h("div", { class: "muted small" }, o.citation), o.source_url ? h("div", { class: "muted small mono" }, o.source_url) : null] },
        { label: "What it is", cell: (o) => [tag(...pair(AUTHORITY, o.authority)), h("div", { class: "muted small" }, o.output_words)] },
        { label: "Goes to", cell: (o) => o.recipient || "" },
        { label: "Clock", cell: (o) => o.clock || "No legal due time" },
        { label: "Owner", cell: (o) => named(o.owner) },
        { label: "Note", cell: (o) => [h("span", { class: "muted small" }, o.says),
          o.exemption ? h("div", { class: "small exemption" }, tag("Treated as exempt by counsel", "medium"), " ", o.exemption.says,
            page.can.exempt ? h("div", { class: "row" }, recorder(`exempt-withdraw-${o.pack}-${o.key}`, "Withdraw this record", false, () => ({ pack: o.pack, key: o.key, state: "withdrawn" }), "/v1/obligations/exemptions")) : null) : null] },
      ], page.obligations, "No rule set is switched on, so no requirement is in force here."),
      page.can.exempt && exemptable.length ? h("details", { class: "evidence", id: "exempt-form" },
        h("summary", {}, "Record that a requirement is treated as exempt"),
        h("p", { class: "muted small" }, "Counsel's own record, with where the basis is kept. It is not a legal conclusion and it stops no clock: a running clock is ended only by counsel's decision on that clock."),
        field("exempt-which", "Requirement", exemptWhich), field("exempt-basis", "Where the basis is kept: a reference, not the reasoning", exemptBasis),
        field("exempt-review", "Look at it again by (optional)", exemptReview),
        h("div", { class: "row" }, recorder("exempt-record", "Record the exemption", false, () => {
          const [pack_, key] = exemptWhich.value.split("|");
          return { pack: pack_, key, basis_ref: exemptBasis.value.trim(), ...(exemptReview.value ? { review_by: exemptReview.value } : {}) };
        }, "/v1/obligations/exemptions"))) : null),
    h("div", { class: "card", id: "applicability" },
      h("h3", {}, "Which systems a rule set reaches"),
      h("p", { class: "muted" }, "Decided by a named person, system by system, for a business activity. Nothing is inferred from where the company is, what it is or what a system is called."),
      table([
        { label: "System", cell: (a) => h("a", { href: link(`/asset/${a.asset.id}`) }, `${a.asset.key || ""} ${a.asset.name || ""}`.trim()) },
        { label: "State", cell: (a) => h("span", { class: `tag ${pair(APPLY_STATE, a.state)[1]} apply-state` }, pair(APPLY_STATE, a.state)[0]) },
        { label: "Decision", cell: (a) => [a.decision ? APPLIES[a.decision] : "", a.activity_words ? h("div", { class: "muted small" }, a.activity_words) : null] },
        { label: "Basis", cell: (a) => [a.basis || "", a.note ? h("div", { class: "muted small" }, `Reviewer: ${a.note}`) : null] },
        { label: "By", cell: (a) => [a.decided_by || "", a.decided_for ? h("div", { class: "muted small" }, `For ${a.decided_for.name}`) : null, a.reviewed_by ? h("div", { class: "muted small" }, `Reviewed by ${a.reviewed_by}`) : null] },
        { label: "With", cell: (a) => (a.routed_to ? `${a.routed_to.role}${a.routed_to.name ? `: ${a.routed_to.name}` : ""}` : "") },
        ...(page.can.review ? [{ label: "Review", cell: review }] : []),
      ], page.applicability, "Applicability is decided once a rule set is switched on."),
      page.can.decide && live.length ? h("details", { class: "evidence", id: "apply-form" },
        h("summary", {}, "Record a decision"),
        field("apply-asset", "System", asset), field("apply-pack", "Rule set", pack), field("apply-decision", "Decision", decision),
        field("apply-activity", "Business activity", activity), field("apply-basis", "Basis: the evidence or the reasoning, in one line", basis),
        field("apply-for", "Settling a dispute: in whose name", forWhom),
        h("div", { class: "row" }, recorder("apply-decide", "Record decision", false, () => ({
          asset_id: asset.value, pack: pack.value, decision: decision.value, activity: activity.value, basis: basis.value,
          ...(forWhom.value ? { decided_for_id: forWhom.value } : {}) }), "/v1/applicability"))) : null));
}

function clockColumns(withIncident) {
  return [
    ...(withIncident ? [{ label: "For", cell: (c) => (c.incident ? h("a", { href: link(`/incident/${c.incident.id}`) }, c.incident.number) : `Yearly filing covering ${c.covers_year}`) }] : []),
    { label: "Requirement", cell: (c) => [c.obligation.title, h("div", { class: "muted small" }, c.obligation.citation)] },
    { label: "Started by", cell: (c) => (c.trigger ? [c.trigger.words, h("div", { class: "muted small" }, `${there(c.trigger.at_local, c.trigger.zone)}${c.trigger.confirmed ? "" : " · not confirmed"}`),
      h("div", { class: "muted small" }, c.method_words || "")] : c.method_words || "") },
    { label: "Goes to", cell: (c) => c.recipient || "" },
    { label: "Legal due", cell: (c) => (c.legal_due_local ? [h("strong", { class: "legal-due" }, there(c.legal_due_local, c.zone)), h("div", { class: "muted small legal-utc" }, when(c.legal_due_utc))] : "") },
    { label: "Internal target", cell: (c) => (c.internal_target_local ? there(c.internal_target_local, c.zone) : "") },
    { label: "Status", cell: (c) => [h("span", { class: `tag ${pair(CLOCK, c.status)[1]} clock-state` }, pair(CLOCK, c.status)[0]),
      c.review === "awaiting" && c.legal_due_utc ? [" ", tag("Awaiting counsel's review", "medium")] : null,
      h("div", { class: "muted small" }, c.says),
      // A change that would loosen the clock is shown beside it and moves nothing until counsel has reviewed it.
      c.proposed ? h("div", { class: "small proposed" }, tag("Change awaiting counsel's review", "medium"), " ",
        c.proposed.effect === "would_end" ? `Calculation ${c.proposed.calculation} would end this clock. Until it is reviewed, this due time stands.`
          : `Calculation ${c.proposed.calculation} would move it to ${there(c.proposed.legal_due_local, c.zone)}. Until it is reviewed, this due time stands.`) : null,
      c.receipt ? h("div", { class: "muted small" }, `Receipt kept at: ${c.receipt.reference}`) : null] },
  ];
}

function clockActions(c, can) {
  const out = [];
  if (can.decide && c.legal_due_utc && !c.receipt && !c.decision) {
    const what = h("select", { id: `decision-${c.id}`, "aria-label": "Decision" }, h("option", { value: "" }, "Choose a decision"), h("option", { value: "notice" }, "Notify"), h("option", { value: "no_notice" }, "No notice required"));
    const ref = text(`reason-${c.id}`, { maxlength: "200", placeholder: "Where the reasoning is kept", "aria-label": "Where the reasoning is kept" });
    out.push(h("div", { class: "row" }, what, ref, recorder(`decide-${c.id}`, "Record decision", false,
      () => ({ decision: what.value, reason_ref: ref.value }), `/v1/deadlines/${c.id}/decision`)));
  }
  if (can.receipt && c.legal_due_utc && !c.receipt && c.status !== "no_notice") {
    const done = h("input", { type: "datetime-local", id: `done-${c.id}`, "aria-label": "When it was done, in the incident's zone" });
    const ref = text(`receipt-${c.id}`, { maxlength: "200", placeholder: "Where the receipt is kept", "aria-label": "Where the receipt is kept" });
    out.push(h("div", { class: "row" }, done, ref, recorder(`receive-${c.id}`, "Record as done", false,
      () => ({ done_at: done.value, reference: ref.value, ...(c.covers_year ? { covers_year: c.covers_year } : {}) }), `/v1/deadlines/${c.id}/receipt`)));
  }
  return out.length ? out : null;
}

// G-087: everything with a date on it, as one list: legal dates, this workspace's own targets, documents that
// were asked for and exceptions. Only the first kind is a legal date, and each row says which kind it is.
function datedThings(page, asked, cases) {
  const open = (c) => ["running", "precautionary", "overdue"].includes(c.status);
  const endOf = (dayText) => `${dayText}T23:59:59Z`;       // a date with no time of day is placed at the end of that day
  const out = [];
  for (const c of page.clocks.filter((x) => x.legal_due_utc)) {
    const what = `${c.obligation.title} · ${c.incident ? c.incident.number : `yearly filing covering ${c.covers_year}`}`;
    const href = c.incident ? link(`/incident/${c.incident.id}`) : null;
    const zone = c.zone ? `, ${c.zone.replace(/_/g, " ")} time` : "";
    const [left, tone] = open(c) ? until(c.legal_due_utc, page.as_of) : ["", ""];
    out.push({ at: c.legal_due_utc, kind: "Legal date", what, href, owner: named(c.owner), done: !open(c), tone: open(c) ? tone || "plain" : "plain",
      state: open(c) ? left : pair(CLOCK, c.status)[0], local: c.legal_due_local ? `${localWords(c.legal_due_local, true)}${zone}` : null });
    if (c.internal_target_utc && open(c)) {
      const passed = Date.parse(c.internal_target_utc) < Date.parse(page.as_of);
      out.push({ at: c.internal_target_utc, kind: "Internal target", what, href, owner: named(c.owner), hollow: true, tone: passed ? "high" : "plain",
        state: passed ? "Passed, and the legal date is still open" : until(c.internal_target_utc, page.as_of)[0],
        local: c.internal_target_local ? `${localWords(c.internal_target_local, true)}${zone}` : null });
    }
  }
  for (const { e, r } of asked.filter((x) => !["produced", "withdrawn"].includes(x.r.status))) {
    const [left, tone] = until(endOf(r.due), page.as_of);
    out.push({ at: endOf(r.due), kind: "Document asked for", what: `${e.ref}: ${r.scope}`, href: link(`/exam/${e.id}`), hollow: true, tone: tone || "plain",
      owner: r.assignee && r.assignee.name ? r.assignee.name : "Nobody named", state: `${cap(words(r.status))}, due ${left}`, local: `${r.due}, the day only` });
  }
  for (const x of cases.filter((c) => c.state !== "closed")) {
    const accepted = x.state === "risk_accepted" && x.accepted_until;
    const at = endOf(accepted ? x.accepted_until : x.due);
    const [left, tone] = until(at, page.as_of);
    out.push({ at, kind: accepted ? "Accepted risk ends" : "Exception due", what: `${x.number}: ${x.gap_says}`, href: link(`/exam/${x.exam.id}`), hollow: true, tone: tone || "plain",
      owner: x.owner && x.owner.name ? x.owner.name : "Nobody named", state: left, local: `${accepted ? x.accepted_until : x.due}, the day only` });
  }
  return out.sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
}

function datesAxis(dated, asOf) {
  const DAY = 86400000;
  const from = new Date(Date.parse(asOf) - 3 * DAY).toISOString();
  const to = new Date(Date.parse(asOf) + 28 * DAY).toISOString();
  const open = dated.filter((x) => !x.done);
  const inside = open.filter((x) => Date.parse(x.at) >= Date.parse(from) && Date.parse(x.at) <= Date.parse(to));
  const outside = open.length - inside.length;
  return h("div", { class: "card", id: "dates-axis" },
    h("h3", {}, "Every date, on one line"),
    h("p", { class: "muted small" }, `Three days back and four weeks on from ${when(asOf)}. A filled mark is a legal date. A hollow mark is this workspace's own target, a document that was asked for or an exception: none of those is a legal date. A red mark has passed or is within a day.`,
      outside ? ` ${count(outside, "open date")} outside these days ${outside === 1 ? "is" : "are"} in the table only.` : ""),
    h("div", { class: "diagram" }, h("div", { class: "graph-scroll" }, axis({ from, to, now: asOf, label: "Every open date of this workspace on a time axis. The table beneath lists the same dates.",
      flags: inside.map((x) => ({ at: x.at, label: `${x.kind}: ${x.what}`, tone: x.tone, hollow: Boolean(x.hollow) })) }))),
    table([
      { label: "When", cell: (x) => [x.local || when(x.at), x.local ? h("div", { class: "muted small" }, when(x.at)) : null] },
      { label: "What kind of date", cell: (x) => h("span", { class: `tag ${x.kind === "Legal date" ? "medium" : "plain"} dated-kind` }, x.kind) },
      { label: "What", cell: (x) => (x.href ? h("a", { href: x.href }, x.what) : x.what) },
      { label: "Owner", cell: (x) => x.owner },
      { label: "How long is left", cell: (x) => (x.tone === "high" ? h("span", { class: "tag high dated-state" }, cap(x.state)) : h("span", { class: "dated-state" }, cap(x.state))) },
    ], dated, "Nothing dated is recorded in this workspace."));
}

async function viewDeadlines() {
  const before = state.query.get("before");
  const quiet = (promise) => promise.catch(() => null);
  const [page, cases] = await Promise.all([get("/v1/deadlines", before ? { before } : undefined), get("/v1/incidents")]);
  const [exams, exceptions, owners, agents] = await Promise.all([quiet(get("/v1/exams")), quiet(get("/v1/exceptions")),
    cases.can.report ? quiet(get("/v1/owners")) : null, cases.can.report ? quiet(get("/v1/agents", { limit: 200 })) : null]);
  const asked = exams ? (await Promise.all(exams.exams.slice(0, 5).map((e) => quiet(get(`/v1/exams/${e.id}/requests`)).then((req) => (req ? req.items.map((r) => ({ e, r })) : []))))).flat() : [];
  const dated = before ? [] : datedThings(page, asked, exceptions ? exceptions.cases : []);
  // G-092: an incident in plain terms, with or without a rule set. A provider's incident is recorded the same way.
  const people = owners ? roster(owners) : [];
  const told = text("report-title", { maxlength: "160" });
  const what = h("textarea", { id: "report-what", maxlength: "600", rows: "3" });
  const under = choice("report-pack", [["", "No rule set: a plain record with no clocks"], ...cases.packs.flatMap((p) => [[`${p.id}|`, `${p.title} · not classified yet`], ...p.events.map((e) => [`${p.id}|${e.event}`, `${p.title} · ${e.words}`])])]);
  const provider = text("report-provider", { maxlength: "120" });
  const providerAt = h("input", { type: "datetime-local", id: "report-provider-at" });
  const affected = h("select", { id: "report-systems", multiple: true, size: "4" }, (agents ? agents.agents : []).map((a) => h("option", { value: a.id }, `${a.display_name || a.key} (${a.key})`)));
  const client = choice("report-client", [["not_known", "Not known yet"], ["yes", "Yes"], ["no", "No"]]);
  const sender = h("select", { id: "report-sender" }, options(people, "Nobody named yet"));
  const moment = (input) => { const at = input.value ? new Date(input.value) : null; return at && !Number.isNaN(at.getTime()) ? at.toISOString().replace(/\.\d{3}Z$/, "Z") : null; };
  const until = date("deadlines-before");
  if (before) until.value = before;
  const show = h("button", { type: "button", id: "deadlines-show" }, "Show");
  show.addEventListener("click", () => { location.hash = link("/deadlines", until.value ? { before: until.value } : undefined); });
  const packs = cases.packs.flatMap((p) => [[`${p.id}|`, `${p.title} · not classified yet`], ...p.events.map((e) => [`${p.id}|${e.event}`, `${p.title} · ${e.words}`])]);
  const kind = choice("incident-kind", packs);
  const title = text("incident-title", { maxlength: "160" });
  const zone = text("incident-zone", { maxlength: "64", placeholder: cases.zone || "America/New_York" });
  const acting = page.can.decide || page.can.receipt;
  return h("div", {},
    head("Deadlines", page.says, [h("a", { href: link("/reports") }, "Reports"), " / Deadlines"]),
    page.clocks.length ? [dueStrip(page.clocks, page.as_of, "deadline-strip"),
      h("p", { class: "muted small" }, `Counted from ${when(page.as_of)}, in each date's own time zone. The table below gives the same dates with their rule and source.`)] : null,
    before ? null : datesAxis(dated, page.as_of),
    h("div", { class: "card", id: "clocks" },
      h("h3", {}, before ? `Open clocks due before ${before}` : "Every clock"),
      h("div", { class: "row" }, h("label", { for: "deadlines-before" }, "Only open clocks due before"), until, show,
        before ? h("a", { href: link("/deadlines") }, "Show every clock") : null),
      table([...clockColumns(true), ...(acting ? [{ label: "Record", cell: (c) => (c.incident ? null : clockActions(c, page.can)) }] : [])],
        page.clocks, before ? "No open clock is due before that date." : "No clock is recorded. A clock exists once a rule set is switched on and a fact is recorded.")),
    page.pending.length ? h("div", { class: "card", id: "pending" },
      h("h3", {}, "Waiting for a named person"),
      h("ul", { class: "unknowns" }, page.pending.map((p) => h("li", {}, h("a", { href: link(`/incident/${p.incident.id}`) }, p.incident.number), `: ${p.says}`)))) : null,
    h("div", { class: "card", id: "incidents" },
      h("h3", {}, "Incidents"),
      h("p", { class: "muted" }, cases.says),
      cases.plan_note ? h("p", { class: "muted small" }, cases.plan_note) : null,
      table([
        { label: "Incident", cell: (i) => h("a", { href: link(`/incident/${i.id}`) }, `${i.number} · ${i.title}`) },
        { label: "Classified as", cell: (i) => i.event_words || (i.pack ? "Not classified yet" : "No rule set, so no clocks") },
        { label: "Zone", cell: (i) => i.zone },
        { label: "Clocks running", num: true, cell: (i) => i.open_clocks },
        { label: "Next legal due", cell: (i) => there(i.next_due_local, i.zone) },
        { label: "Review", cell: (i) => (i.awaiting_review ? tag("Awaiting counsel's review", "medium") : "") },
      ], cases.incidents, "No incident is recorded in this workspace."),
      cases.can.open ? h("details", { class: "evidence", id: "incident-form" },
        h("summary", {}, "Open an incident"),
        h("p", { class: "muted small" }, "Opening an incident starts no clock. A clock starts from a fact you record next. The title stays in DeputyGuard."),
        field("incident-kind", "Rule set and classification", kind), field("incident-title", "Working title", title),
        field("incident-zone", "Time zone, if not the profile's", zone),
        h("div", { class: "row" }, recorder("incident-open", "Open incident", false, () => {
          const [pack, event] = kind.value.split("|");
          return { pack, title: title.value, ...(event ? { event } : {}), ...(zone.value ? { zone: zone.value } : {}) };
        }, "/v1/incidents", (made) => goTo(`/incident/${made.id}`)))) : null,
      cases.can.report ? h("details", { class: "evidence", id: "incident-report-form" },
        h("summary", {}, "Record an incident in plain terms"),
        h("p", { class: "muted small" }, "What happened, whose incident it is and what it touched. It needs no rule set: without one it is a plain record with no clocks, which is not a statement that nothing is due. What you type is shown as entered by you, not verified. The title and the account stay in DeputyGuard."),
        field("report-title", "Working title", told), field("report-what", "What happened, in a sentence or two", what),
        field("report-pack", "Rule set and classification", under),
        h("div", { class: "row" }, field("report-provider", "The provider whose incident this is, if it is one", provider), field("report-provider-at", "When the provider told you", providerAt)),
        field("report-systems", "Systems affected (hold Ctrl or Command to choose several)", affected),
        h("div", { class: "row" }, field("report-client", "Was client information involved", client), field("report-sender", "Who would send any notice", sender)),
        h("div", { class: "row" }, recorder("incident-report", "Record this incident", false, () => {
          const [pack, event] = under.value.split("|");
          const body = { title: told.value, what_happened: what.value.trim(), client_information: client.value, asset_ids: Array.from(affected.selectedOptions).map((o) => o.value) };
          if (pack) body.pack = pack;
          if (event) body.event = event;
          if (provider.value.trim()) body.provider = provider.value.trim();
          if (moment(providerAt)) body.provider_told_at = moment(providerAt);
          if (sender.value) body.sender_id = sender.value;
          return body;
        }, "/v1/incident-reports", (made) => goTo(`/incident/${made.id}`)))) : null));
}

async function viewIncident(id) {
  const inc = await get(`/v1/incidents/${id}`);
  const me = state.principal;
  const quiet = (promise) => promise.catch(() => null);
  // Counsel alone is told which matters an incident is linked to. For anyone else this read is refused.
  const reader = await workspace();
  const [linked, owners, agents] = await Promise.all([reader.principal.permissions.includes("matters.read") ? quiet(get(`/v1/incidents/${id}/matters`)) : null,
    inc.can.account ? quiet(get("/v1/owners")) : null, inc.can.account ? quiet(get("/v1/agents", { limit: 200 })) : null]);
  const acc = inc.account;
  const staff = owners ? roster(owners) : [];
  const accWhat = h("textarea", { id: "account-what", maxlength: "600", rows: "3" }, acc ? acc.what_happened : "");
  const accProvider = text("account-provider", { maxlength: "120", value: acc && acc.provider ? acc.provider : "" });
  const accProviderAt = h("input", { type: "datetime-local", id: "account-provider-at" });
  const accSystems = h("select", { id: "account-systems", multiple: true, size: "4" }, (agents ? agents.agents : []).map((a) => h("option", { value: a.id, selected: Boolean(acc && acc.systems.some((x) => x.id === a.id)) }, `${a.display_name || a.key} (${a.key})`)));
  const accClient = choice("account-client", inc.client_information.map((c) => [c.key, c.words]));
  if (acc) accClient.value = acc.client_information;
  const accSender = h("select", { id: "account-sender" }, options(staff, "Nobody named yet"));
  if (acc && acc.sender && staff.some((x) => x.id === acc.sender.id)) accSender.value = acc.sender.id;
  const accPack = choice("account-pack", [["", "Leave it with no rule set"], ...inc.rule_sets.map((x) => [x.id, x.title])]);
  const toInstant = (input) => { const at = input.value ? new Date(input.value) : null; return at && !Number.isNaN(at.getTime()) ? at.toISOString().replace(/\.\d{3}Z$/, "Z") : null; };
  const left = inc.next ? until(inc.next.due_utc, inc.as_of) : null;
  const people = inc.population;
  const newest = inc.calculations[inc.calculations.length - 1];
  const reason = text("record-reason", { maxlength: "300" });
  const which = choice("record-fact", [["", "No new fact"], ...inc.fact_names.map((f) => [f.fact, f.words])]);
  const at = h("input", { type: "datetime-local", id: "record-at" });
  const sure = choice("record-confirmed", [["yes", "Confirmed"], ["no", "Not confirmed yet"]]);
  const source = text("record-source", { maxlength: "120" });
  const kind = choice("record-event", [["", "Leave the classification as it is"], ...inc.events.map((e) => [e.event, e.words])]);
  const number = (fid) => h("input", { type: "number", id: fid, min: "0" });
  const [scope, excluded, attributable, unlogged] = ["record-scope", "record-excluded", "record-attributable", "record-unlogged"].map(number);
  const proof = text("record-evidence", { maxlength: "200" });
  const states = text("record-states", { maxlength: "200", placeholder: "US-IL:320, US-WI:180" });
  const build = () => {
    const body = { expected_revision: inc.revision, reason: reason.value };
    if (which.value) body.facts = [{ fact: which.value, at: at.value, confirmed: sure.value === "yes", ...(source.value ? { source: source.value } : {}) }];
    if (kind.value) body.event = kind.value;
    if (scope.value !== "") {
      body.in_scope = Number(scope.value);
      if (excluded.value !== "") body.exclusions = [{ count: Number(excluded.value), evidence: proof.value }];
      if (attributable.value !== "") body.attributable = Number(attributable.value);
      if (unlogged.value !== "") body.unlogged = Number(unlogged.value);
      const rows = pieces(states.value).map((part) => part.split(":")).map(([st, n]) => ({ state: (st || "").trim(), count: Number(n) }));
      if (rows.length) body.by_state = rows;
    }
    return body;
  };
  const reviewing = inc.can.review && newest && !newest.review && newest.by !== me;
  const act = (bid, label, outcome) => recorder(bid, label, false, () => ({ calculation: newest.number, outcome }), `/v1/incidents/${id}/review`);
  return h("div", {},
    head(`${inc.number} · ${inc.title}`, inc.says, [h("a", { href: link("/reports") }, "Reports"), " / ", h("a", { href: link("/deadlines") }, "Deadlines"), ` / ${inc.number}`]),
    h("div", { class: "card", id: "incident-summary" },
      inc.next ? h("p", { class: `verdict ${left[1] || "plain"}`, id: "incident-next" },
        h("strong", {}, inc.next.overdue ? "A legal date has passed: " : "Next legal date: "), `${localWords(inc.next.due_local, true)}, ${inc.next.zone.replace(/_/g, " ")} time, ${left[0]}. ${inc.next.title}. `,
        `Owner: ${inc.next.owner || "nobody named"}. `, inc.next.sender ? `Any notice would be sent by ${inc.next.sender}. ` : "Nobody is named to send a notice. ", "DeputyGuard sends nothing.")
        : h("p", { class: "verdict plain", id: "incident-next" }, inc.no_rule_set || "No legal date is running on this incident. That is what the records hold, not a statement that nothing is due."),
      h("p", { class: "muted small" }, recordedLine(inc.opened, "Opened"), inc.origin ? [" Opened from ", h("a", { id: "incident-origin", href: link(inc.origin.href) }, inc.origin.words), "."] : null)),
    h("div", { class: "card", id: "incident-account" },
      h("h3", {}, "What happened"),
      acc ? [h("dl", { class: "facts" },
        factPair("What happened", acc.what_happened || "Not recorded", "account-told"),
        factPair("Whose incident", acc.provider ? `A provider's: ${acc.provider}${acc.provider_told_at ? `, who told you ${when(acc.provider_told_at)}` : ""}` : "This organisation's own, or not said"),
        factPair("Systems affected", acc.systems.length || acc.systems_outside_view ? [acc.systems.map((x, n) => [n ? ", " : "", h("a", { href: link(`/asset/${x.id}`) }, x.name)]), acc.systems_outside_view ? ` and ${count(acc.systems_outside_view, "system")} outside your view` : ""] : "None named"),
        factPair("Client information involved", acc.client_information_words),
        factPair("Who would send any notice", acc.sender ? acc.sender.name : "Nobody named")),
      h("p", { class: "muted small", id: "account-says" }, acc.says, " ", recordedLine(acc.recorded, "Last saved"))]
        : h("p", { class: "empty", id: "account-told" }, "No account of what happened is recorded."),
      inc.can.account ? h("details", { class: "evidence", id: "account-form" },
        h("summary", {}, acc ? "Change the account" : "Record what happened"),
        h("p", { class: "muted small" }, "A sentence or two in plain terms. It is your account, shown as entered by you and not verified, and it is no finding of fact. A field you leave as it is keeps what was saved."),
        field("account-what", "What happened", accWhat),
        h("div", { class: "row" }, field("account-provider", "The provider whose incident this is, if it is one", accProvider), field("account-provider-at", "When the provider told you (left empty: as saved)", accProviderAt)),
        field("account-systems", "Systems affected (hold Ctrl or Command to choose several)", accSystems),
        h("div", { class: "row" }, field("account-client", "Was client information involved", accClient), field("account-sender", "Who would send any notice", accSender)),
        inc.rule_sets.length ? field("account-pack", "Put it under a rule set that is switched on", accPack) : null,
        h("div", { class: "row" }, recorder("account-save", "Save the account", false, () => {
          const body = { client_information: accClient.value, asset_ids: Array.from(accSystems.selectedOptions).map((o) => o.value) };
          if (accWhat.value.trim()) body.what_happened = accWhat.value.trim();
          if (accProvider.value.trim()) body.provider = accProvider.value.trim();
          if (toInstant(accProviderAt)) body.provider_told_at = toInstant(accProviderAt);
          if (accSender.value) body.sender_id = accSender.value;
          if (inc.rule_sets.length && accPack.value) body.pack = accPack.value;
          return body;
        }, `/v1/incidents/${id}/account`))) : null),
    linked ? h("div", { class: "card", id: "incident-matters" },
      h("h3", {}, "Matters linked to this incident"),
      h("p", { class: "muted small" }, linked.says),
      linked.matters.length ? h("ul", { class: "plain-list" }, linked.matters.map((m) => h("li", {}, h("a", { href: link(`/matter/${m.id}`) }, `${m.number} · ${m.title}`), ` · ${count(m.holds_in_force, "hold")} in force`)))
        : h("p", { class: "empty" }, "No matter is linked. A link is made from the matter's own page.")) : null,
    h("div", { class: "card", id: "incident-chronology" },
      h("h3", {}, "What happened, in order"),
      h("p", { class: "muted small" }, "Each fact sits at the time it happened and each record at the time it was made, with who recorded it. What is still due follows the line for now."),
      chronology(inc.chronology.map((row) => ({ ...row, href: row.href ? link(row.href) : null })), { now: inc.as_of, label: `${inc.number}, in order` })),
    h("div", { class: "card", id: "incident-clocks" },
      h("h3", {}, "Clocks"),
      h("p", { class: "muted" }, inc.pack ? `Classified as: ${inc.event_words || "not classified yet"}. Times are read in ${inc.zone} and given in UTC beside it.` : inc.no_rule_set),
      table([...clockColumns(false), ...(inc.can.decide || inc.can.receipt ? [{ label: "Record", cell: (c) => clockActions(c, inc.can) }] : [])], inc.clocks, inc.pack ? "This rule set has no clock." : "No rule set, so no clock.")),
    h("div", { class: "card", id: "facts" },
      h("h3", {}, "Facts, each with its own time"),
      table([
        { label: "Fact", cell: (f) => cap((inc.fact_names.find((n) => n.fact === f.fact) || { words: f.fact }).words) },
        { label: "There", cell: (f) => `${there(f.local, f.zone)}${f.precision === "date" ? " · the day only" : ""}` },
        { label: "UTC", cell: (f) => when(f.utc) },
        { label: "Confirmed", cell: (f) => tag(f.confirmed ? "Confirmed" : "Not confirmed", f.confirmed ? "ok" : "high") },
        { label: "Source", cell: (f) => f.source || "" },
        { label: "Recorded", cell: (f) => `${f.recorded_by}, calculation ${f.calculation}` },
      ], inc.facts, "No fact has been recorded, so no clock has started.")),
    people ? h("div", { class: "card", id: "population" },
      h("h3", {}, "People potentially affected: counts only"),
      h("p", { id: "population-says" }, people.says),
      h("dl", { class: "facts" },
        h("div", {}, h("dt", {}, "In scope"), h("dd", { class: "num" }, people.in_scope)),
        h("div", {}, h("dt", {}, "Excluded on evidence"), h("dd", { class: "num" }, people.excluded)),
        h("div", {}, h("dt", {}, "Potentially affected"), h("dd", { class: "num", id: "potential" }, people.potential)),
        people.attributable === null ? null : h("div", {}, h("dt", {}, "Tied to individual records"), h("dd", { class: "num" }, people.attributable))),
      people.exclusions.length ? h("ul", { class: "unknowns" }, people.exclusions.map((x) => h("li", {}, `${x.count} excluded: ${x.evidence}`))) : null,
      people.by_state.length ? h("p", { class: "muted small" }, `By state: ${people.by_state.map((x) => `${x.state} ${x.count}`).join(", ")}.`) : null) : null,
    h("div", { class: "card", id: "calculations" },
      h("h3", {}, "Every calculation, as it was worked out"),
      h("p", { class: "muted" }, "A change is a new calculation. Nothing gets looser until counsel reviews it; anything stricter applies at once."),
      inc.calculations.length ? h("ol", { class: "unknowns" }, inc.calculations.map((c) => h("li", { class: "calculation" },
        h("strong", {}, `Calculation ${c.number}`), ` · ${when(c.at)} · ${c.by} · rule set version ${c.pack_version}. ${c.reason}. `,
        c.review ? tag(c.review.outcome === "confirmed" ? `Confirmed by ${c.review.by}` : `Sent back by ${c.review.by}`, c.review.outcome === "confirmed" ? "ok" : "medium") : tag("Not reviewed", "medium"),
        c.in_force ? [" ", tag("In force", "ok")] : null, c.superseded ? [" ", tag("Superseded, kept", "plain")] : null,
        h("div", { class: "muted small" }, c.clocks.filter((k) => k.legal_due_utc).map((k) => `${k.key}: ${when(k.legal_due_utc)}`).join(" · ") || "No clock started in this calculation.")))) : h("p", { class: "empty" }, "Nothing has been worked out yet."),
      reviewing ? h("div", { class: "row", id: "review-row" }, act("calculation-confirm", `Confirm calculation ${newest.number}`, "confirmed"), act("calculation-return", "Send it back", "returned")) : null),
    inc.can.record ? h("div", { class: "card", id: "record" },
      h("h3", {}, "Record what is now known"),
      h("p", { class: "muted small" }, "Give a fact, a classification or the counts, with why. A time typed here is read in the incident's zone. People are excluded only on evidence: a missing log excludes nobody."),
      field("record-reason", "Why this is being recorded", reason),
      field("record-fact", "Fact", which), field("record-at", "When, in the incident's zone", at), field("record-confirmed", "Is it confirmed", sure), field("record-source", "Source", source),
      field("record-event", "Classification", kind),
      field("record-scope", "People in scope", scope), field("record-excluded", "Excluded on evidence: how many", excluded), field("record-evidence", "The evidence for that exclusion", proof),
      field("record-attributable", "Tied to individual records", attributable), field("record-unlogged", "With no log either way (they stay in)", unlogged),
      field("record-states", "Counts by state, as CODE:number", states),
      h("div", { class: "row" }, recorder("record-save", "Record", false, build, `/v1/incidents/${id}/record`))) : null);
}

const viewPreviews = () => extCompliance.viewPreviews(reviewParts());
const viewReport = (id) => extCompliance.viewReport(reviewParts(), id);

// What a plan does not include is said in words, with no control that looks live and is not.
function planGate(title, error, id) {
  return h("div", { class: "card", id },
    h("h3", {}, `${title}: not part of this workspace's plan`),
    h("p", {}, error.message),
    h("p", { class: "muted small" }, "Plans here are sample records. Nothing is charged, and no plan hides a warning, a source gap, an export or anything already recorded."));
}

// The inventory as a file. Available on every plan.
function inventoryCard() {
  const status = h("p", { class: "muted small", role: "status" });
  const button = h("button", { type: "button", class: "primary" }, "Download inventory (CSV)");
  button.addEventListener("click", async () => {
    button.disabled = true;
    status.textContent = "Preparing.";
    try {
      const [text, says] = await Promise.all([call("/v1/reports/inventory.csv", { text: true }), extSetup.downloadSays()]);
      download(text, "text/csv", "inventory.csv");
      status.textContent = downloadedSays(text, says);
    } catch (error) {
      status.textContent = `Could not export: ${error.message}`;
    }
    button.disabled = false;
  });
  return h("div", { class: "card", id: "inventory-file" },
    h("h3", {}, "Inventory"),
    h("p", { class: "muted" }, "Automations, agents and applications, stating the same facts as the screens: approval, whether it is on the systems list, owner, usage evidence, device counts and whether the source is up to date. Cells a spreadsheet could read as a formula are written as text. Available on every plan."),
    button, status);
}

// Reports, in tabs: what is downloaded, and the reviews with the records behind them.
// Reports holds outputs only. Examinations of sampled decisions and the records behind them are under Assurance.
const viewReports = () => extCompliance.viewReports(reviewParts());
const viewExaminations = () => extCompliance.viewExaminations(reviewParts());

// Connectors (DG-07). Why a read stopped short, in a few words, and what each kind of connector is for.
const RUN_REASON = { page_missing: "a page did not arrive", access_denied: "the source refused the read", cursor_stale: "the source's place in the listing expired",
  cursor_repeated: "the source handed over the same page twice", schema_changed: "its tool listing changed since it was approved", item_rejected: "an item did not fit the contract",
  source_unreachable: "the source did not answer", page_malformed: "a page could not be read", page_limit: "the source had more pages than a read takes", no_source: "the source did not answer" };
const CONNECTOR_KIND = { inventory: "Inventory", verification: "Verifies a check", signals: "AI-use signals" };
const SIGNAL_LABEL = { present: "Installed or declared", configured: "Configured", running: "Started", potential: "Named in a build", discovery: "Tool list read",
  attempt: "Request attempted", blocked: "Request blocked", interaction: "Request submitted", tool_attempt: "Tool call attempted", tool_completed: "Tool call completed",
  generation: "Completed response", unresolved: "Response not countable", unverified: "Unapproved producer", unknown: "Unrecognised event" };
const SIGNAL_STANDING = { potential_use: ["Could be in use, not seen", "plain"], observed_use: ["Observed use", "medium"], not_counted: ["Not counted", "plain"] };

function connectorState(k) {
  if (k.state === "disconnected") return `Disconnected · ${when(k.disconnected_at)}`;
  if (k.state !== "enrolled") return "Not connected";
  const run = k.last_run;
  if (!run) return "Connected · never read";
  if (!run.complete) {
    const why = run.reasons.map((r) => RUN_REASON[r] || words(r)).join("; ") || "the read stopped short";
    return `Incomplete · ${why} · last complete ${k.last_complete_at ? when(k.last_complete_at) : "never"}`;
  }
  return `Complete · read to the end ${when(run.at)}${k.due === "due" ? " · due again" : ""}`;
}

function connectorCard(k) {
  const can = Object.entries(k.capabilities).filter(([, yes]) => yes).map(([name]) => name);
  const cannot = Object.entries(k.capabilities).filter(([, yes]) => !yes).map(([name]) => name);
  const offers = new Set(k.offers);
  const run = k.last_run;
  const status = h("span", { class: "muted small", role: "status" });
  const act = (id, label, path, body, primary) => {
    const button = h("button", { type: "button", id, class: primary ? "primary" : null }, label);
    button.addEventListener("click", async () => {
      status.textContent = "Working.";
      try {
        await send(path, body);
        render();
      } catch (error) {
        status.textContent = `Not done: ${error.message}`;
      }
    });
    return button;
  };
  const kind = k.state === "enrolled" ? (run && run.complete ? "ok" : run ? "medium" : "plain") : "plain";
  const changed = k.schema && k.schema.seen && k.schema.approved && k.schema.seen !== k.schema.approved;
  return h("div", { class: `card connector ${kind}`, id: `connector-${k.key}` },
    h("div", { class: "row" }, h("h3", { class: "connector-title" }, k.title), tag("Read only", "plain read-only-tag"), tag(CONNECTOR_KIND[k.kind] || words(k.kind), "plain")),
    h("p", { class: "connector-state", id: `state-${k.key}` }, h("strong", {}, connectorState(k))),
    h("p", {}, k.purpose),
    h("dl", { class: "connector-facts" },
      h("dt", {}, "Reads"), h("dd", {}, k.reads.join(", ")),
      h("dt", {}, "Never collects"), h("dd", {}, k.never_collects.join(", ")),
      h("dt", {}, "Able to"), h("dd", {}, `${list(can.map(words))}${k.authority ? `, as ${k.authority}` : ""}. Not able to ${cannot.map(words).join(", ")}.`),
      h("dt", {}, "Contract"), h("dd", { class: "mono small" }, k.contract),
      h("dt", {}, "Expected every"), h("dd", {}, `${k.refresh_hours} h, when someone asks it to read. Nothing here reads by itself.`),
      h("dt", {}, "Where it runs"), h("dd", {}, k.where),
      run ? [h("dt", {}, "Newest read"), h("dd", {}, `${when(run.at)} · ${run.pages_received} of ${run.pages_expected === null || run.pages_expected === undefined ? "an unknown number of" : run.pages_expected} pages · ${run.items_kept} kept, ${run.items_rejected} refused · ${count(run.requests, "request")}`)] : null,
      k.enrolled_at ? [h("dt", {}, "Connected"), h("dd", {}, `${when(k.enrolled_at)} by ${k.enrolled_by}`)] : null),
    k.history ? h("p", { class: "muted small" }, k.history) : null,
    changed ? h("p", { class: "muted small", id: `schema-${k.key}` }, "The tools this server lists are not the ones that were approved. Nothing is read from it until someone approves the new listing. No listed tool is ever called.") : null,
    h("details", { class: "evidence" }, h("summary", {}, "How to disconnect"), h("p", { class: "small" }, k.how_to_disconnect)),
    k.offers.length ? h("div", { class: "row" },
      offers.has("enroll") ? act(`connect-${k.key}`, k.state === "disconnected" ? "Connect again" : "Connect", `/v1/connectors/${k.key}/enrollment`, {}, true) : null,
      offers.has("collect") && changed ? act(`approve-${k.key}`, "Approve the new listing", `/v1/connectors/${k.key}/enrollment`, { approve_schema: k.schema.seen }, false) : null,
      offers.has("collect") ? act(`collect-${k.key}`, "Read now", `/v1/connectors/${k.key}/collections`, {}, true) : null,
      offers.has("disconnect") ? act(`disconnect-${k.key}`, "Disconnect", `/v1/connectors/${k.key}/disconnection`, {}, false) : null,
      status) : null);
}

// How a reading reached the case: read by a connector, or imported as a file. The service says which, never the row.
const CONNECTOR_NAME = { registry_api: "Model registry (API)", mcp_inventory: "Approved MCP inventory", scheduler: "Job scheduler", access_authority: "Access authority", endpoint_signals: "Endpoint signal export" };
const arrived = (r) => (r.via && r.via.startsWith("connector:") ? `Read by the connector: ${CONNECTOR_NAME[r.via.slice(10)] || r.via.slice(10)}` : "Imported as a file");

// On a case: ask the connected systems that govern a check for their own reading. Nothing is sent but the request.
function collectCard(c, base, noun) {
  const status = h("span", { class: "muted small", role: "status" });
  const button = h("button", { type: "button", id: "collect-readings" }, "Collect reports from connected sources");
  button.addEventListener("click", async () => {
    status.textContent = "Reading.";
    try {
      const made = await send(`${base}/collection`, {});
      const read = made.from.map((f) => `${f.title} (${count(f.rows, "report")})`);
      const refused = made.rejected.map((r) => `row ${r.row} (${words(r.reason)})`);
      state.caseNote = { id: c.id, text: `Collected ${count(made.accepted, "report")} from ${read.length ? list(read) : "no connected source"}.`
        + (made.status === "replayed" ? " Nothing new since the last read." : "") + (refused.length ? ` Not taken: ${list(refused)}.` : "")
        + (made.not_connected.length ? ` Not connected: ${list(made.not_connected.map((n) => n.title))}.` : "") };
      render();
    } catch (error) {
      status.textContent = `Not collected: ${error.message}`;
    }
  });
  return h("div", { class: "card", id: "collect-card" },
    h("h3", {}, "Connected sources"),
    h("p", { class: "muted" }, `Asks each connected system that governs a check for what it shows now, and weighs the answer like any other of the ${noun}. A source reports a state, never that a change was made, and a report that disagrees keeps its check open.`),
    h("div", { class: "row" }, button, status));
}

async function connectorSections() {
  const quiet = (promise) => promise.catch((error) => { if (error.status !== 403 && error.status !== 404) throw error; return null; });
  const [page, signals, checklist] = await Promise.all([quiet(get("/v1/connectors")), quiet(get("/v1/ai-use/signals")), quiet(get("/v1/pilot-checklist"))]);
  if (!page) return null;
  const work = page.can_manage ? await quiet(get("/v1/telemetry/workload")) : null;
  const cover = signals ? signals.coverage : null;
  const connections = [
    h("h2", { id: "connectors" }, "Connections"),
    h("p", { class: "muted", id: "connectors-simulation" }, page.simulation),
    page.plan_note ? h("p", { class: "muted small", id: "connectors-plan-note" }, page.plan_note, " Plans here are sample records. Nothing is charged.") : null,
    page.tasks.length ? h("div", { class: "card medium", id: "source-tasks-card" },
      h("h3", {}, "Source tasks"),
      h("ul", { class: "unknowns", id: "source-tasks" }, page.tasks.map((t) => h("li", {}, h("strong", {}, t.title), `. ${t.detail} `, h("span", {}, h("strong", {}, "Next: "), t.next_step),
        h("div", { class: "muted small" }, `Since ${when(t.since)} · ${t.who}`))))) : null,
    h("div", { class: "connector-grid", id: "connector-cards" }, page.connectors.map(connectorCard)),
    h("p", { class: "muted small", id: "permission-note" }, page.permission_note),
    await extSetup.schedules(),
  ];
  const signalPart = [
    signals ? [h("h2", { id: "ai-use" }, "AI-use signals"),
      h("p", { class: "muted" }, signals.statement),
      extSetup.signalRules(signals),
      h("div", { id: "ai-signals" }, table([
        { label: "Product or workload", cell: (r) => h("span", { class: "mono" }, r.catalog) },
        { label: "Standing", cell: (r) => [tag(...(SIGNAL_STANDING[r.standing] || [words(r.standing), "plain"])), h("div", { class: "muted small" }, "Not a confirmed agent")] },
        { label: "What was seen", cell: (r) => [list(r.labels.map((l) => SIGNAL_LABEL[l] || words(l))), h("div", { class: "muted small" }, r.says)] },
        { label: "Team that answers for it", cell: (r) => extSetup.teamCell(r) },
        { label: "Completed calls", num: true, cell: (r) => r.completed_generations },
        { label: "Computers", num: true, cell: (r) => (r.devices_says === undefined ? r.devices : r.devices_says) },
        { label: "Workloads", num: true, cell: (r) => r.workloads },
        { label: "Last observed", cell: (r) => when(r.last_observed) },
      ], signals.rows, "No signal has been read. That is unknown, not zero: connect the endpoint signal export and ask it to read.")),
      h("p", { class: "muted small", id: "signal-coverage" },
        `What reported: ${cover.managed_devices === null ? "managed devices not known (no device inventory imported)" : count(cover.managed_devices, "managed device")}; `
        + `${cover.devices_with_fresh_inventory} with a fresh inventory; ${cover.devices_with_fresh_launch_feed} with a fresh launch feed; `
        + `${count(cover.workloads_with_response_telemetry, "workload")} with verified response telemetry. `
        + `${count(signals.unverified, "event")} from a producer nobody approved, shown and counted for nothing. ${count(signals.rejected, "item")} refused whole.`)]
      : h("p", { class: "empty" }, "This sign-in cannot read AI-use signals, or the plan does not include them."),
  ];
  const rest = [
    work ? [h("h2", { id: "workload-head" }, "Connection workload"),
      h("p", { class: "muted" }, work.says),
      h("div", { id: "workload" }, table([
        { label: "Connection", cell: (r) => r.title },
        { label: "Reads", num: true, cell: (r) => `${r.complete_runs} of ${r.runs} complete` },
        { label: "Requests", num: true, cell: (r) => r.requests },
        { label: "Pages", num: true, cell: (r) => r.pages },
        { label: "Items read", num: true, cell: (r) => r.items_read },
        { label: "Kept", num: true, cell: (r) => r.items_kept },
        { label: "Refused", num: true, cell: (r) => r.items_rejected },
        { label: "Bytes read", num: true, cell: (r) => r.bytes_read },
        { label: "Last read", cell: (r) => when(r.last_run_at) },
      ], work.connectors, "No connection has read anything yet.")),
      h("p", { class: "muted small" }, `${count(work.events_stored, "record")} in this workspace's own history.`)] : null,

    checklist ? [h("h2", { id: "pilot-head" }, "Pilot preparation"),
      h("p", { class: "muted" }, checklist.statement),
      h("ul", { class: "checklist", id: "pilot-checklist" }, checklist.items.map((i) => h("li", { class: i.met ? "ok" : "medium" },
        tag(i.met ? "Shown in fixtures" : "Not shown", i.met ? "ok" : "medium"), " ", h("strong", {}, i.label), h("div", { class: "muted small" }, i.detail))))] : null,
  ];
  return { connections: [connections, rest], signals: signalPart };
}

async function viewSources(section) {
  const quiet = (promise) => promise.catch((error) => { if (error.status !== 403 && error.status !== 404) throw error; return null; });
  const [page, space, imports, covered, connectors, account, rules] = await Promise.all([get("/v1/agents", { limit: 1 }), workspace(), get("/v1/imports"),
    get("/v1/sources/coverage"), connectorSections(), quiet(extSetup.sourceAccount()), quiet(extSetup.dataRules())]);
  const collected = covered.sources.filter((s) => s.last_attempt);
  const history = imports.sources.flatMap((s) => s.imports.map((i) => ({ ...i, source: s.source.label })))
    .sort((a, b) => (a.collected_at < b.collected_at ? 1 : -1));
  const coverage = page.coverage;
  const missing = coverage.gaps.filter((g) => g.status === "not_connected");
  const parts = {
    sources: [
      account,
      h("details", { id: "sources-detail" }, h("summary", {}, "More about each source"),
        table([
          { label: "Source", cell: (s) => flaggedName(s.label) },
          { label: "State", cell: (s) => [tag(SOURCE[s.status] || words(s.status), s.status === "fresh" ? "ok" : "medium"),
            s.expected_partitions.length ? h("div", { class: "muted small" }, `Parts reported: ${s.observed_partitions.length} of ${s.expected_partitions.length}`, s.expected_partitions.filter((x) => !s.observed_partitions.includes(x)).length ? ` · missing ${s.expected_partitions.filter((x) => !s.observed_partitions.includes(x)).join(", ")}` : "") : null] },
          { label: "Can tell us", cell: (s) => s.capabilities.map(words).join(", ") },
          { label: "Last complete", cell: (s) => when(s.last_success_at) },
          { label: "Expected every", cell: (s) => count(Math.round(s.freshness_seconds / 86400), "day") },
          { label: "Rows set aside", num: true, cell: (s) => s.quarantined_rows },
          { label: "Read through", cell: (s) => h("span", { class: "mono small" }, s.connector) },
        ], coverage.scopes, "No source is expected yet.")),
      missing.length ? [h("h2", {}, "Expected and not connected"), h("ul", { class: "unknowns" }, missing.map((g) => h("li", {}, flaggedName(g.boundary), ` (looked after by ${g.owner}). Nothing is known about it, and no count here includes it.`)))] : null,
      h("div", { class: "card", id: "notifications-card" },
        h("h3", {}, "Notifications"),
        h("p", { class: "muted" }, "Where this workspace asks for attention outside DeputyGuard, and what each route took. Simulated in this build."),
        h("a", { class: "next quiet", id: "notifications-link", href: link("/notifications") }, "Notification routes and deliveries")),
    ],
    connections: [
      connectors ? connectors.connections : h("p", { class: "empty", id: "no-connections" }, "This sign-in cannot see connections."),
      collected.length ? [h("h2", {}, "Sources read by collection"),
        h("p", { class: "muted" }, "Sources DeputyGuard reads itself, read-only, from an approved address. A source it could not read to the end is marked incomplete, and an incomplete read clears nothing that was found before."),
        table([
          { label: "Source", cell: (s) => [flaggedName(s.label), h("div", { class: "muted small" }, `May tell us: ${s.permitted.join(", ")}`)] },
          { label: "Last attempt", cell: (s) => [tag(s.last_attempt.complete ? "Complete" : "Incomplete", s.last_attempt.complete ? "ok" : "medium"), ` ${when(s.last_attempt.at)}`,
            s.last_attempt.reasons.length ? h("div", { class: "muted small" }, s.last_attempt.reasons.map((r) => RUN_REASON[r] || words(r)).join("; ")) : null,
            s.last_attempt.pages_expected ? h("div", { class: "muted small" }, `${s.last_attempt.pages_received} of ${s.last_attempt.pages_expected} pages read`) : null] },
          { label: "Complete up to", cell: (s) => when(s.last_complete_at) },
          { label: "Items", cell: (s) => `${s.last_attempt.items_received} read, ${s.last_attempt.items_rejected} refused` },
          { label: "What the server says of itself", cell: (s) => (s.server ? [flaggedName(`${s.server.name}${s.server.version ? ` ${s.server.version}` : ""}`),
            h("div", { class: "muted small" }, `${count(s.server.tools_advertised, "tool")} advertised, ${s.server.tools_bound} bound to a deployment`),
            s.server.resource ? h("div", { class: "muted small mono" }, s.server.resource) : null] : "") },
          { label: "Not joined", cell: (s) => (s.unresolved.length ? s.unresolved.map((u) => h("div", {}, h("strong", {}, flaggedName(u.name || u.item)), h("div", { class: "muted small" }, u.says))) : "") },
        ], collected),
        collected.some((s) => s.note) ? h("p", { class: "muted", id: "tools-note" }, collected.find((s) => s.note).note) : null] : null,
    ],
    signals: connectors ? connectors.signals : null,
    plan: [
      h("h2", {}, "Plan"),
      planCard(space.plan),
      extSetup.comparePlans("compare-plans"),
      h("h2", {}, "Planned, not in this build"),
      planned([["Sign-in", "the sign-ins here are local stand-ins, not authentication."], ["Billing", "plans are sample records changed with a local command; nothing is charged."],
        ["Imports and reads that start by themselves", "every import is one you start, and a read schedule only says when a read is due: a person asks for what is due."],
        ["A sign-in for owners", "an owner's answer is recorded by a workspace member on their behalf, and the record names that member."],
        ["Granting access", "an approved request grants nothing. Only a source's own listing shows what is in place."],
        ["Notifications outside this build", "routes are simulated: nothing is emailed or posted anywhere. What needs someone is on the Workbench."],
        ["Live connections", "every source is a file you import or a scripted fixture on this computer. No named customer system is connected, and none can be from here."]]),
    ],
    rules: rules ? [h("h2", {}, "Data rules"), rules] : null,
    imports: [
      h("h2", {}, "Files"),
      h("div", { class: "card" },
        h("p", {}, space.imports.allowed
          ? "A file is read in this browser first. It is sent to this workspace only when you press Import, and only its recognized columns."
          : "A file is read in this browser and is not sent. A sample sign-in cannot import; a local operator imports into their own workspace."),
        h("a", { class: "next quiet", href: link("/add") }, space.imports.allowed ? "Add your lists" : "See how lists are added")),
      history.length ? [h("h2", {}, "Imports"),
        table([
          { label: "Source", cell: (i) => flaggedName(i.source) },
          { label: "Collected", cell: (i) => when(i.collected_at) },
          { label: "Received", cell: (i) => when(i.received_at) },
          { label: "State", cell: (i) => [tag(i.complete ? "Complete" : "Incomplete", i.complete ? "ok" : "medium"), i.baseline ? tag("First import", "plain") : null,
            i.reason_codes.length ? h("div", { class: "muted small" }, i.reason_codes.map((r) => IMPORT_REASON[r] || cap(words(r))).join(" ")) : null] },
          { label: "Rows", num: true, cell: (i) => i.rows },
          { label: "In this workspace", cell: (i) => (i.coverage ? `${i.coverage.kept} of ${i.coverage.in_file} ${i.coverage.measure === "devices" ? "computers" : i.coverage.measure === "assets" ? "systems" : words(i.coverage.measure)}` : "") },
        ], history.slice(0, 40)),
        history.length > 40 ? h("p", { class: "muted small" }, `Showing the 40 newest of ${history.length} imports.`) : null]
        : h("p", { class: "empty" }, "Nothing has been imported yet."),
    ],
  };
  const count_ = account ? null : `${coverage.boundaries.fresh} of ${coverage.boundaries.expected} expected sources are connected and current.`;
  return h("div", {},
    head("Settings", count_ || "Where this workspace's information comes from, what is connected, the plan, and the rules for what is kept."),
    extSetup.settingsSections(section, parts));
}
// Why an import is marked incomplete, in a sentence.
const IMPORT_REASON = {
  watermark_lag: "No complete import arrived inside the time this source is expected to refresh.", declared_incomplete: "Marked as not being the whole list.",
  row_count_mismatch: "It held a different number of rows than it said it would.", partition_missing: "A part that is expected was not in it.",
  rows_quarantined: "Some rows could not be read and were set aside.", sentinel_missing: "It did not carry its closing marker, so it may have been cut short.",
};

function planCard(plan) {
  const l = plan.limits;
  const u = plan.usage;
  const people = (n) => `${n} ${n === 1 ? "person" : "people"}`;
  const yes = (feature) => (plan.includes[feature] ? "included" : "not included");
  return h("div", { class: "card", id: "plan" },
    h("p", {}, h("strong", {}, `${plan.edition} plan. `), plan.note),
    h("p", {}, l.managed_devices === null
      ? "This plan sets no limit on computers, automations or agents, inventory lists or people."
      : `This plan covers ${l.managed_devices} computers, ${l.tracked_agents} automations or agents, ${count(l.inventory_sources, "inventory list")} and ${people(l.technicians)}. A file above a limit is never cut short: you choose what to keep. An application summary with counts only is not an inventory list for this limit.`),
    h("p", { class: "muted" }, `In this workspace now: ${count(u.managed_devices, "computer")}, ${count(u.tracked_agents, "automation or agent", "automations or agents")}, ${count(u.inventory_sources, "inventory list")}, ${people(u.technicians)}.`),
    h("p", { class: "muted" }, `Groups: ${yes("groups")}. Weekly digest: ${yes("digest")}. MCP reads of your own workspace: ${yes("mcp_reads")}. Access requests and approvals: ${yes("approvals")}.`),
    plan.notices.length ? h("ul", { class: "unknowns" }, plan.notices.map((n) => h("li", {}, n))) : null,
    plan.history.length > 1 ? h("p", { class: "muted small" }, `Plan history: ${plan.history.map((x) => `${x.edition} from ${day(x.at)}`).join(", ")}.`) : null,
    h("p", { class: "muted small" }, "Plans are sample records. They change only through a command run on this computer, never through this page. This build has no billing, and no plan hides a warning, a source gap or an export."));
}

// --- browser-local file preview ----------------------------------------------------------------

function previewPanel(preview, canImport) {
  const { name, parsed, detected, mapped, summary, time, modified } = preview;
  if (preview.blank) {
    return h("div", { class: "error" }, h("strong", {}, "This file is empty. "), "There is no heading row and no data to read. Nothing was sent.");
  }
  if (!detected.format) {
    return h("div", { class: "error" }, h("strong", {}, "This file does not fit a format this build reads. "),
      detected.candidates ? `It could be more than one kind of list (${detected.candidates.map(words).join(" or ")}), and its columns do not say which. Add it on the Add information page, where you can say what it is.`
        : detected.missing.length ? `The closest is "${words(detected.closest)}", which also needs: ${detected.missing.map(words).join(", ")}.` : "No column matches a layout listed below.",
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
        summary.devices !== null ? h("div", {}, h("dt", {}, "Computers named"), h("dd", { class: "num" }, summary.devices)) : null,
        summary.people !== null ? h("div", {}, h("dt", {}, "People"), h("dd", { class: "num" }, summary.people)) : null,
        summary.assets !== null ? h("div", {}, h("dt", {}, "Systems"), h("dd", { class: "num" }, summary.assets)) : null,
        summary.jobs !== null && summary.jobs !== undefined ? h("div", {}, h("dt", {}, "Jobs"), h("dd", { class: "num" }, summary.jobs)) : null,
        summary.resources !== null ? h("div", {}, h("dt", {}, "Resources"), h("dd", { class: "num" }, summary.resources)) : null,
        summary.grain === "device" || summary.grain === "aggregate" ? h("div", {}, h("dt", {}, "AI-capable products"), h("dd", { class: "num" }, summary.aiProducts)) : null,
        h("div", {}, h("dt", {}, "Source time"), h("dd", {}, timeText))),
      parsed.truncated ? h("p", { class: "warning" }, "The file has more rows than this build reads at once. Only the first 5000 are shown, so this is not a complete list.") : null,
      h("ul", { class: "unknowns" }, summary.notes.map((n) => h("li", {}, n)))),

    h("div", { class: "card" },
      h("h3", {}, "Recognized columns"),
      table([{ label: "Field", cell: (f) => f.label }, { label: "Read from column", cell: (f) => f.column || (f.worked ? "Not in this file: worked out from the name" : h("span", { class: "muted" }, f.required ? "Missing" : "Not in this file")) }],
        [...format.fields.map((f) => ({ label: f.label, required: f.required, column: detected.mapping[f.name], worked: Boolean(mapped.derived && mapped.derived[f.name]) })),
          { label: "Source time", required: false, column: time.column }]),
      h("h3", {}, "Ignored fields"),
      ignored.length
        ? h("p", {}, `Not read into this preview: ${ignored.join(", ")}.`)
        : h("p", { class: "muted" }, "Every column in the file was recognized.")),

    mapped.errors.length || mapped.warnings.length ? h("div", { class: "card" },
      h("h3", {}, "Rejected rows"),
      table([
        { label: "Row", num: true, cell: (e) => e.row },
        { label: "Why", cell: (e) => ({ missing: "A required value is missing", invalid: "A value could not be read", unrecognised_value: "A value was not recognized; the row is kept without it",
          same_name: "Another row has exactly the same name, and with no key or staff number the two cannot be told apart" }[e.reason] || words(e.reason)) },
        { label: "Fields", cell: (e) => e.fields.map(words).join(", ") },
      ], [...mapped.errors, ...mapped.warnings].slice(0, 40)),
      mapped.errors.length + mapped.warnings.length > 40 ? h("p", { class: "muted small" }, "More rows have problems than are listed here.") : null) : null,

    summary.products.length ? h("div", { class: "card" },
      h("h3", {}, "Products in this file"),
      table([
        { label: "Product", cell: (p) => flaggedName(p.name) },
        { label: "Catalog", cell: (p) => (p.aiCapable ? tag("AI capable") : p.match === "ambiguous" ? tag("Unclear match", "plain") : "") },
        { label: summary.grain === "device" ? "Devices" : "Reported devices", num: true, cell: (p) => (summary.grain === "device" ? p.devices : p.reportedDevices) },
        { label: "Teams", cell: (p) => Object.entries(p.teams).map(([team, n]) => `${team} ${n}`).join(", ") },
      ], summary.products)) : null,

    h("p", { class: "muted small" }, canImport
      ? "Nothing has left this browser. Rows are sent only when you press Import."
      : "Nothing has left this browser. A sample sign-in cannot import, so a previewed file is not sent or saved."));
}

function importResult(r) {
  const rejected = Object.values(r.rejected).reduce((a, b) => a + b, 0);
  return h("div", { class: r.complete ? "card" : "warning" },
    h("p", { id: "import-says" }, h("strong", {}, r.status === "replayed" ? "Already imported. " : "Imported. "),
      r.says || (r.status === "replayed" ? "This file was imported before, so nothing was added." : `Stored in "${r.source.label}".`)),
    r.coverage ? h("p", {}, r.coverage.statement) : null,
    h("p", { class: "muted" }, r.note),
    rejected ? h("p", {}, `${count(rejected, "row")} rejected by the server. Field names only are kept; the values are not stored.`) : null,
    h("p", {}, h("a", { class: "next", href: link("/today") }, "Open the workbench")));
}

// Above a plan limit nothing is stored until the operator names what to keep. Nothing is preselected
// except what the workspace already holds, which has to stay.
function chooser(limit, preview, run) {
  const devices = limit.name === "managed_devices";
  const field = devices ? "device_id" : "asset_key";
  const noun = devices ? "computer" : "system";
  const items = new Map();
  const called = new Map();
  for (const row of preview.mapped.rows) {
    if (!items.has(row[field])) items.set(row[field], devices ? (row.team || NO_TEAM) : (row.name || ""));
    if (devices && !called.has(row.device_id) && (row.device_name || row.user)) called.set(row.device_id, [row.device_name, row.user].filter(Boolean).join(", used by "));
  }
  const keep = new Set(limit.must_keep);
  const boxes = [];
  const tally = h("p", { id: "subset-count", role: "status" });
  const go = h("button", { type: "button", class: "primary", id: "import-subset", hidden: true }, `Import the chosen ${noun}s`);
  const chosen = () => boxes.filter((b) => b.checked).map((b) => b.value);
  const update = () => {
    const picked = chosen();
    const extra = picked.filter((id) => !keep.has(id)).length;
    const dropped = devices ? [...keep].filter((id) => !picked.includes(id)).length : 0;
    tally.textContent = `Chosen: ${picked.length} of ${items.size} in the file. Room for ${limit.room} beyond the ${keep.size} already in this workspace.`
      + (extra > limit.room ? ` That is ${extra - limit.room} too many.` : "")
      + (dropped ? ` ${count(dropped, noun)} already in this workspace must stay ticked.` : "");
    go.hidden = !(picked.length > 0 && extra <= limit.room && !dropped);
  };
  let n = 0;
  const rows = [...items].map(([id, note]) => {
    n += 1;
    const box = h("input", { type: "checkbox", value: id, id: `pick-${n}`, checked: keep.has(id), "data-group": note });
    box.addEventListener("change", update);
    boxes.push(box);
    return h("label", { for: `pick-${n}` }, box, called.has(id) ? [" ", flaggedName(called.get(id)), h("span", { class: "muted small mono" }, ` ${id}`)] : ` ${extSetup.keyWords(id) === id ? id : (note || id)}`,
      note && (called.has(id) || extSetup.keyWords(id) === id) ? h("span", { class: "muted small" }, ` · ${note}`) : null, keep.has(id) ? h("span", { class: "muted small" }, " · already here") : null);
  });
  const teams = devices ? [...new Set(items.values())].sort() : [];
  const quick = teams.map((team) => {
    const size = [...items.values()].filter((t) => t === team).length;
    const button = h("button", { type: "button" }, `Tick ${team} (${size})`);
    button.addEventListener("click", () => {
      for (const box of boxes) if (box.getAttribute("data-group") === team) box.checked = true;
      update();
    });
    return button;
  });
  go.addEventListener("click", () => run({ [devices ? "devices" : "assets"]: chosen() }));
  update();
  return h("div", { class: "warning", id: "subset-chooser", "data-in-file": limit.in_file, "data-limit": limit.limit },
    h("p", {}, h("strong", {}, `This file names ${limit.in_file} ${noun}s and the ${limit.plan} plan covers ${limit.limit}. `),
      `Nothing has been stored. Tick the ${noun}s to keep in this workspace. The rest are left out and will be reported as not assessed, never as clean.`),
    quick.length ? h("div", { class: "row" }, quick) : null,
    h("div", { class: "picklist" }, rows), tally, h("div", { class: "row" }, go));
}

function importCard(preview, space, formats) {
  if (preview.blank || !preview.detected.format) return null;
  const offered = space.imports.sources.find((s) => s.format === preview.detected.format.id);
  if (!offered || !preview.mapped.rows.length) return null;
  // The export date comes from the file when it names one. Otherwise the operator states it: the field
  // starts at the day the file was last changed, never later than the server's own date, and can be edited.
  const latest = space.as_of.slice(0, 10);
  const named = preview.time.newest;
  const date = h("input", { type: "date", id: "export-date", max: latest, value: preview.modified > latest ? latest : preview.modified });
  const collectedAt = () => `${named || date.value}T00:00:00Z`;
  const partial = preview.mapped.errors.length > 0 || preview.parsed.truncated;
  const result = h("div", { id: "import-result", class: "stack", role: "status", "aria-live": "polite" });
  const run = async (subset) => {
    if (!named && !/^\d{4}-\d{2}-\d{2}$/.test(date.value)) {
      result.replaceChildren(h("p", { class: "error" }, "Enter the date this file was exported. Nothing was sent."));
      return;
    }
    const body = buildImportRequest({ source: offered.source, format: offered.format, collectedAt: collectedAt(), rows: preview.mapped.rows }, formats);
    if (partial) body.complete = false;
    if (subset) body.subset = subset;
    result.replaceChildren(h("p", { class: "muted" }, "Importing."));
    try {
      result.replaceChildren(importResult(await send("/v1/imports", body)));
    } catch (error) {
      const limit = error.data && error.data.limit;
      // Something can be chosen when there is room, or when the file repeats what is already kept. When what
      // must be kept is itself above the limit, no choice can succeed, so the server's explanation is shown.
      const choosable = limit && (limit.name === "managed_devices" || limit.name === "tracked_agents")
        && (limit.room > 0 || limit.must_keep.length > 0)
        && !(limit.name === "managed_devices" && limit.must_keep.length > limit.limit);
      result.replaceChildren(choosable ? chooser(limit, preview, run)
        : h("div", { class: "error" }, h("strong", {}, "Not imported. "), error.message));
    }
  };
  const button = h("button", { type: "button", class: "primary", id: "import-file" }, `Import ${count(preview.mapped.rows.length, "row")}`);
  button.addEventListener("click", () => run(null));
  // A file above a plan limit says so here, before Import is pressed, and what pressing it will do.
  const lim = space.plan.limits;
  const sum = preview.summary;
  const over = offered.format === "device_software" && lim.managed_devices !== null && sum.devices > lim.managed_devices
    ? [sum.devices, "computers", lim.managed_devices]
    : offered.format === "asset_register" && lim.tracked_agents !== null && sum.assets > lim.tracked_agents ? [sum.assets, "systems", lim.tracked_agents] : null;
  return h("div", { class: "card", id: "import-card" },
    h("h3", {}, `Import into ${space.workspace.label}`),
    h("p", { class: "muted" }, named
      ? `Goes to "${offered.label}" as collected on ${named}, the newest date in the file's ${preview.time.column} column. Only the recognized columns are sent. Importing the same file again adds nothing.`
      : `Goes to "${offered.label}". Only the recognized columns are sent. Importing the same file again adds nothing.`),
    named ? null : h("div", { class: "field" },
      h("label", { for: "export-date" }, "This file names no export date, so the day it was last changed is used. Change it if the list describes another day."), date),
    over ? h("div", { class: "warning", id: "over-limit" }, h("strong", {}, `This file names ${over[0]} ${over[1]} and the ${space.plan.edition} plan covers ${over[2]}. `),
      `Pressing Import stores nothing yet: it asks which ${over[1]} to keep. The rest are left out and show as not assessed, never as clear.`, extSetup.comparePlans("compare-plans-preview")) : null,
    partial ? h("p", { class: "warning" }, "Some rows could not be read and are not sent, so this import is recorded as incomplete and nothing is concluded from what is missing.") : null,
    h("div", { class: "row" }, button), result);
}

async function viewPreview() {
  const [{ formats, catalog }, space, guides] = await Promise.all([statics(), workspace().catch(() => null), extSetup.loadGuides().catch(() => null)]);
  const canImport = Boolean(space && space.imports.allowed);
  // Owners named without a staff number are matched by name only where the staff list itself is kept by name.
  const peopleByName = canImport ? await staffByName() : false;
  const output = h("div", { class: "stack", id: "preview-output", role: "status", "aria-live": "polite" });
  const importing = h("div", { class: "stack", id: "import-area" });
  const input = h("input", { type: "file", id: "file", accept: ".csv,text/csv" });
  const clear = h("button", { type: "button", id: "clear-preview" }, "Clear preview");
  const show = () => {
    output.replaceChildren(state.preview ? previewPanel(state.preview, canImport) : "");
    importing.replaceChildren(state.preview && canImport ? (importCard(state.preview, space, formats) || "") : "");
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
      const mapped = detected.format ? mapRows(parsed, detected.format, detected.mapping, { peopleByName }) : { rows: [], errors: [], warnings: [] };
      const summary = detected.format ? summarize(detected.format, mapped.rows, catalog) : null;
      const time = detected.format ? sourceTime(parsed, detected.format, Date.now()) : null;
      state.preview = { name: file.name, parsed, detected, mapped, summary, time, modified };
    }
    show();
  });
  show();
  return h("div", {},
    head(canImport ? "Check and import one file" : "Preview a file before adding it",
      canImport ? "Reading, column matching and grouping happen in this browser. Nothing is sent until you press Import."
        : "Reading, column matching and grouping happen in this browser. The file is not sent and not saved."),
    canImport ? h("p", { class: "muted", id: "one-file-note" }, "This page takes one file and shows the column matching in full. ",
      h("a", { href: link("/add") }, "Add every list at once"), " to see what the plan holds before anything is imported.") : null,
    space === null ? h("p", { class: "warning" }, "This sign-in has no workspace yet, so a file can be previewed and not saved. ",
      h("a", { href: link("/today") }, "Create a workspace"), " to import it.") : null,
    h("div", { class: "filebox" },
      h("div", { class: "field" }, h("label", { for: "file" }, "A CSV file: a staff list, computers and their software, an application summary, your own list of automations and agents, an access list, a registry export, a scheduler export or an agent platform export"), input),
      h("div", { class: "row" }, clear, h("span", { class: "muted small" }, "Clear preview forgets the file. Changing the sign-in or reloading does the same."))),
    h("h2", {}, "Preview"),
    output,
    importing,
    h("h2", {}, "The layouts this build reads"),
    h("p", { class: "muted small" }, "Column headings are matched loosely (for example Device, Hostname or Computer name). Each layout below has the steps to get the file, a request you can send and a sample file to download."),
    formats.map((format) => h("details", { class: "card section", id: `layout-${format.id}` },
      h("summary", {}, format.label, h("span", { class: "hint" }, format.says)),
      table([{ label: "Column", cell: (f) => f.label }, { label: "Needed", cell: (f) => (f.required ? (f.derive ? "Yes, or worked out from the name" : "Yes") : "Optional") },
        { label: "Headings we recognise", cell: (f) => (f.synonyms || []).slice(0, 5).join(", ") }], format.fields),
      guides ? extSetup.guideFor(format.id, guides) : null)));
}

// Whether this workspace's staff list tells people apart by name, having no staff numbers.
async function staffByName() {
  const page = await get("/v1/owners").catch(() => null);
  return Boolean(page && page.owners.length && page.owners.every((p) => String(p.person_id).startsWith("name-")));
}

// --- adding lists: every file at once, one review, one Import --------------------------------------
// Files are read in this browser. The review below is the list of what was read; nothing is sent until
// Import is pressed, and anything a plan cannot hold is shown, with a choice to make, before that.

const LISTS = [
  { format: "roster", name: "Staff list", why: "so that owners are real people", unit: ["person", "people"],
    from: "Your HR or payroll system, or the directory your sign-ins come from. Export the people as a CSV file." },
  { format: "device_software", name: "Computers and their software", why: "finds AI apps on each computer", unit: ["computer", "computers"],
    from: "Your device management tool. Export its installed-software report as CSV: one row for each app on each computer." },
  { format: "aggregate_apps", name: "Application summary", why: "AI apps with a count of computers, naming no computer", unit: ["application", "applications"],
    from: "Your software or licence dashboard. Export the list of applications with how many computers each is on." },
  { format: "asset_register", name: "Automations and agents you know about", why: "the list you keep yourself", unit: ["automation or agent", "automations or agents"],
    from: "Any list you already keep of scripts, flows, bots and agents. A spreadsheet saved as CSV is enough." },
  { format: "access_grants", name: "Access list", why: "what each one can read, change or send", unit: ["system with access", "systems with access"],
    from: "The system that grants access, such as your file storage or identity admin page. Export what has access to what." },
  { format: "model_registry", name: "Registry export", why: "systems a model or AI registry lists, kept apart from your own list", unit: ["system", "systems"],
    from: "The registry or catalogue where models and AI systems are recorded, if you keep one. Export its entries as CSV." },
  { format: "scheduler_jobs", name: "Scheduled jobs", why: "what starts each automation on a timer", unit: ["system with a job", "systems with a job"],
    from: "The scheduler that runs your scripts and jobs. Export the list of jobs, with what each one runs as." },
  { format: "platform_agents", name: "Agents built on a platform", why: "agents and flows made in a low-code or assistant builder", unit: ["agent", "agents"],
    from: "The admin page of the platform where people build agents or flows. Export the list of what has been built." },
];
// The lists that name AI apps. Only a computer list counts against the plan's limit on inventory lists.
const AI_LISTS = ["device_software", "aggregate_apps"];
// Lists whose owners can be matched by name where the staff list has no staff numbers.
const NAMED_OWNERS = ["asset_register", "model_registry", "platform_agents"];

// One file read as one kind of list. Used when the kind is worked out, and when a person says what it is.
function entryOf(file, format, fit, catalog, options) {
  const mapped = mapRows(file.parsed, format, fit.mapping, options);
  if (!mapped.rows.length) return { name: file.name, problem: mapped.errors.some((e) => e.reason === "same_name")
    ? "Every row shares its name with another row, and with no key or staff number they cannot be told apart." : "No row in this file could be read." };
  const time = sourceTime(file.parsed, format, Date.now());
  return { name: file.name, format: format.id, parsed: file.parsed, detected: { format, ...fit }, mapped, summary: summarize(format, mapped.rows, catalog), time,
    modified: file.modified, date: null, byName: Boolean(options && options.peopleByName) };
}

async function readList(file, formats, catalog, options) {
  if (file.size > FILE_LIMIT) return { name: file.name, problem: "This file is larger than this build reads (5 MB). It was not read." };
  const text = await file.text();
  const parsed = parseCsv(text);
  if (text.trim() === "" || parsed.headers.every((header) => header === "")) return { name: file.name, problem: "This file is empty." };
  const detected = detectFormat(parsed.headers, formats);
  const held = { name: file.name, parsed, modified: new Date(file.lastModified).toISOString().slice(0, 10) };
  // A file whose columns do not say what it is can still be read once a person says what it is.
  if (!detected.format) return { ...held, askKind: true, candidates: detected.candidates || (detected.closest ? [detected.closest] : []), picked: {},
    problem: `We could not tell what this is. Its columns are: ${parsed.headers.filter(Boolean).slice(0, 8).join(", ")}.` };
  return entryOf(held, detected.format, detected, catalog, options);
}

// How many of each thing a list names, in the words of the checklist.
function listCount(entry) {
  const m = entry.summary;
  if (entry.format === "roster") return m.people;
  if (entry.format === "device_software") return m.devices;
  if (entry.format === "aggregate_apps") return m.products.length;
  return m.assets;
}

// Which computers hold the most AI apps: the ones worth keeping when a plan cannot hold them all.
function mostAi(entry, catalog, room) {
  const score = new Map();
  for (const row of entry.mapped.rows) {
    if (!score.has(row.device_id)) score.set(row.device_id, 0);
    if (matchProduct(catalog, row.product, row.publisher || null).aiCapable) score.set(row.device_id, score.get(row.device_id) + 1);
  }
  return [...score].sort((a, b) => b[1] - a[1] || String(a[0]).localeCompare(String(b[0]))).slice(0, room).map(([id]) => id);
}

async function viewAdd() {
  const [{ formats, catalog }, space, today, guides] = await Promise.all([statics(), workspace(), get("/v1/findings"), extSetup.loadGuides().catch(() => null)]);
  if (!space.imports.allowed) {
    return h("div", {}, head("Add information", "Lists are added by the person who runs a workspace."),
      h("div", { class: "card" }, h("p", {}, space.workspace.synthetic
        ? "This is a read-only sample, so nothing can be added to it. A file can still be checked in this browser: it is read here and is not sent or saved."
        : "This sign-in reads and records in this workspace and does not add lists to it. Its IT operator does."),
      h("p", {}, h("a", { class: "next quiet", href: link("/preview") }, "Check one file in this browser"))),
      guides ? [h("h2", {}, "Where each list comes from"),
        h("p", { class: "muted" }, "The lists a workspace takes, with the steps to get each one, a request you can send to whoever has it and a sample file."),
        LISTS.map((list) => h("details", { class: "card section", id: `where-${list.format}` }, h("summary", {}, list.name, h("span", { class: "hint" }, list.why)),
          h("p", { class: "muted" }, list.from), extSetup.guideFor(list.format, guides)))] : null);
  }
  if (!state.adding || state.adding.space !== space.workspace.id) state.adding = { space: space.workspace.id, entries: [], unknown: [], keep: {}, running: false };
  const adding = state.adding;
  const limits = space.plan.limits;
  const usage = space.plan.usage;
  const offered = (format) => space.imports.sources.find((src) => src.format === format);
  const first = usage.inventory_sources === 0 && today.summary.last_import_at === null;
  const heldByName = await staffByName();
  const typed = await extSetup.typedForms();
  // Owners are matched by name only where the staff list tells people apart by name: the one here, or the one being added.
  const byNameNow = () => heldByName || adding.entries.some((e) => e.format === "roster" && e.summary.byName > 0);

  const board = h("div", { id: "add-board" });
  const draw = () => {
    // A list that names its owners is read again when it becomes known whether people are told apart by name.
    adding.entries = adding.entries.map((e) => (NAMED_OWNERS.includes(e.format) && e.byName !== byNameNow()
      ? entryOf({ name: e.name, parsed: e.parsed, modified: e.modified }, e.detected.format, e.detected, catalog, { peopleByName: byNameNow() }) : e)).filter((e) => !e.problem);
    const by = new Map(adding.entries.map((e) => [e.format, e]));
    const has = (f) => by.has(f);

    // A plan that keeps one inventory list keeps one computer list. An application summary holds counts only,
    // names no computer, and is kept beside it: nothing has to be chosen between the two.
    // More computers or systems than the plan covers: which to keep.
    const fits = [];
    const devices = by.get("device_software");
    if (devices && limits.managed_devices !== null && devices.summary.devices > limits.managed_devices - (first ? 0 : usage.managed_devices) && devices.summary.devices > limits.managed_devices) {
      fits.push({ key: "devices", entry: devices, noun: "computer", inFile: devices.summary.devices, room: limits.managed_devices, field: "device_id" });
    }
    const register = by.get("asset_register");
    if (register && limits.tracked_agents !== null && register.summary.assets > limits.tracked_agents) {
      fits.push({ key: "assets", entry: register, noun: "system", inFile: register.summary.assets, room: limits.tracked_agents, field: "asset_key" });
    }
    const subsetOf = (fit) => {
      const pick = adding.keep[fit.key];
      if (!pick) return null;
      const ids = [...new Set(fit.entry.mapped.rows.map((r) => r[fit.field]))];
      if (pick.how === "most") return mostAi(fit.entry, catalog, fit.room);
      if (pick.how === "first") return ids.slice(0, fit.room);
      if (pick.how === "teams") return [...new Set(fit.entry.mapped.rows.filter((r) => pick.teams.includes(r.team || "No team recorded")).map((r) => r[fit.field]))];
      return pick.ids || [];
    };
    const fitReady = (fit) => { const ids = subsetOf(fit); return ids !== null && ids.length > 0 && ids.length <= fit.room; };

    const sending = adding.entries;
    const waitingOn = fits.filter((f) => !fitReady(f)).map((f) => `which ${f.noun}s to keep`);

    // The sentence that builds up as files are read.
    const parts = [];
    if (has("device_software")) parts.push(count(by.get("device_software").summary.devices, "computer"));
    if (has("roster")) parts.push(`${by.get("roster").summary.people} ${by.get("roster").summary.people === 1 ? "person" : "people"}`);
    if (has("asset_register")) parts.push(count(by.get("asset_register").summary.assets, "automation"));
    const counted = AI_LISTS.filter((f) => has(f));
    const ai = Math.max(0, ...counted.map((f) => by.get(f).summary.aiProducts));
    if (counted.length) parts.push(count(ai, "AI tool"));
    if (has("access_grants")) parts.push(`access for ${count(by.get("access_grants").summary.assets, "system")}`);
    for (const [f, noun] of [["model_registry", "system in a registry"], ["platform_agents", "agent on a platform"], ["scheduler_jobs", "system with a scheduled job"]]) {
      if (has(f)) parts.push(count(by.get(f).summary.assets, noun, noun.replace(/^(system|agent)/, "$1s")));
    }

    const dated = (e) => (e.date || e.time.newest || (e.modified > space.as_of.slice(0, 10) ? space.as_of.slice(0, 10) : e.modified));
    const row = (list) => {
      const e = by.get(list.format);
      const columns = formats.find((f) => f.id === list.format);
      const help = [
        h("details", { id: `where-${list.format}` }, h("summary", {}, "Where do I get this?"), h("p", { class: "muted" }, list.from), guides ? extSetup.guideFor(list.format, guides) : null),
        columns ? h("details", {}, h("summary", {}, "Columns we read"), table([
          { label: "Column", cell: (f) => f.label }, { label: "Needed", cell: (f) => (f.required ? (f.derive ? "Yes, or worked out from the name" : "Yes") : "Optional") },
          { label: "Headings we recognise", cell: (f) => (f.synonyms || []).slice(0, 5).join(", ") }], columns.fields)) : null,
      ];
      if (!e) return h("li", { id: `list-${list.format}` }, h("div", { class: "list-head" }, h("span", { class: "list-name" }, list.name), h("span", { class: "list-why" }, list.why), tag("Not added", "plain")), help);
      const n = listCount(e);
      const skipped = e.mapped.errors.length;
      const change = h("input", { type: "date", id: `date-${list.format}`, max: space.as_of.slice(0, 10), value: dated(e), "aria-label": `Date of ${list.name}` });
      change.addEventListener("change", () => { if (/^\d{4}-\d{2}-\d{2}$/.test(change.value)) { e.date = change.value; draw(); } });
      const remove = h("button", { type: "button", class: "quiet-button", id: `remove-${list.format}` }, "Remove");
      remove.addEventListener("click", () => { adding.entries = adding.entries.filter((x) => x !== e); draw(); });
      return h("li", { class: "added", id: `list-${list.format}` },
        h("div", { class: "list-head" }, h("span", { class: "list-name" }, list.name), tag("Added", "ok"), h("span", { class: "mono small" }, e.name)),
        h("div", { class: "list-state" }, `${n} ${n === 1 ? list.unit[0] : list.unit[1]} · dated ${dated(e)}, ${e.date ? "as you set it" : e.time.newest ? `from the file's ${e.time.column} column` : "the day the file was last changed"}`,
          skipped ? ` · ${count(skipped, "row")} could not be read and will not be sent` : ""),
        e.summary.byName ? h("p", { class: "muted small", id: `by-name-${list.format}` }, list.format === "roster"
          ? "This file has no staff numbers, so each person is identified by name. Two people with exactly the same name are left out, because they cannot be told apart."
          : "This file has no key column, so each system is identified by its name. Two rows with exactly the same name are left out.") : null,
        NAMED_OWNERS.includes(list.format) && e.mapped.derived && e.mapped.derived.owner_id ? h("p", { class: "muted small", id: `owners-by-name-${list.format}` },
          `${count(e.mapped.derived.owner_id, "owner")} matched to the staff list by name, because the staff list has no staff numbers.`) : null,
        e.mapped.errors.some((x) => x.reason === "same_name") ? h("p", { class: "warning small" }, `${count(e.mapped.errors.filter((x) => x.reason === "same_name").length, "row")} left out because another row has exactly the same name.`) : null,
        h("details", {}, h("summary", {}, "Details and date"),
          h("div", { class: "field" }, h("label", { for: `date-${list.format}` }, "The date this list describes"), change),
          h("p", { class: "muted small" }, `Columns matched: ${e.detected.format.fields.filter((f) => f.name in e.detected.mapping).map((f) => f.label).join(", ")}.`),
          e.summary.products && e.summary.products.some((p) => p.aiCapable) ? h("p", { class: "small" }, "AI apps named: ", e.summary.products.filter((p) => p.aiCapable).map((p, i) => [i ? ", " : "", flaggedName(p.name), ` (${p.devices === null ? p.reportedDevices : p.devices})`]), ".") : null),
        h("div", { class: "row" }, remove));
    };

    const fitCard = (fit) => {
      const pick = adding.keep[fit.key] || {};
      const set = (value) => { adding.keep[fit.key] = value; draw(); };
      const ids = [...new Set(fit.entry.mapped.rows.map((r) => r[fit.field]))];
      const option = (how, label, says, extra) => {
        const radio = h("input", { type: "radio", name: `keep-${fit.key}`, id: `keep-${fit.key}-${how}`, checked: pick.how === how });
        radio.addEventListener("change", () => set(how === "teams" ? { how, teams: [] } : how === "mine" ? { how, ids: [] } : { how }));
        return h("label", { class: "option", for: `keep-${fit.key}-${how}` }, radio, h("strong", {}, label), h("span", { class: "option-says" }, says), pick.how === how ? extra : null);
      };
      const teams = fit.key === "devices" ? [...new Set(fit.entry.mapped.rows.map((r) => r.team || "No team recorded"))].sort() : [];
      const size = (team) => new Set(fit.entry.mapped.rows.filter((r) => (r.team || "No team recorded") === team).map((r) => r.device_id)).size;
      const teamBoxes = pick.how === "teams" ? h("span", { class: "option-says" }, teams.map((team, i) => {
        const box = h("input", { type: "checkbox", id: `team-${i}`, checked: pick.teams.includes(team) });
        box.addEventListener("change", () => set({ how: "teams", teams: box.checked ? [...pick.teams, team] : pick.teams.filter((t) => t !== team) }));
        return h("label", { for: `team-${i}`, class: "row" }, box, `${team} (${size(team)})`);
      })) : null;
      const names = new Map(fit.entry.mapped.rows.map((r) => [r[fit.field], fit.key === "devices" ? (r.team || "") : (r.name || "")]));
      // A computer is shown by its name and main user where the list gives them, with the code beside it.
      const called = (id) => (fit.key === "devices" ? [fit.entry.summary.names[id], fit.entry.summary.users[id]].filter(Boolean).join(", used by ") : "");
      const mineBoxes = pick.how === "mine" ? h("span", { class: "option-says picklist" }, ids.map((id, i) => {
        const box = h("input", { type: "checkbox", id: `mine-${fit.key}-${i}`, checked: pick.ids.includes(id) });
        box.addEventListener("change", () => set({ how: "mine", ids: box.checked ? [...pick.ids, id] : pick.ids.filter((x) => x !== id) }));
        return h("label", { for: `mine-${fit.key}-${i}` }, box, called(id) ? [" ", flaggedName(called(id)), h("span", { class: "muted small mono" }, ` ${id}`)]
          : extSetup.keyWords(id) === id ? ` ${id}` : [" ", flaggedName(names.get(id) || id)],
          names.get(id) && (called(id) || extSetup.keyWords(id) === id) ? h("span", { class: "muted small" }, " · ", flaggedName(names.get(id))) : null);
      })) : null;
      const unnamed = fit.key === "devices" && !Object.keys(fit.entry.summary.names).length && !Object.keys(fit.entry.summary.users).length;
      const chosen = subsetOf(fit);
      const over = chosen && chosen.length > fit.room;
      return h("div", { class: "card", id: `fit-${fit.key}` },
        h("h3", {}, `${fit.inFile} ${fit.noun}s, and the ${space.plan.edition} plan covers ${fit.room}`),
        h("p", { class: "muted" }, "Nothing is cut short for you. Choose which to keep; nothing is stored until you press Import."),
        h("div", { class: "options", role: "radiogroup", "aria-label": `Which ${fit.noun}s to keep` },
          fit.key === "devices" ? option("most", `Keep the ${fit.room} with the most AI apps found`, "Worked out from this file, in this browser.") : option("first", `Keep the first ${fit.room} listed in the file`, "In the order the file lists them."),
          fit.key === "devices" && teams.length > 1 ? option("teams", "Choose by team", "Tick teams until they fit.", teamBoxes) : null,
          option("mine", `Choose the ${fit.noun}s myself`, unnamed ? "Tick each one to keep. This file gives only codes: add a column for the computer's name or its main user to see names here." : "Tick each one to keep.", mineBoxes)),
        chosen ? h("p", { class: over ? "error" : "verdict plain", id: `fit-${fit.key}-result`, role: "status" }, over
          ? `That is ${chosen.length}, which is ${chosen.length - fit.room} more than the plan covers.`
          : chosen.length ? `${count(chosen.length, fit.noun)} kept. ${count(fit.inFile - chosen.length, fit.noun)} will show as Not assessed, never as clear.` : "Nothing is chosen yet.") : null,
        extSetup.comparePlans(`compare-plans-${fit.key}`));
    };

    const status = h("p", { class: "muted small", id: "add-status", role: "status" });
    const go = h("button", { type: "button", class: "primary", id: "import-all" }, `Import into ${space.workspace.label}`);
    go.addEventListener("click", async () => {
      if (adding.running) return;
      adding.running = true;
      const results = [];
      for (const list of LISTS) {
        const e = sending.find((x) => x.format === list.format);
        if (!e) continue;
        status.textContent = `Importing ${list.name.toLowerCase()}.`;
        const body = buildImportRequest({ source: offered(e.format).source, format: e.format, collectedAt: `${dated(e)}T00:00:00Z`, rows: e.mapped.rows }, formats);
        if (e.mapped.errors.length > 0 || e.parsed.truncated) body.complete = false;
        const fit = fits.find((f) => f.entry === e);
        if (fit) body.subset = { [fit.key]: subsetOf(fit) };
        try {
          const made = await send("/v1/imports", body);
          results.push({ list: list.name, ok: true, stored: made.accepted, says: made.says || null, replayed: made.status === "replayed", coverage: made.coverage ? made.coverage.statement : null,
            kept: fit ? subsetOf(fit).length : null, inFile: fit ? fit.inFile : null, noun: fit ? fit.noun : null });
        } catch (error) {
          results.push({ list: list.name, ok: false, why: error.message });
        }
      }
      state.found = { space: space.workspace.id, results };
      state.adding = null;
      goTo("/today");
    });

    const unknown = adding.unknown.length ? h("ul", { class: "lists", id: "add-unknown" }, adding.unknown.map((u, i) => {
      const remove = h("button", { type: "button", id: `forget-${i}` }, "Remove");
      remove.addEventListener("click", () => { adding.unknown.splice(i, 1); draw(); });
      let say = null;
      if (u.askKind) {
        // "It is a…": the person names the kind, and then any column the page could not find by its heading.
        const format = u.as ? formats.find((f) => f.id === u.as) : null;
        const fit = format ? fitFormat(u.parsed.headers, format, u.picked) : null;
        const settle = () => {
          const f = formats.find((x) => x.id === u.as);
          const now = f ? fitFormat(u.parsed.headers, f, u.picked) : null;
          if (now && !now.missing.length) {
            const entry = entryOf(u, f, now, catalog, { peopleByName: byNameNow() });
            if (entry.problem) u.problem = entry.problem;
            else { adding.unknown.splice(i, 1); adding.entries = adding.entries.filter((e) => e.format !== entry.format); adding.entries.push(entry); }
          }
          draw();
        };
        const kind = h("select", { id: `kind-${i}` }, h("option", { value: "" }, "Choose what this file is"),
          LISTS.filter((l) => offered(l.format)).map((l) => h("option", { value: l.format, selected: u.as === l.format }, `${l.name}${u.candidates.includes(l.format) ? " (its columns fit)" : ""}`)));
        kind.addEventListener("change", () => { u.as = kind.value || null; u.picked = {}; settle(); });
        // A key that can be worked out from a name is not asked for while the name itself is still to be found.
        const ask = fit ? fit.missing.filter((name) => { const f = format.fields.find((x) => x.name === name); return !(f.derive && !f.derive.when && fit.missing.includes(f.derive.from)); }) : [];
        const columns = fit ? ask.map((name) => {
          const label = format.fields.find((f) => f.name === name).label;
          const pick = h("select", { id: `column-${i}-${name}` }, h("option", { value: "" }, "Choose a column"), fit.unmapped.filter(Boolean).map((header) => h("option", { value: header }, header)));
          pick.addEventListener("change", () => { if (pick.value) { u.picked = { ...u.picked, [name]: pick.value }; settle(); } });
          return field(`column-${i}-${name}`, `Which column holds: ${label}?`, pick);
        }) : null;
        say = h("div", { class: "it-is", id: `it-is-${i}` }, field(`kind-${i}`, "It is a…", kind),
          columns && columns.length ? [h("p", { class: "muted small" }, "This kind of list needs a column the page could not find by its heading. Say which column holds it."), h("div", { class: "row" }, columns)] : null,
          h("p", { class: "muted small" }, "Nothing is sent by choosing. The file is read again in this browser as the kind you say."));
      }
      return h("li", { class: "problem" }, h("div", { class: "list-head" }, h("span", { class: "list-name mono" }, u.name), tag("Not read", "high")), h("p", {}, u.problem), say, h("div", { class: "row" }, remove));
    })) : null;

    fill(board,
      parts.length ? h("p", { class: "display", id: "add-summary" }, `${parts.join(", ")}.`) : null,
      parts.length ? h("p", { class: "muted small" }, "Counted from the files below, in this browser. Nothing has been sent.") : null,
      h("ul", { class: "lists", id: "add-lists" }, LISTS.map(row)),
      unknown,
      fits.map(fitCard),
      adding.entries.length && limits.inventory_sources !== null && !fits.length
        ? h("p", { class: "muted small", id: "plan-fits" }, `Everything here fits the ${space.plan.edition} plan.`) : null,
      h("div", { class: "card", id: "add-go" }, sending.length && !waitingOn.length
        ? [h("p", {}, `Will be imported, in this order: ${LISTS.filter((l) => sending.some((e) => e.format === l.format)).map((l) => l.name.toLowerCase()).join(", ")}.`,
          has("roster") ? " Staff first, so that owners match." : ""),
          h("div", { class: "row" }, go, status),
          h("p", { class: "muted small" }, "Recorded in this workspace only. Importing the same file again adds nothing.")]
        : h("p", { class: "muted", id: "add-waiting" }, !adding.entries.length ? "Add at least one list above to continue. Any one is enough to start."
          : !sending.length ? "Nothing here can be imported on this plan. Remove a list or choose which to keep."
          : `Still needed before importing: ${list(waitingOn)}.`)));
  };

  const take = async (files) => {
    for (const file of files) {
      const entry = await readList(file, formats, catalog, { peopleByName: byNameNow() });
      if (entry.problem) { adding.unknown.push(entry); continue; }
      if (!offered(entry.format)) { adding.unknown.push({ name: entry.name, problem: "This kind of list is not one this workspace takes." }); continue; }
      adding.entries = adding.entries.filter((e) => e.format !== entry.format);
      adding.entries.push(entry);
    }
    draw();
  };
  const input = h("input", { type: "file", id: "add-files", multiple: true, accept: ".csv,text/csv" });
  input.addEventListener("change", async () => { await take([...input.files]); input.value = ""; });
  const zone = h("label", { class: "dropzone", id: "dropzone", for: "add-files" },
    h("strong", {}, "Drop your files here, all at once, or choose files."),
    h("span", { class: "muted" }, "CSV files. Read in this browser. Nothing is stored until you press Import."), input);
  zone.addEventListener("dragover", (event) => { event.preventDefault(); zone.classList.add("over"); });
  zone.addEventListener("dragleave", () => zone.classList.remove("over"));
  zone.addEventListener("drop", async (event) => { event.preventDefault(); zone.classList.remove("over"); if (event.dataTransfer) await take([...event.dataTransfer.files]); });
  draw();
  return h("div", { id: "add-lists-view" },
    head(first ? "Add your lists" : "Add information", "The lists you already have, in any order. The kind of each file is worked out for you."),
    first ? stepper(2) : null,
    zone, board, typed,
    limits.managed_devices !== null ? h("div", { class: "card", id: "add-plan" }, h("p", { class: "muted" },
      `The ${space.plan.edition} plan covers ${limits.managed_devices} computers, ${limits.tracked_agents} systems on your list, ${count(limits.inventory_sources, "computer list")} and ${count(limits.technicians, "person", "people")} who ${limits.technicians === 1 ? "runs" : "run"} the workspace. An application summary with counts only is kept beside the computer list and is not counted. A file above a limit is never cut short: you choose what to keep.`),
      extSetup.comparePlans("compare-plans-add")) : null,
    h("p", { class: "small" }, h("a", { id: "check-one", href: link("/preview") }, "Check one file on its own"), h("span", { class: "muted" }, " · the column matching in full, and importing a single file")));
}

// --- groups ------------------------------------------------------------------------------------

function memberLink(m) {
  const path = m.type === "asset" ? `/asset/${m.id}` : m.type === "application" ? `/product/${m.id}` : `/owners/${m.id}`;
  return m.id ? h("a", { href: link(path) }, flaggedName(m.name || m.id)) : flaggedName(m.name || "Unnamed");
}

// A group's rule in the words a person would use for it.
const GROUP_SUBJECT = { asset: ["system", "systems"], application: ["application", "applications"] };
const GROUP_FIELD = { type: "type", approval: "approval", lifecycle: "place in its life", risk: "risk", owner: "owner", finding: "open item on the Workbench", ai: "AI features", installed: "installed on a computer" };
const GROUP_VALUE = { not_on_roster: "no longer on the staff list", not_matched: "not matched to the staff list", name_only: "a name only", unassigned: "nobody named", roster_unavailable: "no staff list to check",
  on_leave: "on leave", departed: "has left", owner_missing: "owner missing", unreviewed_ai: "AI nobody has reviewed", material_access_change: "access that changed", exit_incomplete: "exit plan incomplete",
  retired_activity_returned: "ran after it was retired", unclassified: "not classified", unreviewed: "not reviewed", none: "none" };
const GROUP_WHY = { owner_missing: "Systems with nobody answering for them, or whose owner has left or is leaving.", unreviewed_ai: "AI apps and systems that nobody has approved or refused.",
  material_access_change: "Systems whose access changed in a way that matters since the first import.", exit_incomplete: "Systems whose exit plan is missing something.",
  retired_activity_returned: "Systems recorded as retired that a source has seen running since." };
const groupValue = (value) => GROUP_VALUE[value] || words(value);
const ruleWords = (g) => `Every ${(GROUP_SUBJECT[g.subject] || [g.subject])[0]} where ${g.definition.map((c) => `${GROUP_FIELD[c.field] || words(c.field)} ${c.op === "is_not" ? "is not" : "is"} ${groupValue(c.value)}`).join(", and ")}.`;

function groupForm(page) {
  const status = h("p", { class: "muted small", role: "status" });
  const name = h("input", { type: "text", id: "group-name", maxlength: "60", autocomplete: "off" });
  const fill = (select, items, say) => select.replaceChildren(...items.map((i) => h("option", { value: i }, cap(say(i)))));
  const subject = h("select", { id: "group-subject" }, Object.keys(page.vocabulary).map((s) => h("option", { value: s }, cap((GROUP_SUBJECT[s] || [s, `${s}s`])[1]))));
  const field = h("select", { id: "group-field" });
  const op = h("select", { id: "group-op", "aria-label": "is or is not" }, page.operators.map((o) => h("option", { value: o }, o === "is_not" ? "is not" : words(o))));
  const value = h("select", { id: "group-value", "aria-label": "Value" });
  const syncValue = () => fill(value, page.vocabulary[subject.value][field.value], groupValue);
  const syncField = () => { fill(field, Object.keys(page.vocabulary[subject.value]), (f) => GROUP_FIELD[f] || words(f)); syncValue(); };
  subject.addEventListener("change", syncField);
  field.addEventListener("change", syncValue);
  syncField();
  const button = h("button", { type: "button", id: "save-group" }, "Save group");
  button.addEventListener("click", async () => {
    status.textContent = "Saving.";
    try {
      await send("/v1/groups", { name: name.value, subject: subject.value, all: [{ field: field.value, op: op.value, value: value.value }] });
      render();
    } catch (error) {
      status.textContent = `Not saved: ${error.message}`;
    }
  });
  return h("div", { class: "card", id: "group-form" },
    h("h3", {}, "Save a group of your own"),
    h("p", { class: "muted" }, "Pick what to list and one thing they share. The group is a saved question: it is answered again each time you open it, and saving it changes nothing else."),
    h("div", { class: "field" }, h("label", { for: "group-name" }, "What to call it"), name),
    h("div", { class: "row" }, h("label", { for: "group-subject" }, "List the"), subject, h("label", { for: "group-field" }, "whose"), field, op, value),
    h("div", { class: "row" }, button), status);
}

async function viewGroups() {
  const lede = "Systems and applications that share something worth acting on, such as having nobody named as owner.";
  let page;
  try {
    page = await get("/v1/groups");
  } catch (error) {
    if (error.code !== "plan_required") throw error;
    return h("div", {}, head("Groups", lede), planGate("Groups", error, "plan-gate"), extSetup.comparePlans("compare-plans-groups"),
      h("p", {}, h("a", { class: "next quiet", href: link("/today") }, "Open the workbench")));
  }
  const remove = (g) => {
    const status = h("span", { class: "muted small", role: "status" });
    const button = h("button", { type: "button" }, "Remove group");
    button.addEventListener("click", async () => {
      try {
        await send(`/v1/groups/${g.id}/remove`, {});
        render();
      } catch (error) {
        status.textContent = `Not removed: ${error.message}`;
      }
    });
    return h("div", { class: "row" }, button, status);
  };
  const why = (g) => (g.kind === "default" ? GROUP_WHY[g.rule] || null : g.definition ? ruleWords(g) : null);
  const card = (g) => h("details", { class: "card section", "data-group": g.id },
    h("summary", {}, flaggedName(g.name), h("span", { class: "hint" }, `${count(g.count, "member")} · ${g.kind === "default" ? "built in" : "saved here"}`)),
    why(g) ? h("p", { class: "muted small" }, why(g)) : null,
    g.members.length ? h("ul", {}, g.members.map((m) => h("li", {}, memberLink(m)))) : h("p", { class: "empty" }, "Nothing is in this group now, from what the sources show."),
    g.kind === "saved" && page.can_save ? remove(g) : null);
  const builtIn = page.groups.filter((g) => g.kind === "default");
  const saved = page.groups.filter((g) => g.kind === "saved");
  const full = builtIn.filter((g) => g.count > 0);
  const empty = builtIn.filter((g) => g.count === 0);
  return h("div", {},
    head("Groups", lede),
    h("p", { class: "muted", id: "groups-says" }, "A group holds no copy of anything. Its members are worked out again from the sources each time it is opened, so it cannot go out of date."),
    h("h2", {}, "Built-in groups"),
    full.length ? full.map(card) : h("p", { class: "empty" }, "No built-in group has anything in it now."),
    // A group with nothing in it is said in one line, not listed as a row to open and find empty.
    empty.length ? h("details", { id: "empty-groups" }, h("summary", {}, `${count(empty.length, "built-in group")} ${empty.length === 1 ? "has" : "have"} nothing in ${empty.length === 1 ? "it" : "them"} now: ${list(empty.map((g) => g.name))}`),
      h("ul", { class: "plain-list" }, empty.map((g) => h("li", {}, h("strong", {}, g.name), GROUP_WHY[g.rule] ? ` ${GROUP_WHY[g.rule]}` : "")))) : null,
    h("h2", {}, "Your groups"),
    saved.length ? saved.map(card) : h("p", { class: "empty" }, page.can_save ? "No group has been saved in this workspace yet." : "This workspace has no saved group. A sample sign-in cannot save one."),
    page.can_save ? groupForm(page) : null,
    about(page.context));
}

// --- a local operator's first step -------------------------------------------------------------

async function viewCreate() {
  return h("div", {},
    head("Create your workspace", "A workspace holds what you choose to import. Nothing is in it until you add a list."),
    stepper(1),
    h("div", { class: "card" }, createForm("/add")),
    h("div", { class: "card" },
      h("h3", {}, "What happens next"),
      h("ul", { class: "unknowns" },
        h("li", {}, "You add the lists you already have, all at once. They are read in this browser first."),
        h("li", {}, "A file above a plan limit is not cut short. You are shown the totals and you choose what to keep before anything is stored."),
        h("li", {}, "It is kept in a file on this computer. The sample workspaces are separate and cannot be changed."),
        h("li", {}, "The sign-in is a local stand-in, not authentication, and no plan is charged for."))));
}
const stepper = (now) => h("ol", { class: "stepper", "aria-label": "Setting up" }, ["Create", "Add your lists", "See what we found"].map((label, i) =>
  h("li", { class: i + 1 < now ? "done" : i + 1 === now ? "now" : null, "aria-current": i + 1 === now ? "step" : null }, h("span", { class: "step-n" }, i + 1 < now ? "\u2713" : String(i + 1)), label)));

// A mark a person leaves in a workspace that is not necessarily the one in view.
function markIn(space, mark) {
  const before = state.space;
  state.space = space;
  try { return send("/v1/me/marks", { mark }); } finally { state.space = before; }
}

// Every workspace a person works in, on one board. Counts only, each read as a member of that workspace and under
// that workspace's own permissions: nothing is added up across them and nothing is shared between them. Someone
// who works in several chooses here, and is never dropped into one by a guess.
async function viewChoose(asked) {
  const who = await account();
  const target = typeof asked === "string" && asked !== "/workspaces" ? asked : "/workbench";
  const cards = await Promise.all(who.workspaces.map(async (w) => ({ w, desk: await call("/v1/me/desk", { space: w.id }).catch(() => null) })));
  const weight = ({ desk }) => (desk ? (desk.high_decisions || 0) * 1000 + (desk.waiting_on_you || 0) * 100 + (desk.decisions || 0) * 10 + (desk.sources_out_of_date || 0) + (desk.failed_notices || 0) : -1);
  cards.sort((a, b) => weight(b) - weight(a) || a.w.label.localeCompare(b.w.label));
  const many = who.workspaces.length > 1;
  document.title = `${many ? "Your workspaces" : "Your workspace"} · ${PRODUCT}`;
  // A figure this role may not read in a workspace is left out. It is never shown as nought.
  const fact = (n, one, plural, tone) => (n === null || n === undefined ? null : tag(n ? `${n} ${n === 1 ? one : plural}` : `No ${plural}`, n ? tone : "ok"));
  const weekly = (w) => {
    const status = h("span", { class: "muted small", role: "status" });
    const button = h("button", { type: "button", id: `weekly-${w.id}` }, "Weekly check done");
    button.addEventListener("click", async () => {
      status.textContent = "Recording.";
      try { await markIn(w.id, "weekly_check"); render(); } catch (error) { status.textContent = `Not recorded: ${error.message}`; }
    });
    return [button, status];
  };
  const grid = h("div", { class: "space-grid", id: "clients-board" }, cards.map(({ w, desk }) => {
    const busy = desk && (desk.decisions || 0) + (desk.waiting_on_you || 0) > 0;
    const open = link(target, { ws: w.id });
    return h("div", { class: `space-card board-card ${!desk ? "" : busy ? "medium" : "ok"}`, "data-name": w.label.toLowerCase(), id: `card-${w.id}` },
      h("span", { class: `swatch sw-${[...w.id].reduce((sum, ch) => sum + ch.charCodeAt(0), 0) % 6}`, "aria-hidden": "true" }, initialsOf(w.label)),
      h("div", { class: "board-body" },
        h("a", { class: "space-name", href: open, id: `open-${w.id}` }, w.label),
        h("span", { class: "muted small" }, `${w.edition} plan · you are its ${ROLE_WORDS[w.role] || w.role}${w.synthetic ? " · read-only" : ""}`),
        desk ? [h("span", { class: "space-facts" },
          fact(desk.waiting_on_you, "notice waiting on you", "notices waiting on you", "medium"),
          fact(desk.decisions, "open decision", "open decisions", "medium"),
          desk.high_decisions ? tag(`${desk.high_decisions} of high consequence`, "high") : null,
          fact(desk.sources_out_of_date, "source out of date", "sources out of date", "medium"),
          desk.failed_notices ? tag(`${count(desk.failed_notices, "notice")} not delivered`, "high") : null),
        h("span", { class: "small" }, desk.oldest_other ? `Oldest item waiting on someone else: ${desk.oldest_other.title}${desk.oldest_other.days === null || desk.oldest_other.days === undefined ? "" : `, open for ${count(desk.oldest_other.days, "day")}`}.`
          : "Nothing is waiting on someone else."),
        h("span", { class: "muted small" }, `Last import: ${when(desk.last_import_at)}. ${desk.weekly_check ? `Your weekly check: done ${when(desk.weekly_check.at)}.` : "Your weekly check: not marked done."}`),
        desk.can_mark ? h("span", { class: "row" }, weekly(w)) : null]
          : h("span", { class: "muted small" }, "Its figures could not be read just now."),
        h("a", { class: "space-open", href: open }, "Open this workspace")));
  }));
  const search = cards.length > 3 ? h("input", { type: "search", id: "board-search", placeholder: "Find a workspace", autocomplete: "off", "aria-label": "Find a workspace" }) : null;
  if (search) search.addEventListener("input", () => { const q = search.value.trim().toLowerCase(); for (const card of grid.children) card.hidden = Boolean(q) && !card.getAttribute("data-name").includes(q); });
  return h("div", { id: "choose-workspace" },
    h("h1", {}, many ? "Which workspace?" : "Your workspace"),
    h("p", { class: "lede" }, `${who.account.name || who.account.label} works in ${count(who.workspaces.length, "workspace")}. They are kept apart: what you do in one never reaches another, and the one you are in is named at the top of every screen.`),
    many ? h("p", { class: "muted small", id: "board-says" }, "The one that needs you most is first. Each card holds counts only, read as you in that workspace: a figure your role may not read there is left out, never shown as nought.") : null,
    search,
    grid,
    many ? h("details", { class: "card section", id: "weekly-list" }, h("summary", {}, "A weekly pass through several workspaces"),
      h("ol", { class: "steps" },
        h("li", {}, "Open each workspace that has a notice waiting on you, starting at the top of this board."),
        h("li", {}, "Decide or route what is of high consequence. Leave the rest in its queue with a name on it."),
        h("li", {}, "Where a source is out of date, ask for a fresh export. An old list cannot show that something is gone."),
        h("li", {}, "Press \"Weekly check done\" on its card. That keeps the period's figures, so that next week can be compared with this one."))) : null);
}

const ROLE_DOES = {
  reviewer: "A reviewer reads the workspace and decides requests. A reviewer takes none of the plan's places, and can never decide a request they made themselves.",
  compliance: "A compliance officer reads the same evidence for a review: opens reviews, assigns evidence gaps and assembles document requests. They operate nothing.",
  legal: "Counsel alone opens a matter, places a hold and releases it. Everyone else is told only that preservation is required.",
  auditor: "An auditor reads the record and freezes a sample. They edit nothing that operations own.",
  security: "A security lead works containment: out-of-service cases and what needs a responder at once.",
  owner: "A business owner answers for the systems they are named on, and reads the inventory to do it.",
  board: "A board or committee reader opens the one-page brief, without staff names, and nothing else.",
  records: "A records manager keeps the retention record and reviews a retirement or disposal plan someone else asked for.",
  privacy: "A privacy officer reads the compliance record and records an incident's facts.",
  risk: "A risk owner reads the compliance record, with each exception case and who accepted its risk.",
  steward: "A data steward reads the inventory and keeps the retention record.",
};
function viewNotAdded() {
  const role = ADDED[state.principal];
  return h("div", {},
    head("Not added to a workspace yet", "This stand-in works in someone else's workspace, once it has been added there."),
    h("div", { class: "card", id: "not-added" },
      h("p", {}, `Ask the IT operator of the workspace to add this stand-in under Settings, Access, as ${ROLE_WORDS[role] || role}. In the list there it is called "${(PRINCIPALS.find((p) => p.key === state.principal) || {}).says || state.principal}".`),
      h("p", { class: "muted small" }, ROLE_DOES[role] || ""),
      h("p", { class: "muted small" }, "Nothing is sent when a person is added: no invitation, no email and no password exist in this build. A stand-in is a local record of who is meant to work where, and whoever adds you tells you themselves.")));
}

// --- routing -----------------------------------------------------------------------------------

const OWNER_ROUTE = /^\/owners\/(per_[0-9a-f]{20})$/;
// A case or a preview says, before anything else, whether something stops disposal of the asset it is about.
// Every role may read this: the reason is worded for whoever asks, and a matter's title is never in it.
async function heldBox(assetId) {
  const limits = await get(`/v1/assets/${assetId}/constraints`).catch(() => null);
  if (!limits) return null;
  // While a hold stands: what to capture first, IT's question to counsel and counsel's answer, and holds on
  // the systems this one is connected to. Read each time the screen is drawn, so a retry shows it again.
  const [guidance, near] = await Promise.all([kit.slot("holdGuidance", assetId), kit.slot("holdsNear", assetId)]);
  const box = h("div", { class: `verdict ${limits.blocked ? (legalHold(limits) ? "hold" : "medium") : "plain"}`, id: "holds-here" },
    h("strong", {}, "Holds and restrictions on this system: "),
    limits.blocked ? [limits.reasons.map((r) => h("span", {}, `${r.text} Ask: ${r.route}. `, r.reference ? h("span", { class: "mono small" }, `${r.reference} `) : null)),
      "Nothing of it may be handed off for disposal. Taking it out of service is not affected.",
      guidance && legalHold(limits) ? " Before any step that switches something off or takes access away, read what to capture first, below." : null]
      : "none recorded. That is what this workspace has been told, not proof that none exists.");
  return guidance || near ? h("div", { class: "stack", id: "holds-block" }, box, guidance, near) : box;
}
const withHolds = (view, assetOf) => async (id) => {
  const [node, asset] = await Promise.all([view(id), Promise.resolve(assetOf(id)).catch(() => null)]);
  const box = asset && node && node.querySelector ? await heldBox(asset) : null;
  const anchor = box ? node.querySelector(":scope > .lede") || node.querySelector(":scope > h1") : null;
  if (anchor) anchor.after(box);
  return node;
};
const sameAsset = (id) => id;
const assetOfCase = (kind) => (id) => get(`/v1/${kind}/${id}`).then((c) => c.asset.id);

// A route is [address, screen, section, place]. The section is the sidebar item the screen belongs to; the place is
// the name blocks are added under. The addresses a section's tabs live at, and the home of every screen a package
// adds, are settled by the nav package once all of them are known: see settle() in ext-nav.js.
const ROUTES = [
  [/^\/$/, viewWelcome, "", "welcome"],
  [/^\/today$/, viewToday, "workbench", "today"],
  [/^\/workspaces$/, viewChoose, "workbench", "choose"],
  [/^\/brief$/, viewBrief, "reports", "brief"],
  [/^\/inventory(?:\/([a-z]+))?$/, viewInventory, "inventory", "inventory"],
  [/^\/asset\/(agt_[0-9a-f]{20})$/, viewAsset, "inventory", "asset"],
  [/^\/product\/(prd_[0-9a-f]{20})$/, viewProduct, "inventory", "product"],
  [OWNER_ROUTE, viewOwner, "inventory", "owner"],
  [/^\/evidence\/(ev_[0-9a-f]{20})$/, viewEvidence, "inventory", "evidence"],
  [/^\/requests$/, viewRequests, "cases", "requests"],
  [/^\/requests\/new$/, viewRequestNew, "cases", "request-new"],
  [/^\/requests\/(req_[0-9a-f]{20})$/, viewRequest, "cases", "request"],
  [/^\/quarantine\/new\/(agt_[0-9a-f]{20})$/, withHolds(viewQuarantineNew, sameAsset), "cases", "quarantine-new"],
  [/^\/quarantine\/(qtn_[0-9a-f]{20})$/, withHolds(viewQuarantine, assetOfCase("quarantines")), "cases", "quarantine"],
  [/^\/retirement\/new\/(agt_[0-9a-f]{20})$/, withHolds(viewRetirementNew, sameAsset), "cases", "retirement-new"],
  [/^\/retirement\/(ret_[0-9a-f]{20})$/, withHolds(viewRetirement, assetOfCase("retirements")), "cases", "retirement"],
  [/^\/destruction\/new\/(agt_[0-9a-f]{20})$/, withHolds(viewDestructionNew, sameAsset), "cases", "destruction-new"],
  [/^\/destruction\/(dst_[0-9a-f]{20})$/, withHolds(viewDestruction, assetOfCase("destructions")), "cases", "destruction"],
  [/^\/groups$/, viewGroups, "inventory", "groups"],
  [/^\/reports$/, viewReports, "reports", "reports"],
  [/^\/assurance$/, viewExaminations, "assurance", "examinations"],
  [/^\/exam\/(exm_[0-9a-f]{20})$/, viewExam, "assurance", "exam"],
  [/^\/decision\/(dcn_[0-9a-f]{20})$/, viewDecision, "assurance", "decision"],
  [/^\/matters$/, viewMatters, "cases", "matters"],
  [/^\/matter\/(mtr_[0-9a-f]{20})$/, viewMatter, "cases", "matter"],
  [/^\/sample\/(smp_[0-9a-f]{20})$/, viewSample, "assurance", "sample"],
  [/^\/exception\/(exc_[0-9a-f]{20})$/, viewException, "cases", "exception"],
  [/^\/obligations$/, viewObligations, "obligations", "obligations"],
  [/^\/deadlines$/, viewDeadlines, "obligations", "deadlines"],
  [/^\/incident\/(inc_[0-9a-f]{20})$/, viewIncident, "cases", "incident"],
  [/^\/previews$/, viewPreviews, "reports", "previews"],
  [/^\/report\/(rpt_[0-9a-f]{20})$/, viewReport, "reports", "report"],
  [/^\/notifications$/, viewNotifications, "settings", "notifications"],
  [/^\/sources$/, viewSources, "settings", "sources"],
  [/^\/preview$/, viewPreview, "settings", "preview"],
  [/^\/add$/, viewAdd, "settings", "add"],
];
const ROLE_WORDS = { technician: "IT operator", reviewer: "reviewer", compliance: "compliance officer", legal: "counsel", auditor: "internal auditor", security: "security lead", sample: "sample reader",
  viewer: "viewer", owner: "business owner", board: "board or committee reader", records: "records manager", privacy: "privacy officer", risk: "risk owner", steward: "data steward" };
// A board or committee reader holds the brief and nothing else, so that is all its menu offers.
const BOARD_NAV = [["brief", "Brief", "/reports/brief"], ["trend", "Trend", "/reports/trend"]];
// The glossary ("words") holds nothing of a workspace, so it stays open to them where a package offers it.
const BOARD_PLACES = new Set(["welcome", "choose", "brief", "trend", "words"]);
// Screens a person with no workspace yet may open: the first screen, and looking at a file before adding it.
const OPEN_PLACES = new Set(["welcome", "preview", "add"]);

const initialsOf = (text) => String(text || "").replace(/\(.*?\)/g, "").split(/[^A-Za-z0-9]+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("") || "?";

// The two panels of the header: which workspace is open, and who the screen is read as.
const popovers = () => [[document.getElementById("principal"), document.getElementById("viewing-as")],
  [document.getElementById("space-toggle"), document.getElementById("switcher")]];
function shutPopovers(focus = false) {
  for (const [button, box] of popovers()) {
    if (!box.hidden && focus) button.focus();
    box.hidden = true;
    button.setAttribute("aria-expanded", "false");
  }
}

// What the sidebar was last drawn with for a sign-in in a workspace. A page asked for next is drawn with the same
// from its first moment, so that nothing in the sidebar appears, moves or changes while the page loads.
const drawn = { role: {}, space: {}, badge: {} };

// The sidebar, the foot bar on a narrow screen and the header. Drawn when a screen is asked for, and again when
// the workspace it belongs to is known, so that a name is shown only for data that loaded.
//
// The sidebar holds six sections named for jobs and Settings at its foot: the same items, in the same order and the
// same place, for every role, every plan and every page. Only a board or committee reader differs, who holds the
// brief and nothing else. An item opens the part of its section this role works in.
function shell(area, space, badge, path, known) {
  const key = cacheKey();
  if (space) { drawn.role[key] = state.lens; drawn.space[key] = space; drawn.badge[key] = badge || 0; }
  const seen = space || drawn.space[key] || null;
  const role = space ? state.lens : drawn.role[key] || (state.principal === "board" ? "board" : null);
  const count = space ? badge : drawn.badge[key];
  const board = role === "board";
  const item = (label, target, current, counted) => h("a", { href: link(target), "aria-current": current ? "page" : null },
    h("span", {}, label), counted ? h("span", { class: "nav-count", title: `${counted} waiting on you` }, String(counted)) : null);
  const main = board ? BOARD_NAV.map(([place, label, target]) => [label, target, target === path || (place === "brief" && path === "/reports/board")])
    : extNav.MAIN.map((section) => [extNav.SECTIONS[section].label, extNav.landing(section, seen, role), section === area, section === "workbench" ? count : 0]);
  document.getElementById("nav").replaceChildren(...main.map((entry) => item(...entry)));
  document.getElementById("nav-foot").replaceChildren(...(board ? [] : [item("Settings", "/settings", area === "settings")]));
  document.getElementById("tabbar").replaceChildren(...main.map(([label, target, current]) => h("a", { href: link(target), "aria-current": current ? "page" : null }, label)));
  const swatch = document.getElementById("space-swatch");
  swatch.textContent = space ? initialsOf(space.workspace.label) : "?";
  swatch.className = `swatch ${space ? `sw-${[...space.workspace.id].reduce((sum, ch) => sum + ch.charCodeAt(0), 0) % 6}` : ""}`;
  document.getElementById("space-switch").setAttribute("href", link("/workspaces", { ws: "" }));
  if (!known) return;                                    // the first pass draws the menu only

  // Who the screen is read as: a name, and the role held in the workspace that is open. A stand-in that has typed
  // no name is shown by the label it was added under, and is offered a place to say what it is called.
  const standIn = PRINCIPALS.find((p) => p.key === state.principal);
  const person = known.folks ? known.folks.get(state.principal) : null;
  const local = LOCAL_SIGN_INS.has(state.principal);
  const typed = (person && person.name) || (known.mine && known.mine.account.name) || (standIn && standIn.person) || null;
  const name = typed || (known.mine && known.mine.account.label) || (standIn && standIn.says) || null;
  const seat = role ? ROLE_NAME[role] || cap(words(role)) : standIn ? standIn.label.split(" · ")[0] : "Stand-in";
  document.getElementById("who-initials").textContent = initialsOf(name || seat);
  document.getElementById("who-name").textContent = name || "No name given";
  document.getElementById("who-role").textContent = seat;
  document.getElementById("principal").setAttribute("title", `Viewing as ${name || "a stand-in"}, ${seat}${local ? "" : " · sample, read-only"}`);

  // Viewing as: the people of the open workspace, two ways of reading it, and every other stand-in of this build.
  const here = space && known.folks ? known.folks.list.filter((p) => PRINCIPALS.some((s) => s.key === p.key)) : [];
  const as = (who, target = "/workbench") => `#${target}?as=${who}${space && !space.workspace.synthetic && here.some((p) => p.key === who) ? `&ws=${space.workspace.id}` : ""}`;
  const again = h("button", { type: "button", class: "quiet-button", id: "hello-again" }, "Show the first-visit card again");
  again.addEventListener("click", () => {
    state.hello = true;
    shutPopovers();
    const target = link(board ? "/reports/brief" : "/workbench");
    if (location.hash === target) render(); else location.hash = target;
  });
  const called = h("input", { type: "text", id: "my-name", maxlength: "80", autocomplete: "off", placeholder: "First and last name" });
  const groups = [...new Set(PRINCIPALS.map((p) => p.group))];
  fill(document.getElementById("viewing-as"),
    h("p", { class: "pop-head" }, "Viewing as"),
    h("p", { class: "muted small who-note" }, "A stand-in, not a real sign-in. You pick a stand-in for a person: that proves nothing about who you are. What a stand-in may read or record is decided by the server."),
    local && !typed && space ? h("div", { class: "name-form", id: "name-form" },
      h("label", { for: "my-name" }, "Your name"), called,
      h("div", { class: "row" }, recorder("my-name-save", "Save my name", false, () => ({ name: called.value }), "/v1/account/name")),
      h("p", { class: "muted small" }, "No name is on record for this stand-in, so what you record would name only your role. A name is what you type here, not a verified identity.")) : null,
    here.length ? [h("p", { class: "pop-sub" }, space.workspace.synthetic ? "People of this sample" : "People of this workspace"),
      h("ul", { class: "pop-list", id: "viewing-as-people" }, here.map((p) => h("li", {}, h("a", { href: as(p.key), "aria-current": p.key === state.principal ? "true" : null },
        h("span", { class: "who-initials small", "aria-hidden": "true" }, initialsOf(p.name || p.title || p.key)),
        h("span", { class: "pop-lines" }, h("strong", {}, p.name || "No name given"), h("span", { class: "muted small" }, p.title || "No role")),
        p.key === state.principal ? tag("Now", "yours") : null))))] : null,
    space ? [h("p", { class: "pop-sub" }, "Read it another way"),
      h("ul", { class: "pop-list", id: "viewing-as-lenses" },
        h("li", {}, h("a", { href: link("/reports/brief") }, "One-page brief")),
        board ? null : h("li", {}, h("a", { href: link("/reports/board") }, "Board copy, without staff names")),
        space.principal.permissions.includes("inventory.read") ? h("li", {}, h("a", { href: link("/inventory/owners") }, "Owner brief: choose an owner")) : null),
      h("p", {}, again),
      board ? null : h("p", { class: "small" }, h("a", { id: "viewing-as-people-link", href: link("/settings/access") }, "Who is in this workspace, and in which role"))] : null,
    h("details", { id: "other-stand-ins" }, h("summary", {}, "Every stand-in of this build"),
      groups.map((g) => [h("p", { class: "pop-sub" }, g), h("ul", { class: "pop-list" }, PRINCIPALS.filter((p) => p.group === g).map((p) =>
        h("li", {}, h("a", { href: `#/workbench?as=${p.key}`, "aria-current": p.key === state.principal ? "true" : null }, p.person ? `${p.label} · ${p.person}` : p.label))))])));

  // The switcher: the workspaces this person works in, the read-only samples, and making one. Each opens the
  // section now in view. Switching keeps the role: a sample is opened as its person in the role now held, where it
  // has one, and every row says who and in which role it will be read as before it is chosen.
  const section = (extNav.SECTIONS[area] || extNav.SECTIONS.workbench).path;
  const own = known.mine && known.mine.account.kind !== "sample" ? known.mine.workspaces : [];
  const samples = [...new Set(PRINCIPALS.filter((p) => p.workspace).map((p) => p.workspace))].map((label) => {
    const people = PRINCIPALS.filter((p) => p.workspace === label);
    const open = Boolean(space) && space.workspace.label === label;
    const reader = (open && people.find((p) => p.key === state.principal)) || people.find((p) => p.role === role)
      || people.find((p) => p.role === "technician") || people[0];
    const seatThere = ROLE_NAME[reader.role] || cap(words(reader.role || "reader"));
    const kept = open || !role || reader.role === role;
    return { label, open, reader, note: `Sample, read-only · ${open ? "you are" : "opens as"} ${reader.person ? `${reader.person}, ` : ""}${seatThere}${kept ? "" : `: it has no ${ROLE_WORDS[role] || words(role)}`}` };
  });
  const row = (href, label, note, current) => h("li", { "data-name": label.toLowerCase() }, h("a", { href, "aria-current": current ? "true" : null },
    h("span", { class: "pop-lines" }, h("strong", {}, label), note ? h("span", { class: "muted small" }, note) : null), current ? tag("Open", "yours") : null));
  const rows = [
    ...own.map((w) => row(`#${section}?as=${state.principal}&ws=${w.id}`, w.label, `${w.edition} plan · you are its ${ROLE_WORDS[w.role] || w.role}`, Boolean(space) && space.workspace.id === w.id)),
    ...samples.map((x) => row(`#${section}?as=${x.reader.key}`, x.label, x.note, x.open))];
  const search = rows.length > 6 ? h("input", { type: "search", id: "switcher-search", placeholder: "Find a workspace", autocomplete: "off", "aria-label": "Find a workspace" }) : null;
  if (search) search.addEventListener("input", () => { const q = search.value.trim().toLowerCase(); for (const entry of rows) entry.hidden = Boolean(q) && !entry.getAttribute("data-name").includes(q); });
  fill(document.getElementById("switcher-body"),
    h("p", { class: "pop-head" }, "Switch workspace"),
    search,
    own.length ? [h("p", { class: "pop-sub" }, "Your workspaces"), h("ul", { class: "pop-list", id: "switch-own" }, rows.slice(0, own.length))] : null,
    samples.length ? [h("p", { class: "pop-sub" }, "Samples, read-only"), h("ul", { class: "pop-list", id: "switch-samples" }, rows.slice(own.length))] : null,
    own.length ? null : h("p", {}, h("a", { class: "next quiet", id: "switch-create", href: `#/?as=${OPERATOR}` }, "Create a workspace of your own")),
    h("p", { class: "muted small" }, "Workspaces are kept apart. What you do in one never reaches another."));
}

// Where this screen sits: the section, the tab it belongs under, every record between, then the page's own name.
// It is the object's home, so an incident says Cases and a deadline says Obligations. One row: see fitCrumbs.
function crumbs(route, path, node) {
  const { steps, here } = extNav.trail(route, path, node);
  const sep = () => h("span", { class: "crumb-sep", "aria-hidden": "true" }, "›");
  const parts = steps.flatMap((step) => [h("a", { class: "crumb-step", id: step.id || null, href: step.href || link(step.path) }, step.label), sep()]);
  if (here) parts.push(h("span", { class: "crumb-here" }, here));
  document.getElementById("crumbs").replaceChildren(...parts);
  fitCrumbs();
}

// A trail too long for its row is cut in the middle, where the least is lost: first the page's own name keeps its
// start and its end, then the steps between the section and the page fold into one mark. The whole name stays in
// the tooltip, and on the page itself.
function fitCrumbs() {
  const bar = document.getElementById("crumbs");
  const here = bar ? bar.querySelector(".crumb-here") : null;
  if (!here) return;
  const full = here.getAttribute("data-full") || here.textContent;
  here.setAttribute("data-full", full);
  here.textContent = full;
  here.removeAttribute("title");
  for (const folded of bar.querySelectorAll("[data-folded]")) { folded.hidden = false; folded.removeAttribute("data-folded"); }
  for (const mark of bar.querySelectorAll(".crumb-more")) mark.remove();
  const over = () => bar.scrollWidth > bar.clientWidth + 1;
  if (!over()) return;
  const cut = (n) => { here.textContent = `${full.slice(0, Math.ceil(n / 2))}…${full.slice(full.length - Math.floor(n / 2))}`; };
  const shrink = (least) => {
    let [low, high, best] = [least, full.length - 2, least];
    while (low <= high) {
      const mid = Math.floor((low + high) / 2);
      cut(mid);
      if (over()) high = mid - 1; else { best = mid; low = mid + 1; }
    }
    if (best < full.length - 1) { cut(best); here.setAttribute("title", full); }
  };
  if (full.length > 30) shrink(28);
  const between = Array.from(bar.querySelectorAll("a.crumb-step")).slice(1);
  if (over() && between.length) {
    for (const step of between) for (const part of [step, step.nextElementSibling]) { part.hidden = true; part.setAttribute("data-folded", ""); }
    here.before(h("span", { class: "crumb-more", title: between.map((step) => step.textContent).join(" › ") }, "…"), h("span", { class: "crumb-sep", "aria-hidden": "true" }, "›"));
  }
  if (over() && full.length > 10) shrink(8);
}

function failure(error) {
  const message = {
    401: "This sign-in is not known to the server.",
    403: "This sign-in is not permitted to see that.",
    404: "Not found in this workspace. It may belong to another workspace, or the link may be out of date.",
  }[error.status] || error.message || "Something went wrong.";
  document.title = `Not available · ${PRODUCT}`;
  return h("div", {}, h("h1", {}, "Not available"), h("div", { class: "error" }, message), h("p", {}, h("a", { href: link("/workbench") }, "Back to the workbench")));
}

const pathOf = (hash) => (hash ? hash.slice(1) : "/").split("?")[0];

// Where each visit of a page was scrolled to and which of its sections were open. Kept in this page's memory and
// nowhere else, under a number written on the browser's own history entry, so that Back and Forward return to the
// row a person left and not to the top of the page. A page opened afresh starts at its top.
const visits = new Map();
const journey = { visit: null, count: 0 };
if ("scrollRestoration" in history) history.scrollRestoration = "manual";
const openedIn = (main) => Array.from(main.querySelectorAll("details")).map((part, i) => (part.open ? part.id || `#${i}` : null)).filter(Boolean);

async function render() {
  const ticket = ++state.ticket;
  const hash = location.hash;
  if (hash && !hash.startsWith("#/")) return;            // an in-page anchor such as the skip link
  const [path, queryText = ""] = (hash ? hash.slice(1) : "/").split("?");
  state.query = new URLSearchParams(queryText);
  // Every screen has one home. An older address is replaced in the address bar by the home of what it showed.
  extNav.settle(ROUTES);
  const home = extNav.moved(path, state.query);
  if (home) { location.replace(`#${home.path}${home.query ? `?${home.query}` : ""}`); return; }

  const main = document.getElementById("main");
  let back = null;
  if (hash !== state.current) {
    // Another page is asked for, also when the one before it never finished drawing: it opens at its top.
    if (state.current !== null && pathOf(state.current) !== path) state.lastPath = null;
    if (journey.visit !== null) visits.set(journey.visit, { y: scrollY, open: openedIn(main) });
    if (visits.size > 200) visits.delete(visits.keys().next().value);
    const known = history.state && typeof history.state.dg === "number" ? history.state.dg : null;
    if (known !== null && visits.has(known)) { journey.visit = known; back = visits.get(known); }
    else { journey.visit = ++journey.count; history.replaceState({ dg: journey.visit }, ""); }
  }

  const as = state.query.get("as");
  const wanted = PRINCIPALS.some((p) => p.key === as) ? as : DEFAULT_PRINCIPAL;
  if (wanted !== state.principal) {
    state.principal = wanted;
    state.preview = null;
    // What was read for this stand-in before may be older than what it has been given since: it is read again.
    delete state.accounts[wanted];
    for (const cache of [state.workspaces, state.people, state.settings]) for (const key of Object.keys(cache)) if (key.startsWith(`${wanted}|`)) delete cache[key];
  }
  const chosen = state.query.get("ws");
  state.space = chosen && WORKSPACE_ID.test(chosen) ? chosen : null;
  document.getElementById("principal").value = state.principal;
  shutPopovers();

  if (hash !== state.current) { state.previous = state.current; state.current = hash; }
  // Remember where a departure preview was opened from, so that closing it returns there.
  if (OWNER_ROUTE.test(path) && state.previous !== null && !/^\/(evidence|asset)\//.test(pathOf(state.previous)) && !OWNER_ROUTE.test(pathOf(state.previous))) {
    state.opener = { hash: state.previous, link: state.clicked && state.clicked.href === hash ? state.clicked : null };
  } else if (OWNER_ROUTE.test(path) && !state.opener) {
    state.opener = { hash: link("/workbench"), link: null };
  }

  const route = ROUTES.find(([pattern]) => pattern.test(path));
  const area = route ? route[2] : "";
  document.getElementById("brand").setAttribute("href", link("/"));
  document.getElementById("notice").open = false;
  shell(area, null, null, path);
  state.context = null;

  let node;
  let space = null;
  let none = false;
  let several = false;
  try {
    if (!route) throw new ApiError(404, "not_found");
    // A local operator with no workspace is taken to creating one, whichever screen they asked for. Someone who
    // works in several is asked which, and is never dropped into one by a guess.
    space = await workspace().catch((error) => { none = error.code === "no_workspace"; several = error.code === "workspace_required"; return null; });
    state.lens = space ? await lens(space) : null;
    state.zone = space ? await settings().then((page) => page.settings.time_zone || null).catch(() => null) : null;
    // A board or committee reader holds the brief and nothing else: any other screen it asks for opens the brief.
    if (space && state.lens === "board" && !BOARD_PLACES.has(route[3])) {
      if (ticket === state.ticket) location.replace(link("/reports/brief"));
      return;
    }
    // A section asked for by its bare address opens on the first of its tabs this sign-in may open.
    const first = space ? extNav.elsewhere(route, path, space) : null;
    if (first) {
      if (ticket === state.ticket) location.replace(link(first));
      return;
    }
    // A person added to someone else's workspace is never sent to create one. Someone with several workspaces is
    // asked which before any screen that would store something, adding lists included. A preview stores nothing.
    const args = route[0].exec(path).slice(1);
    node = several && path !== "/" && path !== "/preview" ? await viewChoose(path)
      : none && !OPEN_PLACES.has(route[3]) ? await (state.principal in ADDED ? viewNotAdded() : viewCreate())
      : extNav.frame(route, path, await decorate(route, await route[1](...args), args, space), space, state.lens);
  } catch (error) {
    node = failure(error);
  }
  if (ticket !== state.ticket) return;                    // a newer navigation has replaced this one
  // The header always describes the sign-in now in use, also when a screen could not be shown.
  const own = (space && !space.workspace.synthetic) || none || several || LOCAL_SIGN_INS.has(state.principal);
  // The first screen belongs to no workspace, so it names none.
  if (path === "/") space = null;
  const spaceName = document.getElementById("workspace-name");
  spaceName.textContent = space ? space.workspace.label : path === "/" ? "No workspace open" : several ? "No workspace chosen yet" : none ? "No workspace yet" : "Workspace not available";
  // A long name is cut short in the header, so the whole of it is also the tooltip of the button it sits in.
  document.getElementById("space-toggle").setAttribute("title", `${spaceName.textContent}. Switch workspace`);
  document.getElementById("workspace-plan").textContent = space ? `${space.plan.edition} plan${space.workspace.synthetic ? " · sample, read-only" : ""}` : path === "/" ? "Create one, or look around a sample" : "";
  // The badge on Workbench is the number of rows that need this person, as the workbench itself counts them. Until
  // the workbench offers that count, it is the number of notices waiting on them.
  const [waiting, folks, mine, counted, needs] = await Promise.all([
    space ? get("/v1/me/attention").then((w) => w.items.filter((i) => !i.acknowledged).length).catch(() => 0) : 0,
    space ? people().catch(() => null) : null, account().catch(() => null),
    space ? kit.slot("sourceCount") : null, space ? kit.slot("needsYou") : null]);
  if (ticket !== state.ticket) return;
  shell(area, space, Number.isInteger(needs) ? needs : waiting, path, { folks, mine });
  crumbs(route, path, node);
  // The browser tab names the workspace too, so that two tabs on two workspaces can be told apart.
  if (space && document.title.endsWith(` · ${PRODUCT}`) && !document.title.startsWith("Not available") && !document.title.includes(` · ${space.workspace.label} · `)) {
    document.title = `${document.title.slice(0, -PRODUCT.length)}${space.workspace.label} · ${PRODUCT}`;
  }
  // How old the answer on this screen is, and how many of its sources are up to date, where the answer says so.
  const chip = document.getElementById("as-of");
  const answer = state.context;
  if (space) {
    // One count of sources for every screen: the sources expected, and how many of them are up to date. A source
    // that is expected and not connected counts as not up to date. Without that count, the answer's own sources.
    const shared = counted && Number.isInteger(counted.expected) && Number.isInteger(counted.current) ? counted : null;
    const known = answer ? answer.sources : null;
    const of = shared ? shared.expected : known ? known.length : null;
    const fresh = shared ? shared.current : known ? known.filter((s) => s.status === "fresh").length : 0;
    // Two short lines in the header: when, and how much of what is expected is up to date. Read as one sentence.
    fill(chip, h("span", { class: "as-of-when" }, `As of ${when(answer ? answer.generated_at : space.as_of)}`),
      of === null ? null : [h("span", { class: "as-of-dot" }, " · "), h("span", { class: "as-of-cover" }, of ? `${fresh} of ${of} sources up to date` : "no source connected")]);
    chip.className = `as-of${of !== null && fresh < of ? " behind" : ""}`;
    // The chip is cut short where the header has no room for all of it, so its whole text is also its tooltip.
    chip.setAttribute("title", shared && typeof shared.says === "string" ? `${chip.textContent}. ${shared.says}` : chip.textContent);
    chip.setAttribute("href", link(state.lens === "board" ? "/reports/brief" : "/settings"));
  }
  chip.hidden = !space;
  // Say what the data in view is, and where it is kept. A workspace the operator made is not sample data.
  document.getElementById("notice-tag").textContent = own ? "Local workspace" : "Sample data";
  document.getElementById("notice-text").textContent = own
    ? "The sign-in is a local stand-in, not authentication. This workspace holds only what you import, kept in a file on this computer. Nothing here changes any other system."
    : "The sample sign-in is not authentication. Sample workspaces are read-only and rebuilt at each start. Nothing here changes any system.";
  // Said once, on the first screen after the person acting changed without their choosing a stand-in themselves.
  if (state.switched && path !== "/" && node.prepend) {
    node.prepend(h("p", { class: "notice-plain", id: "switched-note", role: "status" }, state.switched));
    state.switched = null;
  }
  main.replaceChildren(node);

  let returned = null;
  if (state.focus) {
    const wantedLink = state.focus;
    state.focus = null;
    returned = Array.from(main.querySelectorAll("a")).find((a) => a.getAttribute("href") === wantedLink.href && (wantedLink.cls === null || a.className === wantedLink.cls)) || null;
  }
  // A link may name the control it leads to, so that a button lands on what it promises and not on the top of a page.
  const asked = /^[a-z][a-z0-9-]{0,60}$/.test(state.query.get("at") || "") ? document.getElementById(state.query.get("at")) : null;
  const target = asked && main.contains(asked) ? asked : null;
  if (back) {
    // Back or Forward: the sections that were open are open again, and the page is where it was left.
    const parts = Array.from(main.querySelectorAll("details"));
    parts.forEach((part, i) => { if (back.open.includes(part.id || `#${i}`)) part.open = true; });
    scrollTo(0, back.y);
  } else if (target && state.lastPath !== path) {
    for (let el = target; el && el !== main; el = el.parentElement) if (el.tagName === "DETAILS") el.open = true;
    scrollTo(0, Math.max(0, target.getBoundingClientRect().top + scrollY - 72));
    (target.querySelector("summary, input, select, textarea, button") || main).focus({ preventScroll: true });
  } else if (returned) returned.focus();
  else if (state.lastPath !== path) { scrollTo(0, 0); main.focus({ preventScroll: true }); }
  state.lastPath = path;
}

// The header's panels and the simulation note close when the page is scrolled or something else is pressed, so
// that none of them is left lying over what a person is reading.
addEventListener("scroll", () => {
  const notice = document.getElementById("notice");
  if (notice && notice.open) notice.open = false;
  if (popovers().some(([, box]) => box && !box.hidden)) shutPopovers();
}, { passive: true });
document.addEventListener("click", (event) => {
  const notice = document.getElementById("notice");
  if (notice && notice.open && event.target instanceof Node && !notice.contains(event.target)) notice.open = false;
});
addEventListener("resize", () => fitCrumbs());


// --- what a package builds with ------------------------------------------------------------------
//
// A package module (ext-<name>.js) exports WRITES, the paths its own records are written through, and
// install(kit). In install it may add screens (kit.routes.push([pattern, view, area, place])), put a block on
// an existing screen (kit.extend(place, fn)), or offer something by name for another package's screen to use
// (kit.provide(name, fn)). A place is a screen's name with ".top" (under its title) or ".end": the names are
// the last item of each entry in ROUTES. A block is given { place, id, args, node, space, role } and returns a
// node, a list of nodes or nothing. A package never reaches the network itself: it reads with kit.get and
// writes with kit.send, which only opens for a path in some WRITES list.

const slots = {};
const blocksAt = {};
const offered = {};

// A name is data and is always shown as text. One that holds markup characters is also flagged, so that a
// reader knows it was seen and is inert, not something to raise a ticket about.
const UNUSUAL = /[<>{}`]|&[a-z#0-9]+;|javascript:/i;
// Who answers for a system in the list. Whoever accepted it stands in front of the name on the list, and a person
// who has left answers for nothing: they are shown as having left, never as the accountable owner.
const GONE = { departed: "has left", not_on_roster: "no longer on the staff list" };
function answerable(a) {
  const said = a.answers || { name: a.owners.business, state: "named" };
  const name = said.name || "";
  const gone = name ? GONE[said.state] || "" : "";
  return { name, gone, says: gone ? `${name} (${gone})` : name, answering: Boolean(name) && !gone };
}

function flaggedName(text) {
  const value = String(text === null || text === undefined ? "" : text);
  return UNUSUAL.test(value) ? [value, " ", h("span", { class: "tag plain unusual-name", title: "Shown exactly as the source wrote it. It is text here and cannot run." }, "Unusual characters in this name")] : value;
}

async function settings() {
  const key = cacheKey();
  if (!state.settings[key]) state.settings[key] = await get("/v1/settings");
  return state.settings[key];
}

// The people of the open workspace, and how a sentence names each of them.
async function people() {
  const key = cacheKey();
  if (!state.people[key]) {
    const page = await get("/v1/members").catch(() => ({ people: [] }));
    const byKey = new Map(page.people.map((person) => [person.key, person]));
    state.people[key] = {
      list: page.people, note: page.note || "",
      get: (who) => byKey.get(who) || null,
      // "Dana Whitfield, IT operator", or what is known in its place. A name kept with the entry wins.
      says: (who, nameThen) => {
        const person = byKey.get(who);
        if (nameThen && person && person.title) return `${nameThen}, ${person.title}`;
        if (person) return person.says;
        return nameThen || ({ system: "DeputyGuard itself", fixture: "the sample's own set-up", collector: "a scripted collector" })[who] || "a sign-in that is no longer a member";
      },
    };
  }
  return state.people[key];
}

// "Recorded Mon 28 Dec 2026, 14:00:07 UTC by Dana Whitfield, IT operator", from a { by, by_says, at, recorded_at }.
function recordedLine(entry, verb = "Recorded") {
  if (!entry) return null;
  const stored = entry.recorded_at ? timeWords(entry.recorded_at, { seconds: true }) : `${when(entry.at)} (the time this computer stored it was not kept then)`;
  return h("span", { class: "recorded-line" }, `${verb} ${stored} by ${entry.by_says || entry.by}.`);
}

// What happened, in order: day headers, then one row per entry with its time, a marker for its kind, a sentence,
// who recorded it and where it came from. Entries after `now` are drawn as still to come.
//   rows: [{ at, kind, text, who, source, recorded_at, href }]   kind: fact | decision | handoff | evidence | due
const KIND_WORDS = { fact: "Fact", decision: "Decision", handoff: "Hand-off", evidence: "Evidence", due: "Due" };
function chronology(rows, { now = null, label = "What happened, in order", empty = "Nothing is recorded yet." } = {}) {
  const sorted = rows.filter((row) => row && row.at).slice().sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  if (!sorted.length) return h("p", { class: "muted" }, empty);
  const rowsList = h("ol", { class: "chrono", "aria-label": label });
  let lastDay = "";
  let ruled = false;
  for (const row of sorted) {
    const said = timeWords(row.at);
    const [dayWords, clock] = [said.slice(0, said.indexOf(",")), said.slice(said.indexOf(",") + 2)];
    const later = Boolean(now) && Date.parse(row.at) > Date.parse(now);
    if (later && !ruled) { rowsList.append(h("li", { class: "chrono-now" }, `Now: ${timeWords(now)}`)); ruled = true; }
    if (dayWords !== lastDay) { rowsList.append(h("li", { class: "chrono-day" }, dayWords)); lastDay = dayWords; }
    const differs = row.recorded_at && Math.abs(Date.parse(row.recorded_at) - Date.parse(row.at)) > 60000;
    const meta = [row.who ? `By ${row.who}` : null, row.source ? `Source: ${row.source}` : null,
      differs ? `Recorded ${timeWords(row.recorded_at, { seconds: true })}` : null].filter(Boolean).join(" · ");
    rowsList.append(h("li", { class: `chrono-row kind-${row.kind in KIND_WORDS ? row.kind : "fact"}${later ? " later" : ""}` },
      h("span", { class: "chrono-time" }, clock),
      h("span", { class: "chrono-mark", "aria-hidden": "true" }),
      h("span", { class: "chrono-body" },
        h("span", { class: "chrono-kind" }, `${KIND_WORDS[row.kind] || KIND_WORDS.fact}. `),
        row.href ? h("a", { href: row.href }, row.text) : row.text,
        meta ? h("span", { class: "chrono-meta" }, meta) : null)));
  }
  if (now && !ruled) rowsList.append(h("li", { class: "chrono-now" }, `Now: ${timeWords(now)}`));
  return rowsList;
}

// One segment per check, grouped under a heading, each saying its state in words as well as by tone.
//   groups: [{ title, checks: [{ label, state, tone }] }]   tone: ok | medium | high | plain | unknown
function checkStrip(groups, label = "Checks") {
  return h("div", { class: "check-strip", role: "group", "aria-label": label }, groups.filter((g) => g.checks.length).map((group) =>
    h("div", { class: "check-group" },
      h("span", { class: "check-group-title" }, `${group.title} · ${group.checks.filter((c) => c.tone === "ok").length} of ${group.checks.length}`),
      h("span", { class: "check-segments" }, group.checks.map((check) =>
        h("span", { class: `check-seg tone-${check.tone || "plain"}`, title: `${check.label}: ${check.state}` },
          h("span", { class: "sr-only" }, `${check.label}: ${check.state}. `)))))));
}

// A button that copies text for the person to send themselves. Nothing leaves this page by itself.
function copyButton(id, label, text) {
  const status = h("span", { class: "muted small", role: "status" });
  const button = h("button", { type: "button", id, class: "quiet-button" }, label);
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(typeof text === "function" ? text() : text);
      status.textContent = "Copied. Nothing was sent: paste it where you send messages.";
    } catch {
      status.textContent = "This browser would not copy. Select the text and copy it yourself.";
    }
  });
  return [button, status];
}

// A button that prints the page in view. The shell hides itself in print.
function printButton(id, label = "Print or save as PDF") {
  return h("button", { type: "button", id, class: "quiet-button", click: () => print() }, label);
}

async function decorate(route, node, args, space) {
  const place = route[3];
  if (!place || !node || !node.querySelector) return node;
  const context = { place, id: args[0] || null, args, node, space, role: state.lens };
  const made = async (where) => {
    const out = [];
    for (const build of blocksAt[`${place}.${where}`] || []) {
      // A block that fails is left out. The screen it sits on is still shown.
      const block = await Promise.resolve().then(() => build(context)).catch(() => null);
      out.push(...[block].flat(Infinity).filter((b) => b instanceof Node));
    }
    return out;
  };
  const top = await made("top");
  const anchor = node.querySelector(":scope > .lede") || node.querySelector(":scope > h1");
  if (top.length && anchor) anchor.after(...top); else if (top.length) node.prepend(...top);
  node.append(...await made("end"));
  return node;
}

const kit = {
  // building and reading
  h, get, send, link, state, table, head, tag, field, options, recorder, evidence, fill, section, risky, download,
  when, day, words, cap, count, list, nm, timeWords, localWords, until, zoneOf, zoneWords, ID,
  render: () => render(), workspace, account, settings, people, recordedLine, chronology, checkStrip, copyButton, printButton,
  role: () => state.lens, principal: () => state.principal,
  viz: { axis, bars, flow, icon, mindmap, sample },
  // adding to the console
  // The sidebar is fixed, so nothing a package puts in these two is drawn. They stay so that adding to them is harmless.
  routes: ROUTES, shortcuts: {}, nav: [], tabs: TABS,
  named: flaggedName,
  extend(place, build) { (blocksAt[place] = blocksAt[place] || []).push(build); },
  // Plain items one package hands another under a name: rows for Today's queue, words for the glossary.
  contribute(name, build) { (offered[name] = offered[name] || []).push(build); },
  async collect(name, context) {
    const found = [];
    for (const build of offered[name] || []) found.push(...[await Promise.resolve().then(() => build(context)).catch(() => [])].flat());
    return found.filter((item) => item !== null && item !== undefined);
  },
  provide(name, fn) { slots[name] = fn; },
  has: (name) => name in slots,
  // What another package offers under a name, or nothing if no package offers it.
  slot: (name, ...args) => (slots[name] ? Promise.resolve().then(() => slots[name](...args)).catch(() => null) : Promise.resolve(null)),
};
for (const module of PACKAGES) module.install(kit);

function start() {
  // The diagram module draws in the namespace of an SVG element this page already holds.
  useNamespace(document.querySelector(".foot-mark").namespaceURI);
  // On a narrow screen the rail is a drawer under the Menu button. It closes when a destination is chosen.
  const side = document.getElementById("side");
  const menu = document.getElementById("menu-button");
  const drawer = (open) => { side.classList.toggle("open", open); menu.setAttribute("aria-expanded", String(open)); };
  menu.addEventListener("click", () => drawer(!side.classList.contains("open")));
  side.addEventListener("click", (event) => { if (event.target instanceof Element && event.target.closest("a")) drawer(false); });
  // "Viewing as" and the workspace switcher open as panels beside their buttons. One is open at a time, and a
  // press anywhere else, a choice inside one or the Escape key closes it.
  for (const [button, box] of popovers()) {
    button.addEventListener("click", () => {
      const open = box.hidden;
      shutPopovers();
      box.hidden = !open;
      button.setAttribute("aria-expanded", String(open));
      const first = open ? box.querySelector("input, a, button") : null;
      if (first) first.focus();
    });
  }
  document.addEventListener("click", (event) => {
    const at = event.target instanceof Element ? event.target : null;
    if (!at || !at.closest(".popover, #principal, #space-toggle") || at.closest(".popover a")) shutPopovers();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    shutPopovers(true);
    if (side.classList.contains("open")) { drawer(false); menu.focus(); }
    const notice = document.getElementById("notice");
    if (notice.open) { notice.open = false; notice.querySelector("summary").focus(); }
  });
  // In a picture, the arrow keys move between its boxes: to the nearest one in the direction pressed.
  document.addEventListener("keydown", (event) => {
    const step = { ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowDown: [0, 1], ArrowUp: [0, -1] }[event.key];
    const from = step && document.activeElement instanceof Element ? document.activeElement.closest("svg.graph a, svg.graph [tabindex]") : null;
    if (!from) return;
    const centre = (el) => { const r = el.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; };
    const [x, y] = centre(from);
    let best = null;
    for (const el of from.closest("svg.graph").querySelectorAll("a, [tabindex]")) {
      if (el === from || el.contains(from) || from.contains(el)) continue;
      const [ex, ey] = centre(el);
      const along = (ex - x) * step[0] + (ey - y) * step[1];
      const across = Math.abs((ex - x) * step[1]) + Math.abs((ey - y) * step[0]);
      if (along <= 4) continue;
      const cost = along + across * 2;
      if (!best || cost < best.cost) best = { el, cost };
    }
    if (best) { event.preventDefault(); best.el.focus(); }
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
  // On a narrow screen a table is read one record at a time. Every table a screen draws, now or later, gets its
  // column's name on each cell, and the style sheet stacks the cells under 720 pixels.
  const main = document.getElementById("main");
  const labelTables = () => {
    for (const grid of main.querySelectorAll("table")) {
      const heads = Array.from(grid.querySelectorAll(":scope > thead > tr > th")).map((th) => th.textContent.trim());
      if (!heads.length) continue;
      grid.classList.add("stack");
      for (const row of grid.querySelectorAll(":scope > tbody > tr")) {
        Array.from(row.cells).forEach((cell, i) => { if (cell.tagName === "TD" && heads[i] && !cell.hasAttribute("data-label")) cell.setAttribute("data-label", heads[i]); });
      }
    }
  };
  new MutationObserver(labelTables).observe(main, { childList: true, subtree: true });
  // The server says which stand-ins this build has. One this page does not already describe is added to the
  // list as the server describes it, so that a new sample can be opened without a change here.
  call("/v1/stand-ins", { signed: false }).then((page) => {
    for (const found of page.stand_ins) {
      const known = PRINCIPALS.find((p) => p.key === found.key);
      if (known) { known.person = found.person; known.role = found.role; known.workspace = found.workspace; known.says = found.label; continue; }
      PRINCIPALS.push({ key: found.key, group: found.kind === "sample" ? `${found.group}, read-only` : "People added to a workspace",
        label: found.label, says: found.label, person: found.person, role: found.role, workspace: found.workspace });
      if (found.kind === "operator") LOCAL_SIGN_INS.add(found.key);
    }
  }).catch(() => null).finally(render);
}

start();
