"""Preliminary Oregon 2027 premiums. CMS Plan Finder controls both individual columns.

DFR supplies availability, cost sharing, and a comparison at age 40 only.
Never calculate a premium by rescaling DFR's indicative rate. ZIP lists in
Plan Finder apply to a service area and cannot be allocated to each county.
"""

import csv
import json
import re
import tempfile
from collections import defaultdict
from decimal import Decimal
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.marketplace_newmexico import AGES
from scripts.marketplace_rbis_benefits import SHA, read_warehouse
from scripts.national_oregon import SERVICES, SOURCE, US, rule, workbook
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

DFR = ROOT / "raw/national-coverage/oregon-2027/2027-plan-comparison-table.xlsx"
PIN = "a8fe6ce189f448d61d728c6441945d7aa344b80c1d834b0f2d31faabdd2376f8"
CMS = "https://downloads.cms.gov/files/2026-10-20-synthesis.zip"
BANDS = [*AGES[:-1], "64 and over"]
PREFIX = "RBIS.INSURANCE_PLAN_BASE_RATE_FILE"
DATES = ["2027-01-01", "2027-12-31"]
NOTICE = "Preliminary CMS Plan Finder rates for one person before subsidies. The Oregon comparison workbook confirms listings and the age 40 comparison only. Confirm exact premiums and address eligibility with the exchange."


def dfr(counties):
    require(hashfile(DFR) == PIN, "Oregon workbook changed")
    rows = list(workbook(DFR, 2, "40-year old"))
    controls = {n.removesuffix(" County"): (c, a) for c, (n, a, _) in counties.items()}
    columns = {}
    area = None
    for col, name in rows[3].items():
        if not re.fullmatch("[DE][A-Z]", col):
            continue
        if rows[1].get(col):
            area = rows[1][col].removeprefix("AREA ")
        c, region = controls[name]
        require(area == region and c not in columns, "Workbook geography")
        columns[c] = col
    require(len(columns) == 36, "County count")
    results = {}
    for number, r in enumerate(rows[4:], 5):
        if not r.get("D"):
            continue
        require(r["E"] in {"Both", "Off the Exchange"}, "Exchange indicator")
        if r["E"] != "Both":
            continue
        pid = r["D"]
        require(re.fullmatch("[0-9]{5}OR[0-9]{7}", pid), "Invalid HIOS")
        terms = {
            "id": pid,
            "ded": [int(r["I"])] + ([int(r["J"])] if r["H"] == "No" else []),
            "max": [int(r["M"])],
            "benefits": {k: rule(r, v) for k, v in SERVICES.items()},
            "source": SOURCE,
        }
        for c, col in columns.items():
            if not r.get(col):
                continue
            value = Decimal(r[col]) * 100
            require(
                (c, pid) not in results
                and value > 0
                and abs(value - round(value)) < Decimal("0.000001"),
                "Invalid premium",
            )
            results[c, pid] = {
                "age40": round(value),
                "cell": f"{col}{number}",
                "name": r["C"],
                "metal": r["F"],
                "carrier": r["B"],
                "terms": terms,
            }
    require(
        len(results) == 694 and len({p for _, p in results}) == 39, "Workbook roster"
    )
    return results


def member(z, name):
    with ZipFile(BytesIO(z.read(name))) as inner:
        (item,) = inner.infolist()
        require(
            item.filename == name[:-4] + ".dat" and item.file_size < 500000000,
            "Unexpected member",
        )
        with inner.open(item) as f:
            yield from f


def metadata(z, table):
    lines = member(z, f"RBIS.{table}_20261020163407.zip")
    header = next(lines).decode().strip().split("|")
    for line in lines:
        yield dict(zip(header, line.decode().rstrip("\r\n").split("|"), strict=True))


def scope(z, counties, official):
    geo = {
        r["FIPS"]: (r["County"], r["Rating Area ID"])
        for r in metadata(z, "STATE_RATING_AREA")
        if r["Market"] == "Individual" and r["State"] == "Oregon"
    }
    require(
        geo
        == {
            c: (n.removesuffix(" County").upper(), a)
            for c, (n, a, _) in counties.items()
        },
        "Rating geography",
    )
    lookup = {n: c for c, (n, _) in geo.items()}
    ids = {p for c, p in official}
    plans = {}
    for r in metadata(z, "INSURANCE_PLAN"):
        p = r["HIOS Plan ID"]
        if p not in ids:
            continue
        require(
            p not in plans
            and p[:10] == r["HIOS Product ID"]
            and r["Market Coverage"] == "Individual"
            and r["Dental Only Plan"] == "No"
            and r["QHP\\Non QHP"] in ("Both", "On the Exchange")
            and r["Plan Published Indicator"] == "Yes"
            and r["Life Cycle Status Name"].strip()
            in ("Published", "System Validated", "Issuer Validated")
            and [r["Plan Effective Date"], r["Plan Expiration Date"]] == DATES,
            "Plan scope " + p,
        )
        plans[p] = (
            r["Service Area ID"],
            r["Network ID"],
            r["Plan Marketing Name"],
            r["Level of Coverage"],
        )
    require(plans.keys() == ids, "Missing CMS plan")
    areas = defaultdict(dict)
    keys = {(p[:5], v[0]) for p, v in plans.items()}
    for r in metadata(z, "ISSUER_SERVICE_AREA"):
        key = r["HIOS Issuer ID"], r["Service Area ID"]
        if key not in keys or r["Market"] != "Individual":
            continue
        partial = r["Partial County"]
        require(partial in ("Yes", "No") and r["State"] in ("Yes", "No"), "Area flags")
        for c in counties if r["State"] == "Yes" else [lookup[r["County Name"]]]:
            require(c not in areas[key], "Duplicate area")
            areas[key][c] = (partial == "Yes", r["Service Area Zip Code (s) "])
    result = {}
    for p, (area, network, name, metal) in plans.items():
        for c, (partial, zips) in areas[p[:5], area].items():
            info = official[c, p]
            require(
                name == info["name"]
                and metal.removeprefix("Expanded ") == info["metal"],
                "Design drift " + p,
            )
            require(
                not partial or re.fullmatch("[0-9]{5}(,[0-9]{5})*", zips),
                "Missing area ZIPs",
            )
            result[c, p] = {
                "partial": partial,
                "area_zip_union": sorted(set(zips.split(","))) if partial else [],
                "service_area": area,
                "network": network,
            }
    require(result.keys() == official.keys(), "DFR and CMS listings differ")
    return result


def quote(x):
    require(
        len(x) == 17
        and x[1:3] == DATES
        and x[3] in BANDS
        and x[4] == "Tobacco User/Non-Tobacco User"
        and re.fullmatch("Rating Area [1-7]", x[5])
        and not any(x[8:15])
        and x[15:] == [x[0][:5], "Individual"],
        "Ineligible age rate",
    )
    require(
        all(re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", v) for v in x[6:8]),
        "Invalid amount",
    )
    b, t = (int(Decimal(v) * 100) for v in x[6:8])
    require(0 < b <= t, "Rate order")
    return (x[0], x[5][-1], x[3]), (b, t)


def premiums(z, required, *, parser=quote):
    (control,) = [n for n in z.namelist() if n.startswith("RBIS.control.")]
    files = {
        r["Filename"][:-4] + ".zip": int(r["Records"])
        for r in csv.DictReader(StringIO(z.read(control).decode()), delimiter="\t")
        if r["Filename"].startswith(PREFIX)
    }
    require(
        files.keys() == {n for n in z.namelist() if n.startswith(PREFIX)},
        "Shard control",
    )
    ids = {p.encode() for p, _ in required}
    values = {}
    for name, size in files.items():
        lines = member(z, name)
        require(
            next(lines).decode().split("|")[:8]
            == [
                "Plan ID",
                "Rate Effective Date",
                "Rate Expiration Date",
                "Age",
                "Tobacco",
                "Rating Area ID",
                "Individual Rate",
                "Individual Tobacco Rate",
            ],
            "Columns changed",
        )
        n = 0
        for n, line in enumerate(lines, 1):
            if line[:14] not in ids:
                continue
            k, v = parser(line.decode().rstrip("\r\n").split("|"))
            if k[:2] not in required:
                continue
            require(k not in values, "Duplicate age band")
            values[k] = (*v, name, n + 1)
        require(n == size, "Shard length")
    require(len(values) == len(required) * 51, "Incomplete age schedules")
    return values


def audit():
    counties = json.loads((US / "data/OR.json").read_bytes())
    official = dfr(counties)
    required = {(p, counties[c][1]) for c, p in official}
    require(len(required) == 175, "Area count")
    with read_warehouse() as z:
        geography = scope(z, counties, official)
        prices = premiums(z, required)
    rows = []
    evidence = []
    differences = 0
    for c, (name, a, _) in counties.items():
        catalog = json.loads((US / "data/OR27" / (c + ".json")).read_bytes())
        for item in catalog["plans"]:
            p = item["id"]
            ctl = official.pop((c, p))
            geo = geography[c, p]
            if p == "71287OR0420001":
                require(
                    ctl["terms"]["benefits"]["X-rays"] == "$50"
                    and item["benefits"]["X-rays"] == "$40",
                    "Re-review KP X-rays",
                )
                ctl["terms"] = {
                    **ctl["terms"],
                    "benefits": {
                        k: v
                        for k, v in ctl["terms"]["benefits"].items()
                        if k != "X-rays"
                    },
                }
            base, tobacco, files, numbers = zip(
                *(prices[p, a, age] for age in BANDS), strict=True
            )
            require(
                catalog["year"] == 2027
                and all(ctl["terms"][k] == item[k] for k in ("ded", "max"))
                and ctl["terms"]["benefits"].items() <= item["benefits"].items()
                and ctl["age40"] == item["rates"][a][26] == base[26]
                and (ctl["carrier"], ctl["name"], ctl["metal"])
                == (item["issuer"], item["name"], item["metal"]),
                "Catalog or age-40 conflict",
            )
            differences += sum(
                x != y for x, y in zip(base, item["rates"][a], strict=True)
            )
            evidence.append(
                {
                    "county": c,
                    "plan_id": p,
                    "cell": ctl["cell"],
                    "age40": base[26],
                    **geo,
                    "rate_records": list(zip(files, numbers, strict=True)),
                }
            )
            rows.append(
                {
                    "state": "OR",
                    "year": 2027,
                    "county": c,
                    "county_name": name,
                    "plan_id": p,
                    "carrier": ctl["carrier"],
                    "name": ctl["name"],
                    "metal": ctl["metal"],
                    "area": a,
                    "zip_restrictions": "Partial county. Confirm your ZIP and address with the issuer."
                    if geo["partial"]
                    else "",
                    "source_pages": ctl["cell"],
                    "source_sha": SHA,
                    "source_url": CMS,
                    "standard_terms": json.dumps(ctl["terms"]),
                    "base": list(base),
                    "tobacco": list(tobacco),
                }
            )
    require(not official, "Unmatched workbook rows")
    return rows, evidence, differences


def comparison(rows):
    payload = {}
    terms = {}
    for row in rows:
        c, p = row["county"], row["plan_id"]
        payload.setdefault(c, [row["county_name"], row["area"], []])[2].append(
            [
                p,
                row["name"],
                row["carrier"],
                row["metal"],
                row["source_pages"],
                row["base"],
                row["tobacco"],
                row["zip_restrictions"],
                CMS,
            ]
        )
        terms[c + p] = json.loads(row["standard_terms"])
    template = Path(__file__).with_name("marketplace_individual.html").read_text()
    html = (
        template.replace("New Mexico", "Oregon")
        .replace(
            "Oregon Office of Superintendent of Insurance 2027 workbook",
            "Oregon regulator 2027 comparison workbook",
        )
        .replace("source column", "age 40 workbook cell")
    )
    html = re.sub("<p>Compare one person.*?</p>", "<p>" + NOTICE + "</p>", html)
    html = html.replace(
        "</form>",
        '<label>Rate<select id="tobacco"><option value="no">Non-tobacco</option><option value="yes">Tobacco</option></select></label></form>',
    ).replace(
        "county.onchange=age.onchange=",
        "document.getElementById('tobacco').onchange=county.onchange=age.onchange=",
    )
    html = (
        html.replace("Limited to these ZIP codes · ", "")
        .replace("View filed rates", "CMS preliminary data (414 MB ZIP)")
        .replace("Filed benefits", "Oregon comparison workbook")
        .replace(" · Rate pages ", " · Age 40 workbook cell ")
    )
    require(
        "Preliminary CMS" in html
        and "Limited to these ZIP" not in html
        and "Rate pages" not in html
        and html.count("PLAN_DATA") == 1,
        "Comparison template drift",
    )
    return html.replace(
        "PLAN_DATA",
        json.dumps([payload, terms, AGES, SOURCE], separators=(",", ":")).replace(
            "<", r"\u003c"
        ),
    )


def build():
    rows, evidence, differences = audit()
    html = comparison(rows)
    expected = {
        (r["county"], r["plan_id"], a): (b, t)
        for r in rows
        for a, b, t in zip(AGES, r["base"], r["tobacco"], strict=True)
    }
    count = len(expected)
    differing = sum(b != t for b, t in expected.values())
    partial = sum(x["partial"] for x in evidence)
    require(count == 35394, "Age count")
    with (
        reservation(60000000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "400MB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        folder = Path(
            tempfile.mkdtemp(
                prefix="or-individual-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        output = data_directory(folder / "OR") / "individual.parquet"
        db.execute(
            """copy (select * exclude(base,tobacco),unnest(?) age_band,unnest(base) monthly_cents,unnest(tobacco) tobacco_monthly_cents from (select rec.* from unnest(?) t(rec))) to ? (compression zstd)""",
            [AGES, rows, str(output)],
        )
        for county, pid, age, b, t in db.execute(
            "select county,plan_id,age_band,monthly_cents,tobacco_monthly_cents from read_parquet(?)",
            [str(output)],
        ).fetchall():
            require(expected.pop((county, pid, age)) == (b, t), "Age premium mismatch")
        require(not expected, "Missing schedule")
        (folder / "index.html").write_text(html)
        (folder / "links.json").write_text(json.dumps(evidence, sort_keys=True))
        attempts = [
            json.loads(path.read_bytes()) for path in sorted(DFR.parent.glob("*.json"))
        ]
        manifest = {
            "private": True,
            "individual": {"OR": hashfile(output)},
            "web": hashfile(folder / "index.html"),
            "review": hashfile(folder / "links.json"),
            "listings": 694,
            "age_rows": count,
            "separate_amounts": differing,
            "partial_county_listings": partial,
            "preliminary": True,
            "limitations": NOTICE
            + " Do not assign the service-area ZIP union to counties. Only workbook cost-sharing fields are shown. Kaiser 71287OR0420001 X-rays omitted because workbook $50 differs from catalog $40.",
            "age40_comparison": {"url": SOURCE, "sha256": PIN, "matched": 694},
            "source": {"url": CMS, "sha256": SHA},
            "different_from_scaled_base": differences,
            "attempts": attempts,
            "unused_sources": "Consumer workbook covers small groups. BridgeSpan and Moda request tables differ from final age-40 comparisons.",
        }
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=2))
        return folder


if __name__ == "__main__":
    out = build()
    print(out, hashfile(out / "manifest.json"))
