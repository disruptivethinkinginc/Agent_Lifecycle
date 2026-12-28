// Usage: node browser-check.mjs <base URL of a running local server> <path to Chrome or Chromium>
//
// Drives the real console in a real headless browser over the DevTools protocol and prints what it
// saw as JSON. It uses a throwaway profile, resolves no host except loopback, and installs nothing.
// The acceptance tests read the JSON; this script decides nothing itself.
import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [base, chrome] = process.argv.slice(2);
if (!base || !/^http:\/\/127\.0\.0\.1:\d+$/.test(base) || !chrome) {
  console.error("Give a loopback base URL and the path to Chrome, for example http://127.0.0.1:8017 /path/to/chrome");
  process.exit(2);
}

const CANARY = "ZX-CANARY-7731";
const work = mkdtempSync(join(tmpdir(), "deputyguard-browser-"));
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const files = {
  hostile: ["Device ID,Application,Publisher,Version,Department,Status,Notes",
    `FIN-02,<img src=x onerror="window.__ran=1">,${CANARY} Ltd,1.0,Tax,reporting,private note ${CANARY}`,
    "FIN-03,ChatGPT,OpenAI,=HYPERLINK(\"http://example.invalid\"),<script>window.__ran=1</script>,reporting,",
    ",Claude,Anthropic,1.0,Tax,reporting,"].join("\n"),
  blank: "",
  malformed: "colour,shape\nred,square\n",
  stale: ["Application name,Publisher,Device count,Report date", "ChatGPT,OpenAI,17,2026-01-05"].join("\n"),
};
for (const [name, text] of Object.entries(files)) writeFileSync(join(work, `${name}.csv`), text, "utf8");

const browser = spawn(chrome, [
  "--headless=new", "--remote-debugging-port=0", `--user-data-dir=${join(work, "profile")}`, "--no-first-run",
  "--no-default-browser-check", "--disable-extensions", "--disable-background-networking", "--disable-component-update",
  "--disable-sync", "--disable-default-apps", "--metrics-recording-only", "--no-proxy-server",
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
      consoleErrors.push(message.params.exceptionDetails.text || "exception");
    } else if (message.method === "Runtime.consoleAPICalled" && message.params.type === "error") {
      consoleErrors.push(message.params.args.map((a) => a.value || a.description || "").join(" "));
    }
  };
  const { targetId } = await send("Target.createTarget", { url: "about:blank" }, null);
  ({ sessionId: session } = await send("Target.attachToTarget", { targetId, flatten: true }, null));
  await Promise.all([send("Page.enable"), send("Network.enable"), send("Runtime.enable"), send("DOM.enable")]);
}

async function js(expression) {
  const { result, exceptionDetails } = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (exceptionDetails) throw new Error(`page script failed: ${exceptionDetails.text} in ${expression.slice(0, 80)}`);
  return result.value;
}

async function until(expression, what, tries = 200) {
  for (let i = 0; i < tries; i += 1) {
    if (await js(`Boolean(${expression})`)) return;
    await sleep(50);
  }
  throw new Error(`timed out waiting for ${what}`);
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

async function choose(name) {
  const { root } = await send("DOM.getDocument", { depth: 1 });
  const { nodeId } = await send("DOM.querySelector", { nodeId: root.nodeId, selector: "#file" });
  await send("DOM.setFileInputFiles", { nodeId, files: [join(work, `${name}.csv`)] });
}

// Follow the console's own links from each starting point and report what every screen showed.
// A few links of each kind are enough: one passport is built by the same code as the next.
const CRAWL_FROM = ["#/", "#/today", "#/inventory/assets", "#/inventory/applications", "#/inventory/owners",
  "#/inventory/changes", "#/reports", "#/sources", "#/preview", "#/today?as=premium-tech", "#/today?as=north-tech",
  "#/inventory/assets?as=north-tech", "#/today?as=lab-tech", "#/inventory/assets?as=lab-tech", "#/sources?as=lab-tech"];
const PER_KIND = { asset: 6, owners: 4, product: 3, evidence: 3 };

async function crawl() {
  const report = { visited: 0, kinds: {}, unavailable: [], untitled: [], dead_controls: [], buttons: [] };
  const seen = new Set();
  const taken = {};
  const queue = [...CRAWL_FROM];
  while (queue.length && report.visited < 80) {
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
        dead: Array.from(main.querySelectorAll('button[disabled], [aria-disabled], a:not([href]), a[href="#"], a[href=""]')).map(text),
        buttons: Array.from(main.querySelectorAll("button")).map(text) }; })()`);
    report.visited += 1;
    const kind = hash.split("?")[0].split("/").slice(1, 2)[0] || "welcome";
    report.kinds[kind] = (report.kinds[kind] || 0) + 1;
    if (page.title === "Not available") report.unavailable.push(hash);
    if (!page.title || !page.tab.endsWith("DeputyGuard")) report.untitled.push(hash);
    for (const label of page.dead) report.dead_controls.push(`${hash}: ${label}`);
    for (const label of page.buttons) if (!report.buttons.includes(label)) report.buttons.push(label);
    for (const next of page.links) {
      const group = next.split("?")[0].split("/")[1];
      if (seen.has(next) || queue.includes(next)) continue;
      if (group in PER_KIND) {
        if ((taken[group] || 0) >= PER_KIND[group]) continue;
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
  await until('location.hash.startsWith("#/today") && !document.getElementById("blocker")', "the return to Today");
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

  out.requests = requests.length;
  out.requests_elsewhere = requests.filter((r) => !r.url.startsWith(`${base}/`) && r.url !== "about:blank").map((r) => r.url);
  out.writes = requests.filter((r) => r.method !== "GET").map((r) => `${r.method} ${r.url}`);
  out.canary_in_any_request = requests.some((r) => (r.url + r.body + r.headers).includes(CANARY));
  out.console_errors = consoleErrors;
  return out;
}

let code = 0;
try {
  console.log(JSON.stringify(await run(), null, 2));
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
