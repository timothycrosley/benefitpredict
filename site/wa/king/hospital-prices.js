// Facility price files lack a plan/year/network crosswalk. Never pass these amounts to the cost engine.
const esc = value => String(value).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const link = (url, name) => `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(name)} ↗</a>`;
const usd = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"});
const money = row => row.cents.map(n => usd.format(n / 100)).join("<br>");
const setting = row => row.setting === "both" ? "Inpatient and outpatient" : "Outpatient only";

function rateTable(entry, rows) {
  const rates = rows.filter(row => row.kind === "rate");
  return `<section class="area-result"><h3>${esc(entry.hospital)}</h3>
    <p class="muted small">${esc(entry.sites.join(" · "))}</p>
    ${rates.length ? `<details><summary>View published exchange rates</summary>
      <p>These fee schedule amounts use each hospital’s own labels containing “Exchange”. Similar names can refer to different products. We couldn’t verify a match to your specific plan or year.</p>
      <table class="lines"><caption>Hospital labels and facility rates</caption><tbody>
        ${rates.map(row => `<tr><th scope="row">${esc(row.payer)} · ${esc(row.label)}
          <br><small class="muted">${setting(row)}${row.notes ? " · " + esc(row.notes) : ""}</small></th><td>${money(row)}</td></tr>`).join("")}
      </tbody></table>
      ${rates.some(r => r.notes?.startsWith("APC")) ? '<p class="small muted">An APC is a hospital payment group that can include more than one service.</p>' : ""}
    </details>` : ""}
    <p class="small">${link(entry.index, "Hospital file index")} · File dated ${esc(entry.updated)}</p>
  </section>`;
}

export function collectLocalCash(hospitalRates, extraCash, countySlug, code, r2Cash = null) {
  if (!code) return [];
  const byName = new Map();
  const add = (name, centsList, meta = {}) => {
    const valid = (centsList || []).filter(n => typeof n === "number" && n > 0);
    if (!valid.length) return;
    const min = Math.min(...valid);
    const max = Math.max(...valid);
    const prev = byName.get(name);
    if (!prev) {
      byName.set(name, { name, min, max, updated: meta.updated || "", source: meta.source || "" });
    } else {
      prev.min = Math.min(prev.min, min);
      prev.max = Math.max(prev.max, max);
      if (!prev.updated && meta.updated) prev.updated = meta.updated;
      if (!prev.source && meta.source) prev.source = meta.source;
    }
  };
  for (const h of Object.values(hospitalRates?.hospitals || {})) {
    const rows = (h.rows?.[code] || []).filter(r => r.kind === "cash");
    const cents = rows.flatMap(r => r.cents || []);
    add(h.hospital, cents, { updated: h.updated, source: h.index || h.source });
  }
  for (const h of extraCash?.hospitals?.[countySlug] || []) {
    const val = h.cash?.[code];
    if (val != null) add(h.name, Array.isArray(val) ? val : [val], { updated: h.updated, source: h.source });
  }
  for (const h of r2Cash?.counties?.[countySlug] || []) {
    add(h.name, h.cents, { updated: "", source: "" });
  }
  return [...byName.values()].sort((a, b) => a.min - b.min || a.name.localeCompare(b.name));
}

export function cashComparison({ hospitalRates, extraCash, countySlug, code, owe, r2Cash = null, multiPart = false }) {
  const entries = collectLocalCash(hospitalRates, extraCash, countySlug, code, r2Cash);
  if (!entries.length || !Number.isFinite(owe)) return "";
  const best = entries[0];
  const low = best.min / 100;
  const high = Math.max(...entries.map(e => e.max)) / 100;
  const range = entries.length > 1 || high > low ? ` (${usd.format(low)}–${usd.format(high)} across ${entries.length} hospital${entries.length === 1 ? "" : "s"})` : "";
  const summary = multiPart
    ? `Published hospital facility cash starts at ${usd.format(low)} at ${esc(best.name)}${range}. That is a facility fee only — not comparable to the combined estimate above (${usd.format(owe)}), which includes separate visit or clinician charges.`
    : owe < low - 2
      ? `Your estimated plan share (${usd.format(owe)}) is lower than the lowest published hospital facility cash price (${usd.format(low)} at ${esc(best.name)}${range}).`
      : `Published hospital facility cash starts at ${usd.format(low)} at ${esc(best.name)}${range}, compared with your estimated plan share of ${usd.format(owe)}. Because hospital cash excludes doctor, reading and anesthesia fees, ask for a written all-in quote before paying cash.`;
  const rows = entries.map(e => {
    const price = e.min === e.max ? usd.format(e.min / 100) : `${usd.format(e.min / 100)}–${usd.format(e.max / 100)}`;
    const meta = [e.updated && `Updated ${esc(e.updated)}`, e.source && link(e.source, "Source")].filter(Boolean).join(" · ");
    return `<tr><th scope="row">${esc(e.name)}${meta ? `<br><small class="muted">${meta}</small>` : ""}</th><td>${price}</td></tr>`;
  }).join("");
  return `<div class="later cash-compare">
    <p><b>Hospital facility cash prices (code ${esc(code)}):</b> ${summary}</p>
    <p class="small muted">Hospital cash prices are facility charges only and may exclude clinician, reading or anesthesia fees. Cash payments usually don’t count toward your deductible or out-of-pocket limit.</p>
    <details><summary>Published local hospital cash prices (${entries.length} hospital${entries.length === 1 ? "" : "s"})</summary>
      <table class="lines"><caption>Self-pay facility cash prices</caption><tbody>${rows}</tbody></table>
    </details>
  </div>`;
}

export function hospitalPrices(data, item) {
  if (!data?.hospitals || !["imaging", "lab", "procedure"].includes(item?.group) || item.codes?.length !== 1) return "";
  const code = item.codes[0];
  const matches = Object.values(data.hospitals).filter(h => h.rows[code]?.length);
  if (!matches.length) return "";
  const cash = matches.map(h => {
    const rows = h.rows[code].filter(row => row.kind === "cash");
    const name = esc(h.hospital);
    return rows.length ? rows.map(row => `<tr><th scope="row">${name}<br><small class="muted">${setting(row)}</small></th><td>${money(row)}</td></tr>`).join("")
      : `<tr><th scope="row">${name}</th><td>—</td></tr>`;
  }).join("");
  return `<details class="topic"><summary>Compare hospital prices for code ${esc(code)}</summary>
    <p><b>Facility charges only.</b> Your estimate above stays the same. The hospital’s price may exclude the clinician, interpretation, anesthesia or other charges. Never add these amounts to the estimate.</p>
    <table class="lines"><caption>Published cash prices</caption><tbody>${cash}</tbody></table>
    <p class="small muted">We show single codes without billing modifiers. Multiple prices can reflect different sites, units or services. A dash means we found no matching cash entry. A hospital may have other prices.</p>
    ${matches.map(h => rateTable(h, h.rows[code])).join("")}
    <p>Before booking, ask for a written total at the exact location with and without insurance. Confirm what’s included, whether the cash price applies and whether paying cash counts toward your deductible.</p>
  </details>`;
}

export function networkReports() {
  return `<details class="topic"><summary>How to check Washington network reports</summary>
    <p>Insurers file a monthly provider report called Form A. The state cautions that these filings alone can’t confirm your doctor accepts a specific plan. Check your plan’s directory and ask the office about the exact address.</p>
    <p>For a network overview, open ${link("https://fortress.wa.gov/oic/consumertoolkit/Search.aspx", "Washington Consumer Tools")} for personal use. Choose Company Search, select the insurer, then Network Access Reports and the plan year. Look for “Provider Network Form A” and the month. A filing for a special access request may cover only a subset of the network.</p>
    <p>${link("https://www.insurance.wa.gov/sites/default/files/2024-09/network-access-reports-faq.pdf#page=2", "What these reports cover (PDF)")}</p>
  </details>`;
}
