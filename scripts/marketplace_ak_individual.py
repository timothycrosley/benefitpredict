"""Private Alaska 2027 comparisons. Always require both county and ZIP prefix."""

import csv
import io
import json
import tempfile
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.marketplace_federal_individual import (
    AGES,
    PINS,
    SITE,
    URL,
    benefits,
    inputs,
    page,
    terms,
)
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

# CMS Alaska rating area table reviewed 2026-12-25, page last changed 2024-09-10.
GRA = "https://www.cms.gov/cciio/programs-and-initiatives/health-insurance-market-reforms/ak-gra"
PREFIX = {"995": "1", "996": "2", "997": "2", "998": "3", "999": "3"}
GAZETTEER = "2025_Gaz_counties_national.zip"
GAZ_SHA = "4c90d0f805779923b5958ab13d0c1e9b99fe4932b786bfcf75dd739bb2dcb4ea"
ZCTA_SHA = "3ed41278d637dc249e0323306f68be8a6c234e3090f4de88ef328dee71aeaaaf"
NOTE = "Choose the county and first three digits of your residential ZIP. Choices require land overlap in the 2020 Census ZIP Code Tabulation Areas. These approximate postal boundaries and cannot establish address or plan eligibility. Unlisted combinations are unknown."


def intersections(records):
    result = defaultdict(lambda: defaultdict(set))
    for row in records:
        county, zcta = row["GEOID_COUNTY_20"], row["GEOID_ZCTA5_20"]
        if not county.startswith("02") or not zcta or int(row["AREALAND_PART"]) <= 0:
            continue
        require(zcta[:3] in PREFIX and len(zcta) == 5 and zcta.isdigit(), "AK ZIP code")
        result[county][zcta[:3]].add(zcta)
    return result


def places():
    folder = ROOT / "raw/parity20"
    gaz = folder / GAZETTEER
    cross = folder / "zipcounty"
    require(
        hashfile(gaz) == GAZ_SHA and hashfile(cross) == ZCTA_SHA,
        "AK Census source drift",
    )
    with ZipFile(gaz) as z, z.open(GAZETTEER.replace(".zip", ".txt")) as f:
        counties = {
            r["GEOID"]: r["NAME"]
            for r in csv.DictReader(io.TextIOWrapper(f), delimiter="|")
            if r["USPS"] == "AK"
        }
    with cross.open(encoding="utf-8-sig") as f:
        prefixes = intersections(csv.DictReader(f, delimiter="|"))
    catalog = json.loads((SITE / "AK.json").read_bytes())
    require(
        len(counties) == 30
        and counties.keys() == catalog.keys() == prefixes.keys()
        and sum(map(len, prefixes.values())) == 47,
        "AK geographic scope",
    )
    for county, (name, areas, stem) in catalog.items():
        require(
            counties[county] == name and areas == PREFIX,
            "AK county or CMS rating mapping",
        )
        yield county, name, stem, prefixes[county]


def allowed(attrs, areas, county):
    result = set()
    for pid, a in attrs.items():
        key = ("AK", pid[:5], a["ServiceAreaId"])
        matches = [areas[key + (c,)] for c in ("", county) if key + (c,) in areas]
        if matches:
            require(matches == [()], "AK ambiguous or partial service area")
            result.add(pid)
    return result


def prepare():
    source, areas, values = inputs()
    attrs = {pid: r for pid, r in source.items() if r["StateCode"] == "AK"}
    costs = benefits(attrs)
    rows, designs, data = [], {}, {}
    for county, name, stem, prefixes in places():
        pack = json.loads((SITE / "AK" / (stem + ".json")).read_bytes())
        plans = pack["plans"]
        pids = {p["id"] for p in plans}
        require(
            pack["year"] == 2027
            and len(pids) == len(plans)
            and pids == allowed(attrs, areas, county),
            "AK county eligibility",
        )
        for p in plans:
            pid = p["id"]
            a = attrs[pid]
            design = terms(a, p, costs[pid])
            require(
                designs.setdefault(pid, design) == design
                and p["metal"] == a["MetalLevel"]
                and p["name"] == a["PlanMarketingName"]
                and not p.get("zips"),
                "AK product drift",
            )
            for prefix, zctas in sorted(prefixes.items()):
                region = PREFIX[prefix]
                fees = values[pid, region]
                base, tobacco = map(list, zip(*(fees[k] for k in AGES), strict=True))
                require(base == p["rates"][region], "AK published schedule mismatch")
                data.setdefault(county + prefix, [name, region, []])[2].append(
                    [
                        pid,
                        p["name"],
                        p["issuer"],
                        p["metal"],
                        region,
                        base,
                        tobacco,
                        None,
                    ]
                )
                rows.append(
                    {
                        "state": "AK",
                        "year": 2027,
                        "county": county,
                        "county_name": name,
                        "area": region,
                        "zip3": prefix,
                        "zcta5s": sorted(zctas),
                        "zip_restrictions": "",
                        "plan_id": pid,
                        "carrier": p["issuer"],
                        "name": p["name"],
                        "metal": p["metal"],
                        "network_id": a["NetworkId"],
                        "service_area": a["ServiceAreaId"],
                        "standard_terms": json.dumps(design, separators=(",", ":")),
                        "base": base,
                        "tobacco": tobacco,
                    }
                )
    require(
        len(rows) == 444
        and designs.keys() == attrs.keys()
        and len(designs) == 12
        and len({(r["plan_id"], r["county"]) for r in rows}) == 292,
        "AK plan universe",
    )
    return rows, browser(designs, data)


def browser(designs, data):
    html = page("Alaska", designs, data)
    for old, new in [
        (
            "<label>Age band",
            '<label>ZIP prefix<select id="zip3"></select></label><label>Age band',
        ),
        (
            "Check ZIP eligibility, plan requirements and benefit variants with the exchange.",
            NOTE,
        ),
        (
            "for(const k of Object.keys(data).sort((x,y)=>data[x][0].localeCompare(data[y][0])))county.add(new Option(data[k][0],k));",
            """const zip3=document.getElementById('zip3');
const counties=new Map(Object.entries(data).map(([key,value])=>[key.slice(0,5),value[0]]));
county.add(new Option('Select county',''));
for(const [c,n] of [...counties].sort((x,y)=>x[1].localeCompare(y[1])))county.add(new Option(n,c));
function changeCounty(){
 zip3.replaceChildren(new Option('Select prefix',''));
 zip3.disabled=!county.value;
 if(county.value)for(const key of Object.keys(data).sort()){
  if(key.slice(0,5)===county.value)zip3.add(new Option(key.slice(5),key.slice(5)));
 }
 render();
}""",
        ),
        (
            "const [,area,rows]=data[county.value],i=age.selectedIndex;",
            """const key=county.value+zip3.value;
 if(!county.value||!zip3.value||!Object.hasOwn(data,key)){
   count.textContent='Choose a county and ZIP prefix to see premiums.';
   results.replaceChildren();return;
 }
 const [,area,rows]=data[key],i=age.selectedIndex;""",
        ),
        (
            "county.onchange=age.onchange=metal.onchange=render;render();",
            "county.onchange=changeCounty;zip3.onchange=age.onchange=metal.onchange=render;changeCounty();",
        ),
        (
            "Plan availability at a specific address remains unverified.",
            f'<a href="{GRA}" rel="noreferrer">CMS Alaska rating areas</a>.',
        ),
    ]:
        require(html.count(old) == 1, "AK template changed " + old[:30])
        html = html.replace(old, new)
    return html


def build():
    rows, html = prepare()
    with (
        reservation(50_000_000) as root,
        duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="ak-individual-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        dest = data_directory(out / "AK") / "individual.parquet"
        db.execute(
            """copy (select * exclude(base,tobacco), ? source_sha, ? source_url,
          unnest(?) age_band,unnest(base) monthly_cents,unnest(tobacco) tobacco_monthly_cents
          from (select rec.* from unnest(?) t(rec))) to ? (compression zstd)""",
            [PINS["rate"], URL, AGES, rows, str(dest)],
        )
        require(
            db.execute(
                """select count(*),count(distinct(county,zip3,plan_id,age_band)),
          count(monthly_cents),count(tobacco_monthly_cents) from read_parquet(?)""",
                [str(dest)],
            ).fetchone()
            == (22644,) * 4,
            "AK output coverage",
        )
        web = out / "index.html"
        web.write_text(html)
        m = {
            "private": True,
            "requires_zip3": True,
            "scope": NOTE,
            "source": URL,
            "inputs": PINS,
            "geography": {
                "cms": GRA,
                "reviewed": "2026-12-25",
                "prefixes": PREFIX,
                "gazetteer": "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/"
                + GAZETTEER,
                "gazetteer_sha": GAZ_SHA,
                "zcta": "https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/tab20_zcta520_county20_natl.txt",
                "zcta_sha": ZCTA_SHA,
            },
            "plans": 12,
            "plan_counties": 292,
            "county_zip3_pairs": 47,
            "schedules": 444,
            "age_cells": 22644,
            "individual": {"AK": hashfile(dest)},
            "web": hashfile(web),
        }
        (out / "manifest.json").write_text(json.dumps(m, indent=2))
        print(out)


if __name__ == "__main__":
    build()
