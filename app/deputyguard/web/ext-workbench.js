// DeputyGuard console: package "workbench" of the next build.
//
// The landing page of every role: who you are here, what needs you, and the one action for each item.
//
// Everything on it is worked out once, by the service, from what this sign-in may read: GET /v1/me/workbench gives
// the rows, their tabs, the alerts, the role's panels, the quick actions and the Needs-you count. This module draws
// what it is given and offers the count to the rest of the console as the slot "needsYou", so the badge in the
// navigation, the line under the heading and the first tab cannot disagree.
//
// A package reads with kit.get and writes with kit.send, which opens only for a path listed in WRITES below.
// It reaches no network itself, keeps nothing in the browser and renders every imported string as text.

// This package records nothing of its own. "Mark as seen" is the notice's own record, written through the console's
// existing path for it.
export const WRITES = [];

let K = null;
let inflight = null;

// Each kind's first row keeps the anchor its section had when this page was a stack of sections.
const ANCHOR = { acceptance: "awaiting", review: "reviewing", requests: "request-notes", quarantine: "quarantine-cases", sources: "source-tasks-today",
  destruction: "destruction-cases", retirement: "retirement-cases", due: "reviews-due", work: "role-work", named: "named-work" };
const RANK = { high: 0, medium: 1, low: 2 };
const TAB_ID = { needs: "queue-mine", others: "queue-others", watching: "queue-watching" };
const TAB_STATE = { needs: "mine", others: "others", watching: "watching" };

const stamp = (value) => {
  const at = value ? Date.parse(/T/.test(value) ? value : `${value}T23:59:59Z`) : NaN;
  return Number.isNaN(at) ? Number.MAX_SAFE_INTEGER : at;
};
// Legal due time first, then anything a hold touches, then consequence, then the nearer due date, then age.
function order(a, b) {
  const legal = (x) => (x.legal && x.due ? 0 : 1);
  return legal(a) - legal(b) || (legal(a) === 0 ? stamp(a.due) - stamp(b.due) : 0) || (a.held ? 0 : 1) - (b.held ? 0 : 1)
    || (RANK[a.consequence] ?? 1) - (RANK[b.consequence] ?? 1) || stamp(a.due) - stamp(b.due) || stamp(a.since) - stamp(b.since);
}

// A screen path as the service gives it ("/incident/…"), or a link another package already built ("#/…").
const toHref = (href, query) => (!href ? null : href.startsWith("#") ? href : K.link(href, query || undefined));

// What another package hands to the queue, in the shape every row has: one object, one ask, one actor, one action
// and a date. An item that is not in that shape is left out: nothing is guessed for it.
function handedRow(item, page) {
  if (!item || typeof item.ask !== "string" || !item.ask || !item.object || !item.object.id) return null;
  const action = item.action && item.action.label ? item.action : { label: "Open", href: item.href };
  const consequence = item.consequence in RANK ? item.consequence : "medium";
  return {
    id: `${item.object.type}:${item.object.id}:${item.ask.toLowerCase()}`, kind: item.kind || "To do", key: "more",
    object: { type: String(item.object.type || "item"), id: String(item.object.id), label: String(item.object.label || "") },
    ask: item.ask, why: item.why || "", actor: item.who && item.who.says ? { key: item.who.key || null, role: null, person: true, says: item.who.says } : null,
    mine: Boolean(item.mine), tab: item.mine && !page.read_only ? "needs" : "others", due: item.due || null, no_date: !item.due,
    due_says: item.due ? `${item.legal ? "Legal deadline" : "Due"} ${K.localWords(String(item.due), true)}` : "No date set",
    legal: Boolean(item.legal), held: Boolean(item.held), consequence, since: item.since || null,
    href: item.href || action.href || null, action: { label: action.label, href: action.href || item.href || null, query: null },
    notices: [], folded: 1, finding: null, handed: true,
  };
}

async function load() {
  const page = await K.get("/v1/me/workbench");
  const handed = (await K.collect("queue", { role: page.role, asOf: page.as_of, workspace: page.workspace })).map((item) => handedRow(item, page)).filter(Boolean);
  if (!handed.length) return page;
  // One row per object and ask: an item about something a row already asks for is folded into that row.
  const same = (a, b) => a.object.type === b.object.type && a.object.id === b.object.id && a.ask.toLowerCase() === b.ask.toLowerCase();
  for (const item of handed) {
    const row = page.rows.find((r) => same(r, item));
    if (row) row.folded += 1; else page.rows.push(item);
  }
  page.rows.sort(order);
  for (const tab of page.tabs) tab.count = page.rows.filter((r) => r.tab === tab.key).length;
  page.needs_you = page.tabs[0].count;
  page.no_date = page.rows.filter((r) => r.no_date).length;
  return page;
}

// The workbench as this sign-in may read it. Two askers in the same moment share one read.
export function read() {
  const key = `${K.state.principal}|${K.state.space || ""}`;
  if (inflight && inflight.key === key) return inflight.promise;
  const promise = load().finally(() => { if (inflight && inflight.promise === promise) inflight = null; });
  inflight = { key, promise };
  return promise;
}

// The number of Needs-you rows for whoever is looking. Offered to the rest of the console as the slot "needsYou".
export const needsYou = async () => (await read()).needs_you;

// "3 need you", in the words the heading line and the navigation share.
export function countWords(page) {
  const n = page.needs_you;
  if (page.read_only) return n ? `${n} to read` : "Nothing to read";
  return n ? `${n} ${n === 1 ? "needs" : "need"} you` : "Nothing needs you";
}

const lower = (title) => String(title || "").replace(/^[A-Z](?=[a-z])/, (c) => c.toLowerCase());

function openFor(since, asOf) {
  const days = Math.floor((Date.parse(asOf) - Date.parse(since)) / 86400000);
  if (!since || Number.isNaN(days) || days < 0) return null;
  return days === 0 ? "Opened today" : `Open for ${K.count(days, "day")}`;
}

// "Mark as seen": one press for every notice folded into a row or an alert. It records that the reader saw them, and
// the row stays where it is until the thing itself is done.
function markSeen(notices) {
  const { h } = K;
  const status = h("span", { class: "muted small", role: "status" });
  const button = h("button", { type: "button", id: `ack-${notices[0].id}` }, "Mark as seen");
  button.addEventListener("click", async () => {
    status.textContent = "Recording.";
    try {
      for (const n of notices) await K.send(`/v1/me/attention/${n.id}/acknowledge`, {});
      K.render();
    } catch (error) {
      status.textContent = `Not recorded: ${error.message}`;
    }
  });
  return [button, status];
}
// What is said about the notices folded into a row or an alert: seen by whom once all are, or that one is waiting
// where this reader can mark it. Nothing is said where the reader can do nothing about it.
function seenState(notices, quiet) {
  const { h } = K;
  const marks = notices.filter((n) => n.can_mark);
  const last = notices.filter((n) => n.seen).pop();
  if (marks.length) return h("span", { class: `${quiet ? "muted small" : "tag plain"} attention-state` }, "Not yet marked as seen");
  if (last && notices.every((n) => n.seen)) return h("span", { class: `${quiet ? "muted small" : "tag ok"} attention-state` }, `${last.state_words}${last.seen_at ? `, ${K.when(last.seen_at)}` : ""}`);
  return null;
}

// --- the line under the heading ----------------------------------------------------------------------------------

export function whoLine(page, extra) {
  const { h } = K;
  return h("p", { class: "wb-who", id: "workbench-who" },
    h("span", { class: "wb-name" }, page.person.name || "No name given"), " · ", h("span", { class: "wb-role" }, page.role_title), " · ",
    h("strong", { id: "workbench-count", "data-count": String(page.needs_you) }, countWords(page)),
    extra || null);
}

// --- one strip for what nobody should miss -----------------------------------------------------------------------

// A hold, a restriction on disposal and a legal deadline that is close, once each and as this role may read them.
export function alerts(page) {
  const { h, tag } = K;
  if (!page.alerts.length) return null;
  const left = (hours) => (hours < 0 ? (hours > -48 ? `overdue by ${-hours} h` : `overdue by ${Math.floor(-hours / 24)} days`) : hours < 72 ? `in ${Math.max(1, hours)} h` : `in ${Math.floor(hours / 24)} days`);
  return h("div", { class: "strip wb-alerts", id: "everyone", role: "region", "aria-label": "Alerts" }, page.alerts.map((a) => {
    const marks = a.notices.filter((n) => n.can_mark);
    const state = seenState(a.notices, true);
    return h("div", { class: `strip-item ${a.tone || "medium"}`, "data-kind": a.kind },
      tag(a.label, a.tone === "hold" ? "hold" : a.tone === "high" ? "high" : "medium"),
      h("span", { class: "wb-alert-says" },
        h("a", { href: toHref(a.href) }, a.object.label),
        a.reference ? [" ", h("span", { class: "mono small" }, a.reference)] : null,
        a.kind === "legal_deadline"
          ? ` · ${a.text} · ${K.localWords(a.due_local, true)}${a.zone ? `, ${a.zone.replace(/_/g, " ")} time` : ""} · ${left(a.hours_left)} · ${a.who ? `Owner: ${a.who}` : "nobody named as its owner"}`
          : `: ${a.text}`),
      state || marks.length ? h("span", { class: "wb-alert-act" }, state, marks.length ? markSeen(marks) : null) : null);
  }));
}

// --- the rows ----------------------------------------------------------------------------------------------------

function who(row, page) {
  const { h, tag } = K;
  if (row.mine && !page.read_only) return h("span", { class: "q-actor yours" }, row.actor && row.actor.person ? "You" : `You, as ${lower(page.role_title)}`);
  if (row.actor && row.actor.says) return h("span", { class: "q-actor" }, row.actor.says);
  return h("span", { class: "q-actor" }, tag("Nobody named", "medium"));
}

function rowCard(row, page, first, extras) {
  const { h, tag } = K;
  const tone = row.held ? "hold" : row.consequence === "high" ? "high" : row.consequence === "low" ? "" : "medium";
  const href = toHref(row.href);
  const act = row.action && row.action.href ? toHref(row.action.href, row.action.query) : href;
  const age = openFor(row.since, page.as_of);
  const marks = row.notices.filter((n) => n.can_mark);
  return h("li", { class: `today-group q-card wb-row ${tone}`, "data-key": row.key, "data-mine": String(Boolean(row.mine)), "data-row": row.id, "data-object": row.object.type, "data-tab": row.tab },
    h("div", { class: "q-body" },
      h("div", { class: "q-head" }, h("span", { class: "q-title" }, href ? h("a", { href }, row.ask) : row.ask), " ",
        h("span", { class: "q-kind", id: first ? ANCHOR[row.key] || null : null }, row.object.label && row.object.label !== row.kind ? `${row.kind} · ${row.object.label}` : row.kind)),
      row.why ? h("p", { class: "q-detail q-why" }, row.why) : null,
      h("div", { class: "q-who" }, who(row, page),
        h("span", { class: `q-due${row.no_date ? " tag medium" : ""}` }, row.due_says),
        age ? h("span", { class: "q-age" }, age) : null,
        row.held ? tag("Under a hold", "hold") : null,
        seenState(row.notices, false),
        marks.length ? h("span", { class: "q-mark" }, markSeen(marks)) : null),
      extras ? extras(row) : null),
    act ? h("a", { class: `next ${row.tab === "needs" && !page.read_only ? "" : "quiet "}q-next`, id: row.id === "workspace:first-list:first_list" ? "add-first" : null, href: act }, row.action.label || "Open") : null);
}

// The three tabs and the list under them. `extras` lets the page add a small form under a row it knows how to
// plan; the row itself is drawn the same for everyone.
export function queue(page, extras) {
  const { h, state } = K;
  const seenKeys = new Set();
  const cards = page.rows.map((row) => { const first = !seenKeys.has(row.key); seenKeys.add(row.key); return { row, el: rowCard(row, page, first, extras) }; });
  const chosen = () => (Object.keys(TAB_STATE).find((key) => TAB_STATE[key] === state.queue) || "needs");
  const none = h("p", { class: "empty", id: "nothing-mine" });
  const emptyWords = {
    needs: page.read_only ? "Nothing has been routed to this role to read. The next tab shows what the people who run this workspace have open."
      : "Nothing needs you from what this workspace holds. The next tab shows what is waiting on other people.",
    others: "Nothing is waiting on anybody else from what this sign-in may read.",
    watching: "Nothing is being watched. A boundary no source covers, or a source that is out of date, would be listed here.",
  };
  const tabs = page.tabs.map((tab) => {
    const button = h("button", { type: "button", class: "seg", id: TAB_ID[tab.key], "data-tab": tab.key }, `${tab.label} (${tab.count})`);
    button.addEventListener("click", () => { state.queue = TAB_STATE[tab.key]; show(); });
    return [tab.key, button];
  });
  const show = () => {
    const which = chosen();
    for (const c of cards) c.el.hidden = c.row.tab !== which;
    none.hidden = cards.some((c) => c.row.tab === which);
    none.textContent = emptyWords[which];
    for (const [key, button] of tabs) button.setAttribute("aria-pressed", String(key === which));
  };
  show();
  return h("section", { class: "wb-queue", id: "workbench-queue", "aria-label": "Your work" },
    h("div", { class: "wb-queue-head", id: "queue-switch" },
      h("div", { class: "segs", role: "group", "aria-label": "Which work to show" }, tabs.map(([, button]) => button)),
      // The order is a rule, not something to read before every visit: it is said when asked for.
      h("span", { class: "wb-tip", id: "queue-order", tabindex: "0", role: "note", "data-tip": page.order_rule, "aria-label": `Order. ${page.order_rule}` }, "Order")),
    none,
    h("ol", { class: "queue plain wb-rows", id: "queue" }, cards.map((c) => c.el)),
    h("p", { class: "muted small", id: "attention-says" }, page.no_date ? `${K.count(page.no_date, "row")} ${page.no_date === 1 ? "has" : "have"} no date set. ` : "", page.says));
}

// --- the role's panels -------------------------------------------------------------------------------------------

function panel(m) {
  const { h } = K;
  return h("section", { class: "card wb-module", id: `module-${m.key.replace(/_/g, "-")}`, "data-key": m.key },
    h("h3", {}, m.title),
    m.bar ? [h("p", { class: "wb-bar-says" }, m.bar.label), h("meter", { class: "wb-meter", min: "0", max: String(Math.max(1, m.bar.of)), value: String(m.bar.figure), "aria-label": m.bar.label })] : null,
    m.lines.length ? h("ul", { class: "plain-list wb-lines" }, m.lines.map((line) => h("li", {},
      line.href ? h("a", { href: toHref(line.href) }, line.text) : h("span", {}, line.text),
      line.due_local ? h("span", { class: "wb-line-when" }, ` ${K.localWords(line.due_local, true)}${line.zone ? `, ${line.zone.replace(/_/g, " ")} time` : ""}`) : null,
      line.detail ? h("span", { class: "muted small wb-line-says" }, ` ${line.detail}`) : null))) : null,
    m.empty ? h("p", { class: "muted small wb-none" }, m.empty) : null,
    m.more ? h("p", { class: "muted small" }, `And ${K.count(m.more, "more", "more")}.`) : null,
    h("p", { class: "wb-see" }, h("a", { class: "wb-see-all", href: toHref(m.see_all.href) }, m.see_all.label)));
}
export const panels = (list) => list.map(panel);

// --- quick actions -----------------------------------------------------------------------------------------------

// Only what works today. An action this sign-in cannot take here is named as text with the reason, and is not a control.
export function quick(page) {
  const { h } = K;
  if (!page.quick_actions.length) return null;
  const open = page.quick_actions.filter((q) => q.allowed);
  const shut = page.quick_actions.filter((q) => !q.allowed);
  const reasons = [...new Set(shut.map((q) => q.why_not).filter(Boolean))];
  return h("section", { class: "card wb-quick", id: "quick-actions" },
    h("h3", {}, "Quick actions"),
    h("ul", { class: "plain-list wb-quick-list" },
      open.map((q) => h("li", {}, h("a", { class: "next quiet wb-quick-link", href: toHref(q.href) }, q.label))),
      shut.map((q) => h("li", { class: "wb-quick-said" }, q.label))),
    reasons.map((text) => h("p", { class: "muted small wb-quick-why" }, text)));
}

export function install(kit) {
  K = kit;
  // The number of Needs-you rows for whoever is looking: the navigation's badge shows this and nothing else.
  kit.provide("needsYou", needsYou);
  kit.contribute("glossary", () => [
    { term: "Needs you", means: "The rows of the workbench whose next action is yours: assigned to you by name, or to the role you hold here while nobody is named. The count beside Workbench in the menu is the number of these rows." },
    { term: "Waiting on others", means: "Rows whose next action belongs to another person or role. They are listed so that you can see them, and nothing is asked of you." },
    { term: "Watching", means: "What nobody can act on from here yet, such as a boundary no source covers. It is listed so that a gap is never read as nothing." },
    { term: "Mark as seen", means: "A record that you read a notice. It does not do the work: the row stays where it is until the thing itself is done." },
  ]);
}
