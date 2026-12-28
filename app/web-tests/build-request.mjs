// Usage: node build-request.mjs <csv file> <collected_at>. Prints the import request the console would send.
import { readFileSync } from "node:fs";
import { buildImportRequest, detectFormat, mapRows, parseCsv } from "../deputyguard/web/preview.js";
import { formats } from "./helpers.mjs";

const [file, collectedAt] = process.argv.slice(2);
const parsed = parseCsv(readFileSync(file, "utf8"));
const detected = detectFormat(parsed.headers, formats);
const mapped = mapRows(parsed, detected.format, detected.mapping);
process.stdout.write(JSON.stringify(buildImportRequest({
  source: detected.format.source, format: detected.format.id, collectedAt, rows: mapped.rows,
}, formats)));
