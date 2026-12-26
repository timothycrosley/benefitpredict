"""Granularity sensitivity of held FL066 product prices. No activation or credits.

The comparison is conditional on the named network and target HIOS set.
Competitors can veto but never supply positive evidence. The sibling price
file stays separate, as do distinct billers and explicit places of service.
"""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_oscar_overlap import checked, load
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation
from tests import benchmark_marketplace_fl066_conflicts as base

OUT = ROOT / "reports/national-coordination/integration"
PRIOR = OUT / "fl066-scope-7maeku7q"
PIN = "325b18972a4cd31cf34c3b2e92c4fbb580be919bc01ba81936bb3672976107d0"


def prepare(d):
    proof = json.loads(checked(PRIOR / "scope.json", PIN))
    load(d, "previous", PRIOR / "witness.parquet", proof["witness_sha"])
    size = base.inputs(d)
    base.targets(d)
    q = d.execute
    require(
        q("""select count(*),count(distinct(plan_id,county,code)),count(distinct(plan_id,county)),
       count(distinct plan_id),countif(scoped),countif(len(scope)>0),sum(len(scope))
       from leads""").fetchall()
        == [(149268, 13545, 252, 21, 84231, 85113, 88515)],
        "Changed scope",
    )
    require(
        not q(
            "from leads where plan_id=? or shard<>? limit 1",
            [
                proof["summary"]["unresolved"],
                proof["networks"]["FLN002"]["shard"]["file"],
            ],
        ).fetchall(),
        "Unexpected plan or shard",
    )
    for t in ("supported", "listed", "catalog", "wanted"):
        q("drop table " + t)
    # Collapse the 21 identical sets before the setting sweep only after
    # proving that every witness occurs exactly once on each of the 21 IDs.
    q("create temp table plans as select distinct plan_id from leads")
    q("""create temp table shared as select * exclude(plan_id),count(*) occurrences,
         count(distinct plan_id) designs from leads where len(scope)>0 group by all""")
    require(
        q(
            "select count(*),min(occurrences),max(occurrences),min(designs) from shared"
        ).fetchall()
        == [(4053, 21, 21, 21)],
        "Cannot collapse unequal source rows",
    )
    q("drop table leads")
    q("create temp view leads as select * exclude(occurrences,designs) from shared")
    # One row per named witness. Use display-alias agreement as an independent
    # veto, while still testing evidence on distinct original billing identities.
    q("""create temp table candidates as
         select row_number() over(order by county,code,role,provider_id,npi,rate_group_id,provider_group_id) link_id,*,
          coalesce(regexp_full_match(ein,'[0-9]{9}') and ein<>'000000000'
           and regexp_full_match(npi,'1[0-9]{9}') and length(trim(provider))>0
           and setting='both' and negotiated_type='negotiated' and negotiation_arrangement='ffs'
           and modifiers='' and billing_class='professional' and expires>=date '2027-01-01'
           and as_of between date '2025-12-25' and date '2026-12-25' and cents>=20 and len(scope)>0
           and exists(select 1 from billing b where b.provider_id=leads.provider_id and b.county=leads.county
              and b.org='t'||leads.ein and upper(trim(b.city))=leads.city),false) eligible
         from leads""")
    q("drop view leads")
    require(
        q(
            """select count(*) from candidates where scoped and not eligible"""
        ).fetchall()
        == [(0,)],
        "Role drift",
    )
    q("""create or replace temp table wanted as
          select *,[pos] as scope,row_number() over() idx from (
             select distinct npi,ein,code,service_codes,unnest(scope) pos,cents,expires,
                 provider_group_id,rate_group_id from candidates where eligible)""")
    return proof, size


def check(d, tag):
    base.screen(d, tag)
    q = d.execute
    # Cross-provider groups can be shared by hundreds of clinicians. Use the
    # same peer population as the reviewed veto and partition its explanations.
    q(f"""create temp table {tag}reasons as
        with collisions as (
          select w.idx,other_bill,person,not t.ok or abs(t.amount-w.cents)>=1e-6 bad,
             t.service_codes='CSTM-00' universal,
             t.service_codes=w.service_codes and t.setting='both' and t.expires=w.expires matching_terms
          from peers p join wanted w using(idx)
          join terms t on p.provider_group_id=t.provider_group_id and t.code=w.code
          where not coalesce(regexp_full_match(t.service_codes,'[0-9]{{2}}(,[0-9]{{2}})*'),false)
             or list_contains(string_split(t.service_codes,','),w.pos)
        )
        select idx,bool_or(not other_bill and bad) bill_conflict,
          bool_or(person and not other_bill and not bad) pair_price,
          bool_or(person and not other_bill and not bad and matching_terms) pair_terms,
          bool_or(not person and not other_bill and bad) peer_conflict,
          bool_or(other_bill and bad) alternative_conflict,
          bool_or(universal and bad) neutral_conflict from collisions group by idx""")
    require(
        not q(f"""select 1 from {tag}check a full join {tag}reasons b using(idx)
      where a.conflict is distinct from (bill_conflict or alternative_conflict) limit 1""").fetchall(),
        "Conflict attribution drift",
    )
    for name in ("terms", "peers", "people"):
        q("drop table " + name)


def classify(d):
    q = d.execute
    q("""create temp table flags as
        select idx,coalesce(a.exact_term,false) exact_term,
          coalesce(a.multi_bill,false) alternate_bill,coalesce(a.same_pair,false) same_pair,
          coalesce(ar.bill_conflict,false) bill_conflict,coalesce(ar.peer_conflict,false) peer_conflict,
          coalesce(ar.alternative_conflict,false) alternate_conflict,coalesce(ar.neutral_conflict,false) neutral_conflict,
          coalesce(br.pair_price,false) sibling_pair,coalesce(br.pair_terms,false) sibling_terms,
          b.idx is not null sibling_present, coalesce(b.conflict,false) sibling_conflict,
          coalesce(b.multi_bill,false) sibling_biller,coalesce(br.bill_conflict,false) sibling_same_bill
        from wanted left join FL066check a using(idx) left join FL066reasons ar using(idx)
          left join FL070check b using(idx) left join FL070reasons br using(idx)""")
    q("""create temp table by_place as with expanded as (
          select * exclude(scope),unnest(scope) pos from candidates
        ), details as (
          select e.*,f.* exclude(idx),
           coalesce(eligible and exact_term and not same_pair,false) clean_pair,
           coalesce(eligible and exact_term and not bill_conflict,false) clean_biller,
           coalesce(scoped and exact_term and not bill_conflict and not alternate_bill,false) local_ok,
           coalesce(scoped and exact_term and not bill_conflict and not alternate_bill
                      and not sibling_conflict and not sibling_biller,false) clean_place
          from expanded e left join wanted w
            using(npi,ein,code,service_codes,pos,cents,expires,provider_group_id,rate_group_id)
            left join flags f on f.idx=w.idx)
          select *,bool_and(clean_place) over(partition by link_id) clean_link,
             bool_and(clean_place) over(partition by county,code,role,pos) clean_cell,
             bool_and(clean_place) over(partition by county,code) clean_code,
             bool_and(clean_place) over(partition by county,code,pos) clean_code_place,
             bool_and(clean_place) over(partition by county,provider,city,code,role,pos) clean_label
          from details""")
    q(
        """create temp table baseline as select distinct plan_id,county,code from previous"""
    )
    q("""create temp table result as
       select b.* exclude(link_id),d.plan_id,b.link_id*100+d.ord link_id,p.code is not null baseline
       from by_place b cross join (select *,row_number() over(order by plan_id) ord from plans) d
       left join baseline p on p.plan_id=d.plan_id and p.county=b.county and p.code=b.code""")
    require(
        q("""select count(*),countif(baseline and not clean_place),count(distinct link_id) filter(baseline),
       count(distinct(plan_id,county,code)) filter(baseline) from result""").fetchall()
        == [(88515, 0, 2583, 1092)],
        "Prior strict replay drift",
    )


def read(d, sql):
    cur = d.execute(sql)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def summarize(d, predicate):
    return read(
        d,
        f"""select count(*) link_places,count(distinct link_id) links,
         count(distinct(plan_id,county,code)) units,count(distinct(plan_id,county)) listings,
         count(distinct(plan_id,county,code,role,pos)) cells,
         count(distinct(plan_id,county,code,role,pos,ein)) billing_cells,
         count(distinct npi) clinicians,count(distinct ein) bills,
         count(distinct(plan_id,county)) filter(code='99213' and pos='11' and role='primary') office_99213,
         count(distinct(plan_id,county,code)) filter(not baseline) beyond_baseline
         from result where {predicate}""",
    )[0]


def report(d):
    metrics = {
        name: summarize(d, where)
        for name, where in {
            "baseline": "baseline",
            "whole_code_pos": "clean_code_place",
            "whole_code_role_pos": "clean_cell",
            "whole_link": "clean_link and clean_label",
            "whole_code_explicit_only": "clean_code",
            "same_clinician_biller_amount": "clean_place and clean_label and sibling_pair",
            "same_clinician_biller_terms": "clean_place and clean_label and sibling_terms",
            "biller_peer_only": "clean_place and clean_label and sibling_present and not sibling_pair",
            "no_broad_same_terms": "clean_place and clean_label and not sibling_terms",
            "by_pos": "clean_place and clean_label",
            "pos_only_additions": "clean_place and clean_label and not clean_link",
            "local_only": "local_ok",
            "without_sibling": "clean_place and clean_label and not sibling_present",
            "same_bill_both_panels": "clean_biller and not sibling_same_bill",
            "bill_only": "clean_biller",
            "npi_bill_only": "clean_pair",
            "multi_bill": "clean_biller and alternate_bill",
            "other_bill_disagrees": "clean_biller and alternate_conflict",
            "other_bill_agrees": "clean_biller and alternate_bill and not alternate_conflict",
            "same_biller_peers_disagree": "clean_pair and peer_conflict",
            "sibling_veto": "local_ok and (sibling_conflict or sibling_biller)",
            "sibling_same_biller_disagrees": "local_ok and sibling_same_bill",
            "alias_held": "eligible and not scoped",
            "same_pair_disagrees": "same_pair",
            "neutral_disagrees": "neutral_conflict",
        }.items()
    }
    # At most one amount per biller in a comparable setting before counting
    # distinct billers. This is neither ownership nor a unique physical site.
    by_pos = read(
        d,
        """with bill as (
          select plan_id,county,code,role,pos,ein from result where clean_place and clean_label
          group by all having count(distinct cents)=1),
        cells as (select plan_id,county,code,role,pos,count(*) n from bill group by all)
        select pos,count(*) cells,count(distinct (plan_id,county,code)) units,
             count(distinct (plan_id,county)) listings,
             count(distinct (plan_id,county,code)) filter(n>=3) three
        from cells group by pos order by 1""",
    )
    require(
        not d.execute("""select 1 from result where clean_place and clean_label
        group by plan_id,county,code,role,pos,ein having count(distinct cents)>1 limit 1""").fetchall(),
        "Ambiguous billed cell",
    )
    counts = read(
        d,
        """select county,count(*) link_places,count(distinct link_id) links,
         count(distinct(plan_id,county,code)) units,count(distinct(plan_id,county)) listings
         from result where clean_place and clean_label group by county order by county""",
    )
    return {"counts": metrics, "by_pos": by_pos, "by_county": counts}


def run():
    with (
        reservation(5000000),
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "333MB",
                "max_temp_directory_size": "0GB",
                "preserve_insertion_order": False,
            }
        ) as d,
    ):
        proof, size = prepare(d)
        check(d, "FL066")
        check(d, "FL070")
        classify(d)
        data = report(d)
        print("By POS", data["by_pos"])
        dest = Path(tempfile.mkdtemp(prefix="fl066-pos-", dir=data_directory(OUT)))
        table = dest / "positions.parquet"
        d.execute(
            """copy (select * exclude(ein) from result order by link_id,pos)
            to ? (format parquet,compression zstd)""",
            [str(table)],
        )
        data.update(
            private=True,
            credit=0,
            prior=PIN,
            typed_projection_bytes=size,
            panels=proof["networks"],
            sha256=hashfile(table),
            limits=[
                "Conditional on FL066. Keep 21525FL0010045 held. The individual product index also names FL070, which can only veto.",
                "Billing cells are distinct billing IDs within plan, county, code, role and explicit POS. A link is one original supported witness. A unit is plan, county and code.",
                "Only by_pos is the disaggregated comparison preserving all billing and sibling vetoes. Single-axis sensitivity and conflict groups overlap and are not additional prices.",
                "No verification of actual service site or claim eligibility. No clinical or dated rate transfer. Neutral POS can veto but cannot establish an explicit location.",
            ],
        )
        path = dest / "summary.json"
        path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
        print(path, hashfile(path))
        for name, row in data["counts"].items():
            print(name, row["links"], row["units"], row["listings"])


POS_PIN = "9c267def1e11a920426c48a1195dba9acc0efbff2b9bb75aa8ae34215f4a70e0"


def replay_inputs(d):
    folder = OUT / "fl066-pos-96wmeco0"
    proof = json.loads(checked(folder / "summary.json", POS_PIN))
    load(d, "positions", folder / "positions.parquet", proof["sha256"])
    for tag in ("FL066", "FL070"):
        p1, p2 = base.PINS[tag]
        source = Path(
            json.loads(checked(base.BASE / (tag + "-evidence.json"), p1))["source"]
        )
        meta = json.loads(checked(source / "evidence.json", p2))
        require(
            source.name == meta["inputs"]["digest"] == base.NETWORKS[tag][4],
            "Panel drift",
        )
        load(
            d,
            tag + "providers",
            source / "providers.parquet",
            meta["hashes"]["providers.parquet"],
        )
    held = json.loads(checked(base.BASE / "hold/FL066-evidence.json", base.HOLD))
    load(
        d,
        "billing",
        ROOT / "compact/national-coverage/identity-32k4lt4n/FL-base.parquet",
        held["identity"],
    )
    q = d.execute
    q("""create temp table result as
        select w.*,substring(b.org,2) ein,link_id//100 witness
        from positions w join billing b using(county,provider_id)
        where clean_place and clean_label and sibling_terms""")
    q("""create temp table targets as
       select npi,ein,code,cents,service_codes,list(distinct pos order by pos) scope,
          expires::varchar expiry,provider_group_id,rate_group_id,county,provider,witness,
          count(distinct plan_id) designs
       from result group by all""")
    require(
        q(
            "select count(*),count(distinct witness),min(designs),max(designs),sum(len(scope)) from targets"
        ).fetchall()
        == [(2726, 2726, 21, 21, 2803)],
        "Wrong witness projection",
    )
    rows = q("from targets order by witness").fetchall()
    groups = {
        tag: set(
            q(f"""select distinct provider_group_id,npi,replace(tin,'-','') ein,tin_type,business_name
                from {tag}providers where npi in (select npi from targets)
                or replace(tin,'-','') in (select ein from targets)""").fetchall()
        )
        for tag in ("FL066", "FL070")
    }
    for tag in groups:
        for kind in ("providers",):
            q(f"drop table {tag}{kind}")
    for name in ("positions", "billing", "targets"):
        q("drop table " + name)
    return rows, groups


def archive(tag, rows, groups):
    import re
    from collections import defaultdict
    from compression import zstd
    from decimal import Decimal

    import benchmark_marketplace_oscar_raw as raw
    import ijson

    label, _, _, _, digest, *_ = base.NETWORKS[tag]
    path = raw.blob(digest)
    require(
        path.stat().st_size == raw.PANEL_BYTES[tag] and not path.is_symlink(),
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
                            tag == "FL066" and (gid, rg) != (pg, rate)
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
        if not locators[i]:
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


def raw_replay():
    import time
    from collections import Counter

    start = time.monotonic()
    with (
        reservation(8_000_000),
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "230MB",
                "max_temp_directory_size": "0GB",
                "preserve_insertion_order": False,
            }
        ) as d,
    ):
        rows, groups = replay_inputs(d)
        data = {
            "private": True,
            "verified_gains": 0,
            "projection": POS_PIN,
            "limits": [
                "Conditional historical review only. Neither contract assignment nor clinical site or plan applicability established.",
                "Witness references the integer quotient link_id // 100 in the pinned positions file. Each observation occurs on 21 designs.",
                "Source locators list original provider group, basket rate ordinal, zero-based negotiated price index, code type and version.",
            ],
        }
        veto = [set() for _ in rows]
        versions = [set() for _ in rows]
        detail = [{"witness": r[11]} for r in rows]
        for tag in groups:
            info, locations, holds = archive(tag, rows, groups[tag])
            for i, row in enumerate(detail):
                row[tag] = sorted(locations[i])
                veto[i].update(holds[i])
                versions[i].update(x[3:] for x in locations[i])
            info["reasons"] = Counter(k for keys in holds.values() for k in keys)
            info["exact"] = sum(bool(x) for x in locations.values())
            data[tag] = info
            print(tag, info, flush=True)
        flags = []
        for i, row in enumerate(detail):
            if len(versions[i]) != 1:
                veto[i].add("missing_or_mixed_version")
            row["holds"] = sorted(veto[i])
            flags.append(
                (row["witness"], not (veto[i] - {"unmatched_display"}), not veto[i])
            )
        d.execute(
            "create temp table votes(witness bigint,matched boolean,verified boolean)"
        )
        d.executemany("insert into votes values(?,?,?)", flags)
        for phase in ("matched", "verified"):
            data[phase] = summarize(
                d, f"witness in (select witness from votes where {phase})"
            )
        dest = Path(tempfile.mkdtemp(prefix="fl066-raw-pos-", dir=data_directory(OUT)))
        evidence = dest / "evidence.json"
        evidence.write_text(json.dumps(detail, separators=(",", ":")) + "\n")
        data.update(
            evidence_sha256=hashfile(evidence),
            peak_kib=peak_kib(),
            seconds=round(time.monotonic() - start, 2),
        )
        path = dest / "summary.json"
        path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
        print(path, hashfile(path), data)


def peak_kib():
    # ru_maxrss can include the launcher before exec. VmHWM is local to this process image.
    return int(Path("/proc/self/status").read_text().split("VmHWM:", 1)[1].split()[0])


def guarded_replay():
    """Watch process memory in addition to the DuckDB buffer pool."""
    import signal

    def enforce(*_):
        if peak_kib() * 1024 > 420_000_000:
            raise MemoryError("Archive replay exceeded working set safety margin")

    require(signal.getitimer(signal.ITIMER_REAL) == (0, 0), "Timer in use")
    previous = signal.signal(signal.SIGALRM, enforce)
    try:
        enforce()
        signal.setitimer(signal.ITIMER_REAL, 0.05, 0.05)
        raw_replay()
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def checkpoint(d):
    import sqlite3
    from contextlib import closing

    from scripts.marketplace_service_index import load as import_rows

    folder = ROOT / "staging/national-coverage/review-rk5tscty"
    receipt = "5e467eb2e5943585af9a3e9f5ed8c0332e3c8e558604297dfd027275dc898e28"
    checked(folder / "progress.json", receipt)
    dbfile = folder / "inventory.sqlite"
    require(not Path(str(dbfile) + "-wal").exists(), "Not a frozen checkpoint")
    rows = []
    with closing(
        sqlite3.connect(dbfile.as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as db:
        db.execute("pragma temp_store=memory")
        db.execute("pragma cache_size=-22000")
        for tag, (_, _, net, prefixes, *_) in base.NETWORKS.items():
            for prefix in prefixes:
                rows.extend(
                    db.execute(
                        """select ?,?,plan,county,network,services,current_services,direct,direct_negotiated,inferred_product
                     from current_basket indexed by listing_lookup where plan>=? and plan<? and state=? and network=? and canonical_plan=plan order by plan,county""",
                        (tag, prefix, prefix, prefix + "Z", tag[:2], net),
                    )
                )
    import_rows(
        d,
        "scope",
        "tag product plan_id county network historical total direct negotiated inferred",
        rows,
    )
    q = d.execute
    require(
        not q(
            """select 1 from scope group by plan_id,county having count(*)>1 limit 1"""
        ).fetchall(),
        "Duplicate plan-county",
    )
    # Listing counts suffice only when all categories are exactly zero.
    require(
        not q("""select 1 from cells left join scope using(plan_id,county)
        where tag is distinct from 'FL066' or product is distinct from '21525FL001'
           or historical is distinct from '0' or total is distinct from '0' or direct is distinct from '0'
           or inferred is distinct from '0' or negotiated is distinct from '0' limit 1""").fetchall(),
        "Requires code-level reconciliation",
    )
    results = read(
        d,
        """select tag,product,count(*) listings,countif(total='0') empty_listings,
        sum(historical::int) historical,sum(total::int) total,sum(direct::int) direct,
        sum(negotiated::int) direct_negotiated,sum(inferred::int) inferred
        from scope group by all order by empty_listings desc,tag""",
    )
    parent = ROOT / "reports/national-discovery"
    residual = "9a6585fce53b0f5ab60a8a1c546b493b3b8cd3ab550c9882d34065fa68b358dd"
    panels = json.loads(
        checked(parent / "oscar-residual-56ck1ww_/summary.json", residual)
    )["panels"]
    for row in results:
        tag = row["tag"]
        if tag in panels and not (tag == "FL066" and row["product"] == "21525FL001"):
            p = panels[tag]
            require(p["retained"][1] == row["inferred"], "Residual count drift")
            row.update(
                disputed_links=p["rejected"][0],
                lost_product_units=p["panel"][1] - p["retained"][1],
                lost_product_listings=p["panel"][2] - p["retained"][2],
            )
    candidates = {}
    for tag, name, pin in [
        (
            "GA065",
            "oscar-GA065-terms-ok_u7f55",
            "a14631ef7e5459ec87054f670fde8757803f612736d9613585eb23e60c0239c5",
        ),
        (
            "GA063",
            "oscar-GA063-terms-oklyhfdj",
            "3f0a66f22fbf0cdc8c01cb65837162567649a4937a6ad96c2eef3b9a598ccda9",
        ),
        (
            "NE073",
            "oscar-ne-8_wk4rvq/hold",
            "f00bf43b95d21f90a5d9e8dc00844f0de3496cb02fb5283c5d263d2ba066c3fc",
        ),
    ]:
        prefix = "NE073-" if tag == "NE073" else ""
        meta = json.loads(checked(parent / name / (prefix + "evidence.json"), pin))
        file = prefix + "units.parquet"
        load(
            d,
            "possible",
            parent / name / file,
            meta["files" if prefix else "exports"][file],
        )
        stats = read(
            d,
            f"""select count(distinct (plan_id,county,code)) held,
           count(distinct (plan_id,county)) pairs,count(distinct (plan_id,county,code)) filter(total='0') on_empty,
           count(distinct (plan_id,county)) filter(total='0') empty_pairs,
           countif(tag is distinct from '{tag}') off_network
           from possible left join scope using(plan_id,county)""",
        )[0]
        candidates[tag] = dict(stats, proof=pin)
    return {
        "stage": folder.name,
        "receipt": receipt,
        "network_counts": results,
        "residual": residual,
        "held": candidates,
        "net_conditional": q(
            "select count(distinct(plan_id,county,code)) from cells"
        ).fetchone()[0],
        "limits": [
            "Direct, historical and product counts can overlap. Net Florida calculated only for listings with all counts exactly zero.",
            "Lost product units are prior panel deltas, not validated recoveries. Georgia and Nebraska leads still require billing, conflict, role, network and site checks.",
        ],
    }


def cached(compare=False):
    """Measure same-role breadth without rereading either raw archive."""

    folder = OUT / "fl066-raw-pos-2ibum8xx"
    digest = "db3633cd62cc255b38abdd11020f63120adde19cca821607a1cc6a1bca2ad0ab"
    with (
        reservation(100_000),
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "170MB",
                "max_temp_directory_size": "0GB",
                "preserve_insertion_order": False,
            }
        ) as d,
    ):
        prior = json.loads(checked(folder / "summary.json", digest))
        require(prior["projection"] == POS_PIN, "Projection mismatch")
        evidence = json.loads(
            checked(folder / "evidence.json", prior["evidence_sha256"])
        )
        require(
            len(evidence) == 2726 and all(v["FL066"] and v["FL070"] for v in evidence),
            "Incomplete replay evidence",
        )
        matched = [v["witness"] for v in evidence if not v["holds"]]
        require(len(set(matched)) == len(matched) == 2077, "Wrong raw evidence cohort")
        pos = OUT / "fl066-pos-96wmeco0"
        load(
            d,
            "positions",
            pos / "positions.parquet",
            json.loads(checked(pos / "summary.json", POS_PIN))["sha256"],
        )
        held = json.loads(checked(base.BASE / "hold/FL066-evidence.json", base.HOLD))
        load(
            d,
            "billing",
            ROOT / "compact/national-coverage/identity-32k4lt4n/FL-base.parquet",
            held["identity"],
        )
        d.execute(
            """create temp table result as select w.plan_id,w.county,w.code,w.role,w.pos,w.npi,
            w.link_id,w.cents,w.baseline,substring(b.org,2) ein
            from positions w join billing b using(county,provider_id)
            where clean_place and clean_label and sibling_terms and link_id//100 in (select unnest(?))""",
            [matched],
        )
        d.execute("drop table positions")
        d.execute("drop table billing")
        require(summarize(d, "true") == prior["verified"], "Cached cohort drift")
        require(
            not d.execute("""select 1 from result group by plan_id,county,code,role,pos,ein
          having count(distinct cents)>1 limit 1""").fetchall(),
            "Ambiguous biller",
        )
        d.execute("""create temp table cells as select plan_id,county,code,role,pos,count(distinct ein) bills
            from result group by all""")
        report = read(
            d,
            """select coalesce(pos,'ALL') location_code,count(distinct(plan_id,county,code)) units,
            count(distinct(plan_id,county,code)) filter(bills>=3) three_bills,
            count(distinct(plan_id,county)) filter(bills>=3) listings,
            count(distinct(plan_id,county)) filter(bills>=3 and code='99213' and role='primary' and pos='11') primary_99213
            from cells group by grouping sets ((pos),()) order by 1""",
        )
        output = {
            "private": True,
            "prior": digest,
            "verified_gains": 0,
            "conditional_only": True,
            "breadth": report,
            "peak_kib": peak_kib(),
        }
        if compare:
            output["checkpoint"] = checkpoint(d)
            output["peak_kib"] = peak_kib()
            print(output["checkpoint"]["held"])
        path = (
            Path(tempfile.mkdtemp(prefix="fl066-breadth-", dir=data_directory(OUT)))
            / "breadth.json"
        )
        path.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n")
        print(path, hashfile(path), output["peak_kib"])


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--raw", action="store_true")
    flags.add_argument("--cached", action="store_true")
    flags.add_argument("--checkpoint", action="store_true")
    args = parser.parse_args()
    if args.raw:
        guarded_replay()
    elif args.cached or args.checkpoint:
        cached(args.checkpoint)
    else:
        run()
