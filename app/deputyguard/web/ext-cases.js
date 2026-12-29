// DeputyGuard console: gap package "cases".
//
// Out-of-service, retirement and disposal cases, access requests, and what records a system leaves.
//
// A package reads with kit.get and writes with kit.send, which opens only for a path listed in WRITES below.
// It reaches no network itself, keeps nothing in the browser and renders every imported string as text.

// The paths this package's own records are written through. Each is a record of this workspace and nothing else.
export const WRITES = [
  /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/assignments$/,
  /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/tasks\/all$/,
  /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/reports$/,
  /^\/v1\/quarantines\/qtn_[0-9a-f]{20}\/rechecks\/sources$/,
  /^\/v1\/assets\/agt_[0-9a-f]{20}\/hold-questions$/,
  /^\/v1\/hold-questions\/hqn_[0-9a-f]{20}\/answer$/,
  /^\/v1\/findings\/fnd_[0-9a-f]{20}\/refusal$/,
  /^\/v1\/assets\/agt_[0-9a-f]{20}\/deployment-cases$/,
  /^\/v1\/operation-rules$/,
  /^\/v1\/operation-rules\/opr_[0-9a-f]{20}\/withdrawal$/,
  /^\/v1\/access-requests\/req_[0-9a-f]{20}\/put-in-place$/,
  /^\/v1\/access-requests\/req_[0-9a-f]{20}\/renewal$/,
];

const PATH = /^\/#(\/[a-z]+(?:\/[a-z]+)?(?:\/[a-z]+_[0-9a-f]{20})?)$/;
const CASE_PAGE = { quarantine: "quarantine", retirement: "retirement", destruction: "destruction" };
const HOW = {
  system: "Read from the system itself (a scripted connection in this build)", file: "From an uploaded file", person: "Entered by a person, not verified",
  asked: "Asked, not confirmed", open: "Not confirmed", unknown: "Not known",
};
const ANSWERS = [["capture_first", "Capture first, then this may go ahead"], ["may_proceed", "This may go ahead"], ["do_not_proceed", "Do not start this"]];
const WATCH = { nothing_new: ["Nothing new", "ok"], changed: ["Something changed", "high"], blind: ["Cannot see everything", "medium"], not_watched: ["Not watched", "plain"] };
const REQUEST_TABS = "waiting|access|service|retirement|disposal";

export function install(kit) {
  const { h } = kit;
  const screen = (value) => { const m = typeof value === "string" ? PATH.exec(value) : null; return m ? kit.link(m[1]) : null; };
  const to = (value, words) => { const href = screen(value); return href ? h("a", { href }, words) : words; };
  const read = (path) => kit.get(path).catch(() => null);
  const lines = (items, id) => h("ul", { class: "unknowns", id: id || null }, items.map((x) => h("li", {}, x)));
  const text = (id, max) => h("input", { type: "text", id, maxlength: String(max), autocomplete: "off" });
  const newKey = () => `console-${Array.from(crypto.getRandomValues(new Uint8Array(10)), (b) => b.toString(16).padStart(2, "0")).join("")}`;
  const pairs = (id, rows) => h("dl", { class: "kv", id }, rows.filter((row) => row && row[1] !== null && row[1] !== undefined && row[1] !== "").map(([term, value]) => [h("dt", {}, term), h("dd", {}, value)]));

  // --- how a check's result is known: the shared scale if a package offers it, the same words if not ---
  kit.provide("howKnown", async (basis) => {
    if (!basis) return null;
    const shared = await kit.slot("basis", basis);
    if (shared) return shared;
    return h("span", { class: "how-known" }, HOW[basis.basis] || HOW.unknown,
      basis.source ? ` · ${basis.source}` : "", basis.at ? ` · ${kit.when(basis.at)}` : "", basis.file ? ` · file ${basis.file}` : "");
  });

  // --- G-063: holds on the systems this one is connected to, one line each and never a matter's title ---
  kit.provide("holdsNear", async (assetId) => {
    const page = await read(`/v1/assets/${assetId}/holds-near`);
    if (!page || !page.near.length) return null;
    return h("div", { class: "verdict hold", id: "holds-near" },
      h("strong", {}, "Holds on connected systems"),
      lines(page.near.map((n) => n.says)),
      h("span", { class: "muted small" }, page.says));
  });

  // --- G-062: what to do first while a hold stands, IT's question to counsel and counsel's answer ---
  kit.provide("holdGuidance", async (assetId) => {
    const g = await read(`/v1/assets/${assetId}/hold-guidance`);
    if (!g || !(g.held || g.questions.length)) return null;
    const asked = g.questions.map((q, i) => {
      const a = q.answer;
      let form = null;
      if (g.can.answer) {
        const decision = h("select", { id: `hold-decision-${i}` }, ANSWERS.map(([value, label]) => h("option", { value }, label)));
        const said = text(`hold-answer-text-${i}`, 400);
        form = h("div", { class: "stack hold-answer-form" },
          kit.field(`hold-decision-${i}`, a ? "A later answer (the earlier one is kept)" : "Counsel's answer", decision),
          kit.field(`hold-answer-text-${i}`, "In a sentence or two: what to capture, or why not", said),
          h("div", { class: "row" }, kit.recorder(`hold-answer-${i}`, "Record counsel's answer", false, () => ({ decision: decision.value, text: said.value }), `/v1/hold-questions/${q.id}/answer`)));
      }
      return h("li", { class: "hold-question" }, h("strong", {}, q.question), q.proposed ? h("div", {}, `IT proposes: ${q.proposed}`) : null,
        h("div", { class: "muted small" }, `Asked by ${q.asked_by_says}, ${kit.when(q.asked_at)}.`),
        a ? h("div", { class: "hold-answer" }, h("strong", {}, `${a.decision_says}. `), a.text,
          h("div", { class: "muted small" }, `Answered by ${a.by_says}, ${kit.when(a.at)}. This is counsel's instruction as recorded here. DeputyGuard draws no legal conclusion.`))
          : h("div", { class: "hold-answer none" }, "No answer is recorded yet. Until there is one, do not start a step that switches something off or takes access away."),
        form);
    });
    let ask = null;
    if (g.can.ask) {
      const question = text("hold-question", 400);
      const proposed = text("hold-proposed", 400);
      ask = h("div", { class: "stack", id: "hold-ask" },
        kit.field("hold-question", "Your question to counsel about this system", question),
        kit.field("hold-proposed", "What IT proposes to do, and when (optional)", proposed),
        h("div", { class: "row" }, kit.recorder("ask-counsel", "Record the question for counsel", false, () => {
          const payload = { question: question.value };
          if (proposed.value.trim()) payload.proposed = proposed.value;
          return payload;
        }, `/v1/assets/${assetId}/hold-questions`), h("span", { class: "muted small" }, "Nothing is sent: counsel reads it here.")));
    }
    return h("div", { class: "card hold-guidance", id: "hold-guidance" },
      h("h3", {}, g.held ? "While this hold stands" : "Questions to counsel about this system"),
      h("p", {}, g.says),
      g.held ? [h("h4", {}, "Capture first"), lines(g.capture_first, "capture-first"),
        h("p", { id: "vendor-warning" }, h("strong", {}, "Before an account or a subscription is switched off: "), g.vendor_warning),
        h("p", { class: "muted small" }, g.steps_note)] : null,
      h("h4", {}, "IT's questions and counsel's answers"),
      asked.length ? h("ul", { class: "unknowns", id: "hold-questions" }, asked) : h("p", { class: "muted", id: "hold-questions" }, "No question has been recorded."),
      ask);
  });

  // --- G-110: what changed on a case that is still open, and when fresh reports are next due ---
  kit.provide("caseWatch", (c) => {
    const w = c.watch;
    if (!w) return null;
    const [label, tone] = WATCH[w.state] || [kit.cap(kit.words(w.state)), "plain"];
    const found = [...(w.new_paths || []), ...(w.changed || []), ...(w.gone || [])].map((x) => x.says || x.label || x.name).filter(Boolean);
    const cadence = w.cadence;
    return h("div", { class: "card", id: "case-watch" },
      h("h3", {}, "Still watching"),
      h("p", {}, kit.tag(label, tone), " ", w.says),
      found.length ? lines(found, "watch-found") : null,
      (w.blind || []).length ? [h("h4", {}, "Cannot be seen from here"), lines(w.blind.map((x) => (typeof x === "string" ? x : x.says || x.label || "")))] : null,
      (w.coverage || []).length ? [h("h4", {}, "What this watch covers, and what it does not"), lines(w.coverage.map((x) => x.says), "watch-coverage")] : null,
      cadence ? h("p", { class: "muted small", id: "watch-cadence" },
        `${cadence.name ? `${cadence.name}: ` : ""}fresh reports every ${kit.count(cadence.recheck_every_days, "day")}.`,
        cadence.last_report_at ? ` Last report ${kit.when(cadence.last_report_at)}.` : " No report yet.",
        cadence.next_recheck_on ? ` Next due ${cadence.next_recheck_on}${cadence.due ? ", which has passed" : ""}.` : "",
        " No timer acts when a date passes: a person asks.") : null);
  });

  // --- G-111: every case on one system, read together ---
  const joined = async (assetId) => {
    const page = await read(`/v1/assets/${assetId}/cases`);
    if (!page || !page.cases.length) return null;
    return h("section", { class: "card", id: "cases-joined" },
      h("h2", {}, "Cases on this system, read together"),
      h("p", { id: "joined-stage" }, page.stage_says),
      page.checkpoint ? h("p", { id: "joined-checkpoint" }, page.checkpoint.says) : null,
      page.disagreements.length ? h("div", { class: "verdict high", id: "joined-disagreements" }, h("strong", {}, "These cases do not say the same"),
        lines(page.disagreements.map((d) => `${d.says} ${d.governs}`))) : null,
      kit.table([
        { label: "Case", cell: (c) => to(c.href, c.number) },
        { label: "Kind", cell: (c) => [c.kind_says, c.deployment ? h("div", { class: "muted small" }, `One deployment: ${c.deployment}`) : null] },
        { label: "Where it stands", cell: (c) => [c.headline, c.says ? h("div", { class: "muted small" }, c.says) : null] },
        { label: "Opened", cell: (c) => kit.day(c.opened_at) },
        { label: "Open", cell: (c) => (c.open ? kit.tag("Open", "medium") : kit.tag("Not open", "plain")) },
      ], page.cases),
      page.clearances.length ? [h("h3", {}, "Approvals, and whether the system was out of service then"), lines(page.clearances.map((x) => x.says), "joined-clearances")] : null,
      page.carried.length ? [h("h3", {}, "Carried from one case to the next"), lines(page.carried.map((x) => `${x.item}, held by ${x.custodian}. ${x.says}`), "joined-carried")] : null,
      page.proofs_back.length ? [h("h3", {}, "Proofs of disposal, listed back against this system"),
        lines(page.proofs_back.map((x) => `${x.item || "An item"}: ${x.source} reported ${x.result}, ${kit.when(x.occurred_at)}. From ${x.from}${x.to ? `, also read on ${x.to}` : ""}.`), "joined-proofs")] : null,
      h("p", { class: "muted small" }, page.says, " This reads the cases side by side. It changes none of them."));
  };
  kit.extend("asset.end", ({ id }) => joined(id));
  for (const [place, kind] of [["quarantine", "quarantines"], ["retirement", "retirements"], ["destruction", "destructions"]]) {
    kit.extend(`${place}.end`, async ({ id }) => {
      const c = await read(`/v1/${kind}/${id}`);
      return c && c.asset && c.asset.id ? joined(c.asset.id) : null;
    });
  }

  // --- G-025, G-044: what a reviewer decided about new access, and a refusal that asks for removal ---
  kit.extend("asset.end", async ({ id }) => {
    const page = await read(`/v1/assets/${id}/access-review`);
    if (!page || !(page.open || page.asked)) return null;
    const why = text("refuse-note", 300);
    return h("section", { class: "card", id: "access-review" },
      h("h2", {}, "New access: what was decided"),
      page.open ? h("p", {}, h("strong", {}, page.open.title), page.open.detail ? ` ${page.open.detail}` : "") : null,
      h("p", { id: "access-review-status", class: page.asked ? null : "muted" }, page.asked ? page.asked.says : "No decision is recorded on it yet."),
      page.can.refuse ? [kit.field("refuse-note", "Why it is refused, in a sentence", why),
        h("div", { class: "row" }, kit.recorder("refuse-change", "Refuse and ask for removal", false, () => ({ expected: page.open.revision, note: why.value }), `/v1/findings/${page.open.finding_id}/refusal`))] : null,
      h("p", { class: "muted small" }, page.says));
  });

  // --- G-109: a case for one deployment, where a source tells deployments apart ---
  kit.provide("deploymentChoice", async (assetId) => {
    const page = await read(`/v1/assets/${assetId}/deployments`);
    if (!page) return null;
    const pick = page.can_scope ? h("select", { id: "case-deployment" }, h("option", { value: "" }, "The whole system"),
      page.deployments.map((d) => h("option", { value: d.id }, `Only ${d.label}`))) : null;
    return { page, pick, node: h("div", { id: "deployment-choice" },
      pick ? kit.field("case-deployment", "What the case covers", pick) : null,
      h("p", { class: "muted small", id: "deployment-says" }, page.says)) };
  });
  kit.provide("caseTemplates", async () => {
    const page = await read("/v1/cases/templates");
    if (!page || !page.templates.length) return null;
    const pick = h("select", { id: "case-template" }, h("option", { value: "" }, "No template"), page.templates.map((t) => h("option", { value: t.key }, t.name)));
    const says = h("p", { class: "muted small", id: "template-says" }, page.says);
    return { page, pick, says, node: [kit.field("case-template", "Start from a template (optional)", pick), says] };
  });

  // --- G-024, G-128: what waits on the person signed in ---
  const system = (a) => (a && a.name) || "Unnamed";
  kit.provide("casesDesk", async () => {
    const desk = await read("/v1/cases/desk");
    if (!desk) return h("div", { id: "waiting-on-you" }, h("p", { class: "muted" }, "What waits on you could not be read just now."));
    return h("div", { id: "waiting-on-you" },
      h("p", { id: "desk-says" }, desk.says),
      h("h3", {}, `To do (${desk.waiting.length})`),
      kit.table([
        { label: "What", cell: (w) => [to(w.href, w.title), h("div", { class: "muted small" }, w.detail)] },
        { label: "System", cell: (w) => system(w.asset) },
        { label: "Since", cell: (w) => (w.since ? kit.day(w.since) : "") },
        { label: "Next step", cell: (w) => w.action },
      ], desk.waiting, "Nothing waits on you here."),
      h("h3", {}, `Approvals you gave (${desk.given.length})`),
      kit.table([
        { label: "What", cell: (g) => to(g.href, g.title) },
        { label: "Given", cell: (g) => kit.day(g.at) },
        { label: "Lapses", cell: (g) => g.lapses_on || "No date" },
        { label: "State", cell: (g) => (g.lapsed ? kit.tag("Lapsed", "medium") : kit.tag(kit.cap(kit.words(g.state)), "plain")) },
      ], desk.given, "You have approved nothing in this workspace."),
      h("h3", {}, `Copies still held (${desk.copies.length})`),
      kit.table([
        { label: "Item", cell: (x) => x.item },
        { label: "Held by", cell: (x) => x.holder },
        { label: "Why", cell: (x) => (x.kind === "hold" ? "Under a hold" : "Still recoverable") },
        { label: "Until", cell: (x) => x.until || "No date" },
        { label: "Case", cell: (x) => to(x.href, x.case) },
      ], desk.copies, "No case records a copy that is still held."),
      h("h3", {}, `Hand-offs (${desk.handoffs.length})`),
      kit.table([
        { label: "Case", cell: (x) => to(x.href, x.number) },
        { label: "Check", cell: (x) => [h("span", { class: "mono" }, x.check), ` ${x.label}`] },
        { label: "With", cell: (x) => [x.who_says, x.mine ? [" ", kit.tag("You", "plain")] : null] },
        { label: "Since", cell: (x) => (x.since ? kit.day(x.since) : "Not asked yet") },
        { label: "Due", cell: (x) => x.due_on || "No date" },
      ], desk.handoffs, "No check is with a named person."));
  });
  kit.contribute("queue", async () => {
    const desk = await read("/v1/cases/desk");
    return desk ? desk.waiting.map((w) => ({ kind: w.kind, title: w.title, detail: w.detail, who: null, mine: true, due: null, legal: false,
      held: false, consequence: null, since: w.since || null, href: screen(w.href), action: w.action })) : [];
  });
  kit.contribute("glossary", () => [
    { term: "Out of service (quarantine)", means: "A system that people have stopped from running without removing it. Each check is read from its own system, and nothing is deleted." },
    { term: "Hand-off", means: "A change asked of the person who administers the system it belongs to. DeputyGuard sends nothing: it records who was asked and when." },
    { term: "Still exposed", means: "What no report from its own system yet shows as stopped. It is a list of what is not known, not a finding that anything ran." },
    { term: "Report from a system", means: "What a system said about one check at one time, with how it reached this workspace: read by a connected source, or brought in as a file by a person." },
    { term: "Linked bundle", means: "A case's entries in order, each carrying the hash of the one before. It shows order and wording as stored on this computer. It is not a signature." },
    { term: "Rule about one operation", means: "A statement that no system may read, write, delete or send on one resource, outside the company or anywhere. A violation needs a source that shows the operation in use." },
  ]);

  // --- G-117: who an access request waits on, the two proofs, and a renewal ---
  kit.extend("request.end", async ({ id }) => {
    const r = await read(`/v1/access-requests/${id}`);
    if (!r || !r.asks) return null;
    const p = r.proofs || { put_in_place_all: [], verified: null };
    let word = null;
    if (r.can.put_in_place) {
      const who = text("in-place-admin", 120);
      const note = text("in-place-note", 300);
      word = h("div", { class: "stack", id: "in-place-form" },
        kit.field("in-place-admin", "Which administrator says it was put in place", who),
        kit.field("in-place-note", "What they said (optional)", note),
        h("div", { class: "row" }, kit.recorder("record-in-place", "Record what the administrator said", false, () => {
          const payload = { administrator: who.value };
          if (note.value.trim()) payload.note = note.value;
          return payload;
        }, `/v1/access-requests/${id}/put-in-place`), h("span", { class: "muted small" }, "Kept as a person's word. It is never read as proof that the access is in place.")));
    }
    let renew = null;
    if (r.can.renew) {
      const until = h("input", { type: "date", id: "renew-until" });
      const key = newKey();
      renew = h("div", { class: "stack", id: "renew-form" },
        kit.field("renew-until", "Ask for the same access again, ending on", until),
        h("div", { class: "row" }, kit.recorder("draft-renewal", "Draft a renewal", false, () => ({ operation_key: key, expires_on: until.value }),
          `/v1/access-requests/${id}/renewal`, (made) => { location.hash = kit.link(`/requests/${made.id}`); }),
        h("span", { class: "muted small" }, "A renewal is a new draft, reviewed like any other. Nothing carries over from the earlier approval.")));
    }
    return h("section", { class: "card", id: "request-more" },
      h("h2", {}, "Who this waits on"),
      h("p", { id: "request-asks" }, r.asks.says),
      r.asks.note ? h("p", { class: "muted small" }, r.asks.note) : null,
      r.handoff_text ? [h("h3", {}, "Message for the administrator"),
        h("pre", { class: "sample", id: "request-handoff" }, r.handoff_text),
        h("div", { class: "row" }, kit.copyButton("copy-request-handoff", "Copy message", r.handoff_text))] : null,
      h("h2", {}, "Two separate proofs"),
      h("p", { class: "muted small" }, p.says || ""),
      h("div", { class: "two", id: "request-proofs" },
        h("div", { class: "card" }, h("h3", {}, "An administrator says it was put in place"),
          p.put_in_place_all.length ? lines(p.put_in_place_all.map((x) => `${x.says}${x.note ? ` "${x.note}"` : ""} ${kit.when(x.at)}.`), "said-in-place")
            : h("p", { class: "muted", id: "said-in-place" }, "Nobody has recorded that it was put in place."),
          word),
        h("div", { class: "card" }, h("h3", {}, "The granting system lists it"),
          p.verified ? [h("p", { id: "seen-in-place" }, kit.tag(p.verified.state === "listed" ? "Listed" : p.verified.state === "not_listed" ? "Not listed" : "Not known", p.verified.state === "listed" ? "ok" : "medium"), " ", p.verified.says),
            p.verified.first_seen_at ? h("p", { class: "muted small" }, `First seen in place ${kit.when(p.verified.first_seen_at)}.`) : null,
            kit.evidence(p.verified.evidence, "Listings")] : h("p", { class: "muted", id: "seen-in-place" }, "Not known."))),
      r.renewal ? [h("h2", {}, "A renewal"), h("p", { id: "renewal-says" }, r.renewal.says, " ", h("a", { href: kit.link(`/requests/${r.renewal.of}`) }, "Open the original")),
        r.renewal.differs.length ? lines(r.renewal.differs.map((d) => d.says), "renewal-differs") : null] : null,
      (r.renewed_by || []).length ? h("p", { id: "renewed-by" }, "Renewed by: ", r.renewed_by.map((x, i) => [i ? ", " : "", h("a", { href: kit.link(`/requests/${x.id}`) }, `a request ending ${x.expires_on}`), ` (${kit.words(x.state)})`])) : null,
      renew);
  });

  // --- G-053, G-055: one report of an out-of-service case for a reviewer, and its linked bundle ---
  async function viewCaseReport(id) {
    const [r, bundle] = await Promise.all([kit.get(`/v1/quarantines/${id}/report`), read(`/v1/cases/${id}/bundle`)]);
    const basis = new Map();
    for (const k of r.checks) basis.set(k.ref, await kit.slot("howKnown", k.basis));
    const s = r.scope;
    const groupTitle = Object.fromEntries((r.answers || []).map((a) => [a.group, a.title]));
    const reportButton = h("button", { type: "button", id: "download-report", class: "quiet-button", click: () => kit.download(r.text, "text/plain", `${r.number}-report.txt`) }, "Download report (text)");
    const bundleButton = bundle ? h("button", { type: "button", id: "download-bundle", class: "quiet-button",
      click: () => kit.download(JSON.stringify(bundle, null, 2), "application/json", `${r.number}-bundle.json`) }, "Download bundle (JSON)") : null;
    return h("div", { class: "case-report" },
      kit.head(`${r.number} · report for review`, r.headline, h("a", { href: kit.link(`/quarantine/${id}`) }, `${r.number} · ${system(r.asset)}`)),
      h("p", { class: "muted small", id: "report-about" }, `As of ${kit.when(r.as_of)}. Prepared from this workspace's records for ${r.prepared_for}. ${r.simulation}`),
      h("div", { class: "row no-print" }, kit.printButton("print-report"), reportButton, bundleButton,
        h("span", { class: "muted small" }, "Made in this browser. Nothing is sent.")),
      h("h2", {}, "Scope"),
      pairs("report-scope", [["Why", s.reason], ["Mode", kit.cap(kit.words(s.mode))], ["Plan", kit.cap(kit.words(s.plan))],
        ["Covers", s.deployment ? `One deployment: ${s.deployment}` : "The system as a whole"],
        s.deployment ? ["Outside this case", s.outside.length ? kit.list(s.outside) : "Nothing listed"] : null,
        ["Kept in place", s.kept.length ? lines(s.kept) : "Nothing listed"],
        ["Other services", s.other_services.length ? kit.list(s.other_services.map((a) => a.name)) : "None known. Coverage limits apply."],
        ["Holds", s.hold]]),
      h("h2", {}, "Checks"),
      h("p", { id: "report-count" }, r.count_says),
      kit.table([
        { label: "Ref", cell: (k) => h("span", { class: "mono" }, k.ref) },
        { label: "Check", cell: (k) => [k.label, h("div", { class: "muted small" }, groupTitle[k.group] || k.group)] },
        { label: "Confirmed by", cell: (k) => k.confirmed_by },
        { label: "Result", cell: (k) => [k.state_says, k.reason ? h("div", { class: "muted small" }, k.reason) : null] },
        { label: "How it is known", cell: (k) => basis.get(k.ref) || "Not known" },
        { label: "With", cell: (k) => k.who },
      ], r.checks, "No check is listed."),
      h("h2", {}, "Evidence"),
      kit.table([
        { label: "Report", cell: (e) => h("a", { class: "mono", href: kit.link(`/proofs/${e.id}`) }, e.id) },
        { label: "Check", cell: (e) => (e.check ? [h("span", { class: "mono" }, e.check), ` ${e.label}`] : "The case") },
        { label: "Source and result", cell: (e) => `${e.source}: ${e.result}` },
        { label: "Occurred", cell: (e) => kit.when(e.occurred_at) },
        { label: "How it arrived", cell: (e) => [e.how_says, e.file ? h("div", { class: "muted small" }, `File: ${e.file}`) : null, h("div", { class: "muted small" }, `Brought in by ${e.brought_by_says}`)] },
        { label: "Accepted as evidence", cell: (e) => [e.accepted_says, e.why ? h("div", { class: "muted small" }, e.why) : null] },
      ], r.evidence, "No report has been brought in."),
      h("h2", {}, "Still exposed"),
      lines(r.still_exposed, "report-exposed"),
      h("h2", {}, "Who decided"),
      kit.chronology(r.decided.map((d) => ({ at: d.at, kind: "decision", text: d.why ? `${d.what} Reason given: ${d.why}` : d.what, who: d.who })), { label: "Decisions on this case, in order", empty: "No decision is recorded." }),
      r.waits_on.length ? [h("h3", {}, "Waiting on"), lines(r.waits_on.map((w) => w.says))] : null,
      h("p", {}, r.review.says),
      h("h2", {}, "Limits"),
      lines(r.limits, "report-limits"),
      bundle ? [h("h2", {}, "Linked bundle"),
        h("p", { id: "bundle-says" }, `${kit.count(bundle.entries.length, "entry", "entries")}. ${bundle.says}`),
        pairs("bundle-head", [["Last hash", h("span", { class: "mono wrap" }, bundle.head || "None")], ["How each is worked out", bundle.hashed]])] : null);
  }

  async function viewProof(id) {
    const p = await kit.get(`/v1/proofs/${id}`);
    const page = CASE_PAGE[p.case.kind];
    return h("div", {},
      kit.head(`Report ${p.id}`, p.says, page ? h("a", { href: kit.link(`/${page}/${p.case.id}`) }, `${p.case.number} · ${system(p.case.asset)}`) : null),
      pairs("proof", [["Case", `${p.case.number} · ${p.case.kind_says}`], ["Check", p.check ? `${p.check} ${p.label || ""}` : null], ["Item", p.item],
        ["Source", p.source], ["Result", `${p.kind && p.kind !== "state" ? `${kit.words(p.kind)}: ` : ""}${p.result}`], ["Occurred", kit.when(p.occurred_at)],
        ["Taken", p.collected_at ? kit.when(p.collected_at) : null], ["How it arrived", p.how_says], ["File", p.file], ["Brought in by", p.brought_by_says],
        ["Counted", p.accepted_says || (p.accepted === true ? "Accepted as evidence" : p.accepted === false ? "Not accepted" : null)], ["Why", p.why]]),
      h("h2", {}, "Where it sits in the case's record"),
      pairs("proof-entry", [["Entry", `Number ${p.entry.n}, ${kit.words(p.entry.kind)}`], ["Recorded", `${kit.when(p.entry.recorded_at || p.entry.at)} by ${p.entry.by_says}`],
        ["Hash", h("span", { class: "mono wrap" }, p.entry.hash)], ["Hash of the entry before", h("span", { class: "mono wrap" }, p.entry.prev || "None: this is the first entry")]]));
  }

  // --- G-115: rules about one operation, and where a source shows one broken ---
  async function viewRules() {
    const page = await kit.get("/v1/operation-rules");
    let form = null;
    if (page.can.manage) {
      const operation = h("select", { id: "rule-operation" }, page.operations.map((o) => h("option", { value: o }, kit.cap(o))));
      const where = h("select", { id: "rule-where" }, h("option", { value: "anywhere" }, "Anywhere"), h("option", { value: "outside" }, "Outside the company"), h("option", { value: "resource" }, "On one resource"));
      const resource = text("rule-resource", 128);
      const on = kit.field("rule-resource", "The resource, as its source names it", resource);
      on.hidden = true;
      where.addEventListener("change", () => { on.hidden = where.value !== "resource"; });
      const note = text("rule-note", 300);
      form = h("div", { class: "card", id: "rule-form" }, h("h3", {}, "Set a rule"),
        kit.field("rule-operation", "No system may", operation), kit.field("rule-where", "Where", where), on,
        kit.field("rule-note", "Why, in a sentence", note),
        h("div", { class: "row" }, kit.recorder("set-rule", "Set this rule", false, () => {
          const payload = { operation: operation.value, note: note.value };
          if (where.value === "resource") payload.resource = resource.value; else payload.where = where.value;
          return payload;
        }, "/v1/operation-rules"), h("span", { class: "muted small" }, "A rule is a record here. It blocks nothing in any other system.")));
    }
    const withdraw = (rule, i) => {
      if (!page.can.manage || rule.state !== "in_force") return null;
      const why = text(`withdraw-note-${i}`, 300);
      why.setAttribute("aria-label", `Why the rule "${rule.says}" is withdrawn`);
      return h("div", { class: "row" }, why, kit.recorder(`withdraw-rule-${i}`, "Withdraw", false, () => ({ note: why.value }), `/v1/operation-rules/${rule.id}/withdrawal`));
    };
    const broken = page.violations.filter((v) => v.state === "policy_violation");
    const could = page.violations.filter((v) => v.state !== "policy_violation");
    const rows = (items, empty) => kit.table([
      { label: "System", cell: (v) => (v.asset && kit.ID.test(v.asset.id) ? h("a", { href: kit.link(`/asset/${v.asset.id}`) }, system(v.asset)) : system(v.asset)) },
      { label: "Operation", cell: (v) => `${kit.cap(v.operation)} on ${v.resource}` },
      { label: "Report from the system", cell: (v) => [kit.tag(v.state_says, v.state === "policy_violation" ? "high" : "medium"), h("div", { class: "muted small" }, v.says)] },
      { label: "Evidence", cell: (v) => kit.evidence(v.evidence, "Evidence") || "None" },
    ], items, empty);
    return h("div", {},
      kit.head("Rules about one operation", "What no system may do, and where a source shows it done. A rule here blocks nothing: it says what to look for."),
      h("p", { class: "muted small" }, `As of ${kit.when(page.as_of)}. ${page.says}`),
      h("h2", {}, `Rules (${page.rules.length})`),
      kit.table([
        { label: "Rule", cell: (r) => [h("strong", {}, r.says), h("div", { class: "muted small" }, r.note)] },
        { label: "State", cell: (r) => (r.state === "in_force" ? kit.tag("In force", "plain") : [kit.tag("Withdrawn", "plain"), h("div", { class: "muted small" }, `By ${r.withdrawn.by_says}, ${kit.when(r.withdrawn.at)}. ${r.withdrawn.note}`)]) },
        { label: "Set", cell: (r) => `By ${r.set_by_says}, ${kit.when(r.set_at)}` },
        ...(page.can.manage ? [{ label: "Withdraw", cell: (r) => withdraw(r, page.rules.indexOf(r)) }] : []),
      ], page.rules, "No rule has been set in this workspace."),
      form,
      h("h2", { id: "rule-violations" }, `Policy violations (${broken.length})`),
      h("p", { class: "muted small" }, "A source shows the operation in use against a rule in force."),
      rows(broken, "No source shows a rule broken. That is what the sources read here show, not proof that none was."),
      h("h2", { id: "rule-could" }, `Could do, not seen doing (${could.length})`),
      h("p", { class: "muted small" }, "A source lists the access, and none shows it used. Reported apart, and not as a violation."),
      rows(could, "No system is listed with access a rule prohibits."),
      h("h2", {}, "How two kinds of signal are counted"),
      lines(page.fixed.map((f) => f.says), "rule-fixed"),
      kit.table([
        { label: "Signal", cell: (e) => e.signal },
        { label: "Embeddings counted", num: true, cell: (e) => e.embeddings },
        { label: "Model runs counted", num: true, cell: (e) => e.generations },
        { label: "Cache hits, kept apart", num: true, cell: (e) => e.cache_hits },
        { label: "Report from the system", cell: (e) => e.says },
      ], page.examples, "No example."),
      h("p", { class: "muted small" }, "These three rows are worked examples on made-up signals. This build does not yet apply the counting to signals a source brings in."));
  }

  // Reports says where the rules are kept, for a role with no shortcut to them.
  kit.extend("reports.end", async () => {
    const page = await read("/v1/operation-rules");
    if (!page) return null;
    const broken = page.violations.filter((v) => v.state === "policy_violation").length;
    return h("section", { class: "card", id: "rules-card" },
      h("h2", {}, "Rules about one operation"),
      h("p", {}, `${kit.count(page.rules.filter((r) => r.state === "in_force").length, "rule")} in force. ${kit.count(broken, "policy violation")} shown by a source.`),
      h("p", {}, h("a", { id: "rules-link", href: kit.link("/rules") }, "Open the rules")));
  });

  kit.routes.push([/^\/quarantine\/report\/(qtn_[0-9a-f]{20})$/, viewCaseReport, "requests", "quarantine-report"]);
  kit.routes.push([/^\/proofs\/([a-z]{2,4}_[0-9a-f]{20})$/, viewProof, "requests", "proof"]);
  kit.routes.push([/^\/rules$/, viewRules, "reports", "rules"]);
  // Requests opens on what waits on you. Each list has an address of its own.
  const requests = kit.routes.find((route) => route[3] === "requests");
  if (requests) kit.routes.push([new RegExp(`^/requests/(${REQUEST_TABS})$`), requests[1], "requests", "requests"]);
  for (const role of ["compliance", "security"]) (kit.shortcuts[role] = kit.shortcuts[role] || []).push(["Operation rules", "/rules", "reports"]);
}
