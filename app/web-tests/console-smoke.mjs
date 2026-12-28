// Usage: node console-smoke.mjs <base URL of a running local server>
//
// Drives the real console script against a running server through a minimal stand-in for the
// page, so every screen is rendered for every fixture sign-in without a browser. It fails if a
// screen throws, if a file preview makes any request, or if the one explicit write does not
// behave as the page says. Prints a JSON summary. This is a smoke test, not a rendering test:
// it cannot see layout.
import { readFileSync } from "node:fs";
import { SAMPLES } from "./helpers.mjs";

const base = process.argv[2];
if (!base || !/^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(base)) {
  console.error("Give the base URL of a local server, for example http://127.0.0.1:8017");
  process.exit(2);
}

// --- a stand-in for the page -------------------------------------------------------------------

class Node {}

class Text extends Node {
  constructor(data) { super(); this.data = String(data); }
  get textContent() { return this.data; }
}

class Element extends Node {
  constructor(tag) {
    super();
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.attrs = {};
    this.listeners = {};
    this.className = "";
    this.hidden = false;
    this.disabled = false;
    this.value = "";
    this.checked = false;
    this.parent = null;
  }
  setAttribute(name, value) {
    this.attrs[name] = String(value);
    if (name === "value") this.value = String(value);
    if (name === "checked") this.checked = true;
    if (name === "hidden") this.hidden = true;
  }
  getAttribute(name) { return name in this.attrs ? this.attrs[name] : null; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  append(...nodes) {
    for (const item of nodes) {
      const node = item instanceof Node ? item : new Text(item);
      node.parent = this;
      this.children.push(node);
      if (this.tagName === "SELECT" && this.value === "" && node.attrs && "value" in node.attrs) this.value = node.attrs.value;
    }
  }
  replaceChildren(...nodes) { this.children = []; this.append(...nodes); }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter((c) => c !== this); }
  get textContent() { return this.children.map((c) => c.textContent).join(""); }
  set textContent(value) { this.children = [new Text(value)]; }
  focus() {}
  click() { return this.fire("click"); }
  async fire(type) { for (const fn of this.listeners[type] || []) await fn({ target: this }); }
  all(test, found = []) {
    for (const child of this.children) {
      if (child instanceof Element) { if (test(child)) found.push(child); child.all(test, found); }
    }
    return found;
  }
  querySelectorAll(selector) {
    if (selector !== "tbody tr") throw new Error(`stand-in page does not support selector ${selector}`);
    return this.all((el) => el.tagName === "TR" && el.parent && el.parent.tagName === "TBODY");
  }
}

const fixed = Object.fromEntries(["principal", "main", "brand", "nav"].map((id) => [id, new Element(id === "principal" ? "select" : "div")]));
const windowListeners = {};
globalThis.Node = Node;
globalThis.document = {
  title: "",
  body: new Element("body"),
  createElement: (tag) => new Element(tag),
  createTextNode: (text) => new Text(text),
  getElementById: (id) => fixed[id] || null,
};
globalThis.location = { hash: "" };
globalThis.addEventListener = (type, fn) => { windowListeners[type] = fn; };
globalThis.scrollTo = () => {};

const requests = [];
const realFetch = globalThis.fetch;
globalThis.fetch = (path, init = {}) => {
  if (typeof path !== "string" || !path.startsWith("/")) throw new Error(`the console asked for something outside its own origin: ${path}`);
  requests.push(`${init.method || "GET"} ${path.split("?")[0]}`);
  return realFetch(base + path, init);
};

// --- drive it ------------------------------------------------------------------------------------

const failures = [];
const main = fixed.main;
let rendered = 0;

async function go(path, principal) {
  location.hash = `#${path}${principal === "acct-tech" ? "" : `?as=${principal}`}`;
  await windowListeners.hashchange();
  rendered += 1;
  return main.textContent;
}

async function expectOk(path, principal, ...mustInclude) {
  let text;
  try {
    text = await go(path, principal);
  } catch (error) {
    failures.push(`${principal} ${path}: threw ${error.message}`);
    return "";
  }
  if (document.title.startsWith("Not available")) failures.push(`${principal} ${path}: ${text.slice(0, 200)}`);
  if (/\bundefined\b|\[object Object\]|\bNaN\b/.test(text)) failures.push(`${principal} ${path}: rendered a raw placeholder`);
  for (const needle of mustInclude) if (!text.includes(needle)) failures.push(`${principal} ${path}: missing "${needle}"`);
  return text;
}

async function api(path, principal) {
  const response = await realFetch(base + path, { headers: { Authorization: `Bearer local-fixture-${principal}` } });
  return response.json();
}

await import("../deputyguard/web/app.js");            // starts the console and renders the first screen
await new Promise((resolve) => setTimeout(resolve, 300));

for (const principal of ["acct-tech", "lab-tech", "t1-operator", "t1-test-reviewer", "t2-operator"]) {
  const [agents, people, products, today] = await Promise.all([
    api("/v1/agents?limit=200", principal), api("/v1/people", principal), api("/v1/products", principal),
    api("/v1/findings", principal)]);
  for (const path of ["/today", "/inventory", "/inventory/assets", "/inventory/applications", "/inventory/people",
    "/inventory/changes", "/people", "/changes", "/requests", "/reports", "/sources", "/import"]) {
    await expectOk(path, principal);
  }
  for (const agent of agents.agents) await expectOk(`/asset/${agent.id}`, principal, "If turned off", "Can do");
  const tied = people.people.filter((p) => p.owned_assets > 0).concat(people.people.slice(0, 2));
  for (const person of tied) await expectOk(`/people/${person.id}`, principal, "Departure preview");
  for (const product of products.products.slice(0, 4)) await expectOk(`/product/${product.id}`, principal, "Installed on");
  const findings = today.needs_decision.concat(today.baseline_review ? today.baseline_review.findings : []);
  for (const id of findings.flatMap((f) => f.evidence.slice(0, 1)).slice(0, 3)) await expectOk(`/evidence/${id}`, principal, "Never stored");
}

// What the seeded accounting firm must say on its first screens.
const todayText = await expectOk("/today", "acct-tech", "Needs a decision", "Waiting for evidence",
  "Invoice Assistant can now send outside the company", "Retired Expense Bot still has a scheduled job",
  "81 of 94 managed devices reporting", "Bookkeeping export", "9 days ago");
if (todayText.includes("violation")) failures.push("Today calls something a violation");

// A link to another workspace's record is a plain not-found, with nothing from that workspace on screen.
const acctAsset = (await api("/v1/agents?limit=200", "acct-tech")).agents[0];
const foreign = await go(`/asset/${acctAsset.id}`, "t2-operator");
if (!document.title.startsWith("Not available") || foreign.includes(acctAsset.display_name)) failures.push("another workspace's asset was shown");

// Preview in the read-only workspace: reading a file makes no request and offers no way to send it.
const fileOf = (name) => {
  const text = readFileSync(`${SAMPLES}/${name}`, "utf8");
  return { name, size: text.length, text: async () => text };
};
async function choose(principal, name) {
  await go("/import", principal);
  const input = main.all((el) => el.attrs.id === "file")[0];
  input.files = [fileOf(name)];
  const before = requests.length;
  await input.fire("change");
  return { during: requests.slice(before), text: main.textContent };
}
const readOnly = await choose("acct-tech", "device-software-week-2.csv");
if (readOnly.during.length) failures.push(`previewing a file made requests: ${readOnly.during.join(", ")}`);
if (!readOnly.text.includes("Perplexity") || !readOnly.text.includes("Nothing has left this browser")) failures.push("preview did not describe the file");
if (main.all((el) => el.tagName === "BUTTON").length) failures.push("the read-only workspace was offered an import button");

for (const name of ["application-summary.csv", "staff-roster.csv", "untrusted-names.csv"]) {
  const other = await choose("acct-tech", name);
  if (other.during.length) failures.push(`previewing ${name} made requests`);
  if (document.title.startsWith("Not available")) failures.push(`previewing ${name} failed`);
}

// The one explicit write, in the workspace that accepts it.
const lab = await choose("lab-tech", "device-software-week-1.csv");
if (lab.during.length) failures.push("previewing in the test workspace made requests");
const send = main.all((el) => el.tagName === "BUTTON")[0];
let imported = false;
if (!send) failures.push("the test workspace was not offered an import button");
else {
  const before = requests.length;
  await send.click();
  const sent = requests.slice(before);
  imported = main.textContent.includes("Imported into") || main.textContent.includes("Already imported");
  if (sent.length !== 1 || sent[0] !== "POST /v1/imports") failures.push(`importing sent: ${sent.join(", ") || "nothing"}`);
  if (!imported) failures.push(`import did not report a result: ${main.textContent.slice(-300)}`);
}

const writes = requests.filter((r) => !r.startsWith("GET "));
console.log(JSON.stringify({ screens: rendered, requests: requests.length, writes, imported, failures }, null, 2));
process.exit(failures.length ? 1 : 0);
