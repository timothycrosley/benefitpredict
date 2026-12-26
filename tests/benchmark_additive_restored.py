"""Production vs restored calculator eligibility on the frozen release candidate.

Run PYTHONPATH=.:src .venv/bin/python -B -m tests.benchmark_additive_restored.
All affected ordinals and plan/code keys are checked. Actual transfer events
are sampled per affected state and year, without simulating household use.
"""

import ast
import csv
import gzip
import json
import os
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

import duckdb

from benefitpredict import Care, Claim, Dataset
from benefitpredict.pricing import _prices
from scripts.additive_reader_parity import COMMIT
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import CHECK, ROOT, data_directory, reservation
from tests.benchmark_additive_setting import CFG, DEST

RC = ROOT / "staging/national-coverage/release-candidate-kbw4ik2t"
PIN = "4ed5d9439d4d79cd82c0303d4cd667dc90e63de53ef556f833057329478b33f3"
SETTING = DEST / "additive-setting-6tb02sd1"
COVERAGE = DEST / "additive-coverage-d5n4uiu9"
SETTING_PIN = "0e49d32cb1fb8549558f69726ac53e21f5b5c1adb4f1149ab35e692b5117122c"
COVERAGE_PIN = "1450e05842afd2e7497b8d54821f20d12ac49ddcb0117ae1a6e3d719d87a6d5c"


def checked(path, pin):
    require(hashfile(path) == pin, str(path))
    return json.loads(path.read_bytes())


def previous(path):
    return subprocess.check_output(["git", "show", f"{COMMIT}:{path}"], text=True)


def function(source):
    tree = ast.parse(source)
    return next(
        f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == "_prices"
    )


def transfer(source):
    # Remove the human-readable receipt and label declarations, keep guards,
    # event wiring, amount selection, category map and application unchanged.
    categories = source.split("const categories = ")[1].split("};")[0]
    handler = source.split("  results.onclick = event => {")[1]
    before, rest = handler.split(
        "    const row = view.result.rows.find(item => item.pid === pid);"
    )
    label, rest = rest.split("    const values = $('unit-value');")
    require(
        "return" not in label and "disabled" not in label and "onclick" not in label,
        "Selection changed",
    )
    wiring, receipt = rest.split("      const source = ")
    return categories, before, wiring, receipt[receipt.index("      apply(") :]


JS = r"""
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {joinPrices} from './site/app/releases.js';
import {priceSearch} from './site/app/price-search.js';
import {parseCodeQuery} from './site/wa/king/code-lookup.js';
const {codes, samples}=JSON.parse(fs.readFileSync(0,'utf8'));
for(const code of codes) assert.equal(parseCodeQuery(code),code);
globalThis.Option=class {constructor(label,value){this.value=value;}};
for(const sample of samples){
  const elements={};
  const get=id=>elements[id]??={focus(){},replaceChildren(v){this.value=v?.value;}};
  globalThis.document={getElementById:get};
  const result=joinPrices(sample);
  assert.equal(result.rows.length,1);
  assert(result.rows[0].setting);
  let receipt;
  priceSearch({lookup:async()=>result},()=>sample,(value,source,code)=>{receipt={value,source,code};});
  get('unit-query').value=sample.code;
  get('unit-search').onclick();
  await Promise.resolve();
  get('unit-results').onclick({target:{closest:()=>({
    hasAttribute:name=>name==='data-code-pid',dataset:{codePid:'0'}
  })}});
  assert(!get('unit-apply').disabled);
  get('unit-apply').onclick();
  assert.equal(receipt.value,sample.rows[0][6][0]/100);
  assert.equal(receipt.code,sample.code);
  assert.match(receipt.source,/inpatient/i);
}
"""


def probes(state, db):
    # Actual price, provider, plan and catalog fields, one per affected year.
    samples = []
    q = db.execute
    sql = """select distinct on (year) year,county,plan_id,catalog,evidence,
  network,code,provider_id,basis,role,modifier,cents,snapshot::varchar,scope,sources,
  provider,city from (select * from selected qualify row_number() over (partition by county,network order by case code when '73721' then 0 when '99213' then 1 else 2 end,idx)=1) join offerings using(county,network)
  join providers using(county,provider_id)
  order by year,case code when '73721' then 0 when '99213' then 1 else 2 end,
  county,plan_id,idx"""
    ds = Dataset(RC / "library" / state)
    for (
        year,
        county,
        plan,
        key,
        evidence,
        net,
        code,
        pid,
        basis,
        role,
        mod,
        cents,
        date,
        scope,
        sources,
        name,
        city,
    ) in q(sql).fetchall():
        for opts in ({}, {"basis": basis, "role": role, "modifier": mod}):
            care = Care(events=[Claim("imaging", code=code, provider_id=pid, **opts)])
            price = _prices(ds, county, care)[net][code]
            require(
                price["allowed_cents"] == cents[0]
                and price["provenance"]["setting"] == "inpatient",
                state,
            )
        samples.append(
            {
                "state": state,
                "county": county,
                "year": year,
                "planId": plan,
                "catalogKey": key,
                "code": code,
                "plans": [
                    {
                        "county": county,
                        "plan_id": plan,
                        "year": year,
                        "network": net,
                        "catalog": key,
                        "evidence": evidence,
                    }
                ],
                "providers": [
                    {
                        "county": county,
                        "provider_id": pid,
                        "provider": name,
                        "city": city,
                    }
                ],
                "rows": [
                    [net, county, pid, basis, role, mod, cents, date, scope, sources]
                ],
            }
        )
    return samples


def market(db, st, base, record, codes, source, masks):
    q = db.execute
    for name in ["plans", "prices", "providers"]:
        key = f"library/{st}/{name}.parquet"
        require(hashfile(RC / key) == base["files"][key][1], key)
        db.read_parquet(RC / key, file_row_number=True).create_view(name)
    for name in ["rows", "plans"]:
        filename = f"{st}-{name}.parquet"
        f = SETTING / filename
        require(hashfile(f) == record["files"][filename], filename)
        db.read_parquet(f).create_view("prior_" + name)
    q(
        """create temp table selected as select file_row_number idx,* exclude(file_row_number)
 from prices where sources=?""",
        [source],
    )
    # Equality of both key sets plus uniqueness proves every affected ordinal
    # retains its plan route, code, amount count and production selectability.
    rows, bad, unique = q("""select count(*),countif(a.idx is null or b.idx is null or
 (a.county,a.network,a.code,len(cents)) is distinct from (b.county,b.network,b.code,b.n)
 or not (b.web and b.py_specific and b.py_default) or b.n<>1 or cents[1]<=0),
 count(distinct a.idx) from selected a full join
 (select * from prior_rows where held) b using(idx)""").fetchone()
    require(
        rows == unique == record["physical"]["lookup_rows"] and not bad, st + " rows"
    )
    q(
        """create temp table services as select distinct county,network,code from selected"""
    )
    q(
        "create temp table offerings as from plans semi join services using(county,network)"
    )
    require(
        not q("""select 1 from offerings full join prior_plans using(year,county,network,plan_id,evidence)
 where catalog is null or prior_plans.year is null limit 1""").fetchall(),
        st + " plan",
    )
    services = q("select count(*) from services").fetchone()[0]
    require(services == record["physical"]["keys"], st + " keys")
    db.execute("create temp table basket(code varchar,bit_index integer)")
    db.executemany(
        "insert into basket values (?,?)", [(code, i) for i, code in enumerate(codes)]
    )
    q("""create temp table units as select county,network,count(*) n,
 bitstring_agg(bit_index,0,255)::varchar mask
 from services left join basket using(code) group by all""")
    years = {}
    for year, county, plan, n, mask in q(
        "select year,county,plan_id,n,mask from offerings join units using(county,network)"
    ).fetchall():
        bits = int(mask or "0", 2)
        if year == 2027 and bits:
            key = (st, county, plan)
            require(key not in masks, "Duplicate route")
            masks[key] = bits
        years.setdefault(str(year), Counter()).update(
            keys=n,
            listings=1,
            basket_keys=bits.bit_count(),
            basket_listings=int(bool(bits)),
        )
    for stats in record["published"]:
        require(years[str(stats["year"])]["keys"] == stats["keys"], st + " annual")
    return (
        {"restored_rows": rows, "network_county_codes": services, "annual": years},
        probes(st, db),
        {a for (a,) in q("select distinct code from services").fetchall()},
    )


def run():
    candidate = checked(RC / "candidate.json", PIN)
    base = checked(RC / "baseline.json", candidate["baseline"])
    setting = checked(SETTING / "report.json", SETTING_PIN)
    coverage = checked(COVERAGE / "report.json", COVERAGE_PIN)
    require(
        setting["baseline"] == candidate["baseline"]
        and coverage["bundle"] == base["bundle"],
        "Parent changed",
    )
    pricing = Path("src/benefitpredict/pricing.py")
    web = Path("site/app/price-search.js")
    require(
        ast.dump(function(previous(pricing)))
        == ast.dump(function(pricing.read_text())),
        "Python selection changed",
    )
    require(
        transfer(previous(web)) == transfer(web.read_text()), "Web transfer changed"
    )
    masks = {}
    samples = []
    distinct = set()
    states = {}
    annual = {}
    for st, record in setting["states"].items():
        with duckdb.connect(config=CFG) as db:
            result, probes_done, codes = market(
                db,
                st,
                base,
                record,
                coverage["ledger"]["codes"],
                setting["census"][st]["sets"][0]["sources"],
                masks,
            )
        states[st] = result
        samples.extend(probes_done)
        distinct.update(codes)
        for year, counts in result["annual"].items():
            annual.setdefault(year, Counter()).update(counts)
        print(st, result, flush=True)
    subprocess.run(
        ["node", "--input-type=module", "-e", JS],
        input=json.dumps({"codes": sorted(distinct), "samples": samples}),
        text=True,
        check=True,
    )
    ledger = COVERAGE / coverage["ledger"]["file"]
    require(hashfile(ledger) == coverage["ledger"]["sha256"], "Ledger changed")
    totals = Counter()
    with gzip.open(ledger, "rt") as f:
        for row in csv.DictReader(f):
            if row["inventory"] != "original":
                continue
            frozen = int(row["frozen"], 16)
            restored = int(row["rescored"], 16) | masks.pop(
                (row["state"], row["county"], row["plan_id"]), 0
            )
            require(restored == frozen, "Unexplained mask difference")
            totals.update(
                listings=1, priced=int(bool(restored)), keys=restored.bit_count()
            )
    require(
        not masks and totals["keys"] == coverage["original"]["before"],
        "Orphan or missing",
    )
    return {
        "candidate_sha256": PIN,
        "production_code": COMMIT,
        "baseline": candidate["baseline"],
        "prior_impact_sha256": SETTING_PIN,
        "coverage_sha256": COVERAGE_PIN,
        "source_hashes": {
            str(p): hashfile(p)
            for p in [
                web,
                pricing,
                Path("site/app/releases.js"),
                Path(__file__).relative_to(Path.cwd()),
            ]
        },
        "restored_rows": sum(x["restored_rows"] for x in states.values()),
        "annual": annual,
        "states": states,
        "production_2027_basket": totals,
        "restored_2027_basket": totals,
        "web_codes": len(distinct),
        "web_samples": len(samples),
        "python_samples": 2 * len(samples),
        "lost": 0,
        "scope": "Legacy pre-eligibility selection and lookup availability. Exact price ordinals, plan routes, Python selection AST, web transfer logic except receipt text, and original listing mask equality. One callback and two Python probes per affected state/year. No claim of accuracy, participation, household eligibility, use, or additional calculator credit from sidecars.",
    }


if __name__ == "__main__":
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    subprocess.run(["bash", "-ec", CHECK], check=True)
    report = run()
    with reservation(1000000):
        out = (
            Path(
                tempfile.mkdtemp(prefix="additive-restored-", dir=data_directory(DEST))
            )
            / "report.json"
        )
        out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        print(out, hashfile(out), report["annual"])
