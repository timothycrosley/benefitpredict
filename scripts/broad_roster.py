"""Prepare shared Washington service rules and an indexed registry for nationwide screening."""

import argparse
import hashlib
import itertools
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from scripts import wa_lookup as wa
from scripts.national_batch import OUT
from scripts.national_breadth import MANIFEST, WORK
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

ID = "1e896eef86479a8ec81e60817c6b428d3d9f675aa6bd1acbb2fdcc1aa5fd9dcb"
# Frozen inputs remain addressable for historical audits and supplements.
RULES = "c88280f7e7d0067a04310316b1f136e216d58a4d85073578e8dd8eda9ee3ac35"
JOBS = "ec483572a94ff7f97e7e47f164f9ff79c02a634a214201b36fae8598fa5a4920"
ROLES = wa.web.WHO | wa.EXTRA
RESULTS = WORK / "prices"
# The reader reuses every existing count, so a role change requires a fresh
# namespace even when the registry mask and source digests are unchanged.
CANDIDATE_RULES = "e0b9db9df9dadbf40d588999160d5ba7cb67f02b48a1ed3ef6bcb38e2cab1f9e"
CANDIDATE_WORK = WORK.parent / ("broad-" + CANDIDATE_RULES)
MASK_POLICY = "hospital-282N-kind2-v1"


def guard_masks(work):
    # The breadth reader skips each source with an existing count file.
    # Never resume an unmarked run or reuse counts from different masks.
    registry = work / "registry.parquet"
    receipt = work / "registry-masks.json"
    require(
        receipt.is_file(), "Missing taxonomy receipt. Prepare fresh registry masks."
    )
    expected = {"policy": MASK_POLICY, "registry": hashfile(registry)}
    require(json.loads(receipt.read_bytes()) == expected, "Registry mask drift")
    results = work / "prices"
    marker = results / ".registry-masks.json"
    if marker.is_file():
        require(json.loads(marker.read_bytes()) == expected, "Price mask drift")
    else:
        require(
            not any(results.iterdir()),
            "Unversioned prices. Use a fresh output directory.",
        )
        with marker.open("x") as stream:
            json.dump(expected, stream)


def inputs():
    require(hashfile(MANIFEST) == ID, "source list")
    return json.loads(MANIFEST.read_bytes())


def code_rules(code):
    if (
        code.startswith("MS-DRG-")
        and len(code) == 10
        and code[7:].isascii()
        and code[7:].isdigit()
    ):
        return wa.rules("MS-DRG", code[7:])
    if (
        len(code) != 5
        or not code.isascii()
        or code.startswith("D")
        or code in wa.ALLCAT
    ):
        return []
    return wa.rules("CPT" if code[0].isdigit() else "HCPCS", code)


def mapping():
    keys = itertools.chain(
        (f"{i:05d}" for i in range(100000)),
        (f"{i:04d}U" for i in range(10000)),
        (f"{c}{i:04d}" for c in "ABCEJKLV" for i in range(10000)),
        (f"MS-DRG-{i:03d}" for i in range(1000)),
    )
    return {
        code: [[list(ROLES).index(role), mode, list(pos)] for role, mode, pos in rules]
        for code in keys
        if (rules := code_rules(code))
    }


def setup(db, dest):
    # Taxonomy membership uses exactly the same token prefixes as Washington.
    require(len(ROLES) < 63, "taxonomy mask overflow")
    db.execute(
        """create temp table reg as select npi,kind,county,upper(trim(city)) as city,
        tax,coalesce(trim(organization),'') as organization from read_parquet(?) where county is not null""",
        [str(REG / "registry.parquet")],
    )
    db.execute("create temp table prefixes(mask bigint, prefix varchar)")
    db.executemany(
        "insert into prefixes values (?,?)",
        [(1 << k, p) for k, v in enumerate(ROLES.values()) for p in v],
    )
    db.execute("""create temp table matches as
        with codes as (select kind,tax,unnest(string_split(tax,' ')) as code from (select distinct kind,tax from reg))
        select kind,tax,bit_or(mask) as hit from codes join prefixes on starts_with(code,prefix)
        where kind='2' or not starts_with(code,'282N') group by kind,tax""")
    db.execute(
        """copy (select npi,county,city,organization,coalesce(hit,0) as mask,kind='1' as person,
          kind='2' and regexp_matches(tax,'332B|335E|3336|261QS12') as supplier
          from reg left join matches using(kind,tax)) to ? (format parquet,compression zstd)""",
        [str(dest)],
    )


def write_rules(work, rules):
    payload = json.dumps(
        [list(ROLES), sorted(wa.web._BENIGN), rules], separators=(",", ":")
    ).encode()
    require(hashlib.sha256(payload).hexdigest() == CANDIDATE_RULES, "Rule drift")
    path = work / "rules.json"
    if path.exists():
        require(hashfile(path) == CANDIDATE_RULES, "Existing rule receipt differs")
    else:
        with path.open("xb") as stream:
            stream.write(payload)
    print("code rules", len(rules), work, flush=True)


def prepare():
    jobs = inputs()
    with (
        reservation(12_000_000_000),
        TemporaryDirectory(dir=data_directory(CANDIDATE_WORK)) as temp,
        duckdb.connect(
            config={
                "threads": 12,
                "memory_limit": "20GB",
                "temp_directory": temp,
                "max_temp_directory_size": "8GB",
            }
        ) as db,
    ):
        write_rules(CANDIDATE_WORK, mapping())
        setup(db, CANDIDATE_WORK / "registry.tmp")
        (CANDIDATE_WORK / "registry.tmp").replace(CANDIDATE_WORK / "registry.parquet")
        (CANDIDATE_WORK / "registry-masks.json").write_text(
            json.dumps(
                {
                    "policy": MASK_POLICY,
                    "registry": hashfile(CANDIDATE_WORK / "registry.parquet"),
                }
            )
        )
        print("registry ready", flush=True)
        counts = {}
        for table in ["providers", "rate_providers"]:
            files = [str(OUT / h / (table + ".parquet")) for h, _, _ in jobs]
            counts[table] = dict(
                db.execute(
                    "select split_part(file_name,'/',-2),num_rows from parquet_file_metadata(?)",
                    [files],
                ).fetchall()
            )
        with (CANDIDATE_WORK / "jobs.json").open("w") as out:
            json.dump(
                [
                    [h, n, s, counts["providers"][h], counts["rate_providers"][h]]
                    for h, n, s in jobs
                ],
                out,
            )


def run(binary, threads):
    with reservation(235_000_000_000):
        data_directory(CANDIDATE_WORK / "prices")
        inputs()
        require(
            hashfile(CANDIDATE_WORK / "jobs.json") == JOBS, "normalized roster counts"
        )
        require(
            hashfile(CANDIDATE_WORK / "rules.json") == CANDIDATE_RULES,
            "screening rules changed",
        )
        guard_masks(CANDIDATE_WORK)
        subprocess.run(
            [str(binary), str(OUT), str(CANDIDATE_WORK), str(threads)], check=True
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--reader", type=Path)
    cli.add_argument("--threads", type=int, default=16)
    args = cli.parse_args()
    if args.reader:
        run(args.reader, args.threads)
    else:
        prepare()
