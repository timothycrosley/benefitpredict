"""Join 2027 Washington exchange filings to published benefit designs.

Regenerate locally with python -m benefitpredict.regions.wa.state_benefits.
A HIOS ID identifies a product, independent of the county's premium. Only
standardized Cascade products share a design across issuers. Never treat
an unreviewed product or an absent cost-share row as free care.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import wa_data_root
from .king import benefits

DATA = wa_data_root() / "data"
YEAR = 2027
# 2027 on-exchange SBCs listed at https://www.lifewise.com/summary-of-benefits/
_LIFEWISE = {
    "38498WA0320001": "6ada9e7d87", "38498WA0320003": "6ada9e759d",
    "38498WA0320010": "6ada9e7a97", "38498WA0320011": "6ada9e7dfa",
    "38498WA0320012": "6ada9e7eef", "38498WA0320016": "6ada9e7521",
    "38498WA0320013": "6ada9e7d97", "38498WA0320014": "6ada9e7228",
    "38498WA0320015": "6ada9e7e37", "38498WA0320017": "6ada9e778a",
}
# SW Washington SBCs, not the Kaiser Foundation Health Plan of Washington.
_KP_NW = "https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/health-plan-documents/summary-of-benefits/nw/individual-family/2027/{}-01-en-2027.pdf"
_KP_IDS = {
    "23371WA1760001", "23371WA1760003", "23371WA1780003", "23371WA1780004",
    "23371WA1940001", "23371WA1940002", "23371WA1940003", "23371WA1940004",
}
# Clark County has two distinct networks. The two on-exchange tables
# are on printed pages 8 (Individual Connect) and 10 (Legacy).
_CLARK = "https://beonbrand.getbynder.com/asset/fa4f6f26-58f5-4e14-8088-bc3466417dc5/Consumer-Plan-Brochure-Regence-Individual-2027-CC.pdf"
_CLARK_PAGES = {
    **{f"71281WA136{i:04d}": 8 for i in (13, 14, 15, 19, 21)},
    **{f"71281WA136{i:04d}": 10 for i in (3, 5, 6, 7, 20)},
}


def plan_document(pid: str) -> str | None:
    if pid in _LIFEWISE:
        return (
            "https://apim.ag.prod.premera.net/api/v1.0/CCS-Document/Visitor/LWWA/2027/"
            f"MCA%20LWWA%20Individual%20FINR%20SBC%20with%20LWWA%20On%20Exchange%20%28{_LIFEWISE[pid]}%29.pdf"
        )
    if pid in _KP_IDS:
        return _KP_NW.format(pid)
    if pid in _CLARK_PAGES:
        return f"{_CLARK}#page={_CLARK_PAGES[pid]}"
    if pid == "61836WA0050023":
        return benefits.AMB.format(pid, "01")
    return None


def _schedule(deductible: int, maximum: int, cost: str, **extra) -> dict:
    """Shorthand per benefits.ROWS. A dash intentionally has no modeled cost."""
    pairs = dict(zip(benefits.ROWS, cost.split(), strict=True))
    return {
        "deductible": deductible, "oop_max": maximum,
        "rules": {k: benefits.rule(v) for k, v in pairs.items() if v != "-"},
        "missingRows": [k for k, v in pairs.items() if v == "-"],
        **extra,
    }


# Transcribed from the corresponding plan_document sources above. Each row
# contains pcp/specialist/mental/virtual/urgent/ER, lab/X-ray/imaging/PT,
# chiro/acupuncture/allergy/DME, surgery/facility/delivery/inpatient, Rx 1-4.
# Regence's "other covered medical care" coinsurance applies after deductible.
_CLARK_ESSENTIAL = _schedule(
    9000, 12000, "10%* 10%* 10%* $0 10%* 10%* 10%* 10%* 10%* 10%* 10%* 10%* - 10%* 10%* 10%* 10%* 10%* $15 30%* 40%* 50%*",
    first=[{"rows": ["pcp", "specialist", "urgent"], "count": 4, "copay": 60}],
)
_EXTRA = {
    "71281WA1360003": _CLARK_ESSENTIAL,
    "71281WA1360021": _CLARK_ESSENTIAL,
    "38498WA0320001": _schedule(1000, 7600, "$30 $60 $60 - $60 30%* 30%* 30%* 30%* 30%* - - - 30%* 30%* 30%* 30%* 30%* $10 30%* 40%* 50%*"),
    "38498WA0320003": _schedule(6700, 9600, "$50 $110* $75 - $110* 35%* 35%* 35%* 35%* 35%* - - - 35%* 35%* 35%* 35%* 35%* $35 35%* 40%* 50%*"),
    "23371WA1760001": _schedule(2000, 9000, "$20 $50 $20 - $50 $350* $50 $50 $350* $50 - - - 30%* 30%* 30%* 30%* 30%* $15 $50 50% 50%"),
    "23371WA1760003": _schedule(0, 10000, "$15 $50 $15 - $50 $350 $40 $40 $350 $50 - - - 30% $0 $350 30% 30% $15 $40 50% 50%",
                              tip="Outpatient surgeon fees are included in the facility fee. Include the facility when estimating surgery."),
    "23371WA1780003": _schedule(9500, 9500, "$75 $0* $0 - $0* $0* $0* $0* $0* $0* - - - $0* $0* $0* $0* $0* $30 $0* $0* $0*"),
    "23371WA1780004": _schedule(7800, 7800, "$0* $0* $0* - $0* $0* $0* $0* $0* $0* - - - $0* $0* $0* $0* $0* $0* $0* $0* $0*"),
}


def _design(plan: dict) -> tuple[str, dict] | None:
    pid = plan["id"]
    if plan["standard"]:
        name, metal = plan["name"], plan["metal"]
        if "Cascade" not in name:
            return None
        for suffix, key, level in (("Vital Gold", "vital", "Gold"), ("Complete Gold", "complete", "Gold"),
                                   ("Bronze", "bronze", "Bronze"), ("Silver", "silver", "Silver")):
            if f"Cascade {suffix}" in name or f"Cascade Select {suffix}" in name:
                if metal == level:
                    return key, benefits.CASCADE[key]
        return None
    if pid in _EXTRA:
        return pid, {**_EXTRA[pid], "source": plan_document(pid)}
    if pid in benefits.OTHER:
        return pid, benefits.OTHER[pid]
    return None


def build(filings: dict) -> dict:
    if filings["year"] != YEAR:
        raise ValueError("Benefit tables cover 2027 only")
    plans, designs, identities = {}, {}, {}
    for rows in filings["counties"].values():
        for plan in rows:
            pid = plan["id"]
            identity = tuple(plan[key] for key in ("name", "carrier", "metal", "standard"))
            if pid in identities and identities[pid] != identity:
                raise ValueError(f"Conflicting identity for {pid}")
            identities[pid] = identity
            if pid in plans:
                continue
            result = _design(plan)
            if not result:
                plans[pid] = {"design": None, "status": "unverified", "source": None}
                continue
            key, design = result
            designs[key] = design
            document = plan_document(pid)
            info = {
                "design": key,
                "status": "standard" if plan["standard"] and not document else "plan",
                "source": document or design["source"],
                "hsa": plan["metal"] in ("Bronze", "Catastrophic") or bool(design.get("hsa")),
            }
            if plan["metal"] == "Silver":
                info["csr"] = "standard" if plan["standard"] else "unknown"
            plans[pid] = info
    designs.update({f"silver{k}": v for k, v in benefits.CASCADE_SILVER_CSR.items()})
    benefits.add_limits(designs, YEAR)
    return {"year": YEAR, "plans": dict(sorted(plans.items())), "designs": dict(sorted(designs.items()))}


def main() -> None:
    result = build(json.loads((DATA / "filings.json").read_text()))
    missing = [pid for pid, row in result["plans"].items() if not row["design"]]
    if missing:
        raise ValueError(f"Review missing benefit designs before updating: {missing}")
    (DATA / "benefits.json").write_text(json.dumps(result, separators=(",", ":")) + "\n")
    print(f'{len(result["plans"])} Washington exchange products. Missing benefit designs: {missing}')


if __name__ == "__main__":
    main()
