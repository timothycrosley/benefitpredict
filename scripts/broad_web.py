"""Make immutable, independently hashed price blocks from approved state Parquet."""

import argparse
import gzip
import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from scripts.broad_release import scanner
from scripts.national_breadth import STAGE, baseline, previous
from scripts.national_catalog import encode
from scripts.national_publish import CARD
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_groups import ANCHORS, FAMILIES, SUB
from scripts.wa_scan import BILLING
from scripts.wa_storage import data_directory, reservation

WEB = STAGE.parent / "public"
BLOCK_ROWS = 40000
BLOCK_CODES = 512


def label(code, role):
    if code.startswith("MS-DRG-"):
        return "Inpatient hospital stay"
    if code in ANCHORS:
        return ANCHORS[code]
    if code[0].isalpha():
        return {
            "A": "Medical supplies or transport",
            "B": "Feeding supplies",
            "C": "Hospital outpatient care",
            "E": "Home medical equipment",
            "J": "Medication administered by a provider",
            "K": "Medical equipment and supplies",
            "L": "Braces and artificial limbs",
            "V": "Vision or hearing care",
        }.get(code[0], "Medical supplies and services")
    if code.endswith("U"):
        return "Advanced lab testing"
    return SUB.get(
        int(code[:2]), FAMILIES.get(role.removesuffix("-care"), "Medical care")
    )


def store(path, body):
    payload = gzip.compress(body, compresslevel=1, mtime=0)
    path.write_bytes(payload)
    read = path.read_bytes()
    require(read == payload and gzip.decompress(read) == body, "read-back " + path.name)
    return hashlib.sha256(read).hexdigest()


def blocks(rows, plan, folder):
    """Consume the Parquet in physical order, one code at a time, with no repeated scans."""
    data = {}
    parts = {}
    digests = []
    used = 0

    def flush():
        key = "part-" + str(len(digests))
        body = (
            b"{"
            + b",".join(encode(k) + b":" + value for k, value in data.items())
            + b"}"
        )
        digests.append(store(folder / (key + ".json.gz"), body))
        data.clear()

    for code, n, _ in plan:
        if data and (used + n > BLOCK_ROWS or len(data) >= BLOCK_CODES):
            flush()
            used = 0
        raw = rows.fetchmany(n) if n > 0 else []
        require(
            n and len(raw) == n and all(row[0] == code for row in raw),
            "price order or count " + code,
        )
        data[code] = ("[" + ",".join(r[1] for r in raw) + "]").encode()
        parts[code] = [n, len(digests)]
        used += n
    require(rows.fetchone() is None, "extra rows")
    if data:
        flush()
    return parts, digests


def export(state, folder, scan, db, *, candidate=None):
    source = candidate if candidate is not None else STAGE / state
    receipt = json.loads(
        (source / ("snapshot.json" if candidate else "data.json")).read_bytes()
    )
    if candidate is not None:
        require(
            receipt["private"] and receipt["state"] == state,
            "Expected private candidate",
        )
    counts = receipt["counts"]
    for name, digest in receipt["sha256"].items():
        require(hashfile(source / name) == digest, "modified input " + name)
    old = json.loads((previous(state) / "web/index.json").read_bytes())
    info = {k: old[k] for k in ("state", "as_of", "catalog", "columns", "caveat")}
    info.update(tables={}, codes={}, groups={}, format="blocks-1")
    q = db.execute
    for table in ["plans", "providers"]:
        rows = [
            json.loads(raw)
            for (raw,) in q(
                "select to_json(t) from read_parquet(?) t",
                [str(source / f"{table}.parquet")],
            ).fetchall()
        ]
        require(len(rows) == counts[table], table)
        scan.walk(rows)
        info["tables"][table] = [
            len(rows),
            store(folder / (table + ".json.gz"), encode(rows)),
        ]
    file = str(source / "prices.parquet")
    plan = q(
        "select code,count(*),min(role) from read_parquet(?) group by code order by code",
        [file],
    ).fetchall()
    require(
        len(plan) == counts["codes"] and sum(n for _, n, _ in plan) == counts["prices"],
        "price inventory",
    )
    groups = {}
    for code, _, role in plan:
        require(BILLING.fullmatch(code), "invalid billing key")
        title = label(code, role)
        try:
            scan.string(title)
        except ValueError:
            title = "Medical care"
        key = groups.setdefault(title, "g" + str(len(groups)))
        info["codes"][code] = key
        info["groups"][key] = {"name": title}
    # Each positional JSON array comes directly from the same sorted public
    # Parquet row. Reassemble the original column order used by joinPrices.
    cursor = q(
        """select code,json_array(network,county,provider_id,basis,role,modifier,cents,
            cast(snapshot as varchar),scope,sources) from read_parquet(?)""",
        [file],
    )
    info["parts"], info["blocks"] = blocks(cursor, plan, folder)
    scan.walk(info)
    index = folder / "index.json"
    index.write_bytes(encode(info))
    sha = hashfile(index)
    prefix = f"releases/marketplace-prices-2026.12.20.{sha[:16]}/{state}/"
    years = {}
    for y, n, c in q(
        """select year,count(distinct plan_id),count(distinct county) from read_parquet(?)
        semi join (select distinct county,network from read_parquet(?)) using(county,network)
        group by year order by year""",
        [str(source / "plans.parquet"), file],
    ).fetchall():
        years[str(y)] = {"plans": n, "counties": c}
    entry = dict(
        baseline()["states"][state],
        prices=prefix + "index.json",
        sha256=sha,
        codes=len(plan),
        priced_by_year=years,
    )
    (folder / "entry.json").write_bytes(encode(entry))
    text = CARD.replace(
        "for a selection of common services",
        "for the billing codes that passed local screening",
    )
    text += "\nUse the exact code with its billing role, modifier and price basis. MS-DRG keys refer to inpatient groups. Plan and network coverage vary by year and county. A missing amount is unknown.\n"
    (folder / "README.md").write_text(text)
    receipt["sha256"]["README.md"] = hashfile(folder / "README.md")
    receipt["website"] = prefix
    (folder / "snapshot.json").write_bytes(encode(receipt))
    return len(info["blocks"])


def build(state):
    if (WEB / state / "entry.json").exists():
        return
    start = time.monotonic()
    with (
        TemporaryDirectory(dir=data_directory(WEB)) as temp,
        duckdb.connect(
            config={
                "threads": 2,
                "memory_limit": "6GB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        folder = Path(temp) / state
        folder.mkdir()
        n = export(state, folder, scanner(), db)
        folder.rename(WEB / state)
    print(state, n, "blocks", round(time.monotonic() - start, 1), flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("states", nargs="*")
    cli.add_argument("--follow", action="store_true")
    cli.add_argument("--packaging", action="store_true")
    args = cli.parse_args()
    states = args.states or list(baseline()["states"])
    require(set(states) <= set(baseline()["states"]), "unexpected state")
    while states:
        states = [s for s in states if not (WEB / s / "entry.json").exists()]
        ready = [s for s in states if (STAGE / s / "data.json").exists()][:6]
        if ready:
            with (
                reservation(25_000_000_000, packaging=args.packaging),
                ThreadPoolExecutor(3) as pool,
            ):
                list(pool.map(build, ready))
        elif states:
            require(args.follow, "missing markets " + str(states))
            time.sleep(10)


if __name__ == "__main__":
    main()
