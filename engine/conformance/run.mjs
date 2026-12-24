import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import {once} from 'node:events';
import {parseArgs} from 'node:util';
import {vectors,seed} from './vectors.mjs';
import {createReadStream} from 'node:fs';
const {values:{engine,suite,emit,replay,runner}}=parseArgs({options:{
  engine:{type:'string',default:'rust'},suite:{type:'string',default:'all'},emit:{type:'boolean'},replay:{type:'string'},runner:{type:'string'}
}});
const commands={
  rust:['build/engine-target/release/bp-engine'],wasm:['node','engine/js/runner.mjs'],
  python:[process.env.BP_PYTHON||'build/python-candidate-tools/bin/python','-I','engine/conformance/native.py']
};
async function* recorded() {
  for await(const line of createInterface({input:createReadStream(replay),crlfDelay:Infinity})) yield JSON.parse(line);
}
function diff(a,b,path=''){
  if(a===b)return;
  if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return path;
  if(Array.isArray(a)&&a.length!==b.length)return path+'.length';
  for(const k of Object.keys(a)){const d=diff(a[k],b[k],path+'.'+k);if(d)return d}
}
if(!['all','synthetic','golden','real','household'].includes(suite))throw Error('Unknown suite');
const cases=replay?recorded():suite==='real'?(await import('./catalogs.mjs')).realCases():vectors(suite);
if(emit){
  for await(const v of cases)if(!process.stdout.write(JSON.stringify(v)+'\n'))await once(process.stdout,'drain');
}else{
  const [cmd,...args]=runner?[runner]:commands[engine];
  const child=spawn(cmd,args,{stdio:['pipe','pipe','inherit']});
  const done=once(child,'exit');
  const lines=createInterface({input:child.stdout,crlfDelay:Infinity})[Symbol.asyncIterator]();
  const summary={engine:runner||engine,suite,seed,count:0,passed:0,mismatches:{},operations:{},versions:{}};
  async function compare(batch){
    child.stdin.write(batch.map(v=>JSON.stringify(v.request)+'\n').join(''));
    for(const v of batch){
      const {value,done}=await lines.next();
      if(done)throw Error('Missing response for '+v.id);
      const out=JSON.parse(value);
      const key=v.request.operation;
      summary.operations[key]=(summary.operations[key]||0)+1;
      summary.versions[out.engine_version]=(summary.versions[out.engine_version]||0)+1;
      const path=out.schema_version!==1||typeof out.engine_version!=='string'||('result'in out)===('error'in out)?'envelope':diff(v.expected,out);
      if(path){
        summary.mismatches[path]=(summary.mismatches[path]||0)+1;
        if(summary.mismatches[path]<=2)console.error(JSON.stringify({id:v.id,path,request:v.request,expected:v.expected,actual:out}));
      }else summary.passed++;
      summary.count++;
    }
  }
  let batch=[];
  for await(const v of cases){batch.push(v);if(batch.length===256){await compare(batch);batch=[]}}
  if(batch.length)await compare(batch);
  child.stdin.end();
  if(!(await lines.next()).done|| (await done)[0]!==0)throw Error('Runner failed or returned extra responses');
  console.log(JSON.stringify(summary));
  if(!summary.count||summary.passed!==summary.count)process.exitCode=1;
}
