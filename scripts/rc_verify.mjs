// Validate every indexed workplace block without expanding across contracts.
import { readFileSync, readdirSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { createHash } from "node:crypto";
import assert from "node:assert/strict";

const root = process.argv[2];
const state = process.argv[3];
const objects = {};
function read(name) {
  const raw = readFileSync(root+"/"+name+".json.gz");
  const bytes = gunzipSync(raw);
  objects[name+".json.gz"] = [raw.length,bytes.length,createHash("sha256").update(raw).digest("hex")];
  return JSON.parse(bytes);
}
const [codes,networks,files,terms] = read("index");
assert.equal(files.length,networks.length);
const valid = new Set(codes);
const allowed = files.flat().reduce((m,[id])=>m|(1n<<BigInt(id-1)),0n);
const formats = new Set(terms.map(t=>t[0]));
const index = read(state+"/index");
const offices = read(state+"/providers").length;
const matched = new Set();
let rows = 0, seen = 0;
for (const part of new Set(Object.values(index))) {
  assert(Number.isSafeInteger(part) && part>=0);
  const block = read(state+"/part-"+part);
  for (const [code,[groups,masks,rates]] of Object.entries(block)) {
    assert(valid.has(code) && !/^D\d{4}$/.test(code) && index[code]===part);
    seen++;
    for (const ids of groups) {
      let pid = 0;
      assert(ids.length);
      for (const delta of ids) {
        pid += delta;
        if (code==="99213") matched.add(pid);
        if (delta<0 || !Number.isSafeInteger(pid) || pid>=offices) throw Error(code);
      }
    }
    for (const value of masks) {
      const [shift,hex] = value.split(".");
      const m = BigInt("0x"+hex)<<BigInt(shift);
      assert(m && (m & allowed)===m,code);
    }
    assert(rates.length && rates.length%4===0);
    rows += rates.length/4;
    for(let i=0;i<rates.length;i+=4) {
      const cents = rates[i+3];
      if (!groups[rates[i]] || !masks[rates[i+1]] || !formats.has(rates[i+2]) ||
          !Number.isSafeInteger(cents) || cents<=0 || (i && cents<rates[i-1]) ||
          (i && cents===rates[i-1] && rates[i+2]<rates[i-2])) throw Error(code);
    }
  }
}
assert.equal(seen,Object.keys(index).length);
assert(seen && offices);
assert.equal(readdirSync(root+"/"+state).length,Object.keys(objects).length-1);
console.log(JSON.stringify({objects,rows,matched:matched.size}));
