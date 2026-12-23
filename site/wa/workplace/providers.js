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
  const path = root + payer + "/" + key + ".json.gz";
  if (cache.has(path)) return cache.get(path);
  const response = await fetch(path,{credentials:"omit"});
  if (!response.ok) throw Error("Data unavailable");
  const data = await response.json();
  if (["providers","networks","codes"].includes(key)) cache.set(path,data);
  return data;
}

function reset() {
  version++;
  $("filters").hidden = $("more").hidden = true;
  $("status").textContent = $("file").textContent = "";
  section.replaceChildren();
}

function render(limit = 30) {
  shown = limit;
  section.replaceChildren();
  $("more").hidden = true;
  const choice = networks.find(([id]) => String(id) === $("network").value);
  $("file").textContent = choice ? "Source file · " + choice[3] : "";
  if (!choice) {
    $("status").textContent = "No matching network. Try a different filter.";
    return;
  }
  const bit = 1n << BigInt(choice[0]);
  const term = $("clinic").value.trim().toLowerCase();
  const matches = rows.filter(([route,pid]) => {
    const [county,name,city] = providers[pid];
    return (masks[route] & bit) && county === $("county").value &&
      (name+" "+city).toLowerCase().includes(term);
  }).sort((a,b) => a[5]-b[5]);
  $("status").textContent = matches.length.toLocaleString("en-US") + " rates for " + code +
    " in " + $("county").value + " County · lowest price first";
  for (const [,pid,basis,role,modifier,cents] of matches.slice(0,limit)) {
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
  if (previous && options.some(o=>o.option.value===previous)) $("network").value = previous;
  render();
}

$("payer").onchange = $("code").oninput = reset;
$("search").oninput = $("county").onchange = selectNetworks;
$("network").onchange = $("clinic").oninput = () => render();
$("more").onclick = () => render(shown+30);
document.querySelector("form").onsubmit = async event => {
  event.preventDefault();
  reset();
  const current = version;
  const payer = $("payer").value;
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
    const counties = [...new Set(rows.map(r=>providers[r[1]][0]))].sort();
    const selected = $("county").value || "King";
    $("county").replaceChildren(...counties.map(c=>new Option(c,c)));
    if (counties.includes(selected)) $("county").value = selected;
    $("network").replaceChildren();
    $("search").value = $("clinic").value = "";
    $("filters").hidden = false;
    selectNetworks();
  } catch {
    if (current === version) $("status").textContent = "Couldn’t load these provider prices. Try again.";
  }
};
