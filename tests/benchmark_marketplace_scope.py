"""Private metadata-only replay of the second insurer index size band.

Run PYTHONPATH=. python -B tests/benchmark_marketplace_scope.py. Results on
stdout are review candidates only. Service counts describe plan-level exposure
and never certify that a specific price depends on a flagged URL.
"""

import gzip
import hashlib
import io
import json
import re
import resource
import sqlite3
from collections import Counter, defaultdict
from compression import zstd
from contextlib import closing

from scripts.wa_storage import reservation

CHECKPOINT = "review-89aq2uat"
CAP = 9_553_255
DECODED = 64_000_000


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def indexes(db, root):
    files = []
    for (pin,) in db.execute(
        "select distinct sha from insurer_index where length(sha)=64 order by sha"
    ):
        if not re.fullmatch("[0-9a-f]{64}", pin):
            continue
        matches = list((root / "archive/blobs" / pin[:2]).glob(pin + ".*"))
        if len(matches) != 1:
            continue
        f = matches[0]
        st = f.stat()
        if 150_000 <= st.st_size < 1_000_000:
            if f.resolve() != f or not f.is_file() or st.st_dev != root.stat().st_dev:
                raise ValueError("Unsafe archive location")
            files.append((pin, f, st.st_size))
    if sum(n for _, _, n in files) > CAP:
        raise ValueError("Compressed byte allowance exceeded")
    return files


def payload(pin, path, size):
    # Single bounded read. Gzip addresses encoded bytes and zstd decoded bytes.
    with path.open("rb", buffering=0) as f:
        raw = f.read(size)
    if len(raw) != size or path.stat().st_size != size:
        raise ValueError("Input size drift")
    opener = {".zst": zstd.open, ".gz": gzip.open}.get(path.suffix)
    if not opener:
        raise ValueError("Unsupported container")
    with opener(io.BytesIO(raw), "rb") as stream:
        data = stream.read(DECODED + 1)
    if len(data) > DECODED:
        raise ValueError("Decoded size limit")
    if digest(data if path.suffix == ".zst" else raw) != pin:
        raise ValueError("Archive checksum mismatch")
    return json.loads(data)


def scopes(doc, plans):
    result = defaultdict(lambda: defaultdict(set))
    ignored = Counter()
    for item in doc["reporting_structure"]:
        matches = set()
        for row in item["reporting_plans"]:
            p = row.get("plan_id")
            if not isinstance(p, str) or p[:14] not in plans:
                continue
            if not re.fullmatch(r"[0-9]{5}[A-Z]{2}[0-9]{7}(?:-?[0-9]{2})?", p):
                ignored["malformed"] += 1
                continue
            if str(row.get("plan_id_type")).strip().casefold() != "hios":
                ignored["non_hios"] += 1
                continue
            market = str(row.get("plan_market_type") or "missing").strip().casefold()
            matches.add((p[:14], market, p[14:].lstrip("-") or "base"))
        if matches:
            links = {
                digest(f["location"].encode())
                for f in item.get("in_network_files") or []
                if isinstance(f.get("location"), str) and f["location"]
            }
            if links:
                for pid, market, suffix in matches:
                    result[pid][market, suffix].update(links)
    return result, ignored


def classify(groups):
    individual = {v: s for (m, v), s in groups.items() if m == "individual"}
    group = {v: s for (m, v), s in groups.items() if m == "group"}
    standard = individual.get("base", set()) | individual.get("01", set())
    other = set().union(*groups.values()) - standard
    if not individual:
        reason = (
            "group only"
            if all(m == "group" for m, _ in groups)
            else "unresolved market"
        )
    elif not standard:
        reason = "group 01, no standard individual" if "01" in group else "variant only"
    elif other:
        reason = "additional URLs outside standard"
    elif group:
        reason = "shared group and individual"
    elif any(m != "individual" for m, _ in groups):
        reason = "unrecognized market alongside individual"
    else:
        reason = "standard individual"
    return reason, other


def screen(db, root):
    targets = {
        p: (count, services, direct)
        for p, count, services, direct in db.execute(
            """select plan,count(*),sum(current_services),sum(direct)
        from current_basket group by plan"""
        )
    }
    files = indexes(db, root)
    entries = {}
    found = set()
    flagged = set()
    exact = set()
    for pin, path, size in files:
        entry = entries[pin] = {"bytes": size}
        try:
            doc = payload(pin, path, size)
            try:
                rows, ignored = scopes(doc, targets)
                entry.update(date=doc.get("last_updated_on"), ignored=ignored)
            finally:
                del doc
        except (
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            OSError,
            EOFError,
            zstd.ZstdError,
            MemoryError,
        ) as exc:
            entry.update(skipped=type(exc).__name__, reason=str(exc)[:90])
            continue
        found.update(rows)
        summary = defaultdict(list)
        for pid, groups in rows.items():
            reason, other = classify(groups)
            if reason == "standard individual":
                continue
            flagged.add(pid)
            routes = defaultdict(set)
            if other:
                for url, sha, basis in db.execute(
                    """select s.url,e.sha,e.basis from evidence e join source s using(sha)
                        where e.plan=?""",
                    (pid,),
                ):
                    if digest(url.encode()) in other:
                        routes[basis].add(sha)
            if routes.get("exact"):
                exact.add(pid)
            count, services, direct = targets[pid]
            labels = tuple(sorted(f"{m}:{v}" for m, v in groups))
            summary[pid[:7], reason, labels].append(
                (
                    pid,
                    count,
                    services,
                    direct,
                    len(other),
                    {k: sorted(v) for k, v in routes.items()},
                )
            )
        entry["matched"] = len(rows)
        entry["alerts"] = []
        for (issuer, reason, labels), records in sorted(summary.items()):

            def total(i, records=records):
                return sum(r[i] for r in records)

            entry["alerts"].append(
                {
                    "issuer": issuer,
                    "reason": reason,
                    "labels": labels,
                    "listings": total(1),
                    "services": total(2),
                    "direct": total(3),
                    "outside_links": total(4),
                    "plans": [r[0] for r in records],
                    "linked_sources": {r[0]: r[5] for r in records if r[5]},
                }
            )

    def counts(plans):
        return {
            "plans": len(plans),
            "listings": sum(targets[p][0] for p in plans),
            "current_services": sum(targets[p][1] for p in plans),
            "direct": sum(targets[p][2] for p in plans),
        }

    return {
        "checkpoint": CHECKPOINT,
        "compressed_bytes": sum(n for _, _, n in files),
        "indexes": len(files),
        "parsed": sum("matched" in v for v in entries.values()),
        "matched": counts(found),
        "flags": counts(flagged),
        "flagged_exact_route": counts(exact),
        "coverage_credit": 0,
        "entries": entries,
    }


def main():
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    resource.setrlimit(
        resource.RLIMIT_AS,
        (min(1_000_000_000, soft) if soft >= 0 else 1_000_000_000, hard),
    )
    with reservation(0) as root:
        path = root / "staging/national-coverage" / CHECKPOINT / "inventory.sqlite"
        if (
            path.resolve(strict=True) != path
            or path.stat().st_dev != root.stat().st_dev
        ):
            raise ValueError("Unexpected checkpoint location")
        for suffix in ("-wal", "-journal"):
            f = path.with_name(path.name + suffix)
            if f.exists() and f.stat().st_size:
                raise ValueError("Uncheckpointed inventory")
        with closing(
            sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
        ) as db:
            db.execute("pragma query_only=on")
            db.execute("pragma threads=0")
            db.execute("pragma temp_store=memory")
            return screen(db, root)


if __name__ == "__main__":
    print(json.dumps(main(), sort_keys=True))
