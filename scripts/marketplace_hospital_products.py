"""Attach independently checked hospital basket evidence at product scope only."""

import json
from pathlib import Path

from scripts.marketplace_maternity import verify_maternity
from scripts.marketplace_ne_billing import verify
from scripts.national_release import hashfile
from scripts.national_verify import require

NE_REPORT = "6bbf5102186a29ae6c22bd5891ba9d5b7353c69b8ec9a9c69e9a304a6a4d0965"


def attach(db, state, issuer, directory, report, rows, proof):
    sites = {(s["plan_id"], s["county"], s["npi"]): s for s in report["sites"]}
    require(len(sites) == len(report["sites"]) and sites, "Duplicate site")
    for npi, ccn in {(s["npi"], s["ccn"]) for s in report["sites"]}:
        require(verify_maternity(npi, ccn), "Maternity site capability unverified")
    keys = set()
    pairs = set()
    network = f"{issuer}:{state}:EXGN"
    for r in rows:
        pid, c, npi, code = (r[k] for k in ("plan_id", "county", "npi", "code"))
        site = sites[pid, c, npi]
        sha = r["sha256"]
        require(
            pid.startswith(issuer + state)
            and c in report["plans"][pid]["counties"]
            and all(site[k] == r[k] for k in ("ccn", "observed", "tier"))
            and r["state"] == state
            and code in {"MS-DRG-788", "MS-DRG-807"}
            and r["basket_unit"] == "True"
            and (pid, c, code) not in keys,
            "Site or admission mismatch",
        )
        keys.add((pid, c, code))
        if (pid, c) not in pairs:
            require(
                db.execute(
                    """update offering set network=?,basis='inferred product match'
            where state=? and issuer=? and plan=? and county=? and prior='missing route'
            and services=0 and (network is null or (network=? and basis='inferred product match'))""",
                    (network, state, issuer, pid, c, network),
                ).rowcount
                == 1,
                "Conflicting existing route",
            )
            pairs.add((pid, c))
            db.execute(
                "insert into supply_route values(?,?,?,'inferred product match',?) on conflict do nothing",
                (pid, c, network, sha),
            )
            require(
                db.execute(
                    "select network,basis from supply_route where plan=? and county=? and sha=?",
                    (pid, c, sha),
                ).fetchone()
                == (network, "inferred product match"),
                "Inconsistent route",
            )
            db.execute(
                "update catalog set network=?,basis='inferred product match' where year=2027 and plan=?",
                (network, pid),
            )
            db.execute(
                "insert or ignore into evidence values(?,?,'inferred product match')",
                (pid, sha),
            )
            db.execute("insert or ignore into term_plan values(?,?)", (sha, pid))
        require(
            db.execute(
                """update facility set route=?,routed=1 where state=? and county=? and plan=? and npi=?
            and code=? and cents=? and sha=? and tier=? and updated=? and directory_sha=? and basket=1
            and ((route is null and routed=0) or (route=? and routed=1))""",
                (
                    network,
                    state,
                    c,
                    pid,
                    npi,
                    code,
                    int(r["cents"]),
                    sha,
                    r["tier"],
                    r["observed"],
                    directory,
                    network,
                ),
            ).rowcount
            == 1,
            "Missing or conflicting facility evidence",
        )
        db.execute(
            "insert or ignore into hospital_unit values(?,?,?,?,?,?,1,0)",
            (state, c, pid, network, code, sha),
        )
        db.execute(
            "insert or ignore into contribution values('admission_inferred',?,'discovery',?)",
            (f"{pid}/{c}/{code}", proof),
        )
    require(
        db.execute(
            "select count(*) from hospital_unit where network=? and basket=1 and prior=0",
            (network,),
        ).fetchone()[0]
        == len(keys),
        "Inconsistent admissions",
    )


def apply(db, folder):
    if not folder:
        prior = db.execute(
            "select version from imported where name='ne_admissions'"
        ).fetchone()
        if not prior:
            return
        folder = Path(prior[0])
    path = folder / "report.json"
    require(hashfile(path) == NE_REPORT, "Changed Nebraska independent verification")
    report = json.loads(path.read_bytes())
    for source, digest in report["inputs"].items():
        require(hashfile(Path(source)) == digest, "Changed Nebraska source")
    (handoff,) = [
        Path(k).parent for k in report["inputs"] if k.endswith("/opportunities.csv")
    ]
    (directory,) = [v for k, v in report["inputs"].items() if "/clinicians-" in k]
    rows, _ = verify(handoff)
    with db:
        # A directory address alone does not establish a delivery unit at that site.
        require(
            len(rows) == 60 and directory and len(report["sites"]) == 30,
            "NE proof drift",
        )
        db.execute("delete from supply_route where network='73102:NE:EXGN'")
        db.execute("delete from admission_hold where network='73102:NE:EXGN'")
        db.executemany(
            """insert into admission_hold values('NE',?,?,'73102:NE:EXGN',?,?,1,0,
            'maternity service location unverified')""",
            [(r["county"], r["plan_id"], r["code"], r["sha256"]) for r in rows],
        )
        db.execute("replace into imported values('ne_admissions',?)", (str(folder),))


def alabama(db, folder):
    from scripts.marketplace_al_plans import audit

    if not folder:
        prior = db.execute(
            "select version from imported where name='al_admissions'"
        ).fetchone()
        if not prior:
            return
        folder = Path(prior[0])
    path = folder / "report.json"
    require(
        hashfile(path)
        == "3ea4b48b214c02ea9c4fed5a0d4dfcbda79dd6a7d5c7bb4d5fd5793eccfb16e4",
        "Changed Alabama review",
    )
    report = json.loads(path.read_bytes())
    require(json.loads(json.dumps(audit())) == report, "Alabama verification mismatch")
    (directory,) = [v for k, v in report["inputs"].items() if "/clinicians-" in k]
    (handoff,) = [
        Path(k).parent for k in report["inputs"] if k.endswith("/opportunities.csv")
    ]
    with db:
        attach(db, "AL", "69461", directory, report, report["rows"], str(handoff))
        db.execute("replace into imported values('al_admissions',?)", (str(folder),))
