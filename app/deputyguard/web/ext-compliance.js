// DeputyGuard console: gap package "compliance".
//
// Reviews, samples, evidence gaps and what is handed to an examiner.
//
// A package reads with kit.get and writes with kit.send, which opens only for a path listed in WRITES below.
// It reaches no network itself, keeps nothing in the browser and renders every string it is given as text.
// A document is built in the page and printed with the browser. A file is made in the page from what is on
// screen. Nothing here sends, files or submits anything to anyone.

// The paths this package's own records are written through. Each is a record of this workspace and nothing else.
export const WRITES = [
  /^\/v1\/exams\/exm_[0-9a-f]{20}\/sample-previews$/, /^\/v1\/exams\/exm_[0-9a-f]{20}\/working-samples$/,
  /^\/v1\/exams\/exm_[0-9a-f]{20}\/relied-sample$/, /^\/v1\/exams\/exm_[0-9a-f]{20}\/scope$/,
  /^\/v1\/exceptions\/exc_[0-9a-f]{20}\/criteria$/, /^\/v1\/exceptions\/exc_[0-9a-f]{20}\/retests$/,
  /^\/v1\/decisions\/dcn_[0-9a-f]{20}\/lookups$/, /^\/v1\/assurance-evidence$/, /^\/v1\/assurance-evidence\/requests$/,
  /^\/v1\/providers$/, /^\/v1\/releases$/, /^\/v1\/audit-rooms$/, /^\/v1\/audit-rooms\/arm_[0-9a-f]{20}\/closure$/,
];

let kit = null;
const h = (...a) => kit.h(...a);
const link = (...a) => kit.link(...a);

// --- small parts ------------------------------------------------------------------------------------------

const text = (id, attrs) => h("input", { type: "text", id, autocomplete: "off", ...(attrs || {}) });
const date = (id) => h("input", { type: "date", id });
const choice = (id, pairs) => h("select", { id }, pairs.map(([value, label]) => h("option", { value }, label)));
const pieces = (value) => value.split(/[,\n]/).map((part) => part.trim()).filter(Boolean);
const goTo = (path) => { const target = link(path); if (location.hash === target) kit.render(); else location.hash = target; };
const pair = (map, code) => map[code] || [kit.cap(kit.words(code)), ""];
const roster = (owners) => owners.owners.filter((p) => p.roster_status === "active" || p.roster_status === "on_leave").map((p) => ({ id: p.id, name: p.display_name }));
const can = (space, permission) => Boolean(space && space.principal.permissions.includes(permission));
const quiet = (promise, otherwise = null) => promise.catch((error) => { if (error.status !== 403 && error.status !== 404) throw error; return otherwise; });
const crumbs = (...extra) => [h("a", { href: link("/reports/reviews") }, "Reports"), ...extra.flatMap((part) => [" / ", part])];

// "Marked Mon 28 Dec 2026, 09:00 UTC by Priya Nair, Compliance officer", from a { by, by_says, at, recorded_at }.
// The time the thing happened comes first. The time this computer stored it follows when the two differ.
function byLine(entry, verb = "Recorded") {
  if (!entry) return null;
  const apart = entry.recorded_at && Math.abs(Date.parse(entry.recorded_at) - Date.parse(entry.at)) > 60000;
  return h("span", { class: "recorded-line" }, `${verb} ${kit.when(entry.at)} by ${entry.by_says || entry.by}.`,
    apart ? ` Stored on this computer ${kit.timeWords(entry.recorded_at, { seconds: true })}.` : "");
}

// A table handed over as a file. A cell a spreadsheet could read as a formula is written as text.
const cell = (value) => {
  let out = value === null || value === undefined ? "" : String(value);
  if (typeof value === "string" && /^[=+\-@\t\r]/.test(out)) out = `'${out}`;
  return /[",\n\r]/.test(out) ? `"${out.replace(/"/g, '""')}"` : out;
};
const sheet = (columns, rows) => `${[columns, ...rows].map((row) => row.map(cell).join(",")).join("\r\n")}\r\n`;

// A button that makes a file in the page from what is on screen, and says how much it holds and as of when.
function fileButton(id, label, build, type, name, asOf) {
  const status = h("span", { class: "muted small", role: "status" });
  const button = h("button", { type: "button", id, class: "quiet-button", click: () => {
    const made = build();
    kit.download(made.text, type, name);
    status.textContent = `Downloaded ${made.says}${asOf ? `, as of ${kit.when(asOf)}` : ""}. A convenience copy: the record stays here.`;
  } }, label);
  return [button, status];
}
const csvButton = (id, columns, rows, name, asOf) => fileButton(id, "Download as a spreadsheet (CSV)",
  () => ({ text: sheet(columns, rows()), says: kit.count(rows().length, "row") }), "text/csv", name, asOf);

// Who is reading, as a record would name them.
async function reader() {
  const people = await kit.people().catch(() => null);
  return people ? people.says(kit.principal()) : "this sign-in";
}

// What a printed page says about itself: what it shows, as of when, who printed it and a fingerprint.
async function stamp(what, asOf, fingerprint) {
  return h("p", { class: "stamp small", id: "stamp" }, `${what}${asOf ? `, as of ${kit.when(asOf)}` : ""}. Read by ${await reader()}.`,
    fingerprint ? [" Fingerprint of what DeputyGuard holds: ", h("span", { class: "mono" }, fingerprint), "."] : null,
    " A print or a file is a convenience copy, not a records archive.");
}

// The print and file controls of one screen. They are left out of the print itself.
const tools = (...controls) => h("div", { class: "row doc-tools no-print", id: "doc-tools" }, kit.printButton("print-page"), controls);

// Jump links to the parts of a long page. Each is a link to this same screen that moves to its part.
function jumps(parts) {
  const here = location.hash;
  const to = (id) => (event) => {
    event.preventDefault();
    const target = document.getElementById(id);
    if (!target) return;
    if (target.tagName === "DETAILS") target.open = true;
    target.scrollIntoView({ block: "start" });
    const title = target.querySelector("h3, summary");
    if (title) { title.setAttribute("tabindex", "-1"); title.focus({ preventScroll: true }); }
  };
  return h("nav", { class: "jumps no-print", id: "jumps", "aria-label": "On this page" }, h("span", { class: "muted small" }, "On this page:"),
    parts.filter(Boolean).map(([id, label]) => h("a", { href: here, "data-part": id, click: to(id) }, label)));
}

// The tabs of Reports. A tab is shown only for what this sign-in can open, so none of them leads to a refusal.
function reportTabs(current, space) {
  const ops = new Set(space ? space.operations : []);
  const all = [["brief", "Brief", "/brief", true], ["downloads", "Downloads", "/reports/downloads", true],
    ["reviews", "Reviews", "/reports/reviews", can(space, "compliance.read")], ["deadlines", "Deadlines", "/deadlines", ops.has("deadlines_list")],
    ["obligations", "Rule sets", "/obligations", ops.has("obligations_list")], ["previews", "Previews", "/previews", ops.has("reports_list")]];
  return h("nav", { class: "tabs no-print", id: "report-tabs", "aria-label": "Reports" },
    all.filter((tab) => tab[3]).map(([key, label, path]) => h("a", { href: link(path), "aria-current": key === current ? "page" : null }, label)));
}

// That a named person reviewed something and gave it to someone. DeputyGuard sends nothing.
async function handedOver(kind, subjectId) {
  const page = await quiet(kit.get("/v1/releases"));
  if (!page) return null;
  const rows = page.releases.filter((r) => r.subject_id === subjectId);
  const to = text("release-recipient", { maxlength: "120" });
  const how = choice("release-format", Object.entries(page.formats));
  const note = text("release-note", { maxlength: "300" });
  return h("div", { class: "card", id: "handed-over" },
    h("h3", {}, "Handed over"),
    h("p", { class: "muted small" }, "A record that a named person reviewed this and gave it to someone, as a print or a file. DeputyGuard sends nothing and files nothing."),
    rows.length ? h("ul", { class: "unknowns", id: "release-list" }, rows.map((r) => h("li", {},
      `${r.number}: handed to ${r.recipient}, ${r.format_says.toLowerCase()}. `, byLine(r),
      r.same_person ? " The person who handed it over also prepared it." : null, r.note ? ` Note: ${r.note}` : null,
      h("div", { class: "muted small mono" }, r.fingerprint))))
      : h("p", { class: "muted", id: "release-none" }, "No hand-over is recorded for this."),
    page.can.record ? h("details", { class: "evidence no-print", id: "release-form" },
      h("summary", {}, "Record a hand-over"),
      kit.field("release-recipient", "Handed to", to), kit.field("release-format", "In what form", how), kit.field("release-note", "Note", note),
      h("div", { class: "row" }, kit.recorder("release-record", "Record the hand-over", false,
        () => ({ kind, subject_id: subjectId, recipient: to.value, format: how.value, ...(note.value ? { note: note.value } : {}) }), "/v1/releases"))) : null,
    h("p", { class: "no-print" }, h("a", { href: link("/releases") }, "Everything handed over from this workspace")));
}

// --- Reports: tabs, downloads and the reviews list ---------------------------------------------------------------

// The weekly digest. Where the plan leaves it out, that is one quiet line with nothing to press.
async function digestCard() {
  let digest;
  try {
    digest = await kit.get("/v1/digest/preview");
  } catch (error) {
    if (error.code !== "plan_required") throw error;
    return h("p", { class: "muted small", id: "digest" }, `Weekly digest preview: ${error.message} No plan hides a warning, a source gap, an export or anything already recorded.`);
  }
  const [button, status] = fileButton("digest-file", "Download digest (text)", () => ({ text: digest.text, says: "the preview" }), "text/plain", "weekly-digest-preview.txt", digest.period.to);
  button.classList.remove("quiet-button");
  return h("div", { class: "card", id: "digest" },
    h("h3", {}, "Weekly digest (preview)"),
    h("p", { class: "muted" }, `${kit.day(digest.period.from)} to ${kit.day(digest.period.to)}. ${digest.note}`),
    h("dl", { class: "facts" }, ["new", "unresolved", "resolved", "unknown"].map((k) => h("div", {}, h("dt", {}, kit.cap(k)), h("dd", { class: "num" }, digest.counts[k])))),
    h("pre", { class: "sample" }, digest.text), button, status);
}

async function reviewsCard(x, space) {
  const counsel = can(space, "matters.read");
  const matters = counsel ? h("p", {}, h("a", { class: "next quiet", id: "matters-link", href: link("/matters") }, "Legal matters and holds")) : null;
  let page;
  let cases = null;
  try {
    page = await kit.get("/v1/exams");
    cases = await kit.get("/v1/exceptions");
  } catch (error) {
    if (error.code === "plan_required") return [x.planGate("Compliance workspace", error, "compliance"), matters];
    if (error.status !== 403) throw error;
    return h("div", { class: "card", id: "compliance" },
      h("h3", {}, "Compliance workspace"),
      h("p", { class: "muted" }, "Review populations, sampled decisions and decision traces are read by a compliance officer, counsel or an auditor. This sign-in is none of those. What restricts disposal of an asset is on its passport, and what each source covers is under Settings; both are open to everyone who reads the inventory."));
  }
  const rooms = await quiet(kit.get("/v1/audit-rooms"));
  const ref = text("exam-ref", { maxlength: "24" });
  const title = text("exam-title", { maxlength: "160" });
  const from = date("exam-from");
  const to = date("exam-to");
  return [rooms && rooms.mine ? h("div", { class: "verdict plain", id: "audit-room-note" }, h("strong", {}, "Audit room"), ` ${rooms.mine.says}`) : null,
    h("div", { class: "card", id: "compliance" },
      h("h3", {}, "Compliance workspace"),
      h("p", { class: "muted" }, "The same evidence, read for a review: what the connected sources list, which sampled decisions have their support on record, and the chain behind one decision. Counts only. No rate, score or conclusion is given."),
      kit.table([
        { label: "Examination", cell: (e) => [h("a", { href: link(`/exam/${e.id}`) }, `${e.ref} · ${e.title}`)] },
        { label: "Period", cell: (e) => `${kit.day(e.period_start)} to ${kit.day(e.period_end)}` },
        { label: "Sampled decisions", num: true, cell: (e) => e.sampled },
        { label: "How the sample was chosen", cell: (e) => kit.cap(e.method) },
        { label: "Sample relied on", cell: (e) => (e.sample_id ? [h("a", { class: "mono", href: link(`/sample/${e.sample_id}`) }, e.snapshot),
          h("div", { class: "muted small" }, `${kit.count(e.revisions, "sample")} kept · ${e.relied_how === "marked" ? "marked by a person" : "the first one frozen"}`)] : "Not frozen") },
      ], page.exams, "No examination is recorded in this workspace."),
      cases.cases.length ? [h("h4", {}, "Exception cases"), kit.table([
        { label: "Case", cell: (c) => h("a", { href: link(`/exception/${c.id}`) }, `${c.number} · ${c.decision.ref}`) },
        { label: "What is missing", cell: (c) => kit.cap(c.gap_says) },
        { label: "Assigned to", cell: (c) => c.owner.name || "Nobody on the roster" },
        { label: "Due", cell: (c) => [c.due, c.overdue ? [" ", kit.tag("Overdue", "high")] : null] },
        { label: "State", cell: (c) => [kit.tag(...pair(x.EXC_STATE, c.state)), c.reopened ? [" ", kit.tag("Reopened by a retest", "high")] : null] },
      ], cases.cases), h("p", { class: "muted small" }, cases.says)] : null,
      page.can.open ? h("details", { class: "evidence", id: "open-exam" },
        h("summary", {}, "Open an examination"),
        kit.field("exam-ref", "Reference, such as EX-21", ref), kit.field("exam-title", "What is being reviewed", title),
        kit.field("exam-from", "Period from", from), kit.field("exam-to", "Period to", to),
        h("div", { class: "row" }, kit.recorder("exam-open", "Open examination", true,
          () => ({ ref: ref.value, title: title.value, period_start: from.value, period_end: to.value }), "/v1/exams",
          (made) => goTo(`/exam/${made.id}`)))) : null,
      matters),
    h("div", { class: "card", id: "review-records" },
      h("h3", {}, "The records behind a review"),
      h("ul", { class: "plain-list" },
        h("li", {}, h("a", { id: "assurance-link", href: link("/assurance") }, "Evidence of testing and oversight"), ": where each piece is kept, and who owes what is not on record."),
        h("li", {}, h("a", { id: "providers-link", href: link("/providers") }, "Service providers"), ": what each provides, its contract, notice terms and due diligence."),
        h("li", {}, h("a", { id: "releases-link", href: link("/releases") }, "Documents handed over"), ": who gave what to whom, and when."),
        h("li", {}, h("a", { id: "rooms-link", href: link("/audit-rooms") }, "Audit rooms"), ": an auditor's reading of one review, until a date."),
        h("li", {}, h("a", { id: "sampling-link", href: link("/sampling") }, "How a random sample is drawn"), ": the published method, to draw one again outside DeputyGuard.")))];
}

export async function viewReports(x, tab) {
  const space = await kit.workspace().catch(() => null);
  const reads = can(space, "compliance.read");
  const chosen = tab || (reads ? "reviews" : "downloads");
  if (chosen === "reviews") {
    return h("div", {},
      kit.head("Reports", "Reviews of sampled decisions and the records behind them."),
      reportTabs("reviews", space),
      await reviewsCard(x, space),
      await x.regulatoryCard());
  }
  return h("div", {},
    kit.head("Reports", "What you can hand to a manager or an insurer."),
    reportTabs("downloads", space),
    x.inventoryCard(),
    await digestCard(),
    reads ? null : h("p", { class: "muted small", id: "compliance" }, "Reviews, sampled decisions and decision traces are read by a compliance officer, counsel or an auditor. This sign-in is none of those. What restricts disposal of a system is on its record, and what each source covers is under Settings; both are open to everyone who reads the inventory."),
    h("h2", {}, "Planned, not in this build"),
    x.planned([
      ["Sending the digest", "the digest is a preview on this page. Nothing is emailed or posted."],
      ["A brief drawn every quarter", "the one-page brief under Brief is the document to hand to management. It is drawn when someone opens it. Nothing draws it on a schedule and nothing is sent."],
      ["Open obligations and change history", "Today and What changed are on screen only."],
      ["Departure record", "the departure preview records nothing, so there is nothing to export."],
      ["Retirement Evidence Record as a file", "what is on record is shown on each retirement case, under Requests. No file of it is produced here."],
      ["A disposal certificate as a file", "whether one could be issued, and why not, is shown on each disposal case. Nothing here deletes anything or certifies that anything is gone."],
    ]));
}

// --- a review: result, samples, where its decisions come from, systems and documents ------------------------------

const METHOD = { random: "At random", judgment: "By judgment" };
const resultWords = (r) => `${r.supported} of ${r.sampled} supported${r.not_found ? `, ${r.not_found} not in the source` : ""}`;

// Choose, then see what would be drawn, then confirm. Only the chosen method's fields are shown.
function freezeCard(id, may) {
  const method = choice("sample-method", [["random", "At random, from a sample label"], ["judgment", "By judgment, with a reason"]]);
  const keep = choice("sample-keep", [["shared", "For the review: kept beside the others, for everyone who reads it"],
    ...(may.working ? [["working", "A working sample: private to me, changing nothing anyone else sees"]] : [])]);
  const size = h("input", { type: "number", id: "sample-size", min: "1", max: "200" });
  const seed = text("sample-seed", { maxlength: "64" });
  const chosen = h("textarea", { id: "sample-selected", rows: "3" });
  const why = text("sample-rationale", { maxlength: "300" });
  const random = h("div", { id: "random-fields" }, kit.field("sample-size", "How many", size),
    kit.field("sample-seed", "Sample label: any text. The same label over the same population gives the same sample.", seed));
  const judgment = h("div", { id: "judgment-fields", hidden: true }, kit.field("sample-selected", "Decision references, separated by commas", chosen),
    kit.field("sample-rationale", "Why these", why));
  const box = h("div", { class: "preview-box", id: "sample-preview-box", hidden: true });
  const status = h("span", { class: "muted small", role: "status" });
  const fields = () => { random.hidden = method.value !== "random"; judgment.hidden = method.value === "random"; };
  const clear = () => { box.hidden = true; kit.fill(box); status.textContent = ""; };
  method.addEventListener("change", () => { fields(); clear(); });
  for (const control of [keep, size, seed, chosen, why]) control.addEventListener("input", clear);
  const ask = h("button", { type: "button", id: "sample-preview" }, "Preview the sample");
  ask.addEventListener("click", async () => {
    fields();
    const wanted = method.value === "random" ? { method: "random", size: Number(size.value), seed: seed.value }
      : { method: "judgment", selected: pieces(chosen.value), rationale: why.value };
    const working = keep.value === "working";
    status.textContent = "Working out what would be drawn. Nothing is stored.";
    try {
      const seen = await kit.send(`/v1/exams/${id}/sample-previews`, { ...wanted, keep: keep.value });
      status.textContent = "";
      kit.fill(box,
        h("h4", { id: "preview-name" }, `This would be ${seen.would_be}`),
        h("p", {}, seen.says),
        h("p", { class: "mono small", id: "preview-selected" }, seen.would_select.join(", ") || "Nothing would be selected."),
        h("p", { class: "muted small" }, `${kit.count(seen.would_select.length, "decision")} of the ${seen.population.count} in the population. Nothing is stored until you confirm. Changing any field above clears this preview.`),
        h("div", { class: "row" }, kit.recorder("sample-freeze", working ? "Freeze this working sample" : "Freeze this sample", true, () => wanted,
          working ? `/v1/exams/${id}/working-samples` : `/v1/exams/${id}/samples`, (made) => (working ? goTo(`/sample/${made.id}`) : kit.render()))));
      box.hidden = false;
    } catch (error) {
      clear();
      status.textContent = `Not previewed: ${error.message}`;
    }
  });
  return h("details", { class: "evidence no-print", id: "freeze" },
    h("summary", {}, "Freeze a sample"),
    h("p", { class: "muted small" }, "Freezing keeps the population, the method and the evidence versions as they are now. A new sample replaces nothing: every sample is kept, and the review's result changes only when a compliance officer marks another sample as the one relied on."),
    kit.field("sample-method", "How it is chosen", method), kit.field("sample-keep", "What it is frozen as", keep),
    random, judgment,
    h("div", { class: "row" }, ask, status),
    box);
}

function samplesCard(id, revs) {
  const relied = revs.relied;
  const others = revs.revisions.filter((r) => !(relied && relied.how === "marked" && r.id === relied.sample_id));
  const which = choice("rely-sample", others.map((r) => [r.id, `${r.snapshot} · ${METHOD[r.method] || r.method} · ${resultWords(r.result)}`]));
  const why = text("rely-reason", { maxlength: "300" });
  return h("div", { class: "card", id: "samples" },
    h("h3", {}, `Every sample frozen for this review (${revs.revisions.length})`),
    h("p", { class: "muted" }, revs.says),
    relied ? h("div", { class: "verdict plain", id: "relied" },
      h("strong", {}, `The review reports ${relied.snapshot}`),
      relied.how === "marked" ? [` Marked as the one relied on by ${relied.by_says}: ${relied.reason} `, byLine(relied, "Marked")]
        : " It is the first sample frozen, and nobody has marked another.") : null,
    kit.table([
      { label: "Sample", cell: (r) => [h("a", { class: "mono nowrap", href: link(`/sample/${r.id}`) }, r.snapshot), r.relied ? [" ", kit.tag("Relied on", "ok")] : null] },
      { label: "Drawn by", cell: (r) => r.frozen_by_says },
      { label: "Frozen", cell: (r) => kit.when(r.frozen_at) },
      { label: "How", cell: (r) => [METHOD[r.method] || r.method, h("div", { class: "muted small" }, r.method === "random" ? `Sample label: ${r.seed}` : r.rationale)] },
      { label: "Result", cell: (r) => [`${r.result.supported} of ${r.result.sampled} supported`, h("div", { class: "muted small" }, `${r.size} drawn from ${r.population}`)] },
    ], revs.revisions, "No sample is frozen for this review yet."),
    revs.marks.length > 1 ? h("details", { class: "evidence", id: "marks" },
      h("summary", {}, `Every mark, in order (${revs.marks.length})`),
      h("ul", { class: "unknowns" }, revs.marks.map((m) => h("li", {}, `${m.snapshot}: ${m.reason} `, byLine(m, "Marked"))))) : null,
    revs.working.length ? [h("h4", {}, "Your working samples"),
      h("p", { class: "muted small" }, "Only you can open these. They take no revision number and no figure anyone else reads comes from them."),
      h("ul", { class: "unknowns", id: "working-list" }, revs.working.map((r) => h("li", {}, h("a", { class: "mono", href: link(`/sample/${r.id}`) }, r.snapshot),
        ` · ${METHOD[r.method] || r.method} · ${resultWords(r.result)} · frozen ${kit.when(r.frozen_at)}`)))] : null,
    revs.can.rely && others.length ? h("details", { class: "evidence no-print", id: "rely-form" },
      h("summary", {}, "Mark the sample this review relies on"),
      h("p", { class: "muted small" }, "The review's headline, this page and its row on Reports follow this mark and nothing else. Nobody marks a sample they drew themselves. Every earlier mark is kept."),
      kit.field("rely-sample", "Which sample", which), kit.field("rely-reason", "Why this one", why),
      kit.risky("rely-ask", "Mark as relied on", "Every figure this review reports will come from the sample you chose, for everyone who reads it. The other samples stay as they are.",
        kit.recorder("rely-confirm", "Yes, rely on this sample", false, () => ({ sample_id: which.value, reason: why.value }), `/v1/exams/${id}/relied-sample`))) : null,
    revs.can.freeze ? freezeCard(id, revs.can) : null);
}

// Where a review's decisions come from, drawn and then said in words and figures.
function populationCard(id, p) {
  const stated = p.stated;
  const covers = text("scope-covers", { maxlength: "200", value: stated ? stated.covers : "" });
  const outside = h("textarea", { id: "scope-outside", rows: "3" }, stated ? stated.outside.map((o) => `${o.what}: ${o.why}`).join("\n") : "");
  const total = h("input", { type: "number", id: "scope-total", min: "0", value: stated && stated.control_total !== null ? String(stated.control_total) : null });
  const source = text("scope-source", { maxlength: "120", value: stated ? stated.control_source || "" : "" });
  const tone = { matches: "ok", differs: "high" }[p.reconciliation.state] || "medium";
  return h("div", { class: "card", id: "decision-population" },
    h("h3", {}, "Where this review's decisions come from"),
    h("p", { class: "muted" }, p.says),
    h("div", { class: "diagram", id: "population-picture" }, h("div", { class: "graph-scroll" }, kit.viz.flow({ wide: true,
      label: "From the decision source to the sample relied on. The lists below give the same facts.",
      columns: [
        { title: "Decision source", nodes: p.sources.map((s, i) => ({ id: `s${i}`, label: s.label, kind: "record", tone: s.status === "fresh" ? "ok" : "warn",
          sub: `${s.owner || "owner not recorded"} · complete to ${kit.day(s.last_complete_at) || "not known"}` })) },
        { title: "In the review's period", nodes: [{ id: "in", label: kit.count(p.in_period, "decision"), sub: `${p.period[0]} to ${p.period[1]}`, kind: "check" },
          ...(p.outside_period ? [{ id: "late", label: `${p.outside_period} outside the period`, sub: "listed by the source, not in this review", kind: "unknown", tone: "plain" }] : [])] },
        { title: "The sample relied on", nodes: [{ id: "yes", label: `${p.sampled} sampled`, sub: p.snapshot || "no sample yet", kind: "record", tone: p.sampled ? "ok" : "plain" },
          { id: "no", label: `${p.not_sampled} not sampled`, sub: "nothing is said about these", kind: "unknown", tone: "plain" }] }],
      edges: [...p.sources.map((s, i) => ({ from: `s${i}`, to: "in" })), ...(p.outside_period ? p.sources.map((s, i) => ({ from: `s${i}`, to: "late", inferred: true })) : []),
        { from: "in", to: "yes" }, { from: "in", to: "no", inferred: true }] }))),
    h("p", { id: "population-rule" }, h("strong", {}, "The rule: "), p.rule),
    h("dl", { class: "facts" },
      Object.entries(p.by_activity).map(([k, n]) => h("div", {}, h("dt", {}, kit.cap(kit.words(k))), h("dd", { class: "num" }, n))),
      Object.entries(p.by_outcome).map(([k, n]) => h("div", {}, h("dt", {}, kit.cap(kit.words(k))), h("dd", { class: "num" }, n)))),
    h("h4", {}, "What cannot be in it"),
    h("ul", { class: "unknowns", id: "population-outside" }, p.outside.map((line) => h("li", {}, line))),
    h("details", { class: "evidence" }, h("summary", {}, `Decisions by issuing system (${p.by_system.length})`),
      kit.table([{ label: "System", cell: (s) => [s.name, s.key ? h("div", { class: "muted small mono" }, s.key) : null] }, { label: "Decisions in the period", num: true, cell: (s) => s.decisions }], p.by_system, "No decision is tied to a system."),
      p.silent_systems.length ? h("p", { class: "muted small" }, `On your systems list with no decision listed in the period: ${kit.list(p.silent_systems.map((s) => s.key || s.name))}.`) : null),
    h("h4", {}, "What a person stated this review covers"),
    stated ? [h("p", { id: "scope-stated" }, stated.covers), stated.outside.length ? h("ul", { class: "unknowns", id: "scope-outside-list" }, stated.outside.map((o) => h("li", {}, h("strong", {}, `Outside: ${o.what}. `), o.why))) : null,
      h("p", { class: "muted small" }, `${stated.basis}. `, byLine(stated))]
      : h("p", { class: "muted", id: "scope-stated" }, "Nobody has stated what this review covers and what is outside it."),
    h("div", { class: `verdict ${tone}`, id: "reconciliation" }, h("strong", {}, { matches: "The counts match", differs: "The counts differ", not_recorded: "Not reconciled" }[p.reconciliation.state] || kit.cap(kit.words(p.reconciliation.state))),
      ` ${p.reconciliation.says}`, p.reconciliation.basis ? ` ${p.reconciliation.basis}.` : null),
    p.can.state_scope ? h("details", { class: "evidence no-print", id: "scope-form" },
      h("summary", {}, "State what this review covers"),
      h("p", { class: "muted small" }, "Your statement, kept with your name. It is entered by a person and not verified, and it changes no count."),
      kit.field("scope-covers", "What it covers, in a sentence", covers),
      kit.field("scope-outside", "What is outside it, one a line, as: what: why", outside),
      kit.field("scope-total", "The business system's own count of decisions in the period", total),
      kit.field("scope-source", "The system that count was read from", source),
      h("div", { class: "row" }, kit.recorder("scope-record", "Record the scope", false, () => ({ covers: covers.value,
        outside: outside.value.split("\n").map((line) => line.trim()).filter(Boolean).map((line) => { const at = line.indexOf(":"); return at < 0 ? { what: line, why: "" } : { what: line.slice(0, at).trim(), why: line.slice(at + 1).trim() }; }),
        ...(total.value !== "" ? { control_total: Number(total.value), control_source: source.value } : {}) }), `/v1/exams/${id}/scope`))) : null);
}

export async function viewExam(x, id) {
  const [pop, gaps, exams, req, owners, revs, dp] = await Promise.all([kit.get(`/v1/exams/${id}/population`), kit.get(`/v1/exams/${id}/gaps`), kit.get("/v1/exams"),
    kit.get(`/v1/exams/${id}/requests`), kit.get("/v1/owners"), kit.get(`/v1/exams/${id}/sample-revisions`), kit.get(`/v1/exams/${id}/decision-population`)]);
  const several = pop.bridge.filter((r) => r.sources.length > 1);
  const row = exams.exams.find((e) => e.id === id) || {};
  const people = roster(owners);
  const relied = row.sample_id ? await quiet(kit.get(`/v1/samples/${row.sample_id}`)) : null;
  const gap = (m) => x.GAP[m] || kit.cap(kit.words(m));
  const who = (d) => (d.assigned ? [d.assigned.name || "Nobody on the roster", h("div", { class: "muted small" }, `Due ${d.assigned.due} · `, h("a", { href: link(`/exception/${d.assigned.case_id}`) }, d.assigned.case), ` · ${pair(x.EXC_STATE, d.assigned.state)[0]}`)]
    : d.missing.length ? [kit.tag("Nobody assigned", "medium"), d.responsible ? h("div", { class: "muted small" }, `${d.responsible} can supply it. ${d.next_step || ""}`) : null] : "");
  const columns = ["Decision", "Outcome", "Decided", "System", "Support", "Missing", "Assigned to", "Due", "Case", "Issued by", "Model revision", "Vendor score revision", "Human review", "Reason", "Notice"];
  const lines = () => gaps.decisions.map((d) => [d.ref, kit.words(d.outcome), kit.day(d.decided_at), d.system || "", d.supported ? "On record" : "Incomplete", d.missing.map(gap).join("; "),
    d.assigned ? d.assigned.name || "" : "", d.assigned ? d.assigned.due : "", d.assigned ? d.assigned.case : "",
    ...["deployment", "model_revision", "vendor_revision", "human_review", "reason", "notice_reference"].map((k) => (d.references || {})[k] || "")]);
  return h("div", { class: "doc" },
    kit.head(`${pop.exam.ref} · ${pop.exam.title}`, "What the connected sources list, and what is on record for the sampled decisions.", crumbs(`${pop.exam.ref}`)),
    jumps([["sample", "Result"], ["samples", "Samples"], ["decision-population", "Where the decisions come from"], ["population", "Systems"], ["requests", "Documents"], ["handed-over", "Handed over"]]),
    tools(gaps.sampled ? csvButton("sample-csv", columns, lines, `${pop.exam.ref}-sampled-decisions.csv`, gaps.as_of) : null),
    h("div", { class: "card", id: "sample" },
      h("h3", { id: "sample-count" }, gaps.sampled ? `${gaps.supported} of ${gaps.sampled} sampled decisions have the support that was asked for` : "No sample yet"),
      gaps.sampled ? [h("div", { class: "graph-scroll plain", id: "funnel" }, kit.viz.bars({ label: `${pop.exam.ref}: from the decisions in the period to the support on record`, rows: [
        { label: "Decisions in the period", value: dp.in_period, of: dp.in_period, note: `${dp.in_period} in the decision source` },
        { label: "Sampled", value: gaps.sampled, of: dp.in_period, note: `${gaps.sampled} of ${dp.in_period} · ${gaps.snapshot}` },
        { label: "Support on record", value: gaps.supported, of: dp.in_period, tone: "ok", note: `${gaps.supported} of ${gaps.sampled} sampled` },
        { label: "Support incomplete", value: gaps.incomplete, of: dp.in_period, tone: gaps.incomplete ? "warn" : "ok", note: `${gaps.incomplete} of ${gaps.sampled} sampled` }] })),
        h("p", { class: "muted small" }, "Bars are measured against the decisions in the period. Counts only: no rate, score or conclusion is given, and nothing is said about a decision that was not sampled.")] : null,
      gaps.gaps.length ? h("ul", { class: "unknowns", id: "gap-list" }, gaps.gaps.map((g) => h("li", {}, `${gap(g.type)} · ${g.count}`))) : null,
      h("p", {}, gaps.statement),
      h("p", { class: "muted small" }, `Scope: ${gaps.scope}. `,
        row.sample_id ? ["The sample relied on is ", h("a", { class: "mono", id: "snapshot", href: link(`/sample/${row.sample_id}`) }, gaps.snapshot)] : `Snapshot ${gaps.snapshot}, not frozen`,
        `, as of ${kit.when(gaps.as_of)}. ${kit.cap(gaps.disposition)}.`),
      kit.table([
        { label: "Decision", cell: (d) => [h("a", { class: "nowrap", href: link(`/decision/${d.id}`) }, d.ref), kit.evidence(d.evidence)] },
        { label: "Outcome", cell: (d) => [kit.cap(kit.words(d.outcome)), h("div", { class: "muted small nowrap" }, kit.day(d.decided_at))] },
        { label: "System", cell: (d) => d.system || "Not tied to a system" },
        { label: "Support", cell: (d) => [d.supported ? kit.tag("On record", "ok") : kit.tag("Incomplete", "medium"), d.missing.length ? h("div", { class: "small" }, d.missing.map(gap).join("; ")) : null] },
        { label: "Who is to supply it", cell: who },
      ], gaps.decisions, gaps.sampled ? "None of the sampled decisions is in the decision source." : "Freeze a sample to see which decisions have their support on record."),
      gaps.not_found.length ? h("p", { class: "muted" }, `Sampled and not in the decision source: ${gaps.not_found.join(", ")}.`) : null,
      exams.can.open ? x.assignCard(id, gaps, people) : null),
    samplesCard(id, revs),
    populationCard(id, dp),
    h("div", { class: "card", id: "population" },
      h("h3", { id: "population-count" }, `${pop.systems} distinct systems`),
      h("dl", { class: "facts" },
        Object.entries(pop.by_lifecycle).map(([k, n]) => h("div", {}, h("dt", {}, x.LIFE[k] || kit.cap(kit.words(k))), h("dd", { class: "num" }, n))),
        h("div", {}, h("dt", {}, "Places they run, counted separately"), h("dd", { class: "num" }, pop.deployments)),
        h("div", {}, h("dt", {}, "Listed by more than one source, counted once"), h("dd", { class: "num" }, pop.duplicates_resolved))),
      h("p", {}, pop.statement),
      pop.registry_gap.length ? h("div", { class: "verdict medium", id: "registry-gap" },
        h("strong", {}, `${kit.count(pop.registry_gap.length, "system")} not on the main systems list today`),
        ` ${kit.list(pop.registry_gap.map((r) => `${r.name} (${r.key})`))}. Each comes from another source and is counted once.`) : null,
      h("details", { class: "evidence", open: true },
        h("summary", {}, `Every system and which source lists it (${pop.bridge.length})`),
        kit.table([
          { label: "System", cell: (r) => [h("a", { href: link(`/asset/${r.id}`) }, r.name || r.key || r.id), r.key ? h("div", { class: "muted small mono" }, r.key) : null] },
          { label: "Lifecycle", cell: (r) => kit.tag(x.LIFE[r.lifecycle] || kit.cap(kit.words(r.lifecycle)), r.lifecycle === "in_use" ? "ok" : "plain") },
          { label: "Listed by", cell: (r) => r.sources.join(", ") || "No systems list" },
          { label: "Places it runs", num: true, cell: (r) => r.deployments },
        ], pop.bridge)),
      several.length ? h("p", { class: "muted small" }, `Counted once though two sources list them: ${kit.list(several.map((r) => r.key || r.name))}.`) : null,
      h("h4", {}, "Sources behind this count"),
      kit.table([
        { label: "Source", cell: (s) => s.label },
        { label: "Status", cell: (s) => kit.tag(x.SOURCE[s.status] || kit.words(s.status), s.status === "fresh" ? "ok" : "medium") },
        { label: "Complete up to", cell: (s) => kit.when(s.last_complete_at) },
      ], pop.scope)),
    x.requestsCard(id, req, people),
    await handedOver("review", id),
    await stamp(`${pop.exam.ref}${relied ? `, sample ${relied.snapshot}` : ", no sample frozen"}`, gaps.as_of, relied ? relied.digest : null));
}

export async function viewSample(x, id) {
  const s = await kit.get(`/v1/samples/${id}`);
  const lines = (items, none) => (items.length ? h("p", { class: "mono small" }, items.join(", ")) : h("p", { class: "muted" }, none));
  const gap = (m) => x.GAP[m] || kit.cap(kit.words(m));
  const mark = s.relied_mark;
  const columns = ["Decision", "Outcome", "Decided", "System", "Support", "Missing"];
  const rows = () => s.decisions.map((d) => [d.ref, kit.words(d.outcome), kit.day(d.decided_at), d.system || "", d.supported ? "On record" : "Incomplete", d.missing.map(gap).join("; ")]);
  return h("div", { class: "doc" },
    kit.head(`${s.private ? "Working sample" : "Frozen sample"} ${s.snapshot}`, s.says, crumbs(h("a", { href: link(`/exam/${s.exam.id}`) }, s.exam.ref), s.snapshot)),
    tools(csvButton("sample-csv", columns, rows, `${s.snapshot.replace(/[^A-Za-z0-9-]+/g, "-")}.csv`, s.frozen_at)),
    s.private ? h("div", { class: "verdict plain", id: "sample-standing" }, h("strong", {}, "A working sample, private to you"),
      " Only you can open it. It takes no revision number, no figure anyone else reads comes from it, and it cannot be marked as relied on or handed over.")
      : s.relied ? h("div", { class: "verdict ok", id: "sample-standing" }, h("strong", {}, "The review relies on this sample"),
        mark && mark.how === "marked" ? [` Marked by ${mark.by_says}: ${mark.reason} `, byLine(mark, "Marked")] : " It is the first sample frozen for this review, and nobody has marked another.")
        : h("div", { class: "verdict plain", id: "sample-standing" }, h("strong", {}, "Kept beside the others"), " The review does not report this sample. Its figures are read here and nowhere else."),
    h("div", { class: "card", id: "sample-facts" },
      h("dl", { class: "facts" },
        h("div", {}, h("dt", {}, "Population"), h("dd", { class: "num" }, s.population.count)),
        h("div", {}, h("dt", {}, "Selected"), h("dd", { class: "num" }, s.selected.length)),
        h("div", {}, h("dt", {}, "Support on record"), h("dd", { class: "num" }, `${s.result.supported} of ${s.result.sampled}`)),
        h("div", {}, h("dt", {}, "Excluded"), h("dd", { class: "num" }, s.exclusions.length)),
        h("div", {}, h("dt", {}, "Arrived since"), h("dd", { class: "num" }, s.delta.added.length))),
      h("p", { id: "sample-method-says" }, s.method === "random" ? `Chosen at random. Sample label: ${s.seed}.` : `Chosen by judgment: ${s.rationale}`, " ",
        byLine({ by: s.frozen_by, by_says: s.frozen_by_says, at: s.frozen_at, recorded_at: s.recorded_at }, "Frozen")),
      h("p", { class: "muted small" }, Object.keys(s.filter).length ? `Filter: ${Object.entries(s.filter).map(([k, v]) => `${k} = ${[].concat(v).join(", ")}`).join("; ")}.` : "No filter.")),
    h("div", { class: "card", id: "selected" }, h("h3", {}, "Selected"),
      kit.table([
        { label: "Decision", cell: (d) => h("a", { class: "nowrap", href: link(`/decision/${d.id}`) }, d.ref) },
        { label: "Outcome", cell: (d) => [kit.cap(kit.words(d.outcome)), h("div", { class: "muted small nowrap" }, kit.day(d.decided_at))] },
        { label: "System", cell: (d) => d.system || "Not tied to a system" },
        { label: "Support", cell: (d) => [d.supported ? kit.tag("On record", "ok") : kit.tag("Incomplete", "medium"), d.missing.length ? h("div", { class: "small" }, d.missing.map(gap).join("; ")) : null] },
      ], s.decisions, "Nothing was selected."),
      s.result.not_found ? h("p", { class: "muted" }, `${s.result.not_found} selected and no longer in the decision source.`) : null,
      h("div", { class: `verdict ${s.redraw.applies ? (s.redraw.matches ? "ok" : "high") : "plain"}`, id: "rerun" },
        h("strong", {}, !s.redraw.applies ? "Hand-picked: nothing to redraw" : s.redraw.matches ? "Drawn again: the same decisions" : "Drawn again: a different result"),
        ` ${s.redraw.says}`),
      s.exclusions.length ? [h("h4", {}, "Excluded, and why"), h("ul", { class: "unknowns" }, s.exclusions.map((e) => h("li", {}, h("span", { class: "mono" }, e.ref), ` · ${e.reason}`)))] : null),
    h("div", { class: "card", id: "redraw" }, h("h3", {}, "How it was drawn, and how to draw it again"),
      h("p", {}, h("strong", {}, `${s.method_name}. `), s.inclusion.rule),
      h("p", { class: "muted small" }, s.inclusion.excluded_rule),
      h("ol", { class: "steps", id: "redraw-steps" }, s.how_to_redraw.map((step) => h("li", {}, step))),
      h("p", { class: "no-print" }, h("a", { id: "method-link", href: link("/sampling") }, "The published method, with a worked example"))),
    h("div", { class: "card" }, h("h3", {}, "Since it was frozen"),
      h("h4", {}, "Arrived later, not in this sample"), lines(s.delta.added, "Nothing has arrived since."),
      h("h4", {}, "No longer in the decision source"), lines(s.delta.removed, "Nothing was removed."),
      h("h4", {}, "Evidence changed"), lines(s.delta.evidence_changed, "No record behind the population changed.")),
    kit.section("The frozen population", kit.count(s.population.count, "decision"), false, lines(s.population.refs, "Empty.")),
    s.private ? null : await handedOver("sample", id),
    await stamp(`${s.private ? "Working sample" : "Frozen sample"} ${s.snapshot}, frozen ${kit.when(s.frozen_at)}`, null, s.digest));
}

const RETEST = { passed: ["Passed", "ok"], failed: ["Failed", "high"] };

export async function viewException(x, id) {
  const e = await kit.get(`/v1/exceptions/${id}`);
  const until = date("accept-until");
  const why = text("accept-note", { maxlength: "300" });
  const checked = text("close-note", { maxlength: "300" });
  const criteria = text("criteria-text", { maxlength: "300", value: e.criteria || "" });
  const retestDue = date("criteria-due");
  if (e.retest_due) retestDue.value = e.retest_due;
  const result = choice("retest-result", [["passed", "Passed: what keeps it closed is true"], ["failed", "Failed: it is not true, reopen the case"]]);
  const found = text("retest-note", { maxlength: "300" });
  const state = e.state === "risk_accepted" ? `Risk accepted until ${e.accepted_until}` : pair(x.EXC_STATE, e.state)[0];
  return h("div", { class: "doc" },
    kit.head(`${e.number} · ${kit.cap(e.gap_says)}`, `Decision ${e.decision.ref}, in ${e.exam.ref}.`, crumbs(h("a", { href: link(`/exam/${e.exam.id}`) }, e.exam.ref), e.number)),
    tools(),
    h("div", { class: `verdict ${e.state === "closed" ? "ok" : "medium"}` }, h("strong", { id: "exception-state" }, state), ` ${e.says}`,
      e.overdue ? [" ", kit.tag("Overdue", "high")] : null),
    e.reopened ? h("div", { class: "verdict high", id: "reopened" }, h("strong", {}, "Reopened by a failed retest"), ` ${e.reopened.note} `, byLine(e.reopened, "Retested")) : null,
    h("div", { class: "card", id: "case-facts" },
      h("dl", { class: "facts" },
        h("div", {}, h("dt", {}, "Assigned to"), h("dd", {}, e.owner.name || "Nobody on the roster")),
        h("div", {}, h("dt", {}, "Due"), h("dd", {}, e.due)),
        h("div", {}, h("dt", {}, "Missing evidence"), h("dd", { id: "evidence-on-record" }, e.evidence_on_record ? "On record now" : "Still missing"))),
      h("p", {}, h("strong", {}, "Meanwhile: "), e.interim_protection),
      h("p", { class: "muted small", id: "case-opened" }, byLine({ by: e.opened_by, by_says: e.opened_by_says, at: e.opened_at, recorded_at: e.recorded_at }, "Opened")),
      e.acceptance_note ? h("p", { class: "muted", id: "case-accepted" }, `Risk accepted by ${e.accepted_by_says || e.accepted_by}: ${e.acceptance_note}`) : null,
      e.closed ? h("p", { class: "muted", id: "case-closed" }, `Closed by ${e.closed.by_says || e.closed.by}, ${kit.when(e.closed.at)}: ${e.closed.note}`) : null,
      h("p", { class: "no-print" }, h("a", { class: "next quiet", href: link(`/decision/${e.decision.id}`) }, "Open the decision's trace"))),
    h("div", { class: "card", id: "stay-closed" },
      h("h3", {}, "What keeps it closed, and the retest"),
      e.criteria ? h("p", { id: "criteria" }, h("strong", {}, "To stay closed: "), e.criteria, e.retest_due ? ` A retest is due by ${e.retest_due}.` : " No retest date is set.")
        : h("p", { class: "muted", id: "criteria" }, "Nobody has said what has to be true for this case to stay closed, and no retest is due."),
      e.retests.length ? h("ul", { class: "unknowns", id: "retests" }, e.retests.map((r) => h("li", {}, kit.tag(...pair(RETEST, r.result)), ` ${r.note} `, byLine(r, "Retested"))))
        : h("p", { class: "muted small", id: "retests" }, "No retest is recorded. A retest is recorded by someone who did not open, decide or close the case."),
      e.can.set_criteria ? h("details", { class: "evidence no-print", id: "criteria-form" },
        h("summary", {}, "Say what keeps it closed"),
        kit.field("criteria-text", "What has to be true for it to stay closed", criteria), kit.field("criteria-due", "Retest due by", retestDue),
        h("div", { class: "row" }, kit.recorder("criteria-save", "Record", false,
          () => ({ expected_revision: e.revision, criteria: criteria.value, ...(retestDue.value ? { retest_due: retestDue.value } : {}) }), `/v1/exceptions/${id}/criteria`))) : null,
      e.can.retest ? h("details", { class: "evidence no-print", id: "retest-form", open: true },
        h("summary", {}, "Record a retest"),
        h("p", { class: "muted small" }, "Yours to record because you did not open, decide or close this case. A failed retest reopens it, and the earlier closure stays in its history."),
        kit.field("retest-result", "Result", result), kit.field("retest-note", "What was tested and what was found", found),
        h("div", { class: "row" }, kit.recorder("retest-record", "Record the retest", false,
          () => ({ expected_revision: e.revision, result: result.value, note: found.value }), `/v1/exceptions/${id}/retests`))) : null),
    e.can.accept_risk ? h("div", { class: "card no-print", id: "accept-risk" },
      h("h3", {}, "Accept the risk until a date"),
      h("p", { class: "muted small" }, "A decision, recorded with its date and its reason. It supplies no evidence: the gap is still counted, and the case reopens when the date passes."),
      kit.field("accept-until", "Until", until), kit.field("accept-note", "Who decided and why", why),
      h("div", { class: "row" }, kit.recorder("exception-accept", "Record the acceptance", false,
        () => ({ expected_revision: e.revision, outcome: "risk_accepted", until: until.value, note: why.value }), `/v1/exceptions/${id}/decision`))) : null,
    e.can.close ? h("div", { class: "card no-print", id: "close-exception" },
      h("h3", {}, "Close the case"),
      h("p", { class: "muted small" }, "The missing evidence is on record now."),
      kit.field("close-note", "What was checked", checked),
      h("div", { class: "row" }, kit.recorder("exception-close", "Close case", false,
        () => ({ expected_revision: e.revision, note: checked.value }), `/v1/exceptions/${id}/closure`))) : null,
    kit.section("History", e.history.length === 1 ? "1 entry" : `${e.history.length} entries`, true,
      h("ul", { class: "timeline", id: "case-history" }, e.history.map((entry) => h("li", {}, h("time", { datetime: entry.at }, kit.when(entry.at)),
        h("div", {}, `${entry.text} · ${entry.by_says || entry.by}`, entry.recorded_at ? h("div", { class: "muted small" }, `Stored ${kit.timeWords(entry.recorded_at, { seconds: true })}`) : null))))),
    await stamp(`Exception case ${e.number}`, e.history.length ? e.history[e.history.length - 1].at : e.opened_at, null));
}

// --- one decision: the trace, the Approval step, what went in, what a person looked up and a plain sheet -----

const LOOKUPS = [["human_review", "Human review"], ["reason", "Reason given"], ["notice_reference", "Notice"], ["model_revision", "Model revision"], ["vendor_revision", "Vendor score revision"]];
const OUTCOMES = [["", "Not a human review"], ["agreed", "Agreed with the system"], ["changed", "Changed the result"], ["overrode", "Overrode the system"]];

export async function viewDecision(x, id) {
  const t = await kit.get(`/v1/decisions/${id}/trace`);
  const space = await kit.workspace().catch(() => null);
  const whole = t.reconstruction === "complete";
  // Who approved the issuing system, from the package that keeps approvals. Nothing offered is drawn as Missing.
  // The record package answers for every system: "on_record" with who, when and which version, or "not_on_record".
  const offered = t.system ? await kit.slot("approval", t.system.id) : null;
  const approval = offered && offered.state === "on_record" ? offered : null;
  const approved = approval ? `${kit.cap(kit.words(approval.state || "recorded"))}${approval.approver ? ` by ${approval.approver}` : ""}${approval.at ? `, ${kit.day(approval.at)}` : ""}` : "Missing";
  const name = (l) => x.CHAIN[l.link] || kit.cap(kit.words(l.link));
  const review = t.reviews[0] || null;
  const writes = can(space, "compliance.manage") && space && !space.workspace.synthetic;
  const which = choice("lookup-link", LOOKUPS);
  const found = text("lookup-found", { maxlength: "300" });
  const kept = text("lookup-kept", { maxlength: "120" });
  const reviewer = text("lookup-reviewer", { maxlength: "80" });
  const outcome = choice("lookup-outcome", OUTCOMES);
  const dated = date("lookup-dated");
  const sheetText = () => `${[`Decision ${t.ref}`, "", ...t.sheet, "", `As of ${kit.when(t.as_of)}.`, `Fingerprint of what DeputyGuard holds: ${t.digest}`,
    "These are references to where each record is kept. Nothing is filled in where the record is silent."].join("\n")}\n`;
  return h("div", { class: "doc" },
    kit.head(`Decision ${t.ref}`, `${kit.cap(kit.words(t.outcome))} on ${kit.day(t.decided_at)}. From ${t.source}.`,
      crumbs(...(review ? [h("a", { id: "back-to-review", href: link(`/exam/${review.id}`) }, review.ref)] : []), `Decision ${t.ref}`)),
    tools(fileButton("sheet-file", "Download as text", () => ({ text: sheetText(), says: "the decision sheet" }), "text/plain", `decision-${t.ref}.txt`, t.as_of)),
    h("div", { class: `verdict ${whole ? "ok" : "high"}` },
      h("strong", { id: "reconstruction" }, whole ? "On record" : "Cannot reconstruct"), ` ${t.statement}`),
    h("div", { class: "diagram", id: "lineage" }, h("div", { class: "graph-scroll" }, kit.viz.flow({ wide: true,
      label: `How decision ${t.ref} traces back to what is on record. The list below gives the same facts.`,
      columns: [
        { title: "What it rests on", nodes: [
          { id: "ap", label: "Approval of the system", sub: approved, kind: approval ? "record" : "unknown", tone: approval ? "ok" : "warn", href: t.system ? link(`/asset/${t.system.id}`) : null },
          ...t.chain.map((l, i) => ({ id: `l${i}`, label: name(l), kind: l.state === "missing" ? "unknown" : l.system ? "asset" : "record",
            sub: l.state === "missing" ? "Missing" : l.state === "not_applicable" ? "Does not apply" : (l.system ? l.system.name || l.system.key : l.reference) || "On record",
            tone: l.state === "missing" ? "warn" : l.state === "on_record" ? "ok" : "plain", href: l.system ? link(`/asset/${l.system.id}`) : null }))] },
        { title: "Decision", nodes: [{ id: "d", label: t.ref, sub: `${kit.cap(kit.words(t.outcome))} · ${kit.day(t.decided_at)}`, kind: "check", tone: whole ? "ok" : "warn" }] },
        { title: "Can it be reconstructed", nodes: [{ id: "r", label: whole ? "On record" : "Cannot reconstruct", sub: whole ? "Every link has a record" : `${kit.count(t.unresolved.length, "link")} missing`, kind: whole ? "record" : "unknown", tone: whole ? "ok" : "warn" }] }],
      edges: [{ from: "ap", to: "d", tone: approval ? null : "warn", inferred: !approval },
        ...t.chain.map((l, i) => ({ from: `l${i}`, to: "d", tone: l.state === "missing" ? "warn" : null, inferred: l.state !== "on_record" })), { from: "d", to: "r", tone: whole ? null : "warn" }] })),
      h("p", { class: "muted small" }, "A dashed line is a link with no record behind it. Nothing is filled in where the record is silent.")),
    h("ol", { class: "chain", id: "chain" },
      h("li", { class: `chain-link ${approval ? "on_record" : "missing"}`, id: "approval-step" },
        h("div", { class: "chain-head" }, h("span", { class: "chain-name" }, "Approval of the system"), approval ? kit.tag(kit.cap(kit.words(approval.state || "recorded")), "ok") : kit.tag("Missing", "high")),
        approval ? [h("div", {}, [approval.approver ? `Approved by ${approval.approver}` : "No approver is named", approval.at ? kit.when(approval.at) : null, approval.version ? `version ${approval.version}` : null].filter(Boolean).join(" · ")),
          h("div", { class: "muted small" }, approval.kept_in ? `Reference only, kept in ${approval.kept_in}.` : "Where the approval is kept is not recorded.")]
          : h("div", { class: "muted small" }, t.system ? "No approval record is on file for the system that issued this decision: who approved it, when, which version, and where the approval is kept. It does not change the count above, which is of the links the decision source names."
            : "The decision is not tied to a system, so there is no approval to look for.")),
      t.chain.map((l) => h("li", { class: `chain-link ${l.state}` },
        h("div", { class: "chain-head" }, h("span", { class: "chain-name" }, name(l)), kit.tag(...x.CHAIN_STATE[l.state])),
        l.system ? h("div", {}, h("a", { href: link(`/asset/${l.system.id}`) }, l.system.name || l.system.key),
          ` · ${x.LIFE[l.system.lifecycle] || kit.words(l.system.lifecycle)} now`, l.revision ? ` · revision ${l.revision}` : "") : null,
        l.reference && !l.system ? h("div", { class: "mono" }, l.reference) : null,
        h("div", { class: "muted small" }, l.says),
        l.state === "on_record" && l.kept_in ? h("div", { class: "muted small kept-in" }, `Reference only, kept in ${l.kept_in}. DeputyGuard holds the reference, not the record.`) : null,
        l.lookup ? h("div", { class: "lookup", id: `lookup-${l.link}` }, h("strong", {}, "Looked up by a person: "), l.lookup.found,
          l.lookup.reviewer ? ` Reviewer: ${l.lookup.reviewer}${l.lookup.outcome_says ? `, ${l.lookup.outcome_says.toLowerCase()}` : ""}.` : "",
          l.lookup.dated ? ` Dated ${l.lookup.dated}.` : "", l.lookup.kept_in ? ` Read in ${l.lookup.kept_in}.` : "",
          h("div", { class: "muted small" }, `${l.lookup.basis}. It does not change whether this link is on record.`)) : null,
        kit.evidence(l.evidence)))),
    h("div", { class: "card", id: "inputs" }, h("h3", {}, "What went into it"),
      kit.table([
        { label: "Input", cell: (i) => i.name },
        { label: "State", cell: (i) => kit.tag(...(x.CHAIN_STATE[i.state] || [kit.cap(kit.words(i.state)), "plain"])) },
        { label: "Reference", cell: (i) => (i.value ? h("span", { class: "mono" }, i.value) : "") },
        { label: "Kept in", cell: (i) => i.kept_in || "" },
      ], t.inputs, "The decision source names no input.")),
    h("div", { class: "card", id: "sheet" }, h("h3", {}, "This decision in plain words"),
      h("ul", { class: "plain-list", id: "sheet-lines" }, t.sheet.map((line) => h("li", {}, line)))),
    h("details", { class: "card section no-print" }, h("summary", {}, "The same chain as a table"),
      kit.table([
        { label: "Link", cell: name },
        { label: "State", cell: (l) => kit.tag(...x.CHAIN_STATE[l.state]) },
        { label: "Reference", cell: (l) => l.reference || "" },
        { label: "Kept in", cell: (l) => l.kept_in || "" },
        { label: "What the record says", cell: (l) => l.says },
      ], t.chain)),
    writes ? h("details", { class: "card section no-print", id: "lookup-form" },
      h("summary", {}, "Record what you looked up behind a reference"),
      h("p", { class: "muted small" }, "What you read in the business system, in a sentence. It is kept with your name as entered by a person, not verified, and it never changes whether a link is on record."),
      kit.field("lookup-link", "Which reference", which), kit.field("lookup-found", "What the record there says", found), kit.field("lookup-kept", "The system you read it in", kept),
      kit.field("lookup-reviewer", "For a human review: who reviewed", reviewer), kit.field("lookup-outcome", "For a human review: what they did", outcome), kit.field("lookup-dated", "The date on that record", dated),
      h("div", { class: "row" }, kit.recorder("lookup-record", "Record what was looked up", false, () => ({ link: which.value, found: found.value,
        ...(kept.value ? { kept_in: kept.value } : {}), ...(reviewer.value ? { reviewer: reviewer.value } : {}), ...(outcome.value ? { outcome: outcome.value } : {}),
        ...(dated.value ? { dated: dated.value } : {}) }), `/v1/decisions/${id}/lookups`))) : null,
    await handedOver("decision", id),
    h("p", { class: "muted small" }, "These are references to where each record is kept. The reason's words, a score and a person's name are not held here unless a person typed in what they looked up, and nothing is filled in where the record is silent."),
    await stamp(`Decision ${t.ref}`, t.as_of, t.digest));
}

// --- report previews: a list, and one preview laid out as a document -----------------------------------------------

const subjectOf = (r) => r.scope.exam || r.scope.incident || "The workspace";

export async function viewPreviews(x) {
  const [page, exams, cases, owners, space] = await Promise.all([kit.get("/v1/reports/previews"), quiet(kit.get("/v1/exams"), { exams: [] }),
    quiet(kit.get("/v1/incidents"), { incidents: [] }), kit.get("/v1/owners"), kit.workspace().catch(() => null)]);
  const subjects = [...exams.exams.map((e) => [`ai_governance_appendix|${e.id}`, `Appendix · ${e.ref} ${e.title}`]),
    ...cases.incidents.map((i) => [`deadline_record|${i.id}`, `Deadline record · ${i.number}`])];
  const subject = choice("preview-subject", subjects);
  const reviewer = h("select", { id: "preview-reviewer" }, kit.options(roster(owners), "Choose the reviewer"));
  const redaction = choice("preview-redaction", page.redactions.map((r) => [r.redaction, r.words]));
  const words = Object.fromEntries(page.kinds.map((k) => [k.kind, k.words]));
  const documents = [...exams.exams.flatMap((e) => [[`examiner_package|${e.id}`, `Examiner package · ${e.ref} ${e.title}`], [`annual_review|${e.id}`, `Annual review · ${e.ref} ${e.title}`]]),
    ["provider_accountability|", "Service provider accountability report · this workspace"], ["records_disposition|", "Records and disposition list · this workspace"]];
  const document_ = choice("document-kind", documents);
  const documentReviewer = h("select", { id: "document-reviewer" }, kit.options(roster(owners), "Choose the reviewer"));
  return h("div", {},
    kit.head("Report previews", page.says, crumbs("Report previews")),
    reportTabs("previews", space),
    h("div", { class: "card", id: "previews" },
      page.plan_note ? h("p", { class: "muted small" }, page.plan_note) : null,
      kit.table([
        { label: "Preview", cell: (r) => h("a", { href: link(`/report/${r.id}`) }, `${r.number} · ${x.REPORT_KIND[r.kind] || words[r.kind] || r.title}`) },
        { label: "For", cell: subjectOf },
        { label: "Drawn", cell: (r) => kit.when(r.generated_at) },
        { label: "Named reviewer", cell: (r) => x.named(r.reviewer) },
        { label: "Copy", cell: (r) => kit.cap(r.redaction) },
        { label: "State", cell: (r) => (r.superseded_by ? kit.tag(`Replaced by ${r.superseded_by}`, "plain") : kit.tag("Newest", "ok")) },
      ], page.reports, "No preview has been drawn in this workspace."),
      page.can.preview && subjects.length ? h("details", { class: "evidence", id: "preview-form" },
        h("summary", {}, "Draw a preview"),
        h("p", { class: "muted small" }, "A preview is a snapshot for a named person to review. It is never final, signed or submitted, and nothing is sent to anyone."),
        kit.field("preview-subject", "What to draw", subject), kit.field("preview-reviewer", "Named reviewer", reviewer), kit.field("preview-redaction", "Copy", redaction),
        h("div", { class: "row" }, kit.recorder("preview-draw", "Draw preview", false, () => {
          const [kind, id] = subject.value.split("|");
          return { kind, reviewer_id: reviewer.value, redaction: redaction.value, ...(kind === "deadline_record" ? { incident_id: id } : { exam_id: id }) };
        }, "/v1/reports/previews", (made) => goTo(`/report/${made.id}`)))) : null),
    h("div", { class: "card", id: "linked-reports" },
      h("h3", {}, "Documents assembled from what is on record"),
      h("p", { class: "muted" }, "Each is put together from what DeputyGuard holds and says what is missing. None of them is a filing, and each is drawn as a working copy for a named person to review."),
      kit.table([
        { label: "Document", cell: (k) => [k.words, h("div", { class: "muted small" }, k.says)] },
        { label: "About", cell: (k) => ({ exam: "One review", incident: "One incident", workspace: "The workspace" })[k.subject] || k.subject },
        { label: "Newest preview", cell: (k) => { const newest = page.reports.find((r) => r.kind === k.kind && !r.superseded_by); return newest ? h("a", { href: link(`/report/${newest.id}`) }, `${newest.number} · ${kit.when(newest.generated_at)}`) : "Not drawn yet"; } },
      ], page.kinds),
      page.can.preview ? h("details", { class: "evidence", id: "document-form" },
        h("summary", {}, "Draw one of these documents"),
        kit.field("document-kind", "Which document", document_), kit.field("document-reviewer", "Named reviewer", documentReviewer),
        h("div", { class: "row" }, kit.recorder("document-draw", "Draw the document", false, () => {
          const [kind, id] = document_.value.split("|");
          return { kind, reviewer_id: documentReviewer.value, redaction: "working", ...(id ? { exam_id: id } : {}) };
        }, "/v1/reports/previews", (made) => goTo(`/report/${made.id}`)))) : null));
}

export async function viewReport(x, id) {
  const r = await kit.get(`/v1/reports/previews/${id}`);
  const title = x.REPORT_KIND[r.kind] || r.title;
  const state = (sec) => pair(x.SECTION_STATE, sec.state);
  const asText = () => `${[`${r.number} · ${title}`, "Preview · not final, not signed, not submitted", `For: ${subjectOf(r)}`, `Drawn: ${r.generated_at}`,
    `Prepared by: ${r.prepared_by_says || r.prepared_by}`, `Named reviewer: ${x.named(r.reviewer)}`, `Copy: ${r.redaction_says}`, "",
    ...r.sections.flatMap((sec) => [`${sec.title} [${state(sec)[0]}]`, ...sec.lines.map((line) => `  - ${line}`), ...sec.missing.map((line) => `  - Missing: ${line}`),
      ...(sec.table ? [`  Table: ${sec.table.columns.join(" | ")}`, ...sec.table.rows.map((row) => `  ${row.join(" | ")}`)] : []), ""]),
    ...(r.unresolved.length ? ["Unresolved", ...r.unresolved.map((line) => `  - ${line}`), ""] : []),
    "Left out", ...r.omissions.map((line) => `  - ${line}`), "",
    ...(r.signatories.length ? ["Signatures and the company-wide basis: all open", ...r.signatories.map((s) => `  - ${s.what}: open. ${s.note}`), ""] : []),
    `Fingerprint: ${r.digest}`].join("\n")}\n`;
  return h("div", { class: "doc report-doc" },
    kit.head(`${r.number} · ${title}`, r.says, crumbs(h("a", { href: link("/previews") }, "Report previews"), r.number)),
    tools(fileButton("report-file", "Download as text", () => ({ text: asText(), says: `${kit.count(r.sections.length, "section")}` }), "text/plain", `${r.number}-preview.txt`, r.generated_at)),
    h("p", { class: "muted small no-print", id: "print-note" }, "Printing this page prints the document alone: the menu, the tabs and these buttons are left out."),
    h("div", { class: "card", id: "report-facts" },
      h("p", {}, h("span", { class: "tag medium", id: "report-state" }, "Preview · not final, not signed, not submitted"),
        r.superseded_by ? [" ", kit.tag(`Replaced by ${r.superseded_by}`, "plain")] : null, r.supersedes ? [" ", kit.tag(`Replaces ${r.supersedes}`, "plain")] : null),
      h("dl", { class: "facts" },
        h("div", {}, h("dt", {}, "For"), h("dd", {}, subjectOf(r))),
        h("div", {}, h("dt", {}, "Drawn"), h("dd", {}, `${kit.when(r.generated_at)} · ${x.there(r.generated_local, r.zone)}`)),
        h("div", {}, h("dt", {}, "Prepared by"), h("dd", { id: "prepared-by" }, r.prepared_by_says || r.prepared_by)),
        h("div", {}, h("dt", {}, "Named reviewer"), h("dd", {}, x.named(r.reviewer))),
        h("div", {}, h("dt", {}, "Copy"), h("dd", {}, r.redaction_says)))),
    r.sections.map((sec) => h("div", { class: "card report-section", id: `section-${sec.key}` },
      h("h3", {}, sec.title, " ", h("span", { class: `tag ${state(sec)[1]} section-state` }, state(sec)[0])),
      h("ul", { class: "unknowns" }, sec.lines.map((line) => h("li", {}, line))),
      sec.missing.length ? h("ul", { class: "unknowns missing-list" }, sec.missing.map((line) => h("li", {}, h("strong", {}, "Missing: "), line))) : null,
      sec.table ? [kit.table(sec.table.columns.map((label, i) => ({ label, cell: (row) => row[i] })), sec.table.rows, "No row."),
        h("div", { class: "row no-print" }, csvButton(`csv-${sec.key}`, sec.table.columns, () => sec.table.rows, `${r.number}-${sec.table.name}.csv`, r.generated_at))] : null)),
    r.unresolved.length ? h("div", { class: "card", id: "unresolved" }, h("h3", {}, "Unresolved"), h("ul", { class: "unknowns" }, r.unresolved.map((line) => h("li", {}, line)))) : null,
    h("div", { class: "card", id: "omissions" }, h("h3", {}, "Left out"), h("ul", { class: "unknowns" }, r.omissions.map((line) => h("li", {}, line)))),
    r.signatories.length ? h("div", { class: "card", id: "signatories" },
      h("h3", {}, "Signatures and the company-wide basis"),
      h("p", { class: "muted" }, "Never ticked from here. These belong to named people and to the rest of the company."),
      kit.table([{ label: "What", cell: (s) => s.what }, { label: "State", cell: () => kit.tag("Open", "medium") }, { label: "Where", cell: (s) => s.note }], r.signatories)) : null,
    r.sources.length ? h("div", { class: "card", id: "report-sources" }, h("h3", {}, "Sources"), h("ul", { class: "unknowns" }, r.sources.map((line) => h("li", { class: "small" }, line)))) : null,
    h("p", { class: "doc-foot small", id: "report-foot" }, `${r.number} · preview, not final, not signed, not submitted · drawn ${kit.when(r.generated_at)} · prepared by ${r.prepared_by_says || r.prepared_by} · fingerprint `,
      h("span", { class: "mono" }, r.digest)),
    await handedOver("report", id),
    h("div", { class: "card no-print", id: "linked" }, h("h3", {}, "The documents that go with it"),
      h("ul", { class: "plain-list" }, r.linked.map((k) => h("li", {}, k.latest ? h("a", { href: link(`/report/${k.latest.id}`) }, `${k.title} · ${k.latest.number}`) : `${k.title}: not drawn yet`,
        h("span", { class: "muted small" }, ` ${k.says}`)))),
      h("p", {}, h("a", { href: link("/previews") }, "Draw one from Report previews"))));
}

// --- evidence of testing and of oversight: where it is kept, and who owes what --------------------------------------

const KEPT = { on_record: ["On record, as entered", "plain"], asked: ["Asked for", "medium"], not_on_record: ["Not on record", "high"] };

async function viewAssurance() {
  const [page, owners] = await Promise.all([kit.get("/v1/assurance-evidence"), quiet(kit.get("/v1/owners"), { owners: [] })]);
  const people = roster(owners);
  const kinds = [...Object.entries(page.kinds.testing).map(([k, label]) => [k, `Testing · ${label}`]), ...Object.entries(page.kinds.oversight).map(([k, label]) => [k, `Oversight · ${label}`])];
  const systems = [["", "The organisation, not one system"], ...page.systems.map((s) => [s.id, `${s.name} (${s.key})`])];
  const kind = choice("evidence-kind", kinds);
  const about = choice("evidence-system", systems);
  const where = text("evidence-reference", { maxlength: "200" });
  const dated = date("evidence-dated");
  const covers = text("evidence-covers", { maxlength: "120" });
  const askKind = choice("ask-kind", kinds);
  const askAbout = choice("ask-system", systems);
  const askWho = h("select", { id: "ask-owner" }, kit.options(people, "Choose a person"));
  const askDue = date("ask-due");
  const rows = (list) => kit.table([
    { label: "Evidence", cell: (r) => [r.kind_says, r.asset ? h("div", { class: "muted small" }, h("a", { href: link(`/asset/${r.asset.id}`) }, r.asset.name), ` (${r.asset.key})`) : null] },
    { label: "State", cell: (r) => kit.tag(...pair(KEPT, r.state)) },
    { label: "Where it is kept", cell: (r) => (r.reference ? [r.reference, h("div", { class: "muted small" }, [r.dated ? `Dated ${r.dated}` : null, r.covers ? `covers ${r.covers}` : null].filter(Boolean).join(" · "))] : "") },
    { label: "On whose word", cell: (r) => (r.entered ? [h("span", { class: "small" }, r.entered.basis), h("div", { class: "muted small" }, byLine(r.entered))]
      : r.asked ? [`Asked of ${r.asked.of || "a person no longer on the roster"}, due ${r.asked.due}`, r.asked.overdue ? [" ", kit.tag("Overdue", "high")] : null] : h("span", { class: "muted" }, "Nobody has been asked")) },
  ], list, "Nothing is asked about here.");
  const sum = (s) => [{ label: "Asked about", value: s.asked_for, of: s.asked_for, note: String(s.asked_for) },
    { label: "On record, as entered", value: s.on_record, of: s.asked_for, tone: "ok", note: `${s.on_record} of ${s.asked_for}` },
    { label: "Somebody asked", value: s.asked, of: s.asked_for, tone: "warn", note: `${s.asked} of ${s.asked_for}` },
    { label: "Nobody asked", value: s.nobody_asked, of: s.asked_for, tone: s.nobody_asked ? "warn" : "ok", note: `${s.nobody_asked} of ${s.asked_for}` }];
  const columns = ["Area", "Evidence", "System", "State", "Who", "Due"];
  return h("div", { class: "doc" },
    kit.head("Evidence of testing and oversight", page.says, crumbs("Evidence of testing and oversight")),
    tools(csvButton("owed-csv", columns, () => page.owed.map((o) => [o.area, o.kind_says, o.asset ? `${o.asset.name} (${o.asset.key})` : "", pair(KEPT, o.state)[0], o.who || "", o.due || ""]), "evidence-owed.csv", page.as_of)),
    h("p", { class: "muted small", id: "assurance-scope" }, `Asked about: ${page.scope_says} A kind of evidence here is a name for a document, not a filing requirement, and nothing is treated as met until a person records where it is kept.`),
    h("div", { class: "two" },
      h("div", { class: "card", id: "testing-summary" }, h("h3", {}, "Testing"), h("div", { class: "graph-scroll plain" }, kit.viz.bars({ label: "Evidence of testing: what is on record and what is owed", rows: sum(page.summary.testing) }))),
      h("div", { class: "card", id: "oversight-summary" }, h("h3", {}, "Oversight"), h("div", { class: "graph-scroll plain" }, kit.viz.bars({ label: "Evidence of oversight: what is on record and what is owed", rows: sum(page.summary.oversight) })))),
    h("div", { class: "card", id: "owed" }, h("h3", {}, `Who owes what (${page.owed.length})`),
      kit.table([
        { label: "Evidence", cell: (o) => [o.kind_says, o.asset ? h("div", { class: "muted small" }, `${o.asset.name} (${o.asset.key})`) : null] },
        { label: "State", cell: (o) => kit.tag(...pair(KEPT, o.state)) },
        { label: "Who", cell: (o) => o.who || kit.tag("Nobody asked", "medium") },
        { label: "Due", cell: (o) => [o.due || "", o.overdue ? [" ", kit.tag("Overdue", "high")] : null] },
      ], page.owed, "Everything asked about has a place on record.")),
    h("div", { class: "card", id: "testing" }, h("h3", {}, "Testing, system by system"), rows(page.testing)),
    h("div", { class: "card", id: "oversight" }, h("h3", {}, "Oversight of the organisation"), rows(page.oversight)),
    page.can.record ? h("details", { class: "card section no-print", id: "evidence-form" },
      h("summary", {}, "Record where a piece of evidence is kept"),
      h("p", { class: "muted small" }, "DeputyGuard keeps the reference and your name, never the document. The entry is not verified."),
      kit.field("evidence-kind", "Which evidence", kind), kit.field("evidence-system", "About", about), kit.field("evidence-reference", "Where it is kept", where),
      kit.field("evidence-dated", "The date on it", dated), kit.field("evidence-covers", "The period or version it covers", covers),
      h("div", { class: "row" }, kit.recorder("evidence-record", "Record where it is kept", false, () => ({ kind: kind.value, reference: where.value, dated: dated.value,
        ...(about.value ? { asset_id: about.value } : {}), ...(covers.value ? { covers: covers.value } : {}) }), "/v1/assurance-evidence"))) : null,
    page.can.ask ? h("details", { class: "card section no-print", id: "ask-form" },
      h("summary", {}, "Record who was asked for a piece of evidence"),
      h("p", { class: "muted small" }, "A record of who owes it and by when. Nothing is sent to them."),
      kit.field("ask-kind", "Which evidence", askKind), kit.field("ask-system", "About", askAbout), kit.field("ask-owner", "Who was asked", askWho), kit.field("ask-due", "Due", askDue),
      h("div", { class: "row" }, kit.recorder("ask-record", "Record who owes it", false, () => ({ kind: askKind.value, owner_id: askWho.value, due: askDue.value,
        ...(askAbout.value ? { asset_id: askAbout.value } : {}) }), "/v1/assurance-evidence/requests"))) : null,
    await stamp("Evidence of testing and oversight", page.as_of, null));
}

// --- service providers --------------------------------------------------------------------------------------

async function viewProviders() {
  const [page, agents] = await Promise.all([kit.get("/v1/providers"), quiet(kit.get("/v1/agents", { limit: 200 }), { agents: [] })]);
  const name = text("provider-name", { maxlength: "80" });
  const provides = text("provider-provides", { maxlength: "200" });
  const contract = text("provider-contract", { maxlength: "200" });
  const notice = text("provider-notice", { maxlength: "200" });
  const diligence = date("provider-diligence");
  const diligenceRef = text("provider-diligence-ref", { maxlength: "200" });
  const systems = h("select", { id: "provider-systems", multiple: true, size: "5" }, agents.agents.map((a) => h("option", { value: a.id }, `${a.display_name || a.key}${a.key ? ` (${a.key})` : ""}`)));
  const columns = ["Provider", "Provides", "Systems", "Contract kept in", "Incident-notice terms", "Due diligence", "Incidents", "Not recorded"];
  const lines = () => page.providers.map((p) => [p.name, p.provides, p.systems.map((s) => s.key || s.name).join("; "), p.contract_ref || "", p.notice_terms || "",
    [p.diligence_date, p.diligence_ref].filter(Boolean).join(" · "), p.incidents.map((i) => i.number).join("; "), p.missing.join("; ")]);
  return h("div", { class: "doc" },
    kit.head("Service providers", page.says, crumbs("Service providers")),
    tools(page.providers.length ? csvButton("providers-csv", columns, lines, "service-providers.csv", page.as_of) : null),
    h("div", { class: "card", id: "providers" },
      kit.table([
        { label: "Provider", cell: (p) => [h("strong", {}, p.name), h("div", { class: "muted small" }, p.provides)] },
        { label: "Systems that depend on it", cell: (p) => (p.systems.length ? p.systems.map((s, i) => [i ? ", " : "", h("a", { href: link(`/asset/${s.id}`) }, s.name || s.key)]) : "None recorded") },
        { label: "Contract and notice terms", cell: (p) => [p.contract_ref || h("span", { class: "muted" }, "Contract: not recorded"), h("div", { class: "small" }, p.notice_terms || "Notice terms: not recorded")] },
        { label: "Due diligence", cell: (p) => (p.diligence_date ? [p.diligence_date, p.diligence_ref ? h("div", { class: "muted small" }, p.diligence_ref) : null] : h("span", { class: "muted" }, "Not recorded")) },
        { label: "Incidents", cell: (p) => (p.incidents.length ? p.incidents.map((i) => i.number).join(", ") : p.incidents_recorded ? `${p.incidents_recorded} recorded, not shown to this sign-in` : "None recorded") },
        { label: "On whose word", cell: (p) => [h("span", { class: "small" }, p.basis), p.missing.length ? h("div", { class: "small" }, kit.tag("Not recorded", "medium"), ` ${p.missing.join("; ")}`) : null] },
      ], page.providers, "No provider is recorded in this workspace.")),
    page.named_by_sources.length ? h("div", { class: "card", id: "providers-named" }, h("h3", {}, "Named by a source, with no provider record"),
      h("ul", { class: "unknowns" }, page.named_by_sources.map((n) => h("li", {}, h("strong", {}, n.name), ` · ${n.seen_as} Seen ${kit.count(n.count, "time")}.`)))) : null,
    page.can.record ? h("details", { class: "card section no-print", id: "provider-form" },
      h("summary", {}, "Record a provider"),
      h("p", { class: "muted small" }, "What a person read in the contract and the vendor file. Recording the same name again replaces what is shown and keeps the earlier entry. Nobody is contacted."),
      kit.field("provider-name", "Provider", name), kit.field("provider-provides", "What it provides", provides), kit.field("provider-contract", "Where the contract is kept", contract),
      kit.field("provider-notice", "Its incident-notice terms, as you read them", notice), kit.field("provider-diligence", "Date of the last due diligence", diligence),
      kit.field("provider-diligence-ref", "Where that due diligence is kept", diligenceRef), kit.field("provider-systems", "Systems that depend on it", systems),
      h("div", { class: "row" }, kit.recorder("provider-record", "Record the provider", false, () => ({ name: name.value, provides: provides.value,
        ...(contract.value ? { contract_ref: contract.value } : {}), ...(notice.value ? { notice_terms: notice.value } : {}), ...(diligence.value ? { diligence_date: diligence.value } : {}),
        ...(diligenceRef.value ? { diligence_ref: diligenceRef.value } : {}), asset_ids: Array.from(systems.selectedOptions).map((o) => o.value) }), "/v1/providers"))) : null,
    await stamp("Service providers", page.as_of, null));
}

// --- what was handed over, audit rooms and the published sampling method ---------------------------------------

async function viewReleases() {
  const page = await kit.get("/v1/releases");
  const target = (r) => ({ report: `/report/${r.subject_id}`, sample: `/sample/${r.subject_id}`, review: `/exam/${r.subject_id}`, decision: `/decision/${r.subject_id}` })[r.kind];
  const columns = ["Number", "What", "Kind", "Handed to", "Form", "By", "When", "Fingerprint"];
  return h("div", { class: "doc" },
    kit.head("Documents handed over", page.says, crumbs("Documents handed over")),
    tools(page.releases.length ? csvButton("releases-csv", columns, () => page.releases.map((r) => [r.number, r.title, r.kind_says, r.recipient, r.format_says, r.by_says, r.at, r.fingerprint]), "handed-over.csv", null) : null),
    h("div", { class: "card", id: "releases" },
      kit.table([
        { label: "Record", cell: (r) => h("span", { class: "nowrap" }, r.number) },
        { label: "What", cell: (r) => [h("a", { href: link(target(r)) }, r.title), h("div", { class: "muted small" }, r.kind_says)] },
        { label: "Handed to", cell: (r) => [r.recipient, h("div", { class: "muted small" }, r.format_says)] },
        { label: "By whom, and when", cell: (r) => [byLine(r), r.same_person ? h("div", { class: "small" }, "The same person prepared it.") : null] },
        { label: "Fingerprint", cell: (r) => h("span", { class: "mono small" }, r.fingerprint) },
      ], page.releases, "Nothing has been recorded as handed over.")),
    h("p", { class: "muted small" }, "A hand-over is recorded from the page of the thing that was handed over: a report preview, a frozen sample, a review or a decision."));
}

const ROOM = { open: ["Open", "ok"], ended: ["Ended", "plain"], closed: ["Closed early", "plain"] };

async function viewRooms() {
  const [page, exams] = await Promise.all([kit.get("/v1/audit-rooms"), quiet(kit.get("/v1/exams"), { exams: [] })]);
  const who = choice("room-member", page.auditors.map((a) => [a.key, a.says]));
  const review = choice("room-exam", exams.exams.map((e) => [e.id, `${e.ref} · ${e.title}`]));
  const ends = date("room-ends");
  return h("div", {},
    kit.head("Audit rooms", page.says, crumbs("Audit rooms")),
    page.mine ? h("div", { class: "verdict plain", id: "my-room" }, h("strong", {}, "Your audit room"), ` ${page.mine.says}`) : null,
    h("div", { class: "card", id: "rooms" },
      kit.table([
        { label: "Room", cell: (r) => h("span", { class: "nowrap" }, r.number) },
        { label: "Auditor", cell: (r) => r.member_says },
        { label: "Reads", cell: (r) => (r.exam.ref ? h("a", { href: link(`/exam/${r.exam.id}`) }, `${r.exam.ref} · ${r.exam.title}`) : "A review that is no longer listed") },
        { label: "Until", cell: (r) => r.ends_on },
        { label: "State", cell: (r) => [kit.tag(...pair(ROOM, r.state)), h("div", { class: "muted small" }, r.says)] },
        { label: "Opened", cell: (r) => [byLine(r.opened, "Opened"), r.closed ? h("div", {}, byLine(r.closed, "Closed")) : null] },
        ...(page.can.open ? [{ label: "End it", cell: (r) => (r.state === "open" ? h("div", { class: "row" }, kit.recorder(`room-close-${r.id}`, "Close the room now", false, () => ({}), `/v1/audit-rooms/${r.id}/closure`)) : "") }] : []),
      ], page.rooms, page.mine ? "No room is listed for you." : "No audit room has been opened. Until one is, an auditor who is a member reads every review.")),
    page.can.open ? h("details", { class: "card section", id: "room-form", open: !page.rooms.length },
      h("summary", {}, "Open an audit room"),
      h("p", { class: "muted small" }, "From then on that sign-in reads only the reviews it has an open room for, until the date. A local record of who may read what: it is not a sign-in system, and nothing is sent to anyone."),
      page.auditors.length ? [kit.field("room-member", "Auditor", who), kit.field("room-exam", "Review", review), kit.field("room-ends", "Last day it can be read", ends),
        h("div", { class: "row" }, kit.recorder("room-open", "Open the room", false, () => ({ member: who.value, exam_id: review.value, ends_on: ends.value }), "/v1/audit-rooms"))]
        : h("p", { class: "muted" }, "Nobody is in this workspace as an auditor.")) : null);
}

async function viewSampling() {
  const m = await kit.get("/v1/sampling-method");
  return h("div", { class: "doc" },
    kit.head("How a random sample is drawn", m.says, crumbs("How a random sample is drawn")),
    tools(),
    h("div", { class: "card", id: "method" }, h("h3", { id: "method-name" }, m.name),
      h("ol", { class: "steps", id: "method-steps" }, m.steps.map((step) => h("li", {}, step))),
      h("dl", { class: "method-notes" }, [["The sample label", m.notes.label], ["Strata", m.notes.stratification], ["A hand-picked sample", m.notes.judgment]].map(([term, says]) => [h("dt", {}, term), h("dd", {}, says)]))),
    h("div", { class: "card", id: "method-check" }, h("h3", {}, "A worked example to check your own draw against"),
      h("p", {}, `Sample label "${m.check.label}", a population of ${m.check.population.length} references, ${m.check.size} to draw.`),
      kit.table([
        { label: "Reference", cell: (ref) => h("span", { class: "mono" }, ref) },
        { label: "Its value", cell: (ref) => h("span", { class: "mono small" }, m.check.values[ref]) },
        { label: "Drawn", cell: (ref) => (m.check.sample.includes(ref) ? kit.tag("In the sample", "ok") : "") },
      ], m.check.population),
      h("p", { id: "method-sample" }, "The sample: ", h("span", { class: "mono" }, m.check.sample.join(", ")), ".")));
}

// --- blocks on other screens ------------------------------------------------------------------------------------

// On a system's page: the decisions the decision source ties to it, searched by reference.
async function assetDecisions(context) {
  const id = context.id;
  const first = await quiet(kit.get(`/v1/assets/${id}/decisions`, { limit: 20 }));
  if (!first || !first.total) return null;
  const list = h("div", { id: "decision-results" });
  const draw = (page) => kit.fill(list, page.readable ? kit.table([
    { label: "Decision", cell: (d) => h("a", { class: "nowrap", href: link(`/decision/${d.id}`) }, d.ref) },
    { label: "Outcome", cell: (d) => [kit.cap(kit.words(d.outcome)), h("div", { class: "muted small nowrap" }, kit.day(d.decided_at))] },
    { label: "Support", cell: (d) => (d.supported ? kit.tag("On record", "ok") : kit.tag("Incomplete", "medium")) },
  ], page.decisions, "No decision reference matches.") : null,
  page.readable && page.matching > page.decisions.length ? h("p", { class: "muted small" }, `Showing ${page.decisions.length} of ${page.matching}. Type more of the reference to narrow it.`) : null);
  draw(first);
  const box = text("decision-search", { maxlength: "64", placeholder: "Part of a decision reference" });
  let ticket = 0;
  box.addEventListener("input", async () => {
    const mine = ++ticket;
    const page = await quiet(kit.get(`/v1/assets/${id}/decisions`, { limit: 20, ...(box.value.trim() ? { q: box.value.trim() } : {}) }));
    if (page && mine === ticket) draw(page);
  });
  return h("div", { class: "card", id: "asset-decisions" },
    h("h3", {}, "Decisions this system issued"),
    h("p", { class: "muted" }, first.says, first.readable ? "" : " The references are read by a compliance officer, counsel or an auditor."),
    first.readable ? [kit.field("decision-search", "Search by reference", box), list] : null);
}

// A print control and a stamp for a screen that is handed over as it stands. These screens keep no fingerprint of
// their own, and the stamp says so instead of making one up.
async function printBlock() {
  return [h("div", { class: "row doc-tools no-print", id: "doc-tools" }, kit.printButton("print-page")),
    h("p", { class: "stamp small", id: "stamp" }, `Shown ${kit.timeWords(new Date().toISOString())}. Read by ${await reader()}. This screen has no fingerprint of its own: each record it shows is named by its own identifier. A print is a convenience copy, not a records archive.`)];
}

// --- what this package hands other screens --------------------------------------------------------------------

const GLOSSARY = [
  ["Sample relied on", "The one frozen sample a review reports. It is the first one frozen until a compliance officer marks another, with a reason. Nobody marks a sample they drew."],
  ["Working sample", "A sample an auditor freezes for their own workpapers. Only they can open it, and no figure anyone else reads comes from it."],
  ["Sample label", "The text a random sample is drawn from. The same label over the same population always gives the same sample."],
  ["Decision population", "Every decision reference the decision source lists in a review's period. It is what the source lists, not the business system's own count."],
  ["Control total", "The business system's own count of decisions, typed in by a person, to compare with the population."],
  ["Retest", "A check of a closed exception case by someone who did not open, decide or close it. A failed retest reopens the case."],
  ["Audit room", "A record that lets an auditor's sign-in read one review until a date."],
  ["Hand-over record", "A record that a named person reviewed something and gave it to someone, as a print or a file. DeputyGuard sends nothing."],
  ["Examiner package", "A preview assembled from what is on record for one review: scope, systems, population, sample, decisions, gaps and documents handed over. It says what is missing."],
  ["On record", "A reference to where a record is kept is held here. Partly on record and Not on record say how much of what was asked for has one."],
];

async function queueItems(context) {
  const role = context && context.role ? context.role : kit.role();
  if (role !== "compliance" && role !== "auditor") return [];
  const out = [];
  if (role === "compliance") {
    const page = await kit.get("/v1/assurance-evidence").catch(() => null);
    const nobody = page ? page.owed.filter((o) => o.state === "not_on_record") : [];
    if (nobody.length) out.push({ kind: "evidence", title: `${kit.count(nobody.length, "piece")} of evidence of testing or oversight with nobody asked`, detail: "Not on record, and no person or date is recorded for any of them.",
      who: null, mine: true, due: null, href: link("/assurance"), action: "Record who owes each" });
    for (const owed of page ? page.owed.filter((o) => o.state === "asked" && o.overdue) : []) {
      out.push({ kind: "evidence", title: `${owed.kind_says}${owed.asset ? ` for ${owed.asset.name}` : ""} is overdue`, detail: `Asked of ${owed.who || "a person no longer on the roster"}, due ${owed.due}.`,
        who: null, mine: true, due: owed.due, href: link("/assurance"), action: "Open the evidence list" });
    }
  }
  if (role === "auditor") {
    const cases = await kit.get("/v1/exceptions").catch(() => null);
    for (const c of cases ? cases.cases.filter((e) => e.can && e.can.retest) : []) {
      out.push({ kind: "retest", title: `Retest ${c.number}: ${c.gap_says}`, detail: c.criteria ? `To stay closed: ${c.criteria}` : "Closed, with nothing recorded about what keeps it closed.",
        who: null, mine: true, due: c.retest_due || null, href: link(`/exception/${c.id}`), action: "Record the retest" });
    }
  }
  return out;
}

async function briefItems() {
  const exams = await kit.get("/v1/exams").catch(() => null);
  if (!exams) return [];
  const out = [];
  for (const e of exams.exams) {
    const gaps = e.sample_id ? await kit.get(`/v1/exams/${e.id}/gaps`).catch(() => null) : null;
    if (gaps && gaps.sampled) out.push({ part: "tile", text: `${e.ref}: sampled decisions with their support on record (${gaps.snapshot})`, figure: gaps.supported, of: gaps.sampled });
  }
  if (out.length) out.push({ part: "limit", text: "A review reports a sample of decisions. Nothing is said about a decision that was not sampled, and no rate or score is given." });
  return out;
}

export function install(kit) {
  start(kit);
}

function start(given) {
  kit = given;
  const reports = kit.routes.find((route) => route[3] === "reports");
  if (reports) kit.routes.push([/^\/reports\/(downloads|reviews)$/, reports[1], "reports", "reports"]);
  kit.routes.push([/^\/assurance$/, viewAssurance, "reports", "assurance"], [/^\/providers$/, viewProviders, "reports", "providers"],
    [/^\/releases$/, viewReleases, "reports", "releases"], [/^\/audit-rooms$/, viewRooms, "reports", "audit-rooms"], [/^\/sampling$/, viewSampling, "reports", "sampling"]);
  // The same tabs on the screens Reports leads to, so that a person is never one click away from having lost them.
  for (const place of ["brief", "deadlines", "obligations"]) kit.extend(`${place}.top`, (context) => reportTabs(place, context.space));
  kit.extend("asset.end", assetDecisions);
  for (const place of ["asset", "evidence", "matter"]) kit.extend(`${place}.end`, printBlock);
  // The quarterly brief a rule set names leads to the one-page brief, and says what that is not.
  kit.extend("obligations.end", (context) => {
    const row = Array.from(context.node.querySelectorAll("#requirements tbody tr")).find((r) => /quarterly ai assurance brief/i.test(r.textContent));
    if (!row || !row.cells[0]) return null;
    row.cells[0].append(h("div", { class: "small", id: "quarterly-brief" }, h("a", { href: link("/brief") }, "Open the one-page brief"),
      ". That is the document this leads to. It is drawn when you open it: nothing draws it each quarter and nothing is sent."));
    return null;
  });
  // A printed document shows every part: what is folded on screen is opened for the print and folded again after.
  addEventListener("beforeprint", () => {
    for (const part of document.querySelectorAll("#main .doc details:not([open]):not(.no-print)")) { part.open = true; part.dataset.opened = "print"; }
  });
  addEventListener("afterprint", () => {
    for (const part of document.querySelectorAll('#main .doc details[data-opened="print"]')) { part.open = false; delete part.dataset.opened; }
  });
  kit.contribute("glossary", () => GLOSSARY.map(([term, means]) => ({ term, means })));
  kit.contribute("queue", queueItems);
  kit.contribute("brief", briefItems);
}
