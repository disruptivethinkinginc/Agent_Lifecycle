// Browser phases of gap package "record": one system's record, as a read-only sample shows it and as a local
// operator and a business owner use it. Run as "record:<phase>" by browser-check.mjs, which hands over its tools.

export function phases(t) {
  const one = (selector) => t.js(t.textOf(selector));
  const count = (selector) => t.js(`document.querySelectorAll(${JSON.stringify(selector)}).length`);
  const hrefOf = (selector) => t.js(`(document.querySelector(${JSON.stringify(selector)}) || { getAttribute: () => null }).getAttribute("href")`);
  const linkNamed = (name) => t.js(`(Array.from(document.querySelectorAll('#main a[href*="/asset/agt_"]')).find((a) => a.textContent.trim() === ${JSON.stringify(name)}) || { getAttribute: () => null }).getAttribute("href")`);
  const start = async (who) => {
    await t.send("Page.navigate", { url: `${t.base}/#/today?as=${who}` });
    await t.until('document.getElementById("today-headline")', `Today as ${who}`);
  };
  const named = () => t.until('Array.from(document.querySelectorAll("#main details.evidence-named summary")).some((s) => /\\(\\w{3} \\d+ \\w{3} \\d{4}\\)/.test(s.textContent))', "evidence named by its source");

  return {
    // A read-only sample: the verdict, the six stages, the tabs, the one scale, evidence by source, and no control
    // that writes.
    sample: async () => {
      const out = { dead_controls: [], buttons: [] };
      const d = t.driver(out);
      // Every button a sample is offered on the screens visited here. Each only reads, prints or rearranges.
      const fresh = d.fresh;
      d.fresh = async (...args) => {
        await fresh(...args);
        for (const label of await d.texts("#main button:not([aria-disabled])")) if (!out.buttons.includes(label)) out.buttons.push(label);
      };
      await start("acct-tech");

      // Inventory: a miniature of the rail beside each system.
      await d.fresh("#/inventory/assets?as=acct-tech", 'document.querySelector(".mini-rail")', "the inventory with its miniature rails");
      // The one systems table lists AI apps beside systems. A rail belongs to a system, so the rows counted are those.
      out.inventory = { rails: await count("#main .mini-rail"), marks: await count("#main td .mini-rail:first-of-type .mini-seg"), key: await one("#rail-key"),
        rows: await count('#systems-table tr[data-row^="agt_"]'), spoken: await one("#main .mini-rail .sr-only") };
      const expense = await linkNamed("Expense Bot");

      // A system whose register entry and sources disagree.
      await d.fresh(expense, 'document.getElementById("lifecycle") && document.getElementById("verdict-line")', "the record of a system");
      await named();
      out.system = {
        title: await t.js("document.title"), line: await one("#verdict-line"),
        stages: await d.texts("#lifecycle .stage-name"), words: await d.texts("#lifecycle .stage-word"),
        disagrees: await one("#records-disagree"), readings: await d.texts("#records-disagree .readings li"),
        parts: await d.texts(".record-tabs button"),
        shown: await t.js('Array.from(document.querySelectorAll(".record-pane")).filter((e) => !e.hidden).map((e) => e.getAttribute("data-pane"))'),
        first_heading: await one('.record-pane[data-pane="overview"] > h2'),
        chips: await d.texts('.record-pane[data-pane="overview"] .says .basis-says'),
        stops: await one("#stops-sentence"), approval: await one("#approval-says"), in_place: await one("#approval-in-place"),
        versions: await one("#versions-says"), work_rows: await count("#exit-work tbody tr"),
        keep: await one("#keep-says"), owner_form: await count("#main #assign-owner") > 0,
        evidence_summaries: (await d.texts("#main details.evidence-named summary")).slice(0, 6),
        evidence_rows: (await d.texts("#main details.evidence-named li")).slice(0, 4),
        codes_in_text: await t.js('(document.getElementById("main").textContent.match(/\\b(?:ev|rdg)_[0-9a-f]{20}\\b/g) || []).length'),
        check_states: await d.texts('.record-pane[data-pane="exit"] table td .tag'),
        history_rows: await count('.record-pane[data-pane="history"] .chrono-row'),
        history_first: await one('.record-pane[data-pane="history"] .chrono-row'),
        plan_words: await t.js('(document.getElementById("main").textContent.match(/\\b(?:Free|Essentials|Professional|Premium)\\b/g) || [])'),
        writes_offered: await count("#main #stops-form button:not([aria-disabled]), #main #approval-form button:not([aria-disabled]), #main #version-form button:not([aria-disabled]), #main #work-form button:not([aria-disabled]), #main .plan-form button:not([aria-disabled]), #main #assign-owner button:not([aria-disabled])"),
      };
      await d.press("part-exit");
      out.system.after_exit = await t.js('Array.from(document.querySelectorAll(".record-pane")).filter((e) => !e.hidden).map((e) => e.getAttribute("data-pane"))');
      await d.press("part-all");
      out.system.after_everything = await count(".record-pane:not([hidden])");

      // From a Today card: the task is the first thing on the record, and the card's button says the next step.
      await d.fresh("#/today?as=acct-tech", 'document.querySelector("a.q-next")', "Today");
      out.today = { buttons: await d.texts("a.q-next"), who: (await d.texts(".q-who")).slice(0, 3) };
      const task = await hrefOf('a.q-next[href*="/asset/agt_"][href*="task=fnd_"]');
      await d.fresh(task, 'document.getElementById("task-first")', "the record opened from a Today card");
      out.task = { href: task, heading: await one("#task-first"), first: await t.js('document.querySelector("#open-here li").getAttribute("data-finding")'),
        first_in_pane: await t.js('document.querySelector(\'.record-pane[data-pane="overview"]\').firstElementChild.id'),
        self_links: await count("#open-here a.q-next") };

      // A person's page: the offboarding record and their sign-in, with nothing to press in a sample.
      await d.fresh("#/today?as=acct-tech", 'document.querySelector(\'a.q-next[href^="#/owners/"]\')', "Today with a leaver");
      out.leaver_button = await one('a.q-next[href^="#/owners/"]');
      await d.fresh(await hrefOf('a.q-next[href^="#/owners/"]'), 'document.getElementById("offboarding-here")', "a person's page");
      out.person = { offboarding: await one("#offboarding-here"), sign_in: await one("#signs-in-as"), start_offered: await count("#start-offboarding:not([aria-disabled]), #give-go:not([aria-disabled]), #tie-go:not([aria-disabled])"), shut: await count("#offboarding-here [aria-disabled]"), reason: await one("#demo-reason") };

      // An evidence record: where it came from, and who may read the reference.
      await d.fresh(expense, 'document.querySelector(\'#main details.evidence-named a[href*="/evidence/ev_"]\')', "the record again");
      await d.fresh(await hrefOf('#main details.evidence-named a[href*="/evidence/ev_"]'), 'document.getElementById("provenance")', "an evidence record");
      out.evidence = { provenance: await one("#provenance"), reference: await one("#source-reference"), chip: await one("#provenance .basis-says") };

      // The pages for a person: a sample stands for a role, so nothing is addressed to it.
      await d.fresh("#/mine?as=acct-tech", 'document.getElementById("mine-nobody")', "My systems in a sample");
      out.mine = await one("#mine-nobody");
      await d.fresh("#/offboardings?as=acct-tech", 'document.querySelector("#main h1")', "offboarding records in a sample");
      out.offboardings = await one("#main .empty");

      return d.finish();
    },

    // A local operator keeps a system's record, then a business owner answers for themselves.
    local: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await start("operator");
      await d.fresh("#/inventory/assets?as=operator", 'document.querySelector(".mini-rail")', "the operator's inventory");
      const assistant = await linkNamed("Invoice assistant");
      const reminder = await linkNamed("Timesheet reminder");

      // What stops, an approval, a version and who does an exit-plan item, each entered by a person.
      await d.fresh(assistant, 'document.getElementById("record-purpose")', "the record with its forms");
      out.before = { line: await one("#verdict-line"), stops: await one("#stops-sentence"), approval: await one("#approval-says"), keep: await one("#keep-says") };
      await d.set("stops-does", "Matching supplier invoices to purchase orders");
      await d.set("stops-volume", "About 300 invoices a week");
      await d.set("stops-fallback", "Two clerks match them by hand");
      await d.set("stops-restore", "Enable its schedule again");
      await d.record("record-purpose", 'document.getElementById("stops-sentence").textContent.includes("Matching supplier invoices")', "what stops, recorded");
      out.stops = { sentence: await one("#stops-sentence"), chip: await one("#what-stops .basis-says"), by: await one("#what-stops .recorded-line") };

      await d.set("approval-approver", "Helen Brandt, Finance director");
      await d.set("approval-on", "2026-11-20");
      await d.set("approval-version", "r1");
      await d.set("approval-kept", "Minutes of the November finance meeting");
      await d.record("record-approval", 'document.getElementById("approval-says").textContent.includes("Helen Brandt")', "the approval, recorded");
      out.approval = { says: await one("#approval-says"), in_place: await one("#approval-in-place"), chip: await one("#approval .basis-says") };

      await d.set("version-label", "r2");
      await d.set("version-on", "2026-12-01");
      await d.set("version-what", "Now also reads credit notes");
      await d.record("record-version", 'document.querySelector("#versions tbody") && document.getElementById("versions").textContent.includes("credit notes")', "the version change, recorded");
      out.versions = await d.texts("#versions tbody tr");

      out.work_before = await d.texts("#exit-work tbody tr");
      await d.pick("work-person", "Cy");
      await d.set("work-due", "2027-01-15");
      await d.record("assign-work", 'document.querySelector("#exit-work tbody tr strong")', "an exit-plan item given to a person");
      out.work_after = (await d.texts("#exit-work tbody tr")).filter((row) => row.includes("Fri 15 Jan 2027"));

      // History: who, why and when, in order.
      out.history = (await d.texts('.record-pane[data-pane="history"] .chrono-row')).slice(-4);

      // The same six stages on its case, with the same line.
      out.case = { line_on_system: await one("#verdict-line") };
      await d.fresh(await hrefOf("#case-link"), 'document.getElementById("case-rail")', "the case with the rail");
      out.case.stages = await d.texts("#case-rail .stage-name");
      out.case.words = await d.texts("#case-rail .stage-word");
      out.case.line = await one("#case-verdict");

      // A refusal on someone's behalf asks twice. Leaving it records nothing.
      await d.fresh(reminder, 'document.getElementById("owner-decline")', "a system with an owner proposed");
      out.decline = { confirm_hidden_first: await t.js('document.querySelector("#assignment .confirm-box").hidden') };
      await d.press("owner-decline");
      out.decline.asks = await one("#assignment .confirm-box p");
      out.decline.confirm_shown = await t.js('!document.querySelector("#assignment .confirm-box").hidden');
      await t.js('(Array.from(document.querySelectorAll("#assignment .confirm-box button")).find((b) => b.textContent === "No, leave it").click(), true)');
      out.decline.after_leaving = await t.js('document.querySelector("#assignment .confirm-box").hidden');
      out.decline.state = await one("#assignment .tag.medium");

      // Who decides an item, and by when.
      await d.fresh("#/today?as=operator", 'document.querySelector(".plan-form")', "Today with a plan form");
      out.plan = { who_before: (await d.texts(".q-who"))[0] };
      const plan = await t.js('document.querySelector(".plan-form").id.slice(5)');
      await t.js('(document.querySelector(".plan-form").open = true, true)');
      await t.until(`document.getElementById("plan-who-${plan}").options.length > 1`, "the people who can decide");
      await d.pick(`plan-who-${plan}`, "Cy");
      await d.set(`plan-due-${plan}`, "2027-01-08");
      await d.record(`plan-save-${plan}`, 'Array.from(document.querySelectorAll(".q-who")).some((p) => p.textContent.includes("8 Jan 2027"))', "who decides, recorded");
      out.plan.who_after = (await d.texts(".q-who")).find((line) => line.includes("8 Jan 2027"));

      // The leaver: IT says which sign-in is this person, then opens the one offboarding record.
      await d.fresh(assistant, 'document.querySelector(\'.record-pane[data-pane="connections"] a[href*="/owners/per_"]\')', "the record with its owner");
      await d.fresh(await hrefOf('.record-pane[data-pane="connections"] a[href*="/owners/per_"]'), 'document.getElementById("start-offboarding")', "the owner's page");
      out.person = { sign_in_before: await one("#signs-in-as") };
      // Which sign-in is theirs is said under Access on the one record of a person.
      await d.set("tie-member", "owner");
      await d.record("tie-go", 'document.getElementById("access-result")', "the sign-in tied to the person");
      out.person.sign_in_after = await one("#signs-in-as");
      await d.set("off-last-day", "2027-01-15");
      await t.js('(document.getElementById("start-offboarding").click(), true)');
      await t.until('location.hash.startsWith("#/offboarding/off_") && document.getElementById("off-tasks")', "the offboarding record");
      await d.scan();
      out.offboarding = { title: await one("#main h1"), lede: await one("#main .lede"), tasks: await count("#off-tasks tbody tr"),
        picture_nodes: await count("#departure-picture-map .node"), table_rows: await count("#departure-picture-table tbody tr"),
        buttons: await d.texts("#main .toolbar button"), note: await one("#off-says") };
      await d.pick("off-person", "Cy");
      await d.set("off-due", "2027-01-10");
      await t.js('(document.getElementById("off-state").value = "done", true)');
      await d.set("off-note", "Agreed with Cy by phone");
      await d.record("off-save", 'document.querySelector("#off-tasks .tag.plain")', "a task assigned, dated and ticked");
      out.offboarding.ticked = (await d.texts("#off-tasks tbody tr"))[0];
      out.offboarding.lede_after = await one("#main .lede");
      await t.js('(document.getElementById("off-close").click(), true)');
      await t.until('Array.from(document.querySelectorAll("#off-form [role=status]")).some((s) => s.textContent.includes("Not recorded"))', "the refusal to close with tasks open");
      out.offboarding.close_refused = await t.js('Array.from(document.querySelectorAll("#off-form [role=status]")).map((s) => s.textContent).find((s) => s.includes("Not recorded"))');
      await d.fresh("#/offboardings?as=operator", 'document.querySelector("#main tbody tr")', "the list of offboarding records");
      out.offboarding.listed = await d.texts("#main tbody tr");

      // The business owner signs in: Today leads with what is asked of them, and they answer for themselves.
      await d.fresh("#/today?as=owner", 'document.getElementById("owner-today")', "the owner's Today");
      out.owner = { today: await one("#owner-today"), shortcut: await d.texts("#nav .nav-short"),
        mine_link: await t.js(`Boolean(document.querySelector('#main a[href*="/mine"]'))`) };
      await d.fresh("#/mine?as=owner", 'document.getElementById("ask-0")', "My systems with a question");
      out.owner.ask = await one("#ask-0 h3");
      out.owner.systems_before = await d.texts('[id^="mine-system-"] h3');
      await d.press("ask-decline-0");
      out.owner.decline_asks = await one("#ask-0 .confirm-box p");
      await d.set("ask-review-0", "2027-06-30");
      await d.record("ask-accept-0", 'document.getElementById("mine-no-asks")', "the owner's own acceptance");
      out.owner.systems_after = await d.texts('[id^="mine-system-"] h3');
      out.owner.verdicts = await d.texts('[id^="mine-verdict-"]');
      out.owner.decided = (await d.texts('[id^="mine-system-"] ul.unknowns li')).filter((line) => line.includes("themselves"));
      return d.finish();
    },
  };
}
