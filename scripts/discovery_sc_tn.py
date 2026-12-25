"""Private SC and TN 2027 Blue network and retained disclosure audit.
Offline research only. No negotiated rates or provider identifiers are output.
"""

import csv
import hashlib
import io
import json
import re
import subprocess
from collections import Counter, defaultdict
from compression import zstd
from pathlib import Path
from zipfile import ZipFile

import duckdb
import ijson

from scripts import wa_lookup as wa
from scripts.discovery_continuity import unique
from scripts.discovery_rates import digest, require

SSD = Path("/mnt/benefitpredict")
RAW = SSD / "raw/parity20"
BASE = SSD / "staging/broad-20261223/release"
LOCAL = Path.home() / "Projects/benefitpredict/build"
BASKET = Path("/mnt/benefitpredict/reports/basket-5nklk3w3/basket.parquet")
REGISTRY = Path(
    "/mnt/benefitpredict/staging/national-providers-20261220/registry.parquet"
)
DIRECTORY = (
    Path.home()
    / ".cache/benefitpredict/national-20261212/providers/30126e0090b30625a8c6.json"
)
REVIEW = {
    "SC": (
        "26065",
        "mr26065SC-ce460f8073a44fae",
        "plan-8336f2dfec612694",
        "https://d2vbl1kcu4hfid.cloudfront.net/bcbssc_index.json",
        "be66e0c146577ce8ed643cdbc57e2b85100996bcfb033aaf1f74b0f965459826",
        "2026-11-10",
    ),
    "TN": (
        "14002",
        "mr14002TN-c42c144efbc66616",
        "plan-109ec14fc49395b9",
        "https://d7k0rj9u1dp84.cloudfront.net/TCR_TOC_Output/NON-ASO/2026-11-27_bcbst_index.json",
        "c5c33de2ca71c22a0c14ab85e2d8e6ee7253a17e3371e28630e3108aa0a70c16",
        "2026-11-27",
    ),
}
PUFS = {
    "network": "974acf182f959439f335d747ebcf5c4ca1530c332eab44a932b619b1aeba20fc",
    "service-area": "c192a6df3c6d4993e09061e761c890b08811f357981c53db9fdb6d4d43b5ca6a",
    "plan-attributes": "25bee7b3122ebf9fb49c3b4eee6fbbf65e9c099785c4e019477ab71b363bdcd9",
}
TIERS = {
    "SCN001": "BLUEESSENTIALS-NETWORK",
    "SCN003": "MUSC-HEALTH-ALLIANCE",
    "SCN004": "PRISMA-HEALTH-UPSTATE-NETWORK",
    "SCN005": "CONGAREE-NETWORK",
    "SCN006": "PEE-DEE-NETWORK",
    "SCN008": "BEAUFORT-NETWORK",
    "TNN001": "BLUE-NETWORK-S",
    "TNN003": "BLUE-NETWORK-E",
}
PANELS = {
    "SCN001": "IE",
    "SCN003": "LB",
    "SCN004": "UB",
    "SCN005": "EC",
    "SCN006": "EP",
    "SCN008": "EB",
}
SBC = Path("build/discovery-sc-tn/B19E.pdf")
SBC_URL = "https://www.bcbst.com/sbc/2027/127600/B19E_SBC.pdf"
PINS = {
    SBC: "eb2edb267823af00db43cec1add41027125fdb5cc32b2bcaaaba82ddc3b36dc5",
    Path(
        "site/us/data/SC.json"
    ): "382c8ba5641c2661779cdd19b434fb435cd1d6d3a858e6226b0c00265e5b572e",
    LOCAL
    / "parity20/manifest.csv": "d326fc2827437f6463ce01f93e14425ddf768daead1cace866d9ff88b4e51701",
    LOCAL
    / "pricecheck19/sources.csv": "f9a92b6fd86bb892f6977c0d9a5d3a7d794589b26d5a00faeaef5d6ccbc4e0ce",
    LOCAL
    / "pricecheck19/rates.csv": "def82e3ffd8328cd5a27cb5a8aebf6f98fc87e3c719963f4d5d4f06a4137b12a",
    BASKET: "8f8762277c43e4a2d353afade4144050a215b3064bd9eb4382f73088774bf254",
    REGISTRY: "f8660ef381b183f929148831254e577804258c3465eb34fbae6b4b0adaed682a",
    DIRECTORY: "76a70102ed93c803baf99fdbc68a80dbb8f1361af73fe287d8d6343f00689b64",
    BASE
    / "SC/data.json": "1a54a67171085708e86e6948d5ccb9f182712cef80ef949bc142f858e11b9b3c",
    BASE
    / "TN/data.json": "1c7d81135ea89fa0cc7cf71f8ba54af813745fe971b8d063790cc07cc9261638",
}


def puf(k):
    file = RAW / (k + "-puf.zip")
    require(digest(file) == PUFS[k], "PUF changed")
    with ZipFile(file) as z:
        (member,) = z.namelist()
        for r in csv.DictReader(io.TextIOWrapper(z.open(member), encoding="utf-8-sig")):
            if (
                r["IssuerId"] in {"14002", "26065"}
                and r["MarketCoverage"] == "Individual"
                and r["DentalOnlyPlan"] == "No"
            ):
                require(
                    r["BusinessYear"] == "2027"
                    and REVIEW[r["StateCode"]][0] == r["IssuerId"],
                    "Year or state",
                )
                yield r


def csv_records(name):
    with (LOCAL / name).open() as f:
        yield from csv.DictReader(f)


def med_tier(plan):
    require(
        2027 in plan["years"] and plan["plan_id_type"] == "HIOS-PLAN-ID",
        "Issuer year or ID type",
    )
    tiers = [
        p["network_tier"]
        for p in plan["network"]
        if p["network_tier"] not in ("VISIONBLUE", "DENTALBLUE")
    ]
    require(len(tiers) == 1 and tiers[0] in TIERS.values(), "Ambiguous medical tier")
    return tiers[0]


def crosswalk():
    sources = {}
    members = {r["name"]: r for r in csv_records("parity20/manifest.csv")}
    active = {}
    for st, (issuer, idx, plan_file, toc, h, dt) in REVIEW.items():
        for name in (idx, plan_file):
            require(
                digest(RAW / name) == members[name]["sha256"],
                "Retained issuer metadata changed",
            )
        master = json.loads((RAW / idx).read_bytes())
        require(master["plan_urls"] == [members[plan_file]["source"]], "Plan URL")
        current = unique(
            (
                p
                for p in json.loads((RAW / plan_file).read_bytes())
                if 2027 in p["years"]
            ),
            lambda p: p["plan_id"],
        )
        require(all(k.startswith(issuer + st) for k in current), "Cross-issuer plans")
        active.update(current)
        sources[st] = {
            "index": toc,
            "sha256": h,
            "snapshot": dt,
            "plan_source": members[plan_file]["source"],
            "plan_sha256": members[plan_file]["sha256"],
            "issuer_index": members[idx]["source"],
            "issuer_sha256": members[idx]["sha256"],
            "directories": master["provider_urls"],
        }
    nets = unique(puf("network"), lambda r: r["NetworkId"])
    areas = defaultdict(set)
    for r in puf("service-area"):
        require(
            r["PartialCounty"] in ("", "No") and not r["ZipCodes"],
            "Review partial county",
        )
        if r["CoverEntireState"] == "Yes":
            require(
                r["ServiceAreaId"] == "SCS001" and not r["County"], "Review statewide"
            )
            areas[r["ServiceAreaId"]].update(
                json.loads(Path("site/us/data/SC.json").read_bytes())
            )
        else:
            require(r["County"] not in areas[r["ServiceAreaId"]], "Duplicate county")
            areas[r["ServiceAreaId"]].add(r["County"])
    plans = {}
    for r in puf("plan-attributes"):
        pid, net = r["StandardComponentId"], r["NetworkId"]
        if r["PlanId"] != pid + "-01" or r["QHPNonQHPTypeId"] != "Both":
            continue
        p = active[pid]
        require(
            pid not in plans
            and med_tier(p) == TIERS[net]
            and pid.startswith(nets[net]["IssuerId"] + r["StateCode"])
            and r["HIOSProductId"] == pid[:10]
            and r["PlanEffectiveDate"] == "2027-01-01"
            and r["PlanExpirationDate"] == "2027-12-31"
            and r["ChildOnlyOffering"] == "Allows Adult and Child-Only",
            "Identity, tier or eligibility",
        )
        require(
            r["PlanMarketingName"].split()[1] == p["marketing_name"].split()[1],
            f"Name conflict {pid}",
        )
        plans[pid] = {
            "name": p["marketing_name"],
            "cms_name": r["PlanMarketingName"],
            "amount_conflict": re.findall(r"\$\d+", r["PlanMarketingName"])
            != re.findall(r"\$\d+", p["marketing_name"]),
            "issuer": pid[:5],
            "tier": TIERS[net],
            "network": net,
            "network_name": nets[net]["NetworkName"],
            "directory": nets[net]["NetworkURL"],
            "exchange": r["QHPNonQHPTypeId"],
            "age_scope": r["ChildOnlyOffering"],
            "area": r["ServiceAreaId"],
            "type": r["PlanType"],
            "metal": r["MetalLevel"],
            "sbc": p["summary_url"],
            "updated": p["last_updated_on"],
        }
    require(plans.keys() == active.keys() and len(plans) == 171, "Roster mismatch")
    pairs = {(pid, c) for pid, p in plans.items() for c in areas[p["area"]]}
    require(len(pairs) == 2127, "Plan county count")
    return plans, pairs, sources


def toc_groups(st):
    issuer, _, _, _, h, _ = REVIEW[st]
    path = SSD / "archive/blobs" / h[:2] / (h + ".json.zst")
    with zstd.open(path) as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == h, "Index hash")
    with zstd.open(path) as f:
        for g in ijson.items(f, "reporting_structure.item"):
            ids = [
                p["plan_id"]
                for p in g["reporting_plans"]
                if p["plan_id"].startswith(issuer + st)
                and p["plan_id_type"] == "HIOS"
                and p["plan_market_type"] == "individual"
            ]
            if ids:
                yield ids, g.get("in_network_files", [])


def schedule_urls(plans):
    result = {}
    variants = defaultdict(set)
    for ids, files in toc_groups("SC"):
        for variant in ids:
            pid = variant[:14]
            if pid not in plans:
                continue
            require(re.fullmatch(r"26065SC\d{9}", variant), "Unexpected SC identifier")
            net = plans[pid]["network"]
            urls = sorted(f["location"] for f in files)
            require(
                result.setdefault(net, urls) == urls
                and len(urls) == (2 if net == "SCN001" else 1)
                and all(
                    f"_bluecross_{PANELS[net]}_in-network-rates_" in u for u in urls
                ),
                "Contradictory individual schedule",
            )
            variants[pid].add(variant[14:])
    for pid, p in plans.items():
        if not pid.startswith("26065"):
            continue
        if variants[pid]:
            require("01" in variants[pid], "Missing standard variant")
            p.update(tic_basis="exact", variants=sorted(variants[pid]))
        else:
            require(
                pid[7:10] in ("070", "071", "072", "073", "074")
                and pid[10:] in ("0015", "0016"),
                "New SC gap",
            )
            p.update(tic_basis="peer", variants=[])
    groups = 0
    for ids, files in toc_groups("TN"):
        require(ids == ["14002TN040"], "Unexpected product")
        groups += 1
        for net, n in (("TNN001", 32), ("TNN003", 16)):
            urls = sorted(
                f["location"]
                for f in files
                if f["description"]
                == f"In-Network File Network {TIERS[net][-1]} - Home"
            )
            require(
                len(urls) == n
                and len(set(urls)) == n
                and all(
                    u.endswith(f"_{i:04}_of_{n}.json.gz") for i, u in enumerate(urls, 1)
                )
                and result.setdefault(net, urls) == urls,
                "Incomplete or inconsistent home parts",
            )
    require(groups == 2 and result.keys() == TIERS.keys(), "Schedule scope")
    for pid, p in plans.items():
        if pid.startswith("14002"):
            require(pid[:10] == "14002TN040", "Unexpected TN product")
            p.update(tic_basis="product")
    files = defaultdict(set)
    for r in csv_records("pricecheck19/sources.csv"):
        if r["source_without_query"].startswith(
            ("https://d2vbl1kcu4hfid.", "https://d7k0rj9u1dp84.")
        ):
            files[r["source_without_query"]].add(r["sha256"])
    audits = {
        r["sha256"]: r
        for r in csv_records("pricecheck19/rates.csv")
        if r["states"] in ("SC", "TN")
    }
    panels = {}
    for net, urls in result.items():
        links = {}
        for u in urls:
            (h,) = files[u]
            check = audits[h]
            require(
                check["header_dates"] == REVIEW[net[:2]][-1]
                and check["checksum"] == "ok"
                and check["finding"] == "price found",
                "Rate audit",
            )
            links[h] = u
        require(len(links) == len(urls), "Duplicate schedule part")
        panels[net] = {"files": links}
    return panels


def get_prior(db, plans, pairs, panels):
    links = {}
    for st, (issuer, *_) in REVIEW.items():
        folder = BASE / st
        m = json.loads((folder / "data.json").read_bytes())
        for table in ("plans", "prices"):
            path = folder / (table + ".parquet")
            require(digest(path) == m["sha256"][path.name], "Baseline drift")
            db.read_parquet(str(path)).create_view(table, replace=True)
        for pid, c, key, name, evidence in db.execute(
            "select plan_id,county,network,network_name,evidence from plans where year=2027 and left(plan_id,5)=?",
            [issuer],
        ).fetchall():
            p = plans[pid]
            require(
                (pid, c) not in links
                and name == p["network_name"]
                and evidence
                == {"peer": None, "exact": "exact", "product": "network-name match"}[
                    p["tic_basis"]
                ],
                "Plan evidence conflict",
            )
            if key:
                require(
                    panels[p["network"]].setdefault("key", key) == key,
                    "Conflicting panel",
                )
            links[pid, c] = {"plan_id": pid, "county": c, "prior_route": key}
        for net, panel in panels.items():
            if not net.startswith(st):
                continue
            k = panel["key"]
            used = {
                h
                for (h,) in db.execute(
                    "select distinct unnest(sources) from prices where network=?", [k]
                ).fetchall()
            }
            require(used and used <= panel["files"].keys(), "Unexpected prior source")
            panel["prior_sources"] = sorted(used)
            metrics = db.execute(
                """select county,list(distinct code order by code) from prices semi join basket using(code)
                where network=? and basis='negotiated' and modifier='' and scope='single network' group by all""",
                [k],
            ).fetchall()
            panel["prior_basket_codes"] = dict(metrics)
    require(links.keys() == pairs, "CMS geography mismatch")
    return links


def preferred(item):
    return {
        p["plan_id"]
        for p in item["plans"]
        if 2027 in p["years"]
        and p["plan_id_type"] == "HIOS-PLAN-ID"
        and p["network_tier"] == "PREFERRED"
    }


def directory(plans):
    by_net = defaultdict(set)
    for pid, p in plans.items():
        if pid.startswith("26065"):
            by_net[p["network"]].add(pid)
    result = defaultdict(set)
    with DIRECTORY.open("rb") as stream:
        for item in ijson.items(stream, "item"):
            if not ("2025-12-25" <= item["last_updated_on"] <= "2026-12-25") or item[
                "type"
            ] not in {"INDIVIDUAL", "GROUP", "FACILITY"}:
                continue
            postals = {
                a["zip"][:5]
                for a in item["addresses"]
                if a["state"] == "SC" and re.fullmatch(r"\d{5}", a["zip"][:5])
            }
            if not postals:
                continue
            present = preferred(item)
            for net, expected in by_net.items():
                if expected <= present:
                    result[net].update(
                        (item["npi"], postal, item["type"], item["last_updated_on"])
                        for postal in postals
                    )
    return result


def array_table(db, name, cols, records):
    require(records, "No local observations")
    sql = ",".join("unnest(?::varchar[]) as " + field for field in cols.split())
    db.execute(
        f"create or replace temp table {name} as select {sql}",
        list(zip(*records, strict=True)),
    )


def match_rules(db):
    roles = wa.web.WHO | wa.EXTRA
    allowed = set()
    for (code,) in db.execute("select code from basket").fetchall():
        for role, mode, places in wa.rules("CPT" if code.isdigit() else "HCPCS", code):
            if mode == "":
                allowed.update((code, role, pos) for pos in places)
    array_table(db, "permitted", "code practice pos", allowed)
    array_table(
        db,
        "tax_rules",
        "practice tax_prefix",
        [(role, t) for role, prefixes in roles.items() for t in prefixes],
    )
    db.execute(
        """create temp table local_npi as
        select npi,kind,county,postal,tax from read_parquet(?) where state='SC' and county is not null
        and regexp_full_match(postal,'[0-9]{5}')""",
        [str(REGISTRY)],
    )
    db.execute("""create temp table specialties as select distinct tax,practice from
        (select tax,unnest(string_split(tax,' ')) as taxonomy from (select distinct tax from local_npi where kind='1'))
        join tax_rules on starts_with(taxonomy,tax_prefix)""")


def classify(modifier, kind, service_codes):
    if kind == "institutional" and not modifier and service_codes in ("22", "24"):
        return "facility_" + service_codes
    if kind == "professional" and modifier == "00":
        return "literal_00"
    return None


def screen_source(db, h, hashes):
    base = SSD / "normalized/national-20261220" / h
    hashes.update({str(base / "meta.json"): digest(base / "meta.json")})
    meta = json.loads((base / "meta.json").read_bytes())
    require(
        meta["last_updated_on"] == "2026-11-10"
        and all(
            c["price"] and c["network"] and not c["missing_rosters"]
            for c in meta["checks"]
        ),
        "SC normalized metadata",
    )
    for table in ("rates", "providers", "rate_providers"):
        f = base / (table + ".parquet")
        hashes[str(f)] = digest(f)
        db.read_parquet(str(f)).create_view(table, replace=True)
    db.execute("""create or replace temp table candidates as
      select rate_group_id,billing_code as code,billing_class,modifiers,service_codes,round(negotiated_rate*100)::bigint as cents
      from rates semi join basket on code=billing_code
      where (billing_code_type='HCPCS' or (billing_code_type='CPT' and regexp_full_match(billing_code,'[0-9]{5}')))
       and negotiated_type='negotiated' and negotiated_rate between 0.2 and 10000000
       and abs(round(negotiated_rate*100)-negotiated_rate*100)<0.000001
       and ((billing_class='professional' and modifiers='00')
         or (billing_class='institutional' and modifiers='' and service_codes in ('22','24')))""")
    summaries = Counter()
    for group, mod, pos, count in db.execute(
        "select billing_class,modifiers,service_codes,count(*) from candidates group by all"
    ).fetchall():
        summaries[classify(mod, group, pos)] += count
    if not summaries:
        return {}, []
    db.execute("""create or replace temp table terms as select c.* from candidates c semi join (
        select rate_group_id from rates semi join candidates using(rate_group_id) group by 1 having count(*)=1
    ) using(rate_group_id)""")
    db.execute("""create or replace temp table matched as
        select distinct provider_group_id,npi,county,regexp_replace(tin,'[^0-9]','','g') as ein,kind,tax,category
        from providers join roster using(npi)
        where regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}') and len(list_distinct(string_split(ein,'')))>1 and ein not in ('123456789','987654321')""")
    db.execute("""create or replace temp table relevant_links as
        select rate_group_id,provider_group_id from rate_providers semi join terms using(rate_group_id)
        semi join matched using(provider_group_id)""")
    # For each group require one observed positive amount before counting it.
    results = []
    for label in summaries:
        if label == "literal_00":
            db.execute("""create or replace temp table select_terms as select distinct t.rate_group_id,t.code,t.cents,p.practice
                from terms t join permitted p using(code) where t.billing_class='professional'
                and list_contains(string_split(t.service_codes,','),p.pos)""")
            sql = """select distinct county,code,practice,ein,cents from matched join specialties using(tax)
                join relevant_links using(provider_group_id) join select_terms using(rate_group_id,practice)
                where kind='1' and category='INDIVIDUAL'"""
        else:
            sql = f"""select distinct county,code,'facility' practice,ein,cents from matched
                  join relevant_links using(provider_group_id) join terms using(rate_group_id)
                  where billing_class='institutional' and service_codes='{label[-2:]}'
                    and kind='2' and category='FACILITY'"""
        for county, code, groups in db.execute(f"""with unique_group as (
          select county,code,practice,ein from ({sql})
          group by all having min(cents)=max(cents)),
          counts as (select county,code,practice,count(*) n from unique_group group by all)
          select county,code,max(n) from counts group by all order by county,code""").fetchall():
            results.append((label, county, code, groups))
    return summaries, results


def sc_check(db, plans, links, panels, hashes):
    match_rules(db)
    rosters = directory(plans)
    for net in PANELS:
        counts = defaultdict(lambda: defaultdict(dict))
        array_table(db, "dir_data", "npi postal category updated", sorted(rosters[net]))
        db.execute("""create or replace temp table roster as select distinct npi,kind,county,category,tax,updated
              from local_npi join dir_data using(npi,postal)
              where (kind='1')=(category='INDIVIDUAL')""")
        npi = db.execute("""select county,count(distinct npi) filter (kind='1'), count(distinct npi) filter (category='FACILITY')
            from roster group by all""").fetchall()
        clinicians = {county: n for county, n, _ in npi}
        facilities = {county: n for county, _, n in npi}
        panel = panels[net]
        panel["directory_rows"] = len(rosters[net])
        panel["candidate_counts"] = {}
        for h in panel["files"]:
            summary, observed = screen_source(db, h, hashes)
            panel["candidate_counts"][h] = summary
            for label, c, code, n in observed:
                require(code not in counts[c][label], "Duplicate source")
                counts[c][label][code] = n
        offered = set()
        for (pid, c), r in links.items():
            if plans[pid]["network"] != net:
                continue
            offered.add(c)
            r.update(clinicians=clinicians.get(c, 0), facilities=facilities.get(c, 0))
            for label, service in counts[c].items():
                r[label] = len(service)
                r[label + "_three"] = sum(n >= 3 for n in service.values())
        panel["held_service_counts"] = {
            c: data for c, data in counts.items() if data and c in offered
        }


def verify_sbc(plans, text):
    affected = sorted(pid for pid, p in plans.items() if p["amount_conflict"])
    require(
        len(affected) == 8
        and all(
            plans[k]["network"] == "TNN003"
            and plans[k]["sbc"] == SBC_URL
            and "B19E" in plans[k]["name"]
            and "$60 PCP" in plans[k]["name"]
            and "$65 PCP" in plans[k]["cms_name"]
            for k in affected
        ),
        "Unexpected name conflict",
    )
    require(
        "01/01/2027- 12/31/2027" in text
        and "Bronze B19E Network E" in text
        and re.search(
            r"Primary care visit to treat an\s+\$65 copayment/visit,[^\n]*\n[^\n]*\n\s*Deductible does not apply",
            text,
        ),
        "SBC wording",
    )
    return {
        "plans": affected,
        "url": SBC_URL,
        "sha256": PINS[SBC],
        "retrieved": "2026-12-25",
        "page": 2,
        "pcp_in_network_copay_cents": 6500,
        "deductible_applies": False,
    }


LABELS = ("facility_22", "facility_24", "literal_00")


def annotate(r, panel):
    county = r["county"]
    prior = (
        set(panel["prior_basket_codes"].get(county, ())) if r["prior_route"] else set()
    )
    r["prior_basket"] = len(prior)
    for label, obs in panel.get("held_service_counts", {}).get(county, {}).items():
        r[label + "_outside_prior"] = len(obs.keys() - prior)


def summarize(rows):
    result = {
        "pairs": len(rows),
        "plans": len({r["plan_id"] for r in rows}),
        "counties": len({r["county"] for r in rows}),
        "prior_route": sum(bool(r["prior_route"]) for r in rows),
        "prior_basket": sum(bool(r["prior_basket"]) for r in rows),
    }
    if any("clinicians" in r for r in rows):
        result.update(
            {k: sum(bool(r[k]) for r in rows) for k in ("clinicians", "facilities")}
        )
        for label in LABELS:
            result[label] = {
                "pairs": sum(bool(r.get(label)) for r in rows),
                "services": sum(r.get(label, 0) for r in rows),
                "three_billing_groups": sum(r.get(label + "_three", 0) for r in rows),
                "outside_prior": sum(r.get(label + "_outside_prior", 0) for r in rows),
            }
    return result


def main():
    for path, h in PINS.items():
        require(digest(path) == h, f"Changed input: {path}")
    hashes = {str(p): h for p, h in PINS.items()}
    plans, pairs, sources = crosswalk()
    sources["SC"]["directory_sha256"] = PINS[DIRECTORY]
    sources["SC"]["directory_retained"] = "2026-12-12"
    references = {
        r["name"]: {"url": r["source"], "sha256": r["sha256"]}
        for r in csv_records("parity20/manifest.csv")
        if r["name"]
        in {
            "NPPES_Data_Dissemination_December_2026_V2.zip",
            "zipcounty",
            *(k + "-puf.zip" for k in PUFS),
        }
    }
    require(
        len(references) == 5
        and all(references[k + "-puf.zip"]["sha256"] == h for k, h in PUFS.items()),
        "Reference mismatch",
    )
    sbc = verify_sbc(
        plans,
        subprocess.check_output(
            ["pdftotext", "-layout", "-l", "2", str(SBC), "-"], text=True
        ),
    )
    panels = schedule_urls(plans)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "130MB", "max_temp_directory_size": "0GB"}
    ) as db:
        db.read_parquet(str(BASKET)).create_view("basket")
        links = get_prior(db, plans, pairs, panels)
        sc_check(db, plans, links, panels, hashes)
    summary = {}
    by_basis = defaultdict(list)
    for r in links.values():
        p = plans[r["plan_id"]]
        annotate(r, panels[p["network"]])
        by_basis[p["tic_basis"]].append(r)
    for basis, rows in by_basis.items():
        summary[basis] = summarize(rows)
    for net, panel in panels.items():
        panel["summary"] = summarize(
            [r for r in links.values() if plans[r["plan_id"]]["network"] == net]
        )
    print(
        json.dumps(
            {
                "as_of": "2026-12-25",
                "issuer_puf_retained": "2026-12-20",
                "indexes_archived": "2026-12-15",
                "period": ["2027-01-01", "2027-12-31"],
                "references": references,
                "baseline": "broad-20261223",
                "local_hashes": hashes,
                "sources": sources,
                "panels": panels,
                "plans": plans,
                "offerings": [links[k] for k in sorted(links)],
                "conflict_review": sbc,
                "summary": summary,
                "new_verified_prices": 0,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
