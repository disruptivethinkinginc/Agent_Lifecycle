// Browser phase of package "consistency" (next build): one walk over every screen each sign-in can open, as text.
//
// Run as "consistency:everywhere" by browser-check.mjs. The sign-ins to walk are read from the server's own list of
// stand-ins; CONSISTENCY_LOCAL names, as JSON, the local ones and the workspace each works in. For every screen it
// prints what a person can read: the page with every section opened, the header, the sidebar's count, the labels a
// tooltip or a screen reader gives, and the headings and cells of tables. It decides nothing: the test does.

// Screens that exist once per record are sampled: the next one is built by the same code.
const PER_KIND = { asset: 5, owners: 3, product: 2, evidence: 3, quarantine: 3, retirement: 3, destruction: 3, incident: 3, exam: 2, decision: 2,
  matter: 2, sample: 2, exception: 3, report: 2, requests: 3, offboarding: 2 };
const START = ["#/workbench", "#/inventory/systems", "#/inventory/applications", "#/inventory/people", "#/inventory/contracts", "#/inventory/aiuse",
  "#/inventory/changes", "#/inventory/coverage", "#/inventory/map", "#/cases", "#/obligations", "#/obligations/deadlines", "#/obligations/rules",
  "#/assurance", "#/assurance/evidence", "#/assurance/providers", "#/assurance/rooms", "#/assurance/releases", "#/reports", "#/reports/brief", "#/reports/board",
  "#/reports/previews", "#/reports/trend", "#/settings", "#/settings/connections", "#/settings/signals", "#/settings/imports", "#/settings/access", "#/settings/plan",
  "#/settings/rules", "#/settings/notifications", "#/settings/log", "#/settings/glossary", "#/add", "#/groups"];

export function phases(t) {
  const { js, until } = t;
  // Everything a person can read on the screen now. A sample file's text and a code are data, not prose.
  const READ = `(() => { const main = document.getElementById("main"); for (const d of main.querySelectorAll("details")) d.open = true;
    const says = (el) => (el ? el.innerText.trim().replace(/\\s+/g, " ") : "");
    const quoted = Array.from(main.querySelectorAll("pre, code, textarea")).filter((el) => el.offsetParent);
    for (const el of quoted) el.setAttribute("data-skip", "");
    const lines = []; const walk = document.createTreeWalker(main, NodeFilter.SHOW_TEXT);
    const blocks = new Map();
    while (walk.nextNode()) { const n = walk.currentNode; const p = n.parentElement;
      if (!n.data.trim() || p.closest("[data-skip], script, style, title, desc")) continue;
      const r = p.getBoundingClientRect(); const s = getComputedStyle(p); if (!r.width || !r.height || s.visibility === "hidden") continue;
      const block = p.closest("li, td, th, p, h1, h2, h3, h4, dt, dd, summary, button, option, label, text, div") || p;
      blocks.set(block, (blocks.get(block) || "") + n.data); }
    for (const text of blocks.values()) lines.push(text.trim().replace(/\\s+/g, " "));
    const named = Array.from(main.querySelectorAll("[title], [aria-label], [data-tip]")).flatMap((el) => ["title", "aria-label", "data-tip"].map((a) => el.getAttribute(a))).filter(Boolean);
    const tables = Array.from(main.querySelectorAll("table")).filter((el) => el.offsetParent).map((el) => ({ heads: Array.from(el.querySelectorAll("thead th")).map(says),
      rows: Array.from(el.querySelectorAll("tbody tr")).slice(0, 12).map((row) => Array.from(row.cells).map(says)) }));
    return { at: location.hash.slice(1), title: says(main.querySelector("h1")), tab: says(main.querySelector("#tab-title")), lines, named, tables,
      as_of: says(document.getElementById("as-of")), as_of_full: document.getElementById("as-of").getAttribute("title") || "",
      person: (() => { const el = document.querySelector(".context .who-name"); return el ? { name: says(el), whole: el.scrollWidth <= el.clientWidth + 1 } : null; })(),
      count: says(document.querySelector("#nav .nav-count")), links: Array.from(main.querySelectorAll('a[href^="#/"]')).map((a) => a.getAttribute("href")) }; })()`;

  async function walk(who, space) {
    const own = (hash) => { const [path, query = ""] = hash.slice(1).split("?"); const q = new URLSearchParams(query); q.set("as", who); if (space) q.set("ws", space); return `#${path}?${q}`; };
    const queue = START.map(own);
    const seen = new Set();
    const taken = {};
    const pages = [];
    while (queue.length && pages.length < 120) {
      const hash = queue.shift();
      if (seen.has(hash)) continue;
      seen.add(hash);
      await js(`(window.__before = document.querySelector("#main > *"), location.hash = ${JSON.stringify(hash)}, true)`);
      await until('document.querySelector("#main > *") !== window.__before && document.querySelector("#main h1")', `the screen at ${hash}`);
      const page = await js(READ);
      seen.add(`#${page.at}`);
      for (const link of page.links) {
        const kind = link.slice(2).split(/[/?]/)[0];
        const other = new URLSearchParams(link.split("?")[1] || "").get("as");
        if (!(kind in PER_KIND) || (other && other !== who) || seen.has(own(link)) || queue.includes(own(link))) continue;
        const group = /\/new\//.test(link) ? `${kind}-new` : kind;
        const limit = group === kind ? PER_KIND[kind] : 1;
        if ((taken[group] || 0) >= limit) continue;
        taken[group] = (taken[group] || 0) + 1;
        queue.push(own(link));
      }
      delete page.links;
      pages.push(page);
    }
    return pages;
  }

  return {
    async everywhere() {
      const out = { samples: {}, local: {}, dead_controls: [] };
      await t.send("Emulation.setDeviceMetricsOverride", { width: 1100, height: 700, deviceScaleFactor: 1, mobile: false });
      await t.send("Page.navigate", { url: `${t.base}/#/workbench` });
      await until('document.getElementById("today-headline")', "the workbench");
      const stand = await js('fetch("/v1/stand-ins").then((r) => r.json())');
      const only = (process.env.CONSISTENCY_ONLY || "").split(",").filter(Boolean);
      for (const who of stand.stand_ins.filter((s) => s.kind === "sample").map((s) => s.key)) if (!only.length || only.includes(who)) out.samples[who] = await walk(who, null);
      for (const [who, space] of Object.entries(JSON.parse(process.env.CONSISTENCY_LOCAL || "{}"))) if (!only.length || only.includes(who)) out.local[who] = await walk(who, space);
      const d = t.driver(out);
      return d.finish();
    },
  };
}
