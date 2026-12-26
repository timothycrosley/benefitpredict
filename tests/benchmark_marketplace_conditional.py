"""Bounded offline UHC admission alternative benchmark. No new credit.

PYTHONPATH=.:src python -B tests/benchmark_marketplace_conditional.py [--package]
A block belongs to one disclosure, item and rate index. A plan is never
inferred from another group's terms or from a county's other plans.
"""

import argparse
import gzip
import json
import re
import tempfile
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from scripts.marketplace_admission_originals import OUT, PINS, losses
from scripts.marketplace_admission_scopes import classify
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

SCOPES = OUT / "admission-scopes-b1_nv881"
ORIGINALS = OUT / "admission-originals-hje8xeis"
DIRECTORY = OUT / "conditional-directory-gczklbiz"
ROUTES = OUT / "admission-alternatives-4z47f34s/review.json"
META = "ea831f9f9dd8aeaa8b74dd38bf09e3ab468d51ab37f6eec99ee59bf6b520acdf"
ROUTE_SHA = "bdbd97bb7457d72173a02463885ce939367cd69daca54042f47f7d64a62d6ee0"
DIR_PINS = {
    "AZ": "61966984124596ce8e8643694abe103226d121ca2346362e125b2aa94c0048cf",
    "KS": "a3ef6fb852459d4da7e8f041c5faad17a52ab6de1cb879ad2b2c0d917f6dc435",
    "MO": "d73ff7f02a701e68af9864718dfb01e9ddc4b3a2e9c95ecc673b1d497e63ba75",
    "NC": "77cedf98e79263672e78fb10f7a2d7d241adf461ee15c8e76b27218a09e0a1d1",
    "TX": "b2374d1dc1e19fba3dc3e672b8dca00056c1284fa4ffbc2001de055fbc386f8e",
}
RC = r"RC\[([0-9]{4})-([0-9]{4})\]"


def checked(path, sha):
    require(hashfile(path) == sha, "Changed " + path.name)
    return json.loads(path.read_bytes())


def intervals(text):
    """Compare literal numeric intervals only. No claim interpretation."""
    require(re.fullmatch(RC + "(?: " + RC + ")*", text), "Unexpected annotation")
    bounds = sorted((int(a), int(b)) for a, b in re.findall(RC, text))
    result = set()
    for a, b in bounds:
        require(a <= b, "Reversed range")
        result.update(range(a, b + 1))
    return frozenset(result)


def relation(a, b):
    if a == b:
        return "same"
    if a < b or b < a:
        return "nested"
    return "partial" if a & b else "disjoint"


def pattern(prices):
    annotations = [p["additional_information"] for p in prices]
    rc = [s for s in annotations if s]
    if not rc:
        return "blank only" if len(prices) == 1 else "multiple blank"
    if len(prices) == 1:
        return "RC only"
    if len(rc) > 1:
        require(len(rc) == 2, "New multi-range pattern")
        return ("two RC with blank: " if "" in annotations else "two RC: ") + relation(
            *map(intervals, rc)
        )
    if len(prices) > 2:
        return "multiple blank with RC"
    if all(p["negotiated_type"] == "negotiated" for p in prices):
        return "negotiated pair"
    return "mixed basis: " + "/".join(sorted(p["negotiated_type"] for p in prices))


def block_key(r):
    return (r["state"], r["sha"], r["item"], r["rate"], r["code"])


def inspect(meta):
    counts = Counter()
    paired = Counter()
    by_state = defaultdict(Counter)
    annotations = Counter()
    blocks = {}
    for state, pin in sorted(meta["pins"].items()):
        path = ORIGINALS / (state + ".json.gz")
        require(hashfile(path) == pin["file"], "Projection changed")
        with gzip.open(path) as f:
            src = json.load(f)
        require(
            src["sha"] == pin["sha"]
            and src["state"] == state
            and len(src["rows"]) == pin["blocks"],
            "Source mismatch",
        )
        for r in src["rows"]:
            t = r["terms"]
            prices = t["negotiated_prices"]
            label = pattern(prices)
            counts[label] += 1
            by_state[state][label] += 1
            values = []
            for p in prices:
                info = p["additional_information"]
                if info:
                    annotations[info] += 1
                cents, kind = classify(r["context"], p)
                values.append(
                    {
                        "info": info,
                        "basis": p["negotiated_type"],
                        "cents": cents,
                        "kind": kind,
                    }
                )
            if label == "negotiated pair":
                require(
                    {v["kind"] for v in values} == {"plain", "revenue conditions"}
                    and all(v["cents"] for v in values),
                    "Unusable pair",
                )
                i = 0 if values[0]["info"] else 1
                paired["RC first" if i == 0 else "blank first"] += 1
                a, b = values[i]["cents"], values[1 - i]["cents"]
                paired["RC higher" if a > b else "RC lower" if a < b else "equal"] += 1
            rec = {
                "state": state,
                "sha": src["sha"],
                "item": r["item"],
                "rate": r["rate"],
                "code": r["code"],
                "pattern": label,
                "prices": values,
                "groups": sorted(set(t["provider_references"])),
            }
            k = block_key(rec)
            require(k not in blocks, "Repeated block")
            blocks[k] = rec
        del src
    domains = {s: intervals(s) for s in annotations}
    summary = {
        "blocks": len(blocks),
        "patterns": counts,
        "negotiated_pairs": paired,
        "state_patterns": by_state,
        "annotation_counts": annotations,
        "distinct_numeric_sets": len(set(domains.values())),
        "between_distinct_spellings": Counter(
            relation(a, b) for a, b in combinations(domains.values(), 2)
        ),
    }
    return blocks, summary


def site_key(state, s):
    return state, s["county"], s["ccn"], s["npi"]


def linked(blocks, rows, lost):
    """Only same group, exact block and explicit product IDs can bind both alternatives."""
    explicit = checked(ROUTES, ROUTE_SHA)
    entries = defaultdict(list)
    for state, sha in DIR_PINS.items():
        for s in checked(DIRECTORY / (state + ".json"), sha)["entries"]:
            entries[site_key(state, s)].append(s)
    scopes = defaultdict(set)
    prior = set()
    for r in rows:
        b = blocks[block_key(r)]
        p = b["prices"][r["price"]]
        require(
            r["gid"] in b["groups"]
            and (p["cents"], p["kind"]) == (r["cents"], r["terms"])
            and not r["patient_estimate"],
            "Unbound price",
        )
        for plan in r["matched"]:
            require(
                (r["state"], r["county"], plan) in lost and r["prior"],
                "Foreign listing",
            )
            prior.add((r["state"], r["county"], plan, r["code"]))
        if (
            b["pattern"] == "negotiated pair"
            and r["typed"]
            and r["single"]
            and r["billers"] == 1
            and r["identity"] in ("exact", "suffix")
            and r["capability"] == "Yes"
        ):
            scopes[site_key(r["state"], r), block_key(r), r["gid"], r["member"]].add(
                r["price"]
            )
    audits = []
    routed = set()
    by_hold = defaultdict(set)
    for (site, k, gid, member), idx in sorted(scopes.items()):
        require(idx == {0, 1}, "Incomplete paired scope")
        st, county, _ccn, _npi = site
        matches = entries.get(site, [])
        plans = set()
        held = Counter()
        if len(matches) != 1:
            held["multiple or missing facility records"] += 1
        elif not (
            matches[0]["types"] == ["ACUTE CARE HOSPITAL"]
            and matches[0]["street"] == [0]
            and matches[0]["units"] == [None]
            and matches[0]["addresses"] == 1
            and matches[0]["updated"] == "2026-12-15"
        ):
            held["facility or address mismatch"] += 1
        else:
            s = matches[0]
            plans = {
                p
                for p, tiers in s["plans"].items()
                if tiers == ["NON-PREFERRED"] and (st, county, p) in lost
            }
        x = explicit.get(st)
        bound = set()
        if plans and x and x["site"] == matches[0]:
            proof = x["observations"][k[-1]]["alternatives"]
            require(
                {
                    a["price"]
                    for a in proof
                    if block_key(a) == k
                    and a["gid"] == gid
                    and a["member"] == member
                    and site_key(st, a) == site
                    and a["cents"] == blocks[k]["prices"][a["price"]]["cents"]
                    and a["conditions"] == blocks[k]["prices"][a["price"]]["info"]
                }
                == idx,
                "Cross-scope attribution",
            )
            bound = plans.intersection(x["plans"]["routed"])
        for p in plans:
            group = "routed conditional" if p in bound else "product route unproven"
            by_hold[group].add((st, county, p, k[-1]))
            if p in bound:
                routed.add((st, county, p, k[-1]))
        audits.append(
            {
                "site": site,
                "block": k,
                "group": gid,
                "member": member,
                "site_holds": held,
                "routed": sorted(bound),
                "without_product_proof": sorted(plans - bound),
            }
        )
    # Other hospitals can already have these keys in the held directory review.
    # Their billing identity and terms do not transfer to this particular site.
    require(counts_by_state(routed & prior) == {"AZ": 30}, "Prior overlap drift")

    def counts(keys):
        return {"listings": len({k[:3] for k in keys}), "listing_codes": len(keys)}

    require((len(routed), len({k[:3] for k in routed})) == (60, 30), "Reference drift")
    return {
        "lost_exgn": len(lost),
        "prior_matches_in_losses": counts(prior),
        "routed_intersect_prior": counts(routed & prior),
        "routed_without_prior": counts(routed - prior),
        "routed_or_prior": counts(routed | prior),
        "without_either": len(lost - {k[:3] for k in (routed | prior)}),
        "directory_screen": {name: counts(v) for name, v in by_hold.items()},
        "held_without_routed_pair": len(lost - {k[:3] for k in routed}),
        "reviews": audits,
    }


def counts_by_state(keys):
    return Counter(k[0] for k in keys)


def audit():
    meta = checked(SCOPES / "summary.json", META)
    rows = checked(SCOPES / "observations.json", meta["sha"])
    lost = {(r["state"], r["county"], r["plan"]) for r in losses()}
    require(
        Path(meta["originals"]) == ORIGINALS
        and len(meta["pins"]) == 14
        and meta["credit"] == 0,
        "Baseline changed",
    )
    blocks, report = inspect(meta)
    require(
        len(blocks) == 1796
        and report["patterns"]["negotiated pair"] == 272
        and report["negotiated_pairs"]
        == {"RC first": 133, "blank first": 139, "RC higher": 174, "RC lower": 98},
        "Conditional replay mismatch",
    )
    report["loss_review"] = linked(blocks, rows, lost)
    report.update(
        private=True,
        verified_gains=0,
        patient_estimate=False,
        scope="Two historical DRGs only. RC and blank identify literal fields. Neither specifies precedence or base price. Lost listings are evidence intersections, not causal estimates.",
        inputs={
            "scope": META,
            "routes": ROUTE_SHA,
            "directories": DIR_PINS,
            "loss": PINS[0],
            "projections": meta["pins"],
        },
    )
    return {
        "summary.json": report,
        "blocks.json": [v for _, v in sorted(blocks.items())],
    }


def encoded(value):
    return json.dumps(value, sort_keys=True, indent=2, allow_nan=False).encode()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--package", action="store_true")
    args = parser.parse_args()
    with reservation(5000000 if args.package else 0):
        out = audit()
        summary = out["summary.json"]
        print(
            summary["patterns"],
            summary["negotiated_pairs"],
            summary["between_distinct_spellings"],
            summary["distinct_numeric_sets"],
        )
        print({k: v for k, v in summary["loss_review"].items() if k != "reviews"})
        if args.package:
            dest = Path(
                tempfile.mkdtemp(prefix="conditional-overlap-", dir=data_directory(OUT))
            )
            for name, content in out.items():
                (dest / name).write_bytes(encoded(content))
            manifest = {
                "private": True,
                "verified_gains": 0,
                "script": hashfile(Path(__file__)),
                "files": {name: hashfile(dest / name) for name in out},
            }
            (dest / "manifest.json").write_bytes(encoded(manifest))
            print(dest, hashfile(dest / "manifest.json"))


if __name__ == "__main__":
    main()
