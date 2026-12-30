// Browser phases of gap package "setup": the inventory, Settings, the plan comparison and getting lists in.
// Run as "setup:<phase>" by browser-check.mjs, which hands over its tools. Every file used here is made up.

import { writeFileSync } from "node:fs";
import { join } from "node:path";

const pad = (n) => String(n).padStart(3, "0");
// Thirty computers, some named and with a main user. The last five hold an AI app.
const DEVICES = ["Device ID,Computer name,User,Application,Publisher,Department,Report date",
  ...Array.from({ length: 30 }, (_, i) => {
    const id = `D-${pad(i + 1)}`;
    const label = i === 0 ? "Front desk laptop,Ana Ruiz" : i === 1 ? "Studio Mac,Bo Lind" : ",";
    const rows = [`${id},${label},Microsoft Excel,Microsoft,${i < 15 ? "Studio" : "Office"},2026-12-27`];
    if (i < 10) rows.push(`${id},${label},ChatGPT,OpenAI,Studio,2026-12-27`);
    if (i >= 25) rows.push(`${id},${label},Claude,Anthropic,Office,2026-12-27`);
    // One application is named with markup. It has to stay text, and be flagged as unusual.
    if (i === 2) rows.push(`${id},${label},<img src=x onerror="window.__ran=1">,Nobody,Studio,2026-12-27`);
    return rows.join("\n");
  })].join("\n");
const STAFF = "Name,Department,Status\nAna Ruiz,Studio,active\nBo Lind,Studio,active\nCy Okoro,Office,active\n";
const THINGS = "Thing,Owner,What for\nInvoice matcher,Ana Ruiz,Matches invoices to orders\nTimesheet reminder,Bo Lind,Reminds people to file timesheets\n";
const APPS = "Application name,Publisher,Device count,Report date\nChatGPT,OpenAI,17,2026-12-22\nOtter.ai,Otter.ai Inc.,4,2026-12-22\n";

export function phases(t) {
  const one = (selector) => t.js(t.textOf(selector));
  const has = (selector) => t.js(`Boolean(document.querySelector(${JSON.stringify(selector)}))`);
  const put = (name, text) => writeFileSync(join(t.work, `${name}.csv`), text, "utf8");
  const give = async (selector, names) => {
    const { root } = await t.send("DOM.getDocument", { depth: 1 });
    const { nodeId } = await t.send("DOM.querySelector", { nodeId: root.nodeId, selector });
    await t.send("DOM.setFileInputFiles", { nodeId, files: names.map((name) => join(t.work, `${name}.csv`)) });
  };
  const change = (id, value) => t.js(`(() => { const e = document.getElementById(${JSON.stringify(id)}); e.value = ${JSON.stringify(value)};
    e.dispatchEvent(new Event("change", { bubbles: true })); return true; })()`);
  const pickFirst = (id) => t.js(`(() => { const e = document.getElementById(${JSON.stringify(id)}); e.value = Array.from(e.options).find((o) => o.value).value;
    e.dispatchEvent(new Event("change", { bubbles: true })); return e.options[e.selectedIndex].textContent; })()`);

  return {
    // What a read-only sample shows: counts that reconcile, every system as AI or not, Settings in sections, plans.
    sample: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await t.send("Page.navigate", { url: `${t.base}/#/today?as=acct-tech` });
      await t.until('document.getElementById("today-headline") && document.getElementById("coverage-number")', "Today in the sample");
      out.today = { coverage: await one("#coverage-headline"), no_source: await one("#no-source-for"), not_included: await has("#not-included"),
        sources: await one("#today-source-count"), counts: await one("#today-counts") };

      // The one table of systems and AI apps, with one count, a chip to narrow it and a list of types.
      await d.fresh("#/inventory?as=acct-tech", 'document.querySelector("#systems-table table")', "Inventory, the systems table");
      const shown = () => one("#inv-count");
      out.everything = { tabs: await d.texts(".tabs a"), count: await shown(), coverage: await one("#coverage-says"),
        rows: await t.js('document.querySelectorAll("#systems-table tr[data-row]").length'), columns: await d.texts("#systems-table thead th[data-col]"),
        offered: await t.js('Array.from(document.querySelectorAll("#column-picker label")).map((e) => e.textContent.trim())'),
        types: await d.texts("#type-filter option"), write_controls: await t.js('document.querySelectorAll("#bulk-bar details.bulk-action button:not([aria-disabled])").length') };
      await t.js(`(document.querySelector('#conditions button[data-condition="outside"]').click(), true)`);
      out.everything.outside = await shown();
      await t.js(`(document.querySelector('#conditions button[data-condition="outside"]').click(), true)`);
      await change("type-filter", "ai_app");
      out.everything.apps = await shown();
      await d.press("inventory-download");
      await t.until('document.getElementById("inventory-download-status").textContent.startsWith("Downloaded")', "the download to be confirmed");
      out.everything.download = await one("#inventory-download-status");
      // What is counted, said once: the systems, what sits beside them, and the three measures over them.
      await d.fresh("#/inventory/coverage?as=acct-tech", 'document.getElementById("population-says")', "Inventory, coverage");
      Object.assign(out.everything, { population: await one("#population-says"), beside: await d.texts("#population-beside li"), measures: await has("#measure-bars svg") });

      await d.fresh("#/inventory/aiuse?as=ins-cco", 'document.getElementById("ai-every-system")', "AI or not");
      out.ai = { says: await one("#ai-says"), people: await one("#ai-people-say"), rows: await t.js('document.querySelectorAll("#ai-every-system tbody tr").length'),
        bar: await has("#ai-bar svg"), form: await has("#ai-decide button:not([aria-disabled])"), heads: await d.texts("#use-observed thead th") };
      await d.fresh("#/inventory/owners?as=acct-tech", 'document.getElementById("who-uses")', "people");
      out.people = { who_uses: await one("#who-uses"), fold: await has("#show-everyone") };
      await d.fresh("#/inventory/applications?as=acct-tech", 'document.querySelector("#main table")', "applications");
      out.applications = { columns: await d.texts("#main thead th") };
      await d.fresh("#/inventory/map?as=acct-tech", 'document.getElementById("map-filter")', "the map");
      await t.js('(window.__before = document.querySelector("#main > *"), true)');
      await change("map-filter", "outside");
      await t.until('document.querySelector("#main > *") !== window.__before && document.getElementById("map-narrowed")', "the narrowed map");
      out.map = { narrowed: await one("#map-narrowed"), choices: await d.texts("#map-filter option") };
      await change("map-filter", "all");
      await d.fresh("#/inventory/changes?as=acct-tech", 'document.querySelector("#main h3")', "what changed");
      out.changes = await one("#changes-says");

      // Settings: one section at a time, each with its own address, and the same count of sources as everywhere.
      await d.fresh("#/sources?as=acct-tech", 'document.getElementById("settings-sections") && document.getElementById("sources-account")', "Settings");
      out.settings = { tabs: await d.texts("#settings-sections button"), count: await one("#source-count"),
        shown: await t.js('Array.from(document.querySelectorAll(".settings-section")).filter((e) => !e.hidden).map((e) => e.getAttribute("data-section"))'),
        arrived: await d.texts("#sources-account tbody tr td:nth-child(3)"), states: await d.texts("#sources-account tbody tr td:nth-child(2)"),
        raw_codes: /declared_incomplete|watermark_lag|rows_quarantined/.test(await one("#settings-sources")),
        flagged: await t.js('document.querySelectorAll("#settings-sources .unusual-name").length') };
      await d.record("settings-tab-rules", 'document.getElementById("file-only") && location.hash.startsWith("#/settings/rules")', "Data rules, from its tab");
      out.settings.rules_shown = await t.js('Array.from(document.querySelectorAll(".settings-section")).filter((e) => !e.hidden).map((e) => e.getAttribute("data-section"))');
      out.settings.rules = { file_only: await one("#file-only-says"), fields: await one("#fields-taken"), signals: await one("#signal-rules-says"),
        controls: await t.js('document.querySelectorAll("#settings-rules button:not([aria-disabled]), #settings-rules input:not([aria-disabled])").length') };
      await d.fresh("#/sources/plan?as=acct-tech", 'document.getElementById("compare-plans")', "the plan");
      await t.js('(document.getElementById("compare-plans").open = true, true)');
      await t.until('document.querySelector("#compare-plans-limits table")', "the plan comparison");
      out.plans = { limits: await d.texts("#compare-plans-limits tbody td"), heads: await d.texts("#compare-plans-limits thead th"),
        features: (await d.texts("#compare-plans-features tbody tr")).length, note: await one("#compare-plans-note"), text: await one("#compare-plans") };

      await d.fresh("#/reports?as=acct-tech", 'document.getElementById("download-says")', "Reports");
      out.reports = await one("#download-says");
      // A review that leaves the building names what no source covers.
      await d.fresh("#/assurance?as=ins-cco", `document.querySelector('#main a[href^="#/exam/"]')`, "Assurance as compliance");
      await d.fresh(await t.js(`document.querySelector('#main a[href^="#/exam/"]').getAttribute("href")`), 'document.getElementById("exam-not-covered")', "a review with what it does not cover");
      out.exam = await one("#exam-not-covered");
      // Where each list comes from, for someone who cannot import: steps, a request to send, a sample file.
      await d.fresh("#/add?as=acct-tech", 'document.getElementById("guide-roster")', "the guides");
      out.guides = { lists: await t.js('document.querySelectorAll("[id^=guide-]").length'), roster: await one("#guide-roster"), ask: await one("#ask-roster"),
        sample: await has("#sample-roster"), copy: await has("#copy-ask-roster") };
      // Groups became conditions: the old address lands on the table, and a condition with nothing in it is folded away.
      await t.js('(location.hash = "#/groups?as=premium-tech", true)');
      await t.until('location.hash.startsWith("#/inventory/systems") && document.getElementById("conditions")', "the systems table, from the old Groups address");
      await d.scan();
      out.groups = { lands: await t.js("location.hash"), chips: await t.js('document.querySelectorAll("#conditions button.chip[data-condition]").length'),
        empty_shown: await t.js(`document.querySelectorAll('#conditions > button.chip[data-count="0"]').length`),
        empty_folded: await t.js(`document.querySelectorAll('#conditions-none button.chip[data-count="0"]').length`) };
      return d.finish();
    },

    // A person with no staff numbers and no keyed list gets their lists in, and sees what was left out.
    operator: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      put("named-devices", DEVICES); put("staff-by-name", STAFF); put("things", THINGS); put("app-counts", APPS);
      await t.send("Page.navigate", { url: `${t.base}/#/?as=operator` });
      await t.until('document.getElementById("create-workspace")', "the start screen");
      await d.set("new-workspace-name", "Harbor Line Architecture");
      await t.js('(document.getElementById("create-workspace").click(), true)');
      await t.until('document.getElementById("add-files") && document.getElementById("typed-forms")', "the add screen in the new workspace");

      const mark = t.requests.length;
      await give("#add-files", ["named-devices", "staff-by-name", "things", "app-counts"]);
      await t.until('document.getElementById("fit-devices") && document.getElementById("it-is-0")', "the lists read and the unknown file asked about");
      out.added = { lists: await t.js('Array.from(document.querySelectorAll("#add-lists > li [id^=remove-]")).map((e) => e.id.slice(7))'),
        by_name: await one("#by-name-roster"), unknown: await one("#add-unknown"), one_list_choice: await has("#fit-source"), fit: await one("#fit-devices h3"),
        compare: await has("#compare-plans-devices"), plan: await one("#add-plan"), guide: await one("#guide-access_grants"), import_offered: await has("#import-all") };
      // "It is a…": the person says what the unknown file is and which column holds the name.
      await change("kind-0", "asset_register");
      await t.until('document.getElementById("column-0-name")', "the question about the name column");
      out.added.asked = await d.texts("#it-is-0 label");
      await change("column-0-name", "Thing");
      await t.until('document.getElementById("by-name-asset_register")', "the list read as the kind the person named");
      out.added.said = { by_name: await one("#by-name-asset_register"), owners: await one("#owners-by-name-asset_register"), unknown_left: await has("#add-unknown") };
      // Computers are chosen by name where the list gives one.
      await t.js('(document.getElementById("keep-devices-mine").click(), true)');
      await t.until('document.getElementById("mine-devices-0")', "the computers to choose from");
      out.added.pick = await t.js('Array.from(document.querySelectorAll("#fit-devices .picklist label")).slice(0, 3).map((e) => e.textContent.trim().replace(/\\s+/g, " "))');
      await t.js('(() => { for (let i = 0; i < 25; i += 1) document.getElementById(`mine-devices-${i}`).click(); return true; })()');
      await t.until('document.getElementById("import-all")', "the import offered once the plan fits");
      out.added.summary = await one("#add-summary");
      out.added.sent_before_import = t.requests.slice(mark).filter((r) => r.method !== "GET").length;
      const sent = t.requests.length;
      await t.js('(document.getElementById("import-all").click(), true)');
      await t.until('document.getElementById("found") && document.getElementById("not-included")', "what was found and what was left out, on Today", 400);
      out.found = { results: await d.texts("#found-results li"), not_included: await one("#not-included"), one_list: await one("#one-list"), coverage: await one("#coverage-headline"),
        imports_sent: t.requests.slice(sent).filter((r) => r.method === "POST" && r.url.endsWith("/v1/imports")).length };

      // One person named as the owner of an AI app and of a system, from the same list.
      await d.fresh("#/inventory?as=operator", 'document.getElementById("bulk-owner-go")', "Inventory, the systems table");
      out.inventory = { systems: await one("#inv-count"), rows: await d.texts("#systems-table tr[data-row] th.name") };
      // What was left out is a standing record: it is still said when Today is opened again.
      await d.fresh("#/today?as=operator", 'document.getElementById("today-headline") && document.getElementById("not-included")', "Today again");
      out.found.still_said = await one("#not-included");
      await d.fresh("#/inventory?as=operator", 'document.getElementById("bulk-owner-go")', "Inventory again");
      await t.js(`(() => { const boxes = Array.from(document.querySelectorAll('#systems-table input[data-pick^="prd_"]')); boxes[0].click(); return true; })()`);
      out.inventory.owner = await pickFirst("bulk-owner");
      await d.press("bulk-owner-go");
      await t.until('document.getElementById("bulk-status").textContent.includes("is named for")', "the owner named for the ticked row");
      await change("type-filter", "ai_app");
      out.inventory.app_owners = await d.texts('#systems-table tr[data-row] td[data-label="Owner"]');
      await d.fresh("#/inventory/applications?as=operator", 'document.getElementById("app-owner-card")', "applications");
      out.inventory.application_columns = await d.texts("#main thead th");
      out.inventory.unusual = { flagged: await t.js('document.querySelectorAll("#main .unusual-name").length'),
        injected: await t.js('document.querySelectorAll("#main img, #main script").length'), ran: await t.js("Boolean(window.__ran)") };
      const product = await t.js(`document.querySelector('#main table a[href^="#/product/"]').getAttribute("href")`);
      await d.fresh(product, 'document.getElementById("product-owner-card")', "an application");
      out.product = { owner: await one("#product-owner-card"), computers: await d.texts("#main table tbody tr td:first-child") };
      await d.fresh("#/inventory/owners?as=operator", 'document.getElementById("who-uses")', "people");
      out.who_uses = await d.texts("#who-uses tbody tr");

      // AI or not: a named person records an answer and a reason for a system.
      await d.fresh("#/inventory/aiuse?as=operator", 'document.getElementById("ai-record")', "AI or not");
      await d.set("ai-reason", "It only moves files on a timer");
      await change("ai-answer", "not_ai");
      await d.record("ai-record", 'document.getElementById("ai-every-system")', "the recorded answer");
      out.ai = { answers: await d.texts("#ai-every-system tbody tr td:nth-child(4)"), people: await one("#ai-people-say") };
      const asset = await t.js(`document.querySelector('#ai-every-system a[href^="#/asset/"]').getAttribute("href")`);
      await d.fresh(asset, 'document.getElementById("mark-form")', "a system's page with its marks");
      await d.set("mark-reason", "Holds client payment details");
      await d.record("mark-on", 'document.getElementById("asset-marks-list")', "the mark on the system");
      out.mark = await one("#asset-marks-list");

      // No file: a tool, a person and a leaving date are typed in.
      await d.fresh("#/add?as=operator", 'document.getElementById("typed-tool-add")', "the typed forms");
      await d.set("typed-tool-name", "Meeting notes bot");
      // Adding one ends on its own record, which says that it worked.
      await d.record("typed-tool-add", 'document.querySelector("#recorded .said-words") && document.querySelector("#recorded .said-words").textContent.includes("Meeting notes bot")', "the record of the typed tool");
      out.typed = { tool: await one("#recorded .said-words") };
      await d.fresh("#/add?as=operator", 'document.querySelector("#typed-person a")', "the typed forms once more");
      // One person is added in one place: the form points at People in Inventory, which looks for the name first.
      await d.fresh(await t.js(`document.querySelector("#typed-person a").getAttribute("href")`), 'document.getElementById("person-add-go")', "People, with the add form open");
      await d.set("person-name", "Sam Okafor");
      await d.record("person-add-go", 'document.getElementById("person-result")', "the person added");
      out.typed.person = await one("#person-result");
      await d.fresh("#/add?as=operator", 'document.getElementById("typed-leaver")', "the typed forms again");
      await t.js(`(() => { const s = document.getElementById("typed-leaver"); s.value = Array.from(s.options).find((o) => o.textContent === "Bo Lind").value; return true; })()`);
      await d.set("typed-last-day", "2027-01-15");
      await d.record("typed-leaving-add", 'document.getElementById("typed-result").textContent.includes("last day")', "the typed leaving date");
      out.typed.leaving = await one("#typed-result");

      // Data rules: files only, said with the name of whoever set it, and the rules for signal data.
      await d.fresh("#/sources/rules?as=operator", 'document.getElementById("file-only-save")', "Data rules");
      out.rules = { before: await one("#file-only-says") };
      await d.record("file-only-save", 'document.getElementById("file-only-says").textContent.startsWith("On.")', "files only turned on");
      out.rules.on = await one("#file-only"); out.rules.by = await one("#file-only-by");
      await d.set("signal-days", "30"); await d.set("signal-group", "3");
      await d.record("signal-rules-save", 'document.getElementById("signal-rules-says").textContent.includes("30 days")', "the signal rules");
      out.rules.signals = await one("#signal-rules-says");
      await d.fresh("#/sources/connections?as=operator", 'document.getElementById("connectors")', "Connections");
      out.rules.connections = { note: await one("#connectors-plan-note"), schedules: await one("#schedules-simulation"),
        buttons: await t.js('document.querySelectorAll("#connector-cards button:not([aria-disabled])").length') };
      await d.fresh("#/sources/rules?as=operator", 'document.getElementById("file-only-save")', "Data rules again");
      await d.record("file-only-save", 'document.getElementById("file-only-says").textContent.startsWith("Off.")', "files only turned off");
      out.rules.off = await one("#file-only-by");

      // The one-file page says the limit before Import is pressed and no longer points at a folder of samples.
      await d.fresh("#/preview?as=operator", 'document.getElementById("file")', "the one-file page");
      await give("#file", ["named-devices"]);
      await t.until('document.getElementById("import-file")', "the file previewed");
      out.one_file = { over_limit: await one("#over-limit"), samples_folder: (await d.shown()).includes("samples folder"), guide: await has("#guide-device_software"),
        note: await one("#one-file-note") };
      // On Free the conditions are still there. What the plan leaves out is a saved view, said in words with nothing to press.
      await d.fresh("#/inventory/systems?as=operator", 'document.getElementById("save-view-plan")', "the saved-view notice on Free");
      out.groups_gate = { compare: await has("#compare-plans-groups"), controls: await t.js('document.querySelectorAll("#save-view-plan button, #save-view-plan input, #save-view-plan select").length'),
        chips: await t.js('document.querySelectorAll("#conditions button.chip[data-condition]").length') };
      return d.finish();
    },

    // On a plan with connections: a read schedule over the scripted sources, signal rules and a team named by a person.
    paid: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await t.send("Page.navigate", { url: `${t.base}/#/sources/connections?as=operator` });
      await t.until('document.getElementById("connect-registry_api")', "Connections on a plan that includes them");
      out.before = await d.texts("#schedules tbody tr");
      await d.record("connect-registry_api", 'document.getElementById("collect-registry_api")', "the registry connected");
      await d.pick("schedule-key", "Model registry");
      await d.set("schedule-hours", "6");
      await d.record("schedule-save", 'document.getElementById("schedules").textContent.includes("Due now")', "the schedule saved");
      out.scheduled = await d.texts("#schedules tbody tr");
      await d.record("schedule-run", 'document.getElementById("schedule-status").textContent.includes("read")', "what was due, read");
      out.ran = { said: await one("#schedule-status"), rows: await d.texts("#schedules tbody tr"), simulation: await one("#schedules-simulation") };
      await d.record("connect-endpoint_signals", 'document.getElementById("collect-endpoint_signals")', "the signal export connected");
      await d.record("collect-endpoint_signals", 'document.getElementById("state-endpoint_signals").textContent.includes("read to the end")', "the signals read");
      await d.fresh("#/sources/signals?as=operator", 'document.querySelector("#ai-signals table")', "AI-use signals");
      out.signals = { note: await one("#signal-rules-note"), computers: await d.texts("#ai-signals tbody tr td:nth-child(6)"), form: await has("#signal-team-save") };
      if (out.signals.form) {
        out.signals.named = await pickFirst("signal-team-row");
        await d.set("signal-team-name", "Studio operations");
        await d.record("signal-team-save", 'document.getElementById("ai-signals").textContent.includes("Studio operations")', "the team named by a person");
        out.signals.teams = await d.texts("#ai-signals tbody tr td:nth-child(4)");
      }
      await d.fresh("#/sources?as=operator", 'document.getElementById("sources-account")', "how each source's data arrived");
      out.arrived = await d.texts("#sources-account tbody tr td:nth-child(3)");
      return d.finish();
    },
  };
}
