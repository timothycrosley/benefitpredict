"""Private, non-destructive NJ 2027 calculator alias reconciliation."""

import json
from collections import Counter
from pathlib import Path

from scripts.marketplace_kentucky import unique, urr
from scripts.national_nj import ROOT, build
from scripts.national_release import hashfile
from scripts.national_verify import require

PIN = "36de7485cc78790bbc1261c498695054b2793ef66a1f624311cc1baa2aeda6b2"
CARRIERS = {
    "91762": ("AmeriHealth", "AmeriHealth Ins Company of New Jersey"),
    "91661": ("Horizon", "Horizon Healthcare Services, Inc."),
    "37777": ("UnitedHealthcare", "UnitedHealthcare Insurance Company"),
}


def checked(folder):
    path = folder / "ids.json"
    require(hashfile(path) == PIN, "NJ identity review changed")
    review = json.loads(path.read_bytes())
    plans = review["plans"]
    for filename in ("nj27.pdf", "brochure.pdf"):
        require(
            hashfile(folder / filename) == review["sha256"][filename],
            "Changed NJ evidence",
        )
    state = build(folder / "nj27.pdf")
    approved = unique(
        (r for r in state["plans"] if r[0] in {v[0] for v in CARRIERS.values()}),
        lambda r: "NJ27-" + str(r[3]),
    )
    filings = {p: r for p, r in urr("NJ", 2027).items() if r["issuer"] in CARRIERS}
    require(
        set(plans) == set(filings)
        and len(plans) == len(approved) == 26
        and {r["local_id"] for r in plans.values()} == approved.keys(),
        "NJ alias universe",
    )
    require(
        hashfile(ROOT / "NJ.json") == review["sha256"]["NJ.json"],
        "NJ geography changed",
    )
    sites = {}
    for c in json.loads((ROOT / "NJ.json").read_bytes()):
        file = ROOT / "NJ27" / (c + ".json")
        require(hashfile(file) == review["sha256"][file.name], "NJ site input changed")
        for p in json.loads(file.read_bytes())["plans"]:
            if p["id"].startswith("NJ27-"):
                key = c, p["id"]
                require(
                    key not in sites and p["localId"] is True,
                    "Duplicate or non-local plan",
                )
                sites[key] = p
    targets = {}
    for pid, r in plans.items():
        local = r["local_id"]
        carrier, metal, name, base, hsa, _ = approved[local]
        filing = filings[pid]
        require(
            r["exchange"] == "Yes"
            and r["product"] == pid[:10]
            and pid[:5] == r["issuer"] == filing["issuer"]
            and r["filing"] == filing["submission"]
            and carrier == CARRIERS[pid[:5]][0] == r["carrier"]
            and name == r["name"] == filing["name"]
            and metal == r["metal"] == filing["metal"]
            and base == r["state_base_cents"],
            "NJ exact filing match failed",
        )
        amounts = [(base * f + 500) // 1000 for f in state["factors"]]
        for county in r["county"]:
            key = county, local
            s = sites.pop(key)
            require(
                (s["issuer"], s["metal"], s["name"], s["hsa"], s["type"])
                == (carrier, metal, name, hsa, "EPO")
                and len(amounts) == 51
                and s["rates"] == {"1": amounts},
                "NJ site schedule mismatch",
            )
            targets[key] = (
                pid,
                {
                    **r,
                    "sources": review["sources"],
                    "checked": review["checked"],
                    "rbis_hold": r["rbis_published"] == "No",
                },
                s["network"],
            )
    require(len(targets) == 516 and not sites, "NJ footprint changed")
    return targets


def reconcile(db, targets):
    offers = {
        (c, p): (issuer, carrier, name)
        for c, p, issuer, carrier, name in db.execute(
            "select county,plan,issuer,carrier,name from offering where state='NJ'"
        )
    }
    filings = db.execute(
        "select plan,carrier,name,submission from filing where state='NJ'"
    ).fetchall()
    counts = Counter(p for p, *_ in filings)
    exact = set(filings)
    rows = []
    for (county, local), (pid, r, label) in targets.items():
        reason = None
        if offers.get((county, local)) != ("NJ27-", r["carrier"], label):
            reason = "missing or changed local offering"
        elif (county, pid) in offers:
            reason = "target ID already present"
        elif (
            counts[pid] != 1
            or (pid, CARRIERS[r["issuer"]][1], r["name"], r["filing"]) not in exact
        ):
            reason = "ambiguous or missing exchange filing"
        rows.append(
            (
                county,
                local,
                pid,
                r["issuer"],
                r["filing"],
                "held" if reason else "verified",
                reason,
                json.dumps(
                    {
                        **r,
                        "review_sha": PIN,
                        "scope": "alias only; exclude network, benefits and participation inference",
                    },
                    sort_keys=True,
                ),
            )
        )
    return rows


def apply(db, folder):
    if not folder:
        saved = db.execute(
            "select version from imported where name='nj_identity'"
        ).fetchone()
        if not saved:
            return
        folder = saved[0]
    path = Path(folder).resolve()
    rows = reconcile(db, checked(path))
    with db:
        db.execute(
            """create table if not exists nj_identity(county,local_id,hios_id,issuer,filing,status,reason,evidence,primary key(county,local_id),unique(county,hios_id)) without rowid"""
        )
        db.execute("delete from nj_identity")
        db.executemany("insert into nj_identity values(?,?,?,?,?,?,?,?)", rows)
        db.execute("replace into imported values('nj_identity',?)", (str(path),))
