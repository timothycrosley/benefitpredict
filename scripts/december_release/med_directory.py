import csv
import json
import sys
from pathlib import Path

import duckdb

from scripts import national_medicaid as m
from scripts.wa_scan import Scan
from scripts.wa_storage import ROOT, data_directory, reservation


def main():
    data = m.catalog()
    m.validate(data)
    refs = m.documents(data)
    scan = Scan(
        set(json.loads(Path("build/hf-wa/deny.json").read_bytes())) - {"gold", "lab"}
    )
    rows = []
    with Path("build/expansion/medicaid-states.csv").open(newline="") as source:
        states = list(csv.DictReader(source))
    for row in states:
        s = row["state"]
        v = data[s]
        subset = {
            k: {
                field: d[field]
                for field in ["url", "checked", "reviewed"]
                if field in d
            }
            for k, d in refs.items()
            if k == s or k.startswith(s + "-")
        }
        if len(subset) != int(row["references"]):
            raise ValueError(s)
        plans = [
            {"name": p["name"], "materials": p["materials"]["url"]}
            for p in v.get("plans", [])
        ]
        obj = {
            "state": s,
            "plans": plans,
            "documents": subset,
            "unresolved_references": int(row["unresolved"]),
        }
        scan.walk(obj)
        rows.append(obj)
    print(
        len(rows),
        sum(len(r["documents"]) for r in rows),
        sum(len(r["plans"]) for r in rows),
        sum(r["unresolved_references"] for r in rows),
    )
    if "--build" in sys.argv:
        with reservation(2_000_000_000, packaging=True):
            out = data_directory(ROOT / "staging/medicaid-directory-2026.12.20.1")
            src = out / "rows.ndjson"
            src.write_text(
                "".join(
                    json.dumps(
                        {"position": i, "state": r["state"], "directory": json.dumps(r)}
                    )
                    + "\n"
                    for i, r in enumerate(rows)
                )
            )
            with duckdb.connect() as db:
                p = out / "directory.parquet"
                db.execute(
                    """copy (from read_json(?,columns={position:'INTEGER',state:'VARCHAR',directory:'VARCHAR'})) to ? (format parquet, compression zstd)""",
                    [str(src), str(p)],
                )
                result = [
                    json.loads(raw)
                    for (raw,) in db.execute(
                        "select directory from read_parquet(?) order by position",
                        [str(p)],
                    ).fetchall()
                ]
                if result != rows:
                    raise ValueError()
                (out / "directory.json").write_text(
                    json.dumps(
                        {
                            "scope": "Medicaid document references reviewed through December 20, 2026. Some links are unresolved. Historical and program-specific entries do not establish eligibility, participation or current availability.",
                            "states": result,
                        },
                        ensure_ascii=False,
                        separators=(",", ":"),
                    )
                )


if __name__ == "__main__":
    main()
