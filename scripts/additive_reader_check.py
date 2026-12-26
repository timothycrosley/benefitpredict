"""Replay every supplemental candidate row through a clean, offline wheel.

Run python -m scripts.additive_reader_check ROOT CANDIDATE_SHA WHEEL.
Only the JSON report goes to stdout. No installation into the working environment.
"""

import gzip
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from collections import Counter
from decimal import Decimal
from operator import itemgetter
from pathlib import Path

METHODS = {
    "participation.parquet": "historical_prices",
    "listings.parquet": "additional_listings",
    "supplement.parquet": "additional_details",
}


def digest(p):
    with p.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def require(test, context):
    if not test:
        raise ValueError(context)


def replay(db, market, path):
    """Compare all persisted fields in file order, including duplicate terms."""
    query = getattr(market, METHODS[path.name])
    cursor = db.execute(
        "select * from read_parquet(?,hive_partitioning=false)", [str(path)]
    )
    cols = [c[0] for c in cursor.description]
    fields = itemgetter(*cols)
    rows = query()
    stats = Counter()
    first = None
    while batch := cursor.fetchmany(512):
        for original in batch:
            row = next(rows, None)
            if row is None or fields(row) != original or row["state"] != market.state:
                raise ValueError(f"Reader mismatch {path.name} at row {stats['rows']}")
            if first is None:
                first = row
            stats["rows"] += 1
            if path.name == "participation.parquet":
                expected = {"plan": "direct plan", "product": "inferred product"}[
                    row["disclosure_level"]
                ]
                if (
                    row["time_scope"] != "historical"
                    or row["participation_confirmed"] is not False
                    or row["patient_estimate"] is not False
                    or row["evidence"] != expected
                    or row["usd"] != Decimal(row["cents"]).scaleb(-2)
                ):
                    raise ValueError("Changed price scope")
                stats[expected] += 1
            elif path.name == "listings.parquet":
                require(row["details"] == json.loads(row["plan_json"]), "Plan decoding")
            else:
                require(
                    row["record"] == json.loads(row["record_json"]),
                    "Supplement decoding",
                )
                stats[row["kind"]] += 1
    require(next(rows, None) is None, "Extra reader row")
    if first is not None:
        filters = {
            k: first[k]
            for k in ("county", "plan_id", "year", "code", "kind")
            if k in first
        }
        where = " and ".join(f"{c}=?" for c in filters)
        expected = db.execute(
            "select * from read_parquet(?,hive_partitioning=false) where " + where,
            [str(path), *filters.values()],
        ).fetchall()
        require(
            expected and [fields(r) for r in query(**filters)] == expected,
            "Keyed lookup mismatch",
        )
        stats["keyed_rows"] = len(expected)
    return stats


def verify_ny(root, manifest, market):
    """Check the 2027 MVP expansion against the corresponding public-format files."""
    plan_id = "56184NY0220002"
    labels = {
        "Individual",
        "Couple",
        "Subscriber and one dependent",
        "Subscriber and two dependents",
        "Subscriber and three or more dependents",
        "Couple and one dependent",
        "Couple and two dependents",
        "Couple and three or more dependents",
    }
    base = {p["county"] for p in market.plans(year=2027, plan_id=plan_id)}
    found = set()
    prefix = f"r2/releases/{manifest['version']}/catalog/NY/"
    for key, receipt in manifest["added_files"].items():
        if not key.startswith(prefix):
            continue
        county = key.removeprefix(prefix).removesuffix(".json.gz")
        require(
            len(county) == 5 and county.isdigit() and county.startswith("36"),
            "Invalid NY key",
        )
        block = root / key
        require(receipt == [block.stat().st_size, digest(block)], "NY web drift")
        doc = json.loads(gzip.decompress(block.read_bytes()))
        (row,) = market.additional_listings(county, year=2027, plan_id=plan_id)
        require(
            doc
            == {
                "county": county,
                "state": "NY",
                "year": 2027,
                "plans": [row["details"]],
            },
            "NY plan payload mismatch",
        )
        require(
            row["county"] == county
            and row["plan_id"] == plan_id
            and row["year"] == 2027
            and row["details"]["plan_id"] == plan_id
            and row["metal"] == "Catastrophic",
            "NY plan identity mismatch",
        )
        for payload in (row["details"], doc["plans"][0]):
            monthly = payload["premium"]["monthly_cents"]
            require(
                monthly.keys() == labels
                and all(type(v) is int and v > 0 for v in monthly.values()),
                "NY household premiums require eight positive integer amounts",
            )
        require(county not in found and county not in base, "NY listing overlap")
        found.add(county)
    require(len(found) == 40 and len(base) == 5, "NY coverage drift")
    return {
        "legacy_counties": len(base),
        "keyed_counties": len(found),
        "household_cents_checked": len(found) * len(labels),
    }


def verify(root, pin, whl, installation):
    import duckdb

    import benefitpredict as bp

    require(
        Path(bp.__file__).resolve().parent == installation.resolve() / "benefitpredict",
        "Wrong package",
    )
    path = root / "candidate.json"
    require(digest(path) == pin, "Candidate digest")
    manifest = json.loads(path.read_bytes())
    files = {
        k: v for k, v in manifest["added_files"].items() if k.startswith("library/")
    }
    seen = set()
    totals = Counter()
    states = {}
    start = time.monotonic()
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "180MB",
            "max_temp_directory_size": "0B",
            "preserve_insertion_order": True,
        }
    ) as db:
        for state in bp.STATES:
            folder = root / "library" / state
            market = bp.Dataset(folder)
            sidecar = folder / "additions.json"
            declared = {}
            if sidecar.exists():
                key = sidecar.relative_to(root).as_posix()
                require(
                    files[key] == [sidecar.stat().st_size, digest(sidecar)],
                    "Sidecar drift",
                )
                seen.add(key)
                declared = json.loads(sidecar.read_bytes())["sha256"]
            for name, method in METHODS.items():
                path = folder / name
                if name not in declared:
                    require(
                        not path.exists() and not list(getattr(market, method)()),
                        "Undeclared results",
                    )
                    continue
                key = path.relative_to(root).as_posix()
                require(
                    files[key] == [path.stat().st_size, digest(path)]
                    and files[key][1] == declared[name],
                    "Parquet drift",
                )
                seen.add(key)
                stats = replay(db, market, path)
                states.setdefault(state, {})[method] = stats
                totals[method] += stats["rows"]
            print(
                state, round(time.monotonic() - start, 2), file=sys.stderr, flush=True
            )
    require(files and seen == files.keys(), "Missing release tables")
    ny = None
    if "library/NY/listings.parquet" in files:
        ny = verify_ny(root, manifest, bp.Dataset(root / "library" / "NY"))

    print(
        json.dumps(
            {
                "candidate_sha256": pin,
                "wheel_sha256": digest(whl),
                "script_sha256": digest(Path(__file__)),
                "python": sys.version,
                "duckdb": duckdb.__version__,
                "reader": bp.__version__,
                "states": states,
                "ny_mvp": ny,
                "elapsed_seconds": time.monotonic() - start,
                "rows": totals,
                "market_count": len(bp.STATES),
                "scope": "Every supplemental field, multiplicity and ordering plus first exact-key lookup per nonempty table. No baseline parity or pricing eligibility claim.",
            },
            indent=2,
        )
    )


def main(script=Path(__file__)):
    if len(sys.argv) != 4:
        raise SystemExit("Expected ROOT CANDIDATE_SHA WHEEL")
    import duckdb

    build = Path(__file__).resolve().parents[1] / "build"
    build.mkdir(exist_ok=True)
    wheel = Path(sys.argv[3]).resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=build, prefix="reader-check-") as work:
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--no-cache",
                "--no-index",
                "--offline",
                "--no-deps",
                "--python",
                sys.executable,
                "--target",
                work,
                str(wheel),
            ],
            check=True,
            stdout=sys.stderr,
        )
        subprocess.run(
            [
                sys.executable,
                "-IBS",
                str(script.resolve()),
                "--installed",
                work,
                str(Path(duckdb.__file__).resolve().parents[1]),
                *sys.argv[1:],
            ],
            check=True,
        )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--installed"]:
        sys.path[:0] = sys.argv[2:4]
        verify(Path(sys.argv[4]), sys.argv[5], Path(sys.argv[6]), Path(sys.argv[2]))
    else:
        main()
