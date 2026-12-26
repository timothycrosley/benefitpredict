"""Plan-specific evidence supplement. Do not widen matches to a whole network."""

import json
import sys
import tempfile
from pathlib import Path

import duckdb

from scripts import wa_lookup as wa
from scripts.broad_release import scanner
from scripts.marketplace_multipart import PARTS
from scripts.marketplace_panels import route_for
from scripts.national_breadth import STAGE
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def load(path):
    return json.loads(path.read_bytes())


def checked(path, digest):
    require(hashfile(path) == digest, "Evidence drift " + path.name)
    return str(path)


def hospital_rows(db, op):
    q = db.execute
    # Only verify a price already accepted by the full state specialty,
    # billing role, outlier and provider attribution checks.
    audit = load(op / "evidence.json")
    files = [
        checked(op / (state + ".parquet"), r["sha256"])
        for state, r in audit["states"].items()
    ]
    q(
        """create temp table audit as select a.*,r.tax,r.organization,substr(a.plan_id,6,2) state
      from read_parquet(?) a join read_parquet(?) r using(npi,city,postal)
      where r.kind='2' and r.state=substr(a.plan_id,6,2) and a.tier='PARTICIPATING'
       and a.in_basket and a.setting='outpatient' and a.billing_class='institutional'
       and a.service_codes='22' and a.modifiers='' and a.evidence='exact'""",
        [files, str(REG / "registry.parquet")],
    )
    q(
        "create temp table settings(npi varchar,provider varchar,code varchar,role varchar)"
    )
    rows = []
    for npi, practice, code, tax in q(
        "select distinct npi,organization,code,tax from audit"
    ).fetchall():
        for role, mode, pos in wa.rules("CPT", code):
            prefixes = (wa.web.WHO | wa.EXTRA)[role]
            if (
                not mode
                and wa.web._pos_ok("22", pos)
                and any(t.startswith(tuple(prefixes)) for t in tax.split())
            ):
                rows.append((npi, wa.web.tidy_name(practice), code, role))
    if rows:
        db.executemany("insert into settings values(?,?,?,?)", rows)
    for state in audit["states"]:
        q(
            """insert into matched select distinct a.state,2027,a.county,a.plan_id,a.network,a.code,
          v.provider,v.city,a.basis,p.role,p.modifier,a.cents,a.snapshot,a.last_updated_on,
          a.source_sha,a.billing_class,a.setting
          from audit a join settings k using(npi,code)
          join read_parquet(?) p on a.county=p.county and a.network=p.network and a.code=p.code
            and a.basis=p.basis and p.cents=[a.cents] and p.sources=[a.source_sha]
            and p.role=k.role and p.modifier=a.modifiers and p.snapshot=a.snapshot
          join read_parquet(?) v on p.county=v.county and p.provider_id=v.provider_id
            and v.provider=k.provider and v.city=a.city where a.state=?""",
            [
                str(STAGE / state / "prices.parquet"),
                str(STAGE / state / "providers.parquet"),
                state,
            ],
        )


def professional(db, st, supported, providers, added):
    db.execute(
        """insert into matched select distinct ?,2027,d.county,d.plan_id,d.network,d.code,
       v.provider,v.city,d.basis,d.role,d.modifier,d.cents,d.snapshot,d.last_updated_on,d.source_sha,
       'professional','outpatient'
       from read_parquet(?) d join read_parquet(?) v using(county,provider_id)
       join read_parquet(?) a using(network,county,provider_id,code,role,basis,modifier,snapshot)
       semi join basket using(code)
       where d.tier='PARTICIPATING' and d.basis='fee schedule' and d.modifier=''
          and a.cents=[d.cents] and a.sources=[d.source_sha]""",
        [st, supported, providers, added],
    )


def product_rows(db, path, billing, report, state="TX", oscar=False):
    if oscar:
        from scripts.marketplace_oscar_tx_rates import PANELS as routes

        PANELS = {k: (a, None, None, b, d) for k, (a, b, _, d) in routes.items()}
        if state != "TX":
            from scripts.marketplace_oscar_tx_expand import NETWORKS, route

            PANELS = {
                k: (r[3], None, None, r[2], r[4])
                for k, r in NETWORKS.items()
                if k.startswith(state) and k != "NE073"
            }
        keys = "county,plan_id"
        snapshot = "2026-12-01"
        setting = "both"
        restriction = "and t.setting='both' and (t.service_codes='CSTM-00' or regexp_full_match(t.service_codes,'[0-9]{2}(,[0-9]{2})*')) and t.modifiers='' and t.negotiated_type='negotiated' and t.negotiation_arrangement='ffs' and t.billing_class='professional'"
    elif state == "FL":
        from scripts.marketplace_floridablue_rates import PANELS

        keys = "county,plan_id"
        snapshot = "2026-11-02"
        setting = "both"
        restriction = "and t.setting='both' and t.service_codes='CSTM-00'"
    else:
        from scripts.marketplace_bcbstx import PANELS

        keys = "county"
        snapshot = "2026-11-16"
        setting = "outpatient"
        restriction = ""

    q = db.execute
    folder = (billing if state in report["integrated"] else STAGE) / state
    provider_hash = (
        report["integrated"][state]
        if state in report["integrated"]
        else load(folder / "data.json")
    )["sha256"]["providers.parquet"]
    for panel, (_, _, _, network, sha) in PANELS.items():
        proof = load(path / (panel + "-evidence.json"))
        require(
            proof["network"] == network
            and Path(proof["source"]).name == sha
            and (
                proof["panel"] == panel
                if state == "TX" and not oscar
                else proof["sha256"] == sha
            ),
            "Network drift",
        )
        if oscar:
            require(
                proof.get("product", proof.get("products")) == PANELS[panel][0]
                and proof["candidate"]["providers.parquet"] == provider_hash,
                "Oscar provider drift",
            )
        if oscar and state != "TX":
            url, hold = route(panel)
            eligible = set(PANELS[panel][0]) - set(hold)
            require(
                proof["group"] == "accepted"
                and proof["url"] == url
                and proof["hold"] == hold
                and len(eligible) == 1,
                "Ambiguous Oscar product",
            )
            require(
                q(
                    "select distinct left(plan_id,10) from read_parquet(?)",
                    [str(path / (panel + "-supported.parquet"))],
                ).fetchall()
                == [(next(iter(eligible)),)],
                "Wrong Oscar plan scope",
            )
        catalog = panel + "-catalog.parquet"
        supported = panel + "-supported.parquet"
        q(
            f"""create or replace temp table witnessed as select distinct c.plan_id,c.county,c.network,
          t.code,v.provider,v.city,t.role,t.cents,t.as_of::date as directory_date,t.expires,t.service_codes
          from read_parquet(?) t join read_parquet(?) c using({keys}) join read_parquet(?) v using(county,provider_id)
          semi join (from measures where candidate and state=? and evidence='network-name match') using(plan_id,county,network)
          semi join basket using(code)
          where c.network=? {restriction} and t.expires>=date '2027-01-01' and t.as_of::date between '2025-12-25' and '2026-12-25'""",
            [
                checked(path / supported, proof["files"][supported]),
                checked(path / catalog, proof["files"][catalog]),
                checked(
                    folder / "providers.parquet",
                    provider_hash,
                ),
                state,
                network,
            ],
        )
        units = panel + "-units.parquet"
        require(
            not q(
                """select plan_id,county,network,code,role from read_parquet(?) except
           select plan_id,county,network,code,role from witnessed""",
                [checked(path / units, proof["files"][units])],
            ).fetchall(),
            "Incomplete product witnesses",
        )
        q(
            """insert into matched select ?,2027,county,plan_id,network,code,provider,city,'negotiated',role,'',
           cents,?::date,directory_date,?,'professional',?,'product',expires,service_codes
           from witnessed""",
            [state, snapshot, sha, setting],
        )


def facility_products(db, path, product, score):
    from scripts.marketplace_bcbstx import PANELS

    audit = load(path / "evidence.json")
    require(
        audit["score"] == score.name and audit["directory_review"] == str(product),
        "Hospital proof mismatch",
    )
    evidence = checked(path / "evidence.parquet", audit["sha256"])
    q = db.execute
    q("create temp table product_hospitals as from read_parquet(?)", [evidence])
    q("create temp table permitted(network varchar,source_sha varchar)")
    db.executemany(
        "insert into permitted values(?,?)", [v[-2:] for v in PANELS.values()]
    )
    require(
        not q(
            "from product_hospitals anti join permitted using(network,source_sha) limit 1"
        ).fetchall(),
        "Panel source mismatch",
    )
    require(
        not q("""from product_hospitals anti join (from measures where candidate and state='TX'
        and evidence='network-name match') using(plan_id,county,network) limit 1""").fetchall(),
        "Unknown hospital route",
    )
    q("create temp table labels(organization varchar,ccn varchar,provider varchar)")
    db.executemany(
        "insert into labels values(?,?,?)",
        [
            (name, ccn, wa.web.tidy_name(name) + " (CMS " + ccn + ")")
            for name, ccn in q(
                "select distinct organization,ccn from product_hospitals"
            ).fetchall()
        ],
    )
    q("""insert into matched select distinct state,2027,county,plan_id,network,code,provider,city,basis,role,modifiers,cents,
        snapshot,as_of::date,source_sha,billing_class,setting,'product',expires,service_codes
        from product_hospitals join labels using(organization,ccn) semi join basket using(code)
        where billing_class='institutional' and basis='negotiated' and setting='outpatient' and modifiers=''
          and service_codes='' and expires>=date '2027-01-01' and as_of::date between '2025-12-25' and '2026-12-25'""")
    require(
        q("""select count(distinct (plan_id,county,code)) from matched where disclosure_level='product'
                 and billing_class='institutional'""").fetchall()[0][0]
        == sum(r["services"] for r in audit["results"]),
        "Hospital totals",
    )


def run(
    score,
    billing,
    directory,
    panels,
    nh,
    op,
    product=None,
    facilities=None,
    florida=None,
    oscar=None,
    oscar_fl=None,
    *others,
):
    with (
        reservation(5000000000) as root,
        duckdb.connect(
            config={
                "threads": 3,
                "memory_limit": "7GB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="participation-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        print(out, flush=True)
        q = db.execute
        report = load(score / "report.json")
        require(
            report["billing"]["candidate"] == billing.name
            and report["billing"]["directory"] == directory.name,
            "Candidate mismatch",
        )
        db.read_parquet(
            checked(score / "basket.parquet", report["files"]["basket.parquet"])
        ).create_view("basket")
        db.read_parquet(
            checked(score / "measures.parquet", report["files"]["measures.parquet"])
        ).create_view("measures")
        q("""create table matched(state varchar,year integer,county varchar,plan_id varchar,network varchar,code varchar,
            provider varchar,city varchar,basis varchar,role varchar,modifier varchar,cents bigint,snapshot date,
            directory_date date,source_sha varchar,billing_class varchar,setting varchar)""")
        for st, r in load(directory / "evidence.json")["states"].items():
            sha = report["integrated"][st]["sha256"]
            professional(
                db,
                st,
                checked(directory / (st + ".parquet"), r["sha256"]),
                checked(billing / st / "providers.parquet", sha["providers.parquet"]),
                checked(billing / st / "prices.parquet", sha["prices.parquet"]),
            )
        for st in ("MO", "IN"):
            path = panels / st
            ev = load(path / "evidence.json")
            require(
                ev["score"] == score.name and ev["route"] == route_for(st),
                "Panel mismatch",
            )
            professional(
                db,
                st,
                *[
                    checked(path / key, ev["files"][key])
                    for key in [
                        "supported.parquet",
                        "practices.parquet",
                        "added.parquet",
                    ]
                ],
            )
        ev = load(nh / "evidence.json")
        require(
            ev["score"] == score.name
            and load(op / "evidence.json")["score"] == score.name,
            "Review mismatch",
        )
        for sha in PARTS:
            professional(
                db,
                "NH",
                *[
                    checked(nh / sha / key, ev["hashes"][sha + "/" + key])
                    for key in [
                        "supported.parquet",
                        "practices.parquet",
                        "added.parquet",
                    ]
                ],
            )
        q(
            """delete from matched where state='NH' and not exists(select 1 from read_parquet(?) r
          where (r.plan_id,r.county,r.code,r.provider,r.city,r.cents,r.role,r.source_sha)=
           (matched.plan_id,matched.county,matched.code,matched.provider,matched.city,matched.cents,matched.role,matched.source_sha))""",
            [checked(nh / "review.parquet", ev["hashes"]["review.parquet"])],
        )
        hospital_rows(db, op)
        require(
            not q(
                """from matched anti join (from measures where candidate and evidence='exact') using(state,county,plan_id,network) limit 1"""
            ).fetchall(),
            "Plan mismatch",
        )
        require(
            not q("""from matched where cents<20 or directory_date not between '2025-12-25' and '2026-12-25'
          or snapshot!='2026-12-01' or year!=2027 or not regexp_full_match(source_sha,'[0-9a-f]{64}') limit 1""").fetchall(),
            "Invalid unit",
        )
        q("alter table matched add column disclosure_level varchar default 'plan'")
        q("alter table matched add column expiration_date date")
        q("alter table matched add column service_codes varchar")
        if product:
            product_rows(db, product, billing, report)
        if facilities:
            facility_products(db, facilities, product, score)
        if florida:
            product_rows(db, florida, billing, report, "FL")
        if oscar:
            product_rows(db, oscar, billing, report, oscar=True)
        if oscar_fl:
            product_rows(db, oscar_fl, billing, report, "FL", oscar=True)
        seen = {"TX", "FL"}
        for p in others:
            tags = {f.name[:2] for f in p.glob("*-evidence.json")}
            require(len(tags) == 1 and not tags.intersection(seen), "Repeated market")
            state = tags.pop()
            seen.add(state)
            product_rows(db, p, billing, report, state, oscar=True)
        if others:
            require(
                q(
                    "select count(distinct plan_id),count(distinct(plan_id,county)),count(distinct(plan_id,county,code)) from matched where disclosure_level='product' and left(plan_id,5) not in ('33602','16842','30252')"
                ).fetchall()
                == [(307, 3342, 99027)],
                "Oscar totals",
            )
        scan = scanner()
        for row in q("select distinct provider,city,role from matched").fetchall():
            for field in row:
                scan.string(field)
        summary = {}
        for (st,) in q("select distinct state from matched order by state").fetchall():
            dest = data_directory(out / st) / "participation.parquet"
            q(
                """copy (select * from matched where state=? order by code,county,plan_id,billing_class,provider,city,basis,role,cents,source_sha)
                 to ? (compression zstd)""",
                [st, str(dest)],
            )
            cur = q(
                """select disclosure_level,billing_class,basis,count(*) price_links,count(distinct plan_id) plans,count(distinct (plan_id,county)) offerings,
               count(distinct (plan_id,county,code)) services from matched where state=? group by 1,2,3 order by 1,2,3""",
                [st],
            )
            stats = [
                dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()
            ]
            print(st, stats, flush=True)
            summary[st] = {"stats": stats, "sha256": hashfile(dest)}
        total = q("""select count(distinct plan_id),count(distinct (plan_id,county)),count(distinct (plan_id,county,code)),
              count(distinct (plan_id,county,code)) filter(basis='negotiated') from matched where disclosure_level='plan'""").fetchall()[
            0
        ]
        print(total, flush=True)
        (out / "manifest.json").write_text(
            json.dumps(
                {
                    "states": summary,
                    "private": True,
                    "totals": total,
                    "oscar_states": list(map(str, others)),
                    "oscar_florida": str(oscar_fl) if oscar_fl else None,
                    "oscar_review": str(oscar) if oscar else None,
                    "florida_review": str(florida) if florida else None,
                    "facility_review": str(facilities) if facilities else None,
                    "product_review": str(product) if product else None,
                    "inputs": [
                        str(p) for p in (score, billing, directory, panels, nh, op)
                    ],
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
