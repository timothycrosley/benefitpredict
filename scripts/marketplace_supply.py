"""Verified supplemental county offers and separately held filing reviews."""

import json
from pathlib import Path

from scripts.marketplace_basket import geography
from scripts.marketplace_discovery import category, clean
from scripts.national_verify import require

# Counts are pinned to reviewed versions. New inputs need an explicit review.
EXPECTED = {
    "osi": ("NM", 812, 28, 33, 416, 812),
    "ma": ("MA", 84, 12, 11, 70, 0),
    "ct": ("CT", 176, 22, 8, 128, 0),
    "nm": ("NM", 152, 8, 33, 152, 152),
    "nmb": ("NM", 264, 8, 33, 264, 0),
}


def attempts(db, origin, records):
    for r in records:
        url = clean(r["url"])
        digest = r.get("sha256", r.get("sha"))
        status = r.get("status")
        detail = r.get("detail") or r.get("failure") or ""
        db.execute(
            "insert or ignore into attempts values(?,?,?,?,?,?,?,?,?,?,?)",
            (
                origin,
                r["at"] + " " + r["url"].split("?")[-1]
                if "?" not in r["url"]
                else r["at"] + " " + str(r.get("file", digest)),
                url,
                "official review",
                r["at"],
                status,
                None
                if digest
                and detail.startswith("Verified retained source,")
                and status is None
                else category(status, detail),
                detail[:180],
                digest,
                r.get("bytes"),
                None,
            ),
        )
        if digest:
            db.execute("insert or ignore into source values(?,?)", (url, digest))


def load(path, name):
    return json.loads((path / (name + ".json")).read_bytes())


def maine(db, path):
    from scripts.marketplace_extensions import validate_files

    meta = load(path, "audit")
    validate_files(path, meta["files"])
    rows = load(path, "filings")
    require(
        len(rows) == 53
        and sum(r["status"] == "withdrawn" for r in rows) == 15
        and all(
            (r["status"] == "withdrawn") == r["hios_id"].startswith("33653ME")
            and not r["verified_2027_offer"]
            for r in rows
        ),
        "Maine eligibility drift",
    )
    db.executemany(
        "insert into filing_review values('ME',?,?,0,0)",
        [(r["hios_id"], json.dumps(r)) for r in rows],
    )
    db.executemany(
        "insert into withdrawn values(?,?)",
        [
            (r["hios_id"], r["withdrawal_source"])
            for r in rows
            if r["status"] == "withdrawn"
        ],
    )
    db.executemany(
        "insert into area_review values(?,?,null,'2026 only')",
        [
            (r["hios_id"], r["county"])
            for r in load(path, "prior_county_leads")
            if r["geography_year"] == 2026 and not r["verified_2027_offer"]
        ],
    )
    attempts(db, "ME", meta["sources"])


def supply(db, d, key, path):
    from scripts.marketplace_extensions import validate_files

    state, *counts = EXPECTED[key]
    meta = load(path, "metadata")
    validate_files(path, meta["files"])
    require(meta["private"], "Private only")
    q = d.execute
    d.read_parquet(str(path / "plans.parquet")).create_view("listed", replace=True)
    require(
        list(
            q(
                """select count(*),count(distinct plan_id),count(distinct county),countif(benefits),countif(premium_ready)
       from listed where state=? and year=2027 and substr(plan_id,6,2)=state and network is null and evidence is null
       and source_sha in (from unnest(?)) and zip_restrictions is not null""",
                [state, list(meta["source_urls"].values())],
            ).fetchall()[0]
        )
        == counts
        and q("select count(*) from listed").fetchall()[0][0] == counts[0],
        "Unexpected listing " + key,
    )
    if key == "ma":
        require(
            q(
                "select countif(variant=plan_id||'-01' and channel in ('On the Exchange','Both')),countif(zip_restrictions!='unverified') from listed"
            ).fetchall()[0]
            == (84, 18),
            "MA channel",
        )
        db.executemany(
            "insert into filing_review values('MA',?,?,?,0)",
            [
                (r["plan_id"], json.dumps(r), r["benefits"])
                for r in load(path, "inventory")
            ],
        )
    if key == "osi":
        from scripts.marketplace_newmexico_osi import AGES, BOOK_SHA

        d.read_parquet(str(path / "rates.parquet")).create_view("area_prices")
        require(
            q(
                """select count(*),count(distinct (county,plan_id,age_band)),count(distinct (plan_id,area,age_band)),
             max(abs(cms_minus_osi_cents)) from area_prices join listed using(plan_id,county,area,source_column)
             where age_band in (from unnest(?)) and monthly_cents=tobacco_monthly_cents and monthly_cents>0 and source_sha=?""",
                [AGES, BOOK_SHA],
            ).fetchall()
            == [(41412, 41412, 6528, 3)],
            "Invalid OSI rates",
        )
        db.executemany(
            "insert into issuer_rate values(?,?,?,?,?)",
            q(
                "select plan_id,county,age_band,monthly_cents,to_json(r) from area_prices r"
            ).fetchall(),
        )
    if key == "nm":
        d.read_parquet(str(path / "rates.parquet")).create_view("issuer_rates")
        require(
            q("""select count(*),count(distinct (county,plan_id,age_band)),max(abs(cms_minus_issuer_cents))
          from issuer_rates join listed using(county,plan_id,area,source_page,source_column) where monthly_cents>0""").fetchall()[
                0
            ]
            == (7752, 7752, 2)
            and not q(
                "select 1 from issuer_rates group by county,plan_id having count(*)<>51"
            ).fetchall(),
            "Issuer age rates",
        )
        db.executemany(
            "insert into issuer_rate select ?,?,?,?,?",
            q(
                "select plan_id,county,age_band,monthly_cents,to_json(r) from issuer_rates r"
            ).fetchall(),
        )
    if key == "ct":
        cells = q(
            """select plan_id,county,age,monthly_cents,to_json(r) from read_parquet(?) r semi join listed using(state,year,plan_id,county)
          where plan_id='76962CT0010005' and age=21 and monthly_cents>0""",
            [str(path / "benchmark.parquet")],
        ).fetchall()
        require(len(cells) == 8, "CT benchmark")
        db.executemany("insert into issuer_rate values(?,?,?,?,?)", cells)
    designs = load(path, "benefits")
    if isinstance(designs, list):
        variants = {}
        for r in designs:
            variants.setdefault(r["id"][:-3], []).append(r)
        designs = variants
    for plan, has in q("select distinct plan_id,benefits from listed").fetchall():
        if has:
            db.execute(
                "insert into official_benefit values(?,?)",
                (plan, json.dumps(designs[plan])),
            )
    # These partial market inventories do not represent a whole state's enrollment.
    db.executemany(
        "insert into offering values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        q("""select state,county,plan_id,left(plan_id,5),carrier,network,network_name,evidence,
          'official supplemental listing',0,0,0,0,256 from listed""").fetchall(),
    )
    db.executemany(
        "insert into catalog values(?,?,?,?,?,?,?)",
        q(
            "select distinct state,year,plan_id,carrier,network,network_name,evidence from listed"
        ).fetchall(),
    )
    db.executemany(
        "insert into official_supply values(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        q(
            """select state,county,plan_id,name,metal,null,benefits,premium_ready,zip_restrictions,source_sha,rucc,0,submission from listed left join geo using(state,county)"""
        ).fetchall(),
    )
    db.executemany(
        "insert into listing_proof values(?,?,?)",
        q("select plan_id,county,to_json(p) from listed p").fetchall(),
    )
    db.executemany(
        "insert or ignore into source values(?,?)",
        [(clean(u), h) for u, h in meta["source_urls"].items()],
    )
    attempts(db, key, meta.get("retrievals", []))


def markets(db, d, folders):
    for table, fields in [
        ("withdrawn", "plan primary key,source"),
        ("listing_proof", "plan,county,detail,primary key(plan,county)"),
        (
            "issuer_rate",
            "plan,county,age,monthly_cents,detail,primary key(plan,county,age)",
        ),
    ]:
        db.execute(f"create table if not exists {table}({fields})")
        db.execute("delete from " + table)
    if not d.execute("select 1 from duckdb_tables() where table_name='geo'").fetchall():
        geography(d)
    folders = dict(folders or [])
    require(folders.keys() <= EXPECTED.keys() | {"me"}, "Unknown supplement")
    if (
        "osi" in folders
        or db.execute("select 1 from imported where name='market_osi'").fetchone()
    ):
        require(
            not {"nm", "nmb"}.intersection(folders), "Conflicting New Mexico versions"
        )
        db.execute("delete from imported where name in ('market_nm','market_nmb')")
    for key in [*EXPECTED, "me"]:
        name = "market_" + key
        prior = db.execute(
            "select version from imported where name=?", (name,)
        ).fetchone()
        if key in folders or prior:
            path = Path(folders[key] if key in folders else prior[0])
            if key == "me":
                maine(db, path)
            else:
                supply(db, d, key, path)
            db.execute("replace into imported values(?,?)", (name, str(path)))
