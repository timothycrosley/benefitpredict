"""Compare every historical and reviewed service row across two private exports."""

import json
import re
from pathlib import Path

import duckdb

from scripts.national_release import hashfile
from scripts.national_verify import require


def checked(directory):
    manifest = json.loads((directory / "manifest.json").read_bytes())
    require(manifest["private"] is True, "Expected private review")
    index = manifest["service_index"]
    result = {}
    for st, pin in index["markets"].items():
        require(re.fullmatch("[A-Z]{2}", st), "Invalid state")
        path = directory / st / "services.parquet"
        require(hashfile(path) == pin, "Service file drift")
        result[st] = (path, pin)
    return result


def compare(before: Path, after: Path, expected):
    """Require exact losses per held listing. Reject unexpected changes in either direction."""
    old, new = checked(before), checked(after)
    require(old.keys() == new.keys(), "Market scope changed")
    removed = {}
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "320MB", "max_temp_directory_size": "0GB"}
    ) as db:
        for st, (path, pin) in old.items():
            if new[st][1] == pin:
                continue
            db.read_parquet(str(path)).create_view("a", replace=True)
            db.read_parquet(str(new[st][0])).create_view("b", replace=True)
            # County buckets bound memory even if a full market was re-encoded.
            counties = [
                r[0]
                for r in db.execute(
                    "select county from a union select county from b"
                ).fetchall()
            ]
            for i in range(0, len(counties), 16):
                args = [counties[i : i + 16]] * 2
                require(
                    not db.execute(
                        """select * from b where county in (select unnest(?))
                      except all select * from a where county in (select unnest(?)) limit 1""",
                        args,
                    ).fetchone(),
                    "Added or changed service row",
                )
                for pid, county, n, reviewed in db.execute(
                    """with prior as (
                    select * from a where county in (select unnest(?))
                    except all select * from b where county in (select unnest(?)))
                    select plan_id,county,count(*),bool_or(direct_match or inferred_product or inferred_admission)
                    from prior group by all""",
                    args,
                ).fetchall():
                    require(not reviewed, "Loss of reviewed service")
                    removed[st, pid, county] = n
    require(removed == expected, "Unexplained historical service change")
    return {
        "markets": len(old),
        "lost_listings": len(removed),
        "excluded_historical_units": sum(removed.values()),
    }
