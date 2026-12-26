"""Reconcile private any-price counts against eligible offering keys.

The original coverage inventory counts county/network combinations even when
the only source is a UHC institutional inpatient schedule. Do not turn that
legacy status into verified coverage. Keep reviewed additions at listing grain.
"""

import hashlib
import json
from functools import lru_cache
from pathlib import Path

import duckdb

from benefitpredict._inpatient import INPATIENT
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

SCORE_SHA = "46d9f19272aa6eb98311e81d6cbaeaf28ea9cacd237753bba656abe1eafc9ee6"
LINK_SHA = "45d1a6e37aa87fa5813925d5b9351cf4696644c4c748ef8f6ec2a70ee0a42014"
KEY_SHA = "ab592a0760c072ae839d5751d6f85000f57dd3f49dc927ca2e9c00f4d96d28d6"
EXGN_SHA = "6ee377f139e6b3d73c6934be7f1a21ea94f8014e0917eb1ed126b24715716e54"


def pinned(db, query, expected):
    keys = db.execute(query + " order by all").fetchall()
    require(
        hashlib.sha256(json.dumps(keys, separators=(",", ":")).encode()).hexdigest()
        == expected,
        "Frozen listing set drift",
    )
    return frozenset(keys)


@lru_cache(maxsize=1)
def frozen(score, links):
    """Only project county and network columns from the supplemental prices."""
    path = score / "report.json"
    require(
        hashfile(path) == SCORE_SHA
        and hashfile(links / "facilities.parquet") == LINK_SHA,
        "Any-price source drift",
    )
    meta = json.loads(path.read_bytes())
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "320MB", "max_temp_directory_size": "0GB"}
    ) as d:
        for name in ("measures", "new_local", "continuity", "services"):
            p = score / (name + ".parquet")
            require(hashfile(p) == meta["files"][p.name], "Frozen score input drift")
            d.read_parquet(str(p)).create_view(name)
        d.read_parquet(str(links / "facilities.parquet")).create_view("facilities")
        d.execute("create temp view base as from measures where candidate")
        d.execute(
            "create temp view exgn as select distinct state,route as network,sha from facilities where route is not null"
        )
        require(
            {h for (h,) in d.execute("select distinct sha from exgn").fetchall()}
            <= INPATIENT,
            "Unexpected route type",
        )
        require(
            not d.execute(
                "select 1 from services join exgn using(state,network) limit 1"
            ).fetchone(),
            "EXGN route includes basket services",
        )
        terms = [
            "select state,plan_id,county from base where original_status='priced'",
            "select state,plan_id,county from continuity",
            "select state,plan_id,county from new_local",
        ]
        for state in ("TX", "FL", "NY", "GA"):
            build = (
                "ny-exchange-l95ysgc3"
                if state == "NY"
                else meta["billing"]["candidate"]
            )
            folder = ROOT / "staging/national-coverage" / build / state
            expected = meta["integrated"][state]["sha256"]["prices.parquet"]
            require(
                json.loads((folder / "snapshot.json").read_bytes())["sha256"][
                    "prices.parquet"
                ]
                == expected,
                "Supplement snapshot mismatch",
            )
            d.read_parquet(str(folder / "prices.parquet")).create_view("supp_" + state)
            terms.append(f"""select state,plan_id,county from base semi join supp_{state} using(county,network)
                            where state='{state}' and evidence='inferred product match'""")
        d.execute("create temp table priced as " + " union ".join(terms))
        raw = pinned(d, "select * from priced", KEY_SHA)
        exgn = pinned(
            d,
            "select state,plan_id,county from priced join base using(state,plan_id,county) join exgn using(state,network)",
            EXGN_SHA,
        )
        require(
            len(raw) == meta["combined_offerings"]
            and len(exgn) == 5532
            and exgn <= raw,
            "Frozen count drift",
        )
        return raw, exgn


def counts(keys):
    return {"offerings": len(keys), "plans": len({(s, p) for s, p, _ in keys})}


def reconcile(raw, exgn, reviewed, additional_holds=()):
    """Subtract disjoint unresolved keys. A second service can preserve a plan."""
    require(exgn <= raw, "Unknown frozen EXGN key")
    others = set(additional_holds)
    require(
        others <= raw and not others.intersection(exgn),
        "Unmatched or overlapping supplemental holds",
    )
    held = exgn - reviewed
    unresolved = others - reviewed
    current = (raw - held - unresolved) | reviewed
    require(
        len(current) == len(raw) - len(held) - len(unresolved) + len(reviewed - raw),
        "Non-disjoint adjustment",
    )
    return current, {
        "raw": counts(raw),
        "inherited_exgn": counts(exgn),
        "held_exgn": counts(held),
        "held_other": counts(unresolved),
        "restored_exgn": counts(reviewed & exgn),
        "new_reviewed": counts(reviewed - raw),
    }


def overlap(db):
    """Match review scope to live offering keys, independent of report refresh."""
    if not db.execute(
        "select 1 from sqlite_master where name='rate_overlap_hold'"
    ).fetchone():
        return set(), set()
    held = set(db.execute("select state,plan_id,county from rate_overlap_hold"))
    # The held service counts describe the prior snapshot. Read replacements
    # from the same sources as current_basket.current_services.
    restored = set(
        db.execute("""select h.state,h.plan_id,h.county from rate_overlap_hold h
        join offering o on o.state=h.state and o.plan=h.plan_id and o.county=h.county
        where o.services>0""")
    )
    for state, pid, county in db.execute(
        "select distinct state,plan,county from product_component where new_service"
    ):
        if (state, pid, county) in held:
            restored.add((state, pid, county))
    return held, restored


def apply(db, expanded):
    """Adjust report fields only. Read from the live tables before basket refresh."""
    paths = dict(
        db.execute(
            "select name,version from imported where name in ('score','admissions')"
        )
    )
    raw, exgn = frozen(Path(paths["score"]), Path(paths["admissions"]))
    official = set(
        db.execute(
            "select state,plan,county from official_supply join offering using(state,county,plan) where network is not null"
        )
    )
    regional = set(
        db.execute("""select state,plan,county from offering where prior='missing route' and basis='inferred product match'
        and ((state in ('PA','NJ','NV') and network=issuer||':'||state||'N001:2027') or (state='ND' and network='37160:NDN001:2027') or (state='AL' and network='69461:AL:EXGN'))""")
    )
    combined = raw | official | regional
    require(
        len(combined) == len(raw) + len(official) + len(regional),
        "Supplemental listing overlap",
    )
    old = expanded.get(
        "any_price_unfiltered",
        {k: expanded["any_price_" + k] for k in ("plans", "offerings")},
    )
    require(old == counts(combined), "Any-price totals do not reconcile")
    reviewed = set(
        db.execute("""select distinct h.state,h.plan,h.county from hospital_unit h
       join offering o using(state,plan,county,network)
       join facility f using(state,plan,county,code,sha)
       where h.basket and not h.prior and f.routed and f.basket and f.route=h.network""")
    )
    if db.execute(
        "select 1 from sqlite_master where type='table' and name='billing_batch_unit'"
    ).fetchone():
        reviewed.update(
            db.execute(
                "select distinct state,plan,county from billing_batch_unit where new_service"
            )
        )
    held, restored = overlap(db)
    current, changes = reconcile(combined, exgn, reviewed | restored, held & combined)
    changes["overlap_outside_original"] = counts(held - combined)
    changes["overlap_restored"] = counts(held & (restored | reviewed))
    expanded["any_price_unfiltered"] = old
    expanded["any_price_adjustment"] = changes
    for name, n in counts(current).items():
        expanded["any_price_" + name] = n
    return expanded
