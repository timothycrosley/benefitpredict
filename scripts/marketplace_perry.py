"""Private Perry County correction from the state age tables and county exhibits."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import duckdb

from scripts.national_pa import US, matrix, national_highmark, schedules
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

PINS = {
    "highmark": "465ba06b08d065c6ffe1cc224d27968d09cab83f1bc7713879ee961e0d2007e2",
    "upmchn": "94bcbc6c5bdf9598452ec1af25d9bb7776fd0baa0a1e3fb7dfecdccfcd330cd6",
}


def build(paths):
    data = US / "data"
    counties = json.loads((data / "PA.json").read_bytes())
    county = {
        n.removesuffix(" County").lower(): (f, a) for f, (n, a, _) in counties.items()
    }

    def plans(fips):
        return {
            r["id"]: r
            for r in json.loads((data / "PA27" / (fips + ".json")).read_bytes())[
                "plans"
            ]
        }

    prior = plans("42099")
    controls = [plans(c) for c in ("42075", "42043", "42041")]
    added = {}
    for key, path in zip(PINS, paths, strict=True):
        require(hashfile(path) == PINS[key], "Filing changed")
        raw = subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)
        for row, fips, area, band, page in matrix(
            path, key, raw.split("\f"), county, schedules(raw)
        ):
            if fips != "42099":
                continue
            pid = row["id"]
            require(
                pid not in prior
                and pid not in added
                and area == "9"
                and all(r[pid]["rates"][area] == band for r in controls),
                "Perry rate disagreement",
            )
            p = controls[0][pid]
            require(
                all(p[k] == row[k] for k in ("id", "metal", "type", "issuer")),
                "Product drift",
            )
            if key == "highmark":
                require(
                    national_highmark.group(pid, "Perry")
                    == national_highmark.group(pid, "Lebanon"),
                    "Regional benefits differ",
                )
            require(
                p["links"]["County rates"].endswith(
                    key + "-rate-change-decision-indv-mkt.pdf#page=" + str(page)
                ),
                "Page drift",
            )
            added[pid] = {"plan": p, "page": page, "sha": PINS[key], "county": fips, "year": 2027}
    require(len(added) == 36 and len(prior) == 28, "Perry scope")
    with reservation(5000000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="pa-perry-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        (out / "supplement.json").write_text(json.dumps(added, sort_keys=True))
        print(out, hashfile(out / "supplement.json"))


def apply(db, path):
    from scripts.marketplace_basket import geography
    from scripts.marketplace_newmexico import AGES

    if path is None:
        saved = db.execute("select version from imported where name='perry'").fetchone()
        if not saved:
            return
        path = Path(saved[0])
    require(
        hashfile(path / "supplement.json")
        == "531680dbbfcff2cbf474942c238b6e7ca6290e30a12813096e3b74f1c4987626",
        "Changed Perry supplement",
    )
    with duckdb.connect() as d:
        geography(d)
        rucc = d.execute("select rucc from geo where county='42099'").fetchone()[0]
    added = json.loads((path / "supplement.json").read_bytes())
    require(
        set(added)
        == {
            pid
            for (pid,) in db.execute(
                "select plan from preliminary_area where state='PA' and county='42099' and not partial"
            )
        },
        "Perry keys",
    )
    with db:
        db.execute("replace into imported values('perry',?)", (str(path),))
        for pid, r in added.items():
            plan = r["plan"]
            db.execute(
                "insert into offering values('PA','42099',?,?,?,null,?,null,'PA approved county matrix',0,0,0,0,256)",
                (pid, pid[:5], plan["issuer"], plan["network"]),
            )
            db.execute(
                "insert into official_supply values('PA','42099',?,?,?,null,?,1,'unverified',?,?,0,null)",
                (
                    pid,
                    plan["name"],
                    plan["metal"],
                    bool(plan["benefits"]),
                    r["sha"],
                    rucc,
                ),
            )
            db.execute(
                "insert into listing_proof values(?,'42099',?)", (pid, json.dumps(r))
            )
            if plan["benefits"]:
                db.execute(
                    "insert into official_benefit values(?,?)", (pid, json.dumps(plan))
                )
            db.executemany(
                "insert into issuer_rate values(?,'42099',?,?,?)",
                [
                    (
                        pid,
                        band,
                        cents,
                        json.dumps({"sha": r["sha"], "area": "9", "page": r["page"]}),
                    )
                    for band, cents in zip(AGES, plan["rates"]["9"], strict=True)
                ],
            )
            for metric in ["2027_listing", "official_age_schedule"] + (
                ["official_benefit_link"] if plan["benefits"] else []
            ):
                db.execute(
                    "insert or ignore into contribution values(?,?,'discovery',?)",
                    (metric, pid + "/42099", r["sha"]),
                )
        db.execute(
            "update offering set weight=weight*28/64 where county='42099' and prior is not 'PA approved county matrix'"
        )
        db.execute(
            "update offering set weight=(select avg(weight) from offering where county='42099' and prior is not 'PA approved county matrix') where county='42099' and prior='PA approved county matrix'"
        )


if __name__ == "__main__":
    build(list(map(Path, sys.argv[1:])))
