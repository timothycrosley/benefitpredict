import { compareCounty, insurers, services } from "./compare.js";
import { coverage } from "./king/engine.js";
import { enrollmentDate } from "./king/family.js";
import { parseAges, householdError } from "./king/inputs.js";
import { createCodeReader, guessBenefitRow, parseCodeQuery, searchIndex } from "./king/code-lookup.js?v=fcca0a6772";
import { waJson } from "./data-base.js?v=6d6d09de78";
const codeReader = createCodeReader({ local: ["localhost", "127.0.0.1"].includes(location.hostname) });

const $ = id => document.getElementById(id);
const county = document.body.dataset.county;
const esc = value => String(value).replace(/[&<>"']/g,c=>"&#"+c.charCodeAt(0)+";");
const money = value => value == null ? "Check plan" : value.toLocaleString("en-US",{style:"currency",currency:"USD",minimumFractionDigits:0,maximumFractionDigits:2});
const link = (url,label) => /^https:\/\//.test(url) ? `<a href="${esc(url)}" target="_blank" rel="noreferrer">${esc(label)} ↗</a>` : "";
const option = (key,name) => `<option value="${esc(key)}">${esc(name)}</option>`;
const exchange = "https://www.wahealthplanfinder.org/";
const date = stamp => new Date(stamp.slice(0,10)+"T12:00:00").toLocaleDateString("en-US",{month:"short",day:"numeric",year:"numeric"});
const rate = rule => {
  if (!rule) return "Check plan";
  const parts = [];
  if (rule.copay != null) parts.push(money(rule.copay));
  if (rule.coins != null) parts.push(Math.round(rule.coins*100)+"%");
  return parts.join(" + ") + (rule.ded ? " after deductible" : "");
};
function directories(data) {
  const rows = data?.counties[county];
  if (!rows) return "Facility listings unavailable.";
  return `<h2>Local hospitals and community clinics</h2>
    <p class="small">These public listings don’t establish plan participation. Call to confirm services and network status before booking.</p>
    ${rows.some(r=>!r.ccn) ? "" : "<p class='note'>No active HRSA centers in this county’s snapshot. Other local clinics may be available.</p>"}
    ${rows.some(r=>r.ccn) ? "" : "<p class='note'>No CMS hospital records in this county’s snapshot. Check nearby counties and your plan directory.</p>"}
    <label>Find a facility<input id="facility" type="search" placeholder="Name, city or ZIP"></label>
    <p id="found" class="hint" role="status"></p>
    <div class="places" tabindex="0" role="region" aria-label="Facility results">${rows.map(r=>`<article>
      <strong>${esc(r.name)}</strong><br>${esc(r.address)}, ${esc(r.city)} ${esc(r.zip)}
      <div class="muted">${r.ccn ? "Hospital · "+(r.stars ? r.stars+"/5 CMS stars" : "No CMS rating") : esc(r.kind+" · "+r.setting)}</div>
      ${r.phone ? `<a href="tel:${r.phone.replace(/\D/g,"")}">${esc(r.phone)}</a>` : ""}
      ${r.ccn ? link("https://www.medicare.gov/care-compare/details/hospital/"+r.ccn,"Hospital profile") : ""}
    </article>`).join("")}</div>
    <p class="hint">${link("https://data.cms.gov/provider-data/dataset/xubh-q36u","CMS hospitals")} · ${date(data.hospitalsDate)}<br>
    ${link("https://findahealthcenter.hrsa.gov/","HRSA health centers")} · ${date(data.centersDate)}</p>`;
}

function drugNote(catalog,drug,plan) {
  if (!drug) return "";
  const key = catalog.plans[plan.id];
  if (!key) {
    const directory = catalog.directories[plan.carrier];
    const guide = plan.carrier==="kaiser_nw" ? "Northwest list effective Jan 21. Check earlier dates with Kaiser." :
      "Confirm which list applies to your Clark County network.";
    return `<div class="drug-status">${esc(drug.name)} · Coverage unverified. ${directory ? guide : "Check with insurer."}</div>`;
  }
  const rule = coverage({drugs:key},drug);
  const status = !rule || rule.unsure ? "Check drug list" : rule.out ? "Not listed" : rule.medical ? "Check medical coverage"
    : rule.other ? "Other strength or form" : rule.tier===0 ? "Preventive tier" : "Tier "+rule.tier;
  const marks = [rule?.pa && "Preapproval required",rule?.st && "Step therapy",rule?.ql && "Quantity limit",rule?.ageLimit && "Age limit",rule?.conditional].filter(Boolean);
  return `<div class="drug-status">${esc(drug.name)} · ${status}
    ${marks.length ? `<strong class="note">${esc(marks.join(" · "))}</strong>` : ""}
    ${rule?.limit ? esc(rule.limit) : ""}
    ${plan.carrier==="lifewise" ? "Excludes zero cost-sharing tribal variants." : ""}</div>`;
}

function card(row,catalog,drug) {
  const {plan,design,info,full,monthly,total,run,silver,stateSavings} = row;
  const savings = full-monthly;
  const label = [plan.metal,plan.offExchange && "Off-exchange",info.hsa && "HSA eligible",stateSavings && "State savings",silver && (design ? "Silver "+silver : "Verify Silver savings")].filter(Boolean);
  return `<details class="county-plan">
    <summary><span class="name"><span class="muted">${esc(insurers[plan.carrier])} · ${label.join(" · ")}</span>
      <strong>${esc(plan.name)}</strong></span>
      <span>Per month<b>${money(monthly)}</b></span>
      <span>Deductible<b>${money(design?.deductible)}</b></span>
      <span>${$("quotes").children.length ? "Year with care" : "Yearly premium"}<b>${money(total)}</b></span>
      ${drugNote(catalog,drug,plan)}</summary>
    <div class="plan-body">
      <p>Monthly premium ${money(full)}${plan.offExchange ? " (off-exchange plan · no federal tax credit or state savings)" : savings>0 ? ` less ${money(savings)} in estimated savings` : ""}.</p>
      ${run ? `<p><strong>Estimated care · ${money(run.owe)}</strong><br>${run.lines.map(l=>esc(services[l.item.id])+" × "+l.qty+" · "+money(l.owe)).join("<br>")}</p>` :
        row.needsFacility ? "<p class='note'>Add a facility price for each surgery to estimate this plan.</p>" :
        $("quotes").children.length ? "<p>Missing benefits for this scenario. Annual total unavailable.</p>" : ""}
      ${design ? `${(design.first||[]).map(offer=>`<p class="small"><strong>First ${offer.count} visits · ${money(offer.copay)} each</strong>Applies to ${offer.rows.map(id=>services[id]||({chiro:"chiropractic",acupuncture:"acupuncture"})[id]||id).join(", ")}. Regular rates follow.</p>`).join("")}
        ${design.tip ? `<p class="small">${esc(design.tip)}</p>` : ""}
        <dl>${[["Medical deductible",money(design.deductible)],...(design.rx_deductible ? [["Separate drug deductible",money(design.rx_deductible)]] : []),["Out-of-pocket limit",money(design.oop_max)],
        ...Object.entries(services).map(([key,name])=>[name,rate(design.rules[key])]),
        ["Tier 1 drugs",rate(design.rules.rx1)],["Emergency room",rate(design.rules.er)]]
        .map(([key,value])=>`<div><dt>${key}</dt><dd>${value}</dd></div>`).join("")}</dl>
        <p class="hint">Individual in-network benefits. Special visit allowances, separate drug deductibles and limits may apply.${info.status==="standard" ? " Uses the standard Cascade design." : ""}</p>` :
        `<p>${silver ? "Reduced Silver cost sharing" : "Benefits"} not verified. Check the exact plan document.</p>`}
      <p class="sources">${drug ? link(catalog.lists[catalog.plans[plan.id]] || catalog.directories[plan.carrier],"Insurer drug list") : ""}
      ${silver && design ? link(design.source,"Silver "+silver+" benefits") : link(info.source,info.status==="standard" ? "Standard benefits" : "Benefit document")}
      ${link(plan.source,"Rate schedule")} <span>Plan ID ${esc(plan.id)}</span></p>
    </div></details>`;
}

function savingsNote(help,income) {
  const notes = [];
  if (help.kids && !help.nobodyLeft) notes.push(help.kids===1 ?
    "One child may qualify for Apple Health and is excluded from these premiums." :
    `${help.kids} children may qualify for Apple Health and are excluded from these premiums.`);
  if (help.medicareCheck) notes.push("Showing full premiums. Check Medicare eligibility before applying for savings.");
  else if (income==null) notes.push("Showing full premiums. Add household income to estimate savings.");
  else if (help.medicaid || help.nobodyLeft) notes.push("Check Apple Health eligibility. Prices here show full marketplace premiums for the listed members.");
  else {
    if (help.credit) notes.push(`Estimated federal tax credit up to ${money(help.credit)} a month.`);
    if (help.stateAid) notes.push(`Cascade Care Savings up to ${money(help.stateAid)} a month on eligible plans.`);
    if (help.csr) notes.push("Silver "+help.csr+" may lower out-of-pocket costs on Silver plans.");
    if (!help.credit && !help.stateAid) notes.push("No premium savings included.");
  }
  return notes.join(" ");
}

function setup(filings,benefits,audit,places,catalog) {
  const plans = filings.counties[county];
  const review = audit?.counties[county];
  const current = review && review.plans===plans.length && audit.checked>=filings.checked && audit.filingsSha256;
  const companies = [...new Set(plans.map(p=>p.carrier))].sort((a,b)=>insurers[a].localeCompare(insurers[b]));
  const warnings = current ? review.issues : ["The latest county data has not been cross-checked."];
  const updateDeadline = () => {
    const deadline = enrollmentDate(new Date(),true);
    const dates = $("dates");
    if (dates.dataset.deadline===deadline) return;
    dates.dataset.deadline = deadline;
    dates.innerHTML = `<span>Rates checked ${date(filings.checked)}</span>${deadline ? link(exchange,deadline) : ""}`;
  };
  updateDeadline();
  document.addEventListener("visibilitychange",updateDeadline);
  setInterval(updateDeadline,60_000);
  $("market").innerHTML = `<div class="market-intro">
    <p>${plans.length} plans from ${companies.length} insurers · <a href="#evidence">Sources and limits</a></p>
    <a href="../">Change county</a></div>
    ${warnings.map(w=>`<p class="note">${esc(w)}</p>`).join("")}
    <a class="skip-plans" href="#result-note">Skip to plan prices ↓</a>
    <div class="market-grid">
      <div id="preferences">
        <section class="panel"><h2>Your household</h2>
          <div class="pair"><label>Ages to cover<input id="ages" value="40" autocomplete="off" placeholder="36, 38, 6"></label>
          <label>Household size<input id="size" type="number" min="1" max="12" value="1"></label></div>
          <p class="hint">Ages on Jan 1, separated by commas. Include everyone on your tax return in household size.</p>
          <label>Yearly household income ($)<input id="income" type="number" min="0" step="any" placeholder="Optional"></label>
          <label class="check"><input type="checkbox" id="employer"> I have an affordable job-based offer</label>
          <p class="hint">These estimates assume you qualify for federal credits if your income fits. Check pregnancy, immigration and other eligibility questions with ${link(exchange,"Healthplanfinder")}.</p>
        </section>
        <section class="panel"><h2>Expected care</h2>
          <p class="small">Enter an in-network price before insurance pays. Use freestanding prices for labs and scans. We use the same price across plans to compare benefits. Local negotiated prices vary.</p>
          <div id="quotes"></div>
          <button id="add-quote" class="chip">+ Add a service</button>
          <div class="pair" style="margin-top:10px">
            <label>Or add by code or procedure<input id="quote-code" type="search" list="quote-code-list" placeholder="e.g. 99214, spine care" autocomplete="off"><datalist id="quote-code-list"></datalist></label>
            <button id="lookup-code" type="button" class="chip" style="align-self:end">Look up price</button>
          </div>
          <p id="quote-code-status" class="hint" role="status"></p>
          <p class="hint">Estimates assign all care to one member. Include a separate facility fee if applicable.</p>
        </section>
        ${catalog ? `<section class="panel"><h2>Drug coverage</h2>
          <label>Compare a prescription<select id="medicine"><option value="">Choose a drug</option>${catalog.drugs.map(d=>option(d.id,d.name)).join("")}</select></label>
          <p class="hint">Selected drug rules appear on plan cards. Verify the exact strength and form. This does not add costs.</p></section>` : ""}
        <a class="jump" href="#facilities">Local hospitals and clinics ↓</a>
      </div>
      <section aria-label="Plan results">
        <details class="ranking-info"><summary><span aria-hidden="true">ⓘ</span> How ranking works</summary><p>Yearly cost uses the prices and services entered. The ranking excludes network fit, plan quality and drug coverage.</p></details>
        <div id="result-note" tabindex="-1" role="status"></div>
        <div class="market-filters">
          <label>Insurer<select id="carrier"><option value="">All insurers</option>${companies.map(c=>option(c,insurers[c])).join("")}</select></label>
          <label>Level<select id="level"><option value="">All levels</option>${[...new Set(plans.map(p=>p.metal))].sort().map(m=>option(m,m)).join("")}</select></label>
          <label>Sort by<select id="order"><option value="total">Yearly cost</option><option value="monthly">Monthly premium</option><option value="deductible">Deductible</option><option value="oop_max">Out-of-pocket limit</option></select></label>
        </div>
        <div class="market-bar"><label class="check"><input id="hsa" type="checkbox"> HSA eligible only</label><button class="link" id="clear">Clear filters</button></div>
        <p class="hint">Monthly prices cover everyone included. Deductibles and limits are per person. Expand a plan for benefits and documents.</p>
        <div id="matches"></div>
        <p>${link(exchange,"Confirm prices and enroll on Washington Healthplanfinder")}</p>
      </section>
    </div>
    <section class="panel" id="facilities">${directories(places)}</section>
    <section class="panel" id="evidence"><h2>Sources and limits</h2>
      <p>${link(filings.source,"Washington insurance commissioner")} · ${link(audit?.source,"County insurer list")}</p>
      <p>${current ? `County checks · ${date(audit.checked)}. ${review.plans} plans and ${review.carriers} insurers. ${warnings.length ? "See flags above." : "No discrepancies flagged in the county comparison."}` : "County check pending."}</p>
      <p>Rate schedules describe marketplace availability by county. Confirm your address and exact network with the insurer. Use the <a href="./">county calculator</a> for local clinic rates, pharmacy lists and maps.</p>
      <p>Estimates assume 12 months of coverage and use the county’s Silver benchmark before filters. Catastrophic plans are shown for households under 30. Check hardship exemptions separately.</p>
      <p>Calculations stay in your browser. Switching counties resets your answers.</p>
    </section>`;
  function render() {
    const ages = parseAges($("ages").value);
    const size = Number($("size").value);
    const income = $("income").value==="" ? null : Number($("income").value);
    const quotes = [...$("quotes").children];
    const error = householdError(ages,size,$("income").validity.valid) ||
      (quotes.some(q=>q.querySelector(":invalid")) ? "Enter a price and visit count for each service, or remove it." : "");
    if (error) {
      $("result-note").textContent = error;
      $("matches").replaceChildren();
      return;
    }
    const basket = quotes.map(q=>{
      const id = q.querySelector("select").value;
      return {item:{id,benefit:id,price:Number(q.querySelector(".price").value)},qty:Number(q.querySelector(".times").value)};
    });
    const {rows,help} = compareCounty(filings,benefits,county,{ages,size,income,employer:$("employer").checked},basket);
    const filtered = rows.filter(({plan,info})=>
      (!$("carrier").value || plan.carrier===$("carrier").value) &&
      (!$("level").value || plan.metal===$("level").value) && (!$("hsa").checked || info.hsa));
    const sort = $("order").value;
    const key = row => row[sort] ?? row.design?.[sort] ?? Infinity;
    filtered.sort((a,b)=>key(a)-key(b) || a.monthly-b.monthly || a.plan.name.localeCompare(b.plan.name));
    $("result-note").innerHTML = `<h2>${filtered.length} matching plans</h2>${esc(savingsNote(help,income))}`;
    const drug = catalog?.drugs.find(d=>d.id===$("medicine").value);
    $("matches").innerHTML = filtered.map(row=>card(row,catalog,drug)).join("") || "No plans match. Try clearing the filters.";
  }
  function addQuoteRow(serviceId = "", price = "") {
    $("quotes").insertAdjacentHTML("beforeend",`<div class="quote">
      <label>Service<select>${Object.entries(services).map(([id,label])=>option(id,label)).join("")}</select></label>
      <div class="pair"><label>Price each ($)<input required type="number" class="price" min="0" max="10000000" step=".01"></label>
      <label>Times a year<input class="times" required type="number" min="1" max="365" value="1"></label></div>
      <button class="link">Remove</button></div>`);
    const row = $("quotes").lastElementChild;
    if (serviceId && serviceId in services) row.querySelector("select").value = serviceId;
    if (price !== "") row.querySelector(".price").value = String(price);
    row.querySelector("button").onclick=()=>{row.remove();render();$("add-quote").focus();};
    row.querySelector("select").focus();
    render();
  }
  $("add-quote").onclick = () => addQuoteRow();
  const fillQuoteCodes = val => {
    const dl = $("quote-code-list");
    if (!dl) return;
    dl.innerHTML = searchIndex(codeReader.getIndex(), val, { limit: 15 }).map(m => `<option value="${esc(m.code)} · ${esc(m.name)}"></option>`).join("");
  };
  $("quote-code").oninput = e => {
    const val = e.target.value.trim();
    if (val.length < 2) return;
    if (!codeReader.getIndex()) codeReader.loadIndex().then(() => fillQuoteCodes($("quote-code").value.trim())).catch(() => {});
    else fillQuoteCodes(val);
  };
  $("lookup-code").onclick = async () => {
    const code = parseCodeQuery($("quote-code").value.split("·")[0]);
    if (!code) { $("quote-code-status").textContent = "Enter a 5-character CPT/HCPCS code (like 99214) or 3-digit MS-DRG."; return; }
    $("quote-code-status").textContent = `Looking up ${code} in ${county} County…`;
    try {
      const res = await codeReader.lookupCounty(county, code);
      if (!res.found) { $("quote-code-status").textContent = `No published ${county} County rates matched ${code}.`; return; }
      const row = guessBenefitRow(code);
      addQuoteRow(row in services ? row : "specialist", res.typical.toFixed(2));
      $("quote-code").value = "";
      $("quote-code-status").textContent = `Added ${code} (${res.service || res.group}) at typical local price ${money(res.typical)} (${res.count} local rates, ${money(res.low)}–${money(res.high)}).`;
    } catch {
      $("quote-code-status").textContent = `Couldn’t load prices for ${code}. Check your connection and try again.`;
    }
  };
  $("clear").onclick = ()=>{ $("level").value=$("carrier").value=""; $("hsa").checked=false; render(); };
  $("market").oninput = e => {
    if (e.target.id==="facility" || e.target.id==="quote-code") return;
    if (e.target.id==="ages") $("size").value=Math.max(Number($("size").value),parseAges(e.target.value).length);
    if (e.target.id!=="county") render();
  };
  if ($("facility")) {
    const filter = ()=>{
      const q = $("facility").value.trim().toLowerCase();
      let count = 0;
      for (const node of document.querySelectorAll(".places article")) {
        node.hidden = !node.textContent.toLowerCase().includes(q);
        if (!node.hidden) count++;
      }
      $("found").textContent = count+" facilities";
    };
    $("facility").oninput=filter;
    filter();
  }
  render();
}

const countySlug = county.toLowerCase().replaceAll(" ", "-");
Promise.all([
  waJson(`${countySlug}/data/quotes.json`),
  waJson("data/off-exchange.json").catch(() => null),
]).then(([data, off]) => {
  if (off?.[2027]) {
    const [filings, benefits] = data;
    const market = filings.counties[county] || [];
    const seen = new Set(market.map(p => p.id));
    for (const rawPlan of off[2027].plans || []) {
      if (seen.has(rawPlan.id)) continue;
      const area = Object.values(rawPlan.areas || {}).find(a => a.counties.includes(county));
      if (!area) continue;
      const { areas: _areas, ...rest } = rawPlan;
      market.push({ ...rest, premiums: area.premiums });
      benefits.plans[rest.id] = { design: rest.design, hsa: Boolean(rest.hsa), status: "nonstandard", source: rest.source };
      if (off[2027].designs?.[rest.design] && !benefits.designs[rest.design]) {
        benefits.designs[rest.design] = off[2027].designs[rest.design];
      }
    }
  }
  setup(...data);
}).catch(error=>{
  console.error(error);
  $("market").innerHTML='<p role="alert">Couldn’t load this county. Reload the page or check <a href="https://www.wahealthplanfinder.org/">Washington Healthplanfinder</a>.</p>';
});
