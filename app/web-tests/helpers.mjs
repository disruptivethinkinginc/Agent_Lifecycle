// Shared setup for the browser-module tests. Reads the same static files the console serves.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
export const WEB = join(here, "..", "deputyguard", "web");
export const SAMPLES = join(here, "..", "samples");
export const catalog = JSON.parse(readFileSync(join(WEB, "catalog.json"), "utf8"));
export const formats = JSON.parse(readFileSync(join(WEB, "formats.json"), "utf8")).formats;
export const sample = (name) => readFileSync(join(SAMPLES, name), "utf8");
