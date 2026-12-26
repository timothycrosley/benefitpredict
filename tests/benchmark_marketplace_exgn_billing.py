"""Private EXGN hospital billing screen, retained projections only. No admission."""

import gzip
import json
import re
import tempfile
from collections import defaultdict
from pathlib import Path

import duckdb

from scripts.marketplace_maternity import ENROLL, LINK_SHA
from scripts.marketplace_maternity_gaps import DIRECTORY, key
from scripts.marketplace_uhc_sites import (
    MATCH,
    MATCHSHA,
    PROOF,
    PROOF_SHA,
    REGISTRY,
    REGSHA,
    exact_address,
)
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation
from tests.benchmark_marketplace_bridge_identity import BASE, MAPS
from tests.benchmark_marketplace_exgn_legacy import rows, stamp
from tests.benchmark_marketplace_exgn_single import (
    ORIGINALS,
    OUT,
    PARENT,
    PIN,
    SETTING,
    parent,
)

ALTERNATIVE = OUT / "admission-alternatives-4z47f34s/review.json"
ALT_SHA = "bdbd97bb7457d72173a02463885ce939367cd69daca54042f47f7d64a62d6ee0"
DIRECTORY_SHA = "84c0ef2ceb3963cd9a818462a5e5cda93e9bf549843755eacf07ff781a9ca106"


def checked(p, h):
    require(hashfile(p) == h, "Changed " + p.name)
    return p


def enrollment(enroll, npi, ccn):
    if npi not in enroll:
        return "unreviewed"
    for rec in enroll[npi]["links"]:
        r = rec["enrollment"]
        if (
            rec["ccn_agrees"]
            and rec["npi_agrees"]
            and rec["address_matches_ccn_roster"]
            and r["NPI"] == npi
            and r["CCN"] == ccn
            and r["REH CONVERSION FLAG"] == "N"
            and r["MULTIPLE NPI FLAG"] == "N"
            and r["PRACTICE LOCATION TYPE"].startswith("MAIN")
        ):
            return "main"
    return "reviewed_hold"


def frame(d):
    meta = json.loads(checked(PARENT / "report.json", PIN).read_bytes())
    q = d.execute
    d.read_parquet(
        str(checked(PARENT / "listings.parquet", meta["outputs"]["listings.parquet"]))
    ).create_view("listings")
    q("create table targets as from listings where codes>1")
    require(
        q(
            "select count(*),count(distinct(state,county,plan_id)) from targets"
        ).fetchall()
        == [(5181, 5181)],
        "Listing frame drift",
    )
    d.read_parquet(str(checked(MATCH, MATCHSHA))).create_view("ccns")
    d.read_parquet(str(checked(REGISTRY, REGSHA))).create_view("registry")
    q("""create table sites as select distinct s.state,s.county,s.npi,s.ccn,r.organization,r.city,r.postal,
      regexp_matches(r.tax,'(^| )282N') as hospital_role
      from ccns s join registry r using(npi,city,postal,state)
      semi join targets t on s.state=t.state and s.county=t.county
      where r.kind='2' and (r.county is null or r.county=s.county)""")
    q("""create table anchors(state varchar,county varchar,ccn varchar,npi varchar,gid bigint,
      network_ok boolean, typed boolean,singleton boolean,exact_name boolean,
      only_biller boolean,unique_npi boolean,hospital_role boolean,enrollment varchar,
      org varchar,city varchar,postal varchar,source_index integer,member integer)""")
    q(
        "create table relations(state varchar,gid bigint,other_gid bigint,same_npi boolean,same_org boolean)"
    )
    return meta["outputs"]


def groups(d, s, sha, enroll):
    rec = json.loads((ORIGINALS / (s + ".receipt.json")).read_bytes())
    src = json.loads(
        gzip.decompress(checked(ORIGINALS / (s + ".json.gz"), rec["file"]).read_bytes())
    )
    require(
        src["sha"] == rec["sha"] == sha
        and src["state"] == s
        and len(src["groups"]) == rec["groups"],
        "Group drift",
    )
    sites = {
        n: (co, ccn, name, city, postal, role)
        for co, n, ccn, name, city, postal, role in d.execute(
            "select * exclude(state) from sites where state=? qualify count(*) over(partition by npi)=1",
            [s],
        ).fetchall()
    }
    billers = defaultdict(set)
    people = defaultdict(set)
    by_npi = defaultdict(set)
    by_org = defaultdict(set)
    found = []
    for gid, (idx, g) in src["groups"].items():
        members = g["provider_groups"]
        for j, p in enumerate(members):
            tin = p["tin"]
            org = "t" + str(tin.get("value", "")).replace("-", "")
            name = key(tin.get("business_name"))
            typed = tin.get("type") == "ein" and bool(re.fullmatch("t[0-9]{9}", org))
            for n in p["npi"]:
                n = str(n)
                by_npi[n].add(int(gid))
                by_org[org].add(int(gid))
                people[org].add(n)
                if n not in sites:
                    continue
                billers[n].add((org, name, typed))
                co, ccn, legal, city, postal, role = sites[n]
                found.append(
                    (
                        s,
                        co,
                        ccn,
                        n,
                        int(gid),
                        g["network_name"] == [src["network"]],
                        typed,
                        len(members) == len(p["npi"]) == 1,
                        len(name) > 2 and name == key(legal),
                        role,
                        enrollment(enroll, n, ccn),
                        org,
                        city,
                        postal,
                        idx,
                        j,
                    )
                )
    data = [
        (*r[:9], len(billers[r[3]]) == 1, len(people[r[11]]) == 1, *r[9:])
        for r in found
    ]
    if data:
        d.executemany(
            "insert into anchors values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", data
        )
    rel = sorted(
        {
            (s, r[4], pid, pid in by_npi[r[3]], pid in by_org[r[11]])
            for r in found
            if all((r[5], r[6], r[7], r[8], r[9]))
            for pid in by_npi[r[3]] | by_org[r[11]]
        }
    )
    if rel:
        d.executemany("insert into relations values (?,?,?,?,?)", rel)
    return rec["file"]


def overview(d, out):
    files = frame(d)
    enroll = json.loads(checked(ENROLL / "links.json", LINK_SHA).read_bytes())["pairs"]
    directories = json.loads(
        checked(DIRECTORY / "audit.json", DIRECTORY_SHA).read_bytes()
    )
    pins = {}
    parts = []
    for s, r in parent().items():
        pins[s] = groups(d, s, r["sha"], enroll)
        if directories[s]["counts"][0]:
            parts.append(
                str(checked(DIRECTORY / (s + ".parquet"), directories[s]["file"]))
            )
    d.read_parquet(parts).create_view("fac")
    d.execute(
        "copy (from relations order by all) to ? (format parquet)",
        [str(out / "relations.parquet")],
    )
    d.execute(
        """create table scope as select *,network_ok and typed and singleton and exact_name and only_biller and hospital_role and enrollment!='reviewed_hold' identity_ok from anchors"""
    )
    print(
        d.execute("""select state,count(distinct npi),count(distinct npi) filter(hospital_role),
    count(distinct npi) filter(exact_name),count(distinct npi) filter(identity_ok),count(distinct npi) filter(identity_ok and unique_npi)
    from scope group by all order by state""").fetchall(),
        flush=True,
    )
    d.execute(
        "copy (select * exclude(org) from scope order by all) to ? (format parquet)",
        [str(out / "scope.parquet")],
    )
    return pins, files


def screen(d, out, s, r, outputs):
    q = d.execute
    sha = r["sha"]
    base = SETTING / sha
    audit = json.loads((base / "audit.json").read_bytes())
    require(
        audit["digest"] == sha and audit["meta"]["last_updated_on"] == "2026-12-01",
        "Setting drift",
    )
    pins = {"sha": sha, "audit": hashfile(base / "audit.json")}
    for k in ["rates", "rate_providers"]:
        f = k + ".parquet"
        d.read_parquet(str(checked(base / f, audit["hashes"][f]))).create_view(
            k, replace=True
        )
    q(
        "create or replace temp table candidates as from scope where state=? and exact_name and hospital_role and typed and network_ok",
        [s],
    )
    q(
        "create or replace temp table peer_ids as select distinct other_gid from relations where state=?",
        [s],
    )
    q("""create or replace temp table refs as
        select distinct provider_group_id gid,rate_group_id from rate_providers
        semi join (select gid from candidates union select other_gid from peer_ids) a on provider_group_id=a.gid""")
    q("""create or replace temp table terms as
        with projected as (select gid,rate_group_id,billing_code_type as system,billing_code code,
           case when isfinite(negotiated_rate) and negotiated_rate>0 and abs(round(negotiated_rate*100)-negotiated_rate*100)<0.000001
           and modifiers='' and service_codes='' and negotiated_type='negotiated' and negotiation_arrangement='ffs'
           and setting='inpatient' and billing_class='institutional' and expiration_date='9999-12-31'
           then round(negotiated_rate*100)::bigint end cents
           from rates join refs using(rate_group_id)
           where billing_code_type in ('CPT','HCPCS') and length(billing_code)=5)
        select gid,system,code,cents,min(rate_group_id) example_rate_group,count(*) occurrences,
            count(*) over(partition by gid,system,code) alternatives
        from projected group by gid,system,code,cents""")
    q(
        """create or replace temp table clear as
        select p.gid,p.code,p.system,count(distinct t.cents) prices,count(*) filter(t.cents is null) bad
        from (select distinct l.gid,l.other_gid,t.code,t.system from relations l join terms t using(gid)
          where l.state=?) p join terms t on p.other_gid=t.gid and p.code=t.code and p.system=t.system
        group by all""",
        [s],
    )
    f = Path(r["release"])
    require(stamp(f) == r["stamps"][0], "Compact drift")
    v = f.with_name("providers.parquet")
    receipt = f.parent / ("snapshot.json" if s in {"TX", "FL"} else "data.json")
    m = json.loads(checked(receipt, r["receipt_sha"]).read_bytes())
    checked(v, m["sha256"]["providers.parquet"])
    q(
        "create or replace temp table ids(county varchar,provider_id integer,provider varchar,city varchar,org varchar)"
    )
    if s in MAPS:
        suffix, pin = MAPS[s]
        mp = BASE / (
            f"oscar-identity-{suffix}/{s}-baseline.parquet"
            if suffix
            else f"identity-32k4lt4n/{s}-base.parquet"
        )
        q(
            "insert into ids select county,provider_id,provider,city,org from read_parquet(?)",
            [str(checked(mp, pin))],
        )
        pins["map"] = pin
    require(
        not q(
            "select county,provider_id from ids group by all having count(*)>1 limit 1"
        ).fetchall(),
        "Ambiguous map",
    )
    route = q("select distinct network from targets where state=?", [s]).fetchall()
    ((network,),) = route
    q(
        """create or replace temp table compact as
        select p.county,p.code,p.provider_id,unnest(p.cents) cents,i.org
        from read_parquet(?) p join read_parquet(?) v using(county,provider_id)
        left join ids i using(county,provider_id,provider,city)
        semi join candidates using(county)
        where p.network=? and p.sources=[?] and p.basis='negotiated' and p.modifier=''""",
        [str(f), str(v), network, sha],
    )
    require(stamp(f) == r["stamps"][0], "Release changed")
    bycode = checked(PARENT / (s + ".parquet"), outputs[s + ".parquet"])
    q(
        """copy (with observed as (
      select a.state,a.county,a.npi,a.ccn,a.gid,a.identity_ok,a.unique_npi,a.enrollment,a.org,t.system,t.code,t.cents,
      t.example_rate_group,t.occurrences,t.alternatives from terms t join candidates a using(gid)
      where t.cents is not null)
      select o.* exclude(org),z.prices=1 and z.bad=0 as clear_peers,b.code is not null legacy_code,b.in_basket,
        exists(select 1 from compact c where c.county=o.county and c.code=o.code and c.cents=o.cents) same_amount,
        exists(select 1 from compact c where c.county=o.county and c.code=o.code and c.cents=o.cents and c.org=o.org) same_bill
      from observed o left join clear z using(gid,code,system) left join read_parquet(?) b on o.county=b.county and o.code=b.code and o.system=b.systems
      order by all) to ? (format parquet,compression zstd)""",
        [str(bycode), str(out / (s + ".parquet"))],
    )
    print(s, q("select count(*) from terms").fetchall(), flush=True)
    return pins


def totals(d, out):
    q = d.execute
    d.read_parquet([str(f) for f in sorted(out.glob("??.parquet"))]).create_view(
        "prices"
    )
    q("""create temp table participation as
      select distinct t.state,t.plan_id,t.county,f.npi
      from targets t join fac f on f.state=t.state and f.plan_id=t.plan_id and f.county=t.county
      and t.network=f.route and t.sha=f.sha where f.routed""")
    alt = json.loads(checked(ALTERNATIVE, ALT_SHA).read_bytes())["AZ"]
    site = alt["site"]
    require(
        site["street"] == [0]
        and site["addresses"] == 1
        and site["types"] == ["ACUTE CARE HOSPITAL"]
        and site["units"] == [None],
        "AZ ambiguous",
    )
    lanes = [
        ("AZ", site["county"], site["ccn"], site["npi"], p)
        for p in alt["plans"]["routed"]
        if site["plans"].get(p) == ["NON-PREFERRED"]
    ]
    for n, x in json.loads(checked(PROOF, PROOF_SHA).read_bytes())["sites"].items():
        if exact_address(x):
            lanes.extend(
                (x["state"], x["county"], x["ccn"], n, p)
                for p, tier in x["directory"][0]["plans"]
                if tier == "NON-PREFERRED"
            )
    q(
        "create table streets(state varchar, county varchar,ccn varchar,npi varchar,plan_id varchar)"
    )
    d.executemany("insert into streets values(?,?,?,?,?)", sorted(set(lanes)))
    summary = {}
    for k, pred in [
        ("reference", "true"),
        ("hospital", "hospital_role"),
        ("exact", "hospital_role and exact_name and network_ok and typed"),
        ("singleton", "identity_ok"),
        ("sole", "identity_ok and unique_npi"),
    ]:
        summary[k] = rows(
            q(f"""select count(distinct npi) npis,count(distinct county) counties,count(distinct(plan_id,county)) listings
       from targets join scope using(state,county) where {pred}""")
        )[0]
    q("""create temp table counts as
     select state,county,ccn,npi,gid,identity_ok,unique_npi,enrollment,system,
     count(distinct code) codes,count(*) amounts,countif(alternatives=1) single_amount,
     countif(legacy_code) compact_code,countif(same_amount) compact_amount,
     countif(same_bill) compact_biller,countif(same_bill and alternatives=1) compact_single,
     countif(in_basket and same_bill) compact_basket,countif(clear_peers) clear_prices,countif(same_bill and clear_peers) clear_compact,countif(same_bill and clear_peers and in_basket) clear_basket
     from prices group by all""")
    q("""create table linked as select c.*,t.plan_id,t.network,t.sha,p.npi is not null as prior_directory,st.npi is not null and (p.npi is not null or t.state='AZ') as street_context
        from counts c join targets t using(state,county)
        left join participation p using(state,county,plan_id,npi) left join streets st using(state,county,ccn,npi,plan_id)""")
    q(
        "copy (from linked order by all) to ? (format parquet)",
        [str(out / "linked.parquet")],
    )
    for k, pred in [
        ("exact_terms", "true"),
        ("singleton_terms", "identity_ok"),
        ("sole_terms", "identity_ok and unique_npi"),
        ("in_directory", "identity_ok and prior_directory"),
        ("in_compact", "identity_ok and compact_biller>0"),
        ("exact_street", "identity_ok and clear_compact>0 and street_context"),
        (
            "strict_street",
            "identity_ok and clear_compact>0 and street_context and unique_npi",
        ),
    ]:
        summary[k] = rows(
            q(f"""select count(distinct npi) npis,count(distinct county) counties,count(distinct(plan_id,county)) listings
           from linked where {pred}""")
        )[0]
    summary["totals"] = rows(
        q("""select identity_ok,system,sum(codes)::bigint codes,sum(amounts)::bigint amounts,
       sum(single_amount)::bigint singles,sum(compact_code)::bigint old_codes,sum(compact_amount)::bigint old_amounts,
       sum(compact_biller)::bigint old_billers,sum(compact_single)::bigint old_unambiguous,sum(compact_basket)::bigint basket,sum(clear_prices)::bigint peer_single,sum(clear_compact)::bigint peer_compact,sum(clear_basket)::bigint peer_basket
       from counts group by all order by all""")
    )
    summary["rank"] = rows(
        q("""select state,county,ccn,npi,gid,unique_npi,enrollment,count(distinct plan_id) listings,
        count(distinct plan_id) filter(prior_directory) prior_directory,sum(amounts)::bigint listing_amounts,
        sum(compact_single)::bigint compact_single,count(distinct plan_id) filter(street_context) street_plans,sum(clear_compact)::bigint peer_compact,sum(clear_basket)::bigint peer_basket from linked where identity_ok
        group by all order by listings desc,state,county""")
    )
    return summary


def run():
    with (
        reservation(350_000_000),
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "260MB",
                "max_temp_directory_size": "0B",
                "temp_directory": "",
                "preserve_insertion_order": False,
            }
        ) as d,
    ):
        out = Path(tempfile.mkdtemp(prefix="exgn-billing-", dir=data_directory(OUT)))
        print(out, flush=True)
        pins, files = overview(d, out)
        audits = {}
        for (s,) in d.execute(
            "select distinct state from scope where exact_name and hospital_role and network_ok and typed order by state"
        ).fetchall():
            audits[s] = screen(d, out, s, parent()[s], files)
        summary = totals(d, out)
        report = {
            "summary": summary,
            "groups": pins,
            "audits": audits,
            "parent": PIN,
            "verified_gains": 0,
            "alternative": ALT_SHA,
            "proof": PROOF_SHA,
            "directory": DIRECTORY_SHA,
            "enrollment": LINK_SHA,
            "registry": REGSHA,
            "sites": MATCHSHA,
            "script": hashfile(Path(__file__)),
            "results": {p.name: hashfile(p) for p in sorted(out.glob("*.parquet"))},
            "limits": "Retained historical only. Registry taxonomy 282N with one CMS street match, same location and named EIN are screens. Identity_ok requires a singleton group and a single billing identity for the NPI, excluding known enrollment holds. Unique_npi restricts to one NPI per EIN in file. Unreviewed enrollment is unresolved. Prices lack raw conditions and do not establish service capability or participation. Compact amount overlaps without provider identity are not matches. Street context adds the separate AZ product review and requires direct street evidence. Peer checks compare same NPI or billed entity projections across indexed groups. Prior directory denotes prior routed admission evidence, not CPT or HCPCS applicability. No promotion.",
        }
        (out / "report.json").write_text(json.dumps(report, indent=2))
        print(hashfile(out / "report.json"), summary, flush=True)


if __name__ == "__main__":
    run()
