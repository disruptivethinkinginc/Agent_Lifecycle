// Browser phases of package "nav" (next build): the fixed sidebar, the header that names workspace, person and
// role, the section pages and their tabs, the older addresses, and the role a member's screens are drawn for.
// Run as "nav:<phase>" by browser-check.mjs. Acceptance is at a 1100 by 700 window.

import { writeFileSync } from "node:fs";
import { join } from "node:path";

const SIX = ["Workbench", "Inventory", "Cases", "Obligations", "Assurance", "Reports"];

export function phases(t) {
  const { js, until, textOf } = t;
  const size = () => t.send("Emulation.setDeviceMetricsOverride", { width: 1100, height: 700, deviceScaleFactor: 1, mobile: false });
  const begin = async (who) => {
    await size();
    await t.send("Page.navigate", { url: `${t.base}/#/workbench?as=${who}` });
    await until('document.getElementById("today-headline") || document.getElementById("create-workspace") || document.getElementById("not-added")', "the first screen");
  };
  // A picture of the screen, kept only when the caller names a folder for it. Never part of a test's verdict.
  const shot = async (name) => {
    if (!process.env.NAV_SHOTS) return;
    const { data } = await t.send("Page.captureScreenshot", { format: "png" });
    writeFileSync(join(process.env.NAV_SHOTS, `${name}.png`), Buffer.from(data, "base64"));
  };
  const path = () => js('location.hash.slice(1).split("?")[0]');
  const nav = () => js(`Array.from(document.querySelectorAll("#nav a, #nav-foot a")).map((a) => { const r = a.getBoundingClientRect();
    return { label: a.querySelector("span").textContent.trim(), href: a.getAttribute("href").slice(1).split("?")[0], top: Math.round(r.top), left: Math.round(r.left), current: a.getAttribute("aria-current") === "page" }; })`);
  const page = () => js(`(() => { const text = (el) => (el ? el.textContent.trim().replace(/\\s+/g, " ") : null); const q = (s) => document.querySelector(s);
    const tab = q('#section-tabs [aria-current="page"]');
    const trail = () => Array.from(q("#crumbs").children).filter((el) => !el.hidden && !el.classList.contains("crumb-sep")).map(text).join(" › ");
    return { path: location.hash.slice(1).split("?")[0], h1: text(q("#main h1")), h1s: document.querySelectorAll("#main h1").length, h2: text(q("#tab-title")),
      tab: text(tab), tabs: Array.from(document.querySelectorAll("#section-tabs a")).map(text), crumbs: trail(), title: document.title,
      area: text(q('#nav [aria-current="page"] span, #nav-foot [aria-current="page"] span')) }; })()`);
  // The header at the top of the window: one row, opaque, and naming the workspace, the person and the role.
  const header = () => js(`(() => { const bar = document.getElementById("context"); const r = bar.getBoundingClientRect();
    const seen = (id) => { const el = document.getElementById(id); const b = el.getBoundingClientRect();
      return { text: el.textContent.trim(), visible: b.width > 0 && b.height > 0 && b.top >= 0 && b.bottom <= innerHeight && b.left >= 0 && b.right <= innerWidth }; };
    const rows = new Set(Array.from(bar.children).filter((c) => c.getBoundingClientRect().height > 0 && getComputedStyle(c).position !== "fixed" && getComputedStyle(c).position !== "absolute")
      .map((c) => { const b = c.getBoundingClientRect(); return Math.round((b.top + b.bottom) / 2 / 6); }));
    const crumbs = document.getElementById("crumbs"); const c = crumbs.getBoundingClientRect();
    return { height: Math.round(r.height), top: Math.round(r.top), rows: rows.size, background: getComputedStyle(bar).backgroundColor, position: getComputedStyle(bar).position,
      workspace: seen("workspace-name"), person: seen("who-name"), role: seen("who-role"),
      fits: bar.scrollWidth <= bar.clientWidth + 1, sideways: document.documentElement.scrollWidth > innerWidth + 1,
      crumbs: { height: Math.round(c.height), fits: crumbs.scrollWidth <= crumbs.clientWidth + 1, text: crumbs.textContent.trim().replace(/\\s+/g, " "),
        full: (crumbs.querySelector(".crumb-here") || { getAttribute: () => null }).getAttribute("title") } }; })()`);
  const ready = 'document.querySelector("#main h1")';
  // Go to an address and wait for its screen. An address already open is not asked for again.
  const mover = (d) => async (hash, isReady, what) => {
    if (await js(`location.hash === ${JSON.stringify(hash)}`)) { await until(isReady, what); return; }
    await d.fresh(hash, isReady, what);
  };

  return {
    // NAV-1 to NAV-6, NAV-9, UI-1, UI-2, UI-5, PPL-2, QUE-3: the samples, read as their own people.
    structure: async () => {
      const out = { dead_controls: [], six: SIX };
      const d = t.driver(out);
      const go = mover(d);
      await begin("ins-cco");
      await shot("workbench-cco");

      // The sidebar: the same items in the same places on every page, for every role.
      out.sidebar = {};
      const PAGES = ["/inventory", "/cases", "/obligations/deadlines", "/assurance", "/reports", "/settings", "/settings/glossary", "/workbench"];
      for (const who of ["ins-cco", "ins-it", "ins-sec", "ins-counsel", "ins-audit", "acct-tech", "lab-tech"]) {
        const seen = [];
        for (const at of PAGES) {
          await go(`#${at}?as=${who}`, ready, `${at} as ${who}`);
          // What the sidebar holds the moment the page is asked for, and once it has settled.
          seen.push({ at, items: await nav(), where: await page() });
        }
        out.sidebar[who] = seen;
      }
      out.sidebar_text = await js('document.getElementById("side").textContent.replace(/\\s+/g, " ").trim()');

      // While a page loads the sidebar already holds what it will hold.
      await js('(window.__navs = [], window.__watch = new MutationObserver(() => window.__navs.push(Array.from(document.querySelectorAll("#nav a span:first-of-type")).map((s) => s.textContent).join("|"))), window.__watch.observe(document.getElementById("nav"), { childList: true, subtree: true }), true)');
      await go("#/obligations/deadlines?as=ins-cco", 'document.getElementById("tab-title")', "deadlines, watched");
      await go("#/cases?as=ins-cco", 'document.getElementById("cases-index")', "cases, watched");
      out.while_loading = await js("(window.__watch.disconnect(), Array.from(new Set(window.__navs)))");

      // Every section and every tab of it: one name in the sidebar, the page title, the breadcrumb and the tab.
      out.sections = {};
      for (const [label, root] of [["Cases", "/cases"], ["Obligations", "/obligations"], ["Assurance", "/assurance"], ["Reports", "/reports"], ["Settings", "/settings"]]) {
        await go(`#${root}?as=ins-cco`, ready, `${label} as the compliance officer`);
        const first = await page();
        const tabs = await js('Array.from(document.querySelectorAll("#section-tabs a")).map((a) => a.getAttribute("href"))');
        const pages = [];
        for (const href of tabs) {
          await go(href, 'document.querySelector("#main h1") && document.getElementById("tab-title")', `a tab of ${label}`);
          pages.push(await page());
        }
        out.sections[label] = { first, pages };
      }
      await go("#/reports?as=ins-cco", 'document.getElementById("tab-title")', "Reports");
      await shot("reports-cco");
      out.reports = { tabs: (await page()).tabs, links: await js(`Array.from(document.querySelectorAll('#main a[href^="#/"]')).map((a) => a.getAttribute("href").slice(1).split("?")[0])`),
        text: await d.shown() };
      await go("#/reports?as=ins-it", 'document.getElementById("tab-title")', "Reports as IT");
      out.reports.it_tabs = (await page()).tabs;

      // The older addresses: each lands on its new home, and the address bar says so.
      out.moved = {};
      for (const old of ["/today", "/requests", "/requests/service", "/requests/retirement", "/requests/disposal", "/requests/access", "/matters", "/offboardings",
        "/deadlines", "/rules", "/reports/reviews", "/reports/downloads", "/providers", "/audit-rooms", "/releases", "/brief", "/previews", "/trend",
        "/sources", "/sources/connections", "/sources/plan", "/sources/rules", "/people", "/log", "/notifications", "/words"]) {
        await go(`#${old}?as=ins-cco`, ready, `the older address ${old}`);
        out.moved[old] = { ...(await page()), unavailable: (await js(textOf("#main h1"))) === "Not available" };
      }
      await go("#/matters?as=ins-counsel", 'document.getElementById("tab-title")', "matters as counsel");
      out.moved["/matters as counsel"] = await page();
      out.kept = { people_members: null };
      await go("#/people?as=ins-cco", 'document.getElementById("members")', "the members page under Settings");
      out.kept.people_members = await js('document.querySelectorAll("#members tbody tr").length');
      out.access = await page();
      await shot("settings-access");
      await go("#/words?as=ins-cco", 'document.getElementById("words-list")', "the glossary under Settings");
      out.glossary = await page();

      // A record's home: an incident under Cases, a deadline under Obligations, an examination under Assurance.
      out.homes = {};
      await go("#/cases/incidents?as=ins-cco", 'document.querySelector("#cases-index tbody a")', "the incidents of the index");
      await go(await js('document.querySelector("#cases-index tbody a").getAttribute("href")'), 'document.querySelector("#main h1")', "an incident");
      await until('location.hash.startsWith("#/incident/")', "the incident's address");
      out.homes.incident = await page();
      const incident = await js("location.hash");
      out.header_on_incident = await header();
      await shot("incident");
      await go("#/assurance?as=ins-cco", 'document.querySelector(\'#main a[href^="#/exam/"]\')', "the examinations");
      await go(await js(`document.querySelector('#main a[href^="#/exam/"]').getAttribute("href")`), 'document.querySelector("#main h1")', "an examination");
      out.homes.exam = await page();
      await go("#/cases/exceptions?as=ins-cco", 'document.querySelector("#cases-index tbody a")', "the exception cases of the index");
      await go(await js('document.querySelector("#cases-index tbody a").getAttribute("href")'), 'document.querySelector("#main h1")', "an exception case");
      out.homes.exception = await page();
      await go("#/inventory/assets?as=ins-cco", `document.querySelector('#main a[href^="#/asset/"]')`, "the systems");
      const record = await js(`(Array.from(document.querySelectorAll('#main a[href^="#/asset/"]')).sort((a, b) => b.textContent.length - a.textContent.length)[0]).getAttribute("href")`);
      await go(record, 'document.querySelector("#main h1")', "a system's record");
      out.homes.asset = await page();
      out.header_on_record = await header();
      await shot("record");

      // The header: who and where, on one row, at the top of a 1100 by 700 window, also after scrolling.
      out.header = {};
      for (const [who, at] of [["ins-cco", "/workbench"], ["ins-cco", "/obligations/deadlines"], ["ins-it", "/inventory"], ["acct-tech", "/settings"]]) {
        await go(`#${at}?as=${who}`, ready, `${at} as ${who}`);
        out.header[`${who} ${at}`] = await header();
      }
      await go("#/workbench?as=ins-cco", ready, "the workbench");
      out.window = { width: await js("innerWidth"), height: await js("innerHeight") };
      await js("(scrollTo(0, 900), true)");
      await t.sleep(150);
      out.header_scrolled = { ...(await header()), y: await js("Math.round(scrollY)") };
      // What lies under the middle of the header is the header: no page text shows through it.
      out.under_header = await js('(() => { const bar = document.getElementById("context"); const r = bar.getBoundingClientRect(); const el = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return Boolean(el && bar.contains(el)); })()');
      await js("(scrollTo(0, 0), true)");

      // A long breadcrumb is cut in the middle, on one row.
      await js("(scrollTo(0, 0), true)");
      await go(incident, 'document.querySelector("#main h1")', "the incident again");
      await t.send("Emulation.setDeviceMetricsOverride", { width: 420, height: 700, deviceScaleFactor: 1, mobile: false });
      await t.sleep(200);
      out.crumbs_cut = await js('(() => { const c = document.getElementById("crumbs"); const r = c.getBoundingClientRect(); const here = c.querySelector(".crumb-here"); return { height: Math.round(r.height), fits: c.scrollWidth <= c.clientWidth + 1, text: c.textContent.trim(), here: here.textContent, full: here.getAttribute("title"), h1: document.querySelector("#main h1").textContent.trim(), sideways: document.documentElement.scrollWidth > innerWidth + 1 }; })()');
      await shot("crumbs-cut");
      await size();

      // A phone's width: nothing runs off the side, and the bar at the foot holds the same six.
      await t.send("Emulation.setDeviceMetricsOverride", { width: 360, height: 700, deviceScaleFactor: 1, mobile: false });
      await go("#/workbench?as=ins-cco", ready, "the workbench, narrow");
      await t.sleep(200);
      out.narrow = { sideways: await js("document.documentElement.scrollWidth > innerWidth + 1"), foot: await d.texts("#tabbar a"),
        foot_fits: await js('Array.from(document.querySelectorAll("#tabbar a")).every((a) => a.scrollWidth <= a.clientWidth + 1)'),
        workspace: await js(textOf("#workspace-name")), role: await js(textOf("#who-role")) };
      await shot("narrow");
      await size();

      // Popovers close when the page is scrolled or something else is pressed.
      await go("#/workbench?as=ins-cco", ready, "the workbench");
      const open = () => js('({ notice: document.getElementById("notice").open, as: !document.getElementById("viewing-as").hidden, switcher: !document.getElementById("switcher").hidden })');
      out.popovers = {};
      await js('(document.querySelector("#notice summary").click(), true)');
      out.popovers.notice_opened = (await open()).notice;
      await shot("notice-open");
      await js("(scrollTo(0, 300), true)");
      await until('!document.getElementById("notice").open', "the simulation note to close on scroll");
      out.popovers.notice_after_scroll = (await open()).notice;
      const top = async () => { await js("(scrollTo(0, 0), true)"); await until("scrollY === 0", "the top of the page"); await t.sleep(200); };
      await top();
      await js('(document.querySelector("#notice summary").click(), true)');
      await t.sleep(100);
      out.popovers.notice_reopened = (await open()).notice;
      await js('(document.querySelector("#main h1").click(), true)');
      out.popovers.notice_after_outside_click = (await open()).notice;
      await js('(document.getElementById("principal").click(), true)');
      out.popovers.as_opened = (await open()).as;
      out.popovers.as_inside_window = await js('(() => { const r = document.getElementById("viewing-as").getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth + 1 && r.top >= 0; })()');
      await shot("viewing-as");
      await js("(scrollTo(0, 300), true)");
      await until('document.getElementById("viewing-as").hidden', "the viewing-as panel to close on scroll");
      out.popovers.as_after_scroll = (await open()).as;
      await top();
      await js('(document.getElementById("space-toggle").click(), true)');
      out.popovers.switcher_opened = (await open()).switcher;
      await shot("switcher");
      // Switching workspace keeps the role or says which role the other workspace is read in.
      out.switcher = await js(`Array.from(document.querySelectorAll("#switcher .pop-list li")).map((li) => ({ text: li.textContent.trim().replace(/\\s+/g, " "), href: li.querySelector("a").getAttribute("href"), open: li.querySelector("a").getAttribute("aria-current") === "true" }))`);
      out.plan_line = await js(textOf("#workspace-plan"));
      await js('(document.querySelector("#main h1").click(), true)');
      out.popovers.switcher_after_outside_click = (await open()).switcher;

      // Role landings: the sidebar item opens the part of the section this role works in.
      out.landing = {};
      for (const who of ["ins-sec", "ins-cco", "ins-counsel", "ins-it", "ins-audit"]) {
        await go(`#/workbench?as=${who}`, ready, `the workbench as ${who}`);
        out.landing[who] = Object.fromEntries((await nav()).map((item) => [item.label, item.href]));
      }
      await go("#/workbench?as=ins-cco", ready, "the workbench");
      out.badge = await js('(() => { const b = document.querySelector("#nav .nav-count"); return b ? { text: b.textContent.trim(), on: b.closest("a").querySelector("span").textContent.trim() } : null; })()');

      // The index of cases: one list, a filter by type and a way to start one.
      await go("#/cases?as=ins-cco", 'document.getElementById("cases-index")', "the index of cases");
      await shot("cases-cco");
      const index = () => js(`({ types: Array.from(new Set(Array.from(document.querySelectorAll("#cases-index tbody tr")).map((r) => r.cells[0].textContent.trim()))),
        rows: document.querySelectorAll("#cases-index tbody tr").length, says: (document.getElementById("cases-count") || { textContent: "" }).textContent.trim(),
        options: Array.from(document.querySelectorAll("#case-type option")).map((o) => o.textContent.trim()), chosen: document.getElementById("case-type").selectedOptions[0].textContent.trim(),
        new_case: Boolean(document.querySelector("button#new-case")) })`);
      out.cases = { all: await index() };
      await js('(() => { const s = document.getElementById("case-type"); s.value = "incidents"; s.dispatchEvent(new Event("change")); return true; })()');
      await until('location.hash.startsWith("#/cases/incidents")', "the filter's own address");
      await until('document.getElementById("cases-count") && document.getElementById("tab-title").textContent.trim() === "Incidents"', "the incidents alone");
      out.cases.incidents = await index();
      out.cases.incidents_page = await page();
      // A sample is read-only: the button is there and says so when pressed.
      await d.press("new-case");
      out.cases.sample_new = await js(textOf("#new-case-panel"));
      await d.scan();
      // Counsel alone reads matters. IT's index holds no hold and no matter title.
      await go("#/cases?as=ins-counsel", 'document.getElementById("cases-count")', "the index as counsel");
      out.cases.counsel = await index();
      await go("#/cases?as=ins-it", 'document.getElementById("cases-count")', "the index as IT");
      out.cases.it = await index();
      out.cases.it_text = await js(textOf("#cases-page"));
      await go("#/cases/holds?as=ins-it", ready, "the holds as IT");
      out.cases.it_holds = await page();

      // A plan leaves saving a view out. The conditions are there on every plan, and the note that says what the
      // plan leaves out is the same whether the table is reached from the sidebar or by the older Groups address.
      out.plans = {};
      const table = 'document.getElementById("systems-table") && document.querySelector("#main h1")';
      const saving = () => js('({ gate: Boolean(document.getElementById("save-view-plan")), words: (document.getElementById("save-view-plan") || { textContent: "" }).textContent.trim().replace(/\\s+/g, " ") })');
      for (const who of ["lab-tech", "acct-tech"]) {
        await d.fresh(`#/inventory?as=${who}`, table, `the systems table from the sidebar's address as ${who}`);
        const by_sidebar = { ...(await page()), ...(await saving()) };
        await d.fresh(`#/groups?as=${who}`, `location.hash.startsWith("#/inventory/systems") && ${table}`, `the older Groups address as ${who}`);
        out.plans[who] = { ...(await page()), ...(await saving()), by_sidebar, nav: (await nav()).map((item) => item.label) };
      }

      // A board or committee reader still holds the brief and nothing else.
      return d.finish();
    },

    // WB-11 and F49, NAV-10, QUE-3 in a workspace somebody made. The caller has made the workspace and its lists.
    own: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      const go = mover(d);
      // The business owner's stand-in is looked at before it is a member of anything.
      await begin("owner");
      out.before = { title: await js(textOf("#main h1")), role: await js(textOf("#who-role")) };
      await go("#/workbench?as=operator", 'document.getElementById("today-headline")', "the operator's workbench");
      out.operator = { name: await js(textOf("#who-name")), role: await js(textOf("#who-role")), workspace: await js(textOf("#workspace-name")) };
      const ws = await js('fetch("/v1/workspace", { headers: { Authorization: "Bearer local-fixture-operator" } }).then((r) => r.json()).then((w) => w.workspace.id)');

      // The operator adds two people under Settings, Access.
      await go("#/settings/access?as=operator", 'document.getElementById("person-add") || document.getElementById("add-who")', "the members page");
      out.access = { h1: await js(textOf("#main h1")), tab: await js(textOf('#section-tabs [aria-current="page"]')), sidebar: await d.texts("#nav a span:first-of-type, #nav-foot a span:first-of-type") };
      for (const [who, role] of [["owner", "owner"], ["compliance", "compliance"]]) {
        await d.set("add-who", who);
        await d.set("add-role", role);
        await js('(document.getElementById("add-role").dispatchEvent(new Event("change")), true)');
        await d.record("person-add", `Array.from(document.querySelectorAll("#members tbody tr")).some((r) => r.textContent.includes("Stand-in: ${who}"))`, `${who} among the members`);
      }
      // Each of them opens the workspace: from the list of its people, the way a person would.
      out.members = {};
      for (const who of ["owner", "compliance"]) {
        await d.press("principal");
        const href = await js(`(Array.from(document.querySelectorAll("#viewing-as-people a")).find((a) => a.getAttribute("href").includes("as=${who}")) || { getAttribute: () => null }).getAttribute("href")`);
        await go(href || `#/workbench?as=${who}&ws=${ws}`, 'document.getElementById("today-headline") || document.getElementById("not-added")', `the workbench as ${who}`);
        out.members[who] = { listed: Boolean(href), name: await js(textOf("#who-name")), role: await js(textOf("#who-role")), workspace: await js(textOf("#workspace-name")),
          hello: await js(textOf("#hello")), sidebar: await d.texts("#nav a span:first-of-type"), main: (await d.shown()).replace(/\s+/g, " ").slice(0, 600) };
        await shot(`member-${who}`);
        // Back at the operator, the way the walkthrough went.
        await go(`#/workbench?as=operator`, 'document.getElementById("today-headline")', "the operator again");
      }
      // Without naming the workspace too: a person with one workspace is taken to it, in their own role.
      await go("#/workbench?as=owner", 'document.getElementById("today-headline") || document.getElementById("not-added")', "the owner, no workspace named");
      out.members.owner_plain = { name: await js(textOf("#who-name")), role: await js(textOf("#who-role")) };

      // Back restores where the page was scrolled to and what was opened on it.
      await go("#/settings?as=operator", 'document.getElementById("sources-detail")', "Settings");
      await js('(document.getElementById("sources-detail").open = true, true)');
      await js("(scrollTo(0, 260), true)");
      await t.sleep(150);
      const before = { y: await js("Math.round(scrollY)"), open: await js('document.getElementById("sources-detail").open') };
      await js(`(document.querySelector('#nav a[href^="#/inventory"]').click(), true)`);
      await until('location.hash.startsWith("#/inventory") && document.querySelector("#main h1").textContent.trim() === "Inventory"', "the inventory");
      const away = await js("Math.round(scrollY)");
      await js("(history.back(), true)");
      await until('location.hash.startsWith("#/settings") && document.getElementById("sources-detail")', "Settings again, by Back");
      await t.sleep(250);
      out.back = { before, away, after: { y: await js("Math.round(scrollY)"), open: await js('document.getElementById("sources-detail").open') } };
      // A fresh visit to the same page starts at its top, with nothing opened.
      await js(`(document.querySelector('#nav a[href^="#/inventory"]').click(), true)`);
      await until('location.hash.startsWith("#/inventory") && document.querySelector("#main h1").textContent.trim() === "Inventory"', "the inventory again");
      await js(`(document.querySelector("#nav-foot a").click(), true)`);
      await until('location.hash.startsWith("#/settings") && document.getElementById("sources-detail")', "Settings, opened afresh");
      await t.sleep(150);
      out.back.fresh = { y: await js("Math.round(scrollY)"), open: await js('document.getElementById("sources-detail").open') };

      // A case is started from the index.
      await go("#/cases?as=operator", 'document.getElementById("cases-index") || document.getElementById("cases-none")', "the index of cases");
      out.cases = { h1: await js(textOf("#main h1")), empty: await js(textOf("#cases-none")) };
      await d.press("new-case");
      out.cases.kinds = await d.texts("#new-case-kind option");
      await d.pick("new-case-kind", "Take a system out of service");
      await js('(document.getElementById("new-case-kind").dispatchEvent(new Event("change")), true)');
      await until('document.querySelectorAll("#new-case-system option").length > 1', "the systems a case can be about");
      out.cases.systems = (await d.texts("#new-case-system option")).length;
      await js('(() => { const s = document.getElementById("new-case-system"); s.value = s.options[1].value; s.dispatchEvent(new Event("change")); return true; })()');
      out.cases.will = await js(textOf("#new-case-says"));
      await shot("new-case");
      await d.press("new-case-go");
      await until('location.hash.startsWith("#/quarantine/new/") && document.querySelector("#main h1") && !document.getElementById("cases-page")', "the out-of-service preview the index led to");
      out.cases.started = { path: (await path()).replace(/agt_[0-9a-f]{20}/, "{id}"), h1: await js(textOf("#main h1")), area: await js(textOf('#nav [aria-current="page"] span')),
        crumbs: (await page()).crumbs };
      await d.scan();

      // A stand-in with no name on record says what it is called, from the header, and is shown under it from then on.
      await go(`#/workbench?as=owner&ws=${ws}`, 'document.getElementById("today-headline")', "the owner's workbench");
      await d.press("principal");
      out.naming = { offered: await js('Boolean(document.getElementById("name-form"))'), before: await js(textOf("#who-name")) };
      await d.set("my-name", "Morgan Ellery");
      await d.press("my-name-save");
      await until('document.getElementById("who-name").textContent.trim() === "Morgan Ellery"', "the owner's name in the header");
      await d.press("principal");
      out.naming.after = { name: await js(textOf("#who-name")), role: await js(textOf("#who-role")), offered_again: await js('Boolean(document.getElementById("name-form"))'),
        listed: await js(`(Array.from(document.querySelectorAll("#viewing-as-people a")).find((a) => a.getAttribute("aria-current") === "true") || { textContent: "" }).textContent.trim().replace(/\\s+/g, " ")`) };
      return d.finish();
    },

    // A board or committee reader: the brief and nothing else, as before.
    board: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      const go = mover(d);
      await size();
      await t.send("Page.navigate", { url: `${t.base}/#/workbench?as=board` });
      await until('document.getElementById("brief-headline")', "the brief, which is all a board reader holds");
      out.path = await path();
      out.sidebar = await d.texts("#nav a span:first-of-type, #nav-foot a span:first-of-type");
      out.tabs = await d.texts("#section-tabs a");
      out.who = { name: await js(textOf("#who-name")), role: await js(textOf("#who-role")) };
      await go("#/cases?as=board", 'document.getElementById("brief-headline")', "cases asked for by a board reader");
      out.asked_for_cases = await path();
      return d.finish();
    },
  };
}
