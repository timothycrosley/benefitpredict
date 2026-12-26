"""DOI exchange plan inventory with Health Connector county evidence for 2027."""

import csv
import hashlib
import io
import json
import re
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts import national_massachusetts as ma
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

RAW = ROOT / "raw/parity20"
CATALOG = Path("site/us/standards/MA2027.json")
CAT_SHA = "0a59e1cfc87d874624357589621fdd6536f66faeb89cca7a0d05c51164f06d51"
DIRECTORY_SHA = "2ae142c8459151464c363d476b673ea6cc28faa644688dfad0b9d872b9e75eb3"
FILINGS = Path("build/parity20/filings-2027.csv")
LEADS = {
    "wellsense": (
        "https://betterhealthconnector.com/wp-content/uploads/WellSense-Service-Area-Map-QHP-Clarity-Network.pdf",
        "4b28709cb07cf6595ba4df9945c62e965cf6e3bf80bd32f9417d3a1f197ead6e",
    ),
    "hne": (
        "https://betterhealthconnector.com/wp-content/uploads/HNE-2027-Service-Area-Map.pdf",
        "1bb596ca1877ae8ee59cca3fd3243d4ce38f9cc3432eb8e04b242b67b81f81fe",
    ),
}
MAPS = {
    "59763": (
        "https://betterhealthconnector.com/wp-content/uploads/Tufts-2027-QHP-Service-Map.pdf",
        "0c0cd8803b0fa001c0db9cb220751bc2e96d96d72d72534dc0dc022c3b54f423",
    ),
    "88806": (
        "https://betterhealthconnector.com/wp-content/uploads/Fallon-2027-Service-Area-Map.pdf",
        "573d959162a6cfed205072b275752099a2c10cb8c1a053768a281758dab3935b",
    ),
}
TUFTS = {
    "Barnstable",
    "Bristol",
    "Essex",
    "Franklin",
    "Hampden",
    "Hampshire",
    "Middlesex",
    "Norfolk",
    "Plymouth",
    "Suffolk",
    "Worcester",
}
FALLON = {"Hampden": "Holland only", "Middlesex": "partial", "Worcester": "partial"}
ISSUERS = ["42690", "82569", "88806", "36046", "34484", "41304", "59763"]
NETWORKS = {"59763": "Tufts Health Direct", "88806": "Community Care"}
CATASTROPHIC = {
    "88806MA0090059": (
        "Community Care Catastrophic",
        "Community Care Catastrophic Plan",
    ),
    "34484MA0660001": ("HNE Catastropic", "HNE Catastrophic"),
}


def map_source(url, sha, filename=None):
    path = ROOT / "raw/national-coverage/ma2027" / (filename or url.split("/")[-1])
    if not path.exists():
        data = subprocess.check_output(
            [
                "curl",
                "--fail",
                "--max-time",
                "20",
                "--max-filesize",
                "5000000",
                "-sS",
                url,
            ]
        )
        require(hashlib.sha256(data).hexdigest() == sha, "Review updated map " + url)
        with reservation(10_000_000):
            data_directory(path.parent)
            with tempfile.TemporaryDirectory(dir=path.parent) as temp:
                file = Path(temp) / "map"
                file.write_bytes(data)
                file.rename(path)
    require(hashfile(path) == sha, "Service map changed")
    return path


def validate(row, variant, issuer):
    pid, name, product, network, area = row[:5]
    require(
        re.fullmatch(issuer + r"MA\d{7}", pid) and product == pid[:10],
        "Wrong issuer or product",
    )
    require(
        re.fullmatch("MAN[0-9]{3}", network) and re.fullmatch("MAS[0-9]{3}", area),
        "Network or service area missing",
    )
    require(
        str(row[25]) in {"01/01/2027", "2027-01-01"}
        and str(row[26]) in {"", "12/31/2027", "2027-12-31"},
        "Wrong dates",
    )
    metal = row[8].removeprefix("Expanded ")
    require(
        row[11] in {"Both", "On the Exchange"}
        and ma.product_key(variant[1]) == ma.product_key(name)
        and variant[:4]
        == [pid + "-01", variant[1], row[8], "Standard " + metal + " On Exchange Plan"],
        "Exchange evidence mismatch",
    )
    if issuer in NETWORKS:
        require(
            (network, area) == ("MAN001", "MAS001") and NETWORKS[issuer] in name,
            "Unexpected network for map",
        )
    return metal


def geographies(issuer):
    if issuer == "59763":
        return {name: "unverified" for name in sorted(TUFTS)}
    if issuer == "88806":
        return FALLON
    return {}


def parse():
    from python_calamine import CalamineWorkbook

    paths = {hashfile(p): p for p in RAW.glob("massachusetts-*")}
    require(hashfile(CATALOG) == CAT_SHA, "Review benefit catalog")
    standard = json.loads(CATALOG.read_bytes())
    existing = {r["id"]: r for r in standard["individual"]}
    text = subprocess.check_output(
        ["pdftotext", "-layout", paths[DIRECTORY_SHA], "-"], text=True
    )
    catalog = ma.products(text)
    require(
        catalog == standard["catalog"]
        and "parts of Middlesex and Worcester counties, and one town in Hampden County (Holland)"
        in text,
        "Directory changed",
    )
    with FILINGS.open() as f:
        filings = {
            r["hios_id"]: r
            for r in csv.DictReader(f)
            if r["year"] == "2027" and r["state"] == "MA"
        }
    records = {}
    for idx, issuer in enumerate(ISSUERS):
        url, sha = ma.FILINGS[idx]
        book = CalamineWorkbook.from_path(str(paths[sha]))
        carrier = list(catalog)[idx]
        for sheet in book.sheet_names:
            if not sheet.startswith("Benefits Package "):
                continue
            rows = book.get_sheet_by_name(sheet).to_python()
            if rows[3][1] != "Individual":
                continue
            require(
                rows[0][0].startswith("2027 Plans & Benefits")
                and int(rows[1][1]) == int(issuer)
                and rows[2][1] == "MA"
                and rows[4][1] == "No",
                "Wrong filing",
            )
            costs = sheet.replace("Benefits Package", "Cost Share Variances")
            variants = book.get_sheet_by_name(costs).to_python()
            for row in rows[7:]:
                pid = row[0]
                if (
                    not re.fullmatch(r"\d{5}MA\d{7}", str(pid))
                    or row[11] == "Off the Exchange"
                ):
                    continue
                (base,) = [r for r in variants[3:] if r[0] == pid + "-01"]
                metal = validate(row, base, issuer)
                require(pid not in records, "Duplicate plan ID")
                benefit = existing.pop(base[0], None)
                if benefit:
                    require(
                        benefit["source"] == url
                        and benefit["sheet"] == costs
                        and benefit["metal"] == metal
                        and benefit["issuer"] == carrier,
                        "Benefit mismatch",
                    )
                else:
                    require(metal == "Catastrophic", "Missing plan")
                name = base[1]
                if pid in CATASTROPHIC:
                    before, name = CATASTROPHIC[pid]
                    require(before == row[1], "Catastrophic name changed")
                matches = [
                    (n, p)
                    for n, m, p in catalog[carrier]
                    if m == metal and ma.product_key(n) == ma.product_key(name)
                ]
                require(
                    len(matches) == 1 or pid == "36046MA0750264" and not matches,
                    "Ambiguous or absent directory entry " + pid,
                )
                filed = filings.get(pid, {})
                records[pid] = {
                    "plan_id": pid,
                    "issuer": issuer,
                    "carrier": carrier,
                    "name": matches[0][0] if matches else name,
                    "metal": metal,
                    "directory_page": matches[0][1] if matches else None,
                    "network_name": NETWORKS.get(issuer),
                    "network_id": row[3],
                    "area_id": row[4],
                    "formulary_id": row[5],
                    "plan_type": row[7],
                    "channel": row[11],
                    "template_name": row[1],
                    "variant": base[0],
                    "cost_sheet": costs,
                    "source_sha": sha,
                    "filing_name": filed.get("name"),
                    "submission": filed.get("submission"),
                    "benefits": bool(benefit),
                }
    require(
        len(records) == 47
        and not existing
        and len(records.keys() - filings.keys()) == 16,
        "Unexpected filing counts",
    )
    return records, standard["individual"], filings


UHC_URL = "https://www.mass.gov/doc/uhc-plan-and-benefit-template-3-for-2027/download"
UHC_SHA = "c056b8abf82f30d15f63c38e829ef83bf753c274a2eeb20d3f30a589a6a2c4cc"
BOARD_URL = "https://betterhealthconnector.com/wp-content/uploads/board_meetings/2026/09-10-26/Health-Connector-September-2026-Board-Presentation-091026.pdf"
BOARD_SHA = "9ca099b48905760e02550dd34a79ef8e7347cc7737f0a7efda91532165ab52a9"
WELL_URL = "https://www.wellsense.org/hubfs/Plans/MA_Clarity/2025/MA_Clarity_Service_Map.pdf?hsLang=en"
WELL_PAGE = (
    "https://www.wellsense.org/lp/individual-and-family-health-plans-in-massachusetts"
)
ZCTA_SHA = "3ed41278d637dc249e0323306f68be8a6c234e3090f4de88ef328dee71aeaaaf"
PUF_SHA = "17eff4b9002331ce73b8eca1d8c0dbd05bfc9fe4132eaf01f1c83df795782482"


def well_leads(zips, records):
    census = RAW / "zipcounty"
    puf = RAW / "massachusettssbepuf2026.zip"
    require(
        hashfile(census) == ZCTA_SHA and hashfile(puf) == PUF_SHA,
        "County inputs changed",
    )
    geo = defaultdict(set)
    eligible = set(zips)
    with census.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f, delimiter="|"):
            code = r["GEOID_ZCTA5_20"]
            if code in eligible and int(r["AREALAND_PART"]) > 0:
                geo[code].add(r["GEOID_COUNTY_20"])
    areas = {}
    with (
        ZipFile(puf) as z,
        io.TextIOWrapper(
            z.open("MAServiceAreas05052026.csv"), encoding="utf-8-sig"
        ) as f,
    ):
        for r in csv.DictReader(f):
            if (
                r["ISSUER ID"] == "82569"
                and r["MARKET COVERAGE"] == "Individual"
                and r["SERVICE AREA ID"] == "MAS001"
                and r["DENTAL PLAN ONLY"] == "No"
            ):
                county = r["COUNTY"][-5:]
                allowed = (
                    set(r["ZIP CODE"].split(", "))
                    if r["PARTIAL COUNTY"] == "true"
                    else eligible
                )
                joint = sorted(code for code in allowed if geo.get(code) == {county})
                if joint:
                    areas[county] = joint
    ids = [
        k
        for k, v in records.items()
        if v["issuer"] == "82569"
        and v["area_id"] == "MAS001"
        and "WellSense Clarity" in v["name"]
    ]
    require(len(ids) == 6 and len(areas) == 11, "Review WellSense geography")
    return {
        "evidence": "discovery only, active carrier and exchange map, undated attachment, prior PUF and Census checks",
        "carrier_page": WELL_PAGE,
        "carrier_map": WELL_URL,
        "issuer_plans": ids,
        "candidate_zctas_by_county": areas,
        "eligible": False,
    }


def uhc_review(records, filings):
    from python_calamine import CalamineWorkbook

    board = map_source(BOARD_URL, BOARD_SHA, "board.pdf")
    slide = subprocess.check_output(
        ["pdftotext", "-layout", "-f", "24", "-l", "24", board, "-"], text=True
    )
    require("53 Individual plans" in slide, "Review Connector total")
    book = CalamineWorkbook.from_path(str(map_source(UHC_URL, UHC_SHA, "uhc3.xlsx")))
    before = len(records)
    for i in range(1, 5):
        sheet = f"Cost Share Variances {i}"
        rows = book.get_sheet_by_name(f"Benefits Package {i}").to_python()
        variants = book.get_sheet_by_name(sheet).to_python()
        require(
            rows[0][0].startswith("2027 Plans & Benefits")
            and int(rows[1][1]) == 31779
            and [r[1] for r in rows[2:5]] == ["MA", "Individual", "No"],
            "UHC template type",
        )
        for row in rows[7:]:
            pid = row[0]
            if (
                not re.fullmatch(r"31779MA\d{7}", str(pid))
                or row[11] == "Off the Exchange"
            ):
                continue
            (base,) = [r for r in variants[3:] if r[0] == pid + "-01"]
            metal = validate(row, base, "31779")
            require(
                pid not in records and row[3:5] == ["MAN001", "MAS001"],
                "UHC plan conflict",
            )
            filed = filings.get(pid, {})
            if filed:
                require(
                    filed["name"].replace("-X", "") == row[1], "UHC filing mismatch"
                )
            else:
                require(pid == "31779MA0110151", "Unknown UHC submission")
            records[pid] = {
                "plan_id": pid,
                "issuer": "31779",
                "carrier": "UnitedHealthcare",
                "name": row[1],
                "metal": metal,
                "directory_page": None,
                "network_name": "UHC Navigate",
                "network_id": row[3],
                "area_id": row[4],
                "formulary_id": row[5],
                "plan_type": row[7],
                "channel": row[11],
                "template_name": row[1],
                "variant": base[0],
                "cost_sheet": sheet,
                "source_sha": UHC_SHA,
                "filing_name": filed.get("name"),
                "submission": filed.get("submission"),
                "benefits": False,
            }
    require(before == 47 and len(records) == 53, "Reconcile Connector and DOI")


def build():
    records, benefits, filings = parse()
    uhc_review(records, filings)
    maps = {i: map_source(*src) for i, src in MAPS.items()}
    leads = {}
    for key, src in LEADS.items():
        try:
            path = map_source(*src)
            if key == "wellsense":
                text = subprocess.check_output(
                    ["pdftotext", "-layout", path, "-"], text=True
                )
                zips = sorted(set(re.findall(r"\b0\d{4}\b", text)))
                require(len(zips) == 633, "Review WellSense map")
                map_source(WELL_URL, src[1], "clarity.pdf")
                leads[key] = {
                    **well_leads(zips, records),
                    "source": src,
                    "reason": "No explicit 2027 year",
                    "zips": zips,
                }
            else:
                leads[key] = {"source": src, "reason": "Hospital locations only"}
        except (ValueError, subprocess.CalledProcessError, OSError) as err:
            leads[key] = {"source": src, "error": str(err)}
    counties = {
        value[0].removesuffix(" County"): k
        for k, value in json.loads(Path("site/us/data/MA.json").read_bytes()).items()
    }
    offerings = []
    for record in records.values():
        issuer = record["issuer"]
        for name, restriction in geographies(issuer).items():
            require(
                record["directory_page"] and record["submission"],
                "No directory or federal filing",
            )
            offerings.append(
                (
                    counties[name],
                    name + " County",
                    record["plan_id"],
                    restriction,
                    MAPS[issuer][1],
                )
            )
    with (
        reservation(40_000_000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "1GB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="ma2027-", dir=data_directory(root / "staging/national-coverage")
            )
        )
        print(out, flush=True)
        (out / "inventory.json").write_text(
            json.dumps(list(records.values()), indent=2)
        )
        (out / "benefits.json").write_text(
            json.dumps({r["id"][:14]: r for r in benefits}, indent=2)
        )
        (out / "leads.json").write_text(json.dumps(leads, indent=2))
        (out / "unmatched.json").write_text(
            json.dumps(
                [filings[k] for k in sorted(filings.keys() - records.keys())], indent=2
            )
        )
        q = db.execute
        q(
            "create table inventory as from read_json_auto(?,format='array')",
            [str(out / "inventory.json")],
        )
        q(
            "create table geography(county varchar, county_name varchar, plan_id varchar, zip_restrictions varchar, map_sha varchar, primary key(county,plan_id))"
        )
        db.executemany("insert into geography values(?,?,?,?,?)", offerings)
        q("""create table plans as select 'MA' as state,2027 as year,g.*,p.* exclude(plan_id),false as premium_ready,
            null::varchar as network,null::varchar as evidence from geography g join inventory p using(plan_id)""")
        q(
            "copy (from plans order by county,plan_id) to ? (compression zstd)",
            [str(out / "plans.parquet")],
        )
        stats = q("""select count(*) as offerings,count(distinct plan_id) plans,count(distinct county) counties,
            countif(benefits) benefit_offerings,count(distinct plan_id) filter(benefits) benefit_plans,countif(zip_restrictions!='unverified') partial_offerings,
            countif(premium_ready) premium_offerings,countif(network is not null) inferred_priced_offerings from plans""")
        counts = dict(zip([d[0] for d in stats.description], stats.fetchall()[0]))
        require(
            list(counts.values()) == [84, 12, 11, 70, 10, 18, 0, 0], "Geography totals"
        )
        counts.update(
            templates=len(records),
            outside_filings=len(records.keys() - filings.keys()),
            directory_matches=sum(bool(r["directory_page"]) for r in records.values()),
        )
        print(counts)
        metadata = {
            "private": True,
            "counts": counts,
            "source_urls": dict(
                [
                    *ma.FILINGS.values(),
                    *MAPS.values(),
                    (BOARD_URL, BOARD_SHA),
                    (UHC_URL, UHC_SHA),
                    (WELL_URL, LEADS["wellsense"][1]),
                    *LEADS.values(),
                    (ma.PRODUCTS, DIRECTORY_SHA),
                ]
            ),
            "map_retained_mtime": {k: v.stat().st_mtime for k, v in maps.items()},
            "filings": hashfile(FILINGS),
            "county_lead_inputs": {"Census": ZCTA_SHA, "2026 SBE PUF": PUF_SHA},
            "standards": CAT_SHA,
            "files": {p.name: hashfile(p) for p in out.iterdir()},
            "scope": "Individual exchange HIOS-ID and county evidence. Partial service areas and eligibility restrictions apply. No 2027 premium confirmation.",
        }
        (out / "metadata.json").write_text(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    build()
