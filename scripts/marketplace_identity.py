"""Reconstruct private organization keys for merging supplement-local provider IDs."""

import argparse
import json
import tempfile
from pathlib import Path

import duckdb

from scripts.broad_release import load_sources, scanner, screen
from scripts.broad_roster import RESULTS, inputs
from scripts.marketplace_product import REVIEWS, evidence, supplement
from scripts.national_breadth import STAGE
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation


def reconstruct(state, source, target, manifest=None):
    with duckdb.connect(
        config={"threads": 6, "memory_limit": "28GB", "max_temp_directory_size": "0GB"}
    ) as db:
        q = db.execute
        scan = scanner()
        if manifest:
            review = REVIEWS[state]
            ids, date, _ = evidence(
                ROOT / "cache/national-coverage" / (review.index_sha + ".json"), review
            )
            cache = ROOT / "compact/national-coverage" / manifest["breadth_cache"]
            require(
                cache.resolve().parent == ROOT / "compact/national-coverage",
                "Cache path",
            )
            key = supplement(db, ids, date, scan, review, cache)
            require(key == manifest["network"], "Supplement key")
            q("""create temp view reconstructed as
                select p.county,p.provider_id,p.provider,p.city,coalesce(p.org,b.org) as org
                from providers p left join (select a.county,a.provider_id,l.org from additional a
                join labels l using(oid,county)) b using(county,provider_id)""")
        else:
            counts = {
                h: int((RESULTS / h / "count").read_text())
                for h, _, states in inputs()
                if state in states
            }
            require(load_sources(db, state, counts, scan), "Missing source")
            screen(db)
            q("""create temp view reconstructed as
                select d.*,coalesce(p.org,b.org) as org from directory d
                left join providers p using(county,provider_id)
                left join (select a.county,a.provider_id,l.org from additional a
                join labels l using(oid,county)) b using(county,provider_id)""")
        path = source / "providers.parquet"
        db.read_parquet(str(path)).create_view("expected")
        require(
            not q("""(select * exclude(org) from reconstructed except all from expected)
              union all (from expected except all select * exclude(org) from reconstructed) limit 1""").fetchone(),
            "Provider reconstruction drift",
        )
        require(
            not q("""select county,org from reconstructed group by all
            having org is null or org='' or count(*)>1 limit 1""").fetchone(),
            "Ambiguous organization",
        )
        q(
            "copy (from reconstructed order by county,provider_id) to ? (format parquet,compression zstd)",
            [str(target)],
        )
        return {"source": hashfile(path), "map": hashfile(target)}


def run(folders):
    with reservation(3_000_000_000) as root:
        out = data_directory(
            tempfile.mkdtemp(
                prefix="identity-",
                dir=data_directory(root / "compact/national-coverage"),
            )
        )
        print(out, flush=True)
        for folder in folders:
            manifest = json.loads((folder / "manifest.json").read_bytes())
            state = manifest["state"]
            for label, source, detail in [
                ("base", STAGE / state, None),
                ("extra", folder, manifest),
            ]:
                path = out / f"{state}-{label}.parquet"
                result = reconstruct(state, source, path, detail)
                path.with_suffix(".json").write_text(json.dumps(result))
                print(state, label, "matched", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folders", type=Path, nargs="+")
    run(parser.parse_args().folders)
