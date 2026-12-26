"""Audit initial IL rate filings against published county examples. Private only."""

import csv
import hashlib
import json
import re
import subprocess
import tempfile
from collections import Counter, defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO, TextIOWrapper
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import duckdb

from scripts import national_illinois as report
from scripts.national_premiums import normalize
from scripts.wa_storage import data_directory, reservation

ISSUERS = {
    "ilcp": "HCSC",
    "mcin": "MercyCare",
    "uhlc": "United",
    "ceco": "Celtic",
    "ohin": "Oscar",
    "mhci": "Molina",
}
AGES = ["0-14", *range(15, 64), "64 and over"]
HEADER = [
    "Plan ID*",
    "Rating Area ID*",
    "Tobacco*",
    "Age*",
    "Individual Rate*",
    "Individual Tobacco Rate*",
]
SITE = Path("site/us")
FILINGS = Path("build/parity20/filings-2027.csv")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def acquire(raw):
    pins = json.loads(Path(__file__).with_name("il2027_sources.json").read_text())
    sources = {}
    for name, expected in pins.items():
        path = raw / name
        url = (
            report.SOURCE
            if name == "analysis.pdf"
            else report.SOURCE.rsplit("/", 1)[0] + "/" + name
        )
        if not path.exists():
            with urlopen(url, timeout=90) as response:
                body = response.read(32_000_001)
            if len(body) > 32_000_000 or hashlib.sha256(body).hexdigest() != expected:
                raise ValueError(f"Review changed source {url}")
            with tempfile.NamedTemporaryFile(dir=raw, delete=False) as temp:
                temp.write(body)
            Path(temp.name).rename(path)
        if digest(path) != expected:
            raise ValueError(f"Unexpected archive contents {path}")
        sources[name] = {"url": url, "sha256": expected}
    return sources


def cents(value):
    n = Decimal(str(value)) * 100
    if not n.is_finite() or n < 1 or abs(n - round(n)) > Decimal("0.000001"):
        raise ValueError(f"Invalid dollar rate {value}")
    return round(n)


def schedules(rows):
    issuer, start, end, basis = [r[1] for r in rows[5:9]]
    issuer = str(issuer).removesuffix(".0")
    if (
        start not in ("1/1/2027", date(2027, 1, 1))
        or end not in ("12/31/2027", date(2027, 12, 31))
        or basis != "Age-Based Rates"
        or rows[11][:6] != HEADER
    ):
        raise ValueError("Review rate table year, basis or columns")
    result = defaultdict(dict)
    for row in rows[13:]:
        if not any(row[:6]):
            continue
        plan, area, rule, age, base, tobacco = row[:6]
        if (
            not re.fullmatch(r"\d{5}IL\d{7}", plan)
            or not plan.startswith(issuer)
            or not re.fullmatch(r"Rating Area ([1-9]|1[0-3])", area)
        ):
            raise ValueError((plan, area))
        band = result[plan, area.split()[-1]]
        if age in band or age not in AGES:
            raise ValueError((plan, area, age))
        if rule == "No Preference" and tobacco == "":
            extra = None
        elif rule == "Tobacco User/Non-Tobacco User":
            extra = cents(tobacco)
        else:
            raise ValueError((plan, rule))
        band[age] = (cents(base), extra, rule)
    for key, band in result.items():
        if band.keys() != set(AGES) or len({v[2] for v in band.values()}) != 1:
            raise ValueError(f"Incomplete or inconsistent age schedule {key}")
    return dict(result)


def read_archive(path):
    from python_calamine import CalamineWorkbook

    books = {}
    with ZipFile(path) as z:
        for member in z.namelist():
            if not member.endswith((".xlsm", ".xls")):
                continue
            book = CalamineWorkbook.from_filelike(BytesIO(z.read(member)))
            if "Rate Table" in book.sheet_names:
                books[member] = schedules(
                    book.get_sheet_by_name("Rate Table").to_python()
                )
    if path.name.startswith("uhlc"):
        on, off, both = [
            next(k for k in books if tag in k) for tag in ("_on_", "_off_", "_both_")
        ]
        if (
            len(books) != 3
            or books[on].keys() & books[off].keys()
            or books[on] | books[off] != books[both]
        ):
            raise ValueError("United combined and split tables disagree")
        return on, books[on]
    (entry,) = books.items()
    return entry


def pdf(path):
    return subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)


def decisions(raw, source):
    text = pdf(raw / f"py2027-aca-approval-letter-{source}.pdf")
    requested, final = [
        re.findall(r"Average " + label + r" Rate Change .*?([\d.]+%)", text)
        for label in ("Requested", "Final")
    ]
    (initial,) = requested
    (approved,) = final
    return {
        "requested_average": initial,
        "approved_average": approved,
        "average_changed": initial != approved,
    }


def compare(index, regions, pages, names):
    for page, metal in ((14, "Bronze"), (16, "Silver"), (18, "Silver"), (20, "Gold")):
        examples = report.table(
            pages[page - 1],
            report.BRONZE if page == 14 else report.OTHERS,
            names,
            regions,
        )
        for county, (amount, issuer) in sorted(examples.items()):
            area = regions[county]
            offers = index[issuer, metal, area]
            matches = sorted(k for k, v in offers.items() if v == amount)
            yield {
                "county": county,
                "area": area,
                "issuer": issuer,
                "metal": metal,
                "page": page,
                "monthly_cents": amount,
                "exact_ids": matches,
                "status": (
                    "unique"
                    if len(matches) == 1
                    else "multiple"
                    if matches
                    else "unmatched"
                ),
                "minimum_absolute_gap_cents": min(
                    (abs(amount - v) for v in offers.values()), default=None
                ),
            }


def benefits():
    out = defaultdict(dict)
    for design in json.loads((SITE / "standards/IL2027-ambetter.json").read_text())[
        "plans"
    ]:
        for variant, url in [(design["id"], design["source"]), *design.get("also", [])]:
            pid = variant.split("-")[0]
            if out[pid].setdefault(variant, url) != url:
                raise ValueError(variant)
    return out


URR_URL = "https://www.cms.gov/files/zip/urr-puf-2027.zip"
URR_SHA = "4ede85770aad3f85ceb3c1b038a37dc994f4c80e1ec8a27f2425ca304c79ba94"


def cms_factors(path, plans):
    if digest(path) != URR_SHA:
        raise ValueError("Review changed CMS filing factors")
    factors = {}
    with ZipFile(path) as archive:
        (sheet,) = [name for name in archive.namelist() if "wksh2" in name.lower()]
        with archive.open(sheet) as src:
            for r in csv.DictReader(TextIOWrapper(src, encoding="cp1252")):
                if (
                    r["STATE"] != "IL"
                    or "2027" not in r["EFF_DT"]
                    or r["MARKET"] != "Individual"
                    or r["EXCHANGE"] != "Yes"
                    or r["STATUS"] != "Submission Complete"
                    or r["PLAN_CAT"] == "Terminated"
                ):
                    continue
                pid = r["PLAN_ID"]
                if (
                    pid in factors
                    or r["METAL"] != plans[pid]["metal"]
                    or r["SUB_TRK_NUM"] != plans[pid]["submission"]
                ):
                    raise ValueError(f"Review CMS plan identity {pid}")
                factors[pid] = r["ADJ_FACT_NON_EHB"]
    if factors.keys() != plans.keys():
        raise ValueError("CMS plan list changed")
    return factors


def diagnostic(amount, offers, factors):
    """Test a filing-based hypothesis only. Never compute a tax credit from this."""
    candidates = []
    for pid, gross in sorted(offers.items()):
        factor = Decimal(factors[pid])
        if not 1 <= factor < 2:
            raise ValueError(factor)
        adjusted = (gross * (2 - factor)).to_integral_value(rounding=ROUND_HALF_UP)
        if adjusted == amount:
            candidates.append(
                {"id": pid, "gross_cents": gross, "non_ehb_factor": str(factor)}
            )
    return candidates


def build(raw, out, urr):
    sources = acquire(raw)
    with FILINGS.open() as f:
        catalog = [
            r for r in csv.DictReader(f) if r["state"] == "IL" and r["year"] == "2027"
        ]
    plans = {r["hios_id"]: r for r in catalog}
    if len(plans) != len(catalog) or len(plans) != 263:
        raise ValueError("Review changed Illinois filing universe")
    factors = cms_factors(urr, plans)
    sources[urr.name] = {"url": URR_URL, "sha256": URR_SHA}
    index = defaultdict(dict)
    decisions_by_id = {}
    db = duckdb.connect()
    db.execute("""CREATE TABLE initial_rates(hios_id VARCHAR, area VARCHAR, age_band VARCHAR,
        monthly_cents INTEGER, tobacco_monthly_cents INTEGER, tobacco_rule VARCHAR,
        source_id VARCHAR, workbook VARCHAR, effective DATE, expires DATE, basis VARCHAR,
        PRIMARY KEY(hios_id, area, age_band))""")
    buffer = []
    for name in sorted(sources):
        if name == urr.name or not name.endswith(".zip"):
            continue
        source = name[:-4]
        issuer = ISSUERS[source[:4]]
        decision = decisions(raw, source)
        decisions_by_id[source] = decision
        member, books = read_archive(raw / name)
        for (pid, area), band in books.items():
            if pid not in plans:
                continue
            if issuer == "Molina":
                raise ValueError("Off-exchange filing matched")
            index[issuer, plans[pid]["metal"], area][pid] = band[21][0]
            for age in AGES:
                buffer.append(
                    (
                        pid,
                        area,
                        str(age),
                        *band[age],
                        source,
                        member,
                        "2027-01-01",
                        "2027-12-31",
                        "initial_filing",
                    )
                )
    ids = {r[0] for r in buffer}
    links = benefits()
    if ids != plans.keys() or not links.keys() <= ids:
        raise ValueError("Unmatched filing or SBC")
    db.begin()
    db.executemany(
        "INSERT INTO initial_rates VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", buffer
    )
    db.commit()
    db.execute(
        "COPY (SELECT * FROM initial_rates ORDER BY hios_id,area,age_band) TO ? (FORMAT parquet, COMPRESSION zstd)",
        [str(out / "initial_rates.parquet")],
    )
    db.close()
    counties = json.loads((SITE / "data/IL.json").read_text())
    examples = list(
        compare(
            index,
            {k: v[1] for k, v in counties.items()},
            pdf(raw / "analysis.pdf").split("\f"),
            {normalize(v[0]): k for k, v in counties.items()},
        )
    )
    reference = json.loads((SITE / "premiums/IL2027.json").read_text())["counties"]
    for row in examples:
        if row["page"] == 18:
            row["factor_diagnostic"] = diagnostic(
                row["monthly_cents"],
                index[row["issuer"], "Silver", row["area"]],
                factors,
            )
        saved = reference[row["county"]]
        pos = [14, 18, 20, 16].index(row["page"])
        row["retained"] = pos < len(saved["issuers"])
        if row["retained"] and (
            saved["issuers"][pos] != row["issuer"]
            or saved["rates"][0][pos] != 12 * row["monthly_cents"]
        ):
            raise ValueError(row)
    summary = {
        "plans": len(ids),
        "schedules": len(buffer) // 51,
        "rows": len(buffer),
        "sbc_ids": len(links),
        "benchmark_diagnostic_candidates": Counter(
            len(x["factor_diagnostic"]) for x in examples if x["page"] == 18
        ),
        "reference_counts": {
            p: Counter(x["status"] for x in examples if x["page"] == p)
            for p in (14, 16, 18, 20)
        },
        "retained": Counter(x["status"] for x in examples if x["retained"]),
    }
    for filename, data in {
        "references": examples,
        "sbc": links,
        "catalog": plans,
        "non_ehb_factors": factors,
        "audit": {
            "sources": sources,
            "decisions": decisions_by_id,
            "summary": summary,
            "inputs": {
                str(p): digest(p)
                for p in (
                    FILINGS,
                    SITE / "data/IL.json",
                    SITE / "standards/IL2027-ambetter.json",
                    SITE / "premiums/IL2027.json",
                )
            },
            "scope": "Initial schedules only. Age 21 non-tobacco price equality does not establish approval, plan identity or county availability.",
        },
    }.items():
        (out / f"{filename}.json").write_text(
            json.dumps(data, indent=2, sort_keys=True) + "\n"
        )
    print(out, summary)


if __name__ == "__main__":
    with reservation(1_000_000_000) as root:
        raw = data_directory(root / "raw/national-coverage/il2027")
        staging = data_directory(root / "staging/national-coverage")
        build(
            raw,
            Path(tempfile.mkdtemp(prefix="il2027-", dir=staging)),
            root / "raw/parity20/urr2027.zip",
        )
