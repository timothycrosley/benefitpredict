"""Private Minnesota rate diagnostics and HealthPartners commercial drug-list evidence."""

import argparse
import csv
import json
import re
import subprocess
import tempfile
import time
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from io import TextIOWrapper
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import duckdb
import pdfplumber

from scripts.marketplace_kentucky import model, urr
from scripts.marketplace_minnesota_hp import PRIOR
from scripts.national_minnesota import DIGEST, SOURCE, parse
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

RAW = ROOT / "raw/national-coverage/mn2027rates"
TABLE = ROOT / "raw/parity20/minnesota-c2de467946280d49"
ARCHIVE = ROOT / "raw/parity20/urr2027.zip"
AREAS = Path("site/us/data/MN.json")
URLS = {
    "approved.html": "https://mn.gov/commerce/insurance/health/consumer-protections/rates/approved/2027/",
    "curve.pdf": "https://www.cms.gov/files/document/mn-1332-extension-actuarial-analysis.pdf",
    "hp-rx.pdf": "https://www.healthpartners.com/content/dam/plan/b2c/pharmacy/comm-2027-formulary-mn-sg-nonhsaplus-ind.pdf",
}
HASHES = {
    "approved.html": "db58a11aade9d100c18e3a5f916d35d1d0bd5a0370ded879da2517f7cf5139c6",
    "curve.pdf": "e67324e9d34612a699f4b87fee484c5fdfb2d705b53a9841bdb4bd6faf463edc",
    "hp-rx.pdf": "e8720f3dbdef5f35afd27a1b8cb692d6c9ae4980675b4c3d44680df940e534ed",
}
ISSUERS = {
    "19541": "Aspirus Health Plan, Inc.",
    "57129": "Blue Plus",
    "79888": "HealthPartners, Inc.",
    "85654": "HealthPartners Insurance Company",
    "31616": "Medica Insurance Company",
    "70373": "Quartz Health Plan MN",
}


def acquire(name):
    path = RAW / name
    if not path.exists():
        import hashlib

        time.sleep(1)
        with urlopen(URLS[name], timeout=25) as f:
            content = f.read(5000001)
        require(
            len(content) <= 5000000
            and hashlib.sha256(content).hexdigest() == HASHES[name],
            "Review new source " + name,
        )
        with reservation(10000000) as root:
            data_directory(root / "raw/national-coverage/mn2027rates")
            if not path.exists():
                path.write_bytes(content)
    require(hashfile(path) == HASHES[name], "Source drift " + name)


def pdf(path, *args):
    return subprocess.check_output(
        ["pdftotext", "-layout", *args, path, "-"], text=True
    )


def approved(html):
    heading = "Individual Market Final Average Rate Changes for Plan Year 2027"
    require(html.count(heading) == 1, "Final individual market missing")
    table = html.split(heading)[1].split("</table>")[0]
    cells = re.findall(r"<td[^>]*>([^<]+)</td>", table)
    require(
        len(cells) == 12 and set(cells[::2]) == set(ISSUERS.values()),
        "Unexpected issuer list",
    )
    return dict(zip(cells[::2], cells[1::2]))


def check_change(issuer, fraction, label):
    if issuer == "19541":
        require(
            label == "New issuer for 2027" and fraction == 0,
            "Unexpected new issuer rate",
        )
        return None
    value = (fraction * 100).quantize(Decimal(".1"), rounding=ROUND_HALF_UP)
    require(label == f"{value}%", "Commerce and URR disagree")
    return int(value * 100)


def rate_checks(plans):
    changes = {}
    with ZipFile(ARCHIVE) as z:
        (file,) = [n for n in z.namelist() if n.startswith("PUF_WKSH2_")]
        with TextIOWrapper(z.open(file), encoding="cp1252") as stream:
            for row in csv.DictReader(stream):
                plan = plans.get(row["PLAN_ID"])
                if plan and row["TEMPLATE_ID"] == plan["template"]:
                    change = Decimal(row["RT_CHG_CUM_SUB"])
                    require(
                        changes.setdefault(plan["issuer"], change) == change,
                        "Mixed submission changes",
                    )
    rates = approved((RAW / "approved.html").read_text())
    require(changes.keys() == ISSUERS.keys(), "Missing rate filing")
    return [
        (
            k,
            v,
            check_change(k, changes[k], rates[v]),
            None if k == "19541" else str(changes[k]),
        )
        for k, v in ISSUERS.items()
    ]


def design(name, network, cover):
    token = network.removeprefix("HealthPartners ").removesuffix(" Network")
    require(token in {"Select", "Peak", "Alpine", "Cornerstone"}, "Unexpected network")
    label = name.removeprefix(token + " ").removesuffix(" " + token).replace(",", "")
    require(
        label != name.replace(",", "") and label in cover,
        "Missing HealthPartners design",
    )
    return label


def drug_list(path):
    rows = []
    with pdfplumber.open(path, pages=range(6, 174)) as doc:
        for p in doc.pages:
            (table,) = p.extract_tables({"text_x_tolerance": 1})
            require(
                table[0] == ["Drug Name", "Drug Tier", "Requirements / Limits"],
                "Drug table header",
            )
            for i, (name, tier, limits) in enumerate(table[1:], 1):
                if tier is None or tier == "":
                    continue
                require(
                    name and tier in {"1", "2", "3", "4", "5", "6", "7", "NF"},
                    "Unexpected drug tier",
                )
                rows.append(
                    (
                        p.page_number,
                        i,
                        " ".join(name.split()),
                        tier,
                        " ".join((limits or "").split()),
                    )
                )
            p.close()
    require(
        Counter(r[3] for r in rows)
        == {
            "NF": 1788,
            "2": 917,
            "4": 401,
            "3": 265,
            "1": 213,
            "6": 183,
            "7": 68,
            "5": 45,
        },
        "HealthPartners tier counts",
    )
    return rows


def build(prior=PRIOR):
    for name in URLS:
        acquire(name)
    manifest = json.loads((prior / "metadata.json").read_bytes())
    inputs = prior / "plans.parquet"
    require(
        hashfile(inputs) == manifest["files"]["plans.parquet"]
        and hashfile(TABLE) == DIGEST,
        "Source checksums",
    )
    require(
        hashfile(AREAS)
        == "cda98d94f98611c33a82a516b6d031dfdfa1fc072172431b90b091bff3e30ed4",
        "Rating area drift",
    )
    areas = json.loads(AREAS.read_bytes())
    benchmark = parse(pdf(TABLE), areas)
    require(
        benchmark
        == json.loads(Path("site/us/standards/MN2027.json").read_bytes())["counties"],
        "Benchmark mismatch",
    )
    require(
        "0-14 0.890 40 1.278" in " ".join(pdf(RAW / "curve.pdf").split()),
        "Review historical age 40 assumption",
    )
    plans = urr("MN", 2027)
    rates = rate_checks(plans)
    hp = RAW / "hp-rx.pdf"
    cover = {" ".join(s.split()) for s in pdf(hp, "-f", "1", "-l", "1").splitlines()}
    require(
        {"Effective: January 1st, 2027", "2027 Formulary"} <= cover,
        "Unexpected drug list year",
    )
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "500MB", "max_temp_directory_size": "0GB"}
    ) as db:
        db.read_parquet(str(inputs)).create_view("plans")
        q = db.execute
        by_county = defaultdict(list)
        links = {}
        factors = set()
        rows = q(
            "select plan_id,submission,name,network_name,county,metal from plans order by 1,5"
        ).fetchall()
        require(
            len(rows) == len({(r[0], r[4]) for r in rows}) == 2640
            and {r[0] for r in rows} == plans.keys(),
            "Offering inventory",
        )
        for pid, submission, name, network, county, metal in rows:
            p = plans[pid]
            area = areas[county][1]
            require(
                submission == p["submission"] and area in p["area_factors"],
                "Submission or area drift",
            )
            factors.add(
                (
                    pid,
                    submission,
                    p["serff"],
                    area,
                    int(p["base"] * 100),
                    str(p["area_factors"][area]),
                    False,
                )
            )
            if metal == "Silver":
                by_county[county].append(model(p, area, Decimal("1.278")))
            if pid[:5] in {"79888", "85654"}:
                label = design(name, network, cover)
                link = (
                    pid,
                    name,
                    network,
                    label,
                    URLS["hp-rx.pdf"],
                    HASHES["hp-rx.pdf"],
                )
                require(
                    links.setdefault(pid, link) == link, "Inconsistent formulary link"
                )
        require(
            len(links) == 33 and len({v[3] for v in links.values()}) == 10,
            "Design coverage",
        )
        results = []
        for county, values in benchmark.items():
            delta = values["adult"] - sorted(by_county[county])[1]
            results.append(
                (county, areas[county][1], values["adult"], values["family"], delta)
            )
        require(
            len(results) == 87
            and max(abs(r[-1]) for r in results) == 8
            and sum(r[-1] == 0 for r in results) == 42,
            "Benchmark comparison",
        )
        drugs = drug_list(hp)
        tables = {
            "benchmarks": (
                "county varchar,rating_area varchar,adult40_cents int,adult40_child_under18_cents int,adult_minus_diagnostic_cents int",
                results,
            ),
            "issuer_rates": (
                "issuer_id varchar,issuer varchar,approved_average_change_basis_points int,urr_submission_change_fraction varchar",
                rates,
            ),
            "filing_inputs": (
                "plan_id varchar,submission varchar,serff varchar,rating_area varchar,calibrated_index_cents int,area_factor varchar,premium_ready boolean",
                sorted(factors),
            ),
            "formulary_links": (
                "plan_id varchar,name varchar,network_name varchar,cover_design varchar,source_url varchar,source_sha varchar",
                list(links.values()),
            ),
            "healthpartners": (
                "pdf_page int,table_row int,drug_name varchar,tier varchar,requirements_limits varchar",
                drugs,
            ),
        }
        for table, (schema, data) in tables.items():
            q(f"create table {table}({schema})")
            db.executemany(
                f"insert into {table} values ({','.join('?' * len(data[0]))})", data
            )
        counts = {k: len(data) for k, (_, data) in tables.items()}
        counts.update(
            formulary_offerings=q(
                "select count(*) from plans join formulary_links using(plan_id)"
            ).fetchone()[0],
            premium_offerings=0,
            non_formulary=1788,
            exact_diagnostics=42,
        )
        require(counts["formulary_offerings"] == 750, "Offer count")
        print(counts, flush=True)
        with reservation(20000000) as root:
            out = Path(
                tempfile.mkdtemp(
                    prefix="mn2027rates-",
                    dir=data_directory(root / "staging/national-coverage"),
                )
            )
            for table in tables:
                q(
                    f"copy (from {table} order by all) to ? (compression zstd)",
                    [str(out / (table + ".parquet"))],
                )
            meta = {
                "private": True,
                "counts": counts,
                "prior": str(prior),
                "inputs": hashfile(inputs),
                "areas": hashfile(AREAS),
                "source_urls": {
                    SOURCE: DIGEST,
                    "https://www.cms.gov/files/zip/urr-puf-2027.zip": hashfile(ARCHIVE),
                    **{url: HASHES[k] for k, url in URLS.items()},
                },
                "retrieval_dates_from_cache_mtime": {
                    str(p): p.stat().st_mtime
                    for p in [ARCHIVE, TABLE, *[RAW / k for k in URLS]]
                },
                "files": {p.name: hashfile(p) for p in out.iterdir()},
                "scope": "Official SLCSP household benchmarks only. Filing inputs and historical age curve comparison are diagnostic, never plan premiums. Drug list design references do not establish individual eligibility. NF indicates non-formulary.",
                "failures": {
                    "www.commerce.mn.gov": "TLS failure",
                    "adult.pdf and family.pdf": "unsupported format for automated cross-check, image-only maps",
                    "individual schedules": "insufficient matching evidence",
                },
            }
            (out / "metadata.json").write_text(json.dumps(meta, indent=2))
            print(out, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, default=PRIOR)
    build(parser.parse_args().prior)
