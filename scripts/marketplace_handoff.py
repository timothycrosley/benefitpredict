"""Pin the preliminary RBIS packages and isolate them from admitted listings."""

import csv
import json
from pathlib import Path

from scripts.national_release import hashfile
from scripts.national_verify import require

ARCHIVE = "6852b4888639f26b078af712da05c22c9527eddc25dfe416fa5fbb13d1925887"
AREAS = "f3db83fcf7e7cf93e55ba9a2442ac992d51e2eb714038da09852d79363bf65b4"
RATES = "4b40b28e2795f9ca056504b47b569aac58d63ec0b071df96276d995a16d51c53"


def checked(folder, pin):
    path = folder / "manifest.json"
    require(
        pin in (AREAS, RATES) and hashfile(path) == pin, "Preliminary package changed"
    )
    data = json.loads(path.read_bytes())
    require(data["sha256"] == ARCHIVE, "RBIS archive mismatch")
    files = data["files"] if pin == AREAS else {"rates.csv": data["rates_sha256"]}
    for name, digest in files.items():
        require(hashfile(folder / name) == digest, "Changed RBIS input " + name)
    return data


def rows(path):
    with path.open(newline="", encoding="utf-8-sig") as f:
        yield from csv.DictReader(f)


def import_review(db, handoff):
    if not handoff:
        return
    areas, rates = map(Path, handoff)
    checked(areas, AREAS)
    checked(rates, RATES)
    plans = {r["hios_id"]: r for r in rows(areas / "plans.csv")}
    require(len(plans) == 996, "Incomplete RBIS plans")
    prices = []
    schedules = {}
    for r in rows(rates / "rates.csv"):
        key = r["hios_id"]
        require(plans[key]["state"] == r["state"], "Rate geography mismatch")
        band = r["age_band"].replace("64 and over", "64+")
        schedules.setdefault((key, r["area"]), set()).add(band)
        tobacco = r["tobacco_monthly_cents"]
        prices.append(
            (
                r["state"],
                key,
                r["area"],
                band,
                int(r["monthly_cents"]),
                int(tobacco) if tobacco else None,
                r["tobacco_rule"],
                r["source"],
            )
        )
    bands = {"0-14", "64+"} | {str(n) for n in range(15, 64)}
    require(
        len(prices) == 97104 and all(v == bands for v in schedules.values()),
        "Incomplete age bands",
    )
    pairs = []
    for r in rows(areas / "offerings.csv"):
        key = r["hios_id"]
        require(
            all(
                plans[key][k] == r[k]
                for k in ("issuer", "state", "network", "service_area", "year")
            )
            and r["year"] == "2027",
            "Plan scope mismatch",
        )
        area = r["rating_area"] or None
        pairs.append(
            (
                r["state"],
                key,
                r["county"],
                area,
                int(r["partial"]),
                r["zips"] or None,
                int((key, area) in schedules),
            )
        )
    require(len(pairs) == 19119, "Incomplete preliminary geography")
    with db:
        if not db.in_transaction:
            db.execute("begin")
        for table in ("preliminary_rate", "preliminary_area", "preliminary_plan"):
            db.execute(f"drop table if exists {table}")
        db.execute(
            "create table preliminary_plan(state,plan primary key,issuer,network,service_area,detail) without rowid"
        )
        db.execute(
            "create table preliminary_area(state,plan,county,rating_area,partial,zips,scheduled,primary key(plan,county)) without rowid"
        )
        db.execute(
            "create table preliminary_rate(state,plan,area,band,cents,tobacco,rule,source,primary key(plan,area,band)) without rowid"
        )
        db.executemany(
            "insert into preliminary_plan values(?,?,?,?,?,?)",
            (
                (
                    r["state"],
                    key,
                    r["issuer"],
                    r["network"],
                    r["service_area"],
                    json.dumps(r, separators=(",", ":"), ensure_ascii=False),
                )
                for key, r in plans.items()
            ),
        )
        db.executemany("insert into preliminary_area values(?,?,?,?,?,?,?)", pairs)
        db.executemany("insert into preliminary_rate values(?,?,?,?,?,?,?,?)", prices)
        db.executemany(
            "insert or replace into imported(name,version) values(?,?)",
            [("preliminary_areas", str(areas)), ("preliminary_rates", str(rates))],
        )
