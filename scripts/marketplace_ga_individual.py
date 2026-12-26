"""Georgia Access individual standard exchange age schedules and partial-county controls."""

import csv
import io
import json
import re
import tempfile
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.marketplace_federal_individual import (
    AGES,
    SITE,
    cents,
    page,
    terms,
)
from scripts.marketplace_federal_individual import URL as FEDERAL_RATE
from scripts.marketplace_kentucky import unique
from scripts.national import SERVICES, benefit_limits, individual_variant
from scripts.national_georgia import BASE, FILES, apply_office_visits
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

RAW = ROOT / "raw/national-coverage/ga-access-o36ih2uv"
LOG = "ad30a8ecb18a95f3e8dfeca35b09d3c96995f75e0cce947934d04c3a466d489e"
GRA = "https://www.cms.gov/cciio/programs-and-initiatives/health-insurance-market-reforms/ga-gra"
GAZ = "2025_Gaz_counties_national.zip"
GAZ_SHA = "4c90d0f805779923b5958ab13d0c1e9b99fe4932b786bfcf75dd739bb2dcb4ea"
RATE = BASE + FILES["rate"]


def sources():
    log = RAW / "requests.jsonl"
    require(hashfile(log) == LOG, "GA review changed")
    inputs = unique(
        (json.loads(line) for line in log.read_text().splitlines()), lambda r: r["name"]
    )
    for kind, r in inputs.items():
        require(
            r["url"] == (GRA if kind == "gra" else BASE + FILES[kind])
            and r["status"] == 200
            and hashfile(RAW / kind) == r["sha256"],
            "Georgia Access source changed",
        )
    return inputs


def records(kind):
    with (RAW / kind).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        keys = next(reader)
        require(len(keys) == len(set(keys)), "GA duplicate CSV headers")
        for row in reader:
            if kind == "benefits-and-cost-sharing":
                require(row.pop() == "", "GA unexpected benefit field")
            r = dict(zip(keys, row, strict=True))
            require(r["BusinessYear"] == "2027" and r["StateCode"] == "GA", "GA scope")
            yield r


def geography():
    file = ROOT / "raw/parity20" / GAZ
    require(hashfile(file) == GAZ_SHA, "GA Census source")
    with ZipFile(file) as z, z.open(GAZ.replace(".zip", ".txt")) as f:
        names = {
            r["GEOID"]: r["NAME"]
            for r in csv.DictReader(io.TextIOWrapper(f), delimiter="|")
            if r["USPS"] == "GA"
        }
    areas = {}
    for a, n in re.findall(
        r"<p>Rating Area (\d+)</p></td><td><p>([^<]+)</p>", (RAW / "gra").read_text()
    ):
        # The CMS table spells Haralson as Heralson.
        name = ("Haralson" if n == "Heralson" else n) + " County"
        require(name not in areas, "Duplicate CMS county")
        areas[name] = a
    locations = json.loads((SITE / "GA.json").read_bytes())
    require(
        len(areas) == len(names) == 159
        and locations.keys() == names.keys()
        and set(names.values()) == areas.keys(),
        "GA county universe",
    )
    for c, (name, area, *_) in locations.items():
        require(name == names[c] and area == areas[name], "GA county rating mismatch")
    return locations


def services(rows, locations):
    result = defaultdict(dict)
    for r in rows:
        if r["MarketCoverage"] != "Individual" or r["DentalOnlyPlan"] != "No":
            continue
        key = r["IssuerId"], r["ServiceAreaId"]
        whole = r["CoverEntireState"] == "Yes"
        parts = r["ZipCodes"].split(",") if r["ZipCodes"] else []
        require(
            (whole and not r["County"] and not parts and not r["PartialCounty"])
            or (
                r["CoverEntireState"] == "No"
                and r["County"] in locations
                and r["PartialCounty"] == ("Yes" if parts else "No")
            ),
            "GA service scope",
        )
        require(
            len(parts) == len(set(parts))
            and all(re.fullmatch("[0-9]{5}", z) for z in parts),
            "GA ZIP restrictions",
        )
        for county in locations if whole else (r["County"],):
            require(county not in result[key], "GA overlapping service areas")
            result[key][county] = sorted(parts)
    return result


def rates(rows, attrs):
    by_area = defaultdict(dict)
    for r in rows:
        pid = r["PlanId"]
        if pid not in attrs:
            continue
        a = re.fullmatch(r"Rating Area (\d+)", r["RatingAreaId"])
        require(
            a
            and r["IssuerId"] == pid[:5]
            and r["RateEffectiveDate"] == "2027-01-01"
            and r["RateExpirationDate"] == "2027-12-31"
            and r["Tobaco"] == "Tobacco User/Non-Tobacco User",
            "GA rate scope",
        )
        fees = by_area[pid, a[1]]
        age = "64+" if r["Age"] == "64 and over" else r["Age"]
        require(age in AGES and age not in fees, "GA age collision")
        base = cents(r["IndividualRate"])
        tobacco = cents(r["IndividualTobaccoRate"])
        require(tobacco >= base, "GA tobacco amount")
        fees[age] = base, tobacco
    result = {}
    for key, fees in by_area.items():
        require(set(AGES) == fees.keys(), "GA age coverage")
        result[key] = tuple(map(list, zip(*(fees[k] for k in AGES), strict=True)))
    return result


def costs(attrs):
    values, limits = defaultdict(dict), defaultdict(dict)
    for r in records("benefits-and-cost-sharing"):
        pid = r["StandardComponentId"]
        k = SERVICES.get(r["BenefitName"])
        if pid not in attrs or not k or r["PlanId"] != pid + "-01":
            continue
        require(pid[:5] == r["IssuerId"], "GA benefit issuer")
        value = (
            "Not covered"
            if r["IsCovered"] == "Not Covered"
            else " + ".join(
                x
                for x in [r["CopayInnTier1"], r["CoinsInnTier1"]]
                if x and x != "Not Applicable"
            )
        )
        if not value:
            continue
        require(values[pid].setdefault(k, value) == value, "GA benefit conflict")
        info = benefit_limits({key.lower(): v for key, v in r.items()})
        if info and value != "Not covered":
            limits[pid][k] = info
    return values, limits


def prepare():
    inputs = sources()
    locations = geography()
    attrs = unique(
        (
            r
            for r in records("plan-attributes")
            if r["PlanId"] == r["StandardComponentId"] + "-01"
            and individual_variant({k.lower(): v for k, v in r.items()})
        ),
        lambda r: r["StandardComponentId"],
    )
    service = services(records("service-area"), locations)
    fees = rates(records("rate"), attrs)
    values, limits = costs(attrs)
    plans = defaultdict(dict)
    for pid, a in attrs.items():
        require(
            pid[:7] == a["IssuerId"] + "GA"
            and a["PlanEffectiveDate"] == "2027-01-01"
            and a["PlanExpirationDate"] == "2027-12-31",
            "GA attribute scope",
        )
        for c, zips in service[pid[:5], a["ServiceAreaId"]].items():
            plans[c][pid] = zips
    designs, data, rows = {}, {}, []
    for county, (name, area, *_) in locations.items():
        doc = json.loads((SITE / "GA27" / (county + ".json")).read_bytes())
        products = unique(doc["plans"], lambda p: p["id"])
        require(
            doc["year"] == 2027 and products.keys() == plans[county].keys(),
            "GA county plan list",
        )
        payload = []
        data[county] = [name, area, payload]
        for pid, p in products.items():
            a = attrs[pid]
            zips = plans[county][pid]
            base, tobacco = fees[pid, area]
            require(
                p["name"] == a["PlanMarketingName"]
                and p["metal"] == a["MetalLevel"]
                and p["issuer"] == a["IssuerMarketPlaceMarketingName"]
                and p["type"] == a["PlanType"]
                and p["rates"] == {area: base}
                and (p["zips"] or []) == zips,
                "GA published rate scope",
            )
            # Replay the reviewed three-visit Anthem exception before comparing the catalog.
            control = {
                "id": pid,
                "benefits": values[pid],
                "links": {"Summary of benefits": a["URLForSummaryofBenefitsCoverage"]},
            }
            apply_office_visits(control)
            require(
                p.get("initialCopays") == control.get("initialCopays")
                and p.get("limits", {}) == limits[pid],
                "GA benefit limits",
            )
            design = terms(a, p, control["benefits"])
            if "initialCopays" in control:
                design["benefits"] = {
                    **design["benefits"],
                    "Primary care": "$40 for the first 3 visits, then no charge after deductible",
                }
            require(
                designs.setdefault(pid, design) == design,
                "GA inconsistent benefit design",
            )
            restrictions = ", ".join(zips)
            payload.append(
                [
                    pid,
                    p["name"],
                    p["issuer"],
                    p["metal"],
                    area,
                    base,
                    tobacco,
                    restrictions,
                ]
            )
            rows.append(
                {
                    "state": "GA",
                    "year": 2027,
                    "county": county,
                    "county_name": name,
                    "area": area,
                    "zip_restrictions": restrictions,
                    "plan_id": pid,
                    "carrier": p["issuer"],
                    "name": p["name"],
                    "metal": p["metal"],
                    "network_id": a["NetworkId"],
                    "service_area": a["ServiceAreaId"],
                    "base": base,
                    "tobacco": tobacco,
                }
            )
    require(
        len(rows) == 14738
        and len(designs) == len(attrs) == 216
        and len(fees) == 1921
        and sum(bool(r["zip_restrictions"]) for r in rows) == 407
        and sum(r["metal"] == "Catastrophic" for r in rows) == 179,
        "GA listing totals",
    )
    return inputs, rows, designs, data


def browser(designs, data):
    text = page("Georgia", designs, data)
    for before, after in [
        (FEDERAL_RATE, RATE),
        ("CMS 2027 Rate PUF", "Georgia Access 2027 Rate PUF"),
        ("CMS rating area", "Rating area"),
        (
            "Check ZIP eligibility",
            "Listings with ZIP limits apply only in the specified ZIPs. Check ZIP eligibility",
        ),
        (
            "carrier+' · '+level",
            "carrier+' · '+level+(level==='Catastrophic'?' · Restricted eligibility':'')",
        ),
    ]:
        require(before in text, "Georgia template")
        text = text.replace(before, after)
    return text


def build():
    inputs, rows, designs, data = prepare()
    text = browser(designs, data)
    with (
        reservation(250_000_000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "800MB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="ga-individual-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        dest = data_directory(out / "GA") / "individual.parquet"
        db.execute(
            "create table designs(plan_id varchar primary key,standard_terms varchar)"
        )
        db.executemany(
            "insert into designs values(?,?)",
            [(pid, json.dumps(d, separators=(",", ":"))) for pid, d in designs.items()],
        )
        db.execute(
            """copy (with controls as (select rec.* from unnest(?) t(rec))
          select * exclude(base,tobacco),? source_sha,? source_url,unnest(?) age_band,
          unnest(base) monthly_cents,unnest(tobacco) tobacco_monthly_cents from controls join designs using(plan_id))
          to ? (compression zstd,row_group_size 16384)""",
            [rows, inputs["rate"]["sha256"], RATE, AGES, str(dest)],
        )
        expected = {(r["county"], r["plan_id"]): r for r in rows}
        query = db.execute(
            """select county,plan_id,list(monthly_cents order by age_band),
              list(tobacco_monthly_cents order by age_band),list(age_band order by age_band),min(zip_restrictions)
              from read_parquet(?) group by county,plan_id""",
            [str(dest)],
        )
        for c, p, b, t, ages, limits in query.fetchall():
            r = expected.pop((c, p))
            require(
                b == r["base"]
                and t == r["tobacco"]
                and ages == AGES
                and limits == r["zip_restrictions"],
                "GA output drift",
            )
        require(not expected, "GA missing schedules")
        web = out / "index.html"
        web.write_text(text)
        meta = {
            "private": True,
            "source": RATE,
            "sources": inputs,
            "county_reference": GAZ_SHA,
            "plans": 216,
            "counties": 159,
            "listings": 14738,
            "age_cells": 751638,
            "partial_county": 407,
            "catastrophic_restricted_offerings": 179,
            "scope": "Georgia Access individual exchange gross premiums. Observe ZIP limits and separate catastrophic eligibility. Standard benefit design only. No directory or negotiated price inference.",
            "individual": {"GA": hashfile(dest)},
            "web": hashfile(web),
        }
        (out / "manifest.json").write_text(json.dumps(meta, indent=2))
        print(out)


if __name__ == "__main__":
    build()
