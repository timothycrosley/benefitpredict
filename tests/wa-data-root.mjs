import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
export const WA_DATA = fs.existsSync(path.join(ROOT, "site/wa/king/data/plans.json"))
  ? path.join(ROOT, "site/wa")
  : path.join(ROOT, "build/wa-site-r2/WA");
export const WA_DATA_URL = pathToFileURL(WA_DATA + path.sep);
export const waDataPath = (rel) => path.join(WA_DATA, rel);
export const waDataUrl = (rel) => new URL(rel.replace(/^\/+/, ""), WA_DATA_URL);
