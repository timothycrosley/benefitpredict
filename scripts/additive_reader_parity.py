"""Offline release differential. Run python -m scripts.additive_reader_parity ROOT CANDIDATE_SHA WHEEL."""

import ast
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

COMMIT = "38dd31fb671668850da3428f88954b95f0c2f999"
PROJECT = Path(__file__).resolve().parents[1]
EXTRA = """
sources = set(row.get("sources") or ())
mixed = bool(sources & INPATIENT)
inpatient = mixed and sources <= INPATIENT
row["setting"] = "inpatient" if inpatient else "mixed inpatient evidence" if mixed else None
row["billing_class"] = "institutional" if inpatient else None
"""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def logic(path, current):
    """Compare the old dataset methods including SQL and all filter predicates."""
    tree = ast.parse(path.read_text())
    cls = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Dataset"
    )
    result = {n.name: n for n in cls.body + tree.body if isinstance(n, ast.FunctionDef)}
    prices = result["prices"]
    require(ast.get_docstring(prices), "Missing price documentation")
    del prices.body[0]
    if current:
        loop = prices.body[-1]
        expected = ast.parse(EXTRA).body
        require(
            [ast.dump(n) for n in loop.body[: len(expected)]]
            == [ast.dump(n) for n in expected],
            "Unexpected price processing",
        )
        del loop.body[: len(expected)]
    return {name: ast.dump(node) for name, node in result.items()}


def compare(rows, prices=False):
    out = Counter()
    for row in rows:
        if prices:
            del row["setting"], row["billing_class"]
        out[hashlib.sha256(repr(row).encode()).digest()] += 1
    return out


def fingerprint(rows):
    return hashlib.sha256(b"".join(sorted(rows.elements()))).hexdigest()


def run(root, pin, wheel, install, tmp):
    import duckdb

    import benefitpredict as new

    require(Path(new.__file__).parent == install / "benefitpredict", "Wrong reader")
    require(digest(root / "candidate.json") == pin, "Candidate pin")
    baseline = json.loads((root / "candidate.json").read_bytes())["baseline"]
    require(digest(root / "baseline.json") == baseline, "Baseline pin")
    manifest = json.loads((root / "baseline.json").read_bytes())
    src = tmp / "published_reader"
    src.mkdir()
    for name in [
        "__init__",
        "dataset",
        "downloads",
        "pricing",
        "procedure_vocab",
        "records",
        "washington",
    ]:
        (src / f"{name}.py").write_bytes(
            subprocess.check_output(
                ["git", "show", f"{COMMIT}:src/benefitpredict/{name}.py"], cwd=PROJECT
            )
        )
    sys.path.insert(0, str(tmp))
    import published_reader as old

    before = logic(src / "dataset.py", False)
    after = logic(install / "benefitpredict" / "dataset.py", True)
    require(before.items() <= after.items(), "Legacy lookup logic drift")
    require(
        old.dataset._WA_FIPS == new.dataset._WA_FIPS
        and set(old.STATES) == set(new.STATES),
        "Market scope changed",
    )
    results = {}
    totals = Counter()
    start = time.monotonic()
    for state in old.STATES:
        folder = root / "library" / state
        prior = old.Dataset(folder)
        current = new.Dataset(folder)
        counts = Counter()
        fingerprints = {}
        require(prior.counties() == current.counties(), state)
        for method in ("plans", "providers"):
            a = compare(getattr(prior, method)())
            b = compare(getattr(current, method)())
            require(
                a == b and a.total() == manifest["counts"][state][method],
                f"{state} {method} {a.total()} {b.total()}",
            )
            counts[method] = a.total()
            fingerprints[method] = fingerprint(a)
        code = "99213"
        first = next(prior.prices(code), None)
        if first is None and manifest["counts"][state]["prices"]:
            with prior.connect() as db:
                code = db.execute("select code from prices limit 1").fetchone()[0]
            first = next(prior.prices(code))
        queries = [{"code": code}]
        if first:
            exact = {
                k: first[k]
                for k in ("code", "basis", "county", "network", "provider_id")
            }
            queries.append(exact)
            plan = next(
                (
                    p
                    for p in prior.plans(first["county"])
                    if p["network"] == first["network"]
                ),
                None,
            )
            if plan:
                queries.append(
                    dict(
                        exact,
                        plan_id=plan["plan_id"],
                        year=plan["year"],
                        evidence=first["evidence"]
                        if state == "WA"
                        else plan["evidence"],
                    )
                )
        for i, query in enumerate(queries):
            a = compare(prior.prices(**query))
            b = compare(current.prices(**query), prices=True)
            require(a == b, f"{state} query {i}")
            counts[("price_code", "price_exact", "price_plan")[i]] = a.total()
            fingerprints[f"price_{i}"] = fingerprint(a)
            counts["queries"] += 1
        totals.update(counts)
        results[state] = dict(
            counts, code=code, filters=queries, matched_multisets=fingerprints
        )
        print(state, counts, file=sys.stderr, flush=True)
    print(
        json.dumps(
            {
                "script_sha256": digest(Path(__file__)),
                "wheel_sha256": digest(wheel),
                "baseline_sha256": baseline,
                "candidate_sha256": pin,
                "git": COMMIT,
                "revision": manifest["revision"],
                "duckdb": duckdb.__version__,
                "python": sys.version,
                "legacy_methods": sorted(before),
                "seconds": time.monotonic() - start,
                "states": results,
                "totals": totals,
                "scope": "All decoded plan and provider rows with multiplicity. All pre-existing dataset function bodies match except price documentation and two added scope fields. Price results sampled by code, provider and available plan filters. Overlapping queries, no estimate comparison.",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--installed"]:
        sys.path[:0] = sys.argv[2:4]
        with tempfile.TemporaryDirectory(dir=PROJECT / "build") as temp:
            run(
                Path(sys.argv[4]),
                sys.argv[5],
                Path(sys.argv[6]),
                Path(sys.argv[2]),
                Path(temp),
            )
    else:
        from scripts.additive_reader_check import main

        main(Path(__file__))
