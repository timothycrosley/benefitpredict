"""Private 2027 Connecticut exchange roster. Keep benchmark age cells separate."""

import csv
import io
import json
import tempfile
from collections import Counter
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.national_ct import FILES
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

URR = ROOT / "raw/parity20/urr2027.zip"
URR_URL = "https://www.cms.gov/files/zip/urr-puf-2027.zip"
URR_SHA = "4ede85770aad3f85ceb3c1b038a37dc994f4c80e1ec8a27f2425ca304c79ba94"
FILINGS = Path("build/parity20/filings-2027.csv")
STANDARDS = Path("site/us/standards/CT2027.json")
STANDARDS_SHA = "d9c820789366ef51899177e7669dff804a614ad0b43b351a768daa24c874dec3"
REPORT, REPORT_SHA = FILES["report"]
CBI_URL = "https://www.connecticare.com/plans/individuals-and-families/access?segid=SEGA1000161"
# Access Health CT, consumer impact report pp. 6, 8 and 52. All 22
# individual exchange plans are statewide. Explicit counties, age 21 gross cents.
AREAS = {
    "09001": ("Fairfield", 84371),
    "09003": ("Hartford", 72095),
    "09005": ("Litchfield", 77951),
    "09007": ("Middlesex", 77896),
    "09009": ("New Haven", 77896),
    "09011": ("New London", 77951),
    "09013": ("Tolland", 77951),
    "09015": ("Windham", 77951),
}
EXPECTED = {
    "86545": {"Catastrophic": 1, "Bronze": 6, "Silver": 1, "Gold": 3},
    "76962": {"Bronze": 6, "Silver": 1, "Gold": 4},
}
STANDARD = {
    "86545CT1330001": ("Silver PPO Standard Pathway", "Silver"),
    "86545CT1330002": ("Bronze PPO Standard Pathway", "Bronze"),
    "86545CT1330003": ("Gold PPO Standard Pathway", "Gold"),
    "86545CT1330005": ("Bronze PPO Standard Lite Pathway", "Bronze Lite"),
    "86545CT1330009": ("Bronze PPO Standard HDHP Pathway", "Bronze HDHP"),
    "76962CT0010001": ("Choice Bronze Standard POS", "Bronze"),
    "76962CT0010005": ("Choice Silver Standard POS", "Silver"),
    "76962CT0010006": ("Choice Gold Standard POS", "Gold"),
    "76962CT0010011": ("Choice Bronze Standard POS HSA", "Bronze HDHP"),
    "76962CT0010029": ("Choice Bronze Standard Lite", "Bronze Lite"),
}
# Exact 2027 ConnectiCare carrier headings, including Choice vs Value.
ALTERNATIVES = {
    "76962CT0070002": "Choice Gold Alternative POS with Dental and Vision",
    "76962CT0120005": "Choice Gold Alternative EPO with Dental and Vision",
    "76962CT0140001": "Choice Gold Alternative POS",
    "76962CT0070004": "Choice Bronze Alternative POS with Dental and Vision",
    "76962CT0130001": "Choice Bronze Alternative EPO",
    "76962CT0130002": "Value Bronze Alternative EPO",
}


# Reviewed at the carrier's Access Plans index. Base SBCs explicitly list
# -00,01 and coverage from 01/01/2027 to 12/31/2027.
SBC_PREFIX = "https://www.connecticare.com/en/-/media/Project/PWS/Microsites/ConnectiCare/PDFs/Members/Ct/2027/EN/CT27SBCE_"
SBC = {
    "76962CT0130001": "B54",
    "76962CT0010001": "B51",
    "76962CT0010029": "B53",
    "76962CT0070004": "B54DV",
    "76962CT0010011": "B55",
    "76962CT0120005": "G54DV",
    "76962CT0140001": "G53",
    "76962CT0070002": "G53DV",
    "76962CT0010006": "G51",
    "76962CT0010005": "S51",
    "76962CT0130002": "B56",
}
PERCENT = "20% after deductible"
REVIEWED = {
    "B51": ([8000, 16000], [12000, 24000], ["$60", "$120", "$120"]),
    "B53": ([8000, 16000], [12000, 24000], [PERCENT] * 3),
    "B55": ([6500, 13000], [8500, 17000], [PERCENT] * 3),
    "G51": ([2000, 4000], [8500, 17000], ["$30", "$60", "$70"]),
    "S51": ([5500, 11000], [10550, 21100], ["$48", "$80", "$100"]),
}


def confirm_sbc(pid, b):
    slug = SBC[pid]
    if slug in REVIEWED:
        ded, maximum, copays = REVIEWED[slug]
        design = b["design"]
        require(
            design["family"]["ded"][0] == ded
            and design["family"]["max"][0] == maximum
            and [
                design["benefits"][k]
                for k in ("Primary care", "Specialist", "Urgent care")
            ]
            == copays,
            "SBC and standard design conflict",
        )
    return {
        "url": SBC_PREFIX + slug + "_0.pdf",
        "id": pid + "-00,01",
        "period": "2027",
        "method": "manual web review",
        "sha256": None,
    }


def alternative_terms(pid, name, metal):
    require(
        ALTERNATIVES.get(pid) == name
        and metal in ("Gold", "Bronze")
        and " " + metal + " " in name,
        "Unmatched alternative",
    )
    gold = metal == "Gold"
    return {
        "name": name,
        "source": CBI_URL,
        "scope": "partial, in-network only, copays_usd exempt from deductible",
        "deductible_usd": {
            "individual": 2000 if gold else 7000,
            "family": 4000 if gold else 14000,
        },
        "out_of_pocket_maximum_usd": {
            "individual": 8000 if gold else 11000,
            "family": 16000 if gold else 22000,
        },
        "after_deductible_copays_usd": {} if gold else {"specialist": 80},
        "copays_usd": {
            "primary": 25 if gold else 60,
            "mental_health_office": 25 if gold else 60,
            "urgent": 60 if gold else 100,
            **({"specialist": 50} if gold else {}),
        },
    }


def check_areas(counties, standards):
    require(
        set(counties) == set(AREAS) == set(standards), "Use traditional counties only"
    )
    for code, (name, cents) in AREAS.items():
        require(
            counties[code][:2] == [name + " County", str((int(code[-3:]) + 1) // 2)]
            and Decimal(str(standards[code]["silver21"])) * 100 == cents,
            "County or age-21 mismatch",
        )


def review(plans):
    require(
        len(plans) == 22 and len({p["PLAN_ID"] for p in plans}) == 22,
        "Exchange plan count",
    )
    require(
        Counter(p["PLAN_CAT"] for p in plans) == {"New": 14, "Renewing": 8},
        "Renewal mix",
    )
    for code, expected in EXPECTED.items():
        require(
            Counter(p["METAL"] for p in plans if p["ISSUER_ID"] == code) == expected,
            "Carrier metal mismatch",
        )
    for p in plans:
        require(
            p["STATE"] == "CT"
            and p["MARKET"] == "Individual"
            and p["EXCHANGE"] == "Yes"
            and p["EFF_DT_PLAN"] == "01/01/2027"
            and p["PLAN_ID"].startswith(p["ISSUER_ID"] + "CT"),
            "Exchange mismatch",
        )


def records(standards):
    require(hashfile(URR) == URR_SHA, "CMS snapshot changed")
    with ZipFile(URR) as z:
        (name,) = [n for n in z.namelist() if n.startswith("PUF_WKSH2_")]
        with io.TextIOWrapper(z.open(name), encoding="cp1252") as stream:
            plans = [
                r
                for r in csv.DictReader(stream)
                if r["STATE"] == "CT"
                and r["MARKET"] == "Individual"
                and r["EXCHANGE"] == "Yes"
            ]
    review(plans)
    with FILINGS.open() as stream:
        other = {
            r["hios_id"]: r
            for r in csv.DictReader(stream)
            if r["state"] == "CT" and r["year"] == "2027"
        }
    require(set(other) == {p["PLAN_ID"] for p in plans}, "Filing drift")
    benefits = {}
    items = []
    for p in plans:
        pid = p["PLAN_ID"]
        name = p["PLAN_NAME"]
        metal = p["METAL"]
        row = other[pid]
        require(
            [name, metal, p["SUB_TRK_NUM"], p["COMPANY"]]
            == [row[k] for k in ["name", "metal", "submission", "company"]],
            "Plan mismatch",
        )
        if pid in STANDARD:
            expected, key = STANDARD[pid]
            require(name == expected and key.split()[0] == metal, "Standard mismatch")
            (base,) = [b for b in standards["plans"] if b["name"] == key]
            require(base["source"] == FILES[key][0], "Unexpected design source")
            benefits[pid] = {"design": base, "scope": "standard base design only"}
            if key == "Silver":
                benefits[pid]["conditional_csr"] = {
                    b["name"]: b
                    for b in standards["plans"]
                    if b["name"].startswith("Silver ")
                }
        if pid in ALTERNATIVES:
            benefits[pid] = alternative_terms(pid, name, metal)
        if pid.startswith("76962"):
            benefits[pid]["sbc"] = confirm_sbc(pid, benefits[pid])
        items.append(
            (
                pid,
                name,
                p["COMPANY"],
                metal,
                p["ISSUER_ID"],
                p["SUB_TRK_NUM"],
                pid in benefits,
                name.split()[0] if pid.startswith("76962") else "Pathway",
            )
        )
    require(set(benefits) == STANDARD.keys() | ALTERNATIVES.keys(), "Benefit crosswalk")
    return items, benefits


def build():
    require(hashfile(STANDARDS) == STANDARDS_SHA, "CT standards drift")
    standards = json.loads(STANDARDS.read_bytes())
    require(standards["source"] == REPORT, "Report provenance changed")
    check_areas(
        json.loads(Path("site/us/data/CT.json").read_bytes()), standards["counties"]
    )
    items, benefits = records(standards)
    with (
        reservation(25000000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "max_temp_directory_size": "0GB",
                "memory_limit": "1GB",
            }
        ) as db,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="ct2027-", dir=data_directory(root / "staging/national-coverage")
            )
        )
        print(out, flush=True)
        (out / "benefits.json").write_text(json.dumps(benefits, indent=2))
        q = db.execute
        q(
            "create table areas(county varchar primary key,county_name varchar,age21 integer)"
        )
        db.executemany(
            "insert into areas values(?,?,?)",
            [(code, name + " County", cost) for code, (name, cost) in AREAS.items()],
        )
        q(
            "create table inventory(plan_id varchar primary key,name varchar,carrier varchar,metal varchar,issuer varchar,submission varchar,benefits boolean,network_name varchar)"
        )
        db.executemany("insert into inventory values(?,?,?,?,?,?,?,?)", items)
        q(
            """create table plans as select 'CT' as state,2027 as year,county,county_name,i.*,name as filing_name,
         'unverified' as zip_restrictions, false as premium_ready,null::varchar as network,null::varchar as evidence,? as source_sha,? as map_sha
         from inventory i cross join areas""",
            [URR_SHA, REPORT_SHA],
        )
        q("""create table benchmark as select state,year,county,plan_id,21 as age,age21 as monthly_cents,map_sha as source_sha,52 as page
          from plans join areas using(county) where plan_id='76962CT0010005' and name='Choice Silver Standard POS' and metal='Silver'""")
        for table in ("plans", "benchmark"):
            q(
                f"copy (from {table} order by county,plan_id) to ? (compression zstd)",
                [str(out / (table + ".parquet"))],
            )
        cur = q("""select count(*) offerings,count(distinct plan_id) plans,count(distinct county) counties,countif(benefits) benefit_offerings,
          count(distinct plan_id) filter(benefits) benefit_plans,countif(premium_ready) premium_offerings,countif(network is not null) inferred_priced_offerings,
          (select count(*) from benchmark) age21_cells from plans""")
        counts = dict(zip([d[0] for d in cur.description], cur.fetchall()[0]))
        require(
            list(counts.values()) == [176, 22, 8, 128, 16, 0, 0, 8],
            "Aggregate mismatch",
        )
        print(counts)
        metadata = {
            "private": True,
            "counts": counts,
            "source_urls": {URR_URL: URR_SHA, **dict(FILES.values())},
            "hash_provenance": {
                "retained_source_verified": URR_URL,
                "previously_recorded": list(dict(FILES.values())),
                "web_only": "No source bytes hashed for CBI. File hashes verify derived local files only.",
            },
            "official_review": {
                "date": "2026-12-25",
                "statewide": REPORT + "#page=8",
                "benchmark": REPORT + "#page=52",
                "alternative_copays": CBI_URL,
                "sbc_index": "https://www.connecticare.com/resources/access-plans",
                "supplementary_attempts": {
                    "https://www.connecticare.com/en/-/media/Project/PWS/Microsites/ConnectiCare/PDFs/Members/Ct/2027/EN/CT27SOBE_B54_0.pdf": "unsupported format, HTML returned for direct PDF request"
                },
                "sbc_crosschecks": len(SBC),
                "retrieval": "Access Health CT report HTTP 403 on direct download. Official web text reviewed. Report hash from prior source manifest.",
                "cbi_retrieval": "Base page lacked plan data. Official plan page reviewed by web reader.",
            },
            "filings": hashfile(FILINGS),
            "standards": STANDARDS_SHA,
            "files": {p.name: hashfile(p) for p in out.iterdir()},
        }
        (out / "metadata.json").write_text(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    build()
