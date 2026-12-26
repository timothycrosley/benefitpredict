"""Replay service-key overlap with the actual production comparison population."""

import json
import tempfile
from pathlib import Path

import duckdb

from tests.benchmark_marketplace_lost_services import (
    DEST,
    data_directory,
    details,
    hashfile,
    prepare,
    read,
    require,
    reservation,
)

INPUT = DEST / "alternative-county-4_gsuih5"
PIN = "23c99b31af4330d6c074a0ad3568d0f1dd3c854a131abd1743558900fe52cf68"


def run():
    report = details(INPUT / "summary.json", PIN)
    path = INPUT / "services.parquet"
    require(hashfile(path) == report["sha256"], "Queue drift")
    with (
        reservation(16000000),
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "450MB",
                "max_temp_directory_size": "0GB",
                "preserve_insertion_order": False,
            }
        ) as d,
    ):
        prepare(d)
        d.read_parquet(str(path)).create_view("q")
        d.execute("""create table overlap_keys as
         select q.*,r.network,r.reason as prior_hold,r.new_units,
         m.category,m.negotiated,m.scoped,m.elsewhere,m.rid is not null as was_lost,
         t.code is not null as already_retained
         from q left join roster r on r.state=q.state and r.county=q.county and r.plan_id=q.plan
         left join (select * from missed join traits using(rid)) m on m.lid=r.lid and m.code=q.code
         left join retained t on t.lid=r.lid and t.code=q.code""")
        require(
            d.execute(
                "select count(*),countif(was_lost and already_retained) from overlap_keys"
            ).fetchone()
            == (65072, 0),
            "Inconsistent joins",
        )
        require(
            d.execute("select count(*) from missed").fetchone() == (1579137,),
            "Population drift",
        )

        def group(keys):
            return read(
                d,
                f"""select {keys},count(*) opportunities,countif(was_lost) prior_losses,
               countif(already_retained) previous_retained,countif(prior_hold is null) outside_held_release,
               countif(new_units=0 and was_lost) prior_losses_empty,countif(was_lost and negotiated>=3) prior_three,
               count(distinct(plan,county)) filter(where was_lost) affected_pairs
               from overlap_keys group by all order by prior_losses desc,{keys}""",
            )

        out = Path(
            tempfile.mkdtemp(prefix="alternative-losses-", dir=data_directory(DEST))
        )
        target = out / "crosswalk.parquet"
        d.execute(
            "copy (select * from overlap_keys order by all) to ? (format parquet,compression zstd)",
            [str(target)],
        )
        result = {
            "panel": group("panel"),
            "scope": group("panel,category,code"),
            "networks": group("panel,state,network"),
            "sha256": hashfile(target),
            "input": PIN,
            "limits": "Exact listing and service correspondence only. No amount or provider equality implied.",
        }
        (out / "summary.json").write_text(json.dumps(result, indent=2))
        print(out, hashfile(out / "summary.json"), result["panel"])


if __name__ == "__main__":
    run()
