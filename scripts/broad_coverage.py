"""Compute comparable release breadth from state Parquet. No enrollment assumptions."""

import json
from pathlib import Path

import duckdb

from scripts.national_breadth import STAGE, WORK, baseline, previous
from scripts.national_release import hashfile
from scripts.national_verify import require

WA_PRICES = "857c8d92bdbe5edb602ba6d08a55f49ca8cbd697765db293d835b7aa7491e949"


def measure(db, folder):
    q = db.execute
    for name in ("plans", "prices"):
        path = folder / (name + ".parquet")
        q(f"create or replace temp view {name} as from read_parquet('{path}')")
    codes = {c for (c,) in q("select distinct code from prices").fetchall()}
    q("""create or replace temp table linked as
        select distinct county,network from prices""")
    y27 = {
        c
        for (c,) in q("""select distinct code from prices semi join
          (from plans where year=2027) using(county,network)""").fetchall()
    }
    pairs, unmatched, priced, unique_plans, local_plans = (
        q("""select count(*),count(*) filter(p.network is null),
        count(l.network),count(distinct plan_id),count(distinct plan_id) filter(l.network is not null)
        from plans p left join linked l using(county,network) where year=2027""").fetchone()
    )
    rows = q("select count(*) from prices").fetchone()[0]
    counties = q("select count(distinct county) from linked").fetchone()[0]
    return (
        codes,
        y27,
        {
            "prices": rows,
            "counties": counties,
            "codes": len(codes),
            "codes_2027": len(y27),
            "pairs": pairs,
            "unmatched": unmatched,
            "priced": priced,
            "plans": unique_plans,
            "priced_plans": local_plans,
        },
    )


def report():
    published = WORK / "published-WA"
    require(
        hashfile(published / "prices.parquet") == WA_PRICES,
        "published Washington prices",
    )
    data = {}
    combined = set()
    current = set()
    with duckdb.connect(
        config={"threads": 8, "memory_limit": "8GB", "max_temp_directory_size": "0GB"}
    ) as db:
        wa, y27, row = measure(db, published)
        data["WA"] = dict(row, previous=len(wa), overlap=len(wa))
        combined.update(wa)
        current.update(y27)
        for state, entry in baseline()["states"].items():
            new, y27, row = measure(db, STAGE / state)
            old = set(
                json.loads((previous(state) / "web/index.json").read_bytes())["codes"]
            )
            stats = json.loads((STAGE / state / "data.json").read_bytes())["counts"]
            require(len(old) == entry["codes"] and old <= new, state + " lost codes")
            require(
                all(stats[k] == row[k] for k in ("codes", "prices", "counties")),
                state + " metadata",
            )
            combined.update(new)
            current.update(y27)
            data[state] = dict(row, previous=len(old), overlap=len(wa & new))
    return {"markets": data, "codes": len(combined), "codes_2027": len(current)}


def table(summary):
    lines = [
        "| Market | Prior codes | Expanded codes | Also in WA | Codes linked to 2027 plans | Counties with prices | Price rows |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for state, row in sorted(summary["markets"].items()):
        current = f"{row['codes_2027']:,}" if row["pairs"] else "—"
        lines.append(
            f"| {state} | {row['previous']:,} | {row['codes']:,} | {row['overlap']:,} | {current} | {row['counties']:,} | {row['prices']:,} |"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    summary = report()
    print(table(summary))
    print(
        "All markets",
        summary["codes"],
        "codes,",
        summary["codes_2027"],
        "linked to 2027 plans",
    )
    markets = summary["markets"]
    for scope in (list(markets), [s for s in markets if s != "WA"]):
        print(
            len(scope),
            {
                k: sum(markets[s][k] for s in scope)
                for k in (
                    "prices",
                    "counties",
                    "pairs",
                    "priced",
                    "unmatched",
                    "plans",
                    "priced_plans",
                )
            },
        )
    print("No 2027 plans", [s for s, r in markets.items() if not r["pairs"]])
    print(
        "No 2027 evidence",
        [s for s, r in markets.items() if r["pairs"] and not r["priced"]],
    )
    folder = Path("build/broad23")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "coverage.json").write_text(json.dumps(summary, sort_keys=True))
