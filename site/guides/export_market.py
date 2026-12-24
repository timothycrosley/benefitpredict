"""Export one public county and code. Requires pip install benefitpredict."""
import argparse
import json
from pathlib import Path

import benefitpredict as bp


def market(dataset, county, year, code, zip_code=None):
    code = code.strip().upper()
    plans = []
    for plan in dataset.plans(county, year=year, zip_code=zip_code):
        band = plan["premiums"]
        plans.append({
            "id": plan["plan_id"], "name": plan["name"], "carrier": plan["carrier"],
            "network": plan["network"], "evidence": plan["evidence"],
            "premiums_cents": None if band is None else [
                None if n is None else int(n * 100) for n in band
            ],
            "benefits": plan["benefits"], "details": plan["details"],
        })
        county = plan["county"]
    if not plans:
        raise ValueError("No plans for that county, year and ZIP")
    # Retain one practice row per disclosure, even on a network shared by many plans.
    prices = []
    for row in dataset.prices(code, county=county):
        price = {k: row[k] for k in ("network", "provider_id", "provider", "city", "basis", "cents")}
        price.update({k: row.get(k) for k in ("modifier", "snapshot", "scope", "evidence", "sources")})
        price["role"] = row.get("role") or ""
        prices.append(price)
    return dict(version=1, state=dataset.state, county=county, year=year, code=code,
                revision=dataset.revision, plans=plans, prices=prices)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state")
    parser.add_argument("county", help="FIPS or unique county name")
    parser.add_argument("year", type=int)
    parser.add_argument("code")
    parser.add_argument("--zip", dest="zip_code")
    parser.add_argument("--offline", action="store_true", help="Use an already cached state")
    parser.add_argument("--output", type=Path, default=Path("market.json"))
    args = parser.parse_args()
    load = bp.load if args.offline else bp.download
    result = market(load(args.state), args.county, args.year, args.code, args.zip_code)
    body = json.dumps(result, ensure_ascii=False, default=str, allow_nan=False, separators=(",", ":"))
    with args.output.open("x", encoding="utf-8") as out:
        out.write(body)
    print(f"{args.output}: {len(result['plans'])} plans, {len(result['prices'])} price rows")


if __name__ == "__main__":
    main()
