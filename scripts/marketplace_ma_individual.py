"""MA 2027 premium evidence audit. Never attach preliminary rates to offerings."""

import csv
import io
import json
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

from scripts.marketplace_ak_individual import GAZ_SHA, GAZETTEER, ZCTA_SHA
from scripts.marketplace_handoff import ARCHIVE, AREAS, RATES, checked
from scripts.marketplace_kentucky import urr
from scripts.marketplace_massachusetts import UHC_SHA
from scripts.marketplace_massachusetts_rates import PRIOR
from scripts.marketplace_newmexico import AGES
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

DISCOVERY = ROOT / "reports/national-coordination/discovery"
AREAS_DIR = DISCOVERY / "rbis-areas-v1-d03wgqdy"
RATES_DIR = DISCOVERY / "rbis-rates-v1-zc19vgg3"
GEO = Path("site/us/data/MA.json")
RAW = ROOT / "raw/parity20"
OFFICIAL_PIN = "4dff53f606f8b0cc0d440ef3e84e0707f86bba447cc1f261a64e8f4f2fdc0648"
STATUS = "preliminary only; no final rate or tobacco applicability verified"
CONFLICTS = {"31779MA0110003", "31779MA0110005"}
CATASTROPHIC = "31779MA0110151"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["state"] == "MA":
                yield row


def intersections(rows, prefix):
    places = defaultdict(set)
    held = set()
    for row in rows:
        county, z = row["GEOID_COUNTY_20"], row["GEOID_ZCTA5_20"]
        if not county.startswith("25") or not z or int(row["AREALAND_PART"]) <= 0:
            continue
        require(len(z) == 5 and z.isascii() and z.isdigit(), "MA ZCTA width")
        if z[:3] not in prefix:
            held.add((county, z))
        else:
            places[county, z[:3]].add(z)
    return places, held


def places():
    gaz = RAW / GAZETTEER
    cross = RAW / "zipcounty"
    require(
        hashfile(gaz) == GAZ_SHA
        and hashfile(cross) == ZCTA_SHA
        and hashfile(GEO)
        == "1a46d5ddc95b6f64ae3baab19aa05d82a827d4935cb0dec3b658e29b67f310af",
        "MA geographic inputs",
    )
    with ZipFile(gaz) as z, z.open(GAZETTEER.replace(".zip", ".txt")) as stream:
        counties = {
            r["GEOID"]: r["NAME"]
            for r in csv.DictReader(io.TextIOWrapper(stream), delimiter="|")
            if r["USPS"] == "MA"
        }
    prefix = {r["zip3"]: r["rating_area"] for r in read(AREAS_DIR / "rating_zip3.csv")}
    geo = json.loads(GEO.read_bytes())
    require(
        len(prefix) == 18
        and len(counties) == 14
        and counties.keys() == geo.keys()
        and all(geo[c][:2] == [name, prefix] for c, name in counties.items()),
        "MA county and ZIP3 coverage",
    )
    with cross.open(encoding="utf-8-sig") as f:
        result, held = intersections(csv.DictReader(f, delimiter="|"), prefix)
    require(
        len(result) == 45
        and sum(map(len, result.values())) == 564
        and {c for c, _ in result} == set(counties)
        and {z for _, z in result} == set(prefix)
        and held == {("25005", "02861")},
        "MA ZIP overlap",
    )
    return {(c, z): (prefix[z], sorted(zctas)) for (c, z), zctas in result.items()}


def schedule(rows):
    bands = {}
    for r in rows:
        k = r["hios_id"], r["area"], r["age_band"].replace("64 and over", "64+")
        require(
            k not in bands
            and k[2] in AGES
            and r["tobacco_rule"] == "No Preference"
            and not r["tobacco_monthly_cents"]
            and r["monthly_cents"].isdigit()
            and int(r["monthly_cents"]) > 0,
            "MA preliminary schedule conflict",
        )
        bands[k] = (int(r["monthly_cents"]), None, r["tobacco_rule"], r["source"])
    return bands


def audit(db, folder):
    area_meta = checked(AREAS_DIR, AREAS)
    rates_meta = checked(folder, RATES)
    require(
        area_meta["sha256"] == rates_meta["sha256"] == ARCHIVE,
        "MA preliminary provenance",
    )
    require(
        hashfile(PRIOR / "metadata.json") == OFFICIAL_PIN
        and hashfile(PRIOR / "inventory.json")
        == json.loads((PRIOR / "metadata.json").read_bytes())["files"]["inventory.json"]
        and hashfile(ROOT / "raw/national-coverage/ma2027/uhc3.xlsx") == UHC_SHA,
        "MA issuer evidence",
    )
    geo = places()
    roster = {
        r["plan_id"]: r for r in json.loads((PRIOR / "inventory.json").read_bytes())
    }
    filed = urr("MA", 2027)
    bands = schedule(read(folder / "rates.csv"))
    ids = {k[0] for k in bands}
    require(
        len(ids) == 5
        and ids == {p for p in filed if p.startswith("31779")}
        and bands.keys()
        == {(p, a, b) for p in ids for a, _ in geo.values() for b in AGES},
        "MA schedule completeness",
    )
    actual = {
        (p, a, b): (price, tobacco, rule, source)
        for p, a, b, price, tobacco, rule, source in db.execute(
            "select plan,area,band,cents,tobacco,rule,source from preliminary_rate where state='MA'"
        )
    }
    require(actual == bands, "MA preliminary table mismatch")
    official = {
        p
        for (p,) in db.execute(
            "select distinct plan from official_supply where state='MA'"
        )
    }
    require(
        len(official) == 12
        and {p[:5] for p in official} == {"59763", "88806"}
        and not ids & official,
        "MA official scope changed",
    )
    plans = {
        r["hios_id"]: r for r in read(AREAS_DIR / "plans.csv") if r["issuer"] == "31779"
    }
    require(
        plans.keys() == ids | {CATASTROPHIC} and CATASTROPHIC not in filed,
        "MA UHC scope",
    )
    covered = {
        (r["hios_id"], r["county"])
        for r in read(AREAS_DIR / "offerings.csv")
        if r["issuer"] == "31779"
        and r["network"] == "MAN001"
        and r["service_area"] == "MAS001"
        and r["partial"] == "0"
        and not r["zips"]
        and not r["rating_area"]
    }
    require(
        covered == {(p, c) for p in plans for c, _ in geo}, "MA preliminary geography"
    )
    result = []
    for pid, r in plans.items():
        template = roster[pid]
        require(
            template["source_sha"] == UHC_SHA
            and template["variant"] == pid + "-01"
            and template["network_id"] == r["network"] == "MAN001"
            and template["area_id"] == r["service_area"] == "MAS001"
            and r["published"] == "Yes"
            and r["exchange"] == "Both"
            and r["effective"] == "2027-01-01"
            and r["expiration"] == "2027-12-31",
            "MA plan scope",
        )
        reason = "missing filing and schedule"
        if pid in ids:
            require(
                filed[pid]["name"].replace("-X", "") == template["name"]
                and (template["name"] != r["name"]) == (pid in CONFLICTS),
                "MA title comparison",
            )
            reason = "conflicting plan names" if pid in CONFLICTS else STATUS
        detail = {
            "doi": template["name"],
            "rbis": r["name"],
            "source_sha": ARCHIVE,
            "doi_sha": UHC_SHA,
            "tobacco_applicability": None,
            "premium_ready": False,
            "zip_scope": "Land-bearing county and MA ZIP prefix pairs only. Not address eligibility.",
        }
        result.append(
            (
                pid,
                reason,
                sum(k[0] == pid for k in bands),
                json.dumps(detail, sort_keys=True),
            )
        )
    return result, [(c, z, a, json.dumps(zctas)) for (c, z), (a, zctas) in geo.items()]


def apply(db, folder):
    if folder is None:
        saved = db.execute(
            "select version from imported where name='ma_individual'"
        ).fetchone()
        if not saved:
            return
        folder = saved[0]
    review, prefixes = audit(db, Path(folder))
    with db:
        db.execute(
            "create table if not exists ma_schedule_review(plan primary key,reason,bands,detail) without rowid"
        )
        db.execute(
            "create table if not exists ma_zip_review(county,zip3,area,zctas,primary key(county,zip3)) without rowid"
        )
        db.execute("delete from ma_schedule_review")
        db.execute("delete from ma_zip_review")
        db.executemany("insert into ma_schedule_review values(?,?,?,?)", review)
        db.executemany("insert into ma_zip_review values(?,?,?,?)", prefixes)
        db.execute("replace into imported values('ma_individual',?)", (str(folder),))
