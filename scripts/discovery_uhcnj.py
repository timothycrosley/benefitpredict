"""Private 2027 NJ UHC product continuity and December inpatient evidence only."""

import csv
import gzip
import json
import re
from pathlib import Path

import duckdb
import ijson

from scripts.discovery_continuity import historical
from scripts.discovery_rates import digest, require
from scripts.discovery_uhc import (
    ADMIT,
    CROSSWALK,
    ENTITY,
    INDEX,
    REG,
    REPORT,
    TOC,
    WORK,
    audit,
    legal,
)
from scripts.discovery_uhchosp import PLANS, TIERS, carrier, matches
from scripts.wa_storage import ROOT

ID = "37777NJ010"
SHA = "e097db576535a74bdb675739c7faa8d8308e7a848cce5dc4b4fc08c1749063c8"
DIRECTORY = ROOT / "raw/national-discovery/JSON_Providers_NJIEX.json"
DIR_URL = (
    "https://providermrf.uhc.com/api/stream/ui/ifp/providers/JSON_Providers_NJIEX.json"
)
RAW = ROOT / "raw/marketplace-dec19/blobs/e0" / (SHA + ".gz")
SRC = ADMIT / SHA
UNITS = REPORT / "hospitals" / (SHA + ".parquet")
HISTORY = ROOT / "raw/parity20/newjerseysbepuf2026.zip"
OFFERS = Path("build/discovery-nj/ids.json")
PLAN = WORK / "JSON_PLANS_NJ.json"
BASKET = ROOT / "reports/basket-x3jpwbok/basket.parquet"
REVIEWED = {
    1429: "1053316844",
    951: "1467440743",
    355: "1215027966",
    1086: "1598144362",
    1292: "1861486870",
}


def name_key(s):
    s = re.sub(r"\bCTR\b", "CENTER", s.upper()).replace("&", " AND ")
    return legal(re.sub(r"\bUNIV\b", "UNIVERSITY", s))


def hospital_roles(records):
    # A single hospital may appear once for acute care and once for general
    # hospital services. Only combine identical date and location keys when
    # the names also agree after expanding documented abbreviations.
    if (
        len({d for d, _, _ in records}) != 1
        or len(
            {
                name_key(re.sub(r"\bHOSP\b", "HOSPITAL", n.upper()))
                for _, n, _ in records
            }
        )
        != 1
    ):
        return set()
    return {
        (
            next(iter(records))[0],
            max((n for _, n, _ in records), key=lambda n: (len(n), n)),
            " | ".join(sorted({r for _, _, r in records})),
        )
    }


def identity(group, npi, business, registry, facility):
    if REVIEWED.get(group) != npi or not business or not registry or not facility:
        return None
    if legal(business) == legal(registry):
        return "registered name"
    if name_key(business) == name_key(registry) == name_key(facility):
        return "abbreviation"
    if (
        group == 1292
        and name_key(business) == name_key(facility)
        and name_key(registry) == "ROBERTWOODJOHNSONUNIVERSITYHOSPITALATRAHWAY"
        and name_key(business) == name_key(registry).replace("ATRAHWAY", "RAHWAY")
    ):
        return "reviewed site preposition"
    return None


def crosswalk():
    plans = carrier(json.loads(PLAN.read_bytes()), "NJ")
    ids = json.loads(OFFERS.read_bytes())["plans"]
    old, networks, areas = historical(HISTORY, "NJ", {"37777"})
    require(
        set(old) == set(plans) == {p for p in ids if p.startswith(ID)}
        and len(plans) == 6
        and networks["37777", "NJN011"]["NETWORK NAME"].strip() == "Oxford Metro"
        and areas["37777", "NJS011", "*"] == [],
        "Changed historical scope",
    )
    linked = {}
    for pid, p in plans.items():
        x = ids[pid]
        require(
            old[pid]["NETWORK ID"] == x["rbis_network"] == "NJN011"
            and old[pid]["SERVICE AREA ID"] == x["rbis_area"] == "NJS011"
            and x["exchange"] == "Yes"
            and x["rbis_published"] == "Yes"
            and x["rbis_name"] == p["marketing_name"]
            and x["product"] == ID
            and not x["missing_from_published_rbis"]
            and not x["rbis_extra_excluded"]
            and set(x["county"]) == {f"34{n:03}" for n in range(1, 42, 2)},
            "Plan or area drift",
        )
        linked[pid] = {
            "counties": x["county"],
            "local_id": x["local_id"],
            "official": x["name"],
            "directory": p["marketing_name"],
            "sbc": p["summary_url"],
            "filing": x["filing"],
        }
    return linked


def proofs():
    records = json.loads(INDEX.read_bytes())["reporting_structure"]
    (row,) = [
        s
        for s in records
        if any(
            p["plan_id"] == ID and p["plan_name"] == "New-Jersey-Provider-Network"
            for p in s["reporting_plans"]
        )
    ]
    (p,) = row["reporting_plans"]
    require(
        p["issuer_name"] == ENTITY
        and p["plan_market_type"] == "individual"
        and p["plan_id_type"] == "HIOS",
        "TOC scope",
    )
    report = json.loads((SRC / "audit.json").read_bytes())
    require(
        row["in_network_files"]
        and [item["location"] for item in row["in_network_files"]] == [report["source"]]
        and report["source"].endswith("_NJNETWORKEXGN_in-network-rates.json.gz")
        and report["network"] == "New Jersey Provider Network"
        and report["digest"] == SHA,
        "TOC route",
    )
    for name in (
        "providers.parquet",
        "rates.parquet",
        "rate_providers.parquet",
        "meta.json",
    ):
        require(digest(SRC / name) == report["hashes"][name], "Typed input drift")
    require(
        json.loads((SRC / "meta.json").read_bytes())["last_updated_on"] == "2026-12-01",
        "Snapshot date",
    )
    checked = {}
    with gzip.open(RAW, "rb") as stream:
        for obj in ijson.items(stream, "provider_references.item"):
            k = obj["provider_group_id"]
            if k not in REVIEWED:
                continue
            (g,) = obj["provider_groups"]
            require(
                obj["network_name"] == [report["network"]]
                and g["tin"]["type"] == "ein"
                and k not in checked
                and g["npi"] == [REVIEWED[k]],
                "NPI/EIN reference drift",
            )
            checked[k] = g["tin"]
            if len(checked) == len(REVIEWED):
                break
    require(checked.keys() == REVIEWED.keys(), "Incomplete references")
    return report, checked


def run(out):
    evidence = json.loads((CROSSWALK / "evidence.json").read_bytes())
    expected = {
        RAW: SHA,
        DIRECTORY: "f7d7ced5134c47aa0c937fd40791efbe17301060fda820c90b7241e1e69852d5",
        INDEX: "053f74cd0c8966975d67ba93fc7bca5e5bb4a44eeec010b0b59d11cfbbb587d8",
        PLAN: PLANS["NJ"],
        OFFERS: "36de7485cc78790bbc1261c498695054b2793ef66a1f624311cc1baa2aeda6b2",
        HISTORY: "3eee69957082ea6278db0ca933ccbb454c5d3a750644d87f29b70dcb5d0af468",
        UNITS: "622687412b6a605e1b71867e4037fe15caff4fd1ce66278f19c9b30768bd031e",
        BASKET: "8f8762277c43e4a2d353afade4144050a215b3064bd9eb4382f73088774bf254",
        REG: evidence["registry"],
        CROSSWALK / "matches.parquet": evidence["sha256"],
    }
    for path, sha in expected.items():
        require(digest(path) == sha, f"Input drift: {path}")
    plans = crosswalk()
    report, groups = proofs()
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "410MB", "max_temp_directory_size": "0GB"}
    ) as db:
        for path, name in [
            (REG, "registry"),
            (CROSSWALK / "matches.parquet", "hospitals"),
            (UNITS, "screen"),
            (BASKET, "basket"),
        ]:
            db.read_parquet(str(path)).create_view(name)
        sites = {}
        for npi, *site in db.execute(
            "select npi,county,ccn,postal,city,street from hospitals where state='NJ'"
        ).fetchall():
            require(npi not in sites, "Duplicate NPI")
            sites[npi] = site
        with DIRECTORY.open("rb") as f:
            hits = matches(f, "NJ", sites, plans)
        hits = {k: hospital_roles(v) for k, v in hits.items()}
        db.execute(
            "create table links(npi varchar,plan_id varchar,county varchar,last_updated_on date,tier varchar,directory_sha varchar)"
        )
        db.executemany(
            "insert into links values(?,?,?,?,?,?)",
            [
                (npi, pid, c, next(iter(vals))[0], TIERS, expected[DIRECTORY])
                for (npi, pid, c), vals in hits.items()
                if len(vals) == 1
            ],
        )
        db.execute("""create view facility as select h.state,h.county,h.postal,d.npi,d.plan_id,d.last_updated_on,d.tier,
                    h.sha,h.code,h.cents,b.code is not null as basket_unit,d.directory_sha
             from screen h join links d on h.county=d.county and h.npis=[d.npi]
             left join basket b on h.code=b.code where h.state='NJ' and h.network='New Jersey Provider Network'""")
        rows = audit(db, SRC, None, "NJ", SHA, expected[DIRECTORY])
    units = []
    seen = set()
    for row in rows:
        pid, npi, c, k = row["plan_id"], row["npi"], row["county"], row["group_id"]
        if k not in REVIEWED or row.pop("labels") != 1:
            continue
        require(
            row.pop("tin") == groups[k]["value"]
            and row["business_name"] == groups[k]["business_name"],
            "Group billing drift",
        )
        ((date, facility, role),) = hits[npi, pid, c]
        status = identity(k, npi, row["business_name"], row["organization"], facility)
        if not status:
            continue
        key = (pid, c, npi, row["code"])
        require(
            key not in seen and row["observed"] == date and date == "2026-12-23",
            "Duplicate or stale",
        )
        seen.add(key)
        row.update(
            local_id=plans[pid]["local_id"],
            facility=facility,
            role=role,
            identity=status,
            postal=sites[npi][2],
            city=sites[npi][3],
            street=sites[npi][4],
            product=ID,
            scope="product inference only",
        )
        units.append(row)
    require(units, "No matches")
    out.mkdir(parents=True, exist_ok=False)
    with (out / "opportunities.csv").open("x", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(units[0]))
        w.writeheader()
        w.writerows(units)
    manifest = {
        "checked": "2026-12-25",
        "product": ID,
        "plans": plans,
        "source": report,
        "index": TOC,
        "index_retrieved": "2026-12-19",
        "directory": DIR_URL,
        "plan_directory": "https://providermrf.uhc.com/api/stream/ui/ifp/plans/JSON_PLANS_NJ.json",
        "inputs": {str(p): s for p, s in expected.items()},
        "index_stamp": "2027-01-01",
        "rates_date": "2026-12-01",
        "tier": TIERS,
        "network": "NJN011",
        "area": "NJS011",
        "prior_name": "Oxford Metro",
        "matched_directory": sum(bool(v) for v in hits.values()),
        "rows": len(units),
        "files": {"opportunities.csv": digest(out / "opportunities.csv")},
        "basket_rows": sum(r["basket_unit"] for r in units),
        "pairs": len({(r["plan_id"], r["county"]) for r in units}),
        "providers": len({r["npi"] for r in units}),
        "unique_codes": len({(r["plan_id"], r["county"], r["code"]) for r in units}),
        "limits": "December inpatient institutional FFS negotiated MS-DRG cases. Product inference. Local filing titles differ from 2027 UHC titles matching preliminary CMS. Tier is directory linkage only. Keep legal-name variants separate. No 2027 rate, eligibility, or member cost claim.",
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    )
    print(
        {
            k: manifest[k]
            for k in (
                "matched_directory",
                "rows",
                "pairs",
                "providers",
                "unique_codes",
                "basket_rows",
            )
        }
    )


if __name__ == "__main__":
    run(Path("build/discovery-uhcnj-v2"))
