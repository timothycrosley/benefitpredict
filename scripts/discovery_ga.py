"""Check Georgia Ambetter plans, products and clinician-directory overlap offline."""

import argparse
import csv
import hashlib
import json
import re
import resource
import subprocess
from collections import Counter, defaultdict
from compression import zstd
from pathlib import Path

import duckdb
import ijson

from scripts.discovery_ky import digest, require

GRID = "https://www.ambetterhealth.com/content/dam/centene/Centene%20Corporate/web-files/Grid/2027-AMB-Grid-Brochure-V3.csv"
CMS = "https://api.centene.com/ambetter/reference/cms-data-index.json"
PLANS = "https://api.centene.com/ambetter/reference/plans.json"
TIC = "https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/2026-12-03_ambetter_index.json"
TIC_SHA = "e874729173aeabb388d93d00c714147522b05b41071f524905ec8219528342e0"
RATE_SHA = "bdd51118ed600e8c33ebfe3ad54c5cce1dc91faaa4af1d04ab918e35db906c67"
EVIDENCE = "63cc26117e8103ac8e6647d76d4d8ab894e854096a8f63e90bf9d66f06610e96"
MANUAL = "https://www.ambetterhealth.com/content/dam/centene/peachstate/ambetter/PDFs/2027-ga-provider-manual.pdf"
BROCHURES = "https://www.ambetterhealth.com/en/ga/2027-brochures/"
EOC = "https://api.centene.com/EOC/2027/"
PINS = {
    "grid.csv": "5045b2719896173420c978e395d0798df0f234d3e91ae964ca79528193c8c08a",
    "index.json": "ddfb53fced1156f6fd2680bc2843e57b71fa249e751d9dce0908de7f3a8fefe9",
    "plans.json": "d2aee40372c651dcf0b22db2f456e004b9364f00a1e0e47d08b9bdd4fbbe1ed8",
    "manual.pdf": "2d9bf505a87ebaf044413800ce7049349500fd77bdbe228d275469da8fe8e9b1",
    "brochures.html": "8fcb8a23d50db23acb0e6130bfae426cbe4332b28e538b023c3ec54d4d67d9ac",
    "001.pdf": "dd75a43640aa67101e60ffec6a69eb524767ce322b48bc8e15b6a208bc0512ed",
    "003.pdf": "5d6de09b62282921dda9f181d667a5b7d7562733d1fafba37bf21c0029f55b4a",
    "006.pdf": "591f7748f1fa57a731e8fcdffd2381c88e790c3240eb4e6bcb75d5956cdfb771",
    "007.pdf": "ded6a41160fc9c9322577cb29beb259611185b01a4e6ae156516a0894e3cee0f",
    "009.pdf": "bf78175e00588609a5d7a4aedffea7ad31ae7ad1ca434a72303943b74f8e5f9d",
}
PRODUCT = {
    "70893GA001": "Premier",
    "70893GA003": "Premier",
    "70893GA006": "Wellstar SELECT",
    "70893GA007": "Plus SELECT",
    "70893GA009": "St. Joseph's Candler SELECT",
}
# These are the primary inventory's current network keys and disclosure labels.
# They remain leads, even when every HIOS plan and NPI in one group matches.
LEADS = {
    "Premier": ("e0ef1e2732d782110b2d", "Exchange GA"),
    "Wellstar SELECT": ("0930128b26ff71d8896e", "Exchange Select Wellstar"),
    "Plus SELECT": ("3b9cb9ade91f88a055bb", "Exchange Select Plus"),
    "St. Joseph's Candler SELECT": (
        "7407c30f813ce370a468",
        "Exchange Select St Joseph Chandler",
    ),
}


def plan_groups(rows, grid):
    result = defaultdict(set)
    for row in rows:
        pid = row["plan_id"]
        if not pid.startswith("70893GA") or 2027 not in row["years"]:
            continue
        product = PRODUCT[pid[:10]]
        require(
            pid in grid
            and pid not in result[product]
            and row["plan_id_type"] == "HIOS-PLAN-ID"
            and row["network"] == [{"network_tier": "PREFERRED"}],
            "Invalid directory plan",
        )
        name = grid[pid]
        if product == "Premier":
            require("SELECT" not in name.upper(), "Unexpected Select")
        else:
            require(
                product in name and product in row["marketing_name"],
                "Check Select title",
            )
        result[product].add(pid)
    require(
        set().union(*result.values()) == set(grid), "Plan list and issuer grid differ"
    )
    return result


def networks_for(ids, groups):
    matched = []
    for name, plans in groups.items():
        if ids & plans:
            require(plans <= ids, "Partial product, retain plan-specific evidence only")
            matched.append(name)
    require(
        matched and ids == set().union(*(groups[k] for k in matched)),
        "Unassigned plans",
    )
    return sorted(matched)


def review_sources(work, shared, root):
    for filename, sha in PINS.items():
        directory = (
            shared if filename in {"grid.csv", "plans.json", "index.json"} else work
        )
        require(digest(directory / filename) == sha, "Changed source " + filename)
    with (shared / "grid.csv").open() as f:
        grid = {
            r["HiosID"][:-3]: r["PlanMktgName1"]
            for r in csv.DictReader(f)
            if r["State"] == "GA" and r["HiosID"].endswith("-01")
        }
    plans = plan_groups(json.loads((shared / "plans.json").read_bytes()), grid)
    require(len(grid) == 36 and set(plans) == LEADS.keys(), "Plan roster changed")

    def pages(path, start, end):
        return " ".join(
            subprocess.check_output(
                ["pdftotext", "-layout", "-f", str(start), "-l", str(end), path, "-"],
                text=True,
            ).split()
        )

    manual = pages(work / "manual.pdf", 16, 17)
    require(
        all(
            q in manual
            for q in (
                "PREMIER:",
                "Piedmont provider",
                "Wellstar provider",
                "St. Joseph Candler’s provider",
                "Off Ex Only",
            )
        ),
        "Review network names",
    )
    urls = set(
        re.findall(
            r'href="(https://api.centene.com/EOC/2027/70893GA\d{3}\.pdf)"',
            (work / "brochures.html").read_text(),
        )
    )
    require(urls == {EOC + p + ".pdf" for p in PRODUCT}, "Product EOC mismatch")
    for product in PRODUCT:
        cover = pages(work / (product[-3:] + ".pdf"), 1, 1)
        require(product + "-2027" in cover, "Wrong EOC")
    path = root / "cache/national-coverage" / (TIC_SHA + ".json")
    require(digest(path) == TIC_SHA, "Index changed")
    matching = [
        g
        for g in json.loads(path.read_bytes())["reporting_structure"]
        if any(p["plan_id"].startswith("70893GA") for p in g["reporting_plans"])
    ]
    (group,) = matching
    (link,) = group["in_network_files"]
    products = Counter(
        p["plan_id"]
        for p in group["reporting_plans"]
        if p["plan_id_type"] == "hios" and p["plan_market_type"] == "individual"
    )
    require(
        set(products) == set(PRODUCT) | {"45495GA004", "45495GA005"},
        "Disclosure scope changed",
    )
    return plans, products, link["location"]


def directory(folder, shared, groups):
    src = folder / "evidence.json"
    require(digest(src) == EVIDENCE, "Unverified evidence")
    meta = json.loads(src.read_bytes())
    listing = json.loads((shared / "index.json").read_bytes())
    require(
        meta["index"] == PINS["index.json"]
        and meta["type"] == "INDIVIDUAL"
        and meta["year"] == 2027
        and meta["tier"] == "PREFERRED"
        and len(meta["sources"]) == 64
        and set(meta["sources"])
        == {u for u in listing["provider_urls"] if "/provider_individual_" in u}
        and PLANS in listing["plan_urls"],
        "Unverified directory scope",
    )
    for filename, sha in meta["files"].items():
        require(digest(folder / filename) == sha, "Directory changed")
    db = duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "130MB",
            "temp_directory": "",
            "preserve_insertion_order": "false",
        }
    )
    try:
        db.read_parquet(str(folder / "memberships.parquet")).create_view("memberships")
        db.read_parquet(str(folder / "addresses.parquet")).create_view("addresses")
        keys = {
            k: networks_for(set(ids), groups)
            for k, ids in db.execute(
                "select plan_set,list(plan_id) from memberships where plan_id like '70893GA%' group by plan_set"
            ).fetchall()
        }
        stats = db.execute("""select count(*),count(distinct (npi,postal,city,street,suite)),count(distinct npi),count(distinct shard),min(as_of),max(as_of)
            from addresses where state='GA'""").fetchone()
        npis = defaultdict(set)
        counts = Counter()
        for key, npi in db.execute(
            "select plan_set,npi from addresses where state='GA'"
        ).fetchall():
            for name in keys[key]:
                npis[name].add(int(npi))
                counts[name] += 1
        return (
            {
                "rows": stats[0],
                "npi_addresses": stats[1],
                "npis": stats[2],
                "shards": stats[3],
                "as_of": [str(d) for d in stats[4:]],
                "plan_sets": keys,
            },
            npis,
            counts,
        )
    finally:
        db.close()


class LimitReached(Exception):
    pass


def bounded_events(stream):
    try:
        yield from ijson.parse(stream)
    except LimitReached:
        return


def references(stream, rosters):
    """Compare names within individual provider references, stopping before rates."""
    all_npis = set().union(*rosters.values())
    by_name = defaultdict(set)
    groups = defaultdict(list)
    matching = defaultdict(list)
    seen = set()
    complete = False
    invalid = 0
    for key, event, value in bounded_events(stream):
        if key == "provider_references" and event == "end_array":
            complete = True
            break
        if key == "provider_references.item" and event == "start_map":
            names = set()
            npis = set()
            group = None
        elif key == "provider_references.item.provider_group_id":
            group = value
        elif key == "provider_references.item.network_name.item":
            names.add(value)
        elif (
            key == "provider_references.item.provider_groups.item.npi.item"
            and value in all_npis
        ):
            npis.add(value)
        elif key == "provider_references.item" and event == "end_map":
            if group is None or group in seen or not names:
                invalid += 1
                continue
            seen.add(group)
            for name in names:
                by_name[name].update(npis)
                groups[name].append(group)
                if npis:
                    matching[name].append(group)
    require(seen, "Missing provider references")
    return {
        "references_complete": complete,
        "reference_count": len(seen),
        "invalid_groups": invalid,
        "labels": {
            name: {
                "groups": len(groups[name]),
                "groups_with_ga_directory_npis": sorted(matching[name]),
                "ga_directory_npis": len(found),
                "distinct_npis_by_directory_product": {
                    p: len(found & s) for p, s in rosters.items()
                },
            }
            for name, found in by_name.items()
        },
    }


def audit_rates(root, rosters):
    filename = root / "archive/blobs" / RATE_SHA[:2] / (RATE_SHA + ".json.zst")
    h = hashlib.sha256()

    class Reader:
        used = 0

        def read(self, n):
            if (
                self.used + n > 2_000_000_000
                or resource.getrusage(resource.RUSAGE_SELF).ru_maxrss > 220_000
            ):
                raise LimitReached
            chunk = reader.read(n)
            h.update(chunk)
            self.used += len(chunk)
            return chunk

    with zstd.open(filename, "rb") as reader:
        stream = Reader()
        totals = references(stream, rosters)
        return {
            "source_key": RATE_SHA,
            "prefix_bytes": stream.used,
            "prefix_sha256": h.hexdigest(),
            **totals,
        }


def review(work, shared, root, folder):
    groups, products, url = review_sources(work, shared, root)
    summary, rosters, counts = directory(folder, shared, groups)
    rate = audit_rates(root, rosters)
    return {
        "year": 2027,
        "state": "GA",
        "issuer": "70893",
        "status": "held_product_network_evidence_only",
        "new_price_associations": 0,
        "sources": {
            "provider_manual": MANUAL,
            "directory_index": CMS,
            "plans": PLANS,
            "grid": GRID,
            "brochures": BROCHURES,
            "tic_index": TIC,
            "filenames": PINS,
            "directory_evidence_sha256": EVIDENCE,
            "tic_index_sha256": TIC_SHA,
        },
        "eoc": {p: EOC + p + ".pdf" for p in PRODUCT},
        "directory": summary,
        "tic": rate | {"url": url, "index_product_counts": products},
        "products": {
            name: {
                "plans": sorted(ids),
                "npis": len(rosters[name]),
                "address_rows": counts[name],
                "candidate_key": LEADS[name][0],
                "candidate_label": LEADS[name][1],
            }
            for name, ids in groups.items()
        },
    }


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    for key in ("work", "shared", "root", "folder"):
        args.add_argument(key, type=Path)
    print(json.dumps(review(**vars(args.parse_args())), sort_keys=True, indent=2))
