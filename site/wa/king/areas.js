// Enrollment filings and medical network documents answer different questions.
const states = {
  WA: "Washington", OR: "Oregon", ID: "Idaho", UT: "Utah", ND: "North Dakota",
  CA: "California", CO: "Colorado", DC: "Washington, D.C.", GA: "Georgia",
  HI: "Hawaii", MD: "Maryland", VA: "Virginia",
  AL: "Alabama", AK: "Alaska", AZ: "Arizona", AR: "Arkansas", CT: "Connecticut",
  DE: "Delaware", FL: "Florida", IL: "Illinois", IN: "Indiana", IA: "Iowa", KS: "Kansas",
  KY: "Kentucky", LA: "Louisiana", ME: "Maine", MA: "Massachusetts", MI: "Michigan",
  MN: "Minnesota", MS: "Mississippi", MO: "Missouri", MT: "Montana", NE: "Nebraska",
  NV: "Nevada", NH: "New Hampshire", NJ: "New Jersey", NM: "New Mexico", NY: "New York",
  NC: "North Carolina", OH: "Ohio", OK: "Oklahoma", PA: "Pennsylvania", RI: "Rhode Island",
  SC: "South Carolina", SD: "South Dakota", TN: "Tennessee", TX: "Texas", VT: "Vermont",
  WV: "West Virginia", WI: "Wisconsin", WY: "Wyoming",
};
export function travelDestinations(data, plans, year) {
  const documented = new Set(plans.flatMap(plan => areaInfo(data, plan, year)?.outside ?? []));
  return Object.entries(states)
    .filter(([code]) => code !== "WA" && documented.has(code))
    .sort((a, b) => a[1].localeCompare(b[1]));
}

export function travelStates(value, destinations) {
  const allowed = new Set(destinations.map(([code]) => code));
  return Array.isArray(value) ? [...new Set(value.filter(code => allowed.has(code)))] : [];
}

export function matchesTravel(data, plan, year, selected) {
  if (!selected.length) return true;
  const info = areaInfo(data, plan, year);
  return selected.every(code => info?.outside.includes(code));
}

const names = codes => codes.map(s => states[s] || s).join(", ");
const unknown = "Check the provider directory for routine care";
const cms = "https://www.cms.gov/marketplace/resources/data/state-based-public-use-files";
const ambetter = "https://www.ambetterhealth.com/en/wa/json-file-directory/";

export function areaInfo(data, plan, year) {
  const book = data?.years[year];
  const filing = book?.plans[plan.id];
  if (!filing) return null;
  const group = book.networks[plan.carrier];
  // Ambetter associates some national organizations with many addresses. Keep
  // out-of-state addresses separate until a network document confirms access.
  const cities = filing.cities ? { WA: filing.cities.WA } : group?.cities || {};
  const counties = group?.counties || [];
  const outside = group?.states || Object.keys(cities).filter(s => s !== "WA");
  const info = { ...filing, cities, counties, outside, source: group?.source, summary: unknown, detail: "", category: "" };
  if (group?.page) info.source += "#page=" + group.page;
  if (plan.carrier === "regence" && group) {
    info.summary = "Regional networks in WA, " + outside.join(", ");
    info.detail = "Use Individual Connect in western Washington, Idaho, Oregon and Utah. In parts of eastern Washington, check the BlueCard PPO network." +
      (outside.includes("ND") ? " North Dakota uses Preferred Blue PPO." : "") + " Verify the exact provider with Regence before booking.";
  } else if (plan.carrier === "kaiser" && group) {
    info.summary = "Visiting care at Kaiser facilities in " + outside.length + " other regions";
    info.detail = "Kaiser says visiting members can usually get routine and specialty care at participating facilities in parts of " + names(outside) + ". Check your plan and destination with Member Services before traveling.";
  } else if (plan.carrier === "chpw" && group) {
    info.category = "Primary care";
    info.summary = `Primary care in ${counties.length} WA counties plus select ${outside.join(" and ")} locations`;
    info.detail = "CHPW lists primary care clinics in these places. Check clinic assignment, new patient availability and referral requirements. Directory dated " + group.updated + ".";
  } else if (plan.carrier === "ambetter" && filing.cities) {
    info.source = ambetter;
    info.category = "Clinics and hospitals";
    info.summary = `Medical facilities in ${cities.WA.length} WA cities`;
    info.detail = "Ambetter lists a hospital or clinic here for this plan. Confirm the address, service and treating clinician in the correct network.";
  } else if (counties.length) {
    info.category = "Hospitals";
    info.summary = "Network hospitals in " + counties.length + " WA counties";
    info.detail = "The " + (plan.carrier === "premera" ? "Individual Signature" : "LifeWise Primary") + " hospital list includes these counties. A hospital listing doesn’t establish which doctors accept this plan.";
  }
  return info;
}

export function matchesArea(info, input, enrollment) {
  const query = input.toLowerCase().trim().replace(/\s+county$/, "");
  if (!query) return true;
  if (!info) return false;
  const starts = place => place.toLowerCase().startsWith(query);
  if (enrollment) return info.sold.some(starts);
  const codes = [...info.outside];
  if (info.counties.length || info.cities.WA || info.outside.length) codes.push("WA");
  if (states[query.toUpperCase()]) return codes.includes(query.toUpperCase());
  const exactState = Object.keys(states).find(code => states[code].toLowerCase() === query);
  if (exactState) return codes.includes(exactState);
  if (codes.some(code => starts(states[code] || code))) return true;
  return info.counties.some(starts) || Object.values(info.cities).some(list => list.some(starts));
}

function cityMatches(cities, query, esc) {
  const search = query.toLowerCase().trim();
  const lines = [];
  for (const [code, names] of Object.entries(cities)) {
    const state = states[code] || code;
    const showState = code.toLowerCase() === search || state.toLowerCase().startsWith(search);
    const matched = showState ? names : states[search.toUpperCase()] ? [] : names.filter(n => n.toLowerCase().startsWith(search));
    if (matched.length) lines.push(`<p><b>${esc(state)}</b> · ${esc(matched.join(", "))}</p>`);
  }
  return lines.join("");
}

export function areaResults(data, year, plans, carriers, input, enrollment, esc) {
  const groups = new Map();
  const unverified = new Map();
  let count = 0;
  for (const plan of plans) {
    const info = areaInfo(data, plan, year);
    if (!enrollment && plan.carrier === "ambetter") {
      const { WA, ...outside } = data?.years[year]?.plans[plan.id]?.cities || {};
      const matches = cityMatches(outside, input, esc);
      if (matches) {
        if (!unverified.has(matches)) unverified.set(matches, []);
        unverified.get(matches).push(plan.name);
      }
    }
    if (!info || !matchesArea(info, input, enrollment)) continue;
    const key = JSON.stringify([plan.carrier, info]);
    if (!groups.has(key)) groups.set(key, { info, carrier: carriers(plan.carrier), plans: [] });
    groups.get(key).plans.push(plan.name);
    count++;
  }
  const link = (url, label) => `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${label} ↗</a>`;
  const list = (title, items) => `<details class="benefit-sources"><summary>${esc(title)} · ${items.length}</summary><p>${esc(items.join(", "))}</p></details>`;
  const results = [...groups.values()].sort((a,b) => Number(!a.info.source) - Number(!b.info.source) || a.carrier.name.localeCompare(b.carrier.name));
  const html = results.map(({ info, carrier, plans: titles }) => {
    const { sold, cities, counties, category, summary, detail, source } = info;
    const choice = titles.length === 1 ? " " + esc(titles[0]) : "";
    const network = info.cms ? `<p class="small muted">${esc(info.cms.name)} · ${esc(info.cms.type)} · ${link(cms, info.cms.national ? "National network" : "Regional network")}</p>` : "";
    const locations = counties.length ? list(category + " by WA county", counties) : "";
    const places = Object.entries(cities).map(([code, entries]) => list(category + " in " + (states[code] || code), entries)).join("");
    return `<section class="area-result"><h3>${esc(carrier.name)}${choice}</h3>
      ${titles.length > 1 ? list("Plans", titles) : ""}
      ${network}
      ${!enrollment && info.outside.length ? `<p class="small"><b>Outside WA</b> · ${esc(names(info.outside))}</p>` : ""}
      ${enrollment ? `<p><strong>Sold in ${sold.length} Washington counties</strong></p><p>${esc(sold.join(", "))}</p>
        ${link(info.filing, "State filing")}` : `<p><strong>${esc(summary)}</strong></p>
        <p>${esc(detail || "We haven’t verified a location list for this plan. Ask the insurer about the exact address and service before scheduling.")}</p>
        ${locations}${places}
        <div class="area-links">${link(carrier.find, "Find a provider")}${source ? link(source, "Network source") : ""}</div>`}
    </section>`;
  }).join("");
  const extra = [...unverified].map(([lines, titles]) => `<aside class="area-leads">
    <details class="topic"><summary>Ambetter · Unverified out-of-state addresses</summary>
    <p>The ${link(ambetter, "facility file")} links these addresses to plans, sometimes through a group with many offices. Check with ${link(carriers("ambetter").find, "Ambetter")} before relying on coverage outside Washington. These listings are excluded from the count.</p>
    ${list("Plans", titles)}${lines}</details></aside>`).join("");
  const empty = "<p>No matching listings. A missing result doesn’t rule out coverage. Clear the search or check the insurer’s directory.</p>";
  return { count, html: (html || empty) + extra };
}

// Keep unconfirmed rate-file hints separate from the network results and counts.
export function areaLeads(data, plans, carriers, query, esc) {
  if (!data) return "";
  const codes = new Set(plans.map(p => p.carrier));
  const groups = [];
  for (const id of codes) {
    const cities = data.cities[id];
    if (!cities) continue;
    const lines = cityMatches(cities, query, esc);
    if (lines.length) groups.push(`<details class="topic" ${codes.size === 1 ? "open" : ""}>
      <summary>${esc(carriers(id).name)} · Unverified cities</summary>${lines}
      <a target="_blank" rel="noopener noreferrer" href="${esc(carriers(id).find)}">Check provider directory ↗</a></details>`);
  }
  if (!groups.length) return "";
  return `<aside class="area-leads"><h3>Cities to check separately</h3>
    <p>For these insurers we only have leads. At least three primary care clinicians in each city appear in the insurer’s price files and the <a href="https://download.cms.gov/nppes/NPI_Files.html" target="_blank" rel="noopener noreferrer">federal provider registry</a>.</p>
    <p><b>These addresses don’t confirm plan participation.</b> The files may include referral-only providers or outdated addresses. We checked WA, OR and ID using a snapshot built ${esc(data.built)}, shared across plan years.</p>
    ${groups.join("")}</aside>`;
}
