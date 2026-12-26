"""Audit preliminary CMS Plan Finder premiums for specific missing SBE catalogs.

Offline only. Keep the raw archive on the verified data volume. The output is
an evidence table, never a listing, eligibility decision or approved premium.
"""

import argparse
import csv
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from zipfile import ZipFile

URL = "https://downloads.cms.gov/files/2026-10-20-synthesis.zip"
SOURCE = "https://www.cms.gov/marketplace/resources/data/healthcaregov-plan-finder-data"
SHA = "6852b4888639f26b078af712da05c22c9527eddc25dfe416fa5fbb13d1925887"
STATES = {"IL", "KY", "VA", "ME", "MA", "MN", "NM", "CT"}
CONTROL_ISSUERS = {"17970NJ", "15983PA", "45142NV"}
AGES = ["0-14", *map(str, range(15, 64)), "64 and over"]
DATES = ["2027-01-01", "2027-12-31"]
PREFIX = "RBIS.INSURANCE_PLAN_BASE_RATE_FILE"
KEYS = [
    "state",
    "hios_id",
    "area",
    "age_band",
    "monthly_cents",
    "tobacco_monthly_cents",
    "tobacco_rule",
    "source",
]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(p):
    with p.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def member(rb, name):
    info = rb.getinfo(name)
    require(info.file_size < 60_000_000, "Unexpected member size")
    # Read just one compressed shard at a time. Its rows stream into the filter.
    with ZipFile(io.BytesIO(rb.read(info))) as sub:
        (item,) = sub.infolist()
        require(
            item.filename == name[:-4] + ".dat" and item.file_size < 500_000_000,
            "Unexpected table",
        )
        with sub.open(item) as f:
            yield from f


def select_plans(rb, filings, *, states=STATES, controls=CONTROL_ISSUERS):
    with filings.open(encoding="utf-8-sig") as f:
        filed = {r["hios_id"] for r in csv.DictReader(f) if r["year"] == "2027"}
    (planfile,) = [
        n for n in rb.namelist() if re.fullmatch(r"RBIS\.INSURANCE_PLAN_\d+\.zip", n)
    ]
    rows = member(rb, planfile)
    fields = next(rows).decode().strip().split("|")
    require(
        len(fields) == 37
        and fields[12] == r"QHP\Non QHP"
        and fields[36] == "Plan Published Indicator",
        "Plan schema",
    )
    selected = {}
    holds = Counter()
    for raw in rows:
        if (
            raw[5:7].decode("ascii") not in states
            and raw[:7].decode("ascii") not in controls
        ):
            continue
        x = raw.decode("utf-8").rstrip("\r\n").split("|")
        require(len(x) == len(fields), "Plan record width")
        pid = x[0]
        if (
            x[3:5] != ["Individual", "No"]
            or x[12] not in ("Both", "On the Exchange")
            or x[24:26] != DATES
        ):
            continue
        if pid.startswith("33653ME"):
            holds["withdrawn CHO"] += 1
        elif pid not in filed:
            holds["not in exchange filings"] += 1
        elif x[36] != "Yes" or x[32] not in (
            "Published",
            "Issuer Validated",
            "System Validated",
        ):
            holds["unpublished or rejected"] += 1
        else:
            require(
                pid not in selected and re.fullmatch(r"\d{5}[A-Z]{2}\d{7}", pid),
                "Plan identity",
            )
            selected[pid] = dict(zip(fields, x))
    return selected, holds


def cents(s):
    require(re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", s), "Malformed rate")
    whole, _, frac = s.partition(".")
    return int(whole) * 100 + int(frac.ljust(2, "0"))


def parse(line):
    x = line.decode("ascii").rstrip("\r\n").split("|")
    require(
        len(x) == 17 and x[0][:5] == x[15] and x[-1] == "Individual", "Rate identity"
    )
    require(x[1:3] == DATES and not any(x[8:15]), "Date or family rate")
    m = re.fullmatch(r"Rating Area ([1-9]\d*)", x[5])
    require(m and x[3] in AGES, "Rating area or age")
    require(
        x[4] in ("No Preference", "Tobacco User/Non-Tobacco User"),
        "Unknown tobacco rule",
    )
    base = cents(x[6])
    tobacco = cents(x[7]) if x[7] else None
    require(base > 0 and (tobacco is None or tobacco >= base), "Zero or inverted rate")
    require(
        (tobacco is not None) == (x[4] == "Tobacco User/Non-Tobacco User"),
        "Tobacco field mismatch",
    )
    return (x[0], m[1], x[3]), (base, tobacco, x[4])


def scan(rb, plans, *, on_reject=None):
    (control,) = [n for n in rb.namelist() if n.startswith("RBIS.control.")]
    meta = csv.DictReader(io.StringIO(rb.read(control).decode()), delimiter="\t")
    expected = {
        r["Filename"][:-4] + ".zip": int(r["Records"])
        for r in meta
        if r["Filename"].startswith(PREFIX)
    }
    require(
        set(expected) == {n for n in rb.namelist() if n.startswith(PREFIX)}
        and expected,
        "Shard list",
    )
    wanted = {p.encode() for p in plans}
    data = {}
    duplicate = Counter()
    held = Counter()
    bad = set()
    shards = {}
    for fn in sorted(expected, key=lambda n: rb.getinfo(n).header_offset):
        records = member(rb, fn)
        header = next(records).decode().strip().split("|")
        require(
            header[:8]
            == [
                "Plan ID",
                "Rate Effective Date",
                "Rate Expiration Date",
                "Age",
                "Tobacco",
                "Rating Area ID",
                "Individual Rate",
                "Individual Tobacco Rate",
            ]
            and header[15:] == ["HIOS Issuer ID", "Market Coverage"],
            "Rate schema",
        )
        n = 0
        for n, line in enumerate(records, 1):
            if line[:14] not in wanted:
                continue
            pid = line[:14].decode()
            try:
                key, val = parse(line)
            except ValueError as e:
                if on_reject is not None:
                    on_reject(header, line, fn, n + 1)
                bad.add(pid)
                held[(pid, str(e))] += 1
                continue
            if key in data:
                if data[key][:3] != val:
                    bad.add(pid)
                    held[(pid, "conflicting amounts")] += 1
                else:
                    duplicate[fn] += 1
                continue
            data[key] = (*val, fn)
        require(n == expected[fn], f"CMS control mismatch {fn} {n} vs {expected[fn]}")
        shards[fn] = n
    return data, bad, held, duplicate, shards


def complete(data, bad, held):
    groups = defaultdict(dict)
    for (pid, area, age), v in data.items():
        groups[pid, area][age] = v
    for (pid, area), values in sorted(groups.items()):
        if pid in bad:
            continue
        if set(values) != set(AGES) or len({v[2] for v in values.values()}) != 1:
            held[(pid, "incomplete or mixed schedule " + area)] += 1
            continue
        for age in AGES:
            yield (pid[5:7], pid, area, age, *values[age])


def run(archive, filings, out):
    require(digest(archive) == SHA, "Unreviewed Q1 release")
    with (
        ZipFile(archive) as parent,
        parent.open("2026-10-20-RBIS.zip") as nested,
        ZipFile(nested) as rb,
    ):
        plans, exclusions = select_plans(rb, filings)
        data, bad, held, dupes, shards = scan(rb, plans)
    summary = {}
    emitted = set()
    out.mkdir(exist_ok=False, parents=True)
    with (out / "rates.csv").open("x", newline="") as f:
        w = csv.writer(f)
        w.writerow(KEYS)
        for row in complete(data, bad, held):
            w.writerow(row)
            emitted.add(row[1])
            counts = summary.setdefault(row[0], Counter())
            counts["age_rows"] += 1
            counts["schedules"] += int(row[3] == AGES[0])
    for pid in plans:
        s = summary.setdefault(pid[5:7], Counter())
        s["eligible_for_audit"] += 1
        s["plans_with_schedules"] += int(pid in emitted)
    report = {
        "checked": datetime.now(UTC).isoformat(),
        "source": SOURCE,
        "url": URL,
        "archive": str(archive),
        "sha256": SHA,
        "filings_sha256": digest(filings),
        "period": DATES,
        "summary": summary,
        "exclusions": exclusions,
        "duplicates_by_shard": dupes,
        "quarantine": [(pid, msg, n) for (pid, msg), n in sorted(held.items())],
        "missing": sorted(plans.keys() - emitted),
        "control_rows": shards,
        "rates_sha256": digest(out / "rates.csv"),
        "scope": "Preliminary CMS Plan Finder. Individual medical, exchange filings only, excluding withdrawn CHO. Validate against current approval, offering and eligibility rules. No imputation, integration or pricing claims.",
    }
    (out / "manifest.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n"
    )
    print(summary, exclusions, len(held), list(held.items())[:4], dupes)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("archive", "filings", "out"):
        p.add_argument(k, type=Path)
    a = p.parse_args()
    run(a.archive, a.filings, a.out)
