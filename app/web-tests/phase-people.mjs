// Browser phases of gap package "people": the rail's two panels, the bar above a page, Today as one ranked queue,
// the brief, the People screen, the workspace log, the board of workspaces and the screens for a pilot and for leaving.
// Run as "people:<phase>" by browser-check.mjs, which hands over its tools.

export function phases(t) {
  const one = (selector) => t.js(t.textOf(selector));
  const has = (selector) => t.js(`Boolean(document.querySelector(${JSON.stringify(selector)}))`);
  const sideways = () => t.js("document.documentElement.scrollWidth > innerWidth + 1");
  const wide = () => t.send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  const narrow = () => t.send("Emulation.setDeviceMetricsOverride", { width: 360, height: 740, deviceScaleFactor: 2, mobile: true });
  const change = (id, value) => t.js(`(() => { const s = document.getElementById(${JSON.stringify(id)}); s.value = ${JSON.stringify(value)}; s.dispatchEvent(new Event("change")); return s.value; })()`);
  const cards = () => t.js(`Array.from(document.querySelectorAll("#queue > li.q-card")).filter((e) => !e.hidden).map((e) => ({
    key: e.getAttribute("data-key"), mine: e.getAttribute("data-mine"), kind: e.querySelector(".q-kind").textContent.trim(),
    title: e.querySelector(".q-title").textContent.trim(), who: e.querySelector(".q-who").textContent.trim().replace(/\\s+/g, " "),
    due: e.querySelector(".q-due").textContent.trim(), age: (e.querySelector(".q-age") || { textContent: "" }).textContent.trim(),
    chips: e.querySelectorAll(".q-chips .tag").length, action: (e.querySelector(":scope > a.q-next") || { textContent: "" }).textContent.trim() }))`);

  return {
    // Everything a read-only sample shows: no write is made in this phase.
    sample: async () => {
      const out = { dead_controls: [], sideways: { wide: [], narrow: [] } };
      const d = t.driver(out);
      await wide();
      await t.send("Page.navigate", { url: `${t.base}/#/today?as=acct-tech` });
      await t.until('document.getElementById("today-headline") && document.getElementById("who-name").textContent.trim() !== "A stand-in"', "Today in the sample");

      // The rail says who the screen is read as, and the bar above the page says how old the answer is.
      out.identity = { name: await one("#who-name"), role: await one("#who-role"), note: await one(".who-note"), initials: await one("#who-initials"),
        value: await t.js('document.getElementById("principal").value'), tag: await t.js('document.getElementById("principal").tagName') };
      out.bar = { as_of: await one("#as-of"), as_of_href: await t.js('document.getElementById("as-of").getAttribute("href")'), crumbs: await one("#crumbs"), title: await t.js("document.title") };

      // "Viewing as" opens beside its button, lists the people of this workspace and closes on Escape.
      out.viewing = { closed_first: await t.js('document.getElementById("viewing-as").hidden') };
      await d.press("principal");
      out.viewing.expanded = await t.js('document.getElementById("principal").getAttribute("aria-expanded")');
      out.viewing.people = await d.texts("#viewing-as-people a");
      out.viewing.lenses = await d.texts("#viewing-as-lenses a");
      out.viewing.others = (await d.texts("#other-stand-ins a")).length;
      out.viewing.inside = await t.js('(() => { const r = document.getElementById("viewing-as").getBoundingClientRect(); return r.width > 0 && r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight; })()');
      await t.key("Escape", "Escape", 27);
      out.viewing.closed_by_escape = await t.js('document.getElementById("viewing-as").hidden');

      // The switcher lists the samples and keeps the section in view.
      await d.fresh("#/inventory/assets?as=acct-tech", 'document.querySelector("#main h1")', "inventory in the sample");
      await d.press("space-toggle");
      out.switcher = { open: await t.js('!document.getElementById("switcher").hidden'), samples: await d.texts("#switch-samples a"),
        hrefs: await t.js('Array.from(document.querySelectorAll("#switch-samples a")).map((a) => a.getAttribute("href"))'),
        create: await one("#switch-create"), board: await t.js('document.getElementById("space-switch").getAttribute("href")') };
      await t.js('(document.querySelector("#main h1").click(), true)');
      out.switcher.closed_by_a_press_elsewhere = await t.js('document.getElementById("switcher").hidden');

      // A nested page shows its whole path in the bar, and the tab names the workspace.
      await d.fresh("#/deadlines?as=ins-cco", 'document.getElementById("deadline-strip")', "deadlines as the compliance officer");
      out.nested = { crumbs: await d.texts("#crumbs a, #crumbs .crumb-here"), in_page: await has("#main p.crumbs"), title: await t.js("document.title") };

      // The workbench: one ranked list of rows in one format, in three tabs. The three tiles stay on the brief.
      const everyTab = async () => {
        const all = [];
        for (const tab of ["queue-mine", "queue-others", "queue-watching"]) { await d.press(tab); all.push(...await cards()); }
        await d.press("queue-mine");
        return all;
      };
      await d.fresh("#/today?as=acct-tech", 'document.getElementById("queue")', "the workbench as IT");
      out.today = { tiles_drawn: await has("#today-tiles"), order: await t.js('document.getElementById("queue-order").getAttribute("data-tip")'), order_sentence: await has("p#queue-order"),
        mine: await cards(), since: await one("#since-looked"), can_mark: await has("#mark-looked"),
        sections: await t.js('document.querySelectorAll("#main section.today-group").length') };
      out.today.all = await everyTab();
      await d.fresh("#/today?as=ins-cco", 'document.getElementById("queue")', "the workbench as the compliance officer");
      out.cco = { mine: await cards(), all: await everyTab(), tiles_drawn: await has("#today-tiles") };

      // The brief, counted by the server, and its copy without staff names.
      await d.fresh("#/brief?as=ins-cco", 'document.getElementById("brief-headline")', "the brief as the compliance officer");
      out.brief = { headline: await one("#brief-headline"), tiles: await t.js('Array.from(document.querySelectorAll("#brief-tiles .tile")).map((e) => e.getAttribute("data-key"))'),
        decisions: await d.texts("#brief-decisions li"), dates: await d.texts("#brief-dates li"), changed: await one("#brief-changed-says"),
        not_assessed: await one("#brief-not-assessed"), limits: await d.texts("#brief-limits li"), trend: await d.texts("#brief-trend li"),
        read_as: await one("#brief .kicker"), names_shown: /Robin Tate/.test(await one("#brief")) && /Soren Halvorsen/.test(await one("#brief")), copy_marked: await has("#brief-copy") };
      await d.record("board-copy", 'document.getElementById("brief-copy")', "the board copy");
      out.board_copy = { marked: await one("#brief-copy"), names_shown: /Priya Nair|Robin Tate|Elena Marsh|Noah Brandt|Kofi Mensah|Soren Halvorsen/.test(await one("#brief")),
        button: await one("#board-copy"), hash: await t.js("location.hash") };

      // People, the workspace log, the trend, the pilot workbook and the way out, as a sample shows them.
      await d.fresh("#/people?as=acct-tech", 'document.getElementById("members")', "People in the sample");
      out.people = { rules: await one("#people-rules"), places: await one("#places"), members: await d.texts("#members tbody tr"), can_add: await has("#add-person"), nav: await d.texts("#nav a, #nav-foot a"),
        tab: await one('#section-tabs a[aria-current="page"]'), section: await one("#main h1") };
      await d.fresh("#/log?as=acct-tech", 'document.getElementById("log-page") && document.getElementById("log-all").textContent.includes("(")', "the workspace log");
      out.log = { filters: await d.texts("#log-page .segs button"), rows: await t.js('document.querySelectorAll("#log-table tbody tr").length'), first: await one("#log-table tbody tr") };
      await t.js('(document.getElementById("log-refused").click(), true)');
      await t.until('document.getElementById("log-refused").getAttribute("aria-pressed") === "true"', "the refused lines");
      out.log.refused_pressed = true;
      await d.fresh("#/trend?as=acct-tech", 'document.getElementById("trend-table")', "the trend");
      out.trend = { says: await d.texts("#trend-says li"), note: await one("#trend-note"), columns: await d.texts("#trend-table thead th") };
      await d.fresh("#/pilot?as=acct-tech", 'document.getElementById("pilot-page")', "the pilot workbook");
      out.pilot = { sheets: await d.texts("#pilot-page .card h3"), example: await has("#score-example"), form: await has("#score-form"), dry_run: await one("#dry-run") };
      await d.fresh("#/leaving?as=acct-tech", 'document.getElementById("leaving-page")', "leaving");
      out.leaving = { remains: (await d.texts("#remains tbody tr")).length, export_offered: await has("#export-go"), no_export: await one("#no-export") };
      await d.fresh("#/reports?as=acct-tech", 'document.getElementById("brief-links")', "Reports");
      out.reports_links = await d.texts("#brief-links a");
      await d.fresh("#/sources?as=acct-tech", 'document.getElementById("people-links")', "Settings");
      out.settings_links = await d.texts("#people-links a");
      await d.fresh("#/workspaces?as=acct-tech", 'document.getElementById("clients-board")', "the board of one sample");
      out.board = { cards: await d.texts("#clients-board .space-card .space-name"), facts: await d.texts("#clients-board .space-facts .tag"), buttons: await t.js('document.querySelectorAll("#clients-board button:not([aria-disabled])").length') };

      // In a picture, the arrow keys move between its boxes.
      await d.fresh("#/inventory/map?as=acct-tech", 'document.querySelector("#estate-map svg.graph")', "the connection map");
      out.arrows = await t.js(`(() => { const nodes = Array.from(document.querySelectorAll("#estate-map svg.graph a, #estate-map svg.graph [tabindex]"));
        const start = nodes.find((n) => n.matches(".centre")) || nodes[0]; start.focus(); const before = document.activeElement;
        const moved = [];
        for (const key of ["ArrowRight", "ArrowDown", "ArrowLeft", "ArrowLeft"]) {
          const at = document.activeElement;
          at.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
          moved.push(document.activeElement !== at && Boolean(document.activeElement.closest("svg.graph")));
        }
        return { nodes: nodes.length, started_on_a_node: Boolean(before.closest("svg.graph")), moved }; })()`);

      // Nothing scrolls sideways at 1440 or at 360 pixels, and on a phone a table is read one record at a time.
      const pages = [["#/today?as=acct-tech", "queue"], ["#/today?as=ins-cco", "queue"], ["#/brief?as=ins-cco", "brief-headline"], ["#/people?as=acct-tech", "members"],
        ["#/log?as=acct-tech", "log-table"], ["#/trend?as=acct-tech", "trend-table"], ["#/pilot?as=acct-tech", "pilot-page"], ["#/leaving?as=acct-tech", "remains"],
        ["#/workspaces?as=acct-tech", "clients-board"], ["#/deadlines?as=ins-cco", "deadline-strip"], ["#/reports?as=ins-cco", "brief-links"], ["#/matters?as=ins-counsel", "main"]];
      for (const [hash, ready] of pages) {
        await d.fresh(hash, `document.getElementById(${JSON.stringify(ready)})`, `${hash} at 1440`);
        if (await sideways()) out.sideways.wide.push(hash);
      }
      await narrow();
      for (const [hash, ready] of pages) {
        await d.fresh(hash, `document.getElementById(${JSON.stringify(ready)})`, `${hash} at 360`);
        if (await sideways()) out.sideways.narrow.push(hash);
      }
      await d.fresh("#/log?as=acct-tech", 'document.getElementById("log-table")', "the log on a phone");
      out.phone = { cell: await t.js('(() => { const td = document.querySelector("#log-table tbody td"); return { display: getComputedStyle(td).display, label: td.getAttribute("data-label") }; })()') };
      await d.fresh("#/deadlines?as=ins-cco", 'document.querySelector("#main table tbody td")', "the deadlines table on a phone");
      out.phone.core_table = await t.js('(() => { const td = document.querySelector("#main table tbody td"); return { display: getComputedStyle(td).display, label: td.getAttribute("data-label"), stacked: td.closest("table").classList.contains("stack") }; })()');
      // On a phone the two panels open in place, inside the menu.
      await d.press("menu-button");
      await d.press("principal");
      out.phone.panel = await t.js('(() => { const box = document.getElementById("viewing-as"); const r = box.getBoundingClientRect(); return { open: !box.hidden, inside: r.left >= 0 && r.right <= innerWidth + 1, position: getComputedStyle(box).position }; })()');
      await t.send("Emulation.clearDeviceMetricsOverride");
      return d.finish();
    },

    // A workspace of one's own: people added and removed, marks a person leaves, a board reader, two workspaces.
    own: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await wide();
      // A second operator makes a workspace of their own first. Later they are added to another, and work in two.
      await t.send("Page.navigate", { url: `${t.base}/#/today?as=operator-2` });
      await t.until('document.getElementById("create-workspace")', "creating a workspace as the second operator");
      await d.set("new-workspace-name", "Second Client");
      await t.js('(document.getElementById("create-workspace").click(), true)');
      await t.until('location.hash.startsWith("#/add") && document.getElementById("workspace-name").textContent.trim() === "Second Client"', "the second operator's workspace");
      out.second_switched = await has("#switched-note");                    // nobody's stand-in changed, so nothing is said

      await d.fresh("#/?as=acct-tech", 'document.getElementById("create-workspace")', "the start screen, from a sample view");
      out.create_as = await one("#create-as");
      await d.set("new-workspace-name", "Harbor Line Architecture");
      await d.set("your-name", "Dana Whitfield");
      await t.js('(document.getElementById("create-workspace").click(), true)');
      await t.until('location.hash.startsWith("#/add") && document.getElementById("switched-note")', "the lists screen, with the change of stand-in said");
      out.switched = { note: await one("#switched-note"), viewing_as: await t.js('document.getElementById("principal").value'), name: await one("#who-name"), role: await one("#who-role") };
      await d.fresh("#/inventory?as=operator", 'document.querySelector("#main h1")', "inventory");
      out.switched.said_once = !(await has("#switched-note"));

      // The first-visit card is remembered for this person, across a reload, and "Viewing as" shows it again.
      await d.fresh("#/today?as=operator", 'document.getElementById("today-headline")', "Today in the new workspace");
      out.hello = { first: await one("#hello"), title: await t.js("document.title") };
      await d.press("hello-got-it");
      await t.until('!document.getElementById("hello")', "the card gone");
      for (let i = 0; i < 100 && !t.requests.some((r) => r.method === "POST" && r.url.endsWith("/v1/me/marks")); i += 1) await t.sleep(50);
      await t.sleep(250);
      await t.send("Page.reload");
      await t.until('document.getElementById("today-headline") && document.getElementById("queue")', "Today after a reload");
      out.hello.after_reload = await has("#hello");
      await d.press("principal");
      await d.record("hello-again", 'document.getElementById("hello")', "the card shown again");
      out.hello.again = await has("#hello");

      // Since you last looked, and the weekly check, belong to the person.
      out.since = { before: await one("#since-looked") };
      await d.record("mark-looked", 'document.getElementById("since-looked").textContent.includes("Since you last looked,")', "the look recorded");
      out.since.after_look = await one("#since-looked");
      await d.record("mark-weekly", 'document.getElementById("weekly-check").textContent.includes("Weekly check marked done")', "the weekly check recorded");
      out.since.weekly = await one("#weekly-check");
      await d.fresh("#/trend?as=operator", 'document.getElementById("trend-table")', "the trend with one period kept");
      out.trend = { columns: await d.texts("#trend-table thead th"), kept_by: (await d.shown()).includes("Dana Whitfield") };

      // People: the plan's limit is said before the attempt, a person is added and nothing is sent.
      await d.fresh("#/people?as=operator", 'document.getElementById("add-person")', "People");
      out.people = { places: await one("#places"), before: await d.texts("#members tbody tr"),
        who: await t.js('Array.from(document.getElementById("add-who").options).map((o) => o.value).filter(Boolean)'),
        roles: await d.texts("#add-role option") };
      await change("add-who", "security");
      await change("add-role", "viewer");
      out.people.viewer = { says: await one("#add-says"), offered: await t.js('!document.getElementById("add-go").hidden') };
      await change("add-who", "board");
      await change("add-role", "board");
      out.people.board = { says: await one("#add-says"), offered: await t.js('!document.getElementById("add-go").hidden') };
      await d.record("person-add", 'document.querySelectorAll("#members tbody tr").length === 2', "the board reader added");
      await change("add-who", "reviewer");
      await change("add-role", "reviewer");
      await d.record("person-add", 'document.querySelectorAll("#members tbody tr").length === 3', "the reviewer added");
      await change("add-who", "operator-2");
      await change("add-role", "reviewer");
      await d.record("person-add", 'document.querySelectorAll("#members tbody tr").length === 4', "a second operator added as a reviewer");
      out.people.after = await d.texts("#members tbody tr");
      // A business owner is one of the roles added after the study: added the same way, without a paid place.
      await change("add-who", "owner");
      await change("add-role", "owner");
      out.people.owner_says = await one("#add-says");
      await d.record("person-add", 'document.querySelectorAll("#members tbody tr").length === 5', "a business owner added");
      await d.press("remove-owner");
      await d.record("confirm-remove-owner", 'document.querySelectorAll("#members tbody tr").length === 4', "the business owner removed again");
      out.people.owner_removed = await t.js('document.querySelectorAll("#members tbody tr").length');
      await change("add-who", "records");
      await change("add-role", "records");
      await d.record("person-add", 'document.querySelectorAll("#members tbody tr").length === 5', "a records manager added");
      await d.fresh("#/today?as=records", 'document.getElementById("today-headline")', "Today as the records manager");
      out.records = { hello: await one("#hello"), headline: await one("#today-headline"), who: await one("#workbench-who"), role: await one("#who-role"), queue: await d.texts("#queue-switch button") };
      await d.fresh("#/people?as=operator", 'document.getElementById("add-person")', "People again");
      await d.press("remove-records");
      await d.record("confirm-remove-records", 'document.querySelectorAll("#members tbody tr").length === 4', "the records manager removed");
      out.people.own_row_has_no_remove = !(await has("#remove-operator"));
      await d.press("remove-reviewer");
      out.people.confirm_says = await t.js('document.getElementById("confirm-remove-reviewer").closest(".confirm-box").textContent.trim().replace(/\\s+/g, " ")');
      await d.record("confirm-remove-reviewer", 'document.querySelectorAll("#members tbody tr").length === 3', "the reviewer removed");
      out.people.after_removal = await d.texts("#members tbody tr");
      await d.press("principal");
      out.people.viewing_as = await d.texts("#viewing-as-people a");
      await t.key("Escape", "Escape", 27);

      // A board or committee reader opens straight onto the brief, without staff names, and can open nothing else.
      await d.fresh("#/today?as=board", 'document.getElementById("brief-headline")', "the brief, for a board reader who asked for Today");
      out.board = { hash: await t.js('location.hash.split("?")[0]'), nav: await d.texts("#nav a"), foot: await d.texts("#tabbar a"), hello: await one("#hello"), copy: await one("#brief-copy"),
        names_shown: (await one("#brief")).includes("Dana Whitfield"), switch_offered: await has("#board-copy"), role: await one("#who-role"), read_as: await one("#brief .kicker") };
      await d.fresh("#/inventory?as=board", 'document.getElementById("brief-headline")', "the brief again, for a board reader who asked for the inventory");
      out.board.inventory_opens = await t.js('location.hash.split("?")[0]');
      await d.fresh("#/trend?as=board", 'document.getElementById("trend-table")', "the trend as a board reader");
      out.board.trend = await one("#main h1");

      // A stand-in that nobody has added is told who adds it, and where.
      await d.fresh("#/today?as=counsel", 'document.getElementById("not-added")', "a stand-in not added anywhere");
      out.not_added = await one("#not-added");

      // The workspace log, as its IT operator reads it.
      await d.fresh("#/log?as=operator", 'document.getElementById("log-table")', "the workspace log");
      out.log = { filters: await d.texts("#log-page .segs button"), did: await d.texts('#log-table tbody td[data-label="Did"]') };
      await t.js('(document.getElementById("log-writes").click(), true)');
      await t.until('document.getElementById("log-writes").getAttribute("aria-pressed") === "true"', "the writes");
      await t.sleep(150);
      out.log.writes = await d.texts('#log-table tbody td[data-label="Did"]');
      await d.fresh("#/leaving?as=operator", 'document.getElementById("export-go")', "leaving, with an export");
      out.leaving = { button: await one("#export-go"), remains: await d.texts("#remains tbody tr") };
      await d.fresh("#/pilot?as=operator", 'document.getElementById("score-form")', "the pilot workbook");
      await d.set("truth", "kind,name,expected\nsystem,A system nobody listed,present\nai_tool,No such tool,absent");
      await t.js('(document.getElementById("score-go").click(), true)');
      await t.until('document.getElementById("score-result")', "the score");
      out.pilot = { result: await one("#score-result .display") };

      // The second operator now works in two workspaces. Both are on one board, and adding lists asks which first.
      await d.fresh("#/add?as=operator-2", 'document.getElementById("choose-workspace")', "adding lists with two workspaces");
      out.many = { asked_first: await one("#main h1"), cards: await d.texts("#clients-board .space-card .space-name"),
        opens: await t.js('Array.from(document.querySelectorAll("#clients-board a.space-open")).map((a) => a.getAttribute("href").split("?")[0])'),
        says: await one("#board-says"), limits: await t.js('document.getElementById("about-data").textContent'), weekly_list: await has("#weekly-list"), facts: await d.texts("#clients-board .space-facts .tag") };
      await d.fresh("#/workspaces?as=operator-2", 'document.getElementById("clients-board")', "the board");
      const firstWeekly = await t.js('document.querySelector("#clients-board button[id^=weekly-]").id');
      out.many.weekly_before = await t.js(`document.getElementById(${JSON.stringify(firstWeekly)}).closest(".space-card").textContent.includes("not marked done")`);
      await d.record(firstWeekly, `document.getElementById(${JSON.stringify(firstWeekly)}).closest(".space-card").textContent.includes("Your weekly check: done")`, "a weekly check from the board");
      out.many.weekly_after = true;
      await d.press("space-toggle");
      out.many.switcher = await d.texts("#switch-own a");
      await t.send("Emulation.clearDeviceMetricsOverride");
      return d.finish();
    },
  };
}
