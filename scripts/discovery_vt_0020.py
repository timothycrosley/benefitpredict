"""Offline BCBSVT Exchange EPO hospital terms. Product inference only."""

import argparse
import csv
import gzip
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.discovery_brookdale import BASKET, HOSP, PINS, REG
from scripts.discovery_rates import digest, require
from scripts.discovery_renewals import BC, BCURL, INDEXES, ROOT, pinned

NETWORK = "VT Managed Network - Exchange EPO"
REVIEW = (
    ROOT
    / "reports/national-coordination/discovery/vt-id-offices-v1-x90pyqmw/review.json"
)
REVIEW_SHA = "1a14c34ff16e8860b2d2dafed73e89951ea73e4e4badb677a382de75e88a5f51"
SOURCE = ROOT / "archive/blobs/73" / (BC + ".gz")
SITES = {
    41519543: ("1568414365", "COPLEY HOSPITAL INC", "471305", "50015"),
    41533523: ("1508845637", "CENTRAL VERMONT MEDICAL CENTER", None, "50023"),
    41552058: ("1386689875", "NORTHWESTERN MEDICAL CENTER INC", "470024", "50011"),
    41556183: ("1306849708", "BRATTLEBORO MEMORIAL HOSPITAL", "470011", "50025"),
    41549714: ("1508342114", "ACTD LLC", None, "50007"),
}


def rosters():
    # Extract target EIN values from pinned singleton references in memory only.
    with gzip.open(SOURCE, "rb") as f:
        header = json.loads(next(f).strip().removesuffix(b",") + b"}")
        require(
            header
            == {
                "reporting_entity_name": "BCBSVT",
                "reporting_entity_type": "Health Insurance Issuer",
                "last_updated_on": "2026-12-01",
                "version": "2.0.0",
            },
            "Header",
        )
        require(next(f).strip() == b'"provider_references": [', "Reference section")
        tins = {}
        for line in f:
            if line.startswith(b'"in_network"'):
                break
            gid = int(line.split(b":", 1)[1].split(b",", 1)[0])
            if gid not in SITES:
                continue
            g = json.loads(line.strip().removesuffix(b","))
            npi, name, *_ = SITES[gid]
            (group,) = g["provider_groups"]
            t = group["tin"]
            require(
                group["npi"] == [int(npi)]
                and t["business_name"] == name
                and t["type"] == "ein"
                and re.fullmatch(r"\d{2}-\d{7}", t["value"])
                and g["network_name"] == [NETWORK],
                "Billing identity",
            )
            tins[gid] = t["value"].encode()
        require(
            tins.keys() == SITES.keys() and len(set(tins.values())) == len(SITES),
            "Singleton scope",
        )
    return header, tins


def cents(item, p):
    if (
        item["negotiation_arrangement"] != "ffs"
        or item.get("bundled_codes")
        or item.get("covered_services")
        or p.get("service_code") != ["22"]
        or p.get("setting") != "outpatient"
        or p["billing_class"] != "institutional"
        or p["negotiated_type"] != "negotiated"
        or p["expiration_date"] != "9999-12-31"
        or set(p)
        - {
            "setting",
            "negotiated_type",
            "negotiated_rate",
            "expiration_date",
            "service_code",
            "billing_class",
        }
    ):
        return None
    x = p["negotiated_rate"] * 100
    return int(x) if x == int(x) and 100 <= x <= 25000000 else None


def scan(tins):
    related = {}
    terms = {}
    conflicts = Counter()
    bysite = defaultdict(list)
    collisions = defaultdict(set)
    with gzip.open(SOURCE, "rb") as f:
        next(f)
        next(f)
        ids = set()
        for i in range(12563):
            line = next(f).strip().removesuffix(b",")
            if i == 12562:
                line = line.removesuffix(b"]")
            gid = int(line.split(b":", 1)[1].split(b",", 1)[0])
            require(gid not in ids, "Duplicate provider ID")
            ids.add(gid)
            keys = [
                k
                for k, tin in tins.items()
                if tin in line
                or tin.replace(b"-", b"") in line
                or SITES[k][0].encode() in line
            ]
            if not keys:
                continue
            obj = json.loads(line)
            require(obj["network_name"] == [NETWORK], "Conflicting network")
            npis = {n for g in obj["provider_groups"] for n in g["npi"]}
            eins = {
                g["tin"]["value"].replace("-", "")
                for g in obj["provider_groups"]
                if g["tin"]["type"] == "ein"
            }
            keys = [
                k
                for k in keys
                if int(SITES[k][0]) in npis or tins[k].decode().replace("-", "") in eins
            ]
            related[gid] = keys
            for k in keys:
                bysite[k].append(gid)
        require(next(f).strip() == b'"in_network": [', "Rate section")
        for i in range(14770):
            r = json.loads(next(f).strip().removesuffix(b","), parse_float=Decimal)
            kind = r["billing_code_type"]
            if kind not in {"CPT", "HCPCS"}:
                continue
            code = r["billing_code"]
            for j, rate in enumerate(r["negotiated_rates"]):
                (gid,) = rate["provider_references"]
                require(gid in ids, "Unknown reference")
                for k in related.get(gid, []):
                    for m, p in enumerate(rate["negotiated_prices"]):
                        if p["billing_class"] == "professional":
                            continue
                        slot = (k, code)
                        if gid == k and (amount := cents(r, p)) is not None:
                            terms[slot] = (
                                kind,
                                r["billing_code_type_version"],
                                amount,
                                i,
                                j,
                                m,
                            )
                        conflicts[slot] += 1
                        if gid != k:
                            collisions[slot].add(gid)
        require(f.read(20).strip() == b"]}", "Trailing content")
    for k in SITES:
        print(
            k,
            Counter(
                gid
                for slot in terms
                if slot[0] == k and conflicts[slot] != 1
                for gid in collisions[slot]
            ),
        )
    return bysite, {k: v for k, v in terms.items() if conflicts[k] == 1}, len(terms)


def sites():
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "80MB", "temp_directory": ""}
    ) as db:
        basket = {r[0] for r in db.execute(f"select code from '{BASKET}'").fetchall()}
        found = db.execute(
            f"""select r.npi,r.organization,r.tax,r.city,r.county,r.postal,h.ccn,h.street
  from '{REG}' r left join '{HOSP}' h using(npi,state,city,postal,county)
  where r.state='VT' and r.kind='2' and r.npi in (from unnest(?))""",
            [[r[0] for r in SITES.values()]],
        ).fetchall()
        require(len(found) == len(SITES), "Registry rows")
        out = {}
        for k, (npi, name, ccn, county) in SITES.items():
            (r,) = [r for r in found if r[0] == npi]

            def canonical(x):
                return re.sub("[^A-Z0-9]", "", x).removesuffix("INC")

            require(
                canonical(r[1]) == canonical(name)
                and r[4] == county
                and r[6] == ccn
                and ("282N" if k != 41549714 else "261QA1903X") in r[2],
                "Registry mismatch",
            )
            out[k] = dict(
                zip(
                    [
                        "npi",
                        "organization",
                        "taxonomy",
                        "city",
                        "county",
                        "postal",
                        "ccn",
                        "street",
                    ],
                    r,
                    strict=True,
                )
            )
        return out, basket


def run(out):
    review = pinned(REVIEW, REVIEW_SHA)
    plans = {k: p for k, p in review["plans"].items() if p["source_sha256"] == BC}
    require(
        len(plans) == 13
        and all(
            k[:10] == p["disclosed_id"]
            and p["url"] == BCURL
            and len(p["counties"]) == 14
            and p["network"] == "VTN001"
            and p["area"] == "VTS001"
            and p["plan_type"] == "EPO"
            for k, p in plans.items()
        ),
        "Renewals",
    )
    hashes = {p: PINS[p] for p in [REG, HOSP, BASKET]}
    hashes.update({SOURCE: BC, REVIEW: REVIEW_SHA})
    for path, sha in hashes.items():
        require(digest(path) == sha, "Input changed " + path.name)
    header, tins = rosters()
    groups, terms, n = scan(tins)
    details, basket = sites()
    data = []
    for (k, code), (kind, version, amount, i, j, m) in sorted(terms.items()):
        data.append(
            [k, SITES[k][0], kind, version, code, amount, code in basket, i, j, m]
        )
    for k, d in details.items():
        rows = [r for r in data if r[0] == k]
        d.update(
            groups_checked=groups[k],
            disclosed_business=SITES[k][1],
            count=len(rows),
            basket=sum(r[6] for r in rows),
        )
    out.mkdir(exist_ok=False)
    csvpath = out / "terms.csv"
    with csvpath.open("x", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "group_id",
                "npi",
                "kind",
                "version",
                "code",
                "cents",
                "basket",
                "item_index",
                "rate_index",
                "price_index",
            ]
        )
        w.writerows(data)
    report = {
        "checked": "2026-12-25",
        "header": header,
        "hashes": {str(k): v for k, v in hashes.items()},
        "index": INDEXES["blue"],
        "source": BCURL,
        "network": NETWORK,
        "plans": plans,
        "sites": details,
        "eligible_before_conflict": n,
        "rows": len(data),
        "terms_sha256": digest(csvpath),
        "scope": "Institutional FFS negotiated outpatient POS 22 only. No modifier or additional terms. Expiry 9999-12-31 is a sentinel. Zero-based ordinals. Singleton named EIN/NPI, conservative NPI or EIN overlap exclusion. Registry-only sites lack exact CMS address linkage. Do not count as current, direct, or directory-confirmed. Index November, header December. Product inference only.",
        "direct_added": 0,
    }
    m = out / "manifest.json"
    m.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(
        digest(m),
        n,
        len(data),
        {k: (d["count"], d["basket"]) for k, d in details.items()},
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    run(cli.parse_args().out)
