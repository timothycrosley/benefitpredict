"""Current individual exchange and 2026 scope proof for targeted Ambetter plans."""

import argparse
import csv
import hashlib
import io
import json
import os
import sqlite3
import subprocess
from collections import Counter
from compression import zstd
from pathlib import Path

from scripts.discovery_centene_targets import ADDRESSES, DIR, HELD
from scripts.discovery_centene_targets_dac import load
from scripts.discovery_continuity import historical, previous
from scripts.discovery_ga import PINS
from scripts.discovery_rates import digest, require
from scripts.national_georgia import BASE, FILES
from scripts.wa_storage import ROOT

KYMAP = (
    ROOT / "reports/national-coordination/discovery/ky-proof-v1-g7yrs3xt/mapping.csv"
)
KYPROOF = "3f8425e783b0b682acd4ae1d0e803a5783085412bd8cd56494fe8f409a799a11"
GA = {
    "plan-attributes": "660976bbcc293f523ad4c9accaf076c8edfe32bcd6a5bf41b0691342e9336751",
    "service-area": "f07312e1191dbd7b6d780690b1f61dd3ed25213835cf3a5277e149bfc2ce661e",
}
PRIOR = {
    "GA": (
        "georgia",
        "70893",
        "4e33017f3c9a05d38a6f765df26982f258eaa999bd39dc6b8221e191f9011933",
    ),
    "KY": (
        "kentucky",
        "72001",
        "72cdbcd1143f7709e3677529805b2f4641ef9dd12d92342826c86fe085fde4cc",
    ),
}


def blob(path, sha):
    with zstd.open(path, "rb") as f:
        data = f.read()
    require(hashlib.sha256(data).hexdigest() == sha, "Retained file changed")
    return data


def summaries():
    path = ROOT / "reports/national-discovery/inventory.sqlite"
    db = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
    rows = db.execute(
        "select url,path,sha from source join asset using(sha) where url like 'https://api.centene.com/SBC/2027/72001KY%-01.pdf' order by url"
    ).fetchall()
    db.close()
    proof = {}
    for url, p, h in rows:
        key = Path(url).stem
        raw = blob(p, h)
        text = subprocess.check_output(
            ["pdftotext", "-layout", "-f", "1", "-l", "3", "-", "-"], input=raw
        ).decode()
        words = " ".join(text.split())
        headers = [
            v
            for v in text.splitlines()
            if (
                "Network Provider" in v
                or "Out-of-Network" in v
                or "Tier" in v
                and "Provider" in v
            )
        ]
        proof[key[:-3]] = {
            "url": url,
            "sha256": h,
            "variant": key,
            "headers": headers,
            "exact": "SBC-" + key + "-2027" in words
            and "01/01/2027" in words
            and "12/31/2027" in words
            and "Individual/Family" in words
            and "Plan Type: HMO" in words,
            "one_in_network_column": "Network Provider Provider Information" in words
            and "Out-of-Network" in words
            and "You will pay the least" in words
            and not any("Tier" in s for s in headers),
        }
    require(len(proof) == len(rows) == 22, "Incomplete base SBCs")
    with (DIR / "sbc.json").open("x") as f:
        json.dump(proof, f, sort_keys=True)
    print(
        digest(DIR / "sbc.json"),
        Counter((r["exact"], r["one_in_network_column"]) for r in proof.values()),
    )


SBC = "0c70cc9c509e35829a56a6e9c0b4397724b04d4af01efa2f0227064fca09e1cd"
EXPECTED = {
    "Premier": ("GAN001", "GAS001", "Premier"),
    "Plus SELECT": ("GAN003", "GAS003", "Plus SELECT"),
    "KYN001": ("KYN001", "KYS001", "Premier"),
}


def georgia():
    tables = {}
    for key, sha in GA.items():
        raw = blob(ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst"), sha)
        tables[key] = [
            v
            for v in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
            if v["IssuerId"] == "70893"
            and v["MarketCoverage"] == "Individual"
            and v["DentalOnlyPlan"] == "No"
            and v["BusinessYear"] == "2027"
            and v["StateCode"] == "GA"
        ]
    areas = {(a["ServiceAreaId"], a["County"]): a for a in tables["service-area"]}
    require(len(areas) == len(tables["service-area"]), "Duplicate GA county")
    plans = {
        a["StandardComponentId"]: a
        for a in tables["plan-attributes"]
        if a["PlanId"].endswith("-01")
    }
    require(len(plans) == 36 and HELD in plans, "GA identity changed")
    return plans, areas


def ga_details(row, regions, areas):
    pid = row["StandardComponentId"]
    require(
        row["PlanId"] == pid + "-01"
        and row["HIOSProductId"] == pid[:10]
        and row["MultipleInNetworkTiers"] == "No"
        and row["FirstTierUtilization"] == "100%"
        and not row["SecondTierUtilization"],
        "Check GA tier",
    )
    for fips in regions:
        area = areas[row["ServiceAreaId"], fips]
        require(
            area["PartialCounty"] == "No" and not area["ZipCodes"],
            "Partial county requires independent ZIP verification",
        )
    return {
        "exchange": row["QHPNonQHPTypeId"],
        "network": row["NetworkId"],
        "service_area": row["ServiceAreaId"],
        "effective": row["PlanEffectiveDate"],
        "expiration": row["PlanExpirationDate"],
        "plan_type": row["PlanType"],
        "provider_tiers": row["MultipleInNetworkTiers"],
        "tier_basis": "MultipleInNetworkTiers",
        "source": row["URLForSummaryofBenefitsCoverage"],
        "existing": row["IsNewPlan"] == "Existing",
    }


def ky_details(row, regions, sbc, prior):
    require(
        row["status"] == "issuer_area_corroborated"
        and row["validation"] == "System Validated"
        and row["published"] == "Yes"
        and row["product"] == row["hios_id"][:10]
        and set(regions) <= set(row["counties"].split()),
        "KY geography",
    )
    require(
        sbc["exact"]
        and sbc["one_in_network_column"]
        and sbc["url"] == row["source"]
        and sbc["variant"] == row["hios_id"] + "-01",
        "KY summary mismatch",
    )
    return {
        **{
            k: row[k]
            for k in (
                "exchange",
                "network",
                "service_area",
                "effective",
                "expiration",
                "plan_type",
                "source",
                "status",
            )
        },
        "provider_tiers": None,
        "tier_basis": "Single in-network cost column on the base SBC. No structured tier flag.",
        "sbc_sha256": sbc["sha256"],
        "existing": prior,
    }


def proof():
    require(
        digest(KYMAP) == KYPROOF and digest(DIR / "sbc.json") == SBC,
        "KY inputs changed",
    )
    data = load(DIR / "addresses.json.gz", ADDRESSES)
    sbc = json.loads((DIR / "sbc.json").read_bytes())
    with KYMAP.open() as f:
        ky = {r["hios_id"]: r for r in csv.DictReader(f) if r["issuer"] == "72001"}
    ga, areas = georgia()
    pub = Path("build/discovery-ambetter/plans.json")
    require(digest(pub) == PINS["plans.json"], "Issuer changed")
    issuer = {
        r["plan_id"]: r for r in json.loads(pub.read_bytes()) if 2027 in r["years"]
    }
    history = {}
    for st, (name, key, sha) in PRIOR.items():
        p = ROOT / f"raw/parity20/{name}sbepuf2026.zip"
        require(digest(p) == sha, "2026 plan file changed")
        history[st] = historical(p, st, {key})
    links = {}
    for panel, m in data["panels"].items():
        st = m["state"]
        regions = m["target_counties"]
        network, area, label = EXPECTED[panel]
        for pid, meta in m["plans"].items():
            require(pid not in links and pid != HELD, "Conflicting plan")
            current = (
                ga_details(ga[pid], regions, areas)
                if st == "GA"
                else ky_details(ky[pid], regions, sbc[pid], meta["prior"])
            )
            if st == "GA":
                require(ga[pid]["PlanMarketingName"] == meta["name"], "GA title drift")
            record = issuer[pid]
            require(
                record["plan_id_type"] == "HIOS-PLAN-ID"
                and record["network"] == [{"network_tier": "PREFERRED"}]
                and (2026 in record["years"]) == current["existing"],
                "Issuer year or network drift",
            )
            require(
                current["effective"] == "2027-01-01"
                and current["expiration"] == "2027-12-31"
                and current["exchange"] == "Both"
                and current["plan_type"] == "HMO"
                and current["network"] == network
                and current["service_area"] == area,
                "2027 scope changed",
            )
            prior = history[st][0].get(pid)
            require(bool(prior) == current["existing"], "Prior conflict")
            statuses = {}
            for c in regions:
                old_label, status = previous(
                    {
                        "hios_id": pid,
                        "issuer": pid[:5],
                        "county": c,
                        "network": network,
                        "service_area": area,
                        "zips": "",
                    },
                    current,
                    history[st],
                )
                require(
                    old_label == label
                    and status
                    == ("same plan network area and ZIPs" if prior else "new plan"),
                    "Prior mismatch",
                )
                statuses[c] = status
            if prior:
                require(
                    prior["MULTIPLE NETWORK TIERS"] == "No"
                    and prior["QHP NONQHP TYPE ID"] == "Both",
                    "2026 scope changed",
                )
            links[pid] = {
                **current,
                "panel": panel,
                "label": m["label"],
                "network_key": m["network"],
                "county_status": statuses,
                "product": pid[:10],
                "variant": pid + "-01",
                "tic_title": meta["title"],
                "issuer_title": record["marketing_name"],
                "prior": {
                    k: prior[k]
                    for k in (
                        "PLAN ID",
                        "HIOS PRODUCT ID",
                        "NETWORK ID",
                        "SERVICE AREA ID",
                        "MULTIPLE NETWORK TIERS",
                        "QHP NONQHP TYPE ID",
                    )
                }
                if prior
                else None,
                "prior_label": label if prior else None,
            }
    require(len(links) == 51 and set(ky) <= links.keys(), "Roster drift")
    out = {
        "checked": "2026-12-25",
        "scope": "Inferred product only, no active rate or county assignment.",
        "plans": links,
        "hold": {HELD: "Conflicting issuer directory title"},
        "ga": {BASE + FILES[k]: h for k, h in GA.items()},
        "ky_map": KYPROOF,
        "sbc": SBC,
        "prior_archives": PRIOR,
        "roster": PINS["plans.json"],
        "panels": ADDRESSES,
    }
    with (DIR / "scope.json").open("x") as f:
        json.dump(out, f, sort_keys=True)
    print(
        digest(DIR / "scope.json"),
        Counter((r["panel"], r["existing"]) for r in links.values()),
    )


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summaries", action="store_true")
    if parser.parse_args().summaries:
        summaries()
    else:
        proof()
