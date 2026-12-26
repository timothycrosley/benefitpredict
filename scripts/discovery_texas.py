"""Bounded offline directory and disclosure audit, TX 27248 and 37758."""

import csv
import io
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb
import ijson

from scripts.discovery_continuity import unique
from scripts.discovery_imperial import (
    BASE,
    CHECKS,
    HOSPITAL,
    LOCAL,
    PUFS,
    RAW,
    REGISTRY,
    array_table,
    csv_records,
)
from scripts.discovery_rates import digest, require

ROOT = Path("build/discovery-texas")
SOURCES = {
    "community": {
        "url": "https://www.communityhealthchoice.org/health-insurance-marketplace/transparency-in-coverage-2026/",
        "sha256": "3b779d59914b472fd5e793da452b1a623edabce38b85f98d25b1b302c5841d85",
    },
    "harbor": {
        "url": "https://www.mymedicalshopper.com/mrf-search/harbor-health",
        "sha256": "3a9596eabefbf1e9ab4e155ee764b2f99b604b6f4c81efac9cb74bb7cf695620",
    },
    "chc27": {
        "url": "https://www.communityhealthchoice.org/health-insurance-marketplace/know-the-details-2027/",
        "sha256": "9c966be6a0fc4cf973610ae089cbef0f993092241f2bb47a9279a719a3062d15",
    },
    "harbor27": {
        "url": "https://harborhealth.com/plans/network-search?coverageYear=2027&planType=ifp&type=providers",
        "sha256": "5e256ed12c467d57a1d3a559af9e676cc93a07e8daa86187d7723133895d4dcd",
    },
    "harborplans": {
        "url": "https://harborhealth.com/plans/individual-family",
        "sha256": "4efb6b8c752aa9579c7c71ef9a886e280699b10a27e85f3902c9599ce1850070",
    },
}
INFO = {
    "27248": (
        "mr27248TX-5b745fb750e1d9ad",
        "plan-4138575290dee9ce",
        RAW / "provider-d563fa4cb61331cf",
        "4b0a8397947332816248f96aeb3d9bcade14a4b82686781ab350d6337180733a",
        "2026-10-29",
    ),
    "37758": (
        "mr37758TX-13065df239841f06",
        "plan-5f4511297f4d8b69",
        Path.home()
        / ".cache/benefitpredict/national-20261212/providers/963ea7c0c98782822714.json",
        "3d2b8571e3aa246e87f29fdd94a1dedee5f169828536407457a4815970a3160d",
        "2026-12-07",
    ),
}


def puf(key):
    path = RAW / (key + "-puf.zip")
    require(digest(path) == PUFS[key], "PUF changed")
    with ZipFile(path) as z:
        (member,) = z.namelist()
        for r in csv.DictReader(io.TextIOWrapper(z.open(member), encoding="utf-8-sig")):
            if (
                r["IssuerId"] in INFO
                and r["MarketCoverage"] == "Individual"
                and r["DentalOnlyPlan"] == "No"
            ):
                require(r["BusinessYear"] == "2027" and r["StateCode"] == "TX", "Scope")
                yield r


def matches(pid, name, issuer_name):
    if pid in {"27248TX0010026", "27248TX0010028"}:
        return issuer_name == name + " Fort Bend"
    if pid == "27248TX0010018":
        return issuer_name == name.replace(" Brone ", " Bronze ")
    return " ".join(name.split()) == " ".join(issuer_name.split())


def metadata(ref):
    plans = {}
    sources = {}
    for issuer, (master, key, provider, h, dt) in INFO.items():
        require(
            all(digest(RAW / k) == ref[k]["sha256"] for k in [master, key]),
            "Issuer metadata",
        )
        info = json.loads((RAW / master).read_bytes())
        require(
            info["plan_urls"] == [ref[key]["source"]]
            and info["provider_urls"] == [ref[provider.name]["source"]],
            "Source URL",
        )
        active = unique(
            (
                p
                for p in json.loads((RAW / key).read_bytes())
                if 2027 in p["years"] and p["plan_id"].startswith(issuer + "TX")
            ),
            lambda p: p["plan_id"],
        )
        plans.update(active)
        sources[issuer] = {
            "plan": ref[key]["source"],
            "plan_sha256": ref[key]["sha256"],
            "index": ref[master]["source"],
            "index_sha256": ref[master]["sha256"],
            "provider": info["provider_urls"][0],
            "provider_sha256": h,
            "directory_updated": dt,
        }
    return plans, sources


def catalog(active):
    networks = unique(puf("network"), lambda r: (r["IssuerId"], r["NetworkId"]))
    areas = defaultdict(dict)
    for r in puf("service-area"):
        area = areas[r["IssuerId"], r["ServiceAreaId"]]
        require(
            r["PartialCounty"] == "No"
            and not r["ZipCodes"]
            and r["County"] not in area,
            "Duplicate/partial",
        )
        area[r["County"]] = r["ServiceAreaName"]
    plans = {}
    for r in puf("plan-attributes"):
        if not r["PlanId"].endswith("-01"):
            continue
        pid, issuer = r["StandardComponentId"], r["IssuerId"]
        p = active[pid]
        require(
            r["PlanType"] == "HMO"
            and pid not in plans
            and r["QHPNonQHPTypeId"] in {"Both", "On the Exchange"}
            and r["ChildOnlyOffering"] == "Allows Adult and Child-Only"
            and r["PlanEffectiveDate"] == "2027-01-01"
            and r["PlanExpirationDate"] == "2027-12-31"
            and p["plan_id_type"] == "HIOS-PLAN-ID"
            and matches(pid, r["PlanMarketingName"], p["marketing_name"]),
            "Plan evidence",
        )
        network = networks[issuer, r["NetworkId"]]
        counties = areas[issuer, r["ServiceAreaId"]]
        (label,) = set(counties.values())
        plans[pid] = {
            "issuer": issuer,
            "name": p["marketing_name"],
            "cms_name": r["PlanMarketingName"],
            "network": r["NetworkId"],
            "network_name": network["NetworkName"],
            "area": r["ServiceAreaId"],
            "counties": sorted(counties),
            "area_name": label,
            "type": r["PlanType"],
            "exchange": r["QHPNonQHPTypeId"],
            "metal": r["MetalLevel"],
            "updated": p["last_updated_on"],
            "directory": network["NetworkURL"],
        }
    excluded = active.keys() - plans.keys()
    require(
        len(excluded) == 5
        and all("Off-Exchange" in active[pid]["marketing_name"] for pid in excluded),
        "Market",
    )
    return plans, sorted(excluded)


def rate_evidence(ref, plans):
    checks = ROOT / "probes.json"
    require(
        digest(checks)
        == "d9ed4ad63b762e48be831aed4583613df3c29f2fadba25434ad326fa65c464b4",
        "Rate checks",
    )
    report = json.loads(checks.read_bytes())
    html = (ROOT / "community").read_text()
    require(len(report) == 6, "Probe count")
    for key, d in report.items():
        (prior,) = [r for r in ref.values() if r["source"] == d["url"]]
        path = ROOT / key
        require(
            prior["sha256"] == d["sha256"] == digest(path)
            and d["bytes"] == path.stat().st_size == 128000
            and d["http"] == 200
            and d["url"] in html,
            "Prefix changed",
        )
        sample = path.read_text()

        def fields(k, sample=sample):
            return sorted(set(re.findall('"' + k + '":"([^"]+)"', sample)))

        (label,) = fields("plan_name")
        (tag,) = fields("plan_id")
        require(
            fields("plan_market_type") == ["individual"]
            and fields("last_updated_on") == ["2026-08-13"]
            and fields("expiration_date") == ["2026-08-31"]
            and re.fullmatch("PEPGM[0-9]+", tag)
            and fields("billing_code_type")
            and set(fields("billing_code_type")) <= {"MS-DRG", "APC"},
            "Review source",
        )
        d.update(
            label=label,
            identifier=tag,
            updated="2026-08-13",
            sample_expiration="2026-08-31",
            codes=fields("billing_code_type"),
            prior_match=prior["name"],
        )
    for p in plans.values():
        if p["issuer"] != "27248":
            continue
        family = "limited_network" if p["network"] == "TXN002" else "premier"
        metal = p["metal"].lower().removeprefix("expanded ")
        key = family + "_" + metal
        require(
            metal in report[key]["label"].lower()
            and ("select" in report[key]["label"].lower())
            == (family == "limited_network"),
            "Rate label",
        )
        p["expired_prefix_lead"] = key
    return report


def pattern(record, issuer, eligible):
    require(record["last_updated_on"] == INFO[issuer][-1], "Date")
    by_plan = defaultdict(set)
    for p in record["plans"]:
        if 2027 in p["years"] and p["plan_id"] in eligible:
            require(p["plan_id_type"] == "HIOS-PLAN-ID", "ID")
            by_plan[p["plan_id"]].add(p["network_tier"])
    expected = {"PREFERRED"} if issuer == "37758" else {"PREFERRED", "NON-PREFERRED"}
    require(all(tiers == expected for tiers in by_plan.values()), "Tier change")
    if issuer == "37758":
        names = {eligible[k]["area"] for k in by_plan}
        require(len(names) == 1 and len(by_plan) == 4, "Mixed Harbor block")
    return " ".join(sorted(by_plan))


def aggregate(db, issuer, plans):
    _, _, source, h, _ = INFO[issuer]
    require(digest(source) == h, "Provider hash")
    eligible = {k: v for k, v in plans.items() if v["issuer"] == issuer}
    counts = Counter()
    db.execute(
        "create or replace temp table dirs(npi varchar, postal varchar, city varchar, category varchar, panel varchar)"
    )

    def store(rows):
        if rows:
            array_table(db, "batch", "npi postal city category panel", sorted(rows))
            db.execute("insert into dirs from batch")
            rows.clear()

    buf = set()
    with source.open("rb") as stream:
        for r in ijson.items(stream, "item"):
            ids = pattern(r, issuer, eligible)
            counts[ids] += 1
            if not ids or not re.fullmatch(r"[12]\d{9}", r["npi"]):
                continue
            for a in r["addresses"]:
                if (
                    a.get("city")
                    and a.get("state") == "TX"
                    and re.fullmatch(r"[0-9]{5}", a.get("zip", "")[:5])
                ):
                    buf.add(
                        (
                            r["npi"],
                            a["zip"][:5],
                            a["city"].strip().upper(),
                            r["type"],
                            ids,
                        )
                    )
            if len(buf) >= 12000:
                store(buf)
    store(buf)
    db.execute("""create or replace temp table roster as select distinct npi,postal,city,category,panel,county
       from dirs join registry using(npi,postal,city)
       where (kind='1' and category='INDIVIDUAL') or (kind='2' and category in ('FACILITY','GROUP'))""")
    result = []
    for pid, p in eligible.items():
        observations = db.execute(
            """select county,count(distinct npi) filter(category='INDIVIDUAL'),
            count(distinct npi) filter(category='FACILITY'),count(distinct npi) filter(category='GROUP')
            from roster where contains(panel,?) group by all""",
            [pid],
        ).fetchall()
        local = {c: (a, b, d) for c, a, b, d in observations}
        hospitals = {
            c: (n, m)
            for c, n, m in db.execute(
                """select h.county,count(distinct npi) filter(h.county=r.county),
           count(distinct npi) filter(r.county is null)
           from roster r join hospitals h using(npi,postal,city) where contains(panel,?) and category='FACILITY' group by all""",
                [pid],
            ).fetchall()
        }
        for c in p["counties"]:
            clinicians, facilities, groups = local.get(c, (0, 0, 0))
            hospital, extra = hospitals.get(c, (0, 0))
            result.append(
                {
                    "plan_id": pid,
                    "county": c,
                    "clinicians": clinicians,
                    "facilities": facilities,
                    "groups": groups,
                    "hospital_match": hospital,
                    "hospital_unassigned": extra,
                }
            )
    return result, counts


def main():
    for path in [LOCAL / "parity20/manifest.csv", REGISTRY, HOSPITAL, BASE]:
        require(digest(path) == CHECKS[path], "Local evidence changed")
    for k, d in SOURCES.items():
        require(digest(ROOT / k) == d["sha256"], "HTML changed")
    ref = {r["name"]: r for r in csv_records("parity20/manifest.csv")}
    active, sources = metadata(ref)
    plans, excluded = catalog(active)
    probes = rate_evidence(ref, plans)
    offers = []
    patterns = {}
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "118MB", "max_temp_directory_size": "0GB"}
    ) as db:
        db.execute(
            """create temp table registry as select npi,kind,county,postal,upper(trim(city)) city from read_parquet(?) where state='TX'""",
            [str(REGISTRY)],
        )
        db.execute(
            """create temp table hospitals as select npi,postal,upper(trim(city)) city,county from read_parquet(?) where state='TX'""",
            [str(HOSPITAL)],
        )
        for issuer in INFO:
            observations, patterns[issuer] = aggregate(db, issuer, plans)
            offers.extend(observations)
        prior = db.execute(
            """select plan_id,county,network_name from read_parquet(?) where year=2027 and left(plan_id,5) in ('27248','37758') and network is null and evidence is null""",
            [str(BASE)],
        ).fetchall()
        require(
            len(prior) == len(offers) == 177
            and set(prior)
            == {
                (x["plan_id"], x["county"], plans[x["plan_id"]]["network_name"])
                for x in offers
            },
            "Already priced or unmatched",
        )
    print(
        json.dumps(
            {
                "retrieved": "2026-12-25",
                "period": ["2027-01-01", "2027-12-31"],
                "state": "TX",
                "sources": sources,
                "pages": SOURCES,
                "pufs": {
                    k: {"sha256": h, "url": ref[k + "-puf.zip"]["source"]}
                    for k, h in PUFS.items()
                },
                "base": CHECKS[BASE],
                "registry": CHECKS[REGISTRY],
                "hospitals": CHECKS[HOSPITAL],
                "plans": plans,
                "excluded": excluded,
                "offerings": offers,
                "patterns": patterns,
                "prefixes": probes,
                "new_prices": 0,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
