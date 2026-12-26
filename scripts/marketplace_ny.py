"""Audit NY adult and child-only rates, filing network keys and historical directories."""

import argparse
import csv
import json
import tempfile
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts import marketplace_pnds as pnds
from scripts.national_release import hashfile
from scripts.wa_storage import data_directory, reservation

FILINGS = Path("build/parity20/filings-2027.csv")
SITE = Path("site/us")
INDICATORS = {
    "nysoh medical network 1": 1,
    "nysoh medical network 2": 2,
    "nysoh medical network indicator 1": 1,
    "nysoh medical network indicator 3": 3,
    "nysoh medical indicator 1": 1,
    "nysoh_med1": 1,
    "commercial provider indicator": 0,
}


def cents(value):
    return int((Decimal(str(value)) * 100).to_integral_value(rounding=ROUND_HALF_UP))


def records(table, issuer, cms):
    if "Child-Only" not in table[1][16] or any(
        not table[1][69 + i].startswith(f"Region {i} - 2027 Rate") for i in range(1, 9)
    ):
        raise ValueError(f"Review exhibit layout for {issuer}")
    for r in table[2:]:
        if r[7] != "On" or not r[4].endswith("01"):
            continue
        pid = r[4][:14]
        rates = {
            str(i): cents(x)
            for i, x in enumerate(r[70:78], 1)
            if isinstance(x, (float, int)) and x > 0
        }
        if pid not in cms and not rates:
            continue
        if (
            r[3] != "Individual"
            or r[6] != cms[pid]["metal"]
            or len(r[4]) != 16
            or r[16].lower() not in ("yes", "no")
        ):
            raise ValueError(pid)
        if not rates:
            continue
        child = r[16].lower() == "yes"
        if not child and r[9] not in (26, 30):
            raise ValueError(pid)
        yield {
            "plan_id": pid,
            "issuer": issuer,
            "name": cms[pid]["name"],
            "submission": cms[pid]["submission"],
            "serff": r[2],
            "metal": r[6],
            "design": r[8],
            "child_only": child,
            "dependent_limit": None if child else int(r[9]),
            "pediatric_dental": r[12].lower(),
            "out_of_network": r[13].lower(),
            "pnds": r[19],
            "company_network": r[20],
            "indicator_label": r[21],
            "indicator": INDICATORS[r[21].lower()],
            "exhibit_monthly_cents": rates,
        }


def inventory(cache, cms):
    from scripts import national_ny as ny

    by_id = {}
    conflicts = []
    sources = {}
    for issuer, (slug, rate_sha, exhibit_sha, _) in ny.SOURCES.items():
        rate, exhibit = [
            cache / (slug + "_" + suffix)
            for suffix in ("ApprRatesTemplate", "FinalExhibits")
        ]
        for path, sha, (folder, _) in zip(
            (rate, exhibit), (rate_sha, exhibit_sha), ny.FILES[:2], strict=True
        ):
            if hashfile(path) != sha:
                raise ValueError(f"Changed source {path}")
            sources[path.name] = {
                "url": ny.BASE + folder + "/" + path.name,
                "sha256": sha,
            }
        prices = ny.rates(rate)
        with ZipFile(exhibit) as z:
            (name,) = [n for n in z.namelist() if "_IN_23_" in n]
            table = ny.sheet(z.read(name), "23")
        for rec in records(table, issuer, cms):
            pid = rec["plan_id"]
            if rec["child_only"] != (pid not in prices):
                raise ValueError(f"Check template coverage for {pid}")
            rec["approved_household_cents"] = prices.get(pid)
            if pid in by_id:
                if by_id[pid] != rec:
                    raise ValueError(f"Conflicting exhibit rows for {pid}")
                continue
            by_id[pid] = rec
            if not rec["child_only"]:
                if rec["exhibit_monthly_cents"].keys() != prices[pid].keys():
                    raise ValueError(pid)
                for area, price in rec["exhibit_monthly_cents"].items():
                    approved = prices[pid][area][0]
                    if price != approved:
                        conflicts.append(
                            {
                                "plan_id": pid,
                                "region": area,
                                "exhibit": price,
                                "approved": approved,
                                "issuer": issuer,
                            }
                        )
    review = {c["issuer"] for c in conflicts}
    for row in by_id.values():
        row["issuer_template_conflict"] = row["issuer"] in review
    return by_id, conflicts, sources


def benchmark(by_id):
    reference = json.loads((SITE / "premiums/NY2027.json").read_bytes())["counties"]
    seen = set()
    for f, (_, area, _) in json.loads((SITE / "data/NY.json").read_bytes()).items():
        silver = []
        for p in json.loads((SITE / f"data/NY27/{f}.json").read_bytes())["plans"]:
            rec = by_id[p["id"]]
            seen.add(p["id"])
            if (
                rec["child_only"]
                or p["rates"][area] != rec["approved_household_cents"][area]
            ):
                raise ValueError((p["id"], f))
            if p["metal"] == "Silver":
                silver.append((p["rates"][area][0], p["id"], rec["dependent_limit"]))
        annual = reference[f]["rates"][0][1]
        if annual % 12:
            raise ValueError(f)
        yield scenario(f, silver, annual // 12)
    if seen != {k for k, r in by_id.items() if not r["child_only"]}:
        raise ValueError("Adult catalog differs from filings")


def scenario(fips, silver, benchmark_cents):
    # Sensitivity test only. Dependent age does not establish benchmark eligibility.
    gross = sorted(silver)[1]
    limited = sorted(v for v in silver if v[2] == 26)[1]
    return {
        "county": fips,
        "benchmark": benchmark_cents,
        "all_second": gross[0],
        "all_id": gross[1],
        "limit26_second": limited[0],
        "limit26_id": limited[1],
        "limit26_delta": limited[0] - benchmark_cents,
    }


def directory(cache, out):
    db = duckdb.connect(
        config={"threads": 4, "memory_limit": "2GB", "temp_directory": str(out)}
    )
    receipts = []
    for kind in ("Ancillary", "Providers"):
        file = cache / (kind + ".parquet")
        receipt = json.loads(file.with_suffix(".json").read_bytes())
        if (
            receipt["archive"] != pnds.SHA
            or receipt["sha256"] != hashfile(file)
            or receipt["quarter"] != pnds.QUARTER
        ):
            raise ValueError("Review PNDS provenance")
        receipts.append(receipt)
        db.execute(
            """copy (with networks as (
          select distinct pnds, indicator::varchar indicator from read_json_auto(?,format='array')
          where indicator>0
        ) select pnds,indicator,county,count(distinct npi) as historical_npis
          from read_parquet(?) join networks using(pnds,indicator)
          where regexp_full_match(county,'36[0-9]{3}') group by all order by all)
          to ? (format parquet,compression zstd)""",
            [str(out / "plans.json"), str(file), str(out / (kind + ".parquet"))],
        )
    db.close()
    return receipts


def build(cache, root):
    with FILINGS.open() as f:
        rows = [
            r for r in csv.DictReader(f) if r["state"] == "NY" and r["year"] == "2027"
        ]
    cms = {r["hios_id"]: r for r in rows}
    if len(cms) != 304 or len(cms) != len(rows):
        raise ValueError("Review NY CMS filing universe")
    by_id, conflicts, sources = inventory(cache, cms)
    adult = [r for r in by_id.values() if not r["child_only"]]
    child = [r for r in by_id.values() if r["child_only"]]
    held = [cms[i] for i in sorted(cms.keys() - by_id.keys())]
    if len(adult) != 236 or len(child) != 61 or len(held) != 7:
        raise ValueError("Review changes in NY exchange coverage")
    examples = list(benchmark(by_id))
    summary = {
        "adult": len(adult),
        "child_only": len(child),
        "held": len(held),
        "child_regions": sum(len(r["exhibit_monthly_cents"]) for r in child),
        "child_issuer_review": sum(r["issuer_template_conflict"] for r in child),
        "adult_region_conflicts": Counter(x["issuer"] for x in conflicts),
        "counties": len(examples),
        "limit26_closer": sum(
            abs(r["limit26_delta"]) < abs(r["all_second"] - r["benchmark"])
            for r in examples
        ),
        "limit26_within_dollar": sum(abs(r["limit26_delta"]) <= 100 for r in examples),
    }
    out = Path(
        tempfile.mkdtemp(
            dir=data_directory(root / "staging/national-coverage"), prefix="ny2027-"
        )
    )
    for name, content in {
        "plans": list(by_id.values()),
        "held": held,
        "adult_conflicts": conflicts,
        "silver_sensitivity": examples,
    }.items():
        (out / f"{name}.json").write_text(
            json.dumps(content, sort_keys=True, indent=2) + "\n"
        )
    receipts = directory(root / "normalized/national-coverage/pnds" / pnds.SHA, out)
    audit = {
        "summary": summary,
        "cms_sha256": hashfile(FILINGS),
        "sources": sources,
        "historical_directory": receipts,
        "limitations": "Exhibit-only child rates have no household template or verified counties. Directory indicators reflect Q2 2026 only. The commercial indicator is excluded. Silver scenarios are diagnostic only.",
    }
    (out / "audit.json").write_text(json.dumps(audit, indent=2, sort_keys=True) + "\n")
    print(out, summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    with reservation(4_000_000_000) as root:
        build(args.cache, root)
