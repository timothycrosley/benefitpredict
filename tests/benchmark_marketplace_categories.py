"""Read-only replay of standard-design category evidence against review-lg2ivqqj.

Run PYTHONPATH=.:src .venv/bin/python -B tests/benchmark_marketplace_categories.py
No transfers, drug file reads, cost claims or writes.
"""

import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from urllib.parse import urlsplit

import duckdb

from scripts import marketplace_categories as candidate
from scripts.marketplace_benchmark_check import snapshot
from scripts.wa_storage import ROOT

BASE = ROOT / "staging/national-coverage"
REVIEW = BASE / "review-lg2ivqqj"
FED = BASE / "federal-individual-ll0xul8d"
SOURCES = "6f4831c9ec09bed7e27ae7235f847563d7731ef7c16ad53f75b9b11b4a2d0fc7"
BANDS = {"0-14", "64+"} | {str(i) for i in range(15, 64)}
TWIN = "29678NE1490011"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def inspect_sources(db):
    check(digest(candidate.PINS) == SOURCES, "Issuer manifest drift")
    by_link = defaultdict(list)
    for prefix, (filename, sha, url) in candidate.PINS.items():
        path = ROOT / "raw/parity20" / filename
        meta = db.execute(
            """select url,path,declared_sha,bytes,records from directory_file
                    where name=? and reason is null and kind='plan'""",
            (filename,),
        ).fetchone()
        with path.open("rb") as stream:
            raw = stream.read(3_000_001)
        check(len(raw) <= 3_000_000 and hashlib.sha256(raw).hexdigest() == sha, prefix)
        rows = json.loads(raw)
        check(meta == (url, str(path), sha, len(raw), len(rows)), prefix)
        for row in rows:
            by_link[row.get("summary_url")].append((prefix, row))
    return by_link


def package(q, db, prefix):
    state = prefix[5:]
    source = FED / state / state / "individual.parquet"
    titles = {}
    pairs = defaultdict(set)
    # Check all ages and terms before comparing any issuer rows.
    expected = set(
        db.execute(
            "select plan,county from offering where state=? and issuer=?",
            (state, prefix[:5]),
        )
    )
    records = q.execute(
        """select plan_id,county,name,standard_terms,list(age_band)
           from read_parquet(?) where year=2027 and state=? and left(plan_id,7)=?
           group by plan_id,county,name,standard_terms""",
        [str(source), state, prefix],
    )
    while group := records.fetchmany(64):
        for pid, county, title, terms, ages in group:
            check(
                (pid, county) in expected
                and len(ages) == len(BANDS)
                and set(ages) == BANDS,
                pid,
            )
            expected.remove((pid, county))
            check(titles.setdefault(pid, (title, terms)) == (title, terms), pid)
            pairs[pid].add(county)
    check(not expected and titles, prefix)
    designs = db.execute(
        """select plan,variant,terms_sha,sbc,formulary from library_design
                    where state=? and substr(plan,1,7)=?""",
        (state, prefix),
    )
    for pid, variant, sha, sbc, form in designs:
        title, terms = titles.pop(pid)
        check(hashlib.sha256(terms.encode()).hexdigest() == sha, pid)
        detail = json.loads(terms)
        check(
            detail["id"] == variant == pid + "-01"
            and detail["source"] == sbc
            and detail["formulary"] == form,
            pid,
        )
        yield pid, title, detail, sorted(pairs[pid])
    check(not titles, prefix)


def eligibility(pid, title, detail, links):
    sbc = detail["source"]
    form = detail["formulary"]
    if len(links[sbc]) != 1:
        return "summary missing or ambiguous"
    prefix, row = links[sbc][0]
    check(
        prefix == pid[:7]
        and row["plan_id"] == pid
        and row["plan_id_type"] == "HIOS-PLAN-ID",
        pid,
    )
    if json.dumps(row["years"]) != "[2027]":
        return "year or identifier"
    if row["formulary_url"] != form:
        return "formulary or URL scope"
    for url in (form, sbc):
        parts = urlsplit(url)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.query
            or parts.fragment
        ):
            return "formulary or URL scope"
    expected = title + (" ON" if prefix == "29678NE" else "")
    if row["marketing_name"].lower().split() != expected.lower().split():
        return "title mismatch"
    check("2026-01-01" <= row["last_updated_on"] <= "2026-12-25", pid)
    labels = [item["drug_tier"] for item in row["formulary"]]
    check(labels and len(labels) == len(set(labels)), pid)
    return row


def nebraska(links, title, detail):
    rows = [
        row
        for records in links.values()
        for _, row in records
        if row["plan_id"] == TWIN
    ]
    on = [r for r in rows if r["marketing_name"] == title + " ON"]
    check(len(rows) == 4 and len(on) == 2, "Expected two ON siblings")
    check(
        {r["summary_url"].split("/")[-1] for r in on}
        == {"M24173002_2027.pdf", "M24174002_2027.pdf"}
        and detail["source"].endswith("/M24173002_2027.pdf"),
        "Twin SBC drift",
    )
    chosen = links[detail["source"]][0][1]
    check(chosen in on, "Wrong ON sibling")
    for suffix in (" OFF", " Limited", " Zero", " 94%", ""):
        changed = dict(chosen, marketing_name=title + suffix)
        check(
            isinstance(candidate.classify(TWIN, title, detail, [changed]), str),
            "Accepted non-standard suffix",
        )
    for ambiguous in (
        [chosen, chosen],
        [chosen, dict(chosen, formulary=[])],
        [r for r in rows if r != chosen],
    ):
        check(
            isinstance(candidate.classify(TWIN, title, detail, ambiguous), str),
            "Accepted ambiguous or absent summary",
        )


def compare(db):
    links = inspect_sources(db)
    result = candidate.compact(db)
    expected = {}
    held = {}
    reviewed = []
    total = 0
    with duckdb.connect(
        ":memory:",
        config={
            "threads": 1,
            "memory_limit": "250MB",
            "max_temp_directory_size": "0B",
            "temp_directory": "",
        },
    ) as q:
        for prefix, (_, sha, url) in candidate.PINS.items():
            for pid, title, detail, counties in package(q, db, prefix):
                total += len(counties)
                reviewed.append((sha, pid, "category_review"))
                row = eligibility(pid, title, detail, links)
                if isinstance(row, str):
                    held[pid] = row
                    continue
                if pid == TWIN:
                    nebraska(links, title, detail)
                expected[pid] = {
                    "variant": pid + "-01",
                    "name": title,
                    "issuer_name": row["marketing_name"],
                    "labels": sorted(t["drug_tier"] for t in row["formulary"]),
                    "updated": row["last_updated_on"],
                    "sbc": detail["source"],
                    "formulary": detail["formulary"],
                    "sha": sha,
                    "source": url,
                    "counties": counties,
                }
    check(
        expected == result["plans"] and TWIN in expected, "Category or plan scope drift"
    )
    check(sorted(reviewed) == sorted(result["reviewed"]), "Review ledger drift")
    pairs = sum(len(v["counties"]) for v in expected.values())
    check(
        result["summary"]
        == {
            "plans": len(expected),
            "pairs": pairs,
            "holds": held,
            "by_state": dict(Counter(pid[5:7] for pid in expected)),
            "sha": digest(expected),
        },
        "Summary drift",
    )
    return {
        "ok": True,
        "plans": len(expected),
        "pairs": pairs,
        "held": len(held),
        "held_pairs": total - pairs,
        "reasons": dict(Counter(held.values())),
        "sha": digest(expected),
        "nebraska_on_twins": 2,
        "nebraska_selected": TWIN + "-01",
    }


def main():
    before = snapshot(REVIEW)
    with closing(sqlite3.connect(before[0], uri=True)) as db:
        db.execute("pragma query_only=on")
        db.execute("pragma temp_store=memory")
        result = compare(db)
    check(before == snapshot(REVIEW), "Baseline changed during verification")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
