"""Cross-check retained household prices, reject stale schedules, and match local IDs."""

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from scripts.discovery_rates import AGES, SHA, URL, cents, digest, require
from scripts.discovery_synthetic import FILED, STATES

FILES = {
    "family.json": "e525aade8911611f129fe78e9d473501d83a6312d6c080b1e15583237209ca2b",
    "dc-public.json": "a5fa62ecfbe39153f75eaa4d6b45f9734a41f5eb7ad3c502e3d7078f980b5463",
    "rates.csv": "2d6a915b9e43dbb78e74d47fe1de3c318327420d090e47fcd785d7cc1cb11b1f",
}
FAMILY = [
    "Individual Rate",
    "Couple",
    "Primary Subscriber and One Dependent",
    "Primary Subscriber and Two Dependents",
    "Primary Subscriber and Three Dependents",
    "Couple and One Dependent",
    "Couple and Two Dependents",
    "Couple and Three Dependents",
]
SILVER = "94506DC0390016"
SECURE = "77566VT0040013"


def dc_bands(values):
    require(
        len(values) == 36
        and all(type(v) is int and v > 0 for v in values)
        and sorted(values) == values,
        "Review DC published age bands",
    )
    # 0-14 then 15..20. Next 21..27. Finally 61..63 and 64+.
    return [values[0]] * 7 + [values[1]] * 7 + values[2:-1] + [values[-1]] * 4


def vt_bands(row):
    require(
        row["Age"] == "Family-Tier Rates"
        and row["Rate Effective Date"] == "2027-01-01"
        and row["Rate Expiration Date"] == "2027-12-31"
        and row["Market Coverage"] == "Individual"
        and row["Rating Area ID"] == "Rating Area 1"
        and not row["Individual Tobacco Rate"]
        and not row["Tobacco"]
        and row["HIOS Issuer ID"] == row["Plan ID"][:5],
        "Review family scope",
    )
    band = [cents(row[k]) for k in FAMILY]
    require(
        min(band) > 0 and len(set(band[2:5])) == len(set(band[5:])) == 1,
        "Review family entries",
    )
    return band


def local(state):
    base = Path("site/us/data")
    result = {}
    files = {}
    counties = json.loads((base / f"{state}.json").read_bytes())
    for fips, (_, area, *_) in sorted(counties.items()):
        p = base / f"{state}27" / (fips + ".json")
        obj = json.loads(p.read_bytes())
        files[str(p)] = digest(p)
        plans = {plan["id"]: plan for plan in obj["plans"]}
        require(
            area == "1" and obj["year"] == 2027 and len(plans) == len(obj["plans"]),
            "Catalog scope",
        )
        if result:
            require(plans == result, "Unexpected county variation")
        result = plans
    return result, sorted(counties), files


def vermont(rows, plans, filings):
    roster, counties, hashes = local("VT")
    require(len(counties) == 14 and len(roster) == 26, "Vermont catalog")
    links = {}
    for row in rows:
        pid = row["Plan ID"]
        plan = plans[pid]
        require(
            pid not in links
            and plan["Network ID"] == "VTN001"
            and plan["Service Area ID"] == "VTS001"
            and plan[r"QHP\Non QHP"] == "Both",
            "Vermont identity",
        )
        name = plan["Plan Marketing Name"]
        band = vt_bands(row)
        matches = [k for k, p in roster.items() if p["rates"]["1"] == band]
        target = filings[pid]["base_calculator_id"]
        if pid == SECURE:
            require(
                not target
                and not matches
                and name == "[MVP Secure]"
                and plan["Level of Coverage"] == "Catastrophic",
                "Review omitted MVP",
            )
        else:
            require(matches == [target] and target, "Family fingerprint")
            record = roster[target]
            key = record["name"]
            if pid.startswith("13627VT"):
                require(
                    name == key + " Plan" and key.startswith("BCBSVT "), "BCBS title"
                )
            else:
                require(
                    pid.startswith("77566VT")
                    and key.startswith("MVP VT ")
                    and sorted(name.replace("[", "").replace("]", "").split())
                    == sorted(key.split()),
                    "MVP title",
                )
            require(
                record["metal"]
                == plan["Level of Coverage"].removeprefix("Expanded ")
                == filings[pid]["metal"],
                "Metal differs",
            )
        links[pid] = {
            "local_id": target or None,
            "title": name,
            "cents": band,
            "shard": row["shard"],
            "source_line": row["source_line"],
            "status": "existing exact family schedule"
            if target
            else "outside public chart, hold",
        }
    require(
        len(links) == 27
        and {a["local_id"] for a in links.values()} == set(roster) | {None},
        "Missing family",
    )
    return {
        "source_hashes": hashes,
        "existing_counties": counties,
        "links": links,
        "fields": FAMILY,
    }


def district(public, rates, filings, plans):
    local_ids, county, hashes = local("DC")
    titles = {p["name"]: p["network"] for p in public["roster"]}
    require(
        len(titles) == len(local_ids) == len(public["roster"]) == 24
        and county == ["11001"],
        "DC roster",
    )
    out = {}
    kaiser = defaultdict(dict)
    for row in rates:
        if row["state"] != "DC":
            continue
        pid = row["hios_id"]
        age = row["age_band"]
        require(
            row["area"] == "1"
            and age not in kaiser[pid]
            and not row["tobacco_monthly_cents"],
            "Ambiguous schedule",
        )
        kaiser[pid][age] = int(row["monthly_cents"])
    require(len(kaiser) == 11, "Kaiser count")
    ranges = defaultdict(list)
    for pid, f in filings.items():
        if pid[5:7] != "DC":
            continue
        key = f["base_calculator_id"]
        p = local_ids[key]
        name = p["name"]
        if key.startswith("DC27-CF"):
            require(
                name == f["name"]
                and name in titles
                and p["network"].endswith(titles[name])
                and p["metal"] == f["metal"]
                and (
                    (pid.startswith("78079DC021") and titles[name] == "PPO")
                    or (pid.startswith("86052DC040") and titles[name] == "HMO")
                ),
                "CareFirst match",
            )
            out[pid] = {
                "local_id": key,
                "title": name,
                "match": "URR and exact exchange title, no HIOS in table",
                "links": p["links"],
            }
            continue
        require(pid == key and set(kaiser[pid]) == set(AGES), "Kaiser ages")
        exchange_name = {
            "94506DC0390001": name.replace("0/Ded", "0 Ded"),
            "94506DC0390007": name + "/HSA",
        }.get(pid, name)
        require(
            titles[exchange_name] == "HMO"
            and plans[pid]["Plan Marketing Name"] == name.replace("0/Ded", "0 Ded"),
            "Kaiser title",
        )
        cells = [kaiser[pid][age] for age in AGES]
        for age, (lo, hi) in p["rateExamples"].items():
            value = (kaiser[pid][age] + 50) // 100
            require(lo <= value <= hi, "Out of DISB range")
            ranges[p["metal"], age, lo, hi].append(value)
        exact = pid == SILVER
        if exact:
            require(
                exchange_name == "KP DC Silver Virtual Forward 4000 Ded"
                and cells == dc_bands(public["silver_cents"]),
                "Recheck Silver",
            )
        out[pid] = {
            "local_id": key,
            "title": exchange_name,
            "local_title": name,
            "schedule": cells,
            "exact_exchange_age_table": exact,
            "status": "independent indexed exchange PDF control"
            if exact
            else "preliminary only",
            "links": p["links"],
        }
    require(
        len(out) == 24
        and sum(map(len, ranges.values())) == 31
        and len(ranges) == 13
        and all((min(v), max(v)) == (lo, hi) for (_, _, lo, hi), v in ranges.items()),
        "DISB endpoints",
    )
    return {
        "links": out,
        "source_hashes": hashes,
        "published_control": public["lowest"],
        "roster": public["issuer_roster"],
        "age_order": AGES,
        "limits": public["method"],
    }


def checked_plans(meta):
    plans = meta["preliminary"]
    require(
        meta["source"] == URL
        and meta["sha256"] == SHA
        and meta["filings_sha256"] == FILED
        and meta["rates_sha256"] == FILES["rates.csv"]
        and meta["states"] == sorted(STATES)
        and not meta["duplicates"]
        and not meta["holds"]
        and hashlib.sha256(json.dumps(plans, sort_keys=True).encode()).hexdigest()
        == "2f17dc991eff6d72fc58409519b175834017389c6dcd9099dcd7597cdfef1389",
        "Changed preliminary manifest",
    )
    return plans


def run(folder, filings):
    require(
        digest(filings) == FILED
        and all(digest(folder / k) == v for k, v in FILES.items()),
        "Unreviewed source",
    )
    with filings.open() as f:
        filing = {x["hios_id"]: x for x in csv.DictReader(f) if x["year"] == "2027"}
    plans = checked_plans(json.loads((folder / "manifest.json").read_bytes()))
    rows = json.loads((folder / "family.json").read_bytes())
    stale = [r for r in rows if r["Plan ID"][5:7] == "RI"]
    require(
        len(stale) == 357
        and len({(r["Plan ID"], r["Age"]) for r in stale}) == 357
        and all(
            r["Rate Effective Date"] == "2026-01-01"
            and r["Rate Expiration Date"] == "2026-12-31"
            for r in stale
        ),
        "Review RI",
    )
    public = json.loads((folder / "dc-public.json").read_bytes())
    with (folder / "rates.csv").open() as f:
        dc = district(public, csv.DictReader(f), filing, plans)
    return {
        "as_of": "2026-12-25",
        "source": URL,
        "files": FILES,
        "DC": dc,
        "VT": vermont([r for r in rows if r not in stale], plans, filing),
        "RI": {
            "excluded_2026_rate_rows": len(stale),
            "plans": sorted({r["Plan ID"] for r in stale}),
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("folder", "filings", "out"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    report = run(args.folder, args.filings)
    with args.out.open("x") as dest:
        dest.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(digest(args.out))
