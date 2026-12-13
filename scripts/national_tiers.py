"""Verify four-tier 2027 retail benefit labels against each linked SBC."""

import hashlib
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

if __package__:
    from .national import SITE
    from .national_sbc import fetch
else:
    from national import SITE
    from national_sbc import fetch

ISSUERS = {
    "79475WI",
    "32753MO",
    "45334GA",
    "49046GA",
    "29276OH",
    "17575IN",
    "96751NH",
    "47501TX",
    "44228FL",
}
LABELS = (
    (
        "generic drugs",
        "preferred brand drugs",
        "non-preferred brand drugs",
        "specialty drugs",
    ),
    (
        "typically generic",
        "typically preferred brand & non-preferred generic drugs",
        "typically non-preferred brand and generic drugs",
        "typically preferred specialty (brand and generic)",
    ),
)


def verified(text):
    text = " ".join(text.lower().split())
    if "01/01/2027" not in text or "12/31/2027" not in text:
        return False
    # Do not match "preferred" inside "non-preferred" or combine layouts.
    return any(
        all(f" {label} (tier {i})" in text for i, label in enumerate(group, 1))
        for group in LABELS
    )


def documents(root):
    plans = {}
    for state in sorted({k[-2:] for k in ISSUERS}):
        folder = state + "27" if state == "GA" else state
        for path in sorted((root / "data" / folder).glob("*.json")):
            obj = json.loads(path.read_bytes())
            if obj["year"] != 2027:
                continue
            for plan in obj["plans"]:
                pid = plan["id"]
                if pid[:7] not in ISSUERS:
                    continue
                urls = {"01": plan["links"]["Summary of benefits"]}
                urls.update(
                    {
                        suffix: v["summary"]
                        for suffix, v in plan.get("variants", {}).items()
                    }
                )
                if plans.setdefault(pid, urls) != urls:
                    raise ValueError("Conflicting benefit summaries for " + pid)
    return plans


def build(cache, root=SITE):
    plans = documents(root)

    def check(url):
        if not re.fullmatch(
            r"https://sbc\.(anthem|wellpoint)\.com/dpsdeeplink/deepLink/[^?#]+/English/DG\d+\.pdf",
            url,
        ):
            raise ValueError(url)
        path = fetch(
            cache / (hashlib.sha256(url.encode()).hexdigest()[:20] + ".pdf"), url
        )
        text = subprocess.check_output(["pdftotext", "-raw", path, "-"], text=True)
        if not verified(text):
            raise ValueError("Review tier labels in " + url)

    with ThreadPoolExecutor(4) as pool:
        list(
            pool.map(
                check, sorted({u for urls in plans.values() for u in urls.values()})
            )
        )
    records = {
        pid: [
            urls.get(k, "").split("/")[-1].removesuffix(".pdf")
            for k in ("01", "04", "05", "06")
            if k in urls
        ]
        for pid, urls in sorted(plans.items())
    }
    for urls in plans.values():
        assert set(urls) in ({"01"}, {"01", "04", "05", "06"})
    assert records
    (root / "rx/tiers.mjs").write_text(
        "export default " + json.dumps(records, separators=(",", ":")) + ";\n"
    )
    print(
        len(records),
        "base plans,",
        sum(len(v) - 1 for v in records.values()),
        "Silver variants",
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
