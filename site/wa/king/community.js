// Hospital-level measures are independent of the insurer's network and payment rules.
const $ = id => document.getElementById(id);
const esc = value => String(value).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const external = (url, title) => /^https:\/\//.test(url)
  ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(title)} ↗</a>` : "";
const cms = id => "https://data.cms.gov/provider-data/dataset/" + id;
const stateGuide = "https://doh.wa.gov/data-statistical-reports/healthcare-washington/hospital-and-patient-data/hospital-patient-information-and-charity-care";
const number = n => n.toLocaleString("en-US");
const dollars = n => "$" + number(n);

// Only use identities that describe a hospital. Never apply the hospital's rating
// to a doctor's group or a whole system, even if they share a billing name.
const facilities = new Map([
  ["Harborview Medical Center", "500064"], ["Virginia Mason Medical Center", "500005"],
  ["UW Medical Center", "500008"], ["Seattle Childrens Hospital", "503300"],
  ["Highline Medical Center", "500011"], ["Overlake Medical Center & Clinics", "500051"],
]);

export function linkedHospital(clinic) {
  return facilities.get(clinic?.n);
}

export function clinicEvidence(data, clinic) {
  const id = data?.county ? Object.keys(data.hospitals).find(key => {
    const h = data.hospitals[key];
    // Only identify a hospital when the billing name and a single local ZIP agree.
    return clinic?.h && Object.keys(clinic.z || {}).length === 1 && clinic.z[h.zip] &&
      [h.name, h.cmsName].some(name => name?.toUpperCase() === clinic.n.toUpperCase());
  }) : linkedHospital(clinic);
  const h = data?.hospitals[id];
  if (!h) return "";
  return `<button type="button" class="link hospital-ref" data-community="${id}">Hospital profile · ${h.stars ? `${h.stars}/5 CMS stars` : "Unrated"}${h.fees?.visits ? " · Fee history" : ""} →</button>`;
}

// Explicit vintage. Do not silently advance charity guidelines with the selected coverage year.
export function assistance(tier, size, income) {
  if (![1,2].includes(tier) || !Number.isInteger(size) || size < 1 || size > 12 ||
      !Number.isFinite(income) || income < 0) return null;
  const line = 15960 + (size - 1) * 5680;
  const full = (tier === 1 ? 3 : 2) * line;
  const bounds = [full, full + line/2, full + line];
  const index = bounds.findIndex(cap => income <= cap);
  return {bounds, percent:[100,75,50][index] ?? 0};
}

function helpText(h) {
  if (!h.tier) return `<p>We couldn't verify a Washington tier. Ask the facility directly about financial help.</p>`;
  return `<h3>Help with hospital bills · Tier ${h.tier}</h3>
    <p>Even with insurance, you may qualify for help with medically necessary hospital care. Independent clinician bills can have different rules.</p>
    <div class="mini-grid">
      <label>Family size<input type="number" id="aid-size" min="1" max="12" step="1" inputmode="numeric" autocomplete="off"></label>
      <label>Annual income ($)<input type="number" id="aid-income" min="0" step="any" inputmode="decimal" autocomplete="off"></label>
    </div>
    <p class="hint">Count related people living together by birth, adoption or marriage. Include income for the household. Use current documents for the time of care or application. This can differ from your tax household.</p>
    <div id="aid-result" role="status"></div>
    <p class="small">This screen uses the 2026 ${external("https://aspe.hhs.gov/poverty-guidelines/","federal poverty guidelines")} and ${external("https://app.leg.wa.gov/rcw/default.aspx?cite=70.170.060","Washington discount rules")}. Confirm the applicable year and eligibility with hospital billing. Assets can reduce partial discounts. Some hospitals offer more. Estimates and plan rankings stay unchanged.</p>
    <p>${h.apply ? external(h.apply,"How to apply") + " · " : ""}${external(h.policy,"Hospital policy (PDF)")} · ${external(stateGuide,"State guidance and appeals")}</p>
    <p class="small">Ask billing for the financial assistance form and a pause on collections while your application is reviewed. Keep a copy of the decision and check the appeal deadline.</p>`;
}

function measure(item, label, survey = false) {
  if (!item) return "";
  return `<li>${external(cms(item.source),label)} · ${esc(item.value)}${survey ? " out of 5" : ""}
    <br><span class="hint">${esc(item.start)} – ${esc(item.end)}</span></li>`;
}

function hospitalCard(h, id, data, careFirst) {
  const fees = h.fees;
  const details = `<h3>Hospital quality</h3>
    <p><b>${h.stars ? `${h.stars} out of 5 stars` : "No overall rating"} </b> · ${external(cms("xubh-q36u"),"CMS hospital ratings")}</p>
    <p class="small">CMS combines several measures into a hospital rating. It can cover multiple locations. An unrated hospital may have too little data. Confirm the campus and network separately.</p>
    <ul>${measure(h.survey,"Patient experience",true)}${measure(h.safety,"Medicare patient safety composite")}${measure(h.infection,"C. difficile infections")}</ul>
    ${h.birth ? '<p class="small">Meets CMS criteria for the Birthing-Friendly designation.</p>' : ""}
    <h3>Facility fees</h3>
    ${fees ? `<p>In ${fees.year}, this hospital reported ${number(fees.clinics)} clinics billing a separate fee across ${number(fees.visits)} visits. ${external(fees.source,"State filing (Excel)")}</p>` : "<p>We have no verified clinic fee counts for this hospital. Fees can still apply.</p>"}
    <p class="small">Ask if your visit at this exact address will have both a clinician bill and a facility bill. These historical counts don’t predict your charge.</p>`;
  return `<div class="local-head"><b>${esc(h.name)}</b><br>${esc(h.address)}, ${esc(h.city)} ${esc(h.zip)}</div>
    ${careFirst ? helpText(h)+details : details+helpText(h)}
    <p class="hint">CMS ${esc(id)} · released ${esc(data.releases["xubh-q36u"])}${h.tier ? ` · WA license ${h.license} · ${external(data.tierSource,"State tiers, "+data.tierDate)}` : ""}</p>`;
}

export function hospitalGuide(data, modal, initial, household) {
  if (!data) return modal("Hospital help", `<p>Hospital data is unavailable. ${external(stateGuide,"Check financial assistance")} · ${external(cms("xubh-q36u"),"CMS quality data")}</p>`);
  const help = initial === "aid";
  const entries = Object.entries(data.hospitals).sort(([,a],[,b]) => a.name.localeCompare(b.name));
  if (!entries.length) return modal("Hospital help", `<p>CMS lists no hospitals in ${esc(data.county)} County in this release. If you get care elsewhere, ask the hospital about its financial assistance policy.</p>
    <p>${external(stateGuide,"Washington financial assistance")} · ${external("https://www.medicare.gov/care-compare/","Find nearby hospitals")}</p>`);
  modal(help ? "Help paying a hospital bill" : "Hospital quality and fees", `<div class="community">
    <label>${esc(data.county || "King")} County hospital<select id="local-hospital"><option value="">Choose a hospital</option>
      ${entries.map(([k,h]) => `<option value="${k}">${esc(h.name)} · ${esc(h.city)}</option>`).join("")}</select></label>
    <div id="local-detail"></div>
    <p class="small">${external("https://www.wahealthcarecompare.com/provider-quality-search","Compare local practices")} · ${external("https://wahealthalliance.org/wp-content/artifacts/community-checkup/community-checkup.html","Community Checkup")} · ${external("https://www.wahealthcarecompare.com/procedures","Compare historical procedure costs")}</p>
    </div>`);
  const picker = $("local-hospital");
  let size = "", income = "";
  function render() {
    const h = data.hospitals[picker.value];
    $("local-detail").innerHTML = h ? hospitalCard(h,picker.value,data,help)
      : `<p>Choose a hospital for quality measures, clinic fee history and financial assistance. These records don’t establish network membership.</p>
        <div class="local-list">${entries.map(([ccn,r])=>`<button class="link" data-ccn="${ccn}"><span>${esc(r.name)}<br><small>${esc(r.city)}</small></span><b>${r.stars ? r.stars+"/5" : "Unrated"}</b></button>`).join("")}</div>`;
    if (!h?.tier) return;
    const update = () => {
      size = $("aid-size").value;
      income = $("aid-income").value;
      const result = assistance(h.tier, $("aid-size").valueAsNumber, $("aid-income").valueAsNumber);
      const limits = assistance(h.tier, Number(size), 0);
      $("aid-result").innerHTML = `${result ? `<p class="saving-tip">${result.percent ? `Potential discount of <strong>${result.percent}%</strong> on your eligible share of hospital charges before any asset review.` : "Above the state income bands for this tier. Ask about the hospital’s own discounts."}</p>` : "<p class='small'>Enter family size and annual income for an estimate.</p>"}
        ${limits ? `<p class="small">2026 income ceilings · ${limits.bounds.map((amount,i) => `${[100,75,50][i]}% up to ${dollars(amount)}`).join(" · ")}</p>` : ""}`;
    };
    $("aid-size").value = size;
    $("aid-income").value = income;
    $("aid-size").oninput = $("aid-income").oninput = update;
    if (household.income !== null && Number.isFinite(household.income)) {
      $("aid-result").insertAdjacentHTML("beforebegin",'<button id="reuse-household" class="link">Use comparison inputs and review them</button>');
      $("reuse-household").onclick = () => {
        $("aid-size").value = household.size;
        $("aid-income").value = household.income;
        update();
      };
    }
    update();
  }
  $("local-detail").onclick = e => {
    const id = e.target.closest("[data-ccn]")?.dataset.ccn;
    if (id) { picker.value=id; render(); picker.focus(); }
  };
  picker.onchange = render;
  if (data.hospitals[initial]) picker.value = initial;
  render();
  // Clear transient inputs even when the browser retains the closed dialog.
  const panel = picker.closest(".community");
  $("modal").addEventListener("close", () => panel.remove(), {once:true});
}

export function centerGuide(data,modal) {
  if (data?.county && !data.centers.length) return modal("Community health centers",
    `<p>HRSA lists no active health center sites in ${esc(data.county)} County in this release. Look for nearby sites and ask about sliding fees before traveling.</p>
    <p>${external("https://findahealthcenter.hrsa.gov/","Find nearby health centers")} · ${external("https://www.insurance.wa.gov/insurance-resources/health-insurance/health-insurance-coverage/health-clinics-and-hospital-care","More low-cost clinics")}</p>`);
  modal("Community health centers", `<div class="community">
    <p>Ask about sliding fees based on income and family size. Confirm services, hours, insurance and eligibility before traveling. School and mobile sites can have limited access.</p>
    ${data ? `<label>Center, city or ZIP<input type="search" id="center-q" autocomplete="off" placeholder="${data.county ? esc(data.centers[0].city + " or " + data.centers[0].zip) : "Seattle or 98104"}"></label>
      <label class="check"><input type="checkbox" id="center-fixed"> Permanent freestanding sites only</label>
      <p role="status" id="center-count"></p><div id="center-list"></div>` : "Directory unavailable."}
    <p class="small">${external("https://findahealthcenter.hrsa.gov/","HRSA health center finder")} ${esc(data?.centersDate || "")} · ${external("https://www.insurance.wa.gov/insurance-resources/health-insurance/health-insurance-coverage/health-clinics-and-hospital-care","More low-cost clinics")}</p>
    </div>`);
  if (!data) return;
  function render() {
    const query = $("center-q").value.toLowerCase().trim().split(/\s+/);
    const rows = data.centers.filter(c => (!$("center-fixed").checked || (c.setting === "Freestanding" && c.type === "Permanent")) &&
      query.every(q => [c.name,c.city,c.zip,c.address].join(" ").toLowerCase().includes(q)));
    $("center-count").textContent = rows.length ? `${rows.length} matching sites` : "No match. Try a city or a shorter search.";
    $("center-list").innerHTML = rows.map(c => `<div class="center"><strong>${esc(c.name)}</strong>
      <br>${esc(c.address)}, ${esc(c.city)} ${esc(c.zip)}
      <br>${esc(c.type)} · ${esc(c.setting)}${c.phone ? ` · <a href="tel:${c.phone.replace(/\D/g,"")}">${esc(c.phone)}</a>` : ""}</div>`).join("");
  }
  const panel = $("center-q").closest(".community");
  $("modal").addEventListener("close", () => panel.remove(), {once:true});
  $("center-q").oninput = $("center-fixed").onchange = render;
  render();
}
