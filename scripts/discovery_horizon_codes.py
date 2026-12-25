"""Cross-check current Horizon exchange titles, codes and tier references."""

import argparse
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path

from scripts.discovery_ky import digest, require

SUMMARY = "https://image.email.horizonblue.com/lib/fe8b13727c62007971/m/1/4b34731b-c386-461b-9c9c-08e1d0b10e0d.pdf"
SUMMARY_SHA = "9605beb69653effc3d575c47df1d27b24558890ba75f6bbf2035f2c29154f45d"
SUFFIX_SHA = "8c6182c8c8f50c5155ba6836e6bf708003f2d91048fbde7c623f20d99a8eb093"


def codes(pages):
    result = {}
    for page, content in enumerate(pages, 1):
        for line in content.splitlines():
            if not re.search(r"\bG[0-9]{4}\b", line):
                continue
            match = re.fullmatch(
                r"(.+?) (G[0-9]{4}) On Exchange(?: - (APTC|State Subsidy))?",
                " ".join(line.split()),
            )
            require(match, "Review exchange code format")
            title, key, subsidy = match.groups()
            require(key not in result, "Duplicate plan code")
            result[key] = {"title": title, "page": page, "subsidy": subsidy or "base"}
    return result


def audit(folder):
    path = folder / "summary.pdf"
    proof = folder / "review.json"
    require(
        digest(path) == SUMMARY_SHA and digest(proof) == SUFFIX_SHA, "Updated inputs"
    )
    pages = (
        subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)
        .strip()
        .split("\f")
    )
    require(
        len(pages) == 9
        and "Summary of 2027 Plan Changes On Exchange" in " ".join(pages[0].split()),
        "Wrong year",
    )
    require(
        all("Tier 1" in p and "Tier 2" in p for p in pages[1:]),
        "Review tier documentation",
    )
    refs = codes(pages)
    require(len(refs) == 100, "Review G codes")
    by_title = defaultdict(list)
    for k, v in refs.items():
        by_title[v["title"]].append(k)
    data = json.loads(proof.read_bytes())
    linked = {}
    for pid, row in data["plans"].items():
        if pid == "91661NJ2340012":
            require(
                row["name"] not in by_title and pid not in data["all_hios_suffixes"],
                "Review new Bronze Value data",
            )
            continue
        match = data["all_hios_suffixes"][pid]
        grid_name = row["name"]
        if pid == "91661NJ2340003":
            grid_name = row["historical_sbe"]["2026"]["name"]
            require(
                grid_name
                == row["historical_sbe"]["2025"]["name"]
                == match["title"]
                == "OMNIA Silver Saver HSA",
                "Historical alias changed",
            )
        keys = by_title[grid_name]
        require(
            len(keys) == (1 if grid_name.endswith("Essentials") else 3)
            and sum(refs[k]["subsidy"] == "base" for k in keys) == 1,
            "Review standard codes",
        )
        exact = grid_name == match["title"]
        require(exact == (pid != "91661NJ2340002"), "Recheck Silver conflict")
        linked[pid] = {
            "raw_tic": match["raw"],
            "tic_title": match["title"],
            "issuer_title": grid_name,
            "standard_codes": keys,
            "tic_title_confirmed": exact,
            "files": row["files"],
            "county_count": len(row["county"]),
            "provider_directory_verified": False,
        }
    return {
        "checked": "2026-12-25",
        "summary": [SUMMARY, SUMMARY_SHA],
        "suffix_report_sha256": SUFFIX_SHA,
        "all_issuer_codes": refs,
        "plan_links": linked,
        "hold_absent": ["91661NJ2340012"],
        "new_prices": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(audit(**vars(parser.parse_args())), sort_keys=True, indent=2))
