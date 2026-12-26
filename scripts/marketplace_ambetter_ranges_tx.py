"""Independent retained TX and KY Ambetter professional term and group audit."""

import csv
import gzip
import json
import tempfile
from compression import zstd
from decimal import Decimal
from pathlib import Path

import duckdb
import ijson

from scripts.broad_roster import wa
from scripts.marketplace_ga_alliant_oscar import Fingerprint
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

META = ROOT / "reports/national-discovery/ambetter-tx-sites-t0q34tk5"
LEADS = ROOT / "reports/national-discovery/tx29418-target-adcckvdy/leads.parquet"
DAC = ROOT / "reports/national-coordination/discovery/tx29418-dac-7q9pgz2z/tx_dac.json"
SHA = "cd585e772e5f55983cd6acd67740f07b9e62002b1537ce27b8aea63c83d4c633"
PIN = "d371979797d4ff31b571d7dde5d4a76a2a0e2ce1ea71221eb794e2376b376c82"


KY_META = ROOT / "reports/national-discovery/ambetter-ky-review-a1y873f4"
KY_PIN = "b358d60cfeafa29334541261096c8887840b815c8c9da78de2190b81ecb63e27"
KY_SHA = "6f3c0799e8b8013520ad5adbc3429025640817ac6660b7b222bc0638430e727b"
KY_BASE = (
    ROOT / "staging/national-coverage/participation-jp4qqtba/KY/participation.parquet"
)
KY_BASE_HASH = "36e83f1f619e54a7e475e314f5d64e45fed6778314f1cbde5c8fe3ae405da536"


def connect(ky=False):
    meta, pin, sha = (KY_META, KY_PIN, KY_SHA) if ky else (META, PIN, SHA)
    require(
        hashfile(meta / "evidence.json") == pin
        and (
            ky
            or hashfile(LEADS)
            == "341993f3586ea52561ca902c4687130283342e846a43017c8b2bdcfbd579fcf7"
        ),
        "Prior drift",
    )
    e = json.loads((meta / "evidence.json").read_bytes())
    source = Path(e["source"])
    proof = json.loads((source / "evidence.json").read_bytes())
    require(
        e["sha256"] == proof["inputs"]["digest"] == sha
        and all(hashfile(source / k) == v for k, v in proof["hashes"].items())
        and all(hashfile(meta / k) == v for k, v in e["files"].items()),
        "Inputs",
    )
    db = duckdb.connect(
        config={"threads": 1, "memory_limit": "175MB", "max_temp_directory_size": "0GB"}
    )
    for table in ("providers", "rates", "rate_providers"):
        db.read_parquet(str(source / f"{table}.parquet")).create_view(table)
    for name, path in [
        ("prior", meta / "evidence.parquet"),
        ("ident", meta / "identity_map.parquet"),
    ]:
        db.read_parquet(str(path)).create_view(name)
    if ky:
        db.execute(
            """create temp table leads as select npi,county target,code,role,cents/100.0 negotiated_rate,city,postal,provider_group_id,rate_group_id from prior limit 0"""
        )
    else:
        db.read_parquet(str(LEADS)).create_view("leads")
    return db


def refs(events):
    for key, event, value in events:
        yield key, event, value
        if key == "provider_references" and event == "end_array":
            return


def raw(ky=False):
    db = connect(ky)
    sha = KY_SHA if ky else SHA
    label_name = "Exchange KY" if ky else "Exchange TX"
    wanted = {
        int(v)
        for (v,) in db.execute(
            "select npi from prior union select npi from leads"
        ).fetchall()
    }
    docs = (
        None
        if ky
        else {
            int(k): set(v)
            for k, v in json.loads(
                (
                    Path(json.loads((META / "evidence.json").read_bytes())["source"])
                    / "groups.json"
                ).read_bytes()
            ).items()
            if "Exchange TX" in v
        }
    )
    db.close()
    groups = []
    terms = []
    seen = set()
    with zstd.open(ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst")) as f:
        stream = Fingerprint(f)
        ev = ijson.parse(stream)
        for row in ijson.items(refs(ev), "provider_references.item"):
            gid = row["provider_group_id"]
            label = set(row["network_name"])
            if label_name not in label:
                continue
            require(
                gid not in seen
                and (docs[gid] == label if docs else label == {label_name}),
                "Labels",
            )
            seen.add(gid)
            for g in row["provider_groups"]:
                tin = g["tin"]
                if tin.get("type") != "ein":
                    continue
                for npi in wanted.intersection(g["npi"]):
                    groups.append((gid, npi, tin["value"].replace("-", "")))
        require(ky or seen == set(docs), "Group drift")
        for i, item in enumerate(ijson.items(ev, "in_network.item")):
            if item["billing_code_type"] != "CPT":
                continue
            for j, r in enumerate(item["negotiated_rates"]):
                target = seen.intersection(r.get("provider_references", []))
                if not target:
                    continue
                for k, p in enumerate(r["negotiated_prices"]):
                    if p["billing_class"] != "professional" or p.get(
                        "billing_code_modifier"
                    ):
                        continue
                    cents = Decimal(str(p["negotiated_rate"])) * 100
                    services = p.get("service_code", [])
                    constraints = (
                        bool(str(p.get("additional_information", "")).strip())
                        or bool(set(r) - {"negotiated_prices", "provider_references"})
                        or bool(
                            set(p)
                            - {
                                "billing_class",
                                "expiration_date",
                                "negotiated_rate",
                                "negotiated_type",
                                "service_code",
                                "setting",
                                "billing_code_modifier",
                                "additional_information",
                            }
                        )
                    )
                    for gid in target:
                        terms.append(
                            (
                                gid,
                                item["billing_code"],
                                int(cents),
                                ",".join(services),
                                p["setting"],
                                p["negotiated_type"],
                                item["negotiation_arrangement"],
                                p["expiration_date"],
                                constraints,
                                i,
                                j,
                                k,
                                len(r["negotiated_prices"]),
                                cents == int(cents),
                            )
                        )
        require(stream.digest.hexdigest() == sha, "Raw changed")
    require(groups and terms, "Incomplete raw extraction")
    print(len(groups), len(terms), sum(r[8] for r in terms), flush=True)
    with reservation(50000000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="ky-ambetter-raw-" if ky else "tx-ambetter-raw-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        for name, values in [("groups", groups), ("terms", terms)]:
            with gzip.open(out / (name + ".csv.gz"), "wt", compresslevel=2) as f:
                writer = csv.writer(f)
                writer.writerow(
                    ["gid", "npi", "bill"]
                    if name == "groups"
                    else [
                        "gid",
                        "code",
                        "cents",
                        "places",
                        "setting",
                        "kind",
                        "arrangement",
                        "expires",
                        "conditions",
                        "item",
                        "entry",
                        "price",
                        "multiplicity",
                        "exact",
                    ]
                )
                writer.writerows(values)
        print(out, {p.name: hashfile(p) for p in out.iterdir()}, flush=True)


RAW = ROOT / "reports/national-discovery/tx-ambetter-raw-7pn2rxij"
RAWS = {
    "groups": "8e98b7dfa533ae90490eebce7d4f94bb2831dd457dd270ffe496a4049c9b5adb",
    "terms": "44a5d4af0ad8c679987191ed02adf991859fa58b108715ae27dc5546d44eaf48",
}


KY_RAW = ROOT / "reports/national-discovery/ky-ambetter-raw-9_xh0vk7"
KY_RAWS = {
    "groups": "4490d735c5c77d6ff1e28ccb22ee9e7faa210eda19ead1397e8a806bfca6d1f4",
    "terms": "9ff038f3754960ce217cf2fec64b641d06acf1b5e7a0f331392a6dea30ed6de3",
}


def audit(ky=False):
    db = connect(ky)
    q = db.execute
    for key, sha in (KY_RAWS if ky else RAWS).items():
        p = (KY_RAW if ky else RAW) / (key + ".csv.gz")
        require(hashfile(p) == sha, "Raw projection drift")
        if key == "groups":
            q(
                """create table tied as select distinct gid::int gid,npi,bill from read_csv(?, all_varchar=true)""",
                [str(p)],
            )
        else:
            q(
                """create table raw_rates as select gid::int gid,code,cents::bigint cents,places,setting,kind,arrangement,expires,
                conditions::boolean conditions,item::int item,entry::int entry,price::int price,multiplicity::int multiplicity,exact::boolean exact
             from read_csv(?, all_varchar=true)""",
                [str(p)],
            )
    q("create table applies(code varchar,role varchar,pos varchar[])")
    db.executemany(
        "insert into applies values (?,?,?)",
        [
            (code, role, list(pos))
            for code, role in q(
                "select distinct code,role from prior union select distinct code,role from leads"
            ).fetchall()
            for r, m, pos in wa.rules("CPT", code)
            if not m and role == r
        ],
    )
    q(
        f"""create table orig as
      select distinct 'prior' origin,p.npi,p.county,p.provider_id,p.code,p.role,p.cents,g.bill,p.city,p.postal,
        p.provider_group_id gid,p.rate_group_id rid,p.setting,list_intersect(a.pos,string_split(p.service_codes,',')) needed
      from prior p join tied g on p.npi=g.npi and p.provider_group_id=g.gid
      join ident i on i.provider_id=p.provider_id and i.county=p.county and i.org='t'||g.bill and upper(trim(i.city))=upper(trim(p.city))
      join applies a on a.code=p.code and a.role=p.role
      where source_sha=? and p.billing_class='professional' and p.negotiated_type='negotiated' and p.modifiers=''
       and p.negotiation_arrangement='ffs' and snapshot=?
       {" " if ky else "and contains(network_labels,'Exchange TX')"}
      union
      select distinct 'leads',p.npi,p.target,null,p.code,p.role,round(p.negotiated_rate*100)::bigint,g.bill,p.city,p.postal,
        p.provider_group_id,p.rate_group_id,'outpatient',['11']
      from leads p join tied g on p.npi=g.npi and p.provider_group_id=g.gid""",
        [KY_SHA if ky else SHA, "2026-12-02" if ky else "2026-12-07"],
    )
    require(
        q("select count(*) from orig where origin='prior'").fetchone()[0]
        * (22 if ky else 17)
        == q("select count(*) from prior").fetchone()[0],
        "Mismatch prior evidence",
    )
    conflict_table(db)
    return db


def conflict_table(db):
    q = db.execute
    q("""create temp table alternatives as select distinct g.npi,g.bill,t.* from tied g join raw_rates t using(gid)
      semi join orig o on o.npi=g.npi and o.code=t.code""")
    q("""create temp table audited as
      with stats as (select o.*, count(*) filter(t.bill=o.bill and t.gid=o.gid and t.cents=o.cents) original,
       count(distinct t.cents) filter(t.bill=o.bill) same_bill_amounts,
       count(distinct t.cents) npi_amounts,count(distinct t.bill) bills,
       count(*) filter(t.bill=o.bill) same_bill_terms,
       count(distinct t.cents) filter(t.bill=o.bill and t.multiplicity=1) singleton_amounts
      from orig o join alternatives t on t.npi=o.npi and t.code=o.code
        and list_has_any(string_split(t.places,','),o.needed)
        and t.setting=o.setting and t.kind='negotiated' and t.arrangement='ffs' and t.expires='12/31/9999'
        and t.cents>0 and t.exact and not t.conditions group by all)
      select * from stats""")


BASE = (
    ROOT / "staging/national-coverage/participation-jp4qqtba/TX/participation.parquet"
)
BASE_HASH = "16b7469e3a37368749dcb48f70aee5cad255340a44b28a2161cad87566a0c7ac"


def screen(db, ky=False):
    base, pin, sha = (KY_BASE, KY_BASE_HASH, KY_SHA) if ky else (BASE, BASE_HASH, SHA)
    require(hashfile(base) == pin, "Prior package drift")
    db.read_parquet(str(base)).create_view("original")
    q = db.execute
    q(
        "create view target as from original where plan_id like '72001KY%'"
        if ky
        else "create view target as from original where plan_id like '29418TX%'"
    )
    require(
        q("select count(*) from target where source_sha=?", [sha]).fetchone()[0]
        == (51766 if ky else 298486),
        "Scope",
    )
    require(
        q("select count(*) from audited where original=0").fetchone()[0] == 0,
        "Unverified term",
    )
    require(
        q("select count(*) from audited").fetchone()
        == q("select count(*) from orig").fetchone(),
        "Unverified lead",
    )
    q("""create temp table decisions as
      select o.county,o.code,i.provider,i.city,o.role,o.cents,p.service_codes,
          count(distinct o.bill) bills,bool_or(o.same_bill_amounts>1) conflict,
          bool_or(o.npi_amounts>1) clinician_conflict, bool_or(o.same_bill_terms>1) multiple_terms
      from audited o join ident i on i.provider_id=o.provider_id and i.county=o.county
      join (select distinct county,provider_id,npi,code,role,cents,service_codes from prior) p
       on p.provider_id=o.provider_id and p.county=o.county and p.npi=o.npi and p.code=o.code and p.role=o.role and p.cents=o.cents
      where origin='prior' group by all""")
    q("""create temp table display as
       select *,count(distinct cents) over(partition by county,code,provider,city,role)>1 ambiguous_price
       from decisions""")
    print(
        q(
            """select conflict,ambiguous_price,bills>1,count(*) from display group by all"""
        ).fetchall()
    )
    print(
        q(
            "select count(*) from target join display using(county,code,provider,city,role,cents,service_codes)"
        ).fetchone()
    )
    q("""create temp view retained as select t.* from target t join display using(county,code,provider,city,role,cents,service_codes)
           where not conflict and not ambiguous_price and bills=1""")
    print(
        q(
            "select count(*),count(distinct (plan_id,county)),count(distinct (plan_id,county,code)) from retained"
        ).fetchone()
    )


def stats(q, t):
    rows = q(
        f"""select disclosure_level,billing_class,basis,count(*) price_links,count(distinct plan_id) plans,count(distinct (plan_id,county)) offerings,count(distinct (plan_id,county,code)) services from {t} group by all order by all"""
    )
    return [dict(zip([k[0] for k in rows.description], v)) for v in rows.fetchall()]


def build(ky=False):
    state, issuer, base, pin, sha, raw_pins, before, after, nplans = (
        ("KY", "72001KY", KY_BASE, KY_BASE_HASH, KY_SHA, KY_RAWS, 51766, 20504, 22)
        if ky
        else ("TX", "29418TX", BASE, BASE_HASH, SHA, RAWS, 298486, 141882, 17)
    )
    db = audit(ky)
    q = db.execute
    q("set enable_progress_bar=false")
    screen(db, ky)
    require(
        q(
            "select count(*) from target join display using(county,code,provider,city,role,cents,service_codes)"
        ).fetchone()
        == q("select count(*) from target").fetchone(),
        "Target projection mismatch",
    )
    require(
        q("select count(*) from display").fetchone()[0] * nplans == before, "Plan total"
    )
    q(f"""create view corrected as
      select t.* from original t where t.plan_id not like '{issuer}%' union all from retained""")
    q("""create view cases as select o.origin,o.npi,o.county,o.provider_id,o.city,o.postal,o.role,o.code,o.cents prior_cents,o.gid prior_gid,
      o.rid prior_rate_group,o.same_bill_amounts,o.npi_amounts,t.cents,t.gid,t.item,t.entry,t.price,t.places,t.setting,t.kind,t.arrangement,
      t.expires,t.conditions,t.multiplicity from audited o join alternatives t using(npi,bill,code)
      where list_has_any(string_split(t.places,','),o.needed)
        and t.setting=o.setting and t.kind='negotiated' and t.arrangement='ffs' and t.expires='12/31/9999'
        and t.cents>0 and t.exact and not t.conditions and o.same_bill_amounts>1""")
    detail = {
        "input": str(base),
        "before": pin,
        "raw_source": sha,
        "raw_projections": raw_pins,
        "prior": stats(q, "target"),
        "retained": stats(q, "retained"),
        "rules": "Exclude conflicting same-NPI same-EIN unmodified professional negotiated FFS cents with compatible role and POS, setting, expiry. Reject collapsed ambiguous provider city identity or prices. No claim that different billers are the same practice.",
    }
    with reservation(100000000) as root:
        folder = Path(
            tempfile.mkdtemp(
                prefix=f"ambetter-{state.lower()}-recheck-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        p = data_directory(folder / state) / "participation.parquet"
        db.table("corrected").write_parquet(
            str(p), compression="zstd", row_group_size=50000
        )
        db.read_parquet(str(p)).create_view("replay")
        require(
            q("select count(*) from replay").fetchone()[0]
            == q("select count(*) from original").fetchone()[0] - before + after,
            "Unexpected kept rows",
        )
        for table in ["original", "replay"]:
            print(
                q(
                    f"select count(*),bit_xor(hash(t)) from {table} t where plan_id not like '{issuer}%'"
                ).fetchone()
            )
        require(
            q(
                f"select count(*),bit_xor(hash(t)),sum(hash(t)) from original t where plan_id not like '{issuer}%'"
            ).fetchone()
            == q(
                f"select count(*),bit_xor(hash(t)),sum(hash(t)) from replay t where plan_id not like '{issuer}%'"
            ).fetchone(),
            "Other issuers changed",
        )
        for (plan,) in q("select distinct plan_id from target").fetchall():
            require(
                not q(
                    """with x as (from replay where plan_id=?), y as (from retained where plan_id=?)
               (from x except all from y) union all (from y except all from x) limit 1""",
                    [plan, plan],
                ).fetchall(),
                "Incorrect retained rows",
            )
        for table in ["display", "cases"]:
            db.table(table).write_parquet(
                str(folder / f"{table}.parquet"), compression="zstd"
            )
        detail.update(
            sha256=hashfile(p),
            groups=stats(q, "replay"),
            artifacts={f.name: hashfile(f) for f in folder.glob("*.parquet")},
        )
        (folder / "audit.json").write_text(json.dumps(detail, indent=2))
        print(folder, detail, flush=True)
    db.close()


def candidate_review():
    import hashlib

    from scripts.marketplace_ambetter_ky import CATALOG, INDEX
    from scripts.marketplace_ambetter_ky import PIN as KY_PINS
    from scripts.marketplace_ambetter_ky_expand import routes

    db = audit()
    q = db.execute
    require(
        hashfile(DAC)
        == "3ffc83a726404ae6cb025e4033e3a2dc71007aafbaa3b6a6a6d771b9fb328943",
        "DAC projection changed",
    )
    db.read_parquet(str(META / "catalog.parquet")).create_view("catalog")
    with zstd.open(ROOT / "archive/blobs/e8" / (INDEX + ".json.zst")) as f:
        raw_index = f.read()
    require(
        hashlib.sha256(raw_index).hexdigest() == INDEX
        and hashfile(CATALOG) == KY_PINS["plans"],
        "Catalog sources",
    )
    titles = {
        p["plan_id"]: p["marketing_name"]
        for p in json.loads(CATALOG.read_bytes())
        if p["plan_id"].startswith("29418TX")
        and p["plan_id_type"] == "HIOS-PLAN-ID"
        and 2027 in p["years"]
        and p["network"] == [{"network_tier": "PREFERRED"}]
    }
    inventory = q(
        "select plan_id,name,county,network,'Premier' from catalog"
    ).fetchall()
    matched = list(routes("TX", json.loads(raw_index), titles, inventory, {}))
    require(len(matched) == len(inventory) == 2567, "Catalog drift")
    membership = (
        ROOT
        / "reports/national-discovery/ambetter-directory-dcj47l_y/memberships.parquet"
    )
    require(
        hashfile(membership)
        == "4376568d7c538a84824782d63baa2ce98417f015492e7c461a7d850348e9573d",
        "Plan membership changed",
    )
    db.read_parquet(str(membership)).create_view("membership")
    q("""create temp table qualified as select target,plan_set,list(distinct plan_id order by plan_id) plans
      from (select distinct target,plan_set from leads) join membership using(plan_set)
      join catalog using(plan_id) where target=county group by all having count(distinct plan_id)=17""")
    require(
        q(
            "select count(*) from leads anti join qualified using(plan_set,target)"
        ).fetchone()
        == (0,),
        "Plan gap",
    )
    q(
        """create temp table dac as select unnest(rows,recursive:=true) from read_json_auto(?)""",
        [str(DAC)],
    )
    q("""create temp table matched as
        select distinct l.*,x.bill,d.pac,d.address_id,concat_ws('|',d.state,d.postal,d.city,d.street,d.suite) physical_key,d.row dac_row,d.specialty,x.same_bill_amounts,x.same_bill_terms,x.npi_amounts,
        x.original,qual.plans from audited x join leads l on x.npi=l.npi and x.code=l.code and x.county=l.target
        and x.gid=l.provider_group_id and x.rid=l.rate_group_id and x.postal=l.postal and x.city=l.city
        join qualified qual on qual.target=l.target and qual.plan_set=l.plan_set
        join dac d on d.state=l.state and d.npi=l.npi and d.postal=l.postal and d.city=l.city and d.street=upper(l.street)
        and replace(upper(d.suite),'SUITE ','STE ')=replace(upper(l.suite),'SUITE ','STE ') and coalesce(d.suppressed_suite,'')=''
        and regexp_replace(upper(d.business),'[^A-Z0-9]','','g')=regexp_replace(upper(l.business_name),'[^A-Z0-9]','','g')
        where x.origin='leads'""")
    q("""create temp table checked as with conflicts as (
         select m.bill,m.physical_key,m.code,count(distinct t.cents) as site_amounts
         from (select distinct bill,physical_key,code from matched) m join
         (select distinct bill,physical_key,npi from matched) c using(bill,physical_key)
         join tied g on g.bill=m.bill and g.npi=c.npi join raw_rates t on t.gid=g.gid and t.code=m.code
         where list_contains(string_split(t.places,','),'11') and t.setting='outpatient' and t.kind='negotiated' and t.arrangement='ffs'
            and t.expires='12/31/9999' and t.cents>0 and t.exact and not t.conditions
         group by all)
         select m.* exclude(bill),site_amounts,dense_rank() over(order by bill) source_billing_key
         from matched m join conflicts using(bill,physical_key,code)""")
    print(
        q(
            """select city,count(distinct npi),count(distinct code) filter(site_amounts=1),list(distinct code order by code) filter(site_amounts=1 and role='primary') from checked where city in ('PORT LAVACA','YOAKUM') group by all"""
        ).fetchall()
    )
    print(
        q(
            """select count(distinct npi),count(distinct npi) filter(site_amounts=1),count(distinct npi) filter(site_amounts=1 and code='99213') from checked"""
        ).fetchall()
    )
    return db


def stage_candidates():
    db = candidate_review()
    with reservation(10000000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="tx29418-billing-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        path = out / "checked.parquet"
        db.table("checked").write_parquet(str(path), compression="zstd")
        (out / "manifest.json").write_text(
            json.dumps(
                {
                    "source": SHA,
                    "dac": hashfile(DAC),
                    "review": hashfile(path),
                    "scope": "Hold all. ZCTA hints only. No address county assignment. Exact DAC street, suite, city, NPI, billing name, unmodified professional negotiated POS-11 singleton target. Exclude site_amounts > 1 or same_bill_amounts > 1. Require case review of business location, specialty, procedure, age, actual office delivery and prior product scope.",
                },
                indent=2,
            )
        )
        print(out, hashfile(path))
    db.close()
