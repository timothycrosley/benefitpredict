"""Measure local warm JSONL round trips. Verify each timed response outside the clock."""
import json, os, platform, statistics, subprocess, time
from pathlib import Path

root = Path("engine/benchmarks")
work = json.loads((root / "workloads.json").read_text())
out = Path("build/engine-bench")
out.mkdir(parents=True, exist_ok=True)
now = time.perf_counter_ns
read = lambda *cmd: subprocess.check_output(cmd, text=True).strip()
market = json.loads(read("node", "--input-type=module", "-e",
    "import {markets} from './engine/conformance/catalogs.mjs';const m=markets();m.next();console.log(JSON.stringify(m.next().value))"))
one = dict(market, plans=[p for p in market["plans"] if p["id"] == work["plan_id"]])
assert len(one["plans"]) == 1
report = dict(workload=work, revision=read("git","rev-parse","HEAD"),
    data=read("sha256sum","build/wa-site-r2/WA/king/data/plans.json"), cpu=read("lscpu"),
    platform=platform.platform(), node=read("node","--version"),rust=read("rustc","--version"),
    build="cargo --release, wasm opt-level=s with LTO", measurements={})
commands = {
    "js":["node","engine/benchmarks/reference.mjs"],
    "rust":["build/engine-target/release/bp-engine"],
    "python":[os.getenv("BP_PYTHON","build/python-candidate-tools/bin/python"),"-I","engine/conformance/native.py"],
    "wasm":["node","engine/js/runner.mjs"]}
report["python"]=read(commands["python"][0],"--version")

def requests(size):
    if size=="claim":
        yield "cost_share", work["single"]
    elif size in ("household","county"):
        yield "rank_plans", dict(one if size=="household" else market,care=work["care"],household=work["household"])
    else:
        lo,hi=work["age_cycle"]
        for start in range(0,size,work["chunk"]):
            hs=[{"ages":[lo+i%(hi-lo+1),36,i%18]} for i in range(start,min(size,start+work["chunk"]))]
            yield "simulate",dict(one,care=work["care"],households=hs)

def projection(op,result):
    if op=="cost_share":
        return result["owe_cents"]
    return [(q["id"],q["monthly_premium_cents"],q["care_cents"],q["annual_cost_cents"])
            for rows in (result if op=="simulate" else [result]) for q in rows]

def measure(process,size,loops,expected=None):
    elapsed=write=decode=read_bytes=0
    values=[]
    for _ in range(loops):
        for op,data in requests(size):
            start=now()
            wire=json.dumps(dict(schema_version=1,operation=op,input=data),separators=(",",":")).encode()+b"\n"
            t=now()
            process.stdin.write(wire)
            process.stdin.flush()
            raw=process.stdout.readline()
            u=now()
            response=json.loads(raw)
            v=now()
            write+=t-start
            elapsed+=u-t
            decode+=v-u
            read_bytes+=len(raw)
            values.append(projection(op,response["result"]))
    if expected is not None and values!=expected:
        raise ValueError(f"unmatched outputs for {size}")
    return values, dict(roundtrip_ms=elapsed/1e6/loops,encode_ms=write/1e6/loops,decode_ms=decode/1e6/loops,response_bytes=read_bytes//loops)

baseline={}
for engine,cmd in commands.items():
    rss=out/(engine+".rss")
    t=now()
    with subprocess.Popen(["/usr/bin/time","-o",str(rss),"-f","%M",*cmd],stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
        proof,_=measure(proc,"claim",1,baseline.get("cold"))
        record={"cold_ms":(now()-t)/1e6}
        baseline["cold"]=proof
        for size,loops in [("claim",200),("household",50),("county",5),*((x,1) for x in work["populations"])]:
            times=[]
            for _ in range(work["repetitions"]):
                values,metrics=measure(proc,size,loops,baseline.get(size))
                baseline.setdefault(size,values)
                times.append(metrics)
            record[str(size)]={"loops":loops,"runs":times,"median_ms":statistics.median(x["roundtrip_ms"] for x in times)}
            print(engine,size,record[str(size)]["median_ms"],flush=True)
        proc.stdin.close()
        assert proc.wait()==0
    record["peak_rss_kib"]=int(rss.read_text())
    report["measurements"][engine]=record
    (out/"results.json").write_text(json.dumps(report,indent=2))
