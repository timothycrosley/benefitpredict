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
