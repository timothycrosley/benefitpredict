"""Private practice review. Never infer a POS from a registry record."""

import gzip
import json
import os
import re
from collections import Counter

from scripts.discovery_centene_office import norm, street_keys, suite
from scripts.discovery_centene_oh_tn import F
from scripts.discovery_rates import digest, require

PINS = {
    "ambetter-oh-tn.json.gz": "1783dbde29771bf24b3817331e481a226ef9d3412e5b24235860825f323007ec",
    "ambetter-tn-org.json": "70620c9709dd37880aca1588ef5b3fc80f161487ac0a667f71859c7bdfe7dd96",
}


def exact(site, addr):
    street, unit, city, postal = addr
    part = re.split(r"\s+(?:STE|SUITE)\s+", street, maxsplit=1, flags=re.IGNORECASE)
    if len(part) == 2:
        if unit:
            return False
        street, unit = part[0], "STE " + part[1]
    return (
        site["state"] == "TN"
        and site["postal"] == postal
        and norm(site["city"]) == norm(city)
        and suite(site["suite"]) == suite(unit)
        and bool(set(street_keys(site["street"])) & set(street_keys(street)))
    )


def flags(site, business, queries):
    return sorted(
        {
            (
                r["organization_npi"],
                kind,
                norm(r["organization"]) == norm(business),
                "261QR1300X" in r["taxonomy"],
            )
            for q in queries
            for r in q["records"]
            if r["status"] == "A"
            for kind in ("locations", "secondary")
            if any(exact(site, x) for x in r[kind])
        }
    )


def review():
    require(all(digest(F / k) == h for k, h in PINS.items()), "Changed inputs")
    org = json.loads((F / "ambetter-tn-org.json").read_bytes())
    with gzip.open(F / "ambetter-oh-tn.json.gz") as f:
        m = json.load(f)["states"]["TN"]
    rows = []
    for i, l in enumerate(m["links"]):
        a = m["sites"][l["site_index"]]
        t = l["term"]
        rows.append(
            {
                "link": i,
                "geo": a["geo"],
                "street": a["site"]["street"],
                "suite": a["site"]["suite"],
                "unopposed": l["unopposed_across_labels"],
                "org": flags(a["site"], t["business_name"], org),
            }
        )
    return {
        "inputs": PINS,
        "fields": [
            "organization_npi",
            "address_type",
            "legal_name_match",
            "organization_rhc_taxonomy",
        ],
        "disposition": "all held",
        "rows": rows,
    }


if __name__ == "__main__":
    os.umask(0o077)
    result = review()
    print(Counter((r["street"], str(r["org"])) for r in result["rows"]))
    (F / "ambetter-tn-scope.json").write_text(json.dumps(result, sort_keys=True) + "\n")
