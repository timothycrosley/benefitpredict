"""Rank unresolved medical evidence separately from transport diagnostics."""

import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import UTC, datetime

from scripts.marketplace_coordination import SHARED
from scripts.marketplace_discovery import DEST, REVIEW
from scripts.marketplace_resume import checkpoint
from scripts.marketplace_review_receipt import append
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

ACTIONS = {
    "portal": "Review already retained issuer-specific disclosures",
    "specialty portal": "Seek an independently attributed medical schedule",
    "vision": "Keep separate from medical work",
    "dental": "Exclude dental",
    "BCBS historical": "Look for a current authorized publisher source",
    "access restriction": "Do not retry denied resources. Seek a separate permitted source",
    "unsupported format": "Check retained content and publisher metadata",
    "missing file": "Look for an updated index",
    "insufficient matching evidence": "Verify plan and provider scope",
    "HTTP status": "Inspect publisher status and canonical locations",
    "DNS failure": "Verify the publisher hostname",
    "TLS failure": "Check the official URL and certificate without disabling verification",
    "timeout": "Review response size and retry limits",
    "transport error": "Diagnose incomplete reads and local file handles",
}
NONMEDICAL = {"vision", "dental", "BCBS historical", "portal", "specialty portal"}


def measure(db):
    # Preserve the original failure reason. A reviewed HTML login or denial is
    # not a file parser opportunity. Never turn this report into a retry list.
    groups = defaultdict(set)
    reasons = defaultdict(set)
    endpoints = {}
    links = defaultdict(set)
    for url, reason, stamp, category, denied in db.execute("""
        select f.url, f.reason, f.at, c.category, d.url is not null
        from failure f left join classification c using(url)
        left join (select distinct url from attempts where reason='access restriction') d using(url)
    """):
        bucket = (
            category
            if category in NONMEDICAL
            else (
                "access restriction"
                if denied or category == "access restriction"
                else reason
            )
        )
        require(bucket in ACTIONS and url not in endpoints, "Unclassified endpoint")
        endpoints[url] = bucket
        reasons[bucket].add(reason)
        if isinstance(stamp, str):
            stamp = (
                datetime.fromisoformat(stamp).astimezone(UTC).timestamp()
                if "T" in stamp
                else datetime.fromisoformat(stamp).replace(tzinfo=UTC).timestamp()
            )
        groups[bucket].add(stamp)
    for plan, url in db.execute(
        "select distinct plan,url from routes join failure using(url)"
    ):
        links[plan].add(endpoints[url])
    seen = defaultdict(set)
    empty = defaultdict(set)
    weights = {}
    for state, plan, pid, county, priced, weight in db.execute("""
        select state,plan,canonical_plan,county,current_services,weight from current_basket
    """):
        # A changed ID must have its own disclosure route, even if a prior
        # product shares a title. Never expand the old ID to the new counties.
        key = state, pid, county
        for bucket in links.get(pid, ()):
            for label in [bucket] + ([] if bucket in NONMEDICAL else ["medical_union"]):
                seen[label].add(key)
                if not priced:
                    empty[label].add(key)
                    weights[key] = weight or 0

    def totals(label):
        return {
            "plans": len({k[:2] for k in seen[label]}),
            "listings": len(seen[label]),
            "empty": len(empty[label]),
            "empty_proxy": round(sum(weights[k] for k in sorted(empty[label])), 2),
        }

    rows = []
    for bucket in sorted(groups):
        stamps = groups[bucket] - {None}
        rows.append(
            dict(
                category=bucket,
                original_reasons=sorted(reasons[bucket]),
                endpoints=sum(v == bucket for v in endpoints.values()),
                latest_attempt_date_utc=datetime.fromtimestamp(max(stamps), UTC)
                .date()
                .isoformat()
                if stamps
                else None,
                has_undated_attempt=None in groups[bucket],
                medical_source=bucket not in NONMEDICAL,
                action=ACTIONS[bucket],
                **totals(bucket),
            )
        )
    return {
        "scope": "Potential exposure only. Categories overlap. Medical union deduplicates canonical plan and county. Only empty listings contribute proxy weight.",
        "medical_union": totals("medical_union"),
        "categories": sorted(
            rows,
            key=lambda r: (not r["medical_source"], -r["empty_proxy"], r["category"]),
        ),
    }


def build():
    require(REVIEW, "Private review required")
    with (
        reservation(2_000_000),
        closing(
            sqlite3.connect((DEST / "inventory.sqlite").as_uri() + "?mode=ro", uri=True)
        ) as db,
    ):
        db.execute("pragma temp_store=memory")
        db.execute("begin")
        progress, _ = checkpoint(db, DEST)
        score = DEST / "integration/scorecard.json"
        require(
            json.loads(score.read_bytes())["current_basket"]
            == progress["current_basket"],
            "Wrong coverage report",
        )
        payload = measure(db)
        payload.update(checkpoint=progress["generated_at"], score_sha=hashfile(score))
        return append(data_directory(SHARED / "integration/exposure"), REVIEW, payload)


if __name__ == "__main__":
    print(build())
