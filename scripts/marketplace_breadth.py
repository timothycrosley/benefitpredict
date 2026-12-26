"""Resumable Washington-rule screening for reviewed product supplements only."""

import hashlib
import json
import subprocess

import duckdb

from scripts.broad_roster import RULES, WORK
from scripts.marketplace_product import REVIEWS, evidence
from scripts.marketplace_product import run as build_product
from scripts.national_breadth import STAGE
from scripts.national_release import OUT, hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

READER = ROOT / "cache/broad-cargo/release/benefitpredict-breadth"


def prepare(db, review):
    ids, _, _ = evidence(
        ROOT / "cache/national-coverage" / (review.index_sha + ".json"), review
    )
    counties, n = db.execute(
        """select list(distinct county order by county),
        count(distinct plan_id) from read_parquet(?) where year=2027 and network is null
        and plan_id in (from unnest(?))""",
        [str(STAGE / review.state / "plans.parquet"), ids],
    ).fetchone()
    require(n == len(ids), "Incomplete catalog")
    meta = json.loads((OUT / review.digest / "meta.json").read_bytes())
    return [
        review.digest,
        meta["rate_rows"],
        {review.state: [bool(review.segment), counties]},
        meta["provider_rows"],
        meta["rate_provider_rows"],
    ]


def run():
    with reservation(30_000_000_000), duckdb.connect() as db:
        require(hashfile(WORK / "rules.json") == RULES, "Review billing rules")
        jobs = [prepare(db, review) for review in REVIEWS.values()]
        identity = {
            "jobs": jobs,
            "reader": hashfile(READER),
            "rules": RULES,
            "registry": hashfile(WORK / "registry.parquet"),
        }
        key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        folder = data_directory(ROOT / "compact/national-coverage" / key)
        for name in ("rules.json", "registry.parquet"):
            link = folder / name
            if not link.exists():
                link.symlink_to(WORK / name)
            require(link.resolve() == WORK / name, "Unexpected input")
        for name, data in (("identity.json", identity), ("jobs.json", jobs)):
            path = folder / name
            if path.exists():
                require(json.loads(path.read_bytes()) == data, "Input drift")
            else:
                path.write_text(json.dumps(data))
        data_directory(folder / "prices")
        print(folder, flush=True)
        subprocess.run([READER, OUT, folder, "4"], check=True)

    return folder


if __name__ == "__main__":
    cache = run()
    for review in REVIEWS.values():
        build_product(review, cache)
