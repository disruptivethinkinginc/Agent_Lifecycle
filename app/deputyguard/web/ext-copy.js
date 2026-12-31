// DeputyGuard console: package "copy".
//
// How a page reads, in three shared pieces and nothing of its own to record:
//   - "About this data": the one place on a page for its limits, its counting rules and its disclaimers. A block marks
//     such a line with kit.limit(...); the line is moved into the panel, never dropped, and printed in full.
//   - tables: one that is wider than its place says so and keeps its first column in view, and a column that would
//     wrap a cell to six lines is given more width instead.
//   - refusals: a refused record names the field by the label on the screen, beside that field, never by the name the
//     service calls it.

export const WRITES = [];

let K = null;

// --- "About this data" ---------------------------------------------------------------------------------------------

// A line for the panel. An object first gives attributes, such as an id; everything else is the line's text.
export function limit(...parts) {
  const plain = parts.length && parts[0] && typeof parts[0] === "object" && !(parts[0] instanceof Node) && !Array.isArray(parts[0]);
  const { class: named, ...attrs } = plain ? parts.shift() : {};
  return K.h("p", { ...attrs, class: `about-line${named ? ` ${named}` : ""}`, "data-about": "" }, parts);
}

// A page opens with one sentence. What follows it in the same breath is a limit or a rule, and goes to the panel.
const FIRST = /^(.*?[.?!])\s+(?=[A-Z"“])(.+)$/s;
export function opening(lede) {
  if (typeof lede !== "string") return [lede, null];
  const cut = FIRST.exec(lede.trim());
  return cut ? [cut[1], cut[2]] : [lede, null];
}

// The same cut for a paragraph the service worded: its first sentence stays, the rest is for the panel.
export function brief(text, attrs = { class: "muted" }) {
  const [first, rest] = opening(text);
  return [first ? K.h("p", attrs, first) : null, rest ? limit(rest) : null];
}

// One line that must be read on the page itself: a known risk, a gap, an open duty, or that nothing is sent.
export function standing(text, attrs = {}) {
  return text ? K.h("p", { ...attrs, class: `standing${attrs.class ? ` ${attrs.class}` : ""}` }, text) : null;
}

// The sentence of a longer text that must stay in view: the text without it, and the sentence as a standing line.
export const sentences = (text) => String(text).split(/(?<=[.?!])\s+(?=[A-Z"])/);
export function apart(text, phrase) {
  const said = sentences(text);
  const kept = said.filter((line) => line.includes(phrase));
  return [said.filter((line) => !kept.includes(line)).join(" "), standing(kept.join(" "))];
}

const panel = () => document.getElementById("about-data");
const opener = () => document.getElementById("about-open");
export function shut(focus = false) {
  const [box, button] = [panel(), opener()];
  if (!box || box.hidden) return false;
  box.hidden = true;
  button.setAttribute("aria-expanded", "false");
  if (focus) button.focus({ preventScroll: true });
  return true;
}
function open() {
  const [box, button] = [panel(), opener()];
  if (!box) return;
  box.hidden = false;
  button.setAttribute("aria-expanded", "true");
  box.focus({ preventScroll: true });
}

// Move every marked line of the page into its panel. Lines a part of the page draws later join it when they arrive;
// a part that is drawn again replaces the line it said before.
export function gather(main) {
  const button = opener();
  const page = main.firstElementChild;
  if (!page || !button) return;
  let box = panel();
  const found = Array.from(main.querySelectorAll("[data-about]")).filter((el) => !box || !box.contains(el));
  if (!box && found.length) {
    box = K.h("section", { class: "about-data", id: "about-data", role: "region", "aria-labelledby": "about-data-title", tabindex: "-1", hidden: true },
      K.h("h2", { id: "about-data-title" }, "About this data"), K.h("div", { id: "about-data-body" }));
    page.append(box);
  }
  if (box) {
    const body = box.querySelector("#about-data-body");
    for (const line of found) {
      const says = line.textContent.trim();
      const twin = Array.from(body.children).find((el) => (line.id && el.id === line.id) || el.textContent.trim() === says);
      if (!says) { line.remove(); continue; }
      if (twin) twin.replaceWith(line); else if (line.tagName === "DETAILS" || !body.querySelector(":scope > details")) body.append(line); else body.querySelector(":scope > details").before(line);
    }
    if (page.lastElementChild !== box) page.append(box);
  }
  button.hidden = !box;
}

function panelKeys() {
  const button = opener();
  if (!button) return;
  button.addEventListener("click", () => { if (panel() && panel().hidden) open(); else shut(); });
  document.addEventListener("click", (event) => {
    const at = event.target instanceof Element ? event.target : null;
    if (!at || !at.closest("#about-data, #about-open") || at.closest("#about-data a")) shut();
  });
  document.addEventListener("keydown", (event) => { if (event.key === "Escape" && shut(true)) event.stopPropagation(); }, true);
  addEventListener("scroll", () => shut(), { passive: true });
}

// --- tables --------------------------------------------------------------------------------------------------------

const CUE = "More columns than fit: scroll the table sideways. The first column stays in view.";
const STEPS = 7;                                    // the widths a column can be given: .w1 to .w7 in ext-copy.css
const LINES = 5;

// How many lines the text of one cell takes. A cell that holds controls or a list is as tall as what it holds.
function linesIn(cell) {
  if (cell.querySelector("button, input, select, textarea, ul, ol, dl, svg, details")) return 0;
  const range = document.createRange();
  range.selectNodeContents(cell);
  const line = parseFloat(getComputedStyle(cell).lineHeight);
  return line ? Math.round(range.getBoundingClientRect().height / line) : 0;
}

function widen(grid) {
  if (getComputedStyle(grid.querySelector("tr")).display !== "table-row") return;       // read one record at a time
  const heads = Array.from(grid.querySelectorAll(":scope > thead > tr > th"));
  const rows = Array.from(grid.querySelectorAll(":scope > tbody > tr")).slice(0, 200);
  for (let pass = 0; pass < STEPS; pass += 1) {
    const tight = new Set();
    for (const row of rows) for (const cell of row.cells) if (linesIn(cell) > LINES) tight.add(cell.cellIndex);
    let changed = false;
    for (const at of tight) {
      const head = heads[at];
      if (!head) continue;
      const now = Number(head.dataset.wide || 0);
      if (now >= STEPS) continue;
      if (now) head.classList.remove(`w${now}`);
      head.dataset.wide = String(now + 1);
      head.classList.add(`w${now + 1}`);
      changed = true;
    }
    if (!changed) return;
  }
}

const fitted = new WeakMap();
export function fit(main) {
  for (const grid of main.querySelectorAll("table")) {
    let wrap = grid.parentElement;
    if (!wrap.classList.contains("table-wrap")) {
      if (wrap.closest(".table-wrap, svg")) continue;
      wrap = K.h("div", { class: "table-wrap plain-wrap" });
      grid.replaceWith(wrap);
      wrap.append(grid);
    }
    if (fitted.get(grid) === wrap) continue;
    fitted.set(grid, wrap);
    // The systems table and the case list may bring a cue of their own.
    let cue = wrap.nextElementSibling && wrap.nextElementSibling.classList.contains("scroll-cue") ? wrap.nextElementSibling : null;
    if (!cue) { cue = K.h("p", { class: "muted small scroll-cue no-print", hidden: true }, CUE); wrap.after(cue); }
    wrap.classList.add("cued");
    const measure = () => {
      if (!wrap.isConnected || !wrap.clientWidth || !grid.rows.length) return;
      widen(grid);
      const over = wrap.scrollWidth > wrap.clientWidth + 1;
      cue.hidden = !over;
      wrap.classList.toggle("over", over);
      // A part that scrolls can be reached and scrolled from the keyboard.
      if (over) { wrap.tabIndex = 0; wrap.setAttribute("role", "region"); if (!wrap.hasAttribute("aria-label")) wrap.setAttribute("aria-label", "Table, scrolls sideways"); } else if (wrap.tabIndex === 0) { wrap.removeAttribute("tabindex"); wrap.removeAttribute("role"); }
    };
    new ResizeObserver(() => requestAnimationFrame(measure)).observe(wrap);
    new ResizeObserver(() => requestAnimationFrame(measure)).observe(grid);
  }
}

// --- refusals ------------------------------------------------------------------------------------------------------

const spaced = (key) => String(key).replace(/_/g, " ");
const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);
// Keys whose own words would not be understood where no field of the form carries them.
const CALLED = { asset_id: "System", asset_ids: "Systems", other_asset_id: "The other system", owner_id: "Person", exam_id: "Examination", collected_at: "When it was collected",
  sign_in: "Member", ref: "Reference", exits: "Exit steps", rows: "Lines of the file", subset: "What to keep", control_total: "Count from the business system", control_source: "Where that count comes from",
  signal_min_group: "Smallest group shown", at: "When it happened", on: "Date", as_of: "As of", where: "Where it applies", pack: "Rule set" };
const called = (key) => CALLED[key] || capital(spaced(key));
const VERB = "must|is|are|names|needs|takes|has|had|was|were|cannot|belong|belongs|refers|give|gives|counts|happened|does|do";
const LEAD = new RegExp(`^([a-z][a-z0-9]*(?:_[a-z0-9]+)*)(?:(,| and) ([a-z][a-z0-9_]*))? (?=(?:${VERB})\\b)`);

// Which field a refusal is about, from what the service answered: the key it names, or none.
export function keyIn(message, field = null) {
  if (field) return field;
  const quoted = /^Fill in "([a-z0-9 ]+)"/.exec(message);
  if (quoted) return quoted[1].replace(/ /g, "_");
  const lead = LEAD.exec(message);
  return lead ? lead[1] : null;
}

// The refusal in words a person can act on. `label` is what the field is called on the screen, where one was found.
export function plain(message, label = null, field = null) {
  const said = String(message || "The request failed.");
  const key = keyIn(said, field);
  const name = (k) => `“${label && k === key ? label : called(k)}”`;
  let text = said;
  if (said === "The request body is not valid JSON.") return "What was sent could not be read. Try again.";
  if (key && said === "A required parameter is missing.") return `Fill in ${name(key)}.`;
  if (/^Fill in "/.test(said)) text = said.replace(/^Fill in "[^"]+"/, `Fill in ${name(key)}`);
  else if (key && LEAD.test(said)) {
    const rest = said.replace(LEAD, "");
    const two = LEAD.exec(said);
    const both = two && two[3] ? `${name(two[1])} and ${name(two[3])}` : name(key);
    if (/^(?:must be|is) (?:one of|among)\b|^must be (?:[a-z_]+, )*[a-z_]+,? or [a-z_]+\.$|^is (?:[a-z_]+,? )+or [a-z_]+\.$/.test(rest)) text = `Choose one of the answers listed for ${both}.`;
    else if (/^must be (?:a date|an ISO|a date and time)/.test(rest)) {
      const after = /\), (.+)$|\)( after .+)$/.exec(rest);
      const timed = /ISO|and time/.test(rest);
      const tail = after ? (after[1] ? `, ${after[1]}` : after[2]) : ".";
      text = `Give ${both} as a date${timed ? " and a time" : ""}${tail}`;
    } else if (/^(?:is|are) not valid\.$/.test(rest)) text = `${both} could not be read. Choose or type it again.`;
    else if (/^must name each of /.test(rest)) text = `Choose at least one answer for ${both}.`;
    else text = `${both} ${rest}`;
  }
  // Whatever is left of the service's own names is said as words.
  return text.replace(/\{([^{}]*)\}/g, (_, inner) => inner.replace(/_/g, " ")).replace(/ ?\(YYYY-MM-DD\)/g, "").replace(/\b(?:[a-z0-9]+_)+[a-z0-9]+\b/g, (k) => (CALLED[k] ? CALLED[k].toLowerCase() : spaced(k)))
    .replace(/an ISO 8601 timestamp with a timezone/g, "a date and a time").replace(/\ba JSON\b/g, "a").replace(/\bparameter\b/g, "answer");
}

const CONTROL = "input:not([type=hidden]), select, textarea";
const shown = (el) => !el.disabled && !el.closest("[hidden]");
const empty = (el) => (el.type === "checkbox" || el.type === "radio" ? false : !String(el.value || "").trim());

// What a control is called on the screen, without its hint.
export function labelOf(control) {
  const group = control.type === "radio" || control.type === "checkbox" ? control.closest("fieldset") : null;
  const own = group ? group.querySelector("legend") : (control.id && document.querySelector(`label[for="${CSS.escape(control.id)}"]`)) || control.closest("label");
  const says = own ? Array.from(own.childNodes).filter((n) => !(n instanceof Element && n.matches("input, select, textarea, .muted, .hint"))).map((n) => n.textContent).join("") : control.getAttribute("aria-label") || control.getAttribute("placeholder") || "";
  return says.trim().replace(/\s+/g, " ").replace(/\s*\([^)]*\)\s*$/, "").replace(/[.:]$/, "") || null;
}

// The control of this form that a key stands for: said outright, by its id, or by what was sent for that key.
function controlFor(status, key, sent) {
  for (let scope = status.parentElement; scope && scope.id !== "main" && scope !== document.body; scope = scope.parentElement) {
    const all = Array.from(scope.querySelectorAll(CONTROL)).filter(shown);
    if (!all.length) continue;
    if (!key) { const blank = all.find((el) => empty(el) && !/optional/i.test((labelOf(el) || "") + (el.closest(".field") ? el.closest(".field").textContent : ""))); if (blank) return blank; continue; }
    const last = key.split("_").pop();
    const score = (el) => {
      const id = String(el.id || el.name || "").replace(/-/g, "_");
      const said = el.closest("[data-key]");
      if (said && said.dataset.key === key) return 100;
      if (id === key || id.endsWith(`_${key}`)) return 60;
      const value = sent && Object.prototype.hasOwnProperty.call(sent, key) ? sent[key] : undefined;
      if (typeof value === "string" && value && el.value === value) return 50;
      if (id.includes(key)) return 40;
      const words = (labelOf(el) || "").toLowerCase();
      if (words.includes(spaced(key))) return 35;
      if (last.length > 2 && id.endsWith(`_${last}`)) return 30;
      if (empty(el) && (value === "" || value === undefined || value === null)) return 10;
      return 0;
    };
    const best = all.map((el) => [score(el), el]).filter(([n]) => n > 0).sort((a, b) => b[0] - a[0]);
    // An empty field is taken for the one meant only where it is the only empty one.
    if (best.length && (best[0][0] > 10 || best.filter(([n]) => n === 10).length === 1)) return best[0][1];
  }
  return null;
}

function unmark(control) {
  const note = document.getElementById(`${control.id}-error`);
  if (note) note.remove();
  control.removeAttribute("aria-invalid");
  const left = (control.getAttribute("aria-describedby") || "").split(" ").filter((id) => id && id !== `${control.id}-error`).join(" ");
  if (left) control.setAttribute("aria-describedby", left); else control.removeAttribute("aria-describedby");
}

let made = 0;
export function mark(control, says) {
  if (!control.id) control.id = `field-${made += 1}`;
  unmark(control);
  const note = K.h("p", { class: "field-error", id: `${control.id}-error` }, says);
  const group = control.type === "radio" || control.type === "checkbox" ? control.closest("fieldset") : null;
  if (group) (group.querySelector("legend") || group.firstElementChild).after(note); else (control.closest("label") || control).after(note);
  control.setAttribute("aria-invalid", "true");
  control.setAttribute("aria-describedby", [...(control.getAttribute("aria-describedby") || "").split(" ").filter(Boolean), note.id].join(" "));
  const clear = () => { unmark(control); control.removeEventListener("input", clear); control.removeEventListener("change", clear); };
  control.addEventListener("input", clear);
  control.addEventListener("change", clear);
  for (let el = control.parentElement; el && el.id !== "main"; el = el.parentElement) if (el.tagName === "DETAILS") el.open = true;
  control.focus();
}

// Said where a record was refused: beside the field it is about, and in a few words beside the button. A refusal that
// is about no field, such as a rule that stops it, is said in full beside the button.
export function refused(status, error, lead = "Not recorded") {
  const message = String(error && error.message ? error.message : error);
  const invalid = !error || !error.code || error.code === "invalid_request";
  const key = invalid ? keyIn(message, error && error.data && error.data.error ? error.data.error.field : null) : null;
  const control = invalid && (key || message === "A required parameter is missing.") ? controlFor(status, key, error ? error.sent : null) : null;
  const label = control ? labelOf(control) : null;
  if (!control) { status.textContent = K.worded(`${lead}: ${plain(message, null, key)}`); return; }
  mark(control, K.worded(key ? plain(message, label, key) : `Fill in “${label || "this field"}”.`));
  status.textContent = `${lead}. ${label ? `See “${label}”.` : "See the field marked above."}`;
}

// The same for what a form checks before it sends anything: the first of these controls that is empty is marked.
export function missing(status, says, ...controls) {
  const blank = controls.find((el) => el && empty(el));
  if (!blank) { status.textContent = says; return; }
  const label = labelOf(blank);
  const verb = blank.tagName === "SELECT" ? "Choose an answer for" : "Fill in";
  mark(blank, label ? `${verb} “${label}”.` : says);
  status.textContent = `Nothing was recorded. ${label ? `See “${label}”.` : "See the field marked above."}`;
}

export function install(kit) {
  K = kit;
  kit.limit = limit;
  kit.brief = brief;
  kit.standing = standing;
  kit.apart = apart;
  kit.sentences = sentences;
  kit.refused = refused;
  kit.missing = missing;
  kit.mark = mark;
  kit.plain = plain;
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", panelKeys); else panelKeys();
}
