"""Build a small county outline and ZIP lookup for on-demand group price maps."""

import json
from pathlib import Path

US = Path(__file__).resolve().parents[1] / "site/us"


def geography(site, county):
    places = site / "places"
    data = json.loads((places / f"{county}.json").read_bytes())
    points = data.get("points", {}).copy()
    clinicians = places / county / "index.json"
    if clinicians.exists():
        for postal, xy in json.loads(clinicians.read_bytes()).get("points", {}).items():
            if points.setdefault(postal, xy) != xy:
                raise ValueError(f"Conflicting ZIP centers for {county} {postal}")
    return {"border": data.get("border", []), "points": dict(sorted(points.items()))}


def build(site=US):
    prices = site / "prices"
    index = json.loads((prices / "index.json").read_bytes())
    target = prices / "maps"
    target.mkdir(exist_ok=True)
    counties = (
        set(index["counties"])
        | set(index["kaiser"])
        | set(index["moda"])
        | set(index["networks"])
    )
    for county in sorted(counties):
        (target / f"{county}.json").write_text(
            json.dumps(geography(site, county), separators=(",", ":")) + "\n"
        )
    for path in target.glob("?????.json"):
        if path.stem not in counties:
            path.unlink()


if __name__ == "__main__":
    build()
