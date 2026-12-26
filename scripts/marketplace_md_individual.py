"""Private Maryland 2027 individual schedules rechecked against approved exhibits."""

import csv
import hashlib
import io
import json
import re
import subprocess
import tempfile
from collections import defaultdict
from compression import zstd
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.marketplace_ak_individual import ZCTA_SHA
from scripts.marketplace_connecticut import URR_SHA
from scripts.marketplace_handoff import ARCHIVE
from scripts.marketplace_kentucky import urr
from scripts.marketplace_newmexico import AGES
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

RAW = ROOT / "raw/national-coverage/md2027"
SITE = Path("site/us/data")
MIA = "https://www.apps.insurance.maryland.gov/ACARateDisclosure/AllRecentDecision.aspx"
LAND = "https://stg-mhbe-www-ak.marylandhbe.com/wp-content/uploads/2026/09/2027-Individual-Market-Plan-Landscape.pdf"
GUIDE = "https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/health-plan-documents/brochure/on-individual-family-plan-brochure-md-en-2027.pdf"
PINS = json.loads(
    Path(__file__).with_name("national_maryland_sources.json").read_bytes()
)
MEMOS = {
    "28137": (
        "CFAP-134943286",
        "4bc1f0c1fac912c031808d6e4a0ae8dfc4c15be0283180b2d0873604d76894ea",
        10,
    ),
    "94084": (
        "CFAP-134943320",
        "f89a8e2ae3d91f1369a89388f6d7e55e749d7368609ee6d7a59343b84b8e0301",
        10,
    ),
    "45532": (
        "CFAP-134943345",
        "0fa3bdde74733ea68ec9c1d1588e03acb4481a09e7dc06025f0b99ba64d637ad",
        10,
    ),
    "90296": (
        "KPMA-134943015",
        "bdbcbdb8fea37d56ba65291e870fcbeb37f1051e07852dbd75e01c58d9ec2a5a",
        9,
    ),
    "72375": (
        "UHLC-134949793",
        "97339d0ebdf46fe31c4f980855f2a92d6f6a348c7c9efad1ee563f52fb1d0929",
        13,
    ),
    "72545": (
        "ATEM-134947362",
        "4cc67e99c684148f18cda9582996e2e7d8e5b7732b45e5e48c30c91e8f9664ee",
        21,
    ),
}
DECISIONS = {
    "decisions.html": "7017449009fe56eeb4bf6fda0f7d763b2cde16b0a3e51a0a863e913038055d67",
    "decisions2.html": "d925545b35055e1520af14812c7aed1de3b3c1de5dbe285ce9a9c4cc9ceddbf7",
}
HELD_TITLES = {"90296MD0610007", "90296MD0610011"}
PARTIAL = {"24009", "24017", "24021"}


def flat(text):
    return " ".join(text.split())


def pages(name, sha=None):
    if sha is None:
        sha = PINS[name]
    path = RAW / name
    if path.exists():
        data = path.read_bytes()
    else:
        with zstd.open(ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst")) as f:
            data = f.read(25_000_001)
    require(
        len(data) <= 25_000_000
        and hashlib.sha256(data).hexdigest() == sha
        and data.startswith(b"%PDF"),
        "MD filing hash " + name,
    )
    return (
        subprocess.check_output(
            ["pdftotext", "-layout", "-", "-"], input=data, timeout=20
        )
        .decode()
        .split("\f")
    )


def no_surcharge(issuer, text):
    literal = {
        "90296": "KFHP does not vary rates in the Maryland individual market for tobacco use.",
        "72545": "Wellpoint will not charge a tobacco surcharge for smokers.",
        "72375": "Since there is no tobacco rating as per MHBE rules",
    }.get(issuer, "We have elected not to rate for tobacco usage.")
    return literal in flat(text).replace("f or", "for")


def decisions():
    records = {}
    for filename, sha in DECISIONS.items():
        path = RAW / filename
        require(hashfile(path) == sha, "MIA decision page")
        text = flat(re.sub("<[^>]*>", " ", path.read_text()))
        for s in text.split("SERFF Tracking Number:")[1:]:
            if "Type of Insurance: Maryland Individual" in s[:110]:
                records[s.split()[0]] = s.split("Decision Documents:")[-1].split(
                    "Decision Date:"
                )[0]
    for issuer, (filing, sha, page) in MEMOS.items():
        require(
            all(
                label in records[filing]
                for label in (
                    "Approved Rate Tables",
                    "Approved Unified Rate Review Template",
                    "Approved Part III Actuarial Memorandum",
                )
            ),
            "Missing MIA approval",
        )
        require(
            no_surcharge(issuer, pages(filing + ".memo", sha)[page - 1]),
            "Missing tobacco rule",
        )


def active(text):
    def field(k):
        (line,) = [flat(x) for x in text.splitlines() if k in flat(x)]
        return line.split(k)[1].split()

    values = zip(
        field("1.4 Plan ID (Standard Component ID)"),
        field("1.5 Metal"),
        field("1.7 Plan Category"),
        field("1.9 Exchange Plan?"),
        strict=True,
    )
    result = {}
    for pid, metal, status, on in values:
        if on == "Yes" and status != "Terminated":
            require(pid not in result, "Duplicate active ID")
            result[pid] = metal
    return result


def bands(text, width=1):
    rows = []
    for line in text.splitlines():
        m = re.search(
            r"(?:^| )(0-14|[1-6]\d|64\+|64 and over|14 and Under) ((?:\$?[\d,]+\.\d{2} *)+)$",
            flat(line),
        )
        if not m:
            continue
        age = {"14 and Under": "0-14", "64 and over": "64+"}.get(m[1], m[1])
        vals = [
            int(v.replace("$", "").replace(",", "").replace(".", ""))
            for v in m[2].split()
        ]
        require(
            len(rows) < 51
            and age == AGES[len(rows)]
            and len(vals) == width
            and min(vals) > 0,
            "MD age or rate cell",
        )
        rows.append(vals)
    require(len(rows) == 51, "Incomplete MD schedule")
    return [list(v) for v in zip(*rows, strict=True)]


def exhibits():
    decisions()
    federal = urr("MD", 2027)
    require(len(federal) == 47, "Unexpected active plan count")
    schedules = {}
    for issuer, (filing, _, _) in MEMOS.items():
        ids = active(pages(filing + ".urrt")[1])
        require(
            set(ids) == {pid for pid, p in federal.items() if p["serff"] == filing},
            "MIA and federal filing mismatch",
        )
        tables = pages(filing + ".rates")

        def add(pid, values, page, name=None, ids=ids, issuer=issuer):
            ref = federal[pid]
            require(
                pid in ids
                and pid not in schedules
                and ref["issuer"] == issuer
                and ref["determination"] == "Not Unreasonable"
                and ref["area_factors"] == dict.fromkeys("1234", 1)
                and (not name or name == ref["name"]),
                "MD premium identity " + pid,
            )
            schedules[pid] = (values, page, ids[pid], ref["name"])

        if issuer == "90296":
            matches = [
                (i, t)
                for i, t in enumerate(tables, 1)
                if "All Other Plans: On Exchange" in flat(t)
            ]
            require(len({flat(t) for _, t in matches}) == 1, "Kaiser schedule conflict")
            page, text = matches[0]
            for pid, col in zip(
                re.findall(r"90296MD\d{7}", text), bands(text, 10), strict=True
            ):
                add(pid, col, page)
        elif issuer == "72545":
            names = re.findall(r"^(72545MD\d{7})\s+([^\n]+)", tables[0], re.MULTILINE)
            for i, ((pid, name), text) in enumerate(
                zip(names, [t for t in tables[1:] if t.strip()], strict=True), 2
            ):
                require(flat(name) in flat(text), "Wellpoint rate page")
                add(pid, bands(text)[0], i, flat(name))
        elif issuer == "72375":
            for i, text in enumerate(tables[2:], 3):
                r = re.search(
                    r"HIOS ID\s+(72375MD\d{7})\s+Marketing Plan Name:\s*([^\n]+)", text
                )
                if r and r[1] in ids:
                    add(r[1], bands(text)[0], i, r[2].strip())
        else:
            for i, text in enumerate(tables[4 : 4 + len(ids)], 5):
                title = (
                    flat(text).split("On Exchange ")[1].split(" Proposed Monthly")[0]
                )
                (pid,) = [p for p in ids if federal[p]["name"] == title]
                add(pid, bands(text)[0], i, title)
    require(schedules.keys() == federal.keys(), "MD exhibit completeness")
    return schedules


PLANS_SHA = "94b39abdd1c205deac7cf7cbc2d4ce2f94138051c802241c4988bcfbd67f615e"
GUIDE_SHA = "53f6c201f85fdc3e3ebec7de545c58f9eae6fbf6cdfc1a508df4d4802dba510d"
AREAS = {
    "28137": "MDS001",
    "72375": "MDS011",
    "72545": "MDS001",
    "45532": "MDS003",
    "94084": "MDS005",
    "90296": "MDS002",
}


def guide_zips(text):
    allowed = set()
    flagged = set()
    for start, end, flag in re.findall(
        r"\b(2\d{4})(?:–(\d\d))?(†?)", text.split("ZIP codes for Maryland")[1]
    ):
        codes = {
            str(i)
            for i in range(int(start), int(start[:3] + end if end else start) + 1)
        }
        require(codes and not codes & allowed, "Overlapping or inverted ZIP range")
        allowed.update(codes)
        if flag:
            flagged.update(codes)
    return allowed, flagged


def geography(counties):
    landscape = flat(pages("plans.pdf", PLANS_SHA)[2])
    require(
        "In 2027, CareFirst, United Healthcare (UHC), and Wellpoint are statewide."
        in landscape
        and "Kaiser has partial services areas in Charles, Calvert, and Frederick Counties."
        in landscape,
        "Exchange geography changed",
    )
    allowed, flagged = guide_zips(pages("guide.pdf", GUIDE_SHA)[19])
    require(len(allowed) == 378 and len(flagged) == 7, "Kaiser ZIP guide changed")
    census = ROOT / "raw/parity20/zipcounty"
    require(hashfile(census) == ZCTA_SHA, "MD Census control")
    land = defaultdict(set)
    with census.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f, delimiter="|"):
            if r["GEOID_COUNTY_20"] in PARTIAL and int(r["AREALAND_PART"]) > 0:
                land[r["GEOID_COUNTY_20"]].add(r["GEOID_ZCTA5_20"])
    archive = ROOT / "raw/national-discovery/2026-10-20-synthesis.zip"
    require(hashfile(archive) == ARCHIVE, "CMS geography archive")
    names = {
        n[0].removesuffix(" County").upper().replace("ST.", "SAINT").replace("'", ""): c
        for c, n in counties.items()
    }
    scope = defaultdict(set)
    limited = {}
    with (
        ZipFile(archive) as z,
        z.open("2026-10-20-RBIS.zip") as stream,
        ZipFile(stream) as rb,
        ZipFile(
            io.BytesIO(rb.read("RBIS.ISSUER_SERVICE_AREA_20261020163407.zip"))
        ) as sub,
    ):
        for line in sub.read(sub.namelist()[0]).decode("cp1252").splitlines():
            x = line.split("|")
            issuer = x[0]
            if issuer not in AREAS or x[8] != "Individual" or x[1] != AREAS[issuer]:
                continue
            if x[3] == "Yes":
                require(
                    issuer in {"28137", "72375", "72545"} and not x[4] and x[5] == "No",
                    "Statewide service area mismatch",
                )
                scope[issuer].update(counties)
                continue
            c = names[x[4]]
            require(c not in scope[issuer], "Repeated service area")
            scope[issuer].add(c)
            if x[5] == "Yes":
                require(issuer == "90296" and c in PARTIAL, "Unexpected partial county")
                limited[c] = set(x[6].split(",")) & (allowed - flagged) & land[c]
            else:
                require(x[5] == "No", "Unknown county scope")
    split = {"24031", "24033"}
    require(
        scope["45532"] == set(counties) - split
        and scope["94084"] == split
        and scope["90296"]
        == PARTIAL | split | {"24003", "24005", "24013", "24025", "24027", "24510"}
        and limited.keys() == PARTIAL,
        "Issuer area mismatch",
    )
    return scope, limited


def rows_by_scope():
    base = SITE / "MD.json"
    require(
        hashfile(base)
        == "7503176489f50ab16d7a0508f6c98cd862cd2e38f3ba351dbb16309d2fd70682",
        "MD county key",
    )
    counties = json.loads(base.read_bytes())
    scope, limited = geography(counties)
    schedules = exhibits()
    titles = {
        pid: flat(pages("kp/" + pid + "-01-en-2027.pdf")[0]) for pid in HELD_TITLES
    }
    result = {False: [], True: []}
    controls = {}
    for c, (county, area, _) in counties.items():
        path = SITE / "MD27" / (c + ".json")
        controls[c] = hashfile(path)
        catalog = json.loads(path.read_bytes())
        expected = {pid for pid in schedules if c in scope[pid[:5]]}
        require(
            catalog["year"] == 2027
            and len(expected) == len(catalog["plans"])
            and expected == {p["id"] for p in catalog["plans"]},
            "MD county catalog mismatch " + c,
        )
        for p in catalog["plans"]:
            pid = p["id"]
            issuer = pid[:5]
            amounts, page, metal, title = schedules[pid]
            filing, memo, memo_page = MEMOS[issuer]
            if pid in titles:
                require(
                    "01/01/2027 : " + p["name"] + " Coverage for:" in titles[pid],
                    "Kaiser title evidence",
                )
            else:
                require(title == p["name"], "Title mismatch " + pid)
            require(
                p["rates"] == {area: amounts}
                and metal == p["metal"]
                and p["links"]["Approved rates · " + filing] == MIA,
                "Rate control " + pid,
            )
            restricted = issuer == "90296" and c in PARTIAL
            require(bool(p.get("zips")) == restricted, "ZIP control " + pid)
            row = {
                "state": "MD",
                "year": 2027,
                "county": c,
                "county_name": county,
                "area": area,
                "plan_id": pid,
                "name": p["name"],
                "filing_name": title,
                "carrier": p["issuer"],
                "metal": metal,
                "amounts": amounts,
                "source_url": MIA,
                "source_sha": PINS[filing + ".rates"],
                "source_page": page,
                "filing": filing,
                "tobacco_source_sha": memo,
                "tobacco_page": memo_page,
                "service_area": AREAS[issuer],
            }
            if restricted:
                row["zips"] = sorted(set(p["zips"]) & limited[c])
                require(row["zips"], "No verified ZIP")
            result[restricted].append(row)
    require(
        len(result[False]) == 872 and len(result[True]) == 30, "MD package completeness"
    )
    return result, controls


def page(rows, restricted):
    data = {}
    for r in rows:
        data.setdefault(r["county"], [r["county_name"], r["area"], []])[2].append(
            [
                r["plan_id"],
                r["name"],
                r["carrier"],
                r["metal"],
                f"{r['filing']} p. {r['source_page']}",
                r["amounts"],
                r["amounts"],
                r.get("zips"),
                MIA,
            ]
        )
    html = Path(__file__).with_name("marketplace_individual.html").read_text()
    note = (
        "Kaiser partial counties only. Choose a county and a verified ZIP. Other ZIPs remain unconfirmed."
        if restricted
        else "Full county schedules only. Partial Kaiser areas are separate."
    )
    html = (
        html.replace(
            "New Mexico Office of Superintendent of Insurance 2027 workbook",
            "Maryland Insurance Administration 2027 decisions",
        )
        .replace("New Mexico", "Maryland")
        .replace("source column", "filing page")
        .replace("View filed rates", "Find decision")
        .replace(
            "The regulator lists the same amounts for tobacco and non-tobacco use.",
            "Approved actuarial memos specify no tobacco surcharge. Catastrophic plans require eligibility. "
            + note,
        )
    )
    if restricted:
        html = html.replace(
            "<label>Age band",
            '<label>ZIP code<select id="zip"></select></label><label>Age band',
        )
        html = html.replace(
            "rows.filter(r=>metal",
            "rows.filter(r=>r[7].includes(zip.value)).filter(r=>metal",
        )
        hook = "county.onchange=age.onchange=metal.onchange=render;render();"
        require(hook in html and "includes(zip.value)" in html, "MD ZIP selector")
        html = html.replace(
            hook,
            """const zip=document.getElementById('zip');
function refresh(){
 zip.replaceChildren();zip.add(new Option('Select ZIP',''));
 for(const v of [...new Set(data[county.value][2].flatMap(r=>r[7]))].sort())zip.add(new Option(v,v));
 zip.value='';render();
}
county.onchange=refresh;zip.onchange=age.onchange=metal.onchange=render;refresh();""",
        )
    return html.replace(
        "PLAN_DATA",
        json.dumps([data, {}, AGES, MIA], separators=(",", ":")).replace(
            "<", r"\u003c"
        ),
    )


def package(d, root, rows, restricted, controls):
    prefix = "md-restricted-" if restricted else "md-individual-"
    out = Path(
        tempfile.mkdtemp(
            prefix=prefix, dir=data_directory(root / "staging/national-coverage")
        )
    )
    dest = data_directory(out / "MD") / "individual.parquet"
    d.execute(
        """copy (select * exclude(amounts),null::varchar standard_terms,unnest(?) age_band,
      unnest(amounts) monthly_cents,unnest(amounts) tobacco_monthly_cents
      from (select rec.* from unnest(?) t(rec))) to ? (format parquet,compression zstd)""",
        [AGES, rows, str(dest)],
    )
    plans, pairs, cells, unique_cells, valid = d.execute(
        """select count(distinct plan_id),count(distinct(county,plan_id)),count(*),count(distinct(county,plan_id,age_band)),
       bool_and(monthly_cents>0 and monthly_cents=tobacco_monthly_cents) from read_parquet(?)""",
        [str(dest)],
    ).fetchone()
    require(
        valid
        and cells == unique_cells == pairs * 51
        and (plans, pairs) == ((10, 30) if restricted else (47, 872)),
        "MD cell integrity",
    )
    if restricted:
        sums = d.execute(
            """select county,min(len(zips)),max(len(zips)),count(distinct zips) from read_parquet(?) group by county order by county""",
            [str(dest)],
        ).fetchall()
        require(
            sums == [("24009", 8, 8, 1), ("24017", 16, 16, 1), ("24021", 21, 21, 1)],
            "MD ZIP coverage",
        )
    web = out / "index.html"
    web.write_text(page(rows, restricted))
    inputs = {
        **DECISIONS,
        "plans.pdf": PLANS_SHA,
        "guide.pdf": GUIDE_SHA,
        "zipcounty": ZCTA_SHA,
        "synthesis.zip": ARCHIVE,
        "urr2027.zip": URR_SHA,
    }
    for filing, memo, _ in MEMOS.values():
        inputs[filing + ".memo"] = memo
        for ext in (".rates", ".urrt"):
            inputs[filing + ext] = PINS[filing + ext]
    for pid in HELD_TITLES:
        key = "kp/" + pid + "-01-en-2027.pdf"
        inputs[key] = PINS[key]
    meta = {
        "private": True,
        "requires_zip5": restricted,
        "individual": {"MD": hashfile(dest)},
        "web": hashfile(web),
        "plans": plans,
        "plan_counties": pairs,
        "age_cells": cells,
        "sources": [MIA, LAND, GUIDE],
        "inputs": inputs,
        "catalog_controls": controls,
        "service_areas": AREAS,
        "limitations": [
            "Gross individual premiums. Catastrophic eligibility and address availability require confirmation.",
            "Maryland approved decision attachments govern. CareFirst exhibits retain proposed headings.",
            "CMS preliminary areas corroborate issuer splits in the county catalog. 2027 exchange landscape confirms carrier footprints.",
            "Kaiser uses current SBC marketing names where filing titles differ. No benefit terms inferred.",
            "The partial county package requires county and ZIP. ZIPs must also pass issuer guide, CMS area, local catalog and Census land checks. Marked ranges excluded.",
        ],
    }
    manifest = out / "manifest.json"
    manifest.write_text(json.dumps(meta, indent=2))
    print(out, hashfile(manifest), plans, pairs, cells)


def main():
    with (
        reservation(30_000_000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "300MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        schedules, controls = rows_by_scope()
        for restricted, rows in schedules.items():
            package(d, root, rows, restricted, controls)


if __name__ == "__main__":
    main()
