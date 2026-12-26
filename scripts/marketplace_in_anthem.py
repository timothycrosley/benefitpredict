"""Read-only network review of the fourth Indiana 18N0 part. No admission."""

import gzip
import json
import sqlite3
from collections import Counter

import duckdb

from scripts.marketplace_discovery import DEST
from scripts.marketplace_multipart import INDEX
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

SHA = "d878dd2d03085e5386d71245a8bbb706ce1fb06bb621385d11ed674ae4b303b6"
URL = (
    "https://anthembcbsin.mrf.bcbs.com/2026-12_131_18N0_in-network-rates_4_of_5.json.gz"
)
TABLES = {
    "providers": "71121bd75498ffb66569c9a13d92c39c57e1af695f2cb3fbb809972351fbb173",
    "rate_providers": "f1e79ff79d477983646522d57b507483184a0bd02296020aa6bd22b50dfbba91",
    "rates": "968c9d9d65d9707d8d59a3117b9701c92240d3a448675b713355d47687f68fad",
}
HIX = "Indiana Exchange HIX"
POS = "Pathway HMO POS"


def groups(stream, limit=32_000_000):
    seen = set()
    complete = False
    while stream.tell() < limit:
        line = stream.readline(limit - stream.tell()).strip()
        if complete:
            require(line == b'"in_network":[', "Missing rate boundary")
            return
        require(line.endswith(b","), "Truncated roster")
        line = line[:-1]
        if line.endswith(b"]"):
            line = line[:-1]
            complete = True
        ref = json.loads(line)
        gid = ref["provider_group_id"]
        require(gid not in seen, "Duplicate group")
        seen.add(gid)
        names = set(ref["network_name"])
        require(names and names <= {POS, HIX}, "Unknown panel")
        label = next(iter(names)) if len(names) == 1 else "mixed"
        entries = ref["provider_groups"]
        pairs = []
        for g in entries:
            require(g["tin"]["type"] == "npi" and g["npi"], "Unknown billing")
            pairs.extend((str(g["tin"]["value"]), str(n)) for n in g["npi"])
        yield gid, label, pairs, len(entries)
    raise ValueError("Prefix limit")


OTHER_PARTS = {
    1: (
        "2b5da2bc6204edfc759250ef1e41446daa5cf5411fcbc439b1148351ecb68fb7",
        "9171d922a0abf3e5c01ba98f1e49fdbb0acbfa7a8d3c15a1e6afe22a104877dd",
        "4219a828229f526d9b46c9bd8896b21783c648e9f32bb76b6ec753eb2d0afe87",
    ),
    2: (
        "5a522543d6cdc95f2c5e23599f223f4bea6ad08e3d9b387811378e86543b483a",
        "5ae4107c89b70c042e6f542799c97456ef10116aaf26bd3cfa04ae8ba6b48216",
        "b11fb5beccb5e2e0a776205e9844c07a3988bada8e422284c261d2bc0f3c5950",
    ),
    3: (
        "02d57820e66d1b920d4339e9418e792719ed7a9c71369bde3d4f78a936b75a35",
        "216c20041acffbc9398b84d867cc35ae852de1e1c27df61f0d480df272fba73f",
        "1143c5d766a0387148e6cfacdfc60add2050fcaeb8a0ae35df357d61f68b8b46",
    ),
    5: (
        "1a532b85e3fc01972a8b93da17c2bf6cbb4907ff83e34b6fe8b60a32b2cb3938",
        "0af8ff0ed857d342faa7040072db21ddd30bb48a5288402f22a65a9f72564e2a",
        "17e02263268dab966b8da4dff2c04289205ed2eb3a6bc4ee5a484411cabcb6f4",
    ),
}


def remaining(db):
    """Check small retained rate/link tables. No network claim from header samples."""
    result = {}
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "120MB", "max_temp_directory_size": "0GB"}
    ) as d:
        for i, (digest, rates, links) in OTHER_PARTS.items():
            url = URL.replace("_4_of_5", f"_{i}_of_5")
            n = db.execute(
                """select count(distinct d.id) from disclosure d join source s using(url) join offering o on o.plan=d.id where d.sha=? and d.url=? and s.sha=? and o.state='IN' and o.name like 'Anthem Essential%' and o.basis='exact'""",
                (INDEX, url, digest),
            ).fetchone()[0]
            require(n == 13, "Related index changed")
            folder = ROOT / "normalized/national-20261220" / digest
            for table, sha in [("rates", rates), ("rate_providers", links)]:
                file = folder / (table + ".parquet")
                require(hashfile(file) == sha, "Changed part")
                d.read_parquet(str(file)).create_view(table, replace=True)
            result[i] = d.sql(
                """select provider_group_id,billing_class,billing_code,count(*) from rates left join rate_providers using(rate_group_id) where negotiated_type='negotiated' group by all order by billing_code"""
            ).fetchall()
            require(
                all(
                    i == 5
                    and group == 1310800000634
                    and kind == "professional"
                    and code in ("92014", "92002", "92004", "92012", "S0620")
                    for group, kind, code, _ in result[i]
                ),
                "New negotiated lead",
            )
    return result


def audit():
    path = ROOT / "archive/blobs" / SHA[:2] / (SHA + ".gz")
    require(hashfile(path) == SHA, "Source drift")
    counts = Counter()
    exclusive = []
    ids = []
    with gzip.open(path) as f:
        for _ in range(4):
            next(f)
        require(next(f).strip() == b'"provider_references":[', "Header drift")
        for gid, label, pairs, n in groups(f):
            ids.append((gid, label))
            counts[label] += n
            if label == HIX:
                exclusive.extend((gid, tin, npi) for tin, npi in pairs)
    db = sqlite3.connect((DEST / "inventory.sqlite").as_uri() + "?mode=ro", uri=True)
    try:
        plans = db.execute(
            """select distinct id,county from disclosure d join source s using(url)
        join offering o on o.plan=d.id where d.sha=? and d.url=? and s.sha=? and o.state='IN'
        and o.name like 'Anthem Essential%' and o.basis='exact'""",
            (INDEX, URL, SHA),
        ).fetchall()
        adjacent = remaining(db)
    finally:
        db.close()
    require(len(plans) == 1105 and len({p for p, _ in plans}) == 13, "Route drift")
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "300MB", "max_temp_directory_size": "0GB"}
    ) as d:
        for table, sha in TABLES.items():
            file = ROOT / "normalized/national-20261220" / SHA / (table + ".parquet")
            require(hashfile(file) == sha, "Normalized drift")
            d.read_parquet(str(file)).create_view(table)
        d.execute("create temp table roster(provider_group_id bigint,panel varchar)")
        d.executemany("insert into roster values(?,?)", ids)
        linked = d.execute(
            """select provider_group_id,tin,npi from providers join roster using(provider_group_id)
            where panel=?""",
            [HIX],
        ).fetchall()
        require(sorted(linked) == sorted(exclusive), "HIX billing drift")
        terms = d.execute("""select panel,negotiated_type,billing_class,count(*),
            countif(billing_code_type='CPT' and list_contains(string_split(service_codes,','),'11') and modifiers='')
            from rates join rate_providers using(rate_group_id) left join roster using(provider_group_id) group by all order by 1,2,3""").fetchall()
    require(
        all(
            label and (basis != "negotiated" or label == POS)
            for label, basis, *_ in terms
        ),
        "Revisit exchange pricing",
    )
    return {
        "source": SHA,
        "plan_counties": len(plans),
        "groups": len(ids),
        "billing_entries": counts,
        "hix_only_npis": len({x[2] for x in exclusive}),
        "terms": terms,
        "other_negotiated": adjacent,
        "admitted": 0,
    }


if __name__ == "__main__":
    print(json.dumps(audit()))
