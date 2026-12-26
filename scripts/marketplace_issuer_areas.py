"""Admit only areas independently reproduced from all-plan filings or contracts."""

import json
import subprocess
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.marketplace_basket import geography
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

IL_PIN = "9d2cbfab855b6ceb7a390e0e1040d062456480f4a2b27f22287be7cbe8f24b5e"
BASE_PIN = "b46fa4c58183e74657e5a3ba33f463dbf087a66c4eaf3b5db893276b7842ae54"


def pdf(body, n):
    return " ".join(
        subprocess.check_output(
            ["pdftotext", "-layout", "-f", str(n), "-l", str(n), "-", "-"], input=body
        )
        .decode()
        .split()
    )


def areas(state, segment):
    counties = json.loads(Path("site/us/data", state + ".json").read_bytes())
    lookup = {r[0].removesuffix(" County").lower(): k for k, r in counties.items()}
    names = segment.replace(", and ", ", ").split(", ")
    require(
        len({name.strip().lower() for name in names}) == len(names), "Duplicate county"
    )
    return {lookup[name.strip().lower()] for name in names}


def illinois(path):
    require(hashfile(path) == IL_PIN, "Illinois evidence drift")
    info = json.loads(path.read_bytes())
    pins = json.loads(Path("scripts/il2027_sources.json").read_bytes())
    matched = {}
    for issuer, code in [("42529", "UHLC-134951297"), ("54322", "MCIN-134909414")]:
        name = code.lower() + ".zip"
        raw = ROOT / "raw/national-coverage/il2027" / name
        require(
            hashfile(raw) == pins[name] == info["sources"][name]["sha256"],
            "Changed filing",
        )
        with ZipFile(raw) as z:
            body = z.read(f"{code}/{code}.pdf")
        if issuer == "42529":
            require(
                "All plans will be available in the entire service area."
                in pdf(body, 23),
                "Availability statement",
            )
            scope = (
                pdf(body, 44).split("counties: ")[1].split(" Rate Change Summary:")[0]
            )
        else:
            scope = (
                pdf(body, 11)
                .split("All plans will be sold only in ")[1]
                .split(" counties,")[0]
            )
        counties = areas("IL", scope)
        plans = {
            key
            for key, r in info["plans"].items()
            if r["issuer"] == issuer
            and r["confidence"] == "issuer filing"
            and r["filing"] == code.lower()
        }
        matched[issuer] = (plans, counties, pins[name])
    return matched, info


def virginia(folder, review):
    data = json.loads((folder / "virginia.json").read_bytes())
    for key in ("forms.html", "eoc.pdf", "grid.pdf"):
        require(
            hashfile(review / key) == data["sources"][key]["sha256"],
            "Virginia issuer drift",
        )
    forms = (review / "forms.html").read_text()
    require(
        data["sources"]["eoc.pdf"]["url"] in forms
        and all(row["sbc_url"] in forms for row in data["designs"].values()),
        "Contract scope",
    )
    segment = (
        pdf((review / "eoc.pdf").read_bytes(), 36)
        .split("includes the following: ")[1]
        .split("Sussex.")[0]
        + "Sussex"
    )
    counties = areas("VA", segment)
    require(
        len(counties) == 37
        and all(not r["name_conflict"] for r in data["plans"].values()),
        "Plan identity",
    )
    return set(data["plans"]), counties, data["sources"]["eoc.pdf"]["sha256"]


def integrate(db, files):
    prior = db.execute(
        "select version from imported where name='area_controls'"
    ).fetchone()
    if not files and not prior:
        return
    il, va, benef = map(Path, files or json.loads(prior[0]))
    handoff = Path(
        db.execute(
            "select version from imported where name='preliminary_areas'"
        ).fetchone()[0]
    )
    scopes, details = illinois(il)
    scopes["25922"] = virginia(handoff, va)
    require(
        hashfile(benef / "metadata.json") == BASE_PIN
        and hashfile(benef / "base.parquet")
        == json.loads((benef / "metadata.json").read_bytes())["files"]["base.parquet"],
        "Benefit drift",
    )
    with duckdb.connect(config={"threads": 1}) as d, db:
        geography(d)
        rucc = dict(
            d.execute(
                "select county,rucc from geo where state in ('VA','IL')"
            ).fetchall()
        )
        db.execute(
            "create table if not exists design_check(plan primary key,candidate,detail)"
        )
        db.execute("delete from design_check")
        db.executemany(
            "insert into design_check values(?,?,?)",
            d.execute(
                "select plan_id,candidate_2027,to_json(r) from read_parquet(?) r",
                [str(benef / "base.parquet")],
            ).fetchall(),
        )
        pairs = set(
            db.execute(
                "select plan,county,rating_area from preliminary_area where state='IL'"
            )
        )
        require(
            pairs == {(r["hios_id"], r["county"], r["area"]) for r in details["links"]},
            "Illinois geographic discrepancy",
        )
        for issuer, (plans, counties, sha) in scopes.items():
            state = "VA" if issuer == "25922" else "IL"
            support = {(pid, county) for pid in plans for county in counties}
            require(
                len(support) == {"25922": 481, "42529": 558, "54322": 16}[issuer],
                "Unexpected area",
            )
            rows = db.execute(
                """select plan,county,detail from preliminary_area join preliminary_plan using(plan,state)
             where issuer=? and partial=0""",
                (issuer,),
            ).fetchall()
            require(
                support == {(plan, county) for plan, county, _ in rows},
                "Preliminary mismatch",
            )
            for plan in plans:
                r = db.execute(
                    "select distinct carrier,submission from filing where state=? and plan=?",
                    (state, plan),
                ).fetchall()
                require(len(r) == 1, "Missing filing " + plan)
                carrier, submission = r[0]
                plan_data = json.loads(
                    next(detail for pid, _, detail in rows if pid == plan)
                )
                has = state == "VA"
                if has:
                    terms = db.execute(
                        "select detail from issuer_grid where variant=? and conflict=0",
                        (plan + "-01",),
                    ).fetchone()
                    require(terms, "Missing issuer grid")
                    db.execute(
                        "insert into official_benefit values(?,?)", (plan, terms[0])
                    )
                db.execute(
                    "insert into catalog values(?,2027,?,?,null,null,null)",
                    (state, plan, carrier),
                )
                for county in counties:
                    db.execute(
                        "insert into offering values(?,?,?,?,?,null,null,null,'issuer service area corroborated by preliminary CMS',0,0,0,0,256)",
                        (state, county, plan, issuer, carrier),
                    )
                    db.execute(
                        "insert into official_supply values(?,?,?,?,?,null,?,0,'unverified',?,?,0,?)",
                        (
                            state,
                            county,
                            plan,
                            plan_data["name"],
                            plan_data["metal"],
                            has,
                            sha,
                            rucc[county],
                            submission,
                        ),
                    )
                    db.execute(
                        "insert into listing_proof values(?,?,?)",
                        (
                            plan,
                            county,
                            json.dumps(
                                {
                                    "plan": plan_data,
                                    "issuer_sha": sha,
                                    "reviewed_scope": "county service area only",
                                }
                            ),
                        ),
                    )
                    for metric in ["2027_listing"] + (
                        ["official_benefit_link"] if has else []
                    ):
                        db.execute(
                            "insert or ignore into contribution values(?,?,'discovery',?)",
                            (metric, plan + "/" + county, sha),
                        )
        db.execute(
            "replace into imported values('area_controls',?)",
            (json.dumps([str(il), str(va), str(benef)]),),
        )
