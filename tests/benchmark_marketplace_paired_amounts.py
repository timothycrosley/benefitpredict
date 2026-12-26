"""Historical comparison on common, display-compatible terms. No inferred billing IDs."""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_alternative_coverage import INDEX
from scripts.marketplace_alternative_coverage import PIN as INDEX_PIN
from scripts.marketplace_alternative_index import (
    BASE,
    CONFIG,
    OUT,
    PIN,
    checked,
    data_directory,
    hashfile,
    require,
    reservation,
    wa,
)
from tests.benchmark_marketplace_alternative_holdout import CONTROL, CONTROL_PIN
from tests.benchmark_marketplace_production import BROAD, RECEIPTS, WEB, verify


def measure(d, k, m, control, idx, states):
    st = k[:2]
    entry, digest = json.loads((RECEIPTS / "audit" / st).read_bytes())
    require(entry == states[st], "Different state publication")
    pins = checked(BROAD / "public" / st / "snapshot.json", digest)["sha256"]
    for t in ["prices", "providers", "plans"]:
        f = t + ".parquet"
        d.read_parquet(verify(BROAD / "release" / st / f, pins[f])).create_view(t)
    obs = BASE / (k + "-observations.parquet")
    d.read_parquet(verify(obs, m["files"][obs.name])).create_view("o")
    d.read_parquet(verify(INDEX / (k + ".parquet"), idx["sha"])).create_view("alt")
    require(
        idx["source"] == m["source"] and idx["network"] == m["network"],
        "Different panel",
    )
    q = d.execute
    q(
        """create temp table single_scope as select * from read_json(?,format='array',columns={
         code:'VARCHAR',npi:'VARCHAR',org:'VARCHAR',pos:'VARCHAR',cents:'BIGINT',raw_scope:'VARCHAR'})
         where raw_scope='unique'""",
        [verify(CONTROL / (k + ".json"), control["panels"][k]["sha"])],
    )
    q(
        """create temp table catalog as select distinct plan_id,county from plans where year=2027 and network=?""",
        [m["network"]],
    )
    codes = [r[0] for r in q("select distinct code from o").fetchall()]
    q("create table rules(code varchar,role varchar,pos varchar)")
    rules = [
        (c, r, p)
        for c in codes
        for r, mod, places in wa.rules("CPT" if c.isdigit() else "HCPCS", c)
        if not mod
        for p in places
    ]
    if rules:
        d.executemany("insert into rules values(?,?,?)", rules)
    ref = m["evidence"]
    folder = Path(ref["folder"])
    e = checked(folder / "evidence.json", ref["sha256"])
    dates = q(
        "select distinct snapshot from read_parquet(?) where source_sha=?",
        [
            verify(folder / "evidence.parquet", e["files"]["evidence.parquet"]),
            m["source"],
        ],
    ).fetchall()
    require(len(dates) == 1 and dates[0][0], "Inconsistent source dates")
    q(
        """create temp table released as
       with labels as (select *,count(*) over(partition by county,provider,city) n from providers)
       select county,provider,city,role,code,p.cents[1] cents,bool_or(scope='single network') scoped,max(n) names,count(distinct provider_id) providers
       from prices p join labels using(county,provider_id)
       where network=? and sources=[?] and p.snapshot=? and basis='negotiated' and modifier=''
          and scope in ('single network','provider scope unverified') and len(p.cents)=1 and code in (select unnest(?))
       group by all""",
        [m["network"], m["source"], dates[0][0], codes],
    )
    q("""create temp table assessed as
       with scoped as (
          select distinct plan_id,county,provider,city,role,code,cents,pos,npi,org,'singleton' as kind
          from o semi join single_scope using(code,npi,org,pos,cents)
          semi join rules using(code,role,pos) where displayable
          union all
          select distinct plan_id,county,provider,city,role,code,cents,pos,npi,org,'multiple'
          from alt where status='multiple observed amounts' and role_place and snapshot is not null
            and review!='expanded or new plan'),
       a as (select plan_id,county,provider,city,role,code,cents,kind,count(distinct org) bills
             from scoped group by all)
       select a.*,b.scoped,b.names,b.providers,c.plan_id is not null in_catalog
       from a left join released b using(county,provider,city,role,code,cents)
       left join catalog c using(plan_id,county)""")
    result = {}
    cur = q("""select kind,count(*) assessed,countif(in_catalog) common_links,
       countif(in_catalog and names is not null) amount_matches,
       countif(in_catalog and names is not null and scoped) single_network_matches,
       countif(in_catalog and names is not null and not scoped) uncertain_network_matches,
       countif(in_catalog and names is not null and names=1 and bills=1) single_label_links,
       count(distinct(plan_id,county,code)) filter(in_catalog and names=1 and bills=1) single_label_units,
       count(distinct(plan_id,county,code)) filter(in_catalog and names is not null) amount_units
       from assessed group by all""")
    fields = [v[0] for v in cur.description]
    for row in cur.fetchall():
        result[row[0]] = dict(zip(fields[1:], row[1:], strict=True))
    file = OUT / "alternative-losses-ovvbg3m6"
    receipt = checked(
        file / "summary.json",
        "39caec41a94a0db756049fc7bfb0d70817d8ca38a87d2cb1eb37d78c39d64e90",
    )
    d.read_parquet(verify(file / "crosswalk.parquet", receipt["sha256"])).create_view(
        "missed"
    )
    stats = q(
        """select count(*),countif(matched),countif(strong),countif(unscoped),countif(narrow and matched)
       from missed join (
       select plan_id as plan,county,code,bool_or(names is not null) matched,
         bool_or(names=1 and bills=1 and scoped) strong,bool_or(not scoped) unscoped
       from assessed where kind='multiple' and in_catalog group by all)
       using(plan,county,code) where panel='Centene' and was_lost and network=?""",
        [m["network"]],
    ).fetchone()
    result["losses"] = dict(
        zip(
            (
                "lost",
                "matched",
                "single_label_and_network",
                "scope_unverified",
                "narrow_present_and_matched",
            ),
            [v or 0 for v in stats],
            strict=True,
        )
    )
    return result


def main():
    panels = checked(BASE / "summary.json", PIN)
    index = checked(INDEX / "report.json", INDEX_PIN)
    control = checked(CONTROL / "summary.json", CONTROL_PIN)
    states = checked(RECEIPTS / "r2/bundle.json", WEB)["states"]
    results = {}
    for key, m in sorted(panels.items()):
        with duckdb.connect(config=CONFIG) as d:
            results[key] = measure(d, key, m, control[m["source"]], index[key], states)
            print(key, results[key], flush=True)
    with reservation(1000000):
        out = Path(tempfile.mkdtemp(prefix="paired-amounts-", dir=data_directory(OUT)))
        report = {
            "panels": results,
            "source": PIN,
            "index": INDEX_PIN,
            "controls": CONTROL_PIN,
            "web": WEB,
            "scope": "Common plan, county, network, label, city, role, code, source, date and cents. Provider IDs are snapshot-local. Compatibility only. Single label does not prove biller identity. No coverage admission.",
        }
        (out / "summary.json").write_text(json.dumps(report, indent=2))
        print(out, hashfile(out / "summary.json"))


if __name__ == "__main__":
    main()
