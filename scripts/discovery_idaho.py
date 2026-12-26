"""Verify Idaho synthetic identifiers, county scope and premium deltas. Offline only."""

import csv
import json
import re
import subprocess
from collections import Counter, defaultdict
from decimal import Decimal
from html import unescape
from pathlib import Path
from zipfile import ZipFile

from scripts.discovery_cdphp import ARCHIVE, MEMBERS, SITE
from scripts.discovery_continuity import historical, unique
from scripts.discovery_ky import SHA, SOURCE, geography, plans, resolve, rows
from scripts.discovery_lacare import FILINGS, PIN
from scripts.discovery_rates import digest, require
from scripts.discovery_sc_tn import LOCAL, RAW, csv_records

ROOT = Path("build/discovery-idaho")
SHARED = Path("build/discovery-synthetic")
RATES = SHARED / "rates.csv"
PAST = RAW / "idahosbepuf2026.zip"
AREAS = SITE / "ID.json"
BCI = "61589ID2360188"
BASE = "https://apps.doi.idaho.gov/main/publicforms/RateReview?Indiv=Yes&Group=&Year=2027&PM.County={}&submit=Show"
PUBLIC = {
    "review": "https://apps.doi.idaho.gov/main/publicforms/RateReview?Indiv=Yes&Year=2027",
    "molina.pdf": "https://doi.idaho.gov/wp-content/uploads/Consumer/Molina-91278_ID_RateIncreaseJustification_06_24_2026-1.pdf",
    "moda.pdf": "https://doi.idaho.gov/wp-content/uploads/Consumer/Moda-Ind-Preliminary-Rate-Justification.pdf",
    "regence.pdf": "https://doi.idaho.gov/wp-content/uploads/Consumer/Regence-Ind-Preliminary-Rate-Justification-1.pdf",
    "bci.pdf": "https://doi.idaho.gov/wp-content/uploads/Consumer/BCI-Ind-Preliminary-Rate-Justification.pdf",
    "portal": "https://www.molinahealthcare.com/machine-readable-files-us",
}
DIGESTS = {
    "review": "8e8b24a3dfdc17efdf49cdc5388ee44087b3adec1f9f83d6563e396c5ac1177f",
    "molina.pdf": "74e087096e061a5c8870a68910d9445bd47780ba16bff4bc9d40c3de3ce68a6d",
    "bci.pdf": "cc22db69dc1cb47fb7361eb1367d820e3560bd8d4f11fe8c21a3d564d82c91de",
    "regence.pdf": "655df422a5aee059a5e7a686763410040a161c104b1891586399facf2d5167fc",
    "moda.pdf": "3e3290be331989cef47589110e3b74d5ac3abdecbfb9a7e0869b779652b5f0c6",
    "portal": "e9253e33be0c2aea3a36ea1fba7ba0642dd46bb346691574d7797b3fb4e1f329",
}
SOURCES = {
    FILINGS: PIN[FILINGS],
    AREAS: "a11930fdbe69558490519c94ac0f474c14cb515f86b3cf9e7526d064d83d97da",
    PAST: "e983caa820967b0131706714186cce40700e2486a9b970b531448e29bd45c157",
    RATES: "2d6a915b9e43dbb78e74d47fe1de3c318327420d090e47fcd785d7cc1cb11b1f",
}
ISSUERS = {
    "91278": ("Molina Healthcare", "molina.pdf"),
    "61589": ("Blue Cross of Idaho Health Service", "bci.pdf"),
    "80588": ("Moda Health Plan, Inc.", "moda.pdf"),
    "44648": ("Regence BlueShield of Idaho", "regence.pdf"),
}
AGES = ("0-14", *map(str, range(15, 64)), "64 and over")


def county_rates(text, county):
    require(
        f"Rates by Metal Level - {county}" in text
        and "2027 Plan Name" in text
        and "age 40" in text,
        "Wrong DOI scope",
    )
    result = {}
    metal = None
    for row in re.findall(
        r"<tr[^>]*>(.*?)</tr>", text.split("tableizer-table")[-1], re.DOTALL
    ):
        fields = [
            " ".join(unescape(re.sub(r"<[^>]+>", "", s)).split())
            for s in re.findall("<td>(.*?)</td>", row, re.DOTALL)
        ]
        if not fields:
            continue
        issuer, name, cost = fields
        if not name:
            metal = issuer
            continue
        if "off exchange" in name.lower():
            continue
        key = (issuer, name, metal)
        require(
            metal
            and metal.lower() in name.lower()
            and key not in result
            and re.fullmatch(r"\$[\d,]+\.\d\d", cost),
            "Duplicate or invalid rate",
        )
        result[key] = int(Decimal(cost[1:].replace(",", "")) * 100)
    return result


def renewal_table(text):
    require(
        "Molina Healthcare of Utah" in text
        and "Marketplace Individual Rate Submission" in text
        and "2027 PMPM" in text,
        "Wrong submission",
    )
    result = {}
    for line in text.split("14-Digit Plan ID")[1].split("Total")[0].splitlines():
        match = re.match(
            r"\s*(91278ID\d{7})\s+(.+?)\s{2,}(Gold|Silver)\s+(\d+)\s+\$", line
        )
        if match:
            pid, name, metal, count = match.groups()
            require(pid not in result, "Duplicate renewal")
            result[pid] = [name, metal, int(count)]
        elif result and line.strip():
            result[pid][0] += " " + line.strip()
    require(
        len(result) == 7 and sum(v[2] for v in result.values()) == 670,
        "Incomplete Molina roster",
    )
    return result


def rbis(counties):
    hashes = {}
    fetched = defaultdict(list)
    with (
        ZipFile(ARCHIVE) as outer,
        outer.open("2026-10-20-RBIS.zip") as member,
        ZipFile(member) as rb,
    ):
        eligible, held = plans(
            (
                r
                for r in rows(rb, "INSURANCE_PLAN", hashes)
                if r["HIOS Plan ID"][:5] in ISSUERS
            ),
            {"ID"},
        )
        names, rating, _ = geography(rows(rb, "STATE_RATING_AREA", hashes), counties)
        for r in rows(rb, "ISSUER_SERVICE_AREA", hashes):
            if r["HIOS Issuer ID"] in ISSUERS and r["Market"] == "Individual":
                fetched[r["HIOS Issuer ID"], r["Service Area ID"]].append(r)
    require(
        hashes
        == {
            **MEMBERS,
            "RBIS.STATE_RATING_AREA_20261020163407": "63567cd8d72317fd256ae4b7d2b04ace7a527ebff0e18656e0561358dc620c44",
        }
        and not held,
        "CMS members",
    )
    selected = {
        k: p
        for k, p in eligible.items()
        if k == BCI or k[:5] in {"91278", "44648", "80588"}
    }
    require(
        len(selected) == 20 and all(p["exchange"] == "Both" for p in selected.values()),
        "CMS plans",
    )
    scope = {}
    for pid, p in selected.items():
        region = resolve(
            pid[:5], "ID", fetched[pid[:5], p["service_area"]], counties, names, {}
        )
        require(region and not any(region.values()), "CMS ZIP restrictions")
        scope[pid] = set(region)
    return selected, scope, rating, hashes


def listings(counties, rating):
    footprint = defaultdict(dict)
    by_local = {}
    prices = {}
    inputs = {}
    existing = set()
    advertised = defaultdict(set)
    for fips, (county, area, *_) in sorted(counties["ID"].items()):
        number = (int(fips[-3:]) + 1) // 2
        f = LOCAL / f"idbenefits/{number}.html"
        site = SITE / f"ID27/{fips}.json"
        page = f.read_text()
        doi = county_rates(page, county)
        for label in doi:
            advertised[label].add(fips)
        card = json.loads(site.read_bytes())
        require(card["year"] == 2027 and area == rating[fips], "Rate scope")
        inputs[fips] = {
            "url": BASE.format(number),
            "doi_sha256": digest(f),
            "site_sha256": digest(site),
        }
        for v in card["plans"]:
            cid = v["id"]
            if not cid.startswith("ID27-"):
                existing.add(cid)
                continue
            issuer = (
                "Blue Cross of Idaho Health Service"
                if v["issuer"] == "Blue Cross of Idaho"
                else v["issuer"]
            )
            label = (issuer, v["name"], v["metal"])
            require(
                by_local.setdefault(cid, label) == label
                and fips not in footprint[cid]
                and label in doi,
                "Ambiguous Idaho listing",
            )
            band = v["rates"][area]
            require(
                len(band) == 51
                and band[26] == doi[label]
                and prices.setdefault((cid, area), band) == band,
                "DOI age 40 or region mismatch",
            )
            footprint[cid][fips] = {"rating_area": area, "doi_age_40_cents": doi[label]}
    require(
        len(footprint) == 27 and sum(map(len, footprint.values())) == 610,
        "Incomplete synthetic scope",
    )
    for cid, label in by_local.items():
        require(footprint[cid].keys() == advertised[label], "Incomplete DOI scope")
    return footprint, by_local, prices, inputs, existing


def canonical():
    for path, sha in SOURCES.items():
        require(digest(path) == sha, str(path))
    for key, sha in DIGESTS.items():
        require(digest(ROOT / key) == sha, key)
    review = (ROOT / "review").read_text().replace(".pdf '", ".pdf'")
    for issuer, key in ISSUERS.values():
        require(
            f"href='{PUBLIC[key]}'>{issuer}</a>" in review, "Missing DOI issuer link"
        )
    require(
        "<title>Error Page</title>" in (ROOT / "portal").read_text(errors="replace"),
        "Review new portal",
    )
    text = subprocess.run(
        ["pdftotext", "-layout", str(ROOT / "molina.pdf"), "-"],
        capture_output=True,
        check=True,
        text=True,
    ).stdout
    renewals = renewal_table(text)
    counties = {"ID": json.loads(AREAS.read_bytes())}
    cms, scope, rating, hashes = rbis(counties)
    footprints, labels, prices, inputs, existing = listings(counties, rating)
    filings = unique(
        (
            v
            for v in csv_records("parity20/filings-2027.csv")
            if v["state"] == "ID" and v["hios_id"] in (cms.keys() | renewals.keys())
        ),
        lambda v: v["hios_id"],
    )
    old, networks, areas = historical(PAST, "ID", set(ISSUERS))
    require(len(filings) == 27 and not existing.intersection(filings), "Duplicate IDs")
    by_label = unique(labels, lambda cid: labels[cid])
    out = {}
    for pid, v in sorted(filings.items()):
        issuer = pid[:5]
        owner = ISSUERS[issuer][0]
        require(
            v["submission"] == f"URR-{issuer}ID-2027-10" and v["year"] == "2027",
            "URR market",
        )
        preliminary = cms.get(pid)
        if pid in renewals:
            name, metal, members = renewals[pid]
            require(
                [v["name"], v["metal"], int(v["filing_enrollment"])]
                == [name, metal, members]
                and v["company"] == "Molina Healthcare of Utah"
                and not preliminary,
                "Renewal conflict",
            )
        else:
            name, metal = (
                preliminary["name"],
                preliminary["metal"].removeprefix("Expanded "),
            )
            require(
                v["metal"] == metal
                and (
                    name.replace(",", "") == v["name"]
                    or (
                        pid == BCI
                        and name == "Hometown Southwest Gold 2000"
                        and v["name"] == "Hometown Southwest Gold Connect 2000"
                    )
                ),
                "Unexpected URR variance",
            )
        cid = by_label[owner, name, metal]
        require(
            v["base_calculator_id"] == ("" if pid == BCI else cid) and cid not in out,
            "Alias ambiguity",
        )
        footprint = footprints[cid]
        if preliminary:
            require(scope[pid] == footprint.keys(), "Partial offering coverage")
        prior = {}
        if pid in old:
            area = old[pid]["SERVICE AREA ID"]
            network = old[pid]["NETWORK ID"]
            previous = {k[2] for k in areas if k[:2] == (issuer, area)}
            require(
                previous == footprint.keys()
                and (
                    not preliminary
                    or (preliminary["network"], preliminary["service_area"])
                    == (network, area)
                ),
                "Prior network conflict",
            )
            prior = {
                "service_area": area,
                "network": network,
                "network_name": networks[issuer, network]["NETWORK NAME"].strip(),
            }
        require(prior or v["category"] == "New", "Missing renewal")
        out[cid] = {
            "hios_id": pid,
            "issuer": owner,
            "name": name,
            "metal": metal,
            "submission": v["submission"],
            "company": v["company"],
            "filing_name": v["name"],
            "category": v["category"],
            "cms_2027": preliminary,
            "sbe_2026": prior,
            "counties": footprint,
            "evidence": "CMS published indicator, both markets, DOI name, metal, counties and age 40"
            if preliminary
            else "DOI marketplace renewal plus URR and DOI county rates, no 2027 CMS network or ZIP proof",
        }
    return out, prices, inputs, hashes


def different(candidate, reference):
    require(
        len(candidate) == 51
        and reference.keys() == set(AGES)
        and candidate[26] == reference["40"],
        "CMS age 40",
    )
    return {
        age: (value, reference[age])
        for age, value in zip(AGES, candidate, strict=True)
        if value != reference[age]
    }


def comparison(out, prices):
    schedules = defaultdict(dict)
    with RATES.open() as src:
        for v in csv.DictReader(src):
            if v["state"] != "ID":
                continue
            schedule = schedules[v["hios_id"], v["area"]]
            require(v["age_band"] not in schedule, "Duplicate age")
            schedule[v["age_band"]] = int(v["monthly_cents"])
    seen = set()
    deltas = []
    totals = Counter()
    for (cid, area), band in sorted(prices.items()):
        p = out[cid]
        if not p["cms_2027"]:
            continue
        pid = p["hios_id"]
        seen.add((pid, area))
        delta = different(band, schedules[pid, area])
        n = sum(v["rating_area"] == area for v in p["counties"].values())
        totals[pid[:5]] += len(delta) * n
        for age, (site, reference) in delta.items():
            deltas.append([pid, area, age, site, reference, site - reference, n])
    require(seen == schedules.keys() and len(seen) == 103, "CMS schedules")
    return totals, sorted(deltas)


def main():
    out, prices, inputs, hashes = canonical()
    totals, deltas = comparison(out, prices)
    f = ROOT / "age-deltas.csv"
    with f.open("w", newline="") as dst:
        writer = csv.writer(dst, lineterminator="\n")
        writer.writerow(
            [
                "hios_id",
                "area",
                "age_band",
                "catalog_cents",
                "preliminary_cents",
                "delta_cents",
                "county_count",
            ]
        )
        writer.writerows(deltas)
    data = {
        "plans": out,
        "year": 2027,
        "inputs": inputs,
        "cms_members": hashes,
        "archive": SOURCE,
        "archive_sha256": SHA,
        "sha256": {str(k): v for k, v in SOURCES.items()},
        "public": {k: {"url": u, "sha256": DIGESTS[k]} for k, u in PUBLIC.items()},
        "molina_dba": "https://www.molinahealthcare.com/en/about/officers-directors",
        "portal": "Error page. Not price evidence.",
        "county_age_differences": totals,
        "differences_sha256": digest(f),
    }
    target = ROOT / "audit.json"
    target.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")
    print(digest(target), totals, len(deltas), digest(f))


if __name__ == "__main__":
    main()
