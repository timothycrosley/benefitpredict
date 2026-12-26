"""Cross-check 2027 Illinois initial filings against URR factors, offline only."""

import argparse
import json
import tempfile
from collections import defaultdict
from pathlib import Path

import duckdb

from scripts.marketplace_illinois import ISSUERS, digest
from scripts.marketplace_illinois_bcbs import INPUTS
from scripts.marketplace_kentucky import RAW, SOURCE, model, urr
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def compare(prior):
    for f, h in INPUTS.items():
        require(digest(prior / f) == h, "Illinois initial filing inputs")
    plans = urr("IL", 2027)
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db:
        schedules = db.execute(
            """select hios_id, area, monthly_cents, source_id from read_parquet(?) where age_band='21' and basis='initial_filing' order by 1,2""",
            [str(prior / "initial_rates.parquet")],
        ).fetchall()
    require({r[0] for r in schedules} == plans.keys(), "URR plan universe")
    index = defaultdict(dict)
    errors = defaultdict(list)
    for pid, area, initial, source in schedules:
        plan = plans[pid]
        issuer = ISSUERS[source[:4]]
        cents = model(plan, area)
        errors[issuer].append(cents - initial)
        index[issuer, plan["metal"], area][pid] = cents
    leads = []
    for r in json.loads((prior / "references.json").read_bytes()):
        if r["page"] == 18 or r["exact_ids"]:
            continue
        options = index[r["issuer"], r["metal"], r["area"]]
        diffs = {pid: v - r["monthly_cents"] for pid, v in options.items()}
        leads.append(
            dict(
                r,
                modeled_errors_cents=diffs,
                within_one_cent=[k for k, v in diffs.items() if abs(v) <= 1],
                plan_verified=False,
            )
        )
    summary = {
        issuer: {
            "schedules": len(values),
            "within_two_cents": sum(abs(x) <= 2 for x in values),
            "max_absolute_difference_cents": max(map(abs, values)),
        }
        for issuer, values in errors.items()
    }
    return {
        "prior": str(prior),
        "prior_inputs": INPUTS,
        "urr": SOURCE[RAW / "urr2027.zip"],
        "initial_comparison": summary,
        "unresolved_minima": leads,
        "scope": "Modeled age-21 gross minus source cents. Excludes page 18 tax-credit benchmarks. No offerings or final rates inferred.",
    }


def run(prior):
    report = compare(prior)
    with reservation(2000000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="il-urr-", dir=data_directory(root / "staging/national-coverage")
            )
        )
        (out / "audit.json").write_text(
            json.dumps(report, sort_keys=True, indent=2) + "\n"
        )
        print(report["initial_comparison"], out)
        print([r["within_one_cent"] for r in report["unresolved_minima"]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("prior", type=Path)
    run(parser.parse_args().prior)
