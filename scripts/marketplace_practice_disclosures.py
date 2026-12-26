"""Reconcile historical Centene practice amounts with original group disclosures.

Groups can span sites, clinicians and contracts. These observations do not
establish service location, participation, billing eligibility or patient cost.
"""

import hashlib
import json
import re
import tempfile
from collections import defaultdict
from compression import zstd
from decimal import Decimal
from pathlib import Path

import duckdb
import ijson

from scripts.marketplace_ambetter_ky_expand import network_match
from scripts.marketplace_pos_overlay import checked
from scripts.marketplace_pos_raw import eligible
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

OUT = ROOT / "reports/national-coordination/integration"
BASE = OUT / "centene-bridge-i2u079bv"
PIN = "fd16737df22028a4e92ea0ea2a524894bebf362bf3c04b51a81e84c4ed6f2ec3"


def observation(price, item, rate):
    mods = price.get("billing_code_modifier", [])
    if not isinstance(mods, list) or any(
        not isinstance(m, str) or not re.fullmatch("[A-Z0-9]{2}", m) for m in mods
    ):
        return "unknown_modifier", None
    core = {k: v for k, v in price.items() if k != "billing_code_modifier"}
    status = eligible(core, item, "11", rate)
    if status != "active":
        return status, None
    return ("modified" if mods else "unmodified"), int(
        Decimal(core["negotiated_rate"]) * 100
    )


def events(stream):
    # Preserve the physical array ordinals in each disclosure, with bounded memory.
    parser = ijson.parse(stream)
    for prefix, event, value in parser:
        if event == "start_map" and prefix in (
            "provider_references.item",
            "in_network.item",
        ):
            builder = ijson.common.ObjectBuilder()
            builder.event(event, value)
            for path, kind, child in parser:
                builder.event(kind, child)
                if path == prefix and kind == "end_map":
                    break
            yield prefix, builder.value
        elif prefix in ("version", "last_updated_on") and event == "string":
            yield prefix, value


def replay(d, k, parent, out):
    sha = parent["source"]
    bridge = BASE / (k + ".parquet")
    require(hashfile(bridge) == parent["sha"], "Changed historical bridge")
    targets = defaultdict(set)
    for org, code in d.execute(
        "select distinct org,code from read_parquet(?)", [str(bridge)]
    ).fetchall():
        targets[org].add(code)
    if not targets:
        return None
    name = k.removesuffix("-sites").removesuffix("-dac")
    raw = ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst")
    require(raw.stat().st_size < 16000000, "Archive size")
    digest = hashlib.sha256()
    seen = set()
    groups = defaultdict(list)
    header = {}
    i = j = -1
    dest = out / (k + ".jsonl")
    with zstd.open(raw) as stream, dest.open("x") as sink:

        def chunks():
            for buf in iter(lambda: stream.read(65536), b""):
                digest.update(buf)
                yield buf

        for prefix, item in events(ijson.from_iter(chunks())):
            if prefix == "provider_references.item":
                i += 1
                gid = item["provider_group_id"]
                require(type(gid) is int and gid not in seen and j == -1, "Group order")
                seen.add(gid)
                for member, party in enumerate(item["provider_groups"]):
                    tin = party["tin"]
                    org = "t" + str(tin["value"]).replace("-", "")
                    if tin.get("type") == "ein" and org in targets:
                        labels = item["network_name"]
                        groups[gid].append(
                            (
                                org,
                                i,
                                member,
                                tin.get("business_name"),
                                labels,
                                network_match(name, labels),
                                len(set(party["npi"])),
                            )
                        )
                continue
            if prefix != "in_network.item":
                header[prefix] = item
                continue

            j += 1
            code = item["billing_code"]
            for rate_idx, rate in enumerate(item["negotiated_rates"]):
                for gid in rate["provider_references"]:
                    require(gid in seen, "Unresolved reference")
                    for org, idx, member, business, labels, on_panel, n in groups.get(
                        gid, ()
                    ):
                        if code not in targets[org]:
                            continue
                        for price_idx, price in enumerate(rate["negotiated_prices"]):
                            status, cents = observation(price, item, rate)
                            sink.write(
                                json.dumps(
                                    {
                                        "org": org,
                                        "provider_group_id": gid,
                                        "reference": idx,
                                        "member": member,
                                        "business": business,
                                        "labels": labels,
                                        "on_panel": on_panel,
                                        "people": n,
                                        "code": code,
                                        "system": item["billing_code_type"],
                                        "version": item.get(
                                            "billing_code_type_version"
                                        ),
                                        "arrangement": item["negotiation_arrangement"],
                                        "item": j,
                                        "rate": rate_idx,
                                        "price": price_idx,
                                        "status": status,
                                        "cents": cents,
                                        "terms": price,
                                        "amount_type": type(
                                            price.get("negotiated_rate")
                                        ).__name__,
                                    },
                                    default=str,
                                )
                                + "\n"
                            )
        require(
            digest.hexdigest() == sha
            and i >= 0
            and j >= 0
            and "last_updated_on" in header,
            "Source drift",
        )
    return {
        "source": sha,
        "header": header,
        "groups": i + 1,
        "items": j + 1,
        "evidence": hashfile(dest),
        "bridge": parent["sha"],
    }


def main():
    meta = checked(BASE / "review.json", PIN)
    with (
        reservation(500000000),
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "240MB",
                "max_temp_directory_size": "0B",
            }
        ) as d,
    ):
        out = Path(
            tempfile.mkdtemp(prefix="practice-disclosures-", dir=data_directory(OUT))
        )
        print(out, flush=True)
        panels = {}
        for k, m in meta["panels"].items():
            if "source" in m and (r := replay(d, k, m, out)):
                panels[k] = r
                print(k, r["items"], flush=True)
                (out / (k + ".receipt.json")).write_text(json.dumps(r))
        (out / "report.json").write_text(json.dumps(panels, indent=2))


if __name__ == "__main__":
    main()
