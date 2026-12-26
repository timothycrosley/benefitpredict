"""Supplement MNsure with exact Blue Plus SBCs and current carrier formularies."""

import argparse
import hashlib
import json
import re
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path
from urllib.request import urlopen

import duckdb
import pdfplumber

from scripts.marketplace_minnesota_hp import PRIOR, clean, tables
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

RAW = ROOT / "raw/national-coverage/mn2027blue"
BLUE = "https://www.bluecrossmn.com/"
INDEX = BLUE + "understanding-health-insurance/commercial-plan-documents"
DRUG = BLUE + "individualdruglist2027"
BASIC = "https://www.myprime.com/content/dam/prime/memberportal/WebDocs/2027/Formularies/HIM/2027_MN_4T_BasicRx_Individual_Small_Group.pdf"
MEDICA = "https://www.medica.com/MNDrugList-2027"
MEDICALIST = "https://www.medica.com/-/media/Documents/Pharmacy/Individual/2027/2027-IFB-Formulary-MN.pdf?rev=6bebf267c576455b8f8cbb95a1bcb6de"
NETWORKS = {
    "Blue Plus Metro MN Network": "metro-mn",
    "Blue Plus Minnesota Value Network": "minnesota-value",
    "Blue Plus Southeast MN Network": "southeast-mn",
}
DOCS = {
    "57129MN0090001.pdf": "https://bluecrossmn.widen.net/content/jdfg4zmbin/original/2027_57129mn0090001-01_sbc.pdf",
    "57129MN0090002.pdf": "https://bluecrossmn.widen.net/content/jim1yrjrgw/original/2027_57129mn0090002-01_sbc.pdf",
    "57129MN0090004.pdf": "https://bluecrossmn.widen.net/content/p18rjaebh6/original/2027_57129mn0090004-01_sbc.pdf",
    "57129MN0090017.pdf": "https://bluecrossmn.widen.net/content/e0ob6puizk/original/2027_57129mn0090017-01_sbc.pdf",
    "57129MN0540001.pdf": "https://bluecrossmn.widen.net/content/xtuunlo7ug/original/2027_57129mn0540001-01_sbc.pdf",
    "57129MN0540006.pdf": "https://bluecrossmn.widen.net/content/9o7m0wyd0p/original/2027_57129mn0540006-01_sbc.pdf",
    "57129MN0540011.pdf": "https://bluecrossmn.widen.net/content/pddpzhxckg/original/2027_57129mn0540011-01_sbc.pdf",
    "57129MN0540019.pdf": "https://bluecrossmn.widen.net/content/kgzd8b9p1p/original/2027_57129mn0540019-01_sbc.pdf",
    "57129MN0540028.pdf": "https://bluecrossmn.widen.net/content/frmjrrckfj/original/2027_57129mn0540028-01_sbc.pdf",
    "57129MN0540036.pdf": "https://bluecrossmn.widen.net/content/bo1mptdmod/original/2027_57129mn0540036-01_sbc.pdf",
    "57129MN0540026.pdf": "https://bluecrossmn.widen.net/content/u23cki9afi/original/2027_57129mn0540026-01_sbc.pdf",
    "57129MN0540050.pdf": "https://bluecrossmn.widen.net/content/myqsqazudj/original/2027_57129mn0540050-01_sbc.pdf",
    "57129MN0540057.pdf": "https://bluecrossmn.widen.net/content/licbhsw8kw/original/2027_57129mn0540057-01_sbc.pdf",
    "57129MN0150001.pdf": "https://bluecrossmn.widen.net/content/9szibdvfue/original/2027_57129mn0150001-01_sbc.pdf",
    "57129MN0150002.pdf": "https://bluecrossmn.widen.net/content/1v4mrp3jxo/original/2027_57129mn0150002-01_sbc.pdf",
    "57129MN0150003.pdf": "https://bluecrossmn.widen.net/content/0ddrwlia4g/original/2027_57129mn0150003-01_sbc.pdf",
    "57129MN0150007.pdf": "https://bluecrossmn.widen.net/content/6agvx2mskf/original/2027_57129mn0150007-01_sbc.pdf",
    "57129MN0150009.pdf": "https://bluecrossmn.widen.net/content/svs7cyrz13/original/2027_57129mn0150009-01_sbc.pdf",
    "57129MN0150011.pdf": "https://bluecrossmn.widen.net/content/hncvc65nwr/original/2027_57129mn0150011-01_sbc.pdf",
    "formulary.pdf": "https://www.myprime.com/content/dam/prime/memberportal/WebDocs/2027/Formularies/HIM/2027_MN_4T_BasicRx_Individual_Small_Group.pdf",
}
HASHES = {
    "57129MN0090001.pdf": "1f59fd746b41e2a8f258cbe9806d77dae2ae013dd47a67e51b0b20498cd55466",
    "57129MN0090002.pdf": "181982b878e84c79c5d9134cab76075deceee5cb7ad8794b3071e318f967434d",
    "57129MN0090004.pdf": "34bc89044e4e45c399c92e5e87781ce3e62f690cbf7c1c4492a58f0a3a5607b0",
    "57129MN0090017.pdf": "1696713f71671399f3a13d1a5decba16766ba357b9d7ab6566fea36ac0e9b6ac",
    "57129MN0150001.pdf": "269de1cefdce870bea45a6b1a1c561a7d7f2cc8aff80dd826af63190b4628124",
    "57129MN0150002.pdf": "06cc65583591d5243ac190e3c096bb7ceb16c1256d820f9dfedf075397be4bd1",
    "57129MN0150003.pdf": "d5d1ef85f6072a4639878b9f883821bead3b53779d957d8c67c9f8e23955274f",
    "57129MN0150007.pdf": "ef0ee0d37040e5d187c94f5a88599b32960a73a9d1a203e1591a8a40e231b1ea",
    "57129MN0150009.pdf": "5de3c7294d208ac21a9216ae5630fec7c818ed24673859f8bf42ea57d7fb98f9",
    "57129MN0150011.pdf": "33ffbd5c8b4fbe8b155eb3a26a0c2587872711a43aa6459086a7c4a38d997627",
    "57129MN0540001.pdf": "3f39fa28776169c2c5243241c445fe4a7cf3059b791ccfbe47d93d65ebb5c940",
    "57129MN0540006.pdf": "851dd7097998e85319f66dfd91c7f9ba9e874b81f45ab94de1bc5d5e440fd070",
    "57129MN0540011.pdf": "504a71ac47c29524c68f62b9ca0339ae7a68443d7bea9b1cc509804d51daf925",
    "57129MN0540019.pdf": "e042574dea36162cdcb01f68d7b181223aa166f2399743e16abd852d50ca25b8",
    "57129MN0540026.pdf": "d75f47331ca8b927b122c27f6ed792cd4bd4c5767f5dab86d819f5b9f6d13b3c",
    "57129MN0540028.pdf": "499b1c5dcca3c0853f8a7d5119fd9e130d629e33d85b2efeea491df13e55db68",
    "57129MN0540036.pdf": "9ed169663e069b9c4dec8c5bf38baac654c73304f3e04c46da324fc46d754dff",
    "57129MN0540050.pdf": "5585f88be6da79e9fcdec74924761962f90f882c0e056c5b286c01530f56f532",
    "57129MN0540057.pdf": "5c32118a980b6bc1ce283459b15165306b13694af349b001c84b481d346e6458",
    "formulary.pdf": "64619113a70cd4d86b3193cc83e42a3b42a6845b697595a280050d3c6867649a",
}


def acquire(filename):
    path = RAW / filename
    if not path.exists():
        time.sleep(1)
        with urlopen(DOCS[filename], timeout=25) as f:
            data = f.read(3_000_001)
        require(
            len(data) <= 3_000_000
            and hashlib.sha256(data).hexdigest() == HASHES[filename],
            "Document changed",
        )
        with reservation(5_000_000):
            data_directory(RAW)
            with tempfile.TemporaryDirectory(dir=RAW) as temp:
                tmppath = Path(temp) / "document"
                tmppath.write_bytes(data)
                tmppath.rename(path)
    require(hashfile(path) == HASHES[filename], "Digest mismatch")
    return path


def limits(text):
    values = [
        tuple(int(x.replace(",", "")) for x in row)
        for row in re.findall(r"\$([0-9,]+) individual / \$([0-9,]+) family", text)
    ]
    require(len(values) == 3 and values[1] == (20000, 40000), "Unexpected limit layout")
    ded, _, maximum = values
    require(
        0 < ded[0] <= maximum[0]
        and ded[1] in (2 * ded[0], 3 * ded[0])
        and maximum[1] == 2 * maximum[0],
        "Individual/family limits",
    )
    return ded, maximum


SERVICES = {
    "Primary care visit": "primary",
    "Specialist visit": "specialist",
    "Preventive care": "preventive",
    "Diagnostic test": "diagnostic",
    "Imaging": "imaging",
    "Urgent care": "urgent",
}


def summary(path, expected):
    pid = path.stem
    text = subprocess.check_output(
        ["pdftotext", "-layout", "-f", "1", "-l", "2", path, "-"], text=True
    )
    page = text.split("\f")[0]
    (name,) = [
        line.split("Coverage for:")[0].strip()
        for line in page.splitlines()
        if "Coverage for:" in line
    ]
    require(
        set(re.findall(r"\d{5}MN\d{7}-\d\d", page)) == {pid + "-01"}
        and "01/01/2027 – 12/31/2027" in page
        and re.sub(" Plan [0-9]{3}$", "", name).replace(" HSA", "") == expected,
        "Wrong SBC " + pid,
    )
    require("after your deductible has been met" in text, "Deductible rule")
    ded, maximum = limits(page)
    services = {}
    link = False
    with pdfplumber.open(path, pages=[2, 3, 4]) as book:
        for p in book.pages:
            if any(
                (x["uri"] or "")
                .lower()
                .removeprefix("http://")
                .removeprefix("https://")
                == DRUG[8:]
                for x in p.hyperlinks
            ):
                link = True
            for t in tables(p):
                if len(t[0]) != 5:
                    continue
                require(
                    "In-Network Provider" in clean(t[1][2])
                    and "Out-of-Network" in clean(t[1][3]),
                    "Provider header",
                )
                for row in t[2:]:
                    for prefix, key in SERVICES.items():
                        if clean(row[1]).startswith(prefix):
                            require(
                                key not in services and row[2] and row[3],
                                "Service mismatch",
                            )
                            note = clean(row[4])
                            if key == "imaging" and not row[4]:
                                note = services["diagnostic"]["limitations"]
                            services[key] = {
                                "in_network": clean(row[2]),
                                "out_of_network": clean(row[3]),
                                "limitations": note,
                                "page": p.page_number,
                            }
    require(len(services) == len(SERVICES), "Missing service " + pid)
    return {
        "name": name,
        "variant": "01",
        "deductible": ded,
        "maximum": maximum,
        "cost_basis": "after deductible if applicable unless specified",
        "medical": services,
        "links_formulary": link,
        "source": DOCS[path.name],
        "sha256": HASHES[path.name],
    }


def read_formulary(path):
    header = subprocess.check_output(
        ["pdftotext", "-layout", "-f", "1", "-l", "2", path, "-"], text=True
    )
    require(
        "January 2027" in header
        and "BasicRx Individual, Small Group" in header
        and "Minnesota and Blue Plus" in header,
        "Wrong formulary",
    )
    rows = []
    with pdfplumber.open(path, pages=range(11, 123)) as doc:
        for page in doc.pages:
            for table in page.extract_tables({"text_x_tolerance": 1}):
                for label, tier, limits_text in table:
                    if tier is None:
                        continue
                    if not tier:
                        require(
                            rows
                            and rows[-1][0] == page.page_number - 1
                            and not limits_text,
                            "Review continuation",
                        )
                        rows[-1][2] += " " + clean(label)
                        rows[-1][1] = page.page_number
                        continue
                    require(
                        tier in {"1", "2", "3", "4", "AC"} and clean(label),
                        "Formulary drift",
                    )
                    rows.append(
                        [
                            page.page_number,
                            page.page_number,
                            clean(label),
                            tier,
                            clean(limits_text),
                        ]
                    )
            page.close()
    require(
        Counter(r[3] for r in rows)
        == {"1": 721, "2": 1380, "3": 482, "4": 371, "AC": 135},
        "Tier totals",
    )
    return rows


def build(prior=PRIOR):
    manifest = json.loads((prior / "metadata.json").read_bytes())
    for filename in ["plans.parquet", "benefits.parquet", "sources.json"]:
        require(
            hashfile(prior / filename) == manifest["files"][filename],
            "Source drift " + filename,
        )
    previous = {
        r["plan_id"]: r["url"]
        for r in json.loads((prior / "sources.json").read_bytes())
        if r["kind"] == "formulary"
    }
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "500MB", "max_temp_directory_size": "0GB"}
    ) as db:
        db.read_parquet(str(prior / "plans.parquet")).create_view("plans")
        db.read_parquet(str(prior / "benefits.parquet")).create_view("terms")
        q = db.execute
        items = q("""select distinct plan_id,name,network_name,easy_compare from plans
                where left(plan_id,5) in ('31616','57129') order by 1""").fetchall()
        forms = []
        benefits = {}
        for pid, name, network, easy in items:
            prior_url = previous[pid]
            filename = pid + ".pdf"
            if pid.startswith("31616"):
                require(prior_url == MEDICA, "Medica reference changed")
                forms.append(
                    (
                        pid,
                        MEDICA,
                        MEDICALIST,
                        None,
                        "MNsure link and web review only",
                        None,
                        prior_url,
                    )
                )
                continue
            require(
                network in NETWORKS and prior_url == BLUE + "individualdruglist2025",
                "Blue Plus workbook changed",
            )
            carrier = (
                BLUE
                + "our-plans/individual-family-health-plans/blue-plus-"
                + NETWORKS[network]
                + "-health-plan"
            )
            if filename in DOCS:
                benefit = summary(acquire(filename), name)
                require(benefit["links_formulary"], "SBC drug list mismatch")
                if easy:
                    limits = q(
                        "select deductible,deductible_family,oop,oop_family from terms where plan_id=?",
                        [pid],
                    ).fetchone()
                    require(
                        benefit["deductible"] + benefit["maximum"] == limits,
                        "Easy Compare mismatch",
                    )
                benefits[pid] = benefit
            forms.append(
                (
                    pid,
                    DRUG,
                    BASIC,
                    HASHES["formulary.pdf"],
                    "exact SBC link"
                    if pid in benefits
                    else "carrier network documentation",
                    carrier,
                    prior_url,
                )
            )
        require(len(benefits) == 19 and len(forms) == 128, "Crosswalk counts")
        form = read_formulary(acquire("formulary.pdf"))
        q(
            "create table formulary_links(plan_id varchar primary key,link varchar,document varchar,source_sha varchar,basis varchar,carrier_page varchar,workbook_url varchar)"
        )
        db.executemany("insert into formulary_links values(?,?,?,?,?,?,?)", forms)
        q(
            "create table basicrx(page integer,last_page integer,label varchar,tier varchar,requirements varchar)"
        )
        db.executemany("insert into basicrx values(?,?,?,?,?)", form)
        q(
            "create table sbc(plan_id varchar primary key,summary_url varchar,summary_sha varchar)"
        )
        db.executemany(
            "insert into sbc values(?,?,?)",
            [(pid, b["source"], b["sha256"]) for pid, b in benefits.items()],
        )
        q("""create table evidence as select plan_id,name,county,network_name,summary_sha,summary_url,
            easy_compare as existing_standard_terms,summary_sha is not null and not easy_compare as additional_benefits,
            basis as formulary_evidence,f.source_sha as formulary_sha,false as premium_ready
            from plans p join formulary_links f using(plan_id)
            left join sbc using(plan_id)""")
        stats = q("""select count(*) offerings,count(distinct plan_id) plans,countif(additional_benefits) benefit_gain,count(distinct plan_id) filter(additional_benefits) benefit_plans,
        countif(summary_sha is not null) exact_sbc_offerings,countif(formulary_sha is not null) carrier_drug_list_offerings,
        countif(formulary_sha is null) web_only_offerings,countif(premium_ready) premium_offerings from evidence""")
        counts = dict(zip([c[0] for c in stats.description], stats.fetchall()[0]))
        require(
            list(counts.values()) == [1750, 128, 114, 13, 168, 793, 957, 0],
            "Aggregate counts " + str(counts),
        )
        counts["formulary_rows"] = len(form)
        print(counts, flush=True)
        with reservation(30000000) as root:
            out = Path(
                tempfile.mkdtemp(
                    prefix="mn2027blue-",
                    dir=data_directory(root / "staging/national-coverage"),
                )
            )
            print(out, flush=True)
            for table in ("evidence", "formulary_links", "basicrx"):
                q(
                    f"copy (from {table} order by all) to ? (compression zstd)",
                    [str(out / (table + ".parquet"))],
                )
            (out / "benefits.json").write_text(json.dumps(benefits, indent=2))
            metadata = {
                "private": True,
                "counts": counts,
                "source_urls": {url: HASHES[k] for k, url in DOCS.items()},
                "retrieval_dates_from_cache_mtime": {
                    k: (RAW / k).stat().st_mtime for k in DOCS
                },
                "prior": str(prior),
                "inputs": hashfile(prior / "metadata.json"),
                "manual_review": "2026-12-25, Blue Plus commercial plan documents index, three network pages and Medica MN 2027 drug list via web reader",
                "failures": {
                    INDEX: "access restriction on local index retrieval, public links reviewed online",
                    BLUE
                    + "individualdruglist2025": "stale source in workbook for 95 IDs",
                    "https://www.medica.com/member-forms/individual/2027-plan-documents/engage-by-medica": "access restriction HTTP 403",
                    "https://portal.medica.com/visitor/sbcsearch/docdisplay?plancode=2027-31616MN0420031-00&uid=FFM.pdf": "access restriction HTTP 403",
                },
                "files": {p.name: hashfile(p) for p in out.iterdir()},
                "scope": "BasicRx is an issuer formulary listing, not drug-specific plan eligibility. Check restrictions, exceptions, changes, network pharmacy, and plan documents. Medica link only. No individual price claims.",
            }
            (out / "metadata.json").write_text(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, default=PRIOR)
    build(parser.parse_args().prior)
