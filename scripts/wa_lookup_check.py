"""Independently trace ten exported group amounts into retained carrier JSON."""

import gzip
import json
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb
import ijson

from benefitpredict.regions.wa.king.prices import _modifier_rank, _pos_ok
from scripts.wa_lookup import OUT, D, digest, rules, scope

RAW = Path.home() / ".cache/benefitpredict/raw"
CASES = {
    "bridgespan": ("99212", "73721", "80048", "97110", "90834"),
    "regence": ("99215", "71046", "85025", "99205", "93000"),
}


def trace(net, work=D, candidates=None):
    plans, nets = scope()
    codes = CASES[net]
    path = RAW / (
        "bridgespan/wrvn.json.gz"
        if net == "bridgespan"
        else "regence/2026-12-01_WRCN_NonRLRX_in-network-rates.json.gz"
    )
    if digest(path) != nets[net]["sha256"]:
        raise ValueError("Source changed")
    results = {}
    with duckdb.connect(
        config={"threads": 2, "memory_limit": "3GB", "temp_directory": ""}
    ) as db:
        for code in codes:
            rows = (
                candidates(code, net)
                if candidates
                else json.loads(
                    gzip.decompress((OUT / "codes" / (code + ".json.gz")).read_bytes())
                )["networks"][net]
            )
            wanted = defaultdict(list)
            for county, values in rows.items():
                for name, city, system, typ, who, mode, cents, _ in values:
                    if (system, typ) == ("CPT", "negotiated"):
                        wanted[county, name, city, who, cents].append(mode)
            choices = defaultdict(list)
            for who, mode, places in rules("CPT", code):
                hits = db.execute(
                    f"""select distinct pg,npi,county,label,city
                    from '{work}/who-{who}.parquet' join '{work}/clinics.parquet' using(org)
                    where net=? order by pg,npi""",
                    [net],
                ).fetchall()
                for ref, npi, county, label, city in hits:
                    choices[ref].append((npi, county, label, city, who, mode, places))
            results[code] = (wanted, choices)
    with gzip.open(path) as stream:
        roster = {
            int(x["provider_group_id"]): {
                str(n) for g in x["provider_groups"] for n in g["npi"]
            }
            for x in ijson.items(stream, "provider_references.item")
        }
    found = {}
    with gzip.open(path) as stream:
        for item in ijson.items(stream, "in_network.item"):
            code = item["billing_code"]
            if (
                code not in results
                or code in found
                or item["billing_code_type"] != "CPT"
            ):
                continue
            wanted, choices = results[code]
            for group in item["negotiated_rates"]:
                for t in group["negotiated_prices"]:
                    if (
                        t["negotiated_type"] != "negotiated"
                        or t.get("billing_class") != "professional"
                    ):
                        continue
                    amount = Decimal(t["negotiated_rate"]) * 100
                    for ref in group["provider_references"]:
                        for npi, county, name, city, who, mode, places in choices.get(
                            int(ref), []
                        ):
                            if npi not in roster[int(ref)] or mode not in wanted.get(
                                (county, name, city, who, amount), []
                            ):
                                continue
                            if _modifier_rank(
                                ",".join(t.get("billing_code_modifier") or []), mode
                            ) != 0 or not _pos_ok(
                                ",".join(t.get("service_code") or []), places
                            ):
                                continue
                            plan = next(
                                pid
                                for pid, p in plans.items()
                                if p["network"] == net and county in p["counties"]
                            )
                            found[code] = [
                                plan,
                                county,
                                name,
                                city,
                                int(amount),
                                int(ref),
                                npi,
                            ]
                            break
                        if code in found:
                            break
                    if code in found:
                        break
                if code in found:
                    break
            if code in found and not candidates:
                print(net, code, *found[code], flush=True)
            if len(found) == len(codes):
                break
    if set(found) != set(codes):
        raise ValueError("Source match missing")
    return found


if __name__ == "__main__":
    trace(sys.argv[1])
