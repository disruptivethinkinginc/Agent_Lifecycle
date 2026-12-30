// Package "nav" of the next build: where everything sits.
//
// Six sections named for jobs and Settings, each with one name wherever it is shown; the tabs of a section; the
// index of cases; and the new home of every older address. A section hosts the screens that already existed and
// changes nothing they hold: it gives them one title, one place in the sidebar and one line of breadcrumbs.
// Nothing here writes anything.

export const WRITES = [];

let K;

// --- the sections and their tabs ---------------------------------------------------------------------------------
// A tab is shown to a sign-in that holds one of the permissions it needs, so that no tab leads to a refusal. No
// plan adds or removes a tab or a sidebar item: what a plan leaves out says so on its own page.
const tab = (key, label, path, needs = []) => ({ key, label, path, needs });
export const SECTIONS = {
  workbench: { key: "workbench", label: "Workbench", path: "/workbench", tabs: [] },
  inventory: { key: "inventory", label: "Inventory", path: "/inventory", tabs: [] },
  cases: { key: "cases", label: "Cases", path: "/cases", filter: true, tabs: [
    tab("all", "All cases", "/cases"),
    tab("requests", "Requests", "/cases/requests", ["inventory.read"]),
    tab("incidents", "Incidents", "/cases/incidents", ["incidents.read"]),
    tab("exceptions", "Exception cases", "/cases/exceptions", ["compliance.read"]),
    tab("holds", "Holds and matters", "/cases/holds", ["matters.read"]),
    tab("service", "Out of service", "/cases/service", ["inventory.read"]),
    tab("retirement", "Retirement", "/cases/retirement", ["inventory.read"]),
    tab("disposal", "Disposal", "/cases/disposal", ["inventory.read"]),
    tab("offboarding", "Person offboarding", "/cases/offboarding", ["inventory.read"])] },
  obligations: { key: "obligations", label: "Obligations", path: "/obligations", tabs: [
    tab("rule-sets", "Rule sets", "/obligations", ["compliance.read"]),
    tab("deadlines", "Deadlines", "/obligations/deadlines", ["incidents.read"]),
    tab("rules", "Operation rules", "/obligations/rules", ["inventory.read"])] },
  assurance: { key: "assurance", label: "Assurance", path: "/assurance", tabs: [
    tab("examinations", "Examinations", "/assurance", ["compliance.read"]),
    tab("evidence", "Evidence of testing", "/assurance/evidence", ["compliance.read"]),
    tab("providers", "Service providers", "/assurance/providers", ["compliance.read"]),
    tab("rooms", "Audit rooms", "/assurance/rooms", ["compliance.read"]),
    tab("releases", "Documents handed over", "/assurance/releases", ["compliance.read"])] },
  reports: { key: "reports", label: "Reports", path: "/reports", tabs: [
    tab("downloads", "Downloads", "/reports", ["inventory.read"]),
    tab("brief", "Brief", "/reports/brief", ["inventory.read", "brief.read"]),
    tab("board", "Board copy", "/reports/board", ["inventory.read"]),
    tab("previews", "Previews", "/reports/previews", ["compliance.read"]),
    tab("trend", "Trend", "/reports/trend", ["inventory.read", "brief.read"])] },
  settings: { key: "settings", label: "Settings", path: "/settings", tabs: [
    tab("sources", "Sources and imports", "/settings", ["inventory.read"]),
    tab("access", "Access", "/settings/access"),
    tab("plan", "Plan", "/settings/plan", ["inventory.read"]),
    tab("rules", "Data rules", "/settings/rules", ["inventory.read"]),
    tab("notifications", "Notifications", "/settings/notifications", ["inventory.read"]),
    tab("log", "Log", "/settings/log", ["log.read"]),
    tab("glossary", "Glossary", "/settings/glossary")] },
};
// The sidebar: the same six for every role, in this order, and Settings at its foot.
export const MAIN = ["workbench", "inventory", "cases", "obligations", "assurance", "reports"];
// The part of a section a role works in. The sidebar item opens it; every other tab is one press away.
const LANDS = {
  cases: { security: "service", reviewer: "requests", legal: "holds", records: "disposal" },
  obligations: { compliance: "deadlines", legal: "deadlines", privacy: "deadlines", security: "rules" },
};

const may = (space, needs) => !needs.length || (Boolean(space) && needs.some((p) => space.principal.permissions.includes(p)));
const open = (section, space) => section.tabs.filter((t) => may(space, t.needs));

// Where a sidebar item leads for this role in this workspace. Before the workspace is known it is the section itself.
export function landing(key, space, role) {
  const section = SECTIONS[key];
  if (!space || !section.tabs.length) return section.path;
  const tabs = open(section, space);
  const wanted = tabs.find((t) => t.key === (LANDS[key] || {})[role]);
  return (wanted || tabs.find((t) => t.path === section.path) || tabs[0] || section).path;
}

// A section opened by its bare address shows its first tab. Where this sign-in may not open that one, it is taken
// to the first it may. Gives the address to go to instead, or nothing.
export function elsewhere(route, path, space) {
  const section = SECTIONS[route[2]];
  if (!section || !section.tabs.length || path !== section.path || !space) return null;
  const tabs = open(section, space);
  return tabs.length && !tabs.some((t) => t.path === path) ? tabs[0].path : null;
}

// --- the older addresses -----------------------------------------------------------------------------------------
// Each is replaced in the address bar by its new home, so that a saved link still lands.
const MOVED = [
  [/^\/today$/, "/workbench"],
  [/^\/requests(?:\/(?:waiting|access))?$/, "/cases/requests"],
  [/^\/requests\/(service|retirement|disposal)$/, (m) => `/cases/${m[1]}`],
  [/^\/matters$/, "/cases/holds"],
  [/^\/offboardings$/, "/cases/offboarding"],
  [/^\/deadlines$/, "/obligations/deadlines"],
  [/^\/rules$/, "/obligations/rules"],
  [/^\/reports\/reviews$/, "/assurance"],
  [/^\/reports\/downloads$/, "/reports"],
  [/^\/providers$/, "/assurance/providers"],
  [/^\/audit-rooms$/, "/assurance/rooms"],
  [/^\/releases$/, "/assurance/releases"],
  [/^\/brief$/, (m, query) => (query.get("copy") === "board" ? "/reports/board" : "/reports/brief")],
  [/^\/previews$/, "/reports/previews"],
  [/^\/trend$/, "/reports/trend"],
  [/^\/sources(?:\/sources)?$/, "/settings"],
  [/^\/sources\/([a-z]+)$/, (m) => `/settings/${m[1]}`],
  [/^\/people$/, "/settings/access"],
  [/^\/log$/, "/settings/log"],
  [/^\/notifications$/, "/settings/notifications"],
  [/^\/words$/, "/settings/glossary"],
];
// The new home of an older address, or nothing. The rest of the address is kept, less what the new one already says.
export function moved(path, query) {
  for (const [pattern, to] of MOVED) {
    const match = pattern.exec(path);
    if (!match) continue;
    const target = typeof to === "function" ? to(match, query) : to;
    const rest = new URLSearchParams(query);
    if (target === "/reports/board" || target === "/reports/brief") rest.delete("copy");
    return { path: target, query: rest.toString() };
  }
  return null;
}
const resolved = (path) => { const to = moved(path, new URLSearchParams()); return to ? to.path : path; };

// --- where each screen belongs -----------------------------------------------------------------------------------
// By the name of the screen's place: its section, and the tab of that section it sits under. A record belongs to
// the section of the thing it is: an incident to Cases, a deadline to Obligations, an examination to Assurance.
const under = (n) => (path) => path.split("/")[n] || null;
const HOME = {
  welcome: [""], choose: ["workbench"], today: ["workbench"], mine: ["workbench"],
  inventory: ["inventory"], asset: ["inventory"], product: ["inventory"], owner: ["inventory"], evidence: ["inventory"],
  groups: ["inventory"], "retention-system": ["inventory"],
  cases: ["cases", (path) => under(2)(path) || "all"], requests: ["cases", (path) => under(2)(path) || "requests"],
  "request-new": ["cases", "requests"], request: ["cases", "requests"],
  "quarantine-new": ["cases", "service"], quarantine: ["cases", "service"], "quarantine-report": ["cases", "service"],
  "retirement-new": ["cases", "retirement"], retirement: ["cases", "retirement"], "retirement-record": ["cases", "retirement"],
  "retirement-recovery": ["cases", "retirement"], "retention-recipes": ["cases", "retirement"], "retention-kinds": ["cases", "retirement"],
  "destruction-new": ["cases", "disposal"], destruction: ["cases", "disposal"], "destruction-proof": ["cases", "disposal"],
  proof: ["cases"], matters: ["cases", "holds"], matter: ["cases", "holds"], exception: ["cases", "exceptions"],
  incident: ["cases", "incidents"], offboardings: ["cases", "offboarding"], offboarding: ["cases", "offboarding"],
  obligations: ["obligations", "rule-sets"], deadlines: ["obligations", "deadlines"], rules: ["obligations", "rules"],
  retention: ["obligations", "rule-sets"],
  examinations: ["assurance", "examinations"], exam: ["assurance", "examinations"], sample: ["assurance", "examinations"],
  decision: ["assurance", "examinations"], sampling: ["assurance", "examinations"], assurance: ["assurance", "evidence"],
  providers: ["assurance", "providers"], "audit-rooms": ["assurance", "rooms"], releases: ["assurance", "releases"],
  reports: ["reports", "downloads"], "retention-ledger": ["reports", "downloads"], brief: ["reports", (path) => (path === "/reports/board" ? "board" : "brief")],
  previews: ["reports", "previews"], report: ["reports", "previews"], trend: ["reports", "trend"],
  sources: ["settings", (path) => ({ plan: "plan", rules: "rules" })[under(2)(path)] || "sources"], preview: ["settings", "sources"],
  add: ["settings", "sources"], people: ["settings", "access"], notifications: ["settings", "notifications"], log: ["settings", "log"],
  words: ["settings", "glossary"], pilot: ["settings"], leaving: ["settings"],
};
// A new address that shows a screen which already exists, found by the name of its place.
const HOSTED = [
  [/^\/workbench$/, "today"],
  [/^\/cases\/(requests|service|retirement|disposal)$/, "requests", (view) => (type) => view(type === "requests" ? "access" : type)],
  [/^\/cases\/holds$/, "matters"],
  [/^\/cases\/offboarding$/, "offboardings"],
  [/^\/obligations\/deadlines$/, "deadlines"],
  [/^\/obligations\/rules$/, "rules"],
  [/^\/assurance\/evidence$/, "assurance"],
  [/^\/assurance\/providers$/, "providers"],
  [/^\/assurance\/rooms$/, "audit-rooms"],
  [/^\/assurance\/releases$/, "releases"],
  [/^\/reports\/brief$/, "brief"],
  [/^\/reports\/board$/, "brief", (view) => () => { K.state.query.set("copy", "board"); return view(); }],
  [/^\/reports\/previews$/, "previews"],
  [/^\/reports\/trend$/, "trend"],
  [/^\/settings(?:\/(connections|signals|imports|plan|rules))?$/, "sources"],
  [/^\/settings\/access$/, "people"],
  [/^\/settings\/notifications$/, "notifications"],
  [/^\/settings\/log$/, "log"],
  [/^\/settings\/glossary$/, "words"],
];

// Once every package has added its screens: give each new address its screen, and every screen its home. A route
// is [pattern, view, section, place, tab]: the tab is a key, or works one out from the address.
let settled = false;
export function settle(routes) {
  if (settled) return;
  settled = true;
  const first = (place) => routes.find((route) => route[3] === place);
  const hosted = [];
  for (const [pattern, place, wrap] of HOSTED) {
    const found = first(place);
    if (found) hosted.push([pattern, wrap ? wrap(found[1]) : found[1], found[2], place]);
  }
  routes.unshift(...hosted);
  for (const route of routes) {
    const home = HOME[route[3]];
    if (!home) continue;
    route[2] = home[0];
    route[4] = home[1] || null;
  }
}

// Where an address sits: its section, its tab, and whether the screen is the tab's own page (as opposed to a
// record that belongs under it).
export function locate(route, path) {
  const section = route ? SECTIONS[route[2]] || null : null;
  const key = route && typeof route[4] === "function" ? route[4](path) : route ? route[4] : null;
  const at = section ? section.tabs.find((t) => t.key === key) || null : null;
  const page = Boolean(section) && section.tabs.length > 0 && (path === section.path || path.startsWith(`${section.path}/`));
  return { section, tab: at, page: page && Boolean(at) };
}

// --- the frame of a section's page -------------------------------------------------------------------------------

// What a hosted screen drew for the navigation it used to sit in. The section's own tabs replace it.
const HOSTS = {
  requests(node, at) {
    for (const own of node.querySelectorAll("#request-tabs")) own.remove();
    // Requests opens on what waits on the person signed in, with the access requests under it.
    const waiting = node.querySelector("#panel-waiting");
    if (at.key === "requests" && waiting && waiting.textContent.trim()) waiting.hidden = false;
  },
  sources(node, at) {
    const strip = node.querySelector("#settings-sections");
    if (!strip) return;
    if (at.key === "sources") {
      for (const key of ["plan", "rules"]) { const button = strip.querySelector(`#settings-tab-${key}`); if (button) button.remove(); }
      return;
    }
    strip.remove();
    const title = node.querySelector(`#settings-${at.key} > h2`);
    if (title) title.remove();
  },
};

function tabStrip(section, at, space) {
  const { h, link } = K;
  // Settings keeps the names two of its tabs had as buttons, so that what pressed them before still finds them.
  const named = (t) => (section.key === "settings" && (t.key === "plan" || t.key === "rules") ? `settings-tab-${t.key}` : `tab-${section.key}-${t.key}`);
  return h("nav", { class: "tabs no-print", id: "section-tabs", "aria-label": `Parts of ${section.label}` },
    open(section, space).map((t) => h("a", { href: link(t.path), id: named(t), "aria-current": t.key === at.key ? "page" : null }, t.label)));
}

// Cases has one index. Its types are a filter, and a case is started from the same bar.
function caseBar(section, at, space) {
  const { h, link, field } = K;
  const types = open(section, space);
  const pick = h("select", { id: "case-type" }, types.map((t) => h("option", { value: t.key, selected: t.key === at.key }, t.label)));
  pick.addEventListener("change", () => { const to = types.find((t) => t.key === pick.value); if (to) location.hash = link(to.path); });
  const panel = h("div", { class: "card", id: "new-case-panel", hidden: true });
  const start = h("button", { type: "button", class: "primary", id: "new-case", "aria-expanded": "false", "aria-controls": "new-case-panel" }, "New case");
  start.addEventListener("click", () => {
    panel.hidden = !panel.hidden;
    start.setAttribute("aria-expanded", String(!panel.hidden));
    if (!panel.hidden) newCase(panel, space);
  });
  return [h("div", { class: "toolbar case-bar no-print", id: "case-bar" }, field("case-type", "Type of case", pick), start), panel];
}

// What can be started from the index, and where each begins. Starting records nothing by itself: each leads to the
// screen that already asks for what the case needs, and that screen records it.
const KINDS = [
  { key: "access", label: "Draft an access request", needs: "requests.propose", to: () => ["/requests/new"],
    says: "This opens the draft form. A draft asks nobody for anything and changes no access." },
  { key: "service", label: "Take a system out of service", needs: "quarantine.manage", system: true, to: (id) => [`/quarantine/new/${id}`],
    says: "This opens the out-of-service preview for that system: what stopping it would involve. Nothing is recorded until you ask for the case there." },
  { key: "retirement", label: "Retire a system", needs: "retirement.manage", system: true, to: (id) => [`/retirement/new/${id}`],
    says: "This opens the retirement preview for that system: what ending it for good would involve. Nothing is recorded until you draft the case there." },
  { key: "disposal", label: "Plan the disposal of what a retired system left", needs: "destruction.manage", system: true, to: (id) => [`/destruction/new/${id}`],
    says: "This opens the disposal preview for that system, which says whether a disposal case can be drafted yet and what stops it." },
  { key: "incident", label: "Record an incident", needs: "incidents.manage", to: () => ["/obligations/deadlines", { at: "incident-report-form" }],
    says: "This opens the incident form, under Obligations, Deadlines. Recording an incident starts no clock by itself." },
  { key: "hold", label: "Open a matter, to place a hold", needs: "matters.manage", to: () => ["/cases/holds", { at: "open-matter" }],
    says: "This opens the form for a new matter. Its title is shown to counsel and to nobody else." },
  { key: "offboarding", label: "Start a person's offboarding", needs: "ownership.assign", to: () => ["/inventory/owners"],
    says: "This opens the people named on systems. An offboarding record is opened from the person's own page." },
];
async function newCase(panel, space) {
  const { h, link, field, fill } = K;
  const kinds = KINDS.filter((kind) => space.principal.permissions.includes(kind.needs));
  if (!kinds.length) {
    fill(panel, h("p", { id: "new-case-none" }, space.workspace.synthetic
      ? "This is a sample, and a sample is read-only: no case can be started in it. A workspace of your own takes them."
      : "This sign-in's role starts no case here. The IT operator, the security lead, the compliance officer and counsel each start their own kinds."));
    return;
  }
  const kind = h("select", { id: "new-case-kind" }, h("option", { value: "" }, "Choose a kind of case"), kinds.map((k) => h("option", { value: k.key }, k.label)));
  const system = h("select", { id: "new-case-system" }, h("option", { value: "" }, "Choose a system"));
  const which = h("div", { id: "new-case-which", hidden: true }, field("new-case-system", "Which system", system));
  const says = h("p", { class: "muted", id: "new-case-says", role: "status" }, "Choose what kind of case to start.");
  const go = h("button", { type: "button", class: "primary", id: "new-case-go", hidden: true }, "Continue");
  let listed = false;
  const choose = async () => {
    const chosen = kinds.find((k) => k.key === kind.value);
    which.hidden = !(chosen && chosen.system);
    if (chosen && chosen.system && !listed) {
      listed = true;
      const page = await K.get("/v1/agents", { limit: 200 }).catch(() => null);
      for (const a of page ? page.agents : []) system.append(h("option", { value: a.id }, `${a.display_name || a.key || "A system with no name"}${a.key ? ` (${a.key})` : ""}`));
    }
    const ready = Boolean(chosen) && (!chosen.system || Boolean(system.value));
    go.hidden = !ready;
    says.textContent = !chosen ? "Choose what kind of case to start." : ready ? chosen.says : "Choose the system the case is about.";
  };
  kind.addEventListener("change", choose);
  system.addEventListener("change", choose);
  go.addEventListener("click", () => {
    const chosen = kinds.find((k) => k.key === kind.value);
    if (chosen) location.hash = link(...chosen.to(system.value));
  });
  fill(panel, h("h3", {}, "Start a case"), h("div", { class: "form-grid" }, field("new-case-kind", "What kind", kind), which), says, h("div", { class: "row" }, go));
  kind.focus();
}

// Put a section's page in its frame: the section's name as the title, its tabs, then the screen under the tab's
// own name. The screen's old title, tabs and trail are taken out, so that the destination has one name.
export function frame(route, path, node, space, role) {
  if (!node || !node.querySelector) return node;
  const { h } = K;
  const title = node.querySelector("h1");
  // The workbench is the landing page. Until its own heading is built it carries the name the sidebar gives it.
  if (route[3] === "today" && title && title.textContent.trim() === "Today") {
    title.textContent = "Workbench";
    document.title = "Workbench · DeputyGuard";
  }
  const at = locate(route, path);
  if (!at.page || role === "board" || !title) return node;
  const adjust = HOSTS[route[3]];
  if (adjust) adjust(node, at.tab);
  const under_ = h("h2", { class: "tab-title", id: "tab-title" }, at.tab.label);
  if (title.id) under_.setAttribute("data-was", title.id);
  title.replaceWith(under_);
  for (const trail of node.querySelectorAll(":scope > p.crumbs")) trail.remove();
  const top = [h("h1", { class: at.section.key === "reports" ? "no-print" : null, id: "section-title" }, at.section.label),
    at.section.filter ? caseBar(at.section, at.tab, space) : tabStrip(at.section, at.tab, space)].flat();
  node.prepend(...top);
  document.title = `${at.tab.label} · ${at.section.label} · DeputyGuard`;
  return node;
}

// The breadcrumb: the section, the tab the screen sits under, every record between, then the screen's own name.
// A screen may state a trail of its own; steps of it that only repeat a section or a tab are left out.
export function trail(route, path, node) {
  const at = locate(route, path);
  const title = node && node.querySelector ? node.querySelector("h1") : null;
  const here = at.page && title && title.id === "section-title" ? at.tab.label : title ? title.textContent.trim() : "";
  const steps = [];
  if (at.section && at.section.label !== here) steps.push({ label: at.section.label, path: at.section.path });
  if (at.tab && at.tab.label !== here) steps.push({ label: at.tab.label, path: at.tab.path });
  const own = node && node.querySelector && route && route[3] !== "evidence" ? node.querySelector(":scope > p.crumbs") : null;
  if (own) {
    for (const step of own.querySelectorAll("a")) {
      const to = resolved((step.getAttribute("href") || "").slice(1).split("?")[0]);
      const root = Object.values(SECTIONS).some((s) => to === s.path || to.startsWith(`${s.path}/`));
      if (!root && to !== "/" && step.textContent.trim()) steps.push({ label: step.textContent.trim(), href: step.getAttribute("href"), id: step.id || null });
    }
    own.remove();
  }
  return { steps, here };
}

// --- the index of cases --------------------------------------------------------------------------------------------
// One list of every case this sign-in may read, each read through its own list and under its own permission. A
// kind the sign-in may not read is not asked for, so no row and no count tells of it.
const LISTS = [
  { key: "requests", type: "Request", path: "/v1/access-requests", needs: "inventory.read", rows: (page) => page.requests.map((r) => ({
    ref: `Access to ${r.resource}`, href: `/requests/${r.id}`, about: r.asset.name || "A system with no name", stands: K.cap(K.words(r.state)), at: r.requested_at })) },
  { key: "incidents", type: "Incident", path: "/v1/incidents", needs: "incidents.read", rows: (page) => page.incidents.map((i) => ({
    ref: i.number, href: `/incident/${i.id}`, about: i.title, stands: i.open_clocks ? `${K.count(i.open_clocks, "clock")} running${i.awaiting_review ? ", awaiting counsel's review" : ""}` : "No clock running" })) },
  { key: "exceptions", type: "Exception case", path: "/v1/exceptions", needs: "compliance.read", rows: (page) => page.cases.map((c) => ({
    ref: c.number, href: `/exception/${c.id}`, about: `${K.cap(c.gap_says)} · decision ${c.decision.ref}`, stands: `${K.cap(K.words(c.state))}${c.due ? `, due ${c.due}` : ""}${c.overdue ? ", overdue" : ""}` })) },
  { key: "holds", type: "Hold or matter", path: "/v1/matters", needs: "matters.read", rows: (page) => page.matters.map((m) => ({
    ref: m.number, href: `/matter/${m.id}`, about: m.title, stands: `${K.count(m.holds.filter((x) => x.state === "in_force").length, "hold")} in force` })) },
  { key: "service", type: "Out of service", path: "/v1/quarantines", needs: "inventory.read", rows: (page) => page.cases.map((c) => ({
    ref: c.number, href: `/quarantine/${c.id}`, about: c.asset.name || "A system with no name", stands: c.headline })) },
  { key: "retirement", type: "Retirement", path: "/v1/retirements", needs: "inventory.read", rows: (page) => page.cases.map((c) => ({
    ref: c.number, href: `/retirement/${c.id}`, about: c.asset.name || "A system with no name", stands: c.headline })) },
  { key: "disposal", type: "Disposal", path: "/v1/destructions", needs: "inventory.read", rows: (page) => page.cases.map((c) => ({
    ref: c.number, href: `/destruction/${c.id}`, about: c.asset.name || "A system with no name", stands: c.headline })) },
  { key: "offboarding", type: "Person offboarding", path: "/v1/offboardings", needs: "inventory.read", rows: (page) => page.offboardings.map((r) => ({
    ref: `Last day ${r.last_day}`, href: `/offboarding/${r.id}`, about: r.person.name, stands: `${r.state === "open" ? "Open" : "Closed"}, ${r.progress.done} of ${r.progress.total} tasks ticked` })) },
];
async function viewCases(type) {
  const { h, link, table, named } = K;
  const space = await K.workspace();
  const wanted = LISTS.filter((list) => (!type || list.key === type) && space.principal.permissions.includes(list.needs));
  // A type this sign-in may not read is refused. It is never answered with "none".
  if (type && !wanted.length) throw Object.assign(new Error("This sign-in is not permitted to see that."), { status: 403 });
  // A list that cannot be read just now, or that the plan leaves out, is named under the table. It is never shown as empty.
  const read = await Promise.all(wanted.map((list) => K.get(list.path).then((page) => ({ list, rows: list.rows(page) })).catch((error) => ({ list, rows: null, why: error.message || "It could not be read." }))));
  const rows = read.flatMap(({ list, rows: found }) => (found || []).map((row) => ({ ...row, type: list.type })));
  const missing = read.filter((x) => x.rows === null);
  const label = type ? SECTIONS.cases.tabs.find((t) => t.key === type).label : "All cases";
  return h("div", { id: "cases-page" },
    K.head(label, null),
    h("p", { class: "muted small", id: "cases-count" }, `${K.count(rows.length, "case")}${type ? "" : `, of ${K.count(wanted.length - missing.length, "kind")} this sign-in may read`}.`),
    rows.length ? h("div", { id: "cases-index" }, table([
      { label: "Type", cell: (r) => r.type },
      { label: "Case", cell: (r) => h("a", { href: link(r.href) }, named(r.ref)) },
      { label: "About", cell: (r) => named(r.about || "") },
      { label: "Where it stands", cell: (r) => r.stands || "" },
    ], rows)) : h("p", { class: "empty", id: "cases-none" }, type ? `No case of this type is recorded in this workspace.` : "No case is recorded in this workspace yet. New case starts one."),
    missing.length ? h("p", { class: "muted small", id: "cases-missing" }, `Not in this list: ${missing.map((x) => `${x.list.type.toLowerCase()} (${x.why})`).join("; ")}`) : null);
}

export function install(kit) {
  K = kit;
  const { h } = kit;
  kit.routes.push([/^\/cases(?:\/(incidents|exceptions))?$/, viewCases, "cases", "cases"]);

  // Groups left the sidebar. Until the inventory counts its conditions itself, the page is one press from Inventory,
  // on every plan: a plan that leaves groups out says so on the page, the same by this link as by its address.
  kit.extend("inventory.end", () => h("p", { class: "muted small no-print", id: "inventory-more" },
    h("a", { id: "groups-link", href: kit.link("/groups") }, "Groups"), ": systems and applications that share something worth acting on."));
  // Lists are added under Settings, where the sources are.
  kit.extend("sources.top", ({ node }) => {
    const part = node.querySelector("#settings-sources");
    if (part && !part.hidden) part.prepend(h("p", { class: "no-print", id: "add-information" }, h("a", { class: "next quiet", href: kit.link("/add") }, "Add information")));
    return null;
  });
}
