// Browser-local file preview.
//
// Everything in this module runs on text the operator has already chosen in the page. It parses,
// maps columns, groups products and builds the request that an explicit, separate action may
// later send. It has no way to send anything itself: it loads no other module and uses no
// network, storage or page interface. The server checks every row again on arrival.

export const ROW_LIMIT = 5000;
const NO_TEAM = "No team recorded";

// --- CSV ---------------------------------------------------------------------------------------

// Returns { headers, rows, truncated }. Rows are arrays of text. Blank lines are skipped.
export function parseCsv(text, limit = ROW_LIMIT) {
  let source = String(text);
  if (source.charCodeAt(0) === 0xfeff) source = source.slice(1);
  const records = [];
  let record = [];
  let cell = "";
  let quoted = false;
  let truncated = false;

  const endRecord = () => {
    record.push(cell);
    cell = "";
    const blank = record.length === 1 && record[0] === "";
    if (!blank) {
      if (records.length > limit) truncated = true;
      else records.push(record);
    }
    record = [];
  };

  for (let i = 0; i < source.length && !truncated; i += 1) {
    const ch = source[i];
    if (quoted) {
      if (ch === '"') {
        if (source[i + 1] === '"') { cell += '"'; i += 1; } else quoted = false;
      } else cell += ch;
    } else if (ch === '"' && cell === "") quoted = true;
    else if (ch === ",") { record.push(cell); cell = ""; }
    else if (ch === "\n") endRecord();
    else if (ch === "\r") { if (source[i + 1] === "\n") i += 1; endRecord(); }
    else cell += ch;
  }
  if (!truncated && (cell !== "" || record.length > 0)) endRecord();

  const [headers = [], ...rows] = records;
  return { headers: headers.map((h) => h.trim()), rows, truncated };
}

// --- column mapping ----------------------------------------------------------------------------

const normalHeader = (value) => String(value).toLowerCase().replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();

function mapFormat(headers, format) {
  const taken = new Set();
  const mapping = {};
  for (const field of format.fields) {
    const wanted = new Set([field.name, ...(field.synonyms || [])].map(normalHeader));
    const header = headers.find((h) => !taken.has(h) && wanted.has(normalHeader(h)));
    if (header !== undefined) { mapping[field.name] = header; taken.add(header); }
  }
  const missing = format.fields.filter((f) => f.required && !(f.name in mapping)).map((f) => f.name);
  return { mapping, missing, unmapped: headers.filter((h) => !taken.has(h)) };
}

// Picks the format whose required columns are all present. Nothing is guessed: if no format
// fits, `format` is null and `missing` names what the closest one lacks.
export function detectFormat(headers, formats) {
  let best = null;
  let closest = null;
  for (const format of formats) {
    const fit = { format, ...mapFormat(headers, format) };
    const mapped = Object.keys(fit.mapping).length;
    if (fit.missing.length === 0) {
      if (!best || mapped > Object.keys(best.mapping).length) best = fit;
    } else if (mapped > 0 && (!closest || mapped > Object.keys(closest.mapping).length)) closest = fit;
  }
  if (best) return best;
  if (closest) return { format: null, closest: closest.format.id, mapping: {}, unmapped: [...headers], missing: closest.missing };
  return { format: null, closest: null, mapping: {}, unmapped: [...headers], missing: [] };
}

function readValue(field, raw) {
  const value = raw.trim();
  if (value === "") return { empty: true };
  if (field.type === "integer") {
    return /^\d{1,9}$/.test(value) ? { value: Number(value) } : { invalid: true };
  }
  if (field.type === "date") {
    return /^\d{4}-\d{2}-\d{2}$/.test(value) ? { value } : { invalid: true };
  }
  if (field.values) {
    const wanted = value.toLowerCase();
    for (const [canonical, spellings] of Object.entries(field.values)) {
      if (canonical === wanted || spellings.includes(wanted)) return { value: canonical };
    }
    return { unrecognised: true };
  }
  return { value };
}

// Returns { rows, errors, warnings }. A row keeps only mapped, non-empty fields. A row that lacks
// a required field, has a malformed number or date, or spells a required choice in a way the format
// does not list is left out and reported by row number and field name. An optional status the format
// does not recognise is dropped and reported as a warning.
export function mapRows(parsed, format, mapping) {
  const index = {};
  for (const [name, header] of Object.entries(mapping)) index[name] = parsed.headers.indexOf(header);
  const rows = [];
  const errors = [];
  const warnings = [];
  parsed.rows.forEach((cells, position) => {
    const number = position + 1;
    const row = {};
    const missing = [];
    const invalid = [];
    const dropped = [];
    for (const field of format.fields) {
      const at = index[field.name];
      const read = at === undefined || at < 0 ? { empty: true } : readValue(field, cells[at] === undefined ? "" : cells[at]);
      if (read.invalid || (read.unrecognised && field.required)) invalid.push(field.name);
      else if (read.unrecognised) dropped.push(field.name);
      else if (read.empty) { if (field.required) missing.push(field.name); }
      else row[field.name] = read.value;
    }
    if (missing.length) errors.push({ row: number, fields: missing, reason: "missing" });
    else if (invalid.length) errors.push({ row: number, fields: invalid, reason: "invalid" });
    else {
      rows.push(row);
      if (dropped.length) warnings.push({ row: number, fields: dropped, reason: "unrecognised_value" });
    }
  });
  return { rows, errors, warnings };
}

// --- source time -------------------------------------------------------------------------------

export const STALE_AFTER_DAYS = 8;

// When the export says it was taken: the newest readable date in one optional column the format
// names. `now` is passed in (milliseconds), so this module still reads no clock of its own.
// Returns { column, newest, unreadable, ageDays, stale, future }.
export function sourceTime(parsed, format, now) {
  const wanted = new Set(((format.source_time && format.source_time.synonyms) || []).map(normalHeader));
  const column = parsed.headers.find((header) => wanted.has(normalHeader(header)));
  if (column === undefined) return { column: null, newest: null, unreadable: 0, ageDays: null, stale: false, future: false };
  const at = parsed.headers.indexOf(column);
  let newest = null;
  let unreadable = 0;
  for (const cells of parsed.rows) {
    const value = (cells[at] === undefined ? "" : cells[at]).trim();
    if (value === "") continue;
    const match = /^(\d{4}-\d{2}-\d{2})(?:[T ][0-9:.]+(?:Z|[+-]\d{2}:?\d{2})?)?$/.exec(value);
    if (!match || Number.isNaN(Date.parse(`${match[1]}T00:00:00Z`))) { unreadable += 1; continue; }
    if (newest === null || match[1] > newest) newest = match[1];
  }
  const ageDays = newest === null ? null : Math.floor((now - Date.parse(`${newest}T00:00:00Z`)) / 86400000);
  return { column, newest, unreadable, ageDays, stale: ageDays !== null && ageDays > STALE_AFTER_DAYS,
    future: ageDays !== null && ageDays < 0 };
}

// --- product matching: the same rule the server applies ---------------------------------------------

const PARENTHETICAL = /[(\[][^)\]]*[)\]]/g;
const VERSION = /\bv?\d+(?:\.\d+)+(?:[-+][a-z0-9.]+)?\b/g;
const ARCH = /\b(?:x64|x86|arm64|amd64|64-bit|32-bit|win32|win64|setup|installer)\b/g;

export function productToken(name) {
  return String(name).toLowerCase()
    .replace(PARENTHETICAL, " ").replace(VERSION, " ").replace(ARCH, " ")
    .replace(/[\s_]+/g, " ").replace(/^[ -]+|[ -]+$/g, "");
}

const indexes = new WeakMap();

function byName(catalog) {
  if (!indexes.has(catalog)) {
    const index = new Map();
    for (const entry of catalog.products) {
      for (const name of entry.names) {
        const token = productToken(name);
        if (!index.has(token)) index.set(token, []);
        index.get(token).push(entry);
      }
    }
    indexes.set(catalog, index);
  }
  return indexes.get(catalog);
}

// A match says the product is AI capable. It says nothing about whether anyone used it.
export function matchProduct(catalog, name, publisher) {
  const token = productToken(name);
  const fallback = { key: `name:${token}`, entry: null, aiCapable: false };
  const candidates = byName(catalog).get(token) || [];
  if (candidates.length === 0) return { ...fallback, status: "unmatched" };
  if (candidates.length > 1) return { ...fallback, status: "ambiguous" };
  const entry = candidates[0];
  const expected = entry.publishers || [];
  if (publisher && expected.length) {
    const reported = String(publisher).toLowerCase();
    if (!expected.some((p) => reported.includes(p))) return { ...fallback, status: "ambiguous" };
  }
  return { key: entry.id, status: "catalog", entry, aiCapable: true };
}

// --- what the file says, before anything is sent -----------------------------------------------

export function summarize(format, rows, catalog) {
  const summary = {
    grain: format.grain, devices: null, aiProducts: 0, products: [], notes: [],
    people: null, departed: null, withEndDate: null, assets: null, resources: null,
  };
  if (format.says) summary.notes.push(format.says);

  if (format.grain === "access") {
    summary.assets = new Set(rows.map((r) => r.asset_key)).size;
    summary.resources = new Set(rows.map((r) => r.resource)).size;
    summary.notes.push("A row says what a source permits. It is not evidence that the access was used.");
    summary.notes.push("A row missing from one file is not confirmation that access was removed.");
    return summary;
  }

  if (format.grain === "register") {
    summary.assets = new Set(rows.map((r) => r.asset_key)).size;
    summary.notes.push("An owner is matched to the roster by staff identifier. A name alone identifies nobody.");
    return summary;
  }

  if (format.grain === "people") {
    summary.people = new Set(rows.map((r) => r.person_id)).size;
    summary.departed = rows.filter((r) => r.status === "departed").length;
    summary.withEndDate = rows.filter((r) => r.end_date).length;
    summary.notes.push("People are matched to assets by staff identifier. A matching name is never enough.");
    return summary;
  }

  const groups = new Map();
  const allDevices = new Set();
  for (const row of rows) {
    const match = matchProduct(catalog, row.product, row.publisher || null);
    if (!groups.has(match.key)) {
      groups.set(match.key, {
        key: match.key, name: match.entry ? match.entry.name : String(row.product), match: match.status,
        aiCapable: match.aiCapable, deviceSet: new Set(), reported: 0, teams: {},
      });
    }
    const group = groups.get(match.key);
    if (format.grain === "device") {
      if (!group.deviceSet.has(row.device_id)) {
        group.deviceSet.add(row.device_id);
        const team = row.team || NO_TEAM;
        group.teams[team] = (group.teams[team] || 0) + 1;
      }
      allDevices.add(row.device_id);
    } else group.reported += row.device_count;
  }

  const device = format.grain === "device";
  summary.products = [...groups.values()].map((g) => ({
    key: g.key, name: g.name, match: g.match, aiCapable: g.aiCapable,
    devices: device ? g.deviceSet.size : null, reportedDevices: device ? null : g.reported, teams: g.teams,
  })).sort((a, b) => Number(b.aiCapable) - Number(a.aiCapable) || a.name.localeCompare(b.name));
  summary.aiProducts = summary.products.filter((p) => p.aiCapable).length;
  if (device) {
    summary.devices = allDevices.size;
    summary.notes.push("Only devices that appear in this file are counted. A device with no row is not shown as clean.");
  } else {
    summary.notes.push("This file gives a count of devices per product. It names no device, so no device or person will be assigned.");
  }
  if (summary.products.some((p) => p.match === "ambiguous")) {
    summary.notes.push("Some names resemble a catalog product from a different publisher. They are left unmatched.");
  }
  return summary;
}

// --- the request an explicit action may send ------------------------------------------------------

// Builds the body from mapped rows only. The original file, its unmapped columns and its name
// are not part of it. A row carrying any field the format does not list is refused here.
export function buildImportRequest({ source, format, collectedAt, rows }, formats) {
  const definition = formats.find((f) => f.id === format);
  if (!definition) throw new Error(`"${format}" is not a known format`);
  const allowed = new Set(definition.fields.map((f) => f.name));
  const clean = rows.map((row) => {
    const out = {};
    for (const [name, value] of Object.entries(row)) {
      if (!allowed.has(name)) throw new Error(`"${name}" is not part of the ${format} format`);
      if (value !== undefined && value !== null && value !== "") out[name] = value;
    }
    return out;
  });
  return { source, format, collected_at: collectedAt, rows: clean };
}
