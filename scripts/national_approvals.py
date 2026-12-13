"""Publish searchable plan exceptions and separate, explicit authorization notes."""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

if __package__:
    from .national import CMS, SERVICES, SITE, rows, save, sources
else:
    from national import CMS, SERVICES, SITE, rows, save, sources

AUTH = re.compile(
    r"\b(?:pre|prior)[\s-]*(?:auth(?:orization|orisation|orized|orised)?|cert(?:ification|ified)?|approv(?:al|ed))s?\b",
    re.IGNORECASE,
)


def note(row):
    if row["iscovered"] not in {"Yes", "Covered"}:
        return None
    name = row["benefitname"].strip()
    if not name or "drug" in name.lower():
        return None
    fields = []
    for key in ("explanation", "exclusions"):
        text = " ".join(row.get(key, "").split())
        if AUTH.search(text):
            fields.append(("Exclusions · " if key == "exclusions" else "") + text)
    if fields:
        return [SERVICES.get(name, name), name, " ".join(fields)]


def benefit_note(row):
    """Retain complete fields, including qualifications, without interpreting free text."""
    name = row["benefitname"].strip()
    fields = [" ".join(row.get(k, "").split()) for k in ("explanation", "exclusions")]
    if name and any(fields):
        return [SERVICES.get(name, name), name, row["iscovered"], *fields]


def collect(market, pid, url, entry):
    if not market:
        market.update(source=url, notes=[], plans={}, lookup={})
    if market["source"] != url:
        raise ValueError(pid)
    index = market["lookup"].setdefault(tuple(entry), len(market["notes"]))
    if index == len(market["notes"]):
        market["notes"].append(entry)
    market["plans"].setdefault(pid, set()).add(index)


def build(cache, out):
    states = json.loads((SITE / "data/states.json").read_bytes())
    valid = set()
    for state, (_, year) in states.items():
        if state == "WA":
            continue
        for path in (SITE / "data" / state).glob("*.json"):
            data = json.loads(path.read_bytes())
            for plan in data["plans"]:
                for suffix in ["01", *plan.get("variants", {})]:
                    valid.add((year, plan["id"] + "-" + suffix))
    records = defaultdict(dict)
    filings = defaultdict(dict)
    for name, url in sources():
        if "benefits-and-cost-sharing" not in name and not (
            url.startswith(CMS + "/files/zip/") and "puf" in name
        ):
            continue
        year = 2027 if name == "benefits-and-cost-sharing-puf.zip" else 2026
        for row in rows(cache / name, "benefit"):
            pid = row["planid"]
            if (year, pid) not in valid or not (entry := benefit_note(row)):
                continue
            state = row["statecode"]
            if pid[5:7] != state or int(row["businessyear"]) != year:
                raise ValueError(pid)
            key = f"{state}{year}"
            collect(filings[key], pid, url, entry)
            if approval := note(row):
                collect(records[key], pid, url, approval)
    publish(records, out)
    publish(filings, out.parent / "filings")


def publish(records, out):
    out.mkdir(exist_ok=True, parents=True)
    for key, market in records.items():
        del market["lookup"]
        market["plans"] = {k: sorted(v) for k, v in sorted(market["plans"].items())}
        save(out / (key + ".json"), market)
    for path in out.glob("??20??.json"):
        if path.stem not in records:
            path.unlink()
    (out / "markets.mjs").write_text(
        "export default " + json.dumps(sorted(records)) + ";\n"
    )
    print(
        len(records),
        "markets,",
        sum(sum(pid.endswith("-01") for pid in m["plans"]) for m in records.values()),
        "base plans",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    build(args.cache, SITE / "approvals")
