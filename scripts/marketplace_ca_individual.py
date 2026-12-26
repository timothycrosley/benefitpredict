"""California private schedules keyed by county and exact residential ZIP."""

import json
import sys
import tempfile
from collections import defaultdict
from decimal import Decimal
from itertools import islice
from pathlib import Path

import duckdb

from scripts.marketplace_newmexico import AGES
from scripts.national_california import COLUMNS, RATES, US, ZIPS, design, workbook
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

PINS = {
    "rates.xlsx": "c08b2c8dd4f379695021778d5ea29b83667db8c8f1da36ce48c97d9fe23aca83",
    "zip.xlsx": "ab22b94630cd0d3e0dd9d0c547ef7ff71ea505cc921d6a6fc04fcfb41526c558",
    "designs.pdf": "f71c5e0830f89117e15d4de33ec28cea9c2800a662a759c4c701c4763545f1c3",
}


def audit(folder):
    for name, digest in PINS.items():
        require(hashfile(folder / name) == digest, "Changed Covered California file")
    amounts = defaultdict(dict)
    info = {}
    products = defaultdict(set)
    for r in islice(
        workbook(folder / "rates.xlsx", expected="Coverage Year = 2027"), 6, None
    ):
        if not r.get("A"):
            continue
        pid, area, age = (
            r["A"],
            r["B"].removeprefix("Rating Area "),
            r["C"].replace("64 and over", "64+"),
        )
        value = Decimal(r["D"]) * 100
        require(
            pid.startswith(r["F"] + "CA")
            and abs(value - round(value)) <= Decimal("0.0000000001")
            and value > 0
            and age not in amounts[pid, area],
            "Bad premium",
        )
        amounts[pid, area][age] = round(value)
        key = tuple(r[k] for k in "EGHIJ")
        require(info.setdefault(pid, key) == key, "Plan attributes differ")
        brand = r["E"]
        if brand == "Sharp":
            brand += " Premier" if "Premier" in r["J"] else " Performance"
        products[area, COLUMNS[brand]].add(pid)
    require(
        len(info) == 213
        and len(amounts) == 564
        and all(set(t) == set(AGES) for t in amounts.values()),
        "Missing rate grid",
    )
    footprint = defaultdict(dict)
    zipsets = defaultdict(list)
    for r in islice(
        workbook(folder / "zip.xlsx", expected="2027 Products by Zip Code"), 4, None
    ):
        if not r.get("E"):
            continue
        c, z, area = "06" + r["D"], r["E"], r["B"]
        require(
            len(z) == 5 and z.isdigit() and z not in footprint[c],
            "Ambiguous ZIP within county",
        )
        footprint[c][z] = area
        for col in COLUMNS.values():
            if not r.get(col):
                continue
            ids = products[area, col]
            require(
                len(ids) == int(r[col])
                or (
                    col == "V"
                    and area in ("2", "3")
                    and r[col] == "10"
                    and len(ids) == 5
                ),
                "Product count mismatch",
            )
            for pid in ids:
                zipsets[c, pid, area].append(z)
    rows = []
    county_names = json.loads((US / "data/CA.json").read_bytes())
    require(footprint.keys() == county_names.keys(), "County scope")
    for c, areas in footprint.items():
        current = json.loads((US / "data/CA27" / (c + ".json")).read_bytes())
        require(
            current["year"] == 2027 and areas == current["areas"], "ZIP crosswalk drift"
        )
        for p in current["plans"]:
            pid = p["id"]
            company, metal, network, kind, name = info[pid]
            t = design(metal, kind)
            require(
                (company, name, network, metal)
                == (p["issuer"], p["name"], p["type"], p["design"])
                and all(p[k] == t[k] for k in ("benefits", "ded", "max")),
                "Plan or design mismatch",
            )
            terms = {k: t[k] for k in ("benefits", "ded", "max")}
            terms.update(id=pid, source=t["summary"])
            available = []
            for area, values in p["rates"].items():
                zips = sorted(zipsets.pop((c, pid, area)))
                available.extend(zips)
                require(
                    values == [amounts[pid, area][k] for k in AGES],
                    "Age control mismatch",
                )
                rows.append(
                    {
                        "state": "CA",
                        "year": 2027,
                        "county": c,
                        "county_name": county_names[c][0],
                        "area": area,
                        "zips": zips,
                        "plan_id": pid,
                        "carrier": company,
                        "name": name,
                        "metal": p["metal"],
                        "source_url": RATES,
                        "source_sha": PINS["rates.xlsx"],
                        "standard_terms": json.dumps(terms),
                        "amounts": values,
                    }
                )
            require(sorted(available) == sorted(p["zips"]), "Partial area drift")
    require(
        not zipsets
        and len(rows) == 1251
        and sum(len(r["zips"]) for r in rows) == 74421,
        "Incomplete ZIP coverage",
    )
    return footprint, rows


def page(footprint, rows):
    data = {}
    terms = {}
    for r in rows:
        c = r["county"]
        pid = r["plan_id"]
        data.setdefault(c, [r["county_name"], footprint[c], []])[2].append(
            [
                pid,
                r["name"],
                r["carrier"],
                r["metal"],
                r["area"],
                r["amounts"],
                r["zips"],
            ]
        )
        terms[c + pid] = json.loads(r["standard_terms"])
    text = Path(__file__).with_name("marketplace_individual.html").read_text()
    text = (
        text.replace(
            "New Mexico Office of Superintendent of Insurance 2027 workbook",
            "Covered California 2027 rates",
        )
        .replace("New Mexico", "California")
        .replace(
            "The regulator lists the same amounts for tobacco and non-tobacco use.",
            "Choose the county and full residential ZIP. The workbook reports one individual premium. Catastrophic plans require separate eligibility.",
        )
        .replace("and source column", "and ZIP availability")
        .replace(
            "</select></label><label>Age band",
            '</select></label><label>ZIP<select id="zip"></select></label><label>Age band',
        )
        .replace(
            "const [,area,rows]=data[county.value],i=age.selectedIndex;",
            """const [,areas,rows]=data[county.value],i=age.selectedIndex;
 const z=document.getElementById('zip').value,area=areas[z];
 if(!area){results.replaceChildren();count.textContent='Select a ZIP to see premiums';return}""",
        )
        .replace(
            "rows.filter(r=>metal.value==='All'||r[3]===metal.value)",
            "rows.filter(r=>r[4]===area&&r[6].includes(z)&&(metal.value==='All'||r[3]===metal.value))",
        )
        .replace("Workbook column", "Rating area")
        .replace(
            "county.onchange=age.onchange=metal.onchange=render;render();",
            """const zip=document.getElementById('zip');
 function reset(){zip.replaceChildren(new Option('Select ZIP',''));for(const z of Object.keys(data[county.value][1]).sort())zip.add(new Option(z,z));render()}
 county.onchange=reset;zip.onchange=age.onchange=metal.onchange=render;reset();""",
        )
        .replace("Issuer benefit summary", "Standard benefit design")
        .replace(
            "  if(terms.preferred)for",
            """  if(terms.ded.length===2){pair('Medical deductible',usd.format(terms.ded[0]));pair('Drug deductible',usd.format(terms.ded[1]))}
  if(terms.preferred)for""",
        )
    )
    require(
        text.count("PLAN_DATA") == 1 and "Select ZIP" in text and "includes(z)" in text,
        "Template drift",
    )
    return text.replace(
        "PLAN_DATA",
        json.dumps([data, terms, AGES, RATES], separators=(",", ":")).replace(
            "<", r"\u003c"
        ),
    )


def build(folder):
    footprint, rows = audit(folder)
    with (
        reservation(75000000) as root,
        duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="ca-individual-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        dest = data_directory(out / "CA") / "individual.parquet"
        d.execute(
            """copy (select * exclude(amounts),unnest(?) age_band,unnest(amounts) monthly_cents,null::integer tobacco_monthly_cents from (select rec.* from unnest(?) t(rec))) to ? (compression zstd)""",
            [AGES, rows, str(dest)],
        )
        web = out / "index.html"
        web.write_text(page(footprint, rows))
        meta = {
            "private": True,
            "requires_zip5": True,
            "sources": [RATES, ZIPS],
            "inputs": PINS,
            "web": hashfile(web),
            "individual": {"CA": hashfile(dest)},
        }
        (out / "manifest.json").write_text(json.dumps(meta, indent=2))
        print(out)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
