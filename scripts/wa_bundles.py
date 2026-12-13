"""Refresh lightweight county catalogs without recomputing negotiated prices."""
from collections import defaultdict
from hashlib import sha256
from benefitpredict.regions.wa.county_rates import WA, read, slug, write
from benefitpredict.regions.wa.county_plans import historical as historical_filings
from benefitpredict.regions.wa.state_filings import COUNTIES

KING = WA / "king/data"


def subset(mapping, keys):
    return {k: v for k, v in mapping.items() if k in keys}


def build():
    filings = read(WA / "data/filings.json")
    historical = {"counties": historical_filings(False, WA)}
    review = read(WA / "data/review.json")
    if review["filingsSha256"] != sha256((WA / "data/filings.json").read_bytes()).hexdigest():
        raise ValueError("Recheck the filings before generating bundles")
    catalog = read(WA / "data/drugs.json")
    rules = {d["id"]: d["on"] for d in catalog["drugs"]}
    benefits = read(WA / "data/benefits.json")
    places = read(WA / "data/places.json")
    areas = read(KING / "areas.json")
    for year, source in [("2026", historical), ("2027", filings)]:
        sold = defaultdict(list)
        for county, rows in source["counties"].items():
            for p in rows:
                sold[p["id"]].append(county)
                areas["years"][year]["plans"].setdefault(p["id"], {})["filing"] = p["source"]
        for pid, names in sold.items():
            areas["years"][year]["plans"][pid]["sold"] = sorted(names)

    for county in sorted(COUNTIES.keys() - {"King"}):
        folder = WA / slug(county) / "data"
        books = read(folder / "plans.json")
        local = {}
        keys = set()
        active = set()
        for year, book in books.items():
            networks = {p["carrier"] for p in book["plans"]}
            ids = {p["id"] for p in book["plans"]}
            active.update(p.get("net") or p["carrier"] for p in book["plans"])
            keys.update(p["drugs"] for p in book["plans"])
            source = areas["years"][year]
            local[year] = dict(networks=subset(source["networks"], networks), plans=subset(source["plans"], ids))
        ids = {p["id"] for p in books["2027"]["plans"]}
        if ids != {p["id"] for p in filings["counties"][county]}:
            raise ValueError(f"Rebuild {county} plans from the current filings")
        write(folder, "areas", dict(checked=areas["checked"], years=local))
        for name in ("meps", "rx-identity", "complaints", "area-leads"):
            write(folder, name, read(KING / (name + ".json")))

        # Keep the local rates and counts even on months when only the catalog is refreshed.
        data = read(folder / "services.json")
        shared = read(KING / "services.json")
        data["drugs"] = shared["drugs"]
        data["lists"] = subset(shared["lists"] | catalog["lists"], keys)
        data["listDates"] = subset(shared["listDates"] | {
            "lifewise@2027": "effective January 1, 2027",
            "regence_or@2027": "effective January 2027",
        }, keys)
        for drug in data["drugs"]:
            if "on" in drug:
                drug["on"] = subset(drug["on"] | rules.get(drug["id"], {}), keys)
        write(folder, "services", data)
        meta = read(folder / "meta.json")
        known = {c["id"] for c in meta["carriers"]}
        if not active <= known or set(meta["prices_by_carrier"]) - active - {"bluecard"}:
            raise ValueError(f"Rebuild rates for changed networks in {county}")
        meta.update(drugs=len(data["drugs"]), plans=len(ids))
        write(folder, "meta", meta)

        # Separate, on-demand calculator for a user's own quoted prices.
        info = subset(benefits["plans"], ids)
        designs = {p["design"] for p in info.values() if "design" in p} | {"silver73", "silver87", "silver94"}
        drug_keys = set(subset(catalog["plans"], ids).values())
        write(folder, "quotes", [
            {**filings, "counties": subset(filings["counties"], [county])},
            dict(year=2027, plans=info, designs=subset(benefits["designs"], designs)),
            {**review, "counties": subset(review["counties"], [county])},
            {**places, "counties": subset(places["counties"], [county])},
            {**catalog, "plans": subset(catalog["plans"], ids), "lists": subset(catalog["lists"], drug_keys),
             "drugs": [{**d, "on": subset(d["on"], drug_keys)} for d in catalog["drugs"]]},
        ])


if __name__ == "__main__":
    build()
