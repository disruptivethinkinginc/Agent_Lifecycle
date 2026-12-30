// DeputyGuard console: gap package "disposal".
//
// Retirement and disposal cases, what records a system leaves and how long they are kept.
//
// A package reads with kit.get and writes with kit.send, which opens only for a path listed in WRITES below.
// It reaches no network itself, keeps nothing in the browser and renders every imported string as text.
// Nothing on these screens disposes of anything, restores anything or sends anything. A document made here
// is a page this browser prints: a sample, with its limits written on it.

// The paths this package's own records are written through. Each is a record of this workspace and nothing else.
export const WRITES = [
  /^\/v1\/retention\/rules$/, /^\/v1\/retention\/systems\/agt_[0-9a-f]{20}\/records$/,
  /^\/v1\/retention\/systems\/agt_[0-9a-f]{20}\/copies$/, /^\/v1\/retention\/copies\/cpy_[0-9a-f]{20}\/statements$/,
  /^\/v1\/retention\/recipes$/, /^\/v1\/retention\/cohorts$/,
  /^\/v1\/destructions\/dst_[0-9a-f]{20}\/clearances$/, /^\/v1\/destructions\/dst_[0-9a-f]{20}\/collection$/,
  /^\/v1\/retirements\/ret_[0-9a-f]{20}\/recovery-plan$/, /^\/v1\/retirements\/ret_[0-9a-f]{20}\/recovery-plan\/review$/,
  /^\/v1\/retirements\/ret_[0-9a-f]{20}\/recovery-drills$/, /^\/v1\/retirements\/ret_[0-9a-f]{20}\/replacement$/,
];

const GLOSSARY = [
  ["Disposal list", "The items a disposal case covers, taken from the retirement case. Each line says who holds the item and which system reports on it."],
  ["Clearance", "A second person's permission to begin work on a disposal list. It proves nothing by itself, and it is kept with their name, the time and the exact list they read."],
  ["Clearance in part", "A clearance for some items of the list only. Work is handed off for those items, and nothing is signed until the whole list is cleared."],
  ["Recoverable until", "The last day a copy can still be brought back. One date is shown with its source. Where two sources differ, both are shown and the later one governs."],
  ["Retention rule", "How long a kind of record is kept and from when, as a member typed it. An example, not legal advice."],
  ["Record set", "Records a system leaves behind, where they are kept, who holds them and until when."],
  ["Copy held outside", "A copy a vendor or an AI provider holds. It is never on a disposal list, because nothing here can reach it."],
  ["Proof of disposal from its holder", "A report from the system that governs an item, with that system's own reference, saying the item is gone."],
  ["Sample proof-of-disposal document", "A page that sets out a signed disposal case. Always a sample, never an actual certificate."],
  ["Retirement Evidence Record", "What each system reported about a retired system, within the checked scope. Not erasure and not a certificate."],
  ["Recovery plan", "How a backup would be restored apart from service, and how what was removed is removed again before release."],
  ["Restore drill", "A practice restore that somebody ran elsewhere and typed in here. Entered, not verified."],
  ["Recipe", "The reason and declared items of one retirement case, kept to start the next one from."],
  ["Disposition log", "One list of what is kept, held, still recoverable and reported gone across every case."],
];

export function install(kit) {
  const { h, get, link, table, head, tag, field, recorder, section, download, when, day, count, list, named } = kit;
  const text = (id, max, value) => h("input", { type: "text", id, maxlength: String(max), autocomplete: "off", value: value || null });
  const date = (id) => h("input", { type: "date", id, autocomplete: "off" });
  const pick = (id, choices, first) => h("select", { id }, first ? h("option", { value: "" }, first) : null,
    choices.map(([value, label]) => h("option", { value }, label)));
  // What a form sends: only what was filled in.
  const filled = (pairs) => Object.fromEntries(Object.entries(pairs).map(([k, el]) => [k, typeof el === "string" ? el : el.value.trim()]).filter(([, v]) => v));
  const lines = (items, id) => h("ul", { class: "unknowns", id: id || null }, items.map((x) => h("li", {}, x)));
  const save = (id, label, name, type, body) => h("button", { type: "button", id, class: "quiet-button", click: () => download(body(), type, name) }, label);
  const here = (path) => h("a", { href: link(path) }, "Requests");
  const stampBlock = (stamp) => h("dl", { class: "doc-stamp", id: "doc-stamp" },
    h("dt", {}, "As of"), h("dd", {}, when(stamp.as_of)),
    h("dt", {}, "Prepared for"), h("dd", {}, stamp.prepared_for),
    stamp.case ? [h("dt", {}, "Case"), h("dd", {}, `${stamp.case} · ${stamp.system || ""}`)] : null,
    h("dt", {}, "Workspace"), h("dd", {}, stamp.workspace, stamp.synthetic ? " · sample data" : ""),
    h("dt", {}, "Fingerprint of this page"), h("dd", { class: "mono", id: "doc-fingerprint" }, stamp.fingerprint));
  const limitsBlock = (limits) => h("div", { class: "card doc-limits", id: "doc-limits" }, h("h3", {}, "What this does not say"), lines(limits));

  // --- a document: a page with a stamp that this browser prints -------------------------------------------
  const documentPage = (doc, crumbs, extra) => h("div", { class: "doc-page" },
    head(doc.title, null, crumbs),
    h("p", { class: "doc-banner", id: "doc-banner" }, doc.banner),
    stampBlock(doc.stamp),
    doc.available ? null : h("div", { class: "verdict medium", id: "doc-why-not" }, h("strong", {}, doc.kind === "sample_proof_of_disposal" ? "No sample document can be made yet" : "No record exists yet"), lines(doc.why_not)),
    doc.sections.map((s) => h("section", { class: "doc-section" }, h("h2", {}, s.heading),
      (s.lines || []).map((line) => h("p", {}, line)),
      s.table ? table(s.table.columns.map((label, i) => ({ label, cell: (row) => (row[i] === null || row[i] === undefined ? "" : String(row[i])) })), s.table.rows, "Nothing to list.") : null)),
    limitsBlock(doc.limits),
    h("div", { class: "row no-print", id: "doc-actions" }, kit.printButton("print-document"),
      save("download-document", "Download this page (text)", `${doc.stamp.case || "document"}-${doc.kind.replace(/_/g, "-")}.txt`, "text/plain", () => doc.text), extra || null),
    h("p", { class: "muted small no-print" }, "Printing uses this browser's own print window, where the page can also be saved as a PDF. Nothing is sent anywhere."));

  async function viewRecordDocument(id) {
    const doc = await get(`/v1/retirements/${id}/document`);
    return documentPage(doc, [here("/requests"), " · ", h("a", { href: link(`/retirement/${id}`) }, `Case ${doc.stamp.case}`)]);
  }

  async function viewProof(id) {
    const [doc, sheet] = await Promise.all([get(`/v1/destructions/${id}/document`), get(`/v1/destructions/${id}/disposal-list`)]);
    return h("div", {},
      documentPage(doc, [here("/requests"), " · ", h("a", { href: link(`/destruction/${id}`) }, `Case ${doc.stamp.case}`)],
        save("download-list", "Download the disposal list (CSV)", sheet.filename, "text/csv", () => sheet.csv)),
      h("div", { class: "card no-print", id: "list-export" }, h("h3", {}, "The disposal list as a file"),
        h("p", {}, `${count(sheet.rows.length, "line")} for a disposition log, one for each item, with who holds it, what its system reported and the fingerprint of the list. Made in this browser from what is on this page.`),
        h("p", { class: "muted small" }, "Fingerprint of the file's rows: ", h("span", { class: "mono" }, sheet.stamp.fingerprint)),
        lines(sheet.limits, "list-limits")));
  }

  // --- the rule set -------------------------------------------------------------------------------------
  async function viewRules() {
    const page = await get("/v1/retention/rules");
    const name = text("rule-name", 80), covers = text("rule-covers", 200), period = text("rule-period", 60), trigger = text("rule-trigger", 120), basis = text("rule-basis", 200);
    return h("div", {},
      head("Retention rule set", "How long each kind of record is kept, as this workspace wrote it down. A disposal case is blocked while a record set is still kept, and says by which rule.", h("a", { href: link("/reports") }, "Reports")),
      h("p", { class: "verdict", id: "rules-note" }, page.note),
      h("div", { id: "rules" }, table([
        { label: "Rule", cell: (r) => h("strong", {}, r.name) },
        { label: "Covers", cell: (r) => r.covers },
        { label: "Kept for", cell: (r) => `${r.period}${r.trigger ? ` ${r.trigger}` : ""}` },
        { label: "Comes from", cell: (r) => r.basis || "Not said" },
        { label: "Entered", cell: (r) => `Entered by ${kit.actor(r.entered_by)}, not verified · ${day(r.entered_at)}` },
      ], page.rules, "No rule is written down yet. Until one is, a record set can still be given a date, and it says that no rule is named.")),
      page.can_manage ? h("div", { class: "card", id: "rule-form" }, h("h3", {}, "Add or change a rule"),
        h("p", { class: "muted small" }, "Saving a name that exists replaces what it says. Both versions stay in the log."),
        h("div", { class: "form-grid" }, field("rule-name", "Name", name), field("rule-covers", "Which records it covers", covers), field("rule-period", "How long they are kept", period),
          field("rule-trigger", "Counted from (optional)", trigger), field("rule-basis", "Where the rule comes from (optional)", basis)),
        h("div", { class: "row" }, recorder("rule-save", "Save the rule", true, () => filled({ name, covers, period, counted_from: trigger, basis }), "/v1/retention/rules"))) : null,
      section("Examples to start from", `${page.examples.length} · invented, not legal advice`, false, table([
        { label: "Example", cell: (r) => r.name }, { label: "Covers", cell: (r) => r.covers },
        { label: "Kept for", cell: (r) => `${r.period}${r.trigger ? ` ${r.trigger}` : ""}` },
      ], page.examples, "No examples.")),
      h("p", {}, h("a", { href: link("/retention/ledger") }, "Open the disposition log"), " · ", h("a", { href: link("/retention/kinds") }, "Kinds of thing a retirement case can hold")));
  }

  // --- one system: record sets, copies and what was made from what -----------------------------------------
  const recordsTable = (records) => table([
    { label: "Records", cell: (r) => [h("strong", {}, r.what), r.series ? h("div", { class: "muted small" }, `Series: ${r.series}`) : null] },
    { label: "Kept in", cell: (r) => [r.kept_in, h("div", { class: "muted small" }, `held by ${r.holder}`)] },
    { label: "Rule", cell: (r) => (r.rule ? `${r.rule} (${r.period})` : "No rule named") },
    { label: "Kept until", cell: (r) => [r.keep_until || "Not known", r.trigger ? h("div", { class: "muted small" }, `depends on: ${r.trigger}`) : null] },
    { label: "What that means today", cell: (r) => [tag(r.blocks ? "Blocks disposal" : "No longer blocks", r.blocks ? "medium" : "plain"), h("div", { class: "muted small" }, r.says)] },
  ], records, "No record set is listed for this system. That is not the same as none.");

  async function retentionBlock(assetId) {
    const page = await get(`/v1/retention/systems/${assetId}`);
    const outside = page.copies.filter((c) => c.outside);
    return h("div", { class: "card", id: "retention-block" }, h("h3", {}, "Records and retention"),
      h("p", { id: "retention-says" }, page.says),
      page.records.length ? lines(page.records.map((r) => r.says), "retention-lines") : null,
      h("p", { class: "muted small", id: "retention-outside" }, outside.length
        ? `${count(outside.length, "copy", "copies")} held by a vendor or an AI provider: ${list(outside.map((c) => `${c.what} (${c.holder})`))}.`
        : "No copy held by a vendor or an AI provider is recorded. That is not the same as none."),
      h("p", {}, h("a", { id: "retention-open", href: link(`/retention/system/${assetId}`) }, "Records, retention and copies for this system")));
  }

  async function viewSystem(id) {
    const page = await get(`/v1/retention/systems/${id}`);
    const rules = page.can_manage ? (await get("/v1/retention/rules")).rules : [];
    const replaced = await get(`/v1/retention/replacements/${id}`).catch(() => null);
    const base = `/v1/retention/systems/${id}`;
    // Nodes are numbered for the picture: a name is text and is never used as an identifier.
    const number = new Map(page.links.nodes.map((n, i) => [n.id, `n${i}`]));
    const shape = { system: "asset", source: "record", copy: "record", holder: "place" };
    const column = (title, kind) => ({ title, nodes: page.links.nodes.filter((n) => n.kind === kind).map((n) => ({ id: number.get(n.id), label: n.label, kind: shape[kind] })) });
    const picture = page.links.edges.length ? h("div", { class: "diagram", id: "copy-links" },
      h("div", { class: "graph-scroll" }, kit.viz.flow({
        columns: [column("This system", "system"), column("Kept in", "source"), column("Copies", "copy"), column("Held by", "holder")].filter((c) => c.nodes.length),
        edges: page.links.edges.map((e) => ({ from: number.get(e.from), to: number.get(e.to), label: e.label })),
        label: "What was made from what, and who holds each copy. The table below shows the same facts." })),
      h("p", { class: "muted small" }, "A picture of what a member typed. It shows nothing that nobody declared.")) : null;
    const label = (key) => (page.links.nodes.find((n) => n.id === key) || {}).label || "";

    let recordForm = null, copyForm = null;
    if (page.can_manage) {
      const what = text("record-what", 120), holder = text("record-holder", 120), series = text("record-series", 80), trigger = text("record-trigger", 160), until = date("record-until");
      const keptIn = h("input", { type: "text", id: "record-kept-in", maxlength: "120", autocomplete: "off", list: "kept-in-choices" });
      const rule = pick("record-rule", rules.map((r) => [r.id, `${r.name} (${r.period})`]), "No rule named");
      recordForm = h("div", { class: "card", id: "record-form" }, h("h3", {}, "List a record set"),
        h("p", { class: "muted small" }, "Name the item that holds the records the way its case names it, so that a disposal case can find it. Leaving the date out records that it is not known, and that blocks disposal too."),
        h("datalist", { id: "kept-in-choices" }, page.kept_in_choices.map((name) => h("option", { value: name }))),
        h("div", { class: "form-grid" }, field("record-what", "What the records are", what), field("record-kept-in", "Kept in", keptIn), field("record-holder", "Who holds them", holder),
          field("record-series", "Record series (optional)", series), field("record-rule", "Rule", rule), field("record-until", "Kept until (leave empty if not known)", until),
          field("record-trigger", "What the date depends on (optional)", trigger)),
        h("div", { class: "row" }, recorder("record-save", "Save the record set", true, () => filled({ what, kept_in: keptIn, holder, series, rule_id: rule, keep_until: until, depends_on: trigger }), `${base}/records`)));
      const cWhat = text("copy-what", 120), cHolder = text("copy-holder", 120), cSource = text("copy-source", 120), cVersion = text("copy-version", 60), cRun = text("copy-run", 60), cRef = text("copy-reference", 120), cUntil = date("copy-until");
      const relation = pick("copy-relation", [["derived_from", "Made from it"], ["replicated_to", "A copy sent somewhere"], ["restorable_from", "Can be restored from it"], ["held_by", "Held by someone else"]]);
      const kind = pick("copy-holder-kind", [["vendor", "A vendor"], ["ai_provider", "An AI provider"], ["inside", "Inside the organisation"]]);
      const proof = pick("copy-evidence", [["none", "Nothing yet"], ["contract_term", "A term of the contract"], ["holder_statement", "What its holder said"], ["system_report", "A report from its system"]]);
      copyForm = h("div", { class: "card", id: "copy-form" }, h("h3", {}, "Record a copy"),
        h("p", { class: "muted small" }, "An extract, an index, a transcript, a replica or a backup, and who holds it. A copy a vendor or an AI provider holds is shown on a disposal case and is never on its list."),
        h("div", { class: "form-grid" }, field("copy-what", "What the copy is", cWhat), field("copy-relation", "How it relates", relation), field("copy-source", "Made from (optional)", cSource),
          field("copy-version", "Version of the source (optional)", cVersion), field("copy-run", "The run that made it (optional)", cRun), field("copy-holder", "Who holds it", cHolder),
          field("copy-holder-kind", "What kind of holder", kind), field("copy-until", "Kept until (leave empty if not known)", cUntil), field("copy-evidence", "What that date rests on", proof),
          field("copy-reference", "Contract clause or ticket (optional)", cRef)),
        h("div", { class: "row" }, recorder("copy-save", "Save the copy", true, () => filled({ what: cWhat, relation, holder: cHolder, holder_kind: kind, evidence: proof, source: cSource, source_version: cVersion, run: cRun, until: cUntil, reference: cRef }), `${base}/copies`)));
    }
    const statement = (c) => {
      if (!page.can_manage) return null;
      const says = pick(`says-${c.id}`, [["deleted", "They said it was deleted"], ["retained", "They said they still keep it"], ["no_answer", "Asked, no answer"]]);
      says.setAttribute("aria-label", `What ${c.holder} said about ${c.what}`);
      const on = date(`said-on-${c.id}`);
      on.setAttribute("aria-label", "The day it was said or asked");
      return h("div", { class: "row statement-row" }, says, on, recorder(`statement-${c.id}`, "Record what they said", false, () => filled({ says, said_on: on }), `/v1/retention/copies/${c.id}/statements`));
    };
    return h("div", {},
      head(`Records and copies · ${page.asset.name}`, "What records this system leaves, how long they are kept and under which rule, and the copies of them that someone else holds.",
        [h("a", { href: link("/retention") }, "Retention rule set"), " · ", h("a", { href: link(`/asset/${id}`) }, "Open the record for this system")]),
      h("p", { class: "verdict", id: "system-says" }, page.says),
      h("p", { class: "muted small" }, page.note),
      h("h2", {}, "Record sets"), h("div", { id: "record-sets" }, recordsTable(page.records)), recordForm,
      page.leaves.length ? section("What its sources and its retirement case say it leaves behind", String(page.leaves.length), false, table([
        { label: "Item", cell: (x) => named(x.name) }, { label: "Holder", cell: (x) => x.holder || "Not known" }, { label: "Known from", cell: (x) => x.from },
      ], page.leaves, "Nothing listed.")) : null,
      h("h2", {}, "Copies"), picture,
      h("div", { id: "copies" }, table([
        { label: "Copy", cell: (c) => [h("strong", {}, c.what), h("div", { class: "muted small" }, `${c.relation_says} ${c.source || "this system"}${c.source_version ? ` · version ${c.source_version}` : ""}${c.run ? ` · run ${c.run}` : ""}`)] },
        { label: "Held by", cell: (c) => [c.holder, h("div", { class: "muted small" }, c.holder_says)] },
        { label: "Kept until", cell: (c) => c.until || "Not known" },
        { label: "What is on record", cell: (c) => [tag({ not_asked: "Not asked", stated_deleted: "Said deleted, not proved", retained: "Still kept", unresolved: "No answer" }[c.state], c.state === "retained" || c.state === "not_asked" ? "plain" : "medium"),
          h("div", { class: "muted small" }, c.says), statement(c)] },
      ], page.copies, "No copy is recorded. That is not the same as none.")),
      page.links.edges.length ? section("The links as a table", String(page.links.edges.length), false, table([
        { label: "From", cell: (e) => label(e.from) }, { label: "Link", cell: (e) => e.label }, { label: "To", cell: (e) => label(e.to) }, { label: "Detail", cell: (e) => e.detail || "" },
      ], page.links.edges, "No links.")) : null,
      copyForm,
      replaced ? h("div", { class: "card", id: "replacements" }, h("h3", {}, "What could take over from it"),
        replaced.recorded ? h("p", { id: "replaced-by" }, replaced.recorded.says) : null,
        replaced.suggestions.length ? h("ul", { class: "unknowns", id: "suggestions" }, replaced.suggestions.map((s) => h("li", {}, h("a", { href: link(`/asset/${s.id}`) }, named(s.name)), ` · ${s.because}`)))
          : h("p", { class: "muted" }, "Nothing on your systems list is close enough to suggest."),
        h("p", { class: "muted small" }, replaced.says)) : null);
  }

  // --- the disposition log --------------------------------------------------------------------------------
  async function viewLedger() {
    const page = await get("/v1/retention/ledger");
    const tone = { disposed: "ok", removed: "ok", held: "medium", recoverable: "medium", not_yet: "plain", kept: "medium", retention_passed: "plain", outside: "medium", preserve: "high", transferred: "plain" };
    return h("div", {},
      head("Disposition log", "What is kept, held, still recoverable and reported gone, across every retirement case, disposal case, record set and recorded copy.", h("a", { href: link("/reports") }, "Reports")),
      h("p", { id: "ledger-says" }, page.says),
      stampBlock(page.stamp),
      h("div", { class: "row", id: "ledger-counts" }, Object.entries(page.counts).filter(([, n]) => n).map(([key, n]) => tag(`${(page.rows.find((r) => r.disposition === key) || {}).disposition_says} · ${n}`, tone[key] === "ok" ? "plain" : tone[key]))),
      h("div", { id: "ledger" }, table([
        { label: "System", cell: (r) => named(r.system) },
        { label: "Case", cell: (r) => (r.case && r.console ? h("a", { href: link(r.console.slice(2)) }, r.case) : r.case || "") },
        { label: "Item", cell: (r) => r.item },
        { label: "Disposition", cell: (r) => r.disposition_says },
        { label: "Holder", cell: (r) => r.holder || "Not known" },
        { label: "Until", cell: (r) => r.until || "" },
        { label: "What is on record", cell: (r) => h("span", { class: "muted small" }, r.says) },
      ], page.rows, "Nothing is recorded yet.")),
      limitsBlock(page.limits),
      h("div", { class: "row no-print" }, kit.printButton("print-ledger"), save("download-ledger", "Download the disposition log (CSV)", page.filename, "text/csv", () => page.csv)));
  }

  // --- recipes and several systems at once -----------------------------------------------------------------
  async function viewRecipes() {
    const page = await get("/v1/retention/recipes");
    let form = null;
    if (page.can_manage && page.recipes.length) {
      const systems = (await get("/v1/agents", { limit: 200 })).agents.filter((a) => a.key);
      const recipe = pick("cohort-recipe", page.recipes.map((r) => [r.id, `${r.name} · from ${r.from_case}`]));
      const boxes = systems.map((a) => h("label", { class: "pick" }, h("input", { type: "checkbox", class: "cohort-system", value: a.id }), " ", named(a.display_name || a.key)));
      const key = `cohort-${Date.now().toString(36)}`;
      const result = h("div", { id: "cohort-result", role: "status" });
      form = h("div", { class: "card", id: "cohort-form" }, h("h3", {}, "Draft a case for several systems"),
        h("p", { class: "muted small" }, "Up to eight at a time. Each becomes its own draft with its own plan, and each waits for its own approval from someone else. Nothing is approved or handed off here."),
        field("cohort-recipe", "Recipe", recipe), h("div", { class: "picks", id: "cohort-systems" }, boxes),
        h("div", { class: "row" }, recorder("cohort-draft", "Draft the cases", false,
          () => ({ recipe_id: recipe.value, asset_ids: boxes.map((b) => b.querySelector("input")).filter((i) => i.checked).map((i) => i.value), operation_key: key }),
          "/v1/retention/cohorts", (made) => kit.fill(result, h("p", {}, made.says),
            made.drafted.length ? lines(made.drafted.map((d) => [h("a", { href: link(`/retirement/${d.id}`) }, `${d.case} · ${d.name}`), ` · ${d.says}`]), "cohort-drafted") : null,
            made.refused.length ? lines(made.refused.map((r) => `${r.name || "A system"}: ${r.reason}`), "cohort-refused") : null))),
        result);
    }
    return h("div", {},
      head("Recipes", page.says, h("a", { href: link("/requests") }, "Requests")),
      h("div", { id: "recipes" }, table([
        { label: "Recipe", cell: (r) => h("strong", {}, r.name) }, { label: "Reason it carries", cell: (r) => r.reason },
        { label: "Declared items", cell: (r) => (r.items.length ? list(r.items.map((i) => i.name)) : "None") },
        { label: "Saved", cell: (r) => `from ${r.from_case} by ${kit.actor(r.saved_by)} · ${day(r.saved_at)}` },
      ], page.recipes, "No recipe is saved. One is saved from a retirement case, under Recovery, replacement and recipe.")),
      form,
      page.cohorts.length ? section("Drafted from a recipe", String(page.cohorts.length), true, lines(page.cohorts.map((c) => `${when(c.at)} · ${c.recipe} · ${list(c.drafted)}${c.refused ? ` · ${c.refused} refused` : ""} · by ${kit.actor(c.drafted_by)}`), "cohorts")) : null);
  }

  // --- the kinds of thing a retirement case can hold -------------------------------------------------------
  async function viewKinds() {
    const page = await get("/v1/retention/kinds");
    const paths = { execution: "What runs", access: "What it can reach", data: "What it leaves behind" };
    return h("div", {},
      head("Kinds of thing a retirement case can hold", page.says, h("a", { href: link("/requests") }, "Requests")),
      h("div", { id: "kinds" }, table([
        { label: "Kind", cell: (k) => [h("strong", {}, k.name), k.added ? [" ", tag("Added", "plain")] : null, h("div", { class: "muted small mono" }, k.kind)] },
        { label: "Part of the case", cell: (k) => paths[k.path] || k.path },
        { label: "Its check", cell: (k) => k.check },
        { label: "What its administrator is asked", cell: (k) => k.asks },
        { label: "What counts", cell: (k) => k.evidence },
      ], page.kinds, "No kinds.")),
      h("div", { class: "card", id: "kinds-not-added" }, h("h3", {}, "Kinds that were not added, and why"),
        h("ul", { class: "unknowns" }, page.not_added.map((n) => h("li", {}, h("strong", {}, `${n.what}: `), n.why)))),
      h("div", { class: "row" }, save("download-kinds", "Download a sample file (CSV)", page.filename, "text/csv", () => page.sample_csv),
        h("span", { class: "muted small" }, `One line for each of the ${page.added.length} added kinds, to declare on a retirement case under its reports. Made in this browser.`)));
  }

  // --- recovery plan, restore drill, replacement and recipe for one retirement case -------------------------
  async function viewRecovery(id) {
    const [page, c] = await Promise.all([get(`/v1/retirements/${id}/recovery`), get(`/v1/retirements/${id}`)]);
    const base = `/v1/retirements/${id}`;
    const replaced = c.asset.id ? await get(`/v1/retention/replacements/${c.asset.id}`).catch(() => null) : null;
    let planForm = null, reviewForm = null, drillForm = null, replaceForm = null, recipeForm = null;
    if (page.can.write) {
      const summary = text("plan-summary", 400, page.plan && page.plan.summary), isolation = text("plan-isolation", 300, page.plan && page.plan.isolation), reapply = text("plan-reapply", 300, page.plan && page.plan.reapply);
      planForm = h("div", { class: "card", id: "plan-form" }, h("h3", {}, page.plan ? "Rewrite the recovery plan" : "Write the recovery plan"),
        h("p", { class: "muted small" }, "A rewritten plan is a draft again until someone else reviews it."),
        field("plan-summary", "What would be restored, and when", summary), field("plan-isolation", "Where it is restored, apart from service", isolation),
        field("plan-reapply", "How what was removed is removed again before release", reapply),
        h("div", { class: "row" }, recorder("plan-save", "Save the plan", true, () => filled({ summary, isolation, reapply }), `${base}/recovery-plan`)));
      const on = date("drill-on"), result = text("drill-result", 300), ref = text("drill-reference", 120);
      const apart = pick("drill-isolation", [["yes", "Yes"], ["no", "No"]]), again = pick("drill-reapplied", [["yes", "Yes"], ["no", "No"]]);
      drillForm = h("div", { class: "card", id: "drill-form" }, h("h3", {}, "Record a restore drill"),
        h("p", { class: "muted small" }, "A drill somebody ran elsewhere, as they report it. It is kept as entered and is never turned into evidence."),
        h("div", { class: "form-grid" }, field("drill-on", "The day it was run", on), field("drill-isolation", "Restored apart from service", apart),
          field("drill-reapplied", "What was removed was removed again before release", again), field("drill-result", "What happened", result), field("drill-reference", "Ticket or report (optional)", ref)),
        h("div", { class: "row" }, recorder("drill-save", "Record the drill", false, () => filled({ held_on: on, in_isolation: apart, dispositions_reapplied: again, result, reference: ref }), `${base}/recovery-drills`)));
      const name = text("replacement-name", 120), noteEl = text("replacement-note", 300);
      const from = pick("replacement-system", replaced ? replaced.suggestions.map((s) => [s.id, s.name]) : [], "Not a system in this workspace");
      from.addEventListener("change", () => { const chosen = replaced.suggestions.find((s) => s.id === from.value); if (chosen) name.value = chosen.name; });
      replaceForm = c.asset.id ? h("div", { class: "card", id: "replacement-form" }, h("h3", {}, "Record what replaced it"),
        h("div", { class: "form-grid" }, field("replacement-system", "A suggested system", from), field("replacement-name", "What replaced it", name), field("replacement-note", "Anything else (optional)", noteEl)),
        h("div", { class: "row" }, recorder("replacement-save", "Record the replacement", false, () => filled({ name, note: noteEl, asset_id: from }), `${base}/replacement`))) : null;
      const recipeName = text("recipe-name", 80);
      recipeForm = h("div", { class: "card", id: "recipe-form" }, h("h3", {}, "Save this case as a recipe"),
        h("p", { class: "muted small" }, "Keeps the reason and the declared items, to start the next case from. Approvals and reports are not carried over."),
        field("recipe-name", "Name of the recipe", recipeName),
        h("div", { class: "row" }, recorder("recipe-save", "Save as a recipe", false, () => ({ name: recipeName.value.trim(), case_id: id }), "/v1/retention/recipes",
          () => { location.hash = link("/retention/recipes"); })));
    }
    if (page.can.review && page.plan && !page.plan.review) {
      const why = text("review-note", 300);
      const decided = (decision) => () => filled({ decision, note: why });
      reviewForm = h("div", { class: "card", id: "review-form" }, h("h3", {}, "Review the recovery plan"),
        h("p", { class: "muted small" }, "The person who wrote a plan cannot review it."),
        field("review-note", "Why (needed to send it back)", why),
        h("div", { class: "row" }, recorder("plan-accept", "Accept the plan", false, decided("approve"), `${base}/recovery-plan/review`),
          recorder("plan-send-back", "Send it back", false, decided("reject"), `${base}/recovery-plan/review`)));
    }
    return h("div", {},
      head(`Recovery, replacement and recipe · ${c.number}`, `${c.asset.name || "A system"}. What would happen if a backup were restored, whether that was ever practised, and what took over.`,
        [here("/requests"), " · ", h("a", { href: link(`/retirement/${id}`) }, `Case ${c.number}`)]),
      h("p", { class: "muted small", id: "recovery-simulation" }, page.simulation),
      h("div", { class: `verdict${page.needed ? " medium" : ""}`, id: "recovery-standing" }, h("strong", {}, page.needed ? "A recovery plan is needed" : "No restore is expected"), page.standing),
      h("p", { id: "recovery-why" }, page.why),
      page.plan ? h("div", { class: "card", id: "recovery-plan" }, h("h3", {}, "The plan"),
        h("dl", { class: "doc-stamp" }, h("dt", {}, "What would be restored"), h("dd", {}, page.plan.summary), h("dt", {}, "Where, apart from service"), h("dd", {}, page.plan.isolation),
          h("dt", {}, "Removed again before release"), h("dd", {}, page.plan.reapply)),
        h("p", { class: "muted small" }, `Written by ${kit.actor(page.plan.written_by)} · ${when(page.plan.written_at)}`,
          page.plan.review ? ` · ${page.plan.review.decision === "approve" ? "accepted" : "sent back"} by ${page.plan.review.by_says} · ${when(page.plan.review.at)}${page.plan.review.note ? ` · ${page.plan.review.note}` : ""}` : " · not reviewed by anyone else yet")) : null,
      reviewForm, planForm,
      h("h2", {}, "Restore drills"),
      page.drills.length ? h("ul", { class: "unknowns", id: "drills" }, page.drills.map((d) => h("li", {}, tag(d.meets_the_rule ? "Met the rule, as entered" : "Did not meet the rule", d.meets_the_rule ? "plain" : "medium"), ` ${d.says}`)))
        : h("p", { class: "muted", id: "no-drills" }, "No restore drill is recorded."),
      drillForm,
      h("h2", {}, "What replaced it"),
      replaced ? h("div", { class: "card", id: "replacements" },
        replaced.recorded ? h("p", { id: "replaced-by" }, replaced.recorded.says) : h("p", { class: "muted" }, "Nothing is recorded as having replaced it."),
        replaced.suggestions.length ? h("ul", { class: "unknowns", id: "suggestions" }, replaced.suggestions.map((s) => h("li", {}, h("a", { href: link(`/asset/${s.id}`) }, named(s.name)), ` · ${s.because}`))) : null,
        h("p", { class: "muted small" }, replaced.says)) : null,
      replaceForm, recipeForm,
      h("p", {}, h("a", { href: link("/retention/recipes") }, "Open the recipes")));
  }

  kit.routes.push(
    [/^\/retention$/, viewRules, "reports", "retention"],
    [/^\/retention\/ledger$/, viewLedger, "reports", "retention-ledger"],
    [/^\/retention\/recipes$/, viewRecipes, "requests", "retention-recipes"],
    [/^\/retention\/kinds$/, viewKinds, "requests", "retention-kinds"],
    [/^\/retention\/system\/(agt_[0-9a-f]{20})$/, viewSystem, "inventory", "retention-system"],
    [/^\/retention\/record\/(ret_[0-9a-f]{20})$/, viewRecordDocument, "requests", "retirement-record"],
    [/^\/retention\/recovery\/(ret_[0-9a-f]{20})$/, viewRecovery, "requests", "retirement-recovery"],
    [/^\/retention\/proof\/(dst_[0-9a-f]{20})$/, viewProof, "requests", "destruction-proof"]);

  // What records a system leaves, offered to any screen that shows one system, and placed on its own record.
  kit.provide("retention", (assetId) => retentionBlock(assetId));
  kit.extend("asset.end", ({ id }) => (id ? retentionBlock(id) : null));

  // Ways in. Reports holds the disposition log, which is an output. The retention rule set is a rule set, so it is
  // reached from Obligations; the kinds and the recipes belong to retirement cases.
  kit.extend("reports.end", () => h("div", { class: "card", id: "retention-links" }, h("h3", {}, "Retention and disposal"),
    h("ul", { class: "unknowns" },
      h("li", {}, h("a", { href: link("/retention/ledger") }, "Disposition log"), " · what is kept, held, still recoverable and reported gone, across every case. Prints, and exports as CSV."))));
  // On each page of Obligations, since a role opens the one it may read: rule sets for compliance, operation rules for IT.
  const rulesLink = () => h("p", { class: "muted small", id: "retention-rules-link" },
    h("a", { href: link("/retention") }, "Retention rule set"), " · how long each kind of record is kept, as this workspace wrote it down.");
  kit.extend("obligations.end", rulesLink);
  kit.extend("rules.end", rulesLink);
  kit.extend("requests.end", () => h("p", { class: "muted small", id: "recipe-links" },
    h("a", { href: link("/retention/recipes") }, "Recipes"), " start a retirement case for several systems from one that was already worked. ",
    h("a", { href: link("/retention/kinds") }, "Kinds of thing a case can hold"), "."));

  kit.contribute("glossary", () => GLOSSARY.map(([term, means]) => ({ term, means })));
}
