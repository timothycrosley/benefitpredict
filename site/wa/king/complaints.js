// The Attorney General groups complaints by business listing. The OIC preapproval file masks carrier names.
const esc = value => String(value).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const link = (url, label) => `<a href="${url}" target="_blank" rel="noopener noreferrer">${label} ↗</a>`;
const source = link("https://data.wa.gov/Consumer-Protection/Attorney-General-Consumer-Complaints/gpri-47xz", "Attorney General complaints");
const approvals = link("https://data.wa.gov/d/fysr-7kwx", "OIC preapproval data");
const external = link("https://fortress.wa.gov/oic/consumertoolkit/Search.aspx?searchtype=indrev", "Search independent review decisions");
const caveats = {
  kaiser: "The Attorney General also lists Kaiser complaints under Health Care. Those are excluded from these insurance counts.",
  uhc: "The United Healthcare listing can include multiple companies. It does not isolate UnitedHealthcare of Oregon.",
  molina: "The Molina Healthcare listing can include multiple insurance products and locations.",
  wellpoint: "The Amerigroup / WellPoint listing does not identify this specific insurance company or plan.",
};
const entry = (data, plan) => data?.businesses?.[plan?.carrier === "ambetter-select" ? "ambetter" : plan?.carrier];

export function complaintSummary(data, plan) {
  if (!data) return "Complaint records could not load";
  const business = entry(data, plan);
  if (!business) return "No verified business match";
  if (["uhc", "wellpoint", "molina"].includes(plan.carrier)) return "Brand data only";
  const count = business.counts.at(-1);
  const year = esc(data.years.at(-1));
  return count == null ? `No matching ${year} record` :
    `${esc(count)} insurance complaint${count === 1 ? "" : "s"} · ${year} · business listing`;
}

export function complaintGuide(data, plan = null) {
  if (!data) return `<div class="guide"><p>Complaint records could not load. State sources are linked below.</p><p>${source} · ${approvals}</p></div>`;
  const selected = entry(data, plan);
  const { years, businesses, approval } = data;
  const time = record => record ? `<b>${esc(record.hours.toFixed(1))} h</b><br><small class="muted">${esc(record.requests.toLocaleString("en-US"))} requests</small>` : "—";
  const history = plan ? `<div class="guide-note">${selected
    ? `<b>${esc(selected.name)}</b><p>${years.map((year, i) => `${esc(year)} · <b>${esc(selected.counts[i] ?? "—")}</b>`).join(" &nbsp; ")}</p>
       ${caveats[plan.carrier] ? `<p>${caveats[plan.carrier]}</p>` : ""}`
    : "No verified match for this insurer. Missing data doesn’t mean zero complaints."}</div>` : "";
  const rows = Object.values(businesses).sort((a, b) => a.name.localeCompare(b.name)).map(b =>
    `<tr><th scope="row">${esc(b.name)}</th>${b.counts.map(n => `<td>${esc(n ?? "—")}</td>`).join("")}</tr>`).join("");
  return `<div class="guide" style="overflow-wrap:anywhere">
    <h3>Washington insurance complaints</h3>
    <p class="small">These are complaints filed with the Washington Attorney General under Insurance. They can involve other plans or products. A complaint alone doesn’t establish wrongdoing.</p>
    ${history}
    <p class="small"><b>Larger insurers serve more people.</b> A higher count alone doesn’t mean worse service. These totals don’t show how often insurers deny claims.</p>
    <details class="topic" ${plan ? "" : "open"}><summary>Complaint history by business</summary>
      <table class="lines"><thead><tr><th scope="col">Business</th>${years.map(y => `<th scope="col" style="text-align:right;padding:5px 0 5px 4px">${esc(y)}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table>
      <p>BridgeSpan has no verified match. The United Healthcare, Molina and Amerigroup / WellPoint listings may span multiple entities. Kaiser’s Health Care entries are excluded.</p>
    </details>
    <p class="small muted">A dash means no matching record for that year. We count unique complaints by year opened for selected business IDs. Other names or categories may be missing. ${source}</p>
    <h3>How often did insurers approve care?</h3>
    <p class="small">Preapproval asks for permission before care. A claim asks for payment after care. The state masks insurer names in these preapproval records, so they can’t predict this plan’s decisions.</p>
    <details class="topic"><summary>${esc(approval.year)} Washington preapproval examples</summary>
      <p>Selected high-volume requests from commercial individual and group plans. We weight each reported approval percentage by request count. Different insurers report different services. Drug figures combine brands and doses by active ingredient.</p>
      <table class="lines"><thead><tr><th scope="col">Care</th><th scope="col" style="text-align:right;padding:5px 0">Requests</th><th scope="col" style="text-align:right;padding:5px 0 5px 8px">Approved</th></tr></thead>
      <tbody>${approval.examples.map(r => `<tr><th scope="row">${esc(r.name)}<br><small class="muted">${esc(r.carriers)} insurers</small></th><td>${esc(r.requests.toLocaleString("en-US"))}</td><td>${esc(r.approvedPercent.toFixed(1))}%</td></tr>`).join("")}</tbody></table>
      <p>${approvals}</p>
    </details>
    ${approval.examples.some(r => r.standard || r.expedited) ? `<details class="topic"><summary>How long did preapproval take in ${esc(approval.year)}?</summary>
      <p>Average hours for selected requests across Washington insurers. Each average uses the request counts for that type of review. A dash means too little data. Your plan’s timeline may differ.</p>
      <table class="lines"><thead><tr><th scope="col">Care</th><th scope="col">Standard</th><th scope="col">Expedited</th></tr></thead>
      <tbody>${approval.examples.map(r => `<tr><th scope="row">${esc(r.name)}</th><td>${time(r.standard)}</td><td>${time(r.expedited)}</td></tr>`).join("")}</tbody></table>
      <p>Expedited reviews are for urgent requests. Ask your care team which process applies. ${approvals}</p>
    </details>` : ""}
    <details class="topic"><summary>Where can I check denied claims?</summary>
      <p>We couldn’t verify a comparable claim denial rate for these Washington marketplace plans. The ${link("https://www.insurance.wa.gov/complaint-comparison-tool", "state complaint comparison tool")} covers auto, homeowners and business insurance.</p>
      <p>For a disputed denial, search by insurer, year and outcome. Only cases sent for independent review appear, so the results can’t tell you how often a plan denies claims.</p>
      <p>${external}</p>
    </details>
    <p class="small muted">Data checked ${esc(data.checked)}. Complaint counts cover the last three full reporting years.</p>
  </div>`;
}
