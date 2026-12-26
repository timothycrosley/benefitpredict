"""Virginia HealthKeepers base designs. Preserve hospital tiers and eligibility limits."""

import json
from collections import defaultdict

from scripts import marketplace_anthem_sbc as shared
from scripts.marketplace_supply import attempts
from scripts.marketplace_va_remaining import RAW
from scripts.marketplace_va_remaining import review as geography
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

CACHE = RAW / "va-anthem-ow7gy5ve"
INDEX = RAW / "va-issuer-gpi5d2pu/anthem-plans"
LOG = "b203e02e7410b867bd39ff3659a0ee29a757f5fc83e11ff6efaadee29a44199f"
LABEL = "Pathway X Tiered Hospital"


def review():
    require(
        hashfile(INDEX)
        == "1e0f136ca61566e21eb8b43c2856fd704d25d8666453816499953bed27993e1a",
        "VA plan feed changed",
    )
    targets = {}
    counties = defaultdict(set)
    for (pid, c), r in geography(
        ROOT / "staging/national-coverage/va2027-kicuioo2"
    ).items():
        if not pid.startswith("88380VA"):
            continue
        require(
            r["network"] == "VAN001"
            and r["service_area"] == "VAS003"
            and r["partial"] == "0"
            and not r["zips"],
            "Virginia network scope",
        )
        targets[pid] = r
        counties[pid].add(c)
    require(
        len(targets) == 13 and all(len(v) == 128 for v in counties.values()),
        "VA whole counties",
    )
    records = shared.review(
        {
            pid: r | {"counties": " ".join(sorted(counties[pid]))}
            for pid, r in targets.items()
        },
        CACHE,
        INDEX,
        LOG,
        "VA",
        LABEL,
    )
    require(
        sum(
            "preferred_network" in r["benefits"]["services"]["hospital"]
            for r in records.values()
        )
        == 9,
        "VA hospital tier count",
    )
    for pid, r in records.items():
        r["issuer_network"] = LABEL
        r["issuer_tier_labels"] = targets[pid]["issuer_tier_labels"]
        r["scope"] += (
            " Provider participation and the applicable hospital tier must be checked separately. No patient cost estimates."
        )
    return records


def apply(db):
    if not db.execute("select 1 from imported where name='va_remaining'").fetchone():
        return
    shared.merge(db, review(), "VA", "va_anthem_benefits", LOG)
    with db:
        attempts(
            db,
            "va_anthem_benefits",
            list(map(json.loads, (CACHE / "requests.jsonl").read_text().splitlines())),
        )
