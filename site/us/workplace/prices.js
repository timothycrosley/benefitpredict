import { networkSearch } from "./network.js?v=1e0bf21ab0";
import { appendNames, providerLabel } from "./providers.js?v=9ac71c2867";
import { workplace } from "./data.js?v=ad0e3d7c73";
import { careVocabulary } from "../../care-vocabulary.js?v=d97bec81f4";
const { data } = workplace;
import { savingAllowed, setRemember, writeHousehold, removeHouseholds } from "../../app/privacy.js?v=3e4201b58d";

const $ = id => document.getElementById(id);
const money = new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"});
const usd = cents => money.format(cents/100);
const key = "benefitpredict.workplace.v1";
const fields = ["payer","network","state","rule","percent","deductible","cap","copay"];
const labels = {"11":"Office","19":"Off-campus outpatient","21":"Inpatient","22":"Outpatient hospital",
  "23":"Emergency department","24":"Surgery center","81":"Independent lab","CSTM-00":"Custom setting (CSTM-00)"};
const option = (title,value="") => new Option(title,value);
const text = (type,content) => {
  const item = document.createElement(type);
  item.textContent = content;
  return item;
};
let catalog, version = 0, records = [], providers = [], limit = 30;
const expanded = () => $("payer").value!=="pilot";
const billing = () => expanded() ? $("billing").value.trim().toUpperCase() : $("code").value;
let vocabulary;
let codeList = [], formats = new Map(), files = new Map(), linked = {};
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
  const source = Number($("source").value);
  const bit = source ? 1n << BigInt(source-1) : 0n;
  const matches = records.filter(([id,sets,pos,,flag])=>
    (!source || sets.some(n=>linked[n]&bit)) &&
    (!flag || $("unusual").checked) &&
    (!place || pos===place) && (!term || providers[id].slice(0,3).join(" ").toLowerCase().includes(term)));
  const fragment = document.createDocumentFragment();
  for (const [id,sets,pos,cents,median] of matches.slice(0,limit)) {
    const [provider,city,zip] = providers[id];
    const card = document.createElement("article");
    const info = document.createElement("div");
    const format = formats.get(pos);
    const display = providerLabel(provider,term);
    info.append(text("h3",display.title),text("p",city+" · "+zip+" · "+(format?.title || labels[pos])));
    if (format) {
      const details = document.createElement("details");
      details.append(text("summary","Check source and place of service"));
      details.ontoggle = () => {
        if (!details.open || details.childElementCount>1) return;
        details.append(text("p","Place codes · "+(format.places || "Unspecified")));
        const mask = sets.reduce((m,n)=>m|linked[n],0n);
        const ids = [...files.keys()].filter(id=>mask & (1n<<BigInt(id-1)));
        details.append(text("p",ids.length+" linked file(s). Use the disclosure filter to narrow the results."));
        for (const id of (source ? [source] : ids.slice(0,10))) {
          const [,name,hash,date,issuer] = files.get(id);
          details.append(text("p",[issuer,date,name,hash.slice(0,8)].filter(Boolean).join(" · ")));
        }
        if (!source && ids.length>10) details.append(text("p","Showing the first 10 files."));
      };
      info.append(details);
    }
    const price = document.createElement("div");
    price.append(text("small",format?.basis || "Negotiated rate"),text("strong",usd(cents)));
    if (median) {
      const warning = text("p","Unusual rate · median "+usd(median)+". Confirm this amount before relying on it.");
      warning.className = "warning";
      info.append(warning);
    }
    if (estimate && !median && format?.basis!=="per diem") price.append(text("p","Est. you pay "+usd(estimate(cents))));
    appendNames(info,display);
    card.append(info,price);
    fragment.append(card);
  }
  $("prices").replaceChildren(fragment);
  $("more").hidden = matches.length <= limit;
  status(matches.length ? matches.length.toLocaleString("en-US")+" rates · "+(expanded() ? $("network").value : $("network").value.replaceAll("-"," "))+
    " · "+$("state").value+" · "+billing()+" · Lowest rate first" : "No matching rates. Try a different city or setting.");
}

function reset() {
  version++;
  records = [];
  formats.clear();
  linked = {};
  files.clear();
  $("notice").textContent = "";
  $("source").replaceChildren();
  $("source").parentElement.hidden = true;
  $("review").hidden = $("refine").hidden = $("more").hidden = true;
  $("prices").replaceChildren();
  status("Select a network, state and billing code.");
}

function codes() {
  reset();
  if (!$("network").value) return;
  if (expanded()) {
    status(codeList.length.toLocaleString("en-US")+" codes across this insurer’s files. Availability varies by state and network.");
    return;
  }
  const valid = catalog.states[$("state").value]?.[$("network").value] || [];
  const selected = $("code").value;
  $("code").replaceChildren(option("Choose a code"),...valid.map(c=>option(c,c)));
  if (valid.includes(selected)) $("code").value = selected;
  if ($("network").value && $("state").value && !valid.length) status("No qualifying rates for that network in this state.");
}

$("lookup").onsubmit = async event => {
  event.preventDefault();
  reset();
  const token = version;
  const state = $("state").value;
  const code = billing();
  const network = $("network").value;
  if (expanded()) {
    if (!codeList.includes(code)) {
      if (vocabulary?.search(code).length) return status("Choose a matching billing code from the service suggestions.");
      return status("No qualifying prices for this code in this release.");
    }
  } else if (!catalog.states[state]?.[network]?.includes(code)) return;
  status("Loading rates…");
  try {
    if (expanded()) {
      const result = await workplace.prices($("payer").value,state,network,code);
      if (version!==token) return;
      if (!result) return status("No qualifying price for this network, state and code.");
      const {sources, terms} = result;
      providers = result.providers;
      records = result.records;
      linked = result.links;
      files = new Map(sources.map(s=>[s[0],s]));
      for (const [id,basis,cls,setting,mods,places] of terms) {
        if (!result.formats.has(id)) continue;
        const place = places.split(",").length>3 ? "Multiple places" : labels[places] || places;
        formats.set(id,{basis,places,title:[cls,setting,place,mods && "Modifier "+mods].filter(Boolean).join(" · ")});
      }
      $("source").replaceChildren(option("All "+sources.length+" files"),...sources.map(([id,name,hash])=>option(hash.slice(0,8)+" · "+name,id)));
      $("source").parentElement.hidden = sources.length<2;
      $("notice").textContent = sources.length>1
        ? "Comparing "+sources.length+" disclosure files under this network label. Contracts can differ. Check the source before using a rate."
        : "One matching disclosure. Expand a provider to check the source.";
    } else {
      const [directory,rows] = await Promise.all([data(state+"/providers"),data(state+"/"+code)]);
      if (version!==token) return;
      const bit = 1 << catalog.networks.indexOf(network);
      providers = directory;
      records = rows.filter(([,mask])=>mask & bit).sort((a,b)=>a[3]-b[3]);
      if (!records.length) throw Error("Missing rates");
    }
    flagUnusual();
    const places = [...new Set(records.map(row=>row[2]))].sort();
    $("place").replaceChildren(option("All settings"),...places.map(p=>option(formats.has(p) ? formats.get(p).basis+" · "+formats.get(p).title+" · "+p : labels[p],p)));
    $("filter").value = "";
    $("refine").hidden = false;
    limit = 30;
    render();
  } catch {
    if (version===token) status("Couldn’t load the selected rates. Please try again.");
  }
};
$("more").onclick = () => { limit+=30; render(); };
$("source").onchange = $("unusual").onchange = $("filter").oninput = $("place").onchange = () => { limit=30; render(); };
$("code").onchange = reset;
function suggest() {
  const term = billing();
  const choices = codeList.filter(c=>c.startsWith(term)).slice(0,35);
  const results = term && vocabulary ? vocabulary.search(term) : [];
  const labels = new Map(results.map(({code,title})=>[code,title]));
  $("suggest").replaceChildren(...[...new Set([...choices,...labels.keys()])].map(c=>option(labels.get(c)||c,c)));
}
$("billing").oninput = () => { reset(); suggest(); };
let loadId = 0;
async function reload(payer,network) {
  const request = ++loadId;
  $("payer").value = payer;
  $("network").value = network;
  reset();
  $("submit").disabled = !network;
  if (!network) {
    $("code").parentElement.hidden = $("code").disabled = true;
    $("billing").parentElement.hidden = false;
    $("billing").disabled = true;
    return;
  }
  $("billing").parentElement.hidden = $("billing").disabled = !expanded();
  $("code").parentElement.hidden = $("code").disabled = expanded();
  codeList = [];
  if (expanded()) {
    const [codes] = await workplace.catalog(payer);
    if (request!==loadId) return;
    codeList = codes;
    vocabulary = careVocabulary(Object.fromEntries(codeList.map(c=>[c,[]])));
    suggest();
  }
  codes();
}
async function start() {
  catalog = await data("index");
  for (const state of Object.keys(catalog.states).sort()) $("state").add(option(state,state));
  let saved;
  try {
    saved = savingAllowed() && JSON.parse(localStorage.getItem(key));
    if (saved) for (const name of fields) if (saved[name]!==undefined) $(name).value = saved[name];
  } catch { /* Remain usable without storage. */ }
  for (const name of fields) $(name).oninput = () => {
    if (name==="state") codes();
    else render();
    save();
  };
  share();
  const params = new URLSearchParams(location.search);
  const state = params.get("state");
  if (Object.hasOwn(catalog.states,state)) $("state").value = state;
  const {select,setArea} = await networkSearch($("network-field"),(payer,network)=>{
    reload(payer,network);
    save();
  },{pilot:catalog.networks,state:$("state").value});
  $("state").addEventListener("change",()=>setArea($("state").value));
  if (select(saved?.payer,saved?.network)) await reload(saved.payer,saved.network);
  else await reload("","");
  if (params.has("embed") && window.parent !== window) {
    document.body.classList.add("embedded");
    window.addEventListener("keydown", e => {
      if (e.key==="Escape") window.parent.postMessage({type:"workplace-close"},location.origin);
    });
    const apply = async ({state,county,code,payer,network}) => {
      if (select(payer,network)) await reload(payer,network);
      else await reload("","");
      if (Object.hasOwn(catalog.states,state)) $("state").value = state;
      await setArea($("state").value,county);
      if (network) codes();
      if (code) $(expanded() ? "billing" : "code").value = code;
      if (code && $("state").value && $("network").value) $("lookup").requestSubmit();
    };
    window.addEventListener("message", event => {
      if (event.origin===location.origin && event.source===window.parent && event.data?.type==="workplace-select") apply(event.data);
    });
    window.parent.postMessage({type:"workplace-ready"},location.origin);
  }
}
start().catch(()=>status("Network availability couldn’t load. Please try again."));
