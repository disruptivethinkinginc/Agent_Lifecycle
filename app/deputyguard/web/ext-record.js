// DeputyGuard console: gap package "record".
//
// One system's record: its verdict, what stands behind each statement, its owners and its history.
//
// A package reads with kit.get and writes with kit.send, which opens only for a path listed in WRITES below.
// It reaches no network itself, keeps nothing in the browser and renders every imported string as text.
//
// What a person enters here (an approval, what stops, a version, a link, who does an item, an offboarding task)
// is a record of this workspace. Each is worded "entered by a person, not verified", and nothing is sent to
// anyone or changed in any other system.

// The paths this package's own records are written through. Each is a record of this workspace and nothing else.
export const WRITES = [
  /^\/v1\/assets\/agt_[0-9a-f]{20}\/approval$/, /^\/v1\/assets\/agt_[0-9a-f]{20}\/purpose$/,
  /^\/v1\/assets\/agt_[0-9a-f]{20}\/versions$/, /^\/v1\/assets\/agt_[0-9a-f]{20}\/lineage$/,
  /^\/v1\/assets\/agt_[0-9a-f]{20}\/work$/, /^\/v1\/assets\/agt_[0-9a-f]{20}\/owner\/answer$/,
  /^\/v1\/findings\/fnd_[0-9a-f]{20}\/plan$/,
  /^\/v1\/owners\/per_[0-9a-f]{20}\/sign-in$/, /^\/v1\/owners\/per_[0-9a-f]{20}\/offboarding$/,
  /^\/v1\/offboardings\/off_[0-9a-f]{20}\/tasks$/, /^\/v1\/offboardings\/off_[0-9a-f]{20}\/closure$/,
];

// The kit, kept at install. The system page in app.js calls the builders exported below.
let K = null;

// The one scale of how firmly a thing is known. The words are the server's; these are its fallbacks and tones.
const SCALE = {
  system: ["Read from the system itself (a scripted connection in this build)", "ok"],
  file: ["From an uploaded file", "plain"],
  person: ["Entered by a person, not verified", "medium"],
  asked: ["Asked, not confirmed", "progress"],
  open: ["Not confirmed", "medium"],
  unknown: ["Not known", "unknown"],
};
const STAGES = ["Found", "Owned", "Exit plan agreed", "Out of service (quarantine)", "Retired", "Disposed of"];
const MARK = { done: "Recorded", now: "In progress", open: "Open", none: "Not started", disputed: "Disputed" };
const HELD_AS = { business: "accountable owner", technical: "technical owner", backup: "backup owner" };
const CONSOLE = /^\/#(\/[a-z]+(?:\/[a-z]+)?(?:\/[a-z]+_[0-9a-f]{20})?)$/;
const EVIDENCE_ID = /^ev_[0-9a-f]{20}$/;
const DATE = /^\d{4}-\d{2}-\d{2}$/;
const OFF = /^off_[0-9a-f]{20}$/;

// A console link from a response is used only if it has the exact shape of a screen this console serves.
const toConsole = (value) => { const m = typeof value === "string" ? CONSOLE.exec(value) : null; return m ? K.link(m[1]) : null; };
const moment = (value) => (!value ? "" : DATE.test(value) ? value : K.when(value));
const may = (space, operation) => Boolean(space && space.operations.includes(operation));
const textBox = (id, max = 300, value = "") => K.h("input", { type: "text", id, maxlength: String(max), autocomplete: "off", value: value || null });
const dateBox = (id, attrs = {}) => K.h("input", { type: "date", id, ...attrs });
const filled = (pairs) => Object.fromEntries(pairs.filter(([, value]) => typeof value === "string" && value.trim() !== "").map(([key, value]) => [key, value.trim()]));
const systemName = (asset) => (asset && asset.name ? asset.name : "A system with no name");

// --- the one scale ---------------------------------------------------------------------------------

// A chip that says what a statement rests on. Always words, never a colour alone.
export function chip(known) {
  if (!K || !known) return null;
  const { h } = K;
  const basis = known.basis in SCALE ? known.basis : "unknown";
  const [says, tone] = SCALE[basis];
  const detail = [known.source ? K.named(known.source) : null, known.by ? `by ${known.by}` : null, known.at ? moment(known.at) : null].filter(Boolean);
  return h("span", { class: `basis basis-${basis} basis-tone-${tone}` },
    h("span", { class: "basis-mark", "aria-hidden": "true" }),
    h("span", { class: "basis-says" }, known.says || says),
    detail.map((part) => h("span", { class: "basis-detail" }, part)));
}

// --- evidence by source and date -----------------------------------------------------------------

// Names are asked for once per screen: every list drawn in the same turn shares one request per sixty records.
let wanted = [];
let asking = null;
function askNames() {
  const batch = wanted;
  wanted = [];
  asking = null;
  const ids = [...new Set(batch.flatMap((entry) => entry.ids))];
  const parts = [];
  for (let i = 0; i < ids.length; i += 60) parts.push(ids.slice(i, i + 60));
  Promise.all(parts.map((part) => K.get("/v1/evidence-names", { ids: part.join(",") }).then((page) => page.records).catch(() => [])))
    .then((lists) => { const byId = new Map(lists.flat().map((record) => [record.id, record])); for (const entry of batch) entry.fill(byId); });
}

// Evidence as named sources with dates. A record is a link from the start; its source and date are written in
// as soon as the server names them. A sign-in that may not read evidence keeps the plain links.
export function evidenceNames(ids, label = "Evidence") {
  if (!K || !ids || !ids.length) return null;
  const { h } = K;
  const records = ids.filter((id) => EVIDENCE_ID.test(id));
  const shown = records.slice(0, 12);
  const other = ids.length - records.length;
  const summary = h("summary", {}, `${label}: ${K.count(ids.length, "record")}`);
  const rows = shown.map((id, i) => {
    const anchor = h("a", { href: K.link(`/evidence/${id}`) }, `Record ${i + 1}`);
    const says = h("span", { class: "evidence-says" });
    return { id, anchor, says, row: h("li", {}, anchor, says) };
  });
  const node = h("details", { class: "evidence evidence-named" }, summary,
    h("ul", {}, rows.map((r) => r.row),
      records.length > shown.length ? h("li", { class: "muted" }, `and ${records.length - shown.length} more from the same sources`) : null,
      other ? h("li", { class: "muted" }, `${K.count(other, "report")} kept with a case, shown on the case itself`) : null));
  if (shown.length) {
    wanted.push({ ids: shown, fill: (byId) => {
      const sources = new Map();
      for (const r of rows) {
        const record = byId.get(r.id);
        if (!record) continue;
        K.fill(r.anchor, K.named(record.source), ` · ${moment(record.at)}`);
        K.fill(r.says, ` ${record.says} `, chip({ basis: record.known.basis, says: record.known.says }));
        if (!sources.has(record.source) || sources.get(record.source) < record.at) sources.set(record.source, record.at);
      }
      if (sources.size) {
        const named = [...sources].map(([source, at]) => `${source} (${at.slice(0, 10)})`);
        K.fill(summary, `${label}: ${named.slice(0, 3).join(", ")}${named.length > 3 ? ` and ${named.length - 3} more` : ""}`,
          ids.length > 1 ? ` · ${K.count(ids.length, "record")}` : null);
      }
    } });
    if (!asking) asking = setTimeout(askNames, 0);
  }
  return node;
}

// --- the verdict and the rail ----------------------------------------------------------------------

// The one line: stage · how firmly known · what remains. Where records disagree, that is said first.
export function verdictLine(verdict, id = "verdict-line") {
  if (!K || !verdict) return null;
  const { h } = K;
  return h("p", { class: `verdict-line${verdict.disagrees ? " disputed" : ""}`, id },
    verdict.not_assessed ? [h("strong", { class: "verdict-outside" }, String(verdict.not_assessed)), h("span", { class: "verdict-sep", "aria-hidden": "true" }, " · ")] : null,
    verdict.disagrees ? [h("strong", { class: "verdict-clash" }, verdict.disagrees.says), h("span", { class: "verdict-sep", "aria-hidden": "true" }, " · ")] : null,
    h("strong", { class: "verdict-stage" }, verdict.stage_says), h("span", { class: "verdict-sep", "aria-hidden": "true" }, " · "),
    h("span", { class: "verdict-known" }, verdict.known.says), h("span", { class: "verdict-sep", "aria-hidden": "true" }, " · "),
    h("span", { class: "verdict-remains" }, verdict.remains_says));
}

// Both readings, each named for the record it comes from, and which one governs.
function disagreement(verdict) {
  const { h } = K;
  const d = verdict.disagrees;
  const said = d.readings.map((r) => `${r.source} says: ${r.says}. `).join("");
  const reason = d.why.startsWith(said) ? d.why.slice(said.length) : d.why;
  return h("div", { class: "verdict medium", id: "records-disagree" },
    h("strong", {}, d.says),
    h("ul", { class: "readings" }, d.readings.map((r) => h("li", { class: r.source === d.governs ? "governs" : null },
      h("strong", {}, K.named(r.source), ": "), r.says, r.at ? h("span", { class: "muted small" }, ` (${moment(r.at)})`) : null,
      r.source === d.governs ? [" ", K.tag("Governs", "medium")] : null))),
    h("p", {}, `The more cautious one governs. ${reason}`));
}

// Six stages, each with a mark and a word for its state. The same rail is drawn on a system and on its cases.
export function rail(verdict, { id = "lifecycle", heading = null } = {}) {
  if (!K || !verdict) return null;
  const { h } = K;
  const earlier = verdict.cases.filter((c) => !c.current);
  return h("div", { class: "card rail-card", id },
    heading,
    h("ol", { class: "rail rail-six" }, verdict.rail.map((st) => {
      const href = toConsole(st.href);
      return h("li", { class: `stage ${st.state in MARK ? st.state : "none"}` },
        h("span", { class: "stage-dot", "aria-hidden": "true" }),
        h("span", { class: "stage-name" }, st.name),
        h("span", { class: "stage-word" }, st.mark || MARK[st.state] || ""),
        h("span", { class: "stage-says" }, href ? h("a", { href }, st.ref ? `${st.ref}: ${st.says}` : st.says) : st.says));
    })),
    verdict.disagrees ? disagreement(verdict) : null,
    verdict.remains.length ? h("details", { class: "remains", id: `${id}-remains`, open: verdict.remains.length < 4 },
      h("summary", {}, `What remains (${verdict.remains.length})`),
      h("ul", { class: "unknowns" }, verdict.remains.map((item) => h("li", {}, item)))) : null,
    earlier.length ? h("p", { class: "muted small", id: `${id}-earlier` }, "Earlier cases: ",
      earlier.map((c, i) => [i ? "; " : "", toConsole(c.console) ? h("a", { href: toConsole(c.console) }, c.number) : c.number, ` ${c.says}`]), ".") : null);
}

// The same six stages in the width of a table cell: one mark per stage, and the states in words for a reader.
export function miniRail(states, line) {
  if (!K) return null;
  const { h } = K;
  return h("span", { class: "mini-rail", title: line || null },
    states.map((state) => h("span", { class: `mini-seg ${state in MARK ? state : "none"}`, "aria-hidden": "true" })),
    h("span", { class: "sr-only" }, ` ${states.map((state, i) => `${STAGES[i]}: ${MARK[state] || "not known"}`).join(", ")}.`));
}

// --- what a person enters on a system's record -------------------------------------------------------

const personNote = (view) => K.h("p", { class: "muted small" }, view.note);

// What stops if this is switched off: said first, in a sentence, with who entered it.
export function stopsCard(card) {
  const view = card.what_stops;
  if (!K || !view) return null;
  const { h } = K;
  const form = [];
  if (view.can_record) {
    const does = textBox("stops-does", 300, view.does);
    const volume = textBox("stops-volume", 300, view.volume);
    const fallback = textBox("stops-fallback", 300, view.fallback);
    const restore = textBox("stops-restore", 300, view.restore);
    form.push(h("details", { class: "section", id: "stops-form" },
      h("summary", {}, view.state === "on_record" ? "Enter it again" : "Enter what stops", h("span", { class: "hint" }, "each entry replaces the one before it")),
      h("p", { class: "muted small" }, "Say it as you would to a colleague. Never paste a password, a key or a document."),
      K.field("stops-does", "The work that stops", does),
      K.field("stops-volume", "Roughly how much of it there is", volume),
      K.field("stops-fallback", "What people do meanwhile", fallback),
      K.field("stops-restore", "How it is turned back on", restore),
      h("div", { class: "row" }, K.recorder("record-purpose", "Record what stops", false,
        () => filled([["does", does.value], ["volume", volume.value], ["fallback", fallback.value], ["restore", restore.value]]), `/v1/assets/${card.asset.id}/purpose`))));
  }
  return h("div", { class: `card what-stops ${view.state === "on_record" ? "on-record" : "not-on-record"}`, id: "what-stops" },
    h("p", { class: "stops-sentence", id: "stops-sentence" }, view.sentence),
    view.known ? h("p", {}, chip(view.known)) : null,
    view.also_affected.length ? h("p", { class: "muted" }, `Also leaning on the same things: ${K.list(view.also_affected)}.`) : null,
    view.recorded ? h("p", { class: "muted small" }, K.recordedLine(view.recorded, "Entered")) : null,
    form, view.state === "on_record" || view.can_record ? personNote(view) : null);
}

// Who approved it, when, which version, and where the approval itself is kept.
export function approvalCard(card) {
  const view = card.approval_record;
  if (!K || !view) return null;
  const { h } = K;
  const form = [];
  if (view.can_record) {
    const approver = textBox("approval-approver", 120);
    const on = dateBox("approval-on");
    const version = textBox("approval-version", 40);
    const kept = textBox("approval-kept", 300);
    form.push(h("details", { class: "section", id: "approval-form" },
      h("summary", {}, view.state === "on_record" ? "Enter a newer approval" : "Enter the approval", h("span", { class: "hint" }, "earlier entries are kept")),
      h("p", { class: "muted small" }, "Copy it from where the approval is kept. This is your entry, not a check of that place."),
      K.field("approval-approver", "Who approved it: a name and a role", approver),
      K.field("approval-on", "The date of the approval, today or earlier", on),
      K.field("approval-version", "The version that was approved, as its source labels it (optional)", version),
      K.field("approval-kept", "Where the approval is kept: a ticket, a minute, a folder (optional)", kept),
      h("div", { class: "row" }, K.recorder("record-approval", "Record approval", false,
        () => filled([["approver", approver.value], ["approved_on", on.value], ["version", version.value], ["kept_in", kept.value]]), `/v1/assets/${card.asset.id}/approval`))));
  }
  const match = { yes: ["Same version in place", "ok"], no: ["A different version is in place", "high"], unknown: ["Cannot be compared", "plain"] }[view.in_place.matches] || ["Cannot be compared", "plain"];
  return h("div", { class: "card", id: "approval" },
    h("p", {}, K.tag(view.state === "on_record" ? "Approval on record" : "No approval on record", view.state === "on_record" ? "plain" : "medium"), " ", h("span", { id: "approval-says" }, view.says)),
    view.state === "on_record" ? h("dl", { class: "kv" },
      h("dt", {}, "Approved by"), h("dd", {}, K.named(view.approver)),
      h("dt", {}, "On"), h("dd", {}, view.at),
      h("dt", {}, "Version approved"), h("dd", {}, view.version || "Not entered"),
      h("dt", {}, "Kept in"), h("dd", {}, view.kept_in ? K.named(view.kept_in) : "Not entered"),
      h("dt", {}, "How firmly known"), h("dd", {}, chip(view.known))) : null,
    h("p", { id: "approval-in-place" }, K.tag(...match), ` ${view.in_place.says}`),
    view.recorded ? h("p", { class: "muted small" }, K.recordedLine(view.recorded, "Entered")) : null,
    view.earlier.length ? h("details", { class: "evidence" }, h("summary", {}, `Earlier entries (${view.earlier.length})`),
      h("ul", {}, view.earlier.map((e) => h("li", {}, `${e.approver} on ${e.at}${e.version ? `, version ${e.version}` : ""}${e.kept_in ? `, kept in ${e.kept_in}` : ""}. `, K.recordedLine(e.recorded, "Entered"))))) : null,
    form, view.state === "on_record" || view.can_record ? personNote(view) : null);
}

// Version history: what a source reported and what a person entered, and links to the systems it came from.
export function versionsCard(card, view, systems) {
  if (!K || !view) return null;
  const { h } = K;
  const forms = [];
  if (view.can_record) {
    const label = textBox("version-label", 40);
    const on = dateBox("version-on");
    const what = textBox("version-what", 300);
    forms.push(h("details", { class: "section", id: "version-form" },
      h("summary", {}, "Enter a version change", h("span", { class: "hint" }, "a person's entry, shown beside what sources report")),
      K.field("version-label", "The version, as it is labelled", label),
      K.field("version-on", "The date it changed, today or earlier", on),
      K.field("version-what", "What changed, in a sentence", what),
      h("div", { class: "row" }, K.recorder("record-version", "Record version change", false,
        () => filled([["version", label.value], ["changed_on", on.value], ["what_changed", what.value]]), `/v1/assets/${card.asset.id}/versions`))));
    const others = (systems || []).filter((s) => s.id !== card.asset.id);
    if (others.length) {
      const relation = h("select", { id: "lineage-relation" }, Object.entries(view.relations).map(([value, words]) => h("option", { value }, words)));
      const other = h("select", { id: "lineage-other" }, others.map((s) => h("option", { value: s.id }, s.display_name || s.key || "Unnamed")));
      const note = textBox("lineage-note", 300);
      forms.push(h("details", { class: "section", id: "lineage-form" },
        h("summary", {}, "Enter a link to another system", h("span", { class: "hint" }, "replaces, replaced by, copied from, split from")),
        K.field("lineage-relation", "This system", relation),
        K.field("lineage-other", "The other system", other),
        K.field("lineage-note", "A sentence about the link (optional)", note),
        h("div", { class: "row" }, K.recorder("record-lineage", "Record link", false,
          () => filled([["relation", relation.value], ["other_asset_id", other.value], ["note", note.value]]), `/v1/assets/${card.asset.id}/lineage`))));
    }
  }
  return h("div", { class: "card", id: "versions" },
    h("p", { id: "versions-says" }, view.says),
    K.table([
      { label: "Version", cell: (v) => [h("strong", {}, v.label), v.current ? [" ", K.tag("In place now", "plain")] : null] },
      { label: "First reported or changed", cell: (v) => moment(v.first_seen) || "Not known" },
      { label: "What changed", cell: (v) => v.what_changed || (v.entered ? "Not entered" : "A source reports the version, not what changed") },
      { label: "How firmly known", cell: (v) => chip(v.known) },
    ], view.versions, "No source reports a version and nobody has entered one."),
    h("h4", {}, "Where it came from"),
    view.lineage.length ? h("ul", { class: "unknowns", id: "lineage" }, view.lineage.map((line) => h("li", {},
      line.says, " ", K.ID.test(line.other.id || "") ? h("a", { href: K.link(`/asset/${line.other.id}`) }, K.named(systemName(line.other))) : K.named(systemName(line.other)), ". ",
      line.note ? h("q", {}, line.note) : null, " ", chip(line.known), " ", h("span", { class: "muted small" }, K.recordedLine(line.recorded, "Entered")))))
      : h("p", { class: "muted", id: "lineage" }, "No link to another system is entered. That is not evidence that it was built from nothing."),
    forms, personNote(view));
}

// Exit-plan items: each open gap and each step, with a named person and a date where one was given.
export function workCard(card, view) {
  if (!K || !view) return null;
  const { h } = K;
  const form = [];
  if (view.can_assign && view.items.length && view.people.length) {
    const item = h("select", { id: "work-item" }, view.items.map((i) => h("option", { value: i.key }, i.text.length > 90 ? `${i.text.slice(0, 89)}…` : i.text)));
    const person = h("select", { id: "work-person" }, K.options(view.people));
    const due = dateBox("work-due");
    form.push(h("div", { class: "answer", id: "work-form" },
      h("h4", {}, "Give an item to a named person"),
      K.field("work-item", "The item", item), K.field("work-person", "Who does it, from the current staff list", person), K.field("work-due", "Due, after today", due),
      h("div", { class: "row" }, K.recorder("assign-work", "Record who does it and by when", false,
        () => filled([["item", item.value], ["assignee_id", person.value], ["due", due.value]]), `/v1/assets/${card.asset.id}/work`)),
      h("p", { class: "muted small" }, "A record of who agreed to do it. Nobody is told by this, and nothing is changed anywhere.")));
  }
  return h("div", { class: "card", id: "exit-work" },
    K.table([
      { label: "To do", cell: (i) => [i.text, i.mine ? [" ", K.tag("Yours", "plain")] : null] },
      { label: "What it is", cell: (i) => (i.kind === "gap" ? "An unanswered part of the exit plan" : "A step to turn it off") },
      { label: "Who", cell: (i) => (i.assignee ? h("strong", {}, K.named(i.assignee.says)) : h("span", { class: "muted" }, `Nobody named: falls to ${i.role}`)) },
      { label: "Due", cell: (i) => (i.due ? [i.due, i.overdue ? [" ", K.tag("Overdue", "medium")] : null] : h("span", { class: "muted" }, "No date set")) },
      { label: "Given", cell: (i) => (i.assigned ? h("span", { class: "muted small" }, K.recordedLine(i.assigned, "Recorded")) : "") },
    ], view.items, "Nothing is open on this system's exit plan."),
    form, personNote(view));
}

// A system's history: what sources reported, what members decided, what its cases confirmed and what a
// person entered. Each line names who, which check and why, where that was kept.
export function historyList(card, now) {
  if (!K) return null;
  const KIND = { evidence: "evidence", decision: "decision", case: "fact", entry: "fact" };
  const rows = card.history.map((e) => {
    const first = e.evidence.find((id) => EVIDENCE_ID.test(id));
    return { at: e.at, kind: KIND[e.kind] || "fact", who: e.who, source: e.source, recorded_at: e.recorded_at,
      href: first ? K.link(`/evidence/${first}`) : null,
      text: `${e.text}${e.check ? ` Check: ${e.check}.` : ""}${e.reason ? ` Reason given: "${e.reason}"` : ""}` };
  });
  return K.chronology(rows, { now, label: "This system's history, oldest first", empty: "No recorded change." });
}

// Who decides an item on Today and by when, as a small form under the item.
export function planForm(finding) {
  if (!K) return null;
  const { h } = K;
  const short = finding.id.slice(4, 12);
  const person = h("select", { id: `plan-who-${short}` }, h("option", { value: "" }, "Leave as it is"));
  const due = dateBox(`plan-due-${short}`);
  const box = h("details", { class: "section plan-form", id: `plan-${short}` },
    h("summary", {}, "Set who decides and by when"),
    K.field(`plan-who-${short}`, "Who decides, from the current staff list", person),
    K.field(`plan-due-${short}`, "Decide by, after today", due),
    h("div", { class: "row" }, K.recorder(`plan-save-${short}`, "Record who decides and by when", false,
      () => filled([["decider_id", person.value], ["due", due.value]]), `/v1/findings/${finding.id}/plan`)),
    h("p", { class: "muted small" }, "A record. Nobody is told by it."));
  let asked = false;
  box.addEventListener("toggle", async () => {
    if (!box.open || asked) return;
    asked = true;
    const page = await K.get("/v1/owners").catch(() => ({ owners: [] }));
    for (const p of page.owners.filter((o) => ["active", "on_leave", "leaving"].includes(o.roster_status))) person.append(h("option", { value: p.id }, p.display_name));
  });
  return box;
}

// --- a picture with the same facts as a table ---------------------------------------------------------

function pictureAndTable(id, title, lede, picture, facts) {
  const { h } = K;
  const narrow = window.matchMedia("(max-width: 760px)").matches;
  const map = h("div", { class: "graph-scroll", id: `${id}-map`, tabindex: "0", role: "region", "aria-label": `${title}, drawn as a map. It scrolls sideways.` }, picture);
  const tab = h("div", { class: "graph-table", id: `${id}-table` }, facts);
  const asMap = h("button", { type: "button", class: "seg", id: `${id}-as-map` }, "Map");
  const asTable = h("button", { type: "button", class: "seg", id: `${id}-as-table` }, "Table");
  const set = (which) => {
    map.hidden = which !== "map";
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
    map, tab);
}

// The departure picture: the person, their systems, and what each system touches.
function departurePicture(off) {
  const { h } = K;
  const branches = off.picture.branches.map((b, i) => ({
    id: `sys-${i}`, label: systemName(b.asset), tone: "plain",
    leaves: [{ id: `sys-${i}-role`, kind: "person", tone: "warn", label: `They are its ${K.list(b.roles.map((r) => HELD_AS[r] || r))}`, sub: b.verdict.length > 60 ? `${b.verdict.slice(0, 59)}…` : b.verdict,
      href: K.ID.test(b.asset.id || "") ? K.link(`/asset/${b.asset.id}`) : null },
    ...b.touches.slice(0, 5).map((t, n) => ({ id: `sys-${i}-t${n}`, kind: "resource", tone: "plain", label: K.cap(t), sub: "" }))],
    more: b.touches.length > 5 ? `${b.touches.length - 5} more in the table` : null,
  }));
  const half = Math.ceil(branches.length / 2);
  const rows = off.picture.branches.flatMap((b) => b.touches.map((t) => ({ b, t })));
  return pictureAndTable("departure-picture", `What ${off.picture.centre} answers for`,
    "The person in the middle, each system they answer for, and what that system touches. The table shows the same facts.",
    K.viz.mindmap({ centre: { id: "centre", label: off.picture.centre, sub: `Last day ${off.last_day}`, kind: "person", state: off.state === "open" ? "Leaving" : "Record closed" },
      left: branches.slice(0, half), right: branches.slice(half), label: `Map of what ${off.picture.centre} answers for. The table shows the same facts.` }),
    K.table([
      { label: "System", cell: (r) => (K.ID.test(r.b.asset.id || "") ? h("a", { href: K.link(`/asset/${r.b.asset.id}`) }, K.named(systemName(r.b.asset))) : K.named(systemName(r.b.asset))) },
      { label: "They are its", cell: (r) => K.list(r.b.roles.map((role) => HELD_AS[role] || role)) },
      { label: "Where it stands", cell: (r) => r.b.verdict },
      { label: "It touches", cell: (r) => K.cap(r.t) },
    ], rows, "No system on your systems list names this person by staff reference."));
}

// --- screens ---------------------------------------------------------------------------------------

const asOfLine = (context) => K.h("p", { class: "muted small" }, `As of ${K.when(context.generated_at)} · ${context.workspace.label}`);

// One offboarding record: what the leaver answers for, who takes each thing over and by when.
async function viewOffboarding(id) {
  const { h } = K;
  const off = await K.get(`/v1/offboardings/${id}`);
  const name = off.person.name;
  const controls = [];
  if (off.can_change) {
    const task = h("select", { id: "off-task" }, off.tasks.map((t) => h("option", { value: t.key }, `${t.done ? "Done: " : ""}${t.text.length > 80 ? `${t.text.slice(0, 79)}…` : t.text}`)));
    const person = h("select", { id: "off-person" }, K.options(off.people, "Leave as it is"));
    const due = dateBox("off-due");
    const stateOf = h("select", { id: "off-state" }, h("option", { value: "" }, "Leave as it is"), h("option", { value: "done" }, "Done"), h("option", { value: "open" }, "Not done after all"));
    const note = textBox("off-note", 300);
    const closing = textBox("off-close-note", 300);
    controls.push(h("div", { class: "card answer", id: "off-form" },
      h("h3", {}, "Update a task"),
      K.field("off-task", "The task", task),
      K.field("off-person", "Who does it, from the current staff list", person),
      K.field("off-due", "Due, after today", due),
      K.field("off-state", "Tick it", stateOf),
      K.field("off-note", "How it was done, in a sentence (goes with a tick)", note),
      h("div", { class: "row" }, K.recorder("off-save", "Record this", true,
        () => filled([["task", task.value], ["assignee_id", person.value], ["due", due.value], ["state", stateOf.value], ["note", stateOf.value ? note.value : ""]]), `/v1/offboardings/${off.id}/tasks`)),
      h("p", { class: "muted small" }, "A tick is the word of whoever records it. It changes nothing in any other system."),
      h("h3", {}, "Close the record"),
      K.field("off-close-note", "A closing sentence (optional)", closing),
      h("div", { class: "row" }, K.recorder("off-close", "Close this record", false, () => filled([["note", closing.value]]), `/v1/offboardings/${off.id}/closure`)),
      h("p", { class: "muted small" }, "It closes once every task is ticked, and is kept as it was.")));
  }
  const message = await K.slot("outbox", { to: "Whoever runs the handover", about: `Offboarding: ${name}`, text: off.message, id: off.id });
  return h("div", { class: "offboarding" },
    K.head(`Offboarding: ${name}`, `Last day ${off.last_day}. ${off.progress.done} of ${off.progress.total} tasks ticked.`, h("a", { href: K.link("/offboardings") }, "Offboarding records")),
    h("div", { class: "row" }, K.tag(off.state === "open" ? "Open" : "Closed", off.state === "open" ? "medium" : "plain"),
      off.person.id && K.ID.test(off.person.id) ? h("a", { href: K.link(`/owners/${off.person.id}`) }, `${name}'s page`) : h("span", { class: "muted small" }, "No longer on a staff list you can read"),
      h("span", { class: "muted small" }, K.recordedLine(off.opened, "Opened"))),
    off.closed ? h("p", { id: "off-closed" }, K.recordedLine(off.closed, "Closed"), off.closed.note ? [" ", h("q", {}, off.closed.note)] : null) : null,
    asOfLine(off.context),
    h("div", { class: "toolbar" }, K.printButton("print-offboarding"),
      message instanceof Node ? message : K.copyButton("copy-offboarding", "Copy as text", off.message)),
    departurePicture(off),
    h("h2", {}, `Tasks (${off.progress.done} of ${off.progress.total} ticked)`),
    h("div", { class: "card", id: "off-tasks" }, K.table([
      { label: "Task", cell: (t) => [t.text, t.now ? h("div", { class: "muted small" }, `The records today: ${t.now}`) : null] },
      { label: "Who", cell: (t) => (t.assignee ? h("strong", {}, K.named(t.assignee.says)) : h("span", { class: "muted" }, "Nobody named")) },
      { label: "Due", cell: (t) => (t.due ? [t.due, t.overdue ? [" ", K.tag("Overdue", "medium")] : null] : h("span", { class: "muted" }, "No date set")) },
      { label: "State", cell: (t) => (t.done ? [K.tag("Ticked", "plain"), h("div", { class: "muted small" }, K.recordedLine(t.done, "Ticked"), t.done.note ? [" ", h("q", {}, t.done.note)] : null)] : K.tag("Open", "medium")) },
    ], off.tasks, "This record has no task.")),
    controls,
    h("p", { class: "muted small", id: "off-says" }, off.note));
}

async function viewOffboardings() {
  const { h } = K;
  const page = await K.get("/v1/offboardings");
  return h("div", {},
    K.head("Offboarding records", "One record per person who is leaving: what they answer for, who takes each thing over and by when.", h("a", { href: K.link("/inventory/owners") }, "Owners")),
    asOfLine(page.context),
    K.table([
      { label: "Person", cell: (r) => (toConsole(r.console) ? h("a", { href: toConsole(r.console) }, K.named(r.person.name)) : K.named(r.person.name)) },
      { label: "Last day", cell: (r) => r.last_day },
      { label: "State", cell: (r) => K.tag(r.state === "open" ? "Open" : "Closed", r.state === "open" ? "medium" : "plain") },
      { label: "Tasks ticked", num: true, cell: (r) => `${r.progress.done} of ${r.progress.total}` },
      { label: "Opened", cell: (r) => h("span", { class: "muted small" }, K.recordedLine(r.opened, "Opened")) },
    ], page.offboardings, "No offboarding record has been opened. Open one from a person's page, under Inventory, Owners."),
    h("p", { class: "muted small" }, page.note));
}

// One question put to the person signed in, with their own answer: accept, ask first, or decline in two steps.
function askCard(ask, n) {
  const { h } = K;
  const path = `/v1/assets/${ask.asset.id}/owner/answer`;
  const parts = [h("h3", {}, ask.text),
    h("p", { class: "muted" }, `Asked by ${ask.asked_by} on ${moment(ask.asked_at)}. `, toConsole(ask.console) ? h("a", { href: toConsole(ask.console) }, `Open ${systemName(ask.asset)}`) : null),
    ask.question ? h("p", { class: "asked-first" }, "You asked first: ", h("q", {}, ask.question.text), ask.question.at ? h("span", { class: "muted small" }, ` (${moment(ask.question.at)})`) : null) : null];
  if (ask.can_answer) {
    const note = textBox(`ask-note-${n}`, 300);
    const review = ask.role === "owner" ? dateBox(`ask-review-${n}`) : null;
    const answer = (response) => () => ({ role: ask.role, response, ...filled([["note", note.value], ["next_review", response === "accept" && review ? review.value : ""]]) });
    parts.push(h("div", { class: "answer" },
      K.field(`ask-note-${n}`, "A note, a reason or your question (needed to decline or to ask)", note),
      review ? K.field(`ask-review-${n}`, "When you will look at it again, within a year (needed to accept)", review) : null,
      h("div", { class: "row" },
        K.recorder(`ask-accept-${n}`, "Accept", true, answer("accept"), path),
        K.recorder(`ask-question-${n}`, "Ask a question first", false, answer("question"), path)),
      K.risky(`ask-decline-${n}`, "Decline", "Declining is recorded as your own answer and leaves this system with nobody accountable until someone else accepts. Decline?",
        K.recorder(`ask-decline-confirm-${n}`, "Yes, record that I decline", false, answer("decline"), path)),
      h("p", { class: "muted small" }, "Your answer is recorded as your own. Accepting grants or restores no access.")));
  }
  return h("div", { class: "card ask", id: `ask-${n}` }, parts);
}

// The business owner's own page: what is asked of them, the systems that name them and what was decided.
async function viewMine() {
  const { h } = K;
  const page = await K.get("/v1/me/systems");
  const who = page.person ? page.person.display_name : null;
  return h("div", { class: "mine" },
    K.head("My systems", who ? `What names ${who}, and what is being asked of you.` : "What names you, and what is being asked of you.", h("a", { href: K.link("/today") }, "Today")),
    asOfLine(page.context),
    h("div", { class: "toolbar" }, K.printButton("print-mine")),
    !page.person ? h("div", { class: "verdict medium", id: "mine-nobody" }, h("strong", {}, "Nothing is addressed to this sign-in yet"), page.note) : null,
    page.person ? [
      h("h2", {}, `Asked of you (${page.asks.length})`),
      page.asks.length ? page.asks.map(askCard) : h("p", { class: "empty", id: "mine-no-asks" }, "Nothing is waiting for your answer."),
      h("h2", {}, `Systems that name you (${page.systems.length})`),
      page.systems.length ? page.systems.map((s, i) => h("div", { class: "card", id: `mine-system-${i}` },
        h("h3", {}, toConsole(s.console) ? h("a", { href: toConsole(s.console) }, K.named(systemName(s.asset))) : K.named(systemName(s.asset))),
        h("p", { class: "muted" }, `You are its ${K.list(s.roles.map((r) => HELD_AS[r] || r))}.`),
        verdictLine(s.verdict, `mine-verdict-${i}`),
        miniRail(s.verdict.rail.map((st) => st.state), s.verdict.line),
        s.work.length ? [h("h4", {}, "Given to you"), h("ul", { class: "unknowns" }, s.work.map((w) => h("li", {}, w.text, w.due ? ` Due ${w.due}.` : " No date set.", w.overdue ? [" ", K.tag("Overdue", "medium")] : null)))] : null,
        h("h4", {}, "What was decided"),
        s.decisions.length ? h("ul", { class: "unknowns" }, s.decisions.slice(0, 5).map((d) => h("li", {}, `${moment(d.at)}: ${d.text}`, d.reason ? [" ", h("q", {}, d.reason)] : null)))
          : h("p", { class: "muted" }, "No decision about it is recorded.")))
        : h("p", { class: "empty" }, "No system on your systems list names you by staff reference."),
      h("p", { class: "muted small", id: "mine-note" }, page.note)] : null);
}

// --- blocks on screens that belong to someone else ---------------------------------------------------

// On a person's page: the sign-in they use, and the one offboarding record for them.
export function ownerBlocks(page, space, offboardings, members) {
  if (!K) return null;
  const { h } = K;
  const p = page.person;
  const open = (offboardings || []).find((o) => o.person.id === p.id && o.state === "open");
  const closed = (offboardings || []).filter((o) => o.person.id === p.id && o.state !== "open");
  const parts = [];
  const record = [h("h3", {}, "Offboarding record")];
  if (open) {
    record.push(h("p", {}, K.tag("Open", "medium"), ` ${open.progress.done} of ${open.progress.total} tasks ticked, last day ${open.last_day}. `,
      h("a", { class: "next quiet", id: "open-offboarding", href: K.link(`/offboarding/${open.id}`) }, "Open the offboarding record")));
  } else if (may(space, "offboarding_open")) {
    const last = dateBox("off-last-day", { value: p.end_date || null });
    record.push(h("p", { class: "muted" }, "One record for this person: what they answer for, who takes each thing over and by when. Opening it changes nothing in any other system and tells nobody."),
      K.field("off-last-day", p.end_date ? "Their last day, as the staff list gives it" : "Their last day (the staff list gives none)", last),
      h("div", { class: "row" }, K.recorder("start-offboarding", "Start offboarding", true, () => filled([["last_day", last.value]]), `/v1/owners/${p.id}/offboarding`,
        (made) => { location.hash = K.link(`/offboarding/${made.id}`); })));
  } else {
    record.push(h("p", { class: "muted", id: "offboarding-none" }, "No offboarding record is open for this person. An IT operator opens one in a workspace of your own: a sample is read-only."));
  }
  if (closed.length) record.push(h("p", { class: "muted small" }, "Closed earlier: ", closed.map((o, i) => [i ? ", " : "", h("a", { href: K.link(`/offboarding/${o.id}`) }, `last day ${o.last_day}`)]), "."));
  parts.push(h("div", { class: "card", id: "offboarding-here" }, record));

  const owners = (members || []).filter((m) => m.role === "owner");
  const link = [h("h3", {}, "Their own sign-in"),
    page.signs_in_as ? h("p", { id: "signs-in-as" }, `An IT operator has said that the sign-in ${page.signs_in_as.says} is this person. They are asked about their own systems and their answers are recorded as their own.`)
      : h("p", { class: "muted", id: "signs-in-as" }, "No sign-in is tied to this person, so their answers are recorded by someone else on their behalf.")];
  if (may(space, "owner_link") && owners.length) {
    const member = h("select", { id: "link-member" }, owners.map((m) => h("option", { value: m.key }, m.says)));
    link.push(K.field("link-member", "A sign-in of this workspace that holds the business owner role", member),
      h("div", { class: "row" }, K.recorder("link-sign-in", "Record that this sign-in is this person", false, () => ({ member: member.value }), `/v1/owners/${p.id}/sign-in`)),
      h("p", { class: "muted small" }, "This is your statement, not a verified identity: the sign-in is a local stand-in."));
  } else if (may(space, "owner_link")) {
    link.push(h("p", { class: "muted small" }, "Nobody in this workspace holds the business owner role yet. Add them under Settings first."));
  }
  parts.push(h("div", { class: "card", id: "owner-sign-in" }, link));
  return parts;
}

// Where an evidence record came from: the extract, how much of it was kept and who brought it in.
export function provenanceCard(record) {
  if (!K || !record.provenance) return null;
  const { h } = K;
  const from = record.provenance;
  const brought = from.brought;
  return h("div", { class: "card", id: "provenance" },
    h("h2", {}, "Where it came from"),
    h("p", {}, chip(record.known)),
    h("dl", { class: "kv" },
      h("dt", {}, "Source"), h("dd", {}, K.named(from.source), ` · ${from.kind_says}`),
      h("dt", {}, "The extract reaches"), h("dd", {}, from.extract_at ? K.when(from.extract_at) : "Not known"),
      h("dt", {}, "Rows of it kept here"), h("dd", {}, from.rows === null ? "Not known" : String(from.rows), from.complete === null ? "" : from.complete ? " · the extract said it was whole" : " · the extract said it was partial"),
      h("dt", {}, "Brought in by"), h("dd", {}, brought && (brought.by_says || brought.by) ? `${brought.by_says || brought.by}${brought.recorded_at ? `, stored ${K.timeWords(brought.recorded_at, { seconds: true })}` : brought.at ? `, ${K.when(brought.at)}` : ""}` : "Not kept for this extract"),
      h("dt", {}, "Fingerprint"), h("dd", {}, from.fingerprint ? h("span", { class: "mono" }, from.fingerprint) : "None", h("div", { class: "muted small" }, from.fingerprint_of))));
}

// --- install ---------------------------------------------------------------------------------------

export function install(kit) {
  K = kit;
  const { h } = kit;

  // Slots other packages call.
  kit.provide("verdict", async (assetId) => verdictLine(await kit.get(`/v1/assets/${assetId}/verdict`), `verdict-${String(assetId).slice(4, 12)}`));
  kit.provide("basis", (known) => chip(known || { basis: "unknown" }));
  kit.provide("evidenceList", (ids, label) => evidenceNames(ids, label));
  kit.provide("whatStops", async (assetId) => {
    const view = await kit.get(`/v1/assets/${assetId}/purpose`);
    return h("p", { class: "stops-sentence" }, view.sentence, view.known ? [" ", chip(view.known)] : null);
  });
  kit.provide("approval", async (assetId) => {
    const view = await kit.get(`/v1/assets/${assetId}/approval`).catch(() => null);
    return view ? { state: view.state, approver: view.approver, at: view.at, version: view.version, kept_in: view.kept_in } : null;
  });

  // Screens.
  kit.routes.push([/^\/mine$/, viewMine, "today", "mine"]);
  kit.routes.push([/^\/offboardings$/, viewOffboardings, "inventory", "offboardings"]);
  kit.routes.push([/^\/offboarding\/(off_[0-9a-f]{20})$/, viewOffboarding, "inventory", "offboarding"]);
  kit.shortcuts.owner = [...(kit.shortcuts.owner || []), ["My systems", "/mine", "today"]];
  kit.shortcuts.technician = [...(kit.shortcuts.technician || []), ["Offboarding records", "/offboardings", "inventory"]];

  // Today: what is asked of the person signed in, before anything else on the page.
  kit.extend("today.top", async ({ role }) => {
    const page = await kit.get("/v1/me/systems").catch(() => null);
    if (!page || (!page.person && role !== "owner")) return null;
    if (!page.person) {
      return h("div", { class: "verdict medium", id: "owner-today" }, h("strong", {}, "Nothing is addressed to this sign-in yet"), page.note);
    }
    const work = page.systems.reduce((sum, s) => sum + s.work.length, 0);
    return h("div", { class: "card owner-today", id: "owner-today" },
      h("h2", {}, `For you, ${page.person.display_name}`),
      h("p", {}, page.asks.length ? `${kit.count(page.asks.length, "question is", "questions are")} waiting for your own answer. ` : "Nothing is waiting for your answer. ",
        `${kit.count(page.systems.length, "system names", "systems name")} you`, work ? `, and ${kit.count(work, "exit-plan item is", "exit-plan items are")} given to you.` : "."),
      page.asks.length ? h("ul", { class: "unknowns" }, page.asks.slice(0, 3).map((a) => h("li", {}, a.text))) : null,
      h("p", {}, h("a", { class: "next", id: "open-mine", href: kit.link("/mine") }, page.asks.length ? "Answer" : "Open my systems")));
  });

  // The same six stages on every case, and where an earlier case of the system stands.
  const caseRail = (kind) => async ({ id }) => {
    const found = await kit.get(`/v1/${kind}/${id}`).catch(() => null);
    const verdict = found && found.asset && found.asset.id ? await kit.get(`/v1/assets/${found.asset.id}/verdict`).catch(() => null) : null;
    if (!verdict) return null;
    return rail(verdict, { id: "case-rail", heading: [h("p", { class: "muted small" }, "Where ", h("a", { href: kit.link(`/asset/${found.asset.id}`) }, systemName(verdict.asset)), " stands, across every record about it:"), verdictLine(verdict, "case-verdict")] });
  };
  kit.extend("quarantine.top", caseRail("quarantines"));
  kit.extend("retirement.top", caseRail("retirements"));
  kit.extend("destruction.top", caseRail("destructions"));

  // Inventory: a miniature of the rail beside each system's name.
  kit.extend("inventory.end", async ({ args, node }) => {
    if (args[0] && args[0] !== "assets") return null;
    const page = await kit.get("/v1/verdicts").catch(() => null);
    if (!page) return null;
    const byId = new Map(page.verdicts.map((v) => [v.asset.id, v]));
    let drawn = 0;
    for (const anchor of node.querySelectorAll('td a[href*="/asset/agt_"]')) {
      const found = /\/asset\/(agt_[0-9a-f]{20})/.exec(anchor.getAttribute("href"));
      const verdict = found ? byId.get(found[1]) : null;
      if (!verdict || anchor.parentElement.querySelector(".mini-rail")) continue;
      anchor.after(h("div", { class: "row-verdict" }, miniRail(verdict.rail, verdict.line), h("span", { class: "muted small" }, ` ${verdict.disagrees ? "Evidence disagrees · " : ""}${verdict.stage_says}`)));
      drawn += 1;
    }
    return drawn ? h("p", { class: "muted small", id: "rail-key" }, `The six marks under a name are its stages, in order: ${STAGES.join(", ")}. A filled mark is recorded, a half mark is under way, a ring is open, a diamond is disputed.`) : null;
  });

  // Today's queue: the questions put to this person, and the exit-plan items given to them.
  kit.contribute("queue", async () => {
    const page = await kit.get("/v1/me/systems").catch(() => null);
    if (!page || !page.person) return [];
    const asks = page.asks.map((a) => ({ kind: "ownership", title: a.text, detail: `Asked by ${a.asked_by}. Your answer is recorded as your own.`, who: null, mine: true, due: null,
      legal: false, held: false, consequence: "medium", since: a.asked_at, href: kit.link("/mine"), action: "Answer" }));
    const work = page.systems.flatMap((s) => s.work.map((w) => ({ kind: "exit_plan_item", title: w.text, detail: `Given to you on ${systemName(s.asset)}.`, who: null, mine: true, due: w.due,
      legal: false, held: false, consequence: w.overdue ? "high" : "medium", since: w.assigned ? w.assigned.at : null, href: toConsole(s.console), action: "Open the exit plan" })));
    return [...asks, ...work];
  });

  // The one-page brief, for a business owner: what is asked of them.
  kit.contribute("brief", async () => {
    const page = await kit.get("/v1/me/systems").catch(() => null);
    if (!page || !page.person) return [];
    return [{ part: "tile", text: "Systems that name you", figure: page.systems.length, of: null, who: page.person.display_name, due: null },
      ...page.asks.map((a) => ({ part: "decision", text: a.text, figure: null, of: null, who: page.person.display_name, due: null }))];
  });

  kit.contribute("glossary", () => [
    { term: "Verdict", means: "The one line that says where a system stands: its stage, how firmly that is known, and what remains. It is made in one place on the server, so every screen shows the same line." },
    { term: "How firmly known", means: "One scale used for every statement: read from the system itself, from an uploaded file, entered by a person and not verified, asked and not confirmed, not confirmed, or not known." },
    { term: "Evidence disagrees", means: "Two records say different things about the same system. Both are named with their dates, and the more cautious one governs until a fresh source settles it." },
    { term: "Nothing known", means: "No connected source lists anything. That is not the same as switched off, and it is never worded as confirmed." },
    { term: "Superseded", means: "An earlier case about the same system that a later case replaced. It is kept and is no longer the one a verdict reads." },
    { term: "Approval record", means: "Who approved a system, on what date, which version, and where the approval itself is kept. A person enters it; DeputyGuard does not check the place it names." },
    { term: "What stops", means: "A sentence a person enters about a system: the work that stops if it is switched off, how much, what people do meanwhile and how it is turned back on." },
    { term: "Exit-plan item", means: "One unanswered part of a system's exit plan, or one step to turn it off, given to a named person with a date." },
    { term: "Offboarding record", means: "One record for a person who is leaving: the systems they answer for, who takes each over, and a list of tasks that are assigned, dated and ticked. It sends nothing and changes no other system." },
    { term: "My systems", means: "The page a business owner sees: the systems that name them and the questions waiting for their own answer." },
  ]);
}
