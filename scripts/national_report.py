"""Summarize default US comparison catalogs after the directory and plan builds."""

import gzip
import json
import statistics
from collections import Counter
from pathlib import Path

US = Path(__file__).resolve().parents[1] / "site/us"


def read(path):
    return json.loads(path.read_bytes())


def report():
    totals = Counter()
    sizes = []
    print("# US comparison coverage\n")
    print(
        "Washington uses its [own calculator and audit](wa-coverage.md). All other markets are below. Each product is counted once per state using its 14-character identifier. A pharmacy or clinician match counts a local listing with at least one plan ID in the county catalog, before ZIP restrictions. An absent match is inconclusive. Clinic groups, individual clinicians and multiple locations can have separate listings. Rates count counties with at least one Ambetter billing-code benchmark.\n"
    )
    print(
        "| Market | Year | Counties | Plans | With drug lists | Rates | Pharmacies | With plan matches | Clinician listings | With plan matches | Hospitals | Health centers |"
    )
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for code, (state, year) in sorted(
        read(US / "data/states.json").items(), key=lambda row: row[1][0]
    ):
        if code == "WA":
            continue
        c = Counter()
        plans = {}
        rx = read(US / "rx" / (code + ".json"))
        for fips, (_, _, key) in read(US / "data" / (code + ".json")).items():
            file = US / "data" / code / (key + ".json")
            sizes.append(len(gzip.compress(file.read_bytes(), 6)))
            ids = {p["id"]: p for p in read(file)["plans"]}
            plans.update(ids)
            c["counties"] += 1
            c["rates"] += (US / "prices" / (fips + ".json")).exists()
            local = read(US / "places" / (fips + ".json"))
            for row in local["sites"]:
                c[row[0]] += 1
                if (
                    row[0] == "Pharmacy"
                    and isinstance(row[6], int)
                    and ids.keys() & set(local["matches"][row[6]])
                ):
                    c["stores"] += 1
            folder = US / "places" / fips
            doc = read(folder / "index.json")
            c["clinicians"] += doc["count"]
            for group in doc["groups"]:
                c["docs"] += sum(
                    1
                    for row in read(folder / (group + ".json"))
                    if len(row) > 4 and ids.keys() & set(doc["matches"][row[4]])
                )
        c["plans"] = len(plans)
        c["rx"] = len(rx)
        c["denials"] = sum("denied" in p.get("claims", {}) for p in plans.values())
        for k in ["rates", "stores", "docs", "rx"]:
            if c[k]:
                totals[k + "Markets"] += 1
        totals.update(c)
        print(
            "|",
            state,
            "|",
            year,
            "|",
            " | ".join(
                f"{c[k]:,}"
                for k in [
                    "counties",
                    "plans",
                    "rx",
                    "rates",
                    "Pharmacy",
                    "stores",
                    "clinicians",
                    "docs",
                    "Hospital",
                    "Health center",
                ]
            ),
            "|",
        )
    print(
        "\nThe median initial compressed county plan JSON is",
        round(statistics.median(sizes) / 1024, 1),
        "KiB. The largest is",
        round(max(sizes) / 1024, 1),
        "KiB. This calculation uses gzip level 6 and excludes the application shell and separately loaded data.",
    )
    print("\n## Catalog totals\n")
    print(
        f"{totals['plans']:,} plans across {totals['counties']:,} county areas. {totals['rx']:,} plans have matched drug lists and {totals['denials']:,} include insurer-level denial counts. {totals['rates']:,} counties have rate examples."
    )
    print(
        f"\n{totals['clinicians']:,} clinician listings ({totals['docs']:,} matched), {totals['Pharmacy']:,} retail pharmacy registrations ({totals['stores']:,} matched), {totals['Hospital']:,} hospitals and {totals['Health center']:,} health centers."
    )
    print(
        f"\nMarkets with some coverage include {totals['ratesMarkets']} for prices, {totals['rxMarkets']} for drug lists, {totals['storesMarkets']} for pharmacy matches and {totals['docsMarkets']} for clinician matches."
    )


if __name__ == "__main__":
    report()
