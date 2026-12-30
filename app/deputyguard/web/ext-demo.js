// DeputyGuard console: package "demo" of the next build. Samples a prospect can try, on a practice copy.
//
//   A sample         shows every action a role has. Whatever would record something is shut: visibly off, still
//                    reached with the keyboard, and explained by one line at the top of the page that also holds
//                    the one way forward, a practice copy. Nothing pressed there reaches the service.
//   A practice copy  is a disposable copy of the sample that belongs to the sign-in that made it. It opens on the page
//                    and in the role the reader was on, and says what it is on every page.
//   The role         is one press away on every page of either. It is a demo control and is labelled as one. A
//                    workspace of a person's own never has it.
//
// What is shut is everything that is not known to only read, so that a control nobody thought of is shut and not
// refused after it is pressed. A package says that a control of its own only reads or rearranges the page by giving it
// the attribute data-reads. The service refuses every write to a sample whatever this file does.

export const WRITES = [/^\/v1\/practice$/, /^\/v1\/practice\/pc-[0-9a-f]{16}\/restart$/];
export const PRACTICE_ID = /^pc-[0-9a-f]{16}$/;
export const SEAT = /^[a-z][a-z0-9-]{1,62}$/;
export const REASON = "This sample is read-only, so what would record something is switched off.";

let K = null;
const on = { sample: false, practice: false };
// Where a sample's reader made a practice copy, by sample, and what is known of each copy. In this page's memory only.
const makers = {};
const copies = {};
const at = (id) => document.getElementById(id);

// --- what only reads ---------------------------------------------------------------------------------------------

const READS = ["[data-reads]", ".seg", "[role=tab]", ".chip", ".sort-head", ".prov-more", ".sample-download",
  "#hello-got-it", "#role-help", "#board-copy", "#brief-copy", "#compare", "#close-preview", "#deadlines-show", "#inv-clear", "#clear-preview",
  "#bulk-export", "#new-case", "#new-case-go", "#recorded-close", "#usage-csv",
  ".map-zoom button", "[id^=print-]", "[id^=download-]", "[id$=-csv]", "[id^=sample-]:not(#sample-preview):not(#sample-freeze)", "[id^=log-]",
  "[id^=remove-]", "[id^=forget-]", "[id^=settings-tab-]"].join(",");
const FIELDS = ["[data-reads]", "[type=search]", "[type=file]", "#map-filter", "#compare-source", "#type-filter", "#inv-group", "#case-type",
  "#new-case-kind", "#new-case-system", "#tick-all", "[id^=col-]", "[id^=kind-]", "[id^=column-]", "[id^=date-]", "#export-date",
  "#systems-table [data-pick]"].join(",");
const harmless = (el) => el.matches(el.tagName === "BUTTON" ? READS : FIELDS);

function shut(root) {
  for (const el of root.querySelectorAll("button, input, select, textarea")) {
    // What the page itself has switched off, with its own words for why, stays as the page left it.
    if (el.getAttribute("aria-disabled") === "true" || el.matches(":disabled") || el.closest("#hello") || harmless(el)) continue;
    for (const [name, value] of Object.entries(attributes())) el.setAttribute(name, value);
    if (el.tagName === "TEXTAREA" || (el.tagName === "INPUT" && !/^(checkbox|radio)$/.test(el.type))) el.readOnly = true;
  }
}
const attributes = (reason) => ({ "aria-disabled": "true", "aria-describedby": "demo-reason", ...(reason ? { title: reason } : {}) });

// A shut control keeps its place in the tab order, so that a screen reader can say that it is off and why. It is
// stopped here, before any code of the page hears of the press.
function stop(event) {
  const el = event.target instanceof Element ? event.target.closest('[aria-disabled="true"]') : null;
  if (!el || !on.sample) return;
  if (event.type === "keydown" && ["Tab", "Escape", "Shift"].includes(event.key)) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  const says = at("demo-said");
  if (says && event.type !== "mousedown") says.textContent = "Switched off in a sample. Try this on a practice copy, at the top of the page.";
  const bar = at("demo-bar");
  if (event.type !== "mousedown") { bar.classList.remove("nudge"); requestAnimationFrame(() => bar.classList.add("nudge")); }
}

// --- the bar under the header ------------------------------------------------------------------------------------

const ORDER = [["technician", "IT"], ["compliance", "Compliance"], ["legal", "Counsel"], ["auditor", "Audit"], ["security", "Security"], ["owner", "Owner"],
  ["reviewer", "Approver"], ["risk", "Risk"], ["privacy", "Privacy"], ["records", "Records"], ["steward", "Steward"], ["board", "Board"], ["viewer", "Viewer"]];
const TITLES = { technician: "IT operator", compliance: "Compliance officer", legal: "Counsel", auditor: "Internal audit", security: "Security lead", owner: "Business owner",
  reviewer: "Approver", risk: "Risk owner", privacy: "Privacy officer", records: "Records manager", steward: "Data steward", board: "Board or committee reader", viewer: "Viewer" };
const bare = (name) => String(name || "").replace(/ \(.*\)$/, "");

function roles(list, current, to) {
  const { h } = K;
  const rank = (p) => ORDER.findIndex(([role]) => role === p.role);
  const seats = list.filter((p) => rank(p) >= 0).sort((a, b) => rank(a) - rank(b));
  return h("nav", { class: "demo-roles", id: "demo-roles", "aria-label": "Demo control: view as another role" }, h("span", { class: "demo-label", "aria-hidden": "true" }, "Demo: view as"),
    seats.map((p) => {
      const twice = seats.filter((q) => q.role === p.role).length > 1;
      const says = `${TITLES[p.role]}${p.name ? `, ${bare(p.name)}` : ""}`;
      return h("a", { href: to(p.key), "data-role": p.role, "aria-current": p.key === current ? "true" : null, title: `View as ${says}`, "aria-label": says },
        ORDER[rank(p)][1] + (twice ? ` ${bare(p.name).split(" ")[0]}` : ""));
    }));
}

async function known(id) {
  if (!copies[id]) {
    const page = await K.call("/v1/practice", { who: K.signIn(), space: null });
    for (const copy of page.practice) copies[copy.id] = copy;
  }
  return copies[id] || null;
}
const address = (path, query, set) => {
  const params = new URLSearchParams(query);
  for (const name of ["as", "ws", "by"]) params.delete(name);
  for (const [name, value] of Object.entries(set)) params.set(name, value);
  return `#${path}?${params}`;
};

// Open this sign-in's practice copy of the sample in view: the same page, in the same role.
async function open(path, sample, button) {
  const { state } = K;
  const said = at("demo-said");
  const [reader, query] = [state.principal, new URLSearchParams(state.query)];
  const role = state.lens;
  const maker = makers[sample] || reader;
  button.disabled = true;
  said.textContent = "Making a practice copy.";
  try {
    const made = await K.call("/v1/practice", { who: maker, space: null, body: {} });
    copies[made.id] = made;
    makers[sample] = maker;
    const seat = made.seats.find((s) => s.stands_for === reader) || made.seats.find((s) => s.role === role) || made.seats[0];
    location.hash = address(path, query, { as: seat.key, ws: made.id, by: maker });
  } catch (error) {
    button.disabled = false;
    said.classList.remove("sr-only");
    said.textContent = `Not opened: ${error.message}`;
  }
}

function again(id, box) {
  const { h, fill, count, state } = K;
  const said = h("span", { class: "small", role: "status" });
  const keep = h("button", { type: "button", id: "demo-keep", class: "quiet-button" }, "Keep this copy");
  const yes = h("button", { type: "button", id: "demo-again-yes", class: "risky" }, "Yes, start again");
  const text = h("span", { id: "demo-again-says" }, "Counting what this copy holds.");
  const ask = async () => {
    delete copies[id];
    const copy = await known(id);
    if (!copy) throw new Error("This practice copy is no longer here.");
    fill(text, copy.entries ? `Start again removes ${count(copy.entries, "entry", "entries")} recorded in this copy since it was made and puts the sample's own records back. ` : "Nothing has been recorded in this copy since it was made, so nothing would be removed. ",
      "Nothing else is touched: not the sample and not a workspace of your own.");
    yes.dataset.entries = String(copy.entries);
    yes.hidden = !copy.entries;                           // nothing to remove: there is nothing to say yes to
  };
  keep.addEventListener("click", () => { box.hidden = true; at("demo-again").focus(); });
  yes.addEventListener("click", async () => {
    said.textContent = "Starting again.";
    try {
      const fresh = await K.call(`/v1/practice/${id}/restart`, { who: K.signIn(), space: null, body: { entries: Number(yes.dataset.entries) } });
      copies[fresh.id] = fresh;
      // The same page and role. A record made only in the old copy is not in the new one, so its page would be empty.
      const home = /_[0-9a-f]{20}$/.test(location.hash.split("?")[0]) ? "/workbench" : location.hash.slice(1).split("?")[0];
      state.freshly = fresh.removed;
      location.hash = address(home, {}, { as: state.principal, ws: fresh.id, by: state.maker });
    } catch (error) {
      await ask().catch(() => null);
      said.textContent = `Nothing was removed: ${error.message}`;
    }
  });
  fill(box, text, h("span", { class: "row" }, yes, keep, said));
  box.hidden = false;
  ask().then(() => (yes.hidden ? keep : yes).focus()).catch((error) => { said.textContent = error.message; });
}

export async function bar({ space, path, folks, people }) {
  const { h, fill, state } = K;
  const box = at("demo-bar");
  on.practice = Boolean(state.maker && space);
  on.sample = Boolean(space && space.workspace.synthetic && !state.maker);
  document.body.classList.toggle("in-sample", on.sample);
  document.body.classList.toggle("in-practice", on.practice);
  box.hidden = !(on.sample || on.practice);
  if (box.hidden) { box.replaceChildren(); return; }
  if (on.sample) {
    const here = people.filter((p) => p.workspace === space.workspace.label && p.role).map((p) => ({ key: p.key, role: p.role, name: p.person }));
    const go = h("button", { type: "button", id: "demo-try", class: "primary" }, "Try this on a practice copy");
    const sample = space.workspace.id;
    go.addEventListener("click", () => open(path, sample, go));
    fill(box, h("p", { class: "demo-says" }, h("span", { id: "demo-reason" }, REASON), go),
      roles(here, state.principal, (key) => `#/workbench?as=${key}`), h("p", { class: "sr-only small", id: "demo-said", role: "status" }));
    return;
  }
  const id = state.space;
  const copy = await known(id).catch(() => null);
  if (state.space !== id) return;
  if (copy) makers[copy.sample.id] = state.maker;
  const start = h("button", { type: "button", id: "demo-again", class: "quiet-button" }, "Start again");
  const ask = h("div", { class: "demo-ask", id: "demo-ask", hidden: true });
  start.addEventListener("click", () => again(id, ask));
  const seats = (folks ? folks.list : []).filter((p) => SEAT.test(p.key));
  const seat = copy ? copy.seats.find((s) => s.key === state.principal) : null;
  const back = (seat && seat.stands_for) || state.maker;
  const fresh = state.freshly;
  delete state.freshly;
  fill(box, h("p", { class: "demo-says" }, h("span", { id: "demo-reason" }, h("strong", {}, "Practice copy."), " Invented data, kept in memory only."), start,
    h("a", { id: "demo-back", href: address("/workbench", {}, { as: back }) }, "Back to the sample")),
  roles(seats, state.principal, (key) => address("/workbench", {}, { as: key, ws: id, by: state.maker })), ask,
  h("p", { class: "small", id: "demo-said", role: "status" }, fresh === undefined ? null : `Started again. ${K.cap(K.count(fresh, "entry", "entries"))} removed.`));
}

// How much of the page's top the bar covers, for a page that scrolls to one of its controls.
export const height = () => { const box = at("demo-bar"); return box && !box.hidden && getComputedStyle(box).position === "sticky" ? box.offsetHeight : 0; };

// A copy that is no longer here: started again in another tab, or let go when DeputyGuard stopped.
export function gone(node) {
  const { h, state } = K;
  const [maker, path] = [state.maker, location.hash.slice(1).split("?")[0]];
  return h("div", { id: "demo-gone" }, h("h1", {}, "This practice copy is no longer here"),
    h("p", {}, "It was started again, or DeputyGuard was stopped. Practice copies are kept in memory only. The sample it came from is as it was."),
    h("p", {}, h("a", { class: "next", href: address(/_[0-9a-f]{20}$/.test(path) ? "/workbench" : path, {}, { as: maker }) }, "Open the sample")),
    node.querySelector(".error") ? h("p", { class: "muted small" }, "From there, try it on a new practice copy.") : null);
}

export function install(kit) {
  K = kit;
  const main = at("main");
  for (const type of ["click", "mousedown", "keydown", "beforeinput"]) document.addEventListener(type, stop, true);
  new MutationObserver(() => { if (on.sample) shut(main); }).observe(main, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled"] });
  // For another package's screen: whether this is a sample or a practice copy, and what to put on a control of its own
  // that is shut in a sample.
  kit.provide("demo", () => ({ sample: on.sample, practice: on.practice, disabled: (reason) => (on.sample ? attributes(reason) : {}) }));
  kit.contribute("glossary", () => [
    { term: "Practice copy", means: "A disposable copy of a sample, where one person can play every role and record what the sample only shows. It is kept in memory, belongs to whoever made it, and counts against no plan." }]);
}
