// Browser phases of package "agent": the record of one system. Run as "agent:<phase>" by browser-check.mjs, which
// hands over its tools. Every name used here is made up. The window is 1100 by 700, the size the requirements are
// checked at. "slots" runs against a server that adds stand-ins for the packages not merged yet.

const HOSTILE = '<img src=x onerror="window.__ran=1"> bot';
const TOOL = "Renewal Pricing Assistant";
const READY = 'document.getElementById("record-head") && document.querySelector("#main .record-tabs")';

export function phases(t) {
  const q = JSON.stringify;
  const one = (selector) => t.js(t.textOf(selector));
  const has = (selector) => t.js(`Boolean(document.querySelector(${q(selector)}))`);
  const window1100 = () => t.send("Emulation.setDeviceMetricsOverride", { width: 1100, height: 700, deviceScaleFactor: 1, mobile: false });
  const press = (selector) => t.js(`(document.querySelector(${q(selector)}).click(), true)`);
  const focus = (selector) => t.js(`(document.querySelector(${q(selector)}).focus(), true)`);
  const systemId = (who, name) => t.js(`fetch("/v1/inventory/systems", { headers: { Authorization: "Bearer local-fixture-${who}" } }).then((r) => r.json())
    .then((page) => page.rows.find((row) => row.name === ${q(name)}).id)`);
  const facts = () => t.js(`Object.fromEntries(Array.from(document.querySelectorAll("#record-facts .rec-fact")).map((e) => [e.id.slice(5),
    { says: e.querySelector(".rec-value").textContent.trim(), note: (e.querySelector(".rec-note") || { textContent: "" }).textContent.trim() }]))`);
  const shown = () => t.js('Array.from(document.querySelectorAll(".record-pane:not([hidden])")).map((e) => e.dataset.pane)');
  const openBoxes = () => t.js('document.querySelectorAll(".prov-pop:not([hidden])").length');
  // Everything the record's page holds that is not the header, the tabs or a pane, below the tabs.
  const below = () => t.js(`(() => { const bar = document.querySelector("#main .record-tabs"); const out = [];
    // The panel "About this data" is closed and opens from the crumb row.
    for (let el = bar.nextElementSibling; el; el = el.nextElementSibling) if (!el.matches(".record-pane, #about-data")) out.push(el.id || el.className || el.tagName);
    for (let el = bar.parentElement; el && el.id !== "main"; el = el.parentElement) for (let s = el.nextElementSibling; s; s = s.nextElementSibling) out.push(s.id || s.className || s.tagName);
    return out; })()`);
  const inWindow = (selector) => t.js(`(() => { const r = document.querySelector(${q(selector)}).getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight && r.right <= innerWidth; })()`);

  return {
    sample: async () => {
      const out = { dead_controls: [], roles: {} };
      const d = t.driver(out);
      await window1100();
      await t.send("Page.navigate", { url: `${t.base}/#/inventory?as=ins-cco` });
      await t.until('document.querySelector("#systems-table table")', "the inventory of the sample");
      const id = await systemId("ins-cco", TOOL);
      out.id = id;
      for (const who of ["ins-it", "ins-cco", "ins-counsel", "ins-audit", "ins-sec"]) {
        await d.fresh(`#/asset/${id}?as=${who}`, READY, `the record as ${who}`);
        await t.sleep(200);
        const r = out.roles[who] = { title: await one("#main h1"), id_line: await one(".rec-id"), facts: await facts(), conflicts: await d.texts("#conflicts > li > span > strong"),
          scroll: await t.js("scrollY"), facts_seen: await inWindow("#record-facts"), step_seen: await inWindow("#next-step"), tabs_seen: await inWindow(".record-tabs"),
          facts_bottom: await t.js('Math.round(document.getElementById("record-facts").getBoundingClientRect().bottom)'),
          tabs: await d.texts(".record-tabs [role=tab]"), tab_rows: await t.js('new Set(Array.from(document.querySelectorAll(".record-tabs [role=tab]")).map((e) => e.offsetTop)).size'),
          shown: await shown(), below: await below(), steps: await t.js('document.querySelectorAll("#next-step").length'), step: await one("#next-step-go"), refused: await t.js('(document.querySelector(".rec-refused") || { textContent: "" }).textContent'),
          sideways: await t.js("document.documentElement.scrollWidth > innerWidth") };
        await d.press("part-linked");
        r.linked = await t.js(`Object.fromEntries(Array.from(document.querySelectorAll("#linked [data-group]")).map((e) => [e.dataset.group, Array.from(e.querySelectorAll("a, .linked-top > strong")).map((x) => x.textContent.trim())]))`);
        r.linked_words = await one('.record-pane[data-pane="linked"]');
        r.page = await t.js('document.getElementById("main").textContent');
        await d.press("part-overview");
        r.step_href = await t.js('document.getElementById("next-step-go").getAttribute("href")');
        const here = r.step_href.startsWith(`#/asset/${id}`);
        if (here) await press("#next-step-go");
        else await d.fresh(r.step_href, 'document.querySelector("#main h1")', `the page the next step of ${who} opens`);
        await t.sleep(250);
        const at = new URLSearchParams(r.step_href.split("?")[1] || "").get("at");
        r.landed = { here, at, there: at ? await t.js(`(() => { const e = document.getElementById(${q(at)}); if (!e || !e.getClientRects().length) return false; const b = e.getBoundingClientRect(); return b.top < innerHeight && b.bottom > 0; })()`) : true };
      }

      // One line of provenance, and the rest in a panel that the keyboard opens and closes.
      await d.fresh(`#/asset/${id}?as=ins-cco`, READY, "the record again");
      const first = "#fact-tier .prov-more";
      const pop = out.popover = {};
      await focus(first);
      await t.key("Enter", "Enter", 13);
      await t.sleep(80);
      pop.opened = await openBoxes();
      pop.focus_inside = await t.js('Boolean(document.activeElement.closest(".prov-pop"))');
      pop.expanded = await t.js(`document.querySelector(${q(first)}).getAttribute("aria-expanded")`);
      pop.says = await one("#fact-tier .prov-pop");
      pop.inside_window = await t.js('(() => { const r = document.querySelector(".prov-pop:not([hidden])").getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight; })()');
      await t.key("Escape", "Escape", 27);
      pop.after_escape = await openBoxes();
      pop.focus_back = await t.js(`document.activeElement === document.querySelector(${q(first)})`);
      await press(first);
      await t.js("(scrollTo(0, 60), true)");
      await t.send("Page.captureScreenshot");              // a window that is not painted sends no scroll event
      await t.until('document.querySelectorAll(".prov-pop:not([hidden])").length === 0', "the panel closed by scrolling", 40);
      pop.after_scroll = await openBoxes();
      await t.js("(scrollTo(0, 0), true)");
      await t.sleep(120);
      await press(first);
      pop.reopened = await openBoxes();
      await press("#main h1");
      pop.after_outside = await openBoxes();
      out.short = await t.js(`(() => { const box = document.getElementById("in-short"); const lines = Array.from(box.querySelectorAll(".says > li"));
        return { height: Math.round(box.getBoundingClientRect().height), statements: lines.length, with_provenance: lines.filter((l) => l.querySelector(".prov-line, .basis")).length,
          records: lines.filter((l) => l.querySelector(".prov-pop .evidence-named")).length, chips: lines.filter((l) => l.querySelector(".basis-says")).length }; })()`);
      // The tabs are worked with the arrow keys, and "Everything" shows every part.
      await focus("#part-overview");
      await t.key("ArrowRight", "ArrowRight", 39);
      out.arrow = { shown: await shown(), focus: await t.js("document.activeElement.id") };
      await d.press("part-all");
      out.everything = await shown();
      await d.press("part-records");
      out.records = await one('.record-pane[data-pane="records"]');
      await d.press("part-decisions");
      out.decisions = await one('.record-pane[data-pane="decisions"]');
      await d.press("part-overview");
      // An address that names a control inside a closed tab opens that tab.
      await d.fresh(`#/asset/${id}?as=ins-it&at=approval`, READY, "the record at its approval");
      await t.sleep(250);
      out.at = { shown: await shown(), seen: await t.js('document.getElementById("approval").getBoundingClientRect().top < innerHeight') };
      return d.finish();
    },

    // Stand-ins for the stage, the tier, the approval record and the next step, as the other packages will offer them.
    slots: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await window1100();
      await t.send("Page.navigate", { url: `${t.base}/#/inventory?as=ins-cco` });
      await t.until('document.querySelector("#systems-table table")', "the inventory of the sample");
      await d.fresh(`#/asset/${await systemId("ins-cco", TOOL)}?as=ins-cco`, READY, "the record with the other packages in place");
      out.facts = await facts();
      out.conflicts = await d.texts("#conflicts > li > span > strong");
      out.step = await one("#next-step");
      out.steps = await t.js('document.querySelectorAll("#next-step").length');
      // The way the workbench opens a record: a tab, and the form to land on in it.
      const id = await systemId("ins-cco", TOOL);
      const form = async () => ({ shown: await shown(), open: await t.js('document.getElementById("lc-tier").open'),
        seen: await t.js('(() => { const r = document.getElementById("lc-tier").getBoundingClientRect(); return r.height > 0 && r.top >= 0 && r.top < innerHeight; })()') });
      await d.press("part-history");
      await d.fresh(`#/asset/${id}?as=ins-it&at=lc-tier&part=overview`, READY, "the record at one of the lifecycle forms");
      await t.sleep(250);
      out.addressed = await form();
      out.lifecycle = { bar: await one("#lifecycle"), bars: await t.js('document.querySelectorAll("#lifecycle").length'),
        pane: await t.js('document.getElementById("lc-tier").closest(".record-pane").dataset.pane'), step: await one("#next-step-go") };
      await t.js('(document.getElementById("lc-tier").open = false, scrollTo(0, 0), true)');
      await d.press("part-history");
      await press("#next-step-go");
      await t.sleep(200);
      out.pressed = await form();
      return d.finish();
    },

    // A workspace of one's own with nobody on a staff list.
    local: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await window1100();
      await t.send("Page.navigate", { url: `${t.base}/#/?as=operator` });
      await t.until('document.getElementById("create-workspace")', "the start screen");
      await d.set("new-workspace-name", "Harbor Line Architecture");
      await t.js('(document.getElementById("create-workspace").click(), true)');
      await t.until('document.getElementById("typed-tool")', "the add screen in the new workspace");

      // Adding an agent ends on its record, with a word that it worked. Its name is hostile and stays text.
      await press("#typed-tool > summary");
      await d.set("typed-tool-name", HOSTILE);
      await d.pick("typed-tool-type", "An agent");
      await d.set("typed-tool-purpose", "Drafts replies to clients");
      await press("#typed-tool-add");
      await t.until(`location.hash.startsWith("#/asset/") && ${READY}`, "the record of the agent just added");
      await d.scan();
      out.added = { hash: await t.js("location.hash"), title: await one("#main h1"), said: await one("#recorded .said-words"), said_role: await t.js('document.querySelector("#recorded .said-words").getAttribute("role")'),
        step: await one("#next-step-go"), step_seen: await inWindow("#next-step"), images: await t.js('document.querySelectorAll("#main img").length'), ran: await t.js("window.__ran || 0"), waiting: await has("#add-waiting") };

      // An owner is assigned although no staff list was ever brought in.
      await press("#next-step-go");
      await t.until('document.getElementById("person-name")', "the form for somebody not listed");
      await t.sleep(200);
      out.owner = { shown: await shown(), forms: await t.js('document.querySelectorAll("#person-name").length'), propose_before: await t.js('Boolean(document.getElementById("assign-owner") && document.getElementById("assign-owner").getClientRects().length)'),
        dead_end: await t.js('/Bring in a staff roster first/.test(document.getElementById("main").textContent)'), named_the_same: await t.js('Array.from(document.querySelectorAll("#main summary, #main button")).filter((e) => e.textContent.trim() === "Add a person").length') };
      await d.set("person-name", "Dana <b>Whitfield</b>");
      await press("#person-add-go");
      await t.until('document.getElementById("owner-select") && document.getElementById("owner-select").value', "the person added and chosen");
      out.owner.chosen = await t.js('(() => { const s = document.getElementById("owner-select"); return s.options[s.selectedIndex].textContent; })()');
      out.owner.says = await one("#owner-added");
      out.owner.bold = await t.js('document.querySelectorAll("#assignment b").length');
      const place = () => t.js('Math.round(document.getElementById("assignment").getBoundingClientRect().top)');
      await t.js('(document.getElementById("assignment").scrollIntoView({ block: "center" }), true)');
      await t.sleep(80);
      const before = { top: await place(), y: await t.js("scrollY") };
      await d.record("assign-owner", 'document.getElementById("recorded")', "the proposal recorded");
      await t.sleep(200);
      out.proposed = { before, after: { top: await place(), y: await t.js("scrollY") }, said: await one("#recorded .said-words"), next: await one("#recorded-next"), said_seen: await inWindow("#recorded"),
        fact: (await facts()).accountable, step: await one("#next-step-go") };
      await press("#recorded-next");
      await t.sleep(200);
      out.proposed.lands_on = await t.js("document.activeElement.id");

      // Somebody like them is asked about before anybody is added a second time.
      await press("#backup-add");
      await t.until('document.getElementById("person-name")', "the form beside the deputy");
      out.match = { forms: await t.js('document.querySelectorAll("#person-name").length') };
      await d.set("person-name", "dana <b>whitfield</b>");
      await press("#person-add-go");
      await t.until('document.getElementById("person-same-0")', "the question about the same person");
      out.match.asked = await one("#person-match .match-question");
      await press("#person-same-0");
      await t.until('!document.getElementById("person-name") && document.getElementById("backup-select").value', "the same person chosen");
      out.match.listed = await t.js('document.getElementById("backup-select").options.length');

      await d.set("owner-note", "By phone on Monday");
      await d.set("owner-review", "2027-06-30");
      await d.record("owner-accept", 'document.getElementById("recorded")', "the acceptance recorded");
      out.accepted = { said: await one("#recorded .said-words"), facts: await facts(), step: await one("#next-step-go") };
      await press("#recorded-close");
      out.accepted.closed = !(await has("#recorded"));
      // Naming an owner for several rows at once offers the same form.
      const back = await t.js("location.hash");
      await d.fresh("#/inventory/systems?as=operator", 'document.getElementById("bulk-owner-add")', "the inventory with its bulk owner chooser");
      await press("#bulk-owner-add");
      await t.until('document.getElementById("person-name")', "the form beside the bulk chooser");
      await d.set("person-name", "Bo Lind");
      await press("#person-add-go");
      await t.until('document.getElementById("bulk-owner").value', "the person added and chosen for the rows");
      out.bulk = await t.js('(() => { const s = document.getElementById("bulk-owner"); return s.options[s.selectedIndex].textContent; })()');
      await d.fresh(back, READY, "the record after the inventory");
      // The word is about the last action only: it is gone once the page is left and opened again.
      const hash = await t.js("location.hash");
      await d.fresh("#/inventory/systems?as=operator", 'document.querySelector("#systems-table table")', "the inventory");
      await d.fresh(hash, READY, "the record opened again");
      out.opened_again = await has("#recorded");
      out.ran = await t.js("window.__ran || 0");
      return d.finish();
    },
  };
}
