"""Quarantine the two unverified Georgia Oscar baseline panels in a new review.
Call after the regular overlap snapshot and before listing quality is rebuilt.
"""

import hashlib
import json
import os
import re
from pathlib import Path

from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

REPORT = ROOT / "reports/national-discovery/ga-oscar-conflict-0yqbwkck"
PIN = "1d7f5035dbe22cce6da54c7a9c3278d5f0cc5e65203eb8e2f55ed040cf55eed8"
# Ordered identities AND historical counts, including zero-service listings.
PANELS = {
    "063": (
        "84f20e51e2cd925a458f",
        "3108f1510f3c6620606dfc24379e63f283dc02f57fcddfe90fc1a83218138001",
    ),
    "065": (
        "4b0091428c342d909ffc",
        "7862fa4c8ddbf343e75a6f20cfcb01010796c17282784c53caaee137123f5e41",
    ),
}


def audit():
    path = REPORT / "manifest.json"
    require(hashfile(path) == PIN, "Georgia Oscar audit changed")
    data = json.loads(path.read_bytes())
    require(
        data["credit"] == 0 and data["panels"].keys() == PANELS.keys(), "Audit scope"
    )
    for key, panel in data["panels"].items():
        require(
            panel["network"] == PANELS[key][0]
            and panel["counts"]["competing_same_ein"][1] > 0,
            "Missing same-EIN conflict",
        )
        for name in ("conflicts", "held"):
            f = REPORT / f"{name}_{key}.parquet"
            require(hashfile(f) == panel[f.name], "Georgia Oscar proof changed")
    return data["panels"]


def isolated(db):
    filename = next(
        row[2] for row in db.execute("pragma database_list") if row[1] == "main"
    )
    if not filename:
        return
    name = os.environ.get("BP_REVIEW", "")
    require(re.fullmatch("review-[a-z0-9_]{8}", name), "Expected a private review")
    folder = ROOT / "staging/national-coverage" / name
    dest = folder / "inventory.sqlite"
    require(
        Path(filename) == dest
        and dest.resolve() == dest
        and dest.stat().st_nlink == 1
        and not dest.samefile(ROOT / "reports/national-discovery/inventory.sqlite"),
        "Not an isolated review",
    )
    parent = json.loads((folder / "parent.json").read_bytes())
    require(
        parent["generated_at"]
        and not dest.samefile(Path(parent["source"]) / "inventory.sqlite"),
        "Expected an independent clone",
    )


def signature(rows):
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def apply(db):
    isolated(db)
    panels = audit()
    result = {
        "proof": PIN,
        "panels": {},
        "listings": 0,
        "priced_listings": 0,
        "services": 0,
    }
    db.execute("savepoint oscar_ga")
    try:
        for key, (network, pin) in PANELS.items():
            rows = [
                tuple(r)
                for r in db.execute(
                    """select plan,county,issuer,network,basis,services,negotiated,scoped,denominator
              from offering where state='GA' and network=? order by plan,county""",
                    (network,),
                )
            ]
            require(signature(rows) == pin, "Georgia Oscar baseline changed")
            priced = sum(r[5] > 0 for r in rows)
            total = sum(r[5] for r in rows)
            counties = len({r[1] for r in rows if r[5] > 0})
            require(
                [priced, total, counties] == panels[key]["counts"]["baseline"],
                "Audit totals changed",
            )
            for table in (
                "verified_unit",
                "product_unit",
                "product_component",
                "hospital_unit",
            ):
                require(
                    not db.execute(
                        f"""select 1 from {table} u where u.state='GA' and
                    (u.network=? or (u.plan,u.county) in (select plan,county from offering where state='GA' and network=?)) limit 1""",
                        (network, network),
                    ).fetchone(),
                    "Georgia Oscar overlap: " + table,
                )
            require(
                not db.execute(
                    "select 1 from rate_overlap_hold where state='GA' and network=? limit 1",
                    (network,),
                ).fetchone(),
                "Georgia Oscar already held",
            )
            result["panels"][key] = {
                "network": network,
                "sha": panels[key]["source_sha"],
                "listings": len(rows),
                "priced_listings": priced,
                "services": total,
            }
            for metric in ("listings", "priced_listings", "services"):
                result[metric] += result["panels"][key][metric]
        # No modifications until both panels pass. Preserve the caller's transaction.
        for network, _ in PANELS.values():
            db.execute(
                """insert into rate_overlap_hold(state,plan_id,county,network,services,negotiated,scoped)
               select state,plan,county,network,services,negotiated,scoped from offering
               where state='GA' and network=?""",
                (network,),
            )
            db.execute(
                "update offering set services=0,negotiated=0,scoped=0 where state='GA' and network=?",
                (network,),
            )
    except BaseException:
        db.execute("rollback to oscar_ga")
        raise
    finally:
        db.execute("release oscar_ga")
    return result
