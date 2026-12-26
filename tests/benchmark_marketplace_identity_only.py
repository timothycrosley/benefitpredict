"""Private billing identity review of singleton Centene holds. No admissions."""

import json
import os
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_alternative_queue import COVERAGE, INDEX, PIN, checked
from scripts.marketplace_billing_bundle import _POS_LIST
from scripts.marketplace_pos_raw import BASE
from scripts.marketplace_pos_raw import PIN as POS_PIN
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

PANELS = {
    "MI": "98ebedfbd80740f8fb5aaa8639533e7c99d7866413091dae7bb06e328c71412c",
    "MO-sites": "80670322275162062ecfc346f66f4a6f2cf66f4bf28d460de3797e157555174d",
    "SC": "94dfe28dd7c096387590002f32b4c734a2c94f443833aa60605d9d9dd4e1062e",
}


def rows(d, sql):
    cur = d.execute(sql)
    fields = [c[0] for c in cur.description]
    return [dict(zip(fields, r, strict=True)) for r in cur.fetchall()]


def bind(d, view, f, pin):
    require(f.stat().st_size < 10_000_000 and hashfile(f) == pin, "Changed projection")
    d.read_parquet(str(f)).create_view(view, replace=True)


def prepare(d):
    summary = checked(COVERAGE / "summary.json", PIN)
    index = checked(INDEX / "report.json", summary["index"])
    pos = checked(BASE / "summary.json", POS_PIN)
    require(len(index) == 27, "Unexpected panel scope")
    bind(d, "services", COVERAGE / "services.parquet", summary["services"])
    q = d.execute
    q(
        """create temp table targets as from services where not covered and baseline is not null and uncertain_identity and not multi"""
    )
    require(
        q(
            "select count(*),count(distinct(plan_id,county,code)),count(distinct(plan_id,county)) from targets"
        ).fetchone()
        == (81, 81, 64),
        "Changed denominator",
    )
    networks = {r[0] for r in q("select distinct network from targets").fetchall()}
    require(
        {k for k, r in index.items() if r["network"] in networks} == PANELS.keys(),
        "Panel gap",
    )
    for section, k in enumerate(PANELS):
        data = index[k]
        ref = pos[k]["evidence"]
        e = checked(Path(ref["folder"]) / "evidence.json", ref["sha256"])
        require(
            e["network"] == data["network"] and e["sha256"] == data["source"],
            "Wrong panel",
        )
        src = Path(e["source"])
        proof = checked(src / "evidence.json", PANELS[k])
        require(proof["inputs"]["digest"] == data["source"], "Wrong projection")
        directory = Path(e["directory"])
        hdr = checked(directory / "evidence.json", e["directory_hash"])
        require(hdr["tier"] == "PREFERRED" and str(hdr["year"]) == "2027", "Wrong tier")
        if section == 0:
            common = e["directory_hash"]
            for table in ("memberships", "addresses"):
                f = directory / (table + ".parquet")
                bind(d, table, f, hdr["files"][f.name])
        else:
            require(e["directory_hash"] == common, "Changed shared directory")
        bind(d, "held", INDEX / (k + ".parquet"), data["sha"])
        for table in ("rates", "providers", "rate_providers"):
            f = src / (table + ".parquet")
            bind(d, table, f, proof["hashes"][f.name])
        q("""create or replace temp table h as
         select a.*,b.baseline,b.original from held a join targets b using(state,plan_id,county,network,code)
         where role_place and snapshot is not null and status='billing identity only'
         and unknown=0 and agrees and shared_label and raw_cents=[cents] and not displayable and not patient_estimate""")
        q("""create or replace temp table peer as
           select distinct npi,'t'||replace(tin,'-','') org,business_name,provider_group_id gid,tin_type
           from providers semi join h using(npi)""")
        q(
            """create or replace temp table pricing as
           select distinct npi,code,pos,org,business_name,tin_type,p.gid,l.rate_group_id,
             round(r.negotiated_rate*100) amount,service_codes,
             coalesce(regexp_full_match(service_codes,?) and r.setting in ('outpatient','both') and r.negotiation_arrangement='ffs' and r.negotiated_type='negotiated' and r.modifiers='' and tin_type='ein' and r.expiration_date='12/31/9999',false) ordinary
           from (select distinct npi,code,pos from h) t join peer p using(npi) join rate_providers l on l.provider_group_id=p.gid
           join rates r using(rate_group_id)
           where r.billing_code=t.code and r.billing_class='professional' and coalesce(r.modifiers,'')=''
            and (not coalesce(regexp_full_match(service_codes,?),false) or list_contains(string_split(service_codes,','),pos))""",
            [_POS_LIST, _POS_LIST],
        )
        q("""create or replace temp table checked as
          with loc as (
           select npi,plan_id,state,city,as_of,shard,street,suite,postal,accepting
           from addresses semi join h using(npi) join memberships using(plan_set)
          ), scoped as (
           select npi,code,pos,org,count(distinct amount) bill_values,bool_and(ordinary) bill_clear
           from pricing group by all
          ), broad as (
           select npi,code,pos,count(distinct org) npi_bills,count(distinct amount) npi_values,bool_and(ordinary) broad_clear
           from pricing group by all
          )
          select distinct h.state,h.plan_id,h.network,h.county,h.code,h.pos,h.role,h.provider,h.city,h.org,h.npi,h.cents,h.original_places,
            h.provider_group_id,h.rate_group_id,h.network_labels,h.snapshot,h.as_of,h.baseline,h.original,h.different_prices,
            h.source_sha,l.street,l.suite,l.postal,l.accepting,p.business_name,s.bill_values,s.bill_clear,b.npi_bills,b.npi_values,b.broad_clear
          from h left join loc l using(npi,plan_id,state,city,as_of)
          left join scoped s using(npi,code,pos,org) left join broad b using(npi,code,pos)
          left join pricing p on p.npi=h.npi and p.org=h.org and p.gid=h.provider_group_id
            and p.code=h.code and p.pos=h.pos and p.amount=h.cents and p.rate_group_id=h.rate_group_id""")
        if not section:
            q("create temp table audit as from checked")
        else:
            q("insert into audit from checked")
    require(
        q(
            "select count(distinct(plan_id,county,code)),count(distinct npi) from audit"
        ).fetchone()
        == (81, 8),
        "Witness mismatch",
    )
    return rows(d, "select * from audit order by all")


def run():
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with (
        reservation(2_000_000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "150MB",
                "max_temp_directory_size": "0GB",
                "preserve_insertion_order": False,
            }
        ) as d,
    ):
        records = prepare(d)
        stats = rows(
            d,
            """select county,code,count(distinct org) bills,count(distinct npi) npis,count(distinct cents) amounts,
            count(distinct street) streets,countif(business_name is null) missing,max(npi_bills) broad_bills,max(npi_values) broad_values,
            bool_and(broad_clear) broad_clear from audit group by all order by all""",
        )
        out = (
            Path(
                tempfile.mkdtemp(
                    prefix="identity-only-",
                    dir=data_directory(
                        root / "reports/national-coordination/integration"
                    ),
                )
            )
            / "checked.json"
        )
        out.write_text(
            json.dumps(
                {
                    "pins": PANELS,
                    "queue": PIN,
                    "pos": POS_PIN,
                    "stats": stats,
                    "witnesses": records,
                    "credit": 0,
                },
                default=str,
                indent=2,
            )
            + "\n"
        )
        print(out, hashfile(out), len(records), stats)


if __name__ == "__main__":
    run()


def rank():
    """Prioritize record-level follow-up. No general aliasing, tier or setting inference."""
    import csv
    import re
    from collections import defaultdict

    from scripts.marketplace_bcbstx_distance import name, street

    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(1_000_000) as root:
        base = root / "reports/national-coordination/integration"
        left = base / "identity-only-s0bg67pa/checked.json"
        right = base / "bft-dac-1njmo9wr/shared.csv"
        a = "cc72e911062fbe5f52b90a183f5817cf7b38bb887560c50aafa6810a229d2864"
        b = "9506e334b7e1f51e990b4afe855afa64c63123ae038f1696cde0422590ea0e10"
        require(hashfile(left) == a and hashfile(right) == b, "Witness drift")
        data = json.loads(left.read_bytes())["witnesses"]
        groups = defaultdict(list)
        with right.open(encoding="utf-8-sig") as f:
            for i, r in enumerate(csv.DictReader(f), 2):
                groups[r["NPI"]].append((i, r))
        result = []
        for i, h in enumerate(data):
            group = groups[h["npi"]]
            org = [
                (j, r)
                for j, r in group
                if name(r["Facility Name"]) == name(h["business_name"])
                and r["org_pac_id"].strip()
            ]
            office = [
                (j, r)
                for j, r in org
                if r["State"] == h["state"]
                and r["ZIP Code"][:5] == h["postal"]
                and street(r["City/Town"]) == street(h["city"])
                and street(r["adr_ln_1"]) == street(h["street"])
                and not r["ln_2_sprs"].strip()
                and r["adrs_id"].strip()
            ]
            matched = [
                (j, r) for j, r in office if street(r["adr_ln_2"]) == street(h["suite"])
            ]
            abbreviated = [
                (j, r)
                for j, r in office
                if re.sub("^STE ", "SUITE ", street(h["suite"]))
                == street(r["adr_ln_2"])
            ]
            usable = matched or abbreviated
            rank = (
                1
                if matched
                else 2
                if abbreviated
                else 3
                if h["npi_bills"] == 1
                else 4
                if h["npi_values"] == 1
                else 5
            )
            holds = [
                "multiple same-name billing IDs",
                "service capability and setting unconfirmed",
            ]
            if not usable:
                holds.append("no unsuppressed matching practice")
            if abbreviated and not matched:
                holds.append("suite abbreviation only")
            if h["accepting"] != "accepting":
                holds.append(h["accepting"])
            if len({r["adrs_id"] for _, r in org}) > 1:
                holds.append("multiple DAC locations")
            if h["npi_bills"] > 1:
                holds.append("multiple billing IDs for clinician")
            if h["npi_values"] > 1:
                holds.append("additional clinician price conflict")
            if h["different_prices"]:
                holds.append("amount disagreement across clinicians")
            result.append(
                {
                    "index": i,
                    "priority": rank,
                    "plan": h["plan_id"],
                    "county": h["county"],
                    "code": h["code"],
                    "dac_records": [j for j, r in usable],
                    "specialty": sorted({r["pri_spec"] for j, r in usable}),
                    "holds": holds,
                }
            )
        ranked = defaultdict(list)
        for row in result:
            ranked[row["plan"], row["county"], row["code"]].append(row)
        ordered = sorted(
            (min(x["priority"] for x in rr), key, rr) for key, rr in ranked.items()
        )
        require(
            len(ordered) == 81 and all(len(z) == 2 for _, _, z in ordered),
            "Denominator changed",
        )
        path = (
            Path(tempfile.mkdtemp(prefix="identity-only-rank-", dir=base))
            / "ranked.json"
        )
        path.write_text(
            json.dumps(
                {
                    "inputs": {str(left): a, str(right): b},
                    "priority_rows": ordered,
                    "credit": 0,
                },
                indent=2,
            )
            + "\n"
        )
        print(
            path,
            hashfile(path),
            [(i, sum(r == i for r, _, _ in ordered)) for i in range(1, 6)],
        )
