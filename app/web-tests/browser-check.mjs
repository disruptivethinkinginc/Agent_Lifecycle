// Usage: node browser-check.mjs <base URL of a running local server> <path to Chrome or Chromium> [dg03|dg04|dg05|dg01c|dg02c-routes|dg02c]
//
// With no third argument it walks the sample workspaces and then a local operator's first workspace.
// With "dg03" it continues in that operator's workspace, which the caller has meanwhile put on the
// Professional plan and given a reviewer: ownership, the retirement contract, access requests and the
// review of new access. With "dg04" it goes on, once the caller has registered two more assets there: a
// quarantine is previewed, drafted and confirmed, readings are imported from a file, and the case is read
// back on Today, on the passport and as a reviewer. With "dg05" the same asset is retired: previewed, drafted,
// approved by the reviewer, handed off, and read from receipts imported as files until it is retired within its
// checked scope with one item still recoverable. With "dg01c" it reads the regulated sample as its four roles:
// the compliance officer's population, sample and one trace, IT's neutral restriction and counsel's matter.
//
// Drives the real console in a real headless browser over the DevTools protocol and prints what it
// saw as JSON. It uses a throwaway profile, resolves no host except loopback, and installs nothing.
// The acceptance tests read the JSON; this script decides nothing itself.
import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [base, chrome, phase = "main"] = process.argv.slice(2);
if (!base || !/^http:\/\/127\.0\.0\.1:\d+$/.test(base) || !chrome) {
  console.error("Give a loopback base URL and the path to Chrome, for example http://127.0.0.1:8017 /path/to/chrome");
  process.exit(2);
}

const CANARY = "ZX-CANARY-7731";
const work = mkdtempSync(join(tmpdir(), "deputyguard-browser-"));
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const sample = (name) => readFileSync(new URL(`../samples/${name}`, import.meta.url), "utf8");

const files = {
  hostile: ["Device ID,Application,Publisher,Version,Department,Status,Notes",
    `FIN-02,<img src=x onerror="window.__ran=1">,${CANARY} Ltd,1.0,Tax,reporting,private note ${CANARY}`,
    "FIN-03,ChatGPT,OpenAI,=HYPERLINK(\"http://example.invalid\"),<script>window.__ran=1</script>,reporting,",
    ",Claude,Anthropic,1.0,Tax,reporting,"].join("\n"),
  blank: "",
  malformed: "colour,shape\nred,square\n",
  stale: ["Application name,Publisher,Device count,Report date", "ChatGPT,OpenAI,17,2026-01-05"].join("\n"),
  // A counts-only application summary, for the screen that takes several lists at once.
  apps: sample("application-summary.csv"),
  // The operator's own files are the samples the README walks through: thirty devices in week one,
  // twenty-three in week two, a changed estate in week three, then people and assets. Week three gets one
  // hostile row added here, and the register names no export date, so the operator is asked for one.
  week1: sample("workspace-1-devices-week-1.csv"),
  week2: sample("workspace-2-devices-week-2.csv"),
  week3: `${sample("workspace-3-devices-week-3.csv")}D-005,<img src=x onerror="window.__ran=1">,Nobody,1.0,<script>window.__ran=1</script>,reporting,2026-12-27\n`,
  roster: sample("workspace-4-staff-roster.csv"),
  register: sample("workspace-5-asset-register.csv"),
  // Three access exports. The second and third carry one hostile resource name, which has to stay text.
  access1: sample("workspace-7-access-week-1.csv"),
  access2: `${sample("workspace-8-access-week-2.csv")}A-1,notes-share,read,"<img src=x onerror=""window.__ran=1"">",store,2026-12-24\n`,
  access3: `${sample("workspace-9-access-week-3.csv")}A-1,notes-share,read,"<img src=x onerror=""window.__ran=1"">",store,2026-12-26\n`,
};
for (const [name, text] of Object.entries(files)) writeFileSync(join(work, `${name}.csv`), text, "utf8");

const browser = spawn(chrome, [
  "--headless=new", "--remote-debugging-port=0", `--user-data-dir=${join(work, "profile")}`, "--no-first-run",
  "--no-default-browser-check", "--disable-extensions", "--disable-background-networking", "--disable-component-update",
  "--disable-sync", "--disable-default-apps", "--metrics-recording-only", "--no-proxy-server",
  // A phase changes the address far faster than a person can. Past 200 changes in ten seconds Chrome holds further ones back.
  "--disable-ipc-flooding-protection",
  "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1", "about:blank",
], { stdio: "ignore" });

let socket;
let nextId = 0;
const pending = new Map();
const requests = [];
const consoleErrors = [];
let session;

function send(method, params = {}, sessionId = session) {
  const id = ++nextId;
  socket.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
  return new Promise((resolve, reject) => pending.set(id, { resolve, reject, method }));
}

async function connect() {
  const portFile = join(work, "profile", "DevToolsActivePort");
  for (let i = 0; i < 200 && !existsSync(portFile); i += 1) await sleep(50);
  const [port, path] = readFileSync(portFile, "utf8").trim().split("\n");
  socket = new WebSocket(`ws://127.0.0.1:${port}${path}`);
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = () => reject(new Error("no DevTools socket")); });
  socket.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (message.id && pending.has(message.id)) {
      const { resolve, reject, method } = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) reject(new Error(`${method}: ${message.error.message}`)); else resolve(message.result);
    } else if (message.method === "Network.requestWillBeSent") {
      const r = message.params.request;
      requests.push({ url: r.url, method: r.method, body: r.postData || "", headers: JSON.stringify(r.headers) });
    } else if (message.method === "Runtime.exceptionThrown") {
      const thrown = message.params.exceptionDetails;
      consoleErrors.push([thrown.text || "exception", thrown.exception && thrown.exception.description, thrown.url, thrown.lineNumber].filter((part) => part !== undefined && part !== null && part !== "").join(" | "));
    } else if (message.method === "Runtime.consoleAPICalled" && message.params.type === "error") {
      consoleErrors.push(message.params.args.map((a) => a.value || a.description || "").join(" "));
    }
  };
  const { targetId } = await send("Target.createTarget", { url: "about:blank" }, null);
  ({ sessionId: session } = await send("Target.attachToTarget", { targetId, flatten: true }, null));
  await Promise.all([send("Page.enable"), send("Network.enable"), send("Runtime.enable"), send("DOM.enable")]);
  // Times are worded in the workspace's zone or, failing that, the browser's. The check pins the browser's, so
  // that what it reads does not depend on where it is run.
  await send("Emulation.setTimezoneOverride", { timezoneId: "UTC" });
}

async function js(expression) {
  const { result, exceptionDetails } = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (exceptionDetails) throw new Error(`page script failed: ${exceptionDetails.text} ${(exceptionDetails.exception || {}).description || ""} in ${expression.slice(0, 80)}`);
  return result.value;
}

async function until(expression, what, tries = 200) {
  for (let i = 0; i < tries; i += 1) {
    if (await js(`Boolean(${expression})`)) return;
    await sleep(50);
  }
  const shown = await js('(document.getElementById("import-area") || document.getElementById("main") || document.body).textContent.trim().replace(/\\s+/g, " ").slice(-500)').catch(() => "");
  const said = await js('Array.from(document.querySelectorAll("#main [role=status]")).map((e) => e.textContent.trim()).filter(Boolean).join(" | ")').catch(() => "");
  throw new Error(`timed out waiting for ${what}. Screen at ${await js("location.hash").catch(() => "?")} ends: ${shown}`
    + (said ? ` Status lines: ${said}` : "") + (consoleErrors.length ? ` Console: ${consoleErrors.join(" | ").slice(0, 600)}` : ""));
}

async function key(name, code, windowsCode) {
  for (const type of ["keyDown", "keyUp"]) {
    await send("Input.dispatchKeyEvent", { type: type === "keyDown" ? "rawKeyDown" : "keyUp", key: name, code,
      windowsVirtualKeyCode: windowsCode, nativeVirtualKeyCode: windowsCode });
    if (type === "keyDown" && name === "Enter") await send("Input.dispatchKeyEvent", { type: "char", key: name, code, text: "\r", windowsVirtualKeyCode: windowsCode });
  }
}

async function go(hash, ready, what) {
  await js(`(location.hash = ${JSON.stringify(hash)}, true)`);
  await until(ready, what);
}

async function choose(name, selector = "#file") {
  const { root } = await send("DOM.getDocument", { depth: 1 });
  const { nodeId } = await send("DOM.querySelector", { nodeId: root.nodeId, selector });
  await send("DOM.setFileInputFiles", { nodeId, files: [join(work, `${name}.csv`)] });
}

// Follow the console's own links from each starting point and report what every screen showed.
// A few links of each kind are enough: one passport is built by the same code as the next.
const CRAWL_FROM = ["#/", "#/today", "#/inventory/assets", "#/inventory/applications", "#/inventory/owners", "#/inventory/contracts",
  "#/inventory/changes", "#/requests", "#/requests/new", "#/groups", "#/reports", "#/sources", "#/preview", "#/today?as=premium-tech", "#/today?as=north-tech",
  "#/requests?as=north-tech", "#/requests?as=lab-tech",
  "#/inventory/assets?as=north-tech", "#/today?as=lab-tech", "#/inventory/assets?as=lab-tech", "#/sources?as=lab-tech",
  "#/groups?as=lab-tech", "#/reports?as=lab-tech",
  "#/add", "#/brief", "#/workspaces", "#/inventory/map", "#/today?as=ins-cco", "#/today?as=ins-counsel", "#/today?as=ins-audit"];
// The sample crawl stays in the sample workspaces. A local operator's screens are driven separately below.
const OPERATOR_LINK = /[?&]as=operator/;
// The crawl follows every link inside a screen. Screens that exist once per record are sampled, not exhausted.
const PER_KIND = { asset: 8, owners: 4, product: 3, evidence: 3, quarantine: 2, destruction: 3, retirement: 3, incident: 2, exam: 2,
  decision: 2, matter: 2, sample: 2, exception: 2, report: 2, requests: 4 };
// The people package's screens exist once per workspace and are linked from every sample's Settings and Today.
Object.assign(PER_KIND, { people: 2, log: 2, pilot: 2, leaving: 2, trend: 2, brief: 3 });
// A section's pages exist once per workspace too, and every page of a section links to all of its tabs. Twice the
// number of tabs takes each tab at least once.
Object.assign(PER_KIND, { cases: 18, obligations: 6, assurance: 10, reports: 10, settings: 14, workbench: 4 });

// A sample shows what a role could do as a shut control: it is marked as off, looks it, and points at the one reason
// and the way forward at the top of the page. Any other control marked as off is a dead one.
const NOT_SHUT = '[aria-disabled]:not([aria-describedby="demo-reason"])';

async function crawl(from = CRAWL_FROM, perKind = PER_KIND) {
  const report = { visited: 0, kinds: {}, unavailable: [], untitled: [], dead_controls: [], buttons: [] };
  const seen = new Set();
  const taken = {};
  const queue = [...from];
  while (queue.length && report.visited < 600) {
    const hash = queue.shift();
    if (seen.has(hash)) continue;
    seen.add(hash);
    if (await js(`location.hash === ${JSON.stringify(hash)}`)) continue;
    await js(`(window.__before = document.querySelector("#main > *"), location.hash = ${JSON.stringify(hash)}, true)`);
    await until('document.querySelector("#main > *") !== window.__before && document.querySelector("#main h1")', `the screen at ${hash}`);
    const page = await js(`(() => { const main = document.getElementById("main");
      const text = (el) => el.textContent.trim().replace(/\\s+/g, " ");
      return { title: text(main.querySelector("h1")), tab: document.title,
        links: Array.from(main.querySelectorAll('a[href^="#/"]')).map((a) => a.getAttribute("href")),
        dead: Array.from(main.querySelectorAll('button[disabled], ${NOT_SHUT}, a:not([href]), a[href="#"], a[href=""]')).map(text),
        buttons: Array.from(main.querySelectorAll("button:not([aria-disabled])")).map((b) => text(b).replace(/ \\(\\d+\\)$/, "")) }; })()`);
    report.visited += 1;
    const kind = hash.split("?")[0].split("/").slice(1, 2)[0] || "welcome";
    report.kinds[kind] = (report.kinds[kind] || 0) + 1;
    if (page.title === "Not available") report.unavailable.push(hash);
    if (!page.title || !page.tab.endsWith("DeputyGuard")) report.untitled.push(hash);
    for (const label of page.dead) report.dead_controls.push(`${hash}: ${label}`);
    for (const label of page.buttons) if (!report.buttons.includes(label)) report.buttons.push(label);
    for (const next of page.links) {
      const group = next.split("?")[0].split("/")[1];
      if (seen.has(next) || queue.includes(next) || OPERATOR_LINK.test(next)) continue;
      if (group in perKind) {
        if ((taken[group] || 0) >= perKind[group]) continue;
        taken[group] = (taken[group] || 0) + 1;
      }
      queue.push(next);
    }
  }
  report.left_unvisited = queue.length;
  return report;
}

const DEPARTURE = 'a.q-next[href^="#/owners/"]';
const rect = (selector) => `(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (!el) return null;
  const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
  return { text: el.textContent.trim().replace(/\\s+/g, " "), visible: r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none",
    inside_viewport: r.left >= -1 && r.right <= innerWidth + 1 }; })()`;

const textOf = (selector) => `(() => { const el = document.querySelector(${JSON.stringify(selector)});
  return el ? el.textContent.trim().replace(/\\s+/g, " ") : null; })()`;
const click = (selector) => js(`(document.querySelector(${JSON.stringify(selector)}).click(), true)`);

// Choose a file on the preview screen, wait for its preview, then press Import.
async function importFile(name, expect) {
  await go("#/preview?as=operator", 'document.getElementById("file")', "the import screen");
  await js('(document.getElementById("clear-preview").hidden || document.getElementById("clear-preview").click(), true)');
  const mark = requests.length;
  await choose(name);
  await until('document.getElementById("import-file")', `the import offer for ${name}`);
  await sleep(200);
  const before = requests.slice(mark).map((r) => `${r.method} ${r.url.slice(base.length)}`);
  await click("#import-file");
  await until(expect, `the outcome of importing ${name}`);
  return before;
}

// A local operator: create a workspace, import above the Free limit by explicit choice, then use it.
async function operator() {
  const op = { dead_controls: [] };
  const mark = requests.filter((r) => r.method !== "GET").length;
  const scan = async () => {
    const dead = await js(`Array.from(document.querySelectorAll('#main button[disabled], #main ${NOT_SHUT}, #main a:not([href]), #main a[href="#"], #main a[href=""]')).map((e) => location.hash + ": " + e.textContent.trim())`);
    op.dead_controls.push(...dead);
  };
  const controls = (selector) => js(`Array.from(document.querySelectorAll(${JSON.stringify(`${selector} button, ${selector} input, ${selector} select`)})).map((e) => e.id || e.textContent.trim())`);
  const api = (path) => js(`fetch(${JSON.stringify(path)}, { headers: { Authorization: "Bearer local-fixture-operator" } }).then((r) => r.json())`);

  await go("#/today?as=operator", 'document.getElementById("create-workspace")', "the create-workspace screen");
  op.first_screen = await js(textOf("#main h1"));
  await scan();
  await js('(document.getElementById("new-workspace-name").value = "Hale & Co", true)');
  await click("#create-workspace");
  await until('document.getElementById("workspace-name").textContent.trim() === "Hale & Co"', "the new workspace");
  op.workspace = { label: await js(textOf("#workspace-name")), plan: (await js(textOf("#workspace-plan"))).replace(/^· /, "") };
  op.notice = { tag: await js(textOf("#notice-tag")), text: await js(textOf("#notice-text")) };
  await scan();

  // Thirty devices on a plan that covers twenty-five: refused with totals, then imported by explicit choice.
  op.requests_between_choosing_and_importing = await importFile("week1", 'document.getElementById("subset-chooser")');
  const stored = (await api("/v1/findings")).summary.devices_managed;
  op.over_limit = {
    in_file: Number(await js('document.getElementById("subset-chooser").getAttribute("data-in-file")')),
    limit: Number(await js('document.getElementById("subset-chooser").getAttribute("data-limit")')),
    stored: stored === null ? 0 : stored,
    import_offered_before_choice: await js('!document.getElementById("import-subset").hidden'),
    ticked_at_first: await js('document.querySelectorAll("#subset-chooser input:checked").length'),
  };
  await js('(Array.from(document.querySelectorAll("#subset-chooser input")).slice(0, 25).forEach((b) => b.click()), true)');
  await until('!document.getElementById("import-subset").hidden', "the import of the chosen devices to be offered");
  await scan();
  await click("#import-subset");
  await until('document.querySelector("#import-result a.next")', "the import result");
  op.imported = await js(textOf("#import-result"));
  await importFile("week1", 'document.getElementById("subset-chooser")');
  await js('(Array.from(document.querySelectorAll("#subset-chooser input")).slice(0, 25).forEach((b) => b.checked || b.click()), true)');
  await until('!document.getElementById("import-subset").hidden', "the same choice again");
  await click("#import-subset");
  await until('document.querySelector("#import-result a.next")', "the replay result");
  op.replay = await js(textOf("#import-result"));

  await go("#/today?as=operator", 'document.getElementById("coverage")', "Today in the new workspace");
  op.today = { devices: await js(textOf("#devices-listed")), coverage: await js(textOf("#coverage")) };
  await scan();

  // Two more weeks, each inside the limit and so each covering its whole file, then the people and the assets.
  await importFile("week2", 'document.querySelector("#import-result a.next")');
  await importFile("week3", 'document.querySelector("#import-result a.next")');
  await importFile("roster", 'document.querySelector("#import-result a.next")');
  // A file with no export date: the date is asked for, starts no later than the server's own date, and is what is sent.
  await go("#/preview?as=operator", 'document.getElementById("file")', "the import screen");
  await js('(document.getElementById("clear-preview").hidden || document.getElementById("clear-preview").click(), true)');
  await choose("register");
  await until('document.getElementById("export-date")', "the export date question");
  op.undated = { offered: await js('document.getElementById("export-date").value'), latest: await js('document.getElementById("export-date").max') };
  await js(`(() => { const d = document.getElementById("export-date"); d.value = ""; return true; })()`);
  const sentBefore = requests.filter((r) => r.method !== "GET").length;
  await click("#import-file");
  await until('document.querySelector("#import-result .error")', "the refusal to import without a date");
  op.undated.without_a_date = await js(textOf("#import-result"));
  op.undated.sent_without_a_date = requests.filter((r) => r.method !== "GET").length - sentBefore;
  await js(`(() => { const d = document.getElementById("export-date"); d.value = "2026-12-26"; return true; })()`);
  await click("#import-file");
  await until('document.querySelector("#import-result a.next")', "the systems list import");
  op.undated.collected = (await api("/v1/imports")).sources.find((s) => s.source.label === "Systems list").imports[0].collected_at;
  op.hostile = { injected_elements: 0, script_ran: false };

  // Propose an owner for the asset that has none.
  const assets = (await api("/v1/agents?limit=50")).agents;
  const reminder = assets.find((a) => a.key === "A-2").id;
  await go(`#/asset/${reminder}?as=operator`, 'document.getElementById("assign-owner")', "the record with the owner form");
  await scan();
  await js(`(() => { const s = document.getElementById("owner-select");
    s.value = Array.from(s.options).find((o) => o.textContent.startsWith("Ana Ruiz")).value; return true; })()`);
  await click("#assign-owner");
  await until('document.querySelector("#assignment strong")', "the recorded proposal");
  op.owner = { recorded: await js(textOf("#assignment")) };
  await go("#/today?as=operator", 'document.getElementById("awaiting")', "the waiting-on-acceptance section");
  op.owner.on_today = await js(textOf("#awaiting"));
  await scan();

  // What the Free plan does not include is said in words, with nothing to press.
  op.plan_gates = {};
  // Groups became conditions, which every plan has. The old address lands on the table, and what the plan leaves
  // out is a saved view, said in words beside it.
  await go("#/groups?as=operator", 'document.getElementById("save-view-plan")', "the saved-view plan notice, from the old Groups address");
  op.plan_gates.groups = { text: await js(textOf("#save-view-plan")), controls: await controls("#save-view-plan") };
  await scan();
  await go("#/reports?as=operator", 'document.getElementById("digest")', "the digest plan notice");
  op.plan_gates.digest = { text: await js(textOf("#digest")), controls: await controls("#digest") };
  await scan();

  // Compare the two device imports.
  await go("#/inventory/changes?as=operator", 'document.getElementById("compare")', "the comparison card");
  await js(`(() => { const s = document.getElementById("compare-source");
    s.value = Array.from(s.options).find((o) => o.textContent.startsWith("Device software")).value; return true; })()`);
  await click("#compare");
  await until('document.getElementById("compare-output").textContent.trim().length > 0', "the comparison");
  op.compare = await js(textOf("#compare-output"));
  await scan();
  await go("#/sources?as=operator", 'document.getElementById("plan")', "Settings");
  op.settings = await js(textOf("#plan"));
  await scan();
  for (const hash of ["#/inventory/applications?as=operator", "#/inventory/assets?as=operator", "#/inventory/owners?as=operator"]) {
    await js(`(window.__before = document.querySelector("#main > *"), location.hash = ${JSON.stringify(hash)}, true)`);
    await until('document.querySelector("#main > *") !== window.__before && document.querySelector("#main h1")', `the screen at ${hash}`);
    await scan();
  }
  op.hostile = {
    injected_elements: await js('document.querySelectorAll("#main img, #main script, #main iframe").length'),
    script_ran: await js("Boolean(window.__ran)"),
  };

  // The other local operator sees none of it.
  await go("#/today?as=operator-2", 'document.getElementById("create-workspace")', "the second operator's first screen");
  op.second_operator_first_screen = await js(textOf("#main h1"));
  op.writes = requests.filter((r) => r.method !== "GET").slice(mark).map((r) => `${r.method} ${r.url.slice(base.length)}`);
  return op;
}

// DG-03, in the operator's workspace once it is on the Professional plan and has a reviewer.
async function dg03() {
  await connect();
  const out = { dead_controls: [] };
  const scan = async () => {
    const dead = await js(`Array.from(document.querySelectorAll('#main button[disabled], #main ${NOT_SHUT}, #main a:not([href]), #main a[href="#"], #main a[href=""]')).map((e) => location.hash + ": " + e.textContent.trim())`);
    out.dead_controls.push(...dead);
  };
  const controls = (selector) => js(`Array.from(document.querySelectorAll(${JSON.stringify(`${selector} button, ${selector} input, ${selector} select`)})).map((e) => e.id || e.textContent.trim())`);
  const api = (path, who = "operator") => js(`fetch(${JSON.stringify(path)}, { headers: { Authorization: "Bearer local-fixture-${who}" } }).then((r) => r.json())`);
  const set = (id, value) => js(`(document.getElementById(${JSON.stringify(id)}).value = ${JSON.stringify(value)}, true)`);
  const pick = (id, starts) => js(`(() => { const s = document.getElementById(${JSON.stringify(id)});
    s.value = Array.from(s.options).find((o) => o.textContent.startsWith(${JSON.stringify(starts)})).value; return true; })()`);
  const stateIs = (label) => `(document.getElementById("request-state") || {}).textContent === ${JSON.stringify(label)}`;
  const fresh = async (hash, ready, what) => {
    await js(`(window.__before = document.querySelector("#main > *"), location.hash = ${JSON.stringify(hash)}, true)`);
    await until(`document.querySelector("#main > *") !== window.__before && (${ready})`, what);
  };

  await send("Page.navigate", { url: `${base}/#/today?as=operator` });
  await until('document.querySelector("#main h1") && document.getElementById("workspace-plan").textContent.includes("Professional")', "the operator's workspace on the Professional plan");
  out.nav = await js('Array.from(document.querySelectorAll("#nav a")).map((a) => a.textContent.trim())');
  out.owner = { today_waiting_before: await js(textOf("#awaiting")) };
  await scan();

  const assets = (await api("/v1/agents?limit=50")).agents;
  const reminder = assets.find((a) => a.key === "A-2").id;
  const matcher = assets.find((a) => a.key === "A-1").id;

  // A first access export: the baseline. Then the contract nobody has written yet.
  await importFile("access1", 'document.querySelector("#import-result a.next")');
  await fresh(`#/asset/${reminder}?as=operator`, 'document.getElementById("contract-state")', "the record with its contract");
  out.contract = { before: { state: await js(textOf("#contract-state")), gaps: await js('document.querySelectorAll("#contract-gaps li").length') } };
  await scan();

  // The proposed owner's answer, recorded on their behalf.
  await set("owner-note", "Confirmed by email on 28 December");
  await set("owner-review", "2027-06-30");
  await click("#owner-accept");
  await until('(document.getElementById("assignment") || {textContent: ""}).textContent.includes("Accepted")', "the recorded acceptance");
  out.owner.after = await js(textOf("#assignment"));
  await scan();
  await fresh("#/today?as=operator", 'document.getElementById("coverage")', "Today after the acceptance");
  out.owner.today_waiting_after = await js(textOf("#awaiting"));

  // The retirement contract: answer what a person can, and see the gaps fall.
  await fresh(`#/asset/${reminder}?as=operator`, 'document.getElementById("record-contract")', "the contract form");
  await pick("contract-verifier", "Cy Okoro");
  await set("contract-starts", "schedule");
  await set("contract-runs-as", "svc-timesheets");
  await set("contract-retention", "none_kept");
  const exits = await js('document.querySelectorAll("#contract-form input[id^=exit-]").length');
  for (let i = 0; i < exits; i += 1) await set(`exit-${i}`, "Remove this automation from the access list");
  await click("#record-contract");
  await until('(document.getElementById("contract-state") || {}).textContent !== "Missing"', "the recorded contract");
  out.contract.after = { state: await js(textOf("#contract-state")), gaps: await js('document.querySelectorAll("#contract-gaps li").length') };
  await scan();

  // Draft a request, send it for review, and see that the person who asked cannot decide it.
  const draft = async (purpose) => {
    await fresh(`#/requests/new?asset=${reminder}&as=operator`, 'document.getElementById("save-draft")', "the request form");
    await scan();
    await set("req-resource", "hr-timesheets");
    await set("req-resource-name", "Timesheet records");
    await click("#req-op-write");
    await set("req-purpose", purpose);
    await set("req-sensitivity", "internal");
    await set("req-expires", "2027-03-31");
    await pick("req-verifier", "Cy Okoro");
    await set("req-exit", "Remove this automation's write grant on the timesheet records");
    await click("#save-draft");
    await until(`location.hash.includes("/requests/req_") && ${stateIs("Draft")}`, "the saved draft");
    return js('location.hash.split("?")[0].split("/").pop()');
  };
  await fresh("#/requests?as=operator", 'document.getElementById("new-request")', "the Requests screen");
  await scan();
  const first = await draft("Mark a timesheet as reminded");
  out.draft = { state: await js(textOf("#request-state")), decide_controls: await controls("#decide") };
  out.columns = await js('Array.from(document.querySelectorAll("#three h3")).map((e) => e.textContent.trim())');
  await scan();
  await click("#submit-request");
  await until(stateIs("Waiting for a decision"), "the request in review");
  out.submitted = { state: await js(textOf("#request-state")) };
  out.own_request = { technician_can_decide: (await controls("#decide")).length > 0 || (await api(`/v1/access-requests/${first}`)).can.decide };
  await scan();

  // A second export lists a way to send outside the company that nobody asked for. The pending request is dead.
  await importFile("access2", 'document.querySelector("#import-result a.next")');
  await fresh(`#/requests/${first}?as=operator`, 'document.getElementById("request-state")', "the request after the change");
  out.invalidated = { state: await js(textOf("#request-state")), text: await js(textOf("#invalidated")) };
  await scan();
  await fresh(`#/requests/${first}?as=reviewer`, 'document.getElementById("request-state")', "the invalidated request as the reviewer");
  out.invalidated.decide_controls_for_reviewer = await controls("#decide");
  await scan();

  // The new access itself: the technician asks someone to review it, and it waits on Today.
  await fresh(`#/asset/${reminder}?as=operator`, 'document.getElementById("refer-change")', "the change review card");
  await scan();
  await pick("refer-to", "Cy Okoro");
  await set("route-note", "Asked whether the reminder should email people outside");
  await click("#refer-change");
  await until('document.getElementById("main").textContent.includes("Referred, not yet decided")', "the recorded referral");
  await fresh("#/today?as=operator", 'document.getElementById("coverage")', "Today with the referral");
  out.change = { routed: await js(textOf("#reviewing")) };
  await scan();

  // Asked again, with the new access now in front of the reviewer, and decided by someone else.
  const second = await draft('<img src=x onerror="window.__ran=1"> Mark a timesheet as reminded');
  await click("#submit-request");
  await until(stateIs("Waiting for a decision"), "the second request in review");
  await fresh(`#/requests/${second}?as=reviewer`, 'document.getElementById("approve-request")', "the reviewer's decision controls");
  await scan();
  await click("#approve-request");
  await until(stateIs("Approved"), "the approval");
  out.approved = { state: await js(textOf("#request-state")), actual: await js(textOf("#actual-statement")), approved_by: await js(textOf("#approved-by")) };
  await scan();

  // Only a source's own listing puts it in place.
  await importFile("access3", 'document.querySelector("#import-result a.next")');
  await fresh(`#/requests/${second}?as=operator`, 'document.getElementById("actual-statement")', "the request once a source lists the access");
  out.in_place = { actual: await js(textOf("#actual-statement")) };
  await scan();

  // The screens that now carry imported and typed strings, hostile ones included.
  for (const hash of [`#/asset/${matcher}?as=operator`, "#/inventory/contracts?as=operator", "#/requests?as=operator", `#/requests/${second}?as=reviewer`,
    `#/asset/${reminder}?as=reviewer`, "#/today?as=reviewer"]) {
    await fresh(hash, 'document.querySelector("#main h1")', `the screen at ${hash}`);
    await scan();
  }
  out.hostile = {
    injected_elements: await js('document.querySelectorAll("#main img, #main script, #main iframe").length'),
    script_ran: await js("Boolean(window.__ran)"),
  };

  // On the Free plan the Requests screen says what the plan does not include, with nothing to press.
  await go("#/today?as=operator-2", 'document.getElementById("create-workspace")', "the second operator's first screen");
  await js('(document.getElementById("new-workspace-name").value = "Second & Co", true)');
  await click("#create-workspace");
  await until('document.getElementById("workspace-name").textContent.trim() === "Second & Co"', "the second workspace");
  await fresh("#/requests?as=operator-2", 'document.getElementById("plan-gate")', "the plan notice on Requests");
  out.plan_gate_on_free = { text: await js(textOf("#plan-gate")), controls: await controls("#main") };
  await scan();

  const inline = (r) => r.url.startsWith("data:");
  out.requests_elsewhere = requests.filter((r) => !r.url.startsWith(`${base}/`) && r.url !== "about:blank" && !inline(r)).map((r) => r.url);
  out.writes = requests.filter((r) => r.method !== "GET").map((r) => `${r.method} ${r.url.slice(base.length).split("?")[0].replace(/[a-z]+_[0-9a-f]{20}/g, "{id}")}`);
  out.console_errors = consoleErrors;
  return out;
}

// DG-04: one quarantine case, from the preview to a partial result read from an imported file.
async function dg04() {
  await connect();
  const out = { dead_controls: [] };
  const scan = async () => {
    const dead = await js(`Array.from(document.querySelectorAll('#main button[disabled], #main ${NOT_SHUT}, #main a:not([href]), #main a[href="#"], #main a[href=""]')).map((e) => location.hash + ": " + e.textContent.trim())`);
    out.dead_controls.push(...dead);
  };
  const api = (path, who = "operator") => js(`fetch(${JSON.stringify(path)}, { headers: { Authorization: "Bearer local-fixture-${who}" } }).then((r) => r.json())`);
  const set = (id, value) => js(`(document.getElementById(${JSON.stringify(id)}).value = ${JSON.stringify(value)}, true)`);
  const texts = (selector) => js(`Array.from(document.querySelectorAll(${JSON.stringify(selector)})).map((e) => e.textContent.trim().replace(/\\s+/g, " "))`);
  const taskControls = () => js('document.querySelectorAll("#main .task-control").length');
  const stateIs = (label) => `(document.getElementById("case-state") || {}).textContent === ${JSON.stringify(label)}`;
  const fresh = async (hash, ready, what) => {
    await js(`(window.__before = document.querySelector("#main > *"), location.hash = ${JSON.stringify(hash)}, true)`);
    await until(`document.querySelector("#main > *") !== window.__before && (${ready})`, what);
  };

  await send("Page.navigate", { url: `${base}/#/today?as=operator` });
  await until('document.querySelector("#main h1") && document.getElementById("workspace-plan").textContent.includes("Professional")', "the operator's workspace");
  const assistant = (await api("/v1/agents?limit=50")).agents.find((a) => a.display_name === "Invoice assistant").id;

  // The passport leads to a preview. Nothing on it is called Destroy.
  await fresh(`#/asset/${assistant}?as=operator`, 'document.getElementById("preview-quarantine")', "the record with its way to a preview");
  out.primary_actions = await texts("#main a.next, #main button.primary");
  await scan();
  await click("#preview-quarantine");
  await until('document.getElementById("preview-panels") && document.getElementById("case-form")', "the quarantine preview");
  out.preview = { panels: await texts("#preview-panels h3"), affected: await js(textOf("#preview-affected")) };
  await scan();

  // A draft hands nothing off. Confirming it offers one hand-off for each check.
  await set("case-reason", "Its owner is leaving and nobody has accepted it");
  await click("#save-case");
  await until(stateIs("Draft"), "the draft case");
  const caseId = (await js("location.hash")).match(/qtn_[0-9a-f]{20}/)[0];
  out.draft = { state: await js(textOf("#case-state")), task_controls: await taskControls() };
  await scan();
  await click("#confirm-plan");
  await until(stateIs("Open"), "the confirmed case");
  out.open = { state: await js(textOf("#case-state")), task_controls: await taskControls() };
  await scan();

  // Handing a check to its administrator is recorded and confirms nothing.
  await click("#record-C1");
  await until('document.querySelector("#task-C1 option[value=acknowledged]")', "the recorded hand-off");
  out.handoff = { headline: await js(textOf("#case-headline")) };

  // Readings arrive as a file: five systems report their own check. One row names a source that governs
  // nothing and carries markup, which has to stay text and count for nothing.
  const opened = await api(`/v1/quarantines/${caseId}`);
  const lines = ["Check,Source,Result,Occurred at,Collected at"];
  for (const check of opened.checks) {
    if (check.residual_minutes || check.key.startsWith("survivor:")) continue;
    lines.push(`${check.ref},${check.authority},${check.desired},${opened.as_of},${opened.as_of}`);
  }
  const waiting = opened.checks.find((check) => check.residual_minutes);
  lines.push(`${waiting.ref},"<img src=x onerror=""window.__ran=1"">",${waiting.desired},${opened.as_of},${opened.as_of}`);
  writeFileSync(join(work, "readings.csv"), `${lines.join("\n")}\n`, "utf8");
  await choose("readings", "#readings-file");
  await until('document.getElementById("import-readings")', "the reports preview");
  await click("#import-readings");
  await until('(document.getElementById("case-headline") || {}).textContent !== ' + JSON.stringify(out.handoff.headline), "the case after the reports");
  out.partial = { headline: await js(textOf("#case-headline")), still_open: await texts("#still-open li strong"), badges: await texts("#main .tag"),
    note: await js(textOf("#case-note")), not_counted: await js('Array.from(document.querySelectorAll("#main .tag")).filter((e) => e.textContent === "Not accepted").length') };
  await scan();
  out.hostile = {
    injected_elements: await js('document.querySelectorAll("#main img, #main script, #main iframe").length'),
    script_ran: await js("Boolean(window.__ran)"),
  };

  // The case is on Today, on the passport and under Requests.
  await fresh("#/today?as=operator", 'document.querySelector("#main h1")', "Today with the case");
  out.today = { listed: await js(`Boolean(document.getElementById("quarantine-cases")) && document.getElementById("main").textContent.includes(${JSON.stringify(opened.number)})`) };
  await scan();
  await fresh(`#/asset/${assistant}?as=operator`, 'document.querySelector("#main h1")', "the record with the case");
  out.passport = { case_link: await js('Boolean(document.querySelector("#case-link[href*=quarantine]"))') };
  await scan();
  await fresh("#/requests?as=operator", 'document.getElementById("cases")', "Requests with the case");
  out.requests = { listed: await js(`document.getElementById("main").textContent.includes(${JSON.stringify(opened.number)})`) };
  await scan();

  // A reviewer reads the same case and is offered nothing to record on it.
  await fresh(`#/quarantine/${caseId}?as=reviewer`, 'document.getElementById("case-headline")', "the case as a reviewer");
  out.reviewer = { headline: await js(textOf("#case-headline")),
    controls: await js('Array.from(document.querySelectorAll("#main button, #main input, #main select")).map((e) => e.textContent.trim() || e.id)') };
  await scan();

  // A sample sign-in reads a preview of its own workspace, and nothing on the screen can be pressed.
  const invoice = (await api("/v1/agents?limit=200", "acct-tech")).agents.find((a) => a.key === "INV-02").id;
  const mark = requests.length;
  await fresh(`#/quarantine/new/${invoice}`, 'document.getElementById("preview-panels")', "the preview for a sample sign-in");
  out.sample = { panels: await texts("#preview-panels h3"), buttons: await texts("#main button:not([aria-disabled])"),
    posts: requests.slice(mark).filter((r) => r.method !== "GET").length };
  await scan();

  const inline = (r) => r.url.startsWith("data:") || r.url.startsWith("blob:");
  out.requests_elsewhere = requests.filter((r) => !r.url.startsWith(`${base}/`) && r.url !== "about:blank" && !inline(r)).map((r) => r.url);
  out.writes = requests.filter((r) => r.method !== "GET").map((r) => `${r.method} ${r.url.slice(base.length).split("?")[0].replace(/[a-z]+_[0-9a-f]{20}/g, "{id}")}`);
  out.console_errors = consoleErrors;
  return out;
}

async function run() {
  await connect();
  const out = {};

  // First visit, then Today.
  await send("Page.navigate", { url: `${base}/` });
  await until('document.querySelector("#main h1")', "the first screen");
  out.first_visit = await js('document.querySelector("#main h1").textContent');
  await until('document.querySelector(".brand-lockup").complete', "the lockup");
  out.brand = await js(`(() => { const img = document.querySelector(".brand-lockup");
    return { lockup_drawn: img.naturalWidth > 0, name: img.alt, height: Math.round(img.getBoundingClientRect().height),
      tab_icon: document.querySelector('link[rel="icon"]').getAttribute("href") }; })()`);
  await go("#/today", `document.querySelector(${JSON.stringify(DEPARTURE)})`, "the departure item on Today");
  out.workspace_label = await js('document.getElementById("workspace-name").textContent.trim()');

  // Keyboard: reach the departure link with Tab alone, open it with Enter, leave with Escape.
  const keyboard = { reached_by_tab: false };
  await js("(document.activeElement && document.activeElement.blur(), document.body.focus(), true)");
  for (let i = 0; i < 120 && !keyboard.reached_by_tab; i += 1) {
    await key("Tab", "Tab", 9);
    keyboard.reached_by_tab = await js(`document.activeElement === document.querySelector(${JSON.stringify(DEPARTURE)})`);
  }
  await key("Enter", "Enter", 13);
  await until('location.hash.startsWith("#/owners/") && document.getElementById("blocker")', "the departure preview");
  keyboard.opened_with_enter = true;
  keyboard.focus_moved_into_preview = await js('document.getElementById("main").contains(document.activeElement)');
  keyboard.close_control = await js('document.getElementById("close-preview").textContent.trim()');
  keyboard.blocker_text = (await js(rect("#blocker"))).text;
  keyboard.next_action_text = (await js(rect("#next-action"))).text;
  keyboard.workspace_label = await js('document.getElementById("workspace-name").textContent.trim()');
  await key("Escape", "Escape", 27);
  await until('location.hash.startsWith("#/workbench") && !document.getElementById("blocker")', "the return to the workbench");
  keyboard.closed_with_escape = true;
  await until(`document.querySelector(${JSON.stringify(DEPARTURE)})`, "Today after closing");
  await sleep(100);
  keyboard.focus_returned_to_link = await js(`document.activeElement === document.querySelector(${JSON.stringify(DEPARTURE)})`);
  out.keyboard = keyboard;

  // Narrow screen.
  await send("Emulation.setDeviceMetricsOverride", { width: 360, height: 740, deviceScaleFactor: 2, mobile: true });
  const href = await js(`document.querySelector(${JSON.stringify(DEPARTURE)}).getAttribute("href")`);
  await go(href, 'document.getElementById("blocker")', "the preview on a narrow screen");
  out.narrow = {
    width: await js("innerWidth"), blocker: await js(rect("#blocker")), next_action: await js(rect("#next-action")),
    page_scrolls_sideways: await js("document.documentElement.scrollWidth > innerWidth + 1"),
  };
  await send("Emulation.clearDeviceMetricsOverride");

  // File preview: nothing may be requested between choosing a file and seeing it.
  await go("#/preview", 'document.getElementById("file")', "the file preview");
  await sleep(300);
  const preview = { messages: {} };
  const shown = 'document.getElementById("preview-output").textContent.trim().length > 0';
  let mark = requests.length;
  await choose("hostile");
  await until(shown, "the preview of the hostile file");
  await sleep(300);
  preview.requests_while_previewing = requests.slice(mark).map((r) => `${r.method} ${r.url}`);
  const text = await js('document.getElementById("preview-output").textContent');
  preview.recognized = text.includes("Device software inventory");
  preview.rows_shown = await js('document.querySelectorAll("#preview-output tbody tr").length');
  preview.hostile = {
    markup_shown_as_text: text.includes("<img src=x") && text.includes("Notes"),
    injected_elements: await js('document.querySelectorAll("#main img, #main script, #main iframe, #main a[href^=\\"http\\"]").length'),
    script_ran: await js("Boolean(window.__ran)"),
  };
  await js('(document.getElementById("clear-preview").click(), true)');
  await sleep(100);
  preview.cleared = await js('document.getElementById("preview-output").textContent.trim() === "" && document.getElementById("file").value === ""');

  for (const name of ["blank", "malformed", "stale"]) {
    mark = requests.length;
    await choose(name);
    await until(shown, `the message for the ${name} file`);
    preview.messages[name] = await js(`Array.from(document.querySelectorAll("#preview-output .error, #preview-output .warning")).map((e) => e.textContent.trim().replace(/\\s+/g, " ")).join(" | ")`);
    preview.requests_while_previewing.push(...requests.slice(mark).map((r) => `${r.method} ${r.url}`));
    await js('(document.getElementById("clear-preview").click(), true)');
    await sleep(50);
  }
  out.preview = preview;

  out.crawl = await crawl();
  out.sample_notice = { tag: await js(textOf("#notice-tag")), text: await js(textOf("#notice-text")) };
  const writes = () => requests.filter((r) => r.method !== "GET").map((r) => `${r.method} ${r.url.slice(base.length)}`);
  out.writes_in_sample = writes();          // everything above was done as a sample sign-in

  out.operator = await operator();

  out.requests = requests.length;
  // A data: URL carries its content inline and reaches no server. Chrome's own date field draws its calendar
  // icon from one. They are counted apart so that anything else not on this origin still fails the check.
  const inline = (r) => r.url.startsWith("data:");
  out.inline_resources = requests.filter(inline).length;
  out.requests_elsewhere = requests.filter((r) => !r.url.startsWith(`${base}/`) && r.url !== "about:blank" && !inline(r)).map((r) => r.url);
  out.writes = writes();
  out.canary_in_any_request = requests.some((r) => (r.url + r.body + r.headers).includes(CANARY));
  out.console_errors = consoleErrors;
  return out;
}

// --- DG-05: a retirement, from preview to a record -------------------------------------------------

async function dg05() {
  await connect();
  const out = { dead_controls: [] };
  const scan = async () => {
    const dead = await js(`Array.from(document.querySelectorAll('#main button[disabled], #main ${NOT_SHUT}, #main a:not([href]), #main a[href="#"], #main a[href=""]')).map((e) => location.hash + ": " + e.textContent.trim())`);
    out.dead_controls.push(...dead);
  };
  const api = (path, who = "operator") => js(`fetch(${JSON.stringify(path)}, { headers: { Authorization: "Bearer local-fixture-${who}" } }).then((r) => r.json())`);
  const set = (id, value) => js(`(document.getElementById(${JSON.stringify(id)}).value = ${JSON.stringify(value)}, true)`);
  const texts = (selector) => js(`Array.from(document.querySelectorAll(${JSON.stringify(selector)})).map((e) => e.textContent.trim().replace(/\\s+/g, " "))`);
  const taskControls = () => js('document.querySelectorAll("#main .task-control").length');
  const checkRows = () => js('document.querySelectorAll("#checks tbody tr").length');
  const decisionIs = (label) => `(document.getElementById("case-state") || {}).textContent === ${JSON.stringify(label)}`;
  const fresh = async (hash, ready, what) => {
    await js(`(window.__before = document.querySelector("#main > *"), location.hash = ${JSON.stringify(hash)}, true)`);
    await until(`document.querySelector("#main > *") !== window.__before && (${ready})`, what);
  };
  // Receipts reach the console as a file, the way an operator would bring them.
  const receipts = async (name, header, lines, ready, what) => {
    writeFileSync(join(work, `${name}.csv`), `${[header, ...lines].join("\n")}\n`, "utf8");
    await js('(window.__before = document.querySelector("#main > *"), true)');
    await choose(name, "#readings-file");
    await until('document.getElementById("import-readings")', `the preview of ${what}`);
    await click("#import-readings");
    await until(`document.querySelector("#main > *") !== window.__before && (${ready})`, what);
  };

  await send("Page.navigate", { url: `${base}/#/today?as=operator` });
  await until('document.querySelector("#main h1") && document.getElementById("workspace-plan").textContent.includes("Professional")', "the operator's workspace");
  const assistant = (await api("/v1/agents?limit=50")).agents.find((a) => a.display_name === "Invoice assistant").id;

  // The passport leads to a preview. Nothing on it is called Destroy.
  await fresh(`#/asset/${assistant}?as=operator`, 'document.getElementById("preview-retirement")', "the record with its way to a retirement preview");
  out.primary_actions = await texts("#main a.next, #main button.primary");
  await scan();
  await click("#preview-retirement");
  await until('document.getElementById("preview-panels") && document.getElementById("case-form")', "the retirement preview");
  out.preview = { panels: await texts("#preview-panels h3") };
  await scan();

  // A draft hands nothing off, and the person who drafted it is not offered its approval.
  await set("case-reason", "Replaced by the finance system's own matching");
  await click("#save-case");
  await until(decisionIs("Draft"), "the draft case");
  const caseId = (await js("location.hash")).match(/ret_[0-9a-f]{20}/)[0];
  out.draft = { decision: await js(textOf("#case-state")), task_controls: await taskControls() };
  await scan();

  // Something no connected source lists is declared, so that it is decided and not forgotten: a backup.
  let opened = await api(`/v1/retirements/${caseId}`);
  const now = opened.as_of;
  await receipts("declared", "Kind,Item,Result,Source,Occurred at,Collected at", [`item,Nightly backup,backup,Backup service,${now},${now}`],
    `document.querySelectorAll("#checks tbody tr").length === ${opened.checks.length + 1}`, "the declared backup");
  out.technician_cannot_approve = !(await js('Boolean(document.getElementById("approve-plan"))'));
  await scan();

  // A reviewer approves the exact plan, and is offered nothing to hand off.
  await fresh(`#/retirement/${caseId}?as=reviewer`, 'document.getElementById("case-headline")', "the case as a reviewer");
  out.reviewer = { approve_offered: await js('Boolean(document.getElementById("approve-plan"))'), task_controls: await taskControls() };
  await scan();
  await click("#approve-plan");
  await until(`!document.getElementById("approve-plan") && document.getElementById("case-headline") && !(${decisionIs("Draft")})`, "the approved plan");
  await scan();

  // Back as the operator: one hand-off for each check, and recording one confirms nothing.
  await fresh(`#/retirement/${caseId}?as=operator`, 'document.querySelector("#main .task-control")', "the approved case as the operator");
  out.approved = { task_controls: await taskControls(), checks: await checkRows() };
  await scan();
  await click("#record-R1");
  await until('document.querySelector("#task-R1 option[value=acknowledged]")', "the recorded hand-off");
  out.handoff = { headline: await js(textOf("#case-headline")) };

  // The first receipts: each system that changes at once reports its own check. One row names a source that
  // governs nothing and carries markup, which has to stay text and count for nothing.
  opened = await api(`/v1/retirements/${caseId}`);
  const header = "Check,Source,Kind,Result,Occurred at,Covers through,Until,Custodian,Basis,Collected at";
  const waiting = opened.checks.filter((check) => check.residual_minutes);
  const later = opened.checks.filter((check) => check.key.startsWith("survivor:") || check.path === "data");
  const first = opened.checks.filter((check) => !waiting.includes(check) && !later.includes(check))
    .map((check) => `${check.ref},${check.authority},state,${check.desired},${now},,,,,${now}`);
  first.push(`${waiting[0].ref},"<img src=x onerror=""window.__ran=1"">",state,${waiting[0].desired},${now},,,,,${now}`);
  await receipts("first", header, first,
    `(document.getElementById("case-headline") || {}).textContent !== ${JSON.stringify(out.handoff.headline)}`, "the case after the first receipts");
  out.partial = { headline: await js(textOf("#case-headline")), still_open: await texts("#still-open li strong"),
    verdicts: await texts("#verdicts li"), badges: await texts("#main .tag") };
  await scan();
  out.hostile = {
    injected_elements: await js('document.querySelectorAll("#main img, #main script, #main iframe").length'),
    script_ran: await js("Boolean(window.__ran)"),
  };

  // The rest: each resource reports past the lifetime of access already handed out, the other service is
  // working, and the backup is still recoverable, with who holds it and when it is looked at again.
  const stopped = new Date(Date.parse(now) - (Math.max(...waiting.map((check) => check.residual_minutes)) + 5) * 60000).toISOString().replace(".000Z", "Z");
  // The backup is recoverable for 19 days, the same date its own system reports on the disposal case.
  const review = new Date(Date.parse(now) + 19 * 86400000).toISOString().slice(0, 10);
  const rest = [];
  for (const check of waiting) {
    rest.push(`${check.ref},${check.change_source},change,issuance stopped,${stopped},,,,,${now}`);
    rest.push(`${check.ref},${check.authority},state,${check.desired},${now},${now},,,,${now}`);
  }
  for (const check of later) {
    if (check.path === "data") {
      rest.push(`${check.ref},${check.authority},state,recoverable,${now},,,,,${now}`);
      rest.push(`${check.ref},${check.authority},residual,Kept by the nightly rotation,${now},,${review},Backup administrator,Backup rotation,${now}`);
    } else {
      rest.push(`${check.ref},${check.authority},state,${check.desired},${now},,,,,${now}`);
    }
  }
  await receipts("rest", header, rest, '(document.getElementById("case-headline") || {}).textContent.startsWith("Retired")', "the retired case");
  out.retired = { headline: await js(textOf("#case-headline")), record: await js('Boolean(document.querySelector("#records .record"))'),
    remains: await texts("#remains-list li"), task_controls: await taskControls() };
  await scan();

  // The case is on Today, on the passport and under Requests.
  await fresh("#/today?as=operator", 'document.querySelector("#main h1")', "Today with the retirement");
  out.today = await js(`Boolean(document.getElementById("retirement-cases")) && document.getElementById("main").textContent.includes(${JSON.stringify(opened.number)})`);
  await scan();
  await fresh(`#/asset/${assistant}?as=operator`, 'document.querySelector("#main h1")', "the record with the retirement");
  out.passport = await js('Boolean(document.querySelector("#retirement-link[href*=retirement]"))');
  await scan();
  await fresh("#/requests?as=operator", 'document.getElementById("retirements")', "Requests with the retirement");
  out.requests = await js(`document.getElementById("main").textContent.includes(${JSON.stringify(opened.number)})`);
  await scan();

  // A sample sign-in reads a preview of its own workspace, and nothing on the screen can be pressed.
  const invoice = (await api("/v1/agents?limit=200", "acct-tech")).agents.find((a) => a.key === "INV-02").id;
  const mark = requests.length;
  await fresh(`#/retirement/new/${invoice}`, 'document.getElementById("preview-panels")', "the retirement preview for a sample sign-in");
  out.sample = { panels: (await texts("#preview-panels h3")).length, buttons: await texts("#main button:not([aria-disabled])"),
    posts: requests.slice(mark).filter((r) => r.method !== "GET").length };
  await scan();

  const inline = (r) => r.url.startsWith("data:") || r.url.startsWith("blob:");
  out.requests_elsewhere = requests.filter((r) => !r.url.startsWith(`${base}/`) && r.url !== "about:blank" && !inline(r)).map((r) => r.url);
  out.writes = requests.filter((r) => r.method !== "GET").map((r) => `${r.method} ${r.url.slice(base.length).split("?")[0].replace(/[a-z]+_[0-9a-f]{20}/g, "{id}")}`);
  out.console_errors = consoleErrors;
  return out;
}

// DG-06. The asset retired in DG-05 has one backup that can still be recovered. Its workspace is on Premium for
// this phase, set on the server's side. A destruction is previewed and drafted, cleared by the reviewer, handed
// off target by target, and read from a receipts file. The backup is still recoverable, so no sample is drawn.
async function dg06() {
  await connect();
  const out = { dead_controls: [], primary_destroy_button: false };
  const scan = async () => {
    const dead = await js(`Array.from(document.querySelectorAll('#main button[disabled], #main ${NOT_SHUT}, #main a:not([href]), #main a[href="#"], #main a[href=""]')).map((e) => location.hash + ": " + e.textContent.trim())`);
    out.dead_controls.push(...dead);
    // Nothing that stands out on any of these screens is called Destroy.
    const loud = await js('Array.from(document.querySelectorAll("#main button.primary, #main a.next:not(.quiet)")).map((e) => e.textContent.trim())');
    if (loud.some((label) => /destroy|dispose|delete|purge/i.test(label))) out.primary_destroy_button = true;
  };
  const api = (path, who = "operator") => js(`fetch(${JSON.stringify(path)}, { headers: { Authorization: "Bearer local-fixture-${who}" } }).then((r) => r.json())`);
  const set = (id, value) => js(`(document.getElementById(${JSON.stringify(id)}).value = ${JSON.stringify(value)}, true)`);
  const texts = (selector) => js(`Array.from(document.querySelectorAll(${JSON.stringify(selector)})).map((e) => e.textContent.trim().replace(/\\s+/g, " "))`);
  const headline = () => js(textOf("#case-headline"));
  const fresh = async (hash, ready, what) => {
    await js(`(window.__before = document.querySelector("#main > *"), location.hash = ${JSON.stringify(hash)}, true)`);
    await until(`document.querySelector("#main > *") !== window.__before && (${ready})`, what);
  };

  await send("Page.navigate", { url: `${base}/#/today?as=operator` });
  await until('document.querySelector("#main h1") && document.getElementById("workspace-plan").textContent.includes("Premium")', "the operator's workspace on Premium");
  const retired = (await api("/v1/retirements")).cases.find((c) => c.asset.name === "Invoice assistant");

  // The retirement case leads to the preview, quietly. The preview has four lists and records nothing.
  await fresh(`#/retirement/${retired.id}?as=operator`, 'document.getElementById("preview-destruction")', "the retirement case with its way to a disposal preview");
  await scan();
  await click("#preview-destruction");
  await until('document.getElementById("preview-panels") && document.getElementById("case-form")', "the disposal preview");
  out.lists = await texts("#preview-panels h3");
  out.checkpoint = await js(textOf("#checkpoint strong"));
  await scan();

  // A draft hands nothing off, and whoever asked for it is not offered its clearance or any task.
  await set("case-reason", "The engagement ended and what it left behind is not kept");
  await click("#save-case");
  await until('(document.getElementById("case-state") || {}).textContent === "Draft"', "the draft case");
  const caseId = (await js("location.hash")).match(/dst_[0-9a-f]{20}/)[0];
  out.draft = await headline();
  out.operator_buttons_on_draft = await texts("#main button:not([aria-disabled])");
  await scan();

  // The reviewer clears the exact manifest. That is leave to begin, and the page says so.
  await fresh(`#/destruction/${caseId}?as=reviewer`, 'document.getElementById("clear-manifest")', "the case as the reviewer");
  out.reviewer_task_controls = await js('document.querySelectorAll("#main .task-control").length');
  await scan();
  await click("#clear-manifest");
  await until('!document.getElementById("clear-manifest") && (document.getElementById("case-state") || {}).textContent === "Cleared to begin"', "the cleared disposal list");
  out.cleared = await headline();
  await scan();

  // Back as the operator: one task for each target, recorded for its custodian. Recording one disposes of nothing.
  await fresh(`#/destruction/${caseId}?as=operator`, 'document.querySelector("#main .task-control")', "the cleared case as the operator");
  out.task_controls = await js('document.querySelectorAll("#main .task-control").length');
  await scan();
  for (let left = out.task_controls; left > 0; left -= 1) {
    await js('(document.querySelector("#main .task-control").click(), true)');
    await until(`document.querySelectorAll("#main .task-control").length === ${left - 1}`, "a recorded task");
  }
  out.after_tasks = await headline();
  await scan();

  // The receipts, as a file. Every system reports its own target gone, except the archive: the backup is isolated
  // and can be restored for 19 more days. The service that shares the account is read last.
  const opened = await api(`/v1/destructions/${caseId}`);
  const now = opened.as_of;
  const until19 = new Date(Date.parse(now) + 19 * 86400000).toISOString().slice(0, 10);
  const quoted = (value) => (value.includes(",") ? `"${value}"` : value);
  const lines = [];
  for (const m of opened.manifest.rows) {
    if (!m.authority || m.class === "preserve" || m.class === "hold") continue;
    const backup = m.kind === "backup";
    lines.push(`${quoted(m.label)},${m.authority},state,${backup ? "isolated" : m.expects},${now},RCP-${m.ref},${backup ? until19 : ""},${now}`);
  }
  for (const m of opened.manifest.rows) {
    if (m.authority && m.class === "preserve") lines.push(`${quoted(m.label)},${m.authority},state,healthy,${now},RCP-${m.ref},,${now}`);
  }
  writeFileSync(join(work, "destruction.csv"), `${["Item,Source,Kind,Result,Occurred at,Reference,Until,Collected at", ...lines].join("\n")}\n`, "utf8");
  await js('(window.__before = document.querySelector("#main > *"), true)');
  await choose("destruction", "#readings-file");
  await until('document.getElementById("import-readings")', "the preview of the receipts");
  await click("#import-readings");
  await until('document.querySelector("#main > *") !== window.__before && (document.getElementById("case-headline") || {}).textContent.startsWith("Disposal pending")', "the case after its receipts");
  out.after_receipts = await headline();
  out.recovery = await texts("#recovery-list li");
  out.sample_withheld = await js('Boolean(document.getElementById("sample-withheld")) && !document.querySelector("#sample .sample")');
  out.withheld = await texts("#sample-withheld li");
  out.operator_sign_offered = await js('Boolean(document.getElementById("sign-off"))');
  await scan();

  // The case is on Today, on the passport and under Requests.
  await fresh("#/today?as=operator", 'document.querySelector("#main h1")', "Today with the disposal case");
  out.today = await js(`Boolean(document.getElementById("destruction-cases")) && document.getElementById("main").textContent.includes(${JSON.stringify(opened.number)})`);
  await scan();
  await fresh(`#/asset/${opened.asset.id}?as=operator`, 'document.querySelector("#main h1")', "the record with the disposal case");
  out.passport = await js('Boolean(document.querySelector("#destruction-link[href*=destruction]"))');
  await scan();
  await fresh("#/requests?as=operator", 'document.getElementById("destructions")', "Requests with the disposal case");
  out.requests = await js(`document.getElementById("main").textContent.includes(${JSON.stringify(opened.number)})`);
  await scan();

  // A sample sign-in reads the four lists of its own workspace, and nothing on the screen can be pressed.
  const invoice = (await api("/v1/agents?limit=200", "acct-tech")).agents.find((a) => a.key === "INV-02").id;
  await fresh(`#/destruction/new/${invoice}`, 'document.getElementById("preview-panels")', "the disposal preview for a sample sign-in");
  out.sample_lists = await texts("#preview-panels h3");
  out.sample_buttons = await texts("#main button:not([aria-disabled])");
  out.sample_blockers = await texts("#blockers li");
  await scan();

  const inline = (r) => r.url.startsWith("data:") || r.url.startsWith("blob:");
  out.requests_elsewhere = requests.filter((r) => !r.url.startsWith(`${base}/`) && r.url !== "about:blank" && !inline(r)).map((r) => r.url);
  out.writes = requests.filter((r) => r.method !== "GET").map((r) => `${r.method} ${r.url.slice(base.length).split("?")[0].replace(/[a-z]+_[0-9a-f]{20}/g, "{id}")}`);
  out.console_errors = consoleErrors;
  return out;
}

// DG-07. Connectors on the Sources screen: one is connected and read, its read stops short and leaves a task; a
// signal export is read; and a scheduler and an access authority give a quarantine case its readings. The scripted
// sources and the case were set up on the server's side: nothing a browser sends says what a source holds.
async function dg07() {
  await connect();
  const out = { dead_controls: [] };
  const scan = async () => {
    const dead = await js(`Array.from(document.querySelectorAll('#main button[disabled], #main ${NOT_SHUT}, #main a:not([href]), #main a[href="#"], #main a[href=""]')).map((e) => location.hash + ": " + e.textContent.trim())`);
    out.dead_controls.push(...dead);
  };
  const api = (path, who = "operator") => js(`fetch(${JSON.stringify(path)}, { headers: { Authorization: "Bearer local-fixture-${who}" } }).then((r) => r.json())`);
  const texts = (selector) => js(`Array.from(document.querySelectorAll(${JSON.stringify(selector)})).map((e) => e.textContent.trim().replace(/\\s+/g, " "))`);
  const stateOf = (key) => js(`((document.getElementById("state-${key}") || {}).textContent || "").trim()`);
  const fresh = async (hash, ready, what) => {
    await js(`(window.__before = document.querySelector("#main > *"), location.hash = ${JSON.stringify(hash)}, true)`);
    await until(`document.querySelector("#main > *") !== window.__before && (${ready})`, what);
  };
  // Press one control on a connector's card and wait for the screen to be drawn again in the state asked for.
  const press = async (id, ready, what) => {
    await js(`(window.__before = document.querySelector("#main > *"), document.getElementById(${JSON.stringify(id)}).click(), true)`);
    await until(`document.querySelector("#main > *") !== window.__before && (${ready})`, what);
  };
  const begins = (key, word) => `((document.getElementById("state-${key}") || {}).textContent || "").trim().startsWith(${JSON.stringify(word)})`;

  await send("Page.navigate", { url: `${base}/#/sources?as=operator` });
  await until('document.getElementById("connector-cards") && document.getElementById("connect-registry_api")', "the connectors on the Sources screen");
  out.cards = await texts("#connector-cards .connector-title");
  out.read_only_tags = await js('document.querySelectorAll("#connector-cards .read-only-tag").length');
  out.before = await stateOf("registry_api");
  await scan();

  // Connecting reads nothing. Reading stops short when a page does not arrive, and says so.
  await press("connect-registry_api", 'document.getElementById("collect-registry_api")', "the registry connected");
  out.after_connect = await stateOf("registry_api");
  await scan();
  await press("collect-registry_api", begins("registry_api", "Incomplete"), "the registry's incomplete read");
  out.after_read = await stateOf("registry_api");
  out.task_on_sources = await js('Array.from(document.querySelectorAll("#source-tasks li")).some((e) => e.textContent.includes("Model registry"))');
  await scan();

  // The signal export reads to the end. What it shows is listed by what each signal shows.
  await press("connect-endpoint_signals", 'document.getElementById("collect-endpoint_signals")', "the signal export connected");
  await press("collect-endpoint_signals", begins("endpoint_signals", "Complete"), "the signal export read to the end");
  out.signals_rows = await js('document.querySelectorAll("#ai-signals tbody tr").length');
  out.signal_tags = await texts("#ai-signals .tag");
  out.workload_rows = await js('document.querySelectorAll("#workload tbody tr").length');
  await scan();

  // The pair that can verify a check. Connecting them reads nothing either.
  for (const key of ["scheduler", "access_authority"]) {
    await press(`connect-${key}`, `document.getElementById("collect-${key}")`, `${key} connected`);
  }
  await scan();

  // The task is on Today, with the way back to the sources.
  await fresh("#/today?as=operator", 'document.querySelector("#main h1")', "Today with the source task");
  out.task_on_today = await js('Boolean(document.getElementById("source-tasks-today")) && document.getElementById("main").textContent.includes("Model registry")');
  await scan();

  // An open quarantine case asks the connected pair for their own readings.
  const open = (await api("/v1/quarantines")).cases.find((c) => c.asset.name === "Invoice matcher");
  await fresh(`#/quarantine/${open.id}?as=operator`, 'document.getElementById("collect-readings")', "the case with its collect control");
  await scan();
  await press("collect-readings", 'document.getElementById("case-note")', "the case after collecting");
  out.case_collected = await js(textOf("#case-note"));
  out.case_headline = await js(textOf("#case-headline"));
  out.case_arrivals = await texts("#main .arrived");
  out.case_verified_checks = (await api(`/v1/quarantines/${open.id}`)).checks.filter((k) => k.state === "verified").length;
  await scan();

  // The checklist is a list of facts about fixtures.
  await fresh("#/sources?as=operator", 'document.getElementById("pilot-checklist")', "the Sources screen again");
  out.checklist_items = await js('document.querySelectorAll("#pilot-checklist li").length');
  out.checklist_shown = await texts("#pilot-checklist .tag");
  await scan();

  // A sample sign-in reads the catalog and is offered nothing to press on it.
  await fresh("#/sources", 'document.getElementById("connector-cards")', "the catalog for a sample sign-in");
  out.sample_cards = await js('document.querySelectorAll("#connector-cards .connector").length');
  out.sample_buttons = await texts("#connector-cards button:not([aria-disabled]), #collect-readings:not([aria-disabled])");
  await scan();

  const inline = (r) => r.url.startsWith("data:") || r.url.startsWith("blob:");
  out.requests_elsewhere = requests.filter((r) => !r.url.startsWith(`${base}/`) && r.url !== "about:blank" && !inline(r)).map((r) => r.url);
  out.writes = requests.filter((r) => r.method !== "GET").map((r) => `${r.method} ${r.url.slice(base.length).split("?")[0].replace(/[a-z]+_[0-9a-f]{20}/g, "{id}").replace(/\/v1\/connectors\/[a-z_]+\//, "/v1/connectors/{id}/")}`);
  out.console_errors = consoleErrors;
  return out;
}

// The regulated sample, read as each of its four roles. Every one of them only reads.
const MATTER_TITLE = "Policyholder complaint 2026-118 (synthetic)";

async function dg01c() {
  await connect();
  const out = {};
  const api = (path, who) => js(`fetch(${JSON.stringify(path)}, { headers: { Authorization: "Bearer local-fixture-${who}" } }).then((r) => r.json())`);
  const texts = (selector) => js(`Array.from(document.querySelectorAll(${JSON.stringify(selector)})).map((e) => e.textContent.trim().replace(/\\s+/g, " "))`);
  const shown = () => js('document.getElementById("main").textContent');
  const fresh = async (hash, ready, what) => {
    await js(`(window.__before = document.querySelector("#main > *"), location.hash = ${JSON.stringify(hash)}, true)`);
    await until(`document.querySelector("#main > *") !== window.__before && (${ready})`, what);
  };
  const follow = async (selector, ready, what) => {
    await js(`(window.__before = document.querySelector("#main > *"), document.querySelector(${JSON.stringify(selector)}).click(), true)`);
    await until(`document.querySelector("#main > *") !== window.__before && (${ready})`, what);
  };

  // The compliance officer: Assurance, the examination, then one decision that cannot be reconstructed.
  const read = [];
  await send("Page.navigate", { url: `${base}/#/assurance?as=ins-cco` });
  await until('document.querySelector(\'#compliance a[href*="/exam/"]\')', "the compliance workspace under Assurance");
  out.workspace_label = await js('document.getElementById("workspace-name").textContent.trim()');
  read.push(await shown());
  await follow('#compliance a[href*="/exam/"]', 'document.getElementById("population-count") && document.getElementById("sample-count")', "the review");
  out.population = await js(textOf("#population-count"));
  out.sample = await js(textOf("#sample-count"));
  out.gaps = await texts("#gap-list li");
  out.registry_gap = await js(textOf("#registry-gap strong"));
  read.push(await shown());
  await js(`(window.__before = document.querySelector("#main > *"), Array.from(document.querySelectorAll("#sample tbody tr"))
    .find((r) => r.textContent.includes("Vendor score revision missing")).querySelector('a[href*="/decision/"]').click(), true)`);
  await until('document.querySelector("#main > *") !== window.__before && document.getElementById("reconstruction")', "the decision trace");
  out.trace = await js(textOf("#reconstruction"));
  out.chain = await texts("#chain .chain-link .chain-head");
  read.push(await shown());
  out.no_percentage = read.every((text) => !/%|percent|compliance score|pass rate|compliant/i.test(text));
  await fresh("#/inventory/aiuse?as=ins-cco", 'document.getElementById("use-outside")', "AI use");
  out.ai_use = { observed: (await texts("#use-observed tbody tr")).length, potential: (await texts("#use-potential tbody tr")).length,
    agents: (await texts("#use-agents tbody tr")).length, outside: await texts("#use-outside li") };
  await fresh("#/sources?as=ins-cco", 'document.getElementById("tools-note")', "the collected sources");
  out.tools_note = (await js(textOf("#tools-note"))).includes("not an agent");

  // IT: the passport of the held asset says that preservation is required, and nothing about why.
  const held = (await api("/v1/agents?limit=200", "ins-it")).agents.find((a) => a.key === "UW-15").id;
  const itRead = [];
  await fresh(`#/asset/${held}?as=ins-it`, 'document.querySelector("#constraints .restriction")', "the disposal restriction on the record");
  out.restriction = await js(textOf("#constraints .restriction strong"));
  itRead.push(await shown());
  for (const hash of ["#/today?as=ins-it", "#/reports?as=ins-it", "#/sources?as=ins-it", "#/requests?as=ins-it"]) {
    await fresh(hash, 'document.querySelector("#main h1")', `the screen at ${hash}`);
    itRead.push(await shown());
  }
  out.it_sees_title = itRead.some((text) => text.includes(MATTER_TITLE) || /complaint/i.test(text));
  out.it_compliance = await js(`Boolean(document.querySelector('#main a[href*="/exam/"], #main a[href*="/matters"]'))`);
  await fresh("#/matters?as=ins-it", 'document.querySelector("#main h1")', "the matter list as IT");
  out.it_matters = await js(textOf("#main h1"));

  // Counsel: Cases leads to the matter, with its title. Holds and matters is one of the types counsel may choose.
  await fresh("#/cases?as=ins-counsel", 'document.querySelector(\'#case-type option[value="holds"]\')', "Cases as counsel");
  await fresh("#/cases/holds?as=ins-counsel", 'document.querySelector("#main .matter")', "the matter list as counsel");
  out.counsel_sees_title = (await shown()).includes(MATTER_TITLE);
  // The auditor reads the examination and is offered no matter.
  await fresh("#/assurance?as=ins-audit", 'document.querySelector(\'#compliance a[href*="/exam/"]\')', "Assurance as the auditor");
  await fresh("#/cases?as=ins-audit", 'document.getElementById("case-type")', "Cases as the auditor");
  out.audit_matters_link = await js(`Boolean(document.querySelector('#case-type option[value="holds"], #main a[href*="/matters"], #main a[href*="/cases/holds"]'))`);

  // Every link these screens offer leads somewhere, and nothing on them can be pressed to change anything.
  const walked = await crawl(["#/today?as=ins-cco", "#/inventory/assets?as=ins-cco", "#/reports?as=ins-cco", "#/sources?as=ins-cco",
    "#/today?as=ins-it", "#/reports?as=ins-it", "#/reports?as=ins-counsel", "#/reports?as=ins-audit",
    "#/assurance?as=ins-cco", "#/assurance?as=ins-audit", "#/cases?as=ins-counsel"],
  { asset: 5, owners: 2, product: 2, evidence: 4, decision: 4, exam: 4, inventory: 8, retirement: 2, quarantine: 2, matter: 2,
    sample: 2, exception: 2 });
  Object.assign(out, { visited: walked.visited, left_unvisited: walked.left_unvisited, unavailable: walked.unavailable,
    dead_controls: walked.dead_controls, buttons: walked.buttons, kinds: walked.kinds });
  const inline = (r) => r.url.startsWith("data:") || r.url.startsWith("blob:");
  out.requests_elsewhere = requests.filter((r) => !r.url.startsWith(`${base}/`) && r.url !== "about:blank" && !inline(r)).map((r) => r.url);
  out.writes = requests.filter((r) => r.method !== "GET").map((r) => `${r.method} ${r.url.slice(base.length).split("?")[0]}`);
  out.console_errors = consoleErrors;
  return out;
}

// DG-02C. "dg02c-routes" is the operator choosing and testing two simulated routes. The caller then removes the
// chat app from the primary conversation, on the server's side, and "dg02c" goes on: counsel opens a matter and
// places a hold, IT reads the neutral block and sees the backup route take the notice, and in a second workspace
// that holds the synthetic insurer's sources a compliance officer and an auditor work an examination.
const HELD_ASSET = "Payroll runner";
const PRACTICE_TITLE = "Supplier dispute 2026-044 (synthetic)";
const SAMPLED = ["UWD-0412", "UWD-0433", "UWD-0458", "UWD-0502", "UWD-0519", "UWD-0544", "UWD-0561", "UWD-0603", "UWD-0625", "UWD-0977", "UWD-0981", "UWD-0990"];

function driver(out) {
  const scan = async () => {
    const dead = await js(`Array.from(document.querySelectorAll('#main button[disabled], #main ${NOT_SHUT}, #main a:not([href]), #main a[href="#"], #main a[href=""]')).map((e) => location.hash + ": " + e.textContent.trim())`);
    out.dead_controls.push(...dead);
  };
  const set = (id, value) => js(`(document.getElementById(${JSON.stringify(id)}).value = ${JSON.stringify(value)}, true)`);
  const pick = (id, starts) => js(`(() => { const s = document.getElementById(${JSON.stringify(id)});
    s.value = Array.from(s.options).find((o) => o.textContent.startsWith(${JSON.stringify(starts)})).value; return true; })()`);
  const press = (id) => js(`(document.getElementById(${JSON.stringify(id)}).click(), true)`);
  const texts = (selector) => js(`Array.from(document.querySelectorAll(${JSON.stringify(selector)})).map((e) => e.textContent.trim().replace(/\\s+/g, " "))`);
  const shown = () => js('document.getElementById("main").textContent');
  const fresh = async (hash, ready, what) => {
    await js(`(window.__before = document.querySelector("#main > *"), location.hash = ${JSON.stringify(hash)}, true)`);
    await until(`document.querySelector("#main > *") !== window.__before && (${ready})`, what);
    await scan();
  };
  // Press a recorder and wait for the screen it draws afterwards.
  const record = async (id, ready, what) => {
    await js(`(window.__before = document.querySelector("#main > *"), document.getElementById(${JSON.stringify(id)}).click(), true)`);
    await until(`document.querySelector("#main > *") !== window.__before && (${ready})`, what);
    await scan();
  };
  const finish = () => {
    const inline = (r) => r.url.startsWith("data:") || r.url.startsWith("blob:");
    out.requests_elsewhere = requests.filter((r) => !r.url.startsWith(`${base}/`) && r.url !== "about:blank" && !inline(r)).map((r) => r.url);
    out.writes = requests.filter((r) => r.method !== "GET").map((r) => `${r.method} ${r.url.slice(base.length).split("?")[0].replace(/[a-z]+_[0-9a-f]{20}/g, "{id}")}`);
    out.console_errors = consoleErrors;
    return out;
  };
  return { scan, set, pick, press, texts, shown, fresh, record, finish };
}

async function dg02cRoutes() {
  await connect();
  const out = { dead_controls: [] };
  const d = driver(out);
  await send("Page.navigate", { url: `${base}/#/sources?as=operator` });
  await until('document.getElementById("notifications-link")', "Settings with the way to notifications");
  await d.fresh("#/notifications?as=operator", 'document.getElementById("routes-save")', "the notification routes");
  out.routes_say = (await d.shown()).includes("sends nothing");
  await d.set("primary-service", "teams");
  await d.set("primary-workspace", "9f3c1a52-7b1e-4a0e-9a55-0c2d6e7f8a91");
  await d.set("primary-conversation", "19:finance-ops@thread.v2");
  await d.set("fallback-service", "slack");
  await d.set("fallback-workspace", "T04DEPUTY01");
  await d.set("fallback-conversation", "C07ONCALL22");
  await d.record("routes-save", 'document.getElementById("primary-test") && document.getElementById("fallback-test")', "the saved routes");
  out.saved = await d.texts("#primary-verified, #fallback-verified");
  await d.record("primary-test", '(document.getElementById("primary-verified") || {}).textContent === "Tested and accepted"', "the primary route's test");
  await d.record("fallback-test", '(document.getElementById("fallback-verified") || {}).textContent === "Tested and accepted"', "the backup route's test");
  out.tested = await d.texts("#primary-verified, #fallback-verified");
  return d.finish();
}

async function dg02c() {
  await connect();
  const out = { dead_controls: [] };
  const d = driver(out);
  const api = (path, who) => js(`fetch(${JSON.stringify(path)}, { headers: { Authorization: "Bearer local-fixture-${who}" } }).then((r) => r.json())`);

  // Counsel: a matter, then a hold on one asset with two custodians.
  await send("Page.navigate", { url: `${base}/#/cases?as=counsel` });
  await until('document.querySelector(\'#case-type option[value="holds"]\')', "Cases as counsel, with holds and matters among its types");
  await d.fresh("#/matters?as=counsel", 'document.getElementById("matter-open")', "the matter list with its form");
  await d.set("matter-title", PRACTICE_TITLE);
  await d.record("matter-open", 'location.hash.includes("/matter/mtr_") && document.getElementById("hold-place")', "the new matter");
  const matterId = (await js("location.hash")).match(/mtr_[0-9a-f]{20}/)[0];
  await d.pick("hold-asset", HELD_ASSET);
  await d.set("hold-items", "Run history, Payroll export");
  await d.set("hold-source-1", "Storage");
  await d.set("hold-custodian-1", "Records team");
  await d.set("hold-source-2", "Search index");
  await d.set("hold-custodian-2", "Vendor: Indexa");
  await d.record("hold-place", 'document.querySelector("#main .hold .hold-state")', "the placed hold");
  out.hold_state = await js(textOf("#main .hold .hold-state"));
  out.bindings = await d.texts("#main .hold .binding-state");
  out.counsel_sees_title = (await d.shown()).includes(PRACTICE_TITLE);

  // IT: the passport says preservation is required and nothing about why. The matter page is not there at all.
  const held = (await api("/v1/agents?limit=200", "operator")).agents.find((a) => a.display_name === HELD_ASSET).id;
  const read = [];
  await d.fresh(`#/asset/${held}?as=operator`, 'document.querySelector("#constraints .restriction")', "the restriction on the record");
  out.it_restriction = await js(textOf("#constraints .restriction strong"));
  read.push(await d.shown());
  await d.fresh("#/notifications?as=operator", 'document.querySelector("#deliveries .attempt")', "the deliveries with their attempts");
  out.route_states = await js(`(() => { const row = Array.from(document.querySelectorAll("#deliveries tbody tr")).find((r) => r.textContent.includes("Preservation required for ${HELD_ASSET}"));
    return row ? Array.from(row.querySelectorAll(".attempt")).map((e) => e.textContent.trim()) : []; })()`);
  read.push(await d.shown());
  // The notice about a hold is folded into the hold's line in the alerts strip: it is not a row of its own.
  await d.fresh("#/today?as=operator", 'document.querySelector("#everyone .attention-state")', "what IT is told of the hold");
  const mine = `Array.from(document.querySelectorAll('#everyone .strip-item')).find((r) => r.textContent.includes("${HELD_ASSET}") && r.textContent.includes("Preservation required"))`;
  out.attention_rows = await js('Array.from(document.querySelectorAll("#queue > li.q-card")).filter((r) => r.textContent.includes("Preservation required")).length');
  out.attention_before = await js(`${mine}.querySelector(".attention-state").textContent.trim()`);
  read.push(await d.shown());
  await js(`(${mine}.querySelector("button").click(), true)`);
  await until(`(${mine} || { querySelector: () => null }).querySelector(".attention-state") && ${mine}.querySelector(".attention-state").textContent.trim().startsWith("Seen by")`, "the notice marked as seen");
  await d.scan();
  out.attention_after = await js(`${mine}.querySelector(".attention-state").textContent.trim()`);
  out.still_restricted = (await api(`/v1/assets/${held}/constraints`, "operator")).blocked;
  for (const hash of ["#/reports?as=operator", "#/requests?as=operator", "#/sources?as=operator"]) {
    await d.fresh(hash, 'document.querySelector("#main h1")', `the screen at ${hash}`);
    read.push(await d.shown());
  }
  out.it_sees_title = read.some((text) => text.includes(PRACTICE_TITLE) || text.includes("2026-044"));
  await d.fresh(`#/matter/${matterId}?as=operator`, 'document.querySelector("#main h1")', "the matter page as IT");
  out.it_matter_page = await js(textOf("#main h1"));

  // The second workspace: a compliance officer opens an examination and an auditor freezes its sample.
  await d.fresh("#/assurance?as=compliance", 'document.getElementById("exam-open")', "Assurance as the compliance officer");
  await d.set("exam-ref", "EX-21");
  await d.set("exam-title", "Underwriting review, practice run");
  await d.set("exam-from", "2026-01-01");
  await d.set("exam-to", "2026-12-31");
  await d.record("exam-open", 'location.hash.includes("/exam/exm_") && document.getElementById("sample-count")', "the new review");
  const examId = (await js("location.hash")).match(/exm_[0-9a-f]{20}/)[0];
  out.sample_before = await js(textOf("#sample-count"));

  await d.fresh(`#/exam/${examId}?as=auditor`, 'document.getElementById("sample-preview")', "the review as the auditor");
  out.auditor_buttons = await d.texts("#main button:not([aria-disabled])");
  await d.set("sample-method", "judgment");
  await d.set("sample-selected", SAMPLED.join(", "));
  await d.set("sample-rationale", "Twelve decisions chosen across outcomes and issuing systems.");
  // A sample is previewed before it is frozen: the confirmation is offered only beside what would be drawn.
  await d.press("sample-preview");
  await until('(() => { const b = document.getElementById("sample-freeze"); return Boolean(b) && !b.closest("[hidden]"); })()', "the preview of the sample");
  await d.record("sample-freeze", 'document.getElementById("snapshot")', "the frozen sample");
  out.snapshot = await js(textOf("#snapshot"));
  out.sample = await js(textOf("#sample-count"));
  await js('(window.__before = document.querySelector("#main > *"), document.getElementById("snapshot").click(), true)');
  await until('document.querySelector("#main > *") !== window.__before && document.getElementById("rerun")', "the frozen sample's page");
  await d.scan();
  out.rerun = await js(textOf("#rerun strong"));

  // The compliance officer assigns one gap, accepts its risk until a date, and the gap is still a gap.
  await d.fresh(`#/exam/${examId}?as=compliance`, 'document.getElementById("exception-open")', "the review as the compliance officer");
  await d.pick("exception-gap", "UWD-0977");
  await d.pick("exception-owner", "Soren Halvorsen");
  await d.set("exception-protection", "Decisions that use this score are reviewed by a second underwriter");
  await d.set("exception-due", "2027-01-15");
  await d.record("exception-open", 'location.hash.includes("/exception/exc_") && document.getElementById("exception-state")', "the exception case");
  out.exception_state = await js(textOf("#exception-state"));
  await d.set("accept-until", "2027-03-31");
  await d.set("accept-note", "Accepted by the compliance officer while the vendor supplies its release notes");
  await d.record("exception-accept", '(document.getElementById("exception-state") || {}).textContent !== "Open"', "the accepted risk");
  out.exception_after = await js(textOf("#exception-state"));
  out.evidence_on_record = await js(textOf("#evidence-on-record"));
  await d.fresh(`#/exam/${examId}?as=compliance`, 'document.getElementById("sample-count")', "the review after the acceptance");
  out.still_a_gap = (await js(textOf("#sample-count"))).startsWith("9 of 12")
    && await js('Array.from(document.querySelectorAll("#sample tbody tr")).find((r) => r.textContent.includes("UWD-0977")).textContent.includes("Incomplete")');

  // Two document requests. One is received, approved and produced; the other stays visible as missing.
  for (const [scope, n] of [["Model validation report for the pricing assistant, 2026", 1], ["Notice templates in force during the period", 2]]) {
    await d.set("request-scope", scope);
    await d.pick("request-owner", "Tomas Lindqvist");
    await d.set("request-due", "2027-01-08");
    await d.record("request-draft", `document.querySelectorAll("#requests tbody tr").length === ${n}`, `document request ${n}`);
  }
  for (let left = 2; left > 0; left -= 1) {
    await js('(window.__before = document.querySelector("#main > *"), document.querySelector(\'#requests button[id^="confirm-"]\').click(), true)');
    await until(`document.querySelector("#main > *") !== window.__before && document.querySelectorAll('#requests button[id^="confirm-"]').length === ${left - 1}`, "a confirmed request");
  }
  await d.scan();
  await js('(document.querySelector(\'#requests input[id^="where-"]\').value = "DOC-7781 in the document system", true)');
  await js('(window.__before = document.querySelector("#main > *"), document.querySelector(\'#requests button[id^="receive-"]\').click(), true)');
  await until('document.querySelector("#main > *") !== window.__before && document.querySelector(\'#requests button[id^="approve-"]\')', "the received document");
  await js('(window.__before = document.querySelector("#main > *"), document.querySelector(\'#requests button[id^="approve-"]\').click(), true)');
  await until('document.querySelector("#main > *") !== window.__before && document.getElementById("production-record")', "the approved document");
  await d.scan();
  await d.set("production-recipient", "Examiner (synthetic)");
  await d.record("production-record", 'document.getElementById("production-summary")', "the recorded production");
  out.production = await js(textOf("#production-summary"));
  out.request_summary = await js(textOf("#request-summary"));

  // The auditor reads all of it and is still offered one thing to press.
  await d.fresh(`#/exam/${examId}?as=auditor`, 'document.getElementById("production-summary")', "the review as the auditor, afterwards");
  out.auditor_buttons_after = await d.texts("#main button:not([aria-disabled])");
  return d.finish();
}

// DG-03C, in the second workspace, where counsel has now joined the compliance officer and the auditor. A profile
// activates nothing; counsel activates an example pack; a named person says which system it reaches and another
// agrees; an incident's clock runs from a recorded fact; a later trigger loosens nothing until counsel reviews it;
// a person records that the notice was made; and a preview is drawn for a named reviewer. Nothing is filed.
const INCIDENT_TITLE = "Vendor portal incident (synthetic)";

async function dg03c() {
  await connect();
  const out = { dead_controls: [] };
  const d = driver(out);
  const one = (selector) => js(textOf(selector));
  // The text of one cell of the row that mentions something, or "" while the table is being redrawn.
  const cell = (table, text, selector) => `(() => { const r = Array.from(document.querySelectorAll(${JSON.stringify(`${table} tbody tr`)})).find((x) => x.textContent.includes(${JSON.stringify(text)}));
    const el = r && r.querySelector(${JSON.stringify(selector)}); return el ? el.textContent.trim().replace(/\\s+/g, " ") : ""; })()`;
  const NOTICE = "Notice of a cybersecurity incident";
  const clockState = cell("#incident-clocks", NOTICE, ".clock-state");
  const due = cell("#incident-clocks", NOTICE, ".legal-due");

  // The compliance officer records the profile. No requirement follows from it.
  await send("Page.navigate", { url: `${base}/#/workbench?as=compliance` });
  await until('document.querySelector(\'#nav a[href^="#/obligations"]\') && document.getElementById("today-headline")', "the workbench with the way to obligations");
  await d.fresh("#/obligations?as=compliance", 'document.getElementById("profile-save")', "obligations with the profile form");
  out.before = { requirements: (await d.texts("#requirements tbody tr")).length, empty: await one("#requirements .empty"),
    compliance_activates: await js('Boolean(document.getElementById("pack-activate"))') };
  await d.set("profile-entity", "insurer");
  await d.set("profile-zone", "America/New_York");
  await d.set("profile-places", "US-NY");
  await d.pick("profile-official", "Imani Castellanos");
  await d.record("profile-save", '(document.getElementById("profile-kind") || {}).textContent === "Insurer"', "the recorded profile");
  out.after_profile = (await d.texts("#requirements tbody tr")).length;

  // Counsel activates a version of the example pack, naming an approver and an owner.
  await d.fresh("#/obligations?as=counsel", 'document.getElementById("pack-activate")', "obligations as counsel");
  await d.set("pack-version", "insurer-example|2026.1");
  await d.pick("pack-approver", "Imani Castellanos");
  await d.pick("pack-owner", "Soren Halvorsen");
  await d.record("pack-activate", 'document.querySelectorAll("#requirements tbody tr").length > 0', "the activated pack");
  out.pack_states = await d.texts("#packs .pack-state");
  out.requirements = (await d.texts("#requirements tbody tr")).length;
  out.soft = await js(`Array.from(document.querySelectorAll("#requirements tbody tr")).filter((r) => /Guidance|Internal policy/.test(r.cells[1].textContent)).map((r) => r.cells[3].textContent.trim())`);
  out.not_assessed = (await d.texts("#applicability .apply-state")).every((t) => t === "Not assessed");

  // The compliance officer says the pack reaches one system. For another, nobody knows: that goes to counsel.
  await d.fresh("#/obligations?as=compliance", 'document.getElementById("apply-decide")', "obligations with the applicability form");
  await d.pick("apply-asset", "UW-07");
  await d.set("apply-decision", "applies");
  await d.set("apply-activity", "underwriting_pricing");
  await d.set("apply-basis", "Prices new business in the underwriting workflow");
  await d.record("apply-decide", `${cell("#applicability", "UW-07", ".apply-state")} === "Decided, waiting for a second check"`, "the first decision");
  await d.pick("apply-asset", "UW-11");
  await d.set("apply-decision", "unknown");
  await d.set("apply-activity", "general_office");
  await d.set("apply-basis", "Used by several teams; nobody has said whether pricing work passes through it");
  await d.record("apply-decide", `${cell("#applicability", "UW-11", ".apply-state")} === "With counsel"`, "the open question");
  out.decided = await js(cell("#applicability", "UW-07", ".apply-state"));
  out.unknown = await js(cell("#applicability", "UW-11", ".apply-state"));
  out.unknown_with = await js(cell("#applicability", "UW-11", "td:nth-child(6)"));
  out.own_review = await js('document.querySelectorAll(\'#applicability button[id^="agree-"]\').length');
  // The auditor, a second person, agrees with the first.
  await d.fresh("#/obligations?as=auditor", 'document.querySelector(\'#applicability button[id^="agree-"]\')', "obligations as the auditor");
  out.auditor_buttons = await d.texts("#applicability button");
  await js('(window.__before = document.querySelector("#main > *"), document.querySelector(\'#applicability button[id^="agree-"]\').click(), true)');
  await until(`document.querySelector("#main > *") !== window.__before && ${cell("#applicability", "UW-07", ".apply-state")} === "Second check made"`, "the reviewed decision");
  await d.scan();
  out.reviewed = await js(cell("#applicability", "UW-07", ".apply-state"));

  // An incident. Opening it starts nothing; the determination starts the 72-hour clock.
  await d.fresh("#/deadlines?as=compliance", 'document.getElementById("incident-open")', "deadlines with the incident form");
  out.yearly = await js(`Array.from(document.querySelectorAll("#clocks tbody tr")).filter((r) => r.textContent.includes("Yearly filing")).map((r) => r.cells[0].textContent.trim() + " | " + r.querySelector(".clock-state").textContent.trim())`);
  await d.set("incident-kind", "insurer-example|cyber_incident");
  await d.set("incident-title", INCIDENT_TITLE);
  await d.record("incident-open", 'location.hash.includes("/incident/inc_") && document.getElementById("record-save")', "the new incident");
  const incident = (await js("location.hash")).match(/inc_[0-9a-f]{20}/)[0];
  out.opened = await js(clockState);
  const fact = async (at, why, ready, what) => {
    await d.set("record-reason", why);
    await d.set("record-fact", "determined");
    await d.set("record-at", at);
    await d.set("record-confirmed", "yes");
    await d.record("record-save", ready, what);
  };
  await fact("2026-12-27T09:30", "Determination recorded by the incident lead", `${due} !== ""`, "the running clock");
  const reading = async () => ({ state: await js(clockState), due: await js(due), utc: await js(cell("#incident-clocks", NOTICE, ".legal-utc")),
    awaiting: (await js(cell("#incident-clocks", NOTICE, "td:nth-child(6)"))).includes("Awaiting counsel's check"),
    proposed: await js(cell("#incident-clocks", NOTICE, ".proposed")) });
  out.first = await reading();
  out.method = (await js(cell("#incident-clocks", NOTICE, "td:nth-child(2)"))).includes("72 hours after the determination");
  out.compliance_confirms = await js('Boolean(document.getElementById("calculation-confirm"))');
  await d.fresh("#/today?as=compliance", 'document.querySelector("#queue > li.q-card")', "what is waiting for the compliance officer");
  out.attention = (await d.texts("#queue > li.q-card")).filter((t) => t.includes("INC-0001"));
  out.attention_alert = await js(textOf('#everyone .strip-item[data-kind="legal_deadline"]'));

  // Counsel confirms it. Then a later determination time is recorded: looser, so nothing moves yet.
  await d.fresh(`#/incident/${incident}?as=counsel`, 'document.getElementById("calculation-confirm")', "the incident as counsel");
  out.counsel_records = await js('Boolean(document.getElementById("record-save"))');
  await d.record("calculation-confirm", `${clockState} !== "" && !document.getElementById("calculation-confirm")`, "the confirmed calculation");
  out.confirmed = await reading();
  await d.fresh(`#/incident/${incident}?as=compliance`, 'document.getElementById("record-save")', "the incident again");
  await fact("2026-12-27T11:30", "The determination was signed two hours later than first recorded", 'document.querySelectorAll("#calculations li.calculation").length === 2', "the second calculation");
  out.second = await reading();
  await d.fresh("#/deadlines?as=compliance", 'document.getElementById("pending")', "deadlines with what is waiting");
  out.pending = await d.texts("#pending li");
  await d.fresh(`#/incident/${incident}?as=counsel`, 'document.getElementById("calculation-confirm")', "the incident as counsel, again");
  await d.record("calculation-confirm", `${due} !== "" && ${due} !== ${JSON.stringify(out.second.due)}`, "the reviewed change");
  out.third = await reading();
  out.kept = (await d.texts("#calculations li.calculation")).map((t) => /Superseded, kept/.test(t));

  // A person records that the notice was made, and where the receipt is kept. DeputyGuard sent nothing.
  await d.fresh(`#/incident/${incident}?as=compliance`, 'document.querySelector(\'#incident-clocks button[id^="receive-"]\')', "the incident with a receipt to record");
  const clock = await js(`Array.from(document.querySelectorAll("#incident-clocks tbody tr")).find((r) => r.textContent.includes(${JSON.stringify(NOTICE)})).querySelector('button[id^="receive-"]').id.slice("receive-".length)`);
  await d.set(`done-${clock}`, "2026-12-28T08:00");
  await d.set(`receipt-${clock}`, "FIL-2291 in the filing system");
  await d.record(`receive-${clock}`, `${clockState} === "Met"`, "the recorded receipt");
  out.met = await reading();
  out.receipt = (await js(cell("#incident-clocks", NOTICE, "td:nth-child(6)"))).includes("Receipt kept at: FIL-2291 in the filing system");

  // A preview of the deadline record, and of the appendix for the examination opened earlier.
  await d.fresh("#/previews?as=compliance", 'document.getElementById("preview-draw")', "report previews");
  out.subjects = await js('Array.from(document.getElementById("preview-subject").options).map((o) => o.textContent.trim())');
  await d.pick("preview-subject", "Deadline record");
  await d.pick("preview-reviewer", "Imani Castellanos");
  await d.record("preview-draw", 'location.hash.includes("/report/rpt_") && document.getElementById("report-state")', "the deadline record");
  const read = [await d.shown()];
  out.record = { state: await one("#report-state"), sections: await d.texts(".report-section h3"), omissions: (await d.texts("#omissions li")).length };
  await d.fresh("#/previews?as=compliance", 'document.getElementById("preview-draw")', "report previews, again");
  await d.pick("preview-subject", "Appendix");
  await d.pick("preview-reviewer", "Imani Castellanos");
  await d.set("preview-redaction", "board");
  await d.record("preview-draw", 'location.hash.includes("/report/rpt_") && document.getElementById("signatories")', "the appendix");
  out.appendix = { state: await one("#report-state"), testing: await one("#section-testing .section-state"),
    signatories: await js('Array.from(document.querySelectorAll("#signatories tbody tr")).map((r) => r.cells[1].textContent.trim())'),
    unresolved: (await d.texts("#unresolved li")).length };
  read.push(await d.shown());
  out.no_percentage = read.every((text) => !/%|percent|compliance score|pass rate|fully compliant/i.test(text));

  // IT reads no incident and no deadline.
  await d.fresh("#/obligations/rules?as=operator-2", 'document.getElementById("section-tabs")', "Obligations as IT");
  out.it_deadlines_link = await js(`Boolean(document.querySelector('#main a[href*="/deadlines"]'))`);
  await d.fresh(`#/incident/${incident}?as=operator-2`, 'document.querySelector("#main h1")', "the incident as IT");
  out.it_incident = await one("#main h1");
  await d.fresh("#/deadlines?as=operator-2", 'document.querySelector("#main h1")', "deadlines as IT");
  out.it_deadlines = await one("#main h1");
  return d.finish();
}

// The first-run and role-aware experience: the start screen, a workspace from one field, several lists added at
// once with the plan's limits shown before anything is sent, then Today as each role, the pictures and the brief.
async function ux() {
  await connect();
  const out = { dead_controls: [] };
  const d = driver(out);
  const one = (selector) => js(textOf(selector));
  const has = (selector) => js(`Boolean(document.querySelector(${JSON.stringify(selector)}))`);
  const shownGroups = () => js('Array.from(document.querySelectorAll(".today-group")).filter((e) => !e.hidden).map((e) => e.getAttribute("data-key"))');

  await send("Page.navigate", { url: `${base}/` });
  await until('document.querySelector("#main h1") && document.getElementById("start-sample") && document.getElementById("create-workspace")', "the start screen");
  out.start = { headline: await one("#main h1"), actions: await d.texts("#start-actions a"), sample: await one("#start-sample .display"),
    view_as: await d.texts("#start-sample .view-as a"), fields: await js('Array.from(document.querySelectorAll("#main input")).map((e) => e.id)'),
    workspace_named: await one("#workspace-name") };
  await d.scan();

  // One field and one button make a workspace, and the next screen asks for lists.
  await d.set("new-workspace-name", "Harbor Line Architecture");
  await js('(document.getElementById("create-workspace").click(), true)');
  await until('document.getElementById("add-files") && document.getElementById("workspace-name").textContent.trim() === "Harbor Line Architecture"', "the add screen in the new workspace");
  out.created = { screen: await js('location.hash.split("?")[0]'), viewing_as: await js('document.getElementById("principal").value'),
    plan: await one("#workspace-plan"), steps: await d.texts(".stepper li") };
  await d.scan();

  // Five lists in one go. They are read in this browser: nothing is sent until Import is pressed.
  const mark = requests.length;
  const { root } = await send("DOM.getDocument", { depth: 1 });
  const { nodeId } = await send("DOM.querySelector", { nodeId: root.nodeId, selector: "#add-files" });
  await send("DOM.setFileInputFiles", { nodeId, files: ["week1", "apps", "roster", "register", "access1"].map((name) => join(work, `${name}.csv`)) });
  await until('document.getElementById("fit-devices") && document.querySelectorAll("#add-lists > li [id^=remove-]").length === 5', "the five lists recognised");
  await sleep(200);
  out.added = { lists: await js('Array.from(document.querySelectorAll("#add-lists > li [id^=remove-]")).map((e) => e.id.slice(7))'), summary: await one("#add-summary"),
    fit_source: await one("#fit-source"), fit_devices: await one("#fit-devices"), import_offered_before_choice: await has("#import-all"),
    waiting: await one("#add-waiting"),
    requests_before_import: requests.slice(mark).filter((r) => !r.url.startsWith("data:") && !r.url.startsWith("blob:")).map((r) => `${r.method} ${r.url.slice(base.length)}`) };
  await d.scan();
  // A counts-only application summary sits beside the computer list, so the only choice is which computers to keep.
  await js('(document.getElementById("keep-devices-most").click(), true)');
  await until('document.getElementById("import-all")', "the import offered once the plan fits");
  out.added.after_choice = { summary: await one("#add-summary"), devices_card: await has("#fit-devices"), button: await one("#import-all"),
    requests_before_import: requests.slice(mark).filter((r) => r.method !== "GET").length };
  await d.scan();
  const sent = requests.length;
  await js('(document.getElementById("import-all").click(), true)');
  await until('document.getElementById("found") && document.getElementById("today-headline")', "what was found, on Today", 400);
  out.found = { screen: await js('location.hash.split("?")[0]'), headline: await one("#found-headline"), results: await d.texts("#found-results li"),
    figures: await d.texts("#found .stat"), imports_sent: requests.slice(sent).filter((r) => r.method === "POST" && r.url.endsWith("/v1/imports")).length,
    one_list: await one("#one-list"), today: await one("#today-headline"), hello: await one("#hello"), pictures: await has("#first-pictures svg"),
    queue: await d.texts("#queue-switch button") };
  await d.scan();
  // The result is said once. Coming back to Today shows the queue, not the result again.
  await d.fresh("#/inventory?as=operator", 'document.querySelector("#main h1")', "inventory in the new workspace");
  await d.fresh("#/today?as=operator", 'document.getElementById("today-headline")', "Today again");
  out.found.shown_again = await has("#found");
  await d.fresh("#/?as=operator", 'document.getElementById("continue-own")', "the start screen once a workspace exists");
  out.start_again = { offer: await one("#open-own"), form: await has("#create-workspace") };

  // Today, as each role sees it in the samples.
  out.roles = {};
  for (const who of ["acct-tech", "ins-cco", "ins-counsel", "ins-audit"]) {
    await d.fresh(`#/today?as=${who}`, 'document.getElementById("today-headline") && document.getElementById("queue-mine")', `Today as ${who}`);
    out.roles[who] = { role: await one("#hello .tag"), headline: await one("#today-headline"), who: await one("#workbench-who"), queue: await d.texts("#queue-switch button"),
      deadlines_panel: await has("#module-deadlines"), sentence: await has("p#today-headline"),
      strip: await d.texts("#everyone .strip-item > .tag"), strip_text: await one("#everyone"), groups: await shownGroups(),
      dates: await has("#today-dates"), can_cannot: await has("#can-cannot"), role_work: await d.texts("#role-work, #named-work"),
      pictures: await has("#first-pictures"), coverage: await has("#coverage"), old_empty_line: (await d.shown()).includes("Nothing is waiting for your role") };
  }
  await d.fresh("#/today?as=ins-cco", 'document.getElementById("queue-others")', "Today as compliance, again");
  out.greeted_once = await has("#hello");
  await d.press("queue-others");
  out.switch = { others: await shownGroups(), pressed: await js('document.getElementById("queue-others").getAttribute("aria-pressed")') };
  await d.press("queue-watching");
  out.switch.watching = await shownGroups();
  await d.press("queue-mine");
  out.switch.back = await shownGroups();
  await d.press("hello-got-it");
  out.switch.hello_after_got_it = await has("#hello");
  const held = await js('(document.querySelector("#everyone .strip-item.hold a") || { getAttribute: () => null }).getAttribute("href")');

  // A held asset says so at the top of its passport, by reference, to a role that is not counsel.
  await d.fresh(held, 'document.getElementById("lifecycle")', "the held system's record");
  out.held = { banner: await one("#held-banner"), parts: await d.texts(".record-tabs button"),
    shown: await js('Array.from(document.querySelectorAll(".record-pane")).filter((e) => !e.hidden).map((e) => e.getAttribute("data-pane"))') };
  await d.press("part-connections");
  out.held.after_connections = await js('Array.from(document.querySelectorAll(".record-pane")).filter((e) => !e.hidden).map((e) => e.getAttribute("data-pane"))');
  out.held.map = { drawn: await has("#asset-map svg.graph"), label: await js('document.querySelector("#asset-map svg.graph").getAttribute("aria-label")') };
  await d.press("asset-map-as-table");
  out.held.map.table_rows = await js('document.querySelectorAll("#asset-map table tbody tr").length');
  out.held.map.picture_hidden = await js('(() => { const svg = document.querySelector("#asset-map svg.graph"); return !svg || svg.closest("[hidden]") !== null; })()');

  // The picture of the whole workspace, and the same facts as a table.
  await d.fresh("#/inventory/map?as=acct-tech", 'document.querySelector("#estate-map svg.graph")', "the connection map");
  out.map = { facts: await d.texts("#map-facts .stat"), nodes: await js('document.querySelectorAll("#estate-map svg.graph .node").length'),
    links_to_assets: await js(`document.querySelectorAll('#estate-map svg.graph a[href^="#/asset/"]').length`), legend: await d.texts("#estate-map .graph-legend li") };
  await d.press("estate-map-as-table");
  out.map.table_rows = await js('document.querySelectorAll("#estate-map table tbody tr").length');
  const asset = await js(`document.querySelector('#estate-map table a[href^="#/asset/"]').getAttribute("href")`);
  await d.fresh(asset, 'document.getElementById("lifecycle")', "a record from the map");
  out.passport = { stages: await d.texts("#lifecycle .stage-name"), states: await d.texts("#lifecycle .stage-word") };
  const id = asset.split("/")[2].split("?")[0];
  await d.fresh(`#/quarantine/new/${id}?as=acct-tech`, 'document.getElementById("holds-here")', "a quarantine preview");
  out.preview_holds = await one("#holds-here");

  // One page for someone who will never open the console.
  await d.fresh("#/brief?as=acct-tech", 'document.getElementById("brief-headline")', "the brief");
  out.brief = { headline: await one("#brief-headline"), sample_marked: (await one("#brief")).includes("Sample data"), limits: await one("#brief-limits"),
    print: await one("#print-brief"), sources: (await d.texts("#brief-sources li")).length };

  // On a phone the rail becomes a bar at the top with the four destinations at the foot, and nothing scrolls sideways.
  await send("Emulation.setDeviceMetricsOverride", { width: 360, height: 740, deviceScaleFactor: 2, mobile: true });
  out.narrow = { sideways: [] };
  for (const [hash, ready] of [["#/today?as=ins-cco", "today-headline"], ["#/today?as=acct-tech", "today-headline"], ["#/brief?as=acct-tech", "brief-headline"],
    ["#/inventory/map?as=acct-tech", "estate-map"], ["#/add?as=operator", "add-files"], ["#/deadlines?as=ins-cco", "deadline-strip"], ["#/?as=acct-tech", "start-sample"]]) {
    await d.fresh(hash, `document.getElementById(${JSON.stringify(ready)})`, `${hash} on a narrow screen`);
    if (await js("document.documentElement.scrollWidth > innerWidth + 1")) out.narrow.sideways.push(hash);
  }
  out.narrow.width = await js("innerWidth");
  out.narrow.foot_bar = await js('(() => { const bar = document.getElementById("tabbar"); return getComputedStyle(bar).display !== "none" ? Array.from(bar.querySelectorAll("a")).map((a) => a.textContent.trim()) : []; })()');
  out.narrow.table_first = await js('(() => { const svg = document.querySelector("#estate-map svg.graph"); return !svg || svg.closest("[hidden]") !== null; })()');
  await send("Emulation.clearDeviceMetricsOverride");
  return d.finish();
}

// A sign-in that works in two workspaces is asked which one, and the choice stays through the screens after it.
async function uxMany() {
  await connect();
  const out = { dead_controls: [] };
  const d = driver(out);
  await send("Page.navigate", { url: `${base}/#/today?as=operator-2` });
  await until('document.getElementById("choose-workspace")', "the workspace chooser");
  out.cards = await d.texts("#choose-workspace .space-card .space-name");
  out.named_before_choosing = await js(textOf("#workspace-name"));
  await d.scan();
  const first = await js(`document.querySelector('#choose-workspace a[href*="ws="]').getAttribute("href")`);
  await d.fresh(first, 'document.getElementById("today-headline")', "Today in the chosen workspace");
  out.chosen = { workspace: await js(textOf("#workspace-name")), carried: /[?&]ws=ws-[0-9a-f]{16}/.test(await js("location.hash")) };
  out.nav_carries_choice = await js(`Array.from(document.querySelectorAll('#nav a[href^="#/"]')).every((a) => /[?&]ws=ws-[0-9a-f]{16}/.test(a.getAttribute("href")))`);
  await d.fresh(await js(`document.querySelector('#nav a[href^="#/inventory"]').getAttribute("href")`), 'document.querySelector("#main h1")', "inventory in the chosen workspace");
  out.chosen.still = await js(textOf("#workspace-name"));
  out.switch_link = await js('document.getElementById("space-switch").getAttribute("href")');
  return d.finish();
}

let code = 0;
try {
  const phases = { dg03, dg04, dg05, dg01c, "dg02c-routes": dg02cRoutes, dg02c, dg03c, dg06, dg07, ux, "ux-many": uxMany };
  // A gap package keeps its own phases in phase-<package>.mjs, which exports phases(tools). A phase is named
  // "<package>:<phase>" on the command line and is given the same tools the phases above use.
  const [packageName, packagePhase] = phase.includes(":") ? phase.split(":") : [null, null];
  if (packageName && /^[a-z]+$/.test(packageName)) {
    const added = (await import(`./phase-${packageName}.mjs`)).phases({ base, js, until, go, choose, key, click, textOf, rect, send, sleep, sample, files, driver, crawl, requests, consoleErrors, importFile, work });
    if (!added[packagePhase]) throw new Error(`no phase ${phase}`);
    phases[phase] = async () => { await connect(); return added[packagePhase](); };
  }
  console.log(JSON.stringify(await (phases[phase] || run)(), null, 2));
} catch (error) {
  console.error(String(error && error.stack ? error.stack : error));
  code = 1;
} finally {
  try { await Promise.race([send("Browser.close", {}, null), sleep(1500)]); } catch { /* already gone */ }
  browser.kill();
  await sleep(200);
  rmSync(work, { recursive: true, force: true });
}
process.exit(code);
