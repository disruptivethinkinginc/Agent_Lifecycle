// Reads [[name, publisher], ...] on stdin and prints [[key, status], ...] using the browser's matcher.
import { readFileSync } from "node:fs";
import { matchProduct } from "../deputyguard/web/preview.js";
import { catalog } from "./helpers.mjs";

const vectors = JSON.parse(readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(vectors.map(([name, publisher]) => {
  const match = matchProduct(catalog, name, publisher || null);
  return [match.key, match.status];
})));
