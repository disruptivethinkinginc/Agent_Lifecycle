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
}
