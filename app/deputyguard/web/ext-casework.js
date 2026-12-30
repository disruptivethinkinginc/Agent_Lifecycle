// DeputyGuard console: package "casework" of the next build.
//
// The work inside a case, for the person whose step it is:
//
//   Next step        at the top of every case page: what is due, whose it is, and the control when it is the reader's
//   Assess systems   rule-set decisions several at a time, and the second check by somebody else
//   Who owes each    a person and a date for every piece of evidence nobody was asked for, and what they answered
//   Notice           who sends it, this workspace's own target, and that it went. DeputyGuard sends nothing
//   Asked of you     what a person is asked for by name, on their own page, whatever their role
//   A row            handed over, put off until a date or commented on
//
// Offered to other packages: kit.slot("nextStep", { kind, id }) gives the same panel for a page outside the case,
// where each control is a link to the case's own page.
//
// What a reader may do is decided by the service and read from its answers. A sample is read-only: there a control is
// drawn shut, with the reason. Everything typed is shown as text, and nothing here reaches a network or is kept.

export const WRITES = [
  /^\/v1\/applicability\/decisions$/, /^\/v1\/applicability\/second-checks$/,
  /^\/v1\/evidence-owed\/assignments$/, /^\/v1\/evidence-owed\/answers$/, /^\/v1\/evidence-owed\/exceptions$/,
  /^\/v1\/exceptions\/exc_[0-9a-f]{20}\/answers$/,
  /^\/v1\/incidents\/inc_[0-9a-f]{20}\/notice-plan$/,
  /^\/v1\/offboardings\/off_[0-9a-f]{20}\/outcomes$/,
  /^\/v1\/workbench\/items\/reassignment$/, /^\/v1\/workbench\/items\/snooze$/, /^\/v1\/workbench\/items\/comments$/,
];

let K = null;
const READ_ONLY = "This sample is read-only. Create a workspace of your own to do this.";
const PATHS = { request: "/requests/", incident: "/incident/", exception: "/exception/", matter: "/matter/", quarantine: "/quarantine/",
  retirement: "/retirement/", destruction: "/destruction/", offboarding: "/offboarding/" };

// --- small pieces ------------------------------------------------------------------------------------------------

const text = (id, attrs = {}) => K.h("input", { type: "text", id, autocomplete: "off", ...attrs });
const date = (id, attrs = {}) => K.h("input", { type: "date", id, ...attrs });
const moment = (id, attrs = {}) => K.h("input", { type: "datetime-local", id, ...attrs });
const choice = (id, pairs, attrs = {}) => K.h("select", { id, ...attrs }, pairs.map(([value, label]) => K.h("option", { value }, label)));
const filled = (pairs) => Object.fromEntries(pairs.filter(([, value]) => value !== null && value !== undefined && String(value).trim() !== ""));
const quiet = (promise, other = null) => promise.catch(() => other);
const HERE = new Set(["active", "on_leave"]);
// The people who can be given something: whoever the current staff list shows as working here.
const staff = async () => (await quiet(K.get("/v1/owners"), { owners: [] })).owners.filter((o) => HERE.has(o.roster_status)).map((o) => ({ id: o.id, name: o.display_name }));

function openTo(el) {
  for (let up = el; up; up = up.parentElement) if (up.tagName === "DETAILS") up.open = true;
  el.scrollIntoView({ block: "start" });
  scrollBy(0, -72);
  (el.querySelector("summary, input, select, textarea, button") || el).focus({ preventScroll: true });
}

// --- the controls this package draws itself, each for the reader the service says may use it ---------------------

const running = (c) => c.legal_due_utc && !c.receipt && ["running", "precautionary", "overdue"].includes(c.status);

const BUILD = {
  // Who sends the notice, and this workspace's own earlier date for each clock.
  "notice-plan": async (id) => {
    const { h, field, recorder } = K;
    const [inc, people] = await Promise.all([K.get(`/v1/incidents/${id}`), staff()]);
    if (!inc.can.plan) return null;
    const sender = h("select", { id: "plan-sender" }, K.options(people, "Choose who sends it"));
    if (inc.sender && people.some((p) => p.id === inc.sender.id)) sender.value = inc.sender.id;
    const clocks = inc.clocks.filter(running);
    const targets = clocks.map((c, n) => [c, moment(`plan-target-${n}`, { value: c.internal_target_local ? c.internal_target_local.slice(0, 16) : null }), c.internal_target_local ? c.internal_target_local.slice(0, 16) : ""]);
    return h("div", { class: "cw-form", id: "notice-plan" },
      field("plan-sender", "Who sends the notice", sender),
      targets.map(([c, input], n) => field(`plan-target-${n}`, `Your own target for ${c.obligation.title}, before its legal date`, input)),
      h("p", { class: "muted small" }, "A target is this workspace's own. The legal date stays as it was worked out. DeputyGuard sends nothing and tells nobody: tell the person yourself."),
      h("div", { class: "row" }, recorder("plan-save", inc.sender ? "Record the change" : "Name the sender", true, () => {
        const moved = targets.filter(([, input, before]) => input.value && input.value !== before).map(([c, input]) => ({ clock_id: c.id, at: input.value }));
        return { ...filled([["sender_id", sender.value]]), ...(moved.length ? { targets: moved } : {}) };
      }, `/v1/incidents/${id}/notice-plan`)));
  },
  // The notice went: when, and where its receipt is kept.
  "notice-receipt": async (id) => {
    const inc = await K.get(`/v1/incidents/${id}`);
    const clocks = inc.clocks.filter(running);
    return clocks.length ? receiptForm("notice-receipt", clocks.map((c) => ({ id: c.id, title: c.obligation.title, to: c.recipient, due_local: c.legal_due_local, zone: c.zone }))) : null;
  },
  // A message for the person a case was given to. DeputyGuard sends none of it.
  "remind-owner": async (id) => {
    const { h } = K;
    const e = await K.get(`/v1/exceptions/${id}`);
    if (!e.can.answer || !e.owner || !e.owner.name) return null;
    const message = await K.slot("outbox", { id: `exception-reminder:${id}`, to: e.owner.name, about: `${e.number} is waiting for you`, restricted: "compliance.read",
      text: `${e.number} was given to you: ${e.gap_says}. It is due on ${K.worded(e.due)}. Please say where it is kept, or that it cannot be supplied and why. If you sign in to DeputyGuard, it is under My systems.` });
    return h("div", { class: "cw-form", id: "remind-owner" }, h("h4", {}, `Remind ${e.owner.name}`), message);
  },
  // What the person it was given to answered, in their own name or written down by the compliance officer.
  "case-answer": async (id) => {
    const e = await K.get(`/v1/exceptions/${id}`);
    if (!e.can.answer) return null;
    return answerForm("case-answer", { type: "exception", case_id: id, evidence: Boolean(e.evidence) }, e.owner && e.owner.name ? `What ${e.owner.name} answered` : "The answer");
  },
  // One outcome for one system of a person who is leaving.
  "off-outcomes": async (id) => {
    const { h, field, recorder } = K;
    const [off, people] = await Promise.all([K.get(`/v1/offboardings/${id}`), staff()]);
    if (!off.can_change || !off.systems.length) return null;
    const open = off.systems.filter((s) => !s.settled);
    const which = choice("outcome-system", [...open, ...off.systems.filter((s) => s.settled)].map((s) => [s.asset.id, `${s.asset.name}${s.outcome ? ` · ${s.outcome.says.toLowerCase()}` : ""}`]));
    const what = choice("outcome-what", [["transfer", "Transfer to a new owner"], ["turn_off", "Turn it off"], ["confirm_first", "Confirm something first"]]);
    const who = h("select", { id: "outcome-owner" }, K.options(people.filter((p) => p.id !== off.person.id), "Choose a person"));
    const note = text("outcome-note", { maxlength: "300" });
    const whoField = field("outcome-owner", "Who is asked to take it over", who);
    const noteLabel = h("label", { for: "outcome-note" });
    const SAYS = { transfer: "They accept or decline from their own workbench. Nobody accepts for them, and no access is moved.",
      turn_off: "Follow it on a retirement case of its own. Nothing is switched off from here.",
      confirm_first: "Kept on this record until you choose its outcome." };
    const says = h("p", { class: "muted small", role: "status" });
    const show = () => {
      whoField.hidden = what.value !== "transfer";
      noteLabel.textContent = what.value === "confirm_first" ? "What has to be confirmed first" : "A note (optional)";
      says.textContent = SAYS[what.value];
    };
    what.addEventListener("change", show);
    show();
    return h("div", { class: "cw-form", id: "off-outcomes" },
      h("div", { class: "cw-grid" }, field("outcome-system", "System", which), field("outcome-what", "What happens to it", what), whoField,
        h("div", { class: "field" }, noteLabel, note)), says,
      h("div", { class: "row" }, recorder("outcome-save", "Record the outcome", true, () => filled([["asset_id", which.value], ["outcome", what.value],
        ["new_owner_id", what.value === "transfer" ? who.value : ""], ["note", note.value]]), `/v1/offboardings/${id}/outcomes`)));
  },
};

// "It went": for a clock on its incident's page, and for a named sender on their own.
function receiptForm(id, clocks, after) {
  const { h, field } = K;
  const slug = id.slice(0, 40);
  const which = choice(`${slug}-clock`, clocks.map((c) => [c.id, c.title]));
  const done = moment(`${slug}-at`);
  const where = text(`${slug}-ref`, { maxlength: "200", placeholder: "Portal receipt number, or where the email is kept" });
  const zone = clocks[0].zone;
  // The path names the clock that is chosen, so the button works it out when it is pressed.
  const status = h("span", { class: "muted small", role: "status" });
  const button = h("button", { type: "button", class: "primary", id: `${slug}-save` }, "Record that it went");
  button.addEventListener("click", async () => {
    status.textContent = "Recording.";
    try {
      await K.send(`/v1/deadlines/${which.value}/receipt`, { done_at: done.value, reference: where.value });
      if (after) after(); else K.render();
    } catch (error) { status.textContent = `Not recorded: ${error.message}`; }
  });
  return h("div", { class: "cw-form", id },
    clocks.length > 1 ? field(`${slug}-clock`, "Which notice", which) : h("p", {}, h("strong", {}, clocks[0].title), clocks[0].to ? `, to ${clocks[0].to}` : ""),
    h("div", { class: "cw-grid" }, field(`${slug}-at`, `When it went${zone ? `, ${K.zoneWords(zone)}` : ""}`, done), field(`${slug}-ref`, "Its reference", where)),
    h("p", { class: "muted small" }, "DeputyGuard sends nothing. This is your record that you sent it: entered by you, not verified."),
    h("div", { class: "row" }, button, status));
}

// Where it is kept, or that it cannot be supplied. The same two answers for evidence that is owed and for a case.
function answerForm(id, about, title) {
  const { h, field, recorder } = K;
  const slug = id.slice(0, 40);
  const response = choice(`${slug}-response`, [["supplied", "It is kept here"], ["cannot_supply", "It cannot be supplied"]]);
  const note = text(`${slug}-note`, { maxlength: "200" });
  const label = h("label", { for: `${slug}-note` });
  const dated = date(`${slug}-dated`);
  const datedField = field(`${slug}-dated`, "The date on it", dated);
  const needsDate = about.type === "evidence" || about.evidence;
  const show = () => {
    const supplied = response.value === "supplied";
    label.textContent = supplied ? "Where it is kept: a reference, never the document" : "Why it cannot be supplied";
    datedField.hidden = !supplied || !needsDate;
  };
  response.addEventListener("change", show);
  show();
  const build = () => {
    const supplied = response.value === "supplied";
    const day = supplied && needsDate ? dated.value : "";
    if (about.type === "exception") return { response: response.value, note: note.value, ...filled([["dated", day]]) };
    return { kind: about.kind, response: response.value, ...filled([["asset_id", about.asset_id], [supplied ? "reference" : "reason", note.value], ["dated", day]]) };
  };
  const path = about.type === "exception" ? `/v1/exceptions/${about.case_id}/answers` : "/v1/evidence-owed/answers";
  return h("div", { class: "cw-form", id }, title ? h("h4", {}, title) : null,
    h("div", { class: "cw-grid" }, field(`${slug}-response`, "Answer", response), h("div", { class: "field" }, label, note), datedField),
    h("p", { class: "muted small" }, "Kept as entered by you, not verified. An answer closes nothing by itself."),
    h("div", { class: "row" }, recorder(`${slug}-save`, "Record the answer", true, build, path)));
}

// --- Next step, on every case page -------------------------------------------------------------------------------

// What a button says when the control stands further down the page, or on another one.
const GO = { checks: "Go to the checks", "case-checks": "Go to the checks", "readings-import": "Go to the import", manifest: "Go to the disposal list",
  activity: "Go to the activity", remains: "Go to what remains", "off-tasks": "Go to the tasks", three: "Go to the comparison" };
const OPEN = { dispose: "Plan its disposal", import: "Add a list", question: "Answer the question", retire: "Open the retirement case", turn_off: "Open it" };
// What a case page keeps within reach although it is not due: shut, under the panel.
const ALSO = { incident: [["notice-plan", "Change who sends the notice, or a target"]], exception: [["remind-owner", "Remind the person it was given to"], ["case-answer", "Record what they answered"]],
  offboarding: [["off-outcomes", "Change the outcome of a system"]] };

function dueWords(s, asOf) {
  if (!s.due) return null;
  // On the case's own page a legal date stands once, under Clocks. The panel says how long is left.
  if (s.legal && asOf) {
    const hours = Math.floor((new Date(s.due) - new Date(asOf)) / 3600000);
    return hours < 0 ? "Legal deadline passed" : `Legal deadline in ${hours} h`;
  }
  const at = s.due_local ? K.there(s.due_local, s.zone) : K.worded(s.due.slice(0, 10));
  return s.legal ? `Legal deadline ${at}` : `Due ${at}`;
}

async function panel(kind, id, node) {
  const { h } = K;
  const page = await K.get("/v1/cases/next-step", { kind, case_id: id });
  const drawn = new Set();
  const items = [];
  for (const [n, s] of page.steps.entries()) {
    let control = null;
    if (s.can && s.href) control = h("a", { class: `next${n ? " quiet" : ""}`, href: hrefOf(s.href) }, OPEN[s.key] || "Open it");
    else if (s.can && s.control && !node) control = h("a", { class: "next quiet", href: K.link(`${PATHS[kind]}${id}`, { at: s.control }) }, "Open the case");
    else if (s.can && s.control && !drawn.has(s.control)) {
      const own = BUILD[s.control] ? await quiet(BUILD[s.control](id)) : null;
      const there = own || node.querySelector(`#${CSS.escape(s.control)}`);
      if (there && (own || s.place === "move")) {
        drawn.add(s.control);
        if (there.tagName === "DETAILS" && n === 0) there.open = true;
        control = there;
      } else if (there) {
        control = h("button", { type: "button", class: n ? null : "primary" }, GO[s.control] || (s.control.startsWith("hold-notices-") ? "Go to the notices" : "Go to the form"));
        control.addEventListener("click", () => openTo(there));
      }
    }
    const due = dueWords(s, node ? page.as_of : null);
    items.push(h("li", { class: `ns-step${s.mine ? " mine" : ""}`, "data-step": s.key, "data-mine": String(s.mine) },
      h("p", { class: "ns-ask" }, s.ask),
      h("p", { class: "ns-who" }, s.mine ? h("strong", {}, "You") : h("span", {}, "Waits on ", h("strong", {}, K.named(s.who.says))), due ? h("span", { class: `ns-due${s.legal ? " legal" : ""}` }, due) : null),
      s.why ? h("p", { class: "muted small ns-why" }, s.why) : null,
      s.why_not ? h("p", { class: "small ns-shut" }, s.why_not) : null,
      control ? h("div", { class: "ns-act" }, control) : null));
  }
  const also = [];
  if (node && !page.read_only) {
    for (const [control, label] of ALSO[kind] || []) {
      if (drawn.has(control)) continue;
      const form = await quiet(BUILD[control](id));
      if (form) also.push(h("details", { class: "evidence no-print cw-also" }, h("summary", {}, label), form));
    }
  }
  return h("section", { class: "card next-step", id: "next-step", "aria-label": "Next step" },
    h("h2", {}, "Next step"),
    items.length ? h("ol", { class: "ns-list" }, items) : null,
    page.done ? h("p", { class: "ns-done" }, page.done, page.related ? [" ", h("a", { href: K.link(page.related.href) }, `Open ${page.related.label}`)] : null) : null,
    page.more ? h("p", { class: "muted small" }, `And ${K.count(page.more, "more step")} after these.`) : null,
    also);
}

// "/asset/agt_…?at=hold-questions", as the service names a screen, to a link of this console.
function hrefOf(href) {
  const [path, query] = href.split("?");
  return K.link(path, query ? Object.fromEntries(new URLSearchParams(query)) : undefined);
}

// Each system of a person who is leaving, with its one outcome and what confirms it.
async function offSystems(id) {
  const { h, table, tag } = K;
  const off = await K.get(`/v1/offboardings/${id}`);
  if (!off.systems.length) return null;
  const left = off.systems.filter((s) => !s.settled).length;
  return h("div", { class: "card", id: "off-systems" },
    h("h3", {}, left ? `One outcome for each system: ${left} of ${off.systems.length} still open` : "Every system has its outcome"),
    table([
      { label: "System", cell: (s) => h("a", { href: K.link(`/asset/${s.asset.id}`) }, K.named(s.asset.name)) },
      { label: "Outcome", cell: (s) => (s.outcome ? [s.outcome.says, s.outcome.new_owner ? h("div", { class: "muted small" }, `To ${s.outcome.new_owner}`) : null] : tag("Not chosen", "medium")) },
      { label: "Where it stands", cell: (s) => [s.confirmed ? tag("Confirmed", "ok") : s.settled ? tag("Agreed, not confirmed", "plain") : tag("Open", "medium"), h("div", { class: "small" }, s.says),
        s.case ? h("a", { href: K.link(s.case.href) }, `Open ${s.case.number}`) : null] },
      { label: "Recorded", cell: (s) => (s.outcome ? h("span", { class: "muted small" }, K.recordedLine(s.outcome.recorded)) : "") },
    ], off.systems));
}

// --- Assess systems: rule-set decisions, several at a time -------------------------------------------------------

const VIEWS = [["not_assessed", "Not assessed"], ["with_counsel", "With counsel"], ["decided", "Waiting for a second check"], ["disputed", "Disputed"], ["reviewed", "Checked"]];
const APPLIES = { applies: "Applies", does_not_apply: "Does not apply", unknown: "Send to counsel" };
let said = null;                                       // what the last record did, said once on the page drawn after it
let chosenView = null;

const tellOnce = (id) => {
  if (!said || said.id !== id) return null;
  const words = said.text;
  said = null;
  return K.h("p", { class: "verdict ok cw-said", role: "status" }, words);
};

async function assess(space) {
  const { h, state } = K;
  const page = await K.get("/v1/obligations");
  const asked = state.query.get("show") || (["assess-form", "second-check-form"].includes(state.query.get("at")) ? "not_assessed" : null);
  if (!page.applicability.length) {
    if (!asked) return null;
    return h("div", { class: "card", id: "assess-form" }, h("h2", {}, "Assess systems against a rule set"),
      h("p", {}, "No rule set is switched on here, so there is nothing to assess a system against. Counsel switches one on under Example rule sets, below."));
  }
  const sample = space.workspace.synthetic;
  const me = state.principal;
  const people = page.can.decide ? await staff() : [];
  const at = `${state.principal}|${state.space || ""}|${location.hash}`;
  let view = chosenView && chosenView.at === at ? chosenView.view : VIEWS.some(([key]) => key === asked) ? asked : "not_assessed";
  const card = h("div", { class: "card", id: "assess-form" });
  const told = tellOnce("assess");
  const live = page.packs.filter((p) => p.state === "active");
  const titled = (id) => (page.packs.find((p) => p.id === id) || { title: id }).title;
  const draw = () => {
    card.id = view === "decided" ? "second-check-form" : "assess-form";
    const shown = page.applicability.filter((r) => r.state === view);
    const counsel = view === "with_counsel" || view === "disputed";
    // Whose turn it is. A question sent to counsel is counsel's, and nobody checks a decision they made.
    const assessing = ["not_assessed", "with_counsel", "disputed"].includes(view);
    const role = view === "decided" ? "a second person: counsel, internal audit or a compliance officer" : counsel ? "counsel" : "the compliance officer";
    const may = view === "decided" ? page.can.review : assessing ? page.can.decide && (!counsel || K.role() === "legal") : false;
    const mineToCheck = (r) => view !== "decided" || r.decided_by !== me;
    const boxes = [];
    const tick = (r) => {
      const box = h("input", { type: "checkbox", "aria-label": `Tick ${r.asset.name}`, "data-pick": r.asset.key || r.asset.id, disabled: !may || !mineToCheck(r) });
      boxes.push([box, r]);
      return box;
    };
    const chips = VIEWS.map(([key, label]) => {
      const n = page.applicability.filter((r) => r.state === key).length;
      const button = h("button", { type: "button", class: "seg", "data-view": key, "aria-pressed": String(key === view) }, `${label} (${n})`);
      button.addEventListener("click", () => { view = key; chosenView = { at, view }; draw(); });
      return button;
    });
    const many = new Set(page.applicability.map((r) => r.pack)).size > 1;
    const list = K.table([
      ...(view === "reviewed" ? [] : [{ label: "Tick", cell: tick }]),
      { label: "System", cell: (r) => [h("a", { href: K.link(`/asset/${r.asset.id}`) }, K.named(r.asset.name || r.asset.key)), h("span", { class: "muted small mono" }, ` ${r.asset.key || ""}`), many ? h("div", { class: "muted small" }, titled(r.pack)) : null] },
      ...(view === "not_assessed" ? [] : [
        { label: view === "with_counsel" ? "Asked" : "Decision", cell: (r) => [view === "with_counsel" ? "Does it apply?" : APPLIES[r.decision] || "", r.activity_words ? h("div", { class: "muted small" }, r.activity_words) : null] },
        { label: "Basis", cell: (r) => r.basis || "" },
        { label: "By", cell: (r) => [r.decided_by ? K.actor(r.decided_by) : "", r.reviewed_by ? h("div", { class: "muted small" }, `Checked by ${K.actor(r.reviewed_by)}`) : null,
          view === "decided" && r.decided_by === me ? h("div", { class: "muted small" }, "Yours, so somebody else checks it") : null] }]),
    ], shown, view === "not_assessed" ? "Every system has been assessed against the rule sets switched on here." : "Nothing here at present.");
    const all = h("button", { type: "button", class: "quiet-button", id: "assess-all" }, "Tick every row");
    all.addEventListener("click", () => { const on = boxes.some(([b]) => !b.disabled && !b.checked); for (const [b] of boxes) if (!b.disabled) b.checked = on; });
    const ticked = () => { const rows = boxes.filter(([b]) => b.checked).map(([, r]) => r); if (!rows.length) throw new Error("Tick at least one row."); return rows; };
    const after = (id, words) => (made) => { said = { id, text: words(made) }; K.render(); };
    const form = !shown.length || view === "reviewed" ? null : view === "decided" ? checkForm(ticked, after) : decideForm(ticked, after, { page, people, live, counsel });
    // Somebody whose decision it is not sees the form shut, with the reason, and no button that would be refused.
    if (form && !may) for (const row of form.querySelectorAll(".row")) row.remove();
    const why = may ? null : sample ? READ_ONLY : `This is recorded by ${role}.`;
    K.fill(card, h("h2", {}, "Assess systems against a rule set"), told,
      h("div", { class: "segs", role: "group", "aria-label": "Which decisions to show" }, chips),
      h("p", { class: "muted small" }, "Nothing is met by default, and no decision here is a legal conclusion."),
      list, shown.length > 1 && may && form ? h("div", { class: "row" }, all) : null,
      form ? h("fieldset", { class: "cw-field", disabled: !may }, h("legend", { class: "sr-only" }, "Record it"), form) : null,
      why && form ? h("p", { class: "small ns-shut" }, why) : null);
  };
  draw();
  return card;
}

function decideForm(ticked, after, { page, people, live, counsel }) {
  const { h, field, recorder } = K;
  const pack = choice("assess-pack", live.map((p) => [p.id, p.title]));
  const decision = choice("assess-decision", (counsel ? ["does_not_apply", "applies"] : ["does_not_apply", "applies", "unknown"]).map((k) => [k, APPLIES[k]]));
  const activity = choice("assess-activity", page.activities.map((a) => [a.activity, a.words]));
  const basis = text("assess-basis", { maxlength: "300" });
  const due = date("assess-due");
  const who = h("select", { id: "assess-owner" }, K.options(people, "Each system's accountable owner"));
  const activityField = field("assess-activity", "What the systems do", activity);
  const evidence = h("div", { class: "cw-grid", id: "assess-evidence" }, field("assess-due", "Evidence of testing is due", due), field("assess-owner", "Who supplies it", who));
  const evidenceSays = h("p", { class: "muted small" }, "Applies also records who is asked for each kind of testing evidence. Nothing is sent to them.");
  const show = () => {
    activityField.hidden = decision.value === "unknown";
    evidence.hidden = evidenceSays.hidden = decision.value !== "applies";
  };
  decision.addEventListener("change", show);
  show();
  return h("div", { class: "cw-form" },
    h("div", { class: "cw-grid" }, live.length > 1 ? field("assess-pack", "Rule set", pack) : null, field("assess-decision", "Decision for the ticked systems", decision), activityField,
      field("assess-basis", "Basis: the evidence or the reasoning, in one line", basis)),
    evidence, evidenceSays,
    h("div", { class: "row" }, recorder("assess-save", "Record the decision", true, () => {
      const rows = ticked();
      const set = live.length > 1 ? pack.value : rows[0].pack;
      if (rows.some((r) => r.pack !== set)) throw new Error("Tick rows of the rule set you chose.");
      return { items: rows.map((r) => ({ asset_id: r.asset.id })), pack: set, decision: decision.value, basis: basis.value,
        ...filled([["activity", decision.value === "unknown" ? "" : activity.value], ["evidence_due", decision.value === "applies" ? due.value : ""], ["evidence_owner_id", decision.value === "applies" ? who.value : ""]]) };
    }, "/v1/applicability/decisions", after("assess", (made) => `${K.count(made.recorded, "decision")} recorded${made.evidence_requests ? `, and ${K.count(made.evidence_requests, "evidence request")}, each with a person and a date` : ""}. ${made.says}`))));
}

function checkForm(ticked, after) {
  const { h, recorder } = K;
  return h("div", { class: "cw-form" },
    h("p", {}, "Read each decision and its basis. To disagree with one, dispute it under Which systems a rule set reaches, below, and say why."),
    h("div", { class: "row" }, recorder("check-save", "Agree with the ticked decisions", true, () => ({ items: ticked().map((r) => ({ id: r.id, revision: r.revision })) }),
      "/v1/applicability/second-checks", after("assess", (made) => `${K.count(made.recorded, "decision")} checked. ${made.says}`))));
}

// --- who owes each piece of evidence -----------------------------------------------------------------------------

async function evidenceOwed(space) {
  const { h, field, recorder, tag } = K;
  const page = await K.get("/v1/assurance-evidence");
  const sample = space.workspace.synthetic;
  const nobody = page.owed.filter((o) => o.state === "not_on_record");
  const asked = page.owed.filter((o) => o.state === "asked");
  const may = page.can.ask;
  const people = may ? await staff() : [];
  const out = [];
  const about = (o) => [o.kind_says, h("div", { class: "muted small" }, o.asset ? `${o.asset.name} (${o.asset.key})` : "The organisation")];
  const told = tellOnce("owed");
  if (nobody.length) {
    const rows = nobody.map((o, n) => ({ o, box: h("input", { type: "checkbox", checked: may, "aria-label": `Tick ${o.kind_says}${o.asset ? ` for ${o.asset.name}` : ""}` }),
      who: h("select", { id: `owe-who-${n}`, "aria-label": "Who owes it" }, K.options(people, "Choose a person")), due: date(`owe-due-${n}`, { "aria-label": "Due" }) }));
    const everyone = h("select", { id: "owe-all-who" }, K.options(people, "Choose a person"));
    const allDue = date("owe-all-due");
    everyone.addEventListener("change", () => { for (const r of rows) if (r.box.checked) r.who.value = everyone.value; });
    allDue.addEventListener("change", () => { for (const r of rows) if (r.box.checked) r.due.value = allDue.value; });
    out.push(h("div", { class: "card", id: "assign-owed" },
      h("h2", {}, `Record who owes each (${nobody.length})`), told,
      h("fieldset", { class: "cw-field", disabled: !may }, h("legend", { class: "sr-only" }, "Who owes each"),
        h("div", { class: "cw-grid" }, field("owe-all-who", "The same person for every ticked row", everyone), field("owe-all-due", "The same date for every ticked row", allDue)),
        K.table([
          { label: "Tick", cell: (r) => r.box }, { label: "Evidence", cell: (r) => about(r.o) },
          { label: "Who owes it", cell: (r) => r.who }, { label: "Due", cell: (r) => r.due },
        ], rows),
        !may ? null : h("div", { class: "row" }, recorder("owe-save", "Record who owes each", true, () => {
          const items = rows.filter((r) => r.box.checked);
          if (!items.length) throw new Error("Tick at least one row.");
          if (items.some((r) => !r.who.value || !r.due.value)) throw new Error("Choose a person and a date for every ticked row.");
          return { items: items.map((r) => ({ kind: r.o.kind, owner_id: r.who.value, due: r.due.value, ...filled([["asset_id", r.o.asset ? r.o.asset.id : ""]]) })) };
        }, "/v1/evidence-owed/assignments", (made) => { said = { id: "owed", text: `${K.count(made.recorded, "request")} recorded. ${made.says}` }; K.render(); }))),
      may ? h("p", { class: "muted small" }, "Nothing is sent to anyone: tell each person yourself.") : h("p", { class: "small ns-shut" }, sample ? READ_ONLY : "The compliance officer records who owes each.")));
  } else if (told) out.push(told);
  if (asked.length) {
    out.push(h("div", { class: "card", id: "asked-for" }, h("h2", {}, `Asked for, and not on record yet (${asked.length})`),
      asked.map((o, n) => h("details", { class: "evidence cw-owed", id: o.at },
        h("summary", {}, `${o.kind_says}${o.asset ? ` · ${o.asset.name}` : ""} · `, h("span", { class: "muted small" }, `${o.who || "a person no longer on the staff list"}, due ${K.worded(o.due)} `),
          o.case ? tag(`${o.case.number} open`, "medium") : o.cannot ? tag("Cannot be supplied", "high") : o.overdue ? tag("Overdue", "high") : null),
        o.cannot ? h("p", {}, `${o.cannot.says}: ${o.cannot.reason}`) : null,
        o.case ? h("p", {}, h("a", { href: K.link(`/exception/${o.case.id}`) }, `Open ${o.case.number}`)) : null,
        !may ? null : [
          (o.cannot || o.overdue) && !o.case ? caseForm(o, n, people) : null,
          o.case ? null : answerForm(`answer-${o.at.slice(5, 55)}`, { type: "evidence", kind: o.kind, asset_id: o.asset ? o.asset.id : "" }, `What ${o.who || "they"} answered`)]))));
  }
  return out;
}

function caseForm(o, n, people) {
  const { h, field, recorder } = K;
  const who = h("select", { id: `gap-owner-${n}` }, K.options(people, "Choose a person"));
  const meanwhile = text(`gap-meanwhile-${n}`, { maxlength: "300" });
  const due = date(`gap-due-${n}`);
  return h("div", { class: "cw-form" }, h("h4", {}, "Open an exception case"),
    h("div", { class: "cw-grid" }, field(`gap-owner-${n}`, "Who works on it", who), field(`gap-due-${n}`, "Due", due), field(`gap-meanwhile-${n}`, "What protects the business meanwhile", meanwhile)),
    h("p", { class: "muted small" }, "The risk owner then accepts the risk until a date or refuses it. The evidence stays missing until it is on record."),
    h("div", { class: "row" }, recorder(`gap-save-${n}`, "Open the case", true, () => ({ kind: o.kind, owner_id: who.value, interim_protection: meanwhile.value, due: due.value,
      ...filled([["asset_id", o.asset ? o.asset.id : ""]]) }), "/v1/evidence-owed/exceptions", (made) => { location.hash = K.link(`/exception/${made.id}`); })));
}

// --- what a person is asked for by name --------------------------------------------------------------------------

// An answer that is given stands. Changing it is one step further away than giving it.
const later = (a, form) => (a.answered ? K.h("details", { class: "evidence" }, K.h("summary", {}, "Change your answer"), form) : form);

async function askedOfMe() {
  const { h, tag } = K;
  const page = await K.get("/v1/me/asked");
  const told = tellOnce("asked");
  if (!page.items.length) return told;
  return h("section", { class: "cw-asked", id: "asked-by-name" }, told,
    h("h2", {}, `Asked of you by name (${page.items.length})`),
    page.items.map((a) => h("div", { class: "card", id: a.id, "data-asked": a.type },
      h("h3", {}, a.title, " ", a.overdue ? tag("Overdue", "high") : null),
      h("p", { class: "ns-who" }, h("span", { class: `ns-due${a.type === "notice" ? " legal" : ""}` }, a.type === "notice" ? `Legal deadline ${K.there(a.due_local, a.zone)}` : `Due ${K.worded(a.due)}`),
        a.target_local ? h("span", {}, `Internal target ${K.there(a.target_local, a.zone)}`) : null),
      h("p", { class: "muted small" }, a.why),
      a.answered ? h("p", { class: "small" }, `${a.answered.says}: ${a.answered.reason}`) : null,
      !page.can.answer ? null : a.type === "notice"
        ? receiptForm(`send-${a.id.slice(6, 46)}`, [{ id: a.clock_id, title: a.title, to: null, due_local: a.due_local, zone: a.zone }])
        : later(a, answerForm(`mine-${a.id.slice(6, 46)}`, a.type === "exception" ? { type: "exception", case_id: a.case_id, evidence: a.evidence }
          : { type: "evidence", kind: a.kind, asset_id: a.asset ? a.asset.id : "" }, null)))),
    h("p", { class: "muted small" }, page.says));
}

// --- one row of the workbench: hand over, put off, comment --------------------------------------------------------

export function itemLine(row) {
  const it = row.item;
  if (!it) return null;
  const { h } = K;
  const parts = [];
  if (it.snoozed) parts.push(h("span", { class: "small wb-item-says" }, `Put off until ${K.worded(it.snoozed.until)}: ${it.snoozed.reason}`));
  if (it.assigned) parts.push(h("span", { class: "small wb-item-says" }, `Handed over by ${it.assigned.by_says}: ${it.assigned.reason}`));
  return parts.length ? parts : null;
}

export function itemControls(row) {
  const it = row.item;
  if (!it || !(it.can.comment || it.can.reassign || it.can.snooze || it.can.wake)) return null;
  const { h } = K;
  const label = [it.can.reassign ? "Hand over" : null, it.can.snooze ? "put off" : null, "comment"].filter(Boolean).join(", ").replace(/, ([^,]*)$/, " or $1");
  const box = h("details", { class: "wb-item", "data-item": row.id }, h("summary", {}, `${label[0].toUpperCase()}${label.slice(1)}${it.comments ? ` (${it.comments})` : ""}`));
  let asked = false;
  box.addEventListener("toggle", async () => {
    if (!box.open || asked) return;
    asked = true;
    const page = await quiet(K.get("/v1/workbench/item", { item: row.id }));
    if (!page) { box.append(h("p", { class: "small" }, "This row has changed. Load the page again.")); return; }
    box.append(...[itemForms(row, page)].flat(Infinity).filter(Boolean));
  });
  return box;
}

let nth = 0;
function itemForms(row, page) {
  const { h, field, recorder, when } = K;
  const n = nth += 1;
  const out = [];
  if (page.history.length) out.push(h("ul", { class: "unknowns wb-item-history" }, page.history.map((e) => h("li", {}, e.text, " ", h("span", { class: "muted small" }, `${e.by_says}, ${when(e.at)}`)))));
  if (row.item.can.wake) out.push(h("div", { class: "row" }, recorder(`item-wake-${n}`, "Put it back in Needs you", false, () => ({ item: row.id }), "/v1/workbench/items/snooze")));
  if (row.item.can.reassign) {
    const to = h("select", { id: `item-to-${n}` }, h("option", { value: "" }, "Choose a person"), page.people.map((p) => h("option", { value: p.key }, p.says)));
    const why = text(`item-why-${n}`, { maxlength: "300" });
    out.push(page.people.length ? h("div", { class: "row wb-item-form" }, field(`item-to-${n}`, "Hand it to", to), field(`item-why-${n}`, "Reason", why),
      recorder(`item-give-${n}`, "Hand it over", false, () => ({ item: row.id, to: to.value, reason: why.value }), "/v1/workbench/items/reassignment"))
      : h("p", { class: "muted small" }, page.nobody));
  }
  if (row.item.can.snooze) {
    const until = date(`item-until-${n}`);
    const because = text(`item-because-${n}`, { maxlength: "300" });
    out.push(h("div", { class: "row wb-item-form" }, field(`item-until-${n}`, "Put it off until", until), field(`item-because-${n}`, "Reason", because),
      recorder(`item-snooze-${n}`, "Put it off", false, () => ({ item: row.id, until: until.value, reason: because.value }), "/v1/workbench/items/snooze")));
  } else if (row.item.why_not_snooze) out.push(h("p", { class: "muted small" }, row.item.why_not_snooze));
  const comment = text(`item-comment-${n}`, { maxlength: "300" });
  out.push(h("div", { class: "row wb-item-form" }, field(`item-comment-${n}`, "Comment", comment),
    recorder(`item-say-${n}`, "Add the comment", false, () => ({ item: row.id, text: comment.value }), "/v1/workbench/items/comments")));
  out.push(h("p", { class: "muted small" }, page.says));
  return out;
}

// --- a quick action that is done on one thing: choose which -------------------------------------------------------

const FOR = {
  quarantine: ["Take a system out of service", "System", (id) => K.link(`/quarantine/new/${id}`), "This opens the preview of what stopping it would involve. Nothing is recorded until you ask for the case there."],
  retirement: ["Start a retirement", "System", (id) => K.link(`/retirement/new/${id}`), "This opens the preview of what ending it for good would involve. Nothing is recorded until you draft the case there."],
  records: ["Record retention", "System", (id) => K.link(`/retention/system/${id}`, { at: "record-form" }), "Records are listed for one system at a time, with how long each set is kept."],
  hold: ["Place a hold", "Matter", (id) => K.link(`/matter/${id}`, { at: "place-hold" }), "A hold is placed under a matter."],
};

async function chooseOne() {
  const { h, field, state } = K;
  const what = state.query.get("for");
  if (what !== "owner" && !Object.hasOwn(FOR, what)) return null;
  const card = (title, ...inside) => h("div", { class: "card no-print", id: "choose-one" }, h("h2", {}, title), inside);
  if (what === "hold") {
    const matters = (await quiet(K.get("/v1/matters"), { matters: [] })).matters;
    if (!matters.length) return card(FOR.hold[0], h("p", {}, "A hold is placed under a matter, and no matter is open. Open one below first."));
    return pickAndGo(card, FOR.hold, matters.map((m) => [m.id, `${m.number} · ${m.title}`]));
  }
  const systems = (await K.get("/v1/agents", { limit: 200 })).agents.map((a) => [a.id, `${a.display_name || a.key}${a.key ? ` (${a.key})` : ""}`]);
  if (!systems.length) return card(what === "owner" ? "Name an owner" : FOR[what][0], h("p", {}, "No system is listed yet. Add a list first."));
  if (what !== "owner") return pickAndGo(card, FOR[what], systems);
  // Naming an owner is one record: which system, and who is asked. They accept or decline under their own name.
  const people = await staff();
  if (!people.length) return card("Name an owner", h("p", {}, "Nobody on a staff list can be named yet. Add a staff list first."));
  const which = choice("choose-system", [["", "Choose a system"], ...systems]);
  const who = h("select", { id: "choose-person" }, K.options(people, "Choose a person"));
  const status = h("span", { class: "muted small", role: "status" });
  const go = h("button", { type: "button", class: "primary", id: "choose-go" }, "Ask them to own it");
  go.addEventListener("click", async () => {
    if (!which.value || !who.value) { status.textContent = "Choose a system and a person. Nothing was recorded."; return; }
    status.textContent = "Recording.";
    try { await K.send(`/v1/assets/${which.value}/owner`, { owner_id: who.value, role: "owner" }); location.hash = K.link(`/asset/${which.value}`); } catch (error) { status.textContent = `Not recorded: ${error.message}`; }
  });
  return card("Name an owner", h("div", { class: "cw-grid" }, field("choose-system", "System", which), field("choose-person", "Who is asked", who)),
    h("p", { class: "muted small" }, "They accept or decline from their own workbench. Nothing is sent."), h("div", { class: "row" }, go, status));
}

function pickAndGo(card, [title, label, to, says], pairs) {
  const { h, field } = K;
  const which = choice("choose-which", [["", `Choose a ${label.toLowerCase()}`], ...pairs]);
  const status = h("span", { class: "muted small", role: "status" });
  const go = h("button", { type: "button", class: "primary", id: "choose-go" }, "Continue");
  go.addEventListener("click", () => { if (which.value) location.hash = to(which.value); else status.textContent = `Choose a ${label.toLowerCase()} first.`; });
  return card(title, field("choose-which", label, which), h("p", { class: "muted small" }, says), h("div", { class: "row" }, go, status));
}

// --- install -----------------------------------------------------------------------------------------------------

export function install(kit) {
  K = kit;
  for (const kind of Object.keys(PATHS)) kit.extend(`${kind}.top`, ({ id, node }) => panel(kind, id, node), true);
  kit.extend("offboarding.top", ({ id }) => offSystems(id));
  kit.extend("obligations.top", ({ space }) => assess(space));
  kit.extend("assurance.top", ({ space }) => evidenceOwed(space));
  kit.extend("mine.top", () => askedOfMe());
  kit.extend("inventory.top", () => chooseOne());
  kit.extend("matters.top", () => chooseOne());
  kit.extend("retention.top", () => chooseOne());
  // The same panel for a page outside the case, such as a system's record.
  kit.provide("nextStep", ({ kind, id }) => (Object.hasOwn(PATHS, kind) ? panel(kind, id, null) : null));
  kit.contribute("glossary", () => [
    { term: "Next step", means: "At the top of every case: what is due, who does it and, when that is you, the control that records it. It is worked out from the case. Nothing is done by it." },
    { term: "Second check", means: "A second person's reading of a decision and its basis. The person who decided never makes it, and it is not a legal conclusion." },
    { term: "Put off", means: "A row kept out of your own Needs you until a date, with your reason. It changes no due date, and a legal deadline, anything a hold touches and anything overdue cannot be put off." },
  ]);
}
