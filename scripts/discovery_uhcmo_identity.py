"""Reconcile MO hospital EIN, legal identity and CMS site evidence without prices."""

import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from scripts.discovery_rates import digest, require
from scripts.discovery_uhcmo import CMS, LOCAL, PINS

PLAN_AUDIT = "1374d11d1030ac35eb1c5939c936c09aad7c8dc50438b0cd57fd300fa3b4181c"
CCNS = {
    "1003201955": "261338",
    "1053353490": "260216",
    "1063494177": "260138",
    "1083601330": "260097",
    "1083624647": "261310",
    "1205837218": "261333",
    "1285664177": "260052",
    "1376686600": "260102",
    "1386619450": "260186",
    "1417991159": "261307",
    "1427098169": "260020",
    "1437179710": "",
    "1447284898": "260059",
    "1508859661": "260023",
    "1548215106": "261313",
    "1568481984": "260077",
    "1578504056": "260065",
    "1639177561": "261318",
    "1699769901": "260141",
    "1700112745": "260001",
    "1710909486": "263301",
    "1720163025": "261302",
    "1841274057": "261309",
    "1912948308": "261321",
    "1942241799": "260062",
    "1962578609": "261314",
}
FLAGS = {
    "1285664177": "UHC EIN listed for clinic. Hospital lists 562410022.",
    "1376686600": "Hospital index HTTP 403.",
    "1386619450": "Hospital index HTTP 403.",
    "1417991159": "NPPES ST, CMS no suffix, hospital also says Ave.",
    "1427098169": "CMS omits directional S.",
    "1437179710": "No CMS facility at ZIP. Registry rehabilitation taxonomy.",
    "1508859661": "CMS Crystal City 63019, hospital and NPPES Festus 63028.",
    "1548215106": "CMS adds Memorial to registered name.",
    "1578504056": "Different CMS street address.",
    "1639177561": "CMS PO box, physical location on hospital site.",
    "1699769901": "Multiple TINs per NPI. Shared hospital file.",
    "1700112745": "Hospital phone differs.",
    "1710909486": "Additional registry location in Chesterfield.",
    "1720163025": "No EIN in index. Different CMS phone.",
    "1912948308": "NPPES omits terminal ST, verified by hospital page.",
    "1942241799": "Additional registry location and shared EIN in Smithville.",
    "1962578609": "No EIN in index. MRF HEAD 403.",
}
EXTRA = {
    "pershing.html": ("https://phsmo.org/contact", ["130 East Lockling Ave."]),
    "jefferson.html": (
        "https://www.mercy.net/practice/mercy-hospital-jefferson/",
        ["1400 US Highway 61", "Festus", "63028", "(636) 933-1000"],
    ),
    "salem.html": (
        "https://www.smdh.net/",
        ["35629 Highway 72 Salem, Missouri 65560", "573.729.6626"],
    ),
}


def norm(name):
    return re.sub("[^A-Z0-9]", "", name.upper().replace("SAINT ", "ST "))


def street(s):
    tokens = {
        "AVENUE": "AVE",
        "EAST": "E",
        "WEST": "W",
        "NORTH": "N",
        "SOUTH": "S",
        "STREET": "ST",
        "ROAD": "RD",
        "PLACE": "PL",
        "DRIVE": "DR",
        "BOULEVARD": "BLVD",
        "ONE": "1",
    }
    return "".join(tokens.get(w, w) for w in re.sub("[.']", "", s.upper()).split())


def indexes():
    blocks = []
    for f in sorted(LOCAL.glob("*.txt")):
        domain = "www.saintlukeskc.org" if f.name == "hpt.txt" else f.stem
        for b in f.read_text(encoding="utf-8-sig").split("location-name:")[1:]:
            name = b.splitlines()[0].strip()
            [url] = re.findall("^mrf-url:\\s*(\\S+)", b, re.MULTILINE)
            m = re.search(r"/(\d{9})_", url)
            ein = m[1] if m else None
            if domain == "scmohospital.net":
                headers = (LOCAL / "scmohospital.net.headers").read_text()
                require(
                    "HTTP/2 200" in headers
                    and "filename=430915648_scotland-county-memorial-hospital_standardcharges.csv"
                    in headers,
                    "HEAD evidence changed",
                )
                ein = "430915648"
            blocks.append(
                {
                    "name": name,
                    "ein": ein,
                    "url": url,
                    "index": "https://" + domain + "/cms-hpt.txt",
                }
            )
    return blocks


def run():
    require(
        digest(CMS) == PINS[CMS] and digest(LOCAL / "review.json") == PLAN_AUDIT,
        "Inputs changed",
    )
    files = sorted(
        [LOCAL / ("registry.json" if n == "1912948308" else n + ".json") for n in CCNS]
        + list(LOCAL.glob("*.txt"))
        + [LOCAL / k for k in EXTRA]
        + [LOCAL / "scmohospital.net.headers"]
    )
    pins = {f.name: digest(f) for f in files}
    require(
        hashlib.sha256(json.dumps(pins, sort_keys=True).encode()).hexdigest()
        == "0e9cb5ac445fc08a6b3f4cd8e14af5d11a6348e7853ac8c4aa0a8758b06aae3d",
        "Review hospital or NPI changes",
    )
    for k, (_, terms) in EXTRA.items():
        require(
            all(term in (LOCAL / k).read_text(errors="replace") for term in terms),
            "Hospital page mismatch",
        )
    with CMS.open() as f:
        cms = {r["Facility ID"]: r for r in csv.DictReader(f) if r["State"] == "MO"}
    counties = {
        norm(v[0].removesuffix(" County")): k
        for k, v in json.loads(Path("site/us/data/MO.json").read_text()).items()
    }
    j = json.loads((LOCAL / "review.json").read_bytes())
    blocks = indexes()
    out = {}
    for n, ccn in CCNS.items():
        p = j["profiles"][n]
        [ein] = {v["ein"] for v in p["groups"].values()}
        f = "registry.json" if n == "1912948308" else n + ".json"
        [r] = json.loads((LOCAL / f).read_bytes())["results"]
        [a] = [x for x in r["addresses"] if x["address_purpose"] == "LOCATION"]
        require(
            r["number"] == n
            and r["enumeration_type"] == "NPI-2"
            and r["basic"]["status"] == "A"
            and r["basic"]["organization_name"] == p["organization"]
            and a["state"] == "MO"
            and a["postal_code"][:5] == p["postal"],
            "Registry mismatch " + n,
        )
        aliases = {o["organization_name"] for o in r["other_names"] if o["code"] == "3"}
        names = {norm(k) for k in aliases | {p["organization"]}}
        h = cms.get(ccn, {})
        county = county_key(h, counties)
        site_ok = bool(
            h
            and a["city"] == h["City/Town"]
            and a["postal_code"][:5] == h["ZIP Code"]
            and street(a["address_1"]) == street(h["Address"])
        )
        phone_ok = bool(
            h
            and re.sub(r"\D", "", a["telephone_number"])
            == re.sub(r"\D", "", h["Telephone Number"])
        )
        matches = [b for b in blocks if b["ein"] == ein]
        named = [b for b in matches if norm(b["name"]) in names]
        flags = FLAGS.get(n, "")
        strict = bool(
            site_ok
            and phone_ok
            and not flags
            and norm(h["Facility Name"]) in names
            and named
            and not r["practiceLocations"]
        )
        out[n] = {
            "ccn": ccn,
            "county": county,
            "empty_county": county in j["empty_counties"],
            "legal": p["organization"],
            "dba": sorted(aliases),
            "registry": "https://npiregistry.cms.hhs.gov/api/?version=2.1&number=" + n,
            "registry_site": [a["address_1"], a["city"], a["postal_code"][:5]],
            "other_sites": [
                [z["address_1"], z["city"], z["postal_code"][:5]]
                for z in r["practiceLocations"]
            ],
            "cms_site": [
                h.get(k)
                for k in (
                    "Facility Name",
                    "Address",
                    "City/Town",
                    "ZIP Code",
                    "County/Parish",
                )
            ],
            "street_city_zip": site_ok,
            "phone_match": phone_ok,
            "name_matches_cms": norm(h.get("Facility Name", "")) in names,
            "ein": ein,
            "ein_locations": matches,
            "ein_matches_name": bool(named),
            "review": flags,
            "independent_site_corroboration": strict,
            "source_billing_status": p["status"],
            "groups": sorted(p["groups"]),
            "basket_overlap": sorted(
                {"470", "788", "807"}
                & {d for g in p["groups"].values() for d in g["drgs"]}
            ),
        }
    return {
        "checked": "2026-12-25",
        "inputs": pins,
        "audit_sha": PLAN_AUDIT,
        "cms_sha": PINS[CMS],
        "pages": {k: v[0] for k, v in EXTRA.items()},
        "hospitals": out,
        "summary": dict(
            Counter(
                "corroborated" if v["independent_site_corroboration"] else "held"
                for v in out.values()
            )
        ),
        "limitations": "Independent corroboration cannot resolve a contradictory UHC business label, prove participation or transfer rates. Basket overlap checks three DRGs from the reviewed admission screen.",
        "prices_added": 0,
    }


def county_key(h, counties):
    if not h:
        return None
    return counties[norm(h["County/Parish"])]


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
