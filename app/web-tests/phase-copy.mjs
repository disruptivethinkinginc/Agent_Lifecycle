// Browser phase of package "copy" (next build): what a page says, and how its tables and its refusals read.
//
// "copy:everywhere" walks every screen each sign-in can open at 1100 by 700 and prints, for each: the lines above its
// content, every line a person can read, the text of its "About this data" panel, and how each table fits. COPY_LOCAL
// names, as JSON, the local sign-ins and the workspace each works in. COPY_ONLY limits the walk to some sign-ins.
// "copy:panel" opens and closes the panel in each way. "copy:refusals" presses real forms with something missing.
// It decides nothing: the tests in test_nb_copy.py do.

const PER_KIND = { asset: 5, owners: 3, product: 2, evidence: 3, quarantine: 3, retirement: 3, destruction: 3, incident: 3, exam: 2, decision: 2,
  matter: 2, sample: 2, exception: 3, report: 6, requests: 3, offboarding: 2 };
const START = ["#/workbench", "#/inventory/systems", "#/inventory/applications", "#/inventory/people", "#/inventory/contracts", "#/inventory/aiuse",
  "#/inventory/changes", "#/inventory/coverage", "#/inventory/map", "#/cases", "#/cases/requests", "#/cases/incidents", "#/cases/exceptions", "#/cases/holds", "#/cases/service",
  "#/cases/retirement", "#/cases/disposal", "#/cases/offboarding", "#/obligations", "#/obligations/deadlines", "#/obligations/rules",
  "#/assurance", "#/assurance/evidence", "#/assurance/providers", "#/assurance/rooms", "#/assurance/releases", "#/reports", "#/reports/brief", "#/reports/board",
  "#/reports/previews", "#/reports/trend", "#/settings", "#/settings/connections", "#/settings/signals", "#/settings/imports", "#/settings/access", "#/settings/plan",
  "#/settings/rules", "#/settings/notifications", "#/settings/log", "#/settings/glossary", "#/add", "#/requests/new"];

const READ = `(() => { const main = document.getElementById("main"); const about = document.getElementById("about-data");
  const says = (el) => (el ? el.innerText.trim().replace(/\\s+/g, " ") : "");
  const seen = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden"; };
  const lineOf = (el) => parseFloat(getComputedStyle(el).lineHeight) || 24;
  // The lines above the content: every paragraph after the page's title until something that is not a paragraph.
  const heads = Array.from(main.querySelectorAll("h1, #tab-title")).filter(seen); const head = heads[heads.length - 1];
  const intro = [];
  for (let el = head && head.nextElementSibling; el; el = el.nextElementSibling) {
    if (!seen(el)) continue;
    if (el.tagName !== "P" || el.matches(".empty")) break;
    if (el.matches("[data-quoted], .crumbs, .standing, .rec-id, .toolbar, [role=status]")) continue;
    intro.push({ text: says(el), lines: Math.round(el.getBoundingClientRect().height / lineOf(el)) });
  }
  for (const d of main.querySelectorAll("details")) d.open = true;
  for (const el of Array.from(main.querySelectorAll("pre, code, textarea, [data-quoted]"))) el.setAttribute("data-skip", "");
  const blocks = new Map(); const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) { const n = walk.currentNode; const p = n.parentElement;
    if (!n.data.trim() || p.closest("[data-skip], script, style, title, desc, noscript, .foot, #about-data")) continue;
    if (!seen(p)) continue;
    const block = p.closest("li, td, th, p, h1, h2, h3, h4, dt, dd, summary, button, option, label, text, div") || p;
    blocks.set(block, (blocks.get(block) || "") + n.data); }
  const cellLines = (cell) => { if (cell.querySelector("button, input, select, textarea, ul, ol, dl, svg, details")) return 0; const r = document.createRange(); r.selectNodeContents(cell); return Math.round(r.getBoundingClientRect().height / lineOf(cell)); };
  const tables = Array.from(main.querySelectorAll("table")).filter(seen).map((grid) => { const wrap = grid.closest(".table-wrap");
    const box = wrap || grid.parentElement; const cue = wrap && wrap.nextElementSibling; const first = grid.querySelector("tbody tr > *, thead th");
    const over = box.scrollWidth > box.clientWidth + 1;
    let tall = null; for (const cell of grid.querySelectorAll("tbody td, tbody th")) { const n = cellLines(cell); if (n > 5 && (!tall || n > tall.lines)) tall = { lines: n, text: says(cell).slice(0, 120) }; }
    return { head: says(grid.querySelector("thead tr")).slice(0, 90), over, wrapped: Boolean(wrap), scrolls: wrap ? /auto|scroll/.test(getComputedStyle(wrap).overflowX) : false,
      cue: Boolean(cue && cue.classList.contains("scroll-cue") && !cue.hidden && seen(cue)), fixed: first ? getComputedStyle(first).position === "sticky" : false, tall }; });
  const spill = Math.max(document.documentElement.scrollWidth, document.body.scrollWidth) - innerWidth;
  return { at: location.hash.slice(1), title: says(main.querySelector("h1")), tab: says(main.querySelector("#tab-title")), intro, lines: Array.from(blocks.values()).map((x) => x.trim().replace(/\\s+/g, " ")),
    named: Array.from(document.querySelectorAll("[title], [aria-label], [data-tip]")).filter(seen).flatMap((el) => ["title", "aria-label", "data-tip"].map((a) => el.getAttribute(a))).filter(Boolean),
    about: about ? Array.from(about.querySelectorAll("p, li, td, h4")).map((el) => el.textContent.trim().replace(/\\s+/g, " ")) : null, about_open: (() => { const b = document.getElementById("about-open"); return Boolean(b && !b.hidden && seen(b)); })(),
    about_boxes: document.querySelectorAll("#about-data").length, loose: main.querySelectorAll("[data-about]").length - (about ? about.querySelectorAll("[data-about]").length : 0),
    cover_lines: (() => { const c = document.querySelector(".as-of-cover"); return c && seen(c) ? Math.round(c.getBoundingClientRect().height / lineOf(c)) : 0; })(),
    stages: Array.from(main.querySelectorAll("ol.rail")).map((ol) => Array.from(ol.querySelectorAll(".stage-name")).map(says)),
    glossary: Array.from(main.querySelectorAll("#words-list dt")).map(says),
    tables, spill, terms: main.querySelectorAll("#glossary dt, .glossary dt, .words dt").length,
    links: Array.from(main.querySelectorAll('a[href^="#/"]')).map((a) => a.getAttribute("href")) }; })()`;

export function phases(t) {
  const { js, until } = t;
  const led = new Set();
  const size = (width, height) => t.send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false });
  async function walk(who, space, by) {
    const home = space || who.split("-")[0];
    const lead = !led.has(home) || ["ins-cco", "ins-it"].includes(who);
    led.add(home);
    const own = (hash) => { const [path, query = ""] = hash.slice(1).split("?"); const q = new URLSearchParams(query); q.set("as", who); if (space) q.set("ws", space); if (by) q.set("by", by); return `#${path}?${q}`; };
    const queue = START.map(own);
    const [seen, taken, pages] = [new Set(), {}, []];
    while (queue.length && pages.length < 150) {
      const hash = queue.shift();
      if (seen.has(hash)) continue;
      seen.add(hash);
      await js(`(window.__before = document.querySelector("#main > *"), location.hash = ${JSON.stringify(hash)}, true)`);
      await until('document.querySelector("#main > *") !== window.__before && document.querySelector("#main h1")', `the screen at ${hash}`, 1200);
      await js("new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(done, 60))))");
      const page = await js(READ);
      seen.add(`#${page.at}`);
      for (const link of page.links) {
        const kind = link.slice(2).split(/[/?]/)[0];
        const other = new URLSearchParams(link.split("?")[1] || "").get("as");
        if (!(kind in PER_KIND) || (other && other !== who) || seen.has(own(link)) || queue.includes(own(link))) continue;
        const group = /\/new\//.test(link) ? `${kind}-new` : kind;
        // Every kind of record is read as every sign-in. The first sign-in of a workspace reads several of each.
        if ((taken[group] || 0) >= (!lead ? 1 : group === kind ? PER_KIND[kind] : 2)) continue;
        taken[group] = (taken[group] || 0) + 1;
        queue.push(own(link));
      }
      delete page.links;
      pages.push(page);
    }
    return pages;
  }
  // A headless window stops drawing after a sent key, so it is brought back before anything is waited for.
  const settled = async () => { await t.send("Page.bringToFront"); await js("new Promise((done) => { setTimeout(done, 400); requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(done, 60))); })"); };
  const box = () => js(`(() => { const b = document.getElementById("about-data"); const o = document.getElementById("about-open"); const r = b && b.getBoundingClientRect();
    return { there: Boolean(b), open: Boolean(b && !b.hidden && r.height > 0), says: o.getAttribute("aria-expanded"), inside: Boolean(b && b.contains(document.activeElement)), back: document.activeElement === o,
      fits: Boolean(r && r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight + 1), text: b ? b.textContent.replace(/\\s+/g, " ").trim() : "" }; })()`);

  return {
    async everywhere() {
      const out = { samples: {}, local: {} };
      await size(1100, 700);
      await t.send("Page.navigate", { url: `${t.base}/#/workbench` });
      await until('document.getElementById("today-headline")', "the workbench", 1200);
      const stand = await js('fetch("/v1/stand-ins").then((r) => r.json())');
      const only = (process.env.COPY_ONLY || "").split(",").filter(Boolean);
      for (const who of stand.stand_ins.filter((s) => s.kind === "sample").map((s) => s.key)) if (!only.length || only.includes(who)) out.samples[who] = await walk(who, null);
      for (const [name, at] of Object.entries(JSON.parse(process.env.COPY_LOCAL || "{}"))) if (!only.length || only.includes(name)) out.local[name] = await walk(at.as, at.ws, at.by || null);
      return t.driver(out).finish();
    },

    async panel() {
      const out = {};
      await size(1100, 700);
      await t.send("Page.navigate", { url: `${t.base}/#/reports?as=ins-cco` });
      await until('document.querySelector("#main h1") && !document.getElementById("about-open").hidden', "a page with something to say about its data", 1200);
      await settled();
      out.shut = await box();
      await js('document.getElementById("about-open").focus()');
      await t.key("Enter", "Enter", 13);
      await settled();
      out.by_key = await box();
      await t.key("Escape", "Escape", 27); await settled();
      out.after_escape = await box();
      const press = () => js('document.getElementById("about-open").click()');
      await press(); out.pressed = await box();
      await js('document.querySelector("#main h1").click()'); out.after_outside = await box();
      await press(); await js("scrollTo(0, 120)"); await settled(); out.after_scroll = await box();
      await js("scrollTo(0, 0)");
      await t.send("Emulation.setEmulatedMedia", { media: "print" });
      out.printed = await js('(() => { const b = document.getElementById("about-data"); const r = b.getBoundingClientRect(); return { shown: r.height > 40, cut: b.scrollHeight > b.clientHeight + 1, where: getComputedStyle(b).position }; })()');
      await t.send("Emulation.setEmulatedMedia", { media: "" });
      // A narrow window: the panel stays inside it.
      await size(700, 800); await settled(); await press(); out.narrow = await box(); await press();
      // Every row of the workbench shows what it asks before its button.
      await js('location.hash = "#/workbench?as=ins-cco"');
      await until('document.querySelector(".wb-row")', "the workbench rows", 1200); await settled();
      out.rows = await js(`Array.from(document.querySelectorAll(".wb-row")).filter((el) => el.offsetParent).slice(0, 12).map((row) => { const title = row.querySelector(".q-title"); const act = row.querySelector(":scope > .q-next"); row.scrollIntoView({ block: "center" });
        const a = title.getBoundingClientRect(); const b = act ? act.getBoundingClientRect() : null; const at = document.elementFromPoint(a.left + 4, a.top + a.height / 2);
        return { title: title.textContent.trim(), wide: a.width, overlaps: Boolean(b && a.right > b.left + 1 && a.left < b.right - 1 && a.bottom > b.top + 1 && a.top < b.bottom - 1), above: !b || b.top >= a.bottom - 1 || b.left >= a.right - 1, seen: at === null || row.contains(at) }; })`);
      return t.driver(out).finish();
    },

    // Real forms, sent with something missing. Each step is a page, what to do on it, and the button to press.
    async refusals() {
      const out = {};
      const steps = JSON.parse(process.env.COPY_FORMS || "[]");
      await size(1100, 700);
      await t.send("Page.navigate", { url: `${t.base}/#/` });
      await until('document.querySelector("#main h1")', "the first screen", 1200);
      for (const step of steps) {
        await js(`(window.__before = document.querySelector("#main > *"), location.hash = ${JSON.stringify(step.at)}, true)`);
        await until('document.querySelector("#main > *") !== window.__before && document.querySelector("#main h1")', `the screen at ${step.at}`, 1200);
        await settled();
        if (step.first) { await js(`(() => { ${step.first} })()`); await settled(); }
        await until(`document.querySelector(${JSON.stringify(step.press)})`, `the button of ${step.name}`);
        await js(`(() => { const b = document.querySelector(${JSON.stringify(step.press)}); for (let e = b; e; e = e.parentElement) if (e.tagName === "DETAILS") e.open = true; b.click(); })()`);
        await until('document.querySelector("#main .field-error") || Array.from(document.querySelectorAll("#main [role=status], #main .problem")).some((e) => /Not |Nothing/.test(e.textContent))', `a refusal of ${step.name}`);
        out[step.name] = await js(`(() => { const note = document.querySelector("#main .field-error"); const at = document.querySelector("#main [aria-invalid=true]");
          return { said: note ? note.textContent : null, beside: Boolean(note && at && (note.previousElementSibling === at || at.closest("fieldset"))), described: Boolean(note && at && (at.getAttribute("aria-describedby") || "").split(" ").includes(note.id)),
            focus: Boolean(at && document.activeElement === at), label: at ? ((at.type === "checkbox" ? at.closest("fieldset") : null) || document.querySelector('label[for="' + at.id + '"]') || at.closest("fieldset, label") || at).textContent.trim() : null,
            status: Array.from(document.querySelectorAll("#main [role=status]")).map((e) => e.textContent.trim()).filter(Boolean) }; })()`);
      }
      return t.driver(out).finish();
    },
  };
}
