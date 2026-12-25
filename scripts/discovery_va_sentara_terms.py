"""Independent secondary office checks on the retained Sentara subset."""

import json
from collections import Counter, defaultdict
from decimal import Decimal

from scripts.discovery_va_sentara_sites import HERE, digest, require

PIN = "3fc3bec38ec651ca11e6799cb9ab226a8e157d6feebfb01413f5da385ad73ab0"


def office(rows, cents):
    matches = [
        x
        for x in rows
        if x["billing_class"] == "professional"
        and not x["modifiers"]
        and (not x["service_codes"] or "11" in x["service_codes"].split(","))
    ]
    if len(matches) != 1 or any(r["other"] for r in rows):
        return False
    x = matches[0]
    return bool(
        x["service_codes"]
        and x["billing_code_type"] == "CPT"
        and x["negotiated_type"] == "fee schedule"
        and cents > 0
        and Decimal(str(x["negotiated_rate"])) * 100 == cents
    )


def review():
    p = HERE / "fees.json"
    require(digest(p) == PIN, "Projection changed")
    data = json.loads(p.read_bytes(), parse_float=Decimal)

    def read(k):
        tab = data[k]
        return [dict(zip(tab["columns"], r, strict=True)) for r in tab["rows"]]

    by = defaultdict(list)
    for x in read("links"):
        by[x["npi"], x["billing_code"]].append(x)
    keep = []
    for j, s in enumerate(read("selected")):
        if (
            s["people"] == 1
            and not s["modifier"]
            and s["basis"] == "fee schedule"
            and office(by[s["npi"], s["code"]], s["cents"])
        ):
            keep.append((j, s))
    return {
        "projection": PIN,
        "selected_zero_based": [j for j, s in keep],
        "npis": len({s["npi"] for j, s in keep}),
        "counties": len({s["county"] for j, s in keep}),
        "codes": Counter(s["code"] for j, s in keep),
        "hold": "Institutional charges separate. Compact candidate rows lack service dates, setting, complete conditions and current participation. No price transfer.",
    }


if __name__ == "__main__":
    data = review()
    p = HERE / "fee-review.json"
    with p.open("x") as f:
        json.dump(data, f, sort_keys=True)
    print(digest(p), data["npis"], data["counties"], data["codes"])
