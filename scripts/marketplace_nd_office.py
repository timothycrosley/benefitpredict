"""Audit Preferred Blue office rates with independently retained participation and billing evidence."""

import csv
import gzip
import hashlib
import json
import subprocess
import tempfile
from collections import defaultdict
from compression import zstd
from pathlib import Path

import duckdb
import ijson

from scripts.broad_release import scanner
from scripts.broad_roster import REG, ROLES, wa
from scripts.marketplace_basket import basket
from scripts.marketplace_billing import READER
from scripts.national_prices import BASE
from scripts.national_release import hashfile, screen_practices
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

HANDOFF = ROOT / "reports/national-coordination/discovery/nd-37160-prices-v1-x6d1g9ap"
DIRECTORY = ROOT / "raw/parity20/provider-01c686dd4f8c175d"
DIRECTORY_SHA = "303615e7bd59cb40ab26311148f4b9d619e38c2d22140507404393c49e2f5658"
PROOF = "944e4b8be46f8ec38fbdabf794f551664d99ffae215fe36a883e7216cca5a59d"
REVIEW = "59f346324786d780ec9ff9f11a43ec81d7fcba669b9739b4242b2dce28ee3e23"
REGISTRY = "f8660ef381b183f929148831254e577804258c3465eb34fbae6b4b0adaed682a"


def locations(record, targets):
    if (
        record.get("type") != "INDIVIDUAL"
        or not "2025-12-25" <= record["last_updated_on"] <= "2026-12-25"
    ):
        return
    for p in record["plans"]:
        if (
            p["plan_id"] not in targets
            or p["plan_id_type"] != "HIOS-PLAN-ID"
            or 2027 not in p["years"]
        ):
            continue
        for a in record["addresses"]:
            if a["state"] == "ND":
                yield (
                    str(record["npi"]),
                    p["plan_id"],
                    a["city"].upper().strip(),
                    a["zip"][:5],
                    p["network_tier"],
                    record["last_updated_on"],
                )


def route(review):
    _, sha = review["index"]
    with zstd.open(ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst"), "rb") as f:
        raw = f.read()
    require(hashlib.sha256(raw).hexdigest() == sha, "December index changed")
    index = json.loads(raw)
    group = index["reporting_structure"][review["structure"]]
    rows = [
        r for r in group["reporting_plans"] if r["plan_market_type"] == "individual"
    ]
    require(
        len(rows) == 10
        and all(
            r["plan_id_type"] == "hios"
            and r["plan_id"] == "37160ND241"
            and r["plan_name"].endswith(
                ":Blue Cross Blue Shield of North Dakota:320000005202"
            )
            for r in rows
        ),
        "ND product scope",
    )
    require(
        {r["plan_name"].split(":")[0] for r in rows}
        == {r["index_stem"] for r in review["plans"].values()},
        "Title mismatch",
    )
    require(
        sorted(r["location"] for r in group["in_network_files"])
        == [r["url"] for r in review["parts"]],
        "Mismatched parts",
    )
    listed = set()
    for c, (_, _, key, *_) in json.loads(
        Path("site/us/data/ND.json").read_bytes()
    ).items():
        for r in json.loads(Path("site/us/data/ND", key + ".json").read_bytes())[
            "plans"
        ]:
            if r["id"].startswith("37160ND241"):
                p = review["plans"][r["id"]]
                require(
                    c in p["fips"]
                    and r["name"] == p["title"]
                    and r["network"] == "Preferred Blue PPO-National"
                    and r["links"]["Summary of benefits"] == p["sbc"],
                    "Catalog mismatch",
                )
                listed.add((r["id"], c))
    require(len(listed) == 486, "Plan drift")
    return listed


def typed(sha, codes, date):
    source = ROOT / "archive/blobs" / sha[:2] / (sha + ".gz")
    with reservation(400000000) as root:
        cache = data_directory(root / "cache/national-coverage")
        path = cache / ("nd-office-" + sha)
        inputs = [sha, hashfile(READER), sorted(codes), date]
        if not path.exists():
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                folder = Path(tmp) / "data"
                subprocess.run(
                    [
                        READER,
                        "--input",
                        source,
                        "--out-dir",
                        folder,
                        "--expected-network",
                        "Preferred Blue PPO",
                        "--outpatient-only",
                        "--codes",
                        ",".join(sorted(codes)),
                    ],
                    check=True,
                    capture_output=True,
                    timeout=110,
                )
                meta = json.loads((folder / "meta.json").read_bytes())
                require(
                    meta["last_updated_on"] == date
                    and meta["reporting_entity_name"]
                    == "Blue Cross Blue Shield of North Dakota",
                    "Typed header drift",
                )
                hashes = {p.name: hashfile(p) for p in folder.iterdir()}
                (folder / "audit.json").write_text(
                    json.dumps({"inputs": inputs, "hashes": hashes})
                )
                folder.rename(path)
        proof = json.loads((path / "audit.json").read_bytes())
        require(
            proof["inputs"] == inputs
            and all(hashfile(path / k) == h for k, h in proof["hashes"].items()),
            "Typed evidence changed",
        )
        return path


def audit(db):
    require(
        hashfile(HANDOFF / "proof.json") == PROOF
        and hashfile(HANDOFF / "review.json") == REVIEW,
        "Changed handoff",
    )
    proof = json.loads((HANDOFF / "proof.json").read_bytes())
    review = json.loads((HANDOFF / "review.json").read_bytes())
    listed = route(review)
    parts = review["parts"]
    require(
        hashfile(HANDOFF / "terms.json")
        == "7e1f24ba32435270c330b7855309966f0e1b47d9e1384635dd9c6046313205b8",
        "Terms changed",
    )
    terms = json.loads((HANDOFF / "terms.json").read_bytes())["parts"]
    source = HANDOFF / "verified.csv.gz"
    require(
        hashfile(source) == proof["sha256"]
        and hashfile(DIRECTORY) == DIRECTORY_SHA
        and hashfile(REG / "registry.parquet") == REGISTRY,
        "Source drift",
    )
    codes = {x[0] for x in basket()}
    targets = defaultdict(set)
    rates = set()
    with gzip.open(source, "rt") as f:
        for r in csv.DictReader(f):
            p, n, c, code, role = (
                r[k] for k in ("plan_id", "npi", "county", "code", "role")
            )
            require(
                r["product"] == "37160ND241"
                and p.startswith(r["product"])
                and r["service_area"] == proof["puf"]["areas"][p]
                and r["network"] == "Preferred Blue PPO"
                and r["tin_type"] == "ein"
                and r["billing_class"] == "professional"
                and r["arrangement"] == "ffs"
                and r["basis"] == "negotiated"
                and r["setting"] == "outpatient"
                and r["expiry"] >= "2027-01-01"
                and int(r["cents"]) >= 20,
                "Invalid term",
            )
            if (
                r["modifier"]
                or code not in codes
                or not any(
                    a == role and not b and "11" in places
                    for a, b, places in wa.rules("CPT", code)
                )
            ):
                continue
            require("11" in r["pos"].split(","), "Incompatible POS")
            require(
                (p, c) in listed
                and r["updated"] == terms[r["part"]]["header"]["last_updated_on"],
                "Unlisted rate",
            )
            targets[n].add(p)
            rates.add(
                (
                    int(r["part"]),
                    int(r["group_id"]),
                    r["billing_key"],
                    n,
                    c,
                    p,
                    code,
                    role,
                    int(r["cents"]),
                    r["pos"],
                    r["updated"],
                )
            )
    sites = set()
    with DIRECTORY.open("rb") as f:
        for record in ijson.items(f, "item"):
            if str(record["npi"]) in targets:
                sites.update(locations(record, targets[str(record["npi"])]))
    q = db.execute
    q(
        "create temp table sites(npi varchar,plan_id varchar,city varchar,postal varchar,tier varchar,checked varchar)"
    )
    db.executemany("insert into sites values(?,?,?,?,?,?)", sorted(sites))
    q(
        "create temp table rates(part integer,provider_group_id bigint,biller varchar,npi varchar,county varchar,plan_id varchar,code varchar,role varchar,cents integer,pos varchar,updated varchar)"
    )
    db.executemany("insert into rates values(?,?,?,?,?,?,?,?,?,?,?)", sorted(rates))
    q("create temp table roles(role varchar,prefix varchar)")
    db.executemany(
        "insert into roles values(?,?)",
        [(role, v) for role in {r[7] for r in rates} for v in ROLES[role]],
    )
    q(
        """create temp table registry as select npi,county,upper(trim(city)) city,postal,tax from read_parquet(?)
    where state='ND' and kind='1' and regexp_full_match(county,'38[0-9]{3}')""",
        [str(REG / "registry.parquet")],
    )
    q("""create temp table matched as select r.*,g.city,g.postal,max(s.checked) checked
    from rates r join registry g using(npi,county) join sites s using(npi,plan_id,city,postal)
    where exists(select 1 from unnest(string_split(g.tax,' ')) x(t) join roles u on starts_with(t,u.prefix) where u.role=r.role)
    group by all having min(s.tier)=max(s.tier) and min(s.tier)='IN-NETWORK'""")
    print(
        "screen",
        len(rates),
        len(sites),
        q(
            "select count(*),count(distinct npi),count(distinct(plan_id,county)),count(distinct(plan_id,county,code)) from matched"
        ).fetchall(),
        flush=True,
    )
    q(
        "create temp table files(network varchar,digest varchar,snapshot date,scope varchar,part integer)"
    )
    for part, info in enumerate(parts, 1):
        sha = info["sha256"]

        report = terms[str(part)]
        require(
            report["sha256"] == sha and report["network"] == "Preferred Blue PPO",
            "Panel changed",
        )
        q(
            "insert into files values('37160:NDN001:2027',?,?,'inferred product match',?)",
            [sha, report["header"]["last_updated_on"], part],
        )
        q(
            "create temp table if not exists raw as select *,? digest from read_parquet(?) limit 0",
            [sha, str(BASE / "ND" / (sha + ".parquet"))],
        )
        q(
            "insert into raw select *,? digest from read_parquet(?)",
            [sha, str(BASE / "ND" / (sha + ".parquet"))],
        )
        require(
            hashfile(ROOT / "archive/blobs" / sha[:2] / (sha + ".gz")) == sha,
            "Raw source drift",
        )
        if not q("select 1 from matched where part=? limit 1", [part]).fetchone():
            continue
        folder = typed(sha, {r[6] for r in rates}, report["header"]["last_updated_on"])
        q(
            """create or replace temp table linked as select distinct m.*,p.tin,p.business_name
        from matched m join read_parquet(?) p using(provider_group_id,npi)
        join read_parquet(?) l using(provider_group_id) join (from read_parquet(?) qualify count(*) over(partition by rate_group_id)=1) t using(rate_group_id)
        where p.tin_type='ein' and t.negotiation_arrangement='ffs' and t.setting='outpatient'
        and t.expiration_date='9999-12-31' and m.part=? and t.billing_code=m.code and t.billing_code_type='CPT' and t.billing_class='professional'
        and t.negotiated_type='negotiated' and t.modifiers='' and t.service_codes=m.pos and round(t.negotiated_rate*100)=m.cents
        and regexp_full_match(p.tin,'[0-9]{2}-[0-9]{7}') and length(trim(p.business_name))>0""",
            [
                str(folder / (k + ".parquet"))
                for k in ("providers", "rate_providers", "rates")
            ]
            + [part],
        )
        q("create temp table if not exists verified as from linked limit 0")
        q("insert into verified from linked")
    print(
        "linked",
        q(
            "select count(*),count(distinct npi),count(distinct tin),count(distinct biller),count(distinct(plan_id,county)),count(distinct(plan_id,county,code)) from verified"
        ).fetchall(),
    )
    q(
        "create temp view plans as select distinct county,'37160:NDN001:2027' network from registry"
    )
    screen_practices(db, "ND", scanner())
    q("""create temp table eligible as
        with safe as (select biller from verified group by biller having count(distinct tin)=1 and count(distinct business_name)=1),
        single_id as (select tin from verified group by tin having count(distinct biller)=1 and count(distinct business_name)=1),
        single_rate as (select org,county,code,role from screened where modifier='' and basis='negotiated' group by all having count(distinct cents)=1)
        select distinct v.* exclude(tin,business_name),s.provider,s.digest,s.network,s.size
        from verified v semi join safe using(biller) semi join single_id using(tin)
        join files f on f.part=v.part
        join screened s on s.digest=f.digest and s.org='t'||replace(v.tin,'-','') and s.county=v.county and s.code=v.code and s.role=v.role and s.cents=v.cents and s.modifier='' and s.basis='negotiated' and upper(trim(s.city))=v.city
        semi join single_rate t on t.org=s.org and t.county=s.county and t.code=s.code and t.role=s.role""")
    print(
        "eligible",
        q(
            "select count(*),count(distinct npi),count(distinct biller),count(distinct(plan_id,county)),count(distinct(plan_id,county,code)) from eligible"
        ).fetchall(),
    )
    q("""create temp table kept as
        select * from eligible
        window w as (partition by county,plan_id,biller,role,code,cents)
        qualify count(distinct npi) over w>=3 or count(distinct npi) over w*5>=max(size) over w""")
    print(
        "kept",
        q(
            "select count(*),count(distinct npi),count(distinct biller),count(distinct(plan_id,county)),count(distinct(plan_id,county,code)) from kept"
        ).fetchall(),
    )
    print(
        "ambiguity",
        q(
            "select count(*) from (select biller from verified group by biller having count(distinct tin)>1 or count(distinct business_name)>1)"
        ).fetchall(),
    )


def build(db):
    audit(db)
    folder = (
        ROOT / "reports/national-coordination/discovery/nd-37160-prices-v1-x6d1g9ap"
    )
    proof = json.loads((folder / "proof.json").read_bytes())
    require(
        hashfile(folder / "0030.pdf") == proof["puf"]["bronze_0030"][1], "SBC drift"
    )
    sbc = subprocess.check_output(
        ["pdftotext", "-layout", "-f", "1", "-l", "1", folder / "0030.pdf", "-"],
        text=True,
    )
    require(
        all(x in sbc for x in ("BlueCare Bronze", "01/01/2027", "Plan Type: PPO")),
        "Bronze discrepancy",
    )
    with reservation(25000000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="nd-professional-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        data = out / "prices.parquet"
        db.execute(
            """copy (select 'ND' state_code,2027 as plan_year,*,
            'professional' as billing_class,'outpatient' as setting,'negotiated' as basis,
            '' as modifier,'ffs' as arrangement,'9999-12-31' as expiry,'IN-NETWORK' as tier,
            'inferred product match' as confidence from kept order by plan_id,county,code,role,biller,npi,part,provider_group_id)
            to ? (format parquet,compression zstd)""",
            [str(data)],
        )
        rows = db.execute(
            """select distinct plan_id,county,code,role,provider,city,cents,updated,biller from read_parquet(?) order by all""",
            [str(data)],
        ).fetchall()
        require(
            len({(p, c, k) for p, c, k, *_ in rows}) == 564
            and len({(p, c) for p, c, *_ in rows}) == 174,
            "Unreviewed ND change",
        )
        labels = json.loads(Path("site/us/data/ND.json").read_bytes())
        review = json.loads((folder / "review.json").read_bytes())
        page = out / "index.html"
        payload = {
            "rows": rows,
            "counties": {c: labels[c][0] for _, c, *_ in rows},
            "plans": {p: r["title"] for p, r in review["plans"].items()},
        }
        page.write_text(
            Path(__file__)
            .with_suffix(".html")
            .read_text()
            .replace("OFFICE_DATA", json.dumps(payload).replace("<", r"\u003c"))
        )
        manifest = {
            "private": True,
            "web": hashfile(page),
            "prices": hashfile(data),
            "review": REVIEW,
            "proof": PROOF,
            "directory": DIRECTORY_SHA,
            "registry": REGISTRY,
            "index": review["index"],
            "parts": review["parts"],
            "reader": hashfile(READER),
            "scope": "November disclosure for Preferred Blue PPO. 2027 participation and product-level rate inference only. Local biller keys are private aliases. No patient estimate.",
        }
        (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
        print(out, hashfile(out / "manifest.json"), len(rows))


MANIFEST = "1eaee21a206f6244247d1296aa9946ea698f3baecacb16800c9382e4981adb8c"
NETWORK = "37160:NDN001:2027"


def attach(db, folder=None):
    """Apply reviewed product coverage only. Never credit a direct plan price."""
    saved = db.execute("select version from imported where name='nd_office'").fetchone()
    if folder is None and saved is None:
        return
    folder = Path(folder or saved[0])
    path = folder / "manifest.json"
    require(hashfile(path) == MANIFEST, "Unreviewed ND prices")
    m = json.loads(path.read_bytes())
    data = folder / "prices.parquet"
    require(
        m["private"]
        and m["review"] == REVIEW
        and m["directory"] == DIRECTORY_SHA
        and hashfile(data) == m["prices"]
        and hashfile(folder / "index.html") == m["web"],
        "ND evidence changed",
    )
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d:
        d.read_parquet(data).create_view("prices")
        rows = d.execute(
            """select plan_id,county,code,digest,count(*),min(updated),min(checked)
         from prices where plan_year=2027 and state_code='ND' and network=? and basis='negotiated'
         and setting='outpatient' and billing_class='professional' and modifier='' and tier='IN-NETWORK'
         and confidence='inferred product match' and list_contains(string_split(pos,','),'11') and cents>=20
         group by all""",
            [NETWORK],
        ).fetchall()
        choices = d.execute(
            """select plan_id,county,code,count(distinct biller) from prices group by all"""
        ).fetchall()
    pairs = {(p, c) for p, c, *_ in rows}
    routes = {(p, c, h) for p, c, k, h, *_ in rows}
    require(
        len(pairs) == 174
        and len(choices) == 564
        and sum(r[4] for r in rows) == 3376
        and sum(n >= 3 for *_, n in choices) == 190,
        "Office coverage changed",
    )
    db.execute(
        "create table if not exists nd_service(plan,county,code,billers,primary key(plan,county,code)) without rowid"
    )
    require(
        not db.execute(
            "select 1 from product_unit where state='ND' and network<>? and plan like '37160ND241%' limit 1",
            (NETWORK,),
        ).fetchone(),
        "ND overlap",
    )
    db.execute("delete from nd_service")
    db.executemany("insert into nd_service values(?,?,?,?)", choices)
    for p, c in pairs:
        require(
            db.execute(
                """update offering set network=?,basis='inferred product match' where state='ND' and issuer='37160'
          and prior='missing route' and services=0 and plan=? and county=? and (network is null or
          (network=? and basis='inferred product match'))""",
                (NETWORK, p, c, NETWORK),
            ).rowcount
            == 1,
            "Conflicting ND offering",
        )
    for p, c, h in routes:
        require(
            db.execute(
                "select 1 from source where sha=? and url=?",
                (h, next(v["url"] for v in m["parts"] if v["sha256"] == h)),
            ).fetchone(),
            "Missing ND source",
        )
        db.execute(
            "insert or ignore into supply_route values(?,?,?,'inferred product match',?)",
            (p, c, NETWORK, h),
        )
        require(
            db.execute(
                "select network,basis from supply_route where plan=? and county=? and sha=?",
                (p, c, h),
            ).fetchone()
            == (NETWORK, "inferred product match"),
            "Route conflict",
        )
        db.execute(
            "insert or ignore into evidence values(?,?,'inferred product match')",
            (p, h),
        )
    db.execute("delete from product_unit where state='ND' and network=?", (NETWORK,))
    db.execute(
        "delete from product_component where state='ND' and network=?", (NETWORK,)
    )
    db.executemany(
        "insert into product_unit values('ND',?,?,?,?,'negotiated',?,?,?,?)",
        [
            (c, p, NETWORK, k, h, n, updated, checked)
            for p, c, k, h, n, updated, checked in rows
        ],
    )
    db.execute(
        """insert into product_component select state,county,plan,network,code,'professional',basis,sum(price_links),1
        from product_unit where state='ND' and network=? group by state,county,plan,network,code,basis""",
        (NETWORK,),
    )
    db.execute(
        "insert or ignore into contribution select 'product_inferred',plan||'/'||county||'/'||code,'discovery',? from nd_service",
        (PROOF,),
    )
    db.execute("replace into imported values('nd_office',?)", (str(folder),))


def reader_package(folder):
    """Export local product prices using the existing Dataset.corroborated_prices schema."""
    from decimal import Decimal

    from benefitpredict import Dataset

    require(hashfile(folder / "manifest.json") == MANIFEST, "Unreviewed package")
    m = json.loads((folder / "manifest.json").read_bytes())
    source = folder / "prices.parquet"
    require(hashfile(source) == m["prices"], "Unverified local price evidence")
    with (
        reservation(20_000_000) as root,
        duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="nd-reader-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        data = data_directory(out / "ND") / "participation.parquet"
        d.read_parquet(source).create_view("observed")
        d.execute(
            """copy (select distinct state_code as state,plan_year as year,county,plan_id,network,code,
          provider,city,basis,role,modifier,cents::bigint cents,updated::date as snapshot,checked::date as directory_date,
          digest as source_sha,billing_class,setting,'product' as disclosure_level,expiry::date as expiration_date,pos as service_codes,
          biller as billing_alias from observed order by all) to ? (format parquet, compression zstd)""",
            [str(data)],
        )
        d.read_parquet(data).create_view("result")
        checks = d.execute(
            """select county,plan_id,code,list(cents order by cents) from result group by all order by all"""
        ).fetchall()
        require(len(checks) == 564, "Lost an office unit")
        stats = {
            "disclosure_level": "product",
            "billing_class": "professional",
            "basis": "negotiated",
            "plans": len({p for c, p, k, a in checks}),
            "offerings": len({(p, c) for c, p, k, a in checks}),
            "services": len(checks),
            "price_links": sum(len(a) for c, p, k, a in checks),
        }
        (out / "manifest.json").write_text(
            json.dumps(
                {
                    "private": True,
                    "evidence": MANIFEST,
                    "source": str(folder),
                    "states": {"ND": {"sha256": hashfile(data), "stats": [stats]}},
                },
                indent=2,
            )
        )
        reader = Dataset(data.parent)
        for c, p, k, amounts in checks:
            rows = list(reader.corroborated_prices(k, county=c, plan_id=p, year=2027))
            require(
                [r["usd"] for r in rows] == [Decimal(v).scaleb(-2) for v in amounts]
                and all(
                    r["disclosure_level"] == "product"
                    and r["role"]
                    and r["billing_class"] == "professional"
                    and "11" in r["service_codes"].split(",")
                    for r in rows
                ),
                "Reader drift",
            )
        print(out, stats)


if __name__ == "__main__":
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "480MB", "max_temp_directory_size": "0GB"}
    ) as db:
        build(db)
