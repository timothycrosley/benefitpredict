"""Private Aspirus on-exchange individual 2027 benefit evidence for Minnesota."""

import argparse
import hashlib
import json
import re
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

import duckdb
import pdfplumber

from scripts.marketplace_minnesota_hp import PRIOR
from scripts.marketplace_minnesota_rates import pdf
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

RAW = ROOT / "raw/national-coverage/mn2027aspirus"
BASE = "https://aspirushealthplan.com"
URLS = {
    "index.html": "https://aspirushealthplan.com/individualMN/",
    "plans.html": "https://aspirushealthplan.com/insuranceMN/TwentySevenPlanInformationIndHMO",
    "pharmacy.html": "https://aspirushealthplan.com/resources/pharmacy/",
    "rx.pdf": "https://aspirushealthplan.com/webdocs/2027_Aspirus_Health_Exchange_Comprehensive_PDF_24180_v12_11132026.pdf",
    "19541MN0010002-01.pdf": "https://aspirushealthplan.com/aspirus/SBCs/2027/19541MN0010002-01.pdf",
    "19541MN0010004-01.pdf": "https://aspirushealthplan.com/aspirus/SBCs/2027/19541MN0010004-01.pdf",
    "19541MN0010007-01.pdf": "https://aspirushealthplan.com/aspirus/SBCs/2027/19541MN0010007-01.pdf",
    "19541MN0010011-01.pdf": "https://aspirushealthplan.com/aspirus/SBCs/2027/19541MN0010011-01.pdf",
    "19541MN0010015-01.pdf": "https://aspirushealthplan.com/aspirus/SBCs/2027/19541MN0010015-01.pdf",
    "19541MN0010009-01.pdf": "https://aspirushealthplan.com/aspirus/SBCs/2027/19541MN0010009-01.pdf",
    "19541MN0010016-01.pdf": "https://aspirushealthplan.com/aspirus/SBCs/2027/19541MN0010016-01.pdf",
    "19541MN0010008-01.pdf": "https://aspirushealthplan.com/aspirus/SBCs/2027/19541MN0010008-01.pdf",
    "19541MN0010003-01.pdf": "https://aspirushealthplan.com/aspirus/SBCs/2027/19541MN0010003-01.pdf",
    "19541MN0010001-01.pdf": "https://aspirushealthplan.com/aspirus/SBCs/2027/19541MN0010001-01.pdf",
    "19541MN0010012-01.pdf": "https://aspirushealthplan.com/aspirus/SBCs/2027/19541MN0010012-01.pdf",
    "19541MN0010013-01.pdf": "https://aspirushealthplan.com/aspirus/SBCs/2027/19541MN0010013-01.pdf",
}
NETWORK_URL = (
    "https://aspirushealthplan.com/webdocs/90012-AHP-Autograph-Network-Tipsht-Ind.pdf"
)
QUARTZ_URL = "https://quartzbenefits.com/wp-content/uploads/docs/members/him/2027/QA02369MN-2027-MN-Individual-Plan-On-A-Page.pdf"


def clean(s):
    return " ".join((s or "").split())


def catalog(text):
    require(text.count("2027 On-Marketplace") == 1, "Missing on-exchange plans")
    rows = re.findall(
        r'<td>\s*([^<>]+?)\s*</td>\s*<td>\s*<a href="(/aspirus/SBCs/2027/(19541MN\d{7})-01.pdf)">([^<]+)</a>',
        text.split("2027 On-Marketplace")[1],
    )
    catalog = {}
    for name, path, pid, identifier in rows:
        require(
            pid not in catalog
            and identifier == pid + "-01"
            and URLS[identifier + ".pdf"] == BASE + path,
            "Mismatched plan identifier",
        )
        catalog[pid] = clean(name)
    return catalog


def acquire(name):
    path = RAW / name
    if not path.exists():
        time.sleep(1)
        with urlopen(URLS[name], timeout=25) as f:
            content = f.read(4500001)
        require(
            len(content) <= 4500000
            and hashlib.sha256(content).hexdigest() == HASHES[name],
            "Review source " + name,
        )
        with reservation(10000000) as root:
            data_directory(root / "raw/national-coverage/mn2027aspirus")
            if not path.exists():
                path.write_bytes(content)
    require(hashfile(path) == HASHES[name], "Source drift " + name)


HASHES = {
    "19541MN0010001-01.pdf": "0d369942b1e98e29061c980be836b4b3208dbc39a2cb15e9195970d075c29149",
    "19541MN0010002-01.pdf": "7b443ea1f964035bbd828a3f25b1e8e202e84d805e0eed7df3320171071016e9",
    "19541MN0010003-01.pdf": "63041c63fa4d63f5fd4825a4a4df6ea1e66547b90e83afd03a5111b53eaab6c2",
    "19541MN0010004-01.pdf": "b2f5e975ba3b183c27b940abc48b7b0b8867aaca8a26dc0c56405b116a7dcaef",
    "19541MN0010007-01.pdf": "b3426df73222c5d4b62e93783fc1b3d2b856d5b083311e3e75f0bf11af7998a9",
    "19541MN0010008-01.pdf": "d4b9bbc67de6168ebcfc077ff5f29232fe09c2a4369c27d170555003daf5fda1",
    "19541MN0010009-01.pdf": "14db8865f3f793d9d6deab45a9a965ab8ad4b89ba87aacbcf7629e52535ff391",
    "19541MN0010011-01.pdf": "f9fcf2657ec8fb3764dd582276833fa63006840284254e3ae6ec9d648cb66ea6",
    "19541MN0010012-01.pdf": "1b9c04b128c3d431b476b6c5ca70e0ad8b2055eedce5ae779664cb696c1cf06a",
    "19541MN0010013-01.pdf": "a19e504f1c6c27afd87aa6318faf3bcce7dff764a78cfca0472bf073a4cc5edf",
    "19541MN0010015-01.pdf": "c276ad434f246e321c2147086256f7ea3bcc62353ba36f98655c79d5b0d925ff",
    "19541MN0010016-01.pdf": "85547dd8d8c9c7a53e91280d573b9664afb087963baa43c8f5a196b800202776",
    "index.html": "c8eed18173cc311f1c1c6ce2230cad9fdb475a1faefd386648e00509374c3933",
    "pharmacy.html": "d1d395055f041f00276ec09ce90686522adf986407dd4171f876ab1a1474c942",
    "plans.html": "79455183e774a866bd136067f16070544eda3d74ff70ce023f084dd280598a3d",
    "rx.pdf": "814d94ece5181463b82cc97d6b6927c76e9fb3fbe5df73574d73b2bd40212792",
}

DIRECTORY = "https://p1.aspirushealthplan.com/find-a-doctor/find-a-doctor.aspx?Network=ASPIRUSAUTO"
SERVICES = {
    "Primary care visit": "primary",
    "Specialist visit": "specialist",
    "Preventive care": "preventive",
    "Diagnostic test": "diagnostic",
    "Imaging": "imaging",
    "Urgent care": "urgent",
    "Emergency room": "emergency",
}


def limits(text):
    match = re.match(r"In-network: \$([\d,]+) individual / *\$([\d,]+) family", text)
    require(match, "Invalid limit layout")
    a, b = [int(v.replace(",", "")) for v in match.groups()]
    require(b == 2 * a, "Unexpected family limit")
    return a, b


def validate(page, pid, name):
    require(
        set(re.findall(r"\d{5}MN\d{7}-\d\d", page)) == {pid + "-01"}
        and "01/01/2027-12/31/2027" in page,
        "Plan ID, date or variant mismatch",
    )
    (title,) = [
        clean(s.split("Plan Type:")[0])
        for s in page.splitlines()
        if "Plan Type: HMO" in s
    ]
    require(title.casefold() == name.casefold(), "Summary plan name mismatch")


def summary(pid, name):
    file = pid + "-01.pdf"
    path = RAW / file
    pages = pdf(path, "-f", "1", "-l", "3").split("\f")
    validate(pages[0], pid, name)
    require(
        "after your deductible has been met" in pages[1]
        and (
            URLS["pharmacy.html"] in pages[1]
            or (
                pid == "19541MN0010013"
                and "https://www.aspirushealthplan.com/group-" in pages[1]
                and "individual/drug-formularies/" in pages[1]
            )
        ),
        "Pharmacy or cost basis",
    )
    services = {}
    with pdfplumber.open(path, pages=[1, 2, 3]) as doc:
        (t,) = doc.pages[0].extract_tables()
        require(
            "overall deductible" in clean(t[2][0])
            and "out-of-pocket limit" in clean(t[5][0]),
            "Wrong summary order",
        )
        ded, maximum = [limits(clean(t[i][1])) for i in (2, 5)]
        require(0 <= ded[0] <= maximum[0], "Inverted cost limits")
        for page in doc.pages[1:]:
            rows = page.extract_tables()[0]
            (header,) = [r for r in rows if clean(r[1]) == "Services You May Need"]
            require(
                "In-Network Provider" in clean(header[2])
                and "Out-of-Network Provider" in clean(header[3]),
                "Header mismatch",
            )
            for row in rows:
                for prefix, key in SERVICES.items():
                    if not clean(row[1]).startswith(prefix):
                        continue
                    require(
                        key not in services and row[2] and row[3],
                        "Missing or repeated service",
                    )
                    note = clean(row[4])
                    if key == "imaging" and not note:
                        note = services["diagnostic"]["limitations"]
                    services[key] = {
                        "in_network": clean(row[2]),
                        "out_of_network": clean(row[3]),
                        "limitations": note,
                        "page": page.page_number,
                    }
    require(len(services) == len(SERVICES), "Incomplete service list")
    return {
        "name": name,
        "variant": "01",
        "deductible": ded,
        "maximum": maximum,
        "separate_deductibles": clean(t[4][1]),
        "before_deductible": clean(t[3][1]),
        "cost_basis": "after deductible if applicable unless specified",
        "medical": services,
        "source": URLS[file],
        "sha256": HASHES[file],
    }


def entries():
    with pdfplumber.open(RAW / "rx.pdf", pages=range(7, 94)) as d:
        for p in d.pages:
            (t,) = p.extract_tables()
            require(
                t[0] == ["Drug Name", "Drug Tier", "Notes"], "Unexpected drug table"
            )
            for i, (name, tier, note) in enumerate(t[1:], 1):
                if not tier:
                    continue
                yield (p.page_number, i, clean(name), clean(tier), clean(note))
            p.close()


def build(prior=PRIOR):
    manifest = json.loads((prior / "metadata.json").read_bytes())
    for filename in ("plans.parquet", "benefits.parquet"):
        require(
            hashfile(prior / filename) == manifest["files"][filename],
            "Prior source drift",
        )
    for name in URLS:
        acquire(name)
    index = (RAW / "index.html").read_text()
    require(
        DIRECTORY in index and "The Autograph Network" in index, "Missing network link"
    )
    pharmacy = (
        (RAW / "pharmacy.html")
        .read_text()
        .split("1/1/2027 Drug Lists (Formularies)")[1]
        .split("</ul>")[0]
    )
    require(
        "Individual and Small Group Formulary" in pharmacy
        and URLS["rx.pdf"].removeprefix(BASE) in pharmacy
        and "Effective January 1, 2027" in pdf(RAW / "rx.pdf", "-f", "1", "-l", "1"),
        "Wrong drug list",
    )
    listed = catalog((RAW / "plans.html").read_text())
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "500MB", "max_temp_directory_size": "0GB"}
    ) as db:
        q = db.execute
        db.read_parquet(str(prior / "plans.parquet")).create_view("all_plans")
        db.read_parquet(str(prior / "benefits.parquet")).create_view("terms")
        q("create view plans as select * from all_plans where left(plan_id,5)='19541'")
        items = q(
            "select distinct plan_id,name,easy_compare from plans order by 1"
        ).fetchall()
        require(
            len(items) == 12 and {r[0] for r in items} == listed.keys(),
            "Wrong plan set",
        )
        benefits = {}
        links = []
        for pid, name, easy in items:
            alias = {
                "19541MN0010009": "HMO Bronze 11750",
                "19541MN0010008": "HMO Catastrophic 12000 with 3 free PCP",
            }.get(pid, name)
            require(listed[pid] == alias, "Catalog name mismatch")
            b = summary(pid, name)
            prior_limits = q(
                "select deductible,deductible_family,oop,oop_family from terms where plan_id=?",
                [pid],
            ).fetchall()
            require(
                prior_limits == [b["deductible"] + b["maximum"]]
                if easy
                else not prior_limits,
                "Standard benefit discrepancy",
            )
            benefits[pid] = b
            links.append(
                (
                    pid,
                    b["source"],
                    b["sha256"],
                    URLS["rx.pdf"],
                    HASHES["rx.pdf"],
                    pid != "19541MN0010013",
                    DIRECTORY,
                )
            )
        q(
            "create table formulary_links(plan_id varchar,summary_url varchar,summary_sha varchar,source_url varchar,source_sha varchar,sbc_points_to_current_index boolean,provider_search varchar)"
        )
        db.executemany("insert into formulary_links values (?,?,?,?,?,?,?)", links)
        q(
            """create table evidence as select plan_id,name,county,network_name,summary_sha,summary_url,easy_compare as existing_standard_terms,not easy_compare as additional_benefits,formulary_links.source_sha as formulary_sha,false as premium_ready from plans join formulary_links using(plan_id)"""
        )
        rows = q(
            "select count(*),count(distinct plan_id),count(distinct county),countif(additional_benefits),count(distinct plan_id) filter(additional_benefits),countif(premium_ready) from evidence"
        ).fetchone()
        require(rows == (60, 12, 5, 45, 9, 0), "Offer count")
        counts = dict(
            zip(
                [
                    "offerings",
                    "plans",
                    "counties",
                    "benefit_gain",
                    "benefit_plans",
                    "premium_offerings",
                ],
                rows,
            )
        )
        drugs = list(entries())
        require(
            len(drugs) == 2516
            and all(r[2] and r[3] in {"1", "2", "3", "4"} for r in drugs),
            "Tier drift",
        )
        q(
            "create table aspirus(pdf_page int,table_row int,drug_name varchar,tier varchar,notes varchar)"
        )
        db.executemany("insert into aspirus values (?,?,?,?,?)", drugs)
        counts["formulary_rows"] = len(drugs)
        with reservation(20000000) as root:
            out = Path(
                tempfile.mkdtemp(
                    prefix="mn2027aspirus-",
                    dir=data_directory(root / "staging/national-coverage"),
                )
            )
            for table in ("evidence", "formulary_links", "aspirus"):
                q(
                    f"copy (from {table} order by all) to ? (compression zstd)",
                    [str(out / (table + ".parquet"))],
                )
            (out / "benefits.json").write_text(json.dumps(benefits, indent=2))
            meta = {
                "private": True,
                "counts": counts,
                "prior": str(prior),
                "inputs": hashfile(prior / "metadata.json"),
                "source_urls": {url: HASHES[k] for k, url in URLS.items()},
                "retrieval_dates_from_cache_mtime": {
                    k: (RAW / k).stat().st_mtime for k in URLS
                },
                "files": {p.name: hashfile(p) for p in out.iterdir()},
                "scope": "Variant 01 only. Eligibility and pharmacy terms require issuer confirmation. Review pharmacy deductible on 19541MN0010016. Drug list is issuer-level. SBC 19541MN0010013 points to a different formulary index. Provider search is a link only.",
                "failures": {
                    NETWORK_URL: "missing file HTTP 404",
                    QUARTZ_URL: "access restriction HTTP 403",
                },
            }
            (out / "metadata.json").write_text(json.dumps(meta, indent=2))
            print(out, counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, default=PRIOR)
    build(parser.parse_args().prior)
