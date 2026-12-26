"""Offline Virginia links from 2027 Plan Finder to retained 2026 disclosures.

No price export. Scope and counts are research leads, never a verification of
2027 participation, rate applicability or provider identity.
"""

import argparse
import csv
import hashlib
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from benefitpredict.regions.wa.king.prices import tidy_name
from scripts.discovery_continuity import historical, load_areas, previous, unique
from scripts.discovery_rates import SHA, URL, digest, require
from scripts.discovery_va import INDEX_SHA, medical_file

SENTARA = "20507"
KAISER = "95185"
OSCAR = "25922"
OPTIMUM = "24251"
INDEX = {
    SENTARA: "aa160f0e76629b1f3af54a25f2cfab2afbd4aa5e1e8916793f125f62f90b2aae",
    KAISER: "bfa175cea69feeca8026e894aaf862b45f608fc9cbe2c92990852cdffed81b20",
    OSCAR: INDEX_SHA,
    OPTIMUM: "05ac404d765eb9459174bd23c7485e18debd161776904b82bd879a98da1cf641",
}
UHC_INDEX = "https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_Optimum-Choice-Inc-_index.json"
UHC_RATES = "9900642365c259e8031c3c367c324f094c6d05af8bcbca92670ed5eddb5ff185"
NETWORK = {
    SENTARA: "456a5715074e2dc3ff6a",
    KAISER: "3fc63c9f8c7866dc5d43",
    OSCAR: "aab97e847114acc65fef",
}
ADMISSIONS = "4aa7ee4ba8a9a7a4d84d502c4edf4aef61e3fcb8d8b6e248787b81f09f1a4cf5"
DATES = {
    SENTARA: "2026-12-01",
    KAISER: "2026-11-01",
    OSCAR: "2026-12-01",
    OPTIMUM: "2026-12-01",
}
BASIS = {
    SENTARA: {"fee schedule"},
    KAISER: {"derived", "negotiated"},
    OSCAR: {"negotiated"},
    OPTIMUM: {"negotiated"},
}


def get_index(root, local, h):
    if h == INDEX[OPTIMUM]:
        raw = local.read_bytes()
    else:
        path = root / "archive/blobs" / h[:2] / (h + ".json.zst")
        raw = subprocess.check_output(["zstdcat", path])
    require(hashlib.sha256(raw).hexdigest() == h, "Disclosure index changed")
    return json.loads(raw)


def index_urls(index, pid):
    issuer = pid[:5]
    if issuer == OSCAR:
        return [medical_file(index, pid[:10])["url"]], []
    name = {
        SENTARA: "SENTARA HEALTH PLANS",
        KAISER: "Kaiser Foundation Health Plan of Mid-Atlantic States",
        OPTIMUM: "Optimum-Choice-Inc-",
    }[issuer]
    found = set()
    extra = set()
    for group in index["reporting_structure"]:
        for p in group["reporting_plans"]:
            if (p["plan_id"], p["plan_id_type"].lower(), p["plan_market_type"]) != (
                pid[:10] if issuer == OPTIMUM else pid,
                "hios",
                "individual",
            ):
                continue
            require(p["issuer_name"] == name, "Issuer mismatch")
            if issuer == OPTIMUM and p["plan_name"] != "Virginia-Provider-Network":
                continue
            if issuer == SENTARA and p["plan_name"] != pid:
                extra.add(p["plan_name"])
                continue
            files = tuple(
                sorted(u["location"] for u in group.get("in_network_files", []))
            )
            if files:
                found.add(files)
    if not found and pid == "95185VA0530025":
        return [], []
    require(len(found) == 1, "Missing or ambiguous medical disclosure " + pid)
    urls = list(found.pop())
    require(len(urls) == (2 if issuer == SENTARA else 1), "Unexpected network files")
    return urls, sorted(extra)


def routes_for(root, local, sources, plans):
    refs = defaultdict(set)
    with sources.open() as f:
        for r in csv.DictReader(f):
            refs[r["source_without_query"]].add(r["sha256"])
    result = {}
    for issuer, h in INDEX.items():
        if issuer == OPTIMUM:
            toc = UHC_INDEX
        else:
            (toc,) = [u for u, digests in refs.items() if digests == {h}]
        index = get_index(root, local, h)
        for pid, p in plans.items():
            if p["issuer"] != issuer:
                continue
            urls, extra = index_urls(index, pid)
            require(all(len(refs[u]) == 1 for u in urls), "Missing or ambiguous digest")
            files = {u: next(iter(refs[u])) for u in urls}
            if issuer == OPTIMUM:
                require(set(files.values()) == {UHC_RATES}, "Optimum link changed")
            level = (
                (
                    "inferred product link"
                    if issuer in (OPTIMUM, OSCAR)
                    else "retained exact ID, inferred continuity"
                )
                if urls
                else "no exact ID"
            )
            result[pid] = {
                "index": toc,
                "index_sha256": h,
                "index_date": index["last_updated_on"],
                "files": files,
                "network": p["network"],
                "level": level,
                "other_index_labels": extra,
            }
    return result


def source_amounts(db, root, hashes, inputs):
    """Count overlaps in the retained local practice sample. Screen out ambiguous names."""
    paths = []
    for h, i in hashes.items():
        path = root / "compact/national-practices-20261220-both/VA" / (h + ".parquet")
        meta = root / "normalized/national-20261220" / h / "meta.json"
        for f in (path, meta):
            inputs[str(f)] = digest(f)
        require(
            json.loads(meta.read_bytes())["last_updated_on"] == DATES[i], "Rate vintage"
        )
        paths.append(str(path))
    db.read_parquet(paths, filename=True).create_view("compact")
    db.execute("create temp table names(practice varchar,provider varchar)")
    db.executemany(
        "insert into names values (?,?)",
        [
            (x, tidy_name(x))
            for (x,) in db.execute("select distinct practice from compact").fetchall()
        ],
    )
    db.execute("""create temp table sample as
    with directory as (from providers qualify count(*) over(partition by county,city,provider)=1),
    identified as (select c.*,provider,parse_filename(c.filename,true) as h from compact c join names using(practice)),
    unambiguous as (from identified qualify count(distinct org) over(partition by h,county,city,provider)=1)
    select distinct s.code,s.county,s.cents,provider_id,s.role,s.modifier,s.basis,h
    from unambiguous s join directory using(county,city,provider)""")
    sample = dict(db.execute("select h,count(*) from sample group by all").fetchall())
    matches = {}
    for (
        h,
        k,
        n,
        exact,
    ) in db.execute("""select h,p.network,count(*),countif(list_contains(p.cents,s.cents))
    from scoped p join sample s using(county,provider_id,code,role,modifier,basis)
    where list_contains(p.sources,s.h) group by all""").fetchall():
        require(
            k == NETWORK[hashes[h]] and 0 < exact == n <= sample[h],
            "Invalid source match",
        )
        matches[h] = {
            "sample_keys": sample[h],
            "released_keys": n,
            "same_amount": exact,
        }
    require(matches.keys() == hashes.keys(), "Missing overlaps")
    return matches


def local(db, root, routes, inputs):
    release = root / "staging/broad-20261223/release/VA"
    expected = json.loads((release / "data.json").read_bytes())["sha256"]
    for name in ("plans", "prices", "providers"):
        path = release / (name + ".parquet")
        inputs[str(path)] = digest(path)
        require(expected[path.name] == inputs[str(path)], "Release changed")
        db.read_parquet(str(path)).create_view(name)
    keys = {
        (pid, c): (k, label)
        for pid, c, k, label in db.execute(
            "select plan_id,county,network,network_name from plans where year=2026"
        ).fetchall()
    }
    db.execute("create temp table networks(network varchar, issuer varchar)")
    db.executemany(
        "insert into networks values (?,?)", [(v, k) for k, v in NETWORK.items()]
    )
    db.execute("create view scoped as from prices join networks using(network)")
    hashes = {
        h: pid[:5]
        for pid, r in routes.items()
        if pid[:5] in NETWORK
        for h in r["files"].values()
    }
    amounts = source_amounts(db, root, hashes, inputs)
    priced = defaultdict(Counter)
    seen = defaultdict(set)
    for (
        i,
        c,
        b,
        dt,
        scope,
        sources,
        n,
        bad,
    ) in db.execute("""select issuer,county,basis,snapshot,scope,sources,count(*),
       countif(coalesce(list_min(cents),0)<=0 or len(cents)<>list_count(cents)) from scoped group by all""").fetchall():
        require(
            not bad
            and b in BASIS[i]
            and scope == "single network"
            and str(dt) == DATES[i]
            and sources
            and all(hashes[h] == i for h in sources),
            "Unexpected basis, date or source",
        )
        priced[i, c][b] += n
        seen[i, c].update(sources)
    codes = {
        (i, c): n
        for i, c, n in db.execute(
            "select issuer,county,count(distinct code) from scoped group by all"
        ).fetchall()
    }
    return keys, priced, seen, codes, amounts


def inpatient(db, root, hospital, inputs, source):
    folder = root / "normalized/national-coverage/admissions" / ADMISSIONS
    manifest = folder / "inventory.json"
    inputs[str(manifest)] = digest(manifest)
    (entry,) = [r for r in json.loads(manifest.read_bytes()) if r["state"] == "VA"]
    require(entry["digest"] == UHC_RATES and entry["source"] == source, "UHC source")
    for name in ("rates", "rate_providers", "providers"):
        path = folder / UHC_RATES / (name + ".parquet")
        inputs[str(path)] = digest(path)
        require(
            inputs[str(path)] == entry["hashes"][path.name], "Admission data changed"
        )
        db.read_parquet(str(path)).create_view("adm_" + name)
    inputs[str(hospital)] = digest(hospital)
    db.read_parquet(str(hospital)).create_view("hospital")
    n, bad = db.execute(
        """select count(*),countif(sha<>? or network<>? or snapshot<>'2026-12-01'
        or basis<>'negotiated' or setting<>'inpatient' or billing_class<>'institutional' or participation<>'unverified' or cents<=0 or state<>'VA')
        from hospital""",
        [UHC_RATES, entry["network"]],
    ).fetchone()
    equal = db.execute("""select count(*) from hospital h semi join (
        select tin,npi,'MS-DRG-'||right(billing_code,3) as code,round(negotiated_rate*100)::bigint as cents
        from adm_rates join adm_rate_providers using(rate_group_id) join adm_providers using(provider_group_id)
        where billing_code_type='MS-DRG' and setting='inpatient' and billing_class='institutional' and negotiated_type='negotiated'
        and negotiation_arrangement='ffs' and modifiers='' and service_codes=''
        and try_cast(expiration_date as date)>=date '2026-12-25') r
        on h.code=r.code and h.tin=r.tin and list_contains(h.npis,r.npi) and h.cents=r.cents""").fetchone()[
        0
    ]
    require(not bad and n == equal > 0, "Admission amount mismatch")
    counts = db.execute(
        "select county,count(*),count(distinct code) from hospital group by all"
    ).fetchall()
    return counts, {"released_keys": n, "same_amount": equal}


def run(root, local_index, sources, rbis, hospital, out):
    plans, offers = load_areas(rbis, INDEX)
    history = root / "raw/parity20/virginiasbepuf2026.zip"
    hist = historical(history, "VA", set(INDEX))
    inputs = {
        str(f): digest(f)
        for f in (history, local_index, sources, rbis / "manifest.json")
    }
    routes = routes_for(root, local_index, sources, plans)
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "140MB",
            "temp_directory": "",
            "max_temp_directory_size": "0GB",
            "preserve_insertion_order": "false",
        }
    ) as db:
        keys, priced, seen, codes, amounts = local(db, root, routes, inputs)
        (source,) = {
            u for r in routes.values() for u, v in r["files"].items() if v == UHC_RATES
        }
        counts, amounts[UHC_RATES] = inpatient(db, root, hospital, inputs, source)
        for c, n, distinct in counts:
            priced[OPTIMUM, c]["negotiated"] = n
            codes[OPTIMUM, c] = distinct
            seen[OPTIMUM, c].add(UHC_RATES)
    stats = defaultdict(Counter)
    rows = []
    for (pid, c), a in sorted(offers.items()):
        p = plans[pid]
        i = p["issuer"]
        label, continuity = previous(a, p, hist)
        prior = continuity == "same plan network area and ZIPs"
        key = ""
        require(
            prior or continuity in {"new plan", "added county"},
            "Review identity or geography",
        )
        if prior:
            k, name = keys[pid, c]
            require(
                name == label and k == NETWORK.get(i),
                "Historical label or network mismatch",
            )
            key = k or ""
        r = routes[pid]
        n = codes.get((i, c), 0) if r["files"] else 0
        stats[i]["reviewed"] += 1
        if n:
            require(
                seen[i, c] and seen[i, c] <= set(r["files"].values()),
                "Disclosure outside route",
            )
            review = (
                "inpatient only"
                if i == OPTIMUM
                else "continuing ID"
                if prior
                else "product only"
            )
            stats[i]["partial"] += int(a["partial"])
            stats[i]["plan_county_codes"] += n
        else:
            review = "hold absent ID" if not r["files"] else "no local screen"
        stats[i][review] += 1
        rows.append(
            dict(
                **a,
                prior_name=label,
                prior_key=key,
                scope=continuity,
                level=r["level"],
                screen_codes=n,
                review=review,
                price_date=DATES[i] if n else "",
                basis="|".join(sorted(priced[i, c])) if n else "",
                source_sha256="|".join(sorted(seen[i, c])) if n else "",
                alternate_labels=len(r["other_index_labels"]),
            )
        )
    require(
        len(unique(rows, lambda r: (r["hios_id"], r["county"]))) == len(offers),
        "Duplicate rows",
    )
    out.mkdir(parents=True, exist_ok=False)
    csv_file = out / "opportunities.csv"
    with csv_file.open("x", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    report = {
        "source": URL,
        "source_sha": SHA,
        "inputs": inputs,
        "routes": routes,
        "summary": stats,
        "files": {csv_file.name: digest(csv_file)},
        "amount_overlap": amounts,
        "priced_rows": {
            i: dict(
                sum(
                    (cnt for (issuer, c), cnt in priced.items() if i == issuer),
                    Counter(),
                )
            )
            for i in INDEX
        },
        "limits": [
            "No 2027 verified price or participation. Plan Finder is preliminary, ZIP exclusions apply. Source amounts are retained 2026 evidence only.",
            "Sentara fee schedules include alternate labels for some IDs. Kaiser data are November. Oscar and Optimum have product-only links.",
            "Optimum December URL has January index metadata. Its hospital matches use inpatient DRG, organization ID, NPI and amount on the screened local subset.",
            "Other amount comparisons are overlaps with retained practice samples, excluding provider label collisions in both inputs, using cleaned name, city, county, code, role, modifier, basis and source digest. Some samples fail the release filters. Names are not proof of provider identity.",
        ],
    }
    (out / "manifest.json").write_text(
        json.dumps(report, sort_keys=True, indent=2) + "\n"
    )
    print(dict(stats), amounts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "local_index", "sources", "rbis", "hospital", "out"):
        parser.add_argument(key, type=Path)
    run(**vars(parser.parse_args()))
