"""Texas Imperial 2027 plan, disclosure, network and directory controls.
Offline audit. No provider-level output and no pricing assignments.
"""

import csv
import io
import json
import re
import subprocess
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import duckdb
import ijson

from scripts.discovery_continuity import unique
from scripts.discovery_rates import digest, require
from scripts.discovery_sc_tn import (
    LOCAL,
    PINS,
    PUFS,
    RAW,
    REGISTRY,
    array_table,
    csv_records,
)

OUTPUT = Path("build/discovery-imperial")
HOSPITAL = Path(
    "/mnt/benefitpredict/reports/national-discovery/hospital-counties-vsna9bvi/matches.parquet"
)
PROVIDERS = RAW / "provider-b8653ccda30621b8"
INDEX = RAW / "mr34826TX-4d8afd21d758ba6c"
TX = Path("site/us/data/TX.json")
CHECKS = {
    TX: "65929133fb8806d9a310fecaeaae72d4765d454bda3fd9d2c84658774b5bd5a3",
    HOSPITAL: "4e9f030f1ad93a42d143b8523008485b178611ec07e8ea4d0f9d68629d9ffae9",
    PROVIDERS: "42012993b36b261971e93137a752c9ebd64f1efcbbb6fca637cfcbc85ce39306",
    INDEX: "3bf001b62c7e0c65f90c08dce75f54de37c111d2612a53abe61ec2bd58ba3633",
    REGISTRY: PINS[REGISTRY],
    LOCAL / "parity20/manifest.csv": PINS[LOCAL / "parity20/manifest.csv"],
}

SOURCES = {
    "carrier": {
        "url": "https://imperialhealthplan.com/individual-and-family/texas/",
        "sha256": "76aec4d53e5c522c5f54b6b3ddfb2ee72cfc80db4c789f1804d7cfb1956a5c0b",
    },
    "provider": {
        "url": "https://providers.imperialhealthplan.com/individual-and-family/",
        "sha256": "5fdc997700b4baa9ce10dfdbeac1f27461e41d1ab9071b3ff00c19aeba12e7c2",
    },
    "tic": {
        "url": "https://imperialhealthplan.com/individual-and-family/transparency-in-coverage/",
        "sha256": "eb82b8765e217cb5ee6dc3397456e7641de0646febeac6fce575dbbe1d7973e7",
    },
    "plans": {
        "url": "https://info.caremark.com/content/dam/enterprise/hearthaus/json/Imperial%20TX%202027_Plans%20File_09092026_1024.json",
        "sha256": "7963c1223fb05c4cce8391020921f7acddcf2bac7342363d5829a411c2537bfc",
    },
    "oldEoc": {
        "url": "https://exchange.imperialhealthplan.com/texas/individual-eoc/",
        "sha256": "7fc02fd4dd54397ac2a869cf1bc24243143589cb4f51cf8760bd2ece5359537a",
    },
    "inter": {
        "url": "https://imperialhealthplan.com/individual-and-family/interoperability/",
        "sha256": "d5e4440d91c9047a93d2616218cc972db18866f24bfcefbd62fb08753e713c3f",
    },
    "providers": {
        "url": "https://imperialhealthplan.com/providers/individual-and-family/",
        "sha256": "6b99fb31eb9d1811b03bc46cd6e7f937a08b7f4ebbde2fb2adcdaffbec38cedd",
    },
    "currentEoc": {
        "url": "https://documents.imperialhealthplan.com/www/individual-and-family/CY-2026/texas/IIC-HMO-CCP-EOC-2026-TX-11212025.pdf",
        "sha256": "37764fdda53ec3b43ba10ec768107304a71214dd395616f3b856e7ccaf45967e",
    },
    "eoc": {
        "url": "https://documents.imperialhealthplan.com/www/individual-and-family/CY-2027/texas/IIC-HMO-SMB-EOC-2027-TX%2006092026%20v3.pdf",
        "sha256": "8cb90d747e1b5415a62e2ce73c7be5abfe48caa3c3ad9320ce2141f838b33c24",
    },
}


def puf(key):
    path = RAW / (key + "-puf.zip")
    require(digest(path) == PUFS[key], "PUF changed")
    with ZipFile(path) as z:
        (member,) = z.namelist()
        for r in csv.DictReader(io.TextIOWrapper(z.open(member), encoding="utf-8-sig")):
            if (
                r["IssuerId"] == "34826"
                and r["MarketCoverage"] == "Individual"
                and r["DentalOnlyPlan"] == "No"
            ):
                require(r["BusinessYear"] == "2027" and r["StateCode"] == "TX", "Scope")
                yield r


def documents(html):
    result = {}
    pattern = r'exchange-tag--([a-z]+)">[^<]+</span> <span class="plan-variant__id">(34826TX[0-9]{7}-[0-9]{2})</span></div><div class="plan-variant__docs">(.*?)</div>'
    for tag, variant, body in re.findall(pattern, html):
        if "/CY-2027/" not in body:
            continue
        sob, sbc, eoc = re.findall('href="([^"]+)"', body)
        classic = variant.startswith("34826TX002")
        require(
            variant not in result
            and tag == ("off" if variant.endswith("-00") else "on")
            and all(
                u.startswith(
                    "https://documents.imperialhealthplan.com/www/individual-and-family/CY-2027/texas/"
                )
                and variant in u
                for u in [sob, sbc]
            )
            and eoc == SOURCES["eoc" if classic else "currentEoc"]["url"],
            "Variant/year conflict",
        )
        result[variant] = {
            "exchange": tag,
            "sob": sob,
            "sbc": sbc,
            "eoc": eoc,
            "eoc_year": 2027 if classic else 2026,
        }
    return result


def tiers(rec):
    require(
        rec["last_updated_on"] == "2026-11-10"
        and rec["type"] in {"INDIVIDUAL", "FACILITY"},
        "Review updated directory",
    )
    plans = unique(rec["plans"], lambda p: p["plan_id"])
    require(
        all(
            p["years"] == [2027] and p["plan_id_type"] == "HIOS-PLAN-ID"
            for p in plans.values()
        ),
        "Wrong year or type",
    )
    return {k: p["network_tier"] for k, p in plans.items()}


def plan_review():
    (network,) = puf("network")
    require(
        (network["NetworkId"], network["NetworkName"], network["NetworkURL"])
        == ("TXN001", "Imperial Value", SOURCES["provider"]["url"]),
        "Unexpected network",
    )
    areas = unique(puf("service-area"), lambda r: r["County"])
    require(
        len(areas) == 13
        and all(
            r["ServiceAreaId"] == "TXS001"
            and r["PartialCounty"] == "No"
            and not r["ZipCodes"]
            for r in areas.values()
        ),
        "Geography",
    )
    counties = {
        k: v[0].removesuffix(" County")
        for k, v in json.loads(TX.read_bytes()).items()
        if k in areas
    }
    eoc = subprocess.check_output(
        ["pdftotext", "-layout", "-f", "9", "-l", "9", str(OUTPUT / "eoc"), "-"],
        text=True,
    )
    required = (
        ", ".join(sorted(counties.values())[:-1])
        + ", and "
        + max(counties.values())
        + " Counties"
    )
    require(
        len(counties) == 13
        and "IIC-HMO-SMB-EOC-2027-TX" in eoc
        and required in " ".join(eoc.split())
        and "or work in Imperial" in eoc,
        "Classic EOC",
    )
    old = subprocess.check_output(
        ["pdftotext", "-layout", "-l", "1", str(OUTPUT / "currentEoc"), "-"], text=True
    )
    require("IIC-HMO-CCP-EOC-2026-TX" in old, "Review Preferred contract")
    docs = documents((OUTPUT / "carrier").read_text())
    variants = unique(puf("plan-attributes"), lambda r: r["PlanId"])
    require(
        len(variants) == 36 and variants.keys() == docs.keys(),
        "Carrier roster mismatch",
    )
    issuer = unique(json.loads((OUTPUT / "plans").read_bytes()), lambda r: r["plan_id"])
    plans = {}
    for vid, r in variants.items():
        pid = r["StandardComponentId"]
        require(
            vid.startswith(pid + "-")
            and r["NetworkId"] == "TXN001"
            and r["ServiceAreaId"] == "TXS001"
            and r["QHPNonQHPTypeId"] == "Both"
            and r["PlanEffectiveDate"] == "2027-01-01"
            and r["PlanExpirationDate"] == "2027-12-31"
            and r["PlanType"] == "HMO"
            and r["ChildOnlyOffering"] == "Allows Adult and Child-Only",
            "Plan scope",
        )
        if not vid.endswith("-01"):
            continue
        p = issuer[pid]
        require(
            p["plan_id_type"] == "HIOS-PLAN-ID"
            and p["years"] == [2027]
            and p["marketing_name"] == r["PlanMarketingName"]
            and p["summary_url"] == SOURCES["carrier"]["url"]
            and p["network"] == [{"network_tier": "PREFERRED"}],
            "Plan metadata",
        )
        plans[pid] = {
            "name": r["PlanMarketingName"],
            "issuer_tier": "PREFERRED",
            "provider_tier": "STANDARD"
            if pid.startswith("34826TX002")
            else "PREFERRED",
            "updated": p["last_updated_on"],
            "metal": r["MetalLevel"],
            "type": r["PlanType"],
            "network": r["NetworkId"],
            "area": r["ServiceAreaId"],
        }
    excluded = sorted(issuer.keys() - plans.keys())
    require(
        len(plans) == 8
        and len(excluded) == 3
        and all(
            k.startswith("34826TX004") and " SG " in issuer[k]["marketing_name"]
            for k in excluded
        ),
        "Small groups",
    )
    return plans, counties, docs, excluded


def records(plans):
    required = {pid: p["provider_tier"] for pid, p in plans.items()}
    total = Counter()
    entries = set()
    with PROVIDERS.open("rb") as f:
        for r in ijson.items(f, "item"):
            require(tiers(r) == required, "Tier or eligibility divergence")
            total[r["type"]] += 1
            if not re.fullmatch(r"[12]\d{9}", r["npi"]):
                continue
            for a in r["addresses"]:
                if (
                    a.get("state") == "TX"
                    and a.get("city")
                    and re.fullmatch(r"\d{5}", a.get("zip", "")[:5])
                ):
                    entries.add(
                        (
                            r["npi"],
                            a["zip"][:5],
                            a["city"].strip().upper(),
                            r["type"],
                            r.get("accepting", "") == "accepting",
                        )
                    )
    return total, entries


def report_counts(db, entries, counties):
    array_table(db, "dir", "npi postal city category accepting", sorted(entries))
    db.execute(
        """create temp table reg as
        select npi,kind,county,postal,upper(trim(city)) city,tax from read_parquet(?) where state='TX'
        and regexp_full_match(postal,'[0-9]{5}')""",
        [str(REGISTRY)],
    )
    db.execute(
        """create temp table h as
        select npi,county,postal,upper(trim(city)) city from read_parquet(?) where state='TX'""",
        [str(HOSPITAL)],
    )
    db.execute("""create temp table roster as select npi,kind,tax,category,postal,city,county,accepting::bool accepting
            from reg join dir using(npi,postal,city)
            where (kind='1')=(category='INDIVIDUAL')""")
    output = {}
    for c in counties:
        npi, ok, pcp, fac, clinic, hosp = db.execute(
            """
          select count(distinct npi) filter (kind='1'),count(distinct npi) filter (kind='1' and accepting),
              count(distinct npi) filter (kind='1' and accepting and regexp_matches(tax,'(^| )(207Q|207R|208D|2080)')),
              count(distinct npi) filter (kind='2'),
              count(distinct npi) filter (kind='2' and regexp_matches(tax,'(^| )261Q')),
              count(distinct npi) filter (kind='2' and regexp_matches(tax,'(^| )282N'))
          from roster where county=?""",
            [c],
        ).fetchone()
        matched, held = db.execute(
            """select count(distinct npi) filter(r.county=h.county),
                    count(distinct npi) filter(r.county is null)
          from roster r join h using(npi,postal,city) where h.county=? and kind='2'""",
            [c],
        ).fetchone()
        output[c] = {
            "clinicians": npi,
            "accepting": ok,
            "accepting_broad_clinical_taxonomy": pcp,
            "facilities": fac,
            "clinic_taxonomy": clinic,
            "hospital_taxonomy": hosp,
            "hospital_match": matched,
            "hospital_unassigned": held,
        }
    return output


BASE = Path("/mnt/benefitpredict/staging/broad-20261223/release/TX/plans.parquet")
CHECKS[BASE] = "b735c6be31352e64ffe4cfc4f42b96e3150d1ac16ccc5076cfbb924e1b22b92c"


def main():
    for path, h in CHECKS.items():
        require(digest(path) == h, f"Changed local input {path}")
    for name, d in SOURCES.items():
        require(
            digest(OUTPUT / name) == d["sha256"], f"Carrier resource {name} changed"
        )
    references = {
        r["name"]: {"url": r["source"], "sha256": r["sha256"]}
        for r in csv_records("parity20/manifest.csv")
        if r["name"]
        in {
            INDEX.name,
            PROVIDERS.name,
            "NPPES_Data_Dissemination_December_2026_V2.zip",
            "zipcounty",
            "xubh-q36u.csv",
            *(k + "-puf.zip" for k in PUFS),
        }
    }
    entry = json.loads(INDEX.read_bytes())
    require(
        len(references) == 8
        and all(references[k + "-puf.zip"]["sha256"] == h for k, h in PUFS.items())
        and entry["provider_urls"] == [references[PROVIDERS.name]["url"]]
        and entry["plan_urls"] == [SOURCES["plans"]["url"]],
        "Broken references",
    )
    plans, counties, docs, excluded = plan_review()
    total, entries = records(plans)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "105MB", "max_temp_directory_size": "0GB"}
    ) as db:
        output = report_counts(db, entries, counties)
        prior = db.execute(
            """select plan_id,county from read_parquet(?) where starts_with(plan_id,'34826TX')
          and year=2027 and network_name='Imperial Value' and network is null and evidence is null""",
            [str(BASE)],
        ).fetchall()
    require(
        len(prior) == 104
        and set(prior) == {(pid, c) for pid in plans for c in counties},
        "Already assigned or missing plan",
    )
    for c, m in output.items():
        m["name"] = counties[c]
    endpoints = sorted(
        set(
            re.findall(
                r'href="(https://members\.imperialhealthplan\.com/api/fhir/[a-zA-Z]+)"',
                (OUTPUT / "inter").read_text(),
            )
        )
    )
    require(len(endpoints) == 4, "Interoperability directory resource list")
    tic = (OUTPUT / "tic").read_text()
    require(
        not re.search(
            r'href="[^"]*(?:\.json|\.zip|\.gz|in-network-rates)[^"]*"',
            tic,
            re.IGNORECASE,
        ),
        "Review new TiC links",
    )
    print(
        json.dumps(
            {
                "issuer": "34826",
                "state": "TX",
                "year": 2027,
                "retrieved": "2026-12-25",
                "retained": "2026-12-20",
                "period": ["2027-01-01", "2027-12-31"],
                "network_name": "Imperial Value",
                "plans": plans,
                "designs": docs,
                "offerings": [
                    {"plan_id": pid, "county": c} for pid, c in sorted(prior)
                ],
                "sources": SOURCES,
                "references": references,
                "local_hashes": {str(p): h for p, h in CHECKS.items()},
                "small_group_excluded": excluded,
                "directory_date": "2026-11-10",
                "directory_counts": total,
                "counties": output,
                "listed_fhir_links": endpoints,
                "new_prices": 0,
                "new_listings": 0,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
