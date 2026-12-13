"""Verify Louisiana Blue's 2027 pharmacy grids and published tier definitions."""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

if __package__:
    from .national_tiers import SITE, documents, fetch
else:
    from national_tiers import SITE, documents, fetch

BASE = "https://www.lablue.com/"
# The three-tier machine file collapses all paid tiers. The browser only
# resolves reviewed formulations. Recheck these and brand buy-ups on revision.
GUIDES = {
    2: "ae1f812a98b841100492b50ae6c1543cd6471b4acbec952e2009d49aa257c25d",
    3: "b6de309fe68823aa949de112bcc8343e1a18b512a789f3701618b7e5f59779ea",
    4: "ea5f1db51428851a539bbb78f22e1b492eeb73f159303c934f7c2dd2d5c3f1c5",
}


def schedule(text):
    text = " ".join(text.split()).replace("Non- Preferred", "Non-Preferred")
    match = re.search(r"This plan has a ([234])-tier pharmacy benefit", text)
    if not match or "Coverage Period: 01/01/2027 - 12/31/2027" not in text:
        raise ValueError("Unrecognized Louisiana Blue pharmacy grid")
    count = int(match[1])
    if (
        f"{count}tier-formulary2027" not in text
        or "†Deductible does not apply." not in text
    ):
        raise ValueError("Check formulary year, tier count and deductible legend")
    charges = []
    for tier, label in enumerate(
        ("Generic", "Preferred Brand", "Non-Preferred Brand", "Specialty"), 1
    ):
        (row,) = re.findall(
            rf"Tier {tier} - Typically {label} Drugs (.*?) (?:This plan has|See Drug Tier 1)",
            text,
        )
        # Two or three provider columns. Require identical terms in each.
        term = re.fullmatch(
            r"(No charge|(?:\$\d+ Copayment|\d+% Coinsurance(?: up to \$\d+ per prescription)?)(?: †)?)(?: \1){1,2}",
            row,
        )
        if not term:
            raise ValueError(row)
        cost = term[1]
        if cost == "No charge":
            charges.append("No Charge")
        else:
            value = cost.split()[0]
            if "up to" in cost:
                value += " up to " + cost.split()[4]
            charges.append(value + ("" if cost.endswith("†") else " after deductible"))
    if (count == 2 and len(set(charges[1:])) != 1) or (
        count == 3 and charges[1] != charges[3]
    ):
        raise ValueError("Unexpected specialty terms")
    return charges[:count]


def validate_lists(root, records):
    mapping = json.loads((root / "rx/LA.json").read_bytes())
    # Check pantoprazole 20 mg, Eliquis 2.5 mg and adalimumab-adaz against
    # the reviewed guides before accepting combined labels on either issuer.
    expected = {
        2: ["GENERIC-SPECIALTY", "BRAND-SPECIALTY", "BRAND-SPECIALTY"],
        3: ["GENERIC-BRAND"] * 3,
        4: ["GENERIC-PREFERRED-BRAND", "PREFERRED-BRAND", "SPECIALTY"],
    }
    for key, count in {
        (mapping[k.split("-")[0]], len(r["charges"])) for k, r in records.items()
    }:
        data = json.loads((root / "rx" / (key + ".json")).read_bytes())
        if data["year"] != 2027:
            raise ValueError(key)
        for code, tier in zip(
            ("251872", "1364441", "2641644"), expected[count], strict=True
        ):
            if {data["rules"][i][0] for _, i, c in data["rows"] if c == code} != {tier}:
                raise ValueError(f"Review Louisiana Blue list {key} for RxNorm {code}")


def build(cache, root=SITE):
    for count, digest in GUIDES.items():
        url = BASE + f"pharmacy-{count}tier-formulary2027"
        guide = fetch(cache / f"tier{count}", url)
        if hashlib.sha256(guide.read_bytes()).hexdigest() != digest:
            raise ValueError("Review revised formulary " + url)
    records = {}
    for pid, variants in documents(root, {"19636LA", "97176LA"}).items():
        for suffix, url in variants.items():
            key = pid + "-" + suffix
            if url != BASE + "web/applications/sbcportal/sbcs/2027/" + key + ".pdf":
                raise ValueError(url)
            path = fetch(cache / (key + ".pdf"), url)
            text = subprocess.check_output(["pdftotext", "-raw", path, "-"], text=True)
            charges = schedule(text)
            records[key] = {"url": url, "charges": charges, "laBlue": True}
    if not records:
        raise ValueError("Missing Louisiana Blue plan summaries")
    validate_lists(root, records)
    out = root / "rx/retail/LA2027.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(records, separators=(",", ":"), sort_keys=True) + "\n")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
