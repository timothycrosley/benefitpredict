"""Independent individual and family limit checks against local 2027 SBC extracts."""

import argparse
import json
import re
import tempfile
from collections import Counter
from pathlib import Path

import duckdb

from scripts.marketplace_illinois_bcbs import BASE_PLAN
from scripts.marketplace_rbis_benefits import SHA, checksum
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

KEYS = (
    "ded_individual_cents",
    "ded_family_cents",
    "oop_individual_cents",
    "oop_family_cents",
)
CENTENE = {
    "KY": "eaed949888df8d7d05e8db22d504f43a2be50fd403420c668eebbde132a2066f",
    "IL": "48a894d2fb266156ccd88236d0e26259a0adb98ffacc7ed645958eb41d7ed313",
}


def normalized(row, key):
    if row.get(key + "_coverage") != "Covered":
        return None
    copay = row.get(key + "_copay")
    coins = row.get(key + "_coinsurance")
    if coins == "Not Applicable" and copay:
        if copay.isdigit():
            return "$" + copay
        if copay == "No Charge":
            return copay
    if copay == "Not Applicable" and coins:
        if coins == "No Charge after deductible":
            return coins
        if re.fullmatch(r"\d+ Coinsurance after deductible", coins):
            return coins.replace(" Coinsurance", "%")
    return None


def bcbs_visit(terms):
    if set(terms) == {"copay_cents"}:
        cents = terms["copay_cents"]
        require(cents % 100 == 0, "Visit precision")
        return "$" + str(cents // 100) if cents else "No Charge"
    if set(terms) == {"coinsurance_percent"}:
        percent = terms["coinsurance_percent"]
        return (
            f"{percent}% after deductible" if percent else "No Charge after deductible"
        )
    if terms == {"after_deductible_cents": 0}:
        return "No Charge after deductible"
    return None


def references(il, nm):
    inputs = {
        il
        / "filings.json": "b56d2ff1b1d23ea99c8102eb1ce685ebbdcbf2e7fab8fa0c1e8000fb5159b617",
        il
        / "benefits.json": "4cf997369699101536b5c63e7b48e02c907918a58c1f06c95311743a64e9f72b",
        nm
        / "benefits.json": "7c3630c68b69a044eee37cef0dfae6fdb99a9e24010b35d897dc458173225528",
        Path("site/us/standards/KY2027.json"): CENTENE["KY"],
        Path("site/us/standards/IL2027-ambetter.json"): CENTENE["IL"],
    }
    for f, h in inputs.items():
        require(checksum(f) == h, "Changed benefit input")
    out = {}
    designs = {
        r["sbc"]: r
        for r in json.loads((il / "benefits.json").read_bytes())
        if r["variant"] == BASE_PLAN
    }
    for p in json.loads((il / "filings.json").read_bytes()):
        a = designs[p["base_sbc"]]
        v = a["limits_cents"]
        out[p["hios_id"]] = dict(
            zip(
                KEYS,
                [
                    v["deductible_individual"],
                    v["deductible_family"],
                    v["oop_individual"],
                    v["oop_family"],
                ],
                strict=True,
            ),
            primary=bcbs_visit(a["services"]["primary"]),
            specialist=bcbs_visit(a["services"]["specialist"]),
            source=a["sbc"],
            basis="issuer design title",
        )
    for f in list(inputs)[2:]:
        items = json.loads(f.read_bytes())
        if isinstance(items, dict):
            items = items["plans"]
        for a in items:
            if a["variant"] != "Base":
                continue
            for variant, url in [(a["id"], a["source"]), *a.get("also", [])]:
                pid = variant.removesuffix("-01")
                require(pid not in out and variant.endswith("-01"), "Base variant ID")
                amounts = [
                    100 * v for key in ("ded", "max") for v in a["family"][key][0]
                ]
                out[pid] = dict(
                    zip(KEYS, amounts, strict=True),
                    primary=a["benefits"]["Primary care"],
                    specialist=a["benefits"]["Specialist"],
                    source=url,
                    basis="issuer SBC ID",
                )
    return out, {str(f): h for f, h in inputs.items()}


def compare(pid, ref, rbis):
    checks = {}
    observed = {}
    for k in (*KEYS, "primary", "specialist"):
        value = rbis.get(k) if k in KEYS else normalized(rbis, k)
        observed[k] = value
        checks[k] = (
            "unresolved"
            if value is None or ref[k] is None
            else "agree"
            if ref[k] == value
            else "conflict"
        )
    status = (
        "missing"
        if not rbis
        else "conflict"
        if "conflict" in checks.values()
        else "partial"
        if "unresolved" in checks.values()
        else "agree"
    )
    return {
        "plan_id": pid,
        "candidate_2027": rbis.get("candidate_2027", False),
        "status": status,
        "checks": checks,
        "reviewed": ref,
        "observed": observed,
        "raw": rbis,
        "same_url": rbis.get("sbc_url") == ref["source"],
    }


def run(rbis, il, nm):
    refs, inputs = references(il, nm)
    info = json.loads((rbis / "metadata.json").read_bytes())
    require(
        info["source"]["sha256"] == SHA
        and checksum(rbis / "base.parquet") == info["files"]["base.parquet"],
        "RBIS base provenance",
    )
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db:
        result = db.execute(
            "select * from read_parquet(?) where state in ('IL','NM','KY')",
            [str(rbis / "base.parquet")],
        )
        fields = [c[0] for c in result.description]
        lookup = {r[1]: dict(zip(fields, r, strict=True)) for r in result.fetchall()}
    rows = [compare(pid, ref, lookup.get(pid, {})) for pid, ref in sorted(refs.items())]
    counts = {
        s: dict(Counter(r["status"] for r in rows if r["plan_id"][:7] == s))
        for s in sorted({p[:7] for p in refs})
    }
    fields = {
        k: dict(Counter(r["checks"][k] for r in rows))
        for k in (*KEYS, "primary", "specialist")
    }
    print(counts, fields, flush=True)
    with reservation(5000000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="rbis-sbc-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        (out / "review.json").write_text(
            json.dumps(rows, sort_keys=True, indent=2) + "\n"
        )
        report = {
            "private": True,
            "candidate_2027": dict(
                Counter(r["status"] for r in rows if r["candidate_2027"])
            ),
            "rbis": str(rbis),
            "inputs": inputs,
            "issuers": counts,
            "fields": fields,
            "same_url": sum(r["same_url"] for r in rows),
            "files": {"review.json": checksum(out / "review.json")},
            "scope": "Review only. SBC identity, timing, crosswalk certainty and whole-plan coverage not implied. Ambiguous copays and split deductibles remain unresolved.",
        }
        (out / "metadata.json").write_text(
            json.dumps(report, sort_keys=True, indent=2) + "\n"
        )
        print(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("rbis", "il", "nm"):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))
