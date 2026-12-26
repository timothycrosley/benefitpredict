"""Reconstruct the remaining Centene baseline identities. Local evidence only."""

import json
import tempfile
from pathlib import Path

from scripts.broad_release import existing_practices, previous, scanner
from tests.benchmark_marketplace_bridge_identity import (
    BRIDGE,
    BROAD,
    MAPS,
    PIN,
    RECEIPTS,
    WEB,
    h,
    verify,
)


def reconstruct(d, st, states, out):
    q = d.execute
    old = previous(st) / "providers.parquet"
    entry, digest = json.loads((RECEIPTS / "audit" / st).read_bytes())
    h.require(states[st] == entry, "Receipt drift")
    src = h.checked(BROAD / "public" / st / "snapshot.json", digest)["sha256"][
        "providers.parquet"
    ]
    d.read_parquet(
        verify(BROAD / "release" / st / "providers.parquet", src)
    ).create_view("pub")
    d.read_parquet(old).create_view("prior")
    existing_practices(d, st, scanner())
    h.require(
        not q("""(select * exclude(org) from providers except all from prior)
             union all (from prior except all select * exclude(org) from providers)
             union all (from prior except all from pub) limit 1""").fetchall(),
        "Release ID drift",
    )
    for t in ("providers", "pub"):
        h.require(
            not q(
                f"select 1 from {t} group by county,provider_id having count(*)!=1 or county is null or provider_id is null limit 1"
            ).fetchall(),
            "Ambiguous provider ID",
        )
    h.require(
        not q(
            "select 1 from providers group by county,org having count(*)!=1 or coalesce(org,'')='' limit 1"
        ).fetchall(),
        "Ambiguous organization",
    )
    f = out / "maps" / (st + "-baseline.parquet")
    q(
        "copy (from providers order by county,provider_id) to ? (format parquet,compression zstd)",
        [str(f)],
    )
    n, total = q(
        "select (select count(*) from providers),(select count(*) from pub)"
    ).fetchall()[0]
    return {
        "file": str(f),
        "sha": h.hashfile(f),
        "providers": src,
        "prior": h.hashfile(old),
        "mapped": n,
        "total": total,
    }


def compare(d, key, record, out):
    d.read_parquet(verify(BRIDGE / (key + ".parquet"), record["sha"])).create_view("b")
    q = d.execute
    h.require(
        not q(
            "from b anti join pub using(county,provider_id,provider,city) limit 1"
        ).fetchall(),
        "Unknown release ID",
    )
    n = q("select count(*) from b").fetchall()[0][0]
    dest = out / (key + ".parquet")
    q(
        """copy (select b.*,case
        when i.org=b.org then 'exact'
        when i.provider_id is not null then 'different_org'
        when o.provider_id is not null then 'different_id'
        else 'outside_baseline' end identity_status
        from b left join providers i using(county,provider_id)
        left join providers o on b.org=o.org and b.county=o.county order by all)
        to ? (format parquet, compression zstd)""",
        [str(dest)],
    )
    stats = q(
        """select in_alt,identity_status,count(*),count(distinct(plan_id,county)),count(distinct(plan_id,county,code))
            from read_parquet(?) group by all order by all""",
        [str(dest)],
    ).fetchall()
    h.require(sum(s[2] for s in stats) == n and n > 0, "Population drift")
    return {
        "rows": n,
        "sha": h.hashfile(dest),
        "source": record["source"],
        "status": stats,
    }


def main():
    states = h.checked(RECEIPTS / "r2/bundle.json", WEB)["states"]
    with h.reservation(50_000_000):
        bridge = h.checked(BRIDGE / "review.json", PIN)
        needed = {
            k: v
            for k, v in bridge["panels"].items()
            if k[:2] not in MAPS and "skipped" not in v
        }
        h.require(len(needed) == len({k[:2] for k in needed}) == 9, "Changed scope")
        out = Path(
            tempfile.mkdtemp(
                prefix="centene-bridge-remaining-", dir=h.data_directory(h.OUT)
            )
        )
        (out / "maps").mkdir()
        print(out, flush=True)
        report = {
            "bridge": PIN,
            "credit": 0,
            "maps": {},
            "panels": {},
            "columns": ["in_alt", "status", "rows", "pairs", "keys"],
        }
        for key, v in sorted(needed.items()):
            st = key[:2]
            with h.duckdb.connect(
                config={
                    **h.CONFIG,
                    "threads": 1,
                    "memory_limit": "430MB",
                    "max_temp_directory_size": "0GB",
                    "preserve_insertion_order": False,
                }
            ) as d:
                report["maps"][st] = reconstruct(d, st, states, out)
                report["panels"][key] = compare(d, key, v, out)
            print(key, report["panels"][key]["status"], flush=True)
            (out / "progress.json").write_text(json.dumps(report, indent=2))
        f = out / "review.json"
        f.write_text(json.dumps(report, indent=2))
        print(h.hashfile(f))


if __name__ == "__main__":
    main()
