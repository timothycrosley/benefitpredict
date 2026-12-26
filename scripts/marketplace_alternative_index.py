"""Build a private, source-backed alternatives index. Never a patient estimate."""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts.broad_roster import wa
from scripts.marketplace_alternative_terms import BASE, OUT, PIN, checked
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

RAW = OUT / "alternative-terms-nvc7v9lp"
RAW_PIN = "344c29c05996d6c76c0a94086163b01f7d5df410c7685d56cc52cd3ab472b142"
CHECKPOINT = ROOT / "staging/national-coverage/review-rk5tscty"
CONFIG = {
    "threads": 1,
    "memory_limit": "920MB",
    "max_temp_directory_size": "0GB",
    "preserve_insertion_order": False,
}


def reconcile(d):
    d.execute("""create temp table joined as
        select o.*,r.raw_cents,r.unknown,
           case when not coalesce(list_contains(r.raw_cents,o.cents),false) then 'unmatched'
                when r.unknown is distinct from 0 then 'conditional'
                when not coalesce(list_transform(o.amounts,lambda x:try_cast(round(x*100) as bigint))=r.raw_cents
                       and len(list_filter(o.amounts,lambda x:x>0 and isfinite(x)
                          and abs(x*100-round(x*100))<0.000001))=len(o.amounts),false) then 'projection discrepancy'
                when len(r.raw_cents)>1 then 'multiple observed amounts'
                else 'billing identity only' end status
        from observations o left join raw_scope r using(code,npi,org,pos)
        where not o.displayable""")
    require(
        d.execute("select count(*) from joined").fetchone()
        == d.execute(
            "select count(*) from observations where not displayable"
        ).fetchone(),
        "Scope multiplication",
    )


def panel(d, k, meta, receipt, out):
    obs = BASE / (k + "-observations.parquet")
    raw = RAW / (k + ".json")
    ref = meta["evidence"]
    folder = Path(ref["folder"])
    e = checked(folder / "evidence.json", ref["sha256"])
    require(e["sha256"] == meta["source"] and e["state"] == k[:2], "Origin mismatch")
    for name, src, pin in (
        ("observations", obs, meta["files"][obs.name]),
        ("evidence", folder / "evidence.parquet", e["files"]["evidence.parquet"]),
        (
            "aliases",
            folder / "identity_map.parquet",
            e["files"]["identity_map.parquet"],
        ),
    ):
        require(hashfile(src) == pin, "Projection drift")
        d.read_parquet(str(src)).create_view(name)
    require(hashfile(raw) == receipt["panels"][k]["sha"], "Raw scope mismatch")
    q = d.execute
    q(
        """create table raw_scope as
         select * from read_json(?,format='array',columns={
            code:'VARCHAR',npi:'VARCHAR',org:'VARCHAR',pos:'VARCHAR',raw_cents:'BIGINT[]',unknown:'BIGINT'})""",
        [str(raw)],
    )
    reconcile(d)
    q("create temp table eligible(code varchar,role varchar,pos varchar)")
    rules = [
        (code, role, place)
        for (code,) in q("select distinct code from joined").fetchall()
        for role, mod, places in wa.rules("CPT" if code.isdigit() else "HCPCS", code)
        if not mod
        for place in places
    ]
    if rules:
        d.executemany("insert into eligible values(?,?,?)", rules)
    q(
        """create temp table anchors as select distinct e.plan_id,e.county,a.provider,a.city,e.role,
            e.code,e.cents,e.service_codes original_places,a.org,e.npi,e.as_of,e.snapshot,
            e.review,e.network_labels,e.expires,e.provider_group_id,e.rate_group_id
       from evidence e join aliases a using(county,provider_id)
       where e.source_sha=? and e.network=? and e.billing_class='professional'
       and e.negotiated_type='negotiated' and e.negotiation_arrangement='ffs' and e.modifiers=''
       and e.setting='outpatient'""",
        [meta["source"], e["network"]],
    )
    q(
        """create temp table links as
       select j.*,a.* exclude(plan_id,county,provider,city,role,code,cents,original_places,org,npi),
          e.pos is not null role_place,? panel,? state,? network,? source_sha,
          false patient_estimate,'product inference' plan_scope,'historical' time_scope,
          'unverified' service_site
       from joined j left join anchors a using(plan_id,county,provider,city,role,code,cents,original_places,org,npi)
       left join (select distinct * from eligible) e using(code,role,pos)""",
        [k, k[:2], meta["network"], meta["source"]],
    )
    file = out / (k + ".parquet")
    q(
        "copy (select * from links order by county,plan_id,code) to ? (format parquet,compression zstd)",
        [str(file)],
    )
    stats = q("""select status,count(*),count(*) filter(where role_place),count(*) filter(where snapshot is null)
            from links group by 1""").fetchall()
    return {
        "sha": hashfile(file),
        "raw": receipt["proof"],
        "source": meta["source"],
        "url": e["url"],
        "network": meta["network"],
        "stats": stats,
        "original_links": q("select count(*) from joined").fetchone()[0],
    }


def build():
    meta = checked(BASE / "summary.json", PIN)
    audits = checked(RAW / "summary.json", RAW_PIN)
    with reservation(1_500_000_000):
        out = Path(
            tempfile.mkdtemp(prefix="alternative-index-", dir=data_directory(OUT))
        )
        print(out, flush=True)
    done = set()
    reports = {}
    for k, r in sorted(meta.items()):
        with reservation(1_500_000_000), duckdb.connect(config=CONFIG) as d:
            sha = r["source"]
            if sha not in done:
                require(
                    hashfile(RAW / (sha + ".jsonl")) == audits[sha]["proof"],
                    "Raw witness drift",
                )
                done.add(sha)
            reports[k] = panel(d, k, r, audits[sha], out)
            print(k, reports[k]["stats"], flush=True)
            (out / "progress.json").write_text(json.dumps(reports, indent=2))
    with reservation(1000000):
        (out / "report.json").write_text(json.dumps(reports, indent=2))
        print(hashfile(out / "report.json"))


if __name__ == "__main__":
    build()
