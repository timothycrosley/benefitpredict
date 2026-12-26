"""Compare retained CCN, NPI and address evidence, with no inferred secondary sites."""

import csv
import json
from pathlib import Path
from urllib.parse import urlencode

from scripts.discovery_rates import digest, require
from scripts.discovery_uhcmo import CMS, PINS
from scripts.discovery_uhcmo_identity import CCNS, street

BASE = (
    "https://data.cms.gov/data-api/v1/dataset/f6f6505c-e8b0-4d57-b258-e2b94133aaf2/data"
)
DIR = Path("build/discovery-enrollments")
FILES = {
    "1427147883": "df3e6263c7bcb16666283f9ca5c55fce85daacf9447773ce12341ee632e5cd04",
    "280040": "df3e6263c7bcb16666283f9ca5c55fce85daacf9447773ce12341ee632e5cd04",
    "1609007525": "98952a5843952259ba423f82c40f76172baaf7704233ec74b1a2f066b3f33b6c",
    "280132": "98952a5843952259ba423f82c40f76172baaf7704233ec74b1a2f066b3f33b6c",
    "1003814971": "a379f11c84bbf9efda1ac0e2e4eb7e1b4eb363154505fc683dad8ba90d15301e",
    "010144": "a379f11c84bbf9efda1ac0e2e4eb7e1b4eb363154505fc683dad8ba90d15301e",
    "191300": "13d4d5a539a5534a0e90d8610a683c75ff3263c7c1507ca9362f8bd15bf3ceef",
    "440109": "41d457a60019e4ba47dcbf610fbe4f82091ad6058c011cfa4759faa6f12cc3ea",
    "441300": "491cdd481e6b3f8c0c71b7e5d7618204ce353d192487b42938903e844be80dc0",
    "450876": "9097b124fcc9b7dcc43f40bb2294d9edb1fb6cf1cefa6b7e7f9c0aa419df9450",
    "1013068808": "9b155cabdf3ae4f426e2224942edef8efc978cc86d26ee862ac0f1e209c79a4d",
    "1245275254": "e2e3c95ca36a267c536b82e97db7365181b8069c6d583554dfc28e6913414c66",
    "1407903586": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
    "1588614036": "13d4d5a539a5534a0e90d8610a683c75ff3263c7c1507ca9362f8bd15bf3ceef",
    "1699754812": "41d457a60019e4ba47dcbf610fbe4f82091ad6058c011cfa4759faa6f12cc3ea",
    "1720096019": "d8d00143f9ec6b3559f5fd12806ac6b4774d0f7901cc0ce31e1f4fd27f6c35fb",
    "1952306672": "2f2bb677dc22dacd0112b507ed2515f86062b33c84d36cf64c9f7ac1c3eee6c9",
    "MO": "5c61987977489515e4c1073c59f5057bed0c2a1decf9fe66cb6e56aafd30f7cc",
}
NPPES = {
    "NPPES-1013068808": "111ef01e7d33fcd3a8266f159a3f339b8657f131d14607332abfb16a8ee22470",
    "NPPES-1588614036": "23066d15b618a6c83b26901b5ba20242a66ee8277654e49e28ffffb351766d8e",
}
TARGETS = {
    **CCNS,
    "1427147883": "280040",
    "1609007525": "280132",
    "1003814971": "010144",
    "1013068808": "191300",
    "1588614036": "191300",
    "1699754812": "440109",
    "1245275254": "441300",
    "1407903586": "450876",
    "1952306672": "451319",
    "1720096019": "451373",
}
FIELDS = (
    "ENROLLMENT ID",
    "ASSOCIATE ID",
    "LOCATION OTHER TYPE TEXT",
    "NPI",
    "MULTIPLE NPI FLAG",
    "CCN",
    "ORGANIZATION NAME",
    "DOING BUSINESS AS NAME",
    "ADDRESS LINE 1",
    "ADDRESS LINE 2",
    "CITY",
    "STATE",
    "ZIP CODE",
    "PRACTICE LOCATION TYPE",
    "PROVIDER TYPE CODE",
    "REH CONVERSION FLAG",
    "REH CONVERSION DATE",
    "CAH OR HOSPITAL CCN",
)


def query(key):
    field = {2: "STATE", 6: "CCN", 10: "NPI"}[len(key)]
    size = 250 if field == "STATE" else 10
    return field, size, BASE + "?" + urlencode({f"filter[{field}]": key, "size": size})


def trace(npi, ccn, rows):
    out = []
    for r in rows:
        by_npi = r["NPI"] == npi
        by_ccn = bool(ccn) and r["CCN"] == ccn
        if by_npi or by_ccn:
            out.append(
                {
                    "npi_agrees": by_npi,
                    "ccn_agrees": by_ccn,
                    "enrollment": {k: r.get(k) for k in FIELDS},
                }
            )
    return out


def read():
    files = {}
    rows = {}
    for k, sha in FILES.items():
        path = DIR / (k + ".json")
        field, size, url = query(k)
        require(digest(path) == sha, "Enrollment response drift")
        data = json.loads(path.read_bytes())
        require(
            len(data) < size and all(r[field] == k for r in data),
            "Review CMS filter or pagination",
        )
        files[k] = {"sha256": sha, "source": url, "rows": len(data)}
        for r in data:
            require(
                rows.setdefault(r["ENROLLMENT ID"], r) == r,
                "Enrollment drift across queries",
            )
    return rows.values(), files


def la_check(pairs):
    proofs = {}
    for key, sha in NPPES.items():
        p = DIR / (key + ".json")
        require(digest(p) == sha, "Check Louisiana NPPES source")
        [r] = json.loads(p.read_bytes())["results"]
        [a] = [x for x in r["addresses"] if x["address_purpose"] == "LOCATION"]
        n = r["number"]
        require(
            key == "NPPES-" + n
            and r["basic"]["status"] == "A"
            and r["enumeration_type"] == "NPI-2"
            and a["address_1"] == "16874 HIGHWAY 43"
            and a["city"] == "GREENSBURG"
            and a["postal_code"][:5] == "70441"
            and a["state"] == "LA"
            and [t["code"] for t in r["taxonomies"] if t["primary"]] == ["282NC0060X"],
            "Louisiana identity drift",
        )
        proofs[n] = {
            "url": "https://npiregistry.cms.hhs.gov/api/?version=2.1&number=" + n,
            "sha256": sha,
            "legal_name": r["basic"]["organization_name"],
            "address": a["address_1"],
            "primary": "282NC0060X",
        }
    [primary] = pairs["1588614036"]["links"]
    [swing] = [v for v in pairs["1013068808"]["links"] if v["npi_agrees"]]
    require(
        primary["ccn_agrees"]
        and primary["enrollment"]["LOCATION OTHER TYPE TEXT"] == "MAIN LOCATION-CAH"
        and swing["enrollment"]["CCN"] == "19Z300"
        and swing["enrollment"]["PRACTICE LOCATION TYPE"] == "HOSPITAL SWING-BED UNIT"
        and primary["enrollment"]["ASSOCIATE ID"]
        == swing["enrollment"]["ASSOCIATE ID"],
        "Recheck hospital roles",
    )
    return proofs


def run():
    require(digest(CMS) == PINS[CMS], "CMS hospital roster drift")
    with CMS.open() as f:
        hospitals = {r["Facility ID"]: r for r in csv.DictReader(f)}
    rows, files = read()
    pairs = {}
    for n, c in TARGETS.items():
        links = trace(n, c, rows)
        h = hospitals.get(c, {})
        for link in links:
            r = link["enrollment"]
            link["address_matches_ccn_roster"] = bool(
                link["ccn_agrees"]
                and h
                and street(h["Address"]) == street(r["ADDRESS LINE 1"])
                and not r["ADDRESS LINE 2"]
                and r["CITY"] == h["City/Town"]
                and r["STATE"] == h["State"]
                and r["ZIP CODE"][:5] == h["ZIP Code"]
            )
        pairs[n] = {
            "target_ccn": c,
            "site": [
                h.get(k)
                for k in (
                    "Facility Name",
                    "Address",
                    "City/Town",
                    "State",
                    "ZIP Code",
                    "County/Parish",
                )
            ],
            "links": links,
        }
    require(
        sum(
            any(x["npi_agrees"] and x["ccn_agrees"] for x in pairs[n]["links"])
            for n in CCNS
        )
        == 24,
        "MO coverage changed",
    )
    require(
        files["1407903586"]["rows"] == 0
        and pairs["1407903586"]["links"][0]["enrollment"]["NPI"] == "1922001775"
        and files["1952306672"]["rows"] == 2
        and not pairs["1720096019"]["links"][0]["address_matches_ccn_roster"],
        "Texas identity drift",
    )
    require(
        len(pairs["1699754812"]["links"]) == 1
        and {l["enrollment"]["CCN"] for l in pairs["1245275254"]["links"]}
        == {"441300", "44Z300"},
        "TN enrollment drift",
    )
    for n in ("1003814971", "1427147883", "1609007525"):
        [hit] = pairs[n]["links"]
        require(
            FILES[n] == FILES[TARGETS[n]]
            and hit["npi_agrees"]
            and hit["ccn_agrees"]
            and hit["enrollment"]["PRACTICE LOCATION TYPE"]
            == "MAIN/PRIMARY HOSPITAL LOCATION",
            "AL NE mismatch",
        )
    return {
        "louisiana_nppes": la_check(pairs),
        "checked": "2026-12-25",
        "cms_sha256": PINS[CMS],
        "queries": files,
        "pairs": pairs,
        "limits": "Main enrollment responses only. CCN and NPI are distinct filters. No secondary address inference, tax evidence, participation or pricing credit.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
