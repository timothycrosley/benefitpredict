"""Admit independently corroborated Illinois county listings only, without prices."""

import json
from collections import Counter
from pathlib import Path

import duckdb

from scripts.marketplace_basket import geography
from scripts.marketplace_illinois_areas import AMB, AREAS, BROCHURE, CACHE, STATE
from scripts.marketplace_kentucky import unique
from scripts.national_release import hashfile
from scripts.national_verify import require

PIN = "17d8cc3417b4a25e9b38121deb03f2fc351aec745f39cc5ae4199fdccaee00db"
OSCAR = "67a711a1a396c6dc7c6a6beae52af60f8486283ae80fa70ffba5e5b9d2bf20d3"
CARRIERS = {
    "11574": "Oscar Health Plan, Inc.",
    "27833": "Celtic Insurance Company",
    "36096": "Blue Cross Blue Shield of Illinois",
}
PREVIOUS = {"42529", "54322"}
LABEL = "Illinois issuer and state county scope corroborated by preliminary CMS"


def eligible(row, oscar):
    issuer = row["issuer"]
    if issuer in PREVIOUS:
        return False, "existing issuer admission"
    if not row["all_candidates_agree"]:
        return False, "finer service area"
    if row["name"] != row["rbis_name"]:
        return False, "filing name mismatch"
    if issuer == "36096":
        if row["network"] == "ILN009" and row["name"].startswith(
            "Blue Choice Preferred "
        ):
            return True, "Blue Choice Preferred PPO"
        if row["network"] == "ILN003" and row["name"].startswith("MyBlue Plus "):
            return True, "MyBlue Plus POS"
        return False, "HMO network county scope unverified"
    if issuer == "27833" and row["network"] == "ILN001":
        require(
            (row["county"] == "17031") == (row["service_area"] == "ILS002")
            and row["service_area"] in ("ILS001", "ILS002"),
            "Celtic county mismatch",
        )
        return True, "Ambetter Open"
    if issuer == "11574":
        p = oscar["plans"][row["hios_id"]]
        if p["name_conflict"] or p["name"] != row["name"]:
            return False, "issuer grid name conflict"
        require(
            (row["network"], row["service_area"], p["area"])
            in {
                ("ILN001", "ILS001", "Oscar Chicago Choice"),
                ("ILN002", "ILS002", "Oscar Chicago Select"),
            },
            "Oscar service area",
        )
        return True, p["area"]
    return False, "unverified network"


def benefits(db, accepted, oscar):
    pins = Path("scripts/national_il_ambetter_sources.json")
    require(
        hashfile(pins)
        == "7e6facde37f94360ef76c0d0ebe510ec30bbb9cf5b365e11949e469fef3f9fc0",
        "Celtic SBC pins",
    )
    checks = json.loads(pins.read_bytes())
    terms = {}
    for r in json.loads(AMB.read_bytes())["plans"]:
        if r["variant"] != "Base":
            continue
        for vid, url in [(r["id"], r["source"]), *r["also"]]:
            pid = vid[:-3]
            require(
                pid not in terms
                and vid == pid + "-01"
                and url
                == accepted[pid]["issuer_sbc"]
                == f"https://api.centene.com/SBC/2027/{vid}.pdf"
                and r["name"] == "Ambetter " + accepted[pid]["name"]
                and r["benefits"],
                "Celtic exact ID",
            )
            terms[pid] = {
                **r,
                "id": vid,
                "source": url,
                "source_sha": checks[vid],
                "also": [],
            }
    for pid, r in accepted.items():
        if r["issuer"] != "11574":
            continue
        vid = pid + "-01"
        proof = oscar["sources"]["grid.pdf"]
        data = db.execute(
            "select detail,document from issuer_grid where plan=? and variant=? and conflict=0",
            (pid, vid),
        ).fetchone()
        require(data and data[1] == proof["sha256"], "Missing Oscar base grid")
        grid = json.loads(data[0])
        require(
            grid == oscar["designs"][vid]
            and grid["name"] == r["name"]
            and grid["plan_id"] == pid
            and grid["terms"],
            "Oscar grid drift",
        )
        terms[pid] = {**grid, "source": proof["url"], "source_sha": proof["sha256"]}
    require(
        Counter(p[:5] for p in terms) == {"27833": 25, "11574": 15}, "Benefit crosswalk"
    )
    return terms


def prepare(db, folder):
    path = folder / "review.json"
    require(
        hashfile(path) == PIN and hashfile(AREAS / "illinois.json") == OSCAR,
        "IL review changed",
    )
    review = json.loads(path.read_bytes())
    oscar = json.loads((AREAS / "illinois.json").read_bytes())
    for file, sha in review["inputs"].items():
        require(hashfile(Path(file)) == sha, "Changed IL evidence")
    for source in review["sources"]:
        require(
            hashfile(CACHE / source["file"]) == source["sha256"],
            "Changed issuer source",
        )
    candidates = unique(review["pairs"], lambda r: (r["hios_id"], r["county"]))
    areas = {
        (p, c): a
        for p, c, a in db.execute(
            "select plan,county,rating_area from preliminary_area where state='IL' and partial=0 and coalesce(zips,'')=''"
        )
    }
    require(
        areas == {k: r["rating_area"] for k, r in candidates.items()}
        and len(areas) == 2270,
        "IL preliminary geography",
    )
    plans = {
        pid: json.loads(data)
        for pid, data in db.execute(
            "select plan,detail from preliminary_plan where state='IL'"
        )
    }
    filings = unique(
        db.execute("select plan,carrier,name,submission from filing where state='IL'"),
        lambda r: r[0],
    )
    leads = set(db.execute("select plan,county from design_lead"))
    require(
        leads
        == {
            k
            for k, r in candidates.items()
            if r["issuer"] == "36096" and r["network"] in ("ILN009", "ILN003")
        }
        and len(leads) == 846,
        "BCBSIL contract scope",
    )
    require(
        {(r["plan_id"], r["county"]) for r in oscar["leads"]}
        == {k for k, r in candidates.items() if r["issuer"] == "11574"},
        "Oscar footprint",
    )
    accepted = []
    held = []
    for (pid, c), r in candidates.items():
        plan = plans[pid]
        issuer = r["issuer"]
        require(
            issuer == pid[:5] == plan["issuer"]
            and all(plan[k] == r[k] for k in ("network", "service_area", "state"))
            and plan["published"] == "Yes"
            and plan["name"] == r["rbis_name"],
            "Preliminary identity mismatch",
        )
        if issuer in PREVIOUS:
            continue
        require(
            filings[pid] == (pid, CARRIERS[issuer], r["name"], r["filing"]),
            "Filing identity mismatch",
        )
        ok, reason = eligible(r, oscar)
        if not ok:
            held.append((pid, c, reason))
            continue
        evidence = {k: v for k, v in r.items() if k != "initial_age21_cents"}
        evidence.update(
            scope="county listing only; ZIP and final premiums unverified",
            network_label=reason,
            review_sha=PIN,
            regulator_url=review["state_reference"],
            regulator_sha=review["inputs"][str(STATE / "analysis.pdf")],
            filing_sha=review["inputs"][str(STATE / (r["serff"].lower() + ".zip"))],
            source_manifest=str(path),
            preliminary_sha=review["inputs"][str(AREAS / "offerings.csv")],
        )
        if issuer == "36096":
            evidence["issuer_sha"] = review["inputs"][str(BROCHURE)]
        if issuer == "11574":
            evidence["issuer_sha"] = oscar["sources"]["grid.pdf"]["sha256"]
        if issuer == "27833":
            evidence["issuer_sha"] = next(
                s["sha256"] for s in review["sources"] if s["file"] == "counties.html"
            )
        accepted.append((pid, c, plan["metal"], evidence))
    require(
        Counter(p[:5] for p, _, _, _ in accepted)
        == {"27833": 597, "36096": 846, "11574": 50}
        and len(held) == 203,
        "IL admission drift",
    )
    terms = benefits(db, {pid: r for pid, _, _, r in accepted}, oscar)
    return accepted, held, terms


def merge(db, folder, accepted, held, terms, rucc):
    with db:
        db.execute(
            "create table if not exists il_area_hold(plan,county,reason,primary key(plan,county)) without rowid"
        )
        db.execute("delete from il_area_hold")
        db.executemany("insert into il_area_hold values(?,?,?)", held)
        for pid, t in terms.items():
            db.execute(
                "insert or ignore into official_benefit values(?,?)",
                (pid, json.dumps(t)),
            )
            require(
                json.loads(
                    db.execute(
                        "select terms from official_benefit where plan=?", (pid,)
                    ).fetchone()[0]
                )
                == t,
                "Existing terms conflict",
            )
            db.execute(
                "insert or ignore into source values(?,?)",
                (t["source"], t["source_sha"]),
            )
        seen = set()
        for pid, c, metal, r in accepted:
            carrier = CARRIERS[pid[:5]]
            label = r["network_label"]
            if pid not in seen:
                old = db.execute(
                    "select carrier,name from catalog where state='IL' and year=2027 and plan=?",
                    (pid,),
                ).fetchall()
                require(not old or old == [(carrier, label)], "Catalog conflict")
                if not old:
                    db.execute(
                        "insert into catalog values('IL',2027,?,?,null,?,null)",
                        (pid, carrier, label),
                    )
                seen.add(pid)
            existing = db.execute(
                "select prior from offering where state='IL' and plan=? and county=?",
                (pid, c),
            ).fetchone()
            require(not existing or existing == (LABEL,), "Existing IL offering")
            if not existing:
                db.execute(
                    "insert into offering values('IL',?,?,?,?,null,?,null,?,0,0,0,0,256)",
                    (c, pid, pid[:5], carrier, label, LABEL),
                )
            db.execute(
                "insert or ignore into official_supply values('IL',?,?,?,?,null,?,0,'unverified',?,?,0,?)",
                (c, pid, r["name"], metal, pid in terms, PIN, rucc[c], r["filing"]),
            )
            require(
                db.execute(
                    "select sha,premium_ready,zip_status from official_supply where state='IL' and county=? and plan=?",
                    (c, pid),
                ).fetchone()
                == (PIN, 0, "unverified"),
                "Existing IL supply conflict",
            )
            db.execute(
                "insert or ignore into listing_proof values(?,?,?)",
                (pid, c, json.dumps(r)),
            )
            require(
                json.loads(
                    db.execute(
                        "select detail from listing_proof where plan=? and county=?",
                        (pid, c),
                    ).fetchone()[0]
                )
                == r,
                "Listing conflict",
            )
            db.execute(
                "insert or ignore into contribution values('2027_listing',?,'discovery',?)",
                (pid + "/" + c, PIN),
            )
            if pid in terms:
                db.execute(
                    "insert or ignore into contribution values('official_benefit_link',?,'discovery',?)",
                    (pid + "/" + c, terms[pid]["source_sha"]),
                )
        db.execute("replace into imported values('il_areas',?)", (str(folder),))


def apply(db, folder):
    if not folder:
        old = db.execute(
            "select version from imported where name='il_areas'"
        ).fetchone()
        if not old:
            return
        folder = old[0]
    path = Path(folder).resolve()
    accepted, held, terms = prepare(db, path)
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d:
        geography(d)
        rucc = dict(
            d.execute("select county,rucc from geo where state='IL'").fetchall()
        )
    merge(db, path, accepted, held, terms, rucc)
