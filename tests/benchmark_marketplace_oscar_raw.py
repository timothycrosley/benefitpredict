"""One-pass, local-only Oscar condition audit. Never assign prices to a plan."""

import hashlib
import json
import re
import resource
import time
from collections import Counter, defaultdict
from compression import zstd
from decimal import Decimal

import benchmark_marketplace_fl066_conflicts as conflicts
import duckdb
import ijson

from scripts.marketplace_bcbstx_rates import codes
from scripts.marketplace_ga_alliant_oscar import Fingerprint
from scripts.marketplace_oscar_tx_rates import blob
from scripts.national_verify import require
from scripts.wa_storage import reservation

PIN = "95918bdb3e4ab33738cb7d14be9d8ca68a134e71ffc57cbfe214e41c32029a0b"
PANEL_BYTES = {"FL066": 17690186, "FL070": 17409518}
ITEM = {
    "negotiation_arrangement",
    "name",
    "description",
    "billing_code",
    "billing_code_type",
    "billing_code_type_version",
    "negotiated_rates",
}
FIELDS = {
    "billing_class",
    "negotiated_type",
    "negotiated_rate",
    "setting",
    "expiration_date",
    "service_code",
    "billing_code_modifier",
    "additional_information",
}


def projection():
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "380MB",
            "max_temp_directory_size": "0GB",
            "preserve_insertion_order": False,
        }
    ) as d:
        conflicts.inputs(d)
        # All conflict and display partitions are local to one county or compared
        # against the full raw panel. Split only candidate rows, never peer groups.
        d.execute("alter table supported rename to full_input")
        keys = []
        for (i,) in d.execute("select distinct county from full_input").fetchall():
            d.execute(
                f"create or replace temp view supported as from full_input where county::int={int(i)}"
            )
            if not d.execute("select count(*) from supported").fetchone()[0]:
                continue
            conflicts.audit(d)
            keys.extend(d.execute("from strict").fetchall())
            d.execute("""create temp table if not exists targets as select npi,ein,code,cents,service_codes,scope,
                     expires::varchar expiry,provider_group_id,rate_group_id,county,provider from outcome limit 0""")
            d.execute("""insert into targets select distinct npi,ein,code,cents,service_codes,scope,
                     expires::varchar expiry,provider_group_id,rate_group_id,county,provider
                     from outcome semi join strict using(plan_id,county,code)""")
            for table in (
                "strict",
                "outcome",
                "wanted",
                "places",
                "leads",
                "people",
                "peers",
                "terms",
                "FL066check",
                "FL070check",
            ):
                d.execute(f"drop table {table}")
        require(
            hashlib.sha256(
                json.dumps(sorted(keys), separators=(",", ":")).encode()
            ).hexdigest()
            == PIN,
            "Held screen changed",
        )
        rows = d.execute("from targets order by all").fetchall()
        groups = {}
        for tag in PANEL_BYTES:
            groups[tag] = set(
                d.execute(f"""select distinct provider_group_id,npi,replace(tin,'-','') ein,tin_type,business_name
                from {tag}providers where npi in (select npi from targets)
                or replace(tin,'-','') in (select ein from targets)""").fetchall()
            )
    return rows, groups


def rate_blocks(events):
    for prefix, event, value in events:
        if prefix == "in_network.item.negotiated_rates" and event == "end_array":
            return
        yield prefix, event, value


def section(events, header, all_codes, by_code, gids):
    # Track the ordinal across all basket rates. Retain only matching peer
    # blocks until the enclosing metadata is complete, regardless of key order.
    rg = 0
    for prefix, event, value in events:
        if event == "string" and "." not in prefix:
            header[prefix] = value
        if prefix == "in_network" and event == "end_array":
            return
        if prefix == "in_network.item":
            if event == "start_map":
                item = {}
                ordinal = 0
                matched = []
            elif event == "map_key":
                require(value not in item, "Duplicate metadata key")
                item[value] = None
            elif event == "end_map":
                code = item["billing_code"].strip().upper()
                if code in all_codes:
                    if code in by_code:
                        for delta, block in matched:
                            yield item, code, rg + delta, block
                    rg += ordinal
        elif prefix == "in_network.item.negotiated_rates" and event == "start_array":
            code = (item.get("billing_code") or "").strip().upper()
            stream = rate_blocks(events)
            if code and code not in all_codes:
                for _ in stream:
                    pass
                continue
            for block in ijson.items(stream, "in_network.item.negotiated_rates.item"):
                ref = block.get("provider_references", [])
                require(not block.get("provider_groups"), "Inline group")
                if ref and any(
                    p.get("setting") in ("both", "outpatient")
                    for p in block["negotiated_prices"]
                ):
                    ordinal += 1
                if (not code or code in by_code) and any(int(g) in gids for g in ref):
                    require(len(matched) < 8192, "Unexpected peer block volume")
                    matched.append((ordinal, block))
        elif (
            event == "string"
            and prefix.startswith("in_network.item.")
            and prefix.count(".") == 2
        ):
            item[prefix.rsplit(".", 1)[1]] = value


def normalize(s):
    return re.sub("[^A-Z0-9]", "", s.upper())


def review(tag, rows, groups):
    label, _, _, _, digest, *_ = conflicts.NETWORKS[tag]
    path = blob(digest)
    require(path.stat().st_size == PANEL_BYTES[tag], "Archive size changed")
    persons = defaultdict(set)
    bills = defaultdict(set)
    relevant = defaultdict(set)
    by_code = {r[2] for r in rows}
    for idx, (n, e, *_) in enumerate(rows):
        persons[n].add(idx)
        bills[e].add(idx)
    for gid, n, e, kind, name in groups:
        for idx in persons.get(n, set()) | bills.get(e, set()):
            relevant[gid, rows[idx][2]].add(idx)
    all_codes = set(codes())
    header = {}
    observed = set()
    seen = set()
    exact = set()
    different_name = set()
    names = set()
    conflicts_by_reason = defaultdict(set)
    versions = Counter()
    gid_seen = set()
    checks = 0
    with zstd.open(path, "rb") as f:
        stream = Fingerprint(f)
        events = ijson.parse(stream)
        for item, c, rg, block in section(
            events, header, all_codes, by_code, {g for g, _ in relevant}
        ):
            prices = block["negotiated_prices"]
            for gid in block["provider_references"]:
                interested = relevant.get((int(gid), c))
                if not interested:
                    continue
                for p in prices:
                    if (
                        p.get("billing_class") == "institutional"
                        or p.get("billing_code_modifier")
                        or p.get("setting") == "inpatient"
                    ):
                        continue
                    places = p.get("service_code", [])
                    expiry = p.get("expiration_date", "")
                    if (
                        re.fullmatch(r"\d{4}-\d\d-\d\d", expiry)
                        and expiry < "2027-01-01"
                    ):
                        continue
                    amount = Decimal(str(p.get("negotiated_rate", 0))) * 100
                    additional = p.get("additional_information", "")
                    extra = (
                        (set(item) - ITEM)
                        | (set(block) - {"provider_references", "negotiated_prices"})
                        | (set(p) - FIELDS)
                    )
                    for i in interested:
                        _, _, _, cents, pos, scope, expires, pg, rate, *_ = rows[i]
                        if (
                            places
                            and all(
                                isinstance(v, str) and re.fullmatch("[0-9]{2}", v)
                                for v in places
                            )
                            and not set(scope).intersection(places)
                        ):
                            continue
                        checks += 1
                        versions[str(item.get("billing_code_type_version"))] += 1
                        if (
                            extra
                            or not isinstance(additional, str)
                            or additional.strip()
                        ):
                            conflicts_by_reason["conditions"].add(i)
                        if not (
                            item["negotiation_arrangement"] == "ffs"
                            and item["billing_code_type"] in ("CPT", "HCPCS")
                            and p["billing_class"] == "professional"
                            and p["negotiated_type"] == "negotiated"
                            and p["setting"] in ("both", "outpatient")
                            and expiry >= "2027-01-01"
                            and amount == cents
                        ):
                            conflicts_by_reason["competing_terms"].add(i)
                        if (
                            tag == "FL066"
                            and pg == int(gid)
                            and rate == rg
                            and p["setting"] == "both"
                            and expiry == expires
                            and places == pos.split(",")
                            and amount == cents
                        ):
                            exact.add(i)
        require(
            header.get("last_updated_on") == "2026-12-01"
            and header.get("reporting_entity_name") == "Oscar Health"
            and header.get("version") == "2.0.0",
            "Wrong file header",
        )
        for ref in ijson.items(events, "provider_references.item"):
            gid = int(ref["provider_group_id"])
            require(
                gid not in gid_seen and ref["network_name"] == [label],
                "Mixed or duplicate group",
            )
            gid_seen.add(gid)
            for g in ref["provider_groups"]:
                tin = g["tin"]
                ein = str(tin["value"]).replace("-", "")
                business = tin.get("business_name", "")
                for n in g["npi"] or [""]:
                    n = str(n)
                    if n not in persons and ein not in bills:
                        continue
                    observed.add((gid, n, ein, tin["type"], business))
                    for i in persons.get(n, ()):
                        row = rows[i]
                        if (
                            tag == "FL066"
                            and gid == row[7]
                            and tin["type"] == "ein"
                            and row[1] == ein
                        ):
                            seen.add(i)
                            if normalize(business) == normalize(row[10]) and normalize(
                                business
                            ):
                                names.add(i)
                            else:
                                different_name.add(i)
        require(stream.digest.hexdigest() == digest, "Wrong raw hash")
    require(observed == groups, "Provider roster mismatch")
    if tag == "FL066":
        conflicts_by_reason["missing_term"] = set(range(len(rows))) - exact
        conflicts_by_reason["missing_provider"] = set(range(len(rows))) - seen
        conflicts_by_reason["unmatched_display"] = different_name | (
            set(range(len(rows))) - names
        )
    held = set().union(*conflicts_by_reason.values())
    return {
        "digest": digest,
        "groups": len(gid_seen),
        "peer_rows": len(groups),
        "overlap_checks": checks,
        "code_versions": versions,
        "exact_term": len(exact),
        "exact_provider": len(seen),
        "name_match": len(names),
        "hold_reasons": {
            reason: len(ids) for reason, ids in conflicts_by_reason.items()
        },
    }, held


def run():
    start = time.monotonic()
    with reservation(0):
        rows, groups = projection()
        summary = {
            "private": True,
            "verified_gains": 0,
            "targets": len(rows),
            "projection": PIN,
        }
        held = set()
        for tag in PANEL_BYTES:
            summary[tag], veto = review(tag, rows, groups[tag])
            held.update(veto)
        summary["held_targets"] = len(held)
        summary["peak_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        summary["seconds"] = round(time.monotonic() - start, 2)
        return summary


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
