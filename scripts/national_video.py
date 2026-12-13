"""Publish exact matches to reviewed 2027 virtual visit terms by benefit and variant."""

import json
from collections import Counter
from pathlib import Path

if __package__:
    from .national import SITE, save
else:
    from national import SITE, save

RULES = {
    (service, text, exclusions): provider
    for service, text, exclusions, provider in json.loads(
        Path(__file__).with_name("national_video_rules.json").read_bytes()
    )
}


def offers(filing, indexes):
    result = {}
    notes = [filing["notes"][i] for i in indexes]
    counts = Counter(row[0] for row in notes)
    for service, _, status, text, exclusions in notes:
        if status != "Covered" or counts[service] != 1:
            continue
        provider = RULES.get((service, text, exclusions))
        if provider:
            result[service] = provider
    return result


def build(root=SITE):
    out = root / "video"
    out.mkdir(exist_ok=True)
    markets = []
    for path in sorted((root / "filings").glob("??2027.json")):
        filing = json.loads(path.read_bytes())
        plans = {
            pid: offer
            for pid, ids in filing["plans"].items()
            if (offer := offers(filing, ids))
        }
        if not plans:
            continue
        markets.append(path.stem)
        save(out / path.name, {"source": filing["source"], "plans": plans})
    for path in out.glob("??2027.json"):
        if path.stem not in markets:
            path.unlink()
    (out / "markets.mjs").write_text("export default " + json.dumps(markets) + ";\n")


if __name__ == "__main__":
    build()
