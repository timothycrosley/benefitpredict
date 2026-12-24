// Workplace and Marketplace share one explorer. Network files keep their own
// identifiers, rate bases and source dates. Only comparable kinds are pooled.
import { base, insurers, workplace } from './us/workplace/data.js?v=ad0e3d7c73';
import { networkArea, rankNetworks } from './us/workplace/locality.js?v=bbd481adbf';
import { decode } from './us/workplace/blocks.js?v=a907ded136';
import { priceTypes } from './care-groups.js?v=ea0366f311';
import { summary } from './care-rates.js?v=8ef8ac8c50';

const root = '/releases/workplace-home-3d254f4c4e30e3ee6c25cbeaa351b0e7fa391e2525798ddd9b853f68f444fecb/US/';
const cache = new Map();
export function supplement(key) {
  if (!cache.has(key)) {
    if (cache.size > 32) cache.delete(cache.keys().next().value);
    const host = ['127.0.0.1','localhost'].includes(location.hostname) ? '' : new URL(base).origin;
    cache.set(key, fetch(host + root + key + '.json.gz', {credentials:'omit', redirect:'error',referrerPolicy:'no-referrer'})
      .then(r => { if (!r.ok) throw Error('Prices unavailable'); return r.json(); })
      .catch(error => { cache.delete(key); throw error; }));
  }
  return cache.get(key);
}

export async function directory() {
  const index = await supplement('index');
  if (index.market !== document.documentElement.dataset.careRelease || !base.endsWith(index.workplace))
    throw Error('Incompatible pricing releases');
  return index;
}
export function combinedTables(market, supplement, scope) {
  if (scope==='market') return market;
  const result = {};
  for (const kind of Object.keys(priceTypes)) {
    const entries = scope==='work' ? {} : {...market?.[kind]};
    for (const [area,[count,mid,marketCount,combined,hist,examples]] of Object.entries(supplement?.[kind] || {})) {
      const other = entries[area];
      if (scope!=='work' && (other?.count||0)!==marketCount) throw Error('Different pricing releases');
      const bins = {...hist};
      const rows = examples.map(([price,state,payer,label,fmt,county,code,name,city,postal])=>({
        price,state,payer,county,code,name,city,postal,kind,fmt,
        network:(insurers[payer]||insurers.uhc)+' · '+label,
        detail:'Workplace · '+(payer==='pilot'?'Dec':'Oct')+' 2026',
        schedule:kind==='fee'
      }));
      const low = rows[0].price, high = rows.at(-1).price;
      if (other) {
        for (const [key,n] of Object.entries(other.bins)) bins[key]=(bins[key]||0)+n;
        rows.push(...other.rows);
      }
      entries[area] = {count:count+(other?.count||0),mid:other?combined:mid,
        low:Math.min(low,other?.low??low),high:Math.max(high,other?.high??high),bins,rows};
    }
    if (Object.keys(entries).length) result[kind]=entries;
  }
  return result;
}

// Search the catalog on-device. A query never goes to a payer or a data host.
export function networkChoices(index, scope, book, selected, state, county) {
  const get = id => document.getElementById(id);
  const control = get('network-scope'), dialog = get('network-picker');
  const query = get('network-search'), results = get('network-results');
  const options = [];
  function add(value, name, type, aliases='') {
    options.push({value,name,type,text:[name,type,aliases].join(' ').toLowerCase()});
  }
  if (scope!=='work' && book) {
    const groups = new Map();
    for (const plan of book.plans) {
      if (!plan.rateNetwork) continue;
      if (!groups.has(plan.rateNetwork)) groups.set(plan.rateNetwork,[]);
      groups.get(plan.rateNetwork).push(plan);
    }
    for (const [key,plans] of groups) {
      const first = plans[0];
      add('market:'+key,first.issuer+' · '+(first.name || first.id),
        'Marketplace · '+plans.length+(plans.length===1?' plan':' plans sharing this network'),
        plans.map(p=>p.name+' '+p.id).join(' '));
    }
  }
  if (scope!=='market' && index) {
    for (const [payer,name] of Object.entries(insurers))
      add(payer,name+' · All networks','Workplace · October 2026',payer);
    for (const [payer,name] of Object.entries(insurers))
      index.networks[payer].forEach((label,i)=>add(payer+':'+i,name+' · '+label,'Workplace · October 2026',payer));
    index.pilot.forEach((label,i)=>add('pilot:'+i,'UnitedHealthcare · '+label,'Workplace · December 2026','uhc'));
  }
  const current = options.find(o=>o.value===selected);
  control.value = current?.value || '';
  control.textContent = (current?.name || 'All networks')+' ▾';
  if (current) control.title=current.name;
  else control.removeAttribute('title');
  control.hidden = !options.length;
  function choose(value) {
    dialog.close();
    control.value=value;
    control.dispatchEvent(new Event('change'));
  }
  let ranked = false;
  async function prioritize() {
    if (ranked || !state || scope==='market') return;
    const lookup = await networkArea(state,county);
    if (!lookup || control.onclick!==open || ranked) return;
    ranked = true;
    for (const row of options) {
      const [payer,i] = row.value.split(':');
      if (i && payer!=='market') row.area = lookup(payer,Number(i));
    }
    // Preserve the Marketplace groups and insurer-wide choices above individual networks.
    options.sort((a,b)=>Number(!!a.area)-Number(!!b.area) || rankNetworks(a,b));
    if (dialog.open) list();
  }
  function list() {
    const terms = query.value.trim().toLowerCase().split(/\s+/);
    const matches = options.filter(o=>terms.every(t=>o.text.includes(t)));
    results.replaceChildren();
    results.scrollTop=0;
    get('network-tip').textContent = (scope!=='work' && !book ? 'Choose a county for Marketplace networks. ' : '')+
      (matches.length>80 ? 'First 80 of '+matches.length+' matches. Keep typing to narrow the list.' :
        matches.length ? 'Choose a network to filter prices.' : 'No match. Try a shorter name.');
    if (ranked && matches.some(row=>row.area)) get('network-tip').textContent += ' Workplace networks use local negotiated rates across all services.';
    for (const row of matches.slice(0,80)) {
      const button = document.createElement('button'), group=document.createElement('small');
      button.textContent=row.name;
      group.textContent=row.type+(row.area ? ' · '+row.area.label : '');
      button.append(group);
      if (row===current) button.setAttribute('aria-current','true');
      button.onclick=()=>choose(row.value);
      results.append(button);
    }
  }
  function open() {
    query.value='';
    list();
    dialog.showModal();
    query.focus();
    prioritize();
  }
  control.onclick=open;
  get('network-reset').onclick=()=>choose('');
  get('network-close').onclick=()=>dialog.close();
  query.oninput=list;
  query.onkeydown=e=>{if (e.key==='ArrowDown') results.firstChild?.focus();};
  if (dialog.open) { list(); prioritize(); }
}

function rateKind([,basis,cls]) {
  if (basis==='per diem') return 'daily';
  if (basis==='fee schedule') return 'fee';
  return cls==='institutional' ? 'facility' : 'negotiated';
}

// Keep one set of directory and code shards for adjustments to local filters.
const shards = new Map();
function shard(path) {
  if (!shards.has(path)) {
    if (shards.size>=10) shards.delete(shards.keys().next().value);
    shards.set(path,workplace.data(path).catch(error=>{shards.delete(path);throw error;}));
  }
  return shards.get(path);
}

async function carrierRows(payer,index,state,county,code,choice,filter) {
  if (payer==='pilot') {
    const catalog = await workplace.data('index');
    if (!Object.values(catalog.states[state] || {}).some(c=>c.includes(code)) || filter && filter!=='negotiated') return [];
    const [dirs,rows] = await Promise.all([shard(state+'/providers'),shard(state+'/'+code)]);
    const prices=[];
    for (const [pid,mask,role,amount] of rows) {
      const [name,city,postal,fips] = dirs[pid];
      if ((county && county!==fips) || (choice!==undefined && !(mask & 1<<choice))) continue;
      const networks = index.pilot.filter((_,i)=>mask & 1<<i);
      prices.push({name,city,postal,state,county:fips,pid,payer,code,role,price:amount/100,kind:'negotiated',
        network:'UnitedHealthcare · '+(index.pilot[choice] || networks.join(', ')),detail:'Workplace · Dec 2026 · '+role});
    }
    return prices;
  }
  const folder='expanded/'+payer+'/'+state+'/';
  const parts=await workplace.data(folder+'index');
  if (!Object.hasOwn(parts,code)) return [];
  const [[,labels,files,terms],providers,block,locations]=await Promise.all([
    workplace.catalog(payer),shard(folder+'providers'),shard(folder+'part-'+parts[code]),supplement(state)]);
  const formats = new Map(terms.map(t=>[t[0],t]));
  const byFile = new Map();
  const sources = choice===undefined ? files.flat() : files[choice];
  const {records,links} = decode(block[code],sources);
  for (const [i,list] of files.entries()) for (const [id] of list) byFile.set(id,labels[i]);
  const names = new Map(), snapshots = new Map(), result = [];
  for (const [pid,[id],fmt,cents] of records) {
    const fips = locations[payer][pid];
    if (county && county!==fips) continue;
    const term = formats.get(fmt), kind=rateKind(term);
    if (filter && filter!==kind) continue;
    if (!names.has(id)) {
      const hex = links[id].toString(16);
      const net = (hex.length-1)*4 + Math.floor(Math.log2(parseInt(hex[0],16)))+1;
      snapshots.set(id,hex);
      names.set(id,insurers[payer]+' · '+byFile.get(net));
    }
    const [name,city,postal]=providers[pid];
    const [,,role,setting,modifier,pos] = term;
    result.push({name,city,postal,state,county:fips,pid,payer,code,role,modifier,kind,fmt,price:cents/100,
      network:names.get(id),schedule:kind==='fee',files:sources,fileMask:links[id],
      snapshot:snapshots.get(id)+':'+fmt,
      detail:['Workplace','Oct 2026',role,setting,modifier && 'Modifier '+modifier,
        pos && (pos.length>18?'Multiple places':'Place '+pos)].filter(Boolean).join(' · ')});
  }
  return result;
}

// County/code results include every applicable office, not a sample.
// Deduplicate within a network schedule before merging independent sources.
export async function officeRows(index,state,county,code,network,filter) {
  if (!index?.codes.includes(code)) return [];
  const [payer,choice]=network.split(':');
  const selected=payer ? [payer] : [...Object.keys(insurers),'pilot'];
  return (await Promise.all(selected.map(p=>carrierRows(p,index,state,county,code,choice,filter)))).flat();
}

export function localSummary(market,rows,filter) {
  for (const kind of filter?[filter]:Object.keys(priceTypes)) {
    const matches=rows.filter(row=>row.kind===kind);
    if (market?.kind===kind) return summary(matches.concat(market.rows));
    if (matches.length) return summary(matches);
  }
  return null;
}
