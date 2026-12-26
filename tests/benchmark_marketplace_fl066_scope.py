"""Plan-level network/shard exceptions. Local pinned summaries only, no price assignment."""

import json
import tempfile
from collections import defaultdict
from pathlib import Path

import duckdb

from scripts import marketplace_directory_inventory as inventory
from scripts.marketplace_ne_plans import INPUTS, RAW
from scripts.marketplace_oscar_overlap import checked, load
from scripts.marketplace_oscar_residual import PINS
from scripts.marketplace_oscar_tx import PLAN_HASH, PLANS, plans
from scripts.marketplace_oscar_tx_expand import NETWORKS, route
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation
from tests import benchmark_marketplace_fl066_conflicts as conflicts
from tests.benchmark_marketplace_fl066_conflicts import BASE, HOLD
from tests.benchmark_marketplace_oscar import records

ONE = "21525FL001"
TWO = "21525FL002"
OUTLIER = ONE + "0045"
TAGS = {"FLN002": "FL066", "FLN003": "FL070"}


def provider_files():
    files, leads = inventory.rows()
    panels = {}
    found = defaultdict(list)
    for tag in TAGS.values():
        _, _, _, _, _, shard, suffix, digest = NETWORKS[tag]
        url = "https://d3ul0st9g52g6o.cloudfront.net/ffm/providers_" + suffix + ".json"
        require(
            [(f[3], f[5]) for f in files if f[0] == shard] == [(url, digest)],
            "Directory changed",
        )
        panels[tag] = {"url": url, "file": shard, "digest": digest}
    for name, year, pid, issuer, _ in leads:
        if issuer == "21525" and name.startswith("provider-") and year == 2027:
            found[pid].append(name)
    return panels, found


def puf(panels):
    networks = {}
    for r in records("network"):
        if r["IssuerId"] != "21525":
            continue
        net = r["NetworkId"]
        tag = TAGS[net]
        label, name, key, products, digest, *_ = NETWORKS[tag]
        directory = f"https://www.hioscar.com/search/?networkId={tag[2:]}&year=2027"
        url, held = route(tag)
        require(
            net not in networks
            and r["SourceName"] == "HIOS"
            and r["NetworkURL"] == directory
            and r["NetworkName"] == name,
            "PUF network drift",
        )
        networks[net] = {
            "tag": tag,
            "tic_label": label,
            "puf_name": name,
            "network": key,
            "products": products,
            "rate_url": url,
            "rate_digest": digest,
            "held_product": held,
            "search_url": directory,
            "shard": panels[tag],
        }
    require(networks.keys() == TAGS.keys(), "PUF network missing")
    return networks


def scope(d):
    panels, found = provider_files()
    networks = puf(panels)
    data = json.loads(checked(PLANS, PLAN_HASH))
    titles = plans(data, ONE) | plans(data, TWO)
    proof = json.loads(checked(BASE / "FL066-evidence.json", PINS["FL066"][0]))
    load(
        d,
        "market",
        Path(proof["stage"]) / "plans.parquet",
        proof["candidate"]["plans.parquet"],
    )
    variants = defaultdict(list)
    attrs = {}
    for row in records("plan-attributes"):
        if row["IssuerId"] != "21525":
            continue
        plan = row["StandardComponentId"]
        key = (
            row["PlanMarketingName"],
            row["NetworkId"],
            row["ServiceAreaId"],
            row["QHPNonQHPTypeId"],
        )
        require(
            attrs.setdefault(plan, key) == key and plan[:10] == row["HIOSProductId"],
            "Variant conflict",
        )
        variants[plan].append(row["PlanId"])
    catalog = defaultdict(list)
    for (
        plan,
        net,
        name,
        county,
    ) in d.execute("""select plan_id,network,name,county from market
        where year=2027 and starts_with(plan_id,'21525FL') order by plan_id,county""").fetchall():
        title, network, _, _ = attrs[plan]
        require(
            name == title and networks[network]["network"] == net, "Catalog mismatch"
        )
        catalog[plan].append(county)
    summary_urls = {
        r["plan_id"]: r["summary_url"]
        for r in data
        if r["plan_id"] in attrs and 2027 in r["years"]
    }
    result = {}
    for pid, (title, network, area, kind) in sorted(attrs.items()):
        expected = networks[network]["shard"]["file"]
        actual = sorted(found.get(pid, []))
        result[pid] = {
            "title": title,
            "issuer_title": titles.get(pid),
            "summary": summary_urls.get(pid),
            "market": kind,
            "network": network,
            "area": area,
            "expected_by_peers": expected,
            "actual": actual,
            "aligned": actual == [expected],
            "variants": sorted(variants[pid]),
            "counties": catalog.get(pid, []),
        }
    unmapped = sorted(found.keys() - result.keys())
    return result, networks, unmapped


def validate(d, rows, networks):
    cohorts = defaultdict(list)
    areas = {}
    mismatches = []
    for pid, row in rows.items():
        key = (pid[:10], row["network"], row["area"])
        require(
            row["title"] == row["issuer_title"]
            and row["market"] == "Both"
            and pid + "-01" in row["variants"],
            "Plan mismatch",
        )
        require(
            row["summary"]
            == "https://www.hioscar.com/hx/sbc?state=fl&year=2027&hios=" + pid + "-01",
            "Not standard HIOS",
        )
        require(
            row["title"].endswith(" | with AdventHealth") == (row["area"] == "FLS005"),
            "Changed plan family",
        )
        require(
            areas.setdefault(row["area"], row["counties"]) == row["counties"],
            "Service geography divergence",
        )
        if not row["aligned"]:
            mismatches.append(pid)
        cohorts[key].append(pid)
    require(
        {k: len(v) for k, v in cohorts.items()}
        == {
            (ONE, "FLN002", "FLS005"): 22,
            (ONE, "FLN003", "FLS003"): 14,
            (TWO, "FLN002", "FLS006"): 20,
        },
        "Design count drift",
    )
    require(
        mismatches == [OUTLIER] and rows[OUTLIER]["actual"] == [NETWORKS["FL070"][5]],
        "Unexpected shard disagreement",
    )
    require(
        areas["FLS005"] == areas["FLS003"]
        and len(areas["FLS005"]) == 12
        and len(areas["FLS006"]) == 22
        and not set(areas["FLS006"]) & set(areas["FLS005"]),
        "Changed geography",
    )
    require(
        networks["FLN002"]["held_product"] == [ONE]
        and not networks["FLN003"]["held_product"],
        "Changed rate route",
    )
    require(
        rows[OUTLIER]["title"].removesuffix(" | with AdventHealth")
        == rows[ONE + "0017"]["title"]
        == rows[TWO + "0013"]["title"],
        "Unexpected near match",
    )
    target = {
        (p, c)
        for p in cohorts[ONE, "FLN002", "FLS005"]
        if p != OUTLIER
        for c in areas["FLS005"]
    }
    for table in ("catalog", "listed", "supported"):
        require(
            set(d.execute(f"select distinct plan_id,county from {table}").fetchall())
            == target,
            "Held scope changed " + table,
        )
    require(
        d.execute("""select distinct shard from supported""").fetchall()
        == [(NETWORKS["FL066"][5],)],
        "Incorrect shard",
    )
    return {
        "cohorts": {" ".join(k): sorted(v) for k, v in cohorts.items()},
        "unresolved": OUTLIER,
        "aligned_for_product_review": len(target),
        "excluded_pairs": len(rows[OUTLIER]["counties"]),
        "variants": sum(len(r["variants"]) for r in rows.values()),
    }


def conservative(d):
    q = d.execute
    conflicts.targets(d)
    for tag in TAGS.values():
        conflicts.screen(d, tag)
        for table in ("people", "peers", "terms"):
            q(f"drop table {table}")
    q("""create temp table outcome as select l.*,a.multi_bill,a.same_pair,a.conflict,a.exact_term,
      coalesce(b.multi_bill or b.conflict,false) sibling_conflict,
      coalesce(l.scoped and a.exact_term and not a.conflict and not a.multi_bill,false) local_ok
      from leads l left join wanted using(npi,ein,code,service_codes,scope,cents,expires,provider_group_id,rate_group_id)
      left join FL066check a using(idx) left join FL070check b using(idx)""")
    q("""create temp table strict as
       select plan_id,county,code,count(*) links
       from outcome group by all having bool_and(local_ok and not sibling_conflict)""")
    audit = {
        "counts": {
            "all": q(
                "select count(*),count(distinct(plan_id,county,code)),count(distinct(plan_id,county)) from outcome"
            ).fetchall()[0],
            "strict": q(
                "select sum(links),count(*),count(distinct(plan_id,county)) from strict"
            ).fetchall()[0],
        }
    }
    q("drop table leads")
    for tag in TAGS.values():
        q(f"drop table {tag}check")
    # Keep the full source POS list for conflict veto, role-specific
    # subset only for support. Never use a sibling as positive proof.
    q("update wanted set scope=string_split(service_codes,',')")
    for tag in TAGS.values():
        conflicts.screen(d, tag)
        for table in ("people", "peers", "terms"):
            q(f"drop table {table}")
    q("""create temp table reviewed as
        select o.*,coalesce(a.exact_term and not a.multi_bill and not a.conflict
            and not coalesce(b.conflict or b.multi_bill,false),false) clean
        from outcome o join strict using(plan_id,county,code)
        left join wanted using(npi,ein,code,service_codes,cents,expires,provider_group_id,rate_group_id)
        left join FL066check a using(idx) left join FL070check b using(idx)""")
    q("""create temp table private_units as from reviewed
       qualify bool_and(clean) over(partition by plan_id,county,code)""")
    require(
        not q(
            """from private_units where not coalesce(local_ok and not sibling_conflict
        and exact_term and len(scope)>0 and shard=? and plan_id<>? and regexp_full_match(npi,'1[0-9]{9}'),false)
        limit 1""",
            [NETWORKS["FL066"][5], OUTLIER],
        ).fetchall(),
        "Unexpected retained witness",
    )
    audit["clean"] = (
        q("""select count(*),count(distinct(plan_id,county,code)),count(distinct(plan_id,county)),
       count(distinct npi),count(distinct ein) from private_units""").fetchall()[0]
    )
    audit["codes"] = q(
        "select code,count(*),count(distinct(plan_id,county)) from private_units group by all order by code"
    ).fetchall()
    audit["clean_office"] = (
        q("""select code,count(*),count(distinct(plan_id,county)) from private_units
        where role='primary' and list_contains(scope,'11') group by all order by code""").fetchall()
    )
    return audit


def run():
    with (
        reservation(5000000),
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "380MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        rows, networks, extra = scope(d)
        size = conflicts.inputs(d)
        summary = validate(d, rows, networks)
        audit = conservative(d)
        dest = Path(
            tempfile.mkdtemp(
                prefix="fl066-scope-",
                dir=data_directory(ROOT / "reports/national-coordination/integration"),
            )
        )
        witness = dest / "witness.parquet"
        d.execute(
            """copy (select * exclude(ein) from private_units order by plan_id,county,code,npi,provider_id,role,rate_group_id,provider_group_id)
         to ? (format parquet,compression zstd)""",
            [str(witness)],
        )
        data = {
            "summary": summary,
            "private": True,
            "credit": 0,
            "networks": networks,
            "plans": rows,
            "directory_without_puf": extra,
            "puf": {
                k: INPUTS[RAW / k]
                for k in ("network-puf.zip", "plan-attributes-puf.zip")
            },
            "inventory": inventory.PINS,
            "issuer": PLAN_HASH,
            "hold": HOLD,
            "accepted": PINS["FL066"][0],
            "typed_replay_bytes": size,
            "audit": audit,
            "witness_sha": hashfile(witness),
            "limits": [
                "2027 IDs, titles and network links corroborate 252 listings for FL066 product review only. The 2026-12-01 disclosure labels FL066 Individual Florida HMO and identifies product 21525FL001 on both 066 and 070.",
                "Shard numbers and co-occurring designs are not authoritative network assignments. Numeric network URLs and disclosure filenames alone do not establish applicability.",
                "0045 is on the Broad-associated shard only. FLS005 and FLS003 share all counties. Do not switch network or borrow peers. Extra directory IDs are outside the PUF population.",
                "No direct or clinical credit. The clean array counts witness rows, units, listings, NPIs and billers. Site and plan-to-rate applicability remain unverified.",
            ],
        }
        out = dest / "scope.json"
        out.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")
        print(
            out,
            hashfile(out),
            summary["aligned_for_product_review"],
            summary["excluded_pairs"],
            summary["variants"],
        )
        print(audit["counts"], audit["clean"], audit["clean_office"])


if __name__ == "__main__":
    run()
