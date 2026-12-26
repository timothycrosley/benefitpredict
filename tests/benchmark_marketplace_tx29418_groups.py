"""Non-admitting primary site and shared professional billing audit, TX 29418."""

import json
import os
import tempfile
from pathlib import Path

import duckdb

from scripts.broad_roster import ROLES, wa
from scripts.marketplace_ambetter_ranges_tx import LEADS, META, PIN
from scripts.marketplace_bcbstx_choices import PARENT
from scripts.marketplace_bcbstx_rates import codes
from scripts.marketplace_tx_ed import FILES, NET, read
from scripts.marketplace_wellpoint_distance import PART
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def prepare(d):
    q = d.execute
    for name in ["catalog", "addresses", "memberships", "providers", "rates", "links"]:
        path, pin = FILES[name]
        require(
            path.stat().st_size < 25_000_000 and hashfile(path) == pin, "Input drift"
        )
        d.read_parquet(str(path)).create_view(name)
    parent = PART / "TX/participation.parquet"
    require(
        hashfile(parent) == PARENT
        and hashfile(LEADS)
        == "341993f3586ea52561ca902c4687130283342e846a43017c8b2bdcfbd579fcf7"
        and hashfile(META / "evidence.json") == PIN,
        "Screen drift",
    )
    d.read_parquet(str(parent)).create_view("screen")
    d.read_parquet(str(LEADS)).create_view("secondary")
    q(
        """create temp table gaps as select distinct county,plan_id from catalog anti join screen using(county,plan_id)
       where network=? and plan_id like '29418TX%'""",
        [NET],
    )
    require(
        q(
            "select count(*),count(distinct county),count(distinct plan_id) from gaps"
        ).fetchall()
        == [(1190, 70, 17)],
        "Gap scope",
    )
    q("""create temp table addresses_current as
       select distinct npi,city,postal,street,suite,accepting from addresses semi join (
        select plan_set from memberships semi join gaps using(plan_id) group by plan_set having count(distinct plan_id)=17)
        using(plan_set) where state='TX' and as_of=date '2026-12-11'""")
    q(
        """create temp table sites as
       select distinct a.*,r.county,r.tax from addresses_current a join read_parquet(?) r using(npi,postal)
       semi join gaps using(county)
       where r.state='TX' and r.kind='1' and upper(trim(r.city))=a.city and a.street<>''
       qualify count(distinct (street,suite)) over(partition by npi,a.city,postal)=1""",
        [str(REG / "registry.parquet")],
    )
    q("create temp table rules(code varchar,role varchar,prefix varchar)")
    d.executemany(
        "insert into rules values(?,?,?)",
        [
            (c, r, p)
            for c in codes()
            for r, m, places in wa.rules("CPT" if c.isdigit() else "HCPCS", c)
            if not m and "11" in places
            for p in ROLES[r]
            if not p.startswith("282N")
        ],
    )
    q("""create temp table scoped as select distinct s.* exclude(token),r.code,r.role
      from (select *,unnest(string_split(tax,' ')) token from sites) s join rules r on starts_with(s.token,r.prefix)""")
    q("""create temp table clinicians as select distinct npi,provider_group_id gid,replace(tin,'-','') bill,upper(trim(business_name)) billname
       from providers semi join scoped using(npi)
       where tin_type='ein' and regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}') and replace(tin,'-','')<>'000000000'""")
    q("""create temp table groupsizes as select provider_group_id gid,count(distinct npi) people,count(distinct tin) bills
         from providers where provider_group_id in (select gid from clinicians) group by all""")
    q("""create temp table group_bills as select distinct provider_group_id gid,replace(tin,'-','') bill from providers
       where tin_type='ein' and replace(tin,'-','') in (select bill from clinicians)""")
    labels = json.loads(read("labels"))
    q("create temp table labels(gid bigint)")
    d.executemany(
        "insert into labels values(?)",
        [(int(k),) for k, v in labels.items() if "Exchange TX" in v],
    )
    raw, pin = FILES["terms"]
    require(hashfile(raw) == pin, "Raw terms drift")
    q(
        """create temp table raw as select distinct gid::bigint gid,code,cents::bigint cents,places, multiplicity::int nprices
       from read_csv(?,all_varchar=true) where kind='negotiated' and setting='outpatient' and arrangement='ffs' and expires='12/31/9999' and conditions='False' and exact='True' and cents::bigint>=20 and list_contains(string_split(places,','),'11')""",
        [str(raw)],
    )
    q("""create temp table offers as
       select distinct l.provider_group_id gid,r.rate_group_id rid,billing_code code,round(100*negotiated_rate)::bigint cents,service_codes places,
          coalesce(negotiated_type='negotiated' and negotiation_arrangement='ffs' and setting='outpatient' and billing_code_type='CPT'
           and expiration_date='12/31/9999' and modifiers='' and negotiated_rate>=0.2 and isfinite(negotiated_rate)
           and abs(round(negotiated_rate*100)-negotiated_rate*100)<1e-7 and list_contains(string_split(service_codes,','),'11'),false) valid
       from rates r join links l using(rate_group_id)
       where billing_class='professional' and coalesce(modifiers,'')='' and (list_contains(string_split(service_codes,','),'11') or coalesce(service_codes,'') in ('','00','CSTM-00'))""")
    q("""create temp table candidates as
        select distinct s.*,c.gid,c.bill,c.billname,g.people,g.bills,o.cents,o.rid,o.places,r.nprices,
         exists(select 1 from secondary x where x.npi=s.npi and x.target=s.county and x.code=s.code) known
        from scoped s join clinicians c using(npi) join groupsizes g using(gid) join offers o using(gid,code)
        semi join labels using(gid) join raw r using(gid,code,cents,places)
        where o.valid""")
    q("""create temp table screened as with billcheck as (
          select bill,code,bool_and(valid) and count(distinct cents)=1 bill_ok from group_bills join offers using(gid) group by all),
         personcheck as (
          select npi,code,bool_and(valid) and count(distinct cents)=1 and count(distinct bill)=1 person_ok
          from clinicians join offers using(gid) group by all)
       select c.*,bill_ok,person_ok from candidates c join billcheck using(bill,code) join personcheck using(npi,code)""")


def run():
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with (
        reservation(5_000_000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "210MB",
                "preserve_insertion_order": False,
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        prepare(d)
        q = d.execute
        result = {
            "limits": "Registry county and same city+ZIP only. No physical service evidence, no plan-level price admission. Projected office alternatives only.",
            "screen": PARENT,
        }
        for key, sql in {
            "local": "select accepting,count(distinct county),count(distinct npi) from sites group by all",
            "role": "select role,count(distinct county),count(distinct npi) from scoped group by all",
            "candidates": "select accepting,known,people>1,bills>1,nprices>1,bill_ok,person_ok,count(distinct county),count(distinct npi),count(distinct(county,code)) from screened group by all",
            "new": "select county,city,role,code,people,bills,nprices,count(distinct npi) from fresh group by all",
            "reasons": "select county,role,people>1,bills>1,bill_ok,person_ok,count(distinct code),count(distinct npi) from screened where accepting='accepting' and not known group by all",
        }.items():
            if key == "new":
                q(
                    "create temp table fresh as from screened where accepting='accepting' and not known and bill_ok and person_ok and billname<>''"
                )
            result[key] = q(sql + " order by all").fetchall()
            print(key, len(result[key]), result[key][:8], flush=True)
        out = Path(
            tempfile.mkdtemp(
                prefix="tx29418-groups-",
                dir=data_directory(root / "reports/national-coordination/integration"),
            )
        )
        require(
            q("select count(*) from screened").fetchall()[0][0] < 100000,
            "Excess projection",
        )
        d.table("screened").write_parquet(str(out / "held.parquet"), compression="zstd")
        result["sha256"] = hashfile(out / "held.parquet")
        (out / "audit.json").write_text(json.dumps(result, indent=2) + "\n")
        print(out, flush=True)


def project_dac():
    """Extract named practice evidence once for the ten held clinicians."""
    import csv
    import io

    from scripts.marketplace_bcbstx_distance import DAC, DAC_SHA, Hashed

    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(2_000_000) as root:
        base = (
            root / "reports/national-coordination/integration/tx29418-groups-28mtlweo"
        )
        evidence = base / "held.parquet"
        require(
            hashfile(evidence)
            == "da90cae80a2cc868eb7f857f6d77ea3410416bdb128e042f5bdca3772071c811",
            "TX screen drift",
        )
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "75MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d:
            d.read_parquet(str(evidence)).create_view("held")
            target = {
                n
                for (n,) in d.sql(
                    """select distinct npi from held where accepting='accepting' and not known and person_ok and bill_ok and billname<>''"""
                ).fetchall()
            }
        require(
            len(target) == 10 and DAC.stat().st_size == 908990004,
            "Unexpected DAC size or target",
        )
        fields = [
            "NPI",
            "pri_spec",
            "sec_spec_all",
            "Facility Name",
            "org_pac_id",
            "adr_ln_1",
            "adr_ln_2",
            "ln_2_sprs",
            "City/Town",
            "State",
            "ZIP Code",
            "adrs_id",
        ]
        rows = []
        with DAC.open("rb") as handle:
            stream = Hashed(handle)
            with io.TextIOWrapper(
                io.BufferedReader(stream, 512000), encoding="utf-8-sig", newline=""
            ) as source:
                reader = csv.reader(source)
                header = next(reader)
                cols = [header.index(f) for f in fields]
                for i, row in enumerate(reader, start=2):
                    if row and row[0] in target:
                        rows.append([i, *[row[j] for j in cols]])
            require(
                stream.sha.hexdigest() == DAC_SHA and len(rows) < 1000,
                "DAC evidence drift",
            )
        out = Path(
            tempfile.mkdtemp(
                prefix="tx29418-groups-dac-",
                dir=data_directory(root / "reports/national-coordination/integration"),
            )
        )
        path = out / "dac.json"
        path.write_text(
            json.dumps(
                {
                    "source": str(DAC),
                    "sha256": DAC_SHA,
                    "evidence": str(evidence),
                    "projection_sha": hashfile(evidence),
                    "fields": ["csv_record", *fields],
                    "rows": rows,
                    "targets": sorted(target),
                },
                indent=2,
            )
            + "\n"
        )
        print(path, hashfile(path), len(rows), len({r[1] for r in rows}), flush=True)


def review_dac():
    """Replay against the already extracted ten clinicians. No broad scan."""
    from scripts.marketplace_ambetter_ranges_tx import RAW, RAWS
    from scripts.marketplace_bcbstx_distance import DAC_SHA, name
    from scripts.marketplace_tx_ed import same

    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with (
        reservation(1_000_000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "100MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        path = (
            root
            / "reports/national-coordination/integration/tx29418-groups-dac-c4pc4_85/dac.json"
        )
        require(
            hashfile(path)
            == "5995fd45a174ddada098a8e5845a12e06143604d80a99a5872017b8c399dfb11",
            "DAC subset drift",
        )
        m = json.loads(path.read_bytes())
        held = Path(m["evidence"])
        require(
            m["sha256"] == DAC_SHA and hashfile(held) == m["projection_sha"],
            "Input drift",
        )
        d.read_parquet(str(held)).create_view("screened")
        q = d.execute
        q(
            """create temp table fresh as from screened where accepting='accepting' and not known and bill_ok and person_ok and billname<>''"""
        )
        groups = RAW / "groups.csv.gz"
        require(hashfile(groups) == RAWS["groups"], "Prior raw coverage drift")
        q(
            """create temp table prior_raw as select distinct gid::bigint gid,npi,bill from read_csv(?,all_varchar=true) semi join fresh using(npi,bill)""",
            [str(groups)],
        )
        tax = q(
            """with practices as (select distinct county,city,billname,postal from fresh)
           select p.city,r.tax,p.billname from practices p join read_parquet(?) r using(county,postal)
           where r.kind='2' and r.state='TX' and upper(trim(r.city))=p.city
           and regexp_replace(upper(r.organization),'[^A-Z0-9]','','g')=regexp_replace(p.billname,'[^A-Z0-9]','','g')""",
            [str(REG / "registry.parquet")],
        ).fetchall()
        rows = []
        for f, c, n, s, u, b, z in q(
            "select distinct county,city,npi,street,suite,billname,postal from fresh order by all"
        ).fetchall():
            evidence = []
            for r in m["rows"]:
                if r[1] != n:
                    continue
                evidence.append(
                    {
                        "csv_record": r[0],
                        "org": bool(r[4]) and name(r[4]) == name(b),
                        "street": same(r[6], s),
                        "suite": r[7] == u,
                        "city": r[9].strip().upper() == c,
                        "zip5": r[11][:5] == z,
                        "state": r[10] == "TX",
                        "suppressed": bool(r[8]),
                        "pac": bool(r[5]),
                        "site_id": bool(r[12]),
                    }
                )
            items = q(
                """select distinct gid,rid,code,cents,places,nprices,r.npi is not null as corroborated
               from fresh left join prior_raw r using(gid,npi,bill) where county=? and fresh.npi=? and street=? order by all""",
                [f, n, s],
            ).fetchall()
            rows.append(
                {
                    "npi": n,
                    "city": c,
                    "county": f,
                    "biller": b,
                    "street": s,
                    "suite": u,
                    "postal": z,
                    "practice_taxonomies": [
                        t for city, t, key in tax if city == c and b == key
                    ],
                    "dac": evidence,
                    "items": items,
                }
            )
        counts = {}
        for k, t in [
            ("candidate", "screened"),
            ("consistent", "fresh"),
            ("single_term", "(from fresh where nprices=1)"),
            ("office_only", "(from fresh where nprices=1 and places='11')"),
            ("single_npi_reference", "(from fresh where people=1)"),
            ("same_ein_reference", "(from fresh where bills=1)"),
        ]:
            counts[k] = q(
                f"select count(distinct county),count(distinct(county,code)),count(distinct npi),count(distinct bill) from {t}"
            ).fetchall()[0]
        data = {
            "hold": True,
            "counts": counts,
            "axes": ["county", "county_code", "npi", "billing_id"],
            "dac": str(path),
            "dac_pin": hashfile(path),
            "source": m["evidence"],
            "source_pin": m["projection_sha"],
            "terms_pin": FILES["terms"][1],
            "items": [
                "gid",
                "rid",
                "code",
                "cents",
                "places",
                "nprices",
                "prior_raw_npi_ein",
            ],
            "rows": rows,
            "limits": "Primary city+ZIP and NPPES county only. Shared references, no service delivery proof. Same named practice in a ZIP is not identity or site confirmation. Prior raw group subset is incomplete outside previous searches. No patient prices.",
        }
        out = (
            Path(
                tempfile.mkdtemp(
                    prefix="tx29418-groups-final-",
                    dir=data_directory(
                        root / "reports/national-coordination/integration"
                    ),
                )
            )
            / "audit.json"
        )
        out.write_text(json.dumps(data, indent=2) + "\n")
        print(out, hashfile(out), counts)


if __name__ == "__main__":
    run()
