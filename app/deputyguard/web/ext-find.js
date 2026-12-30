// DeputyGuard console: package "find" (next build). Search, pins, and the menu of saved views.
//
// What a person may find, pin or open is decided by the service and never here. The words typed into the search go
// to it in a header: they are never part of an address, they are not kept, and nothing in this file writes them
// anywhere. The last few records opened from the search are held in this page's memory, by sign-in and workspace,
// and are gone when the page is closed.

// The paths a person's own pins are written through. A saved view is written where groups always were.
export const WRITES = [/^\/v1\/pins$/, /^\/v1\/pins\/removal$/];

let K = null;

const LIMIT = 120;                                       // the longest search the service takes
const RECENT = 5;
const SAMPLE_WHY = "This is a sample workspace and it is read-only.";
const RECORD = /^\/(?:asset|product|owners|requests|quarantine|retirement|destruction|offboarding|incident|exception|exam|decision|matter)\/[a-z]{2,4}_[0-9a-f]{20}$/;
const VIEW = /^grp_[0-9a-f]{20}$/;
const TABLE_KEYS = ["c", "q", "type", "sort", "dir", "group", "cols"];
const mac = /Mac|iPhone|iPad/.test(navigator.platform || "");

const reader = () => `${K.principal()}|${K.state.space || ""}`;
const byId = (id) => document.getElementById(id);

// An action a sample does not record is shown with its reason: by the demo package's own control once it is merged,
// and as a sentence until then. Never as a dead button.
async function refusal(reason) {
  const demo = await K.slot("demo");
  const made = demo && typeof demo.disabled === "function" ? demo.disabled(reason) : null;
  return made instanceof Node ? made : K.h("p", { class: "muted small refused" }, reason || SAMPLE_WHY);
}

// --- search (NAV-8) ----------------------------------------------------------------------------------------------

const search = { offered: false, box: null, results: [], active: -1, answered: null, asked: 0, timer: null, opening: false };
const recent = new Map();

// Another dialog, or one of the header's two panels, keeps the keyboard: the shortcut does nothing while one is open.
function somethingOpen() {
  if (document.querySelector(".popover:not([hidden])")) return true;
  return Array.from(document.querySelectorAll('dialog[open], [role="dialog"], [role="alertdialog"], [aria-modal="true"]'))
    .some((el) => el !== search.box && !el.closest("[hidden]") && el.getClientRects().length > 0);
}

function markActive(next) {
  const list = byId("find-list");
  const options = Array.from(list.querySelectorAll('[role="option"]'));
  search.active = options.length ? (next + options.length) % options.length : -1;
  options.forEach((el, i) => el.setAttribute("aria-selected", String(i === search.active)));
  const input = byId("find-q");
  if (search.active < 0) { input.removeAttribute("aria-activedescendant"); return; }
  input.setAttribute("aria-activedescendant", options[search.active].id);
  options[search.active].scrollIntoView({ block: "nearest" });
}

function drawResults(results, says, heading = null) {
  const { h, fill, named, worded } = K;
  search.results = results;
  const list = byId("find-list");
  fill(list, results.map((r, i) => {
    const row = h("li", { role: "option", id: `find-${i}`, class: "find-row", "aria-selected": "false", "data-kind": r.kind, "data-href": r.href },
      h("span", { class: "find-kind" }, r.kind_says),
      h("span", { class: "find-lines" },
        h("span", { class: "find-name" }, r.ref ? h("span", { class: "find-ref" }, r.ref) : null, r.ref && r.name ? " " : null, r.name ? named(r.name) : null),
        r.says ? h("span", { class: "find-says" }, worded(r.says)) : null));
    row.addEventListener("click", () => openResult(i));
    row.addEventListener("pointermove", () => { if (search.active !== i) markActive(i); });
    return row;
  }));
  list.hidden = results.length === 0;
  list.setAttribute("aria-label", heading || "Results");
  byId("find-q").setAttribute("aria-expanded", String(results.length > 0));
  byId("find-heading").textContent = heading || "";
  byId("find-heading").hidden = !heading;
  byId("find-status").textContent = says;
  markActive(results.length ? 0 : -1);
}

function drawEmpty() {
  search.answered = "";
  const last = recent.get(reader()) || [];
  drawResults(last, last.length ? "" : "Type a name or a reference, such as a case number.", last.length ? "Opened from here lately" : null);
}

async function runSearch() {
  clearTimeout(search.timer);
  const input = byId("find-q");
  const words = input.value.slice(0, LIMIT);
  if (!words.trim()) { search.asked += 1; drawEmpty(); return; }
  const ticket = ++search.asked;
  const who = reader();
  let page;
  try { page = await K.search(words); } catch (error) {
    if (ticket === search.asked && search.box.open) { search.answered = words; drawResults([], `The search did not answer: ${error.message}`); }
    return;
  }
  // An answer that is no longer the one asked for, or was asked as somebody else, is dropped.
  if (ticket !== search.asked || who !== reader() || !search.box.open) return;
  search.answered = words;
  const n = page.results.length;
  drawResults(page.results, !n ? `Nothing found. This looks through what you may open here: ${K.list(page.looks_in.map((x, i) => (i ? x.toLowerCase() : x)))}.`
    : page.total > n ? `${n} of ${page.total} results shown. Type more to narrow them.` : K.count(n, "result"));
}

async function openResult(i) {
  const r = search.results[i];
  if (!r) return;
  const key = reader();
  const kept = [{ ...r, says: null }, ...(recent.get(key) || []).filter((x) => x.href !== r.href || x.kind !== r.kind || x.name !== r.name)];
  recent.set(key, kept.slice(0, RECENT));
  const target = K.link(r.href, r.query || {});
  search.box.close();
  if (location.hash === target) return;
  location.hash = target;
}

function searchBox() {
  const { h } = K;
  const input = h("input", { type: "text", id: "find-q", role: "combobox", "aria-expanded": "false", "aria-controls": "find-list", "aria-autocomplete": "list",
    "aria-label": "Search this workspace", autocomplete: "off", autocapitalize: "off", spellcheck: "false", maxlength: String(LIMIT), placeholder: "Search by name or reference" });
  const close = h("button", { type: "button", id: "find-close", class: "quiet-button" }, "Close");
  const box = h("dialog", { id: "find", class: "find", "aria-label": "Search this workspace" },
    h("div", { class: "find-top" }, input, close),
    h("p", { class: "find-heading", id: "find-heading", hidden: true }),
    h("ul", { class: "find-list", id: "find-list", role: "listbox", "aria-label": "Results", hidden: true }),
    h("p", { class: "find-status", id: "find-status", role: "status" }),
    h("p", { class: "find-keys", "aria-hidden": "true" }, h("kbd", {}, "↑"), " ", h("kbd", {}, "↓"), " to move, ", h("kbd", {}, "Enter"), " to open, ", h("kbd", {}, "Esc"), " to close"));
  input.addEventListener("input", () => { clearTimeout(search.timer); search.timer = setTimeout(runSearch, 160); });
  input.addEventListener("keydown", async (event) => {
    if (event.isComposing) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (search.results.length) markActive(search.active + (event.key === "ArrowDown" ? 1 : -1));
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (search.opening) return;
      search.opening = true;
      try {
        // Pressed before the answer to these words has come: it waits for that answer and opens its first result.
        if (search.answered !== input.value.slice(0, LIMIT)) await runSearch();
        if (search.box.open && search.active >= 0) openResult(search.active);
      } finally { search.opening = false; }
    }
  });
  close.addEventListener("click", () => box.close());
  box.addEventListener("click", (event) => { if (event.target === box) box.close(); });
  box.addEventListener("close", () => { clearTimeout(search.timer); search.asked += 1; input.value = ""; search.results = []; });
  return box;
}

function openSearch() {
  if (!search.offered) return;
  if (search.box.open) { byId("find-q").select(); return; }
  if (somethingOpen()) return;
  search.box.showModal();
  byId("find-q").value = "";
  drawEmpty();
  byId("find-q").focus();
}

// --- pins (NAV-7) ------------------------------------------------------------------------------------------------

const pins = new Map();                                  // by reader: the service's last answer
let turn = Promise.resolve();                            // one change at a time, in the order they were asked for
let inView = null;                                       // what the page in view would be pinned as

const sayPinned = (text) => { byId("pinned-status").textContent = text; };

// The address of the page in view as a pin keeps it, or nothing where this page is not one that can be pinned.
function pinnable() {
  const [path, query = ""] = (location.hash ? location.hash.slice(1) : "/").split("?");
  const held = pins.get(reader());
  if (!held || document.title.startsWith("Not available")) return null;
  if (RECORD.test(path)) return path;
  const at = path === "/inventory" ? "/inventory/systems" : path;
  const params = new URLSearchParams(query);
  const v = params.get("v");
  if (at === "/inventory/systems" && v && VIEW.test(v) && !document.getElementById("view-note")) return TABLE_KEYS.some((key) => params.has(key)) ? null : `${at}?v=${v}`;
  return held.pages.includes(at) ? at : null;
}

async function askPins() {
  const key = reader();
  const page = await K.get("/v1/pins");
  // The same answer as before draws nothing again, so that a sentence or a focus in the menu is left alone.
  const same = JSON.stringify(page) === JSON.stringify(pins.get(key));
  pins.set(key, page);
  if (key === reader() && !same) { drawPins(); drawPinHere(); }
}

// Read in turn with the changes, so that an answer from before a change never replaces the one after it.
const readPins = () => { turn = turn.catch(() => null).then(askPins); return turn; };

function change(path, body, says) {
  const key = reader();
  const wrote = K.state.wrote;
  turn = turn.catch(() => null).then(async () => {
    if (key !== reader()) return;
    try {
      const page = await K.send(path, body);
      K.state.wrote = wrote;                             // a pin is not something the page in view recorded
      pins.set(key, page);
      if (key === reader()) sayPinned(says);
    } catch (error) {
      pins.delete(key);                                  // what was shown ahead of the answer is put back
      await askPins().catch(() => null);
      if (key === reader()) { sayPinned(`Not recorded: ${error.message}`); const said = byId("pin-said"); if (said) said.textContent = error.message; }
      return;
    }
    if (key === reader()) { drawPins(); drawPinHere(); }
  });
  return turn;
}

function move(href, to) {
  const held = pins.get(reader());
  const from = held.pins.findIndex((p) => p.href === href);
  const place = Math.max(0, Math.min(held.pins.length - 1, to));
  if (from < 0 || place === from) return;
  const pin = held.pins[from];
  const next = held.pins.filter((p) => p.href !== href);
  next.splice(place, 0, pin);
  pins.set(reader(), { ...held, pins: next });           // shown at once, and put right by the service's answer
  drawPins(href);
  change("/v1/pins", { href, place: place + 1 }, `${pin.label} moved to place ${place + 1} of ${next.length}.`);
}

function unpin(href) {
  const held = pins.get(reader());
  const at = held.pins.findIndex((p) => p.href === href);
  if (at < 0) return;
  const inList = byId("pinned").contains(document.activeElement);
  const pin = held.pins[at];
  const next = held.pins.filter((p) => p.href !== href);
  pins.set(reader(), { ...held, pins: next });
  drawPins(inList && next.length ? next[Math.min(at, next.length - 1)].href : null);
  drawPinHere();
  if (inList && !next.length) { const last = document.querySelector("#nav a:last-of-type"); if (last) last.focus(); }
  change("/v1/pins/removal", { href }, `${pin.label} is no longer pinned.`);
}

function dragged(event, row, href) {
  if (event.button !== 0) return;
  event.preventDefault();
  const list = row.parentElement;
  const grip = event.currentTarget;
  grip.focus();
  grip.setPointerCapture(event.pointerId);
  row.classList.add("dragged");
  const over = (e) => {
    const others = Array.from(list.children).filter((el) => el !== row);
    const to = others.filter((el) => { const r = el.getBoundingClientRect(); return e.clientY > r.top + r.height / 2; }).length;
    // The others move round the row that is held: a row that is itself moved in the page lets go of the pointer.
    for (let at = Array.from(list.children).indexOf(row); at < to; at += 1) list.insertBefore(row.nextElementSibling, row);
    for (let at = Array.from(list.children).indexOf(row); at > to; at -= 1) row.after(row.previousElementSibling);
  };
  const done = (e) => {
    grip.removeEventListener("pointermove", over);
    grip.removeEventListener("pointerup", done);
    grip.removeEventListener("pointercancel", done);
    row.classList.remove("dragged");
    if (e.type === "pointercancel") { drawPins(href); return; }
    move(href, Array.from(list.children).indexOf(row));
  };
  grip.addEventListener("pointermove", over);
  grip.addEventListener("pointerup", done);
  grip.addEventListener("pointercancel", done);
}

// The Pinned part of the sidebar, between the six sections and Settings. It has its own room and scrolls inside it,
// so the sections and Settings stand where they stand whatever is pinned.
function drawPins(focus = null) {
  const { h, fill, named, link } = K;
  const nav = byId("pinned");
  const held = pins.get(reader());
  const focused = focus || (document.activeElement && nav.contains(document.activeElement) && document.activeElement.classList.contains("pin-grip")
    ? document.activeElement.closest("li").getAttribute("data-href") : null);
  nav.hidden = !held || !held.pins.length;
  if (nav.hidden) { fill(nav); return; }
  const now = pinnable();
  const list = h("ol", { class: "pinned-list", id: "pinned-list" }, held.pins.map((p, i) => {
    const grip = h("button", { type: "button", class: "pin-grip", title: "Move: drag it, or press the up and down arrows",
      "aria-label": `Move ${p.label}, place ${i + 1} of ${held.pins.length}. Press the up or down arrow.` }, h("span", { "aria-hidden": "true" }, "⠿"));
    const off = h("button", { type: "button", class: "pin-off", title: "Unpin", "aria-label": `Unpin ${p.label}` }, h("span", { "aria-hidden": "true" }, "×"));
    const row = h("li", { "data-href": p.href }, grip,
      h("a", { class: "pin-link", href: link(p.path, p.query || {}), title: `${p.kind_says}: ${p.label}`, "aria-current": p.href === now ? "page" : null }, named(p.label)), off);
    grip.addEventListener("keydown", (event) => {
      if (event.key === "ArrowUp" || event.key === "ArrowDown") { event.preventDefault(); move(p.href, i + (event.key === "ArrowDown" ? 1 : -1)); }
    });
    grip.addEventListener("pointerdown", (event) => dragged(event, row, p.href));
    off.addEventListener("click", () => unpin(p.href));
    return row;
  }));
  fill(nav, h("p", { class: "pinned-head", id: "pinned-head" }, "Pinned"), list);
  if (focused) { const row = Array.from(list.children).find((li) => li.getAttribute("data-href") === focused); if (row) row.querySelector(".pin-grip").focus(); }
}

// The control for one page: pin it or take the pin off. In a sample the same place says why it cannot.
function pinControl({ href, label = null } = {}) {
  const { h } = K;
  const held = pins.get(reader());
  if (!held || !href) return null;
  if (!held.can_pin) {
    const why = h("div", { class: "pin-why" });
    refusal(held.why_not).then((node) => why.replaceChildren(node));
    return h("details", { class: "pin-refused", id: "pin-refused" }, h("summary", {}, "Pin"), why);
  }
  const on = held.pins.some((p) => p.href === href);
  const full = !on && held.pins.length >= held.limit;
  const said = h("span", { class: "muted small", id: "pin-said", role: "status" });
  const button = h("button", { type: "button", class: "pin-toggle", id: "pin-toggle", "aria-pressed": String(on), "aria-label": label ? `Pin ${label}` : "Pin this page",
    title: on ? "Take it off the menu" : "Keep it in the menu, under Pinned" }, on ? "Pinned" : "Pin");
  button.addEventListener("click", () => {
    if (on) { unpin(href); byId("pin-toggle").focus(); return; }
    if (full) { said.textContent = `${held.limit} things are pinned, which is all there is room for. Unpin one first.`; return; }
    change("/v1/pins", { href }, "Pinned in the menu.").then(() => { const again = byId("pin-toggle"); if (again) again.focus(); });
  });
  return h("span", { class: "pin-here" }, said, button);
}

function drawPinHere() {
  inView = pinnable();
  const made = inView ? pinControl({ href: inView }) : null;
  byId("pin-here").replaceChildren(...(made ? [made] : []));
  K.fitCrumbs();                                         // the trail shares its row with the pin
  for (const a of document.querySelectorAll("#pinned .pin-link")) {
    if (a.closest("li").getAttribute("data-href") === inView) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
}

// --- the frame ---------------------------------------------------------------------------------------------------

// A page was asked for: the menu is drawn from what is known, so that nothing in it moves while the page loads.
export function asked() {
  drawPins();
  if (search.box && search.box.open) search.box.close();
}

// The page is in view, and so is who reads it. The service is asked for the pins again: one that no longer opens for
// this person is then gone, with nothing said about it.
export function shown(space) {
  search.offered = Boolean(space) && space.principal.permissions.includes("inventory.read");
  byId("find-open").hidden = !search.offered;
  if (!search.offered) { byId("pinned").hidden = true; byId("pin-here").replaceChildren(); return; }
  drawPins();
  drawPinHere();
  readPins().catch(() => null);
}

// --- saved views (INV-2) -----------------------------------------------------------------------------------------

// The menu of saved views beside the systems table, and the form that keeps the table as it is now. The table hands
// it: the service's list, how the table is set (as address keys), what that says in words, and what to do on a choice.
export function viewsMenu({ kept, current, words, open, saved, removed }) {
  const { h, fill, named, count } = K;
  const box = h("div", { class: "picker-box views-box" });
  const summary = h("summary", {}, "Views");
  const menu = h("details", { class: "picker save-view", id: "save-view" }, summary, box);
  const draw = () => {
    const now = current();
    const mine = kept.views.find((v) => v.id === now.v && v.mine) || null;
    const opened = kept.views.find((v) => v.id === now.v) || null;
    fill(summary, opened ? ["View: ", named(opened.name)] : "Views");
    const status = h("p", { class: "muted small", role: "status", id: "view-status" });
    const rows = kept.views.filter((v) => v.open).map((v) => {
      const pick = h("button", { type: "button", class: "view-pick", "data-reads": "", "data-view": v.id, "data-count": v.count, "aria-pressed": String(v.id === now.v) }, named(v.name));
      pick.addEventListener("click", () => open(v.id === now.v ? null : v));
      let off = null;
      if (v.can_remove) {
        off = h("button", { type: "button", class: "quiet-button view-off", "aria-label": `Remove the view ${v.name}` }, "Remove");
        off.addEventListener("click", async () => {
          try { await K.send(`/v1/groups/${v.id}/remove`, {}); K.state.wrote = null; await removed(v); } catch (error) { status.textContent = `Not removed: ${error.message}`; }
        });
      }
      return h("li", { class: "view-row" }, pick, h("span", { class: "muted small" }, `${count(v.count, "row")} · ${v.mine ? (v.shared ? "yours, shared" : "yours alone") : `shared by ${v.by_says}`}`), off);
    });
    const none = kept.views.length ? null : h("p", { class: "muted small", id: "views-none" }, "No view is saved here yet.");
    const list = rows.length ? h("ul", { class: "plain-list view-list", id: "saved-views" }, rows) : none;
    if (!kept.can_save) {
      const why = h("div", { id: "view-refused" });
      refusal(kept.why_not).then((node) => why.replaceChildren(node));
      fill(box, list, why);
      return;
    }
    const name = h("input", { type: "text", id: "view-name", maxlength: String(kept.limits.name), autocomplete: "off", value: mine ? mine.name : "" });
    const share = h("select", { id: "view-who" }, h("option", { value: "private" }, "Only me"), h("option", { value: "shared", selected: Boolean(mine && mine.shared) }, "Everyone here"));
    const record = h("p", { class: "small", id: "view-record" });
    const say = () => fill(record, "This will record a view", name.value.trim() ? [" called ", h("strong", {}, name.value.trim())] : null, `: ${words()}. It keeps the question, not the rows, and changes nothing else.`,
      share.value === "shared" ? " Everyone who reads the inventory here can read its name, and sees only the rows they may open." : null);
    name.addEventListener("input", say);
    share.addEventListener("change", say);
    const keep = (into) => async () => {
      status.textContent = "Saving.";
      const t = current();
      const body = { name: name.value, visibility: share.value, conditions: t.c, text: t.q.trim(), columns: t.cols };
      for (const [key, value] of [["type", t.type], ["sort", t.sort], ["grouping", t.group]]) if (value) body[key] = value;
      if (t.sort) body.direction = t.dir;
      if (into) body.view_id = into.id;
      try { const made = await K.send("/v1/groups", body); K.state.wrote = null; await saved(made.group); byId("view-status").textContent = `Saved: ${made.group.name}.`; } catch (error) { status.textContent = `Not saved: ${error.message}`; }
    };
    const anew = h("button", { type: "button", id: "view-save", class: mine ? "quiet-button" : null }, mine ? "Save as another view" : "Save this view");
    anew.addEventListener("click", keep(null));
    const again = mine ? h("button", { type: "button", id: "view-update" }, "Save changes to this view") : null;
    if (again) again.addEventListener("click", keep(mine));
    say();
    fill(box, list, h("div", { class: "view-form", id: "view-form" }, h("p", { class: "view-head" }, "Keep the table as it is now"),
      h("div", { class: "row" }, K.field("view-name", "What to call it", name), K.field("view-who", "Who can open it", share)), record, h("div", { class: "row" }, again, anew)), status);
  };
  draw();
  return { node: menu, draw, close: () => { menu.open = false; }, set: (page) => { kept = page; draw(); } };
}

export function install(kit) {
  K = kit;
  search.box = searchBox();
  document.body.append(search.box);
  const button = byId("find-open");
  button.querySelector("kbd").textContent = mac ? "⌘K" : "Ctrl K";
  button.setAttribute("title", `Search this workspace (${mac ? "⌘K" : "Ctrl K"})`);
  button.addEventListener("click", openSearch);
  document.addEventListener("keydown", (event) => {
    if (!(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey || event.repeat || event.defaultPrevented || event.key.toLowerCase() !== "k") return;
    if (!search.offered || (!search.box.open && somethingOpen())) return;
    event.preventDefault();
    openSearch();
  });
  // The menu of views and the reason beside a pin close when something else is pressed, or with Escape.
  const loose = () => Array.from(document.querySelectorAll("#save-view[open], #pin-refused[open]"));
  document.addEventListener("click", (event) => { for (const el of loose()) if (event.target instanceof Node && event.target.isConnected && !el.contains(event.target)) el.open = false; });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    for (const el of loose()) { const inside = el.contains(document.activeElement); el.open = false; if (inside) el.querySelector("summary").focus(); }
  });
  kit.provide("pin", pinControl);
  kit.provide("pinRefresh", () => { drawPinHere(); return true; });
  kit.provide("pinsRead", () => readPins());
}
