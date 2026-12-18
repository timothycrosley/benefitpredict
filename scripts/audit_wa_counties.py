"""Independent WA exchange audit. See docs/wa-county-review.md."""

import argparse
import hashlib
import io
import json
import re
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pdfplumber

from benefitpredict.regions.wa import wa_data_root

DATA = wa_data_root() / "data"
ROOT = "https://www.insurance.wa.gov/sites/default/files/2026-09/"
MATRIX = ROOT + "2027-exchange-plans-by-county.pdf"

# Independent inventory from OIC's published 2027 individual rate documents.
# Keep WA and OR legal issuers distinct even when their brand names overlap.
ISSUERS = {
    "BridgeSpan Health Company": ("53732", "bridgespan", "bridgespan-ind-rate-2027_4.pdf"),
    "Community Health Plan of Washington": ("18581", "chpw", "chpw-ind-rate-2027.pdf"),
    "Coordinated Care Corporation": ("61836", "ambetter", "coordinated%20care-indv-rate.pdf"),
    "Kaiser Foundation Health Plan of the Northwest": ("23371", "kaiser_nw", "kaisernw-ind-rate-2027.pdf"),
    "Kaiser Foundation Health Plan of Washington": ("80473", "kaiser", "kaiser-foundation-ind-rate-2027.pdf"),
    "Lifewise Health Plan of Washington": ("38498", "lifewise", "lifewise-ind-rate-2027.pdf"),
    "Molina Healthcare of Washington": ("84481", "molina", "molina-ind-rate-2027.pdf"),
    "Premera Blue Cross": ("49831", "premera", "premera-ind-rate-2027.pdf"),
    "Regence BlueCross BlueShield of Oregon": ("71281", "regence_or", "regence-oregon-ind-rate-2027.pdf"),
    "Regence BlueShield": ("87718", "regence", "regence-blueshield-ind-rate-2027.pdf"),
    "UnitedHealthcare of Oregon": ("62650", "uhc", "uhc-oregon-ind-rate-2027.pdf"),
    "Wellpoint Washington": ("12435", "wellpoint", "wellpoint-ind-rate-2027.pdf"),
}


def read_document(url, cache):
    if cache:
        path = cache / url.rsplit("/", 1)[1]
        if path.exists():
            return path.read_bytes()
    with urllib.request.urlopen(url, timeout=90) as response:
        blob = response.read()
    if not blob.startswith(b"%PDF-"):
        raise ValueError(f"Expected a PDF for {url}")
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
    return blob


def matrix(blob):
    # Page 2 describes the off-exchange market. The last row on page 1 is prior year.
    with pdfplumber.open(io.BytesIO(blob)) as pdf:
        page = pdf.pages[0]
        if "PY2027 Exchange Individual Market" not in page.extract_text():
            raise ValueError("Wrong OIC market or year")
        table = page.extract_table()
    rows = {r[0]: r for r in table[1:]}
    if set(rows) != {"Catastrophic", "Bronze", "Silver", "Gold", "Platinum", "Total plans",
                    "Service Area 2026", "Service Area 2027"}:
        raise ValueError("OIC matrix layout changed")
    names = [" ".join(name.split()) for name in table[0][2:]]
    if Counter(names) != Counter(ISSUERS.keys()):
        raise ValueError("Review OIC exchange issuer changes")
    areas = defaultdict(set)
    counts = Counter()
    for col, name in enumerate(names, start=2):
        carrier = ISSUERS[name][1]
        for county in " ".join(rows["Service Area 2027"][col].split()).split(", "):
            areas[county].add(carrier)
        for metal in ("Catastrophic", "Bronze", "Silver", "Gold", "Platinum"):
            counts[carrier, metal] = int(rows[metal][col])
        if sum(n for (c, _), n in counts.items() if c == carrier) != int(rows["Total plans"][col]):
            raise ValueError(f"Incorrect matrix total for {carrier}")
    if len(areas) != 39 or sum(counts.values()) != int(rows["Total plans"][1]):
        raise ValueError("Incomplete OIC exchange matrix")
    return areas, counts


def schedule(blob, issuer, carrier, url):
    """Read PDF grid cells, independent of the primary pdftotext importer."""
    with pdfplumber.open(io.BytesIO(blob)) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            fields = dict(line.split(": ", 1) for line in text.splitlines() if ": " in line)
            if fields["Effective Date"] != "1/1/2027" or fields["Market Type"] != "Individual":
                raise ValueError(f"Unexpected market or year in {url}")
            status = fields["Exchange Status"].lower()
            if status == "outside the exchange":
                page.close()
                continue
            if status not in ("in the exchange", "inside the exchange", "both inside and outside the exchange"):
                raise ValueError(f"Unknown status {status}")
            pid = fields["HIOS Plan ID"]
            if not re.fullmatch(issuer + r"WA\d{7}", pid):
                raise ValueError(f"Unexpected plan {pid} in {url}")
            rates = page.extract_tables()[-1]
            if [r[0] for r in rates[2:]] != ["0-14", *map(str, range(15, 64)), "64 and over"]:
                raise ValueError(f"Age bands changed for {pid}")
            if rates[0][1] != "Non-Smoker Rates" or rates[1][1:10] != [f"Area {i}" for i in range(1, 10)]:
                raise ValueError(f"Area columns changed for {pid}")
            availability = re.findall(r"^([1-9]) (Yes|No|N/A)(.*)$", text, re.M)
            if [n for n, _, _ in availability] != list("123456789"):
                raise ValueError(f"Review geographic availability of {pid}")
            for number, available, places in availability:
                if available != "Yes":
                    continue
                premiums = [float(row[int(number)].replace(",", "")) for row in rates[2:]]
                for county in re.split(r", (?:and )?| and ", places.strip()):
                    yield county, pid, {
                        "carrier": carrier, "name": fields["Plan Name"], "metal": fields["Metal Level"], "premiums": premiums,
                        "standard": fields["Plan Type"].startswith("Standardized"), "source": url,
                    }
            page.close()


def documents(cache=None):
    digests = {}

    def fetch(url):
        blob = read_document(url, cache)
        digests[url] = hashlib.sha256(blob).hexdigest()
        return blob

    areas, counts = matrix(fetch(MATRIX))
    plans = defaultdict(dict)
    metals = {}
    for issuer, carrier, filename in ISSUERS.values():
        url = ROOT + filename
        for county, pid, row in schedule(fetch(url), issuer, carrier, url):
            if county not in areas or pid in plans[county]:
                raise ValueError(f"Unknown county or duplicate {pid} in {county}")
            plans[county][pid] = row
            metals[pid] = (carrier, row["metal"])
    if counts != Counter(metals.values()):
        raise ValueError(f"Matrix and rate schedules disagree by issuer and metal: {counts - Counter(metals.values())}, "
                         f"{Counter(metals.values()) - counts}")
    return areas, plans, digests


def compare(filings, areas, plans):
    if filings["year"] != 2027 or set(filings["counties"]) - areas.keys():
        raise ValueError("Unexpected year or county in filing data")
    reports = {}
    for county, carriers in sorted(areas.items()):
        issues = []
        rows = filings["counties"].get(county, [])
        expected = plans[county]
        seen = {p["id"]: p for p in rows}
        if len(seen) != len(rows):
            issues.append("Duplicate plan IDs")
        for dataset, carrier_set in (("schedules", {p["carrier"] for p in expected.values()}),
                                     ("site", {p["carrier"] for p in rows})):
            for carrier in sorted(carriers - carrier_set):
                issues.append(f"Missing {carrier} in {dataset}")
            for carrier in sorted(carrier_set - carriers):
                issues.append(f"Unexpected {carrier} in {dataset}")
        for pid in sorted(expected.keys() - seen.keys()):
            issues.append(f"Missing plan {pid}")
        for pid in sorted(seen.keys() - expected.keys()):
            issues.append(f"Unexpected plan {pid}")
        for pid in sorted(seen.keys() & expected.keys()):
            for key, value in expected[pid].items():
                actual = seen[pid].get(key)
                if key == "name":
                    actual, value = " ".join((actual or "").split()), " ".join(value.split())
                if actual != value:
                    issues.append(f"{pid} differs from schedule for {key}")
        reports[county] = {"plans": len(expected), "carriers": len(carriers), "issues": issues}
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, help="Reuse PDFs from a local state_filings snapshot")
    parser.add_argument("--filings", type=Path, default=DATA / "filings.json")
    parser.add_argument("--out", type=Path, default=DATA / "review.json")
    args = parser.parse_args()
    snapshot = args.filings.read_bytes()
    areas, plans, digests = documents(args.cache)
    counties = compare(json.loads(snapshot), areas, plans)
    report = {
        "year": 2027, "checked": datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat(),
        "source": MATRIX + "#page=1", "filingsSha256": hashlib.sha256(snapshot).hexdigest(),
        "documentsSha256": digests, "counties": counties,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(f"{len(counties)} counties checked, {sum(len(p) for p in plans.values())} county plan listings")
    for county, row in counties.items():
        for issue in row["issues"]:
            print(f"{county}: {issue}")
    if any(row["issues"] for row in counties.values()):
        raise SystemExit("Review county discrepancies before releasing")


if __name__ == "__main__":
    main()
