"""Private Sentara dual-network roster veto and selected fee scope projection."""

import hashlib
import json
import os
from compression import zstd

import duckdb

from scripts.discovery_va_sentara_consumer import HERE, ROOT, digest, require

INDEX = "aa160f0e76629b1f3af54a25f2cfab2afbd4aa5e1e8916793f125f62f90b2aae"
BASE = "https://mrfproddestinationdata.blob.core.windows.net/sentara-mrf-output/2026-12-01_Sentara"
PINS = {
    "HMO1X": (
        "0076e4fe4c81491ddebfe41fd49c5d89c0e9169add6779194661bf7f68160688",
        "d65472cd028e76212a62ba596deaf111351370c8d772a40621a029425fc032bd",
        "b0891ad467fa7f588692ca2a57e69517f7b1e64f2cfc92525836747dd70f727c",
    ),
    "O1XHMO": (
        "d2061a6f4e9b315e3da7250f2ea04c96615aa62ed2cd28ab75ad0bb9fba00dc2",
        "63117fd98bc4c0364cc5bb7bb193ed7a813901060e94c22dfa49c2916ebb9494",
        "e2809a87fff2d62ff0f342b9b9f8ca1dd9e6c066803d9526b28d15fcc0d8e363",
    ),
}
CONFIG = {
    "threads": 1,
    "memory_limit": "500MB",
    "temp_directory": "",
    "preserve_insertion_order": False,
}
CODES = [
    "99282",
    "99283",
    "99284",
    "99285",
    "S9083",
    "99406",
    "G0108",
    "97161",
    "97140",
    "97110",
    "99395",
    "69210",
    "12001",
]


def routes():
    p = HERE / "review.json"
    require(
        digest(p) == "0157ef641a41162a26a7dff7252716822a0f03c7250a2cd4a6291dfa0f397c05",
        "Roster changed",
    )
    plans = json.loads(p.read_bytes())["plans"]
    with zstd.open(ROOT / "archive/blobs/aa" / (INDEX + ".json.zst"), "rb") as f:
        raw = f.read(20000000)
    require(hashlib.sha256(raw).hexdigest() == INDEX, "Index changed")
    out = {}
    for j, s in enumerate(json.loads(raw)["reporting_structure"]):
        for r in s["reporting_plans"]:
            pid = r.get("plan_id")
            if pid not in plans:
                continue
            urls = {
                BASE + "-Health-Plans_" + key + "_in-network-rates.zip": key
                for key in PINS
            }
            labels = sorted(urls[x["location"]] for x in s["in_network_files"])
            require(
                r["plan_id_type"] == "hios"
                and r["plan_market_type"] == "individual"
                and labels in (["HMO1X"], ["HMO1X", "O1XHMO"]),
                "Plan change",
            )
            out.setdefault(pid, []).append(
                {"structure": j, "title": r["plan_name"], "files": labels}
            )
    require(
        sum(len(v) for v in out.values()) == 18
        and sum(len(v) == 1 for v in out.values()) == 7
        and all(sum("O1XHMO" in a["files"] for a in v) == 1 for v in out.values()),
        "Review duplicate titles",
    )
    require(len(out) == len(plans) == 12, "Plan coverage")
    return out


def setup(db):
    for j, (sha, h1, h2) in enumerate(PINS.values()):
        d = ROOT / "normalized/national-20261220" / sha
        p = d / "providers.parquet"
        c = ROOT / "compact/national-practices-20261220-both/VA" / (sha + ".parquet")
        require(digest(p) == h1 and digest(c) == h2, "Source drift")
        db.read_parquet(str(p)).create_view("p" + str(j))
        db.read_parquet(str(c)).create_view("c" + str(j))
    require(
        db.execute("select count(*) from p0 anti join p1 using(npi,tin)").fetchone()
        == (0,),
        "Roster drift",
    )
    db.execute("""create temp table eligible as with pairs as (
          select distinct tin,npi from p1 anti join p0 using(tin))
        select tin,count(*) people from pairs group by tin
        having bool_and(npi not in (select distinct npi from p0))""")
    db.execute("""create temp table candidates as select * from c1 join eligible on org='t'||tin
         where regexp_full_match(org,'t[0-9]{9}')""")
    db.execute(
        """create temp table limited as select distinct tin,npi from p1 semi join candidates using(tin)"""
    )
    db.execute("""create temp table locations as select distinct p1.provider_group_id,l.tin,l.npi,p1.tin<>l.tin other
      from p1 join limited l using(npi)""")
    return d


def run(db):
    mapping = routes()
    d = setup(db)
    db.execute(
        """create temp table terms as select * from read_parquet(?)
      where billing_code in (select unnest(?))""",
        [str(d / "rates.parquet"), CODES],
    )
    db.execute(
        """create temp table pairs as select * from read_parquet(?)
        semi join terms using(rate_group_id)""",
        [str(d / "rate_providers.parquet")],
    )
    report = {
        "roster": mapping,
        "index": BASE + "-INN_index.json",
        "index_sha": INDEX,
        "pins": PINS,
        "limits": "Index plan IDs also listed in the 2027 formulary. Fee screens only. No participation, setting, effective dates, biller identity or eligibility established. Compact conflicts indicate alternative rows before full terms.",
    }
    for key, sql in {
        "shared": "select count(distinct npi),count(distinct tin),count(distinct(npi,tin)) from p0",
        "different": "select count(distinct(org,code,county,role,modifier,basis)) from c0 join c1 using(org,code,county,role,modifier,basis) where c0.cents<>c1.cents",
        "exclusive": "select count(*),count(distinct org),count(distinct county) from candidates",
        "scope": """select billing_code,billing_code_type,billing_class,negotiated_type,coalesce(modifiers,'')='',count(distinct provider_group_id), count(distinct rate_group_id) from pairs join terms using(rate_group_id) group by all order by all""",
        "links": """select distinct l.npi,l.other,provider_group_id,t.* from locations l join pairs using(provider_group_id)
           join terms t using(rate_group_id) order by all""",
        "selected": """select distinct l.npi,c.code,c.county,c.cents,c.role,c.basis,c.modifier,c.people
         from candidates c join limited l using(tin) where code in (select billing_code from terms) order by all""",
    }.items():
        cur = db.execute(sql)
        report[key] = {
            "columns": [x[0] for x in cur.description],
            "rows": cur.fetchall(),
        }
    return report


if __name__ == "__main__":
    os.umask(0o077)
    with duckdb.connect(config=CONFIG) as db:
        out = run(db)
    p = HERE / "fees.json"
    with p.open("x") as f:
        json.dump(out, f, sort_keys=True)
    print(
        digest(p),
        out["exclusive"],
        out["different"],
        len(out["links"]["rows"]),
        len(out["selected"]["rows"]),
    )
