"""Reconcile selected Q1 2027 Plan Finder rows against retained price evidence.

No fetching, ingestion or publication. All opportunities remain inferred. Inputs
are the independent discovery crosswalk, CMS SBE PUFs, and local December records.
"""

import argparse
import csv
import io
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.discovery_rates import SHA, URL, digest, require

ANTHEM = {"48396": "ME", "36239": "KY", "88380": "VA"}
CENTENE = {"27833": "IL", "72001": "KY", "17970": "NJ", "15983": "PA", "45142": "NV"}
STATES = {
    "IL": "illinois-sbe-qhp-puf",
    "KY": "kentuckysbepuf2026",
    "ME": "mainesbepuf2026",
    "VA": "virginiasbepuf2026",
    "NV": "nevadasbepuf2026",
    "NJ": "newjerseysbepuf2026",
    "PA": "pennsylvaniasbepuf2026",
}
ANTHEM_INDEX = "https://antm-pt-prod-dataz-nogbd-nophi-us-east1.s3.amazonaws.com/anthem/2026-12-01_anthem_index.json.gz"
CENTENE_INDEX = "https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/2026-12-03_ambetter_index.json"
CENTENE_SHA = "e874729173aeabb388d93d00c714147522b05b41071f524905ec8219528342e0"
MANUAL = "https://www.ambetterhealth.com/content/dam/centene/new-jersey/ambetter/pdf/2027-nj-provider-manual.pdf"
PUBLISHED = "https://api.centene.com/ambetter/reference/plans.json"


def unique(rows, key):
    result = {}
    for r in rows:
        k = key(r)
        require(k and k not in result, f"Ambiguous key {k}")
        result[k] = r
    return result


def historical(archive, state, issuers):
    with ZipFile(archive) as z:

        def rows(table):
            (file,) = [
                s for s in z.namelist() if Path(s).name.startswith(state + table)
            ]
            with z.open(file) as raw:
                for r in csv.DictReader(io.TextIOWrapper(raw, encoding="cp1252")):
                    if (
                        r["ISSUER ID"] in issuers
                        and r["MARKET COVERAGE"] == "Individual"
                        and r.get("DENTAL ONLY PLAN", r.get("DENTAL PLAN ONLY")) == "No"
                    ):
                        require(
                            r["BUSINESS YEAR"] == "2026" and r["STATE CODE"] == state,
                            "PUF year/state",
                        )
                        yield r

        plans = unique(
            (
                r
                for r in rows("Plans")
                if r["PLAN ID"].endswith("-01")
                and r["QHP NONQHP TYPE ID"] in {"Both", "On the Exchange"}
            ),
            lambda r: r["STANDARD COMPONENT ID"],
        )
        networks = unique(rows("Networks"), lambda r: (r["ISSUER ID"], r["NETWORK ID"]))
        areas = {}
        for r in rows("ServiceAreas"):
            whole = r["COVER ENTIRE STATE"] == "true"
            county = "*" if whole else r["COUNTY"].split(" - ")[-1]
            zips = sorted(s.strip() for s in r["ZIP CODE"].split(",") if s.strip())
            require(
                (bool(zips) == (r["PARTIAL COUNTY"] == "true"))
                and (not whole or not r["COUNTY"]),
                "Invalid ZIP flags",
            )
            key = (r["ISSUER ID"], r["SERVICE AREA ID"], county)
            require(key not in areas, "Duplicate county")
            areas[key] = zips
    return plans, networks, areas


def previous(a, current, history):
    plans, networks, areas = history
    pid = a["hios_id"]
    issuer = a["issuer"]
    network = a["network"]
    label = networks[issuer, network]["NETWORK NAME"]
    if pid not in plans:
        return label, "new plan"
    old = plans[pid]
    if not (
        old["PLAN ID"] == pid + "-01"
        and old["HIOS PRODUCT ID"] == pid[:10]
        and old["ISSUER ID"] == issuer
        and old["NETWORK ID"] == network
        and old["PLAN TYPE"] == current["plan_type"]
    ):
        return label, "identity conflict"
    key = issuer, old["SERVICE AREA ID"]
    previous_zips = areas.get((*key, a["county"]), areas.get((*key, "*")))
    if previous_zips is None:
        return label, "added county"
    if previous_zips != a["zips"].split():
        return label, "ZIP change"
    if key[1] != a["service_area"]:
        return label, "area ID change"
    return label, "same plan network area and ZIPs"


def centene_files(index):
    products = defaultdict(set)
    for group in index["reporting_structure"]:
        for p in group["reporting_plans"]:
            if (
                p["plan_id_type"].lower() == "hios"
                and p["plan_market_type"] == "individual"
                and p["plan_id"][:5] in CENTENE
            ):
                links = group.get("in_network_files") or []
                require(links, "Missing Centene file")
                products[p["plan_id"]].update(f["location"] for f in links)
    require(
        products and all(len(v) == 1 for v in products.values()), "Ambiguous product"
    )
    return {k: next(iter(v)) for k, v in products.items()}


def route_files(mapping, files, pids, index, issuer_plans):
    with files.open() as f:
        shas = defaultdict(set)
        for r in csv.DictReader(f):
            shas[r["source_without_query"]].add(r["sha256"])
    result = {}
    csv.field_size_limit(sys.maxsize)
    with mapping.open() as f:
        for r in csv.DictReader(f):
            pid = r["plan_id"]
            if pid not in pids:
                continue
            require(pid not in result and pid[:5] == r["issuer_id"], "Duplicate route")
            p = pids[pid]
            urls = r["in_network_urls"].split("|")
            require(
                len(set(urls)) == len(urls) == int(r["rate_file_count"])
                and all(len(shas[u]) == 1 for u in urls),
                "Missing or ambiguous digest",
            )
            if pid[:5] in ANTHEM:
                require(
                    r["plan_year"] == r["network_basis"] == "2026"
                    and r["rule"] == "marketplace ID"
                    and r["confidence"] == "exact"
                    and pid in r["evidence"]
                    and r["toc_urls"] == ANTHEM_INDEX
                    and r["network_id"] == p["network"],
                    "Anthem evidence",
                )
                level = "retained exact ID, inferred continuity"
            else:
                require(
                    r["plan_year"] == "2027"
                    and r["rule"] == "product-single"
                    and r["toc_urls"] == CENTENE_INDEX
                    and urls == [index[pid[:10]]]
                    and r["network_id"] in ("", p["network"]),
                    "Centene evidence",
                )
                issuer = issuer_plans[pid]
                require(
                    2027 in issuer["years"]
                    and issuer["plan_id_type"] == "HIOS-PLAN-ID"
                    and issuer["network"] == [{"network_tier": "PREFERRED"}],
                    "Issuer metadata",
                )
                level = "inferred product link"
            result[pid] = {
                "level": level,
                "network": p["network"],
                "prior_label": r["network_name"],
                "index": r["toc_urls"],
                "files": {u: next(iter(shas[u])) for u in sorted(urls)},
            }
    require(
        result.keys() == pids.keys(), f"Missing routes {pids.keys() - result.keys()}"
    )
    return result


def released(db, folder, issuer, inputs):
    require(issuer in ANTHEM, "Unreviewed release issuer")
    manifest = json.loads((folder / "data.json").read_bytes())
    for name in ("plans", "prices"):
        file = folder / (name + ".parquet")
        sha = digest(file)
        require(sha == manifest["sha256"][file.name], "Release changed")
        inputs[str(file)] = sha
        db.read_parquet(str(file)).create_view(name, replace=True)
    rows = db.execute(
        """select plan_id,county,network,network_name from plans
    where year=2026 and left(plan_id,5)=? and evidence='exact' and network is not null""",
        [issuer],
    ).fetchall()
    routes = {(p, c): (k, n) for p, c, k, n in rows}
    require(len(routes) == len(rows), "Ambiguous prior route")
    db.execute(
        f"""create or replace temp view relevant as select * from prices
        semi join (select distinct network from plans where year=2026 and evidence='exact'
                   and left(plan_id,5)='{issuer}') using(network)"""
    )
    found = {}
    for (
        k,
        c,
        num,
        dt1,
        dt2,
        missing,
    ) in db.execute("""select network,county,count(distinct code),min(snapshot),max(snapshot),
        countif(coalesce(len(sources),0)=0 or len(sources)<>list_count(sources))
        from relevant group by all""").fetchall():
        require(
            not missing and str(dt1) == str(dt2) == "2026-12-01", "Rate date or digest"
        )
        found[k, c] = (num, set())
    for k, c, h in db.execute(
        "select distinct network,county,unnest(sources) from relevant"
    ).fetchall():
        found[k, c][1].add(h)
    return routes, found


def load_areas(folder, issuers=ANTHEM | CENTENE):
    m = json.loads((folder / "manifest.json").read_bytes())
    require(m["sha256"] == SHA and m["source"] == URL, "Unexpected Plan Finder vintage")
    for name in ("plans.csv", "offerings.csv"):
        require(digest(folder / name) == m["files"][name], "Crosswalk changed")
    with (folder / "plans.csv").open() as f:
        plans = unique(
            (r for r in csv.DictReader(f) if r["issuer"] in issuers),
            lambda r: r["hios_id"],
        )
    with (folder / "offerings.csv").open() as f:
        offers = unique(
            (r for r in csv.DictReader(f) if r["hios_id"] in plans),
            lambda r: (r["hios_id"], r["county"]),
        )
    for (pid, c), a in offers.items():
        require(
            all(
                a[k] == plans[pid][k]
                for k in ("issuer", "network", "service_area", "state", "year")
            )
            and a["year"] == "2027"
            and bool(a["zips"]) == (a["partial"] == "1"),
            "Offer drift",
        )
    return plans, offers


def run(root, price_sources, areas, ambetter, out):
    plans, offers = load_areas(areas)
    mapping = (
        root / "staging/overnight-2026-12-15/plan-sources-2026-12-16l-candidate.csv"
    )
    index = root / "cache/national-coverage" / (CENTENE_SHA + ".json")
    pub = ambetter / "plans.json"
    inputs = {
        str(x): digest(x)
        for x in [
            mapping,
            price_sources,
            index,
            pub,
            areas / "manifest.json",
            ambetter / "manual.pdf",
        ]
    }
    require(
        inputs[str(mapping)]
        == "a7eaa225e121be6a7113d130df5b7e3838f8698a6c5bd89dd268aaee82f8f733"
        and inputs[str(index)] == CENTENE_SHA
        and inputs[str(pub)]
        == "d2aee40372c651dcf0b22db2f456e004b9364f00a1e0e47d08b9bdd4fbbe1ed8"
        and inputs[str(ambetter / "manual.pdf")]
        == "1d6a86e63ab169409dd386058583ce786015a5f20b196e7841e500517c1674b3",
        "Review new input",
    )
    issuer_plans = unique(
        (p for p in json.loads(pub.read_bytes()) if p["plan_id"] in plans),
        lambda p: p["plan_id"],
    )
    routes = route_files(
        mapping,
        price_sources,
        plans,
        centene_files(json.loads(index.read_bytes())),
        issuer_plans,
    )
    rows = []
    summaries = {}
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "650MB", "max_temp_directory_size": "0GB"}
    ) as db:
        for issuer, state in (ANTHEM | CENTENE).items():
            old = root / "raw/parity20" / (STATES[state] + ".zip")
            history = historical(old, state, {issuer})
            inputs[str(old)] = digest(old)
            release = root / "staging/broad-20261223/release" / state
            if issuer in ANTHEM:
                keys, observed = released(db, release, issuer, inputs)
            else:
                (h,) = {
                    h
                    for pid, r in routes.items()
                    if pid.startswith(issuer)
                    for h in r["files"].values()
                }
                compact = (
                    root
                    / "compact/national-practices-20261220-both"
                    / state
                    / (h + ".parquet")
                )
                meta = root / "normalized/national-20261220" / h / "meta.json"
                for f in [compact, meta]:
                    inputs[str(f)] = digest(f)
                m = json.loads(meta.read_bytes())
                require(
                    m["last_updated_on"].startswith("2026-12-")
                    and m["checks"]
                    and not any(c["missing_rosters"] for c in m["checks"]),
                    "Review retained rates",
                )
                db.read_parquet(str(compact)).create_view("compact", replace=True)
                counts = dict(
                    db.execute(
                        "select county,count(distinct code) from compact where basis='negotiated' and cents>0 group by county"
                    ).fetchall()
                )
                keys = set(
                    db.execute(
                        "select plan_id,county from read_parquet(?) where year=2027 and network is null",
                        [str(release / "plans.parquet")],
                    ).fetchall()
                )
                inputs[str(release / "plans.parquet")] = digest(
                    release / "plans.parquet"
                )
            stats = Counter()
            for (pid, c), a in sorted(offers.items()):
                if a["issuer"] != issuer:
                    continue
                label, continuity = previous(a, plans[pid], history)
                r = routes[pid]
                prior = continuity.startswith("same ")
                prior_key = ""
                if issuer in ANTHEM:
                    prior_key, name = keys[pid, c]
                    require(
                        prior and name == label == r["prior_label"],
                        "Prior network mismatch " + pid + " " + continuity,
                    )
                    count, seen = observed.get((prior_key, c), (0, set()))
                    require(
                        seen <= set(r["files"].values()) and bool(seen) == bool(count),
                        "Price provenance mismatch",
                    )
                    review = "continuing ID"
                else:
                    battle = a["network"] == "NVN002"
                    require(
                        label == ("NVBBSP" if battle else "Premier")
                        and battle == ("Battle Born" in plans[pid]["name"]),
                        "Product carve-out",
                    )
                    require(
                        continuity != "identity conflict", "Product mismatch " + pid
                    )
                    count = counts.get(c, 0)
                    review = "continuing product" if prior else "expanded or new plan"
                    if battle:
                        review = (
                            "hold regional ID"
                            if (pid, c) not in keys
                            else "hold public option"
                        )
                    elif (pid, c) not in keys and state not in {"IL", "KY"}:
                        review = "hold catalog conflict"
                stats["reviewed"] += 1
                stats["prior_same"] += int(prior)
                if count:
                    stats[review] += 1
                else:
                    stats["no local screen"] += 1
                rows.append(
                    dict(
                        **a,
                        prior_name=label,
                        prior_key=prior_key,
                        scope=continuity,
                        level=r["level"],
                        screen_codes=count,
                        review=review if count else "no local screen",
                    )
                )
            summaries[issuer] = stats
            print(issuer, stats, flush=True)
    out.mkdir(parents=True, exist_ok=False)
    with (out / "opportunities.csv").open("x", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    report = {
        "source": URL,
        "source_sha": SHA,
        "scope": "Preliminary Q1 2027 vs 2026 state exchange and December snapshots, inferred only. No confirmed prices, providers, benefits or premium eligibility. Preserve ZIP limits. Review off-exchange twin names. No new downloads.",
        "index_checked": "2026-12-25",
        "index_retrieved_utc": "2026-12-16",
        "anthem_index_sha": "67b414c8b950d64ebd2f7a595e1089e5f3c5316a3c7d848590fc0f249f96c755",
        "anthem_basis": "Existing indexed exact marketplace ID routes and actual release price digest membership. No repeat parsing of the bulk index. Require independent verification.",
        "ambetter_basis": "December product only, no plan or provider inference allowed beyond labeled candidate. One state file shared with other products. 2027 chart PDF pages 16-18. PREFERRED alone does not identify a network. Rates counted from retained practice screens before final validation.",
        "issuer_sources": [MANUAL, PUBLISHED],
        "issuer_retrieved": "2026-12-25",
        "prior_sources": {
            s: "https://www.cms.gov/files/zip/" + n + ".zip" for s, n in STATES.items()
        },
        "plans": routes,
        "inputs": inputs,
        "summary": summaries,
        "opportunities_sha256": digest(out / "opportunities.csv"),
    }
    (out / "routes.json").write_text(
        json.dumps(report, sort_keys=True, indent=2) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "sources", "areas", "ambetter", "out"):
        parser.add_argument(arg, type=Path)
    a = parser.parse_args()
    run(a.root, a.sources, a.areas, a.ambetter, a.out)
