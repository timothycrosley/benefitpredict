// Local preview serves the same compressed objects with Content-Encoding: gzip.
const origin = ["localhost", "127.0.0.1"].includes(location.hostname)
  ? location.origin : "https://data.benefitpredict.org";
const base = origin + "/releases/wa-workplace-cigna-2026.10.1/WA/";
const form = document.querySelector("form");
const output = document.querySelector("section");
const usd = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"});
let request = 0;
let catalog;

async function read(key) {
  const response = await fetch(base + key + ".json.gz", {credentials: "omit"});
  if (!response.ok) throw new Error("Unavailable");
  return response.json();
}

function card(names, [id, basis, groups, low, median, high]) {
  const article = document.createElement("article");
  const title = document.createElement("h3");
  title.textContent = names[id] + (basis ? " · Fee schedule" : " · Negotiated");
  const text = document.createElement("p");
  text.textContent = usd.format(median / 100) + " median · " +
    usd.format(low / 100) + " to " + usd.format(high / 100) +
    " middle range · " + groups.toLocaleString("en-US") + " billing groups";
  article.append(title, text);
  return article;
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  const current = ++request;
  const code = form.elements.code.value.trim().toUpperCase();
  if (!/^(?:[0-9]{5}|[A-CE-Z][0-9]{4})$/.test(code)) {
    output.textContent = "Enter five digits or a non-dental HCPCS letter followed by four digits.";
    return;
  }
  output.textContent = "Looking up " + code + "…";
  try {
    catalog ??= await read("index");
    const prefix = code.slice(0, 2);
    const rows = catalog.prefixes.includes(prefix) ? (await read(prefix))[code] : null;
    if (current !== request) return;
    output.textContent = rows?.length ? "Results for " + code : "No qualifying rates for " + code + ".";
    for (const row of rows || []) output.append(card(catalog.networks, row));
  } catch {
    if (current === request) output.textContent = "Couldn’t load workplace rates. Please try again.";
  }
});
