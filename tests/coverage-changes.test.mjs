import {test} from 'node:test';
import assert from 'node:assert/strict';
import {coverageChanges} from '../site/wa/king/coverage-changes.js';
import {installGuide} from '../site/wa/king/install-guide.js';

const drug = (id,status) => ({id,name:id,on:{'ambetter@2027':status}});
const person = {id:'a',name:'Avery',coverage:'market',selectedPlan:{kind:'market',year:2027,id:'a1'},
  care:{tier:1,free:1,other:1,unknown:1,medical:1,missing:1,out:1,unchanged:1},
  keep:[{npi:'123',in:0},{npi:'456',in:1},{clinic:'Old'},{clinic:'Missing'},{pharmacy:'Pharm|Main|98102'}]};
const data = {
  plans:{2027:{plans:[{id:'a1',carrier:'ambetter',name:'Plan A',drugs:'ambetter@2027'}]}},
  extra:{},meta:{carriers:[{id:'ambetter'},{id:'other'}]},
  services:{drugs:['1p','0','o','?','m','2','-','3'].map((s,i)=>drug(Object.keys(person.care)[i],s))},
  pharmacies:{rows:[{name:'Pharm',street:'Main',zip:'98102',network:0}],networks:[['2027:a1']]},
  doctors:{doctors:[['123','Dr One',0,1],['456','Dr Two',0,2]]},
  clinics:[{n:'Old',in:1},{n:'Missing',in:0}],
  applePlans:{counties:{King:'w'},regions:[{id:'w',plans:['cc']}],plans:[{id:'cc'}]},
  apple:{curated:{tier:['c'],free:['p'],other:['d']}}
};
const compare=(after,people=[person],id)=>coverageChanges(data,after,people,'King',id).changes.map(c=>c.name);
test('compare confirmed drug listings, direct provider matches and plan-specific pharmacy listings only',()=>{
  const after=structuredClone(data);
  after.services.drugs=Object.keys(person.care).filter(id=>id!=='missing').map(id=>drug(id,id==='unchanged'?'?':'-'));
  after.doctors.doctors[0][3]=0;
  after.clinics=[{n:'Another',in:1}];
  after.pharmacies.networks=[['2027:unrelated'],['2027:a1']];
  assert.deepEqual(compare(after),['tier','free','Dr One','Old']);
  after.pharmacies.rows.push({name:'Other pharmacy',network:1});
  assert.deepEqual(compare(after),['tier','free','Dr One','Old','Pharm']);
  assert.deepEqual(compare(after,[person],'someone-else'),[]);
  assert.deepEqual(compare(after,[{...person,coverage:'workplace'}]),[]);
  after.plans[2027].plans=[];
  assert.deepEqual(compare(after),[]);
});
test('directory reorder, tier movement and unverified data are not removals',()=>{
  const after=structuredClone(data);
  after.meta.carriers.reverse();
  after.doctors.doctors[0][3]=2;
  after.clinics[0].in=2;
  after.services.drugs[0]=drug('tier','3');
  assert.deepEqual(compare(after),[]);
  after.doctors.doctors=[];
  after.clinics=[];
  after.pharmacies.rows=[];
  assert.deepEqual(compare(after),[]);
});
test('Apple Health requires a previously listed medicine and an explicit unlisted result',()=>{
  const after=structuredClone(data);
  after.apple.curated={tier:['n'],free:['v'],other:['n']};
  assert.deepEqual(compare(after,[{...person,selectedPlan:{kind:'apple',id:'cc'}}]),['tier']);
});
test('mobile instructions include iPad desktop mode and Android browser fallbacks',()=>{
  assert.match(installGuide({platform:'MacIntel',maxTouchPoints:5,userAgent:'Safari'}).html,/iPad/);
  assert.match(installGuide({userAgent:'iPhone Safari'}).html,/Open as Web App/);
  assert.match(installGuide({userAgent:'Android Chrome'}).html,/Add to Home screen/);
  assert.match(installGuide({userAgent:'Android Firefox'}).html,/Firefox/);
});
