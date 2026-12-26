"""Replay small state-library receipt logs without repeating their downloads."""

import json
from datetime import UTC, datetime

from scripts.marketplace_discovery import category, clean
from scripts.national_release import hashfile
from scripts.national_verify import require


def inventory(db, root):
    for pattern in (
        "ca2027-*/*.json",
        "pa-issuer-2027/*.json",
        "ga-access-*/requests.jsonl",
        "md2027/retrieval.jsonl",
        "il-compare-*/requests.jsonl",
        "co-anthem-*/attempts.jsonl",
        "il-oscar-*/requests.jsonl",
        "oh-antidote-*/receipts.jsonl",
        "ny-uhc-990/receipts.jsonl",
        "vt-family-*/requests.jsonl",
    ):
        for path in sorted(root.glob(pattern)):
            require(
                path.resolve() == path and path.stat().st_size < 2_000_000,
                "Unexpected receipt",
            )
            lines = (
                path.read_text().splitlines()
                if path.suffix == ".jsonl"
                else [path.read_text()]
            )
            for i, line in enumerate(lines):
                r = json.loads(line)
                stage = "premium source"
                if path.parent.name.startswith("co-anthem-"):
                    stage="hospital network"
                if path.parent.name.startswith("oh-antidote-"):
                    stage = "hospital source"
                    if r.get("range"):
                        stage = "hospital sample"
                        r["held"] = (
                            "insufficient matching evidence from partial response"
                        )
                if path.parent.name == "ny-uhc-990":
                    stage = "billing corroboration"
                    r["at"] = r["date"]
                    r["file"] = clean(r["url"]).split("/")[-1]
                    r["bytes"] = (path.parent / r["file"]).stat().st_size
                at = r.get("at", r.get("retrieved"))
                if isinstance(at, (int, float)):
                    at = datetime.fromtimestamp(at, UTC).isoformat()
                require(
                    datetime.fromisoformat(at).tzinfo is not None,
                    "Missing receipt timezone",
                )
                status = r.get("status", r.get("http"))
                detail = r.get("held") or r.get("failure") or r.get("detail") or ""
                reason = category(status, detail)
                url = clean(r["url"])
                sha = r.get("sha256", r.get("sha"))
                size = r.get("bytes", r.get("size"))
                key = str(path.relative_to(root)) + "#" + str(i)
                require(url and (reason or (status and sha)), "Incomplete receipt")
                if not reason:
                    filename = r.get("file", r.get("name"))
                    data = (
                        path.parent / filename
                        if filename
                        else path.with_suffix(
                            ".pdf" if path.parent.name == "pa-issuer-2027" else ""
                        )
                    )
                    require(
                        data.resolve() == data
                        and data.parent == path.parent
                        and data.stat().st_size == size
                        and hashfile(data) == sha,
                        "Library file changed",
                    )
                    db.execute("insert or ignore into source values(?,?)", (url, sha))
                row = (
                    "library",
                    key,
                    url,
                    stage,
                    at,
                    status,
                    reason,
                    detail[:180],
                    sha,
                    size,
                    r.get("seconds"),
                )
                db.execute(
                    "insert or ignore into attempts values(?,?,?,?,?,?,?,?,?,?,?)", row
                )
                stored = db.execute(
                    "select * from attempts where origin=? and seq=?", row[:2]
                ).fetchone()
                require(tuple(stored) == row, "Receipt changed")


def additional(db, root):
    """A prefix digest identifies a probe and cannot establish a complete file."""
    from pathlib import Path

    from scripts.marketplace_premium_libraries import SUPPLEMENTS
    from scripts.marketplace_uhc_memorial import INDEX
    from scripts.marketplace_uhc_memorial_verify import DIGEST

    for path in sorted(
        (root / "reports/national-discovery").glob("uhc-hpt-*/attempts.json")
    ):
        if hashfile(path) != INDEX:
            continue
        full = root / "raw/national-coverage/memorial-city" / INDEX
        require(hashfile(full / "source.csv") == DIGEST, "Hospital disclosure drift")
        records = json.loads(path.read_text()) + json.loads(
            (full / "attempts.json").read_text()
        )
        for r in records:
            url = clean(r["url"])
            prefix = r["prefix_sha256"]
            key = r["at"] + " " + url
            complete = r["status"] == 200 and str(r["bytes"]) == r["length"]
            sha = prefix if complete else None
            if complete:
                db.execute("insert or ignore into source values(?,?)", (url, sha))
            db.execute(
                "insert or ignore into attempts values(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "hospital review",
                    key,
                    url,
                    "hospital cash research",
                    r["at"],
                    r["status"],
                    r["failure"],
                    "" if complete else "prefix " + prefix,
                    sha,
                    r["bytes"],
                    None,
                ),
            )
    prior = db.execute(
        "select version from imported where name='supplements'"
    ).fetchone()
    for folder in json.loads(prior[0]) if prior else ():
        path = Path(folder) / "manifest.json"
        if SUPPLEMENTS[hashfile(path)][0] == "VT":
            for r in json.loads(path.read_text())["holds"]:
                url = clean(r["url"])
                db.execute(
                    "insert or ignore into attempts values(?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        "library",
                        r["checked"] + " " + url,
                        url,
                        "access policy",
                        r["checked"],
                        r["status"],
                        category(r["status"]),
                        r["impact"],
                        None,
                        None,
                        None,
                    ),
                )
