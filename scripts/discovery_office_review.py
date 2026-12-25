"""Separate unique clinician, office and fee evidence before independent review."""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

import duckdb

from scripts.broad_roster import ROLES, wa
from scripts.discovery_fhcp import REGISTRY_SHA
from scripts.discovery_office import OFFICE, ROOT, SOURCES, header
from scripts.discovery_rates import digest, require
from scripts.discovery_renewals import PILOT, check, pinned

EVIDENCE = {
    "MVP": "bb54530d5b342de33c70763dba8f7fe4c8a4750704bf698bb674b4c7884d7b9b",
    "IPPO": "548ea640abafa6b4bb3833035ad2d0dd7170b12fca41c84473d2249655d9d5a0",
    "IDCN": "182affb320bb7a0ed279c4f8bec6a690579dbcb783dff709200846391fe31b07",
}


def clinician_roles():
    return {
        c: {
            r: ROLES[r]
            for r, mod, places in wa.rules("CPT", c)
            if not mod and "11" in places
        }
        for c in OFFICE
    }


def billing(g):
    if len(g["provider_groups"]) != 1:
        return None
    p = g["provider_groups"][0]
    tin = p["tin"]
    v = tin["value"]
    if tin["type"] == "ein" and re.fullmatch(r"[0-9]{2}-?[0-9]{7}", v):
        return ("ein", v.replace("-", ""))
    if (
        tin["type"] == "npi"
        and [str(x) for x in p["npi"]] == [v]
        and re.fullmatch(r"1[0-9]{9}", v)
    ):
        return ("npi", v)
    return None


def resolved(candidates):
    # Reject competing amounts or terms for the same NPI or same billing entity.
    by_person = defaultdict(set)
    by_bill = defaultdict(set)
    for npi, bill, code, role, county, gid, scope in candidates:
        by_person[npi, code].add((bill, scope))
        by_bill[bill, code].add(scope)
    selected = defaultdict(set)
    for npi, bill, code, role, county, gid, scope in candidates:
        if len(by_person[npi, code]) == len(by_bill[bill, code]) == 1:
            selected[npi, bill, code, role, county, scope].add(gid)
    return selected


def summary(label, review, terms, registry):
    sha, network, n = SOURCES[label]
    src = ROOT / "archive/blobs" / sha[:2] / (sha + ".gz")
    head, groups = header(src, label)
    obj = pinned(terms / (label + ".json"), EVIDENCE[label])
    require(
        obj["header"] == head and obj["source_sha256"] == sha and obj["groups"] == n,
        "Changed raw file",
    )
    matches = {
        pid: r for pid, r in review["plans"].items() if r["source_sha256"] == sha
    }
    require(
        len(matches) == {"MVP": 1, "IDCN": 5, "IPPO": 4}[label]
        and (label != "MVP" or PILOT in matches),
        "Cohort mismatch",
    )
    areas = {tuple(r["counties"]) for r in matches.values()}
    (areas,) = areas
    rules = clinician_roles()
    eligible = defaultdict(list)
    names = defaultdict(set)
    npis = defaultdict(set)
    for gid, g in groups.items():
        key = billing(g)
        if not key:
            continue
        (p,) = g["provider_groups"]
        name = p["tin"].get("business_name", "").strip()
        names[key].add(name)
        npis[key].update(map(str, p["npi"]))
        for npi in set(map(str, p["npi"])):
            if npi not in registry:
                continue
            state, county, tax = registry[npi]
            if county not in areas or state != ("VT" if label == "MVP" else "ID"):
                continue
            eligible[gid].append((npi, key, county, tax))
    candidates = set()
    for t in obj["terms"]:
        scope = (t["basis"], t["cents"], t["expires"], tuple(t["places"]), t["setting"])
        require(
            "11" in scope[3]
            and (
                scope[2] == "9999-12-31"
                if label == "MVP"
                else (scope[0], scope[2], scope[4])
                == ("negotiated", "2026-12-31", "outpatient")
            ),
            "Unexpected scope",
        )
        code = t["code"]
        for gid in t["refs"]:
            for npi, bill, county, tax in eligible.get(gid, ()):
                if len(names[bill]) != 1 or (label != "MVP" and "" in names[bill]):
                    continue
                for role, prefixes in rules[code].items():
                    if any(x.startswith(tuple(prefixes)) for x in tax.split()):
                        candidates.add((npi, bill, code, role, county, gid, scope))
    selected = resolved(candidates)
    bucket = defaultdict(set)
    for npi, bill, code, role, county, scope in selected:
        basis = scope[0]
        speaker = (
            "self"
            if bill[0] == "npi"
            else ("named_ein" if "" not in names[bill] else "unlabeled_ein")
        )
        for kind in ("all", speaker):
            bucket[kind, basis, county, code, role].add(bill)
            if len(npis[bill]) == 1:
                bucket["singleton_" + kind, basis, county, code, role].add(bill)
    out = {}
    for kind, basis in sorted({k[:2] for k in bucket}):
        bycounty = defaultdict(dict)
        for (group, mode, county, code, role), bills in sorted(bucket.items()):
            if (kind, basis) == (group, mode):
                bycounty[county][code + " " + role] = len(bills)
        out[kind + " " + basis] = {
            "county_count": len(bycounty),
            "plan_county_count": len(matches) * len(bycounty),
            "unique_billing_code_role_county": sum(
                sum(x.values()) for x in bycounty.values()
            ),
            "three_or_more_county_code_roles": sum(
                v >= 3 for x in bycounty.values() for v in x.values()
            ),
            "breakdown": bycounty,
        }
    return {
        "plan_ids": sorted(matches),
        "network": network,
        "header": head,
        "term_hash": EVIDENCE[label],
        "terms": len(obj["terms"]),
        "candidates_before_conflicts": len(candidates),
        "resolved_npi_bill_county_code_roles": len(selected),
        "groups": n,
        "source_sha256": sha,
        "disclosure_conditions": sorted(
            {
                (t["basis"], t["expires"], t["setting"], tuple(t["places"]))
                for t in obj["terms"]
            }
        ),
        "counts": out,
    }


def run(id_terms, vt_terms, sources, build):
    review = check(build / "discovery-idaho", build / "discovery-synthetic", sources)
    path = ROOT / "staging/national-providers-20261220/registry.parquet"
    require(digest(path) == REGISTRY_SHA, "Registry checksum")
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "150MB", "temp_directory": ""}
    ) as db:
        rows = db.execute(
            """select npi,state,county,tax from read_parquet(?) where state in ('ID','VT') and kind='1' and county is not null and tax is not null""",
            [str(path)],
        ).fetchall()
    registry = {npi: (state, county, tax) for npi, state, county, tax in rows}
    require(len(registry) == len(rows), "Duplicate registry coordinates")
    report = {
        label: summary(
            label, review, vt_terms if label == "MVP" else id_terms, registry
        )
        for label in SOURCES
    }
    return dict(
        **review,
        registry=REGISTRY_SHA,
        review=report,
        terms="CPT codes only, unmodified professional FFS, includes POS 11. Regence negotiated outpatient, 31 POS, expires 2026-12-31. MVP single pilot only, POS 11 only, setting absent under 1.3.1, year 9999 sentinel, fee schedules separate. No identified MVP EIN name in file. Registry location does not establish a service address. Cohorts overlap. Exclude all from 2027 direct counts.",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ["id_terms", "vt_terms", "sources", "build"]:
        p.add_argument(k, type=Path)
    print(json.dumps(run(**vars(p.parse_args())), sort_keys=True, indent=2))
