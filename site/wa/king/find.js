import { baseMap } from "./map/base.js?v=9445c81bc2";

const $ = id => document.getElementById(id);
const mobile = matchMedia("(max-width: 760px)");
const categories = {clinics:"Clinic prices", hospitals:"Hospitals", centers:"Community clinics", pharmacies:"Pharmacies"};

export function createFinder({load,esc,usd,usd0,zips,miles,community,pharmacies,storeKey,storeStatus,listed,finderMatch,clinicEvidence,offerSave,estimate}) {
  let map, context, kind, version = 0, all = [], results = [], groups = [], area = null, selected = null;
  const list = $("map-list"), pins = $("map-pins"), root = $("find");
  const locations = Promise.all([load("locations").catch(()=>null),load("clinic-locations").catch(()=>({}))]);
  const network = $("map-matches");
  const query = $("map-query"), zip = $("map-zip"), radius = $("map-radius");
  const phone = n => n ? `<a href="tel:${String(n).replace(/\D/g,"")}">${esc(n)}</a>` : "";
  const link = (url,text) => `<a target="_blank" rel="noreferrer" href="${esc(url)}">${text} ↗</a>`;

  function rowsFor(data, overrides, prices) {
    const {plan,year} = context;
    const approximate = code => (overrides[code] ?? zips[code])?.slice().reverse();
    const providerOne = key => {
      if (!context.providerOne) return {};
      const matched = context.providerOne[kind].has(key);
      return {priority:matched ? 0 : 1, summary:matched ? "Apple Health · ProviderOne match" : "ProviderOne match unconfirmed"};
    };
    if (kind === "clinics" && context.directoryOnly) {
      return context.clinics.flatMap(c => Object.entries(c.z || {}).map(([code,city]) => ({
        name:c.n, address:city + " · ZIP area " + code, point:approximate(code),
        details:phone(c.p) + clinicEvidence(community,c), ...providerOne(c.n)
      })));
    }
    if (kind === "clinics") return prices.flatMap(({clinic:c,owe,fee,rate,referral,watch}) =>
      Object.entries(c.z || {}).map(([code,city]) => ({
        name:c.n, address:`${city} · ${overrides[code] ? "City" : "ZIP"} area ${code}`, point:approximate(code), owe, price:rate.price, watch,
        summary:[c.h && "Hospital system",fee && "Includes estimated facility fee",rate.est && "Limited pricing data",referral && "Check referral"].filter(Boolean).join(" · "),
        details:`<p>Estimated share <b>${usd(owe)}</b> · Base price ${usd(rate.price)}${fee ? " + estimated fee " + usd(fee) : ""}</p>
          ${phone(c.p)} ${clinicEvidence(community,c)}
          <button class="link" data-estimate>See cost breakdown →</button>`
      })));
    const records = kind === "pharmacies" ? pharmacies?.rows.map(s=>[storeKey(s),s])
      : kind === "centers" ? community?.centers.map(c=>[[c.name,c.address,c.zip].join("|"),c])
      : Object.entries(community?.hospitals || {});
    return (records || []).map(([id,s]) => {
      const address = [s.street || s.address,s.city,"WA " + s.zip].join(", ");
      const location = data?.[kind]?.[id] || s.point;
      let summary, action, priority = 0;
      if (kind === "pharmacies" && context.directoryOnly) {
        summary = "Confirm coverage with the pharmacy";
        if (context.providerOne) ({summary,priority} = providerOne(String(s.npi)));
        action = "";
      } else if (kind === "pharmacies") {
        priority = listed(pharmacies,s,plan,year) ? 0 : finderMatch(s,plan.carrier) ? 1 : 2;
        summary = ["Listed for plan","Finder match · verify plan","Network data not available for this state at this pharmacy"][priority];
        action = storeStatus(s,plan,year);
      } else if (kind === "hospitals") {
        summary = s.stars ? `${s.stars}/5 CMS stars` : "No CMS rating";
        action = `<button class="link" data-community="${esc(id)}">Quality, fees and financial aid</button>`;
      } else {
        summary = s.type;
        action = `<button class="link" data-community="centers">Community clinic guide</button>`;
      }
      return {name:s.name,address,point:location || approximate(s.zip),priority,
        summary:summary + (location ? "" : " · Area only"),
        details:`${action} ${phone(s.phone)} ${link("https://www.google.com/maps/dir/?api=1&destination="+encodeURIComponent(address),"Directions")}`};
    });
  }

  function showList(on) {
    root.classList.toggle("list-only",on);
    $("map-toggle").textContent = on ? "Map view" : "List view";
    if (!on && map) { map.resize(); fit(); }
  }

  function fit() {
    if (!map || !groups.length || !pins.clientWidth) return;
    const bounds = new maplibregl.LngLatBounds();
    for (const g of groups) bounds.extend(g.point);
    map.fitBounds(bounds,{padding:{top:66,left:46,right:52,bottom:35},maxZoom:kind === "clinics" ? 12 : 14,duration:0});
    renderPins();
  }

  // A pin collects nearby results at this zoom. Preserve the price ordering and
  // keep all the underlying rows accessible even where labels would overlap.
  let clusters = [];
  function renderPins() {
    if (!map || !pins.clientWidth) return;
    clusters = [];
    const first = selected?.group ?? area?.anchor;
    const order = first ? [first,...groups.filter(g=>g!==first)] : groups;
    const width = pins.clientWidth, height = pins.clientHeight;
    const cost = kind === "clinics" && !context.directoryOnly;
    for (const g of order) {
      const {x,y} = map.project(g.point);
      const label = cost ? usd0(g.row.owe) : {clinics:"+",centers:"+",pharmacies:"Rx",hospitals:"H"}[kind];
      const w = cost ? label.length*8+24 : 42;
      if (x<w/2 || y<23 || x>width-w/2 || y>height-16 || (x>width-50 && y<95) || (x<120 && y<54)) continue;
      const nearby = clusters.find(p=>Math.abs(p.x-x)<(w+p.w)/2+6 && Math.abs(p.y-y)<40);
      if (nearby) nearby.rows.push(...g.rows);
      else clusters.push({x,y,w,label,anchor:g,rows:[...g.rows]});
    }
    pins.innerHTML = clusters.map(({x,y,label,anchor,rows},i) => {
      const count = rows.length;
      const row = rows.reduce((a,b)=>a.index<b.index ? a : b);
      const title = cost ? `${count} nearby matches from ${usd(row.owe)}, including ${row.address}`
        : count>1 ? `${count} nearby ${categories[kind].toLowerCase()}` : row.name+" "+row.address;
      const content = cost ? usd0(row.owe) : count>1 ? count : label;
      return `<button style="left:${Math.round(x)}px;top:${Math.round(y)}px" class="pin ${row.group.color}" data-point="${i}" aria-label="${esc(title)}" aria-pressed="${first===anchor}">${content}</button>`;
    }).join("");
  }

  let limit;
  function renderList() {
    const rows = area ? area.rows : results;
    const label = kind === "clinics" ? "clinic area matches" : categories[kind].toLowerCase();
    $("map-count").textContent = `${rows.length.toLocaleString()} ${label}${area ? " at this pin" : ""}`;
    $("map-reset").textContent = area || selected ? "All results" : "Clear filters";
    $("map-reset").hidden = !(area || selected || query.value || radius.value || (kind==="pharmacies" && network.checked));
    list.innerHTML = rows.slice(0,limit).map(r => `<div class="map-row">
      <button data-row="${r.index}" aria-expanded="${selected===r}">
        ${r.owe!=null ? `<b>${usd(r.owe)}</b>` : ""}<strong>${esc(r.name)}</strong>
        <span>${esc(r.address)}${r.distance!=null ? " · "+r.distance.toFixed(1)+" mi" : ""}</span>
        ${r.summary ? `<span>${esc(r.summary)}</span>` : ""}
      </button>${selected===r ? `<div class="place-detail">${r.details}
          ${context.estimatePlace ? '<button type="button" class="link" data-estimate-place>Estimate costs →</button>' : ""}</div>` : ""}
    </div>`).join("") + (rows.length>limit ? '<button class="link" data-more>Show more places</button>' : "");
    if (selected?.owe!=null) offerSave(list.querySelector(".place-detail"),selected.watch);
    if (!rows.length) list.textContent = !context.directoryOnly && ["pharmacies","clinics"].includes(kind) ? "Network data not available for this state with these filters. Participation is unknown." : !all.length ? "No local listings available here. Check the insurer’s directory." :
      radius.value && !zips[zip.value] ? "Enter a local ZIP or choose Any distance." : "No matches. Try another name or a wider distance.";
  }

  function filter() {
    area = selected = null;
    limit = 40;
    const from = zips[zip.value];
    const words = query.value.trim().toLowerCase().split(/\s+/);
    results = all.filter(r => {
      r.distance = from && r.point ? miles(from,[r.point[1],r.point[0]]) : null;
      return !(kind==="pharmacies" && network.checked && r.priority===2) && (!radius.value || (r.distance!=null && r.distance<=Number(radius.value))) &&
        words.every(word => (r.name+" "+r.address+" "+(r.search || "")).toLowerCase().includes(word));
    }).sort((a,b) => (kind==="clinics" && !context.directoryOnly ? a.owe-b.owe || a.price-b.price : (a.priority??0)-(b.priority??0)) ||
        (a.distance??Infinity)-(b.distance??Infinity) || a.name.localeCompare(b.name));
    const grouped = new Map();
    results.forEach((row,index) => {
      row.index = index;
      if (!row.point) return;
      const key = row.point.join(",");
      if (!grouped.has(key)) grouped.set(key,{point:row.point,row,id:grouped.size,rows:[]});
      row.group = grouped.get(key);
      row.group.rows.push(row);
    });
    groups = [...grouped.values()];
    const min = results[0]?.owe ?? 0, range = (results.at(-1)?.owe ?? 0)-min;
    for (const g of groups) g.color = g.row.owe>min+range*2/3 ? "high" : g.row.owe>min+range/3 ? "mid" : "";
    $("map-key").innerHTML = !results.length ? "" : (kind==="clinics" && !context.directoryOnly ?
      `Lowest estimated share per pin · <b>${usd0(min)}</b>${range ? ` to <b>${usd0(min+range)}</b>` : ""}. ` : "Numbers group nearby places. ") + "Select a pin to see matches.";
    renderList();
    list.scrollTop = 0;
    renderPins();
    fit();
  }

  async function update() {
    const request = ++version;
    const {directory,yearNote,prices} = context;
    const clinics = kind==="clinics" && !context.directoryOnly;
    const usesPlan = clinics || (kind==="pharmacies" && !context.directoryOnly);
    $("place-types").querySelector('[data-kind="clinics"]').textContent = context.directoryOnly ? "Clinics" : "Clinic prices";
    query.placeholder = "Name, city or ZIP";
    for (const button of $("place-types").children) button.setAttribute("aria-pressed",String(button.dataset.kind===kind));
    for (const id of ["map-year","map-plan"]) $(id).parentElement.hidden = context.locked || !usesPlan;
    network.parentElement.hidden = context.directoryOnly || kind!=="pharmacies";
    if (context.directoryOnly) network.checked = false;
    $("map-care").parentElement.hidden = !clinics;
    if ($("map-code")) $("map-code").parentElement.hidden = !clinics;
    const notes = {
      clinics:"Estimates use your spending from Estimate care costs. Pins show billing groups by area. Confirm the office, service and network before booking.",
      pharmacies:"Listed means a plan directory match. Confirm other stores with the insurer. Drug estimates don’t vary by store.",
      hospitals:"All local hospitals in our quality data. Select one to check ratings, fees and financial assistance.",
      centers:"Community clinics may offer lower fees based on income. Call to confirm services and eligibility."
    };
    if (context.directoryOnly) {
      notes.clinics = "Pins show billing groups by area. Confirm the location before visiting.";
      notes.pharmacies = "Confirm services directly with the pharmacy.";
    }
    $("map-note").innerHTML = (usesPlan && yearNote ? esc(yearNote)+" " : "") + notes[kind] + (clinics && context.service.id==="combined_scopes" ? " "+esc(context.service.note) : "") +
      (usesPlan ? (context.locked ? "" : " Plan changes also update Estimate care costs. "+link(directory,"Provider directory")) : " These locations aren’t filtered by insurance.");
    if (context.providerOne && ["clinics","pharmacies"].includes(kind))
      $("map-note").textContent += " HCA ProviderOne matches appear first ("+context.providerOne.checked+"). Verify your managed care network separately.";
    $("map-count").textContent = "Finding places…";
    all = results = groups = [];
    area = selected = null;
    $("map-key").textContent = list.textContent = pins.textContent = "";
    try {
      const [[data,overrides],rates] = await Promise.all([locations,clinics ? prices() : []]);
      if (request !== version) return;
      all = rowsFor(data,overrides,rates);
      $("map-source").innerHTML = "Approximate locations and straight-line distances from ZIP centers. " +
        (data ? "Addresses checked "+esc(data.checked)+". " : "Address pins unavailable. Showing areas only. ") +
        link("https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html","U.S. Census Bureau · TIGER/Line 2025");
      filter();
    } catch (e) {
      if (request===version) $("map-count").textContent = e.message.startsWith("Check your spending") ? e.message : "Locations couldn’t load. Refresh to try again.";
    }
  }

  $("place-types").onclick = e => {
    if (!e.target.dataset.kind) return;
    kind = e.target.dataset.kind;
    query.value = "";
    update();
  };
  network.onchange = query.oninput = radius.onchange = filter;
  zip.addEventListener("input",filter);
  $("map-toggle").onclick = () => showList(!root.classList.contains("list-only"));
  $("map-fit").onclick = fit;
  $("map-reset").onclick = () => {
    if (!area && !selected) { radius.value = query.value = ""; network.checked=false; }
    filter();
  };
  pins.onclick = e => {
    const g = clusters[e.target.dataset.point];
    if (!g) return;
    area = g;
    area.rows.sort((a,b)=>a.index-b.index);
    selected = g.rows.length===1 ? g.rows[0] : null;
    limit = 40;
    renderList();
    renderPins();
    list.scrollTop = 0;
    list.focus({preventScroll:true});
    if (mobile.matches) list.scrollIntoView({block:"nearest"});
  };
  list.onclick = e => {
    const button = e.target.closest("button");
    if (!button) return;
    if (button.hasAttribute("data-estimate-place") && selected) return context.estimatePlace?.(selected.name, kind);
    if (button.hasAttribute("data-estimate")) return estimate(context.service.id,selected.name,selected.watch);
    if (button.hasAttribute("data-more")) {
      limit += 40;
      renderList();
      list.children[limit-40]?.querySelector("button")?.focus();
      return;
    }
    const row = results[button.dataset.row];
    if (!row) return;
    selected = selected===row ? null : row;
    renderList();
    if (selected?.point && map) map.jumpTo({center:row.point,zoom:Math.max(map.getZoom(),kind==="clinics"?11:14)});
    renderPins();
    const active = list.querySelector(`[data-row="${row.index}"]`);
    active.focus({preventScroll:true});
    active.parentElement.scrollIntoView({block:"nearest"});
  };

  baseMap($("map-base"),renderPins).then(view => {
    map = view;
    fit();
  }).catch(() => {
    root.classList.add("no-map");
    $("map-toggle").hidden = true;
    $("map-frame").textContent = "Map unavailable. Use the list to compare locations.";
    showList(false);
  });
  return next => {
    if (!context || context.current!==next.current || context.coverage!==next.coverage || context.label!==next.label || next.openClinics) {
      kind = next.current.group==="rx" && !next.openClinics ? "pharmacies" : "clinics";
      showList(false);
      query.value = "";
    }
    context = next;
    update();
  };
}
