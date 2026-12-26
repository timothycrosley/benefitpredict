"""Offline BFT evidence probe. No inventory updates, rate transfer or publication."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import duckdb

from scripts import marketplace_bcbstx as tx
from scripts import marketplace_bcbstx_choices as choices
from scripts import marketplace_hcsc_rules as rules
from scripts.marketplace_benchmark_check import snapshot
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, reservation

TARGETS = {"33602TX0461116": ("48061", 103), "33602TX0461120": ("48215", 138)}
DIR = ROOT / "reports/national-discovery/bcbstx-8mfk_zg0"
PIN = "3a9674aa3db5c11ba68454a0c250237bd51fd73c2e8029e323358b3fe0e350b5"
LABEL, TIER, _, NET, SHA = tx.PANELS["BFT"]


def pinned(path, digest):
    require(
        path.stat().st_size < 8_000_000 and hashfile(path) == digest,
        "BFT evidence changed",
    )
    return path


def metadata(q):
    folder = choices.audit.META
    detail = json.loads(
        pinned(
            folder / "BFT-evidence.json", choices.audit.PANELS_SHA["BFT"]
        ).read_bytes()
    )
    raw = json.loads(pinned(DIR / "evidence.json", PIN).read_bytes())
    require(
        raw["manifest"] == tx.MANIFEST
        and raw["index"] == tx.IDX
        and raw["directory"] == detail["directory_sha256"]
        and detail["network"] == NET,
        "BFT panel changed",
    )
    require(
        {pid for pid, r in raw["plans"].items() if r["panel"] == "BFT" and r["hold"]}
        == TARGETS.keys(),
        "Changed title conflicts",
    )
    q.read_parquet(
        str(pinned(DIR / "directory.parquet", raw["directory"]))
    ).create_view("directory")
    for table in ("supported", "units", "catalog"):
        name = f"BFT-{table}.parquet"
        q.read_parquet(str(pinned(folder / name, detail["files"][name]))).create_view(
            table
        )
    sub, pin = choices.REPORTS["BFT"]
    path = folder.parent / sub
    conflict = json.loads(pinned(path / "manifest.json", pin).read_bytes())
    require(
        conflict["panel_hash"] == choices.audit.PANELS_SHA["BFT"]
        and conflict["network"] == NET
        and conflict["source_sha"] == SHA,
        "Conflict scope changed",
    )
    q.read_parquet(
        str(pinned(path / "rejected.parquet", conflict["files"]["rejected.parquet"]))
    ).create_view("rejected")
    return raw


def design(db, pid, county, rows, retail, raw):
    variant = pid + "-01"
    [(payload,)] = db.execute(
        "select payload from pharmacy_design where issuer_group='hcsc' and variant=?",
        (variant,),
    )
    proof = json.loads(payload)
    [(sbc, formulary, manifest)] = db.execute(
        "select sbc,formulary,manifest from library_design where state='TX' and plan=? and variant=?",
        (pid, variant),
    )
    require(
        manifest == rules.PINS["TX"][4]
        and proof["counties"] == [county]
        and proof["sha"] == rules.PINS["TX"][2]
        and proof["source"] == tx.BASE + "plan_tx-1.json"
        and raw["files"][proof["source"]] == proof["sha"],
        "Design receipt drift",
    )
    require(
        len(rows) == 4
        and all(r["network"] == [{"network_tier": TIER}] for r in rows)
        and len({r["summary_url"] for r in rows}) == 4
        and sorted({r["marketing_name"] for r in rows}) == raw["plans"][pid]["names"],
        "Plan labels or tiers changed",
    )
    match = rules.select(
        pid,
        proof["name"],
        {"id": variant, "source": sbc, "formulary": formulary},
        rows,
        retail,
    )
    require(
        match["issuer_name"] == "MyBlue Health Bronze - Champion HSA"
        and all(proof[k] == v for k, v in match.items()),
        "No unique standard title",
    )
    require(
        list(db.execute("select sha,basis from evidence where plan=?", (pid,)))
        == [(SHA, "network-name match")],
        "Disclosure route changed",
    )
    require(
        list(
            db.execute(
                "select county,name,network,current_services,direct,inferred_product from current_basket where plan=?",
                (pid,),
            )
        )
        == [(county, LABEL, NET, 0, 0, 0)],
        "Target already priced or changed",
    )
    return sbc


def witnesses(db, q, county, expected):
    peers = {
        p
        for p, n, inf in db.execute(
            """select plan,current_services,inferred_product from current_basket
        where plan>='33602TX046' and plan<'33602TX047' and network=? and county=?""",
            (NET, county),
        )
        if n == inf == expected
    }
    require(
        len(peers) == 5
        and peers
        == {
            p
            for (p,) in q.execute(
                "select plan_id from catalog where network=? and county=?",
                [NET, county],
            ).fetchall()
        },
        "County peers changed",
    )
    # No credit to any code with a rejected provider, even if others remain.
    result = q.execute(
        """with shared as (
        select code from units where state='TX' and network=? and county=? and plan_id in (from unnest(?))
        group by code having count(distinct plan_id)=5
    ), rejected_codes as (
        select distinct code from rejected where county=? and network=? and source_sha=?
    ), sites as (
        select distinct npi,shard,as_of from directory where panel='BFT' and kind='INDIVIDUAL'
    ), witnesses as (
        select distinct s.code from supported s semi join sites d
        on cast(s.npi as varchar)=d.npi and s.shard=d.shard and s.as_of=d.as_of
        where s.county=? and s.expires>=date '2027-01-01' and s.cents>0
    ) select count(*),count(r.code),count(*) filter(where r.code is null and w.code is not null)
        from shared left join rejected_codes r using(code) left join witnesses w using(code)""",
        [NET, county, sorted(peers), county, NET, SHA, county],
    ).fetchone()
    require(result[0] == expected, "Unexpected peer code count")
    return {
        "peers": len(peers),
        "shared_codes": result[0],
        "conflict_codes_held": result[1],
        "witnessed_peer_codes": result[2],
    }


def check(review):
    with reservation(0):
        before = snapshot(review)
        _, file, sha, retail_sha, _ = rules.PINS["TX"]
        records = rules.read(tx.RAW / file, sha)
        retail = rules.read(
            Path(__file__).resolve().parents[1] / "site/us/rx/retail/TX2027.json",
            retail_sha,
        )["hcsc"]
        with (
            closing(sqlite3.connect(before[0], uri=True)) as db,
            duckdb.connect(
                config={
                    "threads": 1,
                    "memory_limit": "256MB",
                    "max_temp_directory_size": "0GB",
                }
            ) as q,
        ):
            db.execute("pragma query_only=on")
            db.execute("pragma temp_store=memory")
            raw = metadata(q)
            results = {}
            for pid, (county, n) in TARGETS.items():
                rows = [
                    r for r in records if r["plan_id"] == pid and 2027 in r["years"]
                ]
                sbc = design(db, pid, county, rows, retail, raw)
                results[pid] = dict(
                    county=county, standard_sbc=sbc, **witnesses(db, q, county, n)
                )
        require(snapshot(review) == before, "Inventory changed")
        return {
            "private": True,
            "verified_gains": 0,
            "snapshot": "2026-11-16",
            "product_sha": SHA,
            "leads": results,
            "limits": "Historical peer witnesses only. No target-specific rate assignment. The pinned directory projection relied on the prior full-plan vector check. Revalidate raw participation, billing conflicts and plan applicability before integration.",
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path)
    print(json.dumps(check(parser.parse_args().review), indent=2))
