"""County corroboration and price linkage with no direct participation claims."""

import json
import subprocess
from pathlib import Path

import duckdb

from scripts.marketplace_basket import geography
from scripts.marketplace_extensions import validate_files
from scripts.national_breadth import STAGE
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

GUIDE = "3eedfc10cbd7e2b3034d65dc17ecab0eea801cda50fed5442da708b169c48995"
PRIOR = {
    "CT": (
        "4137a6cc9994cb3f5bf8585b4899e896d2ac9fa2b3446fdf1118f900d4fb2ae1",
        "b7908d956aa5ac16e9f00ff9aba18f500dbe046ee6e52ac3c476ac24058fd86a",
    ),
    "NM": (
        "c333be6fc857b232a3963d28b2044daa6fe0612366d51c10ea6e583e48316528",
        "ecddf067237a627d5c28fc87b9421195206dd88970a2fd1de93b36d6d8c8529f",
    ),
    "KY": (
        "2001255871160b2f25676a128e2199a909cef808dc2f49b43550f6e59e42c3fe",
        "9436d8670355a6d3fb52e2bee3f5d39814c1943433343de5afba71e279208859",
    ),
}


def ky(db, d, review):
    require(
        hashfile(review)
        == "934aa9540ca67a5c3309c3038ec38ff04ca77e6c170fd6628b78486908db5aea",
        "Anthem scope changed",
    )
    anthem = {r["hios_id"]: r for r in json.loads(review.read_bytes())["plans"]}
    path = Path("site/us/premiums/KY2027.json")
    require(hashfile(path) == GUIDE, "Kentucky issuer list changed")
    guide = json.loads(path.read_bytes())["counties"]
    geography(d)
    rucc = dict(d.execute("select county,rucc from geo where state='KY'").fetchall())
    accepted = 0
    for pid, doc in db.execute(
        "select plan,detail from filing_review where state='KY'"
    ):
        filing = json.loads(doc)
        name = filing.get("network", "Ambetter")
        expected = {
            c
            for c, v in guide.items()
            if any(
                r.get("network") in (name, "Pathway HMO and Transition HMO")
                if name != "Ambetter"
                else r["name"].startswith("Ambetter")
                for r in v["carriers"]
            )
        }
        area, network, data = db.execute(
            "select service_area,network,detail from preliminary_plan where state='KY' and plan=?",
            (pid,),
        ).fetchone()
        places = {
            c
            for (c,) in db.execute(
                "select county from preliminary_area where plan=? and not partial",
                (pid,),
            )
        }
        require(
            json.loads(data)["name"].replace("$0 Rx Options", "0 Rx Options")
            == filing["name"],
            "KY issuer name",
        )
        if pid in anthem:
            r = anthem[pid]
            require(
                places == set(r["matching_counties"])
                and r["service_area"] == area
                and network == r["network"]
                and name == r["doi_network"],
                "Anthem network drift",
            )
        else:
            require(
                filing["base_sbc"].endswith("/" + pid + "-01.pdf")
                and pid.startswith("72001KY"),
                "Ambetter identity",
            )
        if name == "Pathway Transition HMO":
            continue
        require(
            places == expected
            and len(places) == (120 if name == "Pathway HMO" else 108),
            "KY coverage disagreement",
        )
        carrier = db.execute(
            "select carrier from filing where plan=?", (pid,)
        ).fetchone()[0]
        db.execute(
            "insert into catalog values('KY',2027,?,?,null,?,null)",
            (pid, carrier, name),
        )
        for county in places:
            db.execute(
                "insert into offering values('KY',?,?,?,?,null,?,null,'state map and preliminary CMS service area',0,0,0,0,256)",
                (county, pid, pid[:5], carrier, name),
            )
            db.execute(
                "insert into official_supply values('KY',?,?,?,?,null,0,0,'unverified',?,?,0,?)",
                (
                    county,
                    pid,
                    filing["name"],
                    filing["metal"],
                    GUIDE,
                    rucc[county],
                    filing["submission"],
                ),
            )
            db.execute("insert into listing_proof values(?,?,?)", (pid, county, data))
            db.execute(
                "insert or ignore into contribution values('2027_listing',?,'discovery',?)",
                (pid + "/" + county, GUIDE),
            )
            accepted += 1
    require(accepted == 4056, "KY admission total")


def match(db, d, score, routes):
    from scripts.marketplace_continuity import EVIDENCE

    q = d.execute
    d.read_parquet(str(score / "services.parquet")).create_view("base_services")
    db.execute(
        "create table if not exists supply_route(plan,county,network,basis,sha,primary key(plan,county,sha)) without rowid"
    )
    db.execute("delete from supply_route")
    for state, issuer, name in [
        ("KY", "36239", "Pathway HMO"),
        ("NM", "75605", "Blue Community HMO"),
        ("CT", "86545", "Pathway"),
    ]:
        folder = STAGE / state
        validate_files(
            folder, dict(zip(("plans.parquet", "prices.parquet"), PRIOR[state]))
        )
        ids = dict(
            db.execute(
                """select distinct plan,name from offering where issuer=? and state=?""",
                (issuer, state),
            )
        )
        for pid, network, label in q(
            """select distinct plan_id,network,network_name from read_parquet(?) where year=2026 and plan_id in (from unnest(?)) and network is not null""",
            [str(folder / "plans.parquet"), list(ids)],
        ).fetchall():
            if name not in label or "Enhanced" in label:
                continue
            if state == "NM":
                contract, sha = db.execute(
                    "select json_extract(detail,'$.contract'),json_extract(detail,'$.contract_sha') from listing_proof where plan=? limit 1",
                    (pid,),
                ).fetchone()
                path = ROOT / "raw/national-coverage/nm2027-books" / Path(contract).name
                require(
                    hashfile(path) == sha
                    and b"www.bcbsnm.com/bluecomm"
                    in subprocess.check_output(
                        ["pdftotext", "-f", "1", "-l", "3", path, "-"]
                    ),
                    "NM contract",
                )
            else:
                require(ids[pid] == name, "Plan network label")
            observed = {
                r[0]
                for r in q(
                    "select distinct unnest(sources) from read_parquet(?) where network=?",
                    [str(folder / "prices.parquet"), network],
                ).fetchall()
            }
            if state == "KY":
                route = routes[pid]
                require(route["prior_label"] == label, "Prior network")
                allowed = set(route["files"].values())
            else:
                allowed = {
                    r[0]
                    for r in db.execute(
                        "select sha from evidence where plan=? and basis in ('exact','product only','product and named network')",
                        (pid,),
                    )
                }
            require(observed and observed <= allowed, "Rate source identity " + pid)
            basis = EVIDENCE if state != "NM" else "inferred product match"
            for c, services, neg, choices in q(
                """select county,count(*),countif(negotiated>0),countif(negotiated>=3)
                from base_services semi join (select county from read_parquet(?) where year=2026 and plan_id=? and network=?) using(county)
                where state=? and network=? group by county""",
                [str(folder / "plans.parquet"), pid, network, state, network],
            ).fetchall():
                if not db.execute(
                    "select 1 from offering where plan=? and county=?", (pid, c)
                ).fetchone():
                    continue
                db.execute(
                    "update offering set network=?,name=?,basis=?,services=?,negotiated=? where plan=? and county=?",
                    (network, name, basis, services, neg, pid, c),
                )
                db.execute(
                    "update official_supply set choices=? where plan=? and county=?",
                    (choices, pid, c),
                )
                db.execute(
                    "update catalog set network=?,name=?,basis=? where plan=? and year=2027",
                    (network, name, basis, pid),
                )
                db.executemany(
                    "insert into supply_route values(?,?,?,?,?)",
                    [(pid, c, network, basis, h) for h in observed],
                )
                if state == "KY":
                    db.execute(
                        "insert or ignore into contribution values('supplemental_inferred',?,'discovery',?)",
                        (pid + "/" + c, GUIDE),
                    )


def augment(db, folders):
    prior = db.execute(
        "select version from imported where name='additional_markets'"
    ).fetchone()
    if not folders and not prior:
        return
    review, route = map(Path, folders or json.loads(prior[0]))
    require(
        hashfile(route)
        == "2173851c1f5b8a8169b660474766fa3099d37cc0d4fdbdbbf7eacce0d1999efe",
        "Discovery route change",
    )
    score = Path(
        db.execute("select version from imported where name='score'").fetchone()[0]
    )
    with (
        db,
        duckdb.connect(
            config={
                "threads": 2,
                "memory_limit": "2GB",
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        ky(db, d, review)
        match(db, d, score, json.loads(route.read_bytes())["plans"])
        db.execute(
            "replace into imported values('additional_markets',?)",
            (json.dumps([str(review), str(route)]),),
        )
