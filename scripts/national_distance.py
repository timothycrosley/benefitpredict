"""County ZIP origins for local distance filters, including cross-border ZIPs."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

US = Path(__file__).resolve().parents[1] / "site/us"


def load_centers(cache, counties):
    with (cache / "reference/zcta.txt").open(encoding="utf-8-sig") as src:
        centers = {
            r["GEOID"]: [
                round(float(r["INTPTLAT"]), 4),
                round(float(r["INTPTLONG"]), 4),
            ]
            for r in csv.DictReader(src, delimiter="|")
        }
    result = defaultdict(dict)
    # A person may live in any county with land in the ZIP area. Never use
    # these overlapping areas to infer enrollment eligibility or move providers.
    with (cache / "tab20_zcta520_county20_natl.txt").open(encoding="utf-8-sig") as src:
        for r in csv.DictReader(src, delimiter="|"):
            county, postal = r["GEOID_COUNTY_20"], r["GEOID_ZCTA5_20"]
            if county in counties and postal in centers and int(r["AREALAND_PART"]) > 0:
                result[county][postal] = centers[postal]
    return result


def build(cache, site=US):
    counties = {
        county
        for path in (site / "data").glob("??.json")
        for county in json.loads(path.read_bytes())
    }
    origins = load_centers(cache, counties)
    target = site / "places" / "centers"
    target.mkdir(exist_ok=True)
    for county in sorted(counties):
        (target / f"{county}.json").write_text(
            json.dumps(origins[county], sort_keys=True, separators=(",", ":")) + "\n"
        )
    print(len(counties), "counties,", sum(map(len, origins.values())), "ZIP areas")
    print("No ZIP centers:", sorted(k for k, v in origins.items() if not v))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    build(parser.parse_args().cache)
