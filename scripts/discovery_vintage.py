"""Review complete lines in pinned, partial hospital evidence. No standalone price claims."""

import csv
import hashlib
import json
from pathlib import Path

from scripts.discovery_rates import digest, require

DIR = Path("build/discovery-uhc-review-v2")


def check():
    attempts = [
        json.loads(s) for s in (DIR / "hpt-attempts.jsonl").read_text().splitlines()
    ]
    listings = DIR / "commonspirit.hpt"
    [meta] = [
        a for a in attempts if a["url"] == "https://www.commonspirit.org/cms-hpt.txt"
    ]
    require(digest(listings) == meta["sha256"], "Listing drift")
    [url] = [
        s[8:]
        for s in listings.read_text().splitlines()
        if s.startswith("mrf-url:") and "1710314141_" in s
    ]
    parts = [a for a in attempts if a["url"] == url]
    require(
        len(parts) == 5 and sum(a.get("read", 0) for a in attempts) <= 1000000,
        "Check range ledger",
    )
    results = []
    for a, k in zip(parts, ["prefix", "s1", "s3", "s5", "s7"], strict=True):
        raw = (DIR / ("vintage." + k)).read_bytes()
        start = 0 if k == "prefix" else 760679078 * int(k[1]) // 8
        require(
            a["status"] == 206
            and a["content_range"] == f"bytes {start}-{start + len(raw) - 1}/760679078"
            and hashlib.sha256(raw).hexdigest() == a["sha256"],
            "Sample drift",
        )
        lines = raw.split(b"\n")[:-1]
        if start:
            lines = lines[1:]
        elif k == "prefix":
            keys, values, h = list(csv.reader(s.decode("utf-8-sig") for s in lines[:3]))
            header = dict(zip(keys, values))
            require(
                header["type_2_npi"] == "1710314141"
                and header["last_updated_on"] == "09/30/2026",
                "Hospital identity",
            )
            lines = lines[3:]
        for j, b in enumerate(lines):
            try:
                row = next(csv.reader([b.decode("utf8")], strict=True))
            except csv.Error, StopIteration, UnicodeError:
                continue
            if len(row) != len(h):
                continue
            d = dict(zip(h, row))
            if (d["payer_name"], d["plan_name"]) != ("United", "Commercial|Exchange"):
                continue
            results.append(
                {
                    "part": k,
                    "data_index": j,
                    "line_sha256": hashlib.sha256(b).hexdigest(),
                    **{
                        name: d[name]
                        for name in (
                            "code|1",
                            "code|2",
                            "code|2|type",
                            "code|3",
                            "setting",
                            "modifiers",
                            "count",
                            "standard_charge|methodology",
                            "standard_charge|negotiated_percentage",
                        )
                    },
                    "algorithm": bool(d["standard_charge|negotiated_algorithm"]),
                    "has_amount": bool(d["standard_charge|negotiated_dollar"]),
                }
            )
    return {
        "source": url,
        "npi": header["type_2_npi"],
        "updated": header["last_updated_on"],
        "address": header["hospital_address"],
        "rows": results,
        "credit": 0,
        "limits": "Partial line sample only. No plan, biller or full-file uniqueness proof.",
    }


if __name__ == "__main__":
    print(json.dumps(check(), indent=2, sort_keys=True))
