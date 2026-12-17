"""Package the private WA candidate from screened rows."""

import gzip
import hashlib
import json
import re
import shutil
import time
from collections import Counter
from zipfile import ZipFile

from python import bp
from scripts.wa_examples import checks
from scripts.wa_groups import classify, letters
from scripts.wa_scan import Scan, terms
from scripts.wa_simple import SITE, connect, wa


def load(p):
    return json.loads(p.read_bytes())


def emit(path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(gzip.compress(wa.encode(value), compresslevel=4, mtime=0))


def prepare(db, work):
    db.execute(f"create view incoming as from '{work}/keep.parquet'")
    groups, pairs = classify(db)
    for k, g in groups.items():
        g["part"] = "part-" + letters(hashlib.sha256(k.encode()).digest()[0] % 16)
    db.execute(
        """create table providers as select *,cast(row_number() over(partition by county order by label,city)-1 as integer) pid from (select distinct county,label,city from eligible)"""
    )
    # Office count for each listed group (several merged groups can share a label: keep the largest).
    db.execute(f"""create table offices as select county,label,city,max(locations) locations
        from '{work}/clinics.parquet' semi join providers using(county,label,city) group by all""")
    db.execute("""create table prices as
        select county, if(length(code)=3,'MS-DRG-'||code,code) billing,service,pid,net,
        coalesce(nullif(typ,''),'unspecified') basis,if(who='speech','speech-care',who) role_key,mode,
        list(distinct cents order by cents) amounts
        from eligible join mapping using(code) join providers using(county,label,city)
        group by all order by county,billing,pid,net,basis,role_key,mode""")
    db.execute("""create table spreads as
        select county,service,pid,net,basis,role_key,mode,list(distinct cents order by cents) amounts
        from (select *,unnest(amounts) cents from prices where starts_with(service,'group-'))
        group by all having count(distinct billing)>1 and max(cents)*10>min(cents)*13""")
    codes = {}
    for raw, group in sorted(pairs):
        code = group if group.startswith("MS-DRG-") else raw
        groups[group].setdefault("codes", []).append(code)
        codes[code] = group
    if (
        len(codes) != len(pairs)
        or len(codes)
        != db.execute("select count(distinct billing) from prices").fetchone()[0]
    ):
        raise ValueError("Code index mismatch")
    return groups, codes


def write(db, work, site, groups, codes, sources):
    catalog = json.loads(ZipFile(wa.CAT).read("benefitpredict_data_wa/index.json"))[
        "catalog"
    ]["plans"]
    routes = {(str(p["year"]), p["id"]): p for p in catalog}
    for s in sources.values():
        s["link"] = (
            "shared file, provider scope unverified"
            if s.get("note")
            else "verified" if s["coverage"] == "expanded" else "website route"
        )
    counties = [
        r[0]
        for r in db.execute(
            "select distinct county from providers order by county"
        ).fetchall()
    ]
    if len(counties) != 39:
        raise ValueError("Missing county")
    emit(
        site / "index.json.gz",
        {
            # Prices are each network's latest disclosure (see networks[*].date).
            # They are not plan-year rates; every plan year uses its network's prices.
            "prices": "latest",
            "networks": sources,
            "counties": counties,
            "groups": groups,
            "codes": codes,
            "format": 3,
        },
    )
    meds = load(SITE / "king/data/services.json")
    drugs = {k: meds[k] for k in ("lists", "listDates")}
    drugs["drugs"] = [
        {k: r[k] for k in ("id", "name", "on", "preventive") if k in r}
        for r in meds["drugs"]
        if "on" in r
    ]
    annual = load(SITE / "data/drugs.json")
    drugs["lists"].update(annual["lists"])
    drugs["directories"] = annual["directories"]
    drugs["annual"] = annual["drugs"]
    drugs["missing_lists"] = sorted(
        {
            p["drugs"]
            for path in SITE.glob("*/data/plans.json")
            for year in load(path).values()
            for p in year["plans"]
        }
        - drugs["lists"].keys()
    )
    for r in drugs["drugs"] + drugs["annual"]:
        r["name"] = re.sub(
            r"^(Finasteride|Ondansetron) ([45] mg)", r"\2 of \1", r["name"]
        )
    emit(site / "drugs.json.gz", drugs)
    for county in counties:
        d = site / bp.slug(county)
        b = load(SITE / d.name / "data/plans.json")
        for yr, book in b.items():
            for p in book["plans"]:
                route = routes[yr, p["id"]]
                p.update(network=route["network"], network_name=route["network_name"])
            for design in book["designs"].values():
                design.pop("source", None)
        providers = db.execute(
            "select label,city,coalesce(locations,0) from providers left join offices using(county,label,city) where county=? order by pid",
            [county],
        ).fetchall()
        referrals = {
            str(i): [n for n in sources if wa.needs_referral(n, name)]
            for i, (name, _, _) in enumerate(providers)
        }

        def display(label):
            label = re.sub(r" (\d{5})$", "", label)
            for old in [
                "massage therapy",
                "case management",
                "upper extremity",
                "behavior management",
                "local anesthesia",
                "medication management",
            ]:
                label = re.sub(old, "[…]", label, flags=re.IGNORECASE)
            return label

        # [name, city, offices]: offices counts the group's registered office addresses in the county.
        providers = [(display(name), city, n) for name, city, n in providers]
        b["providers"] = providers
        b["referrals"] = {k: v for k, v in referrals.items() if v}
        emit(d / "plans.json.gz", b)
        parts = {g["part"]: {} for g in groups.values()}
        for g, rows in db.execute(
            """select billing,to_json(list(json_array(pid,net,basis,role_key,mode,amounts) order by pid,net,basis,role_key,mode))
    from prices where county=? group by billing order by billing""",
            [county],
        ).fetchall():
            parts[groups[codes[g]]["part"]][g] = rows
        for part, table in parts.items():
            payload = (
                "{" + ",".join(json.dumps(k) + ":" + v for k, v in table.items()) + "}"
            )
            (d / (part + ".json.gz")).write_bytes(
                gzip.compress(payload.encode(), compresslevel=4, mtime=0)
            )
        flagged = db.execute(
            "select service,pid,net,basis,role_key,mode,amounts from spreads where county=? order by all",
            [county],
        ).fetchall()
        emit(d / "spreads.json.gz", flagged)
        print(county, len(providers), len(flagged), flush=True)


def stats(db, groups, codes):
    count = Counter(
        "group" if k.startswith("group-") else "DRG" if k.startswith("MS-") else "HCPCS"
        for k in groups
    )
    return {
        "keys": dict(count),
        "combined": sum(g["count"] > 1 for g in groups.values()),
        "covered": len(codes),
        "group_inputs": sum(k.startswith("group-") for k in codes.values()),
        "rows": db.execute("select count(*) from prices").fetchone()[0],
        "spreads": db.execute(
            "select count(*),count(distinct service) from spreads"
        ).fetchone(),
        "counties": db.execute("select count(distinct county) from prices").fetchone()[
            0
        ],
        "networks": db.execute(
            "select net,count(*) from prices group by net order by net"
        ).fetchall(),
    }


def package(work, base, mark):
    _timings, sources, _sums = load(work / "meta.json")
    root = work / "candidate"
    site = root / "website"
    root.mkdir(exist_ok=True)
    with connect(work) as db:
        groups, codes = prepare(db, work)
        report = stats(db, groups, codes)
        print(report, flush=True)
        mark("group")
        write(db, work, site, groups, codes, sources)
        mark("package data")
        (work / "counts.json").write_bytes(wa.encode(report))
    finish(work, base, mark)


def verify_examples(root, examples):
    reader = bp.download("WA", bundle=root / "WA.zip")
    hits = []
    for net, case in examples.items():
        for code, (plan, county, provider, city, cents, _, _) in case.items():
            matches = reader.lookup(county, codes=code, plan=plan)
            match = next(
                (
                    r
                    for r in matches
                    if r["code"] == code
                    and r["network"] == net
                    and r["basis"] == "negotiated"
                    and r["provider"] == provider
                    and r["city"] == city
                    and cents / 100 in r["prices"]
                ),
                None,
            )
            if not match or match not in reader.lookup(
                county, group=match["group"], plan=plan
            ):
                raise ValueError("Round trip failed")
            hits.append(
                [code, net, county, match["service"], provider, city, cents / 100]
            )
    if len(hits) != 10:
        raise ValueError("Missing source checks")
    return hits


def finish(work, base, mark):
    root = work / "candidate"
    site = root / "website"
    shutil.copyfile("scripts/wa_sources.html", site / "sources.html")
    shutil.copyfile("scripts/wa_local.html", site / "index.html")
    shutil.copyfile("scripts/wa_card.md", root / "README.md")
    shutil.copyfile("python/bp.py", root / "bp.py")
    if not (work / "deny.json").exists():
        with connect(work) as db:
            (work / "deny.json").write_bytes(wa.encode(sorted(terms(db))))
    scan = Scan(set(load(work / "deny.json")))
    # These two exact enum tokens denote a metal tier and a benefit category.
    scan.words.difference_update({"gold", "lab"})
    mark("dictionary")
    report = load(work / "counts.json")
    members = {}
    for p in sorted(site.rglob("*")):
        if p.is_file():
            members[p.relative_to(site).as_posix()] = p
    members.update({n: root / n for n in ("bp.py", "README.md")})
    with ZipFile(root / "WA.zip", "w") as z:
        for name, path in members.items():
            z.write(path, name)
    (root / "WA.sha256").write_text(wa.digest(root / "WA.zip") + "\n")
    mark("archive")
    with ZipFile(root / "WA.zip") as z:
        if z.namelist() != list(members):
            raise ValueError("Archive membership")
        for name, path in members.items():
            data = path.read_bytes()
            if data != z.read(name):
                raise ValueError("Archive changed")
            scan.file(name, data)
    scan.file("WA.sha256.txt", (root / "WA.sha256").read_bytes())
    scan.string("WA.zip")
    mark("scan")
    if not (work / "examples.json").exists():
        (work / "examples.json").write_bytes(wa.encode(checks(work)))
    report["examples"] = verify_examples(root, load(work / "examples.json"))
    mark("spot checks")
    report.update(
        bytes={
            k: sum(p.stat().st_size for n, p in members.items() if k in n)
            for k in (
                "plans.json",
                "part-",
                "spreads",
                "drugs",
                "index.json",
            )
        },
        website=sum(p.stat().st_size for p in site.rglob("*") if p.is_file()),
        bundle=(root / "WA.zip").stat().st_size,
        members=len(members),
        terms=len(scan.words),
    )
    timing, _, sums = load(work / "meta.json")
    report["seconds"] = timing
    report["missing_drug_lists"] = json.loads(
        gzip.decompress((site / "drugs.json.gz").read_bytes())
    )["missing_lists"]
    report["scan"] = "passed"
    report["prices"] = "latest"
    report["spread_columns"] = [
        "group",
        "provider index in county plans",
        "network",
        "rate basis",
        "specialty",
        "modifier",
        "distinct amounts in cents",
    ]
    report["plans"] = {
        year: len(
            {
                p["id"]
                for path in SITE.glob("*/data/plans.json")
                for p in load(path)[year]["plans"]
            }
        )
        for year in ("2026", "2027")
    }
    for name, content in [("audit.json", report), ("sources.json", sums)]:
        data = wa.encode(content)
        scan.file(name, data)
        (root / name).write_bytes(data)
    print(report, flush=True)
    target = base / "wa-codes"
    if target.exists():
        target = base / ("release-" + time.strftime("%Y%m%dT%H%M%S"))
    root.rename(target)
    print(target, flush=True)
