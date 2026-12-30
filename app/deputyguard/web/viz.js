// DeputyGuard diagrams.
//
// Pure drawing: plain facts in, one SVG element out. This module reaches no network, keeps nothing and
// builds no markup from strings. Every diagram it draws is shown beside a table of the same facts, built
// by the console from the same data, so nothing is said by position or colour alone.
//
// Two layouts, both worked out by simple arithmetic (no simulation, nothing moves on its own):
//   mindmap  one thing in the middle, named branches to either side, a leaf for each fact
//   flow     columns from left to right with links between them: lineage, chains of evidence, maps

let NS = null;

// The namespace is taken from an SVG element already on the page, so no address is written here.
export function useNamespace(namespace) { NS = namespace; }

// How a date in a label is worded: the console's one form for every screen. Until it is given, text stays as it is.
let says = String;
export function useWords(words) { says = words; }

function s(tag, attrs, ...children) {
  const el = document.createElementNS(NS, tag);
  for (const [name, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    el.setAttribute(name, name === "aria-label" ? says(value) : String(value));
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(says(child)));
  }
  return el;
}

const clip = (text, max) => {
  const value = says(text === null || text === undefined ? "" : text);       // worded first, so that no date is cut in half
  return value.length > max ? `${value.slice(0, max - 1).trimEnd()}…` : value;
};
const round = (n) => Math.round(n * 10) / 10;

// One small shape per kind of thing, so a kind is never told apart by colour alone.
const GLYPHS = {
  asset: (x, y) => s("path", { d: `M${x} ${y - 8} L${x + 7} ${y - 4} L${x + 7} ${y + 4} L${x} ${y + 8} L${x - 7} ${y + 4} L${x - 7} ${y - 4} Z` }),
  person: (x, y) => s("g", {}, s("circle", { cx: x, cy: y - 3.5, r: 3.6 }), s("path", { d: `M${x - 7} ${y + 8} C${x - 7} ${y + 1} ${x + 7} ${y + 1} ${x + 7} ${y + 8} Z` })),
  account: (x, y) => s("path", { d: `M${x} ${y - 8} L${x + 8} ${y} L${x} ${y + 8} L${x - 8} ${y} Z` }),
  resource: (x, y) => s("rect", { x: x - 7, y: y - 7, width: 14, height: 14, rx: 3 }),
  outside: (x, y) => s("g", {}, s("circle", { cx: x, cy: y, r: 7, class: "hollow" }), s("path", { d: `M${x - 3} ${y + 3} L${x + 3} ${y - 3} M${x - 1} ${y - 3} L${x + 3} ${y - 3} L${x + 3} ${y + 1}`, class: "stroke" })),
  trigger: (x, y) => s("path", { d: `M${x - 5} ${y - 8} L${x + 8} ${y} L${x - 5} ${y + 8} Z` }),
  record: (x, y) => s("path", { d: `M${x - 6} ${y - 8} L${x + 2} ${y - 8} L${x + 6} ${y - 4} L${x + 6} ${y + 8} L${x - 6} ${y + 8} Z` }),
  check: (x, y) => s("g", {}, s("circle", { cx: x, cy: y, r: 7.5, class: "hollow" }), s("path", { d: `M${x - 3.5} ${y} L${x - 1} ${y + 3} L${x + 4} ${y - 3}`, class: "stroke" })),
  place: (x, y) => s("path", { d: `M${x - 8} ${y - 6} L${x + 8} ${y - 6} L${x + 8} ${y + 3} L${x + 2} ${y + 3} L${x} ${y + 8} L${x - 2} ${y + 3} L${x - 8} ${y + 3} Z` }),
  unknown: (x, y) => s("g", {}, s("circle", { cx: x, cy: y, r: 7.5, class: "hollow dashed" }), s("text", { x, y: y + 3.5, class: "glyph-text", "text-anchor": "middle" }, "?")),
};
const glyph = (kind, x, y) => s("g", { class: `glyph glyph-${kind in GLYPHS ? kind : "resource"}`, "aria-hidden": "true" }, (GLYPHS[kind] || GLYPHS.resource)(x, y));

// A key for the page: the same shape the diagram uses, at the size of a line of text.
export function sample(kind, tone) {
  return s("svg", { class: `graph-key tone-${tone || "plain"}`, viewBox: "0 0 20 20", width: 16, height: 16, "aria-hidden": "true", focusable: "false" }, glyph(kind, 10, 10));
}

function box(n, x, y, w, hgt, labelMax, subMax) {
  const body = s("g", { class: `node kind-${n.kind || "resource"} tone-${n.tone || "plain"}`, "data-id": n.id, transform: `translate(${round(x)} ${round(y)})` },
    s("title", {}, [n.label, n.sub, n.note].filter(Boolean).join(" · ")),
    s("rect", { class: "node-box", width: w, height: hgt, rx: 10 }),
    glyph(n.kind || "resource", 17, hgt / 2),
    s("text", { class: "node-label", x: 33, y: n.sub ? hgt / 2 - 3 : hgt / 2 + 4.5 }, clip(n.label, labelMax)),
    n.sub ? s("text", { class: "node-sub", x: 33, y: hgt / 2 + 12 }, clip(n.sub, subMax)) : null);
  if (!n.href) { body.setAttribute("tabindex", "0"); return body; }
  return s("a", { href: n.href, class: "node-link", "aria-label": [n.label, n.sub, n.note].filter(Boolean).join(", ") }, body);
}

const curve = (x1, y1, x2, y2) => {
  const bend = Math.max(24, Math.abs(x2 - x1) / 2);
  const dir = x2 >= x1 ? 1 : -1;
  return `M${round(x1)} ${round(y1)} C${round(x1 + dir * bend)} ${round(y1)} ${round(x2 - dir * bend)} ${round(y2)} ${round(x2)} ${round(y2)}`;
};

// Pointing at a node, or reaching it by keyboard, lights everything it leads to and everything that leads to it.
function trace(root, links) {
  const forward = new Map();
  const back = new Map();
  for (const [from, to] of links) {
    if (!forward.has(from)) forward.set(from, []);
    if (!back.has(to)) back.set(to, []);
    forward.get(from).push(to);
    back.get(to).push(from);
  }
  const reach = (start, map) => {
    const seen = new Set([start]);
    const queue = [start];
    while (queue.length) for (const next of map.get(queue.shift()) || []) if (!seen.has(next)) { seen.add(next); queue.push(next); }
    return seen;
  };
  const clear = () => {
    root.classList.remove("tracing");
    for (const el of root.querySelectorAll(".on")) el.classList.remove("on");
  };
  const mark = (id) => {
    clear();
    const down = reach(id, forward);
    const up = reach(id, back);
    const lit = new Set([...down, ...up]);
    root.classList.add("tracing");
    for (const el of root.querySelectorAll(".node")) if (lit.has(el.getAttribute("data-id"))) el.classList.add("on");
    for (const el of root.querySelectorAll(".edge")) {
      const from = el.getAttribute("data-from");
      const to = el.getAttribute("data-to");
      if ((down.has(from) && down.has(to)) || (up.has(from) && up.has(to))) el.classList.add("on");
    }
  };
  for (const el of root.querySelectorAll(".node")) {
    const id = el.getAttribute("data-id");
    el.addEventListener("mouseenter", () => mark(id));
    el.addEventListener("mouseleave", clear);
    el.addEventListener("focusin", () => mark(id));
    el.addEventListener("focusout", clear);
  }
  for (const el of root.querySelectorAll(".node-link")) {
    const id = el.querySelector(".node").getAttribute("data-id");
    el.addEventListener("focus", () => mark(id));
    el.addEventListener("blur", clear);
  }
}

// One thing in the middle and what is known about it to either side.
//   centre: { id, label, sub, kind, tone, state }
//   left, right: [{ id, label, tone, leaves: [{ id, label, sub, kind, tone, href, note }], more, empty }]
// A branch with no leaf still gets one, saying in words that nothing is known there.
export function mindmap({ centre, left, right, label }) {
  const LEAF_W = 196, LEAF_H = 42, HUB_W = 128, HUB_H = 30, CENTRE_W = 224, CENTRE_H = 76;
  const GAP_LEAF = 38, GAP_HUB = 46, ROW = 8, BRANCH = 20, PAD = 14;
  const rowsOf = (b) => Math.max(1, b.leaves.length + (b.more ? 1 : 0));
  const tall = (b) => rowsOf(b) * (LEAF_H + ROW) - ROW;
  const side = (branches) => branches.reduce((sum, b) => sum + Math.max(HUB_H, tall(b)), 0) + Math.max(0, branches.length - 1) * BRANCH;
  const height = Math.max(side(left), side(right), CENTRE_H) + PAD * 2;
  const xLeafL = PAD;
  const xHubL = xLeafL + (left.length ? LEAF_W + GAP_LEAF : 0);
  const xCentre = xHubL + (left.length ? HUB_W + GAP_HUB : 0);
  const xHubR = xCentre + CENTRE_W + GAP_HUB;
  const xLeafR = xHubR + HUB_W + GAP_LEAF;
  const width = (right.length ? xLeafR + LEAF_W : xCentre + CENTRE_W) + PAD;
  const cy = height / 2;
  const edges = s("g", { class: "edges" });
  const nodes = s("g", { class: "nodes" });
  const links = [];

  const place = (branches, onLeft) => {
    let y = (height - side(branches)) / 2;
    for (const b of branches) {
      const block = Math.max(HUB_H, tall(b));
      const hubY = y + block / 2;
      const hubX = onLeft ? xHubL : xHubR;
      const leafX = onLeft ? xLeafL : xLeafR;
      // centre to hub
      edges.append(s("path", { class: `edge tone-${b.tone || "plain"}`, "data-from": onLeft ? b.id : centre.id, "data-to": onLeft ? centre.id : b.id,
        d: onLeft ? curve(hubX + HUB_W, hubY, xCentre, cy) : curve(xCentre + CENTRE_W, cy, hubX, hubY) }));
      links.push(onLeft ? [b.id, centre.id] : [centre.id, b.id]);
      nodes.append(s("g", { class: `node hub tone-${b.tone || "plain"}`, "data-id": b.id, tabindex: "0", transform: `translate(${round(hubX)} ${round(hubY - HUB_H / 2)})` },
        s("title", {}, `${b.label}: ${b.leaves.length ? `${b.leaves.length} shown` : (b.empty || "nothing known")}`),
        s("rect", { class: "node-box", width: HUB_W, height: HUB_H, rx: HUB_H / 2 }),
        s("text", { class: "hub-label", x: HUB_W / 2, y: HUB_H / 2 + 4.5, "text-anchor": "middle" }, clip(b.label, 17))));
      const leaves = b.leaves.length ? [...b.leaves] : [{ id: `${b.id}-none`, label: b.empty || "Nothing known", kind: "unknown", tone: "unknown" }];
      if (b.more) leaves.push({ id: `${b.id}-more`, label: b.more, kind: "record", tone: "quiet", href: b.moreHref || null });
      let leafY = y + (block - (leaves.length * (LEAF_H + ROW) - ROW)) / 2;
      for (const leaf of leaves) {
        edges.append(s("path", { class: `edge tone-${leaf.tone || "plain"}${leaf.inferred ? " inferred" : ""}`, "data-from": onLeft ? leaf.id : b.id, "data-to": onLeft ? b.id : leaf.id,
          d: onLeft ? curve(leafX + LEAF_W, leafY + LEAF_H / 2, hubX, hubY) : curve(hubX + HUB_W, hubY, leafX, leafY + LEAF_H / 2) }));
        links.push(onLeft ? [leaf.id, b.id] : [b.id, leaf.id]);
        nodes.append(box(leaf, leafX, leafY, LEAF_W, LEAF_H, 23, 29));
        leafY += LEAF_H + ROW;
      }
      y += block + BRANCH;
    }
  };
  place(left, true);
  place(right, false);

  nodes.append(s("g", { class: `node centre tone-${centre.tone || "plain"}`, "data-id": centre.id, tabindex: "0", transform: `translate(${round(xCentre)} ${round(cy - CENTRE_H / 2)})` },
    s("title", {}, [centre.label, centre.sub, centre.state].filter(Boolean).join(" · ")),
    s("rect", { class: "node-box", width: CENTRE_W, height: CENTRE_H, rx: 14 }),
    glyph(centre.kind || "asset", 22, 24),
    s("text", { class: "centre-label", x: 40, y: 28 }, clip(centre.label, 19)),
    centre.sub ? s("text", { class: "node-sub", x: 16, y: 47 }, clip(centre.sub, 36)) : null,
    centre.state ? s("text", { class: "centre-state", x: 16, y: 64 }, clip(centre.state, 30)) : null));

  const root = s("svg", { class: "graph mindmap", viewBox: `0 0 ${round(width)} ${round(height)}`, width: round(width), height: round(height), role: "group", "aria-label": label }, edges, nodes);
  trace(root, links);
  return root;
}

// Columns from left to right with links between them.
//   columns: [{ title, nodes: [{ id, label, sub, kind, tone, href, note }] }]
//   edges:   [{ from, to, tone, inferred, label }]
export function flow({ columns, edges, label, wide }) {
  const W = wide ? 214 : 188, H = 46, GAP_X = 70, GAP_Y = 12, TOP = 30, PAD = 14;
  const tallest = Math.max(1, ...columns.map((c) => c.nodes.length));
  const inner = tallest * (H + GAP_Y) - GAP_Y;
  const height = TOP + inner + PAD * 2;
  const width = PAD * 2 + columns.length * W + Math.max(0, columns.length - 1) * GAP_X;
  const at = new Map();
  const titles = s("g", { class: "titles" });
  const nodes = s("g", { class: "nodes" });
  columns.forEach((column, i) => {
    const x = PAD + i * (W + GAP_X);
    titles.append(s("text", { class: "col-title", x, y: 20 }, clip(column.title, 28)));
    const block = column.nodes.length * (H + GAP_Y) - GAP_Y;
    let y = TOP + PAD + (inner - block) / 2;
    if (!column.nodes.length) {
      nodes.append(s("text", { class: "col-empty", x, y: TOP + PAD + inner / 2 + 4 }, clip(column.empty || "Nothing known", 30)));
    }
    for (const n of column.nodes) {
      at.set(n.id, { x, y });
      nodes.append(box(n, x, y, W, H, wide ? 25 : 21, wide ? 31 : 27));
      y += H + GAP_Y;
    }
  });
  const lines = s("g", { class: "edges" });
  const links = [];
  for (const e of edges) {
    const a = at.get(e.from);
    const b = at.get(e.to);
    if (!a || !b) continue;
    const forward = b.x >= a.x;
    const x1 = forward ? a.x + W : a.x;
    const x2 = forward ? b.x : b.x + W;
    const y1 = a.y + H / 2;
    const y2 = b.y + H / 2;
    lines.append(s("path", { class: `edge tone-${e.tone || "plain"}${e.inferred ? " inferred" : ""}`, "data-from": e.from, "data-to": e.to, d: curve(x1, y1, x2, y2) },
      e.label ? s("title", {}, e.label) : null));
    links.push([e.from, e.to]);
  }
  const root = s("svg", { class: "graph flow", viewBox: `0 0 ${round(width)} ${round(height)}`, width: round(width), height: round(height), role: "group", "aria-label": label }, lines, titles, nodes);
  trace(root, links);
  return root;
}

// A row of horizontal bars measured against one total, with the figure written on each bar's row.
//   rows: [{ label, value, of, tone, note }]
export function bars({ rows, label }) {
  // The label column is as wide as the longest label, so a measure's name is never cut (F53).
  const LABEL_W = Math.max(190, Math.round(Math.max(...rows.map((row) => says(row.label).length), 0) * 7.4) + 20);
  const BAR_W = 260, ROW_H = 30, PAD = 8, NOTE_W = 230;
  const width = LABEL_W + BAR_W + NOTE_W + PAD * 2;
  const height = rows.length * ROW_H + PAD * 2;
  const root = s("svg", { class: "graph bars", viewBox: `0 0 ${width} ${height}`, width, height, role: "group", "aria-label": label });
  rows.forEach((row, i) => {
    const y = PAD + i * ROW_H;
    const share = row.of > 0 ? Math.max(0, Math.min(1, row.value / row.of)) : 0;
    root.append(s("g", { class: `bar tone-${row.tone || "plain"}` },
      s("text", { class: "bar-label", x: PAD, y: y + 19 }, row.label),
      s("rect", { class: "bar-track", x: LABEL_W, y: y + 8, width: BAR_W, height: 12, rx: 6 }),
      share > 0 ? s("rect", { class: "bar-fill", x: LABEL_W, y: y + 8, width: round(Math.max(6, BAR_W * share)), height: 12, rx: 6 }) : null,
      s("text", { class: "bar-note", x: LABEL_W + BAR_W + 12, y: y + 19 }, clip(row.note || `${row.value} of ${row.of}`, 34))));
  });
  return root;
}

// A time axis: one tick a day between two moments, a line for now, and a flag for each due time.
//   flags: [{ at, label, tone, hollow }]   times are ISO strings; a flag outside the span is left to the caller's list
export function axis({ from, to, now, flags, label, offset = 0 }) {
  const PAD = 24, WIDTH = 760, ROW_H = 22, TOP = 34;
  const start = Date.parse(from), end = Date.parse(to);
  const span = Math.max(1, end - start);
  const x = (stamp) => round(PAD + ((Date.parse(stamp) - start) / span) * (WIDTH - PAD * 2));
  const shown = flags.filter((f) => Date.parse(f.at) >= start && Date.parse(f.at) <= end);
  const height = TOP + Math.max(1, shown.length) * ROW_H + 16;
  const root = s("svg", { class: "graph axis", viewBox: `0 0 ${WIDTH} ${height}`, width: WIDTH, height, role: "group", "aria-label": label });
  root.append(s("line", { class: "axis-line", x1: PAD, y1: TOP, x2: WIDTH - PAD, y2: TOP }));
  const DAY = 86400000;
  // A day begins at midnight in the page's zone, which is `offset` milliseconds after midnight UTC.
  for (let t = Math.ceil((start - offset) / DAY) * DAY; t + offset <= end; t += DAY) {
    const at = new Date(t);
    const tx = x(new Date(t + offset).toISOString());
    root.append(s("line", { class: "axis-tick", x1: tx, y1: TOP - 4, x2: tx, y2: TOP + 4 }),
      s("text", { class: "axis-day", x: tx, y: TOP - 10, "text-anchor": "middle" }, String(at.getUTCDate())));
  }
  if (now && Date.parse(now) >= start && Date.parse(now) <= end) {
    root.append(s("line", { class: "axis-now", x1: x(now), y1: 6, x2: x(now), y2: height - 6 }),
      s("text", { class: "axis-now-label", x: x(now) + 4, y: 14 }, "Now"));
  }
  shown.forEach((flag, i) => {
    const fx = x(flag.at), fy = TOP + 14 + i * ROW_H;
    const left = fx > WIDTH * 0.6;
    root.append(s("g", { class: `axis-flag tone-${flag.tone || "plain"}${flag.hollow ? " hollow" : ""}` },
      s("title", {}, flag.label),
      s("line", { class: "axis-stem", x1: fx, y1: TOP, x2: fx, y2: fy }),
      s("rect", { class: "axis-mark", x: fx - 5, y: fy - 5, width: 10, height: 10, rx: 2 }),
      s("text", { class: "axis-text", x: left ? fx - 10 : fx + 10, y: fy + 4, "text-anchor": left ? "end" : "start" }, clip(flag.label, 64))));
  });
  return root;
}

// Line icons for the navigation: a few strokes each, drawn here so that nothing is fetched.
const ICONS = {
  today: ["M4 6h12", "M4 10h12", "M4 14h8"],
  inventory: ["M10 3l7 4-7 4-7-4z", "M3 11l7 4 7-4", "M3 14.5l7 4 7-4"],
  requests: ["M3 5h14v10H3z", "M3 11h4l1 2h4l1-2h4"],
  reports: ["M5 3h7l4 4v10H5z", "M12 3v4h4", "M8 11h5", "M8 14h5"],
  add: ["M10 4v12", "M4 10h12"],
  groups: ["M3 4h6v6H3z", "M11 4h6v6h-6z", "M7 12h6v5H7z"],
  settings: ["M4 6h8", "M15 6h1", "M4 14h1", "M8 14h8", "M13.5 4.5v3", "M6.5 12.5v3"],
  shortcut: ["M5 10h10", "M11 6l4 4-4 4"],
  map: ["M5 6h0", "M15 5h0", "M15 15h0", "M5 6l10-1", "M5 6l10 9"],
};
export function icon(name) {
  return s("svg", { class: "nav-icon", viewBox: "0 0 20 20", width: 18, height: 18, "aria-hidden": "true", focusable: "false" },
    (ICONS[name] || ICONS.shortcut).map((d) => s("path", { d })));
}
