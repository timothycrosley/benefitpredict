"""Additive, dated pricing evidence. Never replace the production price table.

The orchestrator holds wa_storage.reservation while calling build. For a
standalone guarded staging run use python -m scripts.additive_prices.
"""

import gzip
import json
import tempfile
from pathlib import Path

import duckdb

from scripts.broad_release import scanner
from scripts.marketplace_tx_taxonomy_hold import AUDIT, bc
from scripts.marketplace_tx_taxonomy_hold import PIN as TX_PIN
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

STAGE = ROOT / "staging/national-coverage"
PARENT = STAGE / "participation-zwptuwcg"
PIN = "1bc148317a812c8abc0d7896eaf41841260de1a5d7667152861900d936721c69"
SERVICE = STAGE / "comparison-15_wd4ub"
INDEX_PIN = "72f6d1036224a260be933c7eac6d3c7cd5f77fa36af45c8415b56083d0903834"
ND = STAGE / "nd-professional-ffa4cctm/prices.parquet"
ND_PIN = "af70216f3dea917eb384c6703c62645c4a97e472d36e42d4f6e831bd763281b6"
FIELDS = [
    "network",
    "code",
    "provider",
    "city",
    "basis",
    "role",
    "modifier",
    "cents",
    "snapshot",
    "directory_date",
    "source_sha",
    "billing_class",
    "setting",
    "disclosure_level",
    "expiration_date",
    "service_codes",
]
COLUMNS = ["state", "year", "county", "plan_id", *FIELDS]
WEB = ["plans", *FIELDS]
DIRECT = {"FL", "IN", "NH", "TX"}
CFG = {
    "threads": 1,
    "memory_limit": "440MB",
    "max_temp_directory_size": "0GB",
    "preserve_insertion_order": False,
}
DNU = "(^|[^a-z])dnu([^a-z]|$)|do not use|do not bill|never use|test provider|unknown provider"
SCOPE = {
    "plan": "Exact plan disclosure and directory evidence at the recorded dates.",
    "product": "Inferred product association only. No plan-specific contract established.",
    "limits": "Historical disclosed amounts in cents. Not patient estimates or guarantees of current participation, price, or service location. Missing terms are unknown. Year 9999 is a publisher sentinel.",
}


def checked(path, sha):
    require(hashfile(path) == sha, "Changed evidence " + path.name)
    return path


def load(d, st, source, index):
    f = SERVICE / st / "services.parquet"
    d.read_parquet(checked(f, index["markets"][st])).create_view("service_index")
    if st == "ND":
        d.read_parquet(checked(ND, ND_PIN)).create_view("nd")
        require(
            not d.execute("""select 1 from nd where (tier='IN-NETWORK' and confidence='inferred product match'
            and arrangement='ffs') is not true limit 1""").fetchall(),
            "ND scope",
        )
        d.execute("""create view original as select state_code as state,plan_year as "year",county,plan_id,
        network,code,provider,city,basis,role,modifier,cents::bigint cents,updated::date as snapshot,
        checked::date as directory_date,digest as source_sha,billing_class,setting,'product' as disclosure_level,
        expiry::date as expiration_date,pos as service_codes from nd""")
    else:
        f = PARENT / st / "participation.parquet"
        d.read_parquet(checked(f, source["states"][st]["sha256"])).create_view(
            "original"
        )
        require(
            d.execute("select count(*) from original").fetchall()[0][0]
            == sum(r["price_links"] for r in source["states"][st]["stats"]),
            "Row drift",
        )
    require(d.table("original").columns == COLUMNS, "Unexpected price schema")
    veto = []
    if st == "TX":
        audit = json.loads(checked(AUDIT / "audit.json", TX_PIN).read_bytes())
        for label in bc.REPORTS:
            f = AUDIT / f"{label}-deltas.parquet"
            network, sha = bc.audit.PANELS[label][-2:]
            d.read_parquet(checked(f, audit[label]["pins"]["deltas"])).create_view(
                label
            )
            veto.append(
                f"""select '{network}' as network,'{sha}' as source_sha,{bc.KEY} from {label}"""
            )
    return veto


def qualify(d, st, veto):
    q = d.execute
    q("""create temp table routes as select state,year,county,plan_id,network,code,
         unnest(string_split(source_digests,',')) as source_sha,
         case when direct_match and route='exact' and not inferred_product then 'plan'
              when inferred_product and not direct_match then 'product' end disclosure_level,
         direct_negotiated
         from service_index where direct_match or inferred_product""")
    require(
        not q(
            """select 1 from routes where disclosure_level is null or source_sha is null limit 1"""
        ).fetchall(),
        "Ambiguous service evidence",
    )
    if veto:
        q("create temp table veto as " + " union all ".join(veto))
        q(f"""create view classified as select o.*,case
           when v.source_sha is not null then 'taxonomy' else '' end as exclusion
           from original o left join veto v using(network,source_sha,{bc.KEY})""")
    else:
        q("create view classified as select *,'' as exclusion from original")
    # No raw IDs, ZIP details, procedure descriptors or internal group suffixes.
    q(f"""create temp table labels as select distinct provider as raw_name,
        case when regexp_matches(lower(provider),'{DNU}') or regexp_matches(provider,'^[*][[:alnum:]]{{4}}$') then null
        when starts_with(provider,'*') then trim(substr(provider,2))
        else trim(split_part(provider,'*',1)) end display_name from original""")
    q("""create view candidate as select c.* exclude(exclusion) replace(l.display_name as provider),
        case when exclusion!='' then exclusion when l.display_name is null then 'invalid_label' else '' end hold
        from classified c join labels l on c.provider=l.raw_name""")
    total = q("select count(*) from original").fetchall()[0][0]
    counts = dict(q("select hold,count(*) from candidate group by all").fetchall())
    require(sum(counts.values()) == total, "Changed input multiplicity")
    if veto:
        require(counts.get("taxonomy") == 9711, "TX hold drift")
    q("create view eligible as select * exclude(hold) from candidate where hold=''")
    require(
        not q(
            """select 1 from candidate where hold<>'' and disclosure_level='plan' limit 1"""
        ).fetchall(),
        "Direct link lost",
    )
    require(
        not q(
            """select 1 from eligible where (state=? and year=2027 and regexp_full_match(county,'[0-9]{5}')
        and regexp_full_match(plan_id,'[0-9]{5}[A-Z]{2}[0-9]{7}') and substr(plan_id,6,2)=state
        and regexp_full_match(network,'[0-9A-Za-z:._-]+') and regexp_full_match(code,'[0-9]{5}|[A-CE-Z][0-9]{4}')
        and regexp_full_match(source_sha,'[a-f0-9]{64}') and cents>0 and basis in ('fee schedule','negotiated')
        and role!='' and modifier='' and billing_class in ('professional','institutional') and setting in ('outpatient','both')
        and snapshot between date '2025-12-25' and date '2026-12-25'
        and directory_date between date '2025-12-25' and date '2026-12-25'
        and (expiration_date is null or expiration_date>=date '2027-01-01')
        and (service_codes is null or regexp_full_match(service_codes,'[A-Z0-9 ,.-]*'))
        and disclosure_level in ('plan','product')) is not true limit 1""",
            [st],
        ).fetchall(),
        "Invalid price scope " + st,
    )
    q("""create temp table observed as select state,year,county,plan_id,network,code,source_sha,disclosure_level,
       bool_or(basis='negotiated') negotiated from original group by all""")
    require(
        not q("""select 1 from observed o anti join routes r on o.state=r.state and o.year=r.year and o.county=r.county
        and o.plan_id=r.plan_id and o.network=r.network and o.code=r.code and o.source_sha=r.source_sha
        and o.disclosure_level=r.disclosure_level and (o.disclosure_level!='plan' or o.negotiated=r.direct_negotiated)
        limit 1""").fetchall(),
        "Unverified price scope " + st,
    )
    require(
        not q(
            """from routes anti join observed using(state,year,county,plan_id,network,code,source_sha,disclosure_level) limit 1"""
        ).fetchall(),
        "Missing route " + st,
    )
    require(
        not q("""select 1 from eligible where provider='' or city='' or city is null
        or regexp_matches(provider||' '||city,'[<>@[:cntrl:]]|[0-9]{7,}|[0-9]{2}-[0-9]{7}') limit 1""").fetchall(),
        "Unsafe display label",
    )
    return counts


def batches(d, maximum=250000):
    keys = []
    n = 0
    for code, size in d.execute(
        "select code,count(*) from original group by code order by code"
    ).fetchall():
        if n and n + size > maximum:
            yield keys
            keys, n = [], 0
        keys.append(code)
        n += size
    if keys:
        yield keys


def compact(d, work):
    q = d.execute
    files = []
    for i, codes in enumerate(batches(d)):
        f = work / f"{i:04d}.parquet"
        # Keep distinct conditions and sources even for identical displayed cents.
        q(
            f"""copy (select county,{",".join(FIELDS)},list_sort(list_distinct(list(plan_id))) as plans
           from eligible where code between ? and ? group by all order by code,network,county,provider,city,role,basis,modifier,cents,snapshot,directory_date,source_sha,billing_class,setting,disclosure_level,expiration_date,service_codes,plans)
           to ? (format parquet,compression zstd)""",
            [codes[0], codes[-1], str(f)],
        )
        files.append(str(f))
    d.read_parquet(files).create_view("grouped")


def write_chunks(d, out, st):
    fields = ",".join(FIELDS)
    # Ordered small batches avoid ever sorting an expanded state in memory.
    counts = d.execute(
        "select county,sum(len(plans)),count(*) from grouped group by all order by 1"
    ).fetchall()
    pending = []
    n = 0
    info = {}
    for index, (county, links, size) in enumerate(counts):
        pending.append((county, links))
        n += size
        if n < 35000 and index < len(counts) - 1:
            continue
        cur = d.execute(
            f"""select county,plans,{fields} from grouped
            where county between ? and ? order by county,code,network,provider,city,role,
             basis,modifier,cents,snapshot,directory_date,source_sha,billing_class,setting,
             disclosure_level,expiration_date,service_codes,plans""",
            [pending[0][0], pending[-1][0]],
        )
        parts = {c: [] for c, _ in pending}
        for c, *row in cur.fetchall():
            parts[c].append(row)
        for c, expected in pending:
            rows = parts.pop(c)
            require(sum(len(row[0]) for row in rows) == expected, "County size drift")
            item = {"state": st, "year": 2027, "county": c, "fields": WEB, "rows": rows}
            target = out / st / (c + ".json.gz")
            data = json.dumps(
                item,
                default=str,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode()
            target.write_bytes(gzip.compress(data, compresslevel=4, mtime=0))
            require(
                gzip.decompress(target.read_bytes()) == data, "Corrupt county chunk"
            )
            info[c] = {
                "path": target.relative_to(out).as_posix(),
                "rows": expected,
                "groups": len(rows),
                "bytes": target.stat().st_size,
                "sha256": hashfile(target),
            }
        pending, n = [], 0
    return info


def export(d, out, st, counts):
    folder = out / st
    folder.mkdir(mode=0o700)
    dest = folder / "participation.parquet"
    q = d.execute
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        compact(d, Path(tmp))
        q(
            f"""copy (select ?::varchar as state,2027 as "year",county,unnest(plans) as plan_id,
           {",".join(FIELDS)} from grouped) to ? (format parquet,compression zstd)""",
            [st, str(dest)],
        )
        d.read_parquet(str(dest)).create_view("pack")
        counties = write_chunks(d, out, st)
        amount, direct, key_count, direct_keys, negotiated, pairs, direct_pairs = (
            q("""select sum(n),
            coalesce(sum(n) filter(lvl='plan'),0),count(*),countif(lvl='plan'),
            countif(lvl='plan' and negotiated),count(distinct(plan_id,county)),
            count(distinct(plan_id,county)) filter(lvl='plan')
            from (select plan_id,county,code,disclosure_level lvl,count(*) n,bool_or(basis='negotiated') negotiated
            from pack group by all)""").fetchall()[0]
        )
        require(
            sum(c["rows"] for c in counties.values()) == amount <= counts[""],
            "Unexpected deduplication",
        )
        require((direct > 0) == (st in DIRECT), "Direct market drift")
        require(d.table("pack").columns == COLUMNS, "Parquet field drift")
        return {
            "rows": amount,
            "plan_rows": direct,
            "product_rows": amount - direct,
            "listing_services": key_count,
            "plan_services": direct_keys,
            "product_services": key_count - direct_keys,
            "plan_negotiated_services": negotiated,
            "listings": pairs,
            "plan_listings": direct_pairs,
            "input_rows": sum(counts.values()),
            "deduplicated": counts[""] - amount,
            "held_taxonomy": counts.get("taxonomy", 0),
            "held_label": counts.get("invalid_label", 0),
            "parquet": dest.relative_to(out).as_posix(),
            "bytes": dest.stat().st_size,
            "sha256": hashfile(dest),
            "counties": counties,
        }


def build(out: Path):
    """Caller holds reservation on the verified SSD through the complete build."""
    out = data_directory(out)
    require(not any(out.iterdir()), "Expected empty private destination")
    src = json.loads(checked(PARENT / "manifest.json", PIN).read_bytes())
    index = json.loads(checked(SERVICE / "manifest.json", INDEX_PIN).read_bytes())[
        "service_index"
    ]
    states = {}
    files = {}
    scan = scanner()
    for st in sorted({*src["states"], "ND"}):
        with duckdb.connect(config=CFG) as d:
            counts = qualify(d, st, load(d, st, src, index))
            for (name,) in d.execute(
                "select distinct display_name from labels where display_name is not null union select distinct city from original"
            ).fetchall():
                scan.string(name)
            states[st] = entry = export(d, out, st, counts)
        files[entry["parquet"]] = entry["sha256"]
        for part in entry["counties"].values():
            files[part["path"]] = part["sha256"]
    totals = {
        k: sum(v[k] for v in states.values())
        for k in entry
        if isinstance(entry[k], int)
    }
    totals["counties"] = sum(len(v["counties"]) for v in states.values())
    totals["web_bytes"] = sum(
        p["bytes"] for v in states.values() for p in v["counties"].values()
    )
    require(
        (
            totals["plan_listings"],
            totals["plan_services"],
            totals["plan_negotiated_services"],
        )
        == (1279, 92686, 72),
        "Lost direct evidence",
    )
    result = {
        "schema": 1,
        "source_sha256": PIN,
        "service_manifest_sha256": INDEX_PIN,
        "nd_sha256": ND_PIN,
        "taxonomy_sha256": TX_PIN,
        "fields": WEB,
        "parquet_fields": COLUMNS,
        "scope": SCOPE,
        "states": states,
        "files": files,
        "totals": totals,
    }
    (out / "manifest.json").write_text(
        json.dumps(result, sort_keys=True, indent=2) + "\n"
    )
    return result


if __name__ == "__main__":
    import os

    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(1_000_000_000):
        folder = Path(
            tempfile.mkdtemp(prefix="additive-prices-", dir=data_directory(STAGE))
        )
        print(folder, flush=True)
        summary = build(folder)
        print(summary["totals"], hashfile(folder / "manifest.json"))
