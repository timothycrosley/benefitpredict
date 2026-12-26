import assert from 'node:assert/strict';
import {readFileSync, readdirSync, realpathSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {gunzipSync} from 'node:zlib';
import {createHash} from 'node:crypto';
import {revision, indexHash, hashes} from '../site/guides/wa-pins.mjs';
import {countyData,marketInfo} from '../site/guides/market.mjs';
const sha=b=>createHash('sha256').update(b).digest('hex');
const read=p=>JSON.parse(readFileSync(p));
const site=realpathSync('build/wa-site-r2/WA');
const base='/mnt/benefitpredict/staging/wa-latest/wa-codes/website';
const ptr=read('site/wa/data-release.json');
const {entries,...info}=read(join(site,'manifest.json'));
assert.deepEqual(ptr,info);
const tree=createHash('sha256'),seen=new Set();
let bytes=0;
for(const entry of entries){
 assert(!seen.has(entry.path) && !entry.path.includes('..') && realpathSync(join(site,entry.path))===join(site,entry.path));
 seen.add(entry.path);
 const contents=readFileSync(join(site,entry.path));
 assert.equal(sha(contents),entry.sha256);assert.equal(contents.length,entry.bytes);
 tree.update(entry.path);tree.update(Buffer.from([0]));tree.update(Buffer.from(entry.sha256,'hex'));bytes+=contents.length;
}
assert.equal(tree.digest('hex'),ptr.sha256);assert.equal(bytes,ptr.bytes);assert.equal(seen.size,ptr.files);
const approved=read('scripts/care_release.json');
assert.equal(approved.wa,revision);assert.equal(approved.index,indexHash);
const fetched=new Map();let requests=0;
function pin(key,digest){
 const f=join(base,key+'.json.gz');
 assert.equal(realpathSync(f),f);
 const body=readFileSync(f);
 assert.equal(sha(body),digest);
 fetched.set(key+'.json.gz',body);
 return JSON.parse(gunzipSync(body));
}
const index=pin('index',indexHash);
const get=async(url,options)=>{
 assert.deepEqual(options,{credentials:'omit',redirect:'error',referrerPolicy:'no-referrer'});
 const prefix='https://data.benefitpredict.org/releases/'+revision+'/WA/';
 assert(url.startsWith(prefix));
 const body=fetched.get(url.slice(prefix.length));assert(body);
 ++requests; return new Response(body);
};
const meta=await marketInfo('WA',get);
assert.equal(meta.revision,revision);
const report={site:ptr,codeRevision:revision,indexHash,codes:meta.codes.length,counties:0,rows:0,amounts:0,shards:0,lookups:0,lookupPrices:0,countyYears:0,offerings:0,byCounty:{}};
for(const [fips,label] of Object.entries(meta.counties)){
 const slug=label.toLowerCase().replaceAll(' ','-');
 const book=pin(slug+'/plans',hashes[slug].plans);
 const r=report.byCounty[fips]={slug,providers:Object.keys(book.providers).length,offerings:0,rows:0,amounts:0,files:{}};
 assert(book.providers);
 for(const year of [2026,2027]){report.countyYears++;r.offerings+=book[year].plans.length;}
 report.offerings+=r.offerings;
 for(const [part,h] of Object.entries(hashes[slug])){
   if(part==='plans') continue;
   const data=pin(slug+'/'+part,h);
   report.shards++;
   const all=Object.entries(data);
   const code=all.find(([k,rows])=>rows.length&&k==='73721')?.[0]||all.find(([k,rows])=>rows.length)?.[0];
   for(const [k,rows] of all){
     assert.equal(index.groups[index.codes[k]].part,part);
     for(const row of rows){
       assert(book.providers[row[0]] && index.networks[row[1]]);
       assert(Array.isArray(row[5]));
       r.rows++;r.amounts+=row[5].length;
     }
   }
   r.files[part]={sha256:h,checkedCode:code||null};
   if(!code)continue;
   for(const year of [2026,2027]){
    const response=await countyData({state:'WA',county:fips,year,code},get);
    assert.equal(response.revision,revision);
    assert.equal(response.prices.length,data[code].length);
    assert.deepEqual(response.plans.map(p=>p.id),book[year].plans.map(p=>p.id));
    for(const [i,p] of response.prices.entries()){
      const [pid,net,basis,role,modifier,cents]=data[code][i];
      assert.deepEqual([p.provider_id,p.network,p.basis,p.role,p.modifier,p.cents],[pid,net,basis,role,modifier,cents]);
      assert.deepEqual([p.provider,p.city],book.providers[pid].slice(0,2));
    }
    report.lookups++;report.lookupPrices+=response.prices.length;
   }
 }
 report.counties++;report.rows+=r.rows;report.amounts+=r.amounts;
}
assert.equal(report.counties,39);
report.pinnedFiles=fetched.size;report.requests=requests;
report.pinnedBytes=[...fetched.values()].reduce((s,b)=>s+b.length,0);
report.otherGzipPaths=readdirSync(base,{recursive:true}).filter(k=>k.endsWith('.json.gz')&&!fetched.has(k));
console.log(JSON.stringify(report));
