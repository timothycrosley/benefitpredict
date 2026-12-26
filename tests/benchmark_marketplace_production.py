"""Offline 2027 comparison from publication receipts and compressed service summaries.

This is a presence benchmark. Neither service counts nor identical keys imply
matching rates, current enrollment, directory evidence or independent billers.
"""

import json
import subprocess
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

COMMIT = "38dd31fb671668850da3428f88954b95f0c2f999"
WEB = "7a76eb3e1b14a81be2586305d2f21ef875715398b6f675632d3492bf30c5db65"
HF = "a80bac81c8772bd772cc36fe568fc6b5007e7f9e"
RECEIPTS = Path("/home/timothycrosley/Projects/benefitpredict/build/broad23")
BROAD = ROOT / "staging/broad-20261223"
REPORTS = ROOT / "reports"
SCORES = {
    "basket-x3jpwbok": "381c6f3d76f8f5ad760148fe50984bfc6ac29dea191d402282fa5056560f129f",
    "basket-5nklk3w3": "46d9f19272aa6eb98311e81d6cbaeaf28ea9cacd237753bba656abe1eafc9ee6",
}
EXPORT = ROOT / "staging/national-coverage/comparison-15_wd4ub"
MANIFEST = "72f6d1036224a260be933c7eac6d3c7cd5f77fa36af45c8415b56083d0903834"
INVENTORY = REPORTS / "inventory-gjy74n6p/listings.parquet"


def verify(path, sha):
    require(hashfile(path) == sha, f"Digest mismatch {path}")
    return str(path)


def pinned(f):
    return subprocess.check_output(["git", "show", f"{COMMIT}:{f}"], text=True)


def catalog(db):
    care = json.loads(pinned("scripts/care_release.json"))
    require(
        care["bundle"] == WEB
        and WEB in pinned("site/app/releases.js")
        and HF in pinned("src/benefitpredict/downloads.py"),
        "Publication pointers",
    )
    states = json.loads(Path(verify(RECEIPTS / "r2/bundle.json", WEB)).read_bytes())[
        "states"
    ]
    checked = {
        r.split()[0]
        for r in (RECEIPTS / "liverows.log").read_text().splitlines()
        if r.endswith(" OK")
    }
    require(
        len(states) == 50
        and checked == states.keys()
        and "WA" not in states
        and f"Anonymous downloads 255 bytes 768461682 match {HF}"
        in (RECEIPTS / "anonymous.log").read_text(),
        "Missing release checks",
    )
    db.execute(
        "create table published(state varchar,county varchar,plan_id varchar,network varchar)"
    )
    for st, entry in states.items():
        public = BROAD / "public" / st
        require(json.loads((RECEIPTS / "r2" / st).read_bytes()) == entry, "R2 receipt")
        row, sha = json.loads((RECEIPTS / "audit" / st).read_bytes())
        require(row == entry, "Audit entry")
        index = json.loads(
            Path(verify(public / "index.json", entry["sha256"])).read_bytes()
        )
        verify(public / "plans.json.gz", index["tables"]["plans"][1])
        snapshot = json.loads(Path(verify(public / "snapshot.json", sha)).read_bytes())
        plans = verify(
            BROAD / "release" / st / "plans.parquet",
            snapshot["sha256"]["plans.parquet"],
        )
        db.execute(
            "insert into published select ?,county,plan_id,network from read_parquet(?) where year=2027",
            [st, plans],
        )
    wa = ROOT / "compact/broad-20261223/published-WA"
    for name, sha in care["tables"].items():
        verify(wa / name, sha)
    db.execute(
        "insert into published select 'WA',county,plan_id,network from read_parquet(?) where year=2027",
        [str(wa / "plans.parquet")],
    )
    return set(states) | {"WA"}


def equal(db, a, b):
    require(
        not db.execute(
            f"({a} except all {b}) union all ({b} except all {a}) limit 1"
        ).fetchall(),
        f"Mismatch {a} versus {b}",
    )


def old(db):
    q = db.execute
    results = []
    for i, (name, sha) in enumerate(SCORES.items()):
        source = REPORTS / name
        report = json.loads(Path(verify(source / "report.json", sha)).read_bytes())
        files = report["files"]
        for f in files:
            if f in {
                "basket.parquet",
                "services.parquet",
                "measures.parquet",
                "before_services.parquet",
            }:
                verify(source / f, files[f])
        if i == 0:
            db.read_parquet(
                verify(INVENTORY, report["coverage"]["inventory"])
            ).create_view("inventory")
            equal(
                db,
                "from published",
                "select state,county,plan_id,network from inventory where year=2027",
            )
            totals = q(
                """select count(*),count(distinct (state,plan_id)),countif(status='priced'),count(distinct (state,plan_id)) filter(status='priced') from inventory where year=2027"""
            ).fetchall()[0]
            db.read_parquet(str(source / "basket.parquet")).create_view("basket")
            q(
                "create table codes as select code,row_number() over(order by code)::int idx from basket"
            )
            require(
                q("select count(distinct code) from codes").fetchall()[0] == (256,),
                "Code universe",
            )
        else:
            equal(
                db,
                "select code from codes",
                f"select code from '{source}/basket.parquet'",
            )
        db.read_parquet(str(source / "measures.parquet")).create_view(
            "listings", replace=True
        )
        equal(
            db,
            "from published",
            "select state,county,plan_id,network from listings where not candidate",
        )
        services = f"from '{source}/services.parquet'"
        if "before_services.parquet" in files:
            before = f"'{source}/before_services.parquet'"
            services += f" where state not in (select state from {before}) union all from {before}"
        rows = q(f"""with masks as (
        select state,county,network,bitstring_agg(idx,1,256)::varchar bits
        from ({services}) join codes using(code) group by all)
        select state,fips,plan_id,network,local_services,bits
        from listings left join masks using(state,county,network) where not candidate""").fetchall()
        results.append(unpack(rows))
    return (
        dict(
            zip(
                ("listings", "plans", "priced_listings", "priced_plans"),
                totals,
                strict=True,
            )
        ),
        results,
        files["services.parquet"],
    )


def unpack(rows):
    result = {}
    for st, fips, plan, network, count, bits in rows:
        key = st, fips, plan
        mask = int(bits or "0", 2)
        require(
            fips and key not in result and mask.bit_count() == count,
            f"Service reconciliation {key} {mask.bit_count()} versus {count}",
        )
        result[key] = (mask, network)
    return result


def current(db, states, baseline):
    manifest = json.loads(Path(verify(EXPORT / "manifest.json", MANIFEST)).read_bytes())
    index = manifest["service_index"]
    require(
        manifest["private"]
        and index["baseline"] == baseline
        and states - {"ME"} == index["markets"].keys() == manifest["coverage"].keys(),
        "Candidate market or basis",
    )
    db.read_parquet(verify(EXPORT / "basket.parquet", index["codes"])).create_view(
        "private_codes"
    )
    equal(db, "select code from codes", "select code from private_codes")
    result = {}
    direct = Counter()
    for st in sorted(index["markets"]):
        root = EXPORT / st
        db.read_parquet(
            verify(root / "coverage.parquet", manifest["coverage"][st])
        ).create_view("cover", replace=True)
        db.read_parquet(
            verify(root / "services.parquet", index["markets"][st])
        ).create_view("svc", replace=True)
        rows = db.execute("""with masks as (
            select state,year,county,plan_id,min(network) network,bitstring_agg(idx,1,256)::varchar bits,count(*) n,
            countif(direct_match) d,countif(direct_negotiated) neg,count(distinct network) routes
            from svc left join codes using(code) group by all)
            select state,county,plan_id,network,priced_services,bits,year,n,d,neg,routes,direct_services,direct_negotiated,basket_size
            from cover full join masks using(state,year,county,plan_id)""").fetchall()
        for state, _, plan, _, count, _, year, n, d, neg, routes, ds, dn, size in rows:
            require(
                st == state
                and year == 2027
                and size == 256
                and (n or 0) == count
                and (d or 0) == ds
                and (neg or 0) == dn
                and (routes or 0) <= 1,
                f"Candidate details {plan}",
            )
            direct.update(units=ds, negotiated=dn, priced_listings=int(ds > 0))
        result.update(unpack(r[:6] for r in rows))
    return result, direct


def totals(rows):
    return {
        "listings": len(rows),
        "plans": len({(st, p) for st, _, p in rows}),
        "priced_plans": len(
            {(st, p) for (st, _, p), (mask, _) in rows.items() if mask}
        ),
        "priced_listings": sum(bool(mask) for mask, _ in rows.values()),
        "units": sum(mask.bit_count() for mask, _ in rows.values()),
    }


def delta(a, b):
    by_state = defaultdict(Counter)
    by_scope = defaultdict(Counter)
    for key in a.keys() | b.keys():
        left, ln = a.get(key, (0, None))
        right, rn = b.get(key, (0, None))
        scope = (
            "added_listing"
            if key not in a
            else "absent_listing"
            if key not in b
            else "common_priced_same_network"
            if left and right and ln == rn
            else "common_other"
        )
        counts = {
            "listings": 1,
            "left": left.bit_count(),
            "right": right.bit_count(),
            "lost": (left & ~right).bit_count(),
            "gained": (right & ~left).bit_count(),
            "kept": (right & left).bit_count(),
            "first": int(not left and bool(right)),
            "last": int(bool(left) and not right),
        }
        by_state[key[0]].update(counts)
        by_scope[scope].update(counts)
    return {
        "total": sum(by_scope.values(), Counter()),
        "scope": by_scope,
        "states": by_state,
    }


def run():
    with (
        reservation(2_000_000),
        duckdb.connect(
            config={
                "threads": 1,
                "max_temp_directory_size": "0GB",
                "memory_limit": "400MB",
                "preserve_insertion_order": False,
            }
        ) as db,
    ):
        states = catalog(db)
        release, (early, late), baseline = old(db)
        candidate, direct = current(db, states, baseline)
        report = {
            "commit": COMMIT,
            "web": WEB,
            "hf": HF,
            "manifest": MANIFEST,
            "export": EXPORT.name,
            "excluded_market": "ME document proof only, no county-based service export",
            "production_markets_2027": sorted({k[0] for k in late}),
            "candidate_markets_2027": sorted({k[0] for k in candidate}),
            "checks": SCORES,
            "release_all_codes": release,
            "frozen": totals(early),
            "rescored": totals(late),
            "private_candidate": totals(candidate),
            "candidate_direct": direct,
            "frozen_to_rescored": delta(early, late),
            "rescored_to_candidate": delta(late, candidate),
            "frozen_to_candidate": delta(early, candidate),
            "limits": [
                "Local publication receipts, no current remote check.",
                "2027 exact state, FIPS, plan ID, code. ID replacements count as loss and gain.",
                "Presence includes historical and inferred records. Underlying source eligibility differs. No raw rate or billing validation.",
            ],
        }
        out = (
            Path(
                tempfile.mkdtemp(
                    prefix="production-comparison-",
                    dir=data_directory(REPORTS / "national-coordination/integration"),
                )
            )
            / "comparison.json"
        )
        out.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
        print(out, hashfile(out))
        for k in (
            "release_all_codes",
            "frozen",
            "rescored",
            "private_candidate",
            "candidate_direct",
            "frozen_to_rescored",
            "rescored_to_candidate",
            "frozen_to_candidate",
        ):
            print(k, report[k].get("total", report[k]))


if __name__ == "__main__":
    run()
