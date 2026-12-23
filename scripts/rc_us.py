"""Local network-first workplace prices for all 50 states and DC."""

import hashlib
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts.rc_december import ROOT as WA
from scripts.rc_december import read
from scripts.rc_providers import OPTIONS, check, connect, obj

ROOT = WA.parent / "us-workplace"
REG = Path("/mnt/benefitpredict/staging/national-providers-20261220/registry.parquet")
STATES = [
    "AL",
    "AK",
    "AZ",
    "AR",
    "CA",
    "CO",
    "CT",
    "DE",
    "DC",
    "FL",
    "GA",
    "HI",
    "ID",
    "IL",
    "IN",
    "IA",
    "KS",
    "KY",
    "LA",
    "ME",
    "MD",
    "MA",
    "MI",
    "MN",
    "MS",
    "MO",
    "MT",
    "NE",
    "NV",
    "NH",
    "NJ",
    "NM",
    "NY",
    "NC",
    "ND",
    "OH",
    "OK",
    "OR",
    "PA",
    "RI",
    "SC",
    "SD",
    "TN",
    "TX",
    "UT",
    "VT",
    "VA",
    "WA",
    "WV",
    "WI",
    "WY",
]
NETWORKS = {"Choice-Plus": 8, "Select-Plus": 657, "Core": 579}
CODES = [
    "99202",
    "99203",
    "99204",
    "99205",
    "99211",
    "99212",
    "99213",
    "99214",
    "99215",
    "99385",
    "99386",
    "99387",
    "99395",
    "99396",
    "99397",
    "90832",
    "90834",
    "90837",
    "90791",
    "97110",
    "97140",
    "97161",
    "97162",
    "97163",
    "98940",
    "98941",
    "80048",
    "80053",
    "80061",
    "83036",
    "84443",
    "85025",
    "81001",
    "87086",
    "87880",
    "36415",
    "93000",
    "71046",
    "73030",
    "73562",
    "73721",
    "72148",
    "70450",
    "74177",
    "77067",
    "76700",
    "76856",
    "76536",
    "45378",
    "45385",
    "66984",
    "29881",
    "27447",
    "27130",
    "59400",
    "59510",
    "99281",
    "99282",
    "99283",
    "99284",
    "99285",
]


def source(net):
    return f"2026-12-01_United-HealthCare-Services--Inc-_Third-Party-Administrator_{net}_{NETWORKS[net]}_in-network-rates.json.gz"


def ingest(net):
    check()
    name = source(net)
    audit = read(WA / "norm" / name / "audit.json")
    src = WA / "raw" / name
    dest = ROOT / net
    dest.mkdir(exist_ok=True)
    with src.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != audit["sha256"]:
            raise ValueError(name)
    args = [
        WA / "cargo/release/benefitpredict-ingest",
        "--npi-list",
        ROOT / "us.txt",
        "--codes",
        ",".join(CODES),
        "--expected-network",
        net,
        "--filter-network",
        "-i",
        src,
        "-o",
        dest,
    ]
    with (dest / "ingest.log").open("w") as log:
        subprocess.run(args, stderr=log, check=True)
    meta = read(dest / "meta.json")
    if meta["last_updated_on"] != "2026-12-01" or not meta["rate_rows"]:
        raise ValueError(net)
    (dest / "source.json").write_text(
        json.dumps(dict(**meta, sha256=audit["sha256"], filename=name, codes=CODES))
    )
    print(net, meta, flush=True)


def normalize():
    check()
    ROOT.mkdir(exist_ok=True)
    if ROOT.resolve() != ROOT:
        raise ValueError(ROOT)
    with connect() as db:
        db.execute(
            f"""copy (select distinct npi from '{REG}' where state in {tuple(STATES)} and regexp_full_match(npi,'[0-9]{{10}}') and county is not null) to '{ROOT}/us.txt' (format csv,header false)"""
        )
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(ingest, NETWORKS))


def rules(code):
    from scripts import wa_lookup as wa

    taxonomy = wa.web.WHO | wa.EXTRA
    if code.startswith("9928"):
        return [("23", ("207P",))]
    if code == "36415":
        return [("81,11", taxonomy["lab"])]
    if code.startswith("992"):
        return [
            (
                "11",
                taxonomy["primary"] + taxonomy["specialist"] + taxonomy["psychiatry"],
            )
        ]
    return [
        (",".join(places), taxonomy[role])
        for role, mode, places in wa.rules("CPT", code)
        if not mode
    ]


def extract(db, net):
    folder = ROOT / net
    record = read(folder / "source.json")
    if (
        record["filename"] != source(net)
        or record["codes"] != CODES
        or record["sha256"] != read(WA / "norm" / source(net) / "audit.json")["sha256"]
    ):
        raise ValueError(net)
    # Compile the small fixed list of taxonomy expressions once per query.
    allowed = " union all ".join(
        f"select tax,'{pattern}' as pattern from taxonomies where regexp_matches(tax,'{pattern}')"
        for (pattern,) in db.execute("select distinct pattern from rules").fetchall()
    )
    # Keep each reported amount. A custom site code is visibly separate from a matched POS.
    db.execute(f"""create or replace temp table local_providers as
      select distinct provider_group_id as pg,trim(business_name) as provider,state,county,
        upper(trim(city)) as city,postal,tax
      from '{folder}/providers.parquet' join '{REG}' using(npi)
      where state in {tuple(STATES)} and county is not null and length(trim(business_name))>=2
        and length(trim(city))>0 and regexp_full_match(postal,'[0-9]{{5}}')
        and upper(trim(business_name)) not in ('UNKNOWN','N/A','NONE','NOT PROVIDED','NULL')
        and regexp_matches(business_name,'[a-zA-Z]');
      create or replace temp table taxonomies as select distinct tax from local_providers;
      create or replace temp table allowed as {allowed};
      create or replace temp table rates as
        select distinct provider_group_id as pg,billing_code as code,
          trim(service_codes) as pos,round(negotiated_rate*100)::bigint as cents
        from '{folder}/rates.parquet' join '{folder}/rate_providers.parquet' using(rate_group_id)
        where billing_code_type='CPT' and lower(negotiated_type)='negotiated'
        and lower(billing_class)='professional' and modifiers='' and isfinite(negotiated_rate)
        and negotiated_rate>=0.2 and abs(negotiated_rate*100-round(negotiated_rate*100))<0.00001;
      copy (with matched as (
        select distinct pg,code,cents,if(pos='CSTM-00','CSTM-00',place) as setting,pattern
        from rates join rules using(code)
        where pos='CSTM-00' or list_contains(string_split(pos,','),place))
        select distinct state,county,provider,city,postal,code,setting,cents
        from matched join local_providers using(pg) join allowed using(tax,pattern)
        order by state,code,county,provider,city,postal,setting,cents)
      to '{folder}/filtered.parquet' {OPTIONS}""")
    print(
        net,
        db.execute(
            f"select count(*),count(distinct state),count(distinct code) from '{folder}/filtered.parquet'"
        ).fetchone(),
        flush=True,
    )


def package(db, state):
    out = ROOT / "candidate"
    hf = out / "hf" / state
    web = out / "web" / state
    hf.mkdir(parents=True, exist_ok=True)
    db.execute(f"""create or replace temp table local_rows as
        select * exclude(state) from filtered where state='{state}';
        create or replace temp table providers as
          select row_number() over(order by county,provider,city,postal)::int pid,*
          from (select distinct county,provider,city,postal from local_rows);
        copy (from providers order by pid) to '{hf}/providers.parquet' {OPTIONS};
        copy (select code,bit_or(bit_id)::utinyint mask,county,pid,setting,cents from local_rows
          join providers using(county,provider,city,postal) group by all
          order by code,mask,county,pid,setting,cents)
          to '{hf}/prices.parquet' {OPTIONS}""")
    providers = [
        list(r)
        for r in db.execute(
            f"select provider,city,postal,county from '{hf}/providers.parquet' order by pid"
        ).fetchall()
    ]
    obj(web / "providers.json.gz", providers)
    from itertools import groupby

    from scripts.rc_providers import stream

    catalog = {n: [] for n in NETWORKS}
    logical = physical = 0
    query = f"select code,pid,mask,setting,cents from '{hf}/prices.parquet' order by code,pid,mask,setting,cents"
    for code, chunk in groupby(stream(db, query), lambda row: row[0]):
        rows = []
        active = 0
        for _, pid, mask, setting, cents in chunk:
            if (
                not 1 <= pid <= len(providers)
                or not 0 < mask < 1 << len(NETWORKS)
                or cents < 20
            ):
                raise ValueError(state)
            rows.append([pid - 1, mask, setting, cents])
            active |= mask
            logical += mask.bit_count()
        physical += len(rows)
        obj(web / (code + ".json.gz"), rows)
        for i, net in enumerate(NETWORKS):
            if active & (1 << i):
                catalog[net].append(code)
    # Expand the masks and compare back to independently scoped source records.
    mismatch = db.execute(f"""with expanded as (
        select county,provider,city,postal,code,setting,cents,bit_id
        from '{hf}/prices.parquet' join '{hf}/providers.parquet' using(pid,county)
        join bits on (mask & bit_id)!=0)
        select count(*) from (from local_rows except all from expanded)""").fetchone()[
        0
    ]
    if (
        mismatch
        or logical != db.execute("select count(*) from local_rows").fetchone()[0]
    ):
        raise ValueError(state)
    return catalog, {
        "providers": len(providers),
        "physical": physical,
        "logical": logical,
    }


def build():
    check()
    with connect() as db:
        db.execute("create table rules(code varchar,place varchar,pattern varchar)")
        db.executemany(
            "insert into rules values (?,?,?)",
            [
                (code, place, "(^| )(" + "|".join(prefixes) + ")")
                for code in CODES
                for places, prefixes in rules(code)
                for place in places.split(",")
            ],
        )
        for net in NETWORKS:
            extract(db, net)
        db.execute(
            "create table bits(bit_id int,network varchar,filename varchar,sha256 varchar)"
        )
        db.executemany(
            "insert into bits values (?,?,?,?)",
            [
                (1 << i, net, source(net), read(ROOT / net / "source.json")["sha256"])
                for i, net in enumerate(NETWORKS)
            ],
        )
        db.execute(
            "create table filtered as "
            + " union all ".join(
                f"select *,{1 << i} as bit_id from '{ROOT / net}/filtered.parquet'"
                for i, net in enumerate(NETWORKS)
            )
        )
        states = {}
        audit = {}
        out = ROOT / "candidate"
        for state in STATES:
            states[state], audit[state] = package(db, state)
            print(state, audit[state], flush=True)
        db.execute(
            f"copy (from bits order by bit_id) to '{out}/hf/networks.parquet' {OPTIONS}"
        )
        obj(
            out / "web/index.json.gz",
            {"date": "2026-12-01", "networks": list(NETWORKS), "states": states},
        )
        report = {"states": audit}
        for key in ("hf", "web"):
            sizes = [p.stat().st_size for p in (out / key).rglob("*") if p.is_file()]
            report[key] = {
                "bytes": sum(sizes),
                "objects": len(sizes),
                "largest": max(sizes),
            }
        (out / "report.json").write_text(json.dumps(report, indent=2))
        print(report["hf"], report["web"])


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["normalize", "build"])
    if parser.parse_args().action == "normalize":
        normalize()
    else:
        build()
