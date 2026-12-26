"""Supplement only the private reviewed Centene product panels with scoped POS rows."""

import json
from collections import Counter

from scripts.broad_roster import wa
from scripts.marketplace_oscar_choices import PIN as PARENT
from scripts.marketplace_pos_raw import BASE, PIN
from scripts.national_release import hashfile
from scripts.national_verify import require

RAW = BASE.parent / "pos-raw-br330sp9"
RAW_PIN = "220d4a2297ace0023529102a2aad7b176f19d4df7dd69013b5f8b4e1faf7ea86"


def checked(path, pin):
    require(hashfile(path) == pin, "Recovery proof changed")
    return json.loads(path.read_bytes())


def key(row):
    return (
        row["plan_id"],
        row["county"],
        row["provider"],
        row["city"],
        row["role"],
        row["code"],
        row["cents"],
        row["pos"],
    )


def validated_paths(db, d, path):
    db.execute("drop table if exists recovered_pos")
    if hashfile(path / "manifest.json") != PARENT:
        return
    meta = checked(BASE / "summary.json", PIN)
    raw = checked(RAW / "summary.json", RAW_PIN)
    additions = []
    ledger = []
    for panel, r in meta.items():
        n = r["role_compatible_delta"][0]
        if not n:
            continue
        digest = r["source"]
        receipt = raw[digest]
        require(
            hashfile(RAW / (digest + ".jsonl")) == receipt["proof"],
            "Raw line proof drift",
        )
        sample = checked(RAW / (panel + ".json"), receipt["panels"][panel]["sha"])
        proof = [x for x in sample if x["recovered"]]
        require(
            len(proof) == n
            and all(
                x["raw_scope"] == "unique"
                and x["raw_cents"] == [x["cents"]]
                and not x["unknown"]
                and any(
                    role == x["role"] and not modifier and x["pos"] in places
                    for role, modifier, places in wa.rules(
                        "CPT" if x["code"].isdigit() else "HCPCS", x["code"]
                    )
                )
                and x["displayable"]
                and x["agrees"]
                and x["pos"] in x["original_places"].split(",")
                for x in proof
            ),
            "Ambiguous original",
        )
        parquet = BASE / (panel + "-useful.parquet")
        require(hashfile(parquet) == r["files"][parquet.name], "Projection drift")
        rows = d.execute(
            """select plan_id,county,provider,city,role,code,cents,service_codes
            from read_parquet(?) where network=? and source_sha=? and state=? and year=2027
            and disclosure_level='product' and basis='negotiated' and billing_class='professional'
            and modifier='' and setting='outpatient' and expiration_date>=date '2027-01-01'
            and snapshot<=date '2026-12-25' and directory_date between date '2025-12-25' and date '2026-12-25'
            and cents>0""",
            [str(parquet), r["network"], digest, panel[:2]],
        ).fetchall()
        require(
            len(rows) == len(set(rows)) == n
            and Counter(rows) == Counter(map(key, proof)),
            "Scope mismatch",
        )
        additions.append(str(parquet))
        ledger.append(
            (
                panel,
                r["network"],
                digest,
                n,
                r["combined"][1] - r["old"][1],
                str(parquet),
                r["files"][parquet.name],
            )
        )
    require(
        sum(x[3] for x in ledger) == 2056 and sum(x[4] for x in ledger) == 376,
        "Recovery drift",
    )
    db.execute(
        "create table recovered_pos(panel primary key,network,sha,links,extra_units,path,proof)"
    )
    db.executemany("insert into recovered_pos values(?,?,?,?,?,?,?)", ledger)
    return additions


def build():
    import sqlite3
    import tempfile
    from pathlib import Path

    import duckdb

    from scripts.wa_storage import ROOT, data_directory, reservation

    parent = ROOT / "staging/national-coverage/participation-zwptuwcg"
    with (
        reservation(150_000_000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "800MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="price-recovery-",
                dir=data_directory(root / "reports/national-coordination/integration"),
            )
        )
        with sqlite3.connect(":memory:") as db:
            files = validated_paths(db, d, parent)
            ledger = db.execute("select * from recovered_pos").fetchall()
        meta = checked(BASE / "summary.json", PIN)
        reports = checked(RAW / "summary.json", RAW_PIN)
        totals = Counter()
        summary = {}
        manifest = {}
        for panel, r in meta.items():
            sha = r["source"]
            receipt = reports[sha]
            require(
                hashfile(RAW / (sha + ".jsonl")) == receipt["proof"], "Terms changed"
            )
            rows = checked(RAW / (panel + ".json"), receipt["panels"][panel]["sha"])
            obs = BASE / (panel + "-observations.parquet")
            require(hashfile(obs) == r["files"][obs.name], "Observations drift")
            manifest[panel] = {
                "network": r["network"],
                "digest": sha,
                "evidence": r["evidence"],
                "observations": str(obs),
                "proof": r["files"][obs.name],
                "raw_terms": str(RAW / (sha + ".jsonl")),
                "terms_sha": receipt["proof"],
            }
            sample = Counter()
            for row in rows:
                sample[
                    ("recovered" if row["recovered"] else "held")
                    + "_"
                    + row["raw_scope"]
                ] += 1
            totals.update(sample)
            summary[panel] = {
                **{
                    k: r[k]
                    for k in ("before", "old", "corrected", "combined", "waterfall")
                },
                "raw_sample": sample,
            }
        dest = out / "recovered.parquet"
        d.read_parquet(files).create_view("additional")
        evidence = [str(RAW / (panel + ".json")) for panel, *_ in ledger]
        d.execute(
            """copy (select a.*,e.npi,e.org,e.original_places,
             'product inference' as plan_scope,'unverified' as service_site,
             'historical disclosure' as time_scope,false as patient_estimate
             from additional a join read_json_auto(?,format='array',columns={
                 plan_id:'VARCHAR',county:'VARCHAR',provider:'VARCHAR',city:'VARCHAR',role:'VARCHAR',
                 code:'VARCHAR',cents:'BIGINT',pos:'VARCHAR',npi:'VARCHAR',org:'VARCHAR',
                 original_places:'VARCHAR',recovered:'BOOLEAN'}) e
             using(plan_id,county,provider,city,role,code,cents)
             where e.recovered and a.service_codes=e.pos)
             to ? (format parquet,compression zstd)""",
            [evidence, str(dest)],
        )
        numbers = d.execute(
            """select count(*),count(distinct (plan_id,county,code)),
            count(distinct (plan_id,county)),count(distinct (network,npi,org,code,service_codes))
            from read_parquet(?)""",
            [str(dest)],
        ).fetchone()
        require(numbers == (2056, 975, 764, 125), "Recovered linkage drift")
        held = out / "reviewed-alternatives.parquet"
        samples = [str(RAW / (k + ".json")) for k in meta]
        d.execute(
            """copy (select * exclude(filename),regexp_extract(filename,'/([^/]+)[.]json$',1) panel,
            list_min(raw_cents) low_cents,list_max(raw_cents) high_cents,
            'observed amounts only' as applicability,false as patient_estimate
            from read_json_auto(?,format='array',filename=true,columns={
             plan_id:'VARCHAR',county:'VARCHAR',provider:'VARCHAR',city:'VARCHAR',role:'VARCHAR',
             code:'VARCHAR',cents:'BIGINT',pos:'VARCHAR',npi:'VARCHAR',org:'VARCHAR',
             original_places:'VARCHAR',recovered:'BOOLEAN',raw_cents:'BIGINT[]',raw_scope:'VARCHAR',
             stratum_size:'BIGINT',reason:'VARCHAR',shared_label:'BOOLEAN',different_prices:'BOOLEAN'})
            where not recovered) to ? (format parquet,compression zstd)""",
            [samples, str(held)],
        )
        report = {
            "private": True,
            "parent": PARENT,
            "panels": manifest,
            "screen": PIN,
            "raw": RAW_PIN,
            "proof": {x.name: hashfile(x) for x in [dest, held]},
            "raw_counts": totals,
            "links": numbers[0],
            "link_units": numbers[1],
            "listings": numbers[2],
            "distinct_scopes": numbers[3],
            "incremental_service_keys": sum(x[4] for x in ledger),
            "verified_gains": 0,
            "scope": "Historical product-linked disclosed amounts only. No current plan, site, claim or patient price attribution. Raw terms are indexed by panel, code, NPI, billing key and POS. A range is the observed set of contracted alternatives, not a prediction interval.",
            "waterfall": summary,
        }
        (out / "report.json").write_text(json.dumps(report, indent=2))
        print(out, hashfile(out / "report.json"), totals)


if __name__ == "__main__":
    build()
