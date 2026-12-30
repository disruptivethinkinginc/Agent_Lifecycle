// DeputyGuard console: package "agent" (next build).
//
// One system's record: the facts at its top, where records disagree, one next step for the role that is reading,
// tabs that hold everything on the page, what is linked to the system, one line of provenance per fact with the
// rest a press away, a word after each recorded action, and a person added in the place an owner is chosen.
//
// A package reads with kit.get and writes with kit.send. This one has no path of its own to write to: a person is
// added through the inventory package's one flow. Every imported string is rendered as text.
import { addPerson } from "./ext-inventory.js";
import { chip, evidenceNames } from "./ext-record.js";

export const WRITES = [];

let K = null;

const NOT_SHOWN = "Not shown to this role";
const RISK_TONE = { high: "high", medium: "medium", low: "plain" };
const APPROVAL = { approved: ["Approved", "ok"], claimed: ["Approval claimed, no record", "medium"], out_of_date: ["Approval out of date", "medium"], none: ["No approval on record", "plain"] };
// How firmly a thing is known, in the width of one line. The scale's own words stand in the details.
const SHORT = { system: "scripted connection", file: "uploaded file", person: "entered by a person, not verified", asked: "asked, not confirmed", open: "not confirmed", unknown: "not known" };

// --- one line per fact, with the rest a press away (AGT-5) ------------------------------------------------------

let serial = 0;
let openBox = null;                                   // { box, button } of the one that is open

function shut(focus = false) {
  if (!openBox) return;
  const { box, button } = openBox;
  openBox = null;
  box.hidden = true;
  button.setAttribute("aria-expanded", "false");
  if (focus && button.isConnected) button.focus({ preventScroll: true });
}

// Beside its button, inside the window, on the side with more room. It is placed against the window and not the
// page, so that a table that scrolls sideways does not cut it off, and it closes as soon as anything scrolls.
function place(box, at) {
  const EDGE = 10;
  const under = innerHeight - at.bottom - EDGE - 6;
  const over = at.top - EDGE - 6;
  const down = under >= Math.min(box.scrollHeight + 2, 300) || under >= over;
  box.style.maxHeight = `${Math.max(120, Math.min(360, down ? under : over))}px`;
  const size = box.getBoundingClientRect();
  box.style.left = `${Math.max(EDGE, Math.min(at.left, document.documentElement.clientWidth - size.width - EDGE))}px`;
  box.style.top = `${down ? at.bottom + 6 : at.top - size.height - 6}px`;
}

// A button and the panel it opens. The panel is in the page from the start, so that a search of the page and a
// reader of its text find what it holds. It opens where there is room for it, inside the window.
export function details(about, ...content) {
  const { h } = K;
  serial += 1;
  const id = `prov-${serial}`;
  const box = h("div", { class: "prov-pop", id, role: "group", "aria-label": `Where this comes from: ${about}`, tabindex: "-1", hidden: true }, content);
  for (const part of box.querySelectorAll("details")) part.open = true;
  const button = h("button", { type: "button", class: "prov-more", "aria-expanded": "false", "aria-controls": id, "aria-label": `Details: ${about}`, title: "Where this comes from" }, "Details");
  button.addEventListener("click", () => {
    const wasOpen = openBox && openBox.box === box;
    shut();
    if (wasOpen) return;
    box.hidden = false;
    place(box, button.getBoundingClientRect());
    button.setAttribute("aria-expanded", "true");
    openBox = { box, button };
    box.focus({ preventScroll: true });
  });
  return h("span", { class: "prov-hold" }, button, box);
}

// Source, date and how firmly it is known, on one line. Nothing is dropped: the whole statement of the source, who
// brought it in and the records themselves are in the panel.
export function provenance(known, evidence, about, extra = null) {
  const { h } = K;
  if (!known) return null;
  const records = evidenceNames(evidence);
  if (!known.source && !known.at && !records) return h("span", { class: "prov" }, chip(known));
  const at = known.at ? K.day(known.at) : null;
  return h("span", { class: "prov" },
    h("span", { class: "prov-line" }, known.source ? [K.named(known.source), " · "] : null, at ? `${at} · ` : null, SHORT[known.basis] || SHORT.unknown),
    details(about, chip(known), extra, records));
}

// --- the header (AGT-1 to AGT-3) --------------------------------------------------------------------------------

const person = (fact) => (fact.name ? (K.ID.test(fact.person_id || "") ? K.h("a", { href: K.link(`/owners/${fact.person_id}`) }, K.named(fact.name)) : K.named(fact.name)) : K.h("span", { class: "unset" }, "Nobody"));

function cell(key, label, value, note, more) {
  const { h } = K;
  return h("div", { class: "rec-fact", id: `fact-${key}` },
    h("dt", {}, label, more || null),
    h("dd", {}, h("span", { class: "rec-value" }, value), note ? h("span", { class: "rec-note" }, note) : null));
}

// The lifecycle package keeps the stage, the tier and the approval record once it is merged. Until then each says
// what the record holds today.
async function facts(page) {
  const { h, tag, day, slot } = K;
  const f = page.facts;
  const id = page.asset.id;
  const [stage, tier, approval] = await Promise.all([slot("stage", id), slot("tier", id), slot("approvalRecord", id)]);
  const more = (fact, about, extra) => (fact && fact.known ? details(about, chip(fact.known), extra || null, evidenceNames(fact.evidence)) : null);
  const claim = f.tier.claim;
  const ok = approval && approval.state in APPROVAL ? approval : f.approval;
  const [okSays, okTone] = APPROVAL[ok.state] || APPROVAL.none;
  const review = f.next_review;
  const rules = f.rules;
  const applies = rules ? rules.sets.filter((s) => s.decision === "applies") : [];
  const since = stage ? stage.since : f.stage.since;
  return { approval: ok, node: h("dl", { class: "rec-facts", id: "record-facts" },
    cell("stage", "Stage", (stage && stage.label) || f.stage.says, since ? `Since ${day(since)}` : null, more(f.stage, "its stage")),
    cell("tier", "Risk tier", tier && tier.tier ? tag(K.cap(tier.tier), RISK_TONE[tier.tier]) : h("span", { class: "unset" }, f.tier.says),
      claim ? [h("strong", { class: claim.value === "high" ? "claim-high" : null }, `Risk class ${claim.value}`), " says ", K.named(claim.source)] : tier && tier.reason ? tier.reason : "No source states a risk class",
      more(f.tier, "the risk class a source states", h("p", {}, claim ? `${claim.says}. It is that source's claim, not a tier worked out here.` : "", claim && claim.also.length ? ` ${K.list(claim.also)} ${claim.also.length === 1 ? "says" : "say"} the same.` : ""))),
    cell("accountable", "Accountable owner", person(f.accountable), f.accountable.proposed ? ["Proposed: ", K.named(f.accountable.proposed), ", not yet accepted"] : f.accountable.note ? h("span", { class: "flag" }, K.cap(f.accountable.note)) : f.accountable.basis === "accepted" ? "Accepted here" : f.accountable.name ? "Named by a source" : null, more(f.accountable, "its accountable owner")),
    cell("technical", "Technical owner", person(f.technical), f.technical.note ? h("span", { class: "flag" }, K.cap(f.technical.note)) : f.technical.name ? "Named by a source" : null, more(f.technical, "its technical owner")),
    cell("approval", "Approval", tag(okSays, okTone), ok.at ? [day(ok.at), ok.approver ? [", ", K.named(ok.approver)] : null, ok.version ? [", version ", K.named(ok.version)] : null, ok.expiry ? `, until ${day(ok.expiry)}` : null] : null,
      more(f.approval, "its approval", f.approval.detail ? h("p", {}, f.approval.detail) : null)),
    cell("rules", "Rule sets", rules ? (applies.length ? h("a", { href: K.link("/obligations", { at: "applicability" }) }, rules.says) : rules.says) : h("span", { class: "unset" }, NOT_SHOWN),
      applies.length ? applies.map((s) => K.cap(s.title.replace(/^Example rule set: /, ""))).join("; ") : null, rules ? more(rules, "its rule sets", rules.sets.map((s) => h("p", {}, h("strong", {}, `${s.title}. `), s.says, s.basis ? ` ${s.basis}.` : ""))) : null),
    cell("review", "Next review", review.date ? day(review.date) : h("span", { class: "unset" }, review.says),
      review.overdue ? h("span", { class: "flag" }, "Overdue") : review.asked ? `Asked for by ${review.asked.by_says}` : null, more(review, "its next review")),
    cell("items", "Open items", f.open_items.count ? goesTo(h("a", { id: "open-items", href: K.link(`/asset/${id}`, { at: "open-here" }) }, f.open_items.says), "open-here") : f.open_items.gaps ? h("a", { id: "open-items", href: K.link(`/asset/${id}`, { part: "linked" }) }, f.open_items.says) : f.open_items.says, f.open_items.count ? f.open_items.items[0].title : f.open_items.gaps ? "In an examination, listed under Linked" : null, null)) };
}

function conflictLine(c) {
  const { h, tag } = K;
  return h("li", { class: "conflict", id: `conflict-${c.key}` },
    h("span", {}, h("strong", {}, c.says), " ",
      h("span", { class: "conflict-readings" }, c.readings.map((r, i) => [i ? "; " : "", h("span", {}, K.named(r.source), i || c.key !== "approval" ? ": " : " ", r.says.replace(/\.$/, ""))]), ".")),
    details(c.says, h("ul", { class: "readings" }, c.readings.map((r) => h("li", {}, h("strong", {}, K.named(r.source), ": "), r.says, r.at ? ` (${K.day(r.at)})` : "", r.source === c.governs ? [" ", tag("Governs", "medium")] : null))), h("p", {}, c.why)));
}

// A link to a control on this page goes to it without drawing the page again. Opened in a new tab it still works.
function goesTo(anchor, at) {
  anchor.addEventListener("click", (event) => { if (event.metaKey || event.ctrlKey || event.shiftKey) return; event.preventDefault(); land(at); });
  return anchor;
}

// One button, and it lands on the control it names. A step a sample cannot take says why beside it.
function stepNode(step) {
  const { h } = K;
  const go = h("a", { class: step.kind === "do" ? "next" : "next quiet", id: "next-step-go", href: step.href ? withAt(step.href) : K.link(location.hash.slice(1).split("?")[0], { at: step.at }) }, step.label);
  if (!step.href) goesTo(go, step.at);
  return h("div", { class: "rec-next", id: "next-step", "data-step": step.key },
    h("p", { class: "rec-next-why" }, h("span", { class: "rec-next-label" }, "Next step"), " ", step.why), go,
    step.refused ? h("p", { class: "rec-refused" }, step.refused) : null);
}

function withAt(href) {
  const [path, query = ""] = href.split("?");
  return K.link(path, Object.fromEntries(new URLSearchParams(query)));
}

// Where the lifecycle package is present, its first step for this reader is the step of the record: it holds the form.
// A sample offers none of those forms, so there the step stays the one worked out from what is on record.
async function lifecycleStep(id) {
  if (!K.has("lifecycleForms")) return null;
  const said = await K.get(`/v1/assets/${id}/lifecycle`).catch(() => null);
  const step = said && !said.synthetic && Array.isArray(said.steps) ? said.steps.find((s) => s.mine) : null;
  if (!step || !(step.at || step.href)) return null;
  const away = !step.at || step.key === "not_allowed";
  return { key: `lifecycle_${step.key}`, kind: "do", label: step.action, why: /[.?!]$/.test(step.ask) ? step.ask : `${step.ask}.`, can: true, refused: null, at: away ? null : step.at, href: away ? step.href : null };
}

export async function header(page, { title, unusual, hold }) {
  const { h } = K;
  page.next_step = await lifecycleStep(page.asset.id) || page.next_step;
  const [top, given] = await Promise.all([facts(page), K.slot("nextStep", { kind: "asset", id: page.asset.id })]);
  // Where the record of approvals has moved on, the claim no longer stands against it.
  const conflicts = page.conflicts.filter((c) => c.key !== "approval" || top.approval.state === "claimed" || top.approval.state === "out_of_date");
  return h("section", { class: "rec-head", id: "record-head", "aria-label": "The facts of this record" },
    h("div", { class: "rec-top" },
      h("div", { class: "rec-name" }, title,
        h("p", { class: "rec-id" }, page.asset.key ? h("span", { class: "mono" }, page.asset.key) : null, h("span", {}, page.asset.type_says), unusual)),
      given instanceof Node ? h("div", { class: "rec-next", id: "next-step" }, given) : stepNode(page.next_step)),
    hold,
    conflicts.length ? h("ul", { class: "conflicts", id: "conflicts", "aria-label": "Where records disagree" }, conflicts.map(conflictLine)) : null,
    top.node);
}

// --- what is linked to it (AGT-7) -------------------------------------------------------------------------------

const STATE_TAG = { missing: ["Evidence missing", "medium"], supported: ["Supported", "ok"], hold: ["On hold", "hold"], running: ["Running", "medium"], overdue: ["Overdue", "high"], waiting: ["Not started", "plain"],
  with_counsel: ["With counsel", "progress"], disputed: ["Disputed", "medium"], open: ["Open", "medium"], closed: ["Closed", "plain"] };

function linkedItem(item) {
  const { h, tag } = K;
  const state = STATE_TAG[item.state];
  return h("li", {}, h("div", { class: "linked-top" }, item.href ? h("a", { href: withAt(item.href) }, K.named(item.label)) : h("strong", {}, K.named(item.label)), state ? tag(...state) : null),
    h("p", { class: "muted small" }, item.says, /[.!?]$/.test(item.says) ? "" : ".", item.due_local ? ` Due ${K.there(item.due_local, item.zone)}.` : item.due ? ` Due ${K.day(item.due)}.` : ""));
}

export function linkedPanel(page) {
  const { h } = K;
  const filled = page.groups.filter((g) => g.items.length);
  const empty = page.groups.filter((g) => !g.items.length);
  const SHOWN = 5;
  return h("div", { id: "linked" },
    filled.length ? h("div", { class: "linked-groups" }, filled.map((g) => h("section", { class: "card linked-group", "data-group": g.key },
      h("h3", {}, g.title, h("span", { class: "linked-count" }, String(g.items.length))),
      h("ul", { class: "linked-list" }, g.items.slice(0, SHOWN).map(linkedItem)),
      g.items.length > SHOWN ? h("details", {}, h("summary", {}, `${g.items.length - SHOWN} more`), h("ul", { class: "linked-list" }, g.items.slice(SHOWN).map(linkedItem))) : null))) : null,
    empty.length ? h("ul", { class: "linked-none muted small", id: "linked-none" }, empty.map((g) => h("li", { "data-group": g.key }, h("strong", {}, `${g.title}: `), g.none))) : null);
}

// --- the tabs hold the page (AGT-4) -----------------------------------------------------------------------------

// Where a block another package adds to this page lands, by its id. A block may name its tab itself with a
// data-part attribute. One that does neither goes to the end of the overview, never below the tabs.
const LANDS = { "asset-boundary": "scope", "asset-marks": "overview", "access-review": "tasks", "refuse-change": "tasks", "asset-matters": "linked", "cases-joined": "linked",
  "asset-decisions": "decisions", "retention-block": "records", "doc-tools": "evidence", stamp: "evidence" };

let current = null;                                   // the record in view: { node, panes, tabs, show, id }

export function tabs(id, parts, panes) {
  const { h, state } = K;
  const keys = parts.map(([key]) => key);
  const buttons = parts.map(([key, label]) => h("button", { type: "button", role: "tab", class: "rec-tab", id: `part-${key}`, "aria-controls": key === "all" ? null : `pane-${key}` }, label));
  const show = (wanted) => {
    if (wanted) state.recordTab[id] = wanted;
    const which = keys.includes(state.recordTab[id]) ? state.recordTab[id] : keys[0];
    shut();
    for (const [key, el] of panes) el.hidden = !(which === "all" || which === key);
    buttons.forEach((button, i) => { button.setAttribute("aria-selected", String(keys[i] === which)); button.tabIndex = keys[i] === which ? 0 : -1; });
  };
  buttons.forEach((button, i) => {
    button.addEventListener("click", () => show(keys[i]));
    button.addEventListener("keydown", (event) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      const to = step ? (i + step + buttons.length) % buttons.length : { Home: 0, End: buttons.length - 1 }[event.key];
      if (to === undefined) return;
      event.preventDefault();
      show(keys[to]);
      buttons[to].focus({ preventScroll: true });
    });
  });
  return { show, bar: h("div", { class: "record-tabs", role: "tablist", "aria-label": "Parts of this record" }, buttons) };
}

// Puts the blocks of the other packages into the tabs, then opens the tab that holds what the address asked for.
export function landing(node, { id, panes, show, page }) {
  const pane = (key) => (panes.find(([name]) => name === key) || [null, null])[1];
  current = { node, panes, show, id };
  node.land = (top, end) => {
    for (const block of [...top, ...end]) {
      const wanted = block.getAttribute("data-part") || LANDS[block.id] || "overview";
      const before = wanted === "tasks" ? node.querySelector("#in-short-title") : wanted === "scope" ? pane("overview").firstElementChild : null;
      if (before && wanted === "scope" && before.id === "task-first") node.querySelector("#in-short-title").before(block);
      else if (before) before.before(block);
      else (pane(wanted) || pane("overview")).append(block);
    }
    // A step this sign-in cannot take is said where its control would be, in the demo package's words once merged.
    const step = page.next_step;
    const where = step.refused && step.at ? node.querySelector(`#${CSS.escape(step.at)}`) : null;
    if (where) K.slot("demo").then((demo) => {
      const made = demo && typeof demo.disabled === "function" ? demo.disabled(step.refused) : null;
      where.append(made instanceof Node ? made : K.h("p", { class: "muted small refused", id: "next-step-refused" }, `${step.label}: ${step.refused.charAt(0).toLowerCase()}${step.refused.slice(1)}`));
    });
    if (!pane("decisions").querySelector(".card")) pane("decisions").append(K.h("p", { class: "muted", id: "decisions-none" }, "No decision record is shown here. Compliance, Counsel and Internal audit read decision records, for the systems a decision source covers."));
    // The address may name a control. Its tab is opened once, and not again when the page is redrawn after an action.
    const asked = K.state.query.get("at") || "";
    if (!/^[a-z][a-z0-9-]{0,60}$/.test(asked) || K.state.landedFrom === location.hash) return;
    K.state.landedFrom = location.hash;
    if (reveal(asked) && K.state.lastPath === `/asset/${id}`) once(node, () => land(asked));
  };
  return node;
}

// Runs once the page is in place, before it is painted.
function once(node, run) {
  const watch = new MutationObserver(() => { if (node.isConnected) { watch.disconnect(); run(); } });
  watch.observe(document.getElementById("main"), { childList: true });
  setTimeout(() => watch.disconnect(), 20000);
}

// Opens the tab and the sections a control sits in. Gives the control, or nothing if this page has none by that id.
function reveal(id) {
  const target = current ? current.node.querySelector(`#${CSS.escape(id)}`) : null;
  if (!target) return null;
  const held = current.panes.find(([, el]) => el.contains(target));
  if (held && held[1].hidden) current.show(held[0]);
  for (let el = target; el && el !== current.node; el = el.parentElement) if (el.tagName === "DETAILS") el.open = true;
  return target;
}

export function land(id) {
  const target = reveal(id);
  if (!target) return;
  scrollTo(0, Math.max(0, target.getBoundingClientRect().top + scrollY - 84));
  const first = target.matches("input, select, textarea, button, a") ? target : target.querySelector("select, input, textarea, button:not(.prov-more), summary, a[href]");
  if (first) first.focus({ preventScroll: true });
  target.classList.add("landed");
  setTimeout(() => target.classList.remove("landed"), 1600);
}

// --- after a recorded action (AGT-8) ----------------------------------------------------------------------------

const SAID = [[/\/owner$/, "The proposal is recorded."], [/\/owner\/response$/, "Their answer is recorded."], [/\/owner\/answer$/, "Your answer is recorded."], [/\/keep$/, "The next review is recorded."],
  [/\/assets\/[^/]+\/contract$/, "The exit plan is recorded."], [/\/assets\/[^/]+\/approval$/, "The approval is recorded."], [/\/purpose$/, "What stops is recorded."], [/\/versions$/, "The version change is recorded."],
  [/\/lineage$/, "The link is recorded."], [/\/work$/, "Who does it is recorded."], [/\/marks$/, "The mark is recorded."], [/\/route$/, "What you asked for is recorded."], [/\/findings\/[^/]+\/approval$/, "The decision is recorded."],
  [/\/refusal$/, "The refusal is recorded."], [/\/plan$/, "Who decides is recorded."]];

let pressed = null;                                   // the last control pressed in the page

// What is in view just before a record is drawn again after one of its own actions: which sections were open, and
// where the card that was used stands in the window. Nothing where the page is opened rather than drawn again.
export function before(id) {
  const { state } = K;
  const wrote = state.wrote;
  state.wrote = null;
  const path = `/asset/${id}`;
  // Another role starts at the top of the record, on the overview, and not where the last one left it.
  const reader = `${state.principal}|${state.space || ""}`;
  if (state.recordAs !== undefined && state.recordAs !== reader) { state.recordTab = {}; state.lastPath = null; }
  state.recordAs = reader;
  const arrived = state.arrived && state.arrived.id === id ? state.arrived.says : null;
  state.arrived = null;
  if (arrived) return { says: arrived, arrived: true, open: [], cards: [] };
  if (!wrote || wrote.page !== path || state.lastPath !== path) return null;
  const main = document.getElementById("main");
  const cards = [];
  for (let el = pressed && pressed.parentElement; el && el !== main && main.contains(el); el = el.parentElement) if (el.id) cards.push({ id: el.id, top: el.getBoundingClientRect().top });
  pressed = null;
  return { says: wrote.says || (SAID.find(([pattern]) => pattern.test(wrote.path)) || [null, "Recorded."])[1], arrived: false, cards, y: scrollY,
    open: Array.from(main.querySelectorAll("details[open][id]")).map((d) => d.id) };
}

// Says what was recorded and what comes next, and puts the page back where the person was. Run once the record is
// in the page, before it is painted.
export function after(node, was, page) {
  if (!was) return node;
  const { h } = K;
  const step = page.next_step;
  const words = h("p", { class: "said-words", role: "status" });
  const next = stepNode(step).querySelector("a");
  next.id = "recorded-next";
  next.className = "next";
  const close = h("button", { type: "button", class: "quiet-button", id: "recorded-close", click: () => said.remove() }, "Close");
  const said = h("div", { class: `said${was.arrived ? "" : " said-over"}`, id: "recorded" }, h("span", { class: "said-mark", "aria-hidden": "true" }), words,
    // On arrival the header right below holds the next step already.
    h("div", { class: "said-next" }, was.arrived ? null : [h("span", { class: "muted small" }, "Next step"), next], close));
  node.prepend(said);
  once(node, () => {
    for (const id of was.open) { const part = document.getElementById(id); if (part && part.tagName === "DETAILS" && node.contains(part)) part.open = !/form$/.test(id); }
    const card = was.cards.map((c) => ({ ...c, el: document.getElementById(c.id) })).find((c) => c.el && node.contains(c.el) && c.el.getClientRects().length);
    if (!was.arrived) scrollTo(0, card ? Math.max(0, scrollY + card.el.getBoundingClientRect().top - card.top) : was.y);
    words.textContent = K.worded(was.says);
  });
  return node;
}

// --- a person added where an owner is chosen (LIF-7) ------------------------------------------------------------

// The one add flow, opened beside a list of people. Whoever is added or found is put into every such list on the
// page and chosen in this one. There is one form on a page: it moves to the list it was asked for from.
let adding = null;
export function addHere(select, { id, then, open = false }) {
  const { h } = K;
  const box = h("div", { class: "add-here" });
  const button = h("button", { type: "button", class: "quiet-button", id: `${id}-add`, "aria-expanded": "false" }, select.querySelector("option:not([value=''])") ? "Somebody not listed here" : "Say who it is");
  const status = h("p", { class: "add-here-says", role: "status", id: `${id}-added` });
  const close = () => { box.replaceChildren(); button.setAttribute("aria-expanded", "false"); if (adding && adding.box === box) adding = null; };
  const show = async () => {
    if (adding) adding.close();
    adding = { box, close };
    button.setAttribute("aria-expanded", "true");
    status.textContent = "";
    const page = await K.get("/v1/inventory/people").catch(() => null);
    if (!page || !page.can_add) { status.textContent = page && page.why_not ? page.why_not : "Somebody could not be added from here just now."; return; }
    box.replaceChildren(addPerson({ ...page, can_give: false }, { summary: "Who they are", open: true, done: (made) => {
      for (const list of [select, ...document.querySelectorAll("select[data-people]")]) {
        if (!Array.from(list.options).some((o) => o.value === made.person.id)) list.append(h("option", { value: made.person.id }, made.person.name));
      }
      select.value = made.person.id;
      select.dispatchEvent(new Event("change", { bubbles: true }));
      close();
      status.textContent = `${K.worded(made.says)} ${then}`;
      select.focus({ preventScroll: true });
    } }));
    const name = box.querySelector("#person-name");
    if (name && !open) name.focus({ preventScroll: true });
    open = false;
  };
  button.addEventListener("click", () => { if (adding && adding.box === box) close(); else show(); });
  select.setAttribute("data-people", "");
  if (open) queueMicrotask(show);
  return [button, status, box];
}

// --- install ----------------------------------------------------------------------------------------------------

export function install(kit) {
  K = kit;
  // Any place that offers a list of people to choose an owner from may put this beside it.
  kit.provide("addPersonHere", (select, options) => addHere(select, options));
  kit.provide("provenance", (known, evidence, about) => provenance(known, evidence, about));
  addEventListener("resize", () => shut());
  // Any scrolling closes it, a table's sideways scrolling too. Reading on inside the panel itself does not.
  document.addEventListener("scroll", (event) => { if (openBox && !openBox.box.contains(event.target)) shut(); }, { passive: true, capture: true });
  document.addEventListener("click", (event) => {
    const at = event.target instanceof Element ? event.target : null;
    if (openBox && !(at && at.closest(".prov-hold"))) shut();
    pressed = at && at.closest("#main button") ? at : pressed;
  }, true);
  document.addEventListener("keydown", (event) => { if (event.key === "Escape" && openBox) { event.stopPropagation(); shut(true); } }, true);
  document.addEventListener("focusin", (event) => { if (openBox && event.target instanceof Element && !event.target.closest(".prov-hold")) shut(); });
}
