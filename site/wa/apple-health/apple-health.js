// Apple Health (Medicaid) managed care comparison. Render functions are pure so tests can run them in Node.
export const esc = value => String(value).replace(/[&<>"']/g, c => "&#" + c.charCodeAt(0) + ";");

const MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
export function asOf(src) {
  const [y, m, d] = src.date.split("-").map(Number);
  const when = d ? `${MONTHS[m-1]} ${d}, ${y}` : `${MONTHS[m-1]} ${y}`;
  return {published:"Published ", effective:"Effective ", retrieved:"Checked "}[src.kind] + when;
}

export function cite(data, ids) {
  return ids.map(id => {
    const src = data.sources[id];
    if (!src || !/^https:\/\//.test(src.url)) return "";
    return `<a class="cite" href="${esc(src.url)}" target="_blank" rel="noreferrer" title="${esc(src.title)}">${esc(src.short)} · ${esc(asOf(src))}</a>`;
  }).filter(Boolean).join(" ");
}

export function regionFor(data, county) {
  const id = data.counties[county];
  return data.regions.find(r => r.id === id) ?? null;
}

export function plansFor(data, county) {
  const region = regionFor(data, county);
  return region ? data.plans.filter(p => region.plans.includes(p.id)) : [];
}

const head = plans => `<thead><tr><th scope="col"><span class="sr-only">Topic</span></th>${plans.map(p =>
  `<th scope="col">${esc(p.name)}</th>`).join("")}</tr></thead>`;

/** One collapsed line per kind of benefit, saying how many plans offer it. Open one to compare the plans. */
export function extrasTable(data, plans) {
  if (!plans.length) return "<p class='note'>Choose a county to see its plans.</p>";
  return data.categories.map(cat => {
    const offering = plans.filter(p => (data.extras[p.id] ?? []).some(e => e.cat === cat.id)).length;
    if (!offering) return "";
    const cells = plans.map(p => {
      const items = (data.extras[p.id] ?? []).filter(e => e.cat === cat.id);
      if (!items.length) return `<td class="none">None listed</td>`;
      return `<td><ul>${items.map(e => `<li><strong>${esc(e.name)}</strong> ${esc(e.detail)} ${cite(data, e.sources)}</li>`).join("")}</ul></td>`;
    });
    return `<details class="more extra-cat"><summary>${esc(cat.name)} <span class="muted small">in ${offering} of ${plans.length} plans</span></summary>
      <div class="scroll" tabindex="0" role="region" aria-label="${esc(cat.name)} by plan"><table class="ah-table" style="--plans:${plans.length}">${head(plans)}<tbody><tr><th scope="row">${esc(cat.name)}</th>${cells.join("")}</tr></tbody></table></div></details>`;
  }).join("");
}

/** Services most people look up first, offered as one-tap picks before a search. */
export const COMMON_SERVICES = ["imaging", "therapy", "dme", "sleep", "counseling", "out-of-network"];

export function matchServices(data, query) {
  const words = String(query ?? "").toLowerCase().split(/\s+/).filter(Boolean);
  return data.services.filter(s => words.every(w => s.name.toLowerCase().includes(w) || s.id.includes(w)));
}

export function priorAuthTable(data, plans, query = "") {
  if (!plans.length) return "";
  if (!String(query).trim()) {
    const picks = COMMON_SERVICES.map(id => data.services.find(s => s.id === id)).filter(Boolean);
    return `<p class="small">Search above, or pick a common one:</p>
      <p class="picks">${picks.map(s => `<button type="button" class="chip" data-service="${esc(s.name)}">${esc(s.name)}</button>`).join(" ")}</p>
      <details class="more"><summary>Show all ${data.services.length} services</summary>${priorAuthRows(data, plans, data.services)}</details>`;
  }
  const services = matchServices(data, query);
  if (!services.length) return `<p class="note">No matching service. Try a broader word, or ask the plan.</p>`;
  return priorAuthRows(data, plans, services);
}

function priorAuthRows(data, plans, services) {
  const rows = services.map(s => `<tr><th scope="row">${esc(s.name)}</th>${plans.map(p => {
    const cell = data.priorAuth[s.id][p.id];
    return `<td><span class="pa pa-${esc(cell.status)}">${esc(data.statuses[cell.status])}</span> ${esc(cell.detail)} ${cite(data, [cell.source])}</td>`;
  }).join("")}</tr>`);
  return `<div class="scroll" tabindex="0" role="region" aria-label="Prior authorization by plan"><table class="ah-table pa-table" style="--plans:${plans.length}">${head(plans)}<tbody>${rows.join("")}</tbody></table></div>`;
}

export function contacts(data, plans) {
  return `<ul class="ah-plans">${plans.map(p => `<li><strong>${esc(p.name)}</strong>
    <span class="muted">${esc(p.legal)}</span>
    <a href="tel:${esc(p.phone.replace(/\D/g, ""))}">${esc(p.phone)}</a> ${cite(data, [p.phoneSource])}
    ${cite(data, [p.extras]).replace(">Plan page", ">Extras page")}</li>`).join("")}</ul>`;
}

export function regionNote(data, county) {
  const region = regionFor(data, county);
  if (!region) return "";
  const missing = data.plans.filter(p => !region.plans.includes(p.id)).map(p => p.name);
  return `${esc(county)} County is in the ${esc(region.name)} region, which has ${region.plans.length} plans.` +
    (missing.length ? ` ${esc(missing.join(", "))} is not offered here.` : "") + " " + cite(data, data.regionSources);
}

if (typeof document !== "undefined") {
  const $ = id => document.getElementById(id);
  const data = await fetch("./data/plans.json").then(r => r.json());
  const counties = Object.keys(data.counties);
  const slug = c => c.toLowerCase().replaceAll(" ", "-");
  for (const c of counties) $("county").add(new Option(c + " County", c));
  for (const s of data.services) $("services").append(new Option(s.name));
  const wanted = new URLSearchParams(location.search).get("county");
  $("county").value = counties.find(c => slug(c) === wanted) ?? "King";
  $("reviewed").textContent = asOf({date: data.reviewed, kind: "retrieved"}).replace("Checked", "Sources checked");

  const render = () => {
    const county = $("county").value;
    const plans = plansFor(data, county);
    $("region").innerHTML = regionNote(data, county);
    $("contacts").innerHTML = contacts(data, plans);
    $("extras").innerHTML = extrasTable(data, plans);
    $("pa").innerHTML = priorAuthTable(data, plans, $("service").value);
    const url = new URL(location.href);
    url.searchParams.set("county", slug(county));
    history.replaceState(null, "", url);
  };
  $("county").addEventListener("change", render);
  $("service").addEventListener("input", () => {
    $("pa").innerHTML = priorAuthTable(data, plansFor(data, $("county").value), $("service").value);
  });
  $("pa").addEventListener("click", (e) => {
    const pick = e.target.closest("[data-service]");
    if (!pick) return;
    $("service").value = pick.dataset.service;
    $("pa").innerHTML = priorAuthTable(data, plansFor(data, $("county").value), $("service").value);
    $("service").focus();
  });
  render();
}
