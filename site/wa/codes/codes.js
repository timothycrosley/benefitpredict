// Billing code prices from the published WA release (see ./release.js).
import { release } from "./release.js";
// The release lives on R2; a local preview server serves the same files at /releases/.
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const money = c => "$" + (c / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const local = ["localhost", "127.0.0.1"].includes(location.hostname);
const BASE = local ? `/releases/${release.version}/WA/` : release.base;
$("dataset").href = release.dataset;

async function read(name) {
  const r = await fetch(BASE + name + ".json.gz");
  if (!r.ok) throw new Error(`${name}: ${r.status}`);
  const blob = await r.blob();
  const head = new Uint8Array(await blob.slice(0, 2).arrayBuffer());
  // Served as gzip bytes; a proxy may already have decoded them.
  return head[0] === 0x1f && head[1] === 0x8b
    ? new Response(blob.stream().pipeThrough(new DecompressionStream("gzip"))).json()
    : JSON.parse(await blob.text());
}

const index = await read("index");
const labels = new Map();
for (const [key, g] of Object.entries(index.groups)) {
  const label = `${g.name} · ${g.codes.join(", ")}`;
  labels.set(label, g.codes);
  $("groups").append(new Option(label));
}
const slug = c => c.toLowerCase().replaceAll(" ", "-");
for (const c of index.counties) $("county").add(new Option(c, slug(c)));
const params = new URLSearchParams(location.search);
$("county").value = index.counties.map(slug).includes(params.get("county")) ? params.get("county") : "king";
if (params.get("codes")) $("service").value = params.get("codes");

let book, version = 0;
const parts = new Map();

function clear() { version++; $("results").replaceChildren(); $("status").textContent = ""; }

async function loadCounty() {
  clear();
  const v = version;
  $("search").disabled = true;
  const county = $("county").value;
  $("county-link").href = `../${county}/`;
  $("county-link").textContent = $("county").selectedOptions[0].text + " County";
  const data = await read(county + "/plans");
  if (v !== version) return;
  book = data;
  parts.clear();
  const years = Object.keys(data).filter(k => /^\d{4}$/.test(k)).sort().reverse();
  $("year").replaceChildren(...years.map(y => new Option(y, y)));
  listPlans();
}

function listPlans() {
  const plans = book[$("year").value].plans.slice().sort((a, b) => (a.carrier + a.name).localeCompare(b.carrier + b.name));
  $("plan").replaceChildren(new Option("All plans in this county", ""), ...plans.map(p => new Option(`${index.networks[p.network] ? "" : "(no prices) "}${p.carrier} · ${p.name} · ${p.metal}`, p.id)));
  $("search").disabled = false;
}

function codesFrom(text) {
  if (labels.has(text)) return labels.get(text);
  return [...new Set(text.toUpperCase().split(/[\s,;]+/).map(c => /^\d{3}$/.test(c) ? "MS-DRG-" + c : c).filter(c => Object.hasOwn(index.codes, c)))];
}

async function search(event) {
  event?.preventDefault();
  clear();
  const v = version, county = $("county").value, year = $("year").value;
  const codes = codesFrom($("service").value.trim());
  if (!codes.length) { $("status").textContent = "Choose a listed service group or enter a billing code we have prices for."; return; }
  const plans = book[year].plans.filter(p => !$("plan").value || p.id === $("plan").value);
  const networks = new Set(plans.map(p => p.network).filter(n => index.networks[n]));
  if (!networks.size) { $("status").textContent = "No prices are available for this plan's network."; return; }
  const sections = [];
  for (const code of codes) {
    const group = index.groups[index.codes[code]];
    if (!parts.has(group.part)) parts.set(group.part, await read(`${county}/${group.part}`));
    if (v !== version) return;
    const rows = (parts.get(group.part)[code] || []).filter(r => networks.has(r[1])).sort((a, b) => a[5][0] - b[5][0]);
    sections.push([code, group, rows]);
  }
  const total = sections.reduce((n, s) => n + s[2].length, 0);
  const dates = [...networks].map(n => `${n} ${index.networks[n].date || "date not given"}`).join(" · ");
  $("status").textContent = `${total} price${total === 1 ? "" : "s"} · disclosures: ${dates}`;
  for (const [code, group, rows] of sections) {
    const div = document.createElement("div");
    div.className = "panel code";
    const body = rows.map(([pid, net, basis, role, mode, cents]) => {
      const [name, city, offices] = book.providers[pid];
      const where = offices > 1 ? `${city} · ${offices} locations in county` : city;
      const tags = [
        cents.length > 1 && cents.at(-1) > 1.3 * cents[0] ? "over 30% spread" : "",
        book.referrals[pid]?.includes(net) ? "check referral" : "",
        index.networks[net].link !== "verified" ? index.networks[net].link : "",
      ].filter(Boolean).map(t => `<span class="tag">${esc(t)}</span>`).join("");
      return `<tr><td>${esc(name)}<br><span class="muted small">${esc(where)}</span>${tags ? "<br>" + tags : ""}</td>
        <td>${esc(net)}</td><td class="hide-narrow">${esc(basis)}${mode ? " · " + esc(mode) : ""}</td>
        <td class="price">${cents.map(money).join("<br>")}</td></tr>`;
    }).join("");
    div.innerHTML = `<h3>${esc(code)} · ${esc(group.name)}</h3>
      ${rows.length ? `<table><thead><tr><th>Billing group</th><th>Network</th><th class="hide-narrow">Rate basis</th><th class="price">Price</th></tr></thead><tbody>${body}</tbody></table>`
        : `<p class="muted">No prices for this code in ${esc($("county").selectedOptions[0].text)} County on this plan's network.</p>`}`;
    $("results").append(div);
  }
}

$("county").onchange = loadCounty;
$("year").onchange = () => { clear(); listPlans(); };
$("plan").onchange = clear;
$("form").onsubmit = search;
await loadCounty();
if (params.get("codes")) search();
