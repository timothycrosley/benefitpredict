"""Tie each historical price to its actual source group and preserve sibling terms."""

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
)

TERMS = OUT / "scoped-terms-r52tojnu"
TERMS_PIN = "d90b587ed146b875cc422ed84e2f8d0dd2cca48cfd03354e6a2fd11c3c0a0073"


def roster(d, sha, meta):
    folders = set()
    for m in meta.values():
        if m["source"] != sha:
            continue
        ref = m["evidence"]
        e = checked(Path(ref["folder"]) / "evidence.json", ref["sha256"])
        issuer = {"IL": "27833", "NJ": "17970", "NV": "45142", "PA": "15983"}.get(
            e["state"]
        )
        expected = f"{issuer}:{e['network']}:2027" if issuer else e["network"]
        require(
            e["sha256"] == sha and expected == m["network"] == ref["network"],
            "Different issuer route",
        )
        folders.add(Path(e["source"]))
    require(len(folders) == 1, "Ambiguous normalized source")
    p = folders.pop()
    proof = json.loads((p / "evidence.json").read_bytes())
    require(proof["inputs"]["digest"] == sha, "Different reference source")
    labels = checked(p / "groups.json", proof["hashes"]["groups.json"])
    path = p / "providers.parquet"
    require(hashfile(path) == proof["hashes"][path.name], "Provider evidence drift")
    d.read_parquet(str(path)).create_view("providers")
    d.execute(
        """create temp table labels as select unnest(?::bigint[]) provider_group_id,
      unnest(?::varchar[][]) network_names""",
        [[int(k) for k in labels], list(labels.values())],
    )
    d.execute("""create temp table members as
       with subset as (select distinct provider_group_id,npi,org from t),
       names as (select provider_group_id,npi,'t'||replace(tin,'-','') org,business_name
           from providers where tin_type='ein'),
       matched as (select provider_group_id,npi,org,list(distinct business_name order by business_name) business_names
           from names semi join subset using(provider_group_id,npi,org) group by all)
       select * from matched join labels using(provider_group_id)""")
    require(
        not d.execute(
            "select 1 from t anti join members using(provider_group_id,npi,org) limit 1"
        ).fetchone(),
        "Missing membership",
    )
    return {k: proof["hashes"][k] for k in ["groups.json", "providers.parquet"]}


def audit(d):
    q = d.execute
    q("""create table active as select * from t join members using(provider_group_id,npi,org)
          where term_scope='unmodified'""")
    q("""create table matched as select distinct a.panel,a.npi,a.org,a.code,a.pos,a.provider_group_id,
         a.cents,a.raw_cents,a.plan_id,a.county,a.role,a.role_place,a.review,a.status,
         p.business_names,p.network_names,
         bool_or(coalesce(p.cents=a.cents and list_sort(p.network_names)=list_sort(a.network_labels)
         and list_sort(p.places)=list_sort(string_split(a.original_places,',')) and p.expiry_day=a.expires
         and p.setting='outpatient',false)) linked
         from a left join active p using(panel,npi,org,code,pos,provider_group_id) group by all""")
    q("""create table comparison as with refs as (
         select distinct panel,npi,org,code,pos,provider_group_id,cents,business_names,network_names from matched where linked)
       select r.panel,r.npi,r.org,r.code,r.pos,r.provider_group_id,r.cents,
         countif(p.cents!=r.cents) rivals,
         countif(p.cents!=r.cents and p.provider_group_id=r.provider_group_id) same_group,
         countif(p.cents!=r.cents and p.business_names=r.business_names
             and list_sort(p.network_names)=list_sort(r.network_names)) same_labels,
         countif(p.cents!=r.cents and p.business_names=r.business_names) same_name,
         countif(p.cents!=r.cents and list_sort(p.network_names)=list_sort(r.network_names)) same_network
       from refs r join active p using(panel,npi,org,code,pos) group by all""")
    cur = q("""select m.panel,linked,case when not linked then 'missing anchor'
       when rivals=0 then 'no competing amount'
       when same_group>0 then 'same provider group'
       when same_labels>0 then 'same names and networks'
       when same_name>0 and same_network>0 then 'separate name and network overlaps'
       when same_name>0 then 'network lists differ'
       when same_network>0 then 'names differ'
       else 'both differ' end finding,
       count(distinct(npi,org,code,pos,provider_group_id)) scopes,count(distinct(plan_id,county,code)) units
       from matched m left join comparison using(panel,npi,org,code,pos,provider_group_id,cents)
       where role_place and review!='expanded or new plan' group by all order by all""")
    return cur.fetchall()


def main():
    meta = checked(BASE / "summary.json", PIN)
    idx = checked(INDEX / "report.json", INDEX_PIN)
    terms = checked(TERMS / "report.json", TERMS_PIN)
    prior = checked(
        OUT / "contract-scope-9ym_hxqw" / "report.json",
        "50b23ee6dba0e7f4c481790b55e3ed442d88d8f899464b0bee10ac23b48fe065",
    )
    require(
        prior["index"] == INDEX_PIN and prior["terms"] == TERMS_PIN,
        "Wrong roster receipt",
    )
    with reservation(500000000):
        out = Path(tempfile.mkdtemp(prefix="contract-scope-", dir=data_directory(OUT)))
        print(out, flush=True)
    report = {
        "terms": TERMS_PIN,
        "index": INDEX_PIN,
        "sources": {},
        "verified_gains": 0,
    }
    for sha, source in sorted(terms["sources"].items()):
        with reservation(500000000), duckdb.connect(config=CONFIG) as d:
            p = TERMS / (sha + ".parquet")
            require(hashfile(p) == source["sha"], "Terms drift")
            d.read_parquet(str(p)).create_view("t")
            paths = []
            for k in source["panels"]:
                path = INDEX / (k + ".parquet")
                require(
                    hashfile(path) == idx[k]["sha"] and idx[k]["source"] == sha,
                    "Index drift",
                )
                paths.append(str(path))
            d.read_parquet(paths).create_view("a")
            hashes = roster(d, sha, meta)
            require(hashes == prior["sources"][sha]["roster"], "Roster receipt drift")
            stats = audit(d)
            dest = out / (sha + ".parquet")
            d.execute(
                "copy (select * from t join members using(provider_group_id,npi,org) order by panel,code,pos,npi,org,item,rate,price,provider_group_id) to ? (format parquet,compression zstd,row_group_size 16384)",
                [str(dest)],
            )
            report["sources"][sha] = {
                "sha": hashfile(dest),
                "witness": source["witness"],
                "roster": hashes,
                "audit": stats,
            }
            print(stats[:3], flush=True)
            (out / "progress.json").write_text(json.dumps(report, indent=2))
    with reservation(1000000):
        (out / "report.json").write_text(json.dumps(report, indent=2))
        print(out, hashfile(out / "report.json"))


if __name__ == "__main__":
    main()
