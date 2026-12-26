"""Build an isolated 2027 MNsure medical inventory. No premium substitution or publication."""

import csv
import hashlib
import json
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from compression import zstd
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import duckdb

from scripts.marketplace_continuity import EVIDENCE
from scripts.national_breadth import STAGE
from scripts.national_minnesota import DIGEST, SOURCE, parse
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

BOOK = (
    "https://www.mnsure.org/assets/Individual-Provider-Networks-2027_tcm34-771908.xlsx"
)
BOOK_SHA = "0907c28ff8456ee0c31113c73f5764b596391bf84d4d1c729491691c0fe96054"
COSTS = "https://www.mnsure.org/assets/easy-compare-plans-costs-2027_tcm34-711320_tcm34-778241.pdf"
COST_SHA = "501c7892ecccc4983abd7951918b2a2364e97e5ee4e7fc56eb094f1f9cbf143f"
FILINGS = Path("build/parity20/filings-2027.csv")
HP = "https://mrfproddestinationdata.blob.core.windows.net/mrf-output/2026-12-01_HealthPartners"
HP_SHA = "7cba07189fb6319672830a10d3979b3ba353db6a15e58a1ef05314e5ae6c98f2"
HP_ROUTES = {
    "HealthPartners Peak Network": ("Peak", "Achieve-Small-Employer%2BPeak"),
    "HealthPartners Cornerstone Network": ("Cornerstone", "Cornerstone"),
    "HealthPartners Alpine Network": ("Alpine", "Open-Access%2BSimplica"),
    "HealthPartners Select Network": ("Select ACO", "HP-Select"),
}
ISSUERS = {
    "19541": ("Aspirus Health Plan", "Aspirus Health Plan"),
    "57129": ("Blue Plus", "Blue Plus"),
    "31616": ("Medica", "Medica Insurance Company"),
    "79888": ("HealthPartners", "HealthPartners, Inc."),
    "85654": ("HealthPartners Insurance Company", "HealthPartners Insurance Company"),
    "70373": ("Quartz Health Plan MN Corporation", "Quartz"),
}
METALS = {"Catastrophic", "Bronze", "Expanded Bronze", "Silver", "Gold"}


def pinned(path, url, digest):
    if not path.exists():
        with urlopen(url, timeout=30) as response:
            data = response.read(5_000_001)
            require(
                len(data) <= 5_000_000 and hashlib.sha256(data).hexdigest() == digest,
                "Review changed source " + url,
            )
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            temp.write(data)
        Path(temp.name).rename(path)
    require(hashfile(path) == digest, "Source drift " + path.name)
    return path


def workbook(path):
    # Hyperlinks can cover ranges and overlap. Preserve all candidate URLs.
    with ZipFile(path) as z:

        def read(name):
            return ET.fromstring(z.read("xl/" + name))

        names = read("workbook.xml").findall(".//{*}sheet")
        require(
            len(names) == 1 and names[0].get("name").startswith("2027 "),
            "Wrong year or layout",
        )
        strings = ["".join(row.itertext()) for row in read("sharedStrings.xml")]
        tab = read("worksheets/sheet1.xml")
        rels = {
            r.get("Id"): r.get("Target")
            for r in read("worksheets/_rels/sheet1.xml.rels")
            if r.get("TargetMode") == "External"
        }
        links = defaultdict(set)
        for l in tab.findall(".//{*}hyperlink"):
            col, start, end = re.fullmatch(
                r"([DE])(\d+)(?::\1(\d+))?", l.get("ref")
            ).groups()
            ident = next(v for k, v in l.attrib.items() if k.endswith("}id"))
            for i in range(int(start), int(end or start) + 1):
                links[i, col].add(rels[ident])
        rows = {}
        for row in tab.findall(".//{*}row"):
            cells = {}
            for cell in row.findall("{*}c"):
                key = cell.get("r").rstrip("0123456789")
                value = cell.findtext("{*}v")
                if value is not None:
                    cells[key] = (
                        strings[int(value)] if cell.get("t") == "s" else value
                    ).strip()
            if cells:
                rows[int(row.get("r"))] = cells
        return rows, links


def audit(rows, links, filings, counties, benchmark):
    headers = rows[1]
    require(
        list(headers.values())[:6]
        == [
            "Insurance Company",
            "Plan ID",
            "Plan Name",
            "Provider Look Up Information",
            "Formulary Information",
            "Metal Level",
        ],
        "Unexpected headings",
    )
    fips = {v[0].removesuffix(" County").casefold(): k for k, v in counties.items()}
    cols = {c: fips[name.casefold()] for c, name in list(headers.items())[6:]}
    require(
        len(cols) == len(counties) and set(cols.values()) == set(counties),
        "Incomplete county columns",
    )
    seen = set()
    offerings = []
    refs = []
    totals = Counter()
    by_county = defaultdict(set)
    summary = {}
    for i, row in rows.items():
        if row["A"].startswith("Total number of "):
            summary[row["F"]] = row
            continue
        if (
            i == 1
            or row["A"] == "End of sheet"
            or row.get("F") in {"High", "Low", "Low (C = Child Only)"}
        ):
            continue
        pid = row["B"]
        metal = row["F"]
        require(
            metal in METALS and pid in filings and pid not in seen,
            "Unknown or repeated medical plan " + pid,
        )
        seen.add(pid)
        filed = filings[pid]
        issuer, commerce = ISSUERS[pid[:5]]
        easy = "EASY COMPARE" in row["C"].upper()
        require(
            issuer == row["A"]
            and filed["metal"] == metal.removeprefix("Expanded ")
            and easy == ("EASY COMPARE" in filed["name"].upper()),
            "Filing conflict " + pid,
        )
        require(
            row["D"] and row["E"] and row["C"] and any(row[k] == "1" for k in cols),
            "Incomplete plan " + pid,
        )
        for key, kind in (("D", "provider directory"), ("E", "formulary")):
            urls = links.get((i, key), set())
            for url in sorted(urls or {""}):
                reason = (
                    "missing file"
                    if not url
                    else "stale source"
                    if re.search("202[0-6]", url)
                    else "insufficient matching evidence"
                    if len(urls) > 1
                    else "unverified link"
                )
                refs.append(
                    {
                        "plan_id": pid,
                        "kind": kind,
                        "label": row[key],
                        "url": url,
                        "status": reason,
                    }
                )
        for col, county in cols.items():
            require(row[col] in {"", "1"}, "Unexpected county flag")
            if not row[col]:
                continue
            by_county[county].add(commerce)
            totals[col, "Medical"] += 1
            totals[
                col, "Bronze and Expanded Bronze" if metal.endswith("Bronze") else metal
            ] += 1
            offerings.append(
                (
                    county,
                    counties[county][0],
                    pid,
                    row["C"],
                    issuer,
                    metal,
                    row["D"],
                    row["E"],
                    easy,
                    filed["name"],
                    filed["submission"],
                )
            )
    require(seen == set(filings), "Missing medical filing")
    for col, county in cols.items():
        require(
            set(benchmark[county]["issuers"]) == by_county[county],
            "Commerce disagreement " + county,
        )
        for category in [
            "Catastrophic",
            "Bronze and Expanded Bronze",
            "Silver",
            "Gold",
            "Medical",
        ]:
            require(
                totals[col, category] == int(summary[category][col]),
                "MNsure subtotal mismatch " + county,
            )
    return offerings, refs


def schedules(text):
    # Columns are Gold, 73% Silver CSR, standard Silver, Bronze. Never mix CSR into the standard plan.
    rows = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    require(
        rows[:3]
        == [
            "2027 Easy Compare Plan Costs",
            "Silver Silver",
            "Coverage Gold (CSR*) (Standard) Bronze",
        ],
        "Cost table layout",
    )
    require(
        any("Four primary care office visits per calendar year" in l for l in rows)
        and any("are free, then co-pays apply" in l for l in rows),
        "Primary care limits",
    )

    def amounts(prefix, suffix=""):
        (line,) = [l for l in rows if l.startswith(prefix)]
        vals = (
            list(map(int, re.findall(r"\$(\d+)", line.replace(",", ""))))
            if suffix != "%"
            else [int(v) for v in re.findall(r"(\d+)%", line)]
        )
        require(len(vals) == 4, "Cost row " + prefix)
        return vals

    require("Preventive care FREE FREE FREE FREE" in rows, "Preventive care")
    fields = {
        "deductible": amounts("Amount you must pay"),
        "deductible_family": amounts("insurance plan begins to pay"),
        "oop": amounts("The most you pay"),
        "oop_family": amounts("to pay 100%"),
        "primary_after_four": amounts("$40 "),
        "urgent": amounts("Urgent care"),
        "specialist": amounts("Specialist visit"),
        "behavioral": amounts("Mental health"),
        "therapy": amounts("Occupational"),
        "emergency_pct": amounts("Emergency room", "%"),
        "inpatient_pct": amounts("Inpatient hospital", "%"),
        "imaging_pct": amounts("Imaging", "%"),
        "lab_pct": amounts("Laboratory", "%"),
        "outpatient_pct": amounts("Outpatient facility", "%"),
    }
    return {
        metal: {k: v[i] for k, v in fields.items()}
        for i, metal in enumerate(
            ("Gold", "Silver CSR 73", "Silver", "Expanded Bronze")
        )
    }


def hp_routes(offerings):
    index = ROOT / "archive/blobs/7c" / (HP_SHA + ".json.zst")
    body = zstd.open(index).read()
    require(hashlib.sha256(body).hexdigest() == HP_SHA, "Index drift")
    data = json.loads(body)
    require(
        data["reporting_entity_name"] == "Merative on behalf of HealthPartners"
        and data["last_updated_on"] == "2026-12-01",
        "HP index metadata",
    )
    expected = {r[2]: r[6] for r in offerings if r[2][:5] in {"79888", "85654"}}
    sources = {}
    with Path("build/pricecheck19/sources.csv").open() as f:
        for r in csv.DictReader(f):
            if r["source_without_query"].startswith(HP + "_"):
                sources.setdefault(r["source_without_query"], set()).add(r["sha256"])
    matches = {}
    for structure in data["reporting_structure"]:
        for plan in structure["reporting_plans"]:
            pid = plan["plan_id"]
            if pid not in expected:
                continue
            old, slug = HP_ROUTES[expected[pid]]
            url = HP + "_" + slug + "_in-network-rates.zip"
            require(
                plan["issuer_name"] == "HealthPartners"
                and plan["plan_market_type"] == "individual"
                and plan["plan_id_type"].lower() == "hios"
                and pid not in matches
                and [
                    r["location"]
                    for r in structure["in_network_files"]
                    if r["description"] == "In-Network file"
                ]
                == [url],
                "Unexpected network for " + pid,
            )
            (sha,) = sources[url]
            matches[pid] = (pid, old, expected[pid], url, sha)
    require(set(matches) == set(expected) and len(matches) == 33, "Incomplete index")
    return list(matches.values())


def build():
    with (
        reservation(85000000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "1GB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        raw = data_directory(root / "raw/national-coverage/mn2027")
        out = Path(
            tempfile.mkdtemp(
                prefix="mn2027-", dir=data_directory(root / "staging/national-coverage")
            )
        )
        print(out, flush=True)
        book = pinned(raw / "plans.xlsx", BOOK, BOOK_SHA)
        costs = pinned(raw / "costs.pdf", COSTS, COST_SHA)
        commerce = root / "raw/parity20/minnesota-c2de467946280d49"
        require(hashfile(commerce) == DIGEST, "Commerce benchmark changed")

        def pdf(path):
            return subprocess.check_output(
                ["pdftotext", "-layout", path, "-"], text=True
            )

        counties = json.loads(Path("site/us/data/MN.json").read_bytes())
        benchmark = parse(pdf(commerce), counties)
        require(
            len(counties) == 87
            and benchmark
            == json.loads(Path("site/us/standards/MN2027.json").read_bytes())[
                "counties"
            ],
            "County benchmark drift",
        )
        with FILINGS.open() as f:
            filed = [
                r
                for r in csv.DictReader(f)
                if r["state"] == "MN" and r["year"] == "2027"
            ]
        filings = {r["hios_id"]: r for r in filed}
        require(len(filings) == len(filed) == 193, "Review Minnesota filings")
        offerings, refs = audit(*workbook(book), filings, counties, benchmark)
        require(len(offerings) == 2640, "Review plan count")
        terms = schedules(pdf(costs))
        links = hp_routes(offerings)
        prior = STAGE / "MN"
        manifest = json.loads((prior / "data.json").read_bytes())
        for kind in ["plans", "prices"]:
            p = prior / (kind + ".parquet")
            require(
                hashfile(p) == manifest["sha256"][p.name], "Earlier price data changed"
            )
            db.read_parquet(str(p)).create_view("previous_" + kind)
        q = db.execute
        q("""create table offerings(county varchar,county_name varchar,plan_id varchar,name varchar,carrier varchar,metal varchar,
         network_name varchar,formulary_name varchar,easy_compare boolean,filing_name varchar,submission varchar, primary key(county,plan_id))""")
        db.executemany("insert into offerings values(?,?,?,?,?,?,?,?,?,?,?)", offerings)
        q(
            "create table hp(plan_id varchar primary key, prior_name varchar, network_name varchar,url varchar,sha varchar)"
        )
        db.executemany("insert into hp values(?,?,?,?,?)", links)
        q("""create table locations as select p.county,p.network,h.* from previous_plans p
          join hp h on p.plan_id=h.plan_id and p.network_name=h.prior_name
          join offerings o on o.plan_id=h.plan_id and o.county=p.county and o.network_name=h.network_name
          where p.year=2026 and p.evidence='exact'""")
        q("""create table local as select county,network,count(*) price_rows,
            count(distinct code) codes from previous_prices r join (select distinct county,network,sha from locations) using(county,network)
            group by all having bool_and(coalesce(r.sources=[sha] and r.snapshot=date '2026-12-01' and r.basis='negotiated',false))""")
        q(
            """create table continuity as select * from locations join local using(county,network)"""
        )
        q(
            """create table plans as select 'MN' as state, 2027 as year, o.county,o.county_name,o.plan_id,o.name,o.carrier,o.metal,
          o.network_name,c.network,if(c.network is null,null,?) as evidence,o.formulary_name,o.easy_compare,o.filing_name,o.submission,
          false as premium_ready,'unverified' as zip_restrictions,? as source_sha
          from offerings o left join continuity c using(county,plan_id,network_name)""",
            [EVIDENCE, BOOK_SHA],
        )
        q(
            "create table terms(metal varchar primary key,"
            + ",".join(k + " integer" for k in terms["Gold"])
            + ")"
        )
        db.executemany(
            "insert into terms values("
            + ",".join("?" for k in range(len(terms["Gold"]) + 1))
            + ")",
            [(k, *v.values()) for k, v in terms.items()],
        )
        q(
            """create table benefits as select distinct plan_id,t.*,4 as free_primary_visits,0 as preventive,
           'standard in-network' as variant,'USD' as currency,? as source_sha from offerings o join terms t using(metal) where o.easy_compare""",
            [COST_SHA],
        )
        stats = q("""select count(*) as offerings,count(distinct plan_id) as plans,count(distinct county) as counties,
         count(distinct network_name) as networks,countif(easy_compare) as benefit_offerings,count(distinct plan_id) filter(easy_compare) as benefit_plans,
         countif(premium_ready) as premium_offerings,countif(network is not null) as inferred_priced_offerings,
         count(distinct plan_id) filter(network is not null) as inferred_priced_plans,
         count(distinct plan_id) filter(upper(name)<>upper(filing_name)) as different_names from plans""")
        report = dict(zip([c[0] for c in stats.description], stats.fetchall()[0]))
        require(
            report["offerings"] == 2640
            and report["plans"] == 193
            and report["benefit_plans"] == 54
            and q("select count(*) from benefits").fetchone()[0] == 54,
            "Aggregate mismatch",
        )
        for table, order in [
            ("plans", "county,plan_id"),
            ("benefits", "plan_id"),
            ("continuity", "county,plan_id"),
            ("terms", "metal"),
        ]:
            q(
                "copy (from "
                + table
                + " order by "
                + order
                + ") to ? (compression zstd)",
                [str(out / (table + ".parquet"))],
            )
        (out / "sources.json").write_text(json.dumps(refs, indent=2))
        metadata = {
            "private": True,
            "counts": report,
            "source_urls": {
                BOOK: BOOK_SHA,
                COSTS: COST_SHA,
                SOURCE: DIGEST,
                HP + "-INN_index.json": HP_SHA,
            },
            "filings": hashfile(FILINGS),
            "prior": manifest["sha256"],
            "files": {p.name: hashfile(p) for p in out.iterdir()},
        }
        (out / "metadata.json").write_text(json.dumps(metadata, indent=2))
        print(report, flush=True)


if __name__ == "__main__":
    build()
