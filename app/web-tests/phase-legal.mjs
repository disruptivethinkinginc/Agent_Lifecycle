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
    // G-096, G-097: the operator sets two routes and a role's own, tests them and names their team and channel.
    // One destination is also a route of a workspace this operator is not a member of.
    routes: async () => {
      const { out, d } = await start("operator");
      await d.fresh("#/notifications?as=operator", 'document.getElementById("routes-save")', "the notification routes");
      out.belongs = await first("#routes-belong");
      await d.set("primary-service", "teams");
      await d.set("primary-workspace", "9f3c1a52-7b1e-4a0e-9a55-0c2d6e7f8a91");
      await d.set("primary-conversation", "19:finance-ops@thread.v2");
      await d.set("fallback-service", "slack");
      await d.set("fallback-workspace", "T04DEPUTY01");
      await d.set("fallback-conversation", "C07ONCALL22");
      await d.record("routes-save", 'document.getElementById("primary-test") && document.getElementById("fallback-test")', "the saved routes");
      out.saved = await d.texts("#primary-verified, #fallback-verified");
      out.unnamed = await first("#route-primary .route-named");
      await d.record("primary-test", '(document.getElementById("primary-verified") || {}).textContent === "Tested and accepted"', "the primary route's test");
      await d.record("fallback-test", '(document.getElementById("fallback-verified") || {}).textContent === "Tested and accepted"', "the backup route's test");
      await d.set("primary-team", "Finance");
      await d.set("primary-channel", "finance-ops");
      await d.record("primary-name", '(document.querySelector("#route-primary .route-named") || { textContent: "" }).textContent.includes("finance-ops")', "the named route");
      out.named = await first("#route-primary .route-named");
      out.ids = await first("#route-primary .route-ids");
      out.names_say = await first("#route-primary .route-names");
      out.clash = await first("#route-fallback .route-clash");
      out.all_routes = await first("#all-routes-says");
      // A route of the security lead's own, by mail.
      await d.set("audience-role", "security");
      await d.set("audience-service", "email");
      await d.set("audience-workspace", "mail");
      await d.set("audience-conversation", "security-duty@company.test");
      await d.record("audience-save", 'document.getElementById("for_security-test")', "the role's own route");
      out.own_before = await first("#for_security-verified");
      await d.record("for_security-test", '(document.getElementById("for_security-verified") || {}).textContent === "Tested and accepted"', "the test of the role's own route");
      out.audience_rows = await d.texts("#audience-routes tbody tr");
      out.picture = await t.js('Array.from(document.querySelectorAll("#route-picture svg text")).map((e) => e.textContent.trim()).filter(Boolean)');
      out.picture_label = await t.js('(document.querySelector("#route-picture svg") || { getAttribute: () => null }).getAttribute("aria-label")');
      out.route_table = await d.texts("#route-picture tbody tr");
      // The workspace's own choices: quiet hours and what happens to everyday notices.
      out.settings_before = await d.texts("#notice-settings-says li");
      await d.set("notice-everyday", "weekly");
      await d.set("notice-quiet", "22:00-07:00");
      await d.record("notice-settings-save", 'Array.from(document.querySelectorAll("#notice-settings-says li")).some((e) => e.textContent.includes("22:00-07:00"))', "the saved notice settings");
      out.settings_after = await d.texts("#notice-settings-says li");
      out.says_nothing_sent = (await d.shown()).includes("sends nothing");
      return d.finish();
    },

    // G-089, G-097, G-098: after a hold, the notice went to the backup because the first route failed, and the
    // route that failed is marked. Today says who has seen what, and no deadline is tagged Normal.
    notices: async () => {
      const { out, d } = await start("operator");
      await d.fresh("#/notifications?as=operator", 'document.querySelector("#deliveries .attempt")', "the deliveries with their attempts");
      out.primary_mark = await first("#primary-verified");
      out.primary_failing = await first("#route-primary .route-failing");
      out.fallback_mark = await first("#fallback-verified");
      const row = `Array.from(document.querySelectorAll("#deliveries tbody tr")).find((r) => r.textContent.includes("Preservation required for ${HELD}"))`;
      out.attempts = await t.js(`Array.from(${row}.querySelectorAll(".attempt")).map((e) => e.textContent.trim())`);
      out.notice_state = await t.js(`${row}.querySelector(".notice-state").textContent.trim()`);
      out.notice_cells = await t.js(`Array.from(${row}.cells).map((c) => c.textContent.trim().replace(/\\s+/g, " "))`);
      out.columns = await d.texts("#deliveries thead th");
      out.by_hand = await d.texts("#messages-by-hand tbody tr");
      // The notice about a hold is folded into the hold's line in the alerts strip of the workbench.
      await d.fresh("#/today?as=operator", 'document.querySelector("#everyone .attention-state")', "what IT is told of the hold");
      const mine = `Array.from(document.querySelectorAll('#everyone .strip-item')).find((r) => r.textContent.includes("${HELD}") && r.textContent.includes("Preservation required"))`;
      out.attention_before = await t.js(`${mine}.querySelector(".attention-state").textContent.trim()`);
      out.attention_button = await t.js(`${mine}.querySelector("button").textContent.trim()`);
      await t.js(`(${mine}.querySelector("button").click(), true)`);
      await t.until(`(${mine} || { querySelector: () => null }).querySelector(".attention-state") && ${mine}.querySelector(".attention-state").textContent.includes("Seen by")`, "the notice marked as seen");
      await d.scan();
      out.attention_after = await t.js(`${mine}.querySelector(".attention-state").textContent.trim().replace(/\\s+/g, " ")`);
      out.priorities = await d.texts("#everyone .tag, #queue li.q-card .tag");
      return d.finish();
    },

    // G-045, G-085: the profile form says what will change before it is saved; the page says a matching rule
    // set exists and who can switch it on; counsel records a check and an exemption.
    rules: async () => {
      const { out, d } = await start("compliance");
      const changed = (id) => t.js(`(document.getElementById(${JSON.stringify(id)}).dispatchEvent(new Event("change")), true)`);
      const changes = () => d.texts("#profile-changes li");
      await d.fresh("#/obligations?as=compliance", 'document.getElementById("profile-save")', "obligations with the profile form");
      out.changes_none = await changes();
      await d.set("profile-entity", "adviser");
      await d.set("profile-zone", "America/New_York");
      await d.set("profile-places", "US-NY");
      await d.pick("profile-official", "Ana Ruiz");
      await changed("profile-official");
      out.changes_first = await changes();
      await d.record("profile-save", '(document.getElementById("profile-kind") || {}).textContent === "Investment adviser"', "the recorded profile");
      out.next_step = await first("#rule-set-next .verdict");
      out.next_message = await first('#rule-set-next pre[id^="outbox-text-"]');
      out.next_buttons = await d.texts("#rule-set-next button");
      out.place_match = await d.texts("#packs .place-match");
      // One field changed: the list names that field and nothing else, and the official is still there afterwards.
      out.official_shown = await t.js('document.getElementById("profile-official").selectedOptions[0].textContent');
      await d.set("profile-zone", "America/Chicago");
      await changed("profile-zone");
      out.changes_one = await changes();
      await d.record("profile-save", 'document.getElementById("profile").textContent.includes("America/Chicago")', "the profile with a new zone");
      out.profile_after = await first("#profile .facts");
      out.keeps = (await d.shown()).includes("keeps its saved value");
      // Removing the official is said out loud before it is done.
      await d.set("profile-official", "");
      await changed("profile-official");
      out.changes_clear = await changes();
      out.headings = await d.texts("#main h3");

      await d.fresh("#/obligations?as=counsel", 'document.getElementById("pack-activate")', "obligations as counsel");
      out.counsel_next = await first("#rule-set-next");
      await t.js(`(() => { const s = document.getElementById("pack-version"); s.value = Array.from(s.options).find((o) => o.value.startsWith("adviser-example|")).value; return true; })()`);
      await d.pick("pack-approver", "Ana Ruiz");
      await d.pick("pack-owner", "Cy Okoro");
      await d.record("pack-activate", 'document.querySelectorAll("#requirements tbody tr").length > 0', "the rule set switched on");
      out.next_gone = await t.js('!document.getElementById("rule-set-next")');
      await d.set("validate-ref", "Legal file LF-2026-118");
      await d.record("pack-validate", 'Array.from(document.querySelectorAll("#packs tbody tr")).some((r) => r.textContent.includes("LF-2026-118"))', "the recorded check");
      out.checked = (await d.texts("#packs tbody tr")).find((row) => row.includes("LF-2026-118"));
      const which = await t.js('document.getElementById("exempt-which").options[0].textContent');
      out.exempt_which = which;
      await d.set("exempt-basis", "Legal file LF-2026-120");
      await d.set("exempt-review", "2027-03-31");
      await d.record("exempt-record", 'document.querySelector("#requirements .exemption")', "the recorded exemption");
      out.exemption = await first("#requirements .exemption");
      out.says_pack = /\bpacks?\b/i.test(await d.shown());
      return d.finish();
    },

    // G-087, G-092, G-093, G-094: the security lead records an incident in plain terms; the compliance officer
    // puts it under a rule set and records a fact; the page carries the next date, the account and a chronology;
    // every open date is on one axis with a table beneath.
    incident: async () => {
      const { out, d } = await start("security");
      await d.fresh("#/deadlines?as=security", 'document.getElementById("incident-report")', "deadlines with the plain incident form");
      await d.set("report-title", "Vendor mailbox incident (synthetic)");
      await d.set("report-what", "The payroll vendor told us an outside party read one shared mailbox for two days.");
      await d.set("report-provider", "Paywell (synthetic vendor)");
      await d.set("report-client", "yes");
      await t.js(`(Array.from(document.getElementById("report-systems").options).find((o) => o.textContent.startsWith("${HELD}")).selected = true)`);
      await d.record("incident-report", 'location.hash.includes("/incident/inc_") && document.getElementById("incident-account")', "the new incident");
      const incident = (await t.js("location.hash")).match(/inc_[0-9a-f]{20}/)[0];
      out.plain_next = await first("#incident-next");
      out.plain_account = await d.texts("#incident-account .facts div");
      out.account_says = await first("#account-says");
      out.plain_clocks = await first("#incident-clocks .empty");
      out.plain_chronology = await d.texts("#incident-chronology .chrono-row");
      out.security_sees_matters = await t.js('Boolean(document.getElementById("incident-matters"))');

      // The compliance officer puts it under the rule set that is switched on, names a sender and records a fact.
      await d.fresh(`#/incident/${incident}?as=compliance`, 'document.getElementById("account-save")', "the incident as the compliance officer");
      await t.js(`(() => { const s = document.getElementById("account-pack"); s.value = "adviser-example"; return true; })()`);
      await d.pick("account-sender", "Ana Ruiz");
      await d.record("account-save", 'document.getElementById("record-save")', "the incident under a rule set");
      out.systems_kept = (await d.texts("#incident-account .facts div")).find((row) => row.startsWith("Systems affected"));
      await d.set("record-reason", "From the vendor's notice");
      await d.set("record-fact", "provider_aware");
      await d.set("record-at", "2026-12-28T07:00");
      await d.set("record-confirmed", "yes");
      await d.record("record-save", 'document.querySelector("#incident-clocks .legal-due")', "the running clock");
      out.next = await first("#incident-next");
      out.chronology = await d.texts("#incident-chronology .chrono-row");
      out.chronology_now = await d.texts("#incident-chronology .chrono-now");

      await d.fresh("#/deadlines?as=compliance", 'document.querySelector("#dates-axis svg")', "deadlines with the axis");
      out.axis_label = await t.js('document.querySelector("#dates-axis svg").getAttribute("aria-label")');
      out.axis_flags = await t.js('Array.from(document.querySelectorAll("#dates-axis svg .axis-flag title")).map((e) => e.textContent)');
      out.axis_hollow = await t.js('Array.from(document.querySelectorAll("#dates-axis svg .axis-flag.hollow title")).map((e) => e.textContent)');
      out.axis_rows = await d.texts("#dates-axis tbody tr");
      out.strip = await t.js('Boolean(document.getElementById("deadline-strip")) && Boolean(document.getElementById("clocks"))');
      out.incident_rows = await d.texts("#incidents tbody tr");

      // Counsel links the incident to the matter, and only counsel is shown the link.
      await d.fresh("#/matters?as=counsel", 'document.querySelector("#main .matter a")', "the matters as counsel");
      await t.js('(window.__before = document.querySelector("#main > *"), document.querySelector("#main .matter a").click(), true)');
      await t.until('document.querySelector("#main > *") !== window.__before && document.getElementById("matter-link")', "the matter with an incident to link");
      await d.scan();
      await d.record("matter-link", '(document.getElementById("matter-incidents") || { textContent: "" }).textContent.includes("INC-")', "the linked incident");
      await d.fresh(`#/incident/${incident}?as=counsel`, 'document.getElementById("incident-matters")', "the incident as counsel");
      out.counsel_matters = await first("#incident-matters");
      await d.fresh(`#/incident/${incident}?as=compliance`, 'document.getElementById("incident-account")', "the incident as the compliance officer, afterwards");
      out.compliance_sees_matters = await t.js('Boolean(document.getElementById("incident-matters"))') || (await d.shown()).includes("2026-044");

      // IT cannot open the incident, and the workbench tells IT and the reviewer nothing of a legal date: the
      // neutral line of G-088 is no longer drawn there (the owner's review: legal dates are hidden from IT).
      const legalWords = async () => /legal (deadline|date|due)/i.test(await d.shown());
      await d.fresh("#/today?as=operator", 'document.getElementById("queue")', "the workbench as IT while a legal date runs");
      out.it_line = await first("#legal-date-everyone");
      out.it_legal_words = await legalWords();
      await d.fresh("#/today?as=reviewer", 'document.getElementById("queue")', "the workbench as the reviewer while a legal date runs");
      out.reviewer_line = await first("#legal-date-everyone");
      out.reviewer_legal_words = await legalWords();
      await d.fresh("#/today?as=compliance", 'document.querySelector(\'#everyone .strip-item[data-kind="legal_deadline"]\')', "the workbench as the compliance officer, with the date");
      out.compliance_alert = await first('#everyone .strip-item[data-kind="legal_deadline"]');
      await d.fresh(`#/incident/${incident}?as=operator`, 'document.querySelector("#main h1")', "the incident page as IT");
      out.it_incident_page = await first("#main h1");
      return d.finish();
    },

    // The regulated sample, read only: every kind of date on the axis, the neutral line for its IT sign-in, and
    // counsel's notices to copy with nothing to record.
    sample: async () => {
      const { out, d } = await start("ins-cco");
      await d.fresh("#/deadlines?as=ins-cco", 'document.querySelector("#dates-axis svg")', "the sample's deadlines with the axis");
      out.kinds = await d.texts("#dates-axis .dated-kind");
      out.states = await d.texts("#dates-axis .dated-state");
      out.axis_flags = await t.js('Array.from(document.querySelectorAll("#dates-axis svg .axis-flag title")).map((e) => e.textContent)');
      out.cco_buttons = await d.texts("#main button:not([aria-disabled])");
      await d.fresh("#/today?as=ins-it", 'document.getElementById("queue")', "the sample's workbench as IT");
      out.it_line = await first("#legal-date-everyone");
      out.it_legal_words = /legal (deadline|date|due)/i.test(await d.shown());
      await d.fresh("#/matters?as=ins-counsel", 'document.querySelector("#main .matter a")', "the sample's matters");
      out.matter_columns = await d.texts("#main .matter thead th");
      await t.js('(window.__before = document.querySelector("#main > *"), document.querySelector("#main .matter a").click(), true)');
      await t.until('document.querySelector("#main > *") !== window.__before && document.querySelector("#main .hold")', "the sample's matter");
      await d.scan();
      out.bindings = await d.texts("#main .hold .binding-state");
      out.counsel_buttons = [...new Set(await d.texts("#main button:not([aria-disabled])"))];
      out.preserves = (await d.shown()).includes("DeputyGuard preserves nothing itself");
      return d.finish();
    },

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
      // A custodian typed with no place named is never dropped quietly: the hold is not placed, and the form says why.
      await d.set("hold-custodian-1", "Records team");
      const refusal = 'document.getElementById("hold-place").parentElement.querySelector("[role=status]")';
      await d.press("hold-place");
      await t.until(`${refusal} && ${refusal}.textContent.startsWith("Not recorded")`, "the hold refused in the form");
      out.custodian_without_place = { says: await t.js(`${refusal}.textContent`), holds: await t.js('document.querySelectorAll("#main .hold").length') };
      await d.set("hold-source-1", "Storage");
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
      await d.record("matter-detail-save", '(document.getElementById("matter-learned-on") || {}).textContent === "Sun 20 Dec 2026"', "the saved details");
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
