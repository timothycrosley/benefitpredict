"""Bounded retained-file review. Counts are leads only."""

import gzip
import hashlib
import io
import json
import sqlite3
import sys
import tempfile
import time
from collections import Counter
from compression import zstd
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

import ijson

from scripts.marketplace_basket import basket
from scripts.marketplace_benchmark_check import snapshot
from scripts.wa_storage import data_directory, reservation

CAP = 16_000_000
CODES = {r[0] for r in basket()}


# Last validation hit the default ceiling on exactly two assets. Keep the
# larger streaming allowance scoped to those assets and pin their decoded bytes.
EXPANDED = {
    "741e6cecddd5938fd54d2705aee923833d00ec8677f10964660209eba8d3039f": "c2b3db3d4b772a616f487353acd365d2f954b848b33279dea1906fd33645fd7e",
    "4db3010a38c85cfbee4f426b59948930cf3c7baeedcf8a57d07ce1dc6ab08208": "4db3010a38c85cfbee4f426b59948930cf3c7baeedcf8a57d07ce1dc6ab08208",
}


class Reader:
    """Hash the decompressed stream once, with an exclusive byte ceiling."""

    def __init__(self, stream, limit):
        self.stream = stream
        self.limit = limit
        self.size = 0
        self.digest = hashlib.sha256()

    def read(self, n=-1):
        remaining = self.limit - self.size
        if not remaining:
            raise ValueError("decoded cap")
        data = self.stream.read(min(n, remaining) if n >= 0 else remaining)
        self.size += len(data)
        self.digest.update(data)
        return data


def normalize_code(item):
    code = str(item.get("billing_code"))
    system = item.get("billing_code_type")
    if system == "MS-DRG":
        if code.isascii() and code.isdigit() and len(code) <= 3:
            code = "MS-DRG-" + code.zfill(3)
        if not code.startswith("MS-DRG-"):
            return None
    elif system not in ("CPT", "HCPCS") or code.startswith("MS-DRG-"):
        return None
    return code if code in CODES else None


def analyze(reader):
    refs = set()
    metadata = {}

    def events():
        # References can follow the rate array. Resolve links only after EOF.
        for prefix, event, value in ijson.parse(reader):
            if prefix == "provider_references.item.provider_group_id" and event in (
                "string",
                "number",
            ):
                refs.add(value)
            elif (
                prefix in ("reporting_entity_name", "last_updated_on", "version")
                and event == "string"
            ):
                metadata[prefix] = value[:160]
            elif prefix == "in_network" and event == "start_array":
                metadata["array_present"] = True
            yield prefix, event, value

    terms = Counter()
    settings = Counter()
    flat_values = set()
    nonpositive = 0
    matched = set()
    codes = set()
    linked = set()
    pending = {}
    for item in ijson.items(events(), "in_network.item"):
        code = normalize_code(item)
        if not code:
            continue
        matched.add(code)
        for rate in item["negotiated_rates"]:
            for price in rate["negotiated_prices"]:
                kind = str(price.get("negotiated_type")).lower()
                terms[kind] += 1
                amount = price.get("negotiated_rate")
                if kind == "ffs":
                    # FFS describes a payment arrangement. A flat number under
                    # this nonstandard price type has no verified dollar unit.
                    settings[str(price.get("setting"))] += 1
                    if len(flat_values) < 2:
                        flat_values.add(str(amount))
                if kind not in ("negotiated", "fee schedule") or type(amount) not in (
                    int,
                    Decimal,
                ):
                    continue
                if amount <= 0:
                    nonpositive += 1
                if Decimal("0.2") <= amount < 100_000_000:
                    codes.add(code)
                    if rate.get("provider_groups"):
                        linked.add(code)
                    else:
                        pending.setdefault(code, set()).update(
                            rate.get("provider_references", [])
                        )
    if not metadata.pop("array_present", False):
        raise ValueError("missing in_network array")
    linked.update(c for c, ids in pending.items() if not ids.isdisjoint(refs))
    reason = (
        "review linked terms"
        if linked
        else "unresolved providers"
        if codes
        else "ambiguous ffs price type"
        if settings
        else "no positive in-scope terms"
        if terms
        else "no basket terms with selected types"
    )
    if settings:
        metadata.update(
            ffs_settings=settings,
            ffs_single_literal=next(iter(flat_values))
            if len(flat_values) == 1
            else None,
            hold="FFS describes a payment arrangement. Dollar units unverified for negotiated_type=ffs.",
        )
    return {
        **metadata,
        "reason": reason,
        "term_counts": terms,
        "nonpositive_dollars": nonpositive,
        "basket_codes_present": len(matched),
        "codes": sorted(codes),
        "potentially_linked": sorted(linked),
    }


def check(row):
    sha, filename, size, weight = row
    p = Path(filename)
    result = {"sha": sha, "priority": weight, "verified_gain": 0}
    try:
        if not 0 < size <= 10_000_000 or p.stat().st_size != size:
            raise ValueError("size drift")
        with p.open("rb") as source:
            raw = source.read(size)
        if len(raw) != size:
            raise ValueError("short read")
        if p.suffix != ".zst" and hashlib.sha256(raw).hexdigest() != sha:
            raise ValueError("checksum mismatch")
        with ExitStack() as stack:
            data = io.BytesIO(raw)
            if p.suffix == ".zst":
                stream = stack.enter_context(zstd.open(data, "rb"))
            elif p.suffix == ".gz":
                stream = stack.enter_context(gzip.open(data, "rb"))
            elif p.suffix == ".zip":
                archive = stack.enter_context(ZipFile(data))
                names = [n for n in archive.infolist() if not n.is_dir()]
                if len(names) != 1 or names[0].flag_bits & 1:
                    raise ValueError("archive scope")
                stream = stack.enter_context(archive.open(names[0]))
            else:
                raise ValueError("format")
            reader = Reader(stream, 128_000_000 if sha in EXPANDED else CAP + 1)
            report = analyze(reader)
            if reader.read(1):
                raise ValueError("incomplete scan")
            decoded = reader.digest.hexdigest()
            if (p.suffix == ".zst" and decoded != sha) or (
                sha in EXPANDED and decoded != EXPANDED[sha]
            ):
                raise ValueError("decoded checksum mismatch")
        result.update(report, decoded_sha=decoded, decoded_bytes=reader.size)
    except Exception as exc:  # noqa: BLE001 - isolate malformed sources and retain failures
        result.update(
            reason="held",
            error=str(exc)[:80] if type(exc) is ValueError else type(exc).__name__,
        )
    return result


def run(folder):
    with reservation(20_000_000) as root:
        if (
            folder.parent != root / "staging/national-coverage"
            or folder.resolve() != folder
        ):
            raise ValueError("private checkpoint required")
        started = time.perf_counter()
        if (folder / "inventory.sqlite").resolve() != folder / "inventory.sqlite":
            raise ValueError("Unexpected inventory link")
        uri, stamp = snapshot(folder)
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.execute("pragma temp_store=memory")
            db.execute("pragma query_only=on")
            rows = db.execute(
                """select sha,path,bytes,expected from triage_probe join asset using(sha) join opportunity using(sha) where pattern='needs_deep_scan' and expected>0 order by expected desc,sha"""
            ).fetchall()
        if sum(r[2] for r in rows) > 10_000_000 or any(
            Path(r[1]).resolve() != Path(r[1])
            or root not in Path(r[1]).parents
            or not Path(r[1]).is_file()
            or Path(r[1]).stat().st_dev != root.stat().st_dev
            for r in rows
        ):
            raise ValueError("outside bounded pilot")
        # Large inputs run individually, outside the normal worker pool.
        with ThreadPoolExecutor(max_workers=4) as pool:
            regular = {
                r["sha"]: r
                for r in pool.map(check, [r for r in rows if r[0] not in EXPANDED])
            }
        results = [check(r) if r[0] in EXPANDED else regular[r[0]] for r in rows]
        if snapshot(folder)[1] != stamp:
            raise ValueError("checkpoint drift")
        out = Path(
            tempfile.mkdtemp(
                dir=data_directory(root / "reports/national-coordination/integration"),
                prefix="deep-review-",
            )
        )
        counts = Counter(r.get("error", r["reason"]) for r in results)
        (out / "review.json").write_text(
            json.dumps(
                {
                    "checkpoint": folder.name,
                    "counts": counts,
                    "results": results,
                    "seconds": time.perf_counter() - started,
                    "compressed_bytes": sum(r[2] for r in rows),
                    "decoded_verified_bytes": sum(
                        r.get("decoded_bytes", 0) for r in results
                    ),
                },
                indent=2,
            )
        )
        print(out, counts)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
