"""Compare NJ premiums using the state base rate and the published age curve."""

import json
import sys
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_newmexico import AGES
from scripts.marketplace_nj_identity import checked
from scripts.national_nj import ROOT, SOURCE, build
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def rates(folder):
    aliases = checked(folder)
    sheet = folder / "nj27.pdf"
    digest = hashfile(sheet)
    doc = build(sheet)
    by_rate = {a[3]: a for a in doc["plans"]}
    require(len(by_rate) == 40 and len(doc["factors"]) == 51, "NJ sheet changed")
    data = {}
    rows = []
    ids = {}
    for county, (name, area, *_) in json.loads((ROOT / "NJ.json").read_bytes()).items():
        payload = []
        data[county] = [name, area, payload]
        for p in json.loads((ROOT / "NJ27" / (county + ".json")).read_bytes())["plans"]:
            original = p["id"]
            pid = aliases.pop((county, original))[0] if p.get("localId") else original
            carrier = p["issuer"]
            cents = p["rates"][area]
            company, metal, title, base, _hsa, _ = by_rate[cents[7]]
            require(
                company
                == ("WellCare" if carrier == "Ambetter from WellCare" else carrier)
                and metal == p["metal"]
                and p["type"] == "EPO"
                and (
                    p["name"] == title
                    or (company == "WellCare" and p["name"].replace("$0", "0") == title)
                )
                and cents == [(base * f + 500) // 1000 for f in doc["factors"]]
                and ids.setdefault(pid, base) == base
                and area == "1",
                "NJ issuer, area or premium drift",
            )
            payload.append(
                [pid, p["name"], carrier, metal, "1", cents, cents, None, SOURCE]
            )
            rows.append(
                {
                    "state": "NJ",
                    "year": 2027,
                    "county": county,
                    "county_name": name,
                    "plan_id": pid,
                    "original_id": original,
                    "carrier": carrier,
                    "name": p["name"],
                    "metal": metal,
                    "area": area,
                    "source_sha": digest,
                    "source_url": SOURCE,
                    "base_cents": base,
                    "amounts": cents,
                }
            )
    require(
        not aliases
        and len(ids) == 40
        and set(ids.values()) == by_rate.keys()
        and len(rows) == 792,
        "Incomplete NJ coverage",
    )
    return data, rows


def write(folder):
    data, rows = rates(folder)
    html = Path(__file__).with_name("marketplace_individual.html").read_text()
    html = (
        html.replace("New Mexico", "New Jersey")
        .replace(
            "The regulator lists the same amounts for tobacco and non-tobacco use.",
            "The state sheet uses one age curve and base rate per plan. No separate tobacco adjustment is applied here.",
        )
        .replace(
            "New Jersey Office of Superintendent of Insurance 2027 workbook",
            "New Jersey 2027 individual rate sheet",
        )
        .replace("source column", "source page")
        .replace(
            "PLAN_DATA",
            json.dumps([data, {}, AGES, SOURCE], separators=(",", ":")).replace(
                "<", r"\u003c"
            ),
        )
    )
    with (
        reservation(50000000) as root,
        duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="nj-individual-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        dest = data_directory(out / "NJ") / "individual.parquet"
        d.execute(
            """copy (select * exclude(amounts), null::varchar standard_terms, unnest(?) age_band,
          unnest(amounts) monthly_cents, unnest(amounts) tobacco_monthly_cents from
          (select rec.* from unnest(?) t(rec))) to ? (compression zstd)""",
            [AGES, rows, str(dest)],
        )
        require(
            d.execute(
                "select count(*),count(distinct(county,plan_id,age_band)) from read_parquet(?)",
                [str(dest)],
            ).fetchone()
            == (40392, 40392),
            "NJ ages",
        )
        page = out / "index.html"
        page.write_text(html)
        m = {
            "private": True,
            "source": SOURCE,
            "source_sha": rows[0]["source_sha"],
            "review": hashfile(folder / "ids.json"),
            "individual": {"NJ": hashfile(dest)},
            "web": hashfile(page),
        }
        (out / "manifest.json").write_text(json.dumps(m, indent=2))
        print(out)


if __name__ == "__main__":
    write(Path(sys.argv[1]))
