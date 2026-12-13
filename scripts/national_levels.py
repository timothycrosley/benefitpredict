"""Build reproducible state targets from CMS selections and Census population estimates."""

import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
SOURCE = HERE / "national_population.json"
CMS = "https://www.cms.gov/files/zip/2026-oep-state-level-public-use-file.zip"
CENSUS = "https://www2.census.gov/programs-surveys/popest/datasets/2020-2025/counties/totals/co-est2025-alldata.csv"


def refresh(cache):
    from national_sbc import fetch

    def checked(filename, url, digest):
        data = fetch(cache / filename, url).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Review source change " + url)
        return data

    archive = checked(
        "oep.zip",
        CMS,
        "11555f328f4df04f52b9c2c833bfb5710d50d48bbf45ef6c09d10274ef5cfefe",
    )
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        (name,) = [n for n in z.namelist() if n.endswith(".csv")]
        selections = {
            r["State_Abrvtn"]: int(r["Cnsmr"].replace(",", ""))
            for r in csv.DictReader(io.StringIO(z.read(name).decode("utf-8-sig")))
            if r["Cnsmr"]
        }
    total = selections.pop("Total")
    if len(selections) != 51 or sum(selections.values()) != total:
        raise ValueError("CMS total mismatch")
    raw = checked(
        "population.csv",
        CENSUS,
        "4f5a499d851e2cb48fd7a5405e5a9235453a8a66933657aacd10df0e264f35d5",
    )
    population = {
        r["STATE"] + r["COUNTY"]: int(r["POPESTIMATE2025"])
        for r in csv.DictReader(io.StringIO(raw.decode("latin1")))
        if r["SUMLEV"] == "050"
    }
    if len(population) != 3144:
        raise ValueError("Incomplete Census coverage")
    SOURCE.write_text(
        json.dumps(
            {"selections": selections, "population": population},
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )


def level(current, matched, total, stores, docs, share):
    if not current or not total:
        return 0
    if matched * 10 < total * 9:
        return 1
    if not (stores and docs):
        return 2
    return 4 if share > 0.5 else 3


if __name__ == "__main__":
    import sys

    refresh(Path(sys.argv[1]))


def washington(root):
    def read(filename):
        return json.loads((root / filename).read_bytes())

    filings = read("filings.json")
    audit = read("review.json")
    drugs = read("drugs.json")
    counties = filings["counties"]
    plans = {p["id"] for rows in counties.values() for p in rows}
    matched = len(plans & drugs["plans"].keys()) if drugs["year"] == 2027 else 0
    ready = (
        len(counties) == 39
        and filings["year"] == audit["year"] == 2027
        and all(
            not audit["counties"][name]["issues"]
            and audit["counties"][name]["plans"] == len(rows)
            and sum(p["metal"] == "Silver" for p in rows) >= 2
            and all(len(p["premiums"]) == 51 and min(p["premiums"]) > 0 for p in rows)
            for name, rows in counties.items()
        )
    )
    return level(ready, matched, len(plans), 0, 0, 0), len(plans), matched
