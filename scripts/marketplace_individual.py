"""Private individual gross premium comparison, no household storage."""

import json
import sys
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_extensions import validate_files
from scripts.marketplace_newmexico_osi import AGES, BOOK_SHA, BOOK_URL
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def build(folder):
    with (
        reservation(100000000) as root,
        duckdb.connect(config={"threads": 2, "max_temp_directory_size": "0GB"}) as d,
    ):
        meta = json.loads((folder / "metadata.json").read_bytes())
        validate_files(folder, meta["files"])
        require(
            meta["private"] and meta["source_urls"][BOOK_URL] == BOOK_SHA,
            "Source changed",
        )
        out = Path(
            tempfile.mkdtemp(
                prefix="individual-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        dest = data_directory(out / "NM") / "individual.parquet"
        details = json.loads((folder / "benefits.json").read_bytes())
        benefits = {
            r["id"][:-3]: r
            for r in details
            if r["id"].endswith("-01") and r["variant"] == "Base"
        }
        require(len(benefits) == 16, "Base design")
        d.execute(
            "create table designs(plan_id varchar primary key,standard_terms varchar)"
        )
        d.executemany(
            "insert into designs values(?,?)",
            [(pid, json.dumps(r)) for pid, r in benefits.items()],
        )
        d.execute(
            """copy (select p.state,p.year,p.county,p.county_name,p.plan_id,p.carrier,p.name,p.metal,p.area,p.zip_restrictions,p.source_column,p.source_sha,
          p.sbc_sha,standard_terms,age_band,monthly_cents,tobacco_monthly_cents
          from read_parquet(?) p join read_parquet(?) r using(plan_id,county,source_column,area)
          left join designs using(plan_id)
          where year=2027 and p.state='NM' and p.source_sha=? and p.premium_ready and (p.benefits=(standard_terms is not null))
          and monthly_cents=tobacco_monthly_cents and monthly_cents>0
          order by county,plan_id,age_band) to ? (format parquet,compression zstd)""",
            [
                str(folder / "plans.parquet"),
                str(folder / "rates.parquet"),
                BOOK_SHA,
                str(dest),
            ],
        )
        require(
            d.execute(
                """select count(*),count(distinct (county,plan_id,age_band)),count(distinct county),
             count(distinct (county,plan_id)),count(standard_terms) from read_parquet(?) where age_band in (from unnest(?))""",
                [str(dest), AGES],
            ).fetchone()
            == (41412, 41412, 33, 812, 416 * 51),
            "Rate grid",
        )
        data = {}
        for (
            county,
            name,
            pid,
            title,
            carrier,
            metal,
            region,
            col,
            bands,
            cents,
        ) in d.execute(
            """select county,county_name,plan_id,name,carrier,metal,area,source_column,list(age_band order by age_band),list(monthly_cents order by age_band) from read_parquet(?) group by all order by county,plan_id""",
            [str(dest)],
        ).fetchall():
            require(bands == AGES, "Age bands")
            data.setdefault(county, [name, region, []])[2].append(
                [pid, title, carrier, metal, col, cents]
            )
        page = out / "index.html"
        payload = json.dumps(
            [data, benefits, AGES, BOOK_URL], separators=(",", ":")
        ).replace("<", r"\u003c")
        page.write_text(
            Path(__file__)
            .with_name("marketplace_individual.html")
            .read_text()
            .replace("PLAN_DATA", payload)
        )
        (out / "manifest.json").write_text(
            json.dumps(
                {
                    "private": True,
                    "source": str(folder),
                    "source_sha": BOOK_SHA,
                    "web": hashfile(page),
                    "individual": {"NM": hashfile(dest)},
                },
                indent=2,
            )
        )
        print(out)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
