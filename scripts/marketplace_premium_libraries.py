"""Index independently checked private premium libraries without counting overlapping listings twice."""

import json
from contextlib import nullcontext
from pathlib import Path

import duckdb

from scripts.marketplace_newmexico import AGES
from scripts.national_release import hashfile
from scripts.national_verify import require

REVIEWS = {
    "a54f22b339fe1f65a71910d601f9a3a7c35efea52d6123bc48603edcc4e97267": ("MD", 872),
    "30ae4ea8aed7dfdb295a0d7e3b08366b144f312ce1bfb35efe3adf5069d1bacd": ("ID", 100),
    "5cc82376bb009b5590004fee15baa5a4b54bedf8d314f8e9f83f6e2fe94074b1": ("PA", 3871),
    "393e1d9fc0041ca1337332d4818106e85fc1464a0ae3ec09d4e7d8c13e0a416d": ("PA", 1615),
    "5cecfef25ae92698d27d11fb4db2118fdeabeb7f998f78900454adaa4dfa8f03": ("GA", 14738),
    "cf36205cc4faabf5bbabb9d7b77d2452031cb0b9414d1624367d749d5f032853": ("WA", 1194),
    "d27fdd12663aa3ce61fe2feb97e1aa54e8efea9c88da8abc569bbdb2fc03dfbd": ("PA", 2256),
    "f28563e6b9e0a2d0446109c4570d57338f964f42972a3a858787a9187b706919": ("PA", 798),
    "c91c549e53feeb8d5f0ae12f10f29dfaa22645df0298fede2a52ea22db0af5f4": ("NJ", 792),
    "a3a3ae8a4f8a4f5ca136fda4ab6829b866119a87e3999ef2fd28c507a60d5a2f": ("NM", 812),
    "f46397ed74a9a79e4fd2e0548eb59f6fa963a8226ced61c71a234db7d63881e8": ("PA", 1458),
}


FEDERAL = "fd463c8f8f218a59a7a1426cefb9e5f376a12eed48ea36b930bb38244a4a9fc1"


def packages(folder):
    summary = folder / "summary.json"
    if summary.is_file():
        require(hashfile(summary) == FEDERAL, "Unreviewed state package set")
        for state, (digest, n, _, _) in json.loads(summary.read_bytes()).items():
            yield folder / state, state, n, digest
    else:
        digest = hashfile(folder / "manifest.json")
        require(digest in REVIEWS, "Unreviewed premium library")
        state, n = REVIEWS[digest]
        yield folder, state, n, digest


def verified(folder):
    return [r for spec in packages(folder) for r in schedules(*spec)]


def schedules(folder, state, n, digest):
    manifest = folder / "manifest.json"
    require(hashfile(manifest) == digest, "State proof changed")
    m = json.loads(manifest.read_bytes())
    data = folder / state / "individual.parquet"
    require(
        m["private"]
        and hashfile(data) == m["individual"][state]
        and hashfile(folder / "index.html") == m["web"],
        "Changed library",
    )
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d:
        rows = d.execute(
            """select state,county,plan_id,min(source_sha),list(age_band order by age_band),
        count(distinct source_sha),count(*) filter(where year=2027 and monthly_cents>0 and tobacco_monthly_cents>=monthly_cents and length(source_sha)=64)
        from read_parquet(?) group by state,county,plan_id""",
            [str(data)],
        ).fetchall()
    require(
        len(rows) == n
        and all(
            s == state and ages == sorted(AGES) and sources == 1 and valid == 51
            for s, c, p, h, ages, sources, valid in rows
        ),
        "Incomplete premium schedules",
    )
    if state == "WA":
        from scripts.marketplace_wa_individual import geography

        names = {v: k for k, v in geography().items()}
        return [(s, names[c], p, h, digest) for s, c, p, h, *_ in rows]
    return [(s, c, p, h, digest) for s, c, p, h, *_ in rows]


def exclude_lancaster(db):
    import subprocess

    from scripts.marketplace_pa_other_individual import ADVANCE, STANDARD, sources

    path, filing = sources("45127")
    text = subprocess.check_output(
        ["pdftotext", "-f", "50", "-l", "50", "-layout", path, "-"], text=True
    )
    for pid in STANDARD | ADVANCE:
        (line,) = [" ".join(v.split()) for v in text.splitlines() if pid + "01" in v]
        require(
            "On Exchange" in line
            and (
                "All (excluding Lancaster)" if pid in STANDARD else "Combined Lancaster"
            )
            in line,
            "Capital PPO geography drift",
        )
    with db:
        db.execute(
            "create table if not exists county_exclusion(state,plan,county,reason,proof,primary key(state,plan,county)) without rowid"
        )
        available = {
            r[0]
            for r in db.execute(
                "select plan from offering where state='PA' and county='42071' and issuer='45127'"
            )
        }
        require(
            available in (ADVANCE, STANDARD | ADVANCE), "Unexpected Lancaster scope"
        )
        for pid in STANDARD:
            if pid in available:
                require(
                    db.execute(
                        "delete from offering where state='PA' and county='42071' and plan=? and services=0 and network is null and prior='missing route'",
                        (pid,),
                    ).rowcount
                    == 1,
                    "Recheck Lancaster prices",
                )
            db.execute(
                "replace into county_exclusion values('PA',?,'42071','On-exchange service area excludes Lancaster, page 50',?)",
                (pid, filing["sha256"]),
            )
            db.execute(
                "insert or ignore into contribution values('excluded_county',?,'discovery',?)",
                (pid + "/42071", filing["sha256"]),
            )
        db.execute(
            "insert or ignore into source values(?,?)",
            (filing["source"], filing["sha256"]),
        )


def index_benefits(db, libraries):
    """Keep exact federal standard designs once per plan, linked only to their reviewed schedules."""
    from scripts.marketplace_discovery import clean

    db.execute("""create table if not exists library_design(state,plan,variant,terms_sha,manifest,
        sbc,formulary,directory,primary key(state,plan)) without rowid""")
    db.execute("delete from library_design")
    for folder in libraries:
        if not (folder / "summary.json").is_file():
            continue
        with duckdb.connect(
            config={"threads": 1, "max_temp_directory_size": "0GB"}
        ) as d:
            for path, state, n, digest in packages(folder):
                rows = d.execute(
                    """select plan_id,min(standard_terms),min(sha256(standard_terms)),
                count(distinct standard_terms),count(standard_terms),count(*) from read_parquet(?) group by 1""",
                    [str(path / state / "individual.parquet")],
                ).fetchall()
                require(sum(r[-1] for r in rows) == 51 * n, "Missing design rows")
                for pid, raw, sha, variants, present, total in rows:
                    require(
                        variants == 1 and present == total,
                        "Conflicting standard design",
                    )
                    terms = json.loads(raw)
                    require(
                        terms["id"] == pid + "-01"
                        and terms["benefits"]
                        and terms["ded"]
                        and terms["max"],
                        "Missing standard benefits",
                    )
                    links = [
                        clean(terms[k] or "") or None
                        for k in ("source", "formulary", "directory")
                    ]
                    db.execute(
                        "insert into library_design values(?,?,?,?,?,?,?,?)",
                        (state, pid, terms["id"], sha, digest, *links),
                    )


def apply(db, libraries, *, commit=True):
    key = "premium_libraries"
    if not libraries:
        saved = db.execute(
            "select version from imported where name=?", (key,)
        ).fetchone()
        if not saved:
            return
        libraries = list(map(Path, json.loads(saved[0])))
    schedules = [r for folder in libraries for r in verified(folder)]
    with db if commit else nullcontext():
        db.execute(
            "create table if not exists premium_library(state,county,plan,source_sha,manifest,primary key(state,county,plan)) without rowid"
        )
        db.execute("delete from premium_library")
        db.executemany("insert into premium_library values(?,?,?,?,?)", schedules)
        index_benefits(db, libraries)
        require(
            not db.execute("""select 1 from premium_library l left join canonical_offering o using(state,county,plan)
            where o.plan is null limit 1""").fetchone(),
            "Unlisted premium",
        )
        db.execute(
            "replace into imported values(?,?)",
            (key, json.dumps(list(map(str, libraries)))),
        )


LIMITED = {
    "bce658b112d36154165abb7062e4770c66ad6bbe5a32c150084a2d12de23d92c": (
        "DC",
        13,
        "non-tobacco only",
    ),
    "066e3a87c32938baefa528dacacc5f892fd807f380c7b22b83a2cffafa23cf83": (
        "MN",
        1830,
        "preliminary",
    ),
    "846a9d3da2a30044f8944ab7eeb3c481eb84a8dd6fa9b1aec9a631b99778f4e6": (
        "MD",
        30,
        "ZIP required",
    ),
    "ffcaff68c0e036c6f29cbb46c504391fa9492c2dcbdd067e11c3e5124ca41430": (
        "OR",
        694,
        "preliminary",
    ),
    "deff6f90ff1b5324b5eb4c182be5cd3b4e61a1e0d48444f1a08aee57cee9b135": (
        "CO",
        2008,
        "preliminary",
    ),
    "0fff2f6574b898bd55773da24833b62dd3ce1f557df075cc9bc0ffde9ba79c99": (
        "CA",
        1251,
        "ZIP required · individual rate",
    ),
    "f8e2f89696992d5b969c41064f090de235dff2f1cff4408945b2713cc22f788b": (
        "AK",
        444,
        "ZIP3 required",
    ),
    "7aa471d5c85aa347682e318e520d45502db7cfa00e9908d869c79c6c40e20ebd": (
        "NV",
        1016,
        "non-tobacco only",
    ),
}


def limited(db, folders, *, commit=True):
    if not folders:
        prior = db.execute(
            "select version from imported where name='limited_libraries'"
        ).fetchone()
        if not prior:
            return
        folders = list(map(Path, json.loads(prior[0])))
    out = []
    for folder in folders:
        path = folder / "manifest.json"
        digest = hashfile(path)
        require(digest in LIMITED, "Unreviewed restricted schedules")
        state, n, scope = LIMITED[digest]
        m = json.loads(path.read_bytes())
        data = folder / state / "individual.parquet"
        require(
            m["private"]
            and hashfile(data) == m["individual"][state]
            and hashfile(folder / "index.html") == m["web"],
            "Schedule package drift",
        )
        require(
            bool(m.get("preliminary")) == (scope == "preliminary"),
            "Schedule status mismatch",
        )
        prefix = "area" if state == "CA" else "zip3" if state == "AK" else "''"
        condition = (
            "tobacco_monthly_cents>=monthly_cents"
            if state in {"AK", "MD"} or scope == "preliminary"
            else "tobacco_monthly_cents is null"
        )
        if state == "MD":
            require(m.get("requires_zip5") is True, "Missing ZIP guard")
            condition += " and array_length(zips)>0 and len(list_filter(zips,lambda x: regexp_full_match(x,'[0-9]{5}')))=len(zips)"
        with duckdb.connect(
            config={"threads": 1, "max_temp_directory_size": "0GB"}
        ) as d:
            rows = d.execute(
                f"""select state,county,{"original_id" if state == "DC" else "plan_id"},{prefix} prefix_key,list(age_band order by age_band),
                count(*) filter(where year=2027 and monthly_cents>0 and {condition} and length(source_sha)=64)
                from read_parquet(?) group by all""",
                [str(data)],
            ).fetchall()
        require(
            len(rows) == n
            and all(
                s == state
                and bands == sorted(AGES)
                and valid == 51
                and (state != "AK" or (len(z) == 3 and z.isdigit()))
                for s, c, p, z, bands, valid in rows
            ),
            "Limited schedule mismatch",
        )
        out.extend((s, c, p, z, scope, digest) for s, c, p, z, *_ in rows)
    with db if commit else nullcontext():
        db.execute(
            "create table if not exists limited_library(state,county,plan,zip3,scope,manifest,primary key(state,county,plan,zip3)) without rowid"
        )
        db.execute("delete from limited_library")
        db.executemany("insert into limited_library values(?,?,?,?,?,?)", out)
        require(
            not db.execute("""select 1 from limited_library l left join canonical_offering o using(state,county,plan)
        left join premium_library f using(state,county,plan) where o.plan is null or f.plan is not null limit 1""").fetchone(),
            "Unknown or redundant limited schedule",
        )
        db.execute(
            "replace into imported values('limited_libraries',?)",
            (json.dumps(list(map(str, folders))),),
        )


def additions(prior, folders):
    """Supersede prior packages only with all their approved source keys intact."""
    paths = list(prior)
    for folder in folders:
        path = str(folder.resolve())
        if path in paths:
            continue
        extra = {r[:4] for r in verified(folder)}
        for old in paths.copy():
            previous = {r[:4] for r in verified(Path(old))}
            if previous & extra:
                require(previous <= extra, "Partial overlap with prior schedules")
                paths.remove(old)
        paths.append(path)
    return paths


NY_REVIEW = "daae54c62d6d53f0e50f0ba06875d3171e03929e63fe3c6e65ca8f07a8b29bf3"

SUPPLEMENTS = {
    "6accc41d5452eb5ff0530cd31c69f21c30291a40187002b362a22b21b12b79bc": (
        "LA",
        1112,
        "cash",
    ),
    "add4d4846e77192838fcdcf5ee05b714e1e5d46d06a9f7adb38a8bb664059c2c": (
        "CT",
        8,
        "benchmark",
    ),
    "f0d2ec63cb6c91cf1422a3721da253e68c02707104e116e16d4d64e12eb03606": (
        "IL",
        4,
        "minimum",
    ),
    NY_REVIEW: ("NY", 4135, "household"),
    "956b131211b19a270743f6588023e5f60cfc2ae6d20cf90acb638442da7a1528": (
        "VT",
        364,
        "household",
    ),
    "f57f95cd356972c969ade505c29ee260b65255446c9feb83c483983de1d3dda9": (
        "TX",
        3347,
        "cash",
    ),
}


def new_york_counties(db, folder):
    import csv
    import re
    import subprocess

    from scripts.marketplace_ny_individual import COUNTIES, MVP

    path = folder / "manifest.json"
    require(hashfile(path) == NY_REVIEW, "Unreviewed NY evidence")
    m = json.loads(path.read_text())
    e = m["new_evidence"]
    for k in ("filing", "exhibit", "rates", "federal"):
        src = m["sources"][e[k]]
        require(hashfile(Path(src["path"])) == src["sha256"], "MVP source drift")
    app = m["sources"][e["filing"]]["path"]
    page = subprocess.check_output(
        ["pdftotext", "-layout", "-f", "37", "-l", "37", app, "-"], text=True
    )
    entries = [line.split() for line in page.splitlines() if "Yes" in line.split()]
    names = {
        name.removesuffix(" County")
        .upper()
        .replace("ST. LAWRENCE", "SAINT LAWRENCE"): fips
        for fips, (name, *_) in json.loads(COUNTIES.read_text()).items()
    }
    approved = {
        names[
            " ".join(
                tokens[
                    : next(i for i, v in enumerate(tokens) if re.fullmatch("[1-8]", v))
                ]
            )
        ]
        for tokens in entries
    }
    require(hashfile(folder / "new.csv") == m["new"], "MVP additions changed")
    with (folder / "new.csv").open() as f:
        rows = list(csv.DictReader(f))
    prior = {
        r[0]
        for r in db.execute(
            "select county from offering where state='NY' and plan=?", (MVP,)
        )
    }
    extra = {r["county"] for r in rows}
    require(
        len(prior) == 5
        and len(approved) == 45
        and len(extra) == len(rows) == 40
        and prior | extra == approved
        and all(r["plan_id"] == MVP for r in rows),
        "MVP coverage drift",
    )
    db.executemany(
        """insert into offering
      select state,?,plan,issuer,carrier,'56184:NYN001:2027','NYN001','issuer service area',
      'official supplemental listing',0,0,0,0,256 from offering where state='NY' and plan=? limit 1""",
        [(c, MVP) for c in sorted(extra)],
    )


def supplements(db, folders):
    import csv

    db.execute(
        "create table if not exists family_schedule(state,county,original,plan,manifest,primary key(state,county,original),unique(state,county,plan)) without rowid"
    )
    db.execute(
        "create table if not exists cash_charge(npi,asof,code,modifier,revenue,cdm,cents,manifest,primary key(npi,asof,code,modifier,revenue,cdm)) without rowid"
    )
    db.execute(
        "create table if not exists age_anchor(state,county,plan,age,cents,kind,manifest,primary key(state,county,plan,age)) without rowid"
    )
    db.execute("delete from age_anchor")
    db.execute("delete from family_schedule")
    db.execute("delete from cash_charge")
    db.execute("""create table if not exists cash_terms(npi,asof,code,modifier,revenue,cdm,billing_class,setting,
        primary key(npi,asof,code,modifier,revenue,cdm)) without rowid""")
    db.execute("delete from cash_terms")
    for folder in map(Path, folders):
        path = folder / "manifest.json"
        digest = hashfile(path)
        state, n, kind = SUPPLEMENTS[digest]
        m = json.loads(path.read_bytes())
        require(
            m["private"] and hashfile(folder / "index.html") == m["web"],
            "Unverified supplement",
        )
        if kind in ("benchmark", "minimum"):
            data = folder / state / "individual.parquet"
            require(
                hashfile(data) == m["individual"][state], "Changed single-age control"
            )
            with duckdb.connect(
                config={"threads": 1, "max_temp_directory_size": "0GB"}
            ) as d:
                cells = d.execute(
                    """select state,county,plan_id,age,monthly_cents from read_parquet(?) where year=2027 and state=? and age=21 and age_band='21' and benchmark_only and monthly_cents>0 and tobacco_monthly_cents is null and source_sha=?""",
                    [str(data), state, m["source_sha"]],
                ).fetchall()
            require(len(cells) == n, "Unexpected single-age cells")
            for st, c, p, age, cents in cells:
                require(
                    db.execute(
                        "select 1 from canonical_offering where state=? and county=? and plan=?",
                        (st, c, p),
                    ).fetchone(),
                    "Unlisted benchmark",
                )
                if state == "CT":
                    require(
                        db.execute(
                            "select reported_cents from ct_benchmark_comparison where plan=? and county=? and age=?",
                            (p, c, age),
                        ).fetchone()
                        == (cents,),
                        "CT age benchmark drift",
                    )
                else:
                    require(
                        m["identity_inferred"]
                        and p == "54322IL0090010"
                        and cents == (46460 if c == "17111" else 49879),
                        "Illinois minima drift",
                    )
                db.execute(
                    "insert into age_anchor values(?,?,?,?,?,?,?)",
                    (st, c, p, age, cents, kind, digest),
                )
            continue
        if kind == "cash":
            data = folder / "charges.csv"
            require(hashfile(data) == m["csv"], "Cash charges changed")
            with data.open() as f:
                rows = list(csv.DictReader(f))
            require(
                len(rows) == n
                and all(
                    r["source_sha"] == m["sha256"]
                    and r["npi"] == m["npi"]
                    and r["date"] == m["date"]
                    and int(r["discounted_cash_cents"]) > 0
                    for r in rows
                ),
                "Cash line drift",
            )
            db.executemany(
                "insert into cash_terms values(?,?,?,?,?,?,?,?)",
                [
                    (
                        r["npi"],
                        r["date"],
                        r["hcpcs"],
                        r["modifier"],
                        r["revenue_code"],
                        r["cdm"],
                        r["billing_class"],
                        r["setting"],
                    )
                    for r in rows
                ],
            )
            db.executemany(
                "insert into cash_charge values(?,?,?,?,?,?,?,?)",
                [
                    (
                        r["npi"],
                        r["date"],
                        r["hcpcs"],
                        r["modifier"],
                        r["revenue_code"],
                        r["cdm"],
                        int(r["discounted_cash_cents"]),
                        digest,
                    )
                    for r in rows
                ],
            )
            continue
        data = folder / state / "family.parquet"
        require(hashfile(data) == m["family"][state], "Family prices changed")
        with duckdb.connect(
            config={"threads": 1, "max_temp_directory_size": "0GB"}
        ) as d:
            rows = d.execute(
                f"""select state,county,{"original_id" if state == "VT" else "plan_id"},plan_id,list(tier order by tier),
             count(*) filter(where year=2027 and monthly_cents>0 and length(source_sha)=64)
             from read_parquet(?) group by all""",
                [str(data)],
            ).fetchall()
        require(
            len(rows) == n
            and all(
                st == state
                and tiers == ["couple", "family", "individual", "parent"]
                and valid == 4
                for st, c, o, p, tiers, valid in rows
            ),
            "Invalid family tiers",
        )
        db.executemany(
            "insert into family_schedule values(?,?,?,?,?)",
            [(st, c, o, p, digest) for st, c, o, p, *_ in rows],
        )
    require(
        not db.execute("""select 1 from family_schedule f left join canonical_offering o
        on f.state=o.state and f.county=o.county and f.original=o.plan where o.plan is null limit 1""").fetchone(),
        "Unlisted household schedule",
    )
    db.execute(
        "replace into imported values('supplements',?)",
        (json.dumps(list(map(str, folders))),),
    )


def extend(folders, restricted=(), extra=()):
    """Append libraries to a finished checkpoint without rebuilding priced services."""
    import time

    from scripts.marketplace_coordination import publish_local
    from scripts.marketplace_discovery import DEST, open_db
    from scripts.wa_storage import data_directory, reservation

    with reservation(250000000):
        db = open_db(data_directory(DEST) / "inventory.sqlite")
        try:
            target = DEST / "progress.json"
            progress = json.loads(target.read_bytes())
            at, inputs = db.execute(
                "select at,inputs from coverage_history order by at desc limit 1"
            ).fetchone()
            current = dict(db.execute("select name,version from imported"))
            require(
                at == progress["generated_at"] and json.loads(inputs) == current,
                "Inventory changed, rebuild first",
            )
            prior = json.loads(current.get("premium_libraries", "[]"))
            paths = additions(prior, folders)
            old_limited = json.loads(current.get("limited_libraries", "[]"))
            new_limited = list(
                dict.fromkeys(old_limited + [str(f.resolve()) for f in restricted])
            )
            prior_extra = json.loads(current.get("supplements", "[]"))
            combined = list(
                dict.fromkeys(prior_extra + [str(f.resolve()) for f in extra])
            )
            with db:
                db.execute("begin immediate")
                if combined != prior_extra:
                    supplements(db, combined)
                if paths != prior:
                    apply(db, list(map(Path, paths)), commit=False)
                if new_limited != old_limited:
                    limited(db, list(map(Path, new_limited)), commit=False)
                if new_limited:
                    require(
                        not db.execute(
                            "select 1 from limited_library join premium_library using(state,county,plan) limit 1"
                        ).fetchone(),
                        "Overlapping premium scopes",
                    )
            if paths != prior or new_limited != old_limited or combined != prior_extra:
                progress["generated_at"] = time.time()
                progress["completed_attempts"] = 0
                progress["tasks_per_second"] = 0
                progress["elapsed"] = 0
                temp = target.with_suffix(".tmp")
                temp.write_text(json.dumps(progress, indent=2))
                temp.replace(target)
            publish_local(db, progress)
            print(
                db.execute(
                    "select state,count(*),count(distinct plan) from premium_library group by state"
                ).fetchall()
            )
        finally:
            db.close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("full", nargs="*", type=Path)
    parser.add_argument("--restricted", nargs="+", type=Path, default=[])
    parser.add_argument("--supplements", nargs="+", type=Path, default=[])
    args = parser.parse_args()
    extend(args.full, args.restricted, args.supplements)
