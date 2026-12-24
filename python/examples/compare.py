"""Run with pre-downloaded WA and DC. Synthetic households only."""

import argparse
from dataclasses import replace
from pathlib import Path

import benefitpredict as bp


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, help="New Parquet path for sensitivity results"
    )
    args = parser.parse_args()
    wa, dc = bp.load("WA"), bp.load("DC")
    h = bp.Household(county="King", ages=[34, 36, 5], income=85000)
    care = bp.Care(
        events=[
            bp.Claim("pcp", allowed=150, count=4),
            bp.Claim("specialist", allowed=240, count=2, member=1),
        ]
    )
    plans = wa.rank_plans(h, care, year=2027)
    for plan in plans[:5]:
        print(plan.name, plan.monthly_premium, plan.annual_cost, plan.subsidy)
    estimate = wa.estimate(plans[0].id, h, care, year=2027)
    assert estimate == plans[0]
    print(estimate.explain())
    if estimate.breakdown:
        print("Final claim balances", estimate.breakdown[-1]["member_remaining"])

    # A single disclosed billing unit. No inference of additional components.
    row = next(
        wa.prices(
            "73721",
            county="King",
            year=2027,
            plan_id="61836WA0050008",
            provider_id=434,
            evidence="verified",
            basis="negotiated",
        )
    )
    print(row["provider"], row["snapshot"], row["usd"], row["role"], row["modifier"])
    event = bp.Claim(
        "imaging",
        code=row["code"],
        provider_id=row["provider_id"],
        basis=row["basis"],
        role=row["role"],
        modifier=row["modifier"],
    )
    single = bp.Household(
        "53033", [34], prior=[bp.PriorSpending(paid=200, deductible=200)]
    )
    unit = wa.estimate(row["plan_id"], single, bp.Care(events=[event]), year=2027)
    print(unit.explain(), unit.breakdown)

    # Bare labels lack a verified allowed amount and benefit category.
    labels = bp.Care(prescriptions=["metformin"], procedures=["73721"])
    unresolved = wa.estimate(plans[0].id, h, labels, year=2027)
    assert unresolved.annual_cost is None
    print(unresolved.issues)
    for year in (2026, 2027):
        offers = dc.rank_plans(bp.Household("11001", [34]), year=year)
        print(
            "DC",
            year,
            len(offers),
            "offers,",
            sum(p.annual_cost is None for p in offers),
            "incomplete",
        )

    scenarios = [replace(h, income=n) for n in range(75000, 100001, 5000)]
    simulation = wa.simulate(scenarios, care, year=2027)
    for comparison in simulation:
        best = comparison.plans[0]
        print(comparison.index, best.id, best.status, best.annual_cost)
    if args.output:
        simulation.to_parquet(args.output)


if __name__ == "__main__":
    main()
