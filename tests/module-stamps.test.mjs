// A module imported under two URLs (`engine.js?v=a` and `engine.js?v=b`, or with
// and without a stamp) is downloaded and run twice. Walk every Washington page's
// import graph and require one URL per module.
import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const site = new URL("../site/", import.meta.url);
const wa = new URL("wa/", site);
const local = url => url.href.startsWith(site.href);
const bare = url => url.href.split("?")[0];

const source = new Map();
function read(url) {
  const file = bare(url);
  if (!source.has(file)) source.set(file, readFileSync(fileURLToPath(file), "utf8"));
  return source.get(file);
}

// Static imports, re-exports and dynamic imports of relative paths.
function imports(code) {
  return [...code.matchAll(/(?:\bfrom\s*|\bimport\s*\(?\s*)(["'`])(\.{1,2}\/[^"'`]+)\1/g)].map(match => match[2]);
}

function moduleUrls(page) {
  const urls = new Map();
  const queue = [];
  const add = (specifier, base, importer) => {
    const url = new URL(specifier, base);
    // `?refresh=` + a timestamp is a deliberate re-fetch by the offline refresh.
    if (!local(url) || url.searchParams.has("refresh")) return;
    const file = bare(url);
    assert.ok(existsSync(fileURLToPath(file)), `${importer} imports missing ${specifier}`);
    if (!urls.has(file)) urls.set(file, new Map());
    const variants = urls.get(file);
    if (variants.has(url.href)) return;
    variants.set(url.href, importer);
    queue.push(url);
  };
  const html = read(page);
  for (const [tag] of html.matchAll(/<script\b[^>]*>/g)) {
    const src = tag.match(/\bsrc="([^"]+)"/)?.[1];
    if (src && /type="module"/.test(tag)) add(src, page, page.pathname);
  }
  for (const specifier of imports(html)) add(specifier, page, page.pathname);
  while (queue.length) {
    const url = queue.shift();
    for (const specifier of imports(read(url))) add(specifier, url, url.pathname.split("/site/").at(-1));
  }
  return urls;
}

const pages = readdirSync(wa, { recursive: true })
  .filter(name => name.endsWith(".html"))
  .map(name => new URL(name.split("\\").join("/"), wa));

test("the import scanner sees static and dynamic imports", () => {
  assert.deepEqual(
    imports('import { a } from "./a.js?v=1";\nimport "./b.js";\nexport * from \'../c.js\';\nawait import(`./d.js?v=2`);'),
    ["./a.js?v=1", "./b.js", "../c.js", "./d.js?v=2"],
  );
  const king = moduleUrls(new URL("king/index.html", wa));
  assert.ok(king.size > 30, `only ${king.size} modules found from the King County page`);
  assert.ok([...king.keys()].some(file => file.endsWith("/king/find.js")), "dynamic import not followed");
});

test("each Washington page loads every module under one URL", () => {
  assert.ok(pages.length >= 39 * 4, `only ${pages.length} pages found`);
  const problems = new Set();
  for (const page of pages) {
    for (const [file, variants] of moduleUrls(page)) {
      if (variants.size < 2) continue;
      const detail = [...variants].map(([url, importer]) => `${new URL(url).search || "no stamp"} from ${importer}`);
      problems.add(`${file.slice(site.href.length)}: ${detail.join("; ")}`);
    }
  }
  assert.deepEqual([...problems], [], "run: python3 scripts/wa_site_r2.py stamp");
});
