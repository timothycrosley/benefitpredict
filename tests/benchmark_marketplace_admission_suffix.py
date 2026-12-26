"""Offline review of corporate suffix differences. No coverage admission.

Run with PYTHONPATH=.:src python -B tests/benchmark_marketplace_admission_suffix.py
against the private volume. Neither billing identifiers nor clinical inputs are exported.
Add --package to retain a private checksummed report under the SSD guard.
"""

import argparse
import gzip
import hashlib
import json
import tempfile
from collections import defaultdict
from compression import zstd
from pathlib import Path

import ijson

from scripts.marketplace_admissions import admission_key
from scripts.marketplace_maternity_gaps import (
    CMS_SHA,
    DIRECTORY,
    ENROLL,
    LINK_SHA,
    NEW,
    RECEIPT_SHA,
    SOURCE,
    Reader,
    capability,
    eligible,
    enrollments,
    exact_facility,
    key,
)
from scripts.marketplace_ne_billing import term
from scripts.marketplace_ne_plans import INPUTS, RAW, puf
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

GAPS = ROOT / "reports/national-discovery/maternity-review-20teya0t/gaps.json"
PIN = "e7fb81fd1dae66358c447c05b34a9b9aa6f8d5d11ee8ad4583f2670801bcd6a4"
AUDIT = "84c0ef2ceb3963cd9a818462a5e5cda93e9bf549843755eacf07ff781a9ca106"
SITES = {
    "AZ": ("04013", 522, "030110", "1093791170", "Arizona Provider Network"),
    "LA": ("22073", 6, "190125", "1295723229", "Louisiana Provider Network"),
}


def directory(state, npi, plans):
    audit = json.loads((DIRECTORY / "audit.json").read_bytes())[state]
    ident = hashlib.sha256(audit["directory"].encode()).hexdigest()[:16]
    path = ROOT / "raw/parity20" / ("clinicians-" + ident)
    records = []
    with path.open("rb") as stream:
        reader = Reader(stream)
        for r in ijson.items(reader, "item"):
            if r["npi"] != npi or r["type"] != "FACILITY":
                continue
            records.append(
                {
                    "name": r["facility_name"],
                    "types": r["facility_type"],
                    "date": r["last_updated_on"],
                    "addresses": [
                        [
                            a.get(k)
                            for k in ("address", "address_2", "city", "state", "zip")
                        ]
                        for a in r["addresses"]
                    ],
                    "plans": sorted(
                        {
                            (p["plan_id"], p["network_tier"])
                            for p in r["plans"]
                            if p["plan_id_type"] == "HIOS-PLAN-ID"
                            and 2027 in p["years"]
                        }
                    ),
                }
            )
        require(reader.h.hexdigest() == audit["sha256"], "Directory changed")
    expected = {(p, "NON-PREFERRED") for p in plans}
    return [
        {
            "all_requested_tiers": {t for t in r["plans"] if t[0] in plans} == expected,
            "plan_records": len(r["plans"]),
            **r,
        }
        for r in records
    ]


def raw(row, network, prices):
    sha = row["sha"]
    gid = row["gid"]
    npi = row["npi"]
    path = ROOT / "archive/blobs" / sha[:2] / (sha + ".gz")
    groups = defaultdict(set)
    names = set()
    bills = set()
    seen = set()
    dates = []
    with gzip.open(path) as f:
        for prefix, event, value in ijson.parse(f):
            if prefix == "last_updated_on":
                dates.append(value)
            if prefix == "provider_references" and event == "end_array":
                break
            if not prefix.startswith("provider_references.item"):
                continue
            if prefix == "provider_references.item" and event == "start_map":
                b = ijson.ObjectBuilder()
            b.event(event, value)
            if prefix != "provider_references.item" or event != "end_map":
                continue
            g = b.value
            k = g["provider_group_id"]
            require(k not in seen, "Duplicate group")
            seen.add(k)
            for p in g["provider_groups"]:
                t = p["tin"]
                groups[t["value"]].add(k)
                if npi in p["npi"]:
                    names.add(k)
                    bills.add(t["value"])
                    if k == gid:
                        require(
                            g["network_name"] == [network]
                            and len(g["provider_groups"]) == 1
                            and p["npi"] == [npi]
                            and t["type"] == "ein"
                            and t["business_name"] == row["business_name"],
                            "Raw group mismatch",
                        )
    require(gid in names and dates == ["2026-12-01"], "Missing group or date")
    peers = set.union(*(groups[t] for t in bills))
    terms = defaultdict(list)
    extensions = set()
    with path.open("rb") as stream:
        reader = Reader(stream)
        with gzip.GzipFile(fileobj=reader) as f:
            for r in ijson.items(f, "in_network.item"):
                code = admission_key(r["billing_code_type"], r["billing_code"])
                if code not in prices:
                    continue
                for part in r["negotiated_rates"]:
                    for k in set(part.get("provider_references", [])) & peers:
                        require(r["negotiation_arrangement"] == "ffs", "Non-FFS peer")
                        terms[k, code].extend(part["negotiated_prices"])
                        extensions.update(
                            part.keys() - {"provider_references", "negotiated_prices"}
                        )
                        for p in part["negotiated_prices"]:
                            extensions.update(
                                p.keys()
                                - {
                                    "billing_class",
                                    "negotiated_type",
                                    "setting",
                                    "expiration_date",
                                    "service_code",
                                    "billing_code_modifier",
                                    "additional_information",
                                    "negotiated_rate",
                                }
                            )
        require(reader.h.hexdigest() == sha, "Raw digest drift")
    require(all(term(terms[gid, c]) == v for c, v in prices.items()), "Amount drift")
    return {
        "exact_single_amounts": len(prices),
        "npi_groups": len(names),
        "billing_groups": len(peers),
        "peer_terms": sum(len(v) for (k, c), v in terms.items() if k != gid),
        "extensions": sorted(extensions),
        "last_updated_on": dates[0],
        "terms": {code: terms[gid, code][0] for code in sorted(prices)},
    }


INDEX = {
    "AZ": "966c72a1be8122fe00931f8e16216228647dff89f8032893e5a7f1d2b23f458f",
    "LA": "63e44d3c36b45af01921ff5114d4358a6ea28c59af2a0cf1421e4bcf82699e50",
}


def route(row):
    state = row["state"]
    issuer = row["plans"][0][:5]
    for name in ("plan-attributes", "service-area"):
        p = RAW / (name + "-puf.zip")
        require(hashfile(p) == INPUTS[p], "PUF changed")
    attributes = puf("plan-attributes", state, issuer)
    require(
        {a["StandardComponentId"] for a in attributes} == set(row["plans"])
        and all(
            a["NetworkId"] == state + "N011"
            and a["ServiceAreaId"] == state + "S011"
            and a["HIOSProductId"] == a["StandardComponentId"][:10]
            and a["QHPNonQHPTypeId"] == "Both"
            and a["MultipleInNetworkTiers"] == "No"
            and a["FirstTierUtilization"] == "100%"
            and not a["SecondTierUtilization"]
            for a in attributes
        ),
        "Product/tier drift",
    )
    (area,) = [
        a for a in puf("service-area", state, issuer) if a["County"] == row["county"]
    ]
    require(
        area["ServiceAreaId"] == state + "S011"
        and area["PartialCounty"] == "No"
        and not area["ZipCodes"],
        "County coverage",
    )
    settings = ROOT / "reports/national-discovery/uhc-settings-fbvgzr3i/settings.json"
    require(
        hashfile(settings)
        == "34c14e2bea71093d2269f5feb2354329eacc507650b91f7a11247a5f7a7eb574",
        "Settings changed",
    )
    (url,) = [
        x["url"] for x in json.loads(settings.read_bytes()) if x["sha256"] == row["sha"]
    ]
    sha = INDEX[state]
    with zstd.open(ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst")) as f:
        reader = Reader(f)
        ((position, plans),) = [
            (i, x["reporting_plans"])
            for i, x in enumerate(ijson.items(reader, "reporting_structure.item"))
            if [f["location"] for f in x["in_network_files"]] == [url]
        ]
        require(reader.h.hexdigest() == sha, "Index changed")
    require(
        len(plans) == 2
        and {p["plan_id"] for p in plans} == {pid[:10] for pid in row["plans"]}
        and all(
            p["plan_market_type"] == "individual" and p["plan_id_type"] == "HIOS"
            for p in plans
        ),
        "Route mismatch",
    )
    return {
        "index_sha": sha,
        "position": position,
        "products": sorted(p["plan_id"] for p in plans),
        "source": url,
    }


def enrollment_notes(en, measures, npi, ccn):
    r = en[npi][0]
    return {
        "npi": npi,
        "ccn": ccn,
        "hashes": {v: hashfile(NEW / (v + ".json")) for v in (npi, ccn)},
        "single_bidirectional": en[npi] == en[ccn] and len(en[npi]) == 1,
        "enrollment": {
            k: r[k]
            for k in (
                "ORGANIZATION NAME",
                "DOING BUSINESS AS NAME",
                "MULTIPLE NPI FLAG",
                "PRACTICE LOCATION TYPE",
                "ADDRESS LINE 1",
                "CITY",
                "STATE",
                "ZIP CODE",
                "SUBGROUP - GENERAL",
                "SUBGROUP - ACUTE CARE",
            )
        },
        "cms": {
            x["Measure ID"]: {
                k: x[k]
                for k in ("Address", "Score", "Sample", "Start Date", "End Date")
            }
            for x in measures[ccn]
            if x["Measure ID"] in ("SM_7", "PC_02", "PC_07a")
        },
        "eligible": eligible(npi, ccn, en[npi], en[ccn], measures[ccn]),
    }


def references():
    return {
        "review_date": "2026-12-25",
        "status": "Indexed evidence only. No publisher bytes retained or independent tax ID corroboration.",
        "indexed": [
            [
                "https://spo.az.gov/ctr064330",
                "State procurement CTR064330 names HOSPITAL DEVELOPMENT OF WEST PHOENIX and ABRAZO WEST CAMPUS. Direct GET 403.",
            ],
            [
                "https://www.mcdot.maricopa.gov/DocumentCenter/View/109816/F002921-Abrazo-West-Campus-RNWL-PDF",
                "County A0012653 page 1 identifies Abrazo West Campus, Hospital Development of West Phoenix Inc and 13677 W McDowell Rd, Goodyear AZ. Direct GET 403.",
            ],
            [
                "https://www.azcourts.gov/Portals/0/0259%20mem.pdf",
                "Arizona appeals court memorandum paragraph 1 identifies Hospital Development of West Phoenix Inc. doing business as Abrazo West Campus.",
            ],
            [
                "https://www.abrazohealth.com/LOCATIONS/DETAIL/ABRAZO-WEST-CAMPUS",
                "Campus address 13677 W McDowell Rd, Goodyear AZ 85395.",
            ],
            [
                "https://www.abrazohealth.com/news/newsroom/abrazo-west-and-abrazo-arrowhead-unveil--the-nest----a-home-for-women-s-health-services?c=gs28e",
                "17 March 2026 announcement confirms labor and delivery at Abrazo West.",
            ],
        ],
        "unavailable": [["https://www.abrazohealth.com/cms-hpt.txt", 403]],
    }


def audit():
    require(
        hashfile(GAPS) == PIN
        and hashfile(DIRECTORY / "audit.json") == AUDIT
        and hashfile(SOURCE / "cms.csv") == CMS_SHA
        and hashfile(ENROLL / "links.json") == LINK_SHA,
        "Baseline drift",
    )
    gaps = json.loads(GAPS.read_bytes())["rows"]
    en = enrollments()
    measures = capability()
    output = {}
    for state, (county, gid, ccn, npi, network) in SITES.items():
        rows = [
            r
            for r in gaps
            if (r["county"], r["gid"], r["ccn"], r["npi"]) == (county, gid, ccn, npi)
        ]
        require(
            eligible(npi, ccn, en[npi], en[ccn], measures[ccn]),
            "Enrollment or capability mismatch",
        )
        reg = en[npi][0]
        prices = {r["code"]: r["cents"] for r in rows}
        require(
            len(rows) == 2
            and set(prices) == {"MS-DRG-788", "MS-DRG-807"}
            and all(
                key(r["business_name"]) + "INC"
                == key(r["organization"])
                == key(reg["ORGANIZATION NAME"])
                and r["street"] == reg["ADDRESS LINE 1"]
                and r["matched"] == r["plans"] == rows[0]["plans"]
                and len(r["matched"]) == 15
                and r["sha"] == rows[0]["sha"]
                for r in rows
            ),
            "Panel drift",
        )
        route_proof = route(rows[0])
        records = directory(state, npi, rows[0]["plans"])
        exact = exact_facility(records, reg)
        require(
            len(records) == 1
            and records[0]["all_requested_tiers"]
            and exact == (state == "AZ"),
            "Directory scope drift",
        )
        proof = raw(rows[0], network, prices)
        require(
            proof["npi_groups"] == 1
            and not proof["peer_terms"]
            and not proof["extensions"],
            "Review changed",
        )
        output[state] = {
            **enrollment_notes(en, measures, npi, ccn),
            **route_proof,
            **proof,
            "state": state,
            "county": county,
            "gid": gid,
            "network_label": network,
            "legal": rows[0]["organization"],
            "billed": rows[0]["business_name"],
            "plans": rows[0]["plans"],
            "prices": prices,
            "sha": rows[0]["sha"],
            "directory": records,
            "directory_sha": json.loads((DIRECTORY / "audit.json").read_bytes())[state][
                "sha256"
            ],
            "strict_facility": exact,
            "admitted": False,
            "holds": ["billing suffix", "no independent EIN proof"]
            + ([] if exact else ["multiple directory addresses", "shared biller"]),
        }
        print(
            state,
            "strict facility",
            exact,
            "single amounts",
            proof["exact_single_amounts"],
            "credit",
            0,
            flush=True,
        )
    nc = enrollment_notes(en, measures, "1942895081", "340123")
    require(
        not nc["eligible"] and nc["enrollment"]["SUBGROUP - ACUTE CARE"] == "N",
        "NC screen drift",
    )
    output["NC"] = {
        **nc,
        "state": "NC",
        "county": "37151",
        "gid": 200,
        "admitted": False,
        "holds": [
            "General hospital only in enrollment. No acute care subgroup. No raw or directory replay."
        ],
    }
    return output


def package(output):
    folder = Path(
        tempfile.mkdtemp(
            prefix="admission-suffix-",
            dir=data_directory(ROOT / "reports/national-coordination/integration"),
        )
    )
    for name, record in [("sites.json", output), ("az-references.json", references())]:
        (folder / name).write_text(
            json.dumps(record, indent=2, sort_keys=True, default=str)
        )
    report = {
        "private": True,
        "verified_gains": 0,
        "script_sha": hashfile(Path(__file__)),
        "files": {p.name: hashfile(p) for p in folder.iterdir()},
        "inputs": {
            str(GAPS): PIN,
            str(NEW / "receipt.jsonl"): RECEIPT_SHA,
            str(SOURCE / "cms.csv"): CMS_SHA,
            str(DIRECTORY / "audit.json"): AUDIT,
        },
        "scope": "Private unadmitted historical institutional observations. Product-level only. No patient estimate.",
    }
    path = folder / "manifest.json"
    path.write_text(json.dumps(report, sort_keys=True, indent=2))
    print(path, hashfile(path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--package", action="store_true")
    args = parser.parse_args()
    with reservation(1000000 if args.package else 0):
        output = audit()
        if args.package:
            package(output)
