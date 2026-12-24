const local = ["localhost","127.0.0.1"].includes(location.hostname);
const root = (local ? location.origin : "https://data.benefitpredict.org") +
  "/releases/wa-workplace-providers-2026.10.1/WA/";
const $ = id => document.getElementById(id);
const section = document.querySelector("section");
const usd = new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"});
let version = 0;
let networks, providers, masks, rows, code, shown;
const cache = new Map();

async function read(payer,key) {
  const path = (payer.endsWith("-dec") ? "./december/" : root) + payer + "/" + key + ".json.gz";
  if (cache.has(path)) return cache.get(path);
  const response = await fetch(path,{credentials:"omit"});
  if (!response.ok) throw Error("Data unavailable");
  const data = await response.json();
  if (["providers","networks","codes"].includes(key)) cache.set(path,data);
  return data;
}

const form = document.querySelector("form");
const intro = $("hint").textContent;
const notes = {
  "uhc-dec":"Confirm dates with your plan. UnitedHealthcare’s December index is dated January 1, 2027 and links to December 1, 2026 rates.",
  "bcbs-dec":"Premera Blue Cross index and rates dated December 2, 2026.",
  "anthem-dec":"Anthem’s December 1, 2026 index links to November 10 and 15 Washington BlueCard files. Check whether your plan uses this access network."
};
if (local) {
  for (const [id,name] of Object.entries({"uhc-dec":"UnitedHealthcare · Dec 2026 (check dates)",
      "bcbs-dec":"BCBS · Premera · Dec 2026","anthem-dec":"Anthem · WA BlueCard · Dec 2026"})) {
    $("payer").add(new Option(name,id));
  }
}
const payers = Object.fromEntries([...$("payer").options].map(o=>[o.value,o.text]));
let selectedPlan = null;
let catalogPromise, searchTimer;
let results = [];
const normalize = value => value.normalize("NFKD").toLowerCase().replace(/[^a-z0-9]+/g," ").trim();

async function catalog() {
  const response = await fetch("./plans.json.gz",{credentials:"omit"});
  if (!response.ok) throw Error("Employer index unavailable");
  const data = await response.json();
  const plans = [];
  for (const [payer,[ids,records]] of Object.entries(data)) {
    for (const [sponsor,name,suffix,links] of records) {
      const sources = links.map(index=>ids[index]);
      if (!sources.length || sources.some(s=>!s)) throw Error("Incomplete plan");
      const product = name.replace(/([A-Z]{2,})(?=[A-Z][a-z])/g,"$1 ");
      const description = payers[payer]+(notes[payer] ? "" : " · Oct 2026")+" · "+product+" · Sponsor ID ends in "+suffix;
      plans.push({payer,sponsor,sources,description,
        text:normalize(sponsor+" "+description),employer:normalize(sponsor)});
    }
  }
  return plans;
}

function choose(plan) {
  reset();
  selectedPlan = plan;
  $("plans").replaceChildren();
  $("nextPlans").hidden = true;
  $("chosen").hidden = false;
  $("chosen").textContent = plan.sponsor+" · "+plan.description;
  $("hint").textContent = plan.sources.length > 1
    ? "This plan lists several files. Enter a code to compare linked files or select your network."
    : "Prices are limited to the file linked to this plan.";
  if (notes[plan.payer]) $("hint").textContent += " "+notes[plan.payer];
  $("payer").value = plan.payer;
  $("payerLabel").hidden = $("searchLabel").hidden = true;
  form.hidden = false;
  $("code").focus();
  if ($("code").value.trim()) form.requestSubmit();
}

function showPlans() {
  const start = $("plans").childElementCount;
  for (const plan of results.slice(start,start+20)) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = plan.sponsor;
    const info = document.createElement("span");
    info.textContent = plan.description+" · "+plan.sources.length+
      (plan.sources.length===1 ? " file" : " files")+" · "+plan.sources[0].slice(0,8);
    button.append(info);
    button.onclick = () => choose(plan);
    $("plans").append(button);
  }
  $("nextPlans").hidden = $("plans").childElementCount >= results.length;
}

function searchEmployer() {
  reset();
  const current = version;
  selectedPlan = null;
  clearTimeout(searchTimer);
  $("plans").replaceChildren();
  $("chosen").hidden = $("nextPlans").hidden = true;
  $("payerLabel").hidden = $("searchLabel").hidden = false;
  const query = normalize($("employer").value);
  form.hidden = Boolean(query);
  $("clearPlan").hidden = !query;
  $("hint").textContent = query ? "Enter at least two characters." : intro;
  if (query.length < 2) return;
  $("hint").textContent = "Searching plan disclosures…";
  searchTimer = setTimeout(async () => {
    try {
      const data = await (catalogPromise ??= catalog());
      if (version !== current) return;
      const words = query.split(" ");
      results = data.filter(plan=>words.every(w=>plan.text.includes(w)));
      results.sort((a,b)=>Number(b.employer.startsWith(query))-Number(a.employer.startsWith(query)) ||
        a.sponsor.localeCompare(b.sponsor) || Number(a.payer==="anthem-dec")-Number(b.payer==="anthem-dec"));
      $("hint").textContent = results.length ?
        results.length+" matching plan records. Select the sponsor and plan shown in your benefits documents." :
        "No linked employer plan found. Check the legal sponsor name or browse by network.";
      showPlans();
    } catch {
      catalogPromise = null;
      if (version === current) $("hint").textContent = "Couldn’t load the local employer index. Please try again.";
    }
  },150);
}
$("employer").oninput = searchEmployer;
$("nextPlans").onclick = showPlans;
$("clearPlan").onclick = () => {
  $("employer").value = "";
  searchEmployer();
  $("employer").focus();
};

function reset() {
  version++;
  $("compareFiles").hidden = $("filters").hidden = $("more").hidden = true;
  $("status").textContent = $("file").textContent = "";
  section.replaceChildren();
}

let comparing = false;
$("compareFiles").onclick = () => {
  $("network").value = "";
  comparing = true;
  render();
};
function render(limit = 30) {
  shown = limit;
  section.replaceChildren();
  $("more").hidden = true;
  const choice = networks.find(([id]) => String(id) === $("network").value);
  $("file").textContent = choice ? "Source file · " + choice[3] : "";
  if (choice) comparing = false;
  const compare = selectedPlan && comparing && !$("compareFiles").hidden;
  if (selectedPlan && !choice && !compare) {
    $("status").textContent = $("network").options.length > 1
      ? "Choose your network or compare linked files."
      : "No qualifying prices for this plan in this county.";
    return;
  }
  if (!choice && !compare) {
    $("status").textContent = "No matching network. Try a different filter.";
    return;
  }
  if (compare) $("file").textContent = "Showing all files linked to this plan with rates in the selected county. Expand each price to check its source.";
  const bit = compare ? networks.reduce((m,[id])=>m | (1n<<BigInt(id)),0n) : 1n << BigInt(choice[0]);
  const term = $("clinic").value.trim().toLowerCase();
  const matches = rows.filter(([route,pid]) => {
    const [county,name,city] = providers[pid];
    return (masks[route] & bit) && county === $("county").value &&
      (name+" "+city).toLowerCase().includes(term);
  }).sort((a,b) => a[5]-b[5]);
  $("status").textContent = matches.length.toLocaleString("en-US") + " rates for " + code +
    " in " + $("county").value + " County · lowest price first";
  for (const [route,pid,basis,role,modifier,cents] of matches.slice(0,limit)) {
    const [,name,city,offices] = providers[pid];
    const card = document.createElement("article");
    const price = document.createElement("strong");
    price.textContent = usd.format(cents/100);
    const title = document.createElement("h3");
    title.textContent = name;
    const detail = document.createElement("p");
    detail.textContent = [city,offices>1 ? offices+" offices" : "",basis,role,
      modifier === "-" ? "" : "Modifier "+modifier].filter(Boolean).join(" · ");
    card.append(price,title,detail);
    if (compare) {
      const files = networks.filter(([id])=>masks[route] & (1n<<BigInt(id)));
      const details = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = files.length === 1 ? "1 source file" : files.length+" source files";
      details.append(summary);
      for (const [,source,,file] of files) {
        const line = document.createElement("p");
        line.textContent = source.slice(0,8)+" · "+file;
        details.append(line);
      }
      card.append(details);
    }
    section.append(card);
  }
  $("more").hidden = matches.length <= limit;
}

function selectNetworks() {
  const term = $("search").value.toLowerCase().trim();
  const counts = new Map();
  for (const [route,pid] of rows) {
    if (providers[pid][0] === $("county").value) counts.set(route,(counts.get(route)||0)+1);
  }
  comparing = false;
  const previous = $("network").value;
  const options = [];
  for (const [id,source,label,file] of networks) {
    const bit = 1n << BigInt(id);
    let count = 0;
    for (const [route,n] of counts) if (masks[route] & bit) count += n;
    if (!count) continue;
    const name = (label || file).replace(/^\d{4}-\d\d-\d\d_/,"")
      .replace(/_in-network-rates\.json\.gz$/,"").replaceAll("_"," ");
    if ((name+" "+file+" "+source).toLowerCase().includes(term)) {
      options.push({count,option:new Option(name+" · "+source.slice(0,8)+" · "+count+" rates",id)});
    }
  }
  options.sort((a,b)=>b.count-a.count);
  $("network").replaceChildren(...options.map(o=>o.option));
  $("compareFiles").hidden = !(selectedPlan && selectedPlan.sources.length > 1 && options.length);
  if (selectedPlan && selectedPlan.sources.length > 1) {
    $("network").prepend(new Option("Select your network file",""));
    $("network").value = "";
  }
  if (!selectedPlan && previous && options.some(o=>o.option.value===previous)) $("network").value = previous;
  render();
}

$("code").oninput = reset;
$("payer").onchange = () => {
  reset();
  $("hint").textContent = notes[$("payer").value] || "October 2026 network files.";
};
$("search").oninput = $("county").onchange = selectNetworks;
$("network").onchange = $("clinic").oninput = () => render();
$("more").onclick = () => render(shown+30);
document.querySelector("form").onsubmit = async event => {
  event.preventDefault();
  reset();
  const current = version;
  const payer = selectedPlan?.payer || $("payer").value;
  const key = $("code").value.trim().toUpperCase();
  if (!/^(?:\d{5}|\d{4}[FTUM]|[A-CE-Z]\d{4}|MS-DRG-\d{3})$/.test(key)) {
    $("status").textContent = "Enter a CPT, non-dental HCPCS or MS-DRG code.";
    return;
  }
  $("status").textContent = "Looking up "+key+"…";
  try {
    const codes = await read(payer,"codes");
    if (current !== version) return;
    if (!codes.includes(key)) {
      $("status").textContent = "No qualifying provider prices for "+key+".";
      return;
    }
    const data = await Promise.all(["networks","providers",key].map(k=>read(payer,k)));
    if (current !== version) return;
    [networks,providers,[masks,rows]] = data;
    code = key;
    masks = masks.map(hex=>BigInt("0x"+hex));
    if (selectedPlan) {
      networks = networks.filter(([,source])=>selectedPlan.sources.includes(source));
      if (networks.length !== selectedPlan.sources.length) throw Error("Snapshot mismatch");
      const allowed = networks.reduce((bits,[id])=>bits | (1n << BigInt(id)),0n);
      rows = rows.filter(([route])=>masks[route] & allowed);
      if (!rows.length) {
        $("status").textContent = "No qualifying prices for "+key+" under this plan in Washington.";
        return;
      }
    }
    const counties = [...new Set(rows.map(r=>providers[r[1]][0]))].sort();
    const selected = $("county").value || "King";
    $("county").replaceChildren(...counties.map(c=>new Option(c,c)));
    if (selectedPlan && !counties.includes(selected)) {
      $("county").prepend(new Option(selected,selected));
    }
    if (selectedPlan || counties.includes(selected)) $("county").value = selected;
    $("network").replaceChildren();
    $("search").value = $("clinic").value = "";
    $("filters").hidden = false;
    selectNetworks();
  } catch {
    if (current === version) $("status").textContent = "Couldn’t load these provider prices. Try again.";
  }
};
