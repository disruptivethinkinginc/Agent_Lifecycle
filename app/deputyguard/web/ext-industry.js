// DeputyGuard console: gap package "industry".
//
// A workspace that fits the kind of organisation it belongs to: one question about what it is, more samples to
// look at, a statement of what the workspace covers and what it leaves out, and the risk assessment a person
// records on a healthcare incident. Rule sets are synthetic examples and nothing here is a legal conclusion.
//
// A package reads with kit.get and writes with kit.send, which opens only for a path listed in WRITES below.
// It reaches no network itself, keeps nothing in the browser and renders every imported string as text.

// The paths this package's own records are written through. Each is a record of this workspace and nothing else.
// The kind of organisation is a workspace setting and is stored through the settings path package "base" lists.
export const WRITES = [/^\/v1\/boundary$/, /^\/v1\/incidents\/inc_[0-9a-f]{20}\/assessment$/];

// The samples this package adds, by the start of their sign-in keys, in the order they are offered.
const SAMPLES = [
  ["studio-", "Small business or studio", "A design studio of 25 people on the Free plan: a chat assistant, a meeting note taker and three small automations."],
  ["adv-", "Investment adviser", "Note takers and email assistants run by service providers, client information, and one provider incident with two clocks."],
  ["clinic-", "Healthcare provider", "A clinic group: a referral assistant run by a vendor, and one incident from its discovery to a recorded risk assessment."],
  ["util-", "Electric utility", "Corporate assistants in scope, and a control centre that is deliberately left out and shown as not assessed."],
];
// Screens that carry one sentence where a kind of organisation reads a word differently.
const NOTE_PLACES = ["exam", "reports", "deadlines", "inventory", "matters", "matter", "retirement", "destruction", "incident", "sources"];
const STATE_TAG = { in_scope: "plain", out_by_choice: "medium", no_source: "unknown" };

export function install(kit) {
  const { h, tag } = kit;

  // One read of each page per screen drawn: several blocks on a screen share it.
  const seen = { ticket: null, pages: {} };
  const once = (name, load) => {
    if (seen.ticket !== kit.state.ticket) { seen.ticket = kit.state.ticket; seen.pages = {}; }
    if (!seen.pages[name]) seen.pages[name] = load().catch(() => null);
    return seen.pages[name];
  };
  const organisation = () => once("organisation", () => kit.get("/v1/organisation"));
  const boundary = () => once("boundary", () => kit.get("/v1/boundary"));
  const article = (label) => `${/^[aeiou]/i.test(label) ? "an" : "a"} ${label.toLowerCase()}`;

  // --- what kind of organisation this is (G-118) ---------------------------------------------------

  // The question, asked of the person who can answer it. Nothing is chosen beforehand.
  function askCard(page, where) {
    const choices = page.kinds.map((k) => h("label", { class: "kind-choice", for: `org-kind-${where}-${k.kind}` },
      h("input", { type: "radio", name: `org-kind-${where}`, id: `org-kind-${where}-${k.kind}`, value: k.kind }),
      h("span", {}, h("strong", {}, k.label), h("span", { class: "muted small" }, ` ${k.about}`))));
    const chosen = () => {
      const picked = choices.map((c) => c.querySelector("input")).find((input) => input.checked);
      if (!picked) throw new Error("choose one of the kinds first.");
      return { org_kind: picked.value };
    };
    return h("section", { class: "card org-ask", id: "org-kind-ask" },
      h("h2", {}, "What kind of organisation is this?"),
      h("p", { class: "muted" }, "Asked once. Your answer picks the words used here, the example rule set that is pointed at and the sample to look at. It switches nothing on, and you can change it in Settings."),
      h("fieldset", { class: "kind-choices" }, h("legend", { class: "sr-only" }, "Kind of organisation"), choices),
      h("div", { class: "row" }, kit.recorder("org-kind-save", "Save", true, chosen, "/v1/settings")));
  }

  function practiceNote(page) {
    if (!page.practice) return null;
    return h("div", { class: `card practice-note${page.practice.differs ? " differs" : ""}`, id: "practice-note" },
      h("p", {}, tag("Practice data", "medium"), " ", page.practice.says));
  }

  // What was answered, and what follows from it: the rule set pointed at and the sample to look at.
  function kindLine(page) {
    if (!page.kind) {
      return h("p", { class: "muted small org-line", id: "org-kind" }, "Nobody has said what kind of organisation this workspace belongs to. The IT operator can, on the Workbench or in Settings.");
    }
    const rules = page.rule_set;
    const first = page.sample ? (page.sample.sign_ins.find((s) => s.role === kit.role()) || page.sample.sign_ins[0]) : null;
    return h("p", { class: "org-line", id: "org-kind" },
      tag(page.label, "plain"), " ",
      page.workspace.synthetic ? "This sample is set up as that kind of organisation." : "This workspace is set up as that kind of organisation.",
      rules ? ` Example rule set for it: ${rules.title.replace(/^Example pack: /, "")}, ${rules.state === "switched_on" ? "switched on by counsel" : "not switched on"}.` : " No example rule set is written for it, and none is needed for the inventory.",
      first ? [" ", h("a", { id: "org-sample", href: `#/today?as=${first.key}` }, `See the ${page.sample.label.replace(/ \(.*\)$/, "")} sample`), "."] : null,
      page.can_change ? [" ", h("a", { id: "org-change", href: kit.link("/sources") }, "Change in Settings"), "."] : null);
  }

  kit.extend("today.top", async () => {
    const page = await organisation();
    if (!page) return null;
    const scope = await boundary();
    const out = scope ? scope.parts.filter((p) => p.state !== "in_scope") : [];
    return [practiceNote(page), page.asked ? askCard(page, "today") : kindLine(page),
      out.length ? h("p", { class: "muted small scope-line", id: "today-scope" }, `Not assessed here: ${out.map((p) => `${p.label} (${p.state === "no_source" ? "no source connected" : "left out by choice"})`).join(", ")}. `,
        h("a", { href: kit.link("/inventory/coverage") }, "See what this workspace covers"), ".") : null];
  });
  kit.extend("add.top", async () => {
    const page = await organisation();
    return page ? [practiceNote(page), page.asked ? askCard(page, "add") : null,
      page.sample_files ? h("p", { class: "kind-note", id: "kind-files" }, tag(page.label, "plain"), " ", page.sample_files.says) : null] : null;
  });

  // One sentence on a screen where this kind of organisation reads a word differently.
  for (const place of NOTE_PLACES) {
    kit.extend(`${place}.top`, async () => {
      const page = await organisation();
      return page && page.notes[place] ? h("p", { class: "kind-note", id: `kind-note-${place}` }, tag(page.label, "plain"), " ", page.notes[place]) : null;
    });
  }

  // On the rule sets screen: which example was written for this kind, and whether the profile agrees.
  kit.extend("obligations.top", async () => {
    const page = await organisation();
    if (!page || !page.kind) return null;
    const rules = page.rule_set;
    return h("div", { class: "card rule-pointer", id: "rule-set-pointer" },
      h("p", {}, `At set-up this workspace was said to be ${article(page.label)}. `,
        rules ? `The example rule set written for that is "${rules.title}". ${rules.says}` : "No example rule set is written for that kind of organisation."),
      page.profile_differs ? h("p", { class: "warning" }, "The profile on this page names a different kind of organisation from the one given at set-up. One of the two is out of date: correct whichever is wrong.") : null);
  });

  // Settings: the answer, and changing it.
  kit.extend("sources.end", async () => {
    const page = await organisation();
    if (!page) return null;
    const pick = h("select", { id: "org-kind-pick" }, h("option", { value: "" }, "Choose a kind of organisation"),
      page.kinds.map((k) => h("option", { value: k.kind, selected: k.kind === page.kind }, k.label)));
    return h("section", { class: "card", id: "org-kind-settings" },
      h("h2", {}, "Kind of organisation"),
      h("p", {}, page.kind ? `This workspace is set up as ${article(page.label)}. ` : "Nobody has said what kind of organisation this workspace belongs to. ", page.says),
      page.recorded ? h("p", { class: "muted small" }, kit.recordedLine(page.recorded, "Answered")) : null,
      page.practice ? h("p", { class: "muted small" }, page.practice.says) : null,
      page.can_change ? h("div", { class: "row" }, kit.field("org-kind-pick", "Kind of organisation", pick),
        kit.recorder("org-kind-change", "Save kind", false, () => {
          if (!pick.value) throw new Error("choose one of the kinds first.");
          return { org_kind: pick.value };
        }, "/v1/settings")) : null);
  });

  // --- what this workspace covers (G-122, G-125) ---------------------------------------------------

  const partsTable = (page) => kit.table([
    { label: "Part", cell: (p) => h("span", {}, h("strong", {}, kit.named(p.label)), h("span", { class: "muted small" }, ` · ${p.kind_words}`)) },
    { label: "Stated as", cell: (p) => [tag(p.state_words, STATE_TAG[p.state]), p.note ? h("div", { class: "muted small" }, p.note) : null] },
    { label: "Systems in it", cell: (p) => (p.systems.length ? p.systems.map((s, i) => [i ? ", " : "", h("a", { href: kit.link(`/asset/${s.id}`) }, kit.named(s.name))]) : h("span", { class: "muted" }, "None listed")) },
    { label: "Stated by", cell: (p) => h("span", { class: "small" }, kit.recordedLine(p.recorded, "Stated"), p.revision > 1 ? ` Revision ${p.revision}.` : "") },
  ], page.parts, "Nobody has stated what this workspace covers.");

  function boundaryCard(page, id) {
    if (!page || (!page.parts.length && !page.can_change)) return null;
    const out = page.parts.filter((p) => p.state !== "in_scope");
    return h("section", { class: "card boundary", id },
      h("h2", {}, "What this workspace covers"),
      h("p", {}, page.says),
      partsTable(page),
      out.length ? h("ul", { class: "boundary-says small" }, out.map((p) => h("li", {}, h("strong", {}, `${p.label}: `), p.says))) : null,
      page.can_change ? h("p", { class: "muted small" }, h("a", { href: kit.link("/sources") }, "State a line of business or a zone in Settings"), ".") : null);
  }
  kit.extend("inventory.end", async ({ node, args }) => {
    const page = await boundary();
    // In the list itself: a system inside a part that is left out says so beside its name.
    for (const [assetId, mine] of Object.entries(page ? page.assets : {})) {
      for (const anchor of node.querySelectorAll(`a[href*="/asset/${assetId}"]`)) {
        if (anchor.closest("table.inv")) continue;        // the systems table says it itself, and keeps it when it is redrawn
        anchor.after(" ", tag(mine.state === "no_source" ? "Not assessed: no source connected" : "Not assessed, by choice", STATE_TAG[mine.state]));
      }
    }
    // The table of sources and parts is shown once in Inventory, on its Coverage page.
    return args[0] === "coverage" ? boundaryCard(page, "boundary") : null;
  });
  // On Reports and in Settings the parts are one line, with the way to the table that lists them.
  function boundaryLine(page, id) {
    if (!page || !page.parts.length) return null;
    const out = page.parts.filter((p) => p.state !== "in_scope");
    return h("p", { class: "scope-line", id }, `${kit.count(page.parts.length, "part")} of the organisation stated, `,
      out.length ? `${out.length} not assessed: ${out.map((p) => p.label).join(", ")}. ` : "all in scope. ",
      h("a", { href: kit.link("/inventory/coverage") }, "See what this workspace covers"), ".");
  }
  kit.extend("reports.top", async () => boundaryLine(await boundary(), "boundary"));
  // On a review: the scope sentence, so that a line nobody assessed is never read as covered.
  kit.extend("exam.top", async () => {
    const page = await boundary();
    if (!page || !page.parts.length) return null;
    const inside = page.parts.filter((p) => p.state === "in_scope").map((p) => p.label);
    const out = page.parts.filter((p) => p.state !== "in_scope");
    return h("p", { class: "kind-note", id: "exam-scope" }, h("strong", {}, "Scope of this workspace. "),
      inside.length ? `In scope: ${inside.join(", ")}. ` : "",
      out.length ? `${out.map((p) => `${p.label}: ${p.state_words.toLowerCase()}`).join(". ")}. A part that is not assessed is not part of this review and is never counted as clear.` : "");
  });
  // On a system inside a part that is left out: said at the top, in the state's own words.
  kit.extend("asset.top", async ({ id }) => {
    const page = await boundary();
    const mine = page ? page.assets[id] : null;
    return mine ? h("div", { class: "card out-of-scope", id: "asset-boundary" }, h("p", {}, tag(mine.state === "no_source" ? "Not assessed: no source connected" : "Not assessed, by choice", STATE_TAG[mine.state]), " ", mine.says)) : null;
  });
  // Settings: stating a part.
  kit.extend("sources.end", async () => {
    const page = await boundary();
    if (!page || !page.can_change) return null;
    const systems = await kit.get("/v1/agents", { limit: 200 }).then((p) => p.agents).catch(() => []);
    const kind = h("select", { id: "boundary-kind" }, page.kinds.map((k) => h("option", { value: k.kind }, k.words)));
    const label = h("input", { type: "text", id: "boundary-label", maxlength: "80" });
    const stateOf = h("select", { id: "boundary-state" }, page.states.map((s) => h("option", { value: s.state }, s.words)));
    const note = h("input", { type: "text", id: "boundary-note", maxlength: "300" });
    const boxes = systems.map((a) => h("label", { class: "kind-choice", for: `boundary-in-${a.id}` },
      h("input", { type: "checkbox", id: `boundary-in-${a.id}`, value: a.id }), h("span", {}, kit.named(a.display_name || a.key || "Unnamed system"))));
    return h("section", { class: "card", id: "boundary-edit" },
      h("h2", {}, "What this workspace covers"),
      h("p", { class: "muted" }, "State each line of business or zone once: in scope, left out by choice, or not assessed because no source is connected. A part that is left out is shown as not assessed everywhere. It is never shown as clear."),
      boundaryLine(page, "boundary-stated"),
      h("h3", {}, "State a part"),
      h("div", { class: "row" }, kit.field("boundary-kind", "It is a", kind), kit.field("boundary-label", "Called", label), kit.field("boundary-state", "It is", stateOf)),
      kit.field("boundary-note", "Why, in a sentence (optional)", note),
      boxes.length ? h("fieldset", { class: "kind-choices" }, h("legend", {}, "Systems that sit in it (optional)"), boxes) : null,
      h("div", { class: "row" }, kit.recorder("boundary-save", "Save this part", false, () => ({
        kind: kind.value, label: label.value, state: stateOf.value, note: note.value || null,
        asset_ids: boxes.map((b) => b.querySelector("input")).filter((input) => input.checked).map((input) => input.value),
      }), "/v1/boundary")));
  });

  // --- the risk assessment of a healthcare incident (G-124) ----------------------------------------

  kit.extend("incident.end", async ({ id }) => {
    const page = await kit.get(`/v1/incidents/${id}/assessment`).catch(() => null);
    if (!page || !page.applies) return null;
    const done = page.revision > 0;
    const inputs = page.factors.map((f) => ({
      factor: f.factor,
      finding: h("textarea", { id: `factor-${f.factor}`, rows: "2", maxlength: "300" }, f.finding || ""),
      weight: h("select", { id: `weight-${f.factor}` }, page.weights.map((w) => h("option", { value: w.weight, selected: (f.weight || "not_known") === w.weight }, w.words))),
    }));
    const reading = h("select", { id: "assess-reading" }, page.readings.map((r) => h("option", { value: r.reading, selected: (page.reading || "not_concluded") === r.reading }, r.words)));
    const kept = h("input", { type: "text", id: "assess-kept", maxlength: "160", value: page.kept_in || "" });
    const to = h("input", { type: "text", id: "disclosure-to", maxlength: "120" });
    const on = h("input", { type: "date", id: "disclosure-on" });
    const purpose = h("input", { type: "text", id: "disclosure-purpose", maxlength: "160" });
    const people = h("input", { type: "number", id: "disclosure-people", min: "0" });
    return h("section", { class: "card assessment", id: "assessment" },
      h("h2", {}, "Risk assessment"),
      h("p", {}, page.says),
      done ? [
        h("div", { id: "assessment-factors" }, kit.table([
          { label: "Factor", cell: (f) => f.asks },
          { label: "What was found", cell: (f) => f.finding },
          { label: "Which way it points", cell: (f) => tag(f.weight_words, f.weight === "not_known" ? "unknown" : "plain") },
        ], page.factors)),
        h("p", { id: "assessment-reading" }, h("strong", {}, `${page.reading_words}. `), `The full assessment is kept in: ${page.kept_in}.`),
        h("p", { class: "muted small" }, kit.recordedLine(page.recorded), page.revision > 1 ? ` Revision ${page.revision}; the earlier ones are kept.` : ""),
        h("h3", {}, "Disclosures to account for"),
        h("div", { id: "assessment-disclosures" }, kit.table([
          { label: "To", cell: (d) => d.to }, { label: "On", cell: (d) => d.on }, { label: "What for", cell: (d) => d.purpose },
          { label: "People", num: true, cell: (d) => String(d.people) },
        ], page.disclosures, "None listed.")),
        h("p", { class: "muted small" }, "Numbers of people only. This is a working list. The accounting of disclosures itself lives in your records system."),
        page.history.length > 1 ? h("details", { class: "evidence" }, h("summary", {}, `Earlier revisions (${page.history.length - 1})`),
          h("ul", {}, page.history.slice(0, -1).map((r) => h("li", {}, `Revision ${r.revision}: ${r.reading_words}. `, kit.recordedLine(r.recorded))))) : null,
      ] : h("p", { class: "empty" }, "No risk assessment has been recorded for this incident."),
      page.can_record ? h("details", { class: "assess-form", id: "assess-form", open: !done },
        h("summary", {}, done ? "Record a new revision" : "Record the assessment"),
        inputs.map((row, i) => h("div", { class: "factor-row" },
          kit.field(`factor-${row.factor}`, page.factors[i].asks, row.finding),
          kit.field(`weight-${row.factor}`, "Which way it points", row.weight))),
        kit.field("assess-reading", "Your reading of the four factors", reading),
        kit.field("assess-kept", "Where the full assessment is kept", kept),
        h("fieldset", { class: "kind-choices" }, h("legend", {}, "Add a disclosure to account for (optional)"),
          h("div", { class: "row" }, kit.field("disclosure-to", "Who received it", to), kit.field("disclosure-on", "On", on),
            kit.field("disclosure-purpose", "What for", purpose), kit.field("disclosure-people", "People", people))),
        h("div", { class: "row" }, kit.recorder("assess-save", "Record assessment", true, () => ({
          expected_revision: page.revision,
          factors: inputs.map((row) => ({ factor: row.factor, finding: row.finding.value, weight: row.weight.value })),
          reading: reading.value, kept_in: kept.value,
          disclosures: [...page.disclosures, ...(to.value ? [{ to: to.value, on: on.value, purpose: purpose.value, people: Number(people.value || 0) }] : [])],
        }), `/v1/incidents/${id}/assessment`))) : null);
  });

  // --- more samples on the first screen (G-120, G-123 to G-125) ------------------------------------

  kit.extend("welcome.end", async () => {
    const found = await kit.get("/v1/stand-ins").then((page) => page.stand_ins.filter((s) => s.kind === "sample")).catch(() => []);
    const cards = SAMPLES.map(([prefix, kind, about]) => {
      const who = found.filter((s) => s.key.startsWith(prefix));
      if (!who.length) return null;
      return h("div", { class: "card kind-sample" },
        h("h4", {}, kind), h("p", { class: "muted small" }, `${who[0].workspace.replace(/ \(.*\)$/, "")}. ${about}`),
        h("div", { class: "kind-as" }, who.map((s) => h("a", { class: "next quiet", href: `#/today?as=${s.key}` }, s.label))));
    }).filter(Boolean);
    if (!cards.length) return null;
    return h("div", { class: "card kind-samples", id: "kind-samples" },
      h("div", { class: "row" }, h("h3", {}, "A sample for your kind of organisation"), tag("Samples", "plain")),
      h("p", { class: "muted small" }, "Each is an invented organisation, read-only, opened as the role you choose. A workspace of your own asks what kind of organisation it is, once, and starts empty."),
      h("div", { class: "kind-grid" }, cards));
  });

  // --- what this package hands the others ----------------------------------------------------------

  kit.provide("orgKind", async () => {
    const page = await kit.get("/v1/organisation").catch(() => null);
    return page && page.kind ? { kind: page.kind, label: page.label, words: page.words, notes: page.notes } : null;
  });
  kit.contribute("glossary", async () => {
    const page = await kit.get("/v1/organisation").catch(() => null);
    const general = [
      { term: "Kind of organisation", means: "What the person who set the workspace up said it is. It picks the words used, the example rule set pointed at and the sample to look at. It switches nothing on." },
      { term: "In scope", means: "This workspace is given lists and exports for that part of the organisation." },
      { term: "Not assessed, by choice", means: "A part of the organisation somebody decided to leave out. Nothing is read from it. It is a limit of what is known here, never a finding that the part is clear." },
      { term: "Not assessed: no source connected", means: "A part of the organisation nothing has been added for, so nothing is known about it here." },
      { term: "Practice data", means: "Invented systems loaded by a command on this computer so that a team can practise. They are not the organisation's own." },
      { term: "Risk assessment (healthcare incident)", means: "Four factors a named person writes down, with that person's own report. DeputyGuard weighs nothing and concludes nothing." },
      { term: "Example state clock", means: "An invented state rule shown beside the federal example. It is no state's actual rule." },
    ];
    if (!page || !page.kind) return general;
    const own = { hold: "Hold", disposal: "Disposal", retention: "How long something is kept", series: "Kind of record", provider: "Vendor", customer: "Customer", records: "Records" };
    const mine = Object.entries(own).filter(([key, plain]) => page.words[key] && page.words[key].toLowerCase() !== plain.toLowerCase())
      .map(([key, plain]) => ({ term: kit.cap(page.words[key]), means: `For ${article(page.label)}: what this product elsewhere calls "${plain.toLowerCase()}".` }));
    return [...general, ...mine];
  });
  kit.contribute("brief", async () => {
    const page = await kit.get("/v1/boundary").catch(() => null);
    return page ? page.parts.filter((p) => p.state !== "in_scope").map((p) => ({ part: "limit", text: `${p.label}: ${p.state_words.toLowerCase()}. It is not counted as clear.` })) : [];
  });
}
