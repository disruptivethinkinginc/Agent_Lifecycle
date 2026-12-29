// Browser phases of gap package "legal". Run as: node browser-check.mjs <base URL> <Chrome> legal:<phase>
//
// Each phase loads the console on loopback, drives it as one of the local sign-ins and returns what it saw.
// The workspace it reads was set up by the test that starts it, on the server's side. Nothing is sent anywhere:
// a route is a stand-in, and the outbox is text a person copies.

const HELD = "Payroll runner";
const TITLE = "Supplier dispute 2026-044 (synthetic)";

export function phases(t) {
  const start = async (who) => {
    const out = { dead_controls: [] };
    const d = t.driver(out);
    await t.send("Page.navigate", { url: `${t.base}/#/today?as=${who}` });
    await t.until('document.getElementById("today-headline")', `Today as ${who}`);
    return { out, d };
  };
  const first = (selector) => t.js(`(() => { const e = document.querySelector(${JSON.stringify(selector)}); return e ? e.textContent.trim().replace(/\\s+/g, " ") : null; })()`);
  const idOf = (selector) => t.js(`(() => { const e = document.querySelector(${JSON.stringify(selector)}); return e ? e.id : null; })()`);
  const api = (path, who) => t.js(`fetch(${JSON.stringify(path)}, { headers: { Authorization: "Bearer local-fixture-${who}" } }).then((r) => r.json())`);

  return {
    // G-060, G-061, G-064, G-090, G-093: counsel opens a matter, places a wider hold, copies a notice and records
    // that a custodian was told. IT then sees the neutral block and no title.
    matter: async () => {
      const { out, d } = await start("counsel");
      await d.fresh("#/matters?as=counsel", 'document.getElementById("matter-open")', "the matter list with its form");
      await d.set("matter-title", TITLE);
      await d.record("matter-open", 'location.hash.includes("/matter/mtr_") && document.getElementById("hold-place")', "the new matter");
      const matterId = (await t.js("location.hash")).match(/mtr_[0-9a-f]{20}/)[0];
      out.form_labels = await d.texts("#place-hold label");
      out.form_parts = await d.texts("#place-hold legend");
      out.system_options = await d.texts("#hold-asset option");
      await d.pick("hold-asset", HELD);
      await d.set("hold-scope-kind-1", "mailbox");
      await d.set("hold-scope-name-1", "ap@hale.example");
      await d.set("hold-scope-kind-2", "vendor_logs");
      await d.set("hold-scope-name-2", "Indexa search logs");
      await d.set("hold-items", "Run history, Payroll export");
      await d.set("hold-from", "2026-01-01");
      await d.set("hold-to", "2026-06-30");
      await d.set("hold-source-1", "Storage");
      await d.set("hold-custodian-1", "Records team");
      await d.set("hold-contact-1", "records@hale.example");
      await d.set("hold-source-2", "Search index");
      await d.set("hold-custodian-2", "Vendor: Indexa");
      await d.set("hold-instruction", "Keep everything named here until counsel says otherwise.");
      await d.record("hold-place", 'document.querySelector("#main .hold .hold-state")', "the placed hold");
      out.hold_state = await first("#main .hold .hold-state");
      out.bindings = await d.texts("#main .hold .binding-state");
      out.scope = await first("#main .hold .hold-scope");
      out.facts = await d.texts("#main .hold .hold-facts div");
      out.others_see = await first("#main .hold .others-see");
      out.copy_buttons = await d.texts('#main .hold button[id^="notice-copy-"]');
      out.notice = await first('#main .hold pre[id^="notice-text-"]');
      out.notices_say = await first("#main .hold .hold-notices > p");

      // Told, by hand: who, how and when. The state moves only because counsel says so.
      const record = await idOf('#main .hold button[id^="step-record-"]');
      const name = record.slice("step-record-".length);
      await d.set(`step-how-${name}`, "email");
      await d.set(`step-note-${name}`, "Sent from my own mailbox");
      await d.record(record, 'Array.from(document.querySelectorAll("#main .hold .binding-state")).some((e) => e.textContent.trim() === "Told, no answer yet")', "the custodian told");
      out.bindings_after = await d.texts("#main .hold .binding-state");
      out.record_after = await d.texts("#main .hold .binding-record li");
      out.custody = await d.texts("#main .hold .custody-row .stage-word");

      // The matter's own details, and its chronology.
      await d.set("matter-learned", "2026-12-20");
      await d.set("matter-description", "A supplier disputes two invoices.");
      await d.record("matter-detail-save", '(document.getElementById("matter-learned-on") || {}).textContent === "2026-12-20"', "the saved details");
      out.learned_on = await first("#matter-learned-on");
      out.chronology = await d.texts("#matter-chronology .chronology li, #matter-chronology tbody tr");
      out.chronology_text = await first("#matter-chronology");

      // The outbox slot, called from the matter page: text to copy and a state a person records.
      const box = await idOf('#matter-ask-incident div[id^="outbox-"]');
      const slug = box.slice("outbox-".length);
      out.outbox_text = await first(`#outbox-text-${slug}`);
      out.outbox_copy = await first(`#outbox-copy-${slug}`);
      out.outbox_before = await first(`#outbox-state-${slug}`);
      await d.set(`outbox-step-${slug}`, "sent");
      await d.set(`outbox-how-${slug}`, "chat");
      await d.press(`outbox-record-${slug}`);
      await t.until(`(document.getElementById("outbox-state-${slug}") || { textContent: "" }).textContent.includes("Sent by")`, "the message recorded as sent");
      await d.scan();
      out.outbox_after = await first(`#outbox-state-${slug}`);
      out.outbox_says = await first(`#outbox-${slug} .outbox-says`);
      out.counsel_sees_title = (await d.shown()).includes(TITLE);

      // IT: the record says the system must be kept and nothing about why.
      const held = (await api("/v1/agents?limit=200", "operator")).agents.find((a) => a.display_name === HELD).id;
      await d.fresh(`#/asset/${held}?as=operator`, 'document.querySelector("#constraints .restriction")', "the restriction on the record");
      const read = [await d.shown()];
      out.it_restriction = await first("#constraints .restriction strong");
      await d.fresh(`#/matter/${matterId}?as=operator`, 'document.querySelector("#main h1")', "the matter page as IT");
      out.it_matter_page = await first("#main h1");
      await d.fresh("#/today?as=operator", 'document.getElementById("today-headline")', "Today as IT");
      read.push(await d.shown());
      out.it_sees_title = read.some((text) => text.includes(TITLE) || text.includes("2026-044") || text.includes("ap@hale.example"));
      return d.finish();
    },
  };
}
