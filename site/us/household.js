import levels from "./eligibility-data.mjs";
import { povertyGuideline } from "./compare.mjs";
import { coverageLabels, coverageOrder } from "../coverage-options.js?v=69ef0e95c4";
import {
  medicareUrl,
  loadMedicare,
  medicareFields,
  medicareYear,
  cleanMedicare,
  money,
  esc,
} from "../medicare.js?v=82d0c44bb3";
import { cashExample } from "../wa/king/cash-alternatives.js?v=3b1722cc6b";
import { insurers } from "./workplace/data.js?v=ad0e3d7c73";
import { picker, officeRate } from "./workplace/network.js?v=1e0bf21ab0";
import { openWorkplace } from "./workplace/open.js?v=7a304d57b3";
import { fetchWorkplaceRate } from "../wa/king/ratecommons.js?v=4b54ef9557";
import { workplaceYear } from "../wa/king/wa-estimates.js?v=9275155f39";

const labels = { ...coverageLabels, appleMember: "Medicaid / CHIP" };
const option = (value, label, current) =>
  `<option value="${esc(value)}" ${value === current ? "selected" : ""}>${esc(label)}</option>`;

export function householdMembers(ages, people, state, income, size) {
  const limits = levels[state];
  return ages.map((age, i) => {
    const limit = limits?.[age < 1 ? 0 : age < 2 ? 1 : age < 6 ? 2 : age < 19 ? 3 : age < 21 && limits[7] ? 7 : 6];
    const eligible =
      age < 65 &&
      limit > 0 &&
      income !== "" &&
      Number(income) >= 0 &&
      Number(income) <= (povertyGuideline(state, size) * (limit + 5)) / 100;
    const choice = people[i]?.choice;
    return {
      age,
      i,
      coverage: Object.hasOwn(labels, choice) ? choice : age >= 65 ? "medicare" : "market",
      ...coverageOrder(age, eligible),
    };
  });
}

const plans = ["aetna", "anthem", "bcbs", "cigna", "uhc"];
const design = ["deductible", "coinsurance", "oopMax", "copay", "monthly"];
export function cleanMembers(saved) {
  if (!Array.isArray(saved)) return [];
  return saved.slice(0, 99).map((p) => {
    const member = { scenario: cleanMedicare(p?.scenario), care: {}, benefits: {} };
    if (Object.hasOwn(labels, p?.choice)) member.choice = p.choice;
    for (const [id, n] of Object.entries(p?.care || {}))
      if (/^[a-z][a-z_0-9]{0,79}$/.test(id) && Number.isInteger(n) && n > 0 && n <= 365) member.care[id] = n;
    for (const key of design) {
      const v = p?.benefits?.[key];
      if (v != null && v !== "" && +v >= 0 && +v <= (key === "coinsurance" ? 100 : 99999))
        member.benefits[key] = String(+v);
    }
    if (plans.includes(p?.payer)) member.payer = p.payer;
    if (typeof p?.network === "string") member.network = p.network.slice(0, 512);
    return member;
  });
}

function workplace(p, age, care, total="") {
  const fields = ["Deductible", "Coinsurance (%)", "Out-of-pocket max", "Flat copay", "Monthly payroll premium"];
  const benefits = design.map((key,i)=>{
    const amount = key !== "coinsurance";
    const input = `<input name="${key}" type="number" min="0" max="${amount ? 99999 : 100}" step="0.01"
      inputmode="decimal" placeholder="${amount ? "Optional" : "20"}" value="${esc(p.benefits[key] || "")}">`;
    return `<label>${fields[i]}${amount ? '<span class="money">'+input+'</span>' : input}</label>`;
  }).join("");
  const live = p.payer==="anthem";
  const selected = p.payer && (p.network || live);
  const title = [live ? "Anthem" : insurers[p.payer],p.network].filter(Boolean).join(" · ");
  return `<section class="panel work-benefits">
    <h2>Workplace plan benefits <span class="hint">(optional)</span></h2>
    <p class="hint">Use your Summary of Benefits and Coverage to estimate your share of negotiated prices.</p>
    <div class="work-inputs">${benefits}</div>
    <p class="hint">A flat copay overrides coinsurance. Enter the premium once per policy.</p>
    ${age >= 65 ? '<p class="hint">If you also have Medicare, check which plan pays first.</p>' : ""}
    <button type="button" class="btn" data-work-mode="estimate">Estimate care costs on this plan →</button>
  </section>
  <section class="panel work-overview">
    <div class="work-network">
      <h2>Workplace network</h2>
      ${selected ? `<div class="wp-selected"><strong>${esc(title)}</strong>
        <button class="link" type="button" data-change-network>Change network</button></div>` : '<div data-network-picker></div>'}
      <p class="hint">${live ? "Anthem office lookups send state, network, insurer and service code to RateCommons. Provider search covers the four other insurers." :
        "Use the network on your insurance card. Estimate costs uses this network automatically."}</p>
    </div>
    <div class="work-summary">
      <h2>2027 care spending</h2>
      <p class="work-edit">${selected ? esc(title) : "Choose a workplace network to look up rates."}
        <button type="button" class="link" data-work-mode="results">Edit insurance</button></p>
      <div data-work-total>${total || "Add expected care or your monthly premium to see a yearly estimate."}</div>
      <p class="hint">Office estimates use statewide network medians and the same benefit rule for each service. Missing rates and separate facility charges are excluded.</p>
      <button type="button" class="btn secondary" data-workplace-prices="">Search provider prices by code</button>
    </div>
  </section>
  <section class="panel work-care"><h2>Estimate care costs</h2>${care}</section>`;
}
export function householdPanel(root, refresh, saveMember, navigate) {
  let people = [],
    rates,
    catalog,
    pending = false,
    currentState, currentCounty;
  const stateRates = new Map();
  const fetching = new Set();
  // Use only the selected person's expected care. Live Anthem requests still
  // require a click for each code.
  async function loadEstimates() {
    const row = root.querySelector(".work-member:not([hidden])");
    const p = row && people[row.dataset.person];
    if (!p?.network || !Object.hasOwn(insurers,p.payer)) return;
    const state = currentState, {payer,network} = p;
    const requests = [];
    for (const button of row.querySelectorAll("[data-rate]")) {
      const code = button.dataset.rate;
      const key = JSON.stringify([state,payer,network,code]);
      if (stateRates.has(key)) continue;
      button.disabled = true;
      button.textContent = "Checking network rate…";
      if (fetching.has(key)) continue;
      fetching.add(key);
      requests.push(officeRate(code,{state,payer,network}).then(result=>{
        stateRates.set(key,result);
        fetching.delete(key);
      }));
    }
    if (!requests.length) return;
    await Promise.all(requests);
    if (currentState===state && p.payer===payer && p.network===network && people.includes(p)) refresh();
  }
  function load(medicare) {
    if (medicare && rates === undefined) {
      rates = null;
      loadMedicare().then((data) => {
        rates = data;
        refresh();
      });
    }
    if (pending || catalog) return;
    pending = true;
    fetch(medicareUrl(location.hostname).replace("fees.json", "care.json"))
      .then((r) => {
        if (!r.ok) throw Error("Care catalog unavailable");
        return r.json();
      })
      .then((items) => {
        // Use the same internal keys as the WA checklist and saved comparisons.
        for (const it of items) {
          if (it.group !== "diagnostic_tests") continue;
          it.group = "lab";
          if (it.id === "thyroid_test") it.id = "tsh";
          if (it.id === "iron_test") it.id = "ferritin";
        }
        catalog = new Map(items.map((it) => [it.id, it]));
        catalog.set("wellness", { id: "wellness", name: "Yearly wellness visit" });
      })
      .catch(() => {
        catalog = new Map();
      })
      .finally(() => {
        pending = false;
        refresh();
      });
  }
  function panel(p, coverage, zip, age) {
    if (coverage === "market") return "";
    if (coverage === "appleMember")
      return '<p class="hint">Included in household size. Benefits depend on your state and plan.</p>';
    const medicare = coverage === "medicare",
      work = coverage === "workplace";
    load(medicare);
    let body = medicare
      ? medicareFields(p.scenario, zip)
      : work
        ? ""
        : '<p class="hint">Self-pay prescription comparisons. Medical cash charges need a local provider rate and are excluded here.</p>';
    if (!catalog?.size) {
      const status = pending ? "Loading care…" : "Care data unavailable.";
      return work ? workplace(p, age, status) : body + status;
    }

    const drug = (it) => it.group === "rx";
    const allowed = (it) =>
      medicare ||
      (work ? !drug(it) && it.codes?.length === 1 && !it.facility && /^\d{5}$/.test(it.codes[0]) : drug(it));
    const entries = [...catalog.values()].filter(allowed);
    const care = Object.fromEntries(
      Object.entries(p.care).filter(([id]) => catalog.has(id) && allowed(catalog.get(id))),
    );
    const key = (code) => JSON.stringify([currentState, p.payer, p.network, code]);
    const lookup = (code) => stateRates.get(key(code))?.rate;
    const basket = Object.entries(care).map(([id, qty]) => ({ item: catalog.get(id), qty }));
    let total = 0,
      partial = false;
    if (medicare) {
      const year = medicareYear({ ...p, care }, catalog, { rates, zip });
      total = year.total;
      partial = !!(year.missing.length || year.partial.length);
      for (const line of year.lines) basket.find((e) => e.item.id === line.id).quote = line;
      if (year.missing.length)
        body += '<p class="hint">Missing from total · ' + esc(year.missing.join(", ")) + "</p>";
      if (year.extra) body += "<p>Part A stays · " + money(year.extra) + "</p>";
    } else if (work) {
      const y = workplaceYear(basket, p.benefits, {}, 0, lookup);
      total = y.total + 12 * Number(p.benefits.monthly || 0);
      partial = !p.benefits.monthly || y.missing.length > 1;
      for (const line of y.lines)
        basket.find((e) => e.item === line.item).quote = { total: line.owe, prompt: line.reason };
    }
    body += `<label>Expected care<select data-care><option value="">Add a service or medicine</option>${entries.map((it) => option(it.id, it.name)).join("")}</select></label>`;
    for (const { item, qty, quote: q } of basket) {
      const benchmark = drug(item) && cashExample(item);
      if (!work && !medicare && benchmark) total += qty * benchmark.low;
      const code = item.codes?.[0],
        result = stateRates.get(key(code));
      const setting = p.scenario.careTerms?.[item.id]?.setting || "0";
      const showSetting =
        medicare && !item.facility && item.id !== "er" && item.group !== "dme" && (q?.fee || setting === "1");
      body += `<div class="member-line"><label>${esc(item.name)} × <input type="number" min="0" max="365" data-count="${item.id}" value="${qty}"></label>
      ${q ? `<strong>${esc(q.total != null ? money(q.total) : q.prompt || q.label)}</strong><p class="hint">${esc(q.note || "")}</p>` : ""}
      ${showSetting ? `<label>Care setting<select data-setting="${item.id}">${option("0", "Office or independent clinic", setting)}${option("1", "Hospital outpatient · clinician only", setting)}</select></label>` : ""}
      ${benchmark ? `<p class="hint"><a href="${esc(benchmark.source)}" target="_blank" rel="noreferrer">${esc(benchmark.label)}</a> · ${money(benchmark.low * qty)} for ${qty} fill(s). ${esc(benchmark.note)}</p>` : ""}
      ${
        work
          ? `${p.payer && !result?.rate ? `<button type="button" class="btn secondary" data-rate="${code}">${result ? "Retry office rate" : "Look up office rate"}</button>` : ""}
      ${p.payer && p.payer!=="anthem" && p.network ? `<button type="button" class="btn secondary" data-workplace-prices="${code}">Compare provider prices</button>` : ""}
      <p class="hint">${result?.rate ? (result.rate.fallback ? "Insurer-wide" : "Network") + " median " + money(result.rate.median) + (result.rate.basis ? " · "+esc(result.rate.basis) : "") : result?.error ? esc(result.error) : result ? "No rate found. Confirm your network." : ""}</p>`
          : ""
      }
      <button class="link" type="button" data-remove="${item.id}">Remove</button></div>`;
    }
    if (!work && !medicare && !basket.length) {
      p.partial = true;
      return body;
    }
    p.total = total;
    p.partial = partial || (!medicare && !work);
    const missing = p.partial && !total && !basket.some(({quote}) => quote?.total === 0);
    if (work) {
      const annualPremium = 12 * Number(p.benefits.monthly || 0);
      const summary = missing ? "" : `<dl class="work-costs">
        <div><dt>Annual premiums</dt><dd>${p.benefits.monthly ? money(annualPremium) : "Not entered"}</dd></div>
        <div><dt>Estimated care</dt><dd>${money(total-annualPremium)}</dd></div>
      </dl><strong data-person-year>${p.partial ? "Partial " : ""}2027 total · ${money(total)}</strong>`;
      return workplace(p, age, body, summary);
    }
    if (missing)
      return body + '<p class="hint">The annual cost is unavailable. Enter known costs or check with the plan.</p>';
    return body + `<strong data-person-year>${p.partial ? "Partial " : ""}2027 total · ${money(total)}</strong>`;
  }
  function draw(ages, state, zip, income, size, screeningSize, county) {
    currentCounty = county;
    currentState = state;
    if (ages.some((a) => !Number.isInteger(a) || a < 0 || a > 120) || ages.length > 99) {
      root.replaceChildren();
      return { shoppers: ages.map((age, i) => ({ age, i })), extra: 0 };
    }
    while (people.length < ages.length) people.push({ care: {}, scenario: {}, benefits: {} });
    people.length = ages.length;
    const members = householdMembers(ages, people, state, income, screeningSize);
    const shoppers = members.filter((m) => m.coverage === "market");
    const expanded = [...root.querySelectorAll("details[open]")].map(
      (d) => d.closest("[data-person]").dataset.person,
    );
    let extra = 0,
      partial = false;
    root.innerHTML = members
      .map(({ age, i, coverage }) => {
        const p = people[i];
        p.total = 0;
        p.partial = false;
        const content = panel(p, coverage, zip, age);
        extra += p.total;
        partial ||= p.partial || coverage === "appleMember" || (coverage !== "market" && !catalog?.size);
        // The shared editor owns coverage changes. This panel only shows
        // inputs and costs specific to the selected public or private program.
        if (!content) return "";
        if (coverage === "workplace")
          return `<div data-person="${i}" class="work-member" hidden>${content}</div>`;
        return `<div data-person="${i}"><strong>Person ${i + 1} · age ${age} · ${labels[coverage]}</strong>
      ${content}</div>`;
      })
      .join("");
    for (const host of root.querySelectorAll("[data-network-picker]")) {
      const member = people[host.closest("[data-person]").dataset.person];
      host.append(picker(member.payer,member.network,(payer,network)=>{
        member.payer = payer;
        member.network = network;
        refresh();
        saveMember();
      },{includeAnthem:true,state,county}));
    }
    for (const d of root.querySelectorAll("details"))
      d.open = expanded.includes(d.closest("[data-person]").dataset.person);
    if (members.length !== shoppers.length)
      root.insertAdjacentHTML(
        "beforeend",
        `<p class="hint" data-shopping>${shoppers.length} shopping for Marketplace coverage · ${size} in tax household. ${partial ? "Some costs are excluded." : ""}</p>`,
      );
    if (!shoppers.length && members.length > 1 && (!partial || extra > 0))
      root.insertAdjacentHTML(
        "beforeend",
        `<strong data-household-year>${partial ? "Partial " : ""}2027 household total · ${money(extra)}</strong>`,
      );
    return { shoppers, extra, partial, members, records: people };
  }
  root.addEventListener("click", async (e) => {
    const t = e.target.closest("button");
    if (!t) return;
    const p = people[t.closest("[data-person]").dataset.person];
    if (t.dataset.workMode) {
      navigate(t.dataset.workMode);
      document.querySelector('#modes [aria-pressed=true]').focus();
      return;
    }
    if (t.hasAttribute("data-change-network")) {
      p.network = p.payer = "";
      refresh();
      saveMember();
      return;
    }
    if (t.hasAttribute("data-workplace-prices")) {
      openWorkplace({state:currentState,county:currentCounty,payer:p.payer,network:p.network,code:t.dataset.workplacePrices});
      return;
    }
    if (t.dataset.remove) { delete p.care[t.dataset.remove]; saveMember(); }
    else if (t.dataset.rate) {
      const code = t.dataset.rate,
        state = currentState;
      const key = JSON.stringify([state, p.payer, p.network, code]);
      t.disabled = true;
      stateRates.set(key, await (p.payer==="anthem" ? fetchWorkplaceRate : officeRate)(code, { state, payer: p.payer, network: p.network }));
    } else return;
    refresh();
  });
  root.onchange = ({ target: t }) => {
    if (!t.reportValidity()) return;
    const p = people[t.closest("[data-person]").dataset.person];
    if (t.hasAttribute("data-care") && t.value) p.care[t.value] = Math.min(365, (p.care[t.value] || 0) + 1);
    else if (t.dataset.count) {
      if (+t.value) p.care[t.dataset.count] = +t.value;
      else delete p.care[t.dataset.count];
    } else if (t.dataset.setting) (p.scenario.careTerms ||= {})[t.dataset.setting] = { setting: t.value };
    else if (design.includes(t.name)) p.benefits[t.name] = t.value;
    else if (t.name) {
      p.choice = "medicare";
      p.scenario[t.name] = t.value;
    }
    refresh();
  };
  return {
    draw, loadEstimates,
    save: () => cleanMembers(people),
    restore: (saved) => {
      people = cleanMembers(saved);
    },
  };
}
