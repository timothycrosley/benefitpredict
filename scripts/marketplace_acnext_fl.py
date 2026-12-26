"""Offline review of the November 2026 AmeriHealth Caritas Next Florida index.
Only writes private audit reports. Never marks a job verified, an endpoint
failed, or a price eligible. New files or new positive terms require review.
"""

import hashlib
import json
import sqlite3
import tempfile
from collections import Counter
from compression import zstd
from datetime import UTC, datetime
from pathlib import Path

from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

DEST = ROOT / "reports/national-discovery"
TOC = "039a26d3298c6e9d1e6d9f462603c8c5679b5460d5e166ac6bb4f2147ea99b23"
PRIOR = (
    ROOT
    / "reports/national-coordination/discovery/acnext-hold-v2-08_fwsec/manifest.json"
)
PRIOR_SHA = "6b9eded3d4d36e7f754b76d310d6536a3d6c27c190f6efd02327ea58ca25c474"
MALFORMED = {
    "5a084533bcd5beac04434ad6c748c27ec9da2e1273dad935359fc86b78514304",
    "ec4902119e1f27dcae767bcf85cd258dcbef6d1f39af2326d43c2f5891e2bf85",
}
# Observations from the separate one-pass Dec 18 directory review. No
# location inference from the registry or repeated directory names.
LIMITS = {
    "ASCOH001": "Surgery center POS 11 fee schedule only.",
    "ASC00003": "Surgery center POS 11 fee schedule only.",
    "ASC00004": "Surgery center POS 11 fee schedule only.",
    "IRFLUKAS": "Fee schedule without office POS. Per diem terms excluded.",
    "INFMEM01": "Infusion terms lack a corroborated local clinician and office site.",
    "SPEC0044": "NPI 1518455633 has three individual records, seven preferred HIOS. Multiple addresses and unconfirmed billing site. Existing Polk fees only.",
    "NATFLEXDVTRL": "NPI 1245720820 in Volusia 12127 outside the 16 counties.",
    "NATFLEXOPTUM": "NPI 1831281146 lacked matching preferred directory evidence.",
    "HOSP0019": "Flat DRG values. CPT 77049 institutional without POS, outside office role.",
}


def reason(name):
    key = name.removeprefix("S-").removesuffix("-innetwork-1.json").removeprefix("FLEX")
    if key in LIMITS:
        return LIMITS[key]
    if key.startswith("HOSP"):
        return "Repeated flat DRG amounts with separate revenue-code terms. No unconditional service attribution."
    raise ValueError("Unknown source requires fresh review")


def classify(document):
    """Summarize evidence without converting percentages, per diems or RC to CPT."""
    counts = Counter()
    rc = Counter()
    for item in document["in_network"]:
        code_type = item["billing_code_type"]
        for group in item["negotiated_rates"]:
            for price in group["negotiated_prices"]:
                basis = price["negotiated_type"]
                amount = price["negotiated_rate"]
                if basis in ("percentage", "per diem"):
                    counts[basis] += 1
                elif basis not in ("negotiated", "fee schedule"):
                    counts["unreviewed basis"] += 1
                elif amount <= 0:
                    counts["nonpositive"] += 1
                elif code_type == "RC":
                    counts["revenue code only"] += 1
                    rc[str(amount)] += 1
                elif code_type == "MS-DRG":
                    counts["DRG"] += 1
                else:
                    counts["other positive"] += 1
    require(counts and not counts["unreviewed basis"], "Recheck new terms")
    if counts["DRG"] or counts["other positive"]:
        status = "needs scope review"
    elif counts["revenue code only"]:
        status = "no service crosswalk"
    elif counts["nonpositive"]:
        status = "no positive service price"
    else:
        status = "percentage or per diem only"
    return {"status": status, "counts": dict(counts), "revenue_amount_counts": dict(rc)}


def read(db, sha):
    (filename,) = db.execute("select path from asset where sha=?", (sha,)).fetchone()
    path = Path(filename)
    require(
        path.resolve() == ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst"),
        "Unexpected archive path",
    )
    with zstd.open(path, "rb") as f:
        data = f.read(8_000_001)
    require(
        len(data) <= 8_000_000 and hashlib.sha256(data).hexdigest() == sha,
        "Archive drift",
    )
    return data


def review(db, sha, url):
    raw = read(db, sha)
    job = db.execute(
        "select status from job where stage='verify' and key=?", (sha,)
    ).fetchone()
    fetched = db.execute(
        "select max(at) from attempts where url=? and sha=?", (url, sha)
    ).fetchone()[0]
    result = {
        "sha": sha,
        "url": url,
        "retrieved_utc": datetime.fromtimestamp(fetched, UTC).isoformat(),
        "verification_job": job[0] if job else None,
    }
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError:
        decision = db.execute(
            "select decision from repair where sha=?", (sha,)
        ).fetchone()
        require(
            sha in MALFORMED and decision and decision[0] == "no qualifying price",
            "Unreviewed parse failure",
        )
        result.update(
            status="invalid JSON",
            category="unsupported format",
            repair_review=decision[0],
        )
        return result
    require(
        doc["last_updated_on"] == "2026-11-25"
        and doc["reporting_entity_name"] == "AmeriHealth Caritas Next, Florida",
        "Source scope drift",
    )
    result.update(classify(doc), category="insufficient matching evidence")
    if result["status"] == "needs scope review":
        require(job and job[0] == "done", "New positive service terms")
        result["scope_limit"] = reason(url.split("/")[-1])
    return result


def audit(db):
    prior = PRIOR.read_bytes()
    require(hashlib.sha256(prior).hexdigest() == PRIOR_SHA, "Review manifest drift")
    manifest = json.loads(prior)
    index = json.loads(read(db, TOC))
    plans = {
        p
        for (p,) in db.execute(
            "select distinct plan from evidence where plan between '67926FL' and '67926FM' and basis='exact'"
        )
    }
    require(len(plans) == 7, "Review issuer scope")
    links = {}
    for pos, row in enumerate(index["reporting_structure"]):
        if "in_network_files" not in row:
            continue
        on = {
            p["plan_id"]: p["plan_name"]
            for p in row["reporting_plans"]
            if p["plan_market_type"] == "Individual"
            and p["plan_id_type"] == "HIOS"
            and p["plan_name"].endswith(" On")
            and p["plan_id"] in plans
        }
        require(on.keys() == plans, "On exchange HIOS mismatch")
        for item in row["in_network_files"]:
            url = item["location"]
            (sha,) = [
                s
                for s, x in manifest["sources"].items()
                if x.get("toc") == TOC
                and x["url"] == url
                and x["position"] == pos
                and x["identities"] == on
            ]
            require(sha not in links, "Duplicate source")
            links[sha] = url
    for plan in plans:
        require(
            {
                s
                for (s,) in db.execute(
                    "select sha from evidence where plan=? and basis='exact'", (plan,)
                )
            }
            == links.keys(),
            "Evidence drift",
        )
    files = [review(db, s, url) for s, url in sorted(links.items())]
    unchecked = [x for x in files if not x["verification_job"]]
    require(
        len(files) == 59
        and len(unchecked) == 40
        and all(x["verification_job"] in (None, "done") for x in files),
        "Review job scope",
    )
    return {
        "issuer": "67926",
        "state": "FL",
        "index_sha": TOC,
        "index_url": manifest["sources"][TOC]["url"],
        "snapshot": index["last_updated_on"],
        "reviewed_utc": datetime.now(UTC).isoformat(),
        "plans": sorted(plans),
        "prior_sha": PRIOR_SHA,
        "directory_context": manifest["inputs"]["ACNEXT"],
        "files": files,
        "summary": {
            "distinct_files": len(files),
            "prior_verified_jobs": len(files) - len(unchecked),
            "residual_files": len(unchecked),
            "residual_status": dict(Counter(x["status"] for x in unchecked)),
            "residual_categories": dict(Counter(x["category"] for x in unchecked)),
            "new_links": 0,
        },
        "scope": "Historical index, seven exact HIOS. Excludes allowed amounts, title-only matches and unmatched plans. Directory observations are prior manual review, not re-read. Clinical and billing limitations apply to this snapshot only. Status is contextual, not a retrieval failure or a coverage change.",
    }


def run():
    with sqlite3.connect(f"file:{DEST}/inventory.sqlite?mode=ro", uri=True) as db:
        db.execute("pragma query_only=on")
        db.execute("begin")
        data = audit(db)
    raw = json.dumps(data, indent=2, sort_keys=True).encode()
    with reservation(1_000_000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="acnext-fl-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        (out / "review.json").write_bytes(raw)
    print(out, hashlib.sha256(raw).hexdigest(), data["summary"])


if __name__ == "__main__":
    run()
