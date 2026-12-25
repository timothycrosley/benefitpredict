"""Reconcile UHC individual plan tiers and exact hospital locations. Research only."""

import argparse
import csv
import io
import json
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb
import ijson

from scripts.discovery_ga_facilities import location, token
from scripts.discovery_rates import digest, require
from scripts.discovery_wellmark import PUF

TIERS = "NON-PREFERRED"
STATES = {"AL": "69461", "NE": "73102", "IN": "72850", "WY": "49714", "NJ": "37777"}
LINKS = "https://providermrf.uhc.com/"
PLANS = {
    "AL": "9c9a4815c08e2c6f37dc9cd4555fa98167f8e764aca6b278d9a2c74024ddf182",
    "NE": "9217c2df41d646e3e26d5fd54fba9260d216871e430ce117b2e054416620c667",
    "IN": "c4f5ef576f7e482e50a124a25a38990a2bb38391c7153a71095752b1174dbc48",
    "WY": "4bed1c6aa48c0a4cd5c978ede95fff044a66c46eb4e436bd45450fefb3f7143e",
    "NJ": "2a05c58063012a16f048b791066f50e5f6e4897e6e8fafc322bf57c18fe8c0c5",
}
DIRECTORIES = {"AL": "50f5cc69a67ca368", "NE": "8498904ba8690e00"}


def carrier(raw, state):
    out = {}
    for plan in raw:
        if 2027 not in plan["years"]:
            continue
        pid = plan["plan_id"]
        require(
            pid.startswith(STATES[state] + state)
            and len(pid) == 14
            and pid not in out
            and plan["years"] == [2027]
            and plan["plan_id_type"] == "HIOS-PLAN-ID"
            and plan["network"] == [{"network_tier": TIERS}]
            and plan["summary_url"].endswith("/sbc." + pid + "-01.en.2027.pdf"),
            "Check UHC year, tier, duplicate, or SBC",
        )
        out[pid] = plan
    return out


def puf(root, k, inputs):
    path = root / "raw/parity20" / (k + "-puf.zip")
    inputs[str(path)] = digest(path)
    require(inputs[str(path)] == PUF[k], "CMS source changed")
    with (
        ZipFile(path) as z,
        io.TextIOWrapper(z.open(k + "-puf.csv"), encoding="utf-8-sig") as f,
    ):
        for r in csv.DictReader(f):
            if (
                STATES.get(r["StateCode"]) == r["IssuerId"]
                and r["MarketCoverage"] == "Individual"
                and r["DentalOnlyPlan"] == "No"
            ):
                require(
                    r["BusinessYear"] == "2027" and r["StateCode"] != "NJ",
                    "Recheck exchange scope",
                )
                yield r


def catalogue(root, site, db, inputs):
    networks = {}
    areas = defaultdict(set)
    for r in puf(root, "network", inputs):
        st = r["StateCode"]
        require(
            st not in networks and r["NetworkId"] == st + "N011", "Network ambiguity"
        )
        networks[st] = r
    for r in puf(root, "service-area", inputs):
        st = r["StateCode"]
        require(r["ServiceAreaId"] == st + "S011", "Unrecognized area")
        if r["CoverEntireState"] == "Yes":
            path = site / "data" / (st + ".json")
            inputs[str(path)] = digest(path)
            require(
                st == "NE" and not r["County"] and not areas[st],
                "Recheck statewide offering",
            )
            areas[st].update(json.loads(path.read_bytes()))
        else:
            require(
                r["PartialCounty"] == "No"
                and not r["ZipCodes"]
                and r["County"]
                and r["County"] not in areas[st],
                "Check county limits",
            )
            areas[st].add(r["County"])
    require(
        {s: len(v) for s, v in areas.items()}
        == {"AL": 56, "NE": 93, "IN": 36, "WY": 20},
        "Review county counts",
    )
    out = {}
    for r in puf(root, "plan-attributes", inputs):
        if not r["PlanId"].endswith("-01"):
            continue
        pid = r["StandardComponentId"]
        st = r["StateCode"]
        net = networks[st]
        require(
            pid not in out
            and r["PlanId"] == pid + "-01"
            and r["NetworkId"] == net["NetworkId"]
            and r["ServiceAreaId"] == st + "S011"
            and r["PlanType"] == "EPO"
            and r["MultipleInNetworkTiers"] == "No"
            and r["HIOSProductId"] == pid[:10]
            and r["QHPNonQHPTypeId"] == "Both"
            and r["URLForSummaryofBenefitsCoverage"].endswith(
                "/sbc." + pid + "-01.en.2027.pdf"
            ),
            "Review CMS identifiers",
        )
        out[pid] = {
            "source": "CMS 2027 PUF",
            "state": st,
            "local_id": pid,
            "market_name": r["PlanMarketingName"],
            "network_id": r["NetworkId"],
            "network_name": net["NetworkName"],
            "network_url": net["NetworkURL"],
            "area": r["ServiceAreaId"],
            "counties": sorted(areas[st]),
        }
    for st in areas:
        p = root / "staging/broad-20261223/release" / st / "plans.parquet"
        inputs[str(p)] = digest(p)
        prior = db.execute(
            "select plan_id,county from read_parquet(?) where year=2027 and left(plan_id,5)=?",
            [str(p), STATES[st]],
        ).fetchall()
        require(
            sorted(prior)
            == sorted(
                (pid, c)
                for pid, x in out.items()
                if x["state"] == st
                for c in x["counties"]
            ),
            "Compare prior candidate",
        )
    nj = Path("build/discovery-nj/ids.json")
    inputs[str(nj)] = digest(nj)
    for pid, r in json.loads(nj.read_bytes())["plans"].items():
        if pid.startswith("37777NJ010"):
            require(
                r["issuer"] == "37777" and r["exchange"] == "Yes", "Check NJ HIOS alias"
            )
            out[pid] = {
                "source": "NJ HIOS crosswalk only",
                "state": "NJ",
                "local_id": r["local_id"],
                "market_name": r["name"],
                "network_id": "",
                "network_name": "",
                "network_url": "",
                "area": "",
                "counties": [],
            }
    return out


def valid_site(row, state, site):
    _, _, postal, city, street = site
    return any(
        a["state"] == state
        and a["zip"][:5] == postal
        and token(a["city"]) == token(city)
        and location(street) & location(a["address"] + " " + (a.get("address_2") or ""))
        for a in row["addresses"]
    )


def matches(src, state, sites, plans):
    hits = defaultdict(set)
    for row in ijson.items(src, "item"):
        npi = row.get("npi")
        if row.get("type") != "FACILITY" or npi not in sites:
            continue
        types = [t for t in row.get("facility_type", []) if "HOSPITAL" in t]
        if not types or not valid_site(row, state, sites[npi]):
            continue
        county = sites[npi][0]
        for p in row["plans"]:
            pid = p["plan_id"]
            if (
                pid not in plans
                or county not in plans[pid]["counties"]
                or 2027 not in p["years"]
            ):
                continue
            require(
                p["plan_id_type"] == "HIOS-PLAN-ID" and p["network_tier"] == TIERS,
                "Provider tier or identifier mismatch",
            )
            hits[npi, pid, county].add(
                (row["last_updated_on"], row["facility_name"], ", ".join(sorted(types)))
            )
    return hits


def review(root, db, state, plans, links, inputs):
    reports = root / "reports/national-discovery"
    facility = reports / "facility-directory-jqhgoes4"
    audit = facility / "audit.json"
    proof = reports / "hospital-counties-vsna9bvi/evidence.json"
    hospital = proof.parent / "matches.parquet"
    parquet = facility / (state + ".parquet")
    src = root / "raw/parity20" / ("clinicians-" + DIRECTORIES[state])
    for p in (proof, hospital, audit, parquet, src):
        if str(p) not in inputs:
            inputs[str(p)] = digest(p)
    prior = json.loads(audit.read_bytes())[state]
    require(
        inputs[str(hospital)] == json.loads(proof.read_bytes())["sha256"]
        and inputs[str(src)] == prior["sha256"]
        and inputs[str(parquet)] == prior["file"]
        and links["JSON_Providers_" + state + "IEX.json"]["url"] == prior["directory"],
        "Prior directory or location evidence changed",
    )
    sites = {}
    for npi, *site in db.execute(
        "select npi,county,ccn,postal,city,street from read_parquet(?) where state=?",
        [str(hospital), state],
    ).fetchall():
        require(npi not in sites, "Ambiguous hospital site")
        sites[npi] = site
    with src.open("rb") as f:
        hits = matches(f, state, sites, plans)
    codes = defaultdict(set)
    basket = defaultdict(set)
    for npi, pid, county, postal, day, tier, sha, code, flag in db.execute(
        "select npi,plan_id,county,postal,last_updated_on,tier,directory_sha,code,basket_unit from read_parquet(?)",
        [str(parquet)],
    ).fetchall():
        key = npi, pid, county
        require(
            tier == TIERS and sha == prior["sha256"] and code.startswith("MS-DRG-"),
            "Recheck source or code system",
        )
        if (
            key in hits
            and postal == sites[npi][2]
            and any(str(day) == x[0] for x in hits[key])
        ):
            codes[key].add(code)
            if flag:
                basket[key].add(code)
    rows = []
    for key, found in sorted(hits.items()):
        npi, pid, county = key
        _, ccn, postal, city, street = sites[npi]
        rows.append(
            {
                "state": state,
                "npi": npi,
                "plan_id": pid,
                "county": county,
                "ccn": ccn,
                "postal": postal,
                "city": city,
                "street": street,
                "facility_names": " | ".join(sorted({x[1] for x in found})),
                "hospital_types": " | ".join(sorted({x[2] for x in found})),
                "directory_dates": " ".join(sorted({x[0] for x in found})),
                "tier": TIERS,
                "prior_drg_count": len(codes[key]),
                "prior_basket_count": len(basket[key]),
            }
        )
    summary = {
        "directory_npis": len({k[0] for k in hits}),
        "ccns": len({r["ccn"] for r in rows}),
        "counties": len({k[2] for k in hits}),
        "hospital_plan_counties": len(hits),
        "pairs": len({k[1:] for k in hits}),
    }
    for label, units in [("prior", codes), ("prior_basket", basket)]:
        summary[label] = {
            "npis": len({k[0] for k, v in units.items() if v}),
            "pairs": len({k[1:] for k, v in units.items() if v}),
            "codes": len({(*k[1:], u) for k, v in units.items() for u in v}),
        }
    return rows, summary


def run(root, site, docs, out):
    inputs = {}
    links = {}
    for k in ("links.json", "links_extra.json"):
        p = docs / k
        inputs[str(p)] = digest(p)
        for r in json.loads(p.read_bytes()):
            require(
                r["url"].startswith(LINKS + "api/stream/ui/ifp/")
                and r["url"].endswith("/" + r["title"]),
                "Recheck issuer link",
            )
            links[r["title"]] = r
    summaries = {}
    rows = []
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "110MB", "max_temp_directory_size": "0GB"}
    ) as db:
        plans = catalogue(root, site, db, inputs)
        for state, h in PLANS.items():
            path = docs / ("JSON_PLANS_" + state + ".json")
            inputs[str(path)] = digest(path)
            require(inputs[str(path)] == h, "Review updated UHC plans")
            listing = carrier(json.loads(path.read_bytes()), state)
            require(
                set(listing)
                == {pid for pid, p in plans.items() if p["state"] == state},
                "Check provider and CMS plans",
            )
            for pid, p in listing.items():
                r = plans[pid]
                r.update(
                    plan_id=pid,
                    product=pid[:10],
                    year=2027,
                    tier=TIERS,
                    uhc_name=p["marketing_name"],
                    name_match=r["market_name"] == p["marketing_name"],
                    plan_updated=p["last_updated_on"],
                    summary_url=p["summary_url"],
                    plan_source=links[path.name]["url"],
                )
            if state in DIRECTORIES:
                found, summaries[state] = review(root, db, state, plans, links, inputs)
                rows.extend(found)
    counts = Counter((r["plan_id"], r["county"]) for r in rows)
    offers = [
        {
            "plan_id": pid,
            "county": c,
            "network_id": p["network_id"],
            "area": p["area"],
            "hospital_npis": counts[pid, c] if p["state"] in DIRECTORIES else "",
        }
        for pid, p in sorted(plans.items())
        for c in p["counties"]
    ]
    planrows = [
        {k: v for k, v in r.items() if k != "counties"}
        for _, r in sorted(plans.items())
    ]
    out.mkdir(parents=True, exist_ok=False)
    outputs = {}
    for name, data in [
        ("plans.csv", planrows),
        ("offerings.csv", offers),
        ("hospitals.csv", rows),
    ]:
        with (out / name).open("x", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(data[0]))
            w.writeheader()
            w.writerows(data)
        outputs[name] = {"sha256": digest(out / name), "rows": len(data)}
    manifest = {
        "checked": "2026-12-25",
        "issuer": "UnitedHealthcare",
        "index": LINKS + "IFP",
        "links": links,
        "puf": {
            k: f"https://download.cms.gov/marketplace-puf/2027/{k}-puf.zip" for k in PUF
        },
        "inputs": inputs,
        "outputs": outputs,
        "counts": summaries,
        "limits": "Only retained AL and NE December 15/16 hospital records checked. Page links now show later dates. Exact tier is an identifier. Price counts describe existing inpatient screening only. Exclude naming conflicts from benefits. No rate assignment. NJ HIOS only.",
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, sort_keys=True, indent=2) + "\n"
    )
    print(outputs, summaries, digest(out / "manifest.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/mnt/benefitpredict"))
    parser.add_argument("--site", type=Path, default=Path("site/us"))
    parser.add_argument("--docs", type=Path, default=Path("build/discovery-uhchosp"))
    parser.add_argument("--out", type=Path, required=True)
    run(**vars(parser.parse_args()))
