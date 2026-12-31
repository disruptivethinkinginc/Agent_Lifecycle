// Browser phases of package "inventory": the one systems table, counted conditions, the People lens and the one
// record of a person. Run as "inventory:<phase>" by browser-check.mjs, which hands over its tools. Every name and
// file used here is made up. The window is 1100 by 700, the size the requirements are checked at.

const OLD_GROUPS = ["owner_missing", "unreviewed_ai", "material_access_change", "exit_incomplete", "retired_activity_returned"];
const OLD_SHOW = ["outside", "shared", "sensitive", "nobody", "not_reviewed", "not_listed", "marked"];
const TABLE = 'document.querySelector("#systems-table table") || document.getElementById("inv-empty")';

export function phases(t) {
  const one = (selector) => t.js(t.textOf(selector));
  const has = (selector) => t.js(`Boolean(document.querySelector(${JSON.stringify(selector)}))`);
  const count = (selector) => t.js(`document.querySelectorAll(${JSON.stringify(selector)}).length`);
  const hash = () => t.js("location.hash");
  const window1100 = () => t.send("Emulation.setDeviceMetricsOverride", { width: 1100, height: 700, deviceScaleFactor: 1, mobile: false });
  const press = (selector) => t.js(`(document.querySelector(${JSON.stringify(selector)}).click(), true)`);
  const type = (id, value) => t.js(`(() => { const e = document.getElementById(${JSON.stringify(id)}); e.value = ${JSON.stringify(value)};
    e.dispatchEvent(new Event("input", { bubbles: true })); return true; })()`);
  const change = (id, value) => t.js(`(() => { const e = document.getElementById(${JSON.stringify(id)}); e.value = ${JSON.stringify(value)};
    e.dispatchEvent(new Event("change", { bubbles: true })); return true; })()`);
  const rows = () => count("#systems-table tr[data-row]");
  const chipsSay = (selector) => t.js(`Array.from(document.querySelectorAll(${JSON.stringify(selector)})).map((e) => e.textContent.trim() + " " + e.dataset.count)`);
  const pressed = () => chipsSay('#conditions button.chip[aria-pressed="true"]');
  const columns = () => t.js('Array.from(document.querySelectorAll("#systems-table thead th[data-col]")).map((e) => e.textContent.trim())');
  // A column is clipped when its heading ends beyond what the table's own box shows.
  const clipped = () => t.js(`(() => { const wrap = document.querySelector("#systems-table .inv-wrap").getBoundingClientRect();
    return Array.from(document.querySelectorAll("#systems-table thead th[data-col]")).filter((e) => e.getBoundingClientRect().right > Math.min(wrap.right, innerWidth) + 1).map((e) => e.textContent.trim()); })()`);
  // Leaving by the workspace and role switch: Today as the other sign-in, then Inventory from the side menu.
  const switchTo = async (d, who) => {
    await d.fresh(`#/today?as=${who}`, 'document.querySelector("#nav a[href^=\\"#/inventory\\"]")', `Today as ${who}`);
    await t.js(`(window.__before = document.querySelector("#main > *"), location.hash = document.querySelector('#nav a[href^="#/inventory"]').getAttribute("href"), true)`);
    await t.until(`document.querySelector("#main > *") !== window.__before && (${TABLE})`, `Inventory as ${who}`);
    await d.scan();
  };

  return {
    // A read-only sample at 1100 by 700: the table, its chips and filters, sorting, grouping, ticked rows, the
    // column picker, the one coverage page, exit plans, the map, the People lens and a person's record.
    sample: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await window1100();
      await t.send("Page.navigate", { url: `${t.base}/#/inventory?as=ins-cco` });
      await t.until(TABLE, "Inventory in the insurer sample");
      await d.scan();
      await t.sleep(150);
      out.window = await t.js("[innerWidth, innerHeight]");

      out.tabs = await d.texts(".tabs a");
      out.tab_rows = await t.js('new Set(Array.from(document.querySelectorAll(".tabs a")).map((e) => e.offsetTop)).size');
      out.table = { columns: await columns(), rows: await rows(), clipped_columns: await clipped(),
        sideways: await t.js('(() => { const w = document.querySelector("#systems-table .inv-wrap"); return w.scrollWidth > w.clientWidth + 1; })()'),
        // Rows that are whole inside the first screen, before anything is scrolled.
        rows_on_a_screen: await t.js('(scrollTo(0, 0), Array.from(document.querySelectorAll("#systems-table tr[data-row]")).filter((e) => { const r = e.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; }).length)'),
        row_heights: await t.js('Array.from(document.querySelectorAll("#systems-table tr[data-row]")).slice(0, 10).map((e) => Math.round(e.getBoundingClientRect().height))'),
        first_row_top: await t.js('Math.round(document.querySelector("#systems-table tr[data-row]").getBoundingClientRect().top)'),
        blank_cells: await t.js('Array.from(document.querySelectorAll("#systems-table tbody tr[data-row] > :not(.tick)")).filter((e) => !e.textContent.trim()).length'),
        one_systems_tab: out.tabs.filter((label) => ["Systems", "Everything", "Automations and agents"].includes(label)) };

      // INV-1: every condition is a counted chip. The five old groups and the seven old Show options are among them.
      const keys = await t.js('Array.from(document.querySelectorAll("#conditions button.chip[data-condition]")).map((e) => e.dataset.condition)');
      out.chips = { with_something: await chipsSay("#conditions > button.chip[data-condition]"), all: keys.length,
        groups_and_show_options_missing: [...OLD_GROUPS, ...OLD_SHOW].filter((key) => !keys.includes(key)) };

      // INV-3: one chip, one count, and the filter in the address.
      const shownCounts = () => t.js('(document.getElementById("main").innerText.match(/\\d+ of \\d+ [a-z ]*shown/g) || []).length');
      await press('#conditions button[data-condition="not_assessed"]');
      out.filter = { after_chip: { count: await one("#inv-count"), rows: await rows(), hash: await hash(), counts_on_screen: await shownCounts() } };
      await d.fresh("#/inventory/systems?as=ins-cco&c=not_assessed", TABLE, "a pasted address with a condition in it");
      out.filter.pasted = { rows: await rows(), pressed: await pressed() };
      await press("#inv-clear");
      await type("inv-q", "renewal");
      out.filter.with_text = { count: await one("#inv-count"), hash: await hash() };
      await type("inv-q", "no such system anywhere");
      out.filter.empty = { rows: await rows(), says: await one("#inv-empty") };
      await press("#inv-clear");
      out.filter.cleared = { count: await one("#inv-count"), hash: await hash() };
      // F22: a filter chosen here is not applied in another workspace, nor under another role in this one.
      await press('#conditions button[data-condition="nobody"]');
      out.filter.before_switch = await one("#inv-count");
      await switchTo(d, "acct-tech");
      out.filter.other_workspace = { count: await one("#inv-count"), pressed: await pressed(), hash: await hash() };
      await d.fresh("#/inventory/systems?as=ins-cco&c=nobody", TABLE, "the filter set again in the first workspace");
      await switchTo(d, "ins-it");
      out.filter.other_role = { rows: await rows(), pressed: await pressed() };
      out.it_columns = await columns();

      // INV-6: a heading sorts, and a second press turns the order round.
      await d.fresh("#/inventory/systems?as=ins-cco", TABLE, "the table again");
      const firstName = () => one("#systems-table tr[data-row] th.name a");
      await press('#systems-table th[data-col="name"] button');
      out.sort = { first_by_name: await firstName() };
      await press('#systems-table th[data-col="name"] button');
      out.sort.first_by_name_down = await firstName();
      out.sort.hash = await hash();
      out.sort.aria = await t.js(`document.querySelector('#systems-table th[data-col="name"]').getAttribute("aria-sort")`);
      await press("#inv-clear");

      // INV-8: grouped by line of business, every system sits in a line.
      await change("inv-group", "line");
      out.group = { heads: await d.texts("#systems-table tr.group-head"), hash: await hash() };
      out.group.none_listed = out.group.heads.some((head) => /^(None listed|Not recorded)/.test(head));
      await press("#inv-clear");

      // INV-6: ten ticked rows are exported. A sample records nothing else, and says why.
      await t.js('(Array.from(document.querySelectorAll("#systems-table input[data-pick]")).slice(0, 10).forEach((e) => e.click()), true)');
      out.bulk = { ticked: Number((await one("#bulk-count")).split(" ")[0]) };
      await press("#bulk-export");
      await t.until('document.getElementById("bulk-status").textContent.startsWith("Downloaded")', "the export to be confirmed");
      out.bulk.export = await one("#bulk-status");
      out.bulk.refused = await one("#demo-reason");
      out.bulk.write_forms = await count("#bulk-bar details.bulk-action");
      out.bulk.write_controls = await count("#bulk-bar details.bulk-action button:not([aria-disabled])");
      // A system inside a part of the workspace that was left out still says so after the table is drawn again.
      out.bulk.left_out_said = (await d.texts("#systems-table th.name .tag")).filter((text) => /^(?:Left out by choice|No source connected)/.test(text)).length;
      await d.scan();

      // INV-4, UI-3: a column is added. The table then fits or says it scrolls, and the name stays in view.
      await press("#column-picker > summary");
      await press("#col-line");
      await t.sleep(150);
      out.picker = { after_adding: (await columns()).length, columns: await columns(), hash: await hash(),
        scroll_cue_or_fits: (await clipped()).length === 0 || !(await t.js('document.getElementById("scroll-cue").hidden')),
        first_column_fixed: await t.js('getComputedStyle(document.querySelector("#systems-table tbody th.name")).position === "sticky"') };
      await d.scan();

      // INV-9: the table of what the workspace covers is on Coverage and nowhere else in Inventory.
      const coverTables = () => count("#main .boundary table");
      out.coverage = { tables_on_other_tabs: {} };
      await d.fresh("#/inventory/systems?as=ins-cco", TABLE, "Systems");
      out.coverage.tables_on_other_tabs.systems = await coverTables();
      out.coverage.line = await one("#coverage-says");
      for (const [tab, ready] of [["map", "#estate-map"], ["applications", "#main table"], ["people", "#people-table"], ["contracts", "#exit-plans-says"], ["aiuse", "#main table"], ["changes", "#main .tabs"]]) {
        await d.fresh(`#/inventory/${tab}?as=ins-cco`, `document.querySelector(${JSON.stringify(ready)})`, `the ${tab} tab`);
        out.coverage.tables_on_other_tabs[tab] = await coverTables();
        if (tab === "contracts") out.exit_plans = { says: await one("#exit-plans-says"), text: await t.js('document.getElementById("main").innerText') };
      }
      await d.fresh("#/inventory/coverage?as=ins-cco", 'document.getElementById("coverage-sentence") && document.querySelector("#main .boundary table")', "Coverage");
      out.coverage.tables_on_coverage = await coverTables();
      out.coverage.none_listed = (await d.texts("#main .boundary tbody tr")).some((row) => row.includes("None listed") && /In scope/i.test(row));
      out.coverage.measures = await d.texts("#measure-rules dt");
      // The page is drawn from the two slots other screens use, so what it shows is what they hand out.
      out.coverage.slot = { coverage: (await one("#coverage-sentence")).replace(/\.$/, ""), population: await one("#population-says") };
      out.conditions_slot = await count("#condition-card li[data-condition]");

      // UI-4: the map fits the window, the last column is in view, and it can be made larger and fitted again.
      await d.fresh("#/inventory/map?as=ins-cco", 'document.querySelector("#estate-map svg") && document.getElementById("map-fit")', "the map");
      await t.sleep(250);
      const fits = () => t.js('(() => { const b = document.querySelector("#estate-map .graph-scroll"); return b.scrollWidth <= b.clientWidth + 1; })()');
      const width = () => t.js('Number(document.querySelector("#estate-map svg").getAttribute("width"))');
      out.map = { fits: await fits(), titles: await count("#estate-map svg title"),
        // The right-hand edge of everything drawn is inside the window: the last column, what a system can reach, is seen.
        can_reach_visible: await t.js('(() => { const s = document.querySelector("#estate-map svg").getBoundingClientRect(); return s.right <= innerWidth && s.width > 300; })()') };
      const fitted = await width();
      await press("#map-zoom-in");
      out.map.zoomed_wider = (await width()) > fitted;
      await press("#map-fit");
      out.map.fit_again = (await width()) === fitted && await fits();
      await d.scan();

      // INV-7, PPL-1: the People lens, the old address of it, and the one record of a person.
      await d.fresh("#/inventory/owners?as=ins-cco", 'document.getElementById("people-table")', "the old Owners address");
      out.people = { old_route_lands: await has("#people-table"), columns: await d.texts("#people-table thead th"), rows: await count("#people-table tbody tr") };
      const person = await t.js(`Array.from(document.querySelectorAll('#people-table a[href^="#/owners/"]')).find((a) => a.textContent.trim() === "Imani Castellanos").getAttribute("href")`);
      await d.fresh(person, 'document.getElementById("person-systems")', "a person's record");
      const title = await one("#main h1");
      out.people.record = { title, systems_by_role: (await count("#person-systems .role-list")) === 3, heads: await d.texts("#main h2"),
        no_departure_title: !/departure preview/i.test(title), access: await one("#signs-in-as") };
      return d.finish();
    },

    // A local workspace: somebody is added once, an owner is given a role from their record, and then reviews a
    // system under their own sign-in. The lists are sent the way the import screen sends them.
    people: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await window1100();
      await t.send("Page.navigate", { url: `${t.base}/#/?as=operator` });
      await t.until('document.getElementById("create-workspace")', "the start screen");
      await d.set("new-workspace-name", "Harbor Line Architecture");
      await t.js('(document.getElementById("create-workspace").click(), true)');
      await t.until('document.getElementById("add-files")', "the add screen in the new workspace");
      const post = (list) => t.js(`fetch("/v1/imports", { method: "POST", headers: { Authorization: "Bearer local-fixture-operator", "Content-Type": "application/json" },
        body: ${JSON.stringify(JSON.stringify(list))} }).then((r) => r.status)`);
      out.imports = [
        await post({ source: "roster", format: "roster", collected_at: "2026-12-28T08:00:00Z", rows: [
          { person_id: "P-1", name: "Ana Ruiz", status: "active", team: "Studio" }, { person_id: "P-3", name: "Cy Okoro", status: "active", team: "Office" }] }),
        await post({ source: "register", format: "asset_register", collected_at: "2026-12-28T08:00:00Z", rows: [
          { asset_key: "A-1", name: "Invoice matcher", type: "automation", owner_id: "P-3", owner: "Cy Okoro", line_of_business: "Finance", team: "Office" },
          { asset_key: "A-2", name: "Timesheet reminder", type: "automation", owner_id: "P-1", owner: "Ana Ruiz" }] })];
      const at = (path, who = "operator", extra = "") => `#${path}?as=${who}${extra}`;

      // PPL-3: a name like one already here is asked about before anything is added.
      await d.fresh(at("/inventory/people", "operator", "&add=1"), 'document.getElementById("person-add-go")', "People, with the add form open");
      out.staff = await d.texts("#people-table tbody tr");
      await d.set("person-name", "cy okoro");
      await press("#person-add-go");
      await t.until('document.getElementById("person-same-0")', "the question about the same person");
      out.add = { asked: await one("#person-match .match-question"), status: await one("#person-status") };
      await d.record("person-same-0", 'document.getElementById("person-result")', "the answer that it is the same person");
      out.add.after_yes = await one("#person-result");
      out.add.rows_after_yes = await count("#people-table tbody tr");
      await press("#add-person > summary");
      await d.set("person-name", "Dee Marsh");
      await d.set("person-team", "Studio");
      await d.record("person-add-go", 'document.getElementById("person-result")', "somebody new, added");
      out.add.after_new = await one("#person-result");
      out.add.controls = await t.js('Array.from(document.querySelectorAll("#main summary, #main button, #main h2, #main h3")).filter((e) => e.textContent.trim() === "Add a person").length');

      // PPL-4: the Business owner role is given from the person's own record.
      const cy = await t.js(`Array.from(document.querySelectorAll('#people-table a[href^="#/owners/"]')).find((a) => a.textContent.trim() === "Cy Okoro").getAttribute("href")`);
      await d.fresh(cy, 'document.getElementById("give-go")', "Cy Okoro's record");
      out.give = { before: await one("#signs-in-as"), role: await t.js('(() => { const s = document.getElementById("give-role"); return s.options[s.selectedIndex].textContent; })()') };
      await d.set("give-sign-in", "owner");
      await d.record("give-go", 'document.getElementById("access-result")', "the role given");
      out.give.says = await one("#access-result");
      out.give.after = await one("#signs-in-as");

      // The access page names the person behind the sign-in, prints no stand-in key and adds nobody.
      await d.fresh(at("/people"), 'document.getElementById("members")', "who has access");
      out.access = { linked: await one("#members [data-person] a"),
        stand_in_ids: await t.js('Array.from(document.querySelectorAll("#members [data-sign-in]")).filter((e) => e.textContent.includes("Stand-in:")).length'),
        add_controls: await t.js('Array.from(document.querySelectorAll("#main summary, #main button, #main h2, #main h3")).filter((e) => e.textContent.trim() === "Add a person").length'),
        signs_in: await d.texts("#members [data-sign-in]") };

      // The owner reviews their own system. It is recorded under their name.
      await d.fresh(`${cy.split("?")[0]}?as=owner`, 'document.getElementById("attest-go-0")', "the record, read by the owner");
      await d.set("attest-date-0", "2027-06-30");
      await d.record("attest-go-0", 'document.getElementById("access-result")', "the owner's own review");
      out.attest = { says: await one("#access-result"), listed: await d.texts("#attestations li") };

      // The old Groups address lands on the table, and nothing on it waits on a plan.
      await t.js(`(location.hash = ${JSON.stringify(at("/groups"))}, true)`);
      await t.until(`location.hash.startsWith("#/inventory/systems") && (${TABLE})`, "the systems table, from the old Groups address");
      out.groups_route = await hash();
      out.plan_notice = await has("#plan-gate");
      out.chips = (await count("#conditions button.chip[data-condition]"));
      await d.scan();
      return d.finish();
    },
  };
}
