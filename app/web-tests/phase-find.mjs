// Browser phases of package "find" (next build): the search and its keys, pins in a menu that never moves, and
// saved views. Run as "find:<phase>" by browser-check.mjs. Acceptance is at a 1100 by 700 window.

export function phases(t) {
  const { js, until, send, textOf, requests } = t;
  const size = () => send("Emulation.setDeviceMetricsOverride", { width: 1100, height: 700, deviceScaleFactor: 1, mobile: false });
  const ready = 'document.querySelector("#main h1")';
  const begin = async (hash, isReady = ready) => { await size(); await send("Page.navigate", { url: `${t.base}/${hash}` }); await until(isReady, `the first screen, ${hash}`); };
  // A key with a modifier: 2 is Ctrl, 4 is Cmd.
  const chord = async (modifiers, key = "k") => { for (const type of ["rawKeyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key, code: "KeyK", modifiers, windowsVirtualKeyCode: 75, nativeVirtualKeyCode: 75 }); };
  const press = (name) => t.key(name, name, { ArrowDown: 40, ArrowUp: 38, Enter: 13, Escape: 27, Tab: 9 }[name]);
  const type = (text) => send("Input.insertText", { text });
  const isOpen = () => js('document.getElementById("find").open');
  const box = () => js(`(() => { const q = document.getElementById("find-q"); const at = q.getAttribute("aria-activedescendant"); const el = at ? document.getElementById(at) : null;
    return { focused: document.activeElement === q, role: q.getAttribute("role"), controls: q.getAttribute("aria-controls"), expanded: q.getAttribute("aria-expanded"), list: document.getElementById("find-list").getAttribute("role"),
      active: el ? el.textContent : null, selected: document.querySelectorAll('#find-list [aria-selected="true"]').length, options: Array.from(document.querySelectorAll('#find-list [role="option"]')).map((o) => ({ kind: o.dataset.kind, text: o.textContent })),
      status: document.getElementById("find-status").textContent }; })()`);
  const answered = (what) => until('document.getElementById("find-status").textContent !== "" && !document.getElementById("find-status").textContent.startsWith("Type a name")', what);
  const menu = () => js(`(() => { const top = (a) => { const r = a.getBoundingClientRect(); return [a.textContent.trim(), Math.round(r.top), Math.round(r.left), Math.round(r.height)]; };
    const p = document.getElementById("pinned"); const b = p.getBoundingClientRect();
    return { fixed: Array.from(document.querySelectorAll("#nav a, #nav-foot a")).map(top).map((x) => [x[0].replace(/\\d+$/, ""), ...x.slice(1)]), pins: Array.from(document.querySelectorAll("#pinned li a")).map((a) => a.textContent.trim()),
      settings_in_view: (document.querySelector("#nav-foot a") || p).getBoundingClientRect().bottom <= innerHeight, all_pins_in_view: p.hidden || Array.from(p.querySelectorAll("li")).every((li) => li.getBoundingClientRect().bottom <= b.bottom + 1),
      side_scrolls: document.getElementById("side").scrollHeight > innerHeight + 1 }; })()`);
  const pinCount = (n) => until(`document.querySelectorAll("#pinned li").length === ${n}`, `${n} pins in the menu`);
  const settled = async () => { await t.sleep(250); };
  const rows = () => js('document.querySelectorAll("#systems-table tr[data-row]").length');
  const table = 'document.querySelector("#systems-table table") || document.getElementById("inv-empty")';

  return {
    // NAV-8, in a read-only sample: by the keyboard alone.
    search: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await begin("#/workbench?as=ins-cco", 'document.getElementById("find-open") && !document.getElementById("find-open").hidden');
      out.header = await js('(() => { const b = document.getElementById("context"); return { fits: b.scrollWidth <= b.clientWidth + 1, height: Math.round(b.getBoundingClientRect().height) }; })()');
      await chord(2);
      out.opened = { open: await isOpen(), ...(await box()) };
      // Typed and entered at once: it waits for the answer to these words and opens its first result.
      await type("UWD-0981");
      await press("Enter");
      await until('location.hash.startsWith("#/decision/") && document.querySelector("#main h1") && !document.getElementById("find").open', "the decision");
      out.decision = { hash: await js("location.hash"), text: (await js(textOf("#main"))).includes("UWD-0981") };

      await chord(4);
      out.recent = await box();
      await type("a");
      await answered("the answer for a letter");
      const first = await box();
      await press("ArrowDown");
      const second = await box();
      await press("ArrowUp"); await press("ArrowUp");
      const last = await box();
      out.arrows = { first: first.active === first.options[0].text, second: second.active === second.options[1].text, wraps: last.active === last.options[last.options.length - 1].text, one: [first.selected, second.selected, last.selected], status: first.status, options: first.options.length };
      out.picture = await js('(() => { const b = document.getElementById("find").getBoundingClientRect(); return { inside: b.top >= 0 && b.bottom <= innerHeight && b.left >= 0 && b.right <= innerWidth }; })()');
      await press("Escape");
      out.closed = { open: await isOpen(), empty: await js('document.getElementById("find-q").value') };

      // Not while another dialog, or a panel of the header, is open.
      await js('(() => { const x = document.createElement("dialog"); x.id = "other"; x.textContent = "Another"; document.body.append(x); x.showModal(); return true; })()');
      await chord(2);
      out.over_a_dialog = await isOpen();
      await js('(document.getElementById("other").close(), document.getElementById("other").remove(), true)');
      await js('(document.getElementById("principal").click(), true)');
      await chord(2);
      out.over_a_panel = await isOpen();
      await press("Escape");

      // Markup is text, and words nothing answers to are answered without being repeated.
      await js('(document.getElementById("find-open").click(), true)');
      await type("<img src=x onerror=alert(1)>");
      await answered("the answer for markup");
      out.markup = { ...(await box()), images: await js('document.querySelectorAll("#find img").length') };
      await press("Escape");
      out.typed_in_an_address = requests.filter((r) => /UWD-0981|onerror|img/i.test(decodeURIComponent(r.url))).map((r) => r.url);
      out.searches = requests.filter((r) => r.url.endsWith("/v1/search")).length;

      // Somebody who may not open it is told exactly what anybody is told of words nothing answers to.
      const said = async (who, words) => {
        if (!(await js("location.hash")).endsWith(`as=${who}`)) await d.fresh(`#/workbench?as=${who}`, ready, `the workbench as ${who}`);
        await until('!document.getElementById("find-open").hidden', "the search");
        await js('(document.getElementById("find-open").click(), true)');
        await type(words);
        await answered(`the answer for ${who}`);
        const found = await box();
        await press("Escape");
        return { options: found.options.length, status: found.status };
      };
      out.title = { it: await said("ins-it", "Policyholder complaint 2026-118"), it_nothing: await said("ins-it", "Zanzibar"), counsel: await said("ins-counsel", "Policyholder complaint 2026-118") };
      return d.finish();
    },

    // NAV-7, in a workspace of one's own: seven pins, moved by keys and by the mouse, and kept.
    pins: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await begin("#/cases/service?as=operator", 'document.getElementById("pin-toggle")');
      out.none = await menu();
      const pages = ["/cases/service", "/cases/retirement", "/cases/disposal", "/reports/brief", "/settings/plan", "/settings/glossary"];
      for (const [i, page] of pages.entries()) {
        if (i) await d.fresh(`#${page}?as=operator`, 'document.getElementById("pin-toggle")', `the page ${page}`);
        await until('document.getElementById("pin-toggle").getAttribute("aria-pressed") === "false"', "a page not pinned yet");
        await js('(document.getElementById("pin-toggle").click(), true)');
        await pinCount(i + 1);
        await until('document.getElementById("pin-toggle").getAttribute("aria-pressed") === "true"', "the pinned page");
      }
      await d.fresh("#/inventory/systems?as=operator", table, "the systems table");
      const system = await js('document.querySelector("#systems-table a").getAttribute("href")');
      await d.fresh(system, 'document.getElementById("pin-toggle")', "a system's record");
      await js('(document.getElementById("pin-toggle").click(), true)');
      await pinCount(7);
      await until('document.getElementById("pin-toggle").getAttribute("aria-pressed") === "true"', "the pinned record");
      out.seven = await menu();
      out.record_name = await js(textOf("#main h1"));
      out.current = await js('Array.from(document.querySelectorAll("#pinned [aria-current=page]")).map((a) => a.textContent.trim())');

      // An eighth is refused in words and nothing changes.
      await d.fresh("#/obligations/rules?as=operator", 'document.getElementById("pin-toggle")', "an eighth page");
      await js('(document.getElementById("pin-toggle").click(), true)');
      await settled();
      out.eighth = { said: await js(textOf("#pin-said")), pins: (await menu()).pins.length };

      // By the keyboard: the last moves up one, and keeps the focus so that the next press moves it again.
      await js('(document.querySelector("#pinned li:last-child .pin-grip").focus(), true)');
      await press("ArrowUp"); await press("ArrowUp");
      await settled();
      out.keyed = { pins: (await menu()).pins, focus: await js('document.activeElement.className + " " + document.activeElement.closest("li").querySelector("a").textContent.trim()'), said: await js(textOf("#pinned-status")) };
      // By the mouse: the first is dragged below the third.
      const at = await js('(() => { const mid = (el) => { const r = el.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2, r.bottom]; }; const li = document.querySelectorAll("#pinned li"); return { from: mid(li[0].querySelector(".pin-grip")), to: mid(li[2]) }; })()');
      const mouse = (kind, x, y, buttons) => send("Input.dispatchMouseEvent", { type: kind, x, y, button: "left", buttons, clickCount: 1 });
      await mouse("mousePressed", at.from[0], at.from[1], 1);
      for (let i = 1; i <= 6; i += 1) await mouse("mouseMoved", at.from[0], at.from[1] + ((at.to[2] - 2 - at.from[1]) * i) / 6, 1);
      await mouse("mouseReleased", at.from[0], at.to[2] - 2, 0);
      await settled();
      out.dragged = (await menu()).pins;

      // A reload asks the service again.
      await send("Page.reload");
      await until('document.querySelectorAll("#pinned li").length === 7 && document.querySelector("#main h1")', "the pins after a reload");
      out.reloaded = await menu();
      // One is opened from the menu and unpinned there.
      await js('(document.querySelector("#pinned li a").click(), true)');
      await until('document.querySelector("#pinned li a").getAttribute("aria-current") === "page" && document.getElementById("pin-toggle")', "the first pin's page");
      await js('(document.querySelector("#pinned li .pin-off").click(), true)');
      await pinCount(6);
      await settled();
      out.unpinned = { pressed: await js('document.getElementById("pin-toggle").getAttribute("aria-pressed")'), menu: await menu() };
      // A page that keeps what was wrote apart: a pin is not said to be a recorded action of the page.
      out.flash = await js('Boolean(document.querySelector("#recorded-flash, .flash"))');
      // Another person of the same workspace has pins of their own.
      await d.fresh("#/workbench?as=compliance", 'document.getElementById("pin-toggle")', "the officer's workbench");
      await settled();
      out.officer = (await menu()).pins;
      // A board reader has the brief: no search, no pins.
      await d.fresh("#/reports/brief?as=board", ready, "the brief for the board");
      await settled();
      await chord(2);
      out.board = { search_hidden: await js('document.getElementById("find-open").hidden'), open: await isOpen(), pin: await js('document.getElementById("pin-here").childElementCount'), pins: (await menu()).pins };
      return d.finish();
    },

    // INV-2: a view is saved, opened, shared, read by somebody else and removed; an older group opens as a view.
    views: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await begin("#/inventory/systems?as=operator&c=no_deputy&sort=owner&cols=owner,deputy", table);
      await until('document.getElementById("view-form")', "the form in the menu of views");
      out.rows = await rows();
      await js('(document.getElementById("save-view").open = true, true)');
      const fill = async (name, who) => js(`(() => { const n = document.getElementById("view-name"); n.value = ${JSON.stringify(name)}; n.dispatchEvent(new Event("input", { bubbles: true })); const w = document.getElementById("view-who"); w.value = ${JSON.stringify(who)}; w.dispatchEvent(new Event("change", { bubbles: true })); return true; })()`);
      await fill("Deputies to name", "shared");
      out.will_record = await js(textOf("#view-record"));
      await js('(document.getElementById("view-save").click(), true)');
      await until('/[?&]v=grp_/.test(location.hash)', "the saved view, open");
      out.saved = { hash: await js("location.hash"), summary: await js(textOf("#save-view summary")), rows: await rows(), count: await js(`document.querySelector('.view-pick[aria-pressed="true"]').dataset.count`) };
      const address = await js("location.hash");
      await d.fresh("#/cases?as=operator", ready, "another page");
      await d.fresh(address, table, "the view from its address alone");
      const state = () => js(`({ pressed: Array.from(document.querySelectorAll('#conditions [aria-pressed="true"]')).map((e) => e.dataset.condition), columns: Array.from(document.querySelectorAll("#systems-table thead th[data-col]")).map((e) => e.dataset.col), sorted: (document.querySelector("#systems-table th[aria-sort=ascending]") || { dataset: {} }).dataset.col || null })`);
      out.reopened = { rows: await rows(), ...(await state()) };
      // Changed since: only the change is in the address, and clearing the one condition stays cleared.
      await js(`(document.querySelector('#conditions [data-condition="no_deputy"]').click(), true)`);
      out.changed = { hash: await js("location.hash"), rows: await rows() };
      await d.fresh("#/cases?as=operator", ready, "another page");
      await d.fresh(out.changed.hash, table, "the changed view from its address");
      out.changed.again = await rows();
      out.pin_of_a_changed_view = await js('document.getElementById("pin-here").childElementCount');

      // An older saved group: its rule in words, its rows, and what is not in this table beside it.
      for (const name of ["Not retired", "Installed applications"]) {
        await js(`(Array.from(document.querySelectorAll(".view-pick")).find((b) => b.textContent === ${JSON.stringify(name)}).click(), true)`);
        await t.sleep(80);
        out[name] = { rule: await js(textOf("#view-rule")), rows: await rows(), beside: await js('document.querySelectorAll("#view-beside a").length'), count: await js(`Number(document.querySelector('.view-pick[aria-pressed="true"]').dataset.count)`) };
      }
      out.menu_inside = await js('(() => { document.getElementById("save-view").open = true; const r = document.querySelector(".views-box").getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth; })()');
      await d.scan();

      // The officer reads the shared view and not the private one, and an address of the private one explains nothing.
      await d.fresh("#/inventory/systems?as=compliance", 'document.getElementById("view-form")', "the table as the officer");
      out.officer = await d.texts(".view-pick");
      const own = await js('fetch("/v1/views", { headers: { Authorization: "Bearer local-fixture-operator", "X-DeputyGuard-Workspace": new URLSearchParams(location.hash.split("?")[1]).get("ws") || "" } }).then((r) => r.json()).then((p) => p.views ? p.views.find((v) => v.name === "My own").id : null)').catch(() => null);
      out.own_found = Boolean(own);
      for (const [key, id] of [["foreign", own], ["unknown", "grp_00000000000000000000"]]) {
        await d.fresh(`#/inventory/systems?as=compliance&v=${id}`, table, "a view that does not open");
        out[key] = { note: await js(textOf("#view-note")), rows: await rows() };
      }
      // Removed by its maker.
      await d.fresh("#/inventory/systems?as=operator", 'document.getElementById("view-form")', "the table as the maker");
      await js('(document.querySelector(\'[aria-label="Remove the view Deputies to name"]\').click(), true)');
      await until('!Array.from(document.querySelectorAll(".view-pick")).some((b) => b.textContent === "Deputies to name")', "the view gone");
      out.after = await d.texts(".view-pick");
      return d.finish();
    },

    // What a sample shows of what it does not record, and what a Free workspace is told.
    refused: async () => {
      const out = { dead_controls: [] };
      const d = t.driver(out);
      await begin("#/inventory/systems?as=ins-cco", 'document.getElementById("pin-refused") && document.getElementById("save-view")');
      await t.sleep(150);
      out.pin = await js(textOf("#pin-refused .pin-why"));
      out.view = await js(textOf("#save-view .views-box"));
      out.controls = await js('document.querySelectorAll("#save-view button, #save-view input, #pin-here button").length');
      out.pins = (await menu()).pins;
      await d.fresh("#/inventory/systems?as=operator-2", 'document.getElementById("save-view-plan")', "the table on the Free plan");
      out.free = { says: await js(textOf("#save-view-plan")), menu: await js('Boolean(document.getElementById("save-view"))'), conditions: await js('Boolean(document.getElementById("conditions"))'), gate_controls: await js('document.querySelectorAll("#save-view-plan button, #save-view-plan input, #save-view-plan select").length') };
      return d.finish();
    },
  };
}
