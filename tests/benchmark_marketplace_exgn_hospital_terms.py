"""Bounded source replay of historical EXGN inpatient amounts. Private, no promotion."""

import gzip
import json
import tempfile
from decimal import Decimal
from pathlib import Path

import duckdb
import ijson

from scripts.marketplace_admission_scopes import classify
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation
from tests.benchmark_marketplace_exgn_billing import OUT, checked
from tests.benchmark_marketplace_exgn_single import Hashed, parent

BILLING = OUT / "exgn-billing-efte5av3"
PIN = "85b97ffae880ca2a1a9e77b39de12c7e12dca76e2e3de3abc07753b3649e120b"
SITES = {"AZ": 556, "TX": 2066}


def source(d):
    r = json.loads(checked(BILLING / "report.json", PIN).read_bytes())
    d.read_parquet(
        str(checked(BILLING / "relations.parquet", r["results"]["relations.parquet"]))
    ).create_view("relations")
    return r


def capture(d, out):
    r = source(d)
    sources = parent()
    paths = {}
    for s in SITES:
        h = sources[s]["sha"]
        require(h == r["audits"][s]["sha"], "Unexpected digest")
        paths[s] = ROOT / "archive/blobs" / h[:2] / (h + ".gz")
    total = sum(f.stat().st_size for f in paths.values())
    require(total <= 150_000_000, "Replay budget")
    files = {}
    for s, gid in SITES.items():
        sha = sources[s]["sha"]
        peers = {
            x[0]
            for x in d.execute(
                "select other_gid from relations where state=? and gid=?", [s, gid]
            ).fetchall()
        }
        require(gid in peers, "Missing original group")
        dest = out / (s + ".jsonl.gz")
        count = 0
        with paths[s].open("rb") as src, dest.open("xb") as raw:
            reader = Hashed(src)
            with (
                gzip.GzipFile(fileobj=reader) as stream,
                gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as sink,
            ):
                for i, row in enumerate(ijson.items(stream, "in_network.item")):
                    if row["billing_code_type"] not in {"CPT", "HCPCS"}:
                        continue
                    for j, b in enumerate(row["negotiated_rates"]):
                        hits = peers.intersection(b["provider_references"])
                        if not hits:
                            continue
                        context = {
                            k: v
                            for k, v in row.items()
                            if k not in {"description", "name", "negotiated_rates"}
                        }
                        for k, p in enumerate(b["negotiated_prices"]):
                            proof = {
                                "context": context,
                                "item": i,
                                "rate": j,
                                "price": k,
                                "groups": sorted(hits),
                                "terms": p,
                                "numeric": type(p.get("negotiated_rate"))
                                in (int, Decimal),
                                "extensions": {
                                    a: v
                                    for a, v in b.items()
                                    if a
                                    not in {"provider_references", "negotiated_prices"}
                                },
                            }
                            sink.write(
                                (
                                    json.dumps(
                                        proof, default=str, separators=(",", ":")
                                    )
                                    + "\n"
                                ).encode()
                            )
                            count += 1
        require(reader.h.hexdigest() == sha and count > 0, "Original replay incomplete")
        files[s] = {
            "sha": sha,
            "terms": count,
            "peers": sorted(peers),
            "hash": hashfile(dest),
        }
        print(s, count, flush=True)
    receipt = out / "receipt.json"
    receipt.write_text(
        json.dumps(
            {"parent": PIN, "compressed": total, "files": files, "credit": 0}, indent=2
        )
    )
    print(receipt, hashfile(receipt))


CAPTURE = OUT / "exgn-hospital-terms-e2avmoz5"
CAPTURE_SHA = "6c99c13401eb1820986ca32e0e19ef48394fffa7bc56dadd604aa60ef24a2531"


def unpack(w):
    p = w["terms"]
    a = w["context"]
    if p.get("negotiated_type") != "negotiated":
        return None, "different reimbursement"
    if not w["numeric"]:
        return None, "untyped"
    raw = Decimal(str(p["negotiated_rate"])) * 100
    if not raw.is_finite() or raw != int(raw) or raw <= 0:
        return None, "bad amount"
    _, scope = classify(a, p)
    if scope == "other conditions" and str(
        p.get("additional_information", "")
    ).startswith("APC["):
        scope = "APC conditions"
    if (
        w["extensions"]
        or set(p)
        - {
            "billing_class",
            "setting",
            "negotiated_type",
            "service_code",
            "billing_code_modifier",
            "expiration_date",
            "negotiated_rate",
            "additional_information",
        }
        or set(a)
        - {
            "billing_code",
            "billing_code_type",
            "billing_code_type_version",
            "negotiation_arrangement",
            "severity_of_illness",
        }
    ):
        scope = "unknown extension"
    return int(raw), scope


def review(d, out):
    from collections import Counter, defaultdict

    r = source(d)
    raw = json.loads(checked(CAPTURE / "receipt.json", CAPTURE_SHA).read_bytes())
    require(raw["parent"] == PIN, "Billing drift")
    result = {}
    for s, gid in SITES.items():
        receipt = raw["files"][s]
        require(receipt["sha"] == r["audits"][s]["sha"], "Source digest drift")
        terms = defaultdict(list)
        other = []
        discharge = Counter()
        with gzip.open(
            checked(CAPTURE / (s + ".jsonl.gz"), receipt["hash"]), "rt"
        ) as src:
            for ln, line in enumerate(src, 1):
                w = json.loads(line)
                code = w["context"]["billing_code"]
                system = w["context"]["billing_code_type"]
                amount, scope = unpack(w)
                if gid in w["groups"]:
                    discharge[w["terms"].get("negotiated_type")] += 1
                    if w["terms"].get("negotiated_type") != "negotiated":
                        other.append(
                            {
                                "system": system,
                                "code": code,
                                "line": ln,
                                "reimbursement": w["terms"].get("negotiated_type"),
                            }
                        )
                terms[system, code].append(
                    (
                        gid in w["groups"],
                        amount,
                        scope,
                        ln,
                        w["terms"].get("additional_information"),
                        w["terms"].get("negotiated_type"),
                    )
                )
            require(ln == receipt["terms"], "Incomplete ledger")
        p = checked(BILLING / (s + ".parquet"), r["results"][s + ".parquet"])
        names = ["all", "prior", "basket"]
        counts = {n: Counter() for n in names}
        conditions = {n: Counter() for n in names}
        types = Counter()
        flags = {k: Counter() for k in names}
        target = {}
        links = []
        q = d.execute
        rows = q(
            """select system,code,cents,clear_peers and same_bill prior_match,coalesce(in_basket,false) basket_match
              from read_parquet(?) where gid=? and identity_ok order by prior_match desc,basket_match desc,system,code,cents""",
            [str(p), gid],
        ).fetchall()
        for system, code, cents, prior, basket in rows:
            key = system, code
            vals = terms[key]
            direct = [v for v in vals if v[0] and v[1] == cents]
            require(direct, "Missing amount")
            target.setdefault(key, set()).add(cents)
            kinds = {v[2] for v in vals}
            if len({v[1] for v in vals}) != 1:
                status = "alternative amount"
            elif len(kinds) != 1 or len({v[4] for v in vals}) != 1:
                status = "mixed terms"
            else:
                status = next(iter(kinds))
            for k in (
                ["all"]
                + (["prior"] if prior else [])
                + (["basket"] if prior and basket else [])
            ):
                counts[k][status] += 1
                labels = {x[4] for x in vals}
                if labels == {""}:
                    flag = "empty"
                elif all(isinstance(v, str) and v.startswith("RC[") for v in labels):
                    flag = (
                        "single RC expression"
                        if len(labels) == 1
                        else "multiple RC expressions"
                    )
                elif all(isinstance(v, str) and v.startswith("APC[") for v in labels):
                    flag = "APC"
                else:
                    flag = "other"
                flags[k][flag] += 1
                if status == "revenue conditions":
                    conditions[k][direct[0][4]] += 1
            for v in direct:
                types[v[5]] += 1
            links.append(
                {
                    "system": system,
                    "code": code,
                    "cents": cents,
                    "prior": prior,
                    "basket": basket,
                    "status": status,
                    "lines": [v[3] for v in direct],
                    "all_peer_lines": [v[3] for v in vals],
                }
            )
        unmatched = Counter()
        for k, vals in terms.items():
            for anchor, cents, status, *_ in vals:
                if anchor and cents not in target.get(k, set()):
                    unmatched[status] += 1
        path = out / (s + ".jsonl.gz")
        with (
            path.open("xb") as file,
            gzip.GzipFile(filename="", mode="wb", mtime=0, fileobj=file) as dest,
        ):
            for row in links:
                dest.write((json.dumps(row, separators=(",", ":")) + "\n").encode())
        result[s] = {
            "gid": gid,
            "sha": receipt["sha"],
            "ledger": receipt["hash"],
            "matches": hashfile(path),
            "counts": counts,
            "conditions": conditions,
            "unmatched_direct": unmatched,
            "types": types,
            "all_raw_reimbursements": discharge,
            "different_reimbursement": other,
            "flags_by_code_amount": flags,
        }
        print(s, counts, types, unmatched, flush=True)
    dest = out / "report.json"
    dest.write_text(
        json.dumps(
            {
                "states": result,
                "billing": PIN,
                "capture": CAPTURE_SHA,
                "script": hashfile(Path(__file__)),
                "verified_gains": 0,
                "limits": "Historical only. Counts are projected site/system/code/amount rows. Prior is the subset tied to a former compact biller with one projected amount across peers. Basket is its intersection with legacy basket codes. The floor of $1 and ceiling of $250000 in classify are conservative triage only. Flags use original text independent of floors. Every term is checked against all related in-file groups; plain is a literal classification only. Lines 1-based in the retained capture, source indices 0-based. No service, participation, current contract or patient cost inference.",
            },
            indent=2,
        )
    )
    print(dest, hashfile(dest))


def run():
    import sys

    with (
        reservation(100_000_000),
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "120MB",
                "max_temp_directory_size": "0B",
                "temp_directory": "",
            }
        ) as d,
    ):
        if sys.argv[1:] == ["--capture"]:
            out = Path(
                tempfile.mkdtemp(prefix="exgn-hospital-terms-", dir=data_directory(OUT))
            )
            print(out, flush=True)
            capture(d, out)
        else:
            require(not sys.argv[1:], "Usage: [--capture]")
            review(
                d,
                Path(
                    tempfile.mkdtemp(
                        prefix="exgn-hospital-review-", dir=data_directory(OUT)
                    )
                ),
            )


if __name__ == "__main__":
    run()
