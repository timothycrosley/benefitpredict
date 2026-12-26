"""Read-only NH December HIX office audit. No admissions or downloads.

PYTHONPATH=.:src .venv/bin/python -B tests/benchmark_marketplace_nh_pos.py
Use --raw to add a single streaming replay of both retained original parts.
"""

import argparse
import gzip
import json
import os
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb
import ijson

from scripts.broad_roster import wa
from scripts.marketplace_basket import basket
from scripts.marketplace_billing_bundle import _office_scope
from scripts.marketplace_ga_alliant_oscar import Fingerprint
from scripts.marketplace_nh_competing import PARTS, PINS, compare, load
from scripts.national_verify import require
from scripts.wa_storage import reservation
from tests.benchmark_marketplace_tx_pos import scan, until


def project(db):
    load(db)
    q = db.execute
    require(not compare(db)["held"], "Existing NH holds changed")
    q("alter table terms rename to mapped")
    q("create view terms as from rates")
    codes = sorted(
        {r[0] for r in basket() if len(r[0]) == 5 and not r[0].startswith("D")}
    )
    _office_scope(db, codes)
    # Strictly passing scoped groups with an unmodified other-POS sibling
    # necessarily fail the old all-rows office gate.
    q("""create temp table leads as
       select part,provider_group_id,billing_code as code,
         round(min(negotiated_rate) filter (office_status='office')*100)::int cents
       from office_scope join rate_providers using(part,rate_group_id)
       group by all having
       count(distinct (negotiated_rate,negotiated_type)) filter(office_status='office')=1
       and bool_and(office_status not in ('unknown_scope','unsupported_terms'))
       and bool_or(office_status='other_pos' and coalesce(modifiers,'')='')""")
    q("create temp table roles(code varchar,role varchar)")
    db.executemany(
        "insert into roles values (?,?)",
        [
            (c, role)
            for (c,) in q("select distinct code from leads").fetchall()
            for r, m, pos in wa.rules("CPT" if c.isdigit() else "HCPCS", c)
            if not m and "11" in pos
            for role in (r, r + "-care")
        ],
    )
    q("""create temp table statuses as
       select l.*,case when a.code is not null then 'existing office'
       when s.code is not null then 'other supported'
       when r.code is null then 'missing role rule'
       when t.code is not null then 'same role'
       else 'no role support' end status
       from leads l left join (select distinct part,provider_group_id,code from anchors
           where billing_class='professional' and list_contains(places,'11')) a using(part,provider_group_id,code)
       left join (select distinct part,provider_group_id,code from supported) s using(part,provider_group_id,code)
       left join (select distinct code from roles) r using(code)
       left join (select distinct part,provider_group_id,r.code from supported join roles r using(role)) t
         using(part,provider_group_id,code)""")
    counts = q(
        "select part,status,count(*) from statuses group by all order by all"
    ).fetchall()
    require(
        [sum(n for p, _, n in counts if p == part) for part in PARTS] == [45, 592],
        "Office leads changed",
    )
    q("""create temp table targets_nh as
       select distinct l.part,l.provider_group_id,l.code,l.cents,s.npi,s.billing_npi,
       s.county,s.plan_id, b.plan_id is not null as prior
       from statuses l join roles r using(code) join supported s using(part,provider_group_id,role)
       left join (select distinct county,plan_id,code from base) b
         on b.county=s.county and b.plan_id=s.plan_id and b.code=l.code
       where l.status in ('same role','other supported') and s.tier='PARTICIPATING'
       and s.last_updated_on=date '2026-12-17' and s.source_sha=l.part and s.snapshot=date '2026-12-01'
       and s.plan_id like '96751NH%'""")
    rows = q("""select part,provider_group_id,code,cents,npi,billing_npi,prior,
       list(distinct (county,plan_id)) from targets_nh group by all""").fetchall()
    require(
        len(rows) == 16 and {r[2] for r in rows} == {"12001", "43235"},
        "Unexpected targets",
    )
    return counts, rows


def references(events, header, targets):
    persons, billers = defaultdict(set), defaultdict(set)
    for i, (_, _, _, _, npi, bill, *_) in enumerate(targets):
        persons[int(npi)].add(i)
        billers[str(bill)].add(i)
    hits = defaultdict(lambda: defaultdict(set))
    seen = set()
    prefix = "provider_references.item"
    gid = None
    for key, event, value in until(events, "provider_references", header):
        if key == prefix and event == "start_map":
            gid = None
            networks = []
        elif key == prefix + ".provider_group_id":
            require(gid is None and value not in seen, "Duplicate group")
            gid = value
            seen.add(gid)
        elif key == prefix + ".network_name.item":
            networks.append(value)
        elif key == prefix + ".provider_groups" and event == "start_array":
            require(gid is not None, "Group ordering changed")
            for group in ijson.items(until(events, key), key + ".item"):
                tin = group["tin"]
                same = (
                    billers.get(str(tin["value"]), set())
                    if tin["type"] == "npi"
                    else set()
                )
                people = set()
                for npi in group["npi"]:
                    people.update(persons.get(int(npi), ()))
                for i in same | people:
                    kind = (
                        "exact"
                        if i in same and i in people
                        else "biller"
                        if i in same
                        else "alternate"
                    )
                    hits[gid][targets[i][2]].add((i, kind))
        elif key == prefix and event == "end_map":
            require(
                gid is not None and networks == ["NH - HIX Individual On Exchange"],
                "Network scope",
            )
    return hits


def replay(paths, targets):
    stats = Counter()
    holds = defaultdict(set)
    anchored = set()
    known = {
        "negotiated_type",
        "negotiated_rate",
        "setting",
        "expiration_date",
        "billing_class",
        "billing_code_modifier",
        "service_code",
        "additional_information",
    }
    for sha, path in zip(PARTS, paths, strict=True):
        header = {}
        with path.open("rb") as src:
            fp = Fingerprint(src)
            with gzip.GzipFile(fileobj=fp, mode="rb") as stream:
                events = ijson.parse(stream)
                hits = references(events, header, targets)
                for code, gid, item, p, extra in scan(
                    events, hits, {t[2] for t in targets}, header
                ):
                    pos = p.get("service_code")
                    mods = p.get("billing_code_modifier", [])
                    if (
                        isinstance(pos, list)
                        and pos
                        and all(
                            isinstance(x, str) and x.isdigit() and len(x) == 2
                            for x in pos
                        )
                        and "11" not in pos
                    ):
                        stats["other POS"] += 1
                        continue
                    if p.get("billing_class") == "institutional":
                        stats["institutional"] += 1
                        continue
                    if (
                        isinstance(mods, list)
                        and mods
                        and all(
                            isinstance(x, str) and len(x) == 2 and x.isalnum()
                            for x in mods
                        )
                    ):
                        stats["modified"] += 1
                        continue
                    stats["office or unknown"] += 1
                    for i, kind in hits[gid][code]:
                        part, group, _, cents, *_ = targets[i]
                        if kind == "alternate":
                            holds[i].add("other biller")
                        if (
                            extra
                            or set(p) - known
                            or str(p.get("additional_information") or "").strip()
                        ):
                            holds[i].add("condition or extra field")
                        if not (
                            item.get("negotiation_arrangement") == "ffs"
                            and item.get("billing_code_type") == "CPT"
                            and p.get("billing_class") == "professional"
                            and mods == []
                            and pos == ["11"]
                            and p.get("setting") in ("outpatient", "both")
                            and p.get("negotiated_type") == "fee schedule"
                            and p.get("expiration_date") == "9999-12-31"
                        ):
                            holds[i].add("scope")
                        if Decimal(str(p.get("negotiated_rate", 0))) * 100 != cents:
                            holds[i].add("amount")
                        if kind == "exact" and part == sha and str(group) == str(gid):
                            anchored.add(i)
            require(fp.digest.hexdigest() == sha, "Archive changed")
        require(
            header["reporting_entity_name"]
            == "Anthem Blue Cross and Blue Shield New Hampshire"
            and header["last_updated_on"] == "2026-12-01"
            and header["version"] == "2.0.0",
            "Header drift",
        )
    require(len(anchored) == len(targets), "Missing original group")
    return stats, holds


def summarize(targets, holds):
    data = {}
    for code in sorted({t[2] for t in targets}):
        ids = [i for i, t in enumerate(targets) if t[2] == code]
        keys = {
            pair
            for i in ids
            if not holds.get(i)
            for pair in targets[i][-1]
            if not targets[i][-2]
        }
        data[code] = {
            "candidates": len(ids),
            "held": Counter(h for i in ids for h in holds.get(i, ())),
            "previous": sum(targets[i][-2] for i in ids),
            "incremental_leads": len(keys),
            "counties": sorted({k[0] for k in keys}),
        }
    return data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw", action="store_true")
    args = parser.parse_args()
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(0) as root:
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "170MB",
                "max_temp_directory_size": "0GB",
            }
        ) as db:
            counts, targets = project(db)
        result = {
            "private": True,
            "verified_gain": 0,
            "pins": PINS,
            "statuses": counts,
            "before_raw": summarize(targets, {}),
        }
        if args.raw:
            paths = [root / "archive/blobs" / h[:2] / (h + ".gz") for h in PARTS]
            size = sum(p.stat().st_size for p in paths)
            require(size <= 50_000_000, "Originals exceed budget")
            stats, holds = replay(paths, targets)
            result.update(
                raw_bytes=size,
                raw_groups_prices=stats,
                raw_screen=summarize(targets, holds),
            )
        result["peak_kib"] = next(
            int(line.split()[1])
            for line in Path("/proc/self/status").read_text().splitlines()
            if line.startswith("VmHWM:")
        )
        print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
