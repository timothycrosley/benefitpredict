"""Combine the targeted CMS projection with clinical office proof. ZIPs are search hints."""

import gzip
import json
import os
from collections import Counter, defaultdict

from scripts.discovery_centene_office import norm, office, roles
from scripts.discovery_centene_sites import ZIP_SHA, zipareas
from scripts.discovery_centene_targets import ADDRESSES, DIR, save
from scripts.discovery_dac_subset import HASH
from scripts.discovery_rates import digest, require

DAC = "b2bbb634f666da4aaa6be33c43eb815ac6b6dc8a52610d731edd72c3a28df11f"
TERMS = "6e81b6bfaefab74a1bc3f1f5e78270222211faa538ea6ce460410d894c4443c4"
TARGETS = "1afa5e1c0dc603032fbc5cfa739ce5b4cc36dc44457e29bdcd8917e147af4086"


def load(path, pin):
    require(digest(path) == pin, "Subset drift")
    return json.loads(gzip.decompress(path.read_bytes()))


def review(data, terms, dac, zips):
    roster = defaultdict(list)
    for r in dac["rows"]["centene"]:
        roster[r["npi"]].append(r)
    result = {"primary": [], "secondary": []}
    grouped = defaultdict(list)
    for panel, links in terms["links"].items():
        for i, a in enumerate(links):
            s = data["sites"][a["site_index"]]
            t = a["term"]
            d = office(s, roster[s["npi"]])
            if (
                not d
                or norm(d["business"]) != norm(t["business_name"])
                or a["role"] not in roles(t, s["taxonomy"], d["specialty"])
            ):
                continue
            z = s["postal"]
            counties = sorted(zips[z])
            require(
                set(counties).intersection(data["panels"][panel]["target_counties"])
                == set(s["targets"][panel]),
                "ZIP drift",
            )
            bucket = "primary" if s["registry_city_zip"] else "secondary"
            record = {
                "panel": panel,
                "term_index": i,
                "site_index": a["site_index"],
                "term": t,
                "site": s,
                "dac": d,
                "zcta_counties": counties,
                "role": a["role"],
            }
            result[bucket].append(record)
            grouped[panel, z, bucket].append(record)
    ranks = []
    for (panel, z, bucket), group in sorted(grouped.items()):
        ok = [r for r in group if r["site"]["accepting"] == "accepting"]
        primary = [r for r in ok if r["role"] == "primary"]
        ranks.append(
            {
                "panel": panel,
                "postal": z,
                "registry": bucket,
                "counties": group[0]["zcta_counties"],
                "hints": group[0]["site"]["targets"][panel],
                "links": len(group),
                "accepting": len(ok),
                "bills": len({r["term"]["billing_key"] for r in ok}),
                "npis": len({r["site"]["npi"] for r in ok}),
                "primary_codes": Counter(r["term"]["billing_code"] for r in primary),
                "codes": Counter(r["term"]["billing_code"] for r in ok),
            }
        )
    return {
        **result,
        "rankings": ranks,
        "dac": DAC,
        "addresses": ADDRESSES,
        "terms": TERMS,
        "zip": ZIP_SHA,
        "targets": TARGETS,
        "checked": "2026-12-25",
        "scope": "Primary and secondary denote registry city and ZIP status. No county, product or service attribution.",
    }


if __name__ == "__main__":
    os.umask(0o077)
    dac = load(DIR.parent / "discovery-census/ga-ky.json.gz", DAC)
    require(
        dac["sha256"] == HASH
        and dac["targets"] == TARGETS
        and digest(DIR / "targets.csv") == TARGETS,
        "Wrong targets",
    )
    data = load(DIR / "addresses.json.gz", ADDRESSES)
    terms = load(DIR / "terms.json.gz", TERMS)
    output = review(data, terms, dac, zipareas())
    save(DIR / "dac.json.gz", output)
    print(len(output["primary"]), len(output["secondary"]))
