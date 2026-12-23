import { savingAllowed, setRemember, writeHousehold, removeHouseholds } from "../../app/privacy.js";

const $ = id => document.getElementById(id);
const money = new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"});
const usd = cents => money.format(cents/100);
const key = "benefitpredict.workplace.v1";
const fields = ["network","state","rule","percent","deductible","cap","copay"];
const labels = {"11":"Office","19":"Off-campus outpatient","21":"Inpatient","22":"Outpatient hospital",
  "23":"Emergency department","24":"Surgery center","81":"Independent lab","CSTM-00":"Custom setting (CSTM-00)"};
const option = (title,value="") => new Option(title,value);
const text = (type,content) => {
  const item = document.createElement(type);
  item.textContent = content;
  return item;
};
let catalog, version = 0, records = [], providers = [], limit = 30;
const status = message => { $("status").textContent = message; };

function save() {
  try {
    writeHousehold(key,Object.fromEntries(fields.map(name=>[name,$(name).value])));
  } catch { $("saved").textContent = "This browser couldn’t save your details."; }
}

$("remember").checked = savingAllowed();
$("remember").onchange = () => {
  try {
    setRemember($("remember").checked);
    if (savingAllowed()) save();
    else $("saved").textContent = "Saved household details removed.";
  } catch { $("saved").textContent = "This browser blocked the privacy change."; }
};
$("remove").onclick = () => {
  try {
    removeHouseholds();
    location.reload();
  } catch { $("saved").textContent = "This browser blocked removal."; }
};

function share() {
  const rule = $("rule").value;
  for (const name of ["percent","deductible","copay","cap"]) {
    const visible = rule !== "none" && (name==="cap" || (name==="copay") === (rule==="fixed"));
    $(name).parentElement.hidden = !visible;
    $(name).disabled = !visible;
  }
  $("advice").textContent = "";
  if (rule==="none") return null;
  if (["percent","deductible","cap","copay"].some(id=>!$(id).checkValidity())) {
    $("advice").textContent = "Enter valid benefit amounts to see estimates. Zero is allowed.";
    return null;
  }
  const units = id => Math.round($(id).valueAsNumber*100);
  const cap = $("cap").value ? units("cap") : Infinity;
  if (rule==="fixed") return cents=>Math.min(cents,cap,units("copay"));
  return cents=>{
    const first = Math.min(cents,units("deductible"));
    return Math.min(cap,first+Math.round((cents-first)*units("percent")/10000));
  };
}

// Compare only within the loaded state, network, code and place. Keep the original cents.
function flagUnusual() {
  const amounts = new Map();
  for (const [,,place,cents] of records) {
    if (!amounts.has(place)) amounts.set(place,[]);
    amounts.get(place).push(cents);
  }
  let count = 0;
  for (const row of records) {
    const group = amounts.get(row[2]); // already sorted by amount
    if (group.length<20) continue;
    const mid = Math.floor(group.length/2);
    const median = (group[mid]+group[Math.floor((group.length-1)/2)])/2;
    if (row[3]*5<median || row[3]>5*median) {
      row.push(median);
      count++;
    }
  }
  $("unusual").checked = false;
  $("review").hidden = !count;
  $("explanation").textContent = "Include unusual rates ("+count+"). These are below one fifth or above five times the median for the same network, code, state and setting.";
}

function render() {
  const estimate = share();
  if (!records.length) return;
  const term = $("filter").value.trim().toLowerCase();
  const place = $("place").value;
  const matches = records.filter(([id,,pos,,flag])=>
    (!flag || $("unusual").checked) &&
    (!place || pos===place) && (!term || providers[id].slice(0,3).join(" ").toLowerCase().includes(term)));
  const fragment = document.createDocumentFragment();
  for (const [id,,pos,cents,median] of matches.slice(0,limit)) {
    const [provider,city,zip] = providers[id];
    const card = document.createElement("article");
    const info = document.createElement("div");
    info.append(text("h3",provider),text("p",city+" · "+zip+" · "+labels[pos]));
    const price = document.createElement("div");
    price.append(text("small","Negotiated rate"),text("strong",usd(cents)));
    if (median) {
      const warning = text("p","Unusual rate · median "+usd(median)+". Confirm this amount before relying on it.");
      warning.className = "warning";
      info.append(warning);
    }
    if (estimate && !median) price.append(text("p","Est. you pay "+usd(estimate(cents))));
    card.append(info,price);
    fragment.append(card);
  }
  $("prices").replaceChildren(fragment);
  $("more").hidden = matches.length <= limit;
  status(matches.length ? matches.length.toLocaleString("en-US")+" rates · "+$("network").selectedOptions[0].text+
    " · "+$("state").value+" · "+$("code").value+" · Lowest rate first" : "No matching rates. Try a different city or setting.");
}

function reset() {
  version++;
  records = [];
  $("review").hidden = $("refine").hidden = $("more").hidden = true;
  $("prices").replaceChildren();
  status("Select a network, state and billing code.");
}

function codes() {
  reset();
  const valid = catalog.states[$("state").value]?.[$("network").value] || [];
  const selected = $("code").value;
  $("code").replaceChildren(option("Choose a code"),...valid.map(c=>option(c,c)));
  if (valid.includes(selected)) $("code").value = selected;
  if ($("network").value && $("state").value && !valid.length) status("No qualifying rates for that network in this state.");
}

async function data(path) {
  const result = await fetch("./data/"+path+".json.gz",{credentials:"omit"});
  if (!result.ok) throw Error("Missing file");
  return result.json();
}

$("lookup").onsubmit = async event => {
  event.preventDefault();
  reset();
  const token = version;
  const state = $("state").value;
  const code = $("code").value;
  const network = $("network").value;
  if (!catalog.states[state]?.[network]?.includes(code)) return;
  status("Loading rates…");
  try {
    const [directory,rows] = await Promise.all([data(state+"/providers"),data(state+"/"+code)]);
    if (version!==token) return;
    const bit = 1 << catalog.networks.indexOf(network);
    providers = directory;
    records = rows.filter(([,mask])=>mask & bit).sort((a,b)=>a[3]-b[3]);
    if (!records.length) throw Error("Missing rates");
    flagUnusual();
    const places = [...new Set(records.map(row=>row[2]))].sort();
    $("place").replaceChildren(option("All settings"),...places.map(p=>option(labels[p],p)));
    $("filter").value = "";
    $("refine").hidden = false;
    limit = 30;
    render();
  } catch {
    if (version===token) status("Couldn’t load the selected rates. Please try again.");
  }
};
$("more").onclick = () => { limit+=30; render(); };
$("unusual").onchange = $("filter").oninput = $("place").onchange = () => { limit=30; render(); };
$("code").onchange = reset;
async function start() {
  catalog = await data("index");
  for (const name of catalog.networks) $("network").add(option(name.replaceAll("-"," "),name));
  for (const state of Object.keys(catalog.states).sort()) $("state").add(option(state,state));
  try {
    const saved = savingAllowed() && JSON.parse(localStorage.getItem(key));
    if (saved) for (const name of fields) $(name).value = saved[name] ?? "";
  } catch { /* Remain usable without storage. */ }
  for (const name of fields) $(name).oninput = () => {
    save();
    if (["network","state"].includes(name)) codes();
    else render();
  };
  codes();
  share();
  $("submit").disabled = false;
}
start().catch(()=>status("Network availability couldn’t load. Check the local preview server."));
