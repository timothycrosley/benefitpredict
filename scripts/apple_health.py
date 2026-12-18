"""Validate the reviewed Apple Health plan comparison and write the site copy.

The reviewed input is scripts/apple_health.json. It is curated by hand from HCA pages
and each plan's own benefit and prior authorization documents (see docs/apple-health.md).
This script checks it for completeness and writes site/wa/apple-health/data/plans.json.

Pass --raw build/apple-health/raw to also check the Wellpoint code statements against a
local text copy of its list (pdftotext -layout). Raw documents stay out of Git.
"""
import argparse
import json
import re
from pathlib import Path

from benefitpredict.regions.wa import wa_data_root

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "scripts" / "apple_health.json"
OUT = wa_data_root(ROOT) / "apple-health" / "plans.json"
KINDS = {"published", "effective", "retrieved"}
# Codes the reviewed Wellpoint cells say are, or are not, on its list. Numbers only.
WELLPOINT_CODES = {
    "listed": ["70551", "72148", "78815", "G0299", "G0151", "T1030", "E0601", "K0823", "95810",
               "95811", "81162", "27130", "27447", "22630", "63030", "47135", "H0035", "H0018",
               "H0011", "97151", "97158"],
    "absent": ["99213", "E0260", "K0001", "95806", "81211", "90837"],
}


def wa_counties():
    """County names from the Washington directory page, which links every county page."""
    html = (ROOT / "site" / "wa" / "index.html").read_text()
    nav = html.split("data-wa-counties", 1)[1].split("</nav>", 1)[0]
    return re.findall(r'<a href="\./[a-z-]+/">([A-Za-z ]+) <span', nav)


def validate(data, counties):
    sources = data["sources"]
    for key, src in sources.items():
        if not src["url"].startswith("https://") or src["kind"] not in KINDS or not src.get("short"):
            raise ValueError(f"Source {key} needs an https link, a short label and a known date kind")
        if not re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", src["date"]):
            raise ValueError(f"Source {key} needs an as-of date")
        if src["date"] > data["reviewed"]:
            raise ValueError(f"Source {key} is dated after the review")

    plans = {p["id"] for p in data["plans"]}
    for plan in data["plans"]:
        if plan["phoneSource"] not in sources or plan["extras"] not in sources or plan["directorySource"] not in sources:
            raise ValueError(f"Plan {plan['id']} cites an unknown source")
        if not plan["directory"].startswith("https://"):
            raise ValueError(f"Plan {plan['id']} needs an https provider search link")
    if not set(data["regionSources"]) <= set(sources):
        raise ValueError("Region sources are unknown")

    seen = {}
    for region in data["regions"]:
        if not region["plans"] or not set(region["plans"]) <= plans:
            raise ValueError(f"Region {region['id']} lists an unknown plan")
        for county in region["counties"]:
            if county in seen:
                raise ValueError(f"{county} is in {seen[county]} and {region['id']}")
            seen[county] = region["id"]
    if sorted(seen) != sorted(counties):
        raise ValueError(f"Regions must cover each county once: {sorted(set(counties) ^ set(seen))}")

    cats = {c["id"] for c in data["categories"]}
    if set(data["extras"]) != plans:
        raise ValueError("Every plan needs a reviewed list of extras")
    for plan, rows in data["extras"].items():
        for row in rows:
            if row["cat"] not in cats or not row["sources"] or not set(row["sources"]) <= set(sources):
                raise ValueError(f"{plan} extra {row['name']} needs a category and sources")
            if not row["name"].strip() or not row["detail"].strip():
                raise ValueError(f"{plan} extra is missing text")

    services = [s["id"] for s in data["services"]]
    if len(set(services)) != len(services) or set(data["priorAuth"]) != set(services):
        raise ValueError("Every service needs one prior authorization row")
    for service, cells in data["priorAuth"].items():
        if set(cells) != plans:
            raise ValueError(f"{service} needs a cell for every plan")
        for plan, cell in cells.items():
            if cell["status"] not in data["statuses"] or cell["source"] not in sources or not cell["detail"].strip():
                raise ValueError(f"{service}/{plan} needs a status, detail and source")

    costs = data["costs"]
    kids = costs["kids"]
    if not set(costs["sources"]) | set(kids["sources"]) <= set(sources) or not costs["sources"] or not kids["sources"]:
        raise ValueError("Cost rules need known sources")
    limits = [kids["freeLimit"]] + [t["limit"] for t in kids["tiers"]]
    if limits != sorted(limits) or any(t["perChild"] <= 0 or t["familyMax"] < t["perChild"] for t in kids["tiers"]):
        raise ValueError("Kids premium tiers must rise with income and cap per family")
    if set(data["rewards"]) != plans:
        raise ValueError("Every plan needs a reviewed reward amount")
    for plan, reward in data["rewards"].items():
        if not reward["sources"] or not set(reward["sources"]) <= set(sources):
            raise ValueError(f"{plan} rewards need sources")
        if not 0 <= reward["yearly"] <= 1000 or not 0 <= reward["pregnancy"] <= 1000:
            raise ValueError(f"{plan} reward amounts look wrong")

    covered = set()
    for item, help_ in data["itemHelp"].items():
        notes = [help_["all"]] + list(help_["plans"].values())
        if not help_["title"].strip() or not set(help_["plans"]) <= plans:
            raise ValueError(f"Item help for {item} needs a title and known plans")
        for care_item in help_.get("items", [item]):
            if care_item in covered:
                raise ValueError(f"{care_item} has more than one item guide")
            covered.add(care_item)
        for note in notes:
            if not note["detail"].strip() or not note["sources"] or not set(note["sources"]) <= set(sources):
                raise ValueError(f"Item help for {item} needs text and known sources")
            for link in note.get("links", []):
                if not link["label"].strip() or not re.match(r"(https://|tel:\d{11}$)", link["url"]):
                    raise ValueError(f"Item help for {item} has a link that isn't https or a phone number")
    return seen


def check_wellpoint(raw):
    text = (Path(raw) / "wlp-pa-services.txt").read_text()
    listed = set(re.findall(r"^Medicaid\s+WA\s+([A-Z0-9]{5})\s", text, re.M))
    wrong = [c for c in WELLPOINT_CODES["listed"] if c not in listed]
    wrong += [c for c in WELLPOINT_CODES["absent"] if c in listed]
    if wrong:
        raise ValueError(f"Wellpoint list disagrees with the reviewed cells: {wrong}")


def build(data, counties):
    region_of = validate(data, counties)
    out = {k: data[k] for k in ("reviewed", "sources", "plans", "regions", "regionSources",
                                 "categories", "extras", "statuses", "services", "priorAuth",
                                 "costs", "rewards", "rewardNote", "itemHelp")}
    out["counties"] = dict(sorted(region_of.items()))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", help="Folder with text copies of the plan documents")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    data = json.loads(SOURCE.read_text())
    if args.raw:
        check_wellpoint(args.raw)
    out = build(data, wa_counties())
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"Wrote {args.out} ({len(out['counties'])} counties, {len(out['plans'])} plans)")


if __name__ == "__main__":
    main()
