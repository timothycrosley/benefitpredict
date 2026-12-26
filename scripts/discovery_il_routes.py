"""Offline audit of 2026 Illinois network evidence for preliminary 2027 listings.

Uses retained data only. No source with a 2027 plan-level rate link was found.
Run from the repo with python -B -m scripts.discovery_il_routes.
"""

import csv
import json
import os
import re
import sys
from collections import Counter, defaultdict
from compression import zstd
from pathlib import Path

import duckdb
import ijson

from scripts.discovery_continuity import historical, previous, unique
from scripts.discovery_rates import SHA, URL, digest, require

REFERENCE = Path(os.environ.get("BP_REFERENCE_BUILD", "build"))
INPUTS = {
    "puf": (
        Path("/mnt/benefitpredict/raw/parity20/illinois-sbe-qhp-puf.zip"),
        "59c46abf772009bc4783ae7336f4f27d72d67b13749eb1b9b5b649339491fb5e",
    ),
    "inv": (
        Path("/mnt/benefitpredict/reports/inventory-gjy74n6p/listings.parquet"),
        "501ea7c114864e549540d445d44a1417ac1c77962a4ea8c4400b9cbf4824986e",
    ),
    "basket": (
        Path("/mnt/benefitpredict/reports/basket-5nklk3w3/basket.parquet"),
        "8f8762277c43e4a2d353afade4144050a215b3064bd9eb4382f73088774bf254",
    ),
    "audit": (
        Path(
            "/mnt/benefitpredict/reports/national-discovery/il-clinician-review-77h4u01b/evidence.json"
        ),
        "50bf8b5742f447935a7a91f9db60395f5b4d0863f7ab9eb24ce355a4fa9b2fab",
    ),
    "settings": (
        Path(
            "/mnt/benefitpredict/reports/national-discovery/uhc-settings-fbvgzr3i/settings.json"
        ),
        "34c14e2bea71093d2269f5feb2354329eacc507650b91f7a11247a5f7a7eb574",
    ),
    "mapping": (
        Path(
            "/mnt/benefitpredict/staging/overnight-2026-12-15/plan-sources-2026-12-16l-candidate.csv"
        ),
        "a7eaa225e121be6a7113d130df5b7e3838f8698a6c5bd89dd268aaee82f8f733",
    ),
    "bcf": (
        REFERENCE / "rates-us/sources/Illinois.json",
        "2c7c57b96dbe3259d6c87613f7732439187ca4f117b08bbb5c60607af779f149",
    ),
    "out": (
        Path("build/discovery-il/illinois.json"),
        "9d2cbfab855b6ceb7a390e0e1040d062456480f4a2b27f22287be7cbe8f24b5e",
    ),
    "uhc": (
        Path("build/discovery-il/routes/uhc.json"),
        "59d25d072968f6f159fe849644973fd28fc1f23644765cf6538d2aa344b34f44",
    ),
    "oscar": (
        Path("build/discovery-va/index.json"),
        "6ce6e7e08f07a2ec32a079f2448dfd4a73b21df9699722ab63769cc4d7d7845b",
    ),
    "va": (
        Path("build/discovery-va/illinois.json"),
        "67a711a1a396c6dc7c6a6beae52af60f8486283ae80fa70ffba5e5b9d2bf20d3",
    ),
    "mercy": (
        Path("build/discovery-il/routes/mercy.html"),
        "8e94b605609aff110af0a926d754500f98f2e9bebb47d606082307cc271ec866",
    ),
    "prices": (
        Path("/mnt/benefitpredict/staging/broad-20261223/release/IL/prices.parquet"),
        "ad7fff2583b24baea89d5bc91c4e536be35c82b464f21d512fc52a06ea2a4158",
    ),
    "sources": (
        REFERENCE / "pricecheck19/sources.csv",
        "f9a92b6fd86bb892f6977c0d9a5d3a7d794589b26d5a00faeaef5d6ccbc4e0ce",
    ),
    "rates": (
        REFERENCE / "pricecheck19/rates.csv",
        "def82e3ffd8328cd5a27cb5a8aebf6f98fc87e3c719963f4d5d4f06a4137b12a",
    ),
}
PATH = {k: p for k, (p, _) in INPUTS.items()}
PUF = "https://www.cms.gov/files/zip/illinois-sbe-qhp-puf.zip"
MERCY = "https://stmercycaremrf.z14.web.core.windows.net/in_network.html"
INDEXES = {
    "11574": (
        "oscar",
        "Oscar Health Plan, Inc.",
        "https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/oscar/20261201_oscar_index.json",
    ),
    "36096": (
        "bcf",
        "Blue Cross and Blue Shield of Illinois",
        "https://app0004702110a5prdnc868.blob.core.windows.net/toc/2026-11-20_Blue-Cross-and-Blue-Shield-of-Illinois_index.json",
    ),
    "42529": (
        "uhc",
        "UnitedHealthcare-of-Illinois-Inc",
        "https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_UnitedHealthcare-of-Illinois-Inc_index.json",
    ),
}
ISSUERS = set(INDEXES) | {"54322"}
SAME = "same plan network area and ZIPs"
STRICT = "inferred_continuing"
OTHER = "inferred_product_only"


def rows(name):
    with PATH[name].open() as f:
        yield from csv.DictReader(f)


def active_index(issuer, plans):
    """Return only exact individual product + reporting plan + URL associations."""
    name, company, link = INDEXES[issuer]
    found = defaultdict(set)
    with PATH[name].open("rb") as f:
        updated = next(ijson.items(f, "last_updated_on"))
        f.seek(0)
        for group in ijson.items(f, "reporting_structure.item"):
            for p in group["reporting_plans"]:
                if (
                    p["plan_id_type"].lower() != "hios"
                    or p["plan_market_type"].lower() != "individual"
                    or not p["plan_id"].startswith(issuer + "IL")
                ):
                    continue
                require(
                    p["issuer_name"] == company
                    and p["plan_id"] not in plans
                    and len(p["plan_id"]) == 10,
                    "Review index scope",
                )
                for entry in group.get("in_network_files", []):
                    if "?" not in entry["location"]:
                        found[p["plan_id"], p["plan_name"], entry["location"]].add(
                            entry["description"]
                        )
    return found, {
        "index": link,
        "issuer": company,
        "index_stamp": updated,
        "sha256": INPUTS[name][1],
        "granularity": "HIOS product only",
    }


def mercy():
    """Keep mixed off-exchange index links out of on-exchange estimates."""
    files = sorted(
        set(
            re.findall(
                r"\./files/(2026-12-01_[A-Z0-9-]+_index\.json\.zst)",
                PATH["mercy"].read_text(),
            )
        )
    )
    require(len(files) == 8, "Review MercyCare directory")
    hits = []
    hashes = {}
    for f in files:
        path = PATH["mercy"].parent / f
        url = MERCY.rsplit("/", 1)[0] + "/files/" + f
        hashes[url] = digest(path)
        with zstd.open(path) as src:
            data = json.load(src)
        require(data["last_updated_on"] == "2026-12-01", "Unexpected MercyCare vintage")
        for group in data["reporting_structure"]:
            matches = [
                p for p in group["reporting_plans"] if p["plan_id"] == "54322IL009"
            ]
            if matches:
                require(
                    all(
                        p["plan_market_type"] == "group"
                        or (
                            p["plan_market_type"] == "individual"
                            and "OFF-EXCHANGE" in p["plan_name"]
                        )
                        for p in matches
                    )
                    and "_MERCYCARE-IL-OFF-EXCHANGE_" in f,
                    "Review new MercyCare evidence",
                )
                hits.append(
                    {
                        "index": url,
                        "matches": len(matches),
                        "counts": Counter(
                            p["plan_market_type"] + " / " + p["issuer_name"]
                            for p in matches
                        ),
                        "group_size": len(group["reporting_plans"]),
                        "links": [
                            i["location"] for i in group.get("in_network_files", [])
                        ],
                    }
                )
    require(len(hits) == 1, "Unexpected MercyCare groups")
    return {"directory": MERCY, "hashes": hashes, "conflicts": hits}


def active_name(issuer, plan, label, url, oscar):
    if issuer == "36096":
        # Shared product 081. Exact historical marketing name AND file label required.
        title = (
            "BlueCare Direct in collaboration with Advocate Health Care"
            if label == "BlueCare Direct HMO"
            else label
        )
        return plan["PLAN MARKETING NAME"], title + " in-network file"
    if issuer == "11574":
        source = oscar[plan["HIOS PRODUCT ID"]]
        require(
            source["network"] == label and source["url"] == url,
            "Oscar product crosswalk",
        )
        return label, "Oscar Health Insurance"
    require(
        issuer == "42529" and "_ILNETWORKEXGN_" in url,
        "Not IL exchange medical network",
    )
    return "Illinois-Provider-Network", "in-network files"


def file_routes(history):
    plans, networks, _ = history
    oscar = json.loads(PATH["va"].read_bytes())["products"]
    csv.field_size_limit(sys.maxsize)
    prior = unique(
        (r for r in rows("mapping") if r["issuer_id"] in ISSUERS),
        lambda r: r["plan_id"],
    )
    require(prior.keys() == plans.keys(), "PUF/mapping mismatch")
    indexes = {i: active_index(i, plans) for i in INDEXES}
    sources = defaultdict(set)
    for r in rows("sources"):
        sources[r["source_without_query"]].add(r["sha256"])
    audits = {r["sha256"]: r for r in rows("rates")}
    uhc = json.loads(PATH["settings"].read_bytes())
    result = {}
    for pid, p in plans.items():
        issuer, network, product = p["ISSUER ID"], p["NETWORK ID"], p["HIOS PRODUCT ID"]
        label = networks[issuer, network]["NETWORK NAME"].strip()
        m = prior[pid]
        require(
            p["PLAN ID"] == pid + "-01"
            and pid[:10] == product
            and pid[:5] == m["issuer_id"] == issuer
            and m["network_basis"] == m["plan_year"] == "2026"
            and m["network_id"] == network
            and m["network_name"].strip() == label
            and m["plan_source"] == PUF
            and p["PLAN EFFECTIVE DATE"] == "1/1/2026"
            and p["PLAN EXPIRATION DATE"] == ("" if issuer == "42529" else "12/31/2026")
            and p["CHILD ONLY OFFERING"] == "Allows Adult and Child-Only",
            "Identity, eligibility or dates changed",
        )
        if issuer == "54322":
            require(m["rate_file_count"] == "0", "Review new MercyCare link")
            continue
        entries, metadata = indexes[issuer]
        require(
            m["toc_urls"] == metadata["index"]
            and m["confidence"] == "network-name match"
            and m["rate_file_count"] == "1",
            "Prior index link",
        )
        url = m["in_network_urls"]
        name, description = active_name(issuer, p, label, url, oscar)
        require(
            entries.get((product, name, url)) == {description},
            f"Product, name or file mismatch for {pid}",
        )
        (sha,) = sources[url]
        audit = audits[sha]
        require(
            audit["finding"] == "price found"
            and audit["checksum"] == "ok"
            and audit["header_dates"]
            == ("2026-11-17" if issuer == "36096" else "2026-12-01"),
            "Retained file/date",
        )
        item = {
            "network_name": label,
            "source": url,
            "sha256": sha,
            "snapshot": audit["header_dates"],
            "description": description,
            "rule": m["rule"],
        }
        if issuer == "42529":
            (settings,) = [s for s in uhc if s["sha256"] == sha and s["url"] == url]
            require(
                settings["terms"]
                and all(
                    t["setting"] == "inpatient"
                    and t["billing_class"] == "institutional"
                    for t in settings["terms"]
                ),
                "Re-review UHC setting",
            )
            item["held_terms"] = settings["terms"]
        key = product + "/" + network
        require(result.setdefault(key, item) == item, "Conflicting files")
    return result, {i: meta for i, (_, meta) in indexes.items()}


def local_counts(db, history, files):
    """Recheck each county, historical plan, digest and snapshot before counting."""
    plans, _, areas = history
    for k in ("prices", "basket", "inv"):
        db.read_parquet(str(PATH[k])).create_view(k)
    prior = {}
    networks = {}
    products = defaultdict(set)
    for pid, c, k, n, e, s, num in db.execute("""
        select plan_id,county,network,network_name,route_evidence,status,price_rows from inv
        where state='IL' and year=2026""").fetchall():
        if pid not in plans:
            continue
        p = plans[pid]
        require(
            areas.get((pid[:5], p["SERVICE AREA ID"], c)) == []
            and (pid, c) not in prior,
            "Historical county or duplicate",
        )
        prior[pid, c] = s
        if pid[:5] == "54322":
            require(s == "missing route" and not k, "MercyCare route")
            continue
        key = pid[:10] + "/" + p["NETWORK ID"]
        f = files[key]
        require(
            n.strip() == f["network_name"]
            and e == "network-name match"
            and k
            and f.setdefault("network_key", k) == k,
            "Unexpected route",
        )
        require(
            networks.setdefault(k, (f["sha256"], f["snapshot"]))
            == (f["sha256"], f["snapshot"]),
            "Conflicting network",
        )
        if s == "priced":
            products[key, c].add((pid, num))
        else:
            require(s == "no local prices", "Unexpected status")
    require(
        len(networks) == 7 and len(set(networks.values())) == 7,
        "Unexpected digest overlap",
    )
    db.execute("create temp table valid(network varchar, sha varchar, dt date)")
    db.executemany(
        "insert into valid values (?,?,?)",
        [(k, h, d) for k, (h, d) in networks.items()],
    )
    audit = json.loads(PATH["audit"].read_bytes())
    require(networks[audit["network"]][0] == audit["source"], "Provider hold source")
    db.execute(
        "create temp table excluded(network varchar,county varchar,provider_id integer)"
    )
    db.execute(
        "insert into excluded values (?,?,?)",
        [audit["network"], audit["county"], audit["provider_id"]],
    )
    raw = {}
    for k, c, num, bad in db.execute("""
        select network,county,count(*), count(*)-countif(
         basis='negotiated' and scope='single network' and sources=[sha] and snapshot=dt
         and len(cents)=1 and cents[1]>0)
        from prices join valid using(network) group by all""").fetchall():
        require(bad == 0, "Price digest, scope, amount or date conflict")
        raw[k, c] = num
    require(sum(raw.values()) > 0, "No retained prices")
    for (key, c), examples in products.items():
        require(
            {num for _, num in examples} == {raw[files[key]["network_key"], c]},
            "Price count mismatch",
        )
    db.execute("""create temp view eligible as select p.* from prices p
        join valid using(network) anti join excluded using(network,county,provider_id)
        where network<> (select network from inv where year=2026 and state='IL' and starts_with(plan_id,'42529IL') limit 1)""")
    stats = {}
    for k, c, num, codes in db.execute(
        """select network,county,count(*),count(distinct code) from eligible group by all"""
    ).fetchall():
        stats[k, c] = {"rows": num, "codes": codes, "basket": 0, "comparable": 0}
    for k, c, num, cmp in db.execute("""with units as (
        select network,county,code,role,modifier,count(distinct provider_id) n
        from eligible semi join basket using(code) group by all
        ), services as (
        select network,county,code,max(n) n from units group by all)
        select network,county,count(*),countif(n>=3) from services group by all""").fetchall():
        stats[k, c].update(basket=num, comparable=cmp)
    return (
        prior,
        products,
        stats,
        {
            k: audit[k]
            for k in (
                "network",
                "county",
                "provider_id",
                "source",
                "notice",
                "effective",
            )
        },
    )


def tier(issuer, relation, priced, support):
    if issuer == "54322":
        return "held_off_exchange"
    if issuer == "42529":
        return "held_inpatient"
    if relation not in (SAME, "new plan", "area ID change", "added county"):
        return "held_conflict"
    if not support:
        return "no_local_evidence"
    if relation == SAME and priced:
        return STRICT
    return OTHER


def summarize(rows):
    return {
        "plans": len({r["hios_id"] for r in rows}),
        "pairs": len(rows),
        "counties": len({r["county"] for r in rows}),
        "basket_pairs": sum(r.get("basket", 0) for r in rows),
        "comparable_pairs": sum(r.get("comparable", 0) for r in rows),
    }


def run():
    for file, expected in INPUTS.values():
        require(digest(file) == expected, f"Review new snapshot {file}")
    current = json.loads(PATH["out"].read_bytes())
    history = historical(PATH["puf"], "IL", ISSUERS)
    plans, _, _ = history
    files, indexes = file_routes(history)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "128MB", "max_temp_directory_size": "0GB"}
    ) as db:
        prior, products, stats, held = local_counts(db, history, files)
    result = []
    for link in current["links"]:
        pid, c = link["hios_id"], link["county"]
        if pid[:5] not in ISSUERS:
            continue
        p = current["plans"][pid]
        now = p["rbis"]
        require(
            p["issuer"] == pid[:5]
            and p["product"] == pid[:10]
            and not link["cms_preliminary_partial_county"]
            and now["effective"] == "2027-01-01"
            and now["expiration"] == "2027-12-31"
            and now["exchange"] == "Both"
            and now["published"] == "Yes",
            "New eligibility",
        )
        row = {
            "hios_id": pid,
            "issuer": p["issuer"],
            "network": p["network_id"],
            "service_area": p["service_area_id"],
            "county": c,
            "zips": "",
        }
        label, relation = previous(row, now, history)
        old = plans.get(pid)
        if old and old["METAL LEVEL"] != now["metal"]:
            relation = "metal change"
        key = p["product"] + "/" + p["network_id"]
        if pid[:5] != "54322":
            require(
                key in files and files[key]["network_name"] == label.strip(),
                "Product and network",
            )
        examples = products.get((key, c), set())
        status = prior.get((pid, c))
        group = tier(pid[:5], relation, status == "priced", bool(examples))
        row.update(
            file_key=key if key in files else None,
            relation=relation,
            tier=group,
            prior_status=status,
            product_witness=min(examples)[0] if examples else None,
            catastrophic=now["metal"] == "Catastrophic",
            name_changed=old["PLAN MARKETING NAME"] != now["name"] if old else None,
        )
        if group in (STRICT, OTHER):
            row.update(stats[files[key]["network_key"], c])
        result.append(row)
    require(
        len(result) == len({(r["hios_id"], r["county"]) for r in result}) == 1673,
        "Unexpected scope or duplicate",
    )
    summary = {
        g: summarize([r for r in result if r["tier"] == g])
        for g in sorted({r["tier"] for r in result})
    }
    summary["all_inferred"] = summarize(
        [r for r in result if r["tier"] in (STRICT, OTHER)]
    )
    return {
        "state": "IL",
        "year": 2027,
        "reviewed_on": "2026-12-25",
        "integrated": 0,
        "confirmed_price_links": 0,
        "summary": summary,
        "indexes": indexes,
        "puf": PUF,
        "plan_finder": {"url": URL, "sha256": SHA},
        "files": files,
        "mercycare": mercy(),
        "excluded_provider": held,
        "rows": result,
        "inputs": {str(p): sha for p, sha in INPUTS.values()},
        "limitations": [
            "Network-name routes and product-only indexes. No 2027 price or ZIP eligibility guarantee.",
            "Product witnesses are historical base IDs. No 2026 plan terms or provider participation transferred.",
            "UHC December index stamped 2027-01-01. Inpatient institutional terms only. MercyCare mixed off-exchange link held.",
            "Basket and comparable counts are prior 256-code basket observations, same role and modifier with at least three provider IDs for comparable.",
            "Rates and provider rosters may change. Verify catastrophic eligibility separately.",
        ],
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, separators=(",", ":")))
