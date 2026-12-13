"""Check 2027 retail pharmacy terms against Kaiser summary rows."""

import re
import subprocess
from functools import lru_cache

if __package__:
    from .national_sbc import KAISER, fetch
else:
    from national_sbc import KAISER, fetch


SERVICES = (
    "Generic drugs",
    "Preferred brand drugs",
    "Non-preferred brand drugs",
    "Specialty drugs",
)
MAS = (
    "Most generic drugs (Tier 1)",
    "Most preferred brand name drugs (Tier 2)",
    "Non-preferred drugs (Tier 3)",
    "Specialty drugs (Tier 4)",
)


@lru_cache(maxsize=128)
def terms(path):
    raw = subprocess.check_output(["pdftotext", "-raw", path, "-"], text=True)
    text = " ".join(raw.split())
    if "Beginning on or after 01/01/2027" not in text:
        raise ValueError(path)
    labels = SERVICES if "GA" in path.name else MAS
    if "GA" in path.name and text.count("exception process") != 2:
        raise ValueError("Review exception rules " + path.name)
    rows = []
    for label in labels:
        # First column only. Mail order, participating pharmacies and
        # non-plan pharmacy prices are separate from Kaiser retail.
        _, body = text.split(label + " ", 1)
        end = (
            " Up to 30-day supply"
            if path.name.startswith("94506DC0390017-01")
            else " Not covered"
        )
        row = body.replace("Not Covered", "Not covered").split(end, 1)[0]
        if len(row) > 340:
            raise ValueError((path, label))
        rows.append(row)
    return rows


def apply_retail(cache, pid, suffix, target, url):
    region = {"GA": "ga", "MD": "mas/md", "DC": "mas/dc"}[pid[5:7]]
    name = pid + "-" + suffix + "-en-2027.pdf"
    if url != f"{KAISER}/{region}/individual-family/2027/{name}":
        raise ValueError(url)
    rows = terms(fetch(cache / "kp" / name, url))
    for service, row in zip(SERVICES, rows, strict=True):
        # DC's HDHP shows two different limits in the same specialty cell.
        if name.startswith("94506DC0390010-01") and service == "Specialty drugs":
            continue
        m = re.match(r"(\$\d+|\d+%|No [Cc]harge)(?=[.; ]|$)", row + " ")
        if not m:
            raise ValueError((name, row))
        amount = m[1].replace("charge", "Charge")
        if cap := re.match(r"\d+% coinsurance up to (\$\d+) / prescription", row):
            amount += " up to " + cap[1]
        if target["ded"][-1] and "deductible does not apply" not in row.split(";")[0]:
            amount += " after deductible"
        if region == "ga":
            # Georgia Access already supplies these rules. Require agreement.
            actual = (
                target["benefits"][service]
                .replace(".00", "")
                .replace(" Copay", "")
                .replace(" Coinsurance", "")
            )
            if actual.replace("$0", "No Charge") != amount:
                raise ValueError((name, actual, amount))
        else:
            target["benefits"][service] = amount
