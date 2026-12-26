"""Additive 2027 county supplement. Caller holds wa_storage.reservation."""

import gzip
import hashlib
import json
import re
import sqlite3
import tempfile
from collections import defaultdict
from contextlib import closing
from pathlib import Path

import duckdb

from scripts.national_catalog import encode
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_scan import Scan
from scripts.wa_storage import ROOT, data_directory, reservation

STAGE = ROOT / "staging/national-coverage"
REVIEW = STAGE / "review-2x9q203f/inventory.sqlite"
BROAD = ROOT / "staging/broad-20261223"
RECEIPTS = Path("/home/timothycrosley/Projects/benefitpredict/build/broad23")
BUNDLE = "7a76eb3e1b14a81be2586305d2f21ef875715398b6f675632d3492bf30c5db65"
AGES = ["0-14", *map(str, range(15, 64)), "64+"]
# Listings, unique plans, counties, standard benefits and full premium schedules.
EXPECTED = {
    "CT": (176, 22, 8, 128, 0),
    "IL": (2126, 215, 102, 647, 0),
    "KY": (4056, 36, 120, 4056, 0),
    "MA": (84, 12, 11, 70, 0),
    "MN": (2640, 193, 87, 1470, 0),
    "NM": (812, 28, 33, 416, 812),
    "PA": (36, 36, 1, 36, 36),
    "VA": (4837, 70, 133, 2361, 0),
}
SOURCES = {
    "CT": "Access Health CT and federal rate filings",
    "IL": "Illinois rate filings and issuer service areas",
    "KY": "Kentucky Health Benefit Exchange service area maps and rate filings",
    "MA": "Massachusetts Health Connector plan and benefit templates",
    "MN": "MNsure individual provider networks",
    "NM": "New Mexico Office of Superintendent of Insurance individual premium workbook",
    "PA": "Pennsylvania Insurance Department approved individual rate filings",
    "VA": "Virginia State Corporation Commission filings and issuer records",
}
PREMIUM = {
    "NM": (
        "individual-6olg4gv3",
        "1cef10cde89692a3d6b3715e1f0b3a00b1b8f3031d8facf76678b34d4d7ae5eb",
    ),
    "PA": (
        "pa-combined-8paabn75",
        "d3ce45c44ea14a13dab7bd3cd5a6ba72f1a7d1f337c946ea9383325259c014ff",
    ),
}


def verified(file, sha):
    require(hashfile(file) == sha, f"Changed input {file.name}")
    return file


def baseline(db, state, bundle, catalog):
    """Compare public Parquet keys to the signed-off browser catalog."""
    entry = bundle["states"][state]
    public = BROAD / "public" / state
    index = json.loads(verified(public / "index.json", entry["sha256"]).read_bytes())
    verified(public / "plans.json.gz", index["tables"]["plans"][1])
    row, sha = json.loads((RECEIPTS / "audit" / state).read_bytes())
    require(row == entry, "Publication audit disagreement")
    snapshot = json.loads(verified(public / "snapshot.json", sha).read_bytes())
    digest = snapshot["sha256"]["plans.parquet"]
    plans = verified(BROAD / "release" / state / "plans.parquet", digest)
    rows = db.execute(
        "select county,plan_id from read_parquet(?) where year=2027", [str(plans)]
    ).fetchall()
    web_sha = catalog["states"][state]["sha256"]["catalog.json.gz"]
    path = ROOT / "staging" / entry["catalog"].removeprefix("releases/")
    web = json.loads(gzip.decompress(verified(path, web_sha).read_bytes()))
    require(web["state"] == state and web["base_year"] == 2026, "Catalog year or state")
    old = []
    for county in web["counties"]:
        key = f"{state}27/{county}"
        if key in web["catalogs"]:
            group = web["catalogs"][key]
            require(group["year"] == 2027, "Unexpected supplemental catalog")
            old.extend((county, plan["id"]) for plan in group["plans"])
    require(sorted(old) == sorted(rows), "Public web and library differ")
    return (
        set(old),
        set(web["counties"]),
        {
            "catalog_sha256": web_sha,
            "plans_sha256": digest,
            "prior_2027_listings": len(rows),
        },
    )


def schedule(records, source_sha):
    ordered = sorted(records, key=lambda r: AGES.index(r[0]))
    require([r[0] for r in ordered] == AGES, "Incomplete or repeated age band")
    area = ordered[0][3]
    require(
        area
        and all(
            type(n) is int
            and type(t) is int
            and 0 < n <= t
            and a == area
            and s == source_sha
            for _, n, t, a, s in ordered
        ),
        "Mixed premium scope or invalid amount",
    )
    return {
        "area": area,
        "age_bands": AGES,
        "monthly_cents": [r[1] for r in ordered],
        "tobacco_monthly_cents": [r[2] for r in ordered],
        "source_sha": source_sha,
        "scope": "2027 monthly individual premium before savings. Confirm address, tobacco rules and eligibility with the marketplace.",
    }


def premiums(db, state):
    result = defaultdict(list)
    if state in PREMIUM:
        folder, sha = PREMIUM[state]
        f = verified(STAGE / folder / state / "individual.parquet", sha)
        for county, plan, *r in db.execute(
            """select county,plan_id,age_band,monthly_cents,tobacco_monthly_cents,area,source_sha
            from read_parquet(?) where state=? and year=2027 and (state='NM' or county='42099')""",
            [str(f), state],
        ).fetchall():
            result[county, plan].append(r)
    return result


PROJECTION = """select s.state,county,plan,issuer,carrier,s.name,metal,prior,zip_status,sha,submission,
               formulary,standard_benefits,premium_ready,terms,l.source_sha
        from official_supply s join offering using(state,county,plan)
        left join official_benefit using(plan)
        left join premium_library l using(state,county,plan)"""
SUPPLY_SHA = "a56f1a2915bd9183355c76bd3d2e789b876282652e16222f648f21787fe2fabb"


def summary(terms, plan):
    """Display base terms only. Keep all conditional variants separately."""
    if not terms:
        return []
    if isinstance(terms, list):
        base = [v for v in terms if v["id"] == plan + "-01"]
        require(
            len(base) == 1 and all(v["id"].startswith(plan + "-") for v in terms),
            "Variant mismatch",
        )
        terms = base[0]
    if (
        "contract" in terms
        and terms.get("plan") == plan
        and re.fullmatch("[A-Z0-9]{4}", terms["contract"])
    ):
        # Anthem uses four-character contract codes rather than HIOS variants.
        require(plan.startswith(("36239KY", "88380VA")), "Unexpected issuer contract")
    elif "contract" in terms:
        require(terms["contract"] == plan + "-01", "Contract mismatch")
    for key in ("plan", "plan_id", "id", "design_id"):
        if key in terms:
            require(terms[key] in (plan, plan + "-01"), "Benefit identity mismatch")
    d = terms.get("design", terms)
    result = [
        [
            "Scope",
            (
                "Partial in-network benefits. Listed office copays before the deductible are exempt from it."
                if "deductible_usd" in d
                else terms.get("scope")
            )
            or "Standard base plan only. Check eligibility, limits and reduced cost-sharing variants.",
        ]
    ]

    def amount(label, value, scale=1):
        if value is not None:
            result.append([label, f"${value / scale:,.2f}"])

    b = d.get("benefits", {})
    if "deductible_usd" in d:
        for key, label in (
            ("deductible_usd", "Deductible"),
            ("out_of_pocket_maximum_usd", "Out-of-pocket limit"),
        ):
            for who, value in d[key].items():
                amount(f"{label} ({who})", value)
        for k in ("copays_usd", "after_deductible_copays_usd"):
            for service, price in d.get(k, {}).items():
                amount(
                    service.replace("_", " ").capitalize()
                    + (
                        " after deductible"
                        if k.startswith("after")
                        else " before deductible"
                    ),
                    price,
                )
    elif isinstance(d.get("deductible"), list):
        for k, label in (
            ("deductible", "Deductible"),
            ("maximum", "Out-of-pocket limit"),
        ):
            for who, value in zip(("individual", "family"), d[k], strict=True):
                amount(f"{label} ({who})", value)
        result.append(["Cost basis", d["cost_basis"]])
        for name, r in d.get("medical", {}).items():
            result.append(
                [
                    name.replace("_", " ").capitalize(),
                    " · ".join(
                        str(r[k]) for k in ("in_network", "limitations") if r.get(k)
                    ),
                ]
            )
    elif "services" in b:
        for key, label in (
            ("deductible_cents", "Deductible"),
            ("oop_cents", "Out-of-pocket limit"),
            ("separate_drug_deductible_cents", "Drug deductible"),
        ):
            if b.get(key):
                for who, value in zip(("individual", "family"), b[key], strict=True):
                    amount(f"{label} ({who})", value, 100)
        for key in ("before_deductible", "cost_basis", "referral", "drug_limitations"):
            if b.get(key):
                result.append([key.replace("_", " ").capitalize(), str(b[key])])
        for name, r in b["services"].items():
            text = " · ".join(
                f"{k.replace('_', ' ')} {v}" for k, v in r.items() if k != "page" and v
            )
            result.append([name.replace("_", " ").capitalize(), text])
    elif isinstance(d.get("deductible"), dict):
        for key, label in (
            ("deductible", "Deductible"),
            ("out_of_pocket", "Out-of-pocket limit"),
        ):
            for who in ("individual", "family"):
                amount(f"{label} ({who})", d[key][who + "_usd"])
        rx = d["rx_deductible"]
        if isinstance(rx, dict):
            for who in ("individual", "family"):
                amount(f"Drug deductible ({who})", rx[who + "_usd"])
        else:
            result.append(["Drug deductible", str(rx)])
        result.extend([k, str(v)] for k, v in d["terms"].items())
    elif d.get("currency") == "USD":
        for k, label in (
            ("deductible", "Deductible"),
            ("deductible_family", "Family deductible"),
            ("oop", "Out-of-pocket limit"),
            ("oop_family", "Family out-of-pocket limit"),
        ):
            amount(label, d[k])
        if d.get("visit_pool"):
            pool = d["visit_pool"]
            result.append(
                [
                    "Shared visits",
                    f"{pool['annual_shared_free_visits']} qualifying visits across "
                    + ", ".join(pool["shared_services"]).replace("_", " ")
                    + ". "
                    + pool["limitations"],
                ]
            )
        elif d.get("free_primary_visits"):
            result.append(["No-charge primary visits", str(d["free_primary_visits"])])
        amount("Primary care after four qualifying visits", d["primary_after_four"])
        for key in ("emergency", "inpatient", "imaging", "lab", "outpatient"):
            value = d.get(key + "_pct")
            if value is not None:
                result.append([key.capitalize() + " coinsurance", f"{value}%"])
    else:
        for key, label in (("ded", "Deductible"), ("max", "Out-of-pocket limit")):
            amount(label, d[key][0])
            if len(d[key]) > 1:
                amount("Separate drug " + label.lower(), d[key][1])
            family = d.get("family", {}).get(key)
            if family:
                amount("Family " + label.lower(), family[0][1])
        result.extend([k, str(v)] for k, v in b.items() if v is not None)
    return result


def listings(con, state, old, counties, rates, scan):
    groups = defaultdict(list)
    seen = set()
    cursor = con.execute(PROJECTION + " where state=? order by county,plan", [state])
    urls = dict(
        con.execute(
            """select sha,min(url) from source where sha in
                (select sha from official_supply where state=?) group by sha""",
            [state],
        )
    )
    for (
        _,
        county,
        pid,
        issuer,
        carrier,
        title,
        metal,
        scope,
        zips,
        sha,
        submission,
        formulary,
        has_terms,
        ready,
        raw,
        rate_sha,
    ) in cursor:
        key = (county, pid)
        require(
            county in counties and key not in old and key not in seen,
            "Conflicting county listing",
        )
        seen.add(key)
        require(
            re.fullmatch(r"[0-9]{5}" + state + r"[0-9]{7}", pid)
            and pid[:5] == issuer
            and re.fullmatch("[0-9a-f]{64}", sha)
            and all([scope, zips, carrier, title, metal]),
            "Incomplete identity",
        )
        terms = (
            json.loads(
                raw.replace('"MRI or CT scan"', '"MRI or computed tomography"').replace(
                    "120 day(s) per calendar year of skilled nursing facility care.",
                    "Care at a skilled nursing facility is limited to 120 days each calendar year.",
                )
            )
            if raw
            else None
        )
        require(
            bool(terms) == has_terms
            and ready == (key in rates)
            and (not ready or rate_sha == sha),
            "Missing evidence",
        )
        if state == "PA":
            # Embedded pricing from plan designs is not scoped to the county.
            terms.pop("rates", None)
        item = {
            "plan_id": pid,
            "issuer": issuer,
            "carrier": carrier,
            "name": title,
            "metal": metal,
            "availability": scope,
            "zip_status": zips,
            "source": SOURCES[state],
            "source_sha": sha,
            "source_url": urls.get(sha)
            or (
                terms["links"]["County rates"]
                if state == "PA"
                else "https://khbe.ky.gov/Plans/Pages/New_Plan_Year_Health_Insurance_Companies.aspx"
                if state == "KY"
                else None
            ),
            "submission": submission,
            "formulary": formulary,
            "benefits": terms,
            "benefit_summary": summary(terms, pid),
            "premium": schedule(rates.pop(key), sha) if ready else None,
        }
        require(
            not re.search(rb"/(?:mnt|home|tmp)/|X-Amz-|access_token=", encode(item)),
            "Private source",
        )
        scan.walk(item)
        groups[county].append(item)
    # PA includes all 28 existing Perry listings, which stay in production.
    require(set(rates).issubset(old), "Orphan premiums")
    return groups


def export(db, out, state, groups, files):
    rows = []
    counts = {}
    n = m = 0
    for county, plans in groups.items():
        doc = {"state": state, "year": 2027, "county": county, "plans": plans}
        path = f"{state}/{county}.json.gz"
        f = out / path
        body = gzip.compress(encode(doc), compresslevel=6, mtime=0)
        f.write_bytes(body)
        require(json.loads(gzip.decompress(f.read_bytes())) == doc, "Browser mismatch")
        files[path] = hashfile(f)
        counts[county] = {
            "path": path,
            "sha256": files[path],
            "bytes": len(body),
            "rows": len(plans),
        }
        for p in plans:
            n += bool(p["benefits"])
            m += bool(p["premium"])
            rows.append(
                (
                    state,
                    2027,
                    county,
                    p["plan_id"],
                    p["carrier"],
                    p["name"],
                    p["metal"],
                    encode(p).decode(),
                )
            )
    total = len({r[3] for r in rows})
    require(
        (len(rows), total, len(groups), n, m) == EXPECTED[state],
        f"Review changed for {state}",
    )
    path = f"{state}/listings.parquet"
    db.execute(
        """create or replace temp table additions as select unnest(?::varchar[]) as state,
        unnest(?::integer[]) as year, unnest(?::varchar[]) as county, unnest(?::varchar[]) as plan_id,
        unnest(?::varchar[]) as carrier, unnest(?::varchar[]) as name, unnest(?::varchar[]) as metal,
        unnest(?::varchar[]) as plan_json""",
        [list(c) for c in zip(*rows, strict=True)],
    )
    db.execute(
        "copy additions to ? (format parquet, compression zstd)", [str(out / path)]
    )
    require(
        db.execute(
            "from read_parquet(?) order by county,plan_id", [str(out / path)]
        ).fetchall()
        == rows,
        "Parquet mismatch",
    )
    db.execute("drop table additions")
    files[path] = hashfile(out / path)
    return {
        "listings": len(rows),
        "plans": total,
        "benefits": n,
        "premiums": m,
        "counties": counts,
        "parquet": path,
    }


def build(out: Path):
    data_directory(out)
    require(not any(out.iterdir()), "Create a new supplement")
    bundle = json.loads(verified(RECEIPTS / "r2/bundle.json", BUNDLE).read_bytes())
    index = ROOT / "staging" / bundle["catalog"].removeprefix("releases/")
    catalog = json.loads(verified(index, bundle["catalog_sha256"]).read_bytes())
    scan = Scan(
        set(json.loads(Path("build/hf-wa/deny.json").read_bytes())) - {"gold", "lab"}
    )
    result = {
        "year": 2027,
        "bundle": BUNDLE,
        "catalog_sha256": bundle["catalog_sha256"],
        "states": {},
        "files": {},
        "baseline": {},
        "review": REVIEW.parent.name,
        "supply_sha256": SUPPLY_SHA,
    }
    with (
        closing(
            sqlite3.connect(REVIEW.as_uri() + "?mode=ro&immutable=1", uri=True)
        ) as con,
        duckdb.connect(
            config={
                "threads": 1,
                "max_temp_directory_size": "0GB",
                "memory_limit": "400MB",
            }
        ) as db,
    ):
        con.execute("pragma temp_store=memory")
        require(
            {r[0] for r in con.execute("select distinct state from official_supply")}
            == set(EXPECTED),
            "Supply drift",
        )
        h = hashlib.sha256()
        for row in con.execute(PROJECTION + " order by state,county,plan"):
            h.update(encode(row))
        require(
            h.hexdigest() == SUPPLY_SHA, "Official offering or benefit details changed"
        )
        for state in EXPECTED:
            old, counties, proof = baseline(db, state, bundle, catalog)
            data_directory(out / state)
            groups = listings(con, state, old, counties, premiums(db, state), scan)
            result["states"][state] = export(db, out, state, groups, result["files"])
            proof["new_plan_ids"] = len(
                {p["plan_id"] for plans in groups.values() for p in plans}
                - {pid for _, pid in old}
            )
            result["baseline"][state] = proof
    (out / "manifest.json").write_bytes(encode(result))
    return result


if __name__ == "__main__":
    with reservation(150_000_000):
        path = Path(tempfile.mkdtemp(dir=STAGE, prefix="additive-catalog-"))
        print(path, flush=True)
        manifest = build(path)
        print(hashfile(path / "manifest.json"), len(manifest["files"]))
