"""Separate historical service terms for exact billing anchors. Private only."""

import json
import tempfile
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.marketplace_pos_raw import eligible
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

OUT = ROOT / "reports/national-coordination/integration"
FILES = {
    "registry": (
        "bridge-registry-dbvqxd7b/matches.parquet",
        "7858971dc940a4d38f633a66f0f3097d231cc6f8469595d830818a2761c2b7f1",
    ),
    "identity_map": (
        "centene-bridge-identity-4op2mbuu/OH.parquet",
        "c15f5e384700208332681a4277bb74397167f054db75a4f27e30bdd12b56af71",
    ),
    "peers": (
        "bridge-peers-lq4mz14z/review.json",
        "b57768b36147fa095e9cdd1c7e058c842e52aa751694c6f41684e50e1f07d8bf",
    ),
    "raw": (
        "bridge-raw-v3jaz9x7/review.json",
        "718cfa3111db0a8fe91100923b93c635c1f51a69b5a1b45a50c71140fc5c73b1",
    ),
}


def terms(witnesses, scope, gid, modifier):
    """Read one exact modifier list. Preserve all distinct amounts and original locators."""
    result = []
    for w in witnesses:
        if tuple(w["scope"]) != scope or w["group"] != gid:
            continue
        p = w["terms"].copy()
        mods = p.pop("billing_code_modifier", [])
        require(
            isinstance(mods, list)
            and all(
                isinstance(m, str)
                and len(m) == 2
                and m.isascii()
                and m.isalnum()
                and m == m.upper()
                for m in mods
            ),
            "Unresolved modifier",
        )
        if tuple(mods) != modifier:
            continue

        # The pinned replay serializes Decimal as text.
        p["negotiated_rate"] = Decimal(str(p["negotiated_rate"]))
        item = {
            "billing_code_type": w["type"],
            "negotiation_arrangement": w["arrangement"],
        }
        status = eligible(p, item, scope[-1])
        if status == "other_setting":
            continue
        require(
            (modifier or w.get("status") == "active")
            and status == "active"
            and not w["rate_extensions"],
            "Unresolved condition",
        )
        result.append(
            {
                "cents": int(p["negotiated_rate"] * 100),
                "modifiers": mods,
                "item": w["item"],
                "rate": w["rate"],
                "price": w["price"],
                "group": gid,
                "terms": w["terms"],
                "system": w["type"],
                "version": w["version"],
                "arrangement": w["arrangement"],
            }
        )
    return result


def check_original(sha, witnesses):
    import hashlib
    from compression import zstd

    import ijson

    path = ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst")
    require(path.stat().st_size < 50000000, "Archive budget")
    digest = hashlib.sha256()
    items = {w["item"] for w in witnesses}
    locators = {(w["item"], w["rate"], w["price"]) for w in witnesses}
    require(len(locators) == len(witnesses) == 4, "Expected four distinct terms")
    with zstd.open(path, "rb") as stream:

        def chunks():
            for chunk in iter(lambda: stream.read(65536), b""):
                digest.update(chunk)
                yield chunk

        for i, item in enumerate(
            ijson.items(ijson.from_iter(chunks()), "in_network.item")
        ):
            if i not in items:
                continue
            for w in witnesses:
                if w["item"] != i:
                    continue
                rate = item["negotiated_rates"][w["rate"]]
                price = rate["negotiated_prices"][w["price"]]
                require(
                    item["billing_code"] == w["scope"][1]
                    and w["group"] in rate["provider_references"]
                    and type(price["negotiated_rate"]) in (int, Decimal)
                    and json.loads(json.dumps(price, default=str)) == w["terms"],
                    "Raw amount or scope drift",
                )
                locators.remove((i, w["rate"], w["price"]))
    require(not locators and digest.hexdigest() == sha, "Missing original")


def load():
    paths = {}
    for key, (f, pin) in FILES.items():
        require(hashfile(OUT / f) == pin, "Parent drift")
        paths[key] = OUT / f
    panel = json.loads(paths["peers"].read_bytes())["panels"]["OH"]
    sha = panel["source"]
    raw = json.loads(paths["raw"].read_bytes())[sha]
    peer = paths["peers"].parent / "OH.parquet"
    ledger = paths["raw"].parent / (sha + ".jsonl")
    require(
        hashfile(peer) == panel["sha"] and hashfile(ledger) == raw["proof"],
        "Witness drift",
    )
    witnesses = [json.loads(line) for line in ledger.read_bytes().splitlines()]
    check_original(sha, witnesses)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "150MB", "max_temp_directory_size": "0B"}
    ) as d:
        rows = d.execute(
            """select panel,plan_id,county,code,role,npi,org,provider_group_id,cents,p.network,provider_id,street,suite,city,postal
   from read_parquet(?) x join read_parquet(?) p using(panel,plan_id,county,provider_id,org,provider_group_id,npi,role,code,cents)
   semi join (from read_parquet(?) where identity_status='exact') using(plan_id,county,provider_id,org,provider_group_id,role,code,cents,network)

   where aligned and compatible and accepting='accepting' and members=1 and singleton and county='39021' order by all""",
            [str(paths["registry"]), str(peer), str(paths["identity_map"])],
        ).fetchall()
    require(
        len({r[5:8] + r[9:] for r in rows}) == 1
        and len(rows) == 38
        and len({(r[1], r[3]) for r in rows}) == 38
        and len({r[1] for r in rows}) == 19,
        "Population drift",
    )
    result = []
    for k, plan, county, code, role, n, org, g, cents, network, *_site in rows:
        scope = (k, code, n, org, "11")
        base = terms(witnesses, scope, g, ())
        other = terms(witnesses, scope, g, ("AT",))
        require(
            {r["cents"] for r in base} == {cents} and other and role == "chiro",
            "Historical office mismatch",
        )
        result.append(
            {
                "plan_context": plan,
                "network_context": network,
                "county": county,
                "code": code,
                "place": "11",
                "unmodified": base,
                "AT_same_billing_group_only": other,
            }
        )
    return {
        "historical_only": True,
        "current_credit": 0,
        "source": sha,
        "parents": FILES,
        "limits": "Product context only. AT amounts differ across billers. No service delivery, current contract or patient cost inference. Sentinel expiry.",
        "records": result,
    }


if __name__ == "__main__":
    report = load()
    with reservation(1000000):
        out = Path(tempfile.mkdtemp(prefix="oh-office-", dir=data_directory(OUT)))
        p = out / "historical.json"
        p.write_text(json.dumps(report, indent=2))
        print(p, hashfile(p))
