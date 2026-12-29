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

// A key worked out from a name, for a file that holds no staff number or asset key. The same rule
// runs on the server for something a person types in, so the same name gives the same key.
export const NAME_KEY = "name-";

export function nameKey(name) {
  const plain = String(name).normalize("NFKC").toLowerCase().replace(/\s+/g, " ").trim();
  let hash = 0x811c9dc5;
  for (const ch of plain) hash = Math.imul(hash ^ ch.codePointAt(0), 0x01000193) >>> 0;
  const tail = hash.toString(16).padStart(8, "0").slice(0, 6);
  const slug = plain.replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40).replace(/-+$/, "");
  return slug ? `${NAME_KEY}${slug}-${tail}` : `${NAME_KEY}${tail}`;
}

// Maps one format onto a file's headers. A field takes the header that matches its own name or the
// earliest of its synonyms, so "Device ID" is the device and "Device name" beside it is the name.
// `picked` holds columns a person chose by hand: { field: header }. `derived` names the required
// keys the file has no column for and that will be worked out from another column.
export function fitFormat(headers, format, picked = {}) {
  const taken = new Set();
  const mapping = {};
  for (const field of format.fields) {
    const header = picked[field.name];
    if (header !== undefined && headers.includes(header) && !taken.has(header)) { mapping[field.name] = header; taken.add(header); }
  }
  for (const field of format.fields) {
    if (field.name in mapping) continue;
    for (const wanted of [field.name, ...(field.synonyms || [])].map(normalHeader)) {
      const header = headers.find((h) => !taken.has(h) && normalHeader(h) === wanted);
      if (header !== undefined) { mapping[field.name] = header; taken.add(header); break; }
    }
  }
  const derived = format.fields
    .filter((f) => f.required && f.derive && !f.derive.when && !(f.name in mapping) && f.derive.from in mapping)
    .map((f) => f.name);
  const missing = format.fields
    .filter((f) => f.required && !(f.name in mapping) && !derived.includes(f.name)).map((f) => f.name);
  return { mapping, missing, derived, unmapped: headers.filter((h) => !taken.has(h)) };
}

// Picks the format whose required columns are all present. Nothing is guessed: if no format
// fits, `format` is null and `missing` names what the closest one lacks. A file with a name column
// and no key column fits only when one format reads more of it than any other; then `derived`
// names the key that will be worked out from the name. Two formats that read it equally well are
// not chosen between: `candidates` names them and a person says which it is.
export function detectFormat(headers, formats) {
  let best = null;
  let closest = null;
  const byName = [];
  const count = (fit) => Object.keys(fit.mapping).length;
  for (const format of formats) {
    const fit = { format, ...fitFormat(headers, format) };
    const mapped = count(fit);
    if (fit.missing.length === 0 && fit.derived.length === 0) {
      if (!best || mapped > count(best)) best = fit;
    } else if (fit.missing.length === 0 && mapped >= 2) byName.push(fit);
    else if (mapped > 0 && (!closest || mapped > count(closest))) closest = fit;
  }
  if (best) return best;
  const none = { format: null, mapping: {}, derived: [], unmapped: [...headers] };
  if (byName.length) {
    byName.sort((a, b) => count(b) - count(a));
    const top = byName.filter((fit) => count(fit) === count(byName[0]));
    if (top.length === 1) return top[0];
    return { ...none, closest: top[0].format.id, candidates: top.map((fit) => fit.format.id), missing: [] };
  }
  if (closest) return { ...none, closest: closest.format.id, missing: [...closest.missing, ...closest.derived] };
  return { ...none, closest: null, missing: [] };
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

// Returns { rows, errors, warnings, derived }. A row keeps only mapped, non-empty fields. A row that
// lacks a required field, has a malformed number or date, or spells a required choice in a way the
// format does not list is left out and reported by row number and field name. An optional status the
// format does not recognise is dropped and reported as a warning.
//
// Where the file has no column for a key the format can work out from a name, the key is worked out
// (`derived` counts them by field). Two rows that would get the same key cannot be told apart, so both
// are left out and reported as "same_name". An owner is matched by name only when `peopleByName` says
// the staff list itself is identified by name.
export function mapRows(parsed, format, mapping, options = {}) {
  const index = {};
  for (const [name, header] of Object.entries(mapping)) index[name] = parsed.headers.indexOf(header);
  const rows = [];
  const errors = [];
  const warnings = [];
  const derived = {};
  const keyed = new Map();
  const kept = [];
  parsed.rows.forEach((cells, position) => {
    const number = position + 1;
    const row = {};
    const missing = [];
    const invalid = [];
    const dropped = [];
    const absent = [];
    for (const field of format.fields) {
      const at = index[field.name];
      if (at === undefined || at < 0) absent.push(field);
      const read = at === undefined || at < 0 ? { empty: true } : readValue(field, cells[at] === undefined ? "" : cells[at]);
      if (read.invalid || (read.unrecognised && field.required)) invalid.push(field.name);
      else if (read.unrecognised) dropped.push(field.name);
      else if (read.empty) { if (field.required) missing.push(field.name); }
      else row[field.name] = read.value;
    }
    let key = null;
    for (const field of absent) {
      if (!field.derive || row[field.derive.from] === undefined) continue;
      if (field.derive.when ? !options.peopleByName : !field.required) continue;
      row[field.name] = nameKey(row[field.derive.from]);
      if (!field.derive.when) { key = { field: field.name, value: row[field.name] }; missing.splice(missing.indexOf(field.name), 1); }
      derived[field.name] = (derived[field.name] || 0) + 1;
    }
    if (missing.length) errors.push({ row: number, fields: missing, reason: "missing" });
    else if (invalid.length) errors.push({ row: number, fields: invalid, reason: "invalid" });
    else {
      kept.push({ number, row, dropped, key });
      if (key) keyed.set(key.value, (keyed.get(key.value) || 0) + 1);
    }
  });
  for (const item of kept) {
    if (item.key && keyed.get(item.key.value) > 1) {
      errors.push({ row: item.number, fields: [item.key.field], reason: "same_name" });
      derived[item.key.field] -= 1;
      continue;
    }
    rows.push(item.row);
    if (item.dropped.length) warnings.push({ row: item.number, fields: item.dropped, reason: "unrecognised_value" });
  }
  errors.sort((a, b) => a.row - b.row);
  return { rows, errors, warnings, derived };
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
    people: null, departed: null, withEndDate: null, assets: null, resources: null, jobs: null,
    names: {}, users: {}, byName: 0,
  };
  if (format.says) summary.notes.push(format.says);

  if (format.grain === "access") {
    summary.assets = new Set(rows.map((r) => r.asset_key)).size;
    summary.resources = new Set(rows.map((r) => r.resource)).size;
    summary.notes.push("A row says what a source permits. It is not evidence that the access was used.");
    summary.notes.push("A row missing from one file is not confirmation that access was removed.");
    return summary;
  }

  if (format.grain === "jobs") {
    summary.assets = new Set(rows.map((r) => r.asset_key)).size;
    summary.jobs = new Set(rows.map((r) => r.job)).size;
    summary.notes.push("A job that is listed could start its automation. The file does not say that it did.");
    summary.notes.push("A job missing from one file is not confirmation that it was removed.");
    return summary;
  }

  if (format.grain === "register") {
    summary.assets = new Set(rows.map((r) => r.asset_key)).size;
    summary.byName = rows.filter((r) => String(r.asset_key).startsWith(NAME_KEY)).length;
    summary.notes.push(summary.byName
      ? "This file has no key column, so each system is identified by its name. Two rows with the same name are left out, because they cannot be told apart."
      : "An owner is matched to the roster by staff identifier. A name alone identifies nobody.");
    return summary;
  }

  if (format.grain === "people") {
    summary.people = new Set(rows.map((r) => r.person_id)).size;
    summary.departed = rows.filter((r) => r.status === "departed").length;
    summary.withEndDate = rows.filter((r) => r.end_date).length;
    summary.byName = rows.filter((r) => String(r.person_id).startsWith(NAME_KEY)).length;
    summary.notes.push(summary.byName
      ? "This file has no staff number, so each person is identified by name. Two people with the same name are left out, because they cannot be told apart."
      : "People are matched to systems by staff identifier. A matching name is never enough.");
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
      if (row.device_name && !summary.names[row.device_id]) summary.names[row.device_id] = row.device_name;
      if (row.user && !summary.users[row.device_id]) summary.users[row.device_id] = row.user;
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
