"""One-pass read-only TX POS audit. No plan or delivery credit."""

import csv
import gzip
import hashlib
import json
import os
import re
import resource
from collections import Counter, defaultdict
from compression import zstd
from decimal import Decimal
from pathlib import Path

import duckdb
import ijson

from scripts.broad_roster import ROLES, wa
from scripts.marketplace_ga_alliant_oscar import Fingerprint
from scripts.wa_storage import ROOT, reservation

PANEL = ROOT / "reports/national-coordination/integration/pos-recovery-cg5f8ldq"
PIN = "b544e87f308987e7046ea0b1b0f4af2206890e36521ce852b71f929df59387e0"
SHA = "cd585e772e5f55983cd6acd67740f07b9e62002b1537ce27b8aea63c83d4c633"
REG = ROOT / "staging/national-providers-20261220/registry.parquet"
RAW = ROOT / "archive/blobs/cd" / (SHA + ".json.zst")
POS = "11"


def guard(cond, reason):
    if not cond:
        raise ValueError(reason)


def verify(path, digest):
    with path.open("rb") as f:
        guard(
            hashlib.file_digest(f, "sha256").hexdigest() == digest,
            "Source changed: " + path.name,
        )
    return path


def metadata(q):
    panel = json.loads(verify(PANEL / "TX-sites.json", PIN).read_bytes())
    folder = Path(panel["evidence"]["folder"])
    evidence = json.loads(
        verify(folder / "evidence.json", panel["evidence"]["sha256"]).read_bytes()
    )
    directory = Path(evidence["directory"])
    sites = json.loads(
        verify(directory / "evidence.json", evidence["directory_hash"]).read_bytes()
    )
    guard(
        (sites["type"], sites["tier"], sites["year"])
        == ("INDIVIDUAL", "PREFERRED", 2027),
        "Directory drift",
    )
    guard(panel["source"] == evidence["sha256"] == SHA, "Source drift")
    for table, root, manifest, name in [
        ("u", PANEL, panel, "TX-sites-useful"),
        ("obs", PANEL, panel, "TX-sites-observations"),
        ("ev", folder, evidence, "evidence"),
        ("i", folder, evidence, "identity_map"),
        ("a", directory, sites, "addresses"),
        ("m", directory, sites, "memberships"),
    ]:
        file = name + ".parquet"
        q.read_parquet(str(verify(root / file, manifest["files"][file]))).create_view(
            table
        )
    q.execute(
        """create temp table matched as select u.*,obs.org,obs.npi,obs.original_places,ev.postal,ev.shard,
           ev.provider_group_id,ev.network_labels
      from u join obs using(plan_id,county,city,provider,role,code,cents)
      join i using(county,city,provider,org)
      join ev using(plan_id,npi,county,provider_id,role,code,cents,network,source_sha)
      where obs.displayable and obs.pos='11' and u.service_codes='11'
      and u.snapshot=date '2026-12-07' and u.directory_date=date '2026-12-11' and u.year=2027
      and u.state='TX' and u.basis='negotiated' and u.billing_class='professional'
      and u.disclosure_level='product' and u.expiration_date=date '9999-12-31' and u.setting='outpatient'
      and u.network='5862a5665da239ecc750' and u.modifier='' and u.source_sha=?
      and ev.service_codes=obs.original_places and ev.snapshot=u.snapshot and ev.as_of=u.directory_date
      and ev.city=u.city and ev.expires=u.expiration_date and ev.negotiation_arrangement='ffs'
      and ev.modifiers='' and ev.billing_class=u.billing_class and ev.setting=u.setting and ev.negotiated_type=u.basis""",
        [SHA],
    )
    guard(
        q.execute(
            "select count(*),count(distinct(plan_id,county)),count(distinct plan_id) from matched"
        ).fetchone()
        == (51, 51, 17),
        "Ambiguous matching",
    )
    guard(q.execute("select count(*) from u").fetchone() == (51,), "Unexpected cohort")
    q.execute("""create temp table locations as select s.*,a.street,a.suite,a.accepting from matched s
        join a using(npi,state,city,postal,shard) join m using(plan_set,plan_id)
        where a.as_of=s.directory_date""")
    guard(
        q.execute(
            "select count(*),count(distinct(plan_id,county)) from locations where accepting='accepting'"
        ).fetchone()
        == (51, 51),
        "Address coverage",
    )
    q.execute(
        """create temp table people as select npi,tax,county,city,postal from read_parquet(?)
                   where state='TX' and kind='1' and npi in (select npi from matched)""",
        [str(REG)],
    )
    rows = q.execute("""select distinct l.code,l.county,l.city,l.provider,l.role,l.cents,l.npi,l.org,l.provider_group_id,
                   l.original_places,l.network_labels,tax,l.street,l.suite,l.postal
                   from locations l join people using(npi,county,city,postal)""")
    targets = {}
    fields = [c[0] for c in rows.description]
    for r in rows.fetchall():
        t = dict(zip(fields, r, strict=True))
        code = t["code"]
        role = t["role"]
        guard(
            any(tax.startswith(tuple(ROLES[role])) for tax in t["tax"].split()),
            "Role drift",
        )
        guard(
            any(
                r == role and not m and POS in places
                for r, m, places in wa.rules("CPT", code)
            ),
            "Service rule drift",
        )
        guard(code not in targets, "Multiple target sites")
        t["directory_sites"] = q.execute(
            "select count(distinct (postal,street,suite)) from a where state='TX' and npi=?",
            [t["npi"]],
        ).fetchone()[0]
        targets[code] = t
    guard(len(targets) == 3, "Unexpected target count")
    return targets


def until(events, stop, header=None):
    for path, event, value in events:
        if header is not None and "." not in path and event == "string":
            header[path] = value
        if path == stop and event == "end_array":
            return
        yield path, event, value


def groups(events, targets, header):
    hits = defaultdict(dict)
    names = defaultdict(set)
    seen = set()
    for row in ijson.items(
        until(events, "provider_references", header), "provider_references.item"
    ):
        gid = row["provider_group_id"]
        guard(gid not in seen, "Duplicate provider group")
        seen.add(gid)
        for group in row["provider_groups"]:
            tin = group["tin"]
            org = "t" + str(tin["value"]).replace("-", "")
            for code, t in targets.items():
                bill = org == t["org"] and tin["type"] == "ein"
                person = int(t["npi"]) in group["npi"] or t["npi"] in group["npi"]
                if not (bill or person):
                    continue
                old = hits[gid].get(code)
                if not old or (person and bill):
                    hits[gid][code] = (person, bill, tuple(sorted(row["network_name"])))
                if person and bill and gid == t["provider_group_id"]:
                    guard(
                        set(row["network_name"]) == set(t["network_labels"]),
                        "Network drift",
                    )
                    names[code].add(tin.get("business_name", ""))
    return hits, names, len(seen)


def scan(events, hits, targets, header):
    # Stream blocks even when code metadata follows the nested rate collection.
    for path, event, value in events:
        if path == "in_network.item":
            if event == "start_map":
                item = {}
                relevant = []
            elif event == "end_map":
                code = item["billing_code"].strip().upper()
                if code in targets:
                    for gid, price, extra in relevant:
                        if code in hits[gid]:
                            yield code, gid, item, price, extra
        elif path == "in_network.item.negotiated_rates" and event == "start_array":
            blocks = until(events, path)
            if item.get("billing_code", "").strip().upper() not in {"", *targets}:
                for _ in blocks:
                    pass
                continue
            for block in ijson.items(blocks, path + ".item"):
                guard(not block.get("provider_groups"), "Inline peer")
                extra = bool(
                    block.keys() - {"provider_references", "negotiated_prices"}
                )
                for gid in block.get("provider_references", []):
                    if gid in hits:
                        for price in block["negotiated_prices"]:
                            relevant.append((gid, price, extra))
                            guard(len(relevant) < 25000, "Bounded peer projection")
        elif (
            path.startswith("in_network.item.")
            and path.count(".") == 2
            and event == "string"
        ):
            item[path.split(".")[-1]] = value
        elif "." not in path and event == "string":
            header[path] = value


def norm(name):
    return re.sub("[^A-Z0-9]", "", name.upper())


def projection(targets):
    """Cross-check the independently retained raw term projection without reading the archive."""
    folder = ROOT / "reports/national-discovery/tx-ambetter-raw-7pn2rxij"
    file = verify(
        folder / "terms.csv.gz",
        "44a5d4af0ad8c679987191ed02adf991859fa58b108715ae27dc5546d44eaf48",
    )
    positions = {}
    with gzip.open(file, "rt") as stream:
        for r in csv.DictReader(stream):
            code = r["code"]
            if (
                code not in targets
                or int(r["gid"]) != targets[code]["provider_group_id"]
            ):
                continue
            t = targets[code]
            guard(
                code not in positions
                and r["places"] == t["original_places"]
                and int(r["cents"]) == t["cents"]
                and r["conditions"] == "False"
                and r["exact"] == "True"
                and r["multiplicity"] == "1"
                and standard_terms(
                    "CPT",
                    r["arrangement"],
                    r["setting"],
                    r["kind"],
                    r["expires"],
                    False,
                ),
                "Prior raw term disagreement",
            )
            positions[code] = [int(r[x]) for x in ("item", "entry", "price")]
    guard(positions.keys() == targets.keys(), "Missing cross-check terms")
    return positions


def standard_terms(code_type, arrangement, setting, kind, expires, constrained):
    return (
        code_type == "CPT"
        and arrangement == "ffs"
        and setting == "outpatient"
        and kind == "negotiated"
        and expires == "12/31/9999"
        and not constrained
    )


def audit(targets):
    guard(RAW.stat().st_size == 28292055, "Archive size")
    header = {}
    outcomes = defaultdict(Counter)
    groups_by_code = defaultdict(set)
    places = defaultdict(lambda: defaultdict(set))
    flags = defaultdict(set)
    price_fields = {
        "negotiated_type",
        "billing_class",
        "service_code",
        "billing_code_modifier",
        "negotiated_rate",
        "expiration_date",
        "setting",
        "additional_information",
    }
    with zstd.open(RAW, "rb") as f:
        stream = Fingerprint(f)
        events = ijson.parse(stream)
        hits, names, count = groups(events, targets, header)
        for code, gid, item, price, extra in scan(events, hits, targets, header):
            t = targets[code]
            person, bill, labels = hits[gid][code]
            groups_by_code[code].add(gid)
            outcomes[code]["all_terms"] += 1
            if (
                price.get("billing_code_modifier")
                or price["billing_class"] != "professional"
                or price["setting"] == "inpatient"
            ):
                outcomes[code]["other_scope"] += 1
                continue
            cents = Decimal(str(price["negotiated_rate"])) * 100
            pos = set(price.get("service_code", []))
            if person and bill and "Exchange TX" in labels:
                for p in pos:
                    places[code][p].add(str(cents.normalize()))
            if POS not in pos:
                outcomes[code]["nonoffice"] += 1
                if not pos or "CSTM-00" in pos:
                    flags[code].add("unspecified_pos")
                continue
            outcomes[code]["office"] += 1
            if not person or not bill:
                outcomes[code]["person_only" if person else "bill_only"] += 1
                if person:
                    flags[code].add("alternate_biller")
            if cents != t["cents"]:
                flags[code].add("office_amount_conflict")
            if "Exchange TX" not in labels:
                outcomes[code]["other_label"] += 1
            constrained = (
                extra
                or bool(price.keys() - price_fields)
                or bool(str(price.get("additional_information") or "").strip())
            )
            standard = standard_terms(
                item["billing_code_type"],
                item["negotiation_arrangement"],
                price["setting"],
                price["negotiated_type"],
                price["expiration_date"],
                constrained,
            )
            if gid == t["provider_group_id"]:
                outcomes[code]["target_group_office"] += 1
                outcomes[code]["constrained"] += int(constrained)
                outcomes[code]["type_" + item["billing_code_type"]] += 1
                outcomes[code]["setting_" + price["setting"]] += 1
            if not standard:
                flags[code].add("different_terms")
            if (
                gid == t["provider_group_id"]
                and person
                and bill
                and cents == t["cents"]
                and standard
                and pos == set(t["original_places"].split(","))
            ):
                outcomes[code]["target"] += 1
        guard(stream.digest.hexdigest() == SHA, "Uncompressed disclosure hash")
    report = {}
    for code, t in targets.items():
        name_match = bool(names[code]) and all(
            norm(n) == norm(t["provider"]) for n in names[code]
        )
        report[code] = {
            "county": t["county"],
            "role": t["role"],
            "taxonomy": t["tax"],
            "name_match": name_match,
            "directory_sites": t["directory_sites"],
            "peer_groups": len(groups_by_code[code]),
            "terms": outcomes[code],
            "same_pair_amount_counts": {k: len(v) for k, v in places[code].items()},
            "flags": sorted(flags[code]),
            "credit": 0,
        }
    return {
        "rows": report,
        "header_date": header.get("last_updated_on"),
        "provider_groups": count,
        "hash": SHA,
        "rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    }


def main():
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(0):
        with duckdb.connect(
            ":memory:",
            config={
                "threads": 1,
                "memory_limit": "120MB",
                "max_temp_directory_size": "0B",
                "temp_directory": "",
            },
        ) as q:
            targets = metadata(q)
        positions = projection(targets)
        result = audit(targets)
        result["raw_term_positions"] = positions
        print(json.dumps(result, indent=2))
        guard(
            result["header_date"] == "2026-12-07"
            and all(r["terms"]["target"] == 1 for r in result["rows"].values()),
            "Target mismatch",
        )


if __name__ == "__main__":
    main()
