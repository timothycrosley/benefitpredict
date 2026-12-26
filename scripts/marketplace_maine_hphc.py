"""Harvard Pilgrim Maine 2027 exchange-only issuer reconciliation."""

import json
import re
import tempfile
from datetime import UTC, datetime

from scripts.marketplace_illinois import digest, pdf
from scripts.marketplace_kentucky import unique, urr
from scripts.marketplace_maine import INPUTS, STANDARD
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

CACHE = ROOT / "raw/national-coverage/me2027-hphc"
MANIFEST = CACHE / "attempts.jsonl"
SHA = "a9594d7c1bece3c73d4cc42378805eaa0da1c105d4137cca4b424a2260d468cc"
ON = "On EXCHANGE without dental"
LIMITED = ON + " - AI/AN - Limited"


def docs(page):
    blocks = re.split(r'<th class="label-cell">([^<]+)</th>', page)
    for title, body in zip(blocks[1::2], blocks[2::2], strict=True):
        for did, pkg, name, med in re.findall(
            r'id="plan-document-(\d+)"[^>]+data-package-ref="([^"]+)"[^>]*>\s*<td class="label-cell">([^<]+)<strong>([^<]+)</strong>',
            body,
        ):
            kind, channel = " ".join(title.split()).split(" - ", 1)
            path = f"/plan-document/{did}/sbc?effective_date=2027-01-01"
            require(f'href="{path}"' in body, "Missing dated issuer link")
            yield {
                "kind": kind,
                "channel": channel,
                "doc": did,
                "package": pkg,
                "name": name.strip(),
                "medical": med,
                "sbc": "https://www.harvardpilgrim.org" + path,
            }


def limited(row, text):
    first = text.split("\f")[0]
    require(
        row["name"] in first
        and "01/01/2027" in first
        and "12/31/2027" in first
        and "Indian provider" in " ".join(text.split()),
        "Limited plan identity",
    )
    amounts = [
        [int(s.replace(",", "")) for s in pair]
        for pair in re.findall(r"\$([\d,]+) member/\s*\$([\d,]+) family", first)
    ]
    plus = "Choice Plus" in row["name"]
    tiers = ["preferred", "standard"] if plus else ["network"]
    n = len(tiers)
    require(
        len(amounts) == 2 * n and all(y == 2 * x for x, y in amounts),
        "Review member and family limits",
    )
    if plus:
        require(
            "Preferred Network:" in first
            and "Standard Network:" in first
            and "Standard Deductible:" in first,
            "Tier evidence",
        )
    return {
        tier: {"deductible_usd": amounts[i], "oop_usd": amounts[i + n]}
        for i, tier in enumerate(tiers)
    }


def audit():
    require(
        digest(MANIFEST) == SHA and digest(STANDARD) == INPUTS[STANDARD],
        "Review source files",
    )
    attempts = {
        r["file"]: r for r in map(json.loads, MANIFEST.read_text().splitlines())
    }

    def verified(name):
        path = CACHE / name
        require(
            attempts[name]["status"] == 200
            and digest(path) == attempts[name]["sha256"],
            "Changed source: " + name,
        )
        return path

    catalog = list(docs(verified("plans.html").read_text()))
    current = unique((r for r in catalog if r["channel"] == ON), lambda r: r["name"])
    special = unique(
        (r for r in catalog if r["channel"] == LIMITED), lambda r: r["name"]
    )
    filings = unique(
        (r for r in urr("ME", 2027).values() if r["issuer"] == "96667"),
        lambda r: r["name"],
    )
    sbcs = unique(
        (
            r
            for r in json.loads(STANDARD.read_bytes())["harvard"]
            if r["variant"] == "standard"
        ),
        lambda r: r["name"],
    )
    require(
        len(filings) == 14
        and len(current) == 12
        and special.keys() == current.keys() == sbcs.keys()
        and current.keys() < filings.keys(),
        "HPHC plans changed",
    )
    held = []
    for title in sorted(filings.keys() - current.keys()):
        rows = [r for r in catalog if r["name"] == title]
        require(
            len(rows) == 1 and rows[0]["channel"] == "Off EXCHANGE with dental",
            "Review unresolved filings",
        )
        held.append(
            {
                **rows[0],
                "filing_id": filings[title]["hios_id"],
                "reason": "No on-exchange title in issuer directory",
            }
        )
    out = []
    for title, plan in current.items():
        rec = special[title]
        require(
            sbcs[title]["source"] == plan["sbc"] and plan["kind"] == rec["kind"],
            "Plan linkage",
        )
        filename = rec["doc"] + ".pdf"
        require(rec["sbc"] == attempts[filename]["url"], "Wrong issuer SBC")
        limits = limited(rec, pdf(verified(filename)))
        out.append(
            {
                **plan,
                "filing_id": filings[title]["hios_id"],
                "submission": filings[title]["submission"],
                "match": "issuer and exact unique exchange title only",
                "limited": {
                    **rec,
                    "limits": limits,
                    "source_sha": attempts[filename]["sha256"],
                },
            }
        )
    return {
        "private": True,
        "year": 2027,
        "checked": datetime.now(UTC).isoformat(),
        "verified_offers_added": 0,
        "reason": "No plan-level geographic proof",
        "manifest": str(MANIFEST),
        "manifest_sha": SHA,
        "plans": out,
        "held": held,
    }


def main():
    result = audit()
    with reservation(10_000_000) as root:
        out = data_directory(root / "staging/national-coverage")
        path = tempfile.mkdtemp(prefix="me-hphc-review-", dir=out)
        (out / path / "review.json").write_text(json.dumps(result, indent=2) + "\n")
        print(path, len(result["plans"]), len(result["held"]))


if __name__ == "__main__":
    main()
