"""Extract quarterly NY provider indicators without retaining address or name fields."""

import csv
import io
import json
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

import duckdb

from scripts.national_release import hashfile
from scripts.wa_storage import data_directory, reservation

URL = "https://health.data.ny.gov/download/skw4-cisw/application%2Fzip"
SHA = "ba5870c2d8e8fa8524cb1a91c233dafc249b03c8a34dff585542ea13f5a16ef7"
QUARTER = "Quarter 2 2026"


def columns(header, kind):
    if kind == "Ancillary":
        keys = ["ProviderNetworkDataSystemID", "NPI", "CountyFips", "Zip"]
        pattern = "NYSoHMedicalNetworkIndicator{}"
    else:
        keys = ["PNDSID", "NationalProviderID", "CountyCode", "ZipCode"]
        pattern = "NYSOHMedicalNetwork{}Indicator"
    keys += [
        "State",
        "QuarterYear",
        "CommercialProviderIndicator",
        *[pattern.format(i) for i in range(1, 4)],
    ]
    if any(header.count(k) != 1 for k in keys):
        raise ValueError("Review PNDS columns")
    return [header.index(k) for k in keys]


def extract(stream, kind, output):
    reader = csv.reader(stream, strict=True)
    header = next(reader)
    plan, npi, county, zipcode, state, quarter, *indicators = columns(header, kind)
    counts = Counter()
    with output.open("x") as f:
        writer = csv.writer(f)
        writer.writerow(["pnds", "npi", "county", "postal", "indicator"])
        for row in reader:
            if len(row) != len(header) or row[quarter] != QUARTER:
                raise ValueError(
                    (kind, reader.line_num, len(row), len(header), row[-1][:20])
                )
            counts["rows"] += 1
            if row[state] != "NY" or not row[county].startswith("36"):
                continue
            pid = row[plan]
            if pid not in {
                "0184",
                "0147",
                "0128",
                "0038",
                "0052",
                "0069",
                "0041",
                "0044",
                "0066",
                "0149",
                "0050",
                "0060",
            }:
                continue
            number = row[npi]
            if len(number) != 10 or not number.isdigit() or number[0] not in "12":
                counts["excluded_npi"] += 1
                continue
            for i, col in enumerate(indicators):
                if row[col] == "1" and (i or pid == "0066"):
                    writer.writerow([pid, number, row[county], row[zipcode], i])
                    counts["positive_indicators"] += 1
    return counts


def normalize(raw, cache, kind):
    file = cache / (kind + ".parquet")
    receipt = cache / (kind + ".json")
    if receipt.exists():
        previous = json.loads(receipt.read_text())
        if previous["sha256"] != hashfile(file) or previous["archive"] != SHA:
            raise ValueError("Directory cache changed")
        return
    with tempfile.TemporaryDirectory(dir=cache) as temp:
        path = Path(temp) / "selected.csv"
        with subprocess.Popen(
            ["7z", "x", "-so", str(raw), f"OpenData{kind}-q2-2026.csv"],
            stdout=subprocess.PIPE,
        ) as process:
            with io.TextIOWrapper(
                process.stdout, encoding="latin1", newline=""
            ) as stream:
                counts = extract(stream, kind, path)
            if process.wait() != 0:
                raise ValueError("Failed PNDS integrity check")
        db = duckdb.connect(
            config={"threads": 4, "memory_limit": "2GB", "temp_directory": temp}
        )
        dest = Path(temp) / file.name
        db.execute(
            """copy (select distinct * from read_csv(?,all_varchar=true,header=true)
               order by pnds,indicator,county,npi,postal) to ? (format parquet,compression zstd)""",
            [str(path), str(dest)],
        )
        db.close()
        dest.rename(file)
        data = {
            "source": URL,
            "archive": SHA,
            "quarter": QUARTER,
            "kind": kind,
            "counts": counts,
            "sha256": hashfile(file),
        }
        receipt.write_text(json.dumps(data, indent=2) + "\n")
        print(data, flush=True)


if __name__ == "__main__":
    with reservation(16_000_000_000) as root:
        raw = data_directory(root / "raw/national-coverage/ny2027") / "skw4-cisw.zip"
        if not raw.exists():
            part = raw.with_suffix(".part")
            subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--max-time",
                    "600",
                    "--max-filesize",
                    "917674994",
                    "-C",
                    "-",
                    "-o",
                    str(part),
                    URL,
                ],
                check=True,
            )
            if hashfile(part) != SHA:
                raise ValueError("Review new PNDS archive")
            part.rename(raw)
        if hashfile(raw) != SHA:
            raise ValueError("Review changed PNDS archive")
        cache = data_directory(root / "normalized/national-coverage/pnds" / SHA)
        for kind in ("Ancillary", "Providers"):
            normalize(raw, cache, kind)
