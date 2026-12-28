// Browser-local preview: parsing, mapping and grouping happen in this module and nowhere else.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";

import {
  buildImportRequest, detectFormat, mapRows, matchProduct, parseCsv, productToken, sourceTime, summarize,
} from "../deputyguard/web/preview.js";
import { WEB, catalog, formats, sample } from "./helpers.mjs";

// Any attempt to reach a network during these tests is a failure.
const forbidden = (name) => () => { throw new Error(`${name} was called during a local preview`); };
globalThis.fetch = forbidden("fetch");
globalThis.XMLHttpRequest = forbidden("XMLHttpRequest");
globalThis.WebSocket = forbidden("WebSocket");

function preview(text) {
  const parsed = parseCsv(text);
  const detected = detectFormat(parsed.headers, formats);
  const mapped = mapRows(parsed, detected.format, detected.mapping);
  return { parsed, detected, mapped, summary: summarize(detected.format, mapped.rows, catalog) };
}

test("parses quoted fields, embedded commas, doubled quotes, CRLF and a byte-order mark", () => {
  const parsed = parseCsv('\uFEFFName,Note\r\n"Ellis, Morgan","said ""hi"""\r\n\r\nplain,"two\nlines"\r\n');
  assert.deepEqual(parsed.headers, ["Name", "Note"]);
  assert.deepEqual(parsed.rows, [["Ellis, Morgan", 'said "hi"'], ["plain", "two\nlines"]]);
  assert.equal(parsed.truncated, false);
});

test("stops at the row limit and says so", () => {
  const lines = ["Device ID,Application"];
  for (let i = 0; i < 5200; i += 1) lines.push(`dev-${i},Claude`);
  const parsed = parseCsv(lines.join("\n"));
  assert.equal(parsed.rows.length, 5000);
  assert.equal(parsed.truncated, true);
});

test("recognises a device-level inventory and groups it by product", () => {
  const { detected, mapped, summary } = preview(sample("device-software-week-2.csv"));
  assert.equal(detected.format.id, "device_software");
  assert.deepEqual(detected.mapping, {
    device_id: "Device ID", product: "Application", publisher: "Publisher", version: "Version",
    team: "Department", device_status: "Status",
  });
  assert.equal(mapped.rows.length, 59);
  assert.deepEqual(mapped.errors, []);
  assert.equal(summary.grain, "device");
  assert.equal(summary.devices, 48);
  const perplexity = summary.products.find((p) => p.name === "Perplexity");
  assert.deepEqual([perplexity.aiCapable, perplexity.devices, perplexity.match], [true, 6, "catalog"]);
  assert.deepEqual(perplexity.teams, { Advisory: 6 });
  const ledger = summary.products.find((p) => p.name === "Ledger Desktop");
  assert.deepEqual([ledger.aiCapable, ledger.match], [false, "unmatched"]);
  assert.equal(summary.aiProducts, 6);
});

test("keeps an aggregate export aggregate: counts, and no devices", () => {
  const { detected, mapped, summary } = preview(sample("application-summary.csv"));
  assert.equal(detected.format.id, "aggregate_apps");
  assert.equal(mapped.rows.length, 4);
  assert.equal(summary.grain, "aggregate");
  assert.equal(summary.devices, null);
  const otter = summary.products.find((p) => p.name === "Otter.ai");
  assert.deepEqual([otter.devices, otter.reportedDevices, otter.aiCapable], [null, 4, true]);
  assert.ok(summary.notes.some((note) => note.includes("count") && note.includes("device")));
  assert.equal(typeof mapped.rows[0].device_count, "number");
});

test("reads a roster and separates leaving from left", () => {
  const { detected, mapped, summary } = preview(sample("staff-roster.csv"));
  assert.equal(detected.format.id, "roster");
  assert.equal(mapped.rows.length, 94);
  assert.equal(summary.grain, "people");
  assert.deepEqual([summary.people, summary.departed, summary.withEndDate], [94, 1, 2]);
  assert.equal(mapped.rows.find((r) => r.person_id === "p-0001").end_date, undefined);
});

test("reads an asset register as assets, and counts no device or product from it", () => {
  const text = ["Asset key,Name,Type,Owner ID,Owner,Purpose,Status,Notes",
    "A-1,Invoice matcher,automation,P-2,Bo Lind,Matches invoices to orders,active,x",
    "A-2,Timesheet reminder,automation,,,Reminds staff,active,y",
    "A-2,Timesheet reminder,automation,,,Reminds staff,active,z"].join("\n");
  const parsed = parseCsv(text);
  const detected = detectFormat(parsed.headers, formats);
  assert.equal(detected.format.id, "asset_register");
  const mapped = mapRows(parsed, detected.format, detected.mapping);
  const summary = summarize(detected.format, mapped.rows, catalog);

  assert.equal(summary.grain, "register");
  assert.equal(summary.assets, 2);                      // counted by asset key, not by row
  assert.deepEqual([summary.devices, summary.people], [null, null]);
  assert.ok(summary.notes.some((note) => /staff identifier/.test(note)));
  assert.ok(detected.unmapped.includes("Notes"));       // a column the format does not list is never sent
  const body = buildImportRequest({ source: "register", format: "asset_register", collectedAt: "2026-12-21T00:00:00Z", rows: mapped.rows }, formats);
  assert.ok(body.rows.every((row) => !("Notes" in row) && !("notes" in row)));
  assert.deepEqual(Object.keys(body).sort(), ["collected_at", "format", "rows", "source"]);
});

test("reports a bad row by number and field name, and keeps untrusted text as text", () => {
  const { mapped, summary } = preview(sample("untrusted-names.csv"));
  assert.equal(mapped.rows.length, 2);
  assert.deepEqual(mapped.errors, [{ row: 3, fields: ["device_id"], reason: "missing" }]);
  assert.equal(mapped.rows[0].product, '=HYPERLINK("http://example.invalid","Open")');
  assert.equal(mapped.rows[0].team, "+Tax");
  const odd = summary.products.find((p) => p.name.startsWith("=HYPERLINK"));
  assert.deepEqual([odd.aiCapable, odd.match], [false, "unmatched"]);
  for (const product of summary.products) assert.equal(typeof product.name, "string");
});

test("sends only mapped, allowlisted fields and never the file", () => {
  const text = "Device ID,Application,Serial number,Logged-in user\ndev-9,Claude,SN-SECRET-1,pat@example.test\n";
  const { detected, mapped } = preview(text);
  const request = buildImportRequest({
    source: detected.format.source, format: detected.format.id, collectedAt: "2026-12-28T08:10:00Z", rows: mapped.rows,
  }, formats);
  assert.deepEqual(Object.keys(request).sort(), ["collected_at", "format", "rows", "source"]);
  assert.deepEqual(request.rows, [{ device_id: "dev-9", product: "Claude" }]);
  const wire = JSON.stringify(request);
  assert.ok(!wire.includes("SN-SECRET-1") && !wire.includes("pat@example.test") && !wire.includes("Serial"));
  assert.deepEqual(detected.unmapped, ["Serial number", "Logged-in user"]);
});

test("refuses to build a request from rows carrying a field the format does not list", () => {
  assert.throws(() => buildImportRequest({
    source: "devices", format: "device_software", collectedAt: "2026-12-28T08:10:00Z",
    rows: [{ device_id: "dev-1", product: "Claude", notes: "x" }],
  }, formats), /not part of/);
});

const NOW = Date.parse("2026-12-28T14:00:00Z");
const timeOf = (text) => {
  const parsed = parseCsv(text);
  return sourceTime(parsed, detectFormat(parsed.headers, formats).format, NOW);
};

test("reads the source time from a date column and takes the newest row", () => {
  const time = timeOf("Application name,Device count,Report date\nChatGPT,17,2026-12-20\nOtter.ai,4,2026-12-22T09:30:00Z\n");
  assert.deepEqual(time, { column: "Report date", newest: "2026-12-22", unreadable: 0, ageDays: 6, stale: false, future: false });
});

test("an old export is flagged as stale, and a file with no date column claims no source time", () => {
  const old = timeOf("Application name,Device count,Report date\nChatGPT,17,2026-01-05\n");
  assert.equal(old.stale, true);
  assert.equal(old.ageDays, 357);
  const none = timeOf("Application name,Device count\nChatGPT,17\n");
  assert.deepEqual(none, { column: null, newest: null, unreadable: 0, ageDays: null, stale: false, future: false });
});

test("a date it cannot read is counted, never guessed, and a future date is flagged", () => {
  const mixed = timeOf("Device ID,Application,Report date\nFIN-02,ChatGPT,12/22/2026\nFIN-03,Claude,next week\nFIN-04,Claude,\n");
  assert.equal(mixed.column, "Report date");
  assert.equal(mixed.newest, null);
  assert.equal(mixed.unreadable, 2);
  assert.equal(mixed.stale, false);
  assert.equal(timeOf("Device ID,Application,Report date\nFIN-02,ChatGPT,2027-03-01\n").future, true);
});

test("the source-time column is not sent as a field and is not listed as ignored by the format", () => {
  const { detected, mapped } = preview("Device ID,Application,Report date\nFIN-02,ChatGPT,2026-12-28\n");
  assert.deepEqual(Object.keys(mapped.rows[0]).sort(), ["device_id", "product"]);
  assert.deepEqual(detected.unmapped, ["Report date"]);       // the console lists it as the source time instead
});

test("a header set that fits no format is reported, not guessed", () => {
  const parsed = parseCsv("Colour,Size\nred,9\n");
  const detected = detectFormat(parsed.headers, formats);
  assert.equal(detected.format, null);
  assert.deepEqual(detected.missing, []);
});

test("normalises product names the way the server does", () => {
  assert.equal(productToken("Cursor 0.48.2 (x64)"), "cursor");
  assert.equal(productToken("  LM   Studio  "), "lm studio");
  assert.equal(matchProduct(catalog, "ChatGPT", "OpenAI").key, "chatgpt-desktop");
  assert.equal(matchProduct(catalog, "Claude", "Somebody Else").status, "ambiguous");
  assert.equal(matchProduct(catalog, "Microsoft Excel", "Microsoft").status, "unmatched");
});

test("an access export is read as permissions, with what it does not show said beside it", () => {
  const { detected, mapped, summary } = preview(sample("workspace-8-access-week-2.csv"));
  assert.equal(detected.format.id, "access_grants");
  assert.equal(mapped.rows.length, 5);
  assert.deepEqual(mapped.rows[4], { asset_key: "A-2", resource: "mail-out", operation: "send", resource_name: "Outside recipients", resource_type: "external" });
  assert.deepEqual([summary.grain, summary.assets, summary.resources, summary.products.length], ["access", 2, 4, 0]);
  assert.ok(summary.notes.some((n) => n.includes("not evidence that the access was used")));
  assert.ok(summary.notes.some((n) => n.includes("not confirmation that access was removed")));
  // A spelling a granting system might use is read as the operation it means; one nobody listed is a rejected value, not a guess.
  const spelled = preview("Asset ID,Target,Permission\nA-1,share-1,Editor\nA-1,share-1,owner\n");
  assert.deepEqual(spelled.mapped.rows, [{ asset_key: "A-1", resource: "share-1", operation: "write" }]);
  assert.equal(spelled.mapped.errors.length + spelled.mapped.warnings.length, 1);
  const body = buildImportRequest({ source: "access", format: "access_grants", collectedAt: "2026-12-24T00:00:00Z", rows: mapped.rows }, formats);
  assert.deepEqual(Object.keys(body.rows[0]).sort(), ["asset_key", "operation", "resource", "resource_name", "resource_type"]);
});

test("the preview module contains no network or storage call", () => {
  const source = readFileSync(join(WEB, "preview.js"), "utf8");
  for (const token of ["fetch", "XMLHttpRequest", "WebSocket", "sendBeacon", "EventSource", "localStorage"]) {
    assert.ok(!source.includes(token), token);
  }
});

test("the whole preview ran without touching the network", () => {
  for (const name of ["device-software-week-1.csv", "device-software-week-2.csv", "application-summary.csv",
    "staff-roster.csv", "untrusted-names.csv"]) {
    assert.ok(preview(sample(name)).summary);
  }
});
