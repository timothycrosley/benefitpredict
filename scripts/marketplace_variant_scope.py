"""Hold historical baseline pricing for conflicting -01 labels, preserving enrollment."""

import hashlib
import json
from collections import defaultdict
from compression import zstd

from scripts.marketplace_oscar_ga_hold import isolated, signature
from scripts.national_verify import require
from scripts.wa_storage import ROOT

ROSTER = "7a7f18cdf215f156a1116fba5228f98113c9c8955bc061949ca9249c07079c40"
REASON = "Individual -00 and Group -01 share a disclosure URL. Keep as network evidence only pending independent marketplace confirmation."
INDEX = {
    "WI": (
        "238a3ffe88b20f5c5aad3f21b751ce41ce389e700f62f98683e1b70de13783b0",
        "https://ghcmrf.azureedge.net/public/2026-11-28_GHC-SCW_index.json",
        "3fbc14bff0bbe8cc4f17ac61dafa488904417be845e3577da212d8cbfe5914f3",
    ),
    "FL": (
        "e047974336c49717942e75d4dc2a14873e5daa5b5808e57688adfac48e8ba5c7",
        "https://apps.hf.org/applications/dn/cms_json/files/tic/index.json",
        "97443dcbea1133f90d5882929a7e722bcd9eebbcf20451c4529b9673e56a578c",
    ),
    "UT": (
        "4dcee3fd17e05ec464d268d10704d8225ca72b4051995a53452fcc70636c176e",
        "https://doc.uhealthplan.utah.edu/machine-readable-data/TIC_MRF/u-of-u-health-plans_index.json",
        None,
    ),
}
# Only these parent IDs have a conflicting marketplace variant. In particular,
# 22 other Florida entries with only -00 evidence must remain separate.
SCOPES = [
    (
        "94529WI024",
        1,
        (
            19,
            22,
            23,
            24,
            25,
            26,
            27,
            28,
            54,
            57,
            58,
            61,
            63,
            73,
            74,
            75,
            77,
            78,
            79,
            80,
            83,
        ),
        (25, 26, 57, 58, 74, 79),
        "ae444bb7785269fa04fdff9bc615aa4516ad334e9528de9c83bf9462fb5a6267",
    ),
    (
        "42261UT006",
        2,
        (1, 2, 3, 19, 20, 21),
        (2, 20),
        "93087a4937f6630aabd6f81a9ca8c32c547cce74f71a9b0e7110fa5fd8a66913",
    ),
    (
        "42261UT006",
        8,
        (22, 23, 24, 25, 26, 27),
        (23, 26),
        "6f1e4e3a412215819b299fe4c875d05d718fe5d5bcf75361ad2c9117a778edfc",
    ),
    (
        "36194FL050",
        0,
        (1, 2),
        (1,),
        "f5ae10f768d129c1d0570a8cf3c263aace738348153b661938db0a1977639f27",
    ),
]


def review(structures, position, targets, pin):
    links = structures[position]["in_network_files"]
    require(len(links) == 1, "Alternate rate file")
    url = links[0]["location"]
    require(hashlib.sha256(url.encode()).hexdigest() == pin, "Unexpected rate URL")
    actual = defaultdict(list)
    for i, s in enumerate(structures):
        for r in s["reporting_plans"]:
            pid = r["plan_id"][:14]
            if pid in targets:
                require(
                    i == position and r["plan_id_type"] == "HIOS",
                    "Alternate variant route",
                )
                actual[pid].append((r["plan_id"][14:], r["plan_market_type"]))
    for pid, n in targets.items():
        require(
            sorted(actual[pid])
            == [("00", "individual")]
            + [(f"{j:02d}", "group") for j in range(1, n + 1)],
            "Unexpected variant market",
        )
    return url


def routes():
    records = {}
    for state, (digest, index, source) in INDEX.items():
        with zstd.open(
            ROOT / "archive/blobs" / digest[:2] / (digest + ".json.zst")
        ) as f:
            raw = f.read(2_000_000)
        require(hashlib.sha256(raw).hexdigest() == digest, "Mixed market index drift")
        doc = json.loads(raw)
        for product, i, ends, csr, pin in SCOPES:
            if product[5:7] != state:
                continue
            targets = {f"{product}{j:04d}": 6 if j in csr else 3 for j in ends}
            url = review(doc["reporting_structure"], i, targets, pin)
            for plan, n in targets.items():
                records[plan] = (
                    digest,
                    index,
                    doc["last_updated_on"],
                    i,
                    source,
                    url,
                    doc["last_updated_on"] if source else None,
                    n,
                    REASON,
                )
    require(len(records) == 35, "Mixed market roster")
    return records


def audit(db):
    result = []
    rows = []
    for pid, r in sorted(routes().items()):
        _, index, _, _, digest, url, *_ = r
        found = [
            tuple(x)
            for x in db.execute(
                """select plan,county,issuer,network,basis,services,negotiated,scoped,denominator
   from offering where state=? and plan=? order by county""",
                (pid[5:7], pid),
            )
        ]
        rows.extend(found)
        require(found and len({x[3] for x in found}) == 1, "Network ambiguity")

        def lookup(sql, key):
            return [tuple(x) for x in db.execute(sql, (key,))]

        require(
            lookup("select url,basis from routes where plan=?", pid)
            == ([(url, "exact")] if digest else [(index, "issuer lead")])
            and lookup("select sha,basis from evidence where plan=?", pid)
            == ([(digest, "exact")] if digest else [])
            and lookup("select sha from source where url=?", url)
            == ([(digest,)] if digest else []),
            "Alternate price evidence",
        )
        result.append((pid, found[0][3], *r))
    require(signature(rows) == ROSTER, "Mixed market baseline drift")
    dependent = [r for r in rows if r[3] is not None]
    totals = (
        len(dependent),
        sum(r[5] > 0 for r in dependent),
        sum(r[5] for r in dependent),
    )
    require(totals == (41, 23, 2180), "Mixed market impact")
    return result, totals


def apply(db):
    isolated(db)
    records, totals = audit(db)
    params = tuple(r[0] for r in records)
    keys = ",".join("?" for _ in params)
    for table in (
        "verified_unit",
        "product_unit",
        "product_component",
        "hospital_unit",
        "clinician_unit",
        "official_supply",
    ):
        require(
            not db.execute(
                f"select 1 from {table} where plan in ({keys}) limit 1", params
            ).fetchone(),
            "Independent evidence in " + table,
        )
    affected = tuple((r[0][5:7], r[0], r[1]) for r in records if r[6] is not None)
    require(len(affected) == 23, "Dependent plans")
    db.execute("savepoint variant_scope")
    try:
        db.execute(
            """create table if not exists variant_market_hold(plan text primary key,network text,index_sha text,index_url text,index_date text,structure integer,source_sha text,source_url text,snapshot text,group_entries integer,reason text)"""
        )
        db.executemany(
            "insert or replace into variant_market_hold values(?,?,?,?,?,?,?,?,?,?,?)",
            records,
        )
        inserted = db.executemany(
            """insert into rate_overlap_hold(state,plan_id,county,network,services,negotiated,scoped)
   select state,plan,county,network,services,negotiated,scoped from offering where state=? and plan=? and network=?""",
            affected,
        )
        require(inserted.rowcount == totals[0], "Variant hold mismatch")
        changed = db.executemany(
            "update offering set services=0,negotiated=0,scoped=0 where state=? and plan=? and network=?",
            affected,
        )
        require(changed.rowcount == totals[0], "Variant baseline mismatch")
    except BaseException:
        db.execute("rollback to variant_scope")
        raise
    finally:
        db.execute("release variant_scope")
    return totals
