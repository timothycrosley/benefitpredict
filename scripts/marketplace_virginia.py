"""Plan-specific Virginia 2027 benefit and rate evidence, kept separate from intended carrier areas."""

import csv
import json
import re
import shutil
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import urlopen

import duckdb
import pdfplumber

from scripts import national_carriers as areas
from scripts import national_virginia as cf
from scripts.national_breadth import STAGE
from scripts.national_premiums import normalize
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

RAW = ROOT / "raw/parity20"
GUIDE = "https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/health-plan-documents/brochure/on-individual-family-plan-brochure-va-en-2027.pdf"
GUIDE_SHA = "afeab896f38725ee3053b5a81dadf259ae8bcf22f98e3aada900161e2d12ba24"
KP = "https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/health-plan-documents/summary-of-benefits/mas/va/individual-family/2027/"
SBCS = {
    "95185VA0530001": "5221df035301fb856e84fc4075921abc0442e158c6a34a5044abe6d572880a5b",
    "95185VA0530006": "498d6aae5ce14eb3b162d6209308c00f1be7f2ea436746f25dad0acd4c6958f0",
    "95185VA0530009": "f3dfcedbd5df624e4fa6287c24d8d492c48fd5f2d163789d30aa261ec7c16e99",
    "95185VA0530013": "359d2b0280848eab8dfe890c50f689b78d9afcfd942459035e83b6d3228b9d9b",
    "95185VA0530014": "7b3bc0e964eda0fb78335b1d11d3bdb9b215200212ca8c448d9baa31b2da618f",
    "95185VA0530015": "ed6136d02d5164625db8f01b207943194a4ae2d8bd1169b5c005e35ac35ed8db",
    "95185VA0530016": "1e03baf56e57081ac5b001c578613f1ca51c2a2f5696c5f316d65b9d84f7cfb8",
    "95185VA0530017": "3a78ef30ba13b29395ee4850cf421c95b7b15cd2946ce177946be2cd106a2f62",
    "95185VA0530018": "c367b87505f25846edd689a0634646d6ddcc31166fc1261cc39dc4384b11f63e",
    "95185VA0530019": "d1af55ff91b8d9905b1a42e3b2dfb3da8df8e094498c7b77b0fe19be15603849",
    "95185VA0530020": "cb174600097c11f4e4ab96fd70f72d83571305dae3bf354f30e321b0e5b310ef",
    "95185VA0530024": "1fe9fca0884aab791e8ba3499a81aff406f430d706f6191a03a8349d87b177e2",
    "95185VA0530025": "80697ca0d5062611bdaa664bb6c32c96aec1edefd3dca3b91734788eb0101a74",
}
FILINGS = Path("build/parity20/filings-2027.csv")
STANDARDS = Path("site/us/standards/VA2027.json")
CF_HASH = "007ea77d6ab6bfa30173ede2b7aae164ad6f735bdacf37ece88cd3aa4ecc460e"
CF_GUIDE = "d944fc39f2d12f16a87e02b791f9060f192cc3f789ebca4e373c92d3ddc18aa1"
CF_CHART = "8d6971b569a490a59e59845860d1fcec79541f08223e4c8bfa082ab3a1495b1c"
ISSUERS = {
    "10207": "CareFirst BlueChoice",
    "40308": "Group Hospitalization and Medical Services",
    "95185": "Kaiser Foundation Health Plan of the Mid-Atlantic States",
    "20507": "Sentara Health Plans",
    "24251": "Optimum Choice",
    "25922": "Oscar Health Insurance Company",
    "88380": "HealthKeepers",
}
LABELS = (
    "Primary care visit",
    "Specialist visit",
    "Preventive care",
    "Diagnostic test",
    "Imaging",
    "Generic drugs",
    "Preferred brand",
    "Non-preferred drugs",
    "Specialty drugs",
    "Facility fee (e.g., ambulatory",
    "Physician/surgeon fees",
    "Emergency room",
    "Emergency medical",
    "Urgent care",
    "Facility fee (e.g., hospital",
    "Physician/surgeon fee",
    "Outpatient services",
    "Inpatient services",
    "Office visits",
    "Childbirth/delivery professional",
    "Childbirth/delivery facility",
    "Home health",
    "Rehabilitation",
    "Habilitation",
    "Skilled nursing",
    "Durable medical",
    "Hospice",
    "Children's eye",
    "Children's glasses",
    "Children's dental",
)
SERVICES = (
    "primary",
    "specialist",
    "preventive",
    "diagnostic",
    "imaging",
    "generic",
    "preferred",
    "nonpreferred",
    "specialty",
    "outpatient_facility",
    "outpatient_physician",
    "emergency_room",
    "emergency_transport",
    "urgent",
    "inpatient_facility",
    "inpatient_physician",
    "mental_health_outpatient",
    "mental_health_inpatient",
    "maternity_office",
    "maternity_professional",
    "maternity_facility",
    "home_health",
    "rehab",
    "habilitation",
    "skilled_nursing",
    "dme",
    "hospice",
    "child_eye",
    "child_glasses",
    "child_dental",
)


def acquire(path, url, sha):
    if not path.exists():
        time.sleep(1)
        with tempfile.TemporaryDirectory(dir=path.parent) as folder:
            temp = Path(folder) / "download"
            with urlopen(url, timeout=30) as response:
                temp.write_bytes(response.read(15_000_001))
            require(
                temp.stat().st_size <= 15_000_000 and hashfile(temp) == sha,
                "Review changed document " + url,
            )
            temp.rename(path)
    require(hashfile(path) == sha, "Source drift " + path.name)
    return path


def pdf(path):
    return subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)


def summarize(value):
    return " ".join(value.split())


def pair(text):
    if text in ("$0", "None/None"):
        return (0, 0)
    match = re.fullmatch(
        r"\$([0-9,]+)(?: Individual )?/ ?\$([0-9,]+)(?: Family)?", text
    )
    require(match is not None, "Unexpected individual/family limits")
    return tuple(int(v.replace(",", "")) for v in match.groups())


def guide_plans(path):
    names = {}
    with pdfplumber.open(path, pages=range(13, 18)) as doc:
        for page in doc.pages:
            table = max(page.extract_tables(), key=len)
            require(
                len(table) == 31 and table[0][0] == "Benefit highlights",
                "Review column layout",
            )
            for i, cell in enumerate(table[0][1:], 1):
                if not cell.startswith("KP E\n"):
                    continue
                name = summarize(cell[5:]).replace("/ ", "/").removesuffix("††")
                # A shared column can include the off-exchange version.
                name = (
                    "KP VA " + name.split("KP VA ")[1].strip()
                    if name.startswith("KP VA ")
                    else name
                )
                if name == "KP MD Gold 0 Ded/150 RxDed/Vision":
                    require(page.page_number == 17, "Unexpected MD entry")
                    continue
                require(
                    name.startswith("KP VA ") and name not in names,
                    "Unexpected Virginia guide plan",
                )
                names[name] = (pair(table[2][i]), pair(table[3][i]))
    require(len(names) == 12, "Check enrollment guide")
    return names


def summary(path, name):
    lines = pdf(path).splitlines()
    require(
        "01/01/2027" in lines[0]
        and summarize(lines[1]).startswith(": " + name + " Coverage for:")
        and lines[1]
        .strip()
        .endswith("Plan Type: HDHP" if "/HSA" in name else "Plan Type: HMO"),
        "Wrong SBC period or plan",
    )
    values = {}
    with pdfplumber.open(path, pages=range(1, 5)) as doc:
        details, *pages = [max(p.extract_tables(), key=len) for p in doc.pages]
        require(
            len(details) == 8
            and "overall" in details[1][0]
            and "out-of-pocket" in details[4][0],
            "SBC limits",
        )
        ded = pair(summarize(details[1][1]))
        maximum = pair(summarize(details[4][1]))
        require(str(ded[0]) + " Ded" in name, "Plan deductible mismatch")
        require(
            ("500 RxDed" in name) == ("$500" in details[3][1]),
            "Drug deductible mismatch",
        )
        for page, table in enumerate(pages, 2):
            require(
                "Plan Provider" in table[0][2] and "Non-Plan Provider" in table[0][3],
                "Review SBC headers",
            )
            for row in table[1:]:
                service = SERVICES[len(values)]
                require(
                    len(row) == 5
                    and summarize(row[1]).startswith(LABELS[len(values)])
                    and row[2],
                    "Unexpected service order",
                )
                if service == "child_dental":
                    continue
                values[service] = {
                    "in_network": summarize(row[2]),
                    "out_of_network": summarize(row[3]),
                    "limitations": summarize(row[4]),
                    "page": page,
                }
    require(len(values) == 29, "Missing medical services")
    return {
        "ded": ded,
        "max": maximum,
        "benefits": values,
        "other_deductibles": summarize(details[3][1]),
        "referral": summarize(details[7][1]),
        "variant": "01",
        "cost_basis": "after deductible if applicable unless exempted in the summary",
    }


def carefirst(filings, rates, designs):
    plans = {}
    for pid, row in filings.items():
        prefix = pid[:5]
        if prefix not in {"10207", "40308"}:
            continue
        network = "BlueChoice HMO" if prefix == "10207" else "BluePreferred PPO"
        matches = [
            d
            for d in designs["plans"]
            if row["name"].startswith(d["name"] + " Med Ded")
            and d["network"] == network
        ]
        require(len(matches) == 1, "No unique design " + pid)
        design = matches[0]
        require(
            (row["metal"] == "Silver") == ("Silver" in design["name"]), "Metal mismatch"
        )
        record = {"design": design, "variant": "standard", "monthly_cents": None}
        col = design.get("column")
        if col is not None:
            require(
                row["metal"] != "Silver" and col not in (3, 4, 5, 6), "Silver rate hold"
            )
            require(
                rates[col] == designs["bands"][str(col)] and len(rates[col]) == 51,
                "Age band mismatch",
            )
            record["monthly_cents"] = rates[col]
        plans[pid] = record
    require(
        len(plans) == len({p["design"]["name"] for p in plans.values()}),
        "Ambiguous design reuse",
    )
    return plans


def kaiser_postal(text):
    rows = text.split("\f")[20]
    require(
        "Portions of ZIP code not in service area: 20135, 22960, and 23117" in rows,
        "Review partial ZIPs",
    )
    zips = set()
    for lo, hi in re.findall(
        r"\b(2\d{4})(?:–(\d\d))?", rows.split("Portions of ZIP code")[0]
    ):
        end = int(lo[:3] + hi) if hi else int(lo)
        require(end >= int(lo), "ZIP ordering")
        zips.update(map(str, range(int(lo), end + 1)))
    require(len(zips) > 200, "Incomplete ZIP list")
    return zips


def build():
    with (
        reservation(100_000_000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "1GB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        raw = data_directory(root / "raw/national-coverage/va2027")
        out = Path(
            tempfile.mkdtemp(
                prefix="va2027-", dir=data_directory(root / "staging/national-coverage")
            )
        )
        print(out, flush=True)
        with FILINGS.open() as f:
            filings = {
                r["hios_id"]: r
                for r in csv.DictReader(f)
                if r["state"] == "VA" and r["year"] == "2027"
            }
        require(
            len(filings) == 85 and {p[:5] for p in filings} == set(ISSUERS),
            "Review filing universe",
        )
        guide = acquire(raw / "kp.pdf", GUIDE, GUIDE_SHA)
        names = guide_plans(guide)
        zips = kaiser_postal(pdf(guide))
        counties = json.loads(Path("site/us/data/VA.json").read_bytes())
        scc = RAW / "filing-c64fedcfdff7c6cb"
        require(hashfile(scc) == areas.VA_DIGEST, "SCC drift")
        with tempfile.TemporaryDirectory(dir=raw) as temp:
            shutil.copyfile(scc, Path(temp) / "virginia.pdf")
            intended = areas.virginia(
                Path(temp),
                {normalize(data[0]): code for code, data in counties.items()},
            )
        footprints = []
        for county, carriers in intended.items():
            for carrier in carriers:
                (issuer,) = [
                    code for code, label in ISSUERS.items() if carrier["name"] == label
                ]
                limits = carrier.get("zips", [])
                if issuer == "95185":
                    require(set(limits) <= zips, "ZIP disagreement " + county)
                footprints.append((county, issuer, limits))
        require(
            hashfile(STANDARDS) == CF_HASH
            and hashfile(RAW / "virginia-f1bb037ff9df1eb2") == CF_CHART
            and hashfile(RAW / "virginia-3f1926caea230fd1") == CF_GUIDE,
            "CareFirst source drift",
        )
        rates = cf.read_rates(pdf(RAW / "virginia-3f1926caea230fd1"))
        designs = carefirst(filings, rates, json.loads(STANDARDS.read_bytes()))
        require(len(designs) == 12, "CareFirst crosswalk")
        for pid, doc_sha in SBCS.items():
            filename = pid + "-01-en-2027.pdf"
            path = acquire(raw / filename, KP + filename, doc_sha)
            name = filings[pid]["name"]
            summary_data = summary(path, name)
            if pid != "95185VA0530001":
                require(
                    names.pop(name) == (summary_data["ded"], summary_data["max"]),
                    "Guide and SBC conflict " + pid,
                )
            designs[pid] = dict(summary_data, source=KP + filename, sha256=doc_sha)
        require(not names and len(designs) == 25, "Unmatched SBC")
        (out / "benefits.json").write_text(json.dumps(designs, indent=2))
        (out / "kaiser-zips.json").write_text(
            json.dumps(
                {"in_guide": sorted(zips), "partial": ["20135", "22960", "23117"]},
                indent=2,
            )
        )
        q = db.execute
        q(
            "create table footprints(county varchar,issuer varchar,zip_limits varchar[],primary key(county,issuer))"
        )
        db.executemany("insert into footprints values(?,?,?)", footprints)
        q(
            "create table plans(plan_id varchar primary key,issuer varchar,name varchar,carrier varchar,metal varchar,submission varchar,benefits boolean,monthly_cents integer[])"
        )
        db.executemany(
            "insert into plans values(?,?,?,?,?,?,?,?)",
            [
                (
                    pid,
                    pid[:5],
                    r["name"],
                    r["company"],
                    r["metal"],
                    r["submission"],
                    pid in designs,
                    designs.get(pid, {}).get("monthly_cents"),
                )
                for pid, r in filings.items()
            ],
        )
        prior = STAGE / "VA"
        require(
            hashfile(prior / "plans.parquet")
            == json.loads((prior / "data.json").read_bytes())["sha256"][
                "plans.parquet"
            ],
            "Historical drift",
        )
        db.read_parquet(str(prior / "plans.parquet")).create_view("previous")
        q("""create table candidates as select 'VA' as state,2027 as year,p.*,f.county,f.zip_limits,
         'intended issuer area only' as geography_evidence,false as premium_ready from plans p join footprints f using(issuer)
         semi join (from previous where year=2026) h using(county,plan_id)""")
        for table in ["plans", "footprints", "candidates"]:
            q(
                f"copy (from {table} order by all) to ? (compression zstd)",
                [str(out / (table + ".parquet"))],
            )
        counts = q("""select count(*) filings,countif(benefits) with_benefits,countif(monthly_cents is not null) with_carrier_rates,
            (select count(*) from footprints) carrier_areas,(select count(*) from candidates) review_pairs from plans""")
        result = dict(zip([c[0] for c in counts.description], counts.fetchall()[0]))
        print(result, flush=True)
        (out / "metadata.json").write_text(
            json.dumps(
                {
                    "private": True,
                    "excluded_evidence": [
                        "Kaiser brochure p17 MD entry conflicts with VA-specific 95185VA0530001 SBC",
                        "CareFirst Silver premiums differ on exchange",
                    ],
                    "retained_file_mtime_utc": {
                        p.name: datetime.fromtimestamp(
                            p.stat().st_mtime, UTC
                        ).isoformat()
                        for p in [
                            guide,
                            scc,
                            RAW / "virginia-f1bb037ff9df1eb2",
                            RAW / "virginia-3f1926caea230fd1",
                            *(raw / (pid + "-01-en-2027.pdf") for pid in SBCS),
                        ]
                    },
                    "counts": result,
                    "files": {p.name: hashfile(p) for p in out.iterdir()},
                    "inputs": {
                        areas.VA: areas.VA_DIGEST,
                        cf.GUIDE: CF_GUIDE,
                        cf.CHART: CF_CHART,
                        GUIDE: GUIDE_SHA,
                        str(FILINGS): hashfile(FILINGS),
                        str(STANDARDS): CF_HASH,
                        str(prior / "plans.parquet"): hashfile(prior / "plans.parquet"),
                        **{
                            KP + pid + "-01-en-2027.pdf": sha
                            for pid, sha in SBCS.items()
                        },
                    },
                    "monthly_cents_bands": ["0-14", *range(15, 64), "64+"],
                    "child_rating": "oldest three under age 21",
                    "eligibility": "Check individual and catastrophic eligibility separately",
                    "as_of_intent": "2026-09-14",
                    "verified_offerings": 0,
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    build()
