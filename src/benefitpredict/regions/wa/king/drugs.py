"""Prescription prices.

Insurers are not yet publishing usable negotiated drug prices, so a plan's price is estimated from what
pharmacies actually pay (CMS's weekly NADAC survey) plus a dispensing fee. Copays and deductibles then
apply as usual. The cash alternative is a real, current Cost Plus Drugs price.
"""

from __future__ import annotations

import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path

from benefitpredict.regions.wa.king.medicines import MEDICINES

DISPENSING_FEE = 10.0
COST_PLUS_SHIPPING = 5.0
COST_PLUS_LABOR = 5.0


def load_drugs(nadac_csv: Path, cost_plus_json: Path) -> tuple[list[dict], list[str]]:
    """Every medicine version with its price, plus a list of those that found no price.

    ``twin`` links a brand and its generic. ``cash`` is the Cost Plus Drugs price, which they sell only as generics.
    """
    newest: dict[tuple[str, str], tuple[tuple[str, str, str], float]] = {}
    wanted = {v.nadac for m in MEDICINES for _, _, v in m.versions()}
    with nadac_csv.open(encoding="utf-8", errors="replace", newline="") as fh:
        for r in csv.DictReader(fh):
            desc = r["NDC Description"]
            if desc not in wanted:
                continue
            mm, dd, yy = r["Effective Date"].split("/")
            key = (desc, r["NDC"])
            if key not in newest or (yy, mm, dd) >= newest[key][0]:
                newest[key] = ((yy, mm, dd), float(r["NADAC Per Unit"]))
    unit: dict[str, list[float]] = defaultdict(list)
    for (desc, _), (_, price) in newest.items():
        unit[desc].append(price)

    catalog = json.loads(cost_plus_json.read_text(encoding="utf-8"))["results"]
    out, missing = [], []
    for m in MEDICINES:
        versions = m.versions()
        for id_, kind, v in versions:
            if v.nadac not in unit:
                missing.append(id_)
                continue
            other = next((x for x in versions if x[0] != id_), None)
            label = f"{v.label} {m.dose}"
            if other and "generic" not in v.label.lower():
                label += f" (generic {other[2].label})" if kind == "generic" and "biosimilar" not in v.label else " (brand)" if kind == "brand" else ""
            tier = m.tiers[kind == "brand"]
            row = {
                "id": id_, "name": label, "group": "rx", "benefit": f"rx{tier}", "per": "30-day fill", "tier": tier,
                "price": round(statistics.median(unit[v.nadac]) * m.qty + DISPENSING_FEE, 2),
                "words": f"{m.words} {other[2].label if other else ''}".strip(),
            }
            if other:
                row |= {"twin": other[0], "kind": kind}
            if m.note:
                row["note"] = m.note
            if m.preventive and kind == "generic":
                row["preventive"] = True
            if m.insulin:
                row["insulin"] = True
            if m.cost_plus and kind == "generic":
                name, strength, form, units = m.cost_plus
                hits = [
                    (float(x["unit_price"].strip("$").replace(",", "")), x["url"]) for x in catalog
                    if x["medication_name"].lower().startswith(name.lower()) and "/" not in x["medication_name"]
                    and x["strength"].replace(" ", "").lower() == strength.lower() and form.lower() in x["form"].lower()
                ]
                if hits:
                    price, url = min(hits)
                    # Single-container items (inhalers, sprays) are priced per package.
                    row |= {"cash": round(price * units + COST_PLUS_LABOR + COST_PLUS_SHIPPING, 2), "cash_url": url}
                else:
                    missing.append(id_ + " (cost plus)")
            out.append(row)
    return out, missing
