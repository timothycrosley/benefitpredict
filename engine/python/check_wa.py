"""Compare installed Python market inputs to JS over the same approved release."""

import json
import sys

import benefitpredict as bp

catalog = bp.WashingtonCatalog("build/wa-site-r2/WA")
seen = set()
total = 0
for line in sys.stdin:
    market = json.loads(line)
    county, year = market["county"], market["year"]
    seen.add((county, year))
    household = bp.Household(county=county, ages=[34], income=32000)
    care = bp.Care(primary_care=1)
    request = bp.request(catalog, household, care, year=year)
    for key, value in market.items():
        assert value == request["input"][key], (county, year, key)
    total += len(market["plans"])
    if county == "53033" and year == 2027:
        quotes = catalog.rank_plans(household, care, year=year)
        reduced = [
            q
            for q in quotes
            if q.metal == "Silver"
            and q.assistance["variant"]
            and q.status == "complete"
        ]
        assert (
            reduced
            and reduced[0].breakdown[0]["provenance"]["source"] == "services.json"
        )
        assert reduced[0] == catalog.estimate(reduced[0].id, household, care, year=year)
        assert (
            next(iter(catalog.simulate([household], care, year=year))).plans == quotes
        )
        print(len(reduced), "complete reduced Silver estimates in King County")
assert len(seen) == 78
print(total, "offerings agree across", len(seen), "Washington county-years")
