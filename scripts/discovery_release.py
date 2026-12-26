"""Offline release handoff. Scope changes are review items, never deletion rules."""

import argparse
import gzip
import hashlib
import json
import os
import sqlite3
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from scripts.wa_storage import ROOT, data_directory, reservation

LIVE = "7a76eb3e1b14a81be2586305d2f21ef875715398b6f675632d3492bf30c5db65"
CHECKPOINT = "review-6yco9g3u"
COORD = ROOT / "reports/national-coordination"
STAGE = ROOT / "staging/national-coverage" / CHECKPOINT
TYPES = {
    "2027_listing": "listing",
    "library_schedule": "age_reference",
    "household_schedule": "household_reference",
    "official_age_schedule": "age_reference",
    "official_benefit_link": "benefit_reference",
    "tier_design": "tier_reference",
    "document_binding": "document_only",
    "identity_correction": "alias_review",
    "excluded_county": "owner_review",
    "held_admission_review": "held",
    "supplemental_inferred": "availability_only",
    "admission_inferred": "inferred_admission",
    "product_inferred": "inferred_product",
    "preliminary_county": "defer",
    "preliminary_schedule": "defer",
}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def encode(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def digest(b):
    return hashlib.sha256(b).hexdigest()


def checked(path, pin):
    raw = path.read_bytes()
    require(digest(raw) == pin, f"Wrong release artifact {path}")
    return raw


def catalog_rows(obj):
    st = obj["state"]
    seen = set()
    for county, (_, region, key) in obj["counties"].items():
        for label, year in [
            (st + "/" + key, obj["base_year"]),
            (st + "27/" + county, 2027),
        ]:
            if label not in obj["catalogs"]:
                require(label != st + "/" + key, "Missing county catalog")
                continue
            block = obj["catalogs"][label]
            require(block["year"] == year, "Year collision")
            seen.add(label)
            ids = set()
            for pos, p in enumerate(block["plans"]):
                pid = p["id"]
                require(pid not in ids, f"Duplicate {label}/{pid}")
                ids.add(pid)
                yield (st, year, pid, county), (label, pos, region, p)
    require(seen == set(obj["catalogs"]), "Orphan catalog")


def inventory(index):
    top = json.loads(checked(index, LIVE))
    root = ROOT / "staging" / Path(top["catalog"]).parent.name
    states = json.loads(checked(root / "index.json", top["catalog_sha256"]))["states"]
    require(
        set(states) == set(top["states"]) and len(states) == 50 and "WA" not in states,
        "State set",
    )
    for st, meta in sorted(states.items()):
        f = root / st / "catalog.json.gz"
        require(
            top["states"][st]["catalog"]
            == f"releases/{root.name}/{st}/catalog.json.gz",
            "catalog path",
        )
        obj = json.loads(gzip.decompress(checked(f, meta["sha256"][f.name])))
        require(
            st == obj["state"] and len(obj["counties"]) == meta["counties"],
            "Catalog mismatch",
        )
        yield st, obj


def records(db, score):
    # Credits are sticky. Recheck the current materialization before using them.
    aliases = {}
    for st, c, src, p in db.execute(
        "select state,county,original,plan from identity_change union select state,county,original,plan from family_schedule where original<>plan"
    ):
        require(aliases.setdefault((st, p, c), src) == src, "Ambiguous alias")
    supply = {
        (p, c): (s, z, h, b, r)
        for s, p, c, z, h, b, r in db.execute(
            "select state,plan,county,zip_status,sha,standard_benefits,premium_ready from official_supply"
        )
    }
    lookup = {
        p + "/" + c: (s, net, svc)
        for s, p, c, net, svc in db.execute(
            "select state,plan,county,network,current_services from current_basket"
        )
        if (p, c) in supply
    }
    services = {}
    for metric, sql in [
        (
            "admission_inferred",
            "select plan,county,code,network,sha from hospital_unit where basket",
        ),
        (
            "product_inferred",
            "select plan,county,code,network,sha from product_unit where state='ND'",
        ),
    ]:
        for p, c, code, net, h in db.execute(sql):
            services.setdefault((metric, f"{p}/{c}/{code}"), set()).add((net, h))
    verified = {
        m: {u for (u,) in db.execute(sql)}
        for m, sql in [
            ("document_binding", "select variant from plan_document"),
            (
                "tier_design",
                "select variant from pharmacy_design where issuer_group='acnext'",
            ),
            (
                "excluded_county",
                "select plan||'/'||county from cdphp_review where status='outside contract' union select plan||'/'||county from county_exclusion",
            ),
            (
                "held_admission_review",
                "select hios_id||'/'||county||'/'||code from nj_hospital_evidence",
            ),
            (
                "household_schedule",
                "select plan||'/'||county from family_schedule where state='VT'",
            ),
        ]
    }
    proofs = defaultdict(list)
    for (
        metric,
        unit,
        pin,
    ) in db.execute("""select c.metric,c.unit,c.proof from contribution c join credited t using(metric,unit,team)
 where c.team='discovery' order by 1,2,3"""):
        proofs[metric, unit].append(pin)
    counts = Counter()
    stale = Counter()
    rows = []
    for (metric, unit), pins in proofs.items():
        if TYPES[metric] == "defer":
            continue
        r = unit.split("/")
        variant = r[0] if len(r) == 1 else None
        p = r[0].split("-")[0] if variant else r[0]
        c = r[1] if len(r) > 1 else None
        st = p[5:7]
        orig = aliases.get((st, p, c), p)
        item = {
            "state": st,
            "year": 2027,
            "plan": p,
            "county": c,
            "variant": variant,
            "code": r[2] if len(r) == 3 else None,
            "metric": metric,
            "class": TYPES[metric],
            "original": orig,
            "proofs": pins,
        }
        ok = True
        if metric in verified:
            ok = unit in verified[metric]
        elif metric == "identity_correction":
            ok = orig != p
        elif metric == "library_schedule":
            active = db.execute(
                "select source_sha,manifest from premium_library where state=? and county=? and plan=?",
                (st, c, p),
            ).fetchone()
            ok = bool(active)
            if active:
                item.update(source=active[0], manifest=active[1])
        elif metric in ("admission_inferred", "product_inferred"):
            item["network_sources"] = sorted(services.get((metric, unit), []))
            ok = bool(item["network_sources"])
        else:
            s, z, h, b, ready = supply[p, c]
            require(s == st, "State mismatch")
            item.update(zip_status=z, source=h)
            if metric == "supplemental_inferred":
                ok = (
                    unit in lookup
                    and lookup[unit][1] is not None
                    and lookup[unit][2] > 0
                )
            elif metric == "official_age_schedule":
                ok = bool(ready)
            elif metric == "official_benefit_link":
                ok = bool(b)
            else:
                ok = unit in lookup and metric == "2027_listing"
        if not ok:
            stale[metric] += 1
            continue
        counts[metric] += 1
        rows.append(item)
    expected = {
        k: a["discovery"]
        for k, a in score["metrics"].items()
        if a["discovery"] and TYPES[k] != "defer"
    }
    require(dict(counts) == expected, f"Scope drift {counts} vs {expected}")
    return rows, stale


def compare(index, rows):
    by_state = defaultdict(list)
    for r in rows:
        by_state[r["state"]].append(r)
    totals = Counter()
    collisions = defaultdict(Counter)
    for st, obj in inventory(index):
        live = {}
        for key, (label, pos, region, p) in catalog_rows(obj):
            totals[str(key[1])] += 1
            if key[1] != 2027:
                continue
            require(key not in live, "Duplicate current lookup")
            live[key] = (label, pos, region, p)
        ids = {k[2] for k in live}
        for row in by_state.pop(st, []):
            county = row["county"]
            p = row["plan"]
            src = row["original"]
            matches = []
            if county:
                for k in sorted({p, src}):
                    match = live.get((st, 2027, k, county))
                    if match:
                        label, pos, region, plan = match
                        matches.append(
                            {
                                "id": k,
                                "catalog": label,
                                "ordinal": pos,
                                "region": region,
                                "plan_sha": digest(encode(plan)),
                                "fields": sorted(plan),
                                "zip": plan.get("zips"),
                                "premium_sha": digest(encode(plan["rates"])),
                            }
                        )
                status = (
                    "both"
                    if len(matches) > 1
                    else ("exact" if matches[0]["id"] == p else "alias")
                    if matches
                    else "absent"
                )
            else:
                status = "parent_present" if p in ids else "parent_absent"
            row.update(production=status, live=matches)
            collisions[row["metric"]][status] += 1
    require(not by_state, f"Unmatched states {list(by_state)}")
    return totals, collisions


def emit(folder, rows):
    with gzip.GzipFile(str(folder / "units.jsonl.gz"), mode="xb", mtime=0) as h:
        for row in rows:
            h.write(encode(row) + b"\n")


def run(index):
    receipt = COORD / "integration/checkpoints" / (CHECKPOINT + ".json")
    top = json.loads(receipt.read_bytes())
    score = STAGE / "integration/scorecard.json"
    scorepin = top["files"][str(score)]
    dbpath = STAGE / "inventory.sqlite"
    wal = Path(str(dbpath) + "-wal")
    require(not wal.exists() or not wal.stat().st_size, "Pending WAL")
    with closing(
        sqlite3.connect(dbpath.as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as db:
        db.execute("pragma temp_store=memory")
        rows, stale = records(db, json.loads(checked(score, scorepin)))
    totals, collisions = compare(index, rows)
    with reservation(50000000) as root:
        folder = Path(
            tempfile.mkdtemp(
                prefix="release-units-",
                dir=data_directory(root / "reports/national-coordination/discovery"),
            )
        )
        emit(folder, rows)
        report = {
            "checkpoint": CHECKPOINT,
            "receipt_sha": digest(receipt.read_bytes()),
            "score_sha": scorepin,
            "bundle": LIVE,
            "production_lookups": totals,
            "collisions": collisions,
            "stale_credits_excluded": stale,
            "units_sha": digest((folder / "units.jsonl.gz").read_bytes()),
            "scope": "Private discovery contributions only. Classes overlap. No production override. No age, benefit or price values inferred from references.",
        }
        (folder / "report.json").write_bytes(encode(report) + b"\n")
        print(folder, report)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle_index", type=Path)
    run(parser.parse_args().bundle_index)
