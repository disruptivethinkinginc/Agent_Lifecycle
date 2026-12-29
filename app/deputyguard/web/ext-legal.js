// DeputyGuard console: gap package "legal".
//
// Matters and holds, incidents, deadlines, simulated notices, rule sets and industry samples.
//
// A package reads with kit.get and writes with kit.send, which opens only for a path listed in WRITES below.
// It reaches no network itself, keeps nothing in the browser and renders every imported string as text.
//
// What it offers other packages:
//   kit.slot("outbox", { to, about, text, id })            text to copy, and the states a person records by hand
//   kit.slot("incidentFrom", { kind, caseId, assetId })    a control that opens an incident from a case
// Nothing here sends anything. A notification route is a stand-in, and the outbox is a person's own record.

// The paths this package's own records are written through. Each is a record of this workspace and nothing else.
export const WRITES = [
  /^\/v1\/outbox$/,
  /^\/v1\/matters\/mtr_[0-9a-f]{20}\/custodian-steps$/, /^\/v1\/matters\/mtr_[0-9a-f]{20}\/scoped-holds$/,
  /^\/v1\/matters\/mtr_[0-9a-f]{20}\/reports$/, /^\/v1\/matters\/mtr_[0-9a-f]{20}\/details$/,
  /^\/v1\/matters\/mtr_[0-9a-f]{20}\/links$/,
  /^\/v1\/incident-reports$/, /^\/v1\/incidents\/inc_[0-9a-f]{20}\/account$/,
  /^\/v1\/obligations\/exemptions$/, /^\/v1\/obligations\/validations$/,
  /^\/v1\/notifications\/audience-routes$/, /^\/v1\/notifications\/audience-routes\/test$/,
  /^\/v1\/notifications\/route-names$/,
];

const KEY = /^[A-Za-z0-9][A-Za-z0-9:_.-]{0,159}$/;
const STEP_WORDS = { prepared: "Prepared, not sent yet", sent: "I sent it", seen: "They have seen it", done: "It is done" };
// An element id made from a message key: letters, digits and hyphens only.
const slug = (key) => String(key).replace(/[^A-Za-z0-9]+/g, "-").slice(0, 80);

// A datetime-local value, read as this computer's time and sent as an instant with its zone.
function instant(value) {
  if (!value) return null;
  const at = new Date(value);
  return Number.isNaN(at.getTime()) ? null : at.toISOString().replace(/\.\d{3}Z$/, "Z");
}

export function install(kit) {
  const { h } = kit;

  // --- G-090: the outbox ------------------------------------------------------------------------
  // Text for a person to copy and send themselves, then the states that person records: prepared, sent by
  // me (how and when), seen, done. Each is their word. DeputyGuard sends nothing and says so here.
  async function outbox({ to, about, text, id, restricted = null }) {
    const key = String(id || "");
    if (!KEY.test(key) || !text) return null;
    const name = slug(key);
    const body = String(text);
    const box = h("div", { class: "outbox", id: `outbox-${name}` });
    const draw = (page) => {
      const message = page.messages[0];
      const steps = message.steps.map((step) => h("li", {}, step.says, step.note ? ` Note: ${step.note}` : "",
        h("span", { class: "muted small" }, ` Stored ${kit.timeWords(step.recorded.recorded_at || step.recorded.at, { seconds: true })}.`)));
      const controls = [];
      if (page.can_record && message.next.length) {
        const which = h("select", { id: `outbox-step-${name}` }, message.next.map((step) => h("option", { value: step }, STEP_WORDS[step])));
        const how = h("select", { id: `outbox-how-${name}` }, h("option", { value: "" }, "Choose how"),
          page.methods.map((m) => h("option", { value: m.key }, kit.cap(m.words))));
        const at = h("input", { id: `outbox-at-${name}`, type: "datetime-local" });
        const note = h("input", { id: `outbox-note-${name}`, type: "text", maxlength: "300" });
        const status = h("span", { class: "muted small", role: "status" });
        const record = h("button", { type: "button", id: `outbox-record-${name}` }, "Record this");
        record.addEventListener("click", async () => {
          status.textContent = "Recording.";
          const sent = { key, step: which.value, to: String(to || ""), about: String(about || "") };
          if (which.value === "prepared" || which.value === "sent") sent.text = body;
          if (how.value) sent.method = how.value;
          if (instant(at.value)) sent.at = instant(at.value);
          if (note.value.trim()) sent.note = note.value.trim();
          if (restricted && !message.steps.length) sent.restricted_to = restricted;
          try { draw(await kit.send("/v1/outbox", sent)); } catch (error) { status.textContent = `Not recorded: ${error.message}`; }
        });
        controls.push(h("div", { class: "row outbox-record" },
          kit.field(`outbox-step-${name}`, "What happened", which), kit.field(`outbox-how-${name}`, "How", how),
          kit.field(`outbox-at-${name}`, "When, if not now", at), kit.field(`outbox-note-${name}`, "Note (optional)", note),
          record, status));
      }
      kit.fill(box,
        h("p", { class: "outbox-head" }, h("strong", {}, "To: "), String(to || "nobody named"), " · ", h("strong", {}, "About: "), String(about || "")),
        h("pre", { class: "outbox-text", id: `outbox-text-${name}`, tabindex: "0" }, body),
        h("div", { class: "row" }, kit.copyButton(`outbox-copy-${name}`, "Copy message", body)),
        h("p", { class: "outbox-state", id: `outbox-state-${name}` }, kit.tag(message.state === "not_recorded" ? "Not sent" : kit.cap(message.state), message.state === "done" ? "ok" : message.state === "not_recorded" ? "medium" : "plain"), " ", message.state_words),
        steps.length ? h("ol", { class: "outbox-steps" }, steps) : null,
        controls,
        !page.can_record ? h("p", { class: "muted small" }, page.workspace.synthetic ? "A sample workspace is read-only: you can copy the text, and nothing is recorded." : "Your role reads this and records nothing on it.") : null,
        h("p", { class: "muted small outbox-says" }, page.says));
    };
    draw(await kit.get("/v1/outbox", { key }));
    return box;
  }
  kit.provide("outbox", outbox);

  // --- G-094: an incident opened from a case -----------------------------------------------------
  // A small form another package places on its case page. The incident remembers the case it came from and
  // names the system. It starts no clock. A reader, a sample and a role that records no incident get nothing.
  const CASES = { quarantine: "out of service (quarantine) case", retirement: "retirement case", destruction: "disposal case" };
  async function incidentFrom({ kind, caseId, assetId } = {}) {
    if (!CASES[kind] || !caseId) return null;
    const space = await kit.workspace();
    if (space.workspace.synthetic || !space.principal.permissions.includes("incidents.manage")) return null;
    const name = slug(`${kind}-${caseId}`);
    const title = h("input", { id: `incident-from-title-${name}`, type: "text", maxlength: "160" });
    const what = h("textarea", { id: `incident-from-what-${name}`, maxlength: "600", rows: "3" });
    const status = h("span", { class: "muted small", role: "status" });
    const open = h("button", { type: "button", id: `incident-from-open-${name}` }, "Record the incident");
    open.addEventListener("click", async () => {
      status.textContent = "Recording.";
      try {
        const made = await kit.send("/v1/incident-reports", { title: title.value, what_happened: what.value.trim(), from_kind: kind, from_case_id: caseId,
          ...(assetId ? { asset_ids: [assetId] } : {}) });
        location.hash = kit.link(`/incident/${made.id}`);
      } catch (error) { status.textContent = `Not recorded: ${error.message}`; }
    });
    return h("details", { class: "evidence incident-from", id: `incident-from-${name}` },
      h("summary", {}, "Record an incident from this case"),
      h("p", { class: "muted small" }, `The incident remembers that it was opened from this ${CASES[kind]} and names the system. It starts no clock: a clock exists only under a rule set a named approver switched on. What you type is shown as entered by you, not verified, and it stays in DeputyGuard.`),
      kit.field(`incident-from-title-${name}`, "Working title", title), kit.field(`incident-from-what-${name}`, "What happened, in a sentence or two", what),
      h("div", { class: "row" }, open, status));
  }
  kit.provide("incidentFrom", incidentFrom);

  // --- G-088: the next legal date, for every role -------------------------------------------------
  // One neutral line on Today, the same for everyone: that a legal date exists, when, and who is named to see
  // it done. Nothing about the incident it belongs to. Nothing is drawn while no date is running.
  kit.extend("today.top", async () => {
    const next = await kit.get("/v1/legal-dates/next");
    if (!next.exists) return null;
    const [left, tone] = kit.until(next.due_utc, next.as_of);
    return h("div", { class: "strip", id: "legal-date-everyone", role: "region", "aria-label": "A legal date everyone should know of" },
      h("div", { class: `strip-item ${next.overdue || tone === "high" ? "high" : "medium"}` },
        kit.tag(next.overdue ? "Legal date passed" : "Legal date", next.overdue || tone === "high" ? "high" : "medium"),
        h("span", {}, h("strong", {}, `${kit.localWords(next.due_local, true)}, ${String(next.zone || "UTC").replace(/_/g, " ")} time · ${left}. `), next.says)));
  });

  // --- G-064: counsel's own way from a record to the matters that hold it -------------------------
  // Everyone else sees the one neutral sentence the record already carries. This block is asked for only by a
  // sign-in that may read matters, and the service refuses anyone else whether or not a hold exists.
  kit.extend("asset.top", async ({ id, space }) => {
    if (!id || !space || !space.principal.permissions.includes("matters.read")) return null;
    const page = await kit.get(`/v1/assets/${id}/matters`);
    if (!page.matters.length) return null;
    return h("div", { class: "card", id: "asset-matters" },
      h("h3", {}, "Matters that hold this system"),
      h("p", { class: "muted small" }, page.says),
      h("ul", { class: "plain-list" }, page.matters.map((m) => h("li", {}, h("a", { href: kit.link(`/matter/${m.id}`) }, `${m.number} · ${m.title}`), ` · ${m.why}`))));
  });

  // --- what this package hands to shared lists -----------------------------------------------------
  kit.contribute("glossary", () => [
    { term: "Outbox", means: "Text for a person to copy and send themselves, with the states that person records afterwards: prepared, sent, seen, done. DeputyGuard sends none of it." },
    { term: "Not yet sent", means: "Where every custodian of a new hold starts. DeputyGuard tells nobody: counsel copies the notice, sends it and records that they did." },
    { term: "Custodian", means: "The person or team that holds something a hold covers, in their own system. DeputyGuard preserves nothing there and cannot stop deletion there." },
    { term: "Confirmed from a file", means: "A hold reads as confirmed only from a file the custodian's own system exported, with who uploaded it. Nothing typed confirms a hold." },
    { term: "Scope item", means: "Something a hold names that is not a system of this workspace: a person, a mailbox, a vendor's logs. DeputyGuard records that it was named and restricts nothing about it." },
    { term: "Route", means: "A stand-in for a chat channel or mailbox a notice would be handed to. It belongs to one workspace only, and nothing is sent through it in this build." },
    { term: "Everyday notice", means: "A notice about routine work, such as an overdue review. By default it is kept in DeputyGuard for a digest. No digest is sent." },
    { term: "Legal date", means: "A due time worked out from a fact a person recorded under a rule set a named approver switched on. An internal target, a document date and an exception date are not legal dates." },
    { term: "Exemption record", means: "Counsel's own record that a requirement is treated as exempt, with where the basis is kept. Not a legal conclusion, and it stops no clock." },
  ]);
  // Today's queue: a hold whose custodians have not been told is counsel's to act on.
  kit.contribute("queue", async () => {
    const space = await kit.workspace();
    if (!space.principal.permissions.includes("matters.read")) return [];
    const page = await kit.get("/v1/matters");
    return page.matters.flatMap((m) => m.holds.filter((x) => x.state === "in_force" && x.told.told < x.told.of).map((x) => ({
      kind: "Hold", title: `${m.number}: ${x.told.of - x.told.told} of ${x.told.of} custodians have not been told of the hold`,
      detail: "DeputyGuard sends nothing. Copy each notice, send it and record that you did.", who: null, mine: true, due: null, legal: false, held: true,
      consequence: "Until a custodian is told, nothing asks them to keep what the hold covers.", since: x.placed_at, href: kit.link(`/matter/${m.id}`), action: "Open the matter" })));
  });
  // The one-page brief: that a legal date exists and when, in the same neutral words everyone is given.
  kit.contribute("brief", async (context) => {
    const next = await kit.get("/v1/legal-dates/next");
    // The board copy gives no staff names, so it says only that somebody is named.
    const who = context && context.board ? (next.owner ? "A named person (not shown on this copy)" : null) : next.owner;
    return next.exists ? [{ part: "date", text: next.overdue ? "A legal date has passed with nothing recorded as done" : "A legal date is running", figure: null, of: null, who, due: next.due_utc }] : [];
  });
}
