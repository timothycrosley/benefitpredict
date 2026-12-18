"""Summarize HCA's Apple Health Preferred Drug List (PDL) for the drug and supply lookup.

Every Apple Health managed care plan and fee-for-service use this one list, so a status
applies in every Apple Health plan. Download the weekly spreadsheet from
https://www.hca.wa.gov/billers-providers-partners/program-information-providers/apple-health-preferred-drug-list-pdl
into the ignored build/apple-health/raw/pdl/ folder, then run:

    python3 scripts/apple_health_pdl.py build/apple-health/raw/pdl/ahpdl.xlsx

This writes site/wa/apple-health/data/pdl.json: one row per product name with a status
(covered, prior authorization, not covered, varies by version, or plan decides), plus the
status of each drug in the estimator's own list, matched by its NDC in rx-identity.json.
The spreadsheet is read with the standard library only. It stays out of Git.
"""
import argparse
import collections
import json
import re
import zipfile
from pathlib import Path
from xml.etree.ElementTree import iterparse

from benefitpredict.regions.wa import wa_data_root

ROOT = Path(__file__).resolve().parents[1]
WA_DATA = wa_data_root(ROOT)
OUT = WA_DATA / "apple-health" / "pdl.json"
IDENTITY = WA_DATA / "king" / "data" / "rx-identity.json"
CURATED = WA_DATA / "data" / "drugs.json"
PAGE = "https://www.hca.wa.gov/billers-providers-partners/program-information-providers/apple-health-preferred-drug-list-pdl"
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
COLUMNS = {
    "id": "PRODUCT IDENTIFIER", "class": "APPLE HEALTH DRUG CLASS", "label": "LABEL NAME",
    "generic": "GENERIC NAME", "kind": "BRAND OR GENERIC IDENTIFIER", "included": "AHPDL INCLUSION",
    "coverage": "COVERAGE TYPE", "reason": "NON-COVERED REASON", "medicalPa": "MEDICAL PA STATUS",
    "pa": "PHARMACY PA STATUS",
}
STATUSES = {
    "c": "Covered",
    "p": "Prior authorization",
    "n": "Not covered",
    "v": "Varies by strength or form",
    "d": "Plan decides",
}
# HCA's non-covered reason codes, in our own words.
REASONS = {
    "OTCS": "over-the-counter product", "NCFO": "medical food", "VITA": "vitamin",
    "NFDA": "not FDA approved", "SDYS": "sexual dysfunction product", "COSM": "cosmetic product",
    "WGHT": "weight loss product", "COLD": "cough and cold product", "DESI": "found ineffective by the FDA",
    "FERT": "fertility product",
}
# Compounding ingredients, not things a member looks up. Left out to keep the file small.
SKIP_CLASSES = ("BULK CHEMICALS", "PHARMACEUTICAL ADJUVANTS")


def column_index(ref):
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_rows(path):
    """Yield each row of the first sheet as a list of strings, using only the standard library."""
    with zipfile.ZipFile(path) as book:
        shared = []
        if "xl/sharedStrings.xml" in book.namelist():
            with book.open("xl/sharedStrings.xml") as fh:
                for _, el in iterparse(fh):
                    if el.tag == NS + "si":
                        shared.append("".join(t.text or "" for t in el.iter(NS + "t")))
                        el.clear()
        with book.open("xl/worksheets/sheet1.xml") as fh:
            for _, el in iterparse(fh):
                if el.tag != NS + "row":
                    continue
                cells = {}
                for c in el.iter(NS + "c"):
                    v = c.find(NS + "v")
                    text = "".join(t.text or "" for t in c.iter(NS + "t")) if c.get("t") == "inlineStr" else (v.text if v is not None else None)
                    if text is not None and c.get("t") == "s":
                        text = shared[int(text)]
                    cells[column_index(c.get("r"))] = (text or "").strip()
                el.clear()
                yield [cells.get(i, "") for i in range(max(cells) + 1)] if cells else []


def product_status(row):
    """One product's status: (code, reason, medical, off_list).

    Products outside the PDL itself (inclusion N or B) still carry HCA's coverage type and PA columns,
    so we use those and flag that each plan may set its own rules. Only a blank coverage type is "plan decides".
    """
    off_list = row["included"] in ("N", "B")
    if row["coverage"] == "NC":
        return "n", REASONS.get(row["reason"], ""), False, off_list
    if not row["coverage"]:
        return "d", "", False, off_list
    if row["coverage"] == "CM":
        return {"Y": "p", "N": "c"}.get(row["medicalPa"], "d"), "", True, off_list
    return ("p" if row["pa"] in ("Y", "C") else "c"), "", False, off_list


def ndc11(ndc):
    a, b, c = ndc.split("-")
    return a.zfill(5) + b.zfill(4) + c.zfill(2)


def summarize(rows, effective):
    groups = collections.defaultdict(list)
    by_id = {}
    for row in rows:
        if not row["label"] or row["class"].startswith(SKIP_CLASSES):
            continue
        status = product_status(row)
        groups[row["label"]].append((row, status))
        by_id[row["id"]] = (row, status)
    classes, generics = {}, {}

    def index(table, value):
        return table.setdefault(value, len(table))

    items = []
    for label in sorted(groups):
        entries = groups[label]
        codes = {s[0] for _, s in entries}
        code = codes.pop() if len(codes) == 1 else "v"
        generic = collections.Counter(r["generic"] for r, _ in entries).most_common(1)[0][0]
        cls = collections.Counter(r["class"] for r, _ in entries).most_common(1)[0][0]
        flags = ""
        if all(s[2] for _, s in entries):
            flags += "m"
        if all(r["kind"] == "N" for r, _ in entries):
            flags += "s"
        if all(s[3] for _, s in entries):
            flags += "x"
        reasons = sorted({s[1] for _, s in entries if s[1]})
        cls = " · ".join(part.strip().title() for part in cls.split(":") if part.strip())
        row = [label.title(), -1 if generic.lower() == label.lower() else index(generics, generic.title()), index(classes, cls), code]
        if flags or reasons:
            row.append(flags)
        if reasons:
            row.append(", ".join(reasons))
        items.append(row)
    return {
        "effective": effective, "source": PAGE, "statuses": STATUSES,
        "classes": list(classes), "generics": list(generics), "items": items,
    }, by_id


def curated_status(by_id, groups_by_label):
    """Status of each estimator drug, by the exact NDC we price it with."""
    identity = json.loads(IDENTITY.read_text())["drugs"]
    names = {d["id"]: d["name"] for d in json.loads(CURATED.read_text())["drugs"]}
    out = {}
    for rx_id, name in names.items():
        ndc = identity.get(rx_id, {}).get("ndc")
        hit = by_id.get(ndc11(ndc)) if ndc else None
        if hit:
            out[rx_id] = [hit[1][0], hit[0]["label"].title()]
            continue
        # A few priced packages aren't on HCA's list by NDC. Fall back to the brand name, if any.
        brand = name.split(" ")[0].upper()
        if name.endswith("(brand)") and brand in groups_by_label:
            out[rx_id] = [groups_by_label[brand], brand.title()]
        else:
            out[rx_id] = ["d", ""]
    return out


def build(path):
    header, rows, effective = None, [], ""
    for cells in read_rows(path):
        if header is None:
            text = " ".join(cells)
            if text.startswith("Effective "):
                effective = text.split("Effective ", 1)[1].strip()
            if "PRODUCT IDENTIFIER" in cells:
                header = {name: cells.index(name) for name in COLUMNS.values()}
            continue
        if cells and cells[0]:
            rows.append({key: cells[header[name]] if header[name] < len(cells) else "" for key, name in COLUMNS.items()})
    if not header or len(rows) < 1000:
        raise ValueError("This doesn't look like HCA's Apple Health PDL spreadsheet")
    if not re.match(r"[A-Z][a-z]+ \d{1,2}, \d{4}", effective):
        raise ValueError("The spreadsheet has no effective date")
    out, by_id = summarize(rows, effective)
    labels = {item[0].upper(): item[3] for item in out["items"]}
    out["curated"] = curated_status(by_id, labels)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("xlsx", type=Path)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    out = build(args.xlsx)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n")
    counts = collections.Counter(item[3] for item in out["items"])
    print(f"Wrote {args.out}: {len(out['items'])} products ({dict(counts)}), effective {out['effective']}")


if __name__ == "__main__":
    main()
