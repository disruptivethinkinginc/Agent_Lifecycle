// What the browser's own file reader makes of some text, for the setup package's tests.
// Reads { files: { name: csvText }, peopleByName } on standard input and prints, for each file, the layout it
// was read as, the keys worked out from names, the rows kept and the rows left out. No network, no storage.
import { readFileSync } from "node:fs";

import { detectFormat, fitFormat, mapRows, parseCsv, summarize } from "../deputyguard/web/preview.js";
import { catalog, formats } from "./helpers.mjs";

const forbidden = (name) => () => { throw new Error(`${name} was called during a local preview`); };
globalThis.fetch = forbidden("fetch");
globalThis.XMLHttpRequest = forbidden("XMLHttpRequest");

const input = JSON.parse(readFileSync(0, "utf8"));
const out = {};
for (const [name, text] of Object.entries(input.files)) {
  const parsed = parseCsv(text);
  let fit = detectFormat(parsed.headers, formats);
  const forced = (input.as || {})[name];
  if (forced) {
    const format = formats.find((f) => f.id === forced.format);
    fit = { format, ...fitFormat(parsed.headers, format, forced.picked || {}) };
  }
  if (!fit.format || fit.missing.length) {
    out[name] = { format: null, closest: fit.closest || (fit.format && fit.format.id) || null,
      candidates: fit.candidates || [], missing: fit.missing, rows: 0, errors: [] };
    continue;
  }
  const mapped = mapRows(parsed, fit.format, fit.mapping, { peopleByName: Boolean(input.peopleByName) });
  const summary = summarize(fit.format, mapped.rows, catalog);
  out[name] = { format: fit.format.id, derived: fit.derived, mapping: fit.mapping, rows: mapped.rows.length,
    kept: mapped.rows, errors: mapped.errors, byName: summary.byName, names: summary.names, users: summary.users };
}
process.stdout.write(JSON.stringify(out));
