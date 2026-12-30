// Browser phases of package "casework" of the next build: the work inside a case, at 1100 by 700, with a separate
// sign-in per role. Run as "casework:<phase>" by browser-check.mjs, which hands over its tools. What a phase needs to
// know about the workspace it drives (ids, who signs in) comes from the test as JSON in DEPUTYGUARD_CASEWORK.
import { writeFileSync } from "node:fs";
import { join } from "node:path";

const given = JSON.parse(process.env.DEPUTYGUARD_CASEWORK || "{}");

export function phases(t) {
  const q = JSON.stringify;
  const has = (selector) => t.js(`Boolean(document.querySelector(${q(selector)}))`);
  const count = (selector) => t.js(`document.querySelectorAll(${q(selector)}).length`);
  const one = (selector) => t.js(t.textOf(selector));
  const START = 'document.querySelector("#main h1")';
  const NEXT = 'document.querySelector("#next-step h2")';
  // Every step of the panel at the top of a case, as the reader sees it.
  const steps = () => t.js(`Array.from(document.querySelectorAll("#next-step .ns-step")).map((e) => {
    const say = (s) => (e.querySelector(s) || { textContent: "" }).textContent.trim().replace(/\\s+/g, " ");
    return { key: e.dataset.step, mine: e.dataset.mine === "true", ask: say(".ns-ask"), who: say(".ns-who"), shut: say(".ns-shut"), control: Boolean(e.querySelector(".ns-act button, .ns-act a")), records: Boolean(e.querySelector(".ns-act button:not([aria-disabled=true]):not([data-reads])")) }; })`);
  const change = (id, value) => t.js(`(() => { const e = document.getElementById(${q(id)}); e.value = ${q(value)}; e.dispatchEvent(new Event("change")); return true; })()`);
  const pickPerson = (id, name) => t.js(`(() => { const e = document.getElementById(${q(id)}); e.value = Array.from(e.options).find((o) => o.textContent.startsWith(${q(name)})).value;
    e.dispatchEvent(new Event("change")); return true; })()`);
  const tick = (keys) => t.js(`(() => { const want = ${q(keys)}; let n = 0;
    for (const b of document.querySelectorAll("[data-pick]")) if (!b.disabled && (!want || want.includes(b.dataset.pick))) { b.checked = true; n += 1; } return n; })()`);

  const open = async (setup) => {
    const out = { dead_controls: [], sideways: [], repeated_ids: [] };
    const d = t.driver(out);
    await t.send("Emulation.setDeviceMetricsOverride", { width: 1100, height: 700, deviceScaleFactor: 1, mobile: false });
    await t.send("Page.navigate", { url: `${t.base}/#/today?as=${setup}` });
    await t.until(START, `the first screen as ${setup}`);
    // Each screen is also read for sideways scrolling and for two controls with one id.
    const look = async (what) => {
      if (await t.js("document.documentElement.scrollWidth > innerWidth + 1")) out.sideways.push(what);
      out.repeated_ids.push(...await t.js(`(() => { const seen = new Set(); return Array.from(document.querySelectorAll("[id]")).map((e) => e.id).filter((id) => seen.has(id) || !seen.add(id)).map((id) => ${q(`${what}: `)} + id); })()`));
    };
    const fresh = async (hash, ready, what) => { await d.fresh(hash, ready, what); await look(what); };
    const record = async (id, ready, what) => { await d.record(id, ready, what); await look(what); };
    // A press on the first button of a workbench row, found by what it asks, and what it lands on.
    const follow = async (who, words) => {
      await d.fresh(`#/today?as=${who}`, 'document.getElementById("queue")', `the workbench as ${who}`);
      const href = await t.js(`(() => { const row = Array.from(document.querySelectorAll('#queue > li.q-card[data-tab="needs"]')).find((e) => e.textContent.includes(${q(words)})); return row ? row.querySelector("a.q-next").getAttribute("href") : null; })()`);
      if (!href) throw new Error(`no row with "${words}" for ${who}: ${await one("#queue")}`);
      const control = new URLSearchParams(href.split("?")[1] || "").get("at");
      await fresh(href, control ? `document.getElementById(${q(control)})` : START, `what "${words}" opens for ${who}`);
      return { href, control };
    };
    return { out, d, fresh, record, follow };
  };

  return {
    // W3: the compliance officer decides, counsel answers and makes the second check, and nobody checks their own.
    w3: async () => {
      const { out, d, fresh, record, follow } = await open("compliance");
      const chips = () => d.texts("#main .segs [data-view]");
      const view = (key) => t.js(`(document.querySelector(${q(`[data-view="${key}"]`)}).click(), true)`);
      const line = async () => { await d.fresh("#/today?as=compliance", 'document.getElementById("module-assessment")', "the Assessment panel"); return one("#module-assessment"); };
      out.panel_before = await line();
      await t.js(`(window.__before = document.querySelector("#main > *"), document.querySelector('#module-assessment a[href*="show=not_assessed"]').click(), true)`);
      await t.until('document.querySelector("#main > *") !== window.__before && document.getElementById("assess-form")', "the not-assessed view from the panel");
      out.landed = await t.js('(() => { const r = document.getElementById("assess-form").getBoundingClientRect(); return r.top >= 0 && r.top < 300; })()');
      out.chips_before = await chips();
      // Nothing ticked: nothing is recorded.
      await d.press("assess-save");
      await t.until('document.getElementById("assess-form").textContent.includes("Tick at least one row")', "the refusal of an empty decision");
      out.applies = { ticked: await tick(["UW-07", "UW-12"]) };
      await change("assess-decision", "applies");
      await d.pick("assess-activity", "Underwriting");
      await d.set("assess-basis", "Read against the systems list and its purpose");
      await d.set("assess-due", "2027-01-29");
      await record("assess-save", 'document.querySelector(".cw-said")', "two decisions that it applies");
      out.applies.said = await one(".cw-said");
      out.routed = { ticked: await tick(["UW-11"]) };
      await change("assess-decision", "unknown");
      await d.set("assess-basis", "Is triage underwriting? Counsel to say");
      await record("assess-save", 'document.querySelector(".cw-said")', "a question sent to counsel");
      await d.press("assess-all");
      await change("assess-decision", "does_not_apply");
      await d.set("assess-basis", "Not used in underwriting or pricing");
      await record("assess-save", 'document.querySelector(".cw-said")', "the rest, which it does not reach");
      out.chips_decided = await chips();
      out.panel_after = await line();
      await fresh("#/obligations?as=compliance&show=decided&at=second-check-form", 'document.getElementById("second-check-form")', "the second check, as the person who decided");
      out.own = { boxes: await count("[data-pick]"), offered: await tick(null) };

      out.counsel = { question: await follow("counsel", "Answer whether a rule set") };
      await tick(["UW-11"]);
      await change("assess-decision", "does_not_apply");
      await d.set("assess-basis", "Triage orders the queue and prices nothing");
      await record("assess-save", 'document.querySelector(".cw-said")', "counsel's answer");
      out.counsel.check = await follow("counsel", "16 rule-set decisions");
      out.counsel.ticked = await tick(null);
      await record("check-save", 'document.querySelector(".cw-said")', "counsel's second check");
      out.compliance = { check: await follow("compliance", "1 rule-set decision") };
      out.compliance.ticked = await tick(null);
      await record("check-save", 'document.querySelector(".cw-said")', "the second check of counsel's own answer");
      out.chips_end = await chips();
      return d.finish();
    },

    // W6: assign, answer, exception case, refuse and accept, retest. Five sign-ins.
    w6: async () => {
      const { out, d, fresh, record, follow } = await open("compliance");
      out.assign = await follow("compliance", "evidence requests");
      out.assign.rows = await count('#assign-owed tbody input[type="checkbox"]');
      out.assign.heading = await one("#assign-owed h2");
      await pickPerson("owe-all-who", "Imani Castellanos");
      await change("owe-all-due", "2027-01-15");
      await record("owe-save", '!document.getElementById("assign-owed") && document.getElementById("asked-for")', "who owes each");
      out.assign.said = await one(".cw-said");

      out.owner = await follow("owner", "Renewal Pricing Assistant");
      out.owner.cards = await count("#asked-by-name [data-asked]");
      const cards = await t.js('Array.from(document.querySelectorAll("#asked-by-name [data-asked]")).filter((e) => e.textContent.includes("Renewal Pricing Assistant")).map((e) => ({ id: e.id, form: e.querySelector(".cw-form").id }))');
      const [first, second] = cards;
      out.owner.title = await one(`#${second.id} h3`);
      await d.set(`${first.form}-note`, "Model file MF-07, section 3");
      await d.set(`${first.form}-dated`, "2026-11-30");
      await record(`${first.form}-save`, `!document.getElementById(${q(first.id)})`, "a reference attached");
      await change(`${second.form}-response`, "cannot_supply");
      await d.set(`${second.form}-note`, "The vendor ran no such test");
      await record(`${second.form}-save`, `document.getElementById(${q(second.id)}).textContent.includes("The vendor ran no such test")`, "that it cannot be supplied");
      out.owner.cards_after = await count("#asked-by-name [data-asked]");

      out.chase = await follow("compliance", "cannot be supplied");
      const n = await t.js(`Number(document.getElementById(${q(out.chase.control)}).querySelector('[id^="gap-owner-"]').id.split("-").pop())`);
      await pickPerson(`gap-owner-${n}`, "Dana Okafor");
      await d.set(`gap-due-${n}`, "2027-02-12");
      await d.set(`gap-meanwhile-${n}`, "A second underwriter reads every declined quote");
      await record(`gap-save-${n}`, `location.hash.includes("/exception/exc_") && ${NEXT}`, "the exception case");
      out.case = { hash: await t.js("location.hash.split('?')[0]"), for_who_opened: await steps(), offers_a_decision: await has("#exception-accept") };

      out.risk = await follow("risk", "EXC-0001");
      out.risk.steps = await steps();
      out.risk.in_panel = await has("#next-step #accept-risk");
      await d.set("refuse-note", "Not without a test");
      await record("exception-refuse", 'document.getElementById("case-refused")', "the refusal");
      out.risk.refused = await one("#case-refused");
      out.back = await follow("compliance", "EXC-0001");
      out.back.steps = await steps();
      out.back.forms = await has("#case-answer") && await has("#remind-owner");
      await fresh(`${out.case.hash}?as=risk`, 'document.getElementById("exception-accept")', "the case again, as the risk owner");
      await d.set("accept-until", "2027-03-31");
      await d.set("accept-note", "The vendor has committed to a test by March");
      await d.set("accept-retest", "2027-03-01");
      await record("exception-accept", '(document.getElementById("exception-state") || {}).textContent.startsWith("Risk accepted")', "the accepted risk");
      out.risk.state = await one("#exception-state");
      out.risk.may_retest = await has("#retest-record");
      await fresh(`${out.case.hash}?as=compliance`, NEXT, "the accepted case, as who opened it");
      out.opener_may_retest = await has("#retest-record");

      out.audit = await follow("auditor", "EXC-0001");
      await d.set("retest-note", "Read ten declined quotes: a second reader signed each");
      await record("retest-record", 'document.querySelector("ul#retests")', "the retest");
      out.audit.retest = await one("#retests");
      out.audit.history = await count("#case-history li");
      return d.finish();
    },

    // W5: the sender is named, counsel confirms, the sender records that it went, and the clock is met.
    w5: async () => {
      const { out, d, fresh, record, follow } = await open("compliance");
      const at = `#/incident/${given.incident}`;
      out.name = await follow("compliance", "INC-0001");
      out.name.steps = await steps();
      await pickPerson("plan-sender", "Rafael Mbeki");
      out.name.targets = await count('[id^="plan-target-"]');
      await d.set("plan-target-0", "2026-12-28T17:00");
      await record("plan-save", 'document.querySelector("#next-step") && !document.querySelector("#next-step > ol #notice-plan")', "the named sender and the target");
      out.name.after = await steps();
      out.counsel = await follow("counsel", "calculation");
      await record("calculation-confirm", 'document.querySelector("#next-step") && !document.getElementById("calculation-confirm")', "the confirmed calculation");
      out.counsel.after = await steps();
      out.sender = await follow("owner", "notice");
      out.sender.card = await one(`#${out.sender.control}`);
      const form = await t.js(`document.getElementById(${q(out.sender.control)}).querySelector(".cw-form").id`);
      out.sender.notices = await count('#asked-by-name [data-asked="notice"]');
      await d.set(`${form}-at`, "2026-12-28T08:45");
      await d.set(`${form}-ref`, "Portal receipt 44-1182");
      await record(`${form}-save`, `!document.getElementById(${q(out.sender.control)})`, "that the notice went");
      out.sender.left = await count('#asked-by-name [data-asked="notice"]');
      await fresh(`${at}?as=compliance`, NEXT, "the incident after the notice");
      out.clocks = await d.texts("#main .tag");
      out.page_says = (await d.shown()).includes("Portal receipt 44-1182");
      await fresh(`${at}?as=owner`, START, "the incident as the sender");
      out.sender.sees_the_incident = (await d.shown()).includes("Vendor file left open");
      return d.finish();
    },

    // QUE-5: a row is commented on, put off and put back. A legal deadline says why it cannot be.
    items: async () => {
      const { out, d } = await open("compliance");
      const row = (words) => `Array.from(document.querySelectorAll("#queue > li.q-card")).find((e) => e.textContent.includes(${q(words)}))`;
      const unfold = async (words) => {
        await t.js(`(${row(words)}.querySelector(".wb-item > summary").click(), true)`);
        await t.until(`${row(words)}.querySelector('.wb-item [id^="item-comment-"]')`, `the controls of the row about ${words}`);
        return t.js(`${row(words)}.querySelector('.wb-item [id^="item-comment-"]').id.split("-").pop()`);
      };
      const bench = () => d.fresh("#/today?as=compliance", 'document.getElementById("queue")', "the workbench");
      const badge = async () => ({ tab: await one("#queue-mine"), rows: await count('#queue > li.q-card[data-tab="needs"]'), nav: await t.js('(document.querySelector("nav .badge, .nav-count, nav [data-count]") || { textContent: null }).textContent') });
      await bench();
      out.before = await badge();
      let n = await unfold(given.words);
      await d.set(`item-comment-${n}`, "Asked the desk for a list of names");
      await d.record(`item-say-${n}`, row(given.words), "a comment on the row");
      n = await unfold(given.words);
      out.history = await t.js(`${row(given.words)}.querySelector(".wb-item-history").textContent`);
      await d.set(`item-until-${n}`, "2027-01-04");
      await d.set(`item-because-${n}`, "The desk is back on Monday");
      await d.record(`item-snooze-${n}`, `${row(given.words)} && ${row(given.words)}.dataset.tab !== "needs"`, "the row put off");
      out.after = await badge();
      out.says = await t.js(`${row(given.words)}.querySelector(".wb-item-says").textContent`);
      await t.js(`(document.getElementById(${row(given.words)}.dataset.tab === "others" ? "queue-others" : "queue-watching").click(), true)`);
      n = await unfold(given.words);
      await d.record(`item-wake-${n}`, `${row(given.words)}.dataset.tab === "needs"`, "the row put back");
      out.woken = await badge();
      n = await unfold("INC-0001");
      out.legal = { offered: await has(`#item-snooze-${n}`), says: await t.js(`${row("INC-0001")}.querySelector(".wb-item").textContent`) };
      return d.finish();
    },

    // W7: each system of a leaver gets one outcome, the new owner accepts, and a newer staff list confirms it.
    w7: async () => {
      const { out, d, fresh, record, follow } = await open("operator");
      const at = `#/offboarding/${given.offboarding}`;
      await fresh(`${at}?as=operator&at=off-outcomes`, 'document.getElementById("off-outcomes")', "the offboarding record");
      out.begin = await steps();
      out.systems = await count("#off-systems tbody tr");
      out.kinds = await d.texts("#outcome-what option");
      await change("outcome-what", "transfer");
      await pickPerson("outcome-owner", "Cy Okoro");
      await record("outcome-save", 'document.getElementById("off-systems").textContent.includes("Cy Okoro")', "a proposed owner");
      out.proposed = await steps();
      out.accept = await follow("owner", given.first);
      const n = out.accept.control.split("-").pop();
      await d.set(`ask-review-${n}`, "2027-06-30");
      await record(`ask-accept-${n}`, `!document.getElementById(${q(out.accept.control)})`, "the acceptance");
      await fresh(`${at}?as=operator`, NEXT, "the record after the acceptance");
      out.accepted = { steps: await steps(), table: await one("#off-systems") };
      if (given.second) {
        await change("outcome-what", "turn_off");
        await record("outcome-save", `document.querySelector('[data-step="turn_off"] a')`, "a system to turn off");
        out.turn_off = await t.js(`document.querySelector('[data-step="turn_off"] a').getAttribute("href")`);
      }
      return d.finish();
    },

    // W7, some hours later: the change is confirmed by a staff list collected after it, brought in the way any list is.
    w7later: async () => {
      const { out, d, fresh } = await open("operator");
      const at = `#/offboarding/${given.offboarding}`;
      writeFileSync(join(t.work, "newer.csv"), given.roster, "utf8");
      await t.importFile("newer", 'document.querySelector("#import-result a.next")');
      await fresh(`${at}?as=operator`, NEXT, "the record after the newer staff list");
      out.confirmed = { steps: await steps(), table: await one("#off-systems") };
      return d.finish();
    },

    // W8: a retirement or a disposal, one page at a time. The test says who reads it and what they press.
    w8: async () => {
      const { out, d, fresh, record } = await open(given.pages[0].who);
      out.pages = [];
      for (const page of given.pages) {
        await fresh(`#${page.path}?as=${page.who}`, NEXT, `${page.path} as ${page.who}`);
        const seen = { who: page.who, opens_with_it: await t.js('(() => { const r = document.getElementById("next-step").getBoundingClientRect(); return r.top + scrollY < 400; })()'), steps: await steps(), done: await one("#next-step .ns-done"),
          in_panel: page.control ? await has(`#next-step #${page.control}`) : null, tasks: await count('#main button[id^="task-"]') };
        if (page.press) {
          for (const [id, value] of Object.entries(page.fill || {})) await d.set(id, value);
          await record(page.press, `${NEXT} && !document.getElementById(${q(page.press)})`, `${page.press} as ${page.who}`);
          seen.after = await steps();
          seen.done_after = await one("#next-step .ns-done");
        }
        out.pages.push(seen);
      }
      return d.finish();
    },

    // A sample offers no control that would be refused: each is absent or shut, with the reason beside it.
    sample: async () => {
      const { out, d, fresh } = await open("ins-cco");
      const shut = async (id) => t.js(`(() => { const e = document.getElementById(${q(id)}); return { set: Boolean(e.querySelector("fieldset[disabled]")), live: Array.from(e.querySelectorAll("input, select, button")).filter((x) => !x.matches(':disabled, [aria-disabled="true"]') && !x.classList.contains("seg")).length, off: e.querySelectorAll('[aria-disabled="true"]').length, says: (document.getElementById("demo-reason") || { textContent: "" }).textContent }; })()`);
      await fresh("#/obligations?as=ins-cco&show=not_assessed&at=assess-form", 'document.getElementById("assess-form")', "the not-assessed view of the sample");
      out.assess = await shut("assess-form");
      await fresh("#/assurance/evidence?as=ins-cco&at=assign-owed", 'document.getElementById("assign-owed")', "who owes each, in the sample");
      out.assign = { ...await shut("assign-owed"), heading: await one("#assign-owed h2") };
      out.cases = [];
      for (const [who, path] of given.cases) {
        await fresh(`#${path}?as=${who}`, NEXT, `${path} as ${who}`);
        out.cases.push({ path, who, steps: await steps(), done: await one("#next-step .ns-done") });
      }
      return d.finish();
    },

    // QUE-4: every row and every quick action of every role, followed to the control it names.
    walk: async () => {
      const { out, d } = await open(given.who[0]);
      out.walked = 0;
      out.lost = [];
      out.buttons = {};
      for (const who of given.who) {
        const page = await t.js(`fetch("/v1/me/workbench", { headers: { Authorization: ${q(`Bearer local-fixture-${who}`)}${/^ins-|-tech$/.test(who) ? ', "X-DeputyGuard-Show": "actions"' : ""} } }).then((r) => r.json())`);
        const links = [...page.rows.map((r) => ({ from: r.ask, label: r.action.label, href: r.action.href, query: r.action.query || {} })),
          ...page.quick_actions.filter((a) => a.allowed).map((a) => ({ from: "Quick action", label: a.label, href: a.href, query: a.query || {} })),
          ...page.modules.flatMap((m) => m.lines.filter((l) => l.href).map((l) => ({ from: m.key, label: l.text, href: l.href, query: l.query || {} })))];
        const seen = new Set();
        for (const l of links) {
          const key = `${l.href}|${JSON.stringify(l.query)}`;
          if (seen.has(key)) continue;
          seen.add(key);
          const search = new URLSearchParams({ as: who, ...l.query });
          if (await t.js(`location.hash === ${q(`#${l.href}?${search}`)}`)) continue;
          await t.js(`(window.__before = document.querySelector("#main > *"), location.hash = ${q(`#${l.href}?${search}`)}, true)`);
          await t.until(`document.querySelector("#main > *") !== window.__before && ${START}`, `${l.label} as ${who}`);
          out.walked += 1;
          // The landing runs after the page is drawn.
          if (l.query.at) await t.until(`document.getElementById(${q(l.query.at)})`, "", 12).catch(() => null);
          const got = await t.js(`(() => { const at = ${q(l.query.at || null)}; const el = at && document.getElementById(at); const title = document.querySelector("#main h1").textContent.trim();
            const r = el && el.getBoundingClientRect(); return { title, found: !at || Boolean(el), shown: !at || Boolean(el && r.height > 0), in_view: !at || Boolean(el && r.top < innerHeight && r.bottom > 0) }; })()`);
          if (got.title === "Not available" || !got.found || !got.shown || !got.in_view) out.lost.push({ who, ...l, ...got });
        }
      }
      await d.scan();
      return d.finish();
    },
  };
}
