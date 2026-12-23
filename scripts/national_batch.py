"""Offline, resumable normalization of audited national medical price inputs."""

import csv
import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from collections import Counter, defaultdict
from compression import zstd
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from functools import lru_cache
from itertools import takewhile
from pathlib import Path

import ijson

from benefitpredict.rate_ingest import ingest
from benefitpredict.rate_inputs import load_rosters
from scripts.national_repair import (
    CONFLICTS,
    HAWAII,
    MODA_ID,
    NORTHWEST,
    SHORT_ROSTER,
    repair_caresource,
    repair_moda,
    repair_northwest,
)
from scripts.wa_storage import ROOT, data_directory, remaining, reservation

OUT = ROOT / "normalized/national-20261220"
BINARY = Path("ingest/target/release/benefitpredict-ingest").resolve()
# December Southern California commercial file documented in national_kaiser.
# Never apply a blanket decoding fallback to other sources.
KAISER_SC = "5b76d1ef4b17ec11649e7c9725ac120b2dd591c325d6db8256494e9a61c4d269"
SANTA_CLARA = {
    "60b1edfc80e80d5b5a530b58b10525618d95bcb59e95b421159376288e3c99a6",
    "6f5b5af02ce4101617aee0151f725243707b0d37037d43a9c7c255c7119b14df",
    "8490e205945fe5a6026d42bdfc3e7f6e7e79118641592b45cf04f528147b46c3",
    "91a7c4fc4a4a7dbf340be26aabe631b73e37a410b2a7d34d2a2920b8ebc51984",
    "cd90c4a5417b455411b13fa8349aba39d1722bf619ab0b0f6a25efaccc0278a4",
}


def read(name):
    with open("build/" + name + ".csv", newline="") as f:
        yield from csv.DictReader(f)


def queue():
    weights = Counter()
    state_weights = Counter()
    for r in read("parity20/filings-2027"):
        n = int(r["projected_member_months"])
        weights[r["hios_id"]] += n
        state_weights[r["state"]] += n
    sources = defaultdict(lambda: defaultdict(set))
    for plan, row in json.loads(
        Path("build/pricecheck19/meta.json").read_bytes()
    ).items():
        for digest in row[6]:
            sources[row[0]][digest].add(plan)
    valid = {
        r["sha256"]
        for r in read("expansion/verified-sources")
        if r["verified"] == "True"
    }
    for r in read("expansion/route-files"):
        if r["sha256"] in valid:
            plan = r["hios_id"]
            sources[plan[5:7]][r["sha256"]].add(plan)
    repaired = {
        r["sha256"]
        for r in read("repair19/repairs")
        if r["decision"] == "price verified"
    }
    rates = {}
    for table in ("pricecheck19/rates", "expansion/source-files"):
        for r in read(table):
            if r["finding"] == "price found" or r["sha256"] in repaired:
                rates[r["sha256"]] = r
    seen = set()
    for state, _ in state_weights.most_common():
        files = sources[state]

        def priority(h, files=files):
            return -sum(weights[i] for i in files[h]), h

        for h in sorted(files.keys() & rates.keys() - seen, key=priority):
            seen.add(h)
            yield state, h, Path(rates[h]["path"]), int(rates[h]["stored_bytes"])


@lru_cache
def rosters():
    return load_rosters("build/repair19/rosters.json")


def process(job):
    state, digest, path, size = job
    dest = OUT / digest
    if (dest / "meta.json").is_file():
        return state, digest, "cached"
    try:
        if path.stat().st_size != size:
            raise ValueError("Size mismatch")
        with (zstd.open if path.suffix == ".zst" else open)(path, "rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError("Checksum mismatch")
        if digest in CONFLICTS:
            with tempfile.TemporaryDirectory(dir=OUT) as temp:
                converted = Path(temp) / "filtered.zip"
                repair_caresource(path, converted, digest)
                meta = ingest(converted, dest, BINARY, rosters=rosters())
        elif digest in MODA_ID or digest == HAWAII:
            with tempfile.TemporaryDirectory(dir=OUT) as temp:
                converted = Path(temp) / "converted.json.zst"
                repair_moda(path, converted)
                optimized = os.environ.get("BP_STANDARD_READER")
                meta = ingest(
                    converted,
                    dest,
                    optimized or BINARY,
                    rosters=rosters(),
                    standard=bool(optimized),
                )
        elif digest in {NORTHWEST, SHORT_ROSTER}:
            with tempfile.TemporaryDirectory(dir=OUT) as temp:
                converted = Path(temp) / "converted.json.gz"
                repair_northwest(path, converted, digest)
                optimized = os.environ.get("BP_STANDARD_READER")
                meta = ingest(
                    converted,
                    dest,
                    optimized or BINARY,
                    rosters=rosters(),
                    standard=bool(optimized),
                )
        elif digest in SANTA_CLARA:
            # All 106 invalid bytes are Windows en dashes in description text.
            # This digest also contains valid UTF-8. Preserve those sequences.
            with tempfile.TemporaryDirectory(dir=OUT) as temp:
                converted = Path(temp) / "converted.json"
                count = 0
                with zstd.open(path, "rb") as src, converted.open("wb") as out:
                    while block := src.read(1 << 20):
                        count += block.count(b"\x96")
                        out.write(block.replace(b"\x96", "–".encode()))
                if count != 106:
                    raise ValueError("Unexpected Santa Clara encoding")
                meta = ingest(converted, dest, BINARY, rosters=rosters())
        elif digest == KAISER_SC:
            with tempfile.TemporaryDirectory(dir=OUT) as temp:
                converted = Path(temp) / "converted.json"
                with zipfile.ZipFile(path) as archive, converted.open("wb") as out:
                    (member,) = archive.infolist()
                    with archive.open(member) as src:
                        while block := src.read(1 << 20):
                            out.write(block.decode("cp1252").encode("utf8"))
                meta = ingest(converted, dest, BINARY, rosters=rosters())
        else:
            optimized = os.environ.get("BP_STANDARD_READER")
            try:
                meta = ingest(
                    path,
                    dest,
                    optimized or BINARY,
                    rosters=rosters(),
                    standard=bool(optimized),
                )
            except ijson.IncompleteJSONError as exc:
                if "integer overflow" not in str(exc):
                    raise
                meta = ingest(path, dest, BINARY, rosters=rosters(), unsigned_ids=True)
        return state, digest, meta["rate_rows"]
    except Exception as exc:  # noqa: BLE001 - quarantine failures per disclosure
        return state, digest, type(exc).__name__, str(exc)[:250]


def rolling(pool, jobs, workers):
    """Dispatch in priority order, allowing a slow disclosure to finish independently."""
    pending = {}
    waiting = list(jobs)
    while waiting or pending:
        while waiting and len(pending) < workers:
            # If the next file cannot fit, use spare slots within this state.
            # Reconsider the highest priority file on every completion.
            used = sum(pending.values())
            state = waiting[0][0]
            candidates = takewhile(lambda row, state=state: row[0] == state, waiting)
            for index, job in enumerate(candidates):
                estimate = 1_000_000_000 + 16 * job[3]
                if estimate > 480_000_000_000:
                    raise ValueError("Input exceeds the normalization reservation")
                if used + estimate <= 480_000_000_000:
                    break
            else:
                break
            remaining(
                shutil.disk_usage(ROOT).free,
                20_000_000_000,
                used,
                estimate,
            )
            pending[pool.submit(process, job)] = estimate
            waiting.pop(index)
        done, _ = wait(pending, return_when=FIRST_COMPLETED)
        for future in done:
            del pending[future]
            yield future.result()


def main():
    jobs = list(queue())
    workers = min(16, os.cpu_count() or 1)
    print(len(jobs), sum(j[3] for j in jobs), flush=True)
    with reservation(500_000_000_000), ProcessPoolExecutor(workers) as pool:
        data_directory(OUT)
        if os.environ.get("BP_STANDARD_READER"):
            binary = Path(os.environ["BP_STANDARD_READER"])
            if not binary.is_file() or not os.access(binary, os.X_OK):
                raise FileNotFoundError(binary)
        with (OUT / "progress.jsonl").open("a") as log:
            for result in rolling(pool, jobs, workers):
                print(json.dumps(result), file=log, flush=True)
                print(*result, flush=True)


if __name__ == "__main__":
    main()
