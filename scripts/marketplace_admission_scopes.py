"""Site-level audit of lost UHC admission routes. No participation claims."""

import gzip
import json
import tempfile
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

import duckdb

from scripts.marketplace_admission_originals import OUT, losses
from scripts.marketplace_maternity_gaps import CMS_SHA, MATCH, MATCHSHA, SOURCE, key
from scripts.marketplace_uhc_sites import REGISTRY, REGSHA
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

GAPS = ROOT / "reports/national-discovery/maternity-review-20teya0t/gaps.json"
GAPSHA = "e7fb81fd1dae66358c447c05b34a9b9aa6f8d5d11ee8ad4583f2670801bcd6a4"


def scopes(d):
    for path, sha in [
        (GAPS, GAPSHA),
        (REGISTRY, REGSHA),
        (MATCH, MATCHSHA),
        (SOURCE / "cms.csv", CMS_SHA),
    ]:
        require(hashfile(path) == sha, "Site evidence drift")
    d.read_parquet(str(REGISTRY)).create_view("registry")
    d.read_parquet(str(MATCH)).create_view("sites")
    d.read_csv(str(SOURCE / "cms.csv"), all_varchar=True).create_view("measures")
    result = defaultdict(list)
    for npi, state, county, ccn, org, score in d.execute("""
       select distinct s.npi,s.state,s.county,s.ccn,r.organization,m.Score
       from sites s join registry r using(npi,state,postal,city)
       left join measures m on s.ccn=m."Facility ID" and m."Measure ID"='SM_7'
       where r.kind='2' and (r.county is null or r.county=s.county)
    """).fetchall():
        result[state, npi].append((county, ccn, org, score))
    return result


def classify(context, price):
    try:
        amount = Decimal(str(price.get("negotiated_rate"))) * 100
        if (
            not amount.is_finite()
            or not 100 <= amount <= 25000000
            or amount != int(amount)
        ):
            return None, "amount unresolved"
    except InvalidOperation:
        return None, "amount unresolved"
    if not (
        context.get("negotiation_arrangement") == "ffs"
        and context.get("severity_of_illness") == ""
        and price.get("billing_class") == "institutional"
        and price.get("setting") == "inpatient"
        and price.get("negotiated_type") == "negotiated"
        and price.get("service_code") == []
        and price.get("billing_code_modifier") == []
        and price.get("expiration_date") == "9999-12-31"
    ):
        return None, "other terms"
    info = price.get("additional_information")
    if info == "":
        return int(amount), "plain"
    if isinstance(info, str) and info.startswith("RC["):
        return int(amount), "revenue conditions"
    return None, "other conditions"


def review(source, sites, lost, prior):
    state = source["state"]
    refs = defaultdict(list)
    peers = defaultdict(set)
    for gid, (_, group) in source["groups"].items():
        members = group["provider_groups"]
        for j, m in enumerate(members):
            tin = m["tin"]
            for npi in m["npi"]:
                if (state, npi) not in sites:
                    continue
                name = key(tin.get("business_name"))
                peers[npi].add((tin.get("type"), tin.get("value"), name))
                refs[int(gid)].append(
                    (
                        npi,
                        j,
                        name,
                        len(members) == len(m["npi"]) == 1,
                        group.get("network_name") == [source["network"]]
                        and tin.get("type") == "ein"
                        and bool(tin.get("value")),
                    )
                )
    result = []
    for r in source["rows"]:
        for k, p in enumerate(r["terms"]["negotiated_prices"]):
            cents, terms = classify(r["context"], p)
            for gid in r["terms"]["provider_references"]:
                for npi, j, name, single, typed in refs[gid]:
                    for county, ccn, org, score in sites[state, npi]:
                        if county not in lost:
                            continue
                        exact = bool(name and name == key(org))
                        identity = (
                            "exact"
                            if exact
                            else "different"
                            if org and name
                            else "unknown"
                        )
                        if (
                            not exact
                            and name
                            and key(org)
                            in {
                                name + "INC",
                                name + "LLC",
                                name + "CORPORATION",
                                name + "LTD",
                            }
                        ):
                            identity = "suffix"
                        old = prior.get((state, county, npi, gid, r["code"], cents))
                        result.append(
                            {
                                "state": state,
                                "county": county,
                                "ccn": ccn,
                                "npi": npi,
                                "gid": gid,
                                "member": j,
                                "item": r["item"],
                                "rate": r["rate"],
                                "price": k,
                                "sha": source["sha"],
                                "code": r["code"],
                                "cents": cents,
                                "terms": terms,
                                "identity": identity,
                                "single": single,
                                "typed": typed,
                                "billers": len(peers[npi]),
                                "capability": score,
                                "prior": bool(old),
                                "matched": sorted(
                                    lost[county].intersection(old["matched"] or [])
                                )
                                if old
                                else [],
                                "patient_estimate": False,
                            }
                        )
    return result


def run(folder):
    lost = defaultdict(set)
    states = set()
    for r in losses():
        lost[r["county"]].add(r["plan"])
        states.add(r["state"])
    with (
        reservation(100_000_000),
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "450MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        sites = scopes(d)
        prior = {
            (r["state"], r["county"], r["npi"], r["gid"], r["code"], r["cents"]): r
            for r in json.loads(GAPS.read_bytes())["rows"]
        }
        rows = []
        pins = {}
        for state in sorted(states):
            p = folder / (state + ".json.gz")
            receipt = json.loads((folder / (state + ".receipt.json")).read_bytes())
            require(hashfile(p) == receipt["file"], "Raw replay drift")
            with gzip.open(p) as f:
                source = json.load(f)
            require(
                source["state"] == state and source["sha"] == receipt["sha"],
                "Wrong state or disclosure",
            )
            pins[state] = receipt
            rows.extend(review(source, sites, lost, prior))
        dest = Path(
            tempfile.mkdtemp(prefix="admission-scopes-", dir=data_directory(OUT))
        )
        print(dest)
        (dest / "observations.json").write_text(json.dumps(rows))
        summary = {
            "private": True,
            "credit": 0,
            "originals": str(folder),
            "pins": pins,
            "rows": len(rows),
            "terms": Counter(x["terms"] for x in rows),
            "identity": Counter(x["identity"] for x in rows),
            "sha": hashfile(dest / "observations.json"),
        }
        (dest / "summary.json").write_text(json.dumps(summary, indent=2))
        print(summary["rows"], summary["terms"], summary["identity"])


if __name__ == "__main__":
    import sys

    run(Path(sys.argv[1]))
