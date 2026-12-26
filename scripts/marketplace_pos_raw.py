"""Stratified original-disclosure replay. No price or participation credit."""

import argparse
import hashlib
import json
import re
import shutil
import tempfile
import time
from collections import Counter, defaultdict
from compression import zstd
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import duckdb
import ijson

from scripts.marketplace_ambetter_ky_expand import panel_label
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

BASE = ROOT / "reports/national-coordination/integration/pos-recovery-cg5f8ldq"
PIN = "78f6244716f1aa63bca00a0ba1f4d817970e94c518fd85152aeea350ec84e0a3"


def targets(d, key, r):
    for kind in ("observations", "useful"):
        f = BASE / (key + "-" + kind + ".parquet")
        require(hashfile(f) == r["files"][f.name], "Projection drift")
        d.execute(
            f"create or replace temp table {kind} as from read_parquet(?)", [str(f)]
        )
    sql = """with sampled as (
      select *, count(*) over stratum stratum_size,
      row_number() over(partition by reason,role,code,pos,shared_label,different_prices
         order by md5(to_json(row(plan_id,county,npi,org,cents,original_places,provider,city)))) rn
      from observations where not displayable
      window stratum as (partition by reason,role,code,pos,shared_label,different_prices))
      select distinct * exclude(rn),false recovered from sampled where rn<=2
      union all
      select distinct o.*,0,true from observations o
      semi join useful u on o.plan_id=u.plan_id and o.county=u.county and o.provider=u.provider
       and o.city=u.city and o.role=u.role and o.code=u.code and o.cents=u.cents
       and list_contains(string_split(u.service_codes,','),o.pos)
      where o.displayable order by all"""
    cur = d.execute(sql)
    return [dict(zip([c[0] for c in cur.description], row)) for row in cur.fetchall()]


PRICE_FIELDS = frozenset(
    {
        "billing_class",
        "billing_code_modifier",
        "expiration_date",
        "negotiated_rate",
        "negotiated_type",
        "service_code",
        "setting",
        "additional_information",
    }
)
RATE_FIELDS = frozenset({"provider_references", "negotiated_prices"})


def eligible(price, item, place, rate=None):
    if (
        item["billing_code_type"] not in ("CPT", "HCPCS")
        or item["negotiation_arrangement"] != "ffs"
        or price.get("negotiated_type") != "negotiated"
        or price.get("billing_class") != "professional"
        or price.get("billing_code_modifier")
    ):
        return "other_contract"
    if price.get("setting") == "inpatient":
        return "other_setting"
    places = price.get("service_code")
    if (
        not isinstance(places, list)
        or not places
        or any(
            not isinstance(p, str) or not re.fullmatch("[0-9]{2}", p) or p == "00"
            for p in places
        )
    ):
        return "unknown_place"
    if place not in places:
        return "other_setting"
    # Unknown extensions could qualify this otherwise overlapping amount.
    if (
        price.get("setting") not in ("both", "outpatient")
        or price.get("additional_information") not in (None, "")
        or not PRICE_FIELDS.issuperset(price)
        or (rate is not None and not RATE_FIELDS.issuperset(rate))
    ):
        return "conditional"
    try:
        s = price["expiration_date"]
        if not re.fullmatch(
            r"(?:[0-9]{2}/[0-9]{2}/[0-9]{4}|[0-9]{4}-[0-9]{2}-[0-9]{2})", s
        ):
            return "unknown_date"
        expiry = (
            datetime.strptime(s, "%m/%d/%Y").date()
            if "/" in s
            else date.fromisoformat(s)
        )
    except KeyError, ValueError, TypeError:
        return "unknown_date"
    if expiry < date(2027, 1, 1):
        return "historical"
    v = price.get("negotiated_rate")
    # ijson yields integers and Decimal. Do not coerce strings, floats or bools.
    if type(v) not in (int, Decimal):
        return "unusable_amount"
    amount = Decimal(v)
    try:
        if (
            not amount.is_finite()
            or amount <= 0
            or amount != amount.quantize(Decimal("0.01"))
        ):
            return "unusable_amount"
    except InvalidOperation:
        return "unusable_amount"
    return "active"


def replay(sha, panels, out):
    path = ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst")
    membership = defaultdict(set)
    look = defaultdict(set)
    codes = set()
    statuses = Counter()
    for key, rows in panels.items():
        label = panel_label(key.removesuffix("-sites").removesuffix("-dac"))
        for row in rows:
            scope = (key, row["code"], row["npi"], row["org"], row["pos"])
            codes.add(row["code"])
            look[label, str(row["npi"]), row["org"]].add(scope)
    with zstd.open(path, "rb") as f:
        seen = set()
        for group in ijson.items(f, "provider_references.item"):
            gid = group["provider_group_id"]
            require(gid not in seen, "Duplicate raw group")
            seen.add(gid)
            for p in group["provider_groups"]:
                tin = p["tin"]
                if tin.get("type") != "ein":
                    continue
                org = "t" + str(tin["value"]).replace("-", "")
                for label in group["network_name"]:
                    for n in p["npi"]:
                        for scope in look.get((label, str(n), org), ()):
                            membership[gid, scope[1]].add(scope)
    # A group can serve several scopes. Never let hash randomization reorder proof.
    for key, scopes in membership.items():
        membership[key] = sorted(scopes)
    amounts = defaultdict(set)
    unknown = Counter()
    record = out / (sha + ".jsonl")
    digest = hashlib.sha256()
    with zstd.open(path, "rb") as f, record.open("x") as sink:

        def chunks():
            for chunk in iter(lambda: f.read(65536), b""):
                digest.update(chunk)
                yield chunk

        for i, item in enumerate(
            ijson.items(ijson.from_iter(chunks()), "in_network.item")
        ):
            code = item["billing_code"]
            if code not in codes:
                continue

            for j, rate in enumerate(item["negotiated_rates"]):
                for gid in rate.get("provider_references", []):
                    for scope in membership.get((gid, code), ()):
                        for k, price in enumerate(rate["negotiated_prices"]):
                            reason = eligible(price, item, scope[-1], rate)
                            statuses[reason] += 1
                            if reason == "active":
                                amounts[scope].add(
                                    int(Decimal(price["negotiated_rate"]) * 100)
                                )
                            elif reason not in (
                                "other_contract",
                                "other_setting",
                                "historical",
                            ):
                                unknown[scope] += 1
                            witness = {
                                "scope": scope,
                                "item": i,
                                "rate": j,
                                "price": k,
                                "group": gid,
                                "type": item["billing_code_type"],
                                "version": item.get("billing_code_type_version"),
                                "arrangement": item["negotiation_arrangement"],
                                "terms": price,
                                "rate_extensions": sorted(rate.keys() - RATE_FIELDS),
                                "status": reason,
                            }
                            sink.write(json.dumps(witness, default=str) + "\n")
    require(digest.hexdigest() == sha, "Disclosure digest mismatch")
    results = {}
    for key, rows in panels.items():
        counts = Counter()
        for row in rows:
            scope = (key, row["code"], row["npi"], row["org"], row["pos"])
            values = amounts[scope]
            row["raw_cents"] = sorted(values)
            row["unknown"] = unknown[scope]
            reason = (
                "missing"
                if row["cents"] not in values
                else "conditional"
                if unknown[scope]
                else "multiple"
                if len(values) > 1
                else "unique"
            )
            row["raw_scope"] = reason
            counts[("recovery_" if row["recovered"] else "sample_") + reason] += 1
        report = out / (key + ".json")
        report.write_text(json.dumps(rows, default=str))
        results[key] = {"counts": counts, "sha": hashfile(report)}
    return {"panels": results, "terms": statuses, "proof": hashfile(record)}


def resume_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--resume", nargs=2, metavar=("PRIOR_DIRECTORY", "PROGRESS_SHA256")
    )
    return parser.parse_args().resume


def prior_results(resume, prefix):
    if resume is None:
        return None, {}
    directory, pin = resume
    prior = Path(directory)
    require(
        prior.parent == BASE.parent
        and prior.name.startswith(prefix)
        and prior.is_dir()
        and prior.resolve() == prior,
        "Unexpected resume directory",
    )
    data_directory(prior)
    progress = prior / "progress.json"
    require(not progress.is_symlink(), "Linked checkpoint")
    data = progress.read_bytes()
    require(hashlib.sha256(data).hexdigest() == pin, "Checkpoint drift")
    return prior, json.loads(data)


def restore(prior, receipt, sha, keys, out, recipe):
    """Reuse only a pinned, compatible result in a fresh directory. Never edit a prior run."""
    if receipt.get("recipe") != recipe or set(receipt.get("panels", {})) != set(keys):
        return None
    artifacts = {sha + ".jsonl": receipt["proof"]}
    artifacts.update({key + ".json": receipt["panels"][key]["sha"] for key in keys})
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        for name, pin in artifacts.items():
            source = prior / name
            if source.is_symlink() or not source.is_file():
                return None
            staged = Path(tmp) / name
            shutil.copyfile(source, staged)
            if hashfile(staged) != pin:
                return None
        for name in artifacts:
            (Path(tmp) / name).rename(out / name)
    return {k: v for k, v in receipt.items() if k != "recipe"}


def run_jobs(jobs, load, prefix, estimate, resume=None, *, census=False):
    # Bump the recipe if scope selection or eligibility rules change.
    recipe = f"{prefix}v1:{PIN}"
    with reservation(estimate):
        prior, previous = prior_results(resume, prefix)
        out = Path(tempfile.mkdtemp(prefix=prefix, dir=data_directory(BASE.parent)))
    print(out, flush=True)
    start = time.monotonic()
    results = {}
    for sha, keys in jobs:
        with reservation(estimate):
            result = restore(prior, previous.get(sha, {}), sha, keys, out, recipe)
            if result is None:
                try:
                    scopes = load(keys)
                    result = replay(sha, scopes, out)
                    if census:
                        result["scopes"] = sum(map(len, scopes.values()))
                except (
                    ValueError,
                    KeyError,
                    TypeError,
                    AttributeError,
                    FileNotFoundError,
                    EOFError,
                    ijson.JSONError,
                    zstd.ZstdError,
                    duckdb.Error,
                ) as exc:
                    result = {"error": str(exc), "exception": type(exc).__name__}
            results[sha] = result
            # Keep the completed summary schema unchanged. Incomplete runs are
            # resumable using the last atomically committed progress file.
            pending = out / "progress.tmp"
            pending.write_text(
                json.dumps(
                    {k: v | {"recipe": recipe} for k, v in results.items()}, indent=2
                )
            )
            pending.replace(out / "progress.json")
            print(
                keys,
                result.get("error", sum(result.get("terms", {}).values())),
                round(time.monotonic() - start, 1),
                "progress sha256",
                hashfile(out / "progress.json"),
                flush=True,
            )
    require(all("error" not in v for v in results.values()), "Incomplete census")
    with reservation(1_000_000):
        (out / "summary.json").write_text(json.dumps(results, indent=2))
        print(hashfile(out / "summary.json"), flush=True)
    return out


def main(resume=None):
    source = BASE / "summary.json"
    require(hashfile(source) == PIN, "Screen drift")
    meta = json.loads(source.read_bytes())
    groups = defaultdict(list)
    for key, r in meta.items():
        groups[r["source"]].append(key)

    def load(keys):
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "1200MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d:
            return {k: targets(d, k, meta[k]) for k in keys}

    jobs = sorted(groups.items(), key=lambda p: "MO-sites" not in p[1])
    return run_jobs(jobs, load, "pos-raw-", 800_000_000, resume)


if __name__ == "__main__":
    main(resume_args())
