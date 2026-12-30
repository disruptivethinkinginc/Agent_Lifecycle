// Browser phases of package "workbench" of the next build: the landing page of every role, at 1100 by 700.
// Run as "workbench:<phase>" by browser-check.mjs, which hands over its tools.

export function phases(t) {
  const one = (selector) => t.js(t.textOf(selector));
  const has = (selector) => t.js(`Boolean(document.querySelector(${JSON.stringify(selector)}))`);
  const count = (selector) => t.js(`document.querySelectorAll(${JSON.stringify(selector)}).length`);
  const size = () => t.send("Emulation.setDeviceMetricsOverride", { width: 1100, height: 700, deviceScaleFactor: 1, mobile: false });
  const sideways = () => t.js("document.documentElement.scrollWidth > innerWidth + 1");
  const READY = 'document.getElementById("queue") && document.getElementById("workbench-who")';
  // The rows of the tab in view, read as a person reads them.
  const rows = () => t.js(`Array.from(document.querySelectorAll("#queue > li.q-card")).filter((e) => !e.hidden).map((e) => {
    const say = (s) => (e.querySelector(s) || { textContent: "" }).textContent.trim().replace(/\\s+/g, " ");
    return { ask: say(".q-title"), object: say(".q-kind"), why: say(".q-why"), who: say(".q-actor"), due: say(".q-due"), age: say(".q-age"),
      buttons: e.querySelectorAll('a.next, button:not([aria-disabled="true"])').length, action: say(":scope > a.q-next") }; })`);
  const tabs = (d) => d.texts("#queue-switch .seg");
  // The count four ways: the first tab's label, the rows under it, the line beside the heading and what the
  // package offers the navigation.
  const counts = async (d) => ({
    tab: Number(((await one("#queue-mine")).match(/\((\d+)\)$/) || [])[1]),
    rows: await t.js('Array.from(document.querySelectorAll("#queue > li.q-card")).filter((e) => e.getAttribute("data-tab") === "needs").length'),
    slot: await t.js('import("/ui/ext-workbench.js").then((m) => m.needsYou())'),
    line: Number(await t.js('document.getElementById("workbench-count").getAttribute("data-count")')),
    tab_labels: await tabs(d),
  });

  return {
    // Every read-only sample: nothing is written in this phase.
    sample: async () => {
      const out = { dead_controls: [], sideways: [] };
      const d = t.driver(out);
      const open = async (who, what) => {
        await d.fresh(`#/today?as=${who}`, READY, what);
        if (await sideways()) out.sideways.push(who);
      };
      await size();
      await t.send("Page.navigate", { url: `${t.base}/#/today?as=ins-cco` });
      await t.until(READY, "the workbench as the compliance officer");
      await d.scan();
      if (await sideways()) out.sideways.push("ins-cco");

      // WB-1: the first visit, with the role's explainer showing, and the first row is on the first screen.
      const cco = {};
      out.hello = { first: await has("#hello") };
      cco.first_screen = await t.js(`(() => {
        const shown = Array.from(document.querySelectorAll("#queue > li.q-card")).filter((e) => !e.hidden).map((e) => e.getBoundingClientRect());
        const grid = document.querySelector(".wb-grid");
        const above = Array.from(document.querySelector(".workbench").children).filter((e) => e.compareDocumentPosition(grid) & Node.DOCUMENT_POSITION_FOLLOWING && e.getBoundingClientRect().height > 0);
        return { window: [innerWidth, innerHeight], first_row: { top: Math.round(shown[0].top), bottom: Math.round(shown[0].bottom) },
          rows_on_screen: shown.filter((r) => r.top >= 0 && r.bottom <= innerHeight).length,
          heading: document.getElementById("today-headline").textContent.trim(), heading_tag: document.getElementById("today-headline").tagName,
          who: document.getElementById("workbench-who").textContent.trim().replace(/\\s+/g, " "), blocks_above_queue: above.length }; })()`);
      cco.title = await t.js("document.title");
      cco.rows = await rows();
      cco.order = { title: await t.js('document.getElementById("queue-order").getAttribute("data-tip")'), text: await one("#queue-order"), sentence_above: await has("p#queue-order") };
      cco.alerts = await d.texts("#everyone .strip-item > .tag");
      cco.alert_text = await one('#everyone .strip-item[data-kind="legal_deadline"]');
      cco.deadline_times_on_page = await t.js('(document.getElementById("main").innerText.match(/30 Dec/g) || []).length');
      cco.old_blocks = { tiles: await has("#today-tiles"), dates: await has("#today-dates"), legal_date_banner: await has("#legal-date-everyone"),
        headline_sentence: await has("p#today-headline"), queue_order_sentence: await has("p#queue-order"), reviews_bars: await has('#main [id^="review-"]') };
      cco.incident_rows_all_tabs = await t.js('Array.from(document.querySelectorAll("#queue > li.q-card")).filter((e) => e.querySelector(".q-kind").textContent.includes("INC-0001")).length');
      cco.modules = await d.texts(".wb-module h3");
      cco.see_all = await count(".wb-module a.wb-see-all");
      cco.assessment = await one("#module-assessment .wb-bar-says");
      cco.quick = { labels: await d.texts("#quick-actions li"), links: await count("#quick-actions a"), reasons: await d.texts("#quick-actions .wb-quick-why") };
      out.cco = cco;

      // WB-9: "Got it" closes the explainer, and it does not come back on the next visit.
      await d.press("hello-got-it");
      out.hello.after_got_it = await has("#hello");
      await d.fresh("#/inventory?as=ins-cco", 'document.querySelector("#main h1")', "another screen");
      await open("ins-cco", "the workbench a second time");
      out.hello.second_visit = await has("#hello");

      // WB-6: one count, wherever it is shown, for every role of every sample.
      out.counts = { "ins-cco": await counts(d) };
      for (const who of ["ins-counsel", "ins-audit", "ins-sec", "ins-it", "acct-tech", "lab-tech"]) {
        await open(who, `the workbench as ${who}`);
        out.counts[who] = await counts(d);
        if (who === "ins-counsel") {
          out.counsel = {
            hold_rows_all_tabs: await t.js('Array.from(document.querySelectorAll("#queue > li.q-card")).filter((e) => e.querySelector(".q-kind").textContent.includes("M-0001")).length'),
            custodian_counts: await t.js('document.getElementById("queue").textContent.match(/\\d+ of \\d+ custodians/g) || []'),
          };
        }
        if (who === "ins-audit") {
          out.audit = { tabs: await tabs(d), waiting_on_you: (await d.shown()).includes("Waiting on you"), rows: await rows(), can_cannot: await has("#can-cannot") };
        }
        if (who === "ins-it") {
          out.it = { alerts: await d.texts("#everyone .strip-item > .tag"), alert_text: await one("#everyone"),
            legal_words: /legal (deadline|date|due)/i.test(await d.shown()) };
        }
        if (who === "lab-tech") out.empty = { rows: await rows(), tabs: await tabs(d) };
      }

      // The other two tabs hold what they say they hold, and a press on a tab hides nothing for good.
      await open("ins-cco", "the workbench as the compliance officer, again");
      await d.press("queue-others");
      out.others = { rows: (await rows()).length, yours: (await rows()).filter((r) => r.who.startsWith("You")).length };
      await d.press("queue-watching");
      out.watching = { rows: (await rows()).length };
      await d.press("queue-mine");
      out.back = { rows: (await rows()).length };
      await d.scan();
      return d.finish();
    },

    // A workspace of one's own: the kind of organisation on step 1, one next step, the explainer once, quick actions.
    own: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await size();
      await t.send("Page.navigate", { url: `${t.base}/#/today?as=operator` });
      await t.until('document.getElementById("new-workspace-name") && document.getElementById("create-kind") && document.getElementById("create-kind").options.length > 1', "step 1 of creating a workspace");
      await d.scan();
      out.create = { kind_on_step_one: await has(".start-form #create-kind"), kinds: (await count("#create-kind option")) - 1,
        chosen_beforehand: await t.js('document.getElementById("create-kind").value') };
      await d.set("new-workspace-name", "Harbor Line Mutual");
      await d.set("your-name", "Sam Rivera");
      await d.set("create-kind", "insurer");
      await d.record("create-workspace", 'location.hash.startsWith("#/add") && document.querySelector("#main h1")', "the next step after creating");
      await t.sleep(400);
      out.create.asked_again_after = await has("#org-kind-ask");
      out.create.kind_saved = await t.js('fetch("/v1/organisation", { headers: { Authorization: "Bearer local-fixture-operator" } }).then((r) => r.json()).then((p) => p.kind)');

      await d.fresh("#/today?as=operator", READY, "the workbench of a new workspace");
      out.first = { rows: await rows(), tabs: await tabs(d), asked_on_the_page: await has("#org-kind-ask") };
      out.hello = { first: await has("#hello") };
      await d.press("hello-got-it");
      out.hello.after_got_it = await has("#hello");
      await t.sleep(400);
      await t.send("Page.reload");
      await t.sleep(300);
      await t.until(READY, "the workbench after a reload");
      out.hello.after_reload = await has("#hello");
      out.hello.help = await one("#role-help");
      await d.press("role-help");
      out.hello.after_help = await has("#hello");
      out.hello.help_expanded = await t.js('document.getElementById("role-help").getAttribute("aria-expanded")');
      await d.press("role-help");
      out.hello.help_closes = await has("#hello");
      await d.scan();

      out.quick = { labels: await d.texts("#quick-actions li"), links: await count("#quick-actions a.wb-quick-link") };
      await t.js('(window.__before = document.querySelector("#main > *"), document.querySelector("#quick-actions a").click(), true)');
      await t.until('document.querySelector("#main > *") !== window.__before && document.querySelector("#main h1")', "the screen a quick action opens");
      out.quick_opens = await one("#main h1");
      await d.scan();
      return d.finish();
    },

    // QUE-2, in a workspace the test has filled: "Mark as seen" is on the row, and the row stays.
    seen: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await size();
      await t.send("Page.navigate", { url: `${t.base}/#/today?as=counsel` });
      await t.until(READY, "the workbench as counsel, added to the workspace");
      const marked = { offered: await has('#queue [id^="ack-"]') };
      const row = await t.js('(document.querySelector(\'#queue [id^="ack-"]\') || { closest: () => ({ getAttribute: () => null }) }).closest("li").getAttribute("data-row")');
      const mine = `document.querySelector('#queue > li[data-row=${JSON.stringify(row)}]')`;
      marked.rows_before = await t.js('Array.from(document.querySelectorAll("#queue > li.q-card")).filter((e) => e.getAttribute("data-tab") === "needs").length');
      marked.state_before = await t.js(`${mine}.querySelector(".attention-state").textContent.trim()`);
      await t.js(`(${mine}.querySelector('[id^="ack-"]').click(), true)`);
      await t.until(`${mine} && ${mine}.querySelector(".attention-state") && ${mine}.querySelector(".attention-state").textContent.trim().startsWith("Seen by")`, "the notice marked as seen");
      marked.rows_after = await t.js('Array.from(document.querySelectorAll("#queue > li.q-card")).filter((e) => e.getAttribute("data-tab") === "needs").length');
      marked.still_listed = await t.js(`${mine}.getAttribute("data-tab") === "needs" && !${mine}.hidden`);
      marked.state_after = await t.js(`${mine}.querySelector(".attention-state").textContent.trim()`);
      marked.offered_after = await t.js(`Boolean(${mine}.querySelector('[id^="ack-"]'))`);
      marked.count_after = Number(await t.js('document.getElementById("workbench-count").getAttribute("data-count")'));
      out.seen = marked;
      // IT is told of the same hold in the alerts strip, by reference, and can mark that notice there.
      await d.fresh("#/today?as=operator", READY, "the workbench as IT, with the hold");
      out.it = { alerts: await d.texts("#everyone .strip-item > .tag"), offered: await has('#everyone [id^="ack-"]'), rows_with_a_mark: await count('#queue [id^="ack-"]'),
        names_the_matter: (await d.shown()).includes("Supplier dispute") };
      await t.js('(document.querySelector(\'#everyone [id^="ack-"]\').click(), true)');
      await t.until('document.querySelector("#everyone .attention-state") && document.querySelector("#everyone .attention-state").textContent.trim().startsWith("Seen by")', "the hold's notice marked as seen");
      out.it.state_after = await one("#everyone .attention-state");
      out.it.alerts_after = await d.texts("#everyone .strip-item > .tag");
      await d.scan();
      return d.finish();
    },
  };
}
