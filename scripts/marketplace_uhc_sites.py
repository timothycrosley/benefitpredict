"""Exact facility evidence for seven UHC admission candidates. No pricing admission."""

import csv
import hashlib
import json
import tempfile
from pathlib import Path

import duckdb
import ijson

from scripts.marketplace_hospital_counties import CMS, INPUTS
from scripts.national_address import street_keys
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

SITES = {
    "1245275254": ("TN", "47081", "441300", 590),
    "1699754812": ("TN", "47071", "440109", 1766),
    "1275796856": ("MS", "28041", "250782", 727),
    "1013068808": ("LA", "22091", "191300", 224),
    "1407903586": ("TX", "48303", "450876", 261),
    "1952306672": ("TX", "48073", "451319", 2066),
    "1720096019": ("TX", "48475", "451373", 1887),
}
DIRECTORIES = {
    "LA": (
        "c3722bca49964fde",
        "1c891918dc9018b6fe513a5624f92c4cb23abbba7ab28124760133cafbae878f",
    ),
    "MS": (
        "4602892c94a072eb",
        "7b93e35531d515c889ac6f1793b34f935f2dcad409ca13712fab493f3aaf282a",
    ),
    "TN": (
        "48d9646481f8f36c",
        "191e43b93d8b127862da0b5e29853ed867b91371323c8cfcf20d51029cc2fc24",
    ),
    "TX": (
        "0eb765e8fdc27351",
        "45e969055f2f58eddca6eadba5e2cd313cbda6f7008d070b8fb1796a3e1b3632",
    ),
}
REGISTRY = REG / "registry.parquet"
MATCH = ROOT / "reports/national-discovery/hospital-counties-vsna9bvi/matches.parquet"
REGSHA = "f8660ef381b183f929148831254e577804258c3465eb34fbae6b4b0adaed682a"
MATCHSHA = "4e9f030f1ad93a42d143b8523008485b178611ec07e8ea4d0f9d68629d9ffae9"


class Reader:
    def __init__(self, f):
        self.f = f
        self.h = hashlib.sha256()

    def read(self, n):
        b = self.f.read(n)
        self.h.update(b)
        return b


def collect():
    require(
        hashfile(MATCH) == MATCHSHA
        and hashfile(CMS) == INPUTS[CMS]
        and hashfile(REGISTRY) == REGSHA,
        "Hospital registry drift",
    )
    with CMS.open(encoding="utf-8-sig") as f:
        cms = {r["Facility ID"]: r for r in csv.DictReader(f)}
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "160MB", "max_temp_directory_size": "0GB"}
    ) as d:
        rows = {}
        for n, (st, c, ccn, gid) in SITES.items():
            rows[n] = {
                "state": st,
                "county": c,
                "ccn": ccn,
                "group": gid,
                "cms": {
                    k: cms[ccn][k]
                    for k in (
                        "Facility Name",
                        "City/Town",
                        "Address",
                        "ZIP Code",
                        "State",
                        "County/Parish",
                        "Hospital Type",
                    )
                },
                "directory": [],
            }
        for n, st, c, org, city, postal, tax in d.execute(
            "select npi,state,county,organization,city,postal,tax from read_parquet(?) where npi in (from unnest(?)) and kind='2'",
            [str(REGISTRY), list(SITES)],
        ).fetchall():
            rows[n]["registry"] = {
                "state": st,
                "county": c,
                "organization": org,
                "city": city,
                "postal": postal,
                "taxonomy": tax,
            }
        for n, st, c, ccn, street in d.execute(
            "select npi,state,county,ccn,street from read_parquet(?) where npi in (from unnest(?))",
            [str(MATCH), list(SITES)],
        ).fetchall():
            require((st, c, ccn) == SITES[n][:3], "Different CMS hospital")
            rows[n]["street"] = street
    for state, (key, digest) in DIRECTORIES.items():
        path = ROOT / "raw/parity20" / ("clinicians-" + key)
        with path.open("rb") as f:
            reader = Reader(f)
            for r in ijson.items(reader, "item"):
                n = r["npi"]
                if n not in SITES or r["type"] != "FACILITY" or SITES[n][0] != state:
                    continue
                plans = sorted(
                    {
                        (p["plan_id"], p["network_tier"])
                        for p in r["plans"]
                        if p["plan_id_type"] == "HIOS-PLAN-ID" and 2027 in p["years"]
                    }
                )
                rows[n]["directory"].append(
                    {
                        "name": r["facility_name"],
                        "types": r["facility_type"],
                        "date": r["last_updated_on"],
                        "plans": plans,
                        "addresses": [
                            {
                                k: a.get(k)
                                for k in (
                                    "address",
                                    "address_2",
                                    "city",
                                    "state",
                                    "zip",
                                )
                            }
                            for a in r["addresses"]
                        ],
                    }
                )
            require(reader.h.hexdigest() == digest, "Directory drift")
        print(
            state,
            [
                (
                    n,
                    [
                        (p["name"], p["types"], len(p["plans"]), p["addresses"][:1])
                        for p in x["directory"]
                    ],
                )
                for n, x in rows.items()
                if x["state"] == state
            ],
            flush=True,
        )
    return {
        "private": True,
        "sites": rows,
        "sources": {
            state: {
                "url": "https://providermrf.uhc.com/api/stream/ui/ifp/providers/JSON_Providers_"
                + state
                + "IEX.json",
                "sha256": v[1],
            }
            for state, v in DIRECTORIES.items()
        },
        "cms": INPUTS[CMS],
        "registry": REGSHA,
        "street": MATCHSHA,
        "admitted": 0,
    }


PROOF = ROOT / "reports/national-discovery/uhc-sites-93kghzi6/sites.json"
PROOF_SHA = "1617f91baacadfbd834dbf4b4e8597515c1472853123c559bedd41b18850f610"


def exact_address(site):
    """Find the CMS and NPPES location within a single issuer facility record."""
    cms = site["cms"]
    if (
        cms["Hospital Type"]
        not in {"Critical Access Hospitals", "Acute Care Hospitals"}
        or len(site["directory"]) != 1
    ):
        return None
    reg = site["registry"]
    d = site["directory"][0]
    if (
        d["types"] != ["ACUTE CARE HOSPITAL"]
        or d["name"].upper() != reg["organization"]
        or reg["county"] != site["county"]
        or reg["state"] != site["state"]
        or (reg["state"], reg["city"], reg["postal"])
        != (cms["State"], cms["City/Town"], cms["ZIP Code"])
    ):
        return None
    keys = set(street_keys(cms["Address"])).intersection(
        street_keys(site.get("street", ""))
    )
    matches = [
        a
        for a in d["addresses"]
        if not a["address_2"]
        and keys.intersection(street_keys(a["address"]))
        and (a["state"], a["city"].upper(), a["zip"])
        == (reg["state"], reg["city"], reg["postal"])
    ]
    return matches[0] if len(matches) == 1 else None


def verified_sites(db):
    """2027 directory participation only. Keep other addresses visible to callers."""
    require(hashfile(PROOF) == PROOF_SHA, "UHC facility proof drift")
    data = json.loads(PROOF.read_bytes())
    result = {}
    for npi, site in data["sites"].items():
        state, county, ccn, gid = SITES[npi]
        require(
            (state, county, ccn, gid)
            == tuple(site[k] for k in ("state", "county", "ccn", "group")),
            "UHC site drift",
        )
        address = exact_address(site)
        if not address:
            continue
        fac = site["directory"][0]
        for plan, network in db.execute(
            "select plan,network from offering where state=? and county=?",
            (state, county),
        ):
            if [tier for pid, tier in fac["plans"] if pid == plan] != ["NON-PREFERRED"]:
                continue
            key = (state, plan, county)
            require(key not in result, "Multiple UHC sites")
            result[key] = {
                "npi": npi,
                "ccn": ccn,
                "group": gid,
                "network": network,
                "address": address,
                "other_addresses": [a for a in fac["addresses"] if a != address],
                "tier": "NON-PREFERRED",
                "date": fac["date"],
                "name": fac["name"],
                "source": data["sources"][state],
            }
    return result


if __name__ == "__main__":
    data = collect()
    with reservation(2000000) as root:
        folder = Path(
            tempfile.mkdtemp(
                prefix="uhc-sites-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        p = folder / "sites.json"
        p.write_text(json.dumps(data, sort_keys=True))
        print(p, hashfile(p))

LA_INDEX = "63e44d3c36b45af01921ff5114d4358a6ea28c59af2a0cf1421e4bcf82699e50"
LA_SOURCE = "https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_UnitedHealthcare-Insurance-Company_Insurer_Louisiana-Provider-Network_LANETWORKEXGN_in-network-rates.json.gz"
LA_PRODUCTS = {"69842LA024", "69842LA025"}


def louisiana_products(row):
    require(
        [r["location"] for r in row["in_network_files"]] == [LA_SOURCE],
        "Unexpected LA route",
    )
    plans = row["reporting_plans"]
    require(
        len(plans) == 2
        and {p["plan_id"] for p in plans} == LA_PRODUCTS
        and all(
            p["plan_name"] == "Louisiana-Provider-Network"
            and p["plan_market_type"] == "individual"
            and p["plan_id_type"] == "HIOS"
            and p["issuer_name"] == "UnitedHealthcare-Insurance-Company"
            for p in plans
        ),
        "Unexpected LA market",
    )


def louisiana_plans(rows):
    plans = {}
    for r in rows:
        pid = r["StandardComponentId"]
        require(
            r["PlanId"].startswith(pid + "-")
            and r["HIOSProductId"] == pid[:10]
            and pid[:10] in LA_PRODUCTS
            and r["QHPNonQHPTypeId"] == "Both"
            and r["NetworkId"] == "LAN011"
            and r["ServiceAreaId"] == "LAS011"
            and r["MultipleInNetworkTiers"] == "No"
            and r["FirstTierUtilization"] == "100%"
            and r["SecondTierUtilization"] == "",
            "LA network or plan conflict",
        )
        require(
            r["IsNewPlan"] in {"Existing", "New"}
            and plans.setdefault(pid, r["IsNewPlan"]) == r["IsNewPlan"],
            "LA plan continuity conflict",
        )
    return plans


def audit_louisiana(db):
    """Hold all routes. NPI 1013068808 bills a swing-bed unit, distinct from the main CCN."""
    import subprocess

    from scripts.marketplace_ne_plans import INPUTS as pins
    from scripts.marketplace_ne_plans import RAW, puf

    attr = RAW / "plan-attributes-puf.zip"
    require(hashfile(attr) == pins[attr], "PUF drift")
    path = ROOT / "archive/blobs/63" / (LA_INDEX + ".json.zst")
    with subprocess.Popen(["zstdcat", path], stdout=subprocess.PIPE) as f:
        blob = f.stdout.read(19000001)
        require(hashlib.sha256(blob).hexdigest() == LA_INDEX, "LA index drift")
    index = json.loads(blob)
    require(index["last_updated_on"] == "2027-01-01", "LA index date")
    louisiana_products(index["reporting_structure"][73])
    plans = louisiana_plans(puf("plan-attributes", "LA", "69842"))
    result = {}
    for key, site in verified_sites(db).items():
        state, pid, county = key
        if state != "LA":
            continue
        require(
            county == "22091"
            and site["npi"] == "1013068808"
            and site["network"] == "2c07375439f942cf4f2b"
            and site["other_addresses"]
            == [
                {
                    "address": "6214 Highway 10",
                    "address_2": None,
                    "city": "Greensburg",
                    "state": "LA",
                    "zip": "70441",
                }
            ],
            "Unexpected LA site",
        )
        result[key] = {
            **site,
            "product": pid[:10],
            "plan_status": plans[pid],
            "index_sha": LA_INDEX,
            "index_structure": 73,
            "rate_url": LA_SOURCE,
            "clinic_source": "https://www.sthph.com/",
            "hold": "Swing-bed unit 19Z300, main hospital 191300 reports no inpatient maternity",
        }
    require(
        len(result) == 15 and set(plans) == {key[1] for key in result},
        "LA coverage drift",
    )
    return result
