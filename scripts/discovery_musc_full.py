"""Private full Kershaw audit. Retain every product term except description text."""

import argparse
import csv
import gzip
import io
import json
import os
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.discovery_musc import BASKET, D
from scripts.discovery_musc import run as samples
from scripts.discovery_rates import digest, require

FULL_SHA = "9b3a272f78b8ab1d3350520afe969aead8635ee7f2a731ee91cbc8794d11dc60"
PRODUCT = ("bcbs", "blueessentials exchange")
MARKETS = {
    "blue": PRODUCT,
    "ambetter": ("absolute total care", "ambetter exchange"),
    "uhc": ("unitedhealthcare", "marketplace exchange"),
}
LOCAL = Path("build/discovery-sc-full")
FIELDS = [
    "description",
    "code|1",
    "code|1|type",
    "code|2",
    "code|2|type",
    "code|3",
    "code|3|type",
    "billing_class",
    "setting",
    "drug_unit_of_measurement",
    "drug_type_of_measurement",
    "modifiers",
    "standard_charge|gross",
    "standard_charge|discounted_cash",
    "payer_name",
    "plan_name",
    "standard_charge|negotiated_dollar",
    "standard_charge|negotiated_percentage",
    "standard_charge|negotiated_algorithm",
    "median_amount",
    "10th_percentile",
    "90th_percentile",
    "count",
    "standard_charge|methodology",
    "standard_charge|min",
    "standard_charge|max",
    "additional_generic_notes",
]


def usage(raw):
    if not raw:
        return "missing"
    if raw == "1 through 10":
        return "suppressed_positive"
    if re.fullmatch(r"\d+", raw):
        return "positive" if int(raw) > 0 else "zero"
    return "unknown"


def codes(row):
    result = set()
    for i in (1, 3, 5):
        n = row[i].strip().upper()
        family = row[i + 1].strip().upper()
        if not n:
            continue
        if family in {"HCPCS", "CPT"} and n.isdigit():
            family = "HCPCS"
        result.add((family, n))
    return result


def assessment(row):
    reasons = []
    if not re.fullmatch(r"[0-9]{5}", row[1]) or row[2] != "HCPCS":
        reasons.append("outside_numeric_hcpcs")
    if any(row[3:7]):
        reasons.append("secondary_code")
    if row[7] != "facility" or row[8] != "outpatient":
        reasons.append("outside_facility_outpatient")
    if row[9] or row[10]:
        reasons.append("drug_units")
    if row[11]:
        reasons.append("modifier")
    if row[17]:
        reasons.append("percentage")
    if row[18]:
        reasons.append("algorithm")
    if any(row[19:22]):
        reasons.append("reported_distribution")
    if row[23] != "fee schedule":
        reasons.append("other_method")
    if row[26]:
        reasons.append("notes")
    if usage(row[22]) in {"zero", "unknown"}:
        reasons.append("zero_or_unknown_use")
    if not all(re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", row[i]) for i in [16, 24, 25]):
        reasons.append("incomplete_dollar_or_bounds")
    elif not (
        1 <= Decimal(row[16]) <= 250000
        and Decimal(row[24]) <= Decimal(row[16]) <= Decimal(row[25])
    ):
        reasons.append("outside_bounds")
    return reasons


def matches(row, product=PRODUCT):
    return tuple(v.strip().casefold() for v in row[14:16]) == product


def rows_from(stream):
    reader = csv.reader(stream, strict=True)
    next(reader)
    header = next(reader)
    require(
        header[:8]
        == [
            "Kershaw Medical Center",
            "2026-04-01",
            "3.0.0",
            "Kershaw Medical Center",
            "1315 Roberts Street, Camden, SC 29020",
            "1487220307|1306416680",
            "HTL-0963",
            "true",
        ]
        and next(reader) == FIELDS,
        "Unexpected header",
    )
    while True:
        start = reader.line_num + 1
        row = next(reader, None)
        if row is None:
            break
        require(len(row) == len(FIELDS), f"Malformed record on line {start}")
        yield start, reader.line_num, row


def conflicts(row, related):
    types = set()
    for key in codes(row):
        peers = related[key]
        if len(peers) < 2:
            continue
        types.add("repeated_code")
        if len({p[16] for p in peers if p[16]}) > 1:
            types.add("multiple_dollars")
        if len({tuple(p[7:12]) for p in peers}) > 1:
            types.add("different_scope")
        if len({(p[17], p[18], p[23], p[26]) for p in peers}) > 1:
            types.add("different_conditions")
        if len({p[22] for p in peers}) > 1:
            types.add("different_usage")
        if all(p[1:] == row[1:] for p in peers):
            types.add("identical_terms")
    return sorted(types)


def source(path, site):
    require(
        path.stat().st_size == site["length"] and digest(path) == FULL_SHA,
        "Full-file revision",
    )
    offsets = {}
    with path.open("rb") as fh:
        for stem, start, end in site["ranges"]:
            fh.seek(start)
            require(
                fh.read(end - start + 1) == (D / (stem + ".bin")).read_bytes(),
                "Range disagreement",
            )
        fh.seek(0)
        n = 0
        last = 0
        for stem, start, _ in sorted(site["ranges"], key=lambda x: x[1]):
            n += fh.read(start - last).count(b"\n")
            last = start
            offsets[stem] = n
    return offsets


def scan(path, product=PRODUCT):
    selected = []
    index = defaultdict(list)
    labels = Counter()
    n = 0
    with path.open(encoding="utf-8-sig", newline="") as f:
        for start, end, row in rows_from(f):
            n += 1
            if (
                product == PRODUCT
                and ("blue" in row[15].lower() or "bcbs" in row[14].lower())
            ) or matches(row, product):
                labels[(row[14], row[15])] += 1
            if not matches(row, product):
                continue
            row[0] = ""
            selected.append((start, end, row))
            for pair in codes(row):
                index[pair].append(row)
    return n, selected, index, labels


def report(rows, index, basket, baseline, offsets):
    usage_counts = Counter()
    holds = Counter()
    collisions = Counter()
    methods = Counter()
    kept = []
    audit = []
    reconciled = {}
    for start, end, r in rows:
        reasons = assessment(r)
        collision = conflicts(r, index)
        use = usage(r[22])
        usage_counts[use] += 1
        holds.update(reasons)
        collisions.update(collision)
        methods[r[2], r[7], r[8], r[11], r[23], use] += 1
        key = r[1]
        hit = r[2] == "HCPCS" and key in basket
        status = "held" if reasons or collision else "observed_" + use
        audit.append(
            [
                start,
                end,
                use,
                status,
                hit,
                ",".join(reasons),
                ",".join(collision),
                *r[1:],
            ]
        )
        if not reasons and not collision:
            kept.append([key, start, end, int(Decimal(r[16]) * 100), use, hit])
        if key in baseline:
            stem, local_line, value = baseline[key]
            if start == offsets[stem] + local_line:
                require(
                    r[2] == "HCPCS" and Decimal(r[16]) * 100 == value,
                    "Sample amount changed",
                )
                reconciled[key] = [start, status, reasons, collision]
    require(reconciled.keys() == baseline.keys(), "Incomplete sample reconciliation")
    stats = {
        "usage_all": usage_counts,
        "exclusion_reasons": holds,
        "conflict_flags": collisions,
        "groups_fields": [
            "family",
            "class",
            "setting",
            "modifiers",
            "method",
            "usage",
            "rows",
        ],
        "groups": [[*k, n] for k, n in sorted(methods.items())],
        "sample_reconciliation": reconciled,
        "observed_usage": Counter(r[4] for r in kept),
        "observed": len(kept),
        "basket_codes": sorted(r[0] for r in kept if r[-1]),
    }
    return stats, audit, kept


def packed(dest, fields, records):
    with (
        dest.open("xb") as raw,
        gzip.GzipFile(
            filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=6
        ) as gz,
        io.TextIOWrapper(gz, encoding="utf-8", newline="") as f,
    ):
        w = csv.writer(f)
        w.writerow(fields)
        w.writerows(records)
    require(dest.stat().st_size < 3_500_000, "Recheck output size")
    return digest(dest)


def label_summary(path):
    require(digest(path) == FULL_SHA, "Wrong source")
    counts = Counter()
    exact = Counter()
    with path.open(encoding="utf-8-sig", newline="") as f:
        for _, _, r in rows_from(f):
            exact[tuple(r[14:16])] += 1
            label = tuple(v.strip().casefold() for v in r[14:16])
            counts[(*label, r[2], r[7], r[8], r[23], usage(r[22]))] += 1
    return {
        "source_sha256": FULL_SHA,
        "records": sum(counts.values()),
        "raw_labels": [[*k, n] for k, n in sorted(exact.items())],
        "columns": [
            "payer_folded",
            "plan_folded",
            "code_type",
            "billing_class",
            "setting",
            "method",
            "usage",
            "rows",
        ],
        "groups": [[*k, n] for k, n in sorted(counts.items())],
        "limits": "Raw row counts only, including blank payer/plan and conditional records. No issuer assignment, rate, or participation claim.",
    }


def run(path, out, market="blue"):
    require(
        out.resolve().parent == Path("build").resolve()
        and out.name.startswith("discovery-sc-full"),
        "Private build output only",
    )
    context = samples()
    site = context["locations"]["kershaw"]
    offsets = source(path, site)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "40MB", "temp_directory": ""}
    ) as db:
        basket = {r[0] for r in db.execute(f"select code from '{BASKET}'").fetchall()}
    n, rows, index, labels = scan(path, MARKETS[market])
    stats, audit, kept = report(
        rows, index, basket, site["observations"] if market == "blue" else {}, offsets
    )
    out.mkdir(mode=0o700, exist_ok=False)
    paths = {
        "audit.csv.gz": packed(
            out / "audit.csv.gz",
            [
                "line_start",
                "line_end",
                "usage",
                "status",
                "basket",
                "exclusion_reasons",
                "conflict_flags",
                *FIELDS[1:],
            ],
            audit,
        ),
        "observed.csv.gz": packed(
            out / "observed.csv.gz",
            ["code", "line_start", "line_end", "cents", "usage", "basket"],
            kept,
        ),
    }
    stats.update(
        checked="2026-12-25",
        source=site["url"],
        source_sha256=FULL_SHA,
        bytes=site["length"],
        sample_etag=site["etag"],
        sample_pin=context["source_pin"],
        prior_pin=context["prior_pin"],
        basket_sha=context["basket_sha"],
        scope="April 1, 2026 Kershaw Medical Center facility outpatient numeric HCPCS with one unmodified BCBS BlueEssentials Exchange fee schedule across the full disclosure. Missing use is unknown utilization. No clinician components, claim-level NPI, contract expiry, site-specific directory proof, total charge or 2027 confirmation.",
        county="45055",
        ccn="420048",
        identity=context["kershaw"],
        enrollment=context["enrollment"],
        system=context["system"],
        plans=context["plans"] if market == "blue" else {},
        records=n,
        selected=len(rows),
        labels=[[a, b, n] for (a, b), n in sorted(labels.items())],
        files=paths,
        direct_added=0,
    )
    if market != "blue":
        stats["payer_plan"] = MARKETS[market]
        stats["scope"] = (
            "April 1, 2026 Kershaw Medical Center. Exact case-folded payer and plan only. Screen for unique unmodified numeric HCPCS outpatient facility fee schedules. Hold all inpatient rows, conditional rows and zero-use records. No transfer from a commercial, Medicare or Medicaid label. Missing usage is not performance evidence. No 2027 plan, contract duration, site-specific participation, billing NPI per row or total episode confirmation."
        )
        stats["drg_fee_counterpart_usage"] = Counter(
            usage(s[22])
            for _, _, r in rows
            if r[2] == "MS-DRG" and r[23] == "fee schedule"
            for s in index[(r[2], r[1])]
            if s is not r
        )
    m = out / "manifest.json"
    m.write_text(json.dumps(stats, sort_keys=True, indent=2) + "\n")
    print(
        digest(m),
        n,
        len(rows),
        len(kept),
        len(stats["basket_codes"]),
        stats["usage_all"],
        stats["observed_usage"],
    )


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("out", nargs="?", type=Path, default=LOCAL)
    cli.add_argument("--labels-only", action="store_true")
    cli.add_argument("--market", choices=MARKETS, default="blue")
    args = cli.parse_args()
    if args.labels_only:
        print(json.dumps(label_summary(args.source), sort_keys=True, indent=2))
    else:
        run(args.source, args.out, args.market)
