// DeputyGuard console: package "lifecycle" of the next build.
//
// Where a system stands, and what moves it on: the intake with its tier, the stage bar, the owner's acceptance,
// evidence by reference, an approver's decision, a go-live, a review, and the one step for something a source found.
//
// The service works out the stage, the tier, who may do what and who is next: GET /v1/assets/{id}/lifecycle. This
// module draws that answer and never decides. It offers other parts the stage, the tier and the approval record as
// slots, and the bar and the forms for a system's record. It reads with kit.get and writes with kit.send, which only
// opens for a path in WRITES. An imported name is text everywhere.

import { railNotes } from "./ext-record.js";

export const WRITES = [/^\/v1\/proposals$/, /^\/v1\/triage$/,
  /^\/v1\/assets\/agt_[0-9a-f]{20}\/tier$/, /^\/v1\/assets\/agt_[0-9a-f]{20}\/deputy$/,
  /^\/v1\/assets\/agt_[0-9a-f]{20}\/evidence$/, /^\/v1\/assets\/agt_[0-9a-f]{20}\/decision$/,
  /^\/v1\/assets\/agt_[0-9a-f]{20}\/go-live$/, /^\/v1\/assets\/agt_[0-9a-f]{20}\/review$/];

let K = null;

const STATES = new Set(["done", "now", "open", "none", "disputed"]);
const TIER_KIND = { low: "ok", medium: "medium", high: "high" };
const APPROVAL_KIND = { approved: "ok", out_of_date: "medium", claimed: "medium", none: "plain" };
const quiet = (promise) => promise.catch(() => null);

// --- one read of a system's lifecycle, shared by everything one screen draws ----------------------------------------

const reads = new Map();
function lifecycle(assetId) {
  if (!K.ID.test(assetId || "") || !String(assetId).startsWith("agt_")) return Promise.resolve(null);
  const key = `${K.principal()}|${K.state.space || ""}|${K.state.ticket}|${assetId}`;
  if (!reads.has(key)) {
    if (reads.size > 60) reads.clear();
    reads.set(key, quiet(K.get(`/v1/assets/${assetId}/lifecycle`)));
  }
  return reads.get(key);
}

const slotStage = (page) => (page ? page.stage : null);
const slotApproval = (page) => (page ? page.approval : null);

// --- small pieces ---------------------------------------------------------------------------------------------------

const input = (id, attrs) => K.h("input", { type: "text", id, autocomplete: "off", ...(attrs || {}) });
const dateBox = (id, value) => K.h("input", { type: "date", id, value: value || null });
const area = (id, value) => K.h("textarea", { id, rows: "2", maxlength: "300" }, value || "");
const muted = (...text) => K.h("p", { class: "muted small" }, text);
const field = (id, label, control, hint) => { const el = K.field(id, label, control); if (hint) el.append(K.h("span", { class: "muted small" }, hint)); return el; };

// One form of a record: what it asks on its summary, its fields, its buttons, and the answer beside them.
function form(id, title, hint, open, ...body) {
  return K.h("details", { class: "card section lc-form", id, open }, K.h("summary", {}, title, hint ? K.h("span", { class: "hint" }, hint) : null), body);
}

// Buttons that share one status line. Each says what it records. Where a field is missing, "build" answers with that
// field and what it needs, and nothing is recorded.
function actions(...made) {
  const status = K.h("p", { class: "lc-status", role: "status" });
  const buttons = made.filter(Boolean).map(({ id, label, primary, path, build, done }) => {
    const button = K.h("button", { type: "button", id, class: primary ? "primary" : null }, label);
    button.addEventListener("click", async () => {
      const body = build();
      if (Array.isArray(body)) { K.mark(body[0], body[1]); status.textContent = "Nothing was recorded. See the field marked above."; return; }
      status.textContent = "Recording.";
      for (const b of buttons) b.disabled = true;
      try {
        const answer = await K.send(path, body);
        if (done) done(answer); else { K.state.lifecycleSays = answer.message || null; K.render(); }
      } catch (error) { K.refused(status, error, "Not recorded"); } finally { for (const b of buttons) b.disabled = false; }
    });
    return button;
  });
  return [K.h("div", { class: "row" }, buttons), status];
}

function lines(rows, id) {
  return K.h("dl", { class: "lc-facts", id: id || null }, rows.filter(Boolean).map(([label, ...value]) => K.h("div", {}, K.h("dt", {}, label), K.h("dd", {}, value))));
}

// --- the bar --------------------------------------------------------------------------------------------------------

// The eight stages on their own, for the bar and for every page that shows where a system stands.
function stages(page) {
  const { h } = K;
  const reached = (s) => (s.reached_at ? K.day(s.reached_at) : s.due ? K.day(s.due) : "");
  return h("ol", { class: "rail rail-eight" }, page.line.map((s) => {
    const href = s.href && s.href.startsWith("/#/") ? K.link(s.href.slice(2)) : null;
    return h("li", { class: `stage ${STATES.has(s.state) ? s.state : "none"}${s.current ? " current" : ""}`, "data-stage": s.key, "aria-current": s.current ? "step" : null },
      h("span", { class: "stage-dot", "aria-hidden": "true" }),
      h("span", { class: "stage-name" }, s.label),
      h("span", { class: "stage-word" }, s.mark),
      reached(s) ? h("span", { class: "stage-says" }, reached(s)) : null,
      href && s.ref ? h("a", { class: "stage-says", href }, s.ref) : null);
  }));
}

// Eight stages, each with a mark, a word for its state and the date it was reached. What each rests on is one press
// away, so the bar itself is read at a glance.
async function bar(assetId, verdict) {
  const { h, tag } = K;
  const page = await lifecycle(assetId);
  if (!page) return null;
  const found = page.stage.stage === "found";
  const approval = page.approval_detail;
  const review = page.review;
  const rests = page.line.filter((s) => s.state !== "none" || s.basis || (s.mark !== "Not yet" && s.mark !== "Not started"));
  return h("div", { class: "card rail-card lc-bar", id: "lifecycle", "data-stage": page.stage.stage },
    h("p", { class: "lc-now", id: "lifecycle-now" }, h("strong", { class: "lc-label" }, page.stage.label),
      page.stage.since ? ` since ${K.day(page.stage.since)}` : "", `. ${K.worded(page.says)}.`.replace("..", ".")),
    stages(page),
    found ? null : lines([
      ["Risk tier", page.tier ? [tag(page.tier_detail.label, TIER_KIND[page.tier.tier]), ` ${K.cap(page.tier.reason.replace(/^(?:Low|Medium|High), /, ""))} `, h("span", { class: "muted small" }, `${page.tier.basis}. ${page.tier_detail.review}.`)]
        : [tag("Not set", "plain"), page.source_tier ? h("span", { class: "muted small" }, ` ${page.source_tier.says}`) : null]],
      ["Approval", tag(approval.label, APPROVAL_KIND[page.approval.state] || "plain"), ` ${approval.says}`,
        page.approval.expiry ? ` Until ${K.day(page.approval.expiry)}.` : "", approval.conditions ? [" On condition: ", h("q", {}, approval.conditions), "."] : null,
        approval.kept_in ? [" Kept in: ", K.named(approval.kept_in), "."] : null,
        page.approval.state === "none" ? null : h("span", { class: "muted small" }, ` ${page.no_access}`)],
      ["Next review", review.next ? [K.day(review.next), review.overdue ? [" ", tag("Overdue", "high")] : null, h("span", { class: "muted small" }, ` ${review.says}.`)] : "Not recorded",
        review.last ? h("span", { class: "muted small" }, ` ${review.last.says}, ${K.day(review.last.at)}.`) : null],
    ], "lifecycle-facts"),
    rests.length ? h("details", { class: "remains", id: "lifecycle-basis" }, h("summary", {}, "What each stage rests on"),
      h("ul", { class: "unknowns" }, rests.map((s) => h("li", {}, h("strong", {}, `${s.label}: `), `${s.mark}. ${s.says}${/[.?!]$/.test(s.says) ? "" : "."}`)))) : null,
    verdict ? railNotes(verdict, "lifecycle") : null);
}

// --- the tiering questions, asked the same way at the intake and on a record -----------------------------------------

function tiering(questions, held, prefix) {
  const { h } = K;
  const selects = questions.map((q) => {
    const el = h("select", { id: `${prefix}-${q.key}` }, h("option", { value: "" }, "Choose an answer"),
      q.options.map((o) => h("option", { value: o.value, selected: held && held[q.key] === o.value }, o.label)));
    return [q, el];
  });
  const says = h("div", { class: "lc-tier-says", id: `${prefix}-says`, role: "status" });
  const values = () => Object.fromEntries(selects.map(([q, el]) => [q.key, el.value]).filter(([, v]) => v));
  let asked = 0;
  const show = async () => {
    const mine = ++asked;
    const made = await quiet(K.get("/v1/proposals/tier", values()));
    if (mine !== asked || !made) return;
    K.fill(says,
      h("p", { class: "lc-tier-lead" }, K.tag(made.tier ? `${made.label} tier` : "Tier not set", TIER_KIND[made.tier] || "plain")),
      h("p", { class: "lc-tier-why" }, made.reason),
      made.tier ? [h("h4", {}, "Evidence it requires"), h("ul", { class: "unknowns lc-required" }, made.evidence.map((e) => h("li", { title: e.means }, e.label))),
        h("h4", {}, "Who approves"), h("p", { class: "lc-approver" }, `${made.approver}.`), h("p", { class: "muted small" }, `${made.review}. ${made.basis}.`)] : null);
  };
  for (const [, el] of selects) el.addEventListener("change", show);
  show();
  const missing = () => { const left = selects.filter(([, el]) => !el.value); return left.length ? [left[0][1], `Answer "${left[0][0].label}". If nobody knows, choose "Not sure".`] : null; };
  return { fields: selects.map(([q, el]) => field(`${prefix}-${q.key}`, q.asks, el)), says, values, missing };
}

// --- the forms of a record -------------------------------------------------------------------------------------------

async function forms(assetId) {
  const { h, tag } = K;
  const page = await lifecycle(assetId);
  if (!page) return null;
  const base = `/v1/assets/${assetId}`;
  const can = page.can;
  const mine = new Set(page.steps.filter((s) => s.mine).map((s) => s.at));
  const first = page.steps.find((s) => s.mine);
  const open = (id) => Boolean(first) && first.at === id;
  const out = [];

  const flash = K.state.lifecycleSays;
  K.state.lifecycleSays = null;
  if (flash) out.push(h("div", { class: "verdict ok", id: "lc-done", role: "status" }, flash));

  // Who is next. The reader's own step is the form that stands open below; everybody else's is named.
  const others = page.steps.filter((s) => !s.mine && s.key !== "triage");
  if (page.steps.length) {
    out.push(h("div", { class: "lc-next", id: "lc-next" }, h("h3", {}, "What happens next"), h("ul", { class: "plain-list" },
      page.steps.filter((s) => s.mine).map((s) => h("li", { class: "mine" }, tag("You", "yours"), " ", h("strong", {}, s.ask), s.due ? ` · by ${K.day(s.due)}` : "", h("div", { class: "muted small" }, s.why),
        s.key === "not_allowed" || !s.at ? h("div", {}, h("a", { class: "next", id: s.key === "not_allowed" ? "lc-open-case" : `lc-go-${s.key}`, href: elsewhere(s.href) }, s.action)) : null)),
      others.map((s) => h("li", {}, tag(s.who, "plain"), ` ${s.ask}`, s.due ? ` · by ${K.day(s.due)}` : "", h("div", { class: "muted small" }, s.why))))));
  }
  if (page.stage.stage === "found") { out.push(await triageCard(assetId)); return out; }

  if (can.accept) {
    const note = input("lc-accept-note", { maxlength: "300" });
    const answer = (response) => () => (response !== "accept" && !note.value.trim() ? [note, "Say why, or what you want to know first."] : { role: "owner", response, ...(note.value.trim() ? { note: note.value.trim() } : {}) });
    out.push(form("lc-accept", "Will you be accountable for it?", "your own answer", true,
      muted("You answer for what it does, attach its evidence and review it by its date. Accepting gives you no access."),
      field("lc-accept-note", "A note, or your question (needed to decline or to ask)", note),
      actions({ id: "lc-accept-yes", label: "I accept", primary: true, path: `${base}/owner/answer`, build: answer("accept") },
        { id: "lc-accept-ask", label: "Ask a question first", path: `${base}/owner/answer`, build: answer("question") },
        { id: "lc-accept-no", label: "I decline", path: `${base}/owner/answer`, build: answer("decline") })));
  }

  if (can.approve || (page.why_not && page.blocks !== undefined && page.intake)) out.push(approveForm(page, base, open("lc-approve")));

  if (can.golive) {
    const on = dateBox("lc-golive-on");
    out.push(form("lc-golive", "Record the go-live", "it starts nothing", open("lc-golive"),
      muted("The stage becomes In service, and the next review date is set from the tier."),
      field("lc-golive-on", "The day it was put to use, today or in the last 31 days", on),
      actions({ id: "lc-golive-go", label: "Record go-live", primary: true, path: `${base}/go-live`, build: () => (on.value ? { on: on.value } : [on, "Give the day it went live."]) })));
  }

  if (can.review) {
    const owns = K.role() === "owner";
    const boxes = page.confirms.map((c) => [c.key, h("input", { type: "checkbox", id: `lc-confirm-${c.key}` }), c.label]);
    const note = input("lc-review-note", { maxlength: "300" });
    out.push(form("lc-review", owns ? "Attest that this record is right" : `Enter ${page.owner.name}'s review`, page.review.next ? `due ${K.day(page.review.next)}` : "", open("lc-review"),
      muted(owns ? `Recorded under your own sign-in. The next review date follows from the tier${page.review.every ? `: ${page.review.every}` : ""}.`
        : `Recorded as entered by you for ${page.owner.name}, not verified. The next review date follows from the tier${page.review.every ? `: ${page.review.every}` : ""}.`),
      h("div", { class: "lc-checks" }, boxes.map(([key, box, label]) => h("label", { for: `lc-confirm-${key}`, class: "lc-check" }, box, h("span", {}, label)))),
      field("lc-review-note", owns ? "A note (optional)" : "How they confirmed it, for example by email on a date", note),
      actions({ id: "lc-review-go", label: owns ? "Attest" : "Record their review", primary: true, path: `${base}/review`, build: () => {
        const left = boxes.filter(([, box]) => !box.checked);
        if (left.length) return [left[0][1], `Not confirmed: "${left[0][2]}". Where a line is not right, correct the record first.`];
        if (!owns && !note.value.trim()) return [note, "Say how they confirmed it."];
        return { confirms: boxes.map(([key]) => key), ...(note.value.trim() ? { note: note.value.trim() } : {}) };
      } })));
  }

  if (page.evidence.required.length && (can.evidence || page.intake)) out.push(evidenceForm(page, base, open("lc-evidence") || can.approve));

  if (can.tier) {
    const t = tiering(page.questions, page.tier_detail ? page.tier_detail.answers : null, "lc-t");
    out.push(form("lc-tier", page.tier ? "Change the tier" : "Set the tier", page.tier ? page.tier_detail.label.toLowerCase() : "five questions", open("lc-tier"),
      h("div", { class: "lc-two" }, h("div", {}, t.fields), t.says),
      actions({ id: "lc-tier-go", label: "Record these answers", primary: open("lc-tier"), path: `${base}/tier`, build: () => t.missing() || t.values() })));
  }

  if (can.deputy) {
    const who = h("select", { id: "lc-deputy-who" }, K.options(page.people, "Choose a person"));
    out.push(form("lc-deputy", "Name a deputy", "who answers when you cannot", open("lc-deputy"),
      field("lc-deputy-who", "Somebody on the current staff list", who),
      actions({ id: "lc-deputy-go", label: "Ask them to be the deputy", primary: true, path: `${base}/deputy`, build: () => (who.value ? { person_id: who.value } : [who, "Choose a person."]) })));
  }
  if (page.intake) out.push(intakeCard(page));
  if (page.outcome) out.push(outcomeCard(page.outcome));
  return out;
}

function approveForm(page, base, isOpen) {
  const { h } = K;
  if (!page.can.approve) return h("div", { class: "card", id: "lc-approve" }, h("p", { id: "lc-approve-why" }, h("strong", {}, "You cannot decide on this system. "), page.why_not));
  const version = input("lc-a-version", { maxlength: "40", value: page.version.version || "" });
  const conditions = input("lc-a-conditions", { maxlength: "300" });
  const expires = dateBox("lc-a-expires", page.expiry_hint);
  const kept = input("lc-a-kept", { maxlength: "300" });
  const note = area("lc-a-note");
  const path = `${base}/decision`;
  const seen = page.revision;
  const other = (decision, ask) => () => (note.value.trim() ? { decision, seen, note: note.value.trim() } : [note, ask]);
  const ready = !page.blocks.length;
  return form("lc-approve", page.approval.state === "out_of_date" ? "Approve it again, or refuse" : "Approve, refuse or ask for more", "under your own sign-in", isOpen || !ready,
    page.approval.state === "none" ? h("p", { class: "muted small" }, page.no_access) : null,
    ready ? [
      h("div", { class: "lc-grid" },
        field("lc-a-version", "Version approved", version, page.version.version ? page.version.says : "No source reports one: enter it as its owner gives it"),
        field("lc-a-expires", "Runs out on", expires, "Filled with the tier's next review"),
        field("lc-a-kept", "Where the approval is kept", kept, "A ticket, a minute, a folder"),
        field("lc-a-conditions", "Conditions (optional)", conditions)),
      actions({ id: "lc-approve-go", label: "Approve this version", primary: true, path, build: () => {
        const left = [[version, "the version"], [expires, "the date it runs out"], [kept, "where the approval is kept"]].find(([el]) => !el.value.trim());
        return left ? [left[0], `Give ${left[1]}.`] : { decision: "approve", seen, version: version.value.trim(), expires_on: expires.value, kept_in: kept.value.trim(), ...(conditions.value.trim() ? { conditions: conditions.value.trim() } : {}) };
      } }),
    ] : h("div", { class: "verdict medium", id: "lc-blocks" }, h("strong", {}, "It cannot be approved yet"), h("ul", { class: "unknowns" }, page.blocks.map((b) => h("li", {}, `${b.says}. `, h("span", { class: "muted" }, `${b.who} settles it.`))))),
    h("div", { class: "lc-other" }, field("lc-a-note", "To refuse or to ask for more: your reason or your question", note),
      actions({ id: "lc-refuse", label: "Refuse", path, build: other("refuse", "Give the reason.") }, { id: "lc-more", label: "Ask for more", path, build: other("more", "Write the question.") })));
}

function evidenceForm(page, base, isOpen) {
  const { h, tag } = K;
  const { required, extra } = page.evidence;
  const asked = page.approval_detail.asked;
  const row = (e, always) => {
    const where = input(`lc-ev-${e.item}`, { maxlength: "300", placeholder: "A folder, a ticket, a document number" });
    const attach = page.can.evidence ? h("div", { class: "lc-attach" }, field(`lc-ev-${e.item}`, e.held ? "Kept somewhere else now" : "Where it is kept", where),
      actions({ id: `lc-ev-${e.item}-go`, label: e.held ? "Replace the reference" : "Attach", path: `${base}/evidence`, build: () => (where.value.trim() ? { item: e.item, reference: where.value.trim() } : [where, "Say where it is kept."]) })) : null;
    return h("li", { "data-item": e.item, "data-held": String(Boolean(e.held)) }, h("div", { class: "row" }, h("strong", {}, e.label), tag(e.held ? (e.held.by_says ? "Reference attached" : "Recorded here") : "Missing", e.held ? "ok" : "medium")),
      h("p", { class: "muted small" }, e.means),
      e.item === "exit_plan" && e.held && e.held.by_says ? h("p", { class: "muted small" }, "This is a reference to a document kept elsewhere. The exit plan recorded here, under Exit plan, is a separate record.") : null,
      e.held ? h("p", {}, "Kept in: ", K.named(e.held.reference), e.held.note ? [". ", K.named(e.held.note)] : null, e.held.by_says ? h("span", { class: "muted small" }, ` · ${e.held.by_says}, ${K.day(e.held.at)}`) : null) : null,
      attach && e.held && !always ? h("details", {}, h("summary", { class: "small" }, "Change"), attach) : attach);
  };
  const more = page.can.evidence && !extra.some((e) => e.item === "other") ? [{ ...{ item: "other", label: "Anything else asked for", means: "What an approver asked for beyond the list, or the answer to their question.", held: null } }] : [];
  return form("lc-evidence", "Evidence", page.evidence.says, isOpen || Boolean(asked),
    muted("Say where each piece is kept. The document itself is never taken in, opened or checked here."),
    asked ? h("div", { class: "verdict medium", id: "lc-asked" }, h("strong", {}, "The approver asked for more"), h("q", {}, asked.note), h("span", { class: "muted small" }, ` ${asked.by_says}, ${K.day(asked.at)}`)) : null,
    h("ul", { class: "plain-list lc-evidence-list" }, required.map((e) => row(e)), extra.map((e) => row(e)), more.map((e) => (asked ? row(e, true) : h("li", { "data-item": "other" }, h("details", {}, h("summary", {}, e.label), row(e, true)))))));
}

function intakeCard(page) {
  const i = page.intake;
  return form("lc-intake", "What was proposed", `${i.by_says}, ${K.day(i.at)}`, false, lines([
    ["Purpose", K.named(i.purpose)], ["Business unit", K.named(i.business_unit)], ["Vendor and model", K.named(i.vendor), ", ", K.named(i.model)],
    ["Version", i.version ? K.named(i.version) : "Not recorded"], ["Data touched", K.named(i.data_touched)], ["Decisions made or informed", K.named(i.decisions)], ["Planned go-live", K.day(i.go_live)]]));
}

// --- what a source found: one step ------------------------------------------------------------------------------------

const outcomeCard = (o) => K.h("div", { class: "card", id: "lc-outcome" }, K.h("p", {}, K.h("strong", {}, "Outcome: "), o.asset ? K.h("a", { href: K.link(`/asset/${o.asset.id}`) }, K.named(o.says)) : o.says, ` · ${o.ai}`,
  o.reason ? [" · ", K.h("q", {}, o.reason)] : null, K.h("span", { class: "muted small" }, ` · ${o.by_says}, ${K.day(o.at)}`)));

async function triageCard(itemId) {
  const { h } = K;
  const page = await quiet(K.get("/v1/triage"));
  const item = page ? page.items.find((i) => i.id === itemId) : null;
  if (!item) return null;
  if (item.outcome) return outcomeCard(item.outcome);
  if (!page.can_triage) return K.role() === "technician" ? null : K.standing(page.why_not);
  let chosen = null;
  const isAi = h("select", { id: "lc-triage-ai" }, h("option", { value: "" }, "Choose an answer"), h("option", { value: "ai" }, "Yes, it is AI"), h("option", { value: "not_sure" }, "Not sure yet"));
  const target = h("select", { id: "lc-triage-target" }, K.options(page.targets, "Choose a record"));
  const reason = input("lc-triage-reason", { maxlength: "300" });
  const parts = { ai: field("lc-triage-ai", "Is it AI?", isAi), target: field("lc-triage-target", "Which record is it a duplicate of?", target), reason: field("lc-triage-reason", "Why, in one line", reason) };
  const says = { add: "The intake opens, filled from what the source says.", not_ai: "The answer is kept with your name, and the item leaves the queue.",
    duplicate: "The two records stay apart. Nothing a source reported is joined.", not_allowed: "The security lead is asked to take it out of service. Nothing is stopped by this." };
  const effect = h("p", { class: "muted small", id: "lc-triage-says" });
  const go = actions({ id: "lc-triage-go", label: "Record the outcome", primary: true, path: "/v1/triage", build: () => {
    if (!isAi.value && chosen !== "not_ai") return [isAi, "Say whether it is AI."];
    if (chosen === "duplicate" && !target.value) return [target, "Choose the record it duplicates."];
    if (!reason.value.trim()) return [reason, "Say why, in one line."];
    return { item_id: item.id, outcome: chosen, reason: reason.value.trim(), ...(chosen === "not_ai" ? {} : { is_ai: isAi.value }), ...(chosen === "duplicate" ? { target_id: target.value } : {}) };
  }, done: (made) => { K.state.lifecycleSays = made.says; if (chosen === "not_allowed" && made.asset) location.hash = K.link(`/asset/${made.asset.id}`); else K.render(); } });
  const add = h("a", { class: "next", id: "lc-triage-add", href: K.link("/propose", { from: item.id }) }, "Fill in its intake");
  const body = h("div", { hidden: true }, effect, h("div", { class: "lc-grid" }, parts.ai, parts.target, parts.reason), h("div", { id: "lc-triage-record" }, go), h("p", { id: "lc-triage-open" }, add));
  const pick = (value) => {
    chosen = value;
    body.hidden = false;
    effect.textContent = says[value];
    parts.ai.hidden = value === "not_ai" || value === "add";
    parts.target.hidden = value !== "duplicate";
    parts.reason.hidden = value === "add";
    body.querySelector("#lc-triage-record").hidden = value === "add";
    body.querySelector("#lc-triage-open").hidden = value !== "add";
  };
  const radios = page.outcomes.map((o) => {
    const radio = h("input", { type: "radio", name: "lc-outcome", id: `lc-outcome-${o.value}`, value: o.value });
    radio.addEventListener("change", () => pick(o.value));
    return h("label", { class: "lc-choice", for: `lc-outcome-${o.value}` }, radio, h("span", {}, o.label));
  });
  return h("div", { class: "card", id: "lc-triage" }, h("h3", {}, "What is it?"),
    h("p", {}, K.named(item.says), h("span", { class: "muted small" }, ` · ${item.source || "A source"}${item.since ? `, first seen ${K.day(item.since)}` : ""}`)),
    h("fieldset", { class: "lc-choices" }, h("legend", { class: "sr-only" }, "Choose one outcome"), radios), body);
}

// --- the intake (LIF-1, LIF-2) ----------------------------------------------------------------------------------------

async function viewPropose() {
  const { h, link } = K;
  const from = K.state.query.get("from");
  const page = await K.get("/v1/proposals/form", from && K.ID.test(from) ? { from_id: from } : {});
  const crumb = h("a", { href: link("/inventory/systems") }, "Inventory");
  if (!page.can_propose) return h("div", { id: "propose" }, K.head("Propose an agent", null, crumb), h("p", { class: "notice-plain", id: "propose-why-not" }, page.why_not));
  const found = page.triages ? page.found : null;
  const name = input("lp-name", { maxlength: "120", value: found ? found.name : null });
  const type = h("select", { id: "lp-type" }, page.types.map((t) => h("option", { value: t.value, selected: t.value === (found ? found.kind : "agent") }, t.label)));
  const purpose = input("lp-purpose", { maxlength: "300", value: found ? found.purpose : null });
  const unit = input("lp-unit", { maxlength: "80" });
  const owner = h("select", { id: "lp-owner" }, K.options(page.people, "Choose a person"));
  if (page.me && page.people.some((p) => p.id === page.me)) owner.value = page.me;
  const vendor = input("lp-vendor", { maxlength: "120", value: found ? found.vendor : null });
  const model = input("lp-model", { maxlength: "120" });
  const version = input("lp-version", { maxlength: "40" });
  const data = input("lp-data", { maxlength: "300" });
  const decisions = input("lp-decisions", { maxlength: "300" });
  const golive = dateBox("lp-golive");
  const isAi = h("select", { id: "lp-is-ai" }, h("option", { value: "" }, "Choose an answer"), h("option", { value: "ai" }, "Yes, it is AI"), h("option", { value: "not_sure" }, "Not sure yet"));
  const t = tiering(page.questions, null, "lp-t");
  const needed = [[name, "its name"], [purpose, "what it is for"], [unit, "the business unit"], [owner, "who will own it"], [vendor, "the vendor"], [model, "the model"], [data, "the data it touches"],
    [decisions, "the decisions it makes or informs"], [golive, "the planned go-live date"]];
  const build = () => {
    const left = needed.find(([el]) => !el.value.trim());
    if (left) return [left[0], `Give ${left[1]}.`];
    if (found && !isAi.value) return [isAi, "Say whether it is AI."];
    const answers = t.missing();
    return answers || { name: name.value.trim(), type: type.value, purpose: purpose.value.trim(), business_unit: unit.value.trim(), owner_id: owner.value, vendor: vendor.value.trim(), model: model.value.trim(),
      ...(version.value.trim() ? { version: version.value.trim() } : {}), data_touched: data.value.trim(), decisions: decisions.value.trim(), go_live: golive.value, ...t.values(),
      ...(found ? { from_id: found.id, is_ai: isAi.value } : {}) };
  };
  return h("div", { id: "propose" }, K.head("Propose an agent", page.says, crumb),
    found ? h("div", { class: "verdict plain", id: "propose-found" }, h("strong", {}, "From what a source found"), K.named(found.says), h("span", { class: "muted small" }, ` · ${found.source}`), field("lp-is-ai", "Is it AI?", isAi)) : null,
    from && !found ? h("p", { class: "notice-plain" }, "The IT operator adds something a source found. You can still propose a new system here.") : null,
    h("div", { class: "lc-propose" },
      h("div", { class: "card" },
        h("h2", {}, "What it is"),
        h("div", { class: "lc-grid" }, field("lp-name", "Name", name), field("lp-type", "Type", type)),
        field("lp-purpose", "What it is for", purpose),
        h("div", { class: "lc-grid" }, field("lp-unit", "Business unit", unit), h("div", {}, field("lp-owner", "Owner, who will be asked to accept", owner), page.can_add_person ? newOwner(owner) : null),
          field("lp-vendor", "Vendor", vendor), field("lp-model", "Model", model), field("lp-version", "Version (optional)", version), field("lp-golive", "Planned go-live", golive)),
        field("lp-data", "Data it touches", data), field("lp-decisions", "Decisions it makes or informs", decisions),
        h("h2", {}, "How much could go wrong"), t.fields,
        actions({ id: "lp-go", label: "Propose it", primary: true, path: "/v1/proposals", build, done: (made) => { K.state.lifecycleSays = made.says; location.hash = link(`/asset/${made.asset.id}`); } })),
      h("aside", { class: "card lc-side", "aria-label": "The tier these answers give" }, h("h2", {}, "Its tier"), t.says)));
}

// The owner is chosen from the staff list. Somebody who is on none is added first, through the one flow for that.
function newOwner(select) {
  const { h } = K;
  const name = input("lp-new-name", { maxlength: "120" });
  const team = input("lp-new-team", { maxlength: "80" });
  const status = h("p", { class: "muted small", role: "status", id: "lp-new-status" });
  const asked = h("div", {});
  const box = h("details", { id: "lp-new-owner" }, h("summary", { class: "small" }, "They are not on the staff list"));
  const chosen = (person) => {
    if (!Array.from(select.options).some((o) => o.value === person.id)) select.append(h("option", { value: person.id }, person.name));
    select.value = person.id;
    K.fill(asked);
    status.textContent = `${person.name} is chosen as owner.`;
  };
  const add = async (extra) => {
    if (!name.value.trim()) { K.missing(status, "Give their name. Nothing was recorded.", name); return; }
    status.textContent = "Recording.";
    try {
      const made = await K.send("/v1/people/records", { name: name.value.trim(), ...(team.value.trim() ? { team: team.value.trim() } : {}), ...extra });
      if (made.status !== "match") { chosen(made.person); return; }
      status.textContent = made.says;
      const button = (id, label, same) => { const b = h("button", { type: "button", id }, label); b.addEventListener("click", () => add({ same_as: same })); return b; };
      K.fill(asked, made.matches.map((m, i) => h("p", {}, `${m.says} `, button(`lp-same-${i}`, "Yes, the same person", m.id))), button("lp-new-anyway", "No, somebody new", "new"));
    } catch (error) { K.refused(status, error, "Not recorded"); }
  };
  const go = h("button", { type: "button", id: "lp-new-go" }, "Add them to the staff list");
  go.addEventListener("click", () => add({}));
  box.append(field("lp-new-name", "Their name", name), field("lp-new-team", "Team (optional)", team), go, status, asked);
  return box;
}

// --- install ----------------------------------------------------------------------------------------------------------

// A step that is done on another page: its address, with what that page is asked to show and where to land.
function elsewhere(href) {
  const [path, query = ""] = href.split("?");
  return K.link(path, Object.fromEntries(new URLSearchParams(query)));
}

export function install(kit) {
  K = kit;
  kit.routes.push([/^\/propose$/, viewPropose, "inventory", "propose"]);
  kit.provide("stage", async (assetId) => slotStage(await lifecycle(assetId)));
  kit.provide("tier", async (assetId) => { const page = await lifecycle(assetId); return page ? page.tier : null; });
  kit.provide("approvalRecord", async (assetId) => slotApproval(await lifecycle(assetId)));
  // For the page of a system's record: the bar on its own, and the forms this sign-in may use now.
  kit.provide("lifecycleBar", (assetId, verdict) => bar(assetId, verdict));
  kit.provide("stages", async (assetId) => { const page = await lifecycle(assetId); return page ? { row: stages(page), line: page.line, says: page.stage.label } : null; });
  kit.provide("lifecycleForms", (assetId) => forms(assetId));
  kit.provide("triageCard", (itemId) => triageCard(itemId));

  kit.extend("product.top", async ({ id, space }) => {
    if (!space) return null;
    const says = kit.state.lifecycleSays;
    kit.state.lifecycleSays = null;
    return [says ? kit.h("div", { class: "verdict ok", id: "lc-done", role: "status" }, says) : null, await triageCard(id)];
  });
  // One press from the inventory, for a sign-in that may propose. It is absent, not dead, for one that may not.
  kit.extend("inventory.top", ({ node, space }) => {
    const heading = node.querySelector("h1");
    if (space && heading && space.principal.permissions.includes("agents.propose")) {
      heading.before(kit.h("a", { class: "next lc-propose-link", id: "propose-link", href: kit.link("/propose") }, "Propose an agent"));
    }
    return null;
  });
}
