"""Link prior Centene terms to matched practice addresses. No coverage promotion."""

import json
from collections import Counter, defaultdict

from scripts.discovery_centene_targets_dac import ADDRESSES, DAC, DIR, load
from scripts.discovery_tiger import digest, locate, require, suite

PROOF = "6a6dce7c07f7c8ea78bea10d49608c864daf2fe56f4623e24b67d1b300bb0fb6"
SCOPE = "a8fd005fbbc2f7187ac8afacff6ca4bc9eb175613fe167a2b1394fda94494ee4"
PILOT = {"30012", "30013", "30052", "40701"}


def specialty(row):
    role = row["role"]
    spec = row["dac"]["specialty"]
    code = row["term"]["billing_code"]
    if (
        role == "mental"
        and spec in {"MENTAL HEALTH COUNSELOR", "CLINICAL SOCIAL WORKER"}
        and code in {"90791", "90832", "90839"}
    ):
        return "behavioral"
    if (
        role == "primary"
        and spec in {"INTERNAL MEDICINE", "FAMILY PRACTICE"}
        and code in {"99203", "99215", "99395", "99396", "99397"}
    ):
        return "age_check"
    if (role, spec, code) in {
        ("skin", "DERMATOLOGY", "11402"),
        ("neuro", "NEUROLOGY", "95910"),
        ("ortho", "ORTHOPEDIC SURGERY", "20552"),
        ("cardio", "CARDIOVASCULAR DISEASE (CARDIOLOGY)", "93971"),
    }:
        return "procedure_review"
    return "hold"


def run(postals=PILOT, *, abbreviations=False):
    from scripts.discovery_centene_office import suite as postal_suite

    proof = load(DIR / "dac.json.gz", PROOF)
    addresses = load(DIR / "addresses.json.gz", ADDRESSES)
    dac = load(DIR.parent / "discovery-census/ga-ky.json.gz", DAC)
    scope = DIR / "scope.json"
    require(digest(scope) == SCOPE, "Scope drift")
    plans = json.loads(scope.read_bytes())["plans"]
    by = defaultdict(list)
    for s in addresses["sites"] + dac["rows"]["centene"]:
        by[s["npi"]].append(s)
    chosen = {
        i: r for i, r in enumerate(proof["primary"]) if r["site"]["postal"] in postals
    }
    geo, files = locate(
        {(r["site"]["postal"], r["site"]["street"]) for r in chosen.values()}
    )
    idx = {(r["postal"], r["street"]): k for k, r in enumerate(geo)}
    matches = []
    for i, r in chosen.items():
        p = r["panel"]
        s = r["site"]
        j = idx[s["postal"], s["street"]]
        c = geo[j]["county"]
        if c not in s["targets"][p]:
            continue
        require(
            s["registry_city_zip"]
            and not s["registry_county"]
            and addresses["panels"][p]["label"] in r["term"]["labels"],
            "Evidence",
        )
        stable = []
        new = []
        for pid, row in plans.items():
            if row["panel"] != p:
                continue
            require(
                row["exchange"] == "Both"
                and pid in addresses["panels"][p]["plans"]
                and c in row["county_status"],
                "Membership",
            )
            if row["existing"]:
                require(
                    row["county_status"][c] == "same plan network area and ZIPs",
                    "County",
                )
                stable.append(pid)
            else:
                new.append(pid)
        check = (
            suite(s, by[s["npi"]], postal_suite)
            if abbreviations
            else suite(s, by[s["npi"]])
        )
        matches.append(
            {
                "primary_index": i,
                "geo": j,
                "panel": p,
                "county": c,
                "suite_consistent": check,
                "service_review": specialty(r)
                if check and s["accepting"] == "accepting"
                else "hold",
                "same_id": stable,
                "new_id_hold": new,
            }
        )
    return {
        "checked": "2026-12-25",
        "source": PROOF,
        "scope_sha": SCOPE,
        "geo": geo,
        "files": files,
        "links": matches,
        "scope": "Zero-based primary index in dac.json.gz and geo offset. See discovery_tiger for DBF fields. Street range only. No clinic setting verification. Hold age-specific procedure applicability, plan and service dates. No credit.",
    }


if __name__ == "__main__":
    r = run()
    p = DIR / "ranges.json"
    with p.open("x") as f:
        json.dump(r, f, indent=2, sort_keys=True)
    print(
        digest(p),
        Counter(
            (x["panel"], x["service_review"], x["suite_consistent"]) for x in r["links"]
        ),
    )
