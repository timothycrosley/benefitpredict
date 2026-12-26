"""Audit Centene hospital leads without inferring inpatient setting from POS alone."""

import json
from collections import Counter
from compression import zstd

import duckdb
import ijson

from scripts.marketplace_basket import basket
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

STREET = (
    ROOT
    / "reports/national-coordination/discovery/centene-street-v1-y1lld__o/street.json"
)
PIN = "e29323f637df5ee48ad56ae86285d0d32b4a227a4574104b53f24fa28372dfde"
FILES = {
    "IN": (
        "izufu8br",
        "273d519c81b4c3aeadafa41fd0df03662d4d44a10217abcac5b052602ebb2dd6",
        479,
    ),
    "KS": (
        "wj1uomev",
        "503cadf777a7bee0c8c789d2431ffc19da403423df56a2045a9e4a73fc3dc744",
        534,
    ),
    "MO": (
        "vhzjlip8",
        "c6202b6f575f16e9266a92cb44f79afc60383f2b28aba33325600da0546a1c0b",
        0,
    ),
    "MS": (
        "jgxmjzyh",
        "5c879de21c2643510ec6c06020234456b05aea124ffbdb15ff8c38a9f3649c24",
        685,
    ),
    "TN": (
        "fncy3jnf",
        "3fac2c5b438ca07a1578d4534fe816de8b40b8d2dc22a4e39c25449f411b7005",
        795,
    ),
}


def raw_conflicts(stream, groups):
    rows = Counter()
    total = 0
    for item in ijson.items(stream, "in_network.item"):
        if item["billing_code_type"] != "MS-DRG":
            continue
        for group in item["negotiated_rates"]:
            for p in group["negotiated_prices"]:
                require(
                    p["setting"] == "outpatient"
                    and p["service_code"] == ["21"]
                    and p["billing_class"] == "institutional"
                    and p["negotiated_type"] == "negotiated",
                    "New or corrected admission terms need fresh review",
                )
                total += 1
                for gid in set(group["provider_references"]) & groups:
                    cents = p["negotiated_rate"] * 100
                    require(int(cents) == cents and cents > 0, "Invalid cents")
                    rows[gid, item["billing_code"], int(cents)] += 1
    return total, rows


def review(d, state, sites, codes):
    key, digest, expected = FILES[state]
    receipt = (
        ROOT
        / f"reports/national-discovery/ambetter-{state.lower()}-{key}/evidence.json"
    )
    require(hashfile(receipt) == digest, "Product receipt changed")
    data = json.loads(receipt.read_bytes())
    sha = data["sha256"]
    folder = ROOT / "normalized/national-20261220" / sha
    names = {r["npi"]: r for r in sites if r["state"] == state}
    rows = d.execute(
        """with providers as (
        select *,count(distinct npi) over(partition by provider_group_id) members,
            count(distinct tin) over(partition by provider_group_id) billers
        from read_parquet(?))
      select npi,provider_group_id,billing_code,round(negotiated_rate*100)::bigint,
        business_name,members,billers
      from providers join read_parquet(?) l using(provider_group_id)
      join read_parquet(?) r using(rate_group_id)
      where billing_class='institutional' and billing_code_type='MS-DRG'
        and npi in (from unnest(?))""",
        [
            str(folder / f)
            for f in ("providers.parquet", "rate_providers.parquet", "rates.parquet")
        ]
        + [list(names)],
    ).fetchall()
    if not expected:
        require(not rows, "New MO hospital leads")
    else:
        raw = ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst")
        require(raw.stat().st_size < 7000000, "Raw input too large")
        # The retained archive identifier hashes the uncompressed JSON.
        import hashlib

        class DigestReader:
            def __init__(self, src):
                self.src = src
                self.digest = hashlib.sha256()

            def read(self, n=-1):
                block = self.src.read(n)
                self.digest.update(block)
                return block

        with zstd.open(raw, "rb") as src:
            stream = DigestReader(src)
            total, conflicts = raw_conflicts(stream, {r[1] for r in rows})
            require(
                total == expected and stream.digest.hexdigest() == sha,
                "Unexpected disclosure",
            )
        require(
            conflicts
            == Counter((gid, code, cents) for _, gid, code, cents, *_ in rows),
            "Raw vs normalized mismatch",
        )
    require(
        all(members == billers == 1 for *_, members, billers in rows), "Mixed groups"
    )
    pairs = set()
    units = set()
    for n, _, code, *_ in rows:
        if "MS-DRG-" + code in codes:
            for pid in names[n]["plans"]:
                pairs.add((pid, names[n]["county"]))
                units.add((pid, names[n]["county"], code))
    return {
        "raw_reviewed": expected,
        "matched": len(rows),
        "npis": len({r[0] for r in rows}),
        "distinct_cents": len({r[3] for r in rows}),
        "same_billing_label": sum(
            names[n]["business"] == label for n, _, _, _, label, *_ in rows
        ),
        "basket_pair_leads": len(pairs),
        "basket_unit_leads": len(units),
        "admitted": 0,
    }


def audit():
    require(hashfile(STREET) == PIN, "Changed street check")
    sites = json.loads(STREET.read_bytes())["hospitals"]
    require(
        len(sites) == len({r["npi"] for r in sites}) == 92
        and all(r["tier"] == "PREFERRED" and r["year"] == 2027 for r in sites),
        "Directory drift",
    )
    codes = {code for code, *_ in basket()}
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "180MB", "max_temp_directory_size": "0GB"}
    ) as d:
        return {st: review(d, st, sites, codes) for st in FILES}


if __name__ == "__main__":
    print(json.dumps(audit()))
