"""Audit individual Texas UHC service routes, retaining empty routes and ancillary limits."""

import gzip
import hashlib
import json
from collections import Counter
from compression import zstd

import ijson

from scripts.discovery_rates import digest, require
from scripts.wa_storage import ROOT

PIN = "4de7fa6faf130433a54930ce2031fb82e719b8281765aa991f17f45c1240efb9"
VISION = "c69ba3011d7ea7dacf92901edcb6bcf177f1afb0f9840fb20c8340cf1ed9282d"
SETTINGS = ROOT / "reports/national-discovery/uhc-settings-fbvgzr3i/settings.json"
URL = "https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_UnitedHealthcare-of-Texas-Inc_index.json"
IDS = {"40220TX008", "40220TX009"}


def routes(d):
    result = {}
    for j, s in enumerate(d["reporting_structure"]):
        plans = [
            a
            for a in s["reporting_plans"]
            if a["plan_id"] in IDS
            and a["plan_id_type"] == "HIOS"
            and a["plan_market_type"] == "individual"
        ]
        if not plans:
            continue
        [key] = {a["plan_name"] for a in plans}
        require(
            {a["plan_id"] for a in plans} == IDS
            and len(plans) == 2
            and key not in result
            and all(a["issuer_name"] == d["reporting_entity_name"] for a in plans),
            "Review asymmetric route",
        )
        result[key] = {
            "position": j,
            "products": sorted(IDS),
            "in_network": [a["location"] for a in s["in_network_files"]],
            "separate_allowed": bool(s.get("allowed_amount_file")),
        }
    return result


def review():
    root = ROOT / "archive/blobs"
    raw = zstd.open(root / PIN[:2] / (PIN + ".json.zst")).read()
    require(
        hashlib.sha256(raw).hexdigest() == PIN
        and digest(SETTINGS)
        == "34c14e2bea71093d2269f5feb2354329eacc507650b91f7a11247a5f7a7eb574",
        "Input drift",
    )
    d = json.loads(raw)
    out = routes(d)
    proof = {r["url"]: r for r in json.loads(SETTINGS.read_bytes())}
    for key in (
        "National-Ancillary-Network",
        "Amwell-Provider-Network",
        "Texas-Provider-Network",
    ):
        [url] = out[key]["in_network"]
        p = proof[url]
        require(
            p["terms"]
            and all(
                a["billing_class"] == "institutional" and a["setting"] == "inpatient"
                for a in p["terms"]
            ),
            "Review new setting",
        )
        out[key].update(sha256=p["sha256"], terms=p["terms"])
    for key in (
        "Optum-Everycare-Provider-Network",
        "Doctor-On-Demand-Provider-Network",
    ):
        require(not out[key]["in_network"], "New network file")
    f = root / VISION[:2] / (VISION + ".gz")
    require(digest(f) == VISION, "Vision drift")
    counts = Counter()
    with gzip.open(f) as g:
        for x in ijson.items(g, "in_network.item"):
            if x["billing_code_type"] != "CPT" or x["billing_code"] not in {
                "92004",
                "92071",
                "92310",
            }:
                continue
            for rate in x["negotiated_rates"]:
                for p in rate["negotiated_prices"]:
                    if (
                        p["negotiated_rate"] > 0
                        and x["negotiation_arrangement"] == "ffs"
                        and p["billing_class"] == "professional"
                        and p["setting"] == "outpatient"
                        and p["negotiated_type"] == "negotiated"
                        and not p.get("additional_information")
                    ):
                        counts[
                            x["billing_code"],
                            tuple(p["service_code"]),
                            tuple(p.get("billing_code_modifier", [])),
                            p["expiration_date"],
                        ] += 1
    out["UHC-Embedded-Vision"].update(
        sha256=VISION,
        held_terms=[
            {"code": c, "pos": l, "modifier": m, "expiration": e, "count": n}
            for (c, l, m, e), n in sorted(counts.items())
        ],
    )
    return {
        "checked": "2026-12-25",
        "index": URL,
        "sha256": PIN,
        "internal_date": d["last_updated_on"],
        "routes": out,
        "credit": 0,
    }


if __name__ == "__main__":
    print(json.dumps(review(), sort_keys=True, indent=2))
