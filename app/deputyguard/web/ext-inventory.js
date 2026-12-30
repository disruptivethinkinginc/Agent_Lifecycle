// DeputyGuard console: package "inventory" (next build).
//
// One table of systems with counted conditions, the People lens, coverage on one page, and one record per person.
//
// A package reads with kit.get and writes with kit.send, which opens only for a path listed in some WRITES list.
// It reaches no network itself, keeps nothing in the browser and renders every imported string as text. What the
// table is filtered by lives in the address and nowhere else, so a view can be copied, and a change of workspace
// or of role starts from every row.

import { addHere } from "./ext-agent.js";
import { viewsMenu } from "./ext-find.js";

// The paths this package's own records are written through: a person added or tied to a sign-in, a role given to
// a local stand-in, a review asked of an owner, where a system sits, and an owner's own review.
export const WRITES = [/^\/v1\/people\/records$/, /^\/v1\/people\/records\/per_[0-9a-f]{20}\/access$/,
  /^\/v1\/inventory\/reviews\/ask$/, /^\/v1\/inventory\/placement$/, /^\/v1\/assets\/agt_[0-9a-f]{20}\/attestation$/];

let K = null;

const quiet = (promise) => promise.catch((error) => { if (error && (error.status === 403 || error.status === 404)) return null; throw error; });
const NOT_RECORDED = "Not recorded";
const LAST = new Set([NOT_RECORDED, "Nobody", "Not a system"]);
const TIER_ORDER = { high: 0, medium: 1, low: 2 };
const TIER_TONE = { high: "high", medium: "medium", low: "plain" };
const APPROVAL_TONE = { approved: "ok", claimed: "medium", out_of_date: "medium", none: "plain" };
const APPROVAL_SHORT = { approved: ["Approved", null], claimed: ["Claimed", "no record"], out_of_date: ["Out of date", null], none: ["None", "on record"] };
const APPROVAL_SAYS = { approved: "Approved", claimed: "Approval claimed, no record", out_of_date: "Approval out of date", none: "No approval on record" };
const MARK_WORDS = { sensitive: "Sensitive", out_of_scope: "Out of scope", operational_technology: "Operational technology" };

// A date with no time, in the one on-screen form: "Wed 30 Jun 2027".
function dayWords(iso) {
  return iso ? K.day(iso) : NOT_RECORDED;
}

// A cell of a file somebody will open in a spreadsheet: quoted, and never able to start a formula.
function csvCell(value) {
  let text = String(value === null || value === undefined ? "" : value);
  if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

// How an action that is not offered here is said: by the demo package's own control once that is merged, and as a
// sentence until then. Never as a dead button.
async function refused(reason, id) {
  const demo = await K.slot("demo");
  const made = demo && typeof demo.disabled === "function" ? demo.disabled(reason) : null;
  return made instanceof Node ? made : K.h("p", { class: "muted small refused", id: id || null }, reason);
}

// --- what a row shows ------------------------------------------------------------------------------------------

function reachWords(r) {
  if (r.row === "app") return "Not a system";
  if (!r.reach || !(r.reach.inside + r.reach.outside)) return "Nothing listed by a source";
  return [r.reach.inside ? `${r.reach.inside} inside` : null, r.reach.outside ? `${r.reach.outside} outside the company` : null,
    r.reach.sensitive ? `${r.reach.sensitive} sensitive` : null].filter(Boolean).join(", ");
}

function columns(miniRail, stages) {
  const { h, tag, named, link } = K;
  const said = (value) => (LAST.has(value) ? h("span", { class: "muted" }, value) : named(value));
  const last = (value) => (LAST.has(value) ? "\uffff" : String(value).toLowerCase());
  return {
    name: { text: (r) => r.name, sort: (r) => r.name.toLowerCase(),
      cell: (r) => [h("a", { href: link(r.row === "app" ? `/product/${r.id}` : `/asset/${r.id}`) }, named(r.name)),
        r.marks.map((m) => [" ", tag(MARK_WORDS[m] || K.words(m), "plain")]), r.hold ? [" ", tag("On hold", "hold")] : null,
        r.scope ? [" ", h("span", { title: r.scope.detail }, tag(r.scope.says, r.scope.state === "no_source" ? "unknown" : "medium"))] : null] },
    type: { text: (r) => r.kind_says },
    stage: { text: (r) => r.stage.says, sort: (r) => `${String(r.stage.order).padStart(2, "0")}${r.stage.says}`,
      cell: (r) => [r.stage.rail && miniRail ? miniRail(r.stage.rail, r.stage.line, stages, r.stage.marks) : null, h("div", {}, r.stage.says)] },
    tier: { text: (r) => r.tier.says, sort: (r) => (r.tier.tier in TIER_ORDER ? TIER_ORDER[r.tier.tier] : 9),
      cell: (r) => (r.tier.tier ? h("span", { class: `tier ${TIER_TONE[r.tier.tier] || "plain"}`, title: [r.tier.basis, r.tier.reason].filter(Boolean).join(". ") || null }, r.tier.says)
        : h("span", { class: "muted" }, r.tier.says)) },
    owner: { text: (r) => r.owner.says, sort: (r) => last(r.owner.says),
      cell: (r) => [r.owner.name ? (r.owner.person_id ? h("a", { href: link(`/owners/${r.owner.person_id}`) }, named(r.owner.says)) : named(r.owner.says)) : h("span", { class: "flag" }, "Nobody"),
        r.owner.leaving ? h("div", { class: "muted small" }, `Leaves ${dayWords(r.owner.leaving)}`) : null] },
    approval: { text: (r) => `${r.approval.says}${r.approval.at ? ` ${r.approval.at}` : ""}`, sort: (r) => r.approval.says,
      cell: (r) => {
        // Under the heading "Approval" the state is one word. The sentence is the cell's title and the export's text.
        const [word, rest] = r.approval.says === APPROVAL_SAYS[r.approval.state] ? APPROVAL_SHORT[r.approval.state] : [r.approval.says, null];
        const title = [r.approval.says, r.approval.approver ? `Approver: ${r.approval.approver}` : null, r.approval.detail].filter(Boolean).join(". ");
        return [h("span", { class: `approval ${APPROVAL_TONE[r.approval.state] || "plain"}`, title }, word),
          h("div", { class: "muted small" }, r.approval.at ? dayWords(r.approval.at) : rest)];
      } },
    rules: { text: (r) => (r.rules ? r.rules.says : NOT_RECORDED),
      cell: (r) => (r.rules ? (r.rules.state === "not_assessed" ? h("span", { class: "flag" }, r.rules.says) : said(r.rules.says)) : NOT_RECORDED) },
    next_review: { text: (r) => r.next_review.date || NOT_RECORDED, sort: (r) => r.next_review.date || "9999",
      cell: (r) => [r.next_review.date ? dayWords(r.next_review.date) : h("span", { class: "muted" }, NOT_RECORDED),
        r.next_review.overdue ? h("div", { class: "flag small" }, "Overdue") : null,
        r.next_review.asked ? h("div", { class: "muted small" }, `Asked for by ${dayWords(r.next_review.asked.due)}`) : null] },
    open_items: { num: true, text: (r) => r.open_items, sort: (r) => -r.open_items,
      cell: (r) => (r.open_items ? h("strong", {}, r.open_items) : h("span", { class: "muted" }, "0")) },
    line: { text: (r) => r.line.says, sort: (r) => last(r.line.says), cell: (r) => h("span", { title: r.line.basis || null }, said(r.line.says)) },
    team: { text: (r) => r.team.says, sort: (r) => last(r.team.says), cell: (r) => h("span", { title: r.team.basis || null }, said(r.team.says)) },
    technical: { text: (r) => r.owner.technical || NOT_RECORDED, cell: (r) => said(r.owner.technical || NOT_RECORDED) },
    deputy: { text: (r) => r.owner.deputy || NOT_RECORDED, cell: (r) => said(r.owner.deputy || NOT_RECORDED) },
    registered: { text: (r) => r.registered.says },
    purpose: { text: (r) => r.purpose || NOT_RECORDED, cell: (r) => said(r.purpose || NOT_RECORDED) },
    runs_as: { text: (r) => (r.runs_as.length ? r.runs_as.join(", ") : NOT_RECORDED), cell: (r) => said(r.runs_as.length ? r.runs_as.join(", ") : NOT_RECORDED) },
    reach: { text: reachWords },
    ai: { text: (r) => r.ai.says },
  };
}

// Stage, tier and approval of every row come from the lifecycle package, in the same answer as the table itself.
// The stage column sorts in the order of the stages.
function withStages(page) {
  for (const r of page.rows) {
    const at = page.stage_keys.indexOf(r.stage.stage);
    r.stage.order = at < 0 ? 99 : at;
  }
}

// --- the Systems tab -------------------------------------------------------------------------------------------

export async function systemsTab({ miniRail = null, download = null, savePlan = null } = {}) {
  const { h, get, state, count, link } = K;
  let page = await get("/v1/inventory/systems");
  // Conditions and filters are on every plan. A saved view is not: where the plan leaves it out, that is said once.
  let kept = await quiet(get("/v1/views"));
  withStages(page);
  const cols = columns(miniRail, page.stages);
  const labels = new Map(page.columns.all.map((c) => [c.key, c.label]));
  // The view that is open, as the service gives it to this reader. One it does not list is not opened and not explained.
  const viewOf = (id) => (kept && id ? kept.views.find((v) => v.id === id && v.open) || null : null);
  const sample = page.workspace.synthetic;

  // The view, read from the address. A condition this sign-in is not offered is dropped, never applied unseen.
  const q = state.query;
  const offered = new Set(page.conditions.map((c) => c.key));
  const BLANK = { c: [], q: "", type: "", sort: "", dir: "asc", group: "", cols: [] };
  const opened = viewOf(q.get("v"));
  const table = () => (viewOf(view.v) || {}).table || BLANK;
  // A saved view sets the table. Whatever else the address says is a change made to it since, and wins.
  const asked = (key) => (q.has(key) ? q.get(key) || "" : String((opened ? opened.table : BLANK)[key]));
  const type0 = asked("type");
  const view = {
    c: asked("c").split(",").filter((key) => offered.has(key)),
    q: asked("q").slice(0, 80),
    type: page.rows.some((r) => r.kind === type0) || (opened && opened.table.type === type0) ? type0 : "",
    sort: asked("sort") in cols && labels.has(asked("sort")) ? asked("sort") : "",
    dir: asked("dir") === "desc" ? "desc" : "asc",
    group: page.groupings.some((g) => g.key === asked("group")) ? asked("group") : "",
    cols: asked("cols").split(",").filter((key) => labels.has(key) && key !== "name"),
    v: opened ? opened.id : "",
  };
  const shownCols = () => ["name", ...(view.cols.length ? page.columns.all.map((c) => c.key).filter((key) => view.cols.includes(key))
    : page.columns.default.filter((key) => key !== "name"))];
  const address = () => {
    // Only what differs from the view that is open, or from the plain table where none is.
    const params = {};
    const base = table();
    const flat = (value) => (Array.isArray(value) ? [...value].sort().join(",") : String(value));
    for (const key of ["c", "q", "type", "sort", "dir", "group", "cols"]) if (flat(view[key]) !== flat(base[key])) params[key] = String(view[key]);
    if (view.v) params.v = view.v;
    return link("/inventory/systems", params);
  };
  const filtered = () => Boolean(view.c.length || view.q || view.type || view.v);
  const ticked = new Set();

  const chips = h("div", { class: "chips", id: "conditions", role: "group", "aria-label": "Conditions. Press one to show only the rows it holds." });
  const search = h("input", { type: "search", id: "inv-q", placeholder: "Search name, owner or team", "aria-label": "Search the table", value: view.q, maxlength: "80" });
  const kinds = [...new Map(page.rows.map((r) => [r.kind, r.kind_says])).entries()];
  const type = h("select", { id: "type-filter", "aria-label": "Type" }, h("option", { value: "" }, `All types (${page.rows.length})`),
    kinds.map(([kind, says]) => h("option", { value: kind, selected: view.type === kind }, `${says} (${page.rows.filter((r) => r.kind === kind).length})`)),
    view.type && !kinds.some(([kind]) => kind === view.type) ? h("option", { value: view.type, selected: true }, `${K.cap(K.words(view.type))} (0)`) : null);
  const grouping = h("select", { id: "inv-group", "aria-label": "Group by" }, h("option", { value: "" }, "No grouping"),
    page.groupings.map((g) => h("option", { value: g.key, selected: view.group === g.key }, `By ${g.label.toLowerCase()}`)));
  const shown = h("span", { class: "inv-count", id: "inv-count", role: "status" });
  const clear = h("button", { type: "button", id: "inv-clear", class: "quiet-button" }, "Clear filters");
  const picker = h("details", { class: "picker", id: "column-picker" }, h("summary", {}, "Columns"));
  const body = h("div", { id: "systems-table" });
  const cue = h("p", { class: "muted small scroll-cue", id: "scroll-cue", hidden: true }, "More columns than fit: scroll the table sideways. The name stays in view.");
  const bulk = h("div", { class: "bulk-bar", id: "bulk-bar", hidden: true });

  // An older view follows a rule of its own, which the service answers. Every other view is the table's own settings.
  const members = () => { const held = viewOf(view.v); return held && held.rule ? new Set(held.rule.members) : null; };
  const keep = () => {
    const needle = view.q.trim().toLowerCase();
    const inView = members();
    return page.rows.filter((r) => view.c.every((key) => r.conditions.includes(key)) && (!view.type || r.kind === view.type) && (!inView || inView.has(r.id))
      && (!needle || [r.name, r.owner.says, r.team.says, r.line.says, r.kind_says, r.purpose || ""].some((text) => String(text).toLowerCase().includes(needle))));
  };
  const totalSays = () => {
    const beside = Object.fromEntries(page.measures.population.beside.map((b) => [b.key, b.figure]));
    const parts = [count(page.measures.population.figure, "system"), beside.found ? `${beside.found} found and not registered` : null, beside.apps ? count(beside.apps, "AI app") : null].filter(Boolean);
    return `${count(page.rows.length, "row")}: ${K.list(parts)}`;
  };

  function drawChips() {
    const chip = (c) => {
      const pressed = view.c.includes(c.key);
      const button = h("button", { type: "button", class: "chip", "data-condition": c.key, "data-count": c.count, "aria-pressed": String(pressed),
        "aria-label": `${c.label}: ${count(c.count, "row")}`, title: c.says }, c.label);
      button.addEventListener("click", () => { view.c = pressed ? view.c.filter((key) => key !== c.key) : [...view.c, c.key]; apply(); });
      return button;
    };
    const some = page.conditions.filter((c) => c.count > 0 || view.c.includes(c.key));
    const none = page.conditions.filter((c) => c.count === 0 && !view.c.includes(c.key));
    K.fill(chips, some.map(chip),
      none.length ? h("details", { class: "chips-none", id: "conditions-none" }, h("summary", {}, `${none.length} more, each with nothing in it`), h("div", { class: "chips" }, none.map(chip))) : null);
  }

  function drawPicker() {
    const on = new Set(shownCols());
    K.fill(picker, h("summary", {}, "Columns"), h("div", { class: "picker-box" },
      h("p", { class: "muted small" }, "Name is always shown."),
      page.columns.all.filter((c) => c.key !== "name").map((c) => {
        const box = h("input", { type: "checkbox", id: `col-${c.key}`, "data-col-pick": c.key, checked: on.has(c.key) });
        box.addEventListener("change", () => {
          const next = new Set(shownCols().filter((key) => key !== "name"));
          if (box.checked) next.add(c.key); else next.delete(c.key);
          const same = next.size === page.columns.default.length - 1 && page.columns.default.every((key) => key === "name" || next.has(key));
          view.cols = same ? [] : page.columns.all.map((c) => c.key).filter((key) => next.has(key));
          if (view.sort && view.sort !== "name" && !next.has(view.sort)) view.sort = "";
          apply();
        });
        return h("label", { class: "pick", for: `col-${c.key}` }, box, ` ${c.label}`);
      })));
  }

  function drawBulk() {
    const tally = h("strong", { id: "bulk-count" });
    const status = h("span", { class: "muted small", role: "status", id: "bulk-status" });
    const rows = () => page.rows.filter((r) => ticked.has(r.id));
    const systems = () => rows().filter((r) => r.row === "system");
    const exportButton = h("button", { type: "button", id: "bulk-export" }, "Export the ticked rows (CSV)");
    exportButton.addEventListener("click", () => {
      const keys = page.columns.all.map((c) => c.key);
      const lines = [keys.map((key) => csvCell(labels.get(key))).join(","), ...rows().map((r) => keys.map((key) => csvCell(cols[key].text(r))).join(","))];
      K.download(`${lines.join("\n")}\n`, "text/csv", "deputyguard-systems.csv");
      status.textContent = `Downloaded ${count(rows().length, "row")} as of ${K.when(page.as_of)}, with every column. Dates in the file are written as YYYY-MM-DD.`;
    });
    const after = async (says) => { page = { ...await get("/v1/inventory/systems") }; withStages(page); status.textContent = K.worded(says); draw(); drawChips(); };
    const action = (id, label, ...form) => h("details", { class: "bulk-action", id }, h("summary", {}, label), h("div", { class: "row" }, form));
    const forms = [];
    const reasons = [];
    const can = page.can;

    if (can.assign.allowed) {
      const who = h("select", { id: "bulk-owner" }, h("option", { value: "" }, "Choose a person"), page.people.map((p) => h("option", { value: p.id }, p.name)));
      const go = h("button", { type: "button", id: "bulk-owner-go" }, "Name as owner of the ticked rows");
      go.addEventListener("click", async () => {
        const chosen = rows().filter((r) => r.row === "app" || r.registered.is);
        if (!who.value || !chosen.length) { status.textContent = "Tick at least one registered system or app and choose a person. Nothing was recorded."; return; }
        status.textContent = "Recording.";
        try {
          const apps = chosen.filter((r) => r.row === "app").map((r) => r.id);
          if (apps.length) await K.send("/v1/products/owners", { products: apps, owner_id: who.value });
          for (const r of chosen.filter((x) => x.row === "system")) await K.send(`/v1/assets/${r.id}/owner`, { owner_id: who.value });
          const left = rows().length - chosen.length;
          await after(`${who.options[who.selectedIndex].textContent} is named for ${count(chosen.length, "row")}. For a system the person is proposed and still has to accept. Nothing was sent.${left ? ` ${count(left, "row")} found by a source and not registered ${left === 1 ? "was" : "were"} left out.` : ""}`);
        } catch (error) { status.textContent = `Not recorded: ${error.message}`; }
      });
      forms.push(action("bulk-owner-card", "Name an owner", [page.people.length ? null : h("p", { class: "muted small" }, "Nobody is on a staff list here yet."),
        K.field("bulk-owner", "Owner", who), go, addHere(who, { id: "bulk-owner", then: "Tick the rows and name them to record it." })]));
    } else reasons.push(can.assign.why);

    if (can.ask_review.allowed) {
      const due = h("input", { type: "date", id: "bulk-review-due" });
      const go = h("button", { type: "button", id: "bulk-review-go" }, "Ask the owners for a review");
      go.addEventListener("click", async () => {
        if (!due.value || !systems().length) { status.textContent = "Tick at least one system and give the date the review is due. Nothing was recorded."; return; }
        status.textContent = "Recording.";
        try { const done = await K.send("/v1/inventory/reviews/ask", { asset_ids: systems().map((r) => r.id), due: due.value }); await after(done.says); } catch (error) { status.textContent = `Not recorded: ${error.message}`; }
      });
      forms.push(action("bulk-review", "Ask for a review", K.field("bulk-review-due", "Review due by", due), go));
    } else reasons.push(can.ask_review.why);

    if (can.decide_rules.allowed && page.rule_sets.length) {
      const pack = h("select", { id: "bulk-rules-pack" }, page.rule_sets.map((p) => h("option", { value: p.pack }, p.title)));
      const decision = h("select", { id: "bulk-rules-decision" }, [["applies", "Applies"], ["does_not_apply", "Does not apply"], ["unknown", "Not known yet (goes to counsel)"]].map(([value, label]) => h("option", { value }, label)));
      const activity = h("select", { id: "bulk-rules-activity" });
      const fillActivity = () => K.fill(activity, page.rule_sets.find((p) => p.pack === pack.value).covers.map((a) => h("option", { value: a.activity }, a.says)));
      pack.addEventListener("change", fillActivity);
      fillActivity();
      const basis = h("input", { type: "text", id: "bulk-rules-basis", maxlength: "300" });
      const go = h("button", { type: "button", id: "bulk-rules-go" }, "Record the decision for the ticked systems");
      go.addEventListener("click", async () => {
        if (!basis.value.trim() || !systems().length) { status.textContent = "Tick at least one system and give the basis in one line. Nothing was recorded."; return; }
        status.textContent = "Recording.";
        let made = 0;
        const failed = [];
        for (const r of systems()) {
          try { await K.send("/v1/applicability", { asset_id: r.id, pack: pack.value, decision: decision.value, activity: activity.value, basis: basis.value.trim() }); made += 1; } catch (error) { failed.push(`${r.name}: ${error.message}`); }
        }
        await after(`A rule-set decision was recorded for ${count(made, "system")}, entered by you and not verified.${failed.length ? ` Not recorded for ${failed.length}: ${failed[0]}` : ""}`);
      });
      forms.push(action("bulk-rules", "Decide a rule set", K.field("bulk-rules-pack", "Rule set", pack), K.field("bulk-rules-decision", "Decision", decision),
        K.field("bulk-rules-activity", "Business activity", activity), K.field("bulk-rules-basis", "Basis, in one line", basis), go));
    } else reasons.push(can.decide_rules.why);

    if (can.place.allowed) {
      const line = h("input", { type: "text", id: "bulk-line", maxlength: "80" });
      const team = h("input", { type: "text", id: "bulk-team", maxlength: "80" });
      const go = h("button", { type: "button", id: "bulk-place-go" }, "Record for the ticked systems");
      go.addEventListener("click", async () => {
        if ((!line.value.trim() && !team.value.trim()) || !systems().length) { status.textContent = "Tick at least one system and give a line of business, a team or both. Nothing was recorded."; return; }
        status.textContent = "Recording.";
        try {
          const done = await K.send("/v1/inventory/placement", { asset_ids: systems().map((r) => r.id), ...(line.value.trim() ? { line_of_business: line.value.trim() } : {}), ...(team.value.trim() ? { team: team.value.trim() } : {}) });
          await after(done.says);
        } catch (error) { status.textContent = `Not recorded: ${error.message}`; }
      });
      forms.push(action("bulk-place", "Set line of business or team", K.field("bulk-line", "Line of business", line), K.field("bulk-team", "Team", team), go));
    } else reasons.push(can.place.why);

    const why = h("div", { id: "bulk-refused" });
    const said = sample ? ["This is a sample workspace and it is read-only: ticked rows can be exported and nothing else is recorded here. In a workspace of your own you name owners, ask for reviews, decide rule sets and set a line of business or team for the rows you tick."] : reasons;
    Promise.all(said.map((reason) => refused(reason))).then((nodes) => K.fill(why, nodes));
    K.fill(bulk, h("div", { class: "row" }, tally, exportButton, status), forms, why);
    return tally;
  }
  let bulkCount = null;
  const syncBulk = () => {
    bulk.hidden = ticked.size === 0;
    if (bulkCount) bulkCount.textContent = `${count(ticked.size, "row")} ticked`;
  };

  function draw() {
    const keys = shownCols();
    const rows = keep();
    if (view.sort) {
      const by = cols[view.sort].sort || ((r) => String(cols[view.sort].text(r)).toLowerCase());
      const sign = view.dir === "desc" ? -1 : 1;
      rows.sort((a, b) => { const [x, y] = [by(a), by(b)]; return (x < y ? -1 : x > y ? 1 : 0) * sign || a.name.localeCompare(b.name); });
    }
    shown.textContent = filtered() ? `${rows.length} of ${count(page.rows.length, "row")} shown` : totalSays();
    clear.hidden = !(filtered() || view.sort || view.group || view.cols.length);
    if (!rows.length) {
      K.fill(body, h("p", { class: "empty", id: "inv-empty" }, page.rows.length ? "Nothing matches these filters. " : "No system is registered yet, and no source has found one. ",
        page.rows.length ? "Every row is still in the inventory: clear the filters to see them." : h("a", { href: link("/add") }, "Add a systems list")));
      cue.hidden = true;
      return;
    }
    const head = keys.map((key) => {
      const sorted = view.sort === key;
      const button = h("button", { type: "button", class: "sort-head" }, labels.get(key));
      button.addEventListener("click", () => { view.dir = sorted && view.dir === "asc" ? "desc" : "asc"; view.sort = key; apply(); });
      return h("th", { scope: "col", "data-col": key, class: cols[key].num ? "num" : null, "aria-sort": sorted ? (view.dir === "desc" ? "descending" : "ascending") : "none" }, button);
    });
    const all = h("input", { type: "checkbox", id: "tick-all", "aria-label": "Tick every row shown", checked: rows.length > 0 && rows.every((r) => ticked.has(r.id)) });
    all.addEventListener("change", () => { for (const r of rows) { if (all.checked) ticked.add(r.id); else ticked.delete(r.id); } draw(); });
    const line = (r) => {
      const box = h("input", { type: "checkbox", "aria-label": `Tick ${r.name}`, "data-pick": r.id, checked: ticked.has(r.id) });
      box.addEventListener("change", () => { if (box.checked) ticked.add(r.id); else ticked.delete(r.id); all.checked = rows.every((x) => ticked.has(x.id)); syncBulk(); });
      return h("tr", { "data-row": r.id }, h("td", { class: "tick" }, box),
        keys.map((key) => {
          const made = cols[key].cell ? cols[key].cell(r) : cols[key].text(r);
          return key === "name" ? h("th", { scope: "row", class: "name" }, made) : h("td", { class: cols[key].num ? "num" : null, "data-label": labels.get(key) }, made);
        }));
    };
    let lines;
    if (view.group) {
      const of = (r) => ({ owner: r.owner.says, team: r.team.says, line: r.line.says, tier: r.tier.says, stage: r.stage.says })[view.group];
      const found = new Map();
      for (const r of rows) { if (!found.has(of(r))) found.set(of(r), []); found.get(of(r)).push(r); }
      const names = [...found.keys()].sort((a, b) => (LAST.has(a) ? 1 : 0) - (LAST.has(b) ? 1 : 0) || a.localeCompare(b));
      lines = names.flatMap((name) => [h("tr", { class: "group-head" }, h("th", { colspan: String(keys.length + 1), scope: "colgroup" }, `${name} · ${found.get(name).length}`)), ...found.get(name).map(line)]);
    } else lines = rows.map(line);
    const wrap = h("div", { class: "table-wrap inv-wrap", tabindex: "0", role: "region", "aria-label": "Systems. Scrolls sideways when more columns are chosen than fit." },
      h("table", { class: "inv" }, h("thead", {}, h("tr", {}, h("th", { class: "tick" }, all), head)), h("tbody", {}, lines)));
    K.fill(body, wrap);
    // Said once the table is in the page and has a size: whether there is more of it to the right.
    requestAnimationFrame(() => { cue.hidden = !(wrap.scrollWidth > wrap.clientWidth + 1); });
    syncBulk();
  }

  // A change of view is written into the address without leaving the page, so that the rows ticked stay ticked.
  function apply() {
    history.replaceState(null, "", address());
    state.query = new URLSearchParams(location.hash.split("?")[1] || "");
    drawChips(); drawPicker(); drawView(); draw();
    K.slot("pinRefresh");
  }
  const setTo = (held) => {
    Object.assign(view, { ...BLANK, ...(held ? held.table : {}), v: held ? held.id : "" });
    view.c = [...view.c]; view.cols = [...view.cols];
    if (view.type && !Array.from(type.options).some((o) => o.value === view.type)) type.append(h("option", { value: view.type }, `${K.cap(K.words(view.type))} (0)`));
    search.value = view.q; type.value = view.type; grouping.value = view.group;
    apply();
  };

  // The view that is open, said once above the table where it follows a rule or holds something the table does not.
  const about = h("div", { id: "view-about" });
  function drawView() {
    const held = viewOf(view.v);
    const beside = held && held.rule ? held.rule.beside : [];
    K.fill(about,
      !held && q.get("v") && !view.v && !opened && !about.dataset.seen ? h("p", { class: "notice-plain", id: "view-note", role: "status" }, "That view is not here, or it is not one you can open. Every row is shown.") : null,
      held && held.rule ? h("p", { class: "muted small", id: "view-rule" }, `This view follows a rule. ${held.rule.says}.`) : null,
      beside.length ? h("p", { class: "small view-beside", id: "view-beside" }, `Also in this view, and not in this table: `, beside.flatMap((b, i) => [i ? ", " : null, h("a", { href: link(b.href) }, K.named(b.name))]), ".") : null);
    if (menu) menu.draw();
  }

  search.addEventListener("input", () => { view.q = search.value.slice(0, 80); history.replaceState(null, "", address()); if (menu) menu.draw(); draw(); K.slot("pinRefresh"); });
  type.addEventListener("change", () => { view.type = type.value; apply(); });
  grouping.addEventListener("change", () => { view.group = grouping.value; apply(); });
  clear.addEventListener("click", () => {
    about.dataset.seen = "yes";
    setTo(null);
  });

  // What the table is set to, in the words of the line that says what a save will record.
  const setWords = () => {
    const by = page.conditions.filter((c) => view.c.includes(c.key)).map((c) => c.label);
    const kind = Array.from(type.options).find((o) => o.value === view.type);
    const parts = [by.length ? `rows with ${K.list(by)}` : null, view.type && kind ? `type ${kind.textContent.replace(/ \(\d+\)$/, "")}` : null, view.q.trim() ? `the words "${view.q.trim()}"` : null,
      view.sort ? `sorted by ${labels.get(view.sort)}${view.dir === "desc" ? ", last first" : ""}` : null,
      view.group ? `grouped by ${page.groupings.find((g) => g.key === view.group).label.toLowerCase()}` : null, view.cols.length ? `${view.cols.length + 1} chosen columns` : null].filter(Boolean);
    const held = viewOf(view.v);
    return parts.length ? parts.join("; ") : held && held.rule ? "the rule it follows now" : "every row, as the table first shows them. Set a condition, a filter or an order first";
  };
  const readViews = async () => { kept = await get("/v1/views"); menu.set(kept); K.slot("pinsRead"); };
  const menu = kept && (kept.plan.allowed || sample) ? viewsMenu({ kept, current: () => view, words: setWords, open: setTo,
    saved: async (made) => { await readViews(); about.dataset.seen = "yes"; setTo(viewOf(made.id)); }, removed: async (gone) => { await readViews(); if (view.v === gone.id) { view.v = ""; apply(); } else drawView(); } }) : null;

  drawChips(); drawPicker(); drawView();
  bulkCount = drawBulk();
  draw();

  // On a plan without saved views the reason is said, and the names of those that are kept with it. No row, condition
  // or count above depends on it.
  let views = null;
  if (kept && !kept.plan.allowed && savePlan && !sample) {
    views = savePlan({ message: kept.plan.says });
    if (kept.views.length) views.append(h("p", { class: "muted small", id: "views-kept" }, `${count(kept.views.length, "saved view")} ${kept.views.length === 1 ? "is" : "are"} kept and will open again on a plan that includes them: `, kept.views.flatMap((v, i) => [i ? ", " : null, K.named(v.name)]), "."));
  }

  return [
    chips,
    h("div", { class: "inv-tools", id: "inv-tools" }, search, type, grouping, picker, menu ? menu.node : null, clear, shown),
    about, body, cue, bulk,
    h("p", { class: "muted small", id: "coverage-line" }, h("span", { id: "coverage-says" }, page.measures.coverage.says), ". ",
      h("a", { href: link("/inventory/coverage") }, "How this is counted"), download ? [" · ", download] : null),
    page.rows.some((r) => r.stage.rail) ? h("p", { class: "muted small", id: "rail-key" }, `The marks in the Stage column are a system's stages, in order: ${page.stages.join(", ")}. A filled mark is recorded, a half mark is under way, a ring is open, a diamond is disputed.`) : null,
    views,
  ];
}

// --- Coverage: the one page ------------------------------------------------------------------------------------

export async function coverageTab() {
  const { h } = K;
  const [m, conditions] = await Promise.all([K.slot("measures"), K.slot("conditions")]);
  if (!m) return [h("p", { class: "empty" }, "The counts could not be read just now.")];
  const three = ["approved", "assessed", "reviewed"].map((key) => m[key]);
  const drawn = three.filter((x) => x.figure !== null && x.of > 0);
  const groups = new Map();
  for (const c of conditions || []) { if (!groups.has(c.group_says)) groups.set(c.group_says, []); groups.get(c.group_says).push(c); }
  return [
    h("div", { class: "card", id: "coverage-card" },
      h("p", { class: "counts-lead", id: "coverage-sentence" }, `${m.coverage.says}.`),
      h("p", { class: "muted small" }, m.coverage.rule, " ", h("a", { href: K.link("/sources") }, "Each source, and how current it is")),
      h("p", { id: "population-says" }, m.population.says),
      h("p", { class: "muted small", id: "population-rule" }, m.population.rule),
      h("ul", { class: "plain-list small", id: "population-beside" }, m.population.beside.filter((b) => b.figure > 0 || b.key === "rows").map((b) => h("li", {}, b.says)))),
    h("div", { class: "card", id: "three-measures" },
      h("h3", {}, "Approved, assessed and reviewed"),
      h("p", { class: "muted small" }, "Three different measures over the same systems. One never stands in for another."),
      drawn.length ? h("div", { class: "graph-scroll plain", id: "measure-bars" }, K.viz.bars({ label: "How many systems are approved, assessed against a rule set and reviewed",
        rows: drawn.map((x) => ({ label: x.label, value: x.figure, of: x.of, tone: x.figure === x.of ? "ok" : "warn", note: `${x.figure} of ${x.of}` })) })) : null,
      h("dl", { class: "terms", id: "measure-rules" }, three.map((x) => [h("dt", {}, x.label), h("dd", {}, `${x.says}. ${x.rule}`)]))),
    conditions && conditions.length ? h("div", { class: "card", id: "condition-card" },
      h("h3", {}, "What each condition counts"),
      h("p", { class: "muted small" }, "A condition is a chip above the Systems table. Each counts the rows you are shown and nothing else."),
      [...groups.entries()].map(([name, list]) => [h("h4", {}, name),
        h("ul", { class: "plain-list", id: null, "data-conditions": name }, list.map((c) => h("li", { "data-condition": c.key }, h("strong", {}, c.label), ` · ${c.count} · `, h("span", { class: "muted" }, c.says))))])) : null,
  ];
}

// --- the People lens (INV-7) and the one add flow (PPL-3) --------------------------------------------------------

// Used on the People page, and beside a list of people wherever an owner is chosen: there "done" takes the person who
// was added or found and the page is not drawn again.
export function addPerson(page, { done: finished = null, summary = "Add a person", open = null } = {}) {
  const { h } = K;
  const name = h("input", { type: "text", id: "person-name", maxlength: "120", autocomplete: "off" });
  const team = h("input", { type: "text", id: "person-team", maxlength: "80", autocomplete: "off" });
  const role = h("select", { id: "person-role" }, h("option", { value: "" }, "No role here: a name on the staff list"), page.roles.map((r) => h("option", { value: r.role }, r.title)));
  const signIn = h("select", { id: "person-sign-in" }, h("option", { value: "" }, "Choose a local sign-in"), page.sign_ins.map((s) => h("option", { value: s.key }, s.name ? `${s.label} · ${s.name}` : s.label)));
  const access = h("div", { class: "row", id: "person-access", hidden: true }, K.field("person-sign-in", "Their local sign-in", signIn),
    h("p", { class: "muted small" }, "A local stand-in with no password. Nothing is sent to them: tell them yourself which one is theirs."));
  role.addEventListener("change", () => { access.hidden = !role.value; });
  const status = h("p", { class: "muted", role: "status", id: "person-status" });
  const asked = h("div", { id: "person-match" });
  const body = (extra) => ({ name: name.value.trim(), ...(team.value.trim() ? { team: team.value.trim() } : {}), ...(role.value ? { role: role.value, sign_in: signIn.value } : {}), ...extra });
  const done = finished || ((made) => { K.state.personAdded = made.says; K.render(); });
  const sendIt = async (extra) => {
    status.textContent = "Recording.";
    try {
      const made = await K.send("/v1/people/records", body(extra));
      if (made.status !== "match") { done(made); return; }
      status.textContent = K.worded(made.says);
      K.fill(asked, made.matches.map((m, i) => {
        const yes = h("button", { type: "button", id: `person-same-${i}` }, "Yes, the same person");
        yes.addEventListener("click", () => sendIt({ same_as: m.id }));
        return h("div", { class: "match-ask" }, h("p", { class: "match-question" }, m.says), yes);
      }), (() => { const no = h("button", { type: "button", id: "person-new" }, "No, somebody new"); no.addEventListener("click", () => sendIt({ same_as: "new" })); return h("div", { class: "row" }, no); })());
    } catch (error) { status.textContent = `Not recorded: ${error.message}`; }
  };
  const go = h("button", { type: "button", id: "person-add-go", class: "primary" }, "Add");
  go.addEventListener("click", () => {
    K.fill(asked);
    if (!name.value.trim()) { status.textContent = "Give their name. Nothing was recorded."; return; }
    if (role.value && !signIn.value) { status.textContent = "Choose which local sign-in is theirs, or leave the role out. Nothing was recorded."; return; }
    sendIt({});
  });
  return h("details", { class: "card section", id: "add-person", open: open === null ? K.state.query.get("add") === "1" : open }, h("summary", {}, summary),
    h("p", { class: "muted small" }, "For somebody who is on no staff list yet. If somebody like them is already here you are asked whether it is the same person before anything is added."),
    h("div", { class: "form-grid" }, K.field("person-name", "Their name", name), K.field("person-team", "Team (optional)", team),
      page.can_give ? K.field("person-role", "A role in this workspace (optional)", role) : null),
    access, h("div", { class: "row" }, go), status, asked);
}

export async function peopleTab() {
  const { h, link, table, tag, named } = K;
  const page = await K.get("/v1/inventory/people");
  const flash = K.state.personAdded;
  K.state.personAdded = null;
  const systems = (p) => [p.systems.accountable ? `${p.systems.accountable} accountable` : null, p.systems.technical ? `${p.systems.technical} technical` : null,
    p.systems.deputy ? `${p.systems.deputy} deputy` : null].filter(Boolean).join(", ") || "None";
  return [
    flash ? h("p", { class: "verdict ok", id: "person-result", role: "status" }, flash) : null,
    h("div", { id: "people-table" }, table([
      { label: "Name", cell: (p) => h("a", { href: link(`/owners/${p.id}`) }, named(p.name)) },
      { label: "Team", cell: (p) => (p.team ? named(p.team) : h("span", { class: "muted" }, NOT_RECORDED)) },
      { label: "Status", cell: (p) => tag(p.status_says, p.state === "active" ? "plain" : "medium") },
      { label: "Leaving", cell: (p) => (p.leaving ? dayWords(p.leaving) : p.state === "departed" && p.end_date ? `Left ${dayWords(p.end_date)}` : h("span", { class: "muted" }, "No date")) },
      { label: "Systems", cell: (p) => systems(p) },
      { label: "Open items", num: true, cell: (p) => (p.open_items ? h("strong", {}, p.open_items) : h("span", { class: "muted" }, "0")) },
      { label: "Access here", cell: (p) => (p.access ? p.access.title : h("span", { class: "muted" }, "None")) },
    ], page.people, "Nobody is named on a system yet. Add a staff list and a systems list, or add a person below.")),
    page.others_says ? h("p", { class: "muted small", id: "people-others" }, page.others_says, " ", h("a", { href: link("/sources") }, "The staff list is under Settings"), ".") : null,
    page.can_add ? addPerson(page) : await refused(page.why_not, "add-person-why"),
  ];
}

// --- one record per person (PPL-1, PPL-4) ----------------------------------------------------------------------

export async function personRecord(id) {
  const { h, link, table, named } = K;
  const page = await quiet(K.get(`/v1/people/records/${id}`));
  if (!page) return null;
  const p = page.person;
  const flash = K.state.personAccess;
  K.state.personAccess = null;
  const roleTable = (title, rows, emptyText) => h("div", { class: "role-list", "data-role": title },
    h("h3", {}, `${title} · ${rows.length}`),
    rows.length ? table([
      { label: "System", cell: (s) => h("a", { href: link(`/asset/${s.id}`) }, named(s.name)) },
      { label: "Stage", cell: (s) => s.stage },
      { label: "Next review", cell: (s) => (s.next_review.date ? [dayWords(s.next_review.date), s.next_review.overdue ? h("span", { class: "flag small" }, " Overdue") : null] : h("span", { class: "muted" }, NOT_RECORDED)) },
    ], rows) : h("p", { class: "muted small" }, emptyText));

  let give = null;
  if (page.can.tie) {
    const role = h("select", { id: "give-role" }, page.roles.map((r) => h("option", { value: r.role, selected: r.role === "owner" }, r.title)));
    const signIn = h("select", { id: "give-sign-in" }, h("option", { value: "" }, "Choose a local sign-in"), page.sign_ins.map((s) => h("option", { value: s.key }, s.name ? `${s.label} · ${s.name}` : s.label)));
    const status = h("span", { class: "muted small", role: "status", id: "give-status" });
    const go = h("button", { type: "button", id: "give-go" }, "Give this role");
    go.addEventListener("click", async () => {
      if (!signIn.value) { status.textContent = "Choose which local sign-in is theirs. Nothing was recorded."; return; }
      status.textContent = "Recording.";
      try { const made = await K.send(`/v1/people/records/${p.id}/access`, { sign_in: signIn.value, role: role.value }); K.state.personAccess = made.says; K.render(); } catch (error) { status.textContent = `Not recorded: ${error.message}`; }
    });
    const member = h("select", { id: "tie-member" }, h("option", { value: "" }, "Choose a member"), page.members.map((m) => h("option", { value: m.key }, `${m.label} · ${m.title}`)));
    const tieStatus = h("span", { class: "muted small", role: "status", id: "tie-status" });
    const tie = h("button", { type: "button", id: "tie-go" }, "This member is this person");
    tie.addEventListener("click", async () => {
      if (!member.value) { tieStatus.textContent = "Choose the member. Nothing was recorded."; return; }
      try { const made = await K.send(`/v1/people/records/${p.id}/access`, { sign_in: member.value }); K.state.personAccess = made.says; K.render(); } catch (error) { tieStatus.textContent = `Not recorded: ${error.message}`; }
    });
    give = h("div", { class: "card", id: "give-access" },
      h("h3", {}, page.can.give_access ? `Give ${p.name} a role here` : `Say which sign-in is ${p.name}'s`),
      h("p", { class: "muted small" }, `${page.sign_in_says} Nothing is sent to them.`),
      !page.can.give_access ? h("p", { class: "muted small", id: "no-new-role" }, "They are leaving, so no new role is given to them. A sign-in they already hold can still be tied to them.")
        : page.sign_ins.length ? h("div", { class: "row" }, K.field("give-role", "Role", role), K.field("give-sign-in", "Their local sign-in", signIn), go, status)
          : h("p", { class: "muted small" }, "Every local sign-in of this build already holds a role here."),
      page.members.length ? h("div", { class: "row" }, K.field("tie-member", page.can.give_access ? "Or somebody who is already a member" : "A member of this workspace", member), tie, tieStatus) : null);
  }

  let attest = null;
  if (page.can.attest) {
    attest = h("div", { class: "card", id: "attest" },
      h("h3", {}, "Record your review"),
      h("p", { class: "muted small" }, "For a system you are accountable for: you looked at it, it is kept, and this is when you will look again. It is recorded under your own sign-in, entered by you and not verified."),
      page.systems.accountable.map((s, i) => {
        const next = h("input", { type: "date", id: `attest-date-${i}` });
        const status = h("span", { class: "muted small", role: "status", id: `attest-status-${i}` });
        const go = h("button", { type: "button", id: `attest-go-${i}` }, "Record my review");
        go.addEventListener("click", async () => {
          if (!next.value) { status.textContent = "Give the date of the next review. Nothing was recorded."; return; }
          try { const made = await K.send(`/v1/assets/${s.id}/attestation`, { next_review: next.value }); K.state.personAccess = made.says; K.render(); } catch (error) { status.textContent = `Not recorded: ${error.message}`; }
        });
        return h("div", { class: "row" }, h("strong", {}, named(s.name)), K.field(`attest-date-${i}`, "Next review", next), go, status);
      }));
  }

  return {
    page,
    facts: h("dl", { class: "facts", id: "person-facts" },
      h("div", {}, h("dt", {}, "Team"), h("dd", {}, p.team || NOT_RECORDED)),
      h("div", {}, h("dt", {}, "Status"), h("dd", {}, p.status_says)),
      h("div", {}, h("dt", {}, p.state === "departed" ? "Left" : "Leaving"), h("dd", {}, p.end_date ? dayWords(p.end_date) : "No date recorded")),
      h("div", {}, h("dt", {}, "Staff ID"), h("dd", { class: p.staff_id ? "mono" : null }, p.staff_id || "Identified by name")),
      h("div", {}, h("dt", {}, "Open items"), h("dd", { class: "num" }, p.open_items))),
    systems: h("section", { id: "person-systems" },
      h("h2", {}, "Systems"),
      roleTable("Accountable for", page.systems.accountable, "Accountable for no system."),
      roleTable("Technical owner of", page.systems.technical, "Technical owner of no system."),
      roleTable("Deputy for", page.systems.deputy, "Deputy for no system.")),
    access: h("section", { id: "person-access" },
      h("h2", {}, "Access"),
      flash ? h("p", { class: "verdict ok", id: "access-result", role: "status" }, flash) : null,
      h("p", { id: "signs-in-as" }, page.access_says),
      give, attest,
      page.attestations.length ? [h("h3", {}, "Reviews recorded for their systems"),
        h("ul", { class: "plain-list", id: "attestations" }, page.attestations.map((a) => h("li", {}, h("a", { href: link(`/asset/${a.asset.id}`) }, named(a.asset.name)),
          ` · next review ${dayWords(a.next_review)} · ${a.by_says} `, h("span", { class: "muted small" }, K.when(a.at)))))] : null),
  };
}

// --- every table in Inventory says when it scrolls (UI-3) --------------------------------------------------------

// A table wider than the room it has gets one line under it that says so. Its first column stays in view (the
// stylesheet does that), so a row can still be read by its name.
export function cueTables(node) {
  for (const wrap of node.querySelectorAll(".table-wrap:not(.inv-wrap)")) {
    const cue = K.h("p", { class: "muted small scroll-cue", hidden: true }, "More columns than fit: scroll the table sideways. The first column stays in view.");
    wrap.after(cue);
    wrap.classList.add("cued");
    new ResizeObserver(() => { cue.hidden = !(wrap.scrollWidth > wrap.clientWidth + 1); }).observe(wrap);
  }
  return node;
}

// --- the map fits, and can be made larger (UI-4) ---------------------------------------------------------------

// The picture is drawn at its own size. Here it is fitted to the width there is, and three buttons make it larger,
// smaller or fitted again. A box's full name is its title, shown when it is pointed at.
export function fitMap(card) {
  const { h } = K;
  const box = card.querySelector(".graph-scroll");
  const svg = box ? box.querySelector("svg") : null;
  if (!svg || !svg.viewBox || !svg.viewBox.baseVal.width) return card;
  const [full, tall] = [svg.viewBox.baseVal.width, svg.viewBox.baseVal.height];
  let scale = 1;
  const set = (next) => {
    scale = Math.min(2.5, Math.max(0.4, next));
    svg.setAttribute("width", String(Math.round(full * scale)));
    svg.setAttribute("height", String(Math.round(tall * scale)));
    says.textContent = `${Math.round(scale * 100)}%`;
  };
  const fit = () => { const room = box.clientWidth - 24; set(room > 0 ? Math.min(1, room / full) : 1); };
  const says = h("span", { class: "muted small", id: "map-zoom-says", role: "status" });
  const button = (id, label, act) => { const b = h("button", { type: "button", id, class: "quiet-button" }, label); b.addEventListener("click", act); return b; };
  const tools = h("div", { class: "row map-zoom", id: "map-zoom" }, button("map-zoom-out", "Zoom out", () => set(scale / 1.25)), button("map-zoom-in", "Zoom in", () => set(scale * 1.25)),
    button("map-fit", "Fit", fit), says, h("span", { class: "muted small" }, "Drag or scroll the picture to move around it. Point at a box for its full name."));
  // Drag to pan.
  let from = null;
  box.addEventListener("pointerdown", (event) => { if (event.target instanceof Element && !event.target.closest("a")) from = { x: event.clientX, y: event.clientY, left: box.scrollLeft, top: box.scrollTop }; });
  box.addEventListener("pointermove", (event) => { if (from) { box.scrollLeft = from.left - (event.clientX - from.x); box.scrollTop = from.top - (event.clientY - from.y); } });
  for (const end of ["pointerup", "pointerleave", "pointercancel"]) box.addEventListener(end, () => { from = null; });
  box.before(tools);
  // Fitted once the picture is in the page and has a width, and again when that width changes.
  let fittedTo = 0;
  new ResizeObserver(() => { if (box.clientWidth && box.clientWidth !== fittedTo) { fittedTo = box.clientWidth; fit(); } }).observe(box);
  return card;
}

// --- install ---------------------------------------------------------------------------------------------------

export function install(kit) {
  K = kit;
  const read = async () => quiet(kit.get("/v1/inventory/measures"));
  // One population, three measures and one coverage sentence, for any screen that states one (INF-1 to INF-3).
  kit.provide("measures", async () => {
    const page = await read();
    return page ? { population: page.population, approved: page.approved, assessed: page.assessed, reviewed: page.reviewed, coverage: page.coverage, as_of: page.as_of } : null;
  });
  // The counted conditions, each with the address of the table filtered by it.
  kit.provide("conditions", async () => {
    const page = await read();
    return page ? page.conditions.map((c) => ({ ...c, href: kit.link("/inventory/systems", { c: c.key }) })) : null;
  });
  // A link to the one record of a person.
  kit.provide("personRecord", (personId, label) => (kit.ID.test(personId || "") && String(personId).startsWith("per_")
    ? kit.h("a", { class: "person-link", href: kit.link(`/owners/${personId}`) }, label || "Open their record") : null));
}
