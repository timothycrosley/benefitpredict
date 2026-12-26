"""Quarantine NY county extrapolations outside an issuer's explicit contracts."""

import json
import re
from pathlib import Path

from scripts.marketplace_issuer_areas import pdf
from scripts.national_release import hashfile
from scripts.national_verify import require

PIN = "d3b551683a4ab0dd324e522157621f3df82bf99815981722e5e52e909e29e41b"


def classify(proof):
    def keys(kind):
        rows = proof[kind]
        pairs = {(row["plan_id"], row["county"]) for row in rows}
        require(len(pairs) == len(rows), "Duplicate NY geography")
        return pairs

    child = keys("child_only")
    retain = keys("retained")
    held = keys("held")
    require(
        len(retain) == 265
        and len(held) == 378
        and len(child) == 48
        and not retain & held,
        "Unexpected NY scope",
    )
    expected = set()
    for pid, p in proof["plans"].items():
        area = "NYS003" if pid == "94788NY0280047" else "NYS002"
        require(
            p["area"] == area == proof["contracts"][p["contract"]]["area"]
            and p["network"] == "NYN002",
            "NY plan geography",
        )
        pairs = {(pid, c) for c in proof["areas"][area]}
        if p["eligibility"] == "Allows Child-Only":
            require(pairs <= child, "Child-only geography")
        else:
            expected.update(pairs)
    require(
        expected == retain and not child & (retain | held), "Incorrect adult coverage"
    )
    return retain, held, child


def apply(db, folder):
    if not folder:
        old = db.execute("select version from imported where name='cdphp'").fetchone()
        if not old:
            return
        folder = Path(old[0])
    require(hashfile(folder / "proof.json") == PIN, "NY proof changed")
    proof = json.loads((folder / "proof.json").read_bytes())
    retain, held, child = classify(proof)
    names = json.loads(Path("site/us/data/NY.json").read_bytes())
    for key, s in proof["sources"].items():
        require(
            Path(key).name == key and hashfile(folder / key) == s["sha256"],
            "NY document changed",
        )
        if key not in proof["contracts"]:
            continue
        body = (folder / key).read_bytes()
        area = proof["areas"][proof["contracts"][key]["area"]]
        m = re.search(
            r"Our Service Area consists of the following counties: ([A-Za-z ,]+)\.",
            pdf(body, 9),
        )
        require(
            m
            and "CDPHP HMO Network" in pdf(body, 1)
            and set(m[1].replace(", and ", ", ").split(", ")) == set(area.values())
            and all(
                names[c][0].removesuffix(" County") == name for c, name in area.items()
            ),
            "NY contract conflict",
        )
    existing = {
        (pid, c)
        for pid, c in db.execute(
            "select plan,county from offering where issuer='94788' and state='NY'"
        )
    }
    require(existing == retain | held, "Changed candidate geography")
    with db:
        db.execute(
            "create table if not exists cdphp_review(plan,county,status,sha,primary key(plan,county)) without rowid"
        )
        db.execute("delete from cdphp_review")
        for decision, keys in [
            ("contract area", retain),
            ("outside contract", held),
            ("child only", child),
        ]:
            db.executemany(
                "insert into cdphp_review values(?,?,?,?)",
                [(p, c, decision, PIN) for p, c in keys],
            )
        removed = db.execute("""delete from offering where issuer='94788' and prior='missing route' and network is null and services=0
             and (plan,county) in (select plan,county from cdphp_review where status='outside contract')""").rowcount
        require(removed == len(held), "NY price evidence requires recheck")
        db.executemany(
            "insert or ignore into contribution values('excluded_county',?,'discovery',?)",
            [(p + "/" + c, PIN) for p, c in held],
        )
        db.executemany(
            "insert or ignore into source values(?,?)",
            [(s["url"], s["sha256"]) for s in proof["sources"].values()],
        )
        db.execute("replace into imported values('cdphp',?)", (str(folder),))
