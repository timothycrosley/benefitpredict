"""Verify 2027 retail benefit labels and prices against each linked SBC."""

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


def documents(root, issuers=ISSUERS):
    plans = {}
    for state in sorted({k[-2:] for k in issuers}):
        folder = state + "27" if state == "GA" else state
        for path in sorted((root / "data" / folder).glob("*.json")):
            obj = json.loads(path.read_bytes())
            if obj["year"] != 2027:
                continue
            for plan in obj["plans"]:
                pid = plan["id"]
                if pid[:7] not in issuers:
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


BLUE = {"AL": "46944AL", "WY": "11269WY"}


def retail_schedule(text, state):
    text = " ".join(text.split())
    if not all(
        part in text
        for part in ("01/01/2027", "12/31/2027", "after your deductible has been met")
    ):
        raise ValueError("Unexpected coverage period or deductible wording")
    heading = r"\bTier ([1-6])" + (" Drugs" if state == "AL" else "")
    rows = re.findall(heading + r" ((?:\$|\d+%|No Charge).*?) Not Covered", text)
    if "".join(i for i, _ in rows) not in (
        ("1234", "123456") if state == "AL" else ("1234",)
    ):
        raise ValueError("Missing or ambiguous prescription tier")
    if state == "WY" and not re.search(
        r"Tier 4 [^\n]{1,90}?Not Covered Must receive preauthorization from Blue Cross Blue Shield of Wyoming",
        text,
    ):
        raise ValueError("Recheck Wyoming Tier 4 preapproval")
    charges = []
    for _, terms in rows:
        # The first amount is standard retail. Never use mail order or
        # reduced value-based charges as the standard copay.
        if " then " in terms:
            charges.append(None)
            continue
        if terms == "No Charge":
            charges.append(terms)
            continue
        m = re.match(r"(\$\d+(?:\.\d+)?|\d+%) (?:copay(?:ment)?|coinsurance)\b", terms)
        if not m or (
            "mail order" in terms and "retail" not in terms.split("mail order")[0]
        ):
            raise ValueError(terms)
        charges.append(
            m[1] + ("" if "Deductible does not apply" in terms else " after deductible")
        )
    return {
        "charges": charges,
        "valueBased": "Value Based Drugs" in text,
        "tier4Approval": state == "WY",
    }


def blue_schedules(cache, root):
    out = root / "rx/retail"
    out.mkdir(parents=True, exist_ok=True)
    for state, issuer in BLUE.items():
        plans = documents(root, {issuer})

        def check(item):
            pid, url = item
            if not re.fullmatch(
                r"https://(?:www\.alabamablue\.com/sb/|shop\.yourwyoblue\.com/content/sbcs/2027/WY/Individual/)[\w-]+\.pdf",
                url,
            ):
                raise ValueError(url)
            path = fetch(
                cache / (hashlib.sha256(url.encode()).hexdigest()[:20] + ".pdf"), url
            )
            text = subprocess.check_output(["pdftotext", "-raw", path, "-"], text=True)
            return pid, {"url": url, **retail_schedule(text, pid[5:7])}

        with ThreadPoolExecutor(4) as pool:
            records = dict(
                pool.map(
                    check,
                    sorted(
                        (pid + "-" + suffix, url)
                        for pid, urls in plans.items()
                        for suffix, url in urls.items()
                    ),
                )
            )
        if not records:
            raise ValueError(state)
        (out / (state + "2027.json")).write_text(
            json.dumps(records, separators=(",", ":")) + "\n"
        )


def build(cache, root=SITE):
    blue_schedules(cache, root)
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
