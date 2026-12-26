"""Compare frozen Centene legacy bridges with original county-scoped billing IDs."""

import json
import tempfile
from pathlib import Path

from scripts.wa_storage import ROOT
from tests.benchmark_marketplace_centene_legacy import BROAD, RECEIPTS, WEB, h, verify

BRIDGE = h.OUT / "centene-bridge-i2u079bv"
PIN = "fd16737df22028a4e92ea0ea2a524894bebf362bf3c04b51a81e84c4ed6f2ec3"
BASE = ROOT / "compact/national-coverage"
MAPS = {
    "AZ": (
        "1dxum2uu",
        "4f7a6fdb5f8f3cd9f8951547ae1b89724953ac875e8c84e3f05664769420d411",
    ),
    "IA": (
        "513r1199",
        "9c7b4cd7725848cdcfa4aebe0dae38d540ec50617c29ba2c53254275f641a655",
    ),
    "TN": (
        "lfiooywo",
        "f9c5cb998ff6de64386892b76fc6573fdd3cd0b1186e4bf86caac1e9f0d967ab",
    ),
    "OH": (
        "pupawuox",
        "f8ad5e0cdf93232a80cdf24db449ec27ba4d717cca6bca79d9a670b8cbac2120",
    ),
    "NE": (
        "pwjz7wv0",
        "fcdd13bb1ccd603354e041b02820c4f67292dbd115fc14d5f36689acf3707e8d",
    ),
    "MO": (
        "ws4dob2k",
        "ccad15d55067aca655db695bbf779a5e715654e42b6ccff83a6980519b53b8fa",
    ),
    "NC": (
        "yc7unbu1",
        "601bdc747b854e5e9d2a98a7665a658cde89d35b65dda463b1c2a5f29a29a908",
    ),
    "TX": ("", "a3ce03da29ea4fcb31bc65bf8e1ee0d1686b58e3bf6f1d3e89c85f1607feb53e"),
    "GA": ("", "fd823fcd462b6af983922de4c3d33b1394df96ce4de5c0c190e738291fca9c3c"),
    "FL": ("", "05d1da5ee9af31d2bbc44bfa6acc8b6affc8f3004a6517020732ec50338dd135"),
}


def directory(d, st, states):
    suffix, pin = MAPS[st]
    mp = BASE / (
        f"oscar-identity-{suffix}/{st}-baseline.parquet"
        if suffix
        else f"identity-32k4lt4n/{st}-base.parquet"
    )
    entry, digest = json.loads((RECEIPTS / "audit" / st).read_bytes())
    h.require(states[st] == entry, "Receipt mismatch")
    source = h.checked(BROAD / "public" / st / "snapshot.json", digest)["sha256"][
        "providers.parquet"
    ]
    if not suffix:
        h.require(
            json.loads(mp.with_suffix(".json").read_bytes())
            == {"source": source, "map": pin},
            "Crosswalk mismatch",
        )
    d.read_parquet(
        verify(BROAD / "release" / st / "providers.parquet", source)
    ).create_view("pub")
    d.read_parquet(verify(mp, pin)).create_view("imap")
    q = d.execute
    for table, checks in [
        ("pub", ""),
        (
            "imap",
            " or count(*)!=count(distinct(county,org)) or countif(coalesce(org,'')='')>0",
        ),
    ]:
        h.require(
            not q(
                f"select count(*) from {table} having count(*)!=count(distinct(county,provider_id)) or countif(county is null or provider_id is null)>0"
                + checks
            ).fetchall(),
            "Ambiguous directory",
        )
    h.require(
        not q(
            "from imap anti join pub using(county,provider_id,provider,city) limit 1"
        ).fetchall(),
        "Directory drift",
    )
    n, total = q(
        "select (select count(*) from imap),(select count(*) from pub)"
    ).fetchall()[0]
    h.require(suffix or n == total, "Incomplete map")
    return {
        "file": str(mp),
        "sha": pin,
        "providers": source,
        "mapped": n,
        "total": total,
    }


def main():
    with (
        h.reservation(60_000_000),
        h.duckdb.connect(
            config={
                **h.CONFIG,
                "threads": 1,
                "memory_limit": "310MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        states = h.checked(RECEIPTS / "r2/bundle.json", WEB)["states"]
        bridge = h.checked(BRIDGE / "review.json", PIN)
        out = Path(
            tempfile.mkdtemp(
                prefix="centene-bridge-identity-", dir=h.data_directory(h.OUT)
            )
        )
        q = d.execute
        report = {"bridge": PIN, "maps": {}, "panels": {}, "credit": 0}
        total = 0
        for st in sorted(MAPS):
            report["maps"][st] = directory(d, st, states)
            for key, m in sorted(bridge["panels"].items()):
                if key[:2] != st:
                    continue
                if "skipped" in m:
                    report["panels"][key] = m
                    continue
                d.read_parquet(
                    verify(BRIDGE / (key + ".parquet"), m["sha"])
                ).create_view("b")
                h.require(
                    not q(
                        "from b anti join pub using(county,provider_id,provider,city) limit 1"
                    ).fetchall(),
                    "Unknown released ID",
                )
                dest = out / (key + ".parquet")
                n = q("select count(*) from b").fetchall()[0][0]
                total += n
                q(
                    """copy (select b.*,case
      when i.org=b.org then 'exact'
      when i.provider_id is not null then 'different_org'
      when o.provider_id is not null then 'different_id'
      else 'outside_baseline' end identity_status
      from b left join imap i using(county,provider_id)
      left join imap o on b.org=o.org and b.county=o.county order by all)
      to ? (format parquet, compression zstd)""",
                    [str(dest)],
                )
                report["panels"][key] = {
                    "rows": n,
                    "sha": h.hashfile(dest),
                    "source": m["source"],
                }
        d.read_parquet(str(out / "*.parquet"), filename=True).create_view("result")
        h.require(
            q("select count(*) from result").fetchall()[0] == (total,),
            "Lost or multiplied rows",
        )
        report["columns"] = [
            "panel",
            "in_alt",
            "status",
            "rows",
            "pairs",
            "services",
            "orgs",
        ]
        report["counts"] = (
            q("""select parse_filename(filename,true),in_alt,identity_status,count(*),
    count(distinct(plan_id,county)),count(distinct(plan_id,county,code)),count(distinct org)
    from result group by all order by all""").fetchall()
        )
        report["totals"] = q("""select 'all',in_alt,identity_status,count(*),
    count(distinct(plan_id,county)),count(distinct(plan_id,county,code)),count(distinct org)
    from result group by all order by all""").fetchall()
        receipt = out / "review.json"
        receipt.write_text(json.dumps(report, indent=2))
        print(out, h.hashfile(receipt), total, report["totals"])


if __name__ == "__main__":
    main()
