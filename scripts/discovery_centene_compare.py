"""Reject Ambetter conditional and non-singleton raw pricing evidence."""

import json
from decimal import Decimal

from scripts.discovery_centene_ranges import DIR, PROOF, digest, load, require

PINS = {
    "KY": "2589e390aa71bb47ddad7186405adde8c2be59b359e4801648df21d5748b696d",
    "GA": "1a2b9809ee691a3103910a403dc3c921ca175443afa498056a9737a61bbd5f87",
}


def agrees(row, term, *, pos="11"):
    return row["single_bill"] and same_terms(row, term, pos=pos)


def same_terms(row, term, *, pos):
    if (
        row["group"] != term["provider_group_id"]
        or sorted(row["labels"]) != term["labels"]
        or len(row["raw"]) != 1
    ):
        return False
    [a] = row["raw"]
    if (
        a["conditions"] != [False]
        or a["arrangement"] != "ffs"
        or a["rate_fields"] != ["negotiated_prices", "provider_references"]
        or a["item_fields"]
        != [
            "billing_code",
            "billing_code_type",
            "billing_code_type_version",
            "description",
            "name",
            "negotiated_rates",
            "negotiation_arrangement",
        ]
    ):
        return False
    if len(a["prices"]) != 1:
        return False
    [p] = a["prices"]
    return (
        a["price_fields"] == [sorted(p)]
        and p
        == {
            "billing_class": "professional",
            "expiration_date": "12/31/9999",
            "negotiated_rate": p["negotiated_rate"],
            "negotiated_type": "negotiated",
            "service_code": [pos],
            "setting": "outpatient",
        }
        and Decimal(str(term["negotiated_rate"])) == Decimal(p["negotiated_rate"])
    )


def run():
    d = load(DIR / "dac.json.gz", PROOF)
    out = {}
    for st, pin in PINS.items():
        path = DIR / (st + "-raw.json")
        require(digest(path) == pin, "Changed replay")
        for index, row in json.loads(path.read_bytes())["proof"].items():
            r = d["primary"][int(index)]
            require(
                r["site"]["state"] == st and agrees(row, r["term"]), "Check original"
            )
            out[int(index)] = r["term"]["billing_code"]
    return out


if __name__ == "__main__":
    print(run())
