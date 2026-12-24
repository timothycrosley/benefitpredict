import { networkArea, rankNetworks } from "./locality.js?v=bbd481adbf";
import { insurers, workplace } from "./data.js?v=ad0e3d7c73";

// County calculators estimate one ordinary office benefit. Keep all other
// billing settings, including per diem and modified rates, in the provider view.
export function officeSummary(result, code, payer) {
  const empty = {ok:true,rate:null,error:""};
  if (!result) return empty;
  const terms = result.terms.filter(([,basis,cls,setting,mods,pos]) =>
    cls==="professional" && !mods && setting!=="inpatient" && pos.split(",").includes("11") &&
    ["negotiated","fee schedule"].includes(basis));
  const basis = terms.some(t=>t[1]==="negotiated") ? "negotiated" : "fee schedule";
  const formats = new Set(terms.filter(t=>t[1]===basis).map(t=>t[0]));
  const offices = new Map();
  for (const [pid,,fmt,cents] of result.records) {
    if (!formats.has(fmt)) continue;
    if (!offices.has(pid)) offices.set(pid,[]);
    const amounts = offices.get(pid);
    if (amounts.at(-1)!==cents) amounts.push(cents);
  }
  if (!offices.size) return empty;
  const midpoint = a => Math.round((a[Math.floor((a.length-1)/2)]+a[Math.floor(a.length/2)])/2);
  const amounts = Array.from(offices.values(),midpoint).sort((a,b)=>a-b);
  const quantile = p => amounts[Math.round((amounts.length-1)*p)]/100;
  return {ok:true,error:"",rate:{code,payer,basis,median:midpoint(amounts)/100,
    p25:quantile(.25),p75:quantile(.75),min:quantile(0),max:quantile(1),
    providerGroups:amounts.length, fallback:false}};
}

export async function officeRate(code, {state,payer,network}) {
  try {
    return officeSummary(await workplace.prices(payer,state,network,code),code,payer);
  } catch {
    return {ok:false,rate:null,error:"Couldn’t load office rates. Check the selected network and connection."};
  }
}

let sequence = 0;
const words = text => text.toLowerCase().replace(/[^a-z0-9]+/g," ").trim();

// Only an explicit choice commits the exact catalog key. Typed fragments
// stay local to this field, including when the household form is saved.
export async function networkSearch(host, commit, {pilot,includeAnthem=false,state,county}={}) {
  const initialArea = networkArea(state,county);
  const standalone = !!pilot;
  const id = "network-list-"+(++sequence);
  host.classList.add("network-search");
  const label = document.createElement("label");
  const input = document.createElement("input");
  input.type = "search";
  input.autocomplete = "off";
  input.spellcheck = false;
  input.required = standalone;
  input.disabled = true;
  input.placeholder = "Loading networks…";
  input.setAttribute("role","combobox");
  input.setAttribute("aria-autocomplete","list");
  input.setAttribute("aria-controls",id);
  label.append("Workplace network",input);
  const panel = document.createElement("div");
  panel.className = "network-matches";
  const status = document.createElement("small");
  status.setAttribute("role","status");
  const list = document.createElement("div");
  list.id = id;
  list.setAttribute("role","listbox");
  list.setAttribute("aria-label","Matching networks");
  const filters = document.createElement("div");
  filters.className = "network-filters";
  filters.setAttribute("role","group");
  filters.setAttribute("aria-label","Filter by insurer");
  const enabled = new Set();
  const unavailable = [];
  panel.append(status,list,filters);
  host.append(label,panel);
  let locality, revision=0;
  let items=[], matches=[], active=-1, selected="";
  function close() {
    panel.hidden = true;
    input.setAttribute("aria-expanded","false");
    input.removeAttribute("aria-activedescendant");
    active = -1;
  }
  function choose(index) {
    const item = matches[index];
    if (!item) return;
    input.value = selected = item.caption;
    input.setCustomValidity("");
    close();
    commit(item.payer,item.name);
  }
  function more() {
    const start = list.childElementCount;
    matches.slice(start,start+30).forEach(({label,carrier,area},offset)=>{
      const i = start+offset;
      const option = document.createElement("div");
      option.id = id+"-"+i;
      option.setAttribute("role","option");
      option.setAttribute("aria-posinset",i+1);
      option.setAttribute("aria-setsize",matches.length);
      const insurer = document.createElement("span");
      insurer.textContent = area ? carrier+" · "+area.label : carrier;
      option.append(document.createTextNode(label),insurer);
      option.onclick = () => choose(i);
      list.append(option);
    });
  }
  function show() {
    const query = input.value===selected ? "" : words(input.value);
    const parts = query.split(" ");
    matches = items.filter(item=>(!enabled.size || enabled.has(item.filter)) &&
      parts.every(part=>item.key.includes(part)));
    if (locality) {
      for (const item of matches) item.exact = item.title===query || item.filter+" "+item.title===query;
      matches.sort(rankNetworks);
    } else if (query) {
      const rank = item => item.title===query ? 0 : item.title.startsWith(query) ? 1 : 2;
      matches.sort((a,b)=>rank(a)-rank(b));
    }
    // Live Anthem queries are opt-in and never sent while typing.
    if (query && includeAnthem && /^anthem\b/i.test(input.value.trim()) && !enabled.size) {
      const name = input.value.trim().replace(/^anthem\b/i,"").trim().slice(0,100);
      matches.push({payer:"anthem",name,label:name || "Anthem",carrier:"Anthem · live RateCommons lookup",
        caption:name ? "Anthem · "+name : "Anthem"});
    }
    status.textContent = matches.length ? matches.length.toLocaleString("en-US")+
      (matches.length===1 ? " network" : " networks") : "No matching networks. Try a shorter name.";
    if (locality && matches.length) status.textContent += " · Local negotiated rates first, across all services";
    if (unavailable.length) status.textContent += " · Unavailable: "+unavailable.join(", ");
    active = -1;
    input.removeAttribute("aria-activedescendant");
    list.replaceChildren();
    more();
    list.scrollTop = 0;
    panel.hidden = false;
    input.setAttribute("aria-expanded","true");
  }
  list.onscroll = () => {
    if (list.scrollTop+list.clientHeight >= list.scrollHeight-64) more();
  };
  panel.onmousedown = event => event.preventDefault();
  input.onfocus = () => { if (selected && selected===input.value) input.select(); show(); };
  input.onclick = () => { if (panel.hidden) show(); };
  host.addEventListener("focusout",event=>{
    if (host.contains(event.relatedTarget)) return;
    close();
    if (!standalone) input.value = selected;
  });
  input.onchange = event => event.stopPropagation();
  input.oninput = event => {
    event.stopPropagation();
    if (standalone) {
      input.setCustomValidity(input.value ? "Choose a network from the results." : "");
      if (selected) {
        selected = "";
        commit("","");
      }
    }
    show();
  };
  input.onkeydown = event => {
    if (event.isComposing) return;
    const key = event.key;
    if (key==="Escape" && !panel.hidden) {
      event.preventDefault();
      event.stopPropagation();
      input.value = selected;
      input.setCustomValidity("");
      close();
    } else if (key==="Enter" && !panel.hidden) {
      event.preventDefault();
      if (active>=0 || (input.value!==selected && words(input.value))) choose(Math.max(0,active));
      else close();
    } else if (key==="ArrowDown" || key==="ArrowUp") {
      event.preventDefault();
      if (panel.hidden) show();
      if (!matches.length) return;
      list.children[active]?.removeAttribute("aria-selected");
      active = Math.max(0,Math.min(matches.length-1,active+(key==="ArrowDown" ? 1 : -1)));
      if (active>=list.childElementCount) more();
      const option = list.children[active];
      option.setAttribute("aria-selected","true");
      input.setAttribute("aria-activedescendant",option.id);
      option.scrollIntoView({block:"nearest"});
    }
  };
  const carriers = Object.keys(insurers);
  const catalogs = await Promise.allSettled(carriers.map(key=>workplace.catalog(key)));
  function add(payer,names) {
    const filter = payer==="pilot" ? "uhc" : payer;
    const carrier = insurers[filter]+(standalone ? payer==="pilot" ? " · Dec · 61 codes" : " · Oct" : "");
    for (const [position,name] of names.entries()) {
      const label = payer==="pilot" ? name.replaceAll("-"," ") : name;
      const title = words(label);
      items.push({payer,name,filter,label,title,carrier,position,caption:label+" · "+carrier,
        key:words([label,filter,carrier,filter==="uhc" ? "united health care" : ""].join(" "))});
    }
  }
  if (pilot) add("pilot",pilot);
  carriers.forEach((key,i)=>{
    const result = catalogs[i];
    if (result.status==="fulfilled") add(key,result.value[1]);
    else unavailable.push(insurers[key]);
    const chip = document.createElement("button");
    chip.type = "button";
    chip.textContent = ({bcbs:"BCBS",uhc:"UHC"})[key] || insurers[key];
    chip.title = insurers[key];
    chip.disabled = !items.some(item=>item.filter===key);
    chip.setAttribute("aria-pressed","false");
    chip.onclick = () => {
      if (enabled.has(key)) enabled.delete(key);
      else enabled.add(key);
      chip.setAttribute("aria-pressed",String(enabled.has(key)));
      show();
    };
    filters.append(chip);
  });
  // Interleave carriers so the largest directory never fills the initial list.
  items.sort((a,b)=>a.position-b.position);
  async function locate(pending) {
    const current = ++revision;
    const lookup = await pending;
    if (current!==revision) return;
    locality = lookup;
    for (const item of items) item.area = lookup?.(item.payer,item.position);
    if (!panel.hidden) show();
  }
  await locate(initialArea);
  input.disabled = !items.length && !includeAnthem;
  input.placeholder = input.disabled ? "Networks unavailable. Reconnect and retry." : "Search network or insurer";
  function select(payer,name) {
    const item = items.find(item=>item.payer===payer && item.name===name);
    close();
    input.value = selected = includeAnthem && payer==="anthem" ?
      ["Anthem",name].filter(Boolean).join(" · ") : item?.caption || "";
    input.setCustomValidity("");
    return !!item;
  }
  return {select, setArea:(state,county)=>locate(networkArea(state,county))};
}

export function picker(payer,network,commit,options) {
  const host = document.createElement("div");
  networkSearch(host,commit,options).then(({select})=>select(payer,network));
  return host;
}
