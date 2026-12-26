"""Check the retained CMS individual market PUFs against private county schedules."""

import csv
import io
import json
import tempfile
from collections import Counter, defaultdict
from decimal import Decimal
from itertools import groupby
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.marketplace_newmexico import AGES
from scripts.national import SERVICES, individual_variant, money
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

PINS = {
    "benefits-and-cost-sharing": "dbbf8a6c64e44cd6604e1f6dc23e04a0baf6f9fae8186540d73e1463db9d734c",
    "rate": "2d42866b5ceda3e2fe3bcbe731c70567744bc12f7ba49f9febb3058494eddf4d",
    "service-area": "c192a6df3c6d4993e09061e761c890b08811f357981c53db9fdb6d4d43b5ca6a",
    "plan-attributes": "25bee7b3122ebf9fb49c3b4eee6fbbf65e9c099785c4e019477ab71b363bdcd9",
}
SITE = Path("site/us/data")


def records(kind):
    path = ROOT / "raw/parity20" / (kind + "-puf.zip")
    require(hashfile(path) == PINS[kind], "Changed CMS source")
    with ZipFile(path) as z, z.open(kind + "-puf.csv") as f:
        reader = csv.reader(io.TextIOWrapper(f, encoding="utf-8-sig", newline=""))
        names = next(reader)
        require(len(names) == len(set(names)), "Duplicate fields")
        for row in reader:
            if kind in ("rate", "benefits-and-cost-sharing"):
                yield row
            else:
                r = dict(zip(names, row, strict=True))
                if (
                    r["BusinessYear"] == "2027"
                    and r["DentalOnlyPlan"] == "No"
                    and r["MarketCoverage"] == "Individual"
                ):
                    yield r


def cents(v):
    n = Decimal(v) * 100
    require(n == int(n) and n > 0, "Invalid monthly premium")
    return int(n)


def inputs():
    attrs = {}
    for a in records("plan-attributes"):
        pid = a["StandardComponentId"]
        if a["PlanId"] == pid + "-01" and a["QHPNonQHPTypeId"] in (
            "Both",
            "On the Exchange",
        ):
            require(
                pid not in attrs and pid[:7] == a["IssuerId"] + a["StateCode"],
                "Plan collision",
            )
            attrs[pid] = a
    areas = {}
    for r in records("service-area"):
        key = (r["StateCode"], r["IssuerId"], r["ServiceAreaId"], r["County"])
        zips = tuple(sorted(z.strip() for z in r["ZipCodes"].split(",") if z.strip()))
        require(
            (r["CoverEntireState"] == "Yes") == (not r["County"])
            and (r["PartialCounty"] == "Yes") == bool(zips),
            "Ambiguous service area",
        )
        require(areas.setdefault(key, zips) == zips, "Conflicting ZIPs")
    values = defaultdict(dict)
    for row in records("rate"):
        (
            year,
            state,
            issuer,
            _,
            _,
            start,
            end,
            pid,
            region,
            tobacco,
            age,
            base,
            smoker,
        ) = row[:13]
        if pid not in attrs:
            continue
        require(
            year == "2027"
            and pid[:7] == issuer + state
            and start == "2027-01-01"
            and end == "2027-12-31"
            and region.startswith("Rating Area "),
            "Rate period mismatch",
        )
        area = region.removeprefix("Rating Area ")
        if age == "64 and over":
            age = "64+"
        fees = values[pid, area]
        require(
            age in AGES
            and age not in fees
            and tobacco in ("No Preference", "Tobacco User/Non-Tobacco User"),
            "Invalid age or tobacco band",
        )
        net = cents(base)
        gross = cents(smoker) if smoker else net if tobacco == "No Preference" else None
        require(gross is not None and gross >= net, "Invalid tobacco schedule")
        fees[age] = (net, gross)
    require(all(len(v) == 51 for v in values.values()), "Incomplete age bands")
    return attrs, areas, values


def listings(attrs, areas, values):
    stats = Counter()
    for state in sorted({a["StateCode"] for a in attrs.values()}):
        counties = json.loads((SITE / (state + ".json")).read_bytes())
        cache = {}
        for county, (name, area, stem, *_) in counties.items():
            if not isinstance(area, str):
                stats["requires_zip", state] += 1
                continue
            if stem not in cache:
                cache[stem] = json.loads((SITE / state / (stem + ".json")).read_bytes())
            pack = cache[stem]
            require(pack["year"] == 2027, "Wrong catalog year")
            for p in pack["plans"]:
                pid = p["id"]
                a = attrs.get(pid)
                if not a:
                    stats["unknown", state] += 1
                    continue
                key = (state, pid[:5], a["ServiceAreaId"])
                zips = areas.get((*key, county), areas.get((*key, "")))
                fees = values.get((pid, area))
                if zips is None or fees is None:
                    stats["area", state] += 1
                    continue
                if a["PlanMarketingName"] != p["name"] or a["MetalLevel"] != p["metal"]:
                    stats["name", state] += 1
                    continue
                if [fees[k][0] for k in AGES] != p["rates"].get(area):
                    stats["rates", state] += 1
                    continue
                if (p.get("zips") or []) != list(zips):
                    stats["zips", state] += 1

                    continue
                yield state, county, name, area, p, a, zips, fees
    require(stats == Counter({("requires_zip", "AK"): 30}), str(stats))


def benefits(attrs):
    out = defaultdict(dict)
    for row in records("benefits-and-cost-sharing"):
        pid, variant, label, copay, coins, covered = (
            row[5],
            row[6],
            SERVICES.get(row[7]),
            row[8],
            row[11],
            row[15],
        )
        if not label or pid not in attrs or variant != pid + "-01":
            continue
        value = (
            "Not covered"
            if covered == "Not Covered"
            else " + ".join(s for s in (copay, coins) if s and s != "Not Applicable")
        )
        if value:
            require(out[pid].setdefault(label, value) == value, "Conflicting benefits")
    return out


def terms(a, p, costs):
    raw = {k.lower(): v.strip() for k, v in a.items()}
    require(
        individual_variant(raw) and costs == p["benefits"], "Benefit control " + p["id"]
    )
    for field, key in [
        ("ded", "dedinntier1individual"),
        ("max", "inntier1individualmoop"),
    ]:
        total, med, drug = [money(raw[x + "ehb" + key]) for x in "tmd"]
        require(
            p[field] == ([total] if total is not None else [med, drug]),
            "Limits mismatch",
        )
    return {
        "id": a["PlanId"],
        "benefits": costs,
        "ded": p["ded"],
        "max": p["max"],
        "source": raw["urlforsummaryofbenefitscoverage"],
        "limits": p.get("limits", {}),
        "formulary": raw["formularyurl"],
        "directory": p["links"].get("Find providers", ""),
    }


def prepare():
    a, b, v = inputs()
    costs = benefits(a)
    for state, group in groupby(listings(a, b, v), lambda r: r[0]):
        designs = {}
        places = {}
        rows = []
        for st, c, name, region, p, attr, zips, fees in group:
            pid = p["id"]
            if pid not in designs:
                designs[pid] = terms(attr, p, costs[pid])
            base, tobacco = map(list, zip(*(fees[k] for k in AGES), strict=True))
            limits = ", ".join(zips)
            places.setdefault(c, [name, region, []])[2].append(
                [pid, p["name"], p["issuer"], p["metal"], region, base, tobacco, limits]
            )
            rows.append(
                {
                    "state": st,
                    "county": c,
                    "county_name": name,
                    "area": region,
                    "zip_restrictions": limits,
                    "plan_id": pid,
                    "carrier": p["issuer"],
                    "name": p["name"],
                    "metal": p["metal"],
                    "network_id": attr["NetworkId"],
                    "service_area": attr["ServiceAreaId"],
                    "base": base,
                    "tobacco": tobacco,
                }
            )
        yield state, designs, places, rows


URL = "https://download.cms.gov/marketplace-puf/2027/rate-puf.zip"


def page(state, designs, places):
    text = Path(__file__).with_name("marketplace_individual.html").read_text()
    text = (
        text.replace(
            "New Mexico Office of Superintendent of Insurance 2027 workbook",
            "CMS 2027 Rate PUF",
        )
        .replace("New Mexico", state)
        .replace(
            "The regulator lists the same amounts for tobacco and non-tobacco use.",
            "Choose the applicable tobacco category. The standard plan variant is shown. Catastrophic plans have separate eligibility requirements.",
        )
        .replace("rating area and source column", "rating area")
        .replace("Workbook column", "CMS rating area")
        .replace(
            "</form>",
            '<label>Rate<select id="tobacco"><option value="no">Non-tobacco</option><option value="yes">Tobacco</option></select></label></form>',
        )
        .replace(
            "county.onchange=age",
            "document.getElementById('tobacco').onchange=render;county.onchange=age",
        )
        .replace(
            "  if(terms.preferred)for",
            """  for(const [key,label] of [['ded','deductible'],['max','out-of-pocket maximum']]){
    if(terms[key].length===2)terms[key].forEach((v,j)=>{if(v!==null)pair((j?'Drug ':'Medical ')+label,usd.format(v))})
  }
  add(more,'p','Tier 1 cost sharing only. Service limits, exclusions and separate charges may apply. Check the plan documents.');
  for(const [url,title] of [[terms.formulary,'Drug list'],[terms.directory,'Provider directory']]){
   if(url?.startsWith('https://')){const a=add(add(more,'p',''),'a',title);a.href=url;a.rel='noreferrer'}
  }
  if(terms.preferred)for""",
        )
    )
    require(text.count("PLAN_DATA") == 1 and "CMS 2027" in text, "Template drift")
    return text.replace(
        "PLAN_DATA",
        json.dumps([places, designs, AGES, URL], separators=(",", ":")).replace(
            "<", r"\u003c"
        ),
    )


def build():
    with reservation(1500000000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="federal-individual-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        print(out, flush=True)
    summaries = {}
    for state, designs, places, rows in prepare():
        with (
            reservation(900000000),
            duckdb.connect(
                config={
                    "threads": 1,
                    "memory_limit": "1400MB",
                    "max_temp_directory_size": "0GB",
                }
            ) as d,
        ):
            folder = data_directory(out / state)
            file = data_directory(folder / state) / "individual.parquet"
            d.execute(
                "create table designs(plan_id varchar primary key,standard_terms varchar)"
            )
            d.executemany(
                "insert into designs values(?,?)",
                [(k, json.dumps(v, separators=(",", ":"))) for k, v in designs.items()],
            )
            d.execute(
                """copy (with controls as (select rec.* from unnest(?) t(rec))
              select * exclude(base,tobacco),2027 as year,? as source_sha,? as source_url,unnest(?) age_band,
              unnest(base) monthly_cents,unnest(tobacco) tobacco_monthly_cents from controls join designs using(plan_id))
              to ? (compression zstd,row_group_size 16384)""",
                [rows, PINS["rate"], URL, AGES, str(file)],
            )
            check = d.execute(
                """select county,plan_id,list(monthly_cents order by age_band),
              list(tobacco_monthly_cents order by age_band),list(age_band order by age_band),min(zip_restrictions),
              min(sha256(standard_terms)),count(distinct standard_terms)
              from read_parquet(?) group by county,plan_id""",
                [str(file)],
            ).fetchall()
            expected = {(r["county"], r["plan_id"]): r for r in rows}
            require(len(check) == len(expected) == len(rows), "Duplicate listings")
            import hashlib

            hashes = {
                k: hashlib.sha256(
                    json.dumps(v, separators=(",", ":")).encode()
                ).hexdigest()
                for k, v in designs.items()
            }
            for c, p, b, t, ages, limits, terms_sha, n in check:
                r = expected.pop((c, p))
                require(
                    ages == AGES
                    and b == r["base"]
                    and t == r["tobacco"]
                    and limits == r["zip_restrictions"]
                    and hashes[p] == terms_sha
                    and n == 1,
                    "Export drift",
                )
            web = folder / "index.html"
            web.write_text(page(state, designs, places))
            m = {
                "private": True,
                "individual": {state: hashfile(file)},
                "web": hashfile(web),
                "sources": PINS,
                "listings": len(rows),
                "plans": len(designs),
                "counties": len(places),
            }
            path = folder / "manifest.json"
            path.write_text(json.dumps(m, indent=2))
            summaries[state] = [hashfile(path), len(rows), len(designs), len(places)]
            print(state, summaries[state], flush=True)
    require(
        len(summaries) == 28 and sum(r[1] for r in summaries.values()) == 90647,
        "Missing federal market",
    )
    with reservation(1000000):
        summary = out / "summary.json"
        summary.write_text(json.dumps(summaries, indent=2))
        print(hashfile(summary))


if __name__ == "__main__":
    build()
