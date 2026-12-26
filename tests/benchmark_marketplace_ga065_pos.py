"""Private GA Oscar sensitivity, with all-provider office vetoes before clinical filters.

Stand-alone execution from the review worktree. No publication or coverage gain.
"""

import json
import signal
import tempfile
from pathlib import Path

import duckdb

from scripts import marketplace_ga_oscar_conflict as ga
from scripts.marketplace_oscar_tx_expand import NETWORKS
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation
from tests.benchmark_marketplace_fl066_pos import peak_kib

OUT = ROOT / "reports/national-coordination/integration"
TAGS = ("063", "065")
CONFIG = {
    "threads": 1,
    "memory_limit": "240MB",
    "max_temp_directory_size": "0GB",
    "preserve_insertion_order": False,
}


def summary(d, table, predicate="true"):
    return d.execute(f"""select count(*),count(distinct(plan_id,county,code)),count(distinct(plan_id,county)),
        count(distinct npi),count(distinct ein),count(distinct(plan_id,county)) filter(code='99213' and role='primary')
        from {table} where {predicate}""").fetchone()


def prepare(d):
    q = d.execute
    meta = {}
    for key in TAGS:
        e = ga.load(d, key)
        require(
            (e["network"], e["sha256"])
            == (NETWORKS["GA" + key][2], NETWORKS["GA" + key][4]),
            "Source mismatch",
        )
        meta[key] = e
        for kind in ("aligned", "proof", "providers", "units"):
            q(f"create temp table ga{key}{kind} as from {kind}")
        # Every provider association can veto. Only explicit disjoint places, modified services,
        # institutional claims, and already expired terms are outside this comparison.
        q(f"""create temp table rates{key} as
            select rp.provider_group_id,rate_group_id,billing_code code,
             service_codes,setting,try_cast(expiration_date as date) expires,
             negotiated_rate*100 value_cents,
             coalesce(negotiation_arrangement='ffs' and negotiated_type='negotiated'
             and setting in ('both','outpatient') and billing_class='professional'
             and billing_code_type in ('CPT','HCPCS') and modifiers=''
             and isfinite(negotiated_rate) and negotiated_rate>=0.2
             and abs(value_cents-round(value_cents))<1e-6
             and try_cast(expiration_date as date)>=date '2027-01-01',false) valid
            from rates join rate_providers rp using(rate_group_id)
            where coalesce(billing_class,'')<>'institutional' and coalesce(modifiers,'')=''
            and (try_cast(expiration_date as date)>=date '2027-01-01' or try_cast(expiration_date as date) is null)
            and (not coalesce(regexp_full_match(service_codes,'[0-9]{{2}}(,[0-9]{{2}})*'),false)
            or list_contains(string_split(service_codes,','),'11'))""")
    require(
        meta["063"]["stage"] == meta["065"]["stage"]
        and meta["063"]["identity"] == meta["065"]["identity"]
        and meta["063"]["candidate"] == meta["065"]["candidate"],
        "Stage mismatch",
    )
    q("""create temp table targets as select distinct npi,ein,code from (
       from ga063proof union all from ga065proof)""")
    for key in TAGS:
        # Collapse terms by provider group and code, retaining competing values and unknowns.
        q(f"""create temp table peers{key} as with prices as (
          select provider_group_id,code,min(value_cents) low,max(value_cents) high,bool_and(valid) ok
          from rates{key} group by all)
          select distinct p.npi,case when tin_type='ein' and regexp_full_match(tin,'[0-9]{{2}}-?[0-9]{{7}}')
            then replace(tin,'-','') end ein,code,low,high,ok
          from ga{key}providers p join prices using(provider_group_id)
          where p.npi in (select npi from targets) or replace(tin,'-','') in (select ein from targets)""")
        q(f"""create temp table checks{key} as with all_associations as (
           select t.npi,t.ein,t.code,p.ein is distinct from t.ein alternate,p.low,p.high,p.ok
             from targets t join peers{key} p using(npi,code)
           union all select t.npi,t.ein,t.code,false,p.low,p.high,p.ok
             from targets t join peers{key} p using(ein,code))
           select npi,ein,code,bool_or(alternate) alternate_bill,min(low) low,max(high) high,bool_and(ok) valid
           from all_associations group by all""")
        q(f"drop table peers{key}")
    q(
        "create temp table filtered as from legacy where network in (select unnest(?))",
        [[m["network"] for m in meta.values()]],
    )
    q("drop table legacy")
    q("alter table filtered rename to legacy")
    q("drop table targets")
    return meta


def classify(d, key, e):
    q = d.execute
    sibling = "065" if key == "063" else "063"
    q(f"""create or replace temp table screened as
       select p.*,a.alternate_bill, not a.valid or abs(a.low-cents)>=1e-6 or abs(a.high-cents)>=1e-6 as competing,
         coalesce(b.alternate_bill or not b.valid or abs(b.low-cents)>=1e-6 or abs(b.high-cents)>=1e-6,false) sibling_veto,
         b.npi is not null sibling_present,
         exists(select 1 from rates{key} r where r.provider_group_id=p.provider_group_id and r.rate_group_id=p.rate_group_id
            and r.code=p.code and r.expires=p.expires and r.service_codes=p.service_codes and r.valid and r.setting='both'
            and abs(r.value_cents-p.cents)<1e-6) exact_rate,
         exists(select 1 from ga{sibling}providers g join rates{sibling} r using(provider_group_id)
            where g.npi=p.npi and g.tin_type='ein' and replace(g.tin,'-','')=p.ein and r.code=p.code
            and r.service_codes=p.service_codes and r.expires=p.expires and r.valid and r.setting='both'
            and abs(r.value_cents-p.cents)<1e-6) exact_sibling
       from ga{key}proof p left join checks{key} a using(npi,ein,code)
         left join checks{sibling} b using(npi,ein,code)""")
    require(
        q(
            f"select count(*)=(select count(*) from ga{key}proof) and countif(alternate_bill is null or competing is null)=0 from screened"
        ).fetchone()[0],
        "Missing peer",
    )
    rules = [
        (code, role, s)
        for code in ga.codes()
        for role, m, pos in ga.wa.rules("CPT" if code.isdigit() else "HCPCS", code)
        if not m and "11" in pos
        for s in ga.ROLES[role]
    ]
    q(
        "create or replace temp table rules as select unnest(?) code,unnest(?) role,unnest(?) prefix",
        list(zip(*rules)),
    )
    q(
        """create or replace temp table historic as
       select network,county,provider_id,code,role,cents[1] cents,city,provider,substring(org,2) ein
       from legacy join ident using(county,provider_id) where network=? and sources=[?]
        and scope='provider scope unverified' and basis='negotiated' and modifier='' and len(cents)=1
        and cents[1]>=20 and snapshot=date '2026-12-01' and regexp_full_match(org,'t[0-9]{9}')""",
        [e["network"], e["sha256"]],
    )
    require(
        q(f"select count(distinct plan_ids)=1 from ga{key}aligned").fetchone()[0],
        "Cannot collapse different plan sets",
    )
    q(f"""create or replace temp table common as with sites as (
         select distinct npi,county,city,postal,as_of,tax,street,suite,accepting,
              plan_ids from ga{key}aligned
         where kind='1' and state='GA' and registry_match='aligned' and locality=city and postal=zip5
           and trim(street)<>'' and as_of::date between date '2025-12-25' and date '2026-12-25'),
       valid_roles as (select distinct tax,code,role from (select distinct tax,unnest(string_split(tax,' ')) specialty from sites)
         join rules on starts_with(specialty,prefix)),
       joined as (
       select distinct p.*,s.* exclude(npi),h.network,h.provider_id,h.provider,
          regexp_replace(upper(h.provider),'[^A-Z0-9]','','g') alias_key,
          regexp_replace(upper(p.business_name),'[^A-Z0-9]','','g') legal_key
       from screened p join sites s using(npi)
       join historic h using(county,city,ein,role,code,cents)
       semi join valid_roles using(tax,code,role)
       where p.setting='both' and p.modifiers='' and p.billing_class='professional'
         and p.negotiated_type='negotiated' and p.negotiation_arrangement='ffs'
         and list_contains(string_split(p.service_codes,','),'11') and p.expires>=date '2027-01-01')
       select *,consistent and exact_rate and not alternate_bill and not competing and not sibling_veto safe,
         alias_key<>'' and alias_key=legal_key name_match,
         count(distinct(ein,cents)) over(partition by county,alias_key,city,role,code)=1 clear_display,
         count(distinct(street,suite)) over(partition by npi,county,code)=1 one_site
       from joined""")
    q("""create or replace temp view witnesses as select * from
        (select *,unnest(string_split(plan_ids,',')) plan_id from common)
        semi join (select county,plan_id,network from plans where year=2027 and starts_with(plan_id,'58081GA001')
         and evidence='network-name match') using(county,plan_id,network)""")
    stats = {
        name: summary(d, "witnesses", pred)
        for name, pred in {
            "original": "true",
            "alternate_bill": "alternate_bill",
            "competing": "competing",
            "sibling_veto": "sibling_veto",
            "safe": "safe",
            "display": "safe and name_match and clear_display",
            "solo": "safe and name_match and clear_display and one_site",
            "shared": "safe and name_match and clear_display and one_site and exact_sibling",
        }.items()
    }
    print(key, stats, flush=True)
    q(
        f"""create temp table kept{key} as select * from witnesses where safe and name_match and clear_display and one_site"""
    )
    q("drop view witnesses")
    q("drop table common")
    q("drop table screened")
    q(f"drop table ga{key}aligned")
    q(f"drop table ga{key}proof")
    return stats


def run():
    def watch(*_):
        if peak_kib() > 425000:
            raise MemoryError("Process safety margin reached")

    signal.signal(signal.SIGALRM, watch)
    signal.setitimer(signal.ITIMER_REAL, 0.1, 0.1)
    with reservation(25_000_000), duckdb.connect(config=CONFIG) as d:
        meta = prepare(d)
        stats = {}
        for key in TAGS:
            stats[key] = classify(d, key, meta[key])
        out = Path(tempfile.mkdtemp(prefix="ga-065-pos-", dir=data_directory(OUT)))
        files = {}
        for key in TAGS:
            for t in ("kept" + key, "ga" + key + "providers"):
                dst = out / (t + ".parquet")
                d.execute(
                    f"copy {t} to ? (format parquet,compression zstd)", [str(dst)]
                )
                files[dst.name] = hashfile(dst)
        path = out / "summary.json"
        path.write_text(
            json.dumps(
                {
                    "pins": ga.PANELS,
                    "stats": stats,
                    "files": files,
                    "columns": [
                        "links",
                        "units",
                        "pairs",
                        "npi",
                        "ein",
                        "primary99213",
                    ],
                    "private": True,
                    "credit": 0,
                    "scope": "Historical office leads only, contract and site held.",
                    "peak_kib": peak_kib(),
                },
                indent=2,
            )
        )
        print(path, hashfile(path), peak_kib())
    signal.setitimer(signal.ITIMER_REAL, 0)


def archive(tag, rows, groups):
    import re
    from collections import defaultdict
    from compression import zstd
    from decimal import Decimal

    import benchmark_marketplace_oscar_raw as raw
    import ijson

    label, _, _, _, digest, *_ = NETWORKS["GA" + tag]
    path = raw.blob(digest)
    require(
        path.stat().st_size == {"063": 4649787, "065": 6675100}[tag]
        and not path.is_symlink(),
        "Unrecognized archive",
    )
    persons, bills, relevant = defaultdict(set), defaultdict(set), defaultdict(set)
    names = defaultdict(set)
    for i, (n, e, *_) in enumerate(rows):
        persons[n].add(i)
        bills[e].add(i)
    for gid, n, e, kind, name in groups:
        for i in persons.get(n, set()) | bills.get(e, set()):
            r = rows[i]
            relevant[gid, r[2]].add(i)
            if (n, e, kind) == (r[0], r[1], "ein"):
                names[i, gid].add(raw.normalize(name))
    header = {}
    observed = set()
    g_seen = set()
    locators = defaultdict(set)
    holds = defaultdict(set)
    checks = 0
    with zstd.open(path, "rb") as f:
        stream = raw.Fingerprint(f)
        events = ijson.parse(stream)
        for item, c, rg, block in raw.section(
            events,
            header,
            set(raw.codes()),
            {r[2] for r in rows},
            {g for g, _ in relevant},
        ):
            for raw_gid in block["provider_references"]:
                gid = int(raw_gid)
                ids = relevant.get((gid, c))
                if not ids:
                    continue
                for number, p in enumerate(block["negotiated_prices"]):
                    if (
                        p.get("billing_class") == "institutional"
                        or p.get("billing_code_modifier")
                        or p.get("setting") == "inpatient"
                    ):
                        continue
                    places = p.get("service_code", [])
                    expiry = p.get("expiration_date", "")
                    valid_date = bool(re.fullmatch(r"\d{4}-\d\d-\d\d", expiry))
                    if valid_date and expiry < "2027-01-01":
                        continue
                    amount = Decimal(str(p.get("negotiated_rate", 0))) * 100
                    additional = p.get("additional_information", "")
                    extra = (
                        (set(item) - raw.ITEM)
                        | (set(block) - {"provider_references", "negotiated_prices"})
                        | (set(p) - raw.FIELDS)
                    )
                    explicit = places and all(
                        isinstance(v, str) and re.fullmatch("[0-9]{2}", v)
                        for v in places
                    )
                    for i in ids:
                        (
                            _,
                            _,
                            _,
                            cents,
                            pos,
                            scope,
                            expires,
                            pg,
                            rate,
                            _,
                            provider,
                            *_,
                        ) = rows[i]
                        if explicit and not set(scope).intersection(places):
                            continue
                        checks += 1
                        if (
                            extra
                            or not isinstance(additional, str)
                            or additional.strip()
                        ):
                            holds[i].add("conditions")
                        if not (
                            item["negotiation_arrangement"] == "ffs"
                            and item["billing_code_type"] in ("CPT", "HCPCS")
                            and p["billing_class"] == "professional"
                            and p["negotiated_type"] == "negotiated"
                            and p["setting"] in ("both", "outpatient")
                            and valid_date
                            and amount == cents
                        ):
                            holds[i].add("competing_terms")
                        if (i, gid) not in names or (
                            tag == rows[i][-2] and (gid, rg) != (pg, rate)
                        ):
                            continue
                        if (
                            p["setting"] == "both"
                            and expiry == expires
                            and places == pos.split(",")
                            and amount == cents
                        ):
                            locators[i].add(
                                (
                                    gid,
                                    rg,
                                    number,
                                    item["billing_code_type"],
                                    str(item["billing_code_type_version"]),
                                )
                            )
                            if (
                                names[i, gid] != {raw.normalize(provider)}
                                or "" in names[i, gid]
                            ):
                                holds[i].add("unmatched_display")
        require(
            header.get("last_updated_on") == "2026-12-01"
            and header.get("reporting_entity_name") == "Oscar Health"
            and header.get("version") == "2.0.0",
            "Archive header mismatch",
        )
        for ref in ijson.items(events, "provider_references.item"):
            gid = int(ref["provider_group_id"])
            require(
                gid not in g_seen and ref["network_name"] == [label],
                "Unexpected issuer group",
            )
            g_seen.add(gid)
            for group in ref["provider_groups"]:
                tin = group["tin"]
                ein = str(tin["value"]).replace("-", "")
                for n in group["npi"] or [""]:
                    n = str(n)
                    if n in persons or ein in bills:
                        observed.add(
                            (gid, n, ein, tin["type"], tin.get("business_name", ""))
                        )
        require(
            stream.digest.hexdigest() == digest and observed == groups,
            "Roster or raw hash mismatch",
        )
    for i in range(len(rows)):
        if tag == rows[i][-2] and not locators[i]:
            holds[i].add("missing_exact")
    return (
        {
            "digest": digest,
            "label": label,
            "peer_rows": len(groups),
            "groups": len(g_seen),
            "checks": checks,
        },
        locators,
        holds,
    )


def raw_review():
    from collections import Counter

    from scripts.marketplace_oscar_overlap import checked, load

    path = OUT / "ga-065-pos-gledbi98"
    pin = "5623f47528e1a39e11ae645c704b4d0aa53e92dcbd4017175ccc60a75023bdbf"
    report = {
        "prior": pin,
        "private": True,
        "credit": 0,
        "scope": "Historical POS11 terms only. Exclude clinical capability, billing location, current price and contract attribution.",
        "sources": {},
        "counts": {},
    }
    with reservation(6_000_000), duckdb.connect(config=CONFIG) as d:
        proof = json.loads(checked(path / "summary.json", pin))
        q = d.execute
        for k in TAGS:
            for t in ("kept" + k, "ga" + k + "providers"):
                load(d, t, path / (t + ".parquet"), proof["files"][t + ".parquet"])
            require(
                list(summary(d, "kept" + k)) == proof["stats"][k]["solo"],
                "Projection drift",
            )
        q("""create temp table cohort as select *,dense_rank() over(order by panel,npi,ein,code,cents,service_codes,expires,
             provider_group_id,rate_group_id,county,provider) id from (
              select '063' panel,* from kept063 union all select '065' panel,* from kept065)""")
        rows = q("""select distinct npi,ein,code,cents,service_codes,['11'] scope,expires::varchar expiry,
             provider_group_id,rate_group_id,county,provider,panel,id from cohort order by id""").fetchall()
        require(
            [r[-1] for r in rows] == list(range(1, len(rows) + 1)), "Nonunique targets"
        )
        evidence = [{"id": r[-1], "panel": r[-2]} for r in rows]
        flags = [set() for _ in rows]
        for k in TAGS:
            groups = set(
                q(f"""select distinct provider_group_id,npi,replace(tin,'-','') ein,tin_type,business_name
                from ga{k}providers where npi in (select npi from cohort)
                or replace(tin,'-','') in (select ein from cohort)""").fetchall()
            )
            info, locators, holds = archive(k, rows, groups)
            for i, row in enumerate(evidence):
                row[k] = sorted(locators[i])
                flags[i].update(holds[i])
            report["sources"][k] = info
            print(k, info, flush=True)

        decisions = []
        for i, row in enumerate(evidence):
            if len({v[3:] for k in TAGS for v in row[k]}) != 1:
                flags[i].add("wrong_version")
            row["holds"] = sorted(flags[i])
            decisions.append((row["id"], not flags[i], all(row[k] for k in TAGS)))
        report["holds"] = Counter(reason for reasons in flags for reason in reasons)
        q("create temp table verified(id integer,clear boolean,dual boolean)")
        d.executemany("insert into verified values(?,?,?)", decisions)
        q(
            "create temp table passed as select * from cohort join verified using(id) where clear"
        )
        for k in TAGS:
            for level, predicate in {
                "named": "true",
                "dual": "dual and exact_sibling",
                "dual_99213": "dual and exact_sibling and role='primary' and code='99213'",
            }.items():
                condition = f"panel='{k}' and {predicate}"
                report["counts"][k + "_" + level] = {
                    "summary": summary(d, "passed", condition),
                    "three": q(f"""select count(distinct(plan_id,county,code)) from (
                     select plan_id,county,code,role from passed where {condition}
                      group by all having count(distinct ein)>=3)""").fetchone()[0],
                }
        report["columns"] = proof["columns"]
        dest = Path(tempfile.mkdtemp(prefix="ga-065-raw-", dir=data_directory(OUT)))
        loc = dest / "locators.json"
        loc.write_text(json.dumps(evidence, separators=(",", ":")))
        file = dest / "passed.parquet"
        q(
            """copy (select * exclude(ein) from passed order by panel,id,plan_id)
              to ? (format parquet,compression zstd)""",
            [str(file)],
        )
        report.update(
            peak_kib=peak_kib(), passed=hashfile(file), locators=hashfile(loc)
        )
        result = dest / "summary.json"
        result.write_text(json.dumps(report, sort_keys=True, indent=2))
        print(result, hashfile(result), report["counts"], report["holds"], peak_kib())


def project_dac(ga_name, ga_pin, additional, additional_sha):
    import csv
    import io
    import os
    import re

    from scripts.marketplace_bcbstx_distance import DAC, DAC_SHA, Hashed
    from scripts.marketplace_oscar_overlap import checked, load

    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(12_000_000):
        folder = OUT / ga_name
        proof = json.loads(checked(folder / "summary.json", ga_pin))
        extra = json.loads(checked(additional, additional_sha))
        require(
            all(r["state"] in ("NE", "MS") for r in extra), "Unexpected external market"
        )
        external = {str(r["npi"]) for r in extra}
        with duckdb.connect(config=CONFIG) as d:
            load(d, "passed", folder / "passed.parquet", proof["passed"])
            targets = {
                n for (n,) in d.execute("select distinct npi from passed").fetchall()
            }
        ids = targets | external
        require(
            0 < len(targets) <= 229
            and 0 < len(ids) <= 2500
            and all(re.fullmatch("1[0-9]{9}", n) for n in ids)
            and DAC.stat().st_size == 908990004,
            "Unexpected targets or DAC size",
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
                head = next(reader)
                cols = [head.index(f) for f in fields]
                require(cols[0] == 0 and len(set(cols)) == len(cols), "Schema")
                for i, row in enumerate(reader, start=2):
                    if row and row[0] in ids:
                        require(len(rows) < 24000, "Unexpected DAC projection volume")
                        rows.append([i, *[row[j] for j in cols]])
            require(stream.sha.hexdigest() == DAC_SHA, "DAC drift")
        out = Path(tempfile.mkdtemp(prefix="ga-ne-ms-dac-", dir=data_directory(OUT)))
        for label, wanted, sha in (
            ("ga", targets, ga_pin),
            ("ne-ms", external, additional_sha),
        ):
            selected = [r for r in rows if r[1] in wanted]
            payload = {
                "fields": ["csv_record", *fields],
                "rows": selected,
                "pin": sha,
                "source": str(DAC),
                "sha256": DAC_SHA,
                "targets": sorted(wanted),
                "private": True,
                "credit": 0,
                "peak_kib": peak_kib(),
            }
            path = out / (label + ".json")
            text = json.dumps(payload, separators=(",", ":")) + "\n"
            require(len(text.encode()) < 6_000_000, "Unexpected file size")
            path.write_text(text)
            print(
                path,
                hashfile(path),
                len(selected),
                len(wanted),
                len({r[1] for r in selected}),
                peak_kib(),
                flush=True,
            )


def site_review():
    from scripts.marketplace_oscar_overlap import checked, load
    from scripts.marketplace_service_index import load as records

    source = OUT / "ga-065-raw-io58uxhe"
    pin = "d484d014176b11c9a49ee05c30e7f1a60d476521d35594237e304c0b55f08204"
    dac_pin = "e4b249961c9d0c0d5a878ab0c9cae77312c7ea73097b430d738556471d9103c3"
    with reservation(5_000_000), duckdb.connect(config=CONFIG) as d:
        q = d.execute
        meta = json.loads(checked(source / "summary.json", pin))
        load(d, "passed", source / "passed.parquet", meta["passed"])
        dac = json.loads(checked(OUT / "ga-ne-ms-dac-35fgf91i/ga.json", dac_pin))
        require(dac["pin"] == pin and len(dac["rows"]) == 520, "DAC disagreement")
        records(
            d,
            "dac",
            "record npi pri secondary facility pac address suite suppressed city state postal address_id",
            dac["rows"],
        )
        records(d, "roles", "panel folder", [(k, ga.PANELS[k][0]) for k in TAGS])
        for k in TAGS:
            folder, receipt, projection = ga.PANELS[k]
            directory = Path(
                json.loads(
                    checked(
                        ROOT / "reports/national-discovery" / folder / "evidence.json",
                        receipt,
                    )
                )["projection"]
            )
            proof = json.loads(checked(directory / "evidence.json", projection))
            load(
                d,
                "aligned" + k,
                directory / "aligned.parquet",
                proof["exports"]["aligned.parquet"],
            )
        q("""create temp table roster as
           select panel,npi,county,postal,city,street,suite,as_of,accepting,tax,plan_ids,
                  min(specialty) specialty,count(distinct specialty) labels
           from (select '063' panel,* from aligned063 union all select '065',* from aligned065)
           group by all""")
        q("create macro norm(x) as upper(regexp_replace(trim(x),'\\s+',' ','g'))")
        q("create macro unit(x) as regexp_replace(norm(x),'^SUITE ','STE ')")
        q("create macro named(x) as regexp_replace(norm(x),'[^A-Z0-9]','','g')")
        street = "norm(x)"
        for full, short in {
            "STREET": "ST",
            "ROAD": "RD",
            "DRIVE": "DR",
            "BOULEVARD": "BLVD",
            "AVENUE": "AVE",
            "LANE": "LN",
            "PARKWAY": "PKWY",
            "HIGHWAY": "HWY",
            "COURT": "CT",
            "CIRCLE": "CIR",
            "PLACE": "PL",
            "SQUARE": "SQ",
            "TERRACE": "TER",
            "TRAIL": "TRL",
            "WAY": "WAY",
        }.items():
            street = f"regexp_replace({street},' {full}($| (N|S|E|W|NW|NE|SE|SW)$)',' {short}\\1')"
        q(f"create macro road(x) as {street}")
        q(
            """create macro line1(x,u) as case when norm(u)='' then regexp_replace(norm(x),' (STE|SUITE) [A-Z0-9-]+$','') else norm(x) end"""
        )
        q(
            """create macro line2(x,u) as case when norm(u)='' then unit(regexp_extract(norm(x),' ((STE|SUITE) [A-Z0-9-]+)$',1)) else unit(u) end"""
        )
        q("""create temp table matches as with links as (
          select p.*,r.specialty,r.labels,a.record,a.pri,a.pac,a.address_id,a.facility,
            norm(a.address)=norm(p.street) literal_street,unit(a.suite)=unit(p.suite) literal_suite,
            road(line1(a.address,a.suite))=road(line1(p.street,p.suite)) street_ok,
            coalesce(a.suppressed,'')='' and line2(a.address,a.suite)=line2(p.street,p.suite) suite_ok,
            a.pac<>'' and a.address_id<>'' and named(a.facility)=p.legal_key practice_ok
          from passed p join roster r using(panel,npi,county,postal,city,street,suite,as_of,accepting,tax,plan_ids)
          join dac a on p.npi=a.npi and a.state='GA' and left(a.postal,5)=p.postal and norm(a.city)=norm(p.city)),
          checked as (select *,count(distinct(pac,address_id)) filter(street_ok and suite_ok)
           over(partition by panel,id,plan_id,role) organizations from links)
          select *,street_ok and suite_ok and practice_ok and organizations=1 and labels=1 and accepting='accepting' aligned
          from checked""")
        q("""create temp table complete as select *,
            case when role='primary' and pri='INTERNAL MEDICINE' and specialty='["Internal Medicine"]'
                  and regexp_matches(tax,'(^| )207R') then 'internal'
            when role='primary' and pri='NURSE PRACTITIONER' and specialty='["Nurse Practitioner"]'
                  and regexp_matches(tax,'(^| )363L') then 'np'
            else 'unconfirmed' end specialty_check,
            code in ('99202','99203','99204','99205','99211','99212','99213','99214','99215') office_code
          from matches""")
        counts = {}
        for label, condition in {
            "city_zip": "true",
            "street": "street_ok",
            "suite": "street_ok and suite_ok",
            "practice": "street_ok and suite_ok and practice_ok",
            "complete": "aligned",
            "literal_street_suite": "aligned and literal_street and literal_suite",
            "dual_practice": "aligned and dual and exact_sibling and specialty_check<>'unconfirmed'",
            "primary_office": "aligned and dual and exact_sibling and specialty_check='internal' and office_code",
            "np_office": "aligned and dual and exact_sibling and specialty_check='np' and office_code",
            "multiple_clinic": "street_ok and suite_ok and organizations>1",
        }.items():
            counts[label] = (
                q(f"""select count(distinct npi),count(distinct(plan_id,county,code)),count(distinct(plan_id,county)),
             count(distinct pac),count(distinct(plan_id,county)) filter(code='99213') from complete where {condition}""").fetchone()
            )
        out = Path(tempfile.mkdtemp(prefix="ga-065-sites-", dir=data_directory(OUT)))
        file = out / "sites.parquet"
        q(
            "copy (select * from complete where aligned order by panel,id,plan_id,record) to ? (format parquet,compression zstd)",
            [str(file)],
        )
        result = {
            "private": True,
            "credit": 0,
            "raw": pin,
            "dac": dac_pin,
            "stats": counts,
            "fields": ["clinicians", "units", "pairs", "org_pac_id", "99213_pairs"],
            "sites": hashfile(file),
            "peak_kib": peak_kib(),
            "limits": [
                "Only dual_practice has both archive terms and concordant named specialty checks. Nurse practitioner scope and primary billing held separately.",
                "Named practice agreement is not an independent EIN or unique service site. Geographic availability, procedures, age limits, contracting, and actual office use unproven. Hold all.",
            ],
        }
        path = out / "summary.json"
        path.write_text(json.dumps(result, indent=2))
        print(path, hashfile(path), counts, peak_kib())


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--raw", action="store_true")
    p.add_argument("--dac", action="store_true")
    p.add_argument("--sites", action="store_true")
    args = p.parse_args()
    if args.sites:
        site_review()
    elif args.raw or args.dac:

        def guard(*_):
            if peak_kib() > 420000:
                raise MemoryError("Stop archive replay")

        signal.signal(signal.SIGALRM, guard)
        signal.setitimer(signal.ITIMER_REAL, 0.05, 0.05)
        try:
            if args.dac:
                project_dac(
                    "ga-065-raw-io58uxhe",
                    "d484d014176b11c9a49ee05c30e7f1a60d476521d35594237e304c0b55f08204",
                    OUT / "centene-ne-ms-dac-targets-5kflzee1/targets.json",
                    "cd834a9974a535ef050d208c8d3f7585192abe60f2051cc135268523e27456f7",
                )
            else:
                raw_review()
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
    else:
        run()
