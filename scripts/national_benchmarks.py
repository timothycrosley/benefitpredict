"""Build small, nonlocal comparison samples without changing county rate evidence."""

import json
from collections import defaultdict
from pathlib import Path
from statistics import median, quantiles

US = Path(__file__).resolve().parents[1] / "site/us"


def sample(values, unit):
    if len(values) < 5:
        return None
    low, middle, high = quantiles(values, n=4, method="inclusive")
    return [round(middle, 2), len(values), unit, round(low, 2), round(high, 2)]


def aggregate(records, states):
    # Count a county once even when two carriers or two regions have rates.
    counties = defaultdict(list)
    for fips, record in records:
        if (
            record.get("derived")
            or record.get("feeSchedule")
            or record.get("facilityOnly")
            or record.get("unspecifiedPlace")
        ):
            continue
        for code, (price, count, *_) in record.get("related", {}).items():
            if code not in record.get("feeCodes", ()) and count >= 3 and price > 0:
                counties[code, fips].append(price)
    by_state = defaultdict(list)
    for (code, fips), prices in counties.items():
        by_state[code, fips[:2]].append(median(prices))
    by_code = defaultdict(list)
    for (code, _), prices in by_state.items():
        by_code[code].append(median(prices))
    mixed = {code: sample(values, "states") for code, values in by_code.items()}
    return {
        state: {
            code: result
            for code, fallback in sorted(mixed.items())
            if (
                result := sample(by_state.get((code, state), []), "counties")
                or fallback
            )
        }
        for state in states
    }


def build(site=US):
    root = site / "prices"
    index = json.loads((root / "index.json").read_bytes())
    states = {
        fips[:2]
        for path in (site / "data").glob("??.json")
        for fips in json.loads(path.read_bytes())
    }

    def records():
        for fips in index["counties"]:
            yield fips, json.loads((root / f"{fips}.json").read_bytes())
        for fips in index.get("sanford", []):
            record = json.loads((root / "sanford" / f"{fips}.json").read_bytes())
            yield fips, {"related": record["prices"]}
        for fips in index.get("moda", []):
            yield fips, json.loads((root / "moda" / f"{fips}.json").read_bytes())
        for fips in index.get("networks", []):
            for record in json.loads((root / "networks" / f"{fips}.json").read_bytes()):
                yield fips, record
        for fips in index["kaiser"]:
            for record in json.loads((root / "kaiser" / f"{fips}.json").read_bytes()):
                yield fips, record

    return aggregate(records(), states)


if __name__ == "__main__":
    target = US / "prices/benchmarks"
    target.mkdir(exist_ok=True)
    for state, values in build().items():
        (target / f"{state}.json").write_text(
            json.dumps(values, separators=(",", ":")) + "\n"
        )
