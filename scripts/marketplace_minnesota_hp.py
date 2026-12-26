"""Validate HealthPartners exchange benefits and directory coverage separately from price evidence."""

import argparse
import hashlib
import html
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

import duckdb
import pdfplumber

from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

RAW = ROOT / "raw/national-coverage/mn2027dir"
PRIOR = ROOT / "staging/national-coverage/mn2027-6ifkjhfd"
DIRECTORIES = {
    "hp.html": "https://www.healthpartners.com/insurance/members/insurance-plan-documents/individual-family/minnesota/",
    "select.pdf": "https://www.healthpartners.com/content/dam/plan/d2c/individual-growth-retention/individual-directory-mn-py2027-select.pdf",
    "peak.pdf": "https://www.healthpartners.com/content/dam/plan/d2c/individual-growth-retention/individual-directory-mn-py2027-peak.pdf",
    "cornerstone.pdf": "https://www.healthpartners.com/content/dam/plan/d2c/individual-growth-retention/individual-directory-mn-py2027-cornerstone.pdf",
    "alpine.pdf": "https://www.healthpartners.com/content/dam/plan/d2c/individual-growth-retention/individual-directory-mn-py2027-alpine.pdf",
}
HASHES = {
    "alpine.pdf": "4cac40707e0bee956b4b985f13df5b3fb66092fa529b5af9a541358e2d59f26d",
    "bch-10313-mn-ind-ie919-27.pdf": "bfc6217ee4bd58205fddb470ae3522510be085ea56cc88639e8827fb4384738e",
    "bch-10313-mn-ind-ie922-27.pdf": "46927926215fbf2a6f77527195a88e20960d3e3361b67954e1f54591672a7b53",
    "bch-10313-mn-ind-if013-27.pdf": "b317fbee2b4800f6e7fdc0b37de09b863c40ac4defa8d9e87ee9bd3180f0bcad",
    "bch-9001-mn-ind-ie949-27.pdf": "54f4cdea5134972df84c894ac6ed32a93105edd5f1f604d1ce22d0508db8ec6f",
    "bch-9001-mn-ind-ie964-27.pdf": "0a6ae4cd5eee88d856112dc8804609a8c6d405bc789fd7b09e27ca932890362d",
    "bch-9001-mn-ind-if022-27.pdf": "39c13cf33e6457b81dee5843c68df79199c4bbde1735812d3c2b4b9bd4926c49",
    "cornerstone.pdf": "465d8278df950cebe13b02dcbbe5b96d59b4ef72e7e8f726a490bcd6e2b75cca",
    "hp.html": "36db24a57e7ba806614dedfa47415d540bad2da476aa0564e5d8090fdb0f7ac9",
    "ie778.pdf": "b438ad776ac0e5d7251f17a4e5eaae46e6564fe7b9702e92cb42e8e908d5b5e3",
    "ie781.pdf": "b271f1675ac9a72e265f706df9bd9a5cb697d2f9a9a5fbc46ec30cca7786aca1",
    "ie784.pdf": "6e9b75a97df81a2b027e1710624734c98949dfb98c8a777d34419a741543ff9b",
    "ie790.pdf": "da2395256291e29784ef613ff30e658d53dd04f7c678df8d49f272c9349b81f0",
    "ie799.pdf": "ea8d04ebaaf5b3845421b4ec9247bc3957f7af2c5078cde85feb7182bdd71064",
    "ie805.pdf": "b8a4c4c99cdbd57ee29080e637b3358fc8286e74c17836ed9fd6de478f41d960",
    "ie814.pdf": "4a5a2877a28b9363e28c2e71ad3f63755207d8bbbfa623dc2e2899f3c196a744",
    "ie820.pdf": "13fc12f56ed99516312e7d1695a3473b6df83440488e1a445f8a89ac516e264d",
    "ie829.pdf": "99a898d04c1a50d3f39a55b54467cb5af64d981799590959656ea0c9ea9ca2e2",
    "ie835.pdf": "4ff72f788a9a435ddd8ec7a2413c0637b73a539abd932043ea252fdec6ac984e",
    "ie874.pdf": "0bd6f1b76632ba76e2122824c576b1eb6dac108ea4b272b74dac425dfe1f19d1",
    "ie880.pdf": "039f11dd17a1d7241c3f891c07fa0be1ff7df1616f0207df16ccbdd1193fdf2a",
    "ie889.pdf": "d41dd0fa3cb38265a81f40d316f989a3a832a7ef363c1022cf35450d32ad3506",
    "ie895.pdf": "13591408b6e8b5619cc0e9fbfd7e9041d4ede1f046109bde283d7fa6da3cc15b",
    "ie943.pdf": "59f183957bd73dfa0d6d52b41596f2971436458fe97023ffaba55be9d29212f0",
    "ie946.pdf": "fd8c5d1461d261390648ce86821a18bc43dbf722909aab6840d5484a9a5c547a",
    "ie952.pdf": "5063f85866a231b0764b972affb5f571b2d9a35c4789a73ed4ceea774e4bb0f9",
    "ie958.pdf": "2fc61c5144875244bcb730f41423ff1062ba19b48e47c00d24a8ac478fea0c16",
    "ie982.pdf": "9827708a5b971af6595dff7d7bd7fab58ed747f3013d00eed4e0ae470c285f88",
    "ie988.pdf": "c998a38edd58b6f3d571f55bb27b841b0bf86964d90de78fb392ed9a7b421a51",
    "if010.pdf": "17cd4aa4cf4cf272c74629f81add9e17408d38cbaa24ccd00429db312ce1cd37",
    "if016.pdf": "f7f58274b4a51da07d0b26b7b520d3f714a5b1cf56e75159443438d0c370800d",
    "if019.pdf": "f1e2247df24c6ba1c0c19bf288f6087a966bc3c487787be993f35716672e8706",
    "if025.pdf": "3161e0787467dc106a23f2fad3d28a0cd5ed1593039495b65f741879c4d65a07",
    "peak.pdf": "6d796f51dbca06949334132d9687e1e26d26f82fabfd421e8997746ea997252a",
    "select.pdf": "214f76d4c52d023aacb446ff1d9a54704cadbbfbfb27582af4a0b3bb7d33f058",
}
COUNTS = {
    "Alpine": (53, 911),
    "Peak": (11, 421),
    "Cornerstone": (10, 84),
    "Select": (6, 193),
}


def acquire(url):
    filename = next(
        (name for name, source in DIRECTORIES.items() if url == source),
        url.split("/")[-1],
    )
    digest = HASHES[filename]
    path = RAW / filename
    if not path.exists():
        time.sleep(1)
        with urlopen(url, timeout=20) as response:
            data = response.read(7_000_001)
        require(
            len(data) <= 7_000_000 and hashlib.sha256(data).hexdigest() == digest,
            "Review document " + url,
        )
        with reservation(8_000_000):
            data_directory(RAW)
            with tempfile.TemporaryDirectory(dir=RAW) as temp:
                draft = Path(temp) / "file"
                draft.write_bytes(data)
                draft.rename(path)
    require(hashfile(path) == digest, "Unexpected document " + filename)
    return path


def index(text):
    docs = {}
    for network, section in re.findall(
        r'heading-text="(Alpine|Select|Peak|Cornerstone) on-exchange plans".*?<tbody>(.*?)</tbody>',
        text,
        re.DOTALL,
    ):
        for line in section.split("</tr>"):
            m = re.search(r'<th scope="col">(.*?)</th>', line)
            if not m:
                continue
            name = " ".join(html.unescape(re.sub("<[^>]+>", "", m[1])).split())
            if (
                name
                in {
                    "HealthPartners Easy Compare Gold Rx Copay",
                    "HealthPartners Easy Compare Silver Rx Copay",
                }
                and network == "Peak"
            ):
                name += " Peak"
            links = re.findall(
                r'href="(https://www.healthpartners.com/content/dam/plan/[^"]+?/2027/[^"]+.pdf)"',
                line,
            )
            if len(links) == 3:
                docs.setdefault((network, name), []).append(links)
    return docs


def directory(name):
    path = RAW / (name.lower() + ".pdf")
    text = subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)
    pages = text.split("\f")
    intro = " ".join(pages[1].split())
    area = re.search(
        r"This directory is for Minnesota residents living in (?:the following counties: )?(.+?)(?: counties)?\. This directory is current as of Oct\. 1, 2026\.",
        intro,
    )
    require(
        area and "HealthPartners® " + name in intro, "Directory introduction mismatch"
    )
    counties = {
        county.lower().replace("saint louis", "st. louis")
        for county in re.split(r", (?:and )?| and ", area[1])
    }
    return counties, pages, intro


def provider_pages(name, pages):
    require(
        name in pages[0]
        and "Provider Directory" in pages[0]
        and "2027" in pages[0]
        and len(pages) - 1 == COUNTS[name][1],
        "Unexpected directory",
    )
    toc = {}
    for entry, category in (
        (name + " network providers", "providers"),
        ("Hospitals & outpatient surgery centers", "hospitals_and_surgery"),
        ("Skilled Nursing Facilities", "nursing"),
        ("residential treatment centers", "residential"),
        ("Urgent/after-hours care", "urgent"),
        ("Convenience Care Clinics", "convenience"),
    ):
        match = re.search(
            re.escape(entry) + r".*?\.(\s*\d+)\s*$", pages[2], re.MULTILINE
        )
        if match:
            toc[int(match[1])] = category
    require(
        toc.get(5) == "providers" and "hospitals_and_surgery" in toc.values(),
        "Unrecognized directory sections",
    )
    for idx, page in enumerate(pages[:-1], 1):
        if idx < 5:
            continue
        section = toc[max(s for s in toc if s <= idx)]
        for postal in sorted(set(re.findall(r", MN (5[56]\d{3})\b", page))):
            yield name, section, postal, idx


def tables(page):
    return page.filter(
        lambda o: o["object_type"] != "rect" or o["width"] < 2 or o["height"] < 2
    ).extract_tables({"text_x_tolerance": 1})


LABELS = (
    "Primary care visit",
    "Specialist visit",
    "Preventive care",
    "Diagnostic test",
    "Imaging",
    "Generic drugs",
    "Preferred brand",
    "Non-preferred brand",
    "Specialty drugs",
    "Facility fee (e.g., ambulatory",
    "Physician/surgeon fees",
    "Emergency room",
    "Emergency medical",
    "Urgent care",
    "Facility fee (e.g., hospital",
    "Physician/surgeon fees",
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
    "Children’s eye",
    "Children’s glasses",
    "Children’s dental",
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


def clean(text):
    return " ".join((text or "").split())


def limits(value):
    match = re.match(
        r"In-network(?: medical/pharmacy)?:\s*\$([\d,]+) Individual/\s*\$([\d,]+) Family",
        clean(value),
    )
    require(match is not None, "Review limits " + str(value))
    return [int(v.replace(",", "")) for v in match.groups()]


def sbc(path, pid, name):
    text = subprocess.check_output(
        ["pdftotext", "-layout", "-f", "1", "-l", "2", path, "-"], text=True
    )
    header = text.splitlines()
    require(
        "01/01/2027-12/31/2027" in header[0]
        and header[1]
        .split("Coverage for:")[0]
        .strip()
        .removeprefix("HealthPartners:")
        .strip()
        == name
        and pid + "-01" in text.split("\f")[0]
        and ("PSBC-" + path.stem.upper() + "-270101") in text,
        "Plan identity mismatch " + pid,
    )
    result = {}
    fields = {}
    labels = []
    with pdfplumber.open(path, pages=range(1, 7)) as doc:
        for page in doc.pages:
            for t in tables(page):
                if len(t[0]) == 3:
                    for q, a, detail in t:
                        if q and a:
                            fields[clean(q)] = clean(a)
                if (
                    len(t[0]) != 5
                    or not t[0][1]
                    or not "Services You May Need" in clean(t[0][1])
                ):
                    continue
                require(
                    clean(t[1][2]).startswith("Network Provider")
                    and clean(t[1][3]).startswith("Out-of-Network"),
                    "Provider headers",
                )
                for row in t[2:]:
                    if not row[1]:
                        require(6 <= len(labels) <= 9, "Review continued service")
                        continue
                    label = clean(row[1])
                    key = SERVICES[len(labels)]
                    require(
                        label.startswith(LABELS[len(labels)]),
                        "Service drift " + pid + " " + label,
                    )
                    labels.append(label)
                    if key in {
                        "generic",
                        "preferred",
                        "nonpreferred",
                        "specialty",
                        "child_dental",
                    }:
                        continue
                    require(all(row[2:]), "Incomplete service " + key)
                    result[key] = {
                        "service": label,
                        "in_network": clean(row[2]),
                        "out_of_network": clean(row[3]),
                        "limitations": clean(row[4]),
                        "page": page.page_number,
                    }
    require(len(labels) == 30 and len(result) == 25, "Service totals")
    ded = limits(fields["What is the overall deductible?"])
    maximum = limits(fields["What is the out-of-pocket limit for this plan?"])
    require(
        f"${ded[0]:,}" in name
        and ded[1] == 2 * ded[0]
        and maximum[1] == 2 * maximum[0]
        and maximum[0] >= ded[0],
        "Limits disagree",
    )
    require("after your deductible has been met" in text, "Cost basis")
    return {
        "variant": "01",
        "deductible": ded,
        "maximum": maximum,
        "questions": fields,
        "cost_basis": "after deductible where applicable unless stated otherwise",
        "medical": result,
    }


def compare(path, expected):
    text = subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)
    code = path.stem.split("-")[-2].upper()
    require("(" + code + "-27)" in text.split("\f")[0], "Chart identifier mismatch")
    matched = [
        int(n.replace(",", ""))
        for n in re.findall(
            r"Network Benefits\s+Out-of-Network Benefits\s+\$([\d,]+)", text
        )
    ]
    require(matched[:4] == list(expected[:4]), "Chart and exchange limits disagree")
    combined = "The first four mental health visits, Primary Care visits and convenience clinic visits (whether in person or via Telehealth) combined in a Calendar Year are covered at 100% of the Charges incurred, not subject to the Deductible."
    require(
        combined in clean(text)
        and f"Copayment of ${expected[4]} per visit." in clean(text),
        "Review shared visit pool",
    )
    return {
        "chart": path.name,
        "limits": matched[:4],
        "annual_shared_free_visits": 4,
        "shared_services": ["mental_health", "primary", "convenience_clinic"],
        "includes_telehealth": True,
        "limitations": "Only qualifying services. Ancillary services including labs and imaging may incur charges.",
    }


def source_plans(db, prior):
    manifest = json.loads((prior / "metadata.json").read_bytes())
    for table in ("plans", "benefits"):
        path = prior / (table + ".parquet")
        require(hashfile(path) == manifest["files"][path.name], "Prior mismatch")
        db.read_parquet(str(path)).create_view("mn_" + table)
    plans = db.sql(
        "from mn_plans select plan_id,name,network_name,county,county_name,easy_compare where carrier like 'HealthPartners%' order by plan_id,county"
    ).fetchall()
    require(
        len(plans) == 750 and len({r[0] for r in plans}) == 33, "Review MNsure plans"
    )
    return plans


def validate_network(name, plans):
    file = name.lower() + ".pdf"
    path = acquire(DIRECTORIES[file])
    counties, pages, intro = directory(name)
    title = "HealthPartners " + name + " Network"
    roster = [r for r in plans if r[2] == title]
    expected = {code.lower().removesuffix(" county") for _, _, _, _, code, _ in roster}
    require(
        len(counties) == COUNTS[name][0] and counties == expected,
        "Directory and exchange counties disagree",
    )
    for pid in {r[0] for r in roster}:
        require(
            {r[4].lower().removesuffix(" county") for r in roster if r[0] == pid}
            == counties,
            "Partial county deployment",
        )
    live = re.search(r"visit (healthpartners\.com/[a-z]+)", intro)[1]
    return {
        "network_name": title,
        "url": DIRECTORIES[file],
        "sha256": hashfile(path),
        "lookup": "https://www." + live,
        "directory_as_of": "2026-10-01",
        "service_counties": sorted(counties),
        "plans": len({r[0] for r in roster}),
        "offerings": len(roster),
    }, list(provider_pages(name, pages))


def build(prior=PRIOR):
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "500MB", "max_temp_directory_size": "0GB"}
    ) as db:
        plans = source_plans(db, prior)
        lookup = index(acquire(DIRECTORIES["hp.html"]).read_text())
        directories = {}
        pages = []
        for net in COUNTS:
            directories[net], refs = validate_network(net, plans)
            pages.extend(refs)
        source_urls = {v: HASHES[k] for k, v in DIRECTORIES.items()}
        benefits = {}
        comparisons = {}
        document_links = []
        for pid, name, network, easy in sorted(
            {(r[0], r[1], r[2], r[5]) for r in plans}
        ):
            net = network.split()[1]
            (links,) = lookup[(net, name)]
            sbc_url, contract, chart_url = links
            url = chart_url if easy else sbc_url
            path = acquire(url)
            digest = hashfile(path)
            source_urls[url] = digest
            document_links.append(
                (pid, name, net, sbc_url, contract, chart_url, url, digest)
            )
            if easy:
                expected = db.execute(
                    "select deductible,deductible_family,oop,oop_family,primary_after_four from mn_benefits where plan_id=?",
                    [pid],
                ).fetchone()
                comparisons[pid] = compare(path, expected)
            else:
                benefits[pid] = {
                    **sbc(path, pid, name),
                    "name": name,
                    "source": url,
                    "sha256": digest,
                }
        require(
            len(benefits) == 24 and len(comparisons) == 9 and len(source_urls) == 35,
            "Check HP file counts",
        )
        q = db.execute
        q(
            "create table documents(plan_id varchar primary key,name varchar,directory_key varchar,sbc_url varchar,contract_url varchar,chart_url varchar,reviewed_file varchar,sha256 varchar)"
        )
        db.executemany("insert into documents values(?,?,?,?,?,?,?,?)", document_links)
        q(
            "create table directory_pages(directory_key varchar,section varchar,postal_code varchar,page integer)"
        )
        db.executemany("insert into directory_pages values(?,?,?,?)", pages)
        q("""create table evidence as select p.plan_id,p.name,p.county,p.network_name,d.directory_key,
         p.easy_compare as existing_standard_terms,not p.easy_compare as additional_benefits, false as premium_ready,d.sha256 as benefit_source_sha
         from mn_plans p join documents d using(plan_id,name)""")
        counts = q("""select count(*) offerings,count(distinct plan_id) plans,countif(additional_benefits) benefit_gain,
        countif(existing_standard_terms) easy_checked,countif(premium_ready) premium_ready,
        (select count(*) from directory_pages) page_zip_pairs,(select count(distinct postal_code) from directory_pages) directory_zips from evidence""")
        result = dict(zip([c[0] for c in counts.description], counts.fetchall()[0]))
        print(result, flush=True)
        require(
            result["benefit_gain"] == 528 and result["offerings"] == 750,
            "Unexpected totals",
        )
        with reservation(30000000) as root:
            out = Path(
                tempfile.mkdtemp(
                    prefix="mn2027hp-",
                    dir=data_directory(root / "staging/national-coverage"),
                )
            )
            print(out, flush=True)
            for table in ["documents", "directory_pages", "evidence"]:
                q(
                    f"copy (from {table} order by all) to ? (compression zstd)",
                    [str(out / (table + ".parquet"))],
                )
            for label, data in [
                ("benefits", benefits),
                ("checks", comparisons),
                ("directories", directories),
            ]:
                (out / (label + ".json")).write_text(json.dumps(data, indent=2))
            metadata = {
                "private": True,
                "counts": result,
                "source_urls": source_urls,
                "files": {p.name: hashfile(p) for p in out.iterdir()},
                "prior": str(prior),
                "inputs": hashfile(prior / "metadata.json"),
                "retained_mtime": {
                    name: (RAW / name).stat().st_mtime for name in HASHES
                },
                "scope": "2027 exchange base summaries and directory page references only. No verification of individual providers or negotiated prices.",
                "acquisition_notes": "Initial 1.5 MB limit insufficient for 24 SBCs. Reviewed sizes, capped and retrieved individual PDFs successfully.",
            }
            (out / "metadata.json").write_text(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, default=PRIOR)
    build(parser.parse_args().prior)
