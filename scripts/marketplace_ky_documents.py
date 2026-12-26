"""Bind issuer documents without assigning conditional designs to base plans."""

import json
from pathlib import Path

from scripts.marketplace_supply import attempts
from scripts.national_release import hashfile
from scripts.national_verify import require


def apply(db, folder):
    if not folder:
        old = db.execute(
            "select version from imported where name='ky_documents'"
        ).fetchone()
        if not old:
            return
        folder = Path(old[0])
    path = folder / "review.json"
    require(
        hashfile(path)
        == "45bb258ab255910f1d5aca4fc3a1721412e87039294bf6bddd093e2d5c2397e9",
        "Kentucky documents changed",
    )
    meta = json.loads(path.read_bytes())
    base = meta["issuer_sbcs"]
    conditional = meta["conditional_variants"]
    plans = {
        p
        for (p,) in db.execute(
            "select distinct plan from offering where issuer='72001' and state='KY'"
        )
    }
    require(
        len(plans) == 22
        and set(conditional) == {p + s for p in plans for s in ("-02", "-03")}
        and len(base) == 58
        and not set(base) & set(conditional),
        "Variant scope",
    )
    with db:
        for vid, r in (base | conditional).items():
            pid = vid[:-3]
            require(
                pid in plans
                and r["source"] == "https://api.centene.com/SBC/2027/" + vid + ".pdf"
                and len(r["source_sha"]) == 64,
                "Issuer mismatch",
            )
            db.execute(
                "insert into plan_document values(?,?,?)", (vid, pid, json.dumps(r))
            )
            db.execute(
                "insert into official_resource values(?,'SBC',?,?,'issuer document')",
                (pid, vid, r["source"]),
            )
            db.execute(
                "insert or ignore into source values(?,?)",
                (r["source"], r["source_sha"]),
            )
        for pid in plans:
            r = base[pid + "-01"]
            require(
                r["variant"] == "Base" and r["id"] == pid + "-01" and r["benefits"],
                "Standard variant",
            )
            db.execute("insert into official_benefit values(?,?)", (pid, json.dumps(r)))
            db.execute(
                "update official_supply set standard_benefits=1 where plan=?", (pid,)
            )
        attempts(
            db,
            "ky_ambetter",
            [
                json.loads(line)
                for line in Path(meta["attempts"]).read_text().splitlines()
            ],
        )
        db.execute("replace into imported values('ky_documents',?)", (str(folder),))
