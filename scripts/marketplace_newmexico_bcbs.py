"""Private BCBSNM 2027 county service areas linked to exact on-exchange SBCs."""

import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_illinois import digest, pdf
from scripts.marketplace_kentucky import RAW, SOURCE, unique, urr
from scripts.marketplace_newmexico import COUNTIES, STANDARD
from scripts.national_new_mexico import INDEX, NETWORK, SCHEDULES, plan
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

BOOKS = ROOT / "raw/national-coverage/nm2027-books"
PINS = Path("scripts/national_new_mexico_sources.json")
INDEX_PDF = RAW / "new_mexico-1d1411234691c573"
GUIDE = RAW / "new_mexico-77a5aefb471f1d65"
BOOK_SHA = {
    "bhsa19cnninmp": "290ec052b8c1b77556f2f65572005c8c8137f6bfac9481870f96105b0fe1ccac",
    "bhsh31cnninmp": "871fa7b2b0807f5efa96aeb827ac2cce8f21d21bad4af6ec0986c78b292d350d",
    "ghsa43cnninmp": "c36346e8b6db3d17eadbfa75884af613432d109d58e8bf19a4f0b3b3605021d2",
    "ghsd01cnninmp": "0d19097974420ee0650a884752326a9fc5d553f61eadb0e00cf594efbb81e30e",
    "ghsh30cnninmp": "ad9ae8bba6087a4668b53846507c856b72b039ccf5084dbe8beaae80950bb22b",
    "shsd05cnninmp": "c916657ed223154c8e2aba3a6e145ee681f6b7cdd644c68f2b1b516a2781cbb7",
    "shsh31cnninmp": "384431b09bf85794b8a1ea129ab28581a63ee214ba706b0d75bdd31e66cb0c23",
    "shsh43cnninmp": "24553328a25c9399fda1f3db84ccd4c02c83693129cbe2649a336fdc48a2c2f8",
}


def contract(body, title):
    pages = [" ".join(p.split()) for p in body.split("\f")]
    require(
        title.endswith(" - On Exchange")
        and title in pages[0]
        and "NM478564.0127_I_H_OE" in body,
        "Wrong plan contract",
    )
    (service,) = [
        i
        for i, p in enumerate(pages, 1)
        if "Service Area — The geographic area where BCBSNM is authorized to provide services as a Health Maintenance Organization, which is state-wide and includes all counties in New Mexico."
        in p
    ]
    (residence,) = [
        i
        for i, p in enumerate(pages, 1)
        if "You must reside, or live or work in the geographic Service Area designated by the Plan."
        in p
    ]
    return service, residence


def validate():
    pins = json.loads(PINS.read_bytes())
    require(
        digest(INDEX_PDF) == pins["blue.pdf"]
        and digest(GUIDE) == pins["brochure.pdf"]
        and "coverage in all 33 counties in" in pdf(GUIDE),
        "Product scope",
    )
    links = subprocess.check_output(["pdfinfo", "-url", INDEX_PDF], text=True)
    urls = re.findall(
        r"https://www\.bcbsnm\.com/nm/documents/individual/sbc/2027/sbc-[a-z0-9]+-nm-2027\.pdf",
        links,
    )
    require(len(urls) == 51, "Index layout")
    titles = [
        r.split("On-exchange “Base” Plan")[0]
        .strip()
        .replace("SM", "")
        .removesuffix(" HDHP HSA Eligible")
        for r in pdf(INDEX_PDF).splitlines()
        if "On-exchange “Base” Plan" in r
    ]
    cms = urr("NM", 2027)
    prior = json.loads(STANDARD.read_bytes())["plans"]
    records = unique(
        [
            json.loads(line)
            for line in (BOOKS / "attempts.jsonl").read_text().splitlines()
        ],
        lambda r: r["url"],
    )
    sources = {INDEX: pins["blue.pdf"], NETWORK: pins["brochure.pdf"]}
    sources.update([SOURCE[RAW / "urr2027.zip"]])
    rows = []
    for n, item in zip(SCHEDULES, prior, strict=True):
        url = urls[n - 1]
        path = RAW / ("sbc-" + hashlib.sha256(url.encode()).hexdigest()[:16])
        require(digest(path) == pins[f"sbc/{n}.pdf"], "Review changed SBC")
        sources[url] = digest(path)
        text = pdf(path)
        require(item == plan(text, url, n), "Benefits mismatch")
        if item["variant"] != "Base":
            continue
        pid = item["id"].removesuffix("-01")
        p = cms[pid]
        title = text.splitlines()[1].strip().split("   ")[0].removeprefix(": ")
        plain = title.replace("℠", "")
        require(
            plain in titles
            and p["metal"] in plain
            and p["name"]
            .removesuffix(" HDHP HSA Eligible")
            .replace(" - Off Exchange", " - On Exchange")
            == plain,
            "Review exchange conflict",
        )
        link = re.search(
            r"www\.bcbsnm\.com/nm/documents/individual/bb/2027/bb_([a-z0-9]+)_nm_2027\.pdf",
            text,
        )
        book = "https://" + link[0]
        f = BOOKS / book.split("/")[-1]
        require(
            records[book]["final"] == book
            and records[book]["sha256"] == digest(f) == BOOK_SHA[link[1]],
            "Review contract source",
        )
        service, residence = contract(pdf(f), title)
        sources[book] = digest(f)
        rows.append(
            (
                pid,
                plain,
                p["metal"],
                p["name"],
                p["submission"],
                url,
                digest(path),
                book,
                digest(f),
                service,
                residence,
            )
        )
    require(
        {r[0] for r in rows} == {p for p in cms if p.startswith("75605NM")}
        and len(rows)
        == len({r[0] for r in rows})
        == len({r[7] for r in rows})
        == len(titles)
        == 8,
        "ID coverage",
    )
    return rows, prior, sources, list(records.values())


def run():
    rows, variants, sources, records = validate()
    counties = json.loads(COUNTIES.read_bytes())
    require(
        len(counties) == 33 and all(re.fullmatch("35[0-9]{3}", c) for c in counties),
        "County count",
    )
    with (
        reservation(5000000) as root,
        duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="nm-blue-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        db.execute(
            """create table products(plan_id varchar primary key,name varchar,metal varchar,filing_name varchar,submission varchar,sbc varchar,sbc_sha varchar,contract varchar,source_sha varchar,service_page int,residence_page int)"""
        )
        db.executemany("insert into products values (?,?,?,?,?,?,?,?,?,?,?)", rows)
        db.execute(
            "create table counties(county varchar primary key, county_name varchar,area varchar)"
        )
        db.executemany(
            "insert into counties values (?,?,?)",
            [(k, v[0], v[1]) for k, v in counties.items()],
        )
        db.execute(
            """copy (select 'NM' as state, 2027 as year, *,
  'Blue Cross and Blue Shield of New Mexico' as carrier,
  null::varchar as network_name,null::varchar as network,null::varchar as evidence,
  true as benefits,false as premium_ready,'unverified' as zip_restrictions
  from products cross join counties order by county,plan_id) to ? (format parquet,compression zstd)""",
            [str(out / "plans.parquet")],
        )
        (out / "benefits.json").write_text(
            json.dumps(variants, sort_keys=True, indent=2) + "\n"
        )
        summary = {
            "plans": len(rows),
            "counties": len(counties),
            "offerings": len(rows) * len(counties),
            "variants": len(variants),
            "premiums": 0,
        }
        report = {
            "summary": summary,
            "private": True,
            "source_urls": sources,
            "inputs": {str(k): digest(k) for k in (STANDARD, COUNTIES, PINS)},
            "retrievals": records,
            "files": {p.name: digest(p) for p in out.iterdir()},
            "scope": "Issuer contract statewide service areas only. URR EXCHANGE Yes with Off Exchange filing title preserved. Confirmed by issuer index, exact -01 HIOS exchange SBC and linked contract. ZIP, variant and price eligibility unverified.",
        }
        (out / "metadata.json").write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n"
        )
        print(out, summary)


if __name__ == "__main__":
    run()
