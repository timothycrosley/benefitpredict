"""Build each non-King county's two-year, self-contained plans.json.

Run python -m benefitpredict.regions.wa.county_plans after state_filings.
Pass --refresh-2026 to replace the historical OIC snapshot from the web.
"""
from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from . import state_benefits, state_filings, wa_data_root
from .king import benefits
from .king.build import plan_rows, short_name
from .king.druglists import list_for
from .king.filings import marketplace_filings

ROOT = wa_data_root()
HISTORICAL = Path(__file__).with_name("wa_filings_2026.json")
CLARK = "https://beonbrand.getbynder.com/m/5f22af59915ca12c/original/Consumer-Plan-Brochure-Regence-Individual-2026-CC.pdf"
KP = state_benefits._KP_NW.replace("2027", "2026")
SURGERY = "Outpatient surgeon fees are included in the facility fee. Include the facility when estimating surgery."
# 2026 Northwest SBCs at KP.format(plan_id), pages 1–4. Row order per benefits.ROWS.
# A dash identifies a gap in the published summary. Keep the assumption visible.
_schedule = state_benefits._schedule
KP_2026 = {
    "23371WA1760001": _schedule(1750, 8500, "$20 $50 $20 - $40 $350* $50 $50 $350* $50 - - - 30%* 30%* 30%* 30%* 30%* $10 $50 50% 50%"),
    "23371WA1760002": _schedule(1000, 9200, "$35 $65 $35 - $60 $750* $50 $100 $750 $65 - - - 40%* $0 $750* 40%* 40%* $25 $100 50%* 50%*", tip=SURGERY),
    "23371WA1760003": _schedule(0, 8200, "$15 $50 $15 - $40 $350 $50 $50 $350 $50 - - - 30% $0 $350 30% 30% $10 $40 50% 50%", tip=SURGERY),
    "23371WA1780003": _schedule(9100, 9100, "$75 $0* $0 - $0* $0* $0* $0* $0* $0* - - - $0* $0* $0* $0* $0* $30 $0* $0* $0*"),
    "23371WA1780004": _schedule(7100, 7100, "$0* $0* $0* - $0* $0* $0* $0* $0* $0* - - - $0* $0* $0* $0* $0* $0* $0* $0* $0*"),
}
# Kaiser Northwest Silver 1000 publishes the full variants as SBCs -04, -05 and -06.
KP_SILVER = "23371WA1760002"
KP_VARIANTS = {
    73: _schedule(1000, 7600, "$35 $60 $35 - $60 $750* $50 $100 $750 $60 - - - 40%* $0 $750* 40%* 40%* $25 $100 50%* 50%*", tip=SURGERY),
    87: _schedule(300, 3500, "$10 $30 $10 - $35 $400 $20 $40 $400 $30 - - - 30%* $0 $400* 30%* 30%* $10 $60 50%* 50%*", tip=SURGERY),
    94: _schedule(0, 1800, "$5 $10 $5 - $25 $150 $5 $15 $150 $10 - - - 10% $0 $150 10% 10% $5 $15 50% 50%", tip=SURGERY),
}
# The Clark County brochure pages 9 and 11 match these 2026 Western WA
# benefit rows. Keep the Clark HIOS IDs, networks and sources distinct.
CLARK_2026 = {"71281WA1360018": "87718WA2170026", "71281WA1360003": "87718WA2170004"}


# LifeWise's summary-of-benefits page lists the full medical policies beside
# the SBCs. The product-specific links also support preventive benefit sources.
LW_SELECT_2026 = {"0013": "052244", "0014": "052247", "0015": "052253", "0017": "068480"}
LW_BOOKS = {
    "0001": "6ada9e75f2", "0003": "6ada9e73a1", "0010": "6ada9eada7", "0011": "6ada9ea0c9",
    "0012": "6ada9ead3c", "0016": "6ada9ea29c", "0013": "6ada9ea752", "0014": "6ada9ea2a4",
    "0015": "6ada9eaad6", "0017": "6ada9eae20",
}


def lifewise_booklet(pid: str) -> str:
    return (state_benefits.plan_document(pid).replace("SBC", "Medical%20Booklet")
            .replace(state_benefits._LIFEWISE[pid], LW_BOOKS[pid[-4:]]))


def historical(refresh: bool, cache: Path) -> dict:
    if refresh:
        snapshot = state_filings.build(cache, 2026)
        # Each plan is priced once per area. Availability still varies by county.
        products = {}
        for county, rows in snapshot.pop("counties").items():
            for row in rows:
                prices = row.pop("premiums")
                product = products.setdefault(row["id"], {**row, "areas": {}})
                area = product["areas"].setdefault(str(state_filings.COUNTIES[county]), {"prices": prices, "counties": []})
                if prices != area["prices"] or any(product[k] != v for k, v in row.items()):
                    raise ValueError(f"Inconsistent filing {row['id']} in {county}")
                area["counties"].append(county)
        HISTORICAL.write_text(json.dumps({**snapshot, "plans": list(products.values())}, separators=(",", ":")) + "\n")
    data = json.loads(HISTORICAL.read_text())
    if data["year"] != 2026:
        raise ValueError("Expected 2026 historical snapshot")
    counties = {name: [] for name in state_filings.COUNTIES}
    for product in data["plans"]:
        for area, info in product.pop("areas").items():
            for county in info["counties"]:
                if int(area) != state_filings.COUNTIES[county]:
                    raise ValueError(f"Invalid rating area for {county}")
                counties[county].append({**product, "premiums": info["prices"]})
    return {county: sorted(rows, key=lambda p: p["id"]) for county, rows in counties.items()}


def modeled(design: dict) -> dict:
    # Like King's SBC-only estimates, disclose each proxy through design.assumed.
    missing = design.get("missingRows", [])
    if not missing:
        return design
    proxies = {"virtual": "pcp", "chiro": "pt", "acupuncture": "pt", "allergy": "specialist"}
    rules = dict(design["rules"])
    for row in missing:
        rules[row] = rules[proxies[row]]
    return {**design, "rules": rules, "assumed": missing}


def county_book(rows: list[dict], year: int) -> dict:
    filings = [{k: v for k, v in row.items() if k != "source"} for row in rows]
    if not filings or len({p["id"] for p in filings}) != len(filings):
        raise ValueError(f"Empty or duplicate county listings for {year}")
    # Reuse all standard and previously reviewed plan rules without modifying
    # the King generator. Only the nonstandard southwest/LifeWise rows differ.
    core, extra = [], []
    for plan in filings:
        (core if plan["standard"] or plan["id"] in benefits.BY_YEAR[year]["other"] else extra).append(plan)
    plans, designs = plan_rows(core, year)
    additions = {}
    for plan in extra:
        pid = plan["id"]
        if year == 2027:
            design = state_benefits._EXTRA[pid]
            source = state_benefits.plan_document(pid)
        elif pid in KP_2026:
            design, source = KP_2026[pid], KP.format(pid)
        else:
            design = benefits.OTHER_2026[CLARK_2026[pid]]
            source = CLARK + ("#page=9" if "Individual Connect" in plan["name"] else "#page=11")
        if not source:
            raise ValueError(f"Missing plan document for {pid} in {year}")
        if year == 2027 and plan["carrier"] == "lifewise":
            # Essential booklets pp. 22, 23, 32, 82 and 98. On-demand general
            # care follows professional visits, here modeled as primary care.
            alt = "$60" if pid.endswith("0001") else "35%*"
            allergy = "30%*" if pid.endswith("0001") else "35%*"
            rules = {**design["rules"], "chiro": benefits.rule(alt), "acupuncture": benefits.rule(alt),
                     "allergy": benefits.rule(allergy)}
            design = {**design, "rules": rules, "missingRows": ["virtual"]}
        additions[pid] = modeled({**design, "source": source})
        row = {**plan, "name": short_name(plan), "design": pid, "drugs": f"{list_for(plan)}@{year}"}
        if plan["metal"] == "Bronze":
            row["hsa"] = True
        if pid == KP_SILVER and year == 2026:
            row["csr"] = "limits"
            for index, (level, variant) in enumerate(KP_VARIANTS.items(), 4):
                url = source.replace("-01-en-", f"-0{index}-en-")
                additions[f"{pid}-{level}"] = modeled({**variant, "source": url})
        if plan["carrier"] == "regence_or" and "Essential" in plan["name"]:
            row["virtual"] = {"by": "Doctor On Demand", "free": ["pcp", "urgent", "mental"], "source": source}
        plans.append(row)
    benefits.add_limits(additions, year)
    if "71281WA1360018" in additions:
        # CMS WAPlans records $14,000 aggregate, capped at $8,300 per person.
        family = additions["71281WA1360018"]["family"]
        family.update(aggregate=True, perPersonDeductible=8300)
    designs.update(additions)
    for plan in plans:
        pid = plan["id"]
        if plan["carrier"] == "kaiser_nw":
            plan["name"] = plan["name"].removeprefix("KP ")
        if plan["carrier"] == "regence_or" and plan["name"].endswith("Legacy Network"):
            plan["net"] = "regence_or_legacy"
        if year == 2026 and plan["carrier"] == "lifewise" and pid[-4:] in LW_SELECT_2026:
            doc = LW_SELECT_2026[pid[-4:]]
            plan["source"] = f"https://apim.ag.prod.premera.net/api/v1.0/CCS-Document/Visitor/LW%20WA/2026/{doc}_2026.pdf"
        if year == 2027 and plan["carrier"] == "lifewise":
            plan["source"] = lifewise_booklet(pid)
            plan["summary"] = state_benefits.plan_document(pid)
        elif plan["standard"]:
            if year == 2027:
                if source := state_benefits.plan_document(pid):
                    plan["summary"] = source
            elif plan["carrier"] == "kaiser_nw":
                plan["summary"] = KP.format(pid)
            elif plan["carrier"] == "regence_or":
                plan["summary"] = CLARK + ("#page=9" if "Individual Connect" in plan["name"] else "#page=11")
        if year == 2027 and plan["carrier"] == "regence_or" and plan["standard"] and plan["metal"] == "Bronze":
            plan["virtual"] = {"by": "Doctor On Demand", "copay": {"pcp": 40}, "source": plan["summary"]}
    return {"plans": sorted(plans, key=lambda p: p["id"]), "designs": designs}


def build(refresh=False, cache=None) -> None:
    current = json.loads(state_filings.OUTPUT.read_text())
    if current["year"] != 2027 or set(current["counties"]) != set(state_filings.COUNTIES):
        raise ValueError("Expected all 39 Washington county filings for 2027")
    with tempfile.TemporaryDirectory() as tmp:
        years = {2026: historical(refresh, cache or Path(tmp)), 2027: current["counties"]}
    for year, counties in years.items():
        if [{k: v for k, v in p.items() if k != "source"} for p in counties["King"]] != marketplace_filings(year):
            raise ValueError(f"{year} statewide snapshot disagrees with King County")
    for county in sorted(state_filings.COUNTIES.keys() - {"King"}):
        book = {year: county_book(counties[county], year) for year, counties in years.items()}
        folder = ROOT / county.lower().replace(" ", "-") / "data"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "plans.json").write_text(json.dumps(book, separators=(",", ":"), ensure_ascii=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-2026", action="store_true")
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    build(args.refresh_2026, args.cache)
