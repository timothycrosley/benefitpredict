"""Bind Harvard Pilgrim Maine's 2027 issuer grid to the retained SBC evidence."""

import argparse
import html
import json
import re
import subprocess
from pathlib import Path

from scripts.discovery_ky import SITE, digest, require

HOST = "https://www.harvardpilgrim.org"
FILES = {
    "on.pdf": (
        "/public/docs/2027-product-grid-me-ind-on",
        "9ce68135065e6eeba287fb5cea53f9f3eb566e945e94f457b29ac8518dfa0158",
    ),
    "off.pdf": (
        "/public/docs/2027-product-grid-me-ind-off",
        "10fb2026d6af32e794a3e9f44050464e2f51f48f66f346251e27bd3d193c9df7",
    ),
    "catalog.html": (
        "/enroll/2027-me-individual-sob-sbc",
        "74c2cb29f5edc9eb94080896699b921b2d0da3c65107385b0dfb3afb399be6aa",
    ),
}
STANDARDS = SITE / "standards/ME2027.json"
VARIANT = {"01": "standard", "04": "73", "05": "87", "06": "94"}
HOLD = {"96667ME0310178", "96667ME0310179"}


def grid(text):
    """The plan ID follows each MD/RX pair, sometimes after a tier row."""
    require(
        "2027 Maine Plan Offerings" in text and "On Marketplace Plans" in text,
        "Wrong plan grid",
    )
    result = {}
    pair = None
    for md, rx, pid in re.findall(
        r"(MD\d{10}),\s+(RX\d{10})|(\d{5}ME\d{7}-\d\d)", text
    ):
        if md:
            require(pair is None, "Unpaired package")
            pair = (md, rx)
        else:
            require(
                pid.startswith("96667ME")
                and pid[-2:] in VARIANT
                and pair
                and pair not in result
                and pid not in result.values(),
                "Missing, duplicate or wrong issuer ID",
            )
            result[pair] = pid
            pair = None
    require(result and not pair, "Incomplete grid")
    return result


def catalog(raw):
    parts = re.split(r'<th class="label-cell">(.*?)</th>', raw)
    for heading, section in zip(parts[1::2], parts[2::2], strict=True):
        group = " ".join(heading.split())
        if "AI/AN" in group:
            continue
        for block in section.split('<tr class="table-row table-row--')[1:]:
            name = re.search(
                r'<td class="label-cell">(.*?) <strong>(MD\d{10})</strong>', block
            )
            (rx,) = set(re.findall(r'<span class="rx-number">(RX\d{10})</span>', block))
            (link,) = set(
                re.findall(
                    r'href="(/plan-document/\d+/sbc\?effective_date=2027-01-01)"', block
                )
            )
            yield {
                "section": group,
                "name": html.unescape(name[1]).strip(),
                "medical": name[2],
                "rx": rx,
                "sbc": HOST + link,
            }


def link(index, documents, standards, filings):
    known = {p["source"]: p for p in standards}
    require(len(known) == len(standards), "Duplicate retained SBC")
    linked = {}
    for doc in documents:
        if "On EXCHANGE without dental" not in doc["section"]:
            continue
        key = doc["medical"], doc["rx"]
        pid = index[key]
        sbc = known[doc["sbc"]]
        base, code = pid.split("-")
        require(
            pid not in linked
            and base in filings
            and base not in HOLD
            and sbc["name"] == doc["name"]
            and sbc["variant"] == VARIANT[code],
            f"Unresolved SBC {pid}",
        )
        if code == "01":
            require(
                filings[base]["name"] == doc["name"]
                and filings[base]["sbc_by_title"] == doc["sbc"],
                f"Filing mismatch {pid}",
            )
        else:
            require(
                filings[base]["metal"] == "Silver"
                and "CSR - " + VARIANT[code] + "%" in doc["section"],
                f"Wrong CSR {pid}",
            )
        linked[pid] = {
            **doc,
            "hios_id": base,
            "variant_id": pid,
            "network_name": (
                "National Access"
                if "National Access" in doc["name"]
                else "Maine's Choice Plus"
                if "Choice Plus" in doc["name"]
                else "HMO"
            ),
        }
    require(
        len(linked) == len(index) == len(known)
        and {d["sbc"] for d in linked.values()} == known.keys(),
        "SBC coverage mismatch",
    )
    return linked


def review(folder, filings_path, output):
    for file, (_, sha) in FILES.items():
        require(digest(folder / file) == sha, f"Review changed {file}")
    require(
        digest(filings_path)
        == "2b18f8f98726abaac6e4a93535f2a4f317ad978dbcda34a897604f573b5e450b"
        and digest(STANDARDS)
        == "c843e6a21fcdb685d788a175bf15db4c6097f21f0fc88e218b59ebdbc4f90fb4",
        "Evidence changed",
    )

    def pdf(name):
        return subprocess.check_output(
            ["pdftotext", "-layout", folder / name, "-"], text=True
        )

    documents = list(catalog((folder / "catalog.html").read_text()))
    filings = {
        r["hios_id"]: r
        for r in json.loads(filings_path.read_bytes())
        if r["issuer"] == "96667"
    }
    standards = json.loads(STANDARDS.read_bytes())["harvard"]
    linked = link(grid(pdf("on.pdf")), documents, standards, filings)
    base = {pid[:14] for pid in linked if pid.endswith("-01")}
    require(
        len(base) == 12 and filings.keys() - base == HOLD and len(linked) == 27,
        "Review plan set",
    )
    require(
        all(
            {pid[-2:] for pid in linked if pid[:14] == p}
            == (set(VARIANT) if filings[p]["metal"] == "Silver" else {"01"})
            for p in base
        ),
        "Unexpected variants",
    )
    off = pdf("off.pdf")
    held = {}
    for pid in sorted(HOLD):
        (doc,) = [d for d in documents if d["name"] == filings[pid]["name"]]
        require(
            doc["section"] == "HMO - Off EXCHANGE with dental"
            and "Off Marketplace Plans" in off
            and doc["medical"] + ", " + doc["rx"] in off,
            "Review Bronze 7200",
        )
        held[pid] = {
            "filing_name": doc["name"],
            "off_exchange_title_match": doc,
            "reason": "Filed HIOS ID absent from marketplace grid. Matching title only on off-marketplace catalog.",
        }
    report = {
        "state": "ME",
        "year": 2027,
        "issuer": "96667",
        "serff": "HPHC-134972423",
        "retrieved": "2026-12-25",
        "sources": {k: {"url": HOST + u, "sha256": h} for k, (u, h) in FILES.items()},
        "standards_sha256": digest(STANDARDS),
        "filings_sha256": digest(filings_path),
        "scope": "Issuer document binding only. County eligibility, ZIPs, network IDs and premiums remain unverified.",
        "base_plans": len(base),
        "csr_variants": len(linked) - len(base),
        "held": held,
        "documents": linked,
    }
    with output.open("x") as f:
        json.dump(report, f, indent=2, sort_keys=True)
        f.write("\n")
    print(digest(output), output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("filings", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    review(args.folder, args.filings, args.output)
