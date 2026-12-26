"""Compare two completed private discovery reviews without modifying either."""

import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

# Ordered roster hash from marketplace_variant_only.audit; includes one zero-service row.
PIN = "c149684234a2b7c1f93687a66d7325af11b8536d7f480e47362370cc889c5859"
EXPECTED = {"FL": (80, 14896), "MT": (3, 392), "OH": (8, 612)}


def snapshot(folder):
    path = (Path(folder) / "inventory.sqlite").resolve(strict=True)
    for suffix in ("-wal", "-journal"):
        side = path.with_name(path.name + suffix)
        if side.exists() and side.stat().st_size:
            raise ValueError(f"Uncheckpointed inventory {side}")
    stat = path.stat()
    return path.as_uri() + "?mode=ro&immutable=1", (
        stat.st_dev,
        stat.st_ino,
        stat.st_size,
        stat.st_mtime_ns,
    )


def exists(db, schema, table):
    return bool(
        db.execute(
            f"select 1 from {schema}.sqlite_master where name=? and type='table'",
            (table,),
        ).fetchone()
    )


def totals(db, schema):
    cur = db.execute(f"""select count(*) listings,count(distinct canonical_plan) plans,
        sum(current_services>0) priced,sum(current_services) units,
        sum(direct>0) direct_listings,sum(direct_negotiated>0) direct_negotiated_listings,
        sum(direct) direct_units,sum(direct_negotiated) direct_negotiated_units,
        sum(inferred_product) product_units,sum(three_negotiated_floor) three_negotiated,
        sum(current_services*5>=denominator*4) target
        from {schema}.current_basket""")
    return dict(zip((c[0] for c in cur.description), cur.fetchone(), strict=True))


def triage(db):
    old, new = [
        {
            sha: (finding, pattern, details)
            for sha, finding, pattern, details in db.execute(
                f"select sha,finding,pattern,details from {schema}.triage_probe"
            )
        }
        if exists(db, schema, "triage_probe")
        else {}
        for schema in ("main", "candidate")
    ]
    common = old.keys() & new.keys()
    return {
        "old": len(old),
        "new": len(new),
        "overlap": len(common),
        "added": len(new) - len(common),
        "missing": len(old) - len(common),
        "changed": sum(old[s] != new[s] for s in common),
    }


def compare(db, expect="auto", same_triage=False):
    old, new = totals(db, "main"), totals(db, "candidate")
    checked = {"nonempty": old["listings"] > 0}
    for schema in ("main", "candidate"):
        checked[
            schema + "_unique_keys"
        ] = not db.execute(f"""select 1 from {schema}.current_basket
            group by state,plan,county having count(*)!=1 or state is null or plan is null or county is null limit 1""").fetchone()
    join = """from main.current_basket a join candidate.current_basket b using(state,plan,county)"""
    common, identity, direct, product, changed, other = db.execute(
        """select count(*),
        sum((a.canonical_plan,a.network,a.issuer,a.denominator) is not (b.canonical_plan,b.network,b.issuer,b.denominator)),
        sum((a.direct,a.direct_negotiated) is not (b.direct,b.direct_negotiated)),
        sum(a.inferred_product is not b.inferred_product),
        sum(a.current_services is not b.current_services),
        sum(a.current_services is b.current_services and
        (a.services,a.negotiated,a.scoped,a.three_negotiated_floor) is not
        (b.services,b.negotiated,b.scoped,b.three_negotiated_floor)) """
        + join
    ).fetchone()
    checked.update(
        same_keys=common == old["listings"] == new["listings"],
        same_identity=identity == 0,
        direct_unchanged=direct == 0,
        product_unchanged=product == 0,
        unchanged_scope=other == 0,
    )
    changes = {
        s: (n, units)
        for s, n, units in db.execute(
            """select a.state,count(*),
              sum(a.current_services-b.current_services) """
            + join
            + " where a.current_services is not b.current_services group by a.state"
        )
    }
    mode = "variant" if changed else "identical"
    checked["expected_mode"] = expect in ("auto", mode)
    has = [exists(db, s, "variant_only_hold") for s in ("main", "candidate")]
    if changed:
        checked["expected_losses"] = changes == EXPECTED and changed == 91
        checked["variant_hold_added"] = has == [False, True] and exists(
            db, "candidate", "rate_overlap_hold"
        )
        if checked["variant_hold_added"]:
            held = db.execute(
                """select a.plan,a.county,a.issuer,a.network,a.basis,a.services,a.negotiated,a.scoped,a.denominator,
                a.current_services,b.current_services,b.services,b.negotiated,b.scoped,b.three_negotiated_floor,
                h.services,h.negotiated,h.scoped """
                + join
                + """
                join candidate.variant_only_hold v on v.plan=a.plan and v.network=a.network
                left join candidate.rate_overlap_hold h on h.plan_id=a.plan and h.state=a.state
                and h.network=a.network and h.county=a.county order by a.plan,a.county"""
            ).fetchall()
            digest = hashlib.sha256(
                json.dumps([r[:9] for r in held], separators=(",", ":")).encode()
            ).hexdigest()
            checked["pinned_hold_keys"] = (
                len(held) == 92
                and digest == PIN
                and db.execute(
                    "select count(*) from candidate.variant_only_hold"
                ).fetchone()[0]
                == 25
            )
            checked["only_removed_baseline"] = all(
                r[5] == r[9] and r[10:15] == (0,) * 5 and r[15:] == r[5:8] for r in held
            )
    else:
        checked["same_variant_holds"] = has[0] == has[1] and (
            not has[0]
            or all(
                not db.execute(f"""
            select * from {x}.variant_only_hold except select * from {y}.variant_only_hold limit 1""").fetchone()
                for x, y in (("main", "candidate"), ("candidate", "main"))
            )
        )
    probes = triage(db)
    checked["triage_compatible"] = not (
        probes["changed"] or probes["missing"] or same_triage and probes["added"]
    )
    return {
        "old": old,
        "new": new,
        "mode": mode,
        "changed_listings": changed,
        "losses_by_state": changes,
        "triage": probes,
        "checks": checked,
        "ok": all(checked.values()),
    }


def check(old, new, expect="auto", same_triage=False):
    before, after = snapshot(old), snapshot(new)
    with closing(sqlite3.connect(before[0], uri=True)) as db:
        db.execute("pragma temp_store=memory")
        db.execute("pragma query_only=on")
        db.execute("attach database ? as candidate", (after[0],))
        result = compare(db, expect, same_triage)
    if before != snapshot(old) or after != snapshot(new):
        raise ValueError("Inventory changed during comparison")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument(
        "--expect", choices=("auto", "identical", "variant"), default="auto"
    )
    parser.add_argument("--same-triage", action="store_true")
    args = parser.parse_args()
    try:
        result = check(**vars(args))
    except (ValueError, OSError, sqlite3.Error) as exc:
        result = {"ok": False, "error": str(exc)}
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
