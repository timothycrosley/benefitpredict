"""Ambetter Kentucky 2027 individual exchange benefits and plan-matched medicines."""

import json
import re
import sys
from pathlib import Path

if __package__:
    from .national import SITE, save
    from .national_ambetter_exchange import schedules
    from .national_sbc import fetch
else:
    from national import SITE, save
    from national_ambetter_exchange import schedules
    from national_sbc import fetch

SOURCE = "https://www.ambetterhealth.com/en/ky/2027-brochures/"
AREA = "https://www.ambetterhealth.com/en/ky/health-plans/coverage-map/"
DRUGS = "https://api.centene.com/ambetter/reference/drugs-AMB-KY.json"
HASHES = json.loads(
    Path(__file__).with_name("national_kentucky_sources.json").read_bytes()
)


def build(cache, mr):
    # Validate the exchange participation list independently of the plan grid.
    counties = json.loads((SITE / "data/KY.json").read_bytes())
    coverage = json.loads((SITE / "premiums/KY2027.json").read_bytes())["counties"]
    names_by_code = {
        code: info[0].removesuffix(" County").casefold()
        for code, info in counties.items()
    }
    expected = {
        names_by_code[code]
        for code, info in coverage.items()
        if any(c["name"].startswith("Ambetter") for c in info["carriers"])
    }
    html = fetch(cache / "counties.html", AREA).read_text()
    listed = {
        s.strip().casefold()
        for s in re.findall(r"<li>([^<]+)(?:<br\s*/?>\s*)?</li>", html)
    }
    if expected != listed.intersection(names_by_code.values()) or len(expected) != 108:
        raise ValueError("Review Kentucky exchange and Ambetter service areas")
    plans, drugs = schedules(cache, "KY", HASHES, "72001KY003", DRUGS, mr)
    save(SITE / "standards/KY2027.json", {"plans": plans, "familySource": SOURCE})
    save(SITE / "standards/KY2027-retail.json", drugs)


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
