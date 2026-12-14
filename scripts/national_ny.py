"""Join NY DFS 2027 approved family rates with final exhibits 18 and 23."""

import argparse
import hashlib
import io
import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zipfile import ZipFile

from python_calamine import CalamineWorkbook

if __package__:
    from . import national_excellus, national_healthfirst
    from .national import SITE, save
    from .national_sbc import fetch
else:
    import national_excellus
    import national_healthfirst
    from national import SITE, save
    from national_sbc import fetch

CHART_PAGE = "18"
BASE = "https://myportal.dfs.ny.gov/documents/538523/"
SOURCES = json.loads(Path(__file__).with_name("national_ny_sources.json").read_text())
FILES = [
    ("47770041", "ApprRatesTemplate"),
    ("47770089", "FinalExhibits"),
    ("47769861", "Application"),
]


def source(cache, issuer):
    slug, *hashes = SOURCES[issuer]
    docs = []
    for (folder, suffix), digest in zip(FILES, hashes, strict=True):
        name = slug + "_" + suffix
        url = BASE + folder + "/" + name
        path = fetch(cache / name, url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Review changed New York filing: " + url)
        docs.append((path, url))
    return docs


def sheet(raw, name):
    book = CalamineWorkbook.from_filelike(io.BytesIO(raw))
    return (
        book.get_sheet_by_index(name).to_python()
        if isinstance(name, int)
        else book.get_sheet_by_name(name).to_python()
    )


def rates(path):
    raw = path.read_bytes()
    books = [raw]
    if raw.startswith(b"PK"):
        with ZipFile(path) as z:
            books = [z.read(n) for n in z.namelist()]
    result = {}
    for book in books:
        table = sheet(book, 2)
        assert (
            "2027" in table[0][0]
            and table[11][4] == "Individual Rate*"
            and table[11][6] == "Couple*"
        )
        for row in table[13:]:
            if not row[0]:
                continue
            pid, region = row[:2]
            band = [row[4], *row[6:13]]
            assert len(band) == 8 and all(x > 0 for x in band)
            values = [
                int(
                    (Decimal(str(x)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)
                )
                for x in band
            ]
            area = region.removeprefix("Rating Area ")
            if result.setdefault(pid, {}).setdefault(area, values) != values:
                raise ValueError(f"Conflicting rate for {pid} in area {area}")
    return result


def exhibits(path):
    with ZipFile(path) as z:

        def read(key, name):
            (n,) = [n for n in z.namelist() if "_IN_" + key + "_" in n]
            return sheet(z.read(n), name)

        plans = {
            r[12]: r
            for r in read("18", "Import-Master")
            if r[12] and "NY" in str(r[12])
        }
        for r in read("23", "23")[2:]:
            if r[7] != "On" or not r[4].endswith("01") or r[16].lower() != "no":
                continue
            areas = {
                str(i)
                for i, x in enumerate(r[70:78], 1)
                if isinstance(x, float) and x > 0
            }
            if areas:
                yield r, plans[r[4][:14]], areas


# Attachment B in the Healthfirst filing. Lab and imaging assume freestanding sites.
SERVICES = [
    "Primary care",
    "Specialist",
    "Urgent care",
    "Emergency room",
    "Lab tests",
    "Imaging",
    "X-rays",
    "Tier 1 drugs",
    "Tier 2 drugs",
    "Tier 3 drugs",
]
STANDARD = {
    "Platinum": (0, 4000, 15, 35, 55, 100, 35, 35, 35, 10, 30, 60),
    "Gold": (1200, 12000, 25, 40, 60, 150, 40, 40, 40, 10, 35, 70),
    "Silver": (3750, 12000, 30, 65, 70, 500, 50, 175, 75, 15, 40, 75),
    "Bronze": (5025, 12000, 50, 75, 75, 500, 50, 175, 75, 10, 35, 70),
    "Catastrophic": (12000, 12000, *([0] * 10)),
}
HIGHMARK = {
    "Platinum": (0, 5700, 0, 0, 0, 250, 0, "10%", "10%", 5),
    "Gold": (0, 8600, 30, 30, 60, 400, 20, "50%", "50%", 5),
    "Silver": (0, 10800, 50, 50, 100, 1500, 50, "50%", "50%", 15),
    "Bronze": (0, 11700, 80, 80, 100, 2750, 80, "50%", "50%", 25),
}


# Reviewed in-network base designs, keyed by the seven digits after NY.
# Columns are PDF page, deductible, limit, PCP, specialist, ER. A trailing
# "d" means after deductible. Leave ambiguous services out of the estimator.
OTHER = {
    "CDPHP": {
        "0280021 0280022": (8, 3750, 7500, "15%d", "15%d", "15%d"),
        "0280029 0280030": (8, 6750, 8000, "30%d", "30%d", "30%d"),
        "0280129 0280130": (8, 200, 6000, None, None, "10%d"),
        "0280145 0280146": (8, 7800, 7800, "0d", "0d", "0d"),
        "0280147 0280148": (8, 0, 4000, "0", "30", "200"),
        "0280149 0280150": (8, 3250, 8500, "25d", "50d", "500d"),
        "0280154 0280155": (8, 0, 11000, None, "60", "600"),
    },
    "Excellus": {
        "0880007 0880009 0930007 0930009": (17, 0, 6500, "15", "35", "250"),
        "0890013 0890015 0940013 0940015": (17, 1500, 9500, "25", "40", None),
        "0900007 0900009 0950007 0950009": (17, 3600, 8600, "20%d", "20%d", "20%d"),
        "0900011 0900013 0950011 0950013": (17, 6500, 8500, "50%d", "50%d", "50%d"),
        "0900021 0900023 0950021 0950023": (17, 12000, 12000, "0d", "0d", "0d"),
        "0900037 0900039 0950037 0950039": (17, 4500, 8000, "20%d", "20%d", "20%d"),
        "0920001 0920003": (17, 1100, 9500, "25", "40", None),
        "0920005 0920007": (17, 3500, 10500, "30", "50", None),
    },
    "Fidelis Care": {
        "0550001 0560001": (36, 1200, 12000, "25d", "40d", "150d"),
        "0610001 0620001": (36, 5500, 8350, "50%d", "50%d", "50%d"),
    },
    "MVP Health Care": {
        "0150008 0150015": (11, 6400, 9500, "40%d", "40%d", "40%d"),
        "0150010 0150018": (12, 1200, 5900, "15", "50d", "350"),
        "0150108 0150109": (12, 3350, 9700, "35d", "50d", "300d"),
        "0200004 0200007": (11, 6150, 8400, "30d", "50d", "500d"),
        "0200005 0200008": (12, 3200, 7800, "30d", "60d", "375d"),
        "0200006 0200009": (12, 1850, 6900, "5d", "25d", "150d"),
    },
    "MetroPlusHealth": {
        "0180001 0180002": (14, 0, 4000, "10", "20", "150"),
        "0220001 0220002": (14, 1280, 12000, "25d", "35d", "150d"),
    },
    "UnitedHealthcare": {"0010030 0010031": (35, 6750, 12000, "70", "85", "1000")},
}


def other_design(pid, issuer, links):
    code = pid[7:]
    if issuer == "Healthfirst":
        # The member summaries replace the earlier application values.
        return {"benefits": {}}
    ((page, ded, limit, pcp, spec, er),) = [
        values for codes, values in OTHER[issuer].items() if code in codes.split()
    ]
    links["Benefit details"] = links["Rate filing"] + "#page=" + str(page)
    benefits = {"Eligible preventive care": "No Charge"}
    for label, value in (
        ("Primary care", pcp),
        ("Specialist", spec),
        ("Emergency room", er),
    ):
        if value is None:
            continue
        amount = value.removesuffix("d")
        fee = (
            "No Charge" if amount == "0" else amount if "%" in amount else "$" + amount
        )
        benefits[label] = fee + (" after deductible" if value.endswith("d") else "")
    result = {"ded": [ded], "max": [limit], "benefits": benefits}
    if issuer == "MVP Health Care":
        aggregate = code in ("0200005", "0200008", "0200006", "0200009")
        result["family"] = {
            "ded": [[2 * ded if aggregate else ded, 2 * ded]],
            "max": [[limit, 2 * limit]],
        }
        if code.startswith("015"):
            result["freeVisits"] = {"Primary care": 3}
    if issuer == "MetroPlusHealth" and ded:
        result["primaryAllowance"] = 3
    return result


def design(metal, standard, issuer, pid, links):
    if not standard and issuer != "Highmark":
        return other_design(pid, issuer, links)
    ded, limit, *fees = (STANDARD if standard else HIGHMARK)[metal]
    benefits = {"Eligible preventive care": "No Charge"}
    labels = SERVICES if standard else [*SERVICES[:7], "Generic drugs"]
    for service, fee in zip(labels, fees, strict=True):
        rule = fee if isinstance(fee, str) else f"${fee}" if fee else "No Charge"
        if ded and (
            not service.endswith(" drugs") or metal in ("Bronze", "Catastrophic")
        ):
            rule += " after deductible"
        benefits[service] = rule
    benefits["Outpatient mental health"] = benefits["Primary care"]
    result = {"ded": [ded], "max": [limit], "benefits": benefits}
    if standard:
        result["family"] = {"ded": [[ded, 2 * ded]], "max": [[limit, 2 * limit]]}
        benefits["Chiropractic care"] = benefits["Specialist"]
        if metal == "Catastrophic":
            result.update(
                freeVisits={"Primary care": 3, "Outpatient mental health": 3},
                sharedVisits=True,
            )
        elif metal in ("Silver", "Bronze"):
            result["beforeDeductibleVisits"] = 1 if metal == "Silver" else 3
            if issuer == "Fidelis Care":
                result["creditEarlyCopays"] = True
    return result


def build(cache):
    leaf = national_healthfirst.summaries(cache)
    counties = json.loads((SITE / "data/NY.json").read_bytes())
    output = {k: [] for k in counties}
    # Require a continuing HIOS plan in the county as well as a current rate.
    # The 2027 MVP region table withdraws five counties in rating area 7.
    previous = {}
    for fips, (_, _, key) in counties.items():
        for p in json.loads((SITE / "data/NY" / (key + ".json")).read_bytes())["plans"]:
            previous.setdefault(p["id"], []).append(fips)
    seen = {}
    for issuer in SOURCES:
        (rate_path, rate_url), (exhibit_path, exhibit_url), (_, app_url) = source(
            cache, issuer
        )
        bands = rates(rate_path)
        for row, info, areas in exhibits(exhibit_path):
            pid = row[4][:14]
            assert set(bands[pid]) == areas, (issuer, pid, areas, list(bands[pid]))
            # Two MVP plans have separate rows for their predecessor IDs.
            signature = row[6:19] + row[70:78]
            if pid in seen:
                assert seen[pid] == signature
                continue
            seen[pid] = signature
            metal = row[6]
            standard = row[8] == "Standard"
            name = info[11].strip()
            if metal.lower() not in name.lower():
                name = metal + " · " + name
            if (
                "dep" not in name.lower()
                and "age 29" not in name.lower()
                and metal != "Catastrophic"
            ):
                name += f" · Dependent age limit {int(row[9])}"
            if issuer.lower() not in name.lower():
                name = issuer + " · " + name
            links = {
                "Approved rates (download)": rate_url,
                "Final exhibits (ZIP)": exhibit_url,
                "Rate filing": app_url,
            }
            if standard:
                links["Standard benefit chart"] = (
                    BASE
                    + "47769861/"
                    + SOURCES["Healthfirst"][0]
                    + "_Application#page="
                    + CHART_PAGE
                )
            elif issuer == "Highmark":
                links["Benefit details"] = app_url + "#page=13"
            plan = dict(
                id=pid,
                issuer=issuer,
                name=name,
                metal=metal,
                type=info[10].strip(),
                network="",
                referral="Check plan",
                examples=[None] * 3,
                hsa=row[18].lower() == "yes" or metal in ("Bronze", "Catastrophic"),
                links=links,
                nyStandard=standard,
                **design(metal, standard, issuer, pid, links),
            )
            if issuer == "Fidelis Care":
                # NYQHC 2027 rate manual, pp. 28–31 and 36–39. Both
                # nonstandard designs use their metal's DME percentage.
                equipment = {
                    "Platinum": "10%",
                    "Gold": "20% after deductible",
                    "Silver": "30% after deductible",
                    "Bronze": "50% after deductible",
                    "Catastrophic": "No Charge after deductible",
                }
                if not standard and pid[7:] not in {
                    "0550001",
                    "0560001",
                    "0610001",
                    "0620001",
                }:
                    raise ValueError("Review Fidelis medical supplies for " + pid)
                plan["benefits"]["Medical equipment"] = equipment[metal]
                links["Equipment and medical supplies"] = app_url + (
                    "#page=28" if standard else "#page=36"
                )
            if issuer == "Healthfirst":
                national_healthfirst.attach(plan, leaf)
            elif issuer == "Excellus":
                national_excellus.attach(plan)
            if row[12].lower() == "yes":
                plan["includes"] = ["Pediatric dental"]
            for fips in previous[pid]:
                county, area, _ = counties[fips]
                if issuer == "MVP Health Care" and county.split(" County")[0] in {
                    "Clinton",
                    "Essex",
                    "Franklin",
                    "Hamilton",
                    "St. Lawrence",
                }:
                    continue
                assert area in areas
                output[fips].append({**plan, "rates": {area: bands[pid][area]}})
    assert len(seen) == 236 and len(output) == 62 and all(output.values())
    return output


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cache", type=Path)
    for code, plans in build(ap.parse_args().cache).items():
        save(SITE / "data/NY27" / (code + ".json"), {"year": 2027, "plans": plans})
