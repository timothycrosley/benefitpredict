"""Read-only Missouri POS review. Prints no identifiers for clinicians or billers.
Run with PYTHONPATH=.:src .venv/bin/python -B tests/benchmark_marketplace_mo_pos.py.
"""

import argparse
import json
import os
import resource
from collections import Counter, defaultdict
from compression import zstd
from decimal import Decimal
from pathlib import Path

import duckdb
import ijson

from scripts.broad_roster import ROLES, wa
from scripts.marketplace_ga_alliant_oscar import Fingerprint
from scripts.wa_storage import ROOT, reservation
from tests.benchmark_marketplace_tx_pos import (
    PANEL,
    REG,
    guard,
    norm,
    scan,
    until,
    verify,
)

PIN = "a808b8437db18aeceae0092ee46d4b695dda85c9cdecff8fc6c889134a3b2d73"
SHA = "db904e35b3b95521a4e84084cf87e5e472a2c7a51789d5eb2e8b4bdac6a18971"
RAW = ROOT / "archive/blobs/db" / (SHA + ".json.zst")
OLD = ROOT / "staging/national-coverage/participation-3r17ayzc/MO/participation.parquet"
OLD_PIN = "4b337128ce6fa239c21ce3d0148615901ad26173bdc6dce3e4ccb631c8a8ac79"


def targets(q):
    panel = json.loads(verify(PANEL / "MO-sites.json", PIN).read_bytes())
    e = Path(panel["evidence"]["folder"])
    meta = json.loads(
        verify(e / "evidence.json", panel["evidence"]["sha256"]).read_bytes()
    )
    directory = Path(meta["directory"])
    roster = json.loads(
        verify(directory / "evidence.json", meta["directory_hash"]).read_bytes()
    )
    guard(
        (roster["year"], roster["type"], roster["tier"])
        == (2027, "INDIVIDUAL", "PREFERRED")
        and meta["sha256"] == panel["source"] == SHA,
        "Source drift",
    )
    for t, root, source, name in [
        ("u", PANEL, panel, "MO-sites-useful"),
        ("obs", PANEL, panel, "MO-sites-observations"),
        ("ev", e, meta, "evidence"),
        ("i", e, meta, "identity_map"),
        ("a", directory, roster, "addresses"),
        ("m", directory, roster, "memberships"),
    ]:
        f = name + ".parquet"
        q.read_parquet(str(verify(root / f, source["files"][f]))).create_view(t)
    q.read_parquet(str(verify(OLD, OLD_PIN))).create_view("prior")
    q.execute(
        """create temp table matched as select distinct u.*,obs.org,obs.npi,obs.original_places,ev.postal,ev.shard,
           ev.provider_group_id,ev.network_labels
      from u join obs using(plan_id,county,city,provider,role,code,cents)
      join i using(county,city,provider,org)
      join ev using(plan_id,npi,county,provider_id,role,code,cents,network,source_sha)
      where obs.displayable and obs.pos='11' and u.service_codes='11'
      and u.snapshot=date '2026-12-07' and u.directory_date=date '2026-12-11' and u.year=2027
      and u.state='MO' and u.basis='negotiated' and u.billing_class='professional'
      and u.disclosure_level='product' and u.expiration_date=date '9999-12-31' and u.setting='outpatient'
      and u.network='93b4e94f08acf6e89d85' and u.modifier='' and u.source_sha=?
      and ev.service_codes=obs.original_places and ev.snapshot=u.snapshot and ev.as_of=u.directory_date
      and ev.city=u.city and ev.expires=u.expiration_date and ev.negotiation_arrangement='ffs'
      and ev.modifiers='' and ev.billing_class=u.billing_class and ev.setting=u.setting and ev.negotiated_type=u.basis""",
        [SHA],
    )
    guard(
        q.execute("""select count(*),count(distinct (plan_id,county,provider,city,role,code,cents)),
        count(distinct(plan_id,county,code)),count(distinct(plan_id,county)),count(distinct plan_id)
        from matched""").fetchone()
        == (1122, 1122, 408, 221, 17),
        "Ambiguous evidence",
    )
    q.execute(
        """create temp table people as select npi,tax,county,city,postal from read_parquet(?)
                   where state='MO' and kind='1' and npi in (select npi from matched)""",
        [str(REG)],
    )
    q.execute("""create temp table locations as select s.*,a.street,a.suite,a.accepting,r.tax from matched s
        join a using(npi,state,city,postal,shard) join m using(plan_set,plan_id)
        join people r using(npi,county,city,postal) where a.as_of=s.directory_date""")
    rows = q.execute(
        """with sizes as (
          select npi,count(distinct (postal,street,suite,city)) sites from a where state='MO' group by npi
        ), former as (select distinct plan_id,county,code,true as present from prior
             where network='93b4e94f08acf6e89d85' and source_sha=? and disclosure_level='product')
        select county,city,provider,role,code,cents,npi,org,provider_group_id,original_places,
           network_labels,tax,postal,sites,count(distinct (street,suite)) local_sites,
           bool_and(accepting='accepting') accepting,list(distinct plan_id order by plan_id) plans, bool_or(present) seen,
           count(distinct coalesce(present,false)) previous_scopes
        from locations join sizes using(npi) left join former using(plan_id,county,code)
        group by all order by county,code,provider,city,role,cents,npi""",
        [SHA],
    )
    fields = [c[0] for c in rows.description]
    data = [dict(zip(fields, r, strict=True)) for r in rows.fetchall()]
    guard(
        len(data) == 66
        and all(len(t["plans"]) == 17 and t["previous_scopes"] == 1 for t in data),
        "Roster drift",
    )
    for t in data:
        guard(
            any(v.startswith(tuple(ROLES[t["role"]])) for v in t["tax"].split()),
            "Role mismatch",
        )
        guard(
            any(
                role == t["role"] and not mod and "11" in pos
                for role, mod, pos in wa.rules("CPT", t["code"])
            ),
            "POS rule mismatch",
        )
    return data


def references(events, header, data):
    by_npi = defaultdict(set)
    by_org = defaultdict(set)
    for idx, t in enumerate(data):
        by_npi[int(t["npi"])].add(idx)
        by_org[t["org"]].add(idx)
    hits = defaultdict(lambda: defaultdict(set))
    seen = set()
    for ref in ijson.items(
        until(events, "provider_references", header), "provider_references.item"
    ):
        gid = ref["provider_group_id"]
        guard(gid not in seen, "Duplicate group")
        seen.add(gid)
        labels = tuple(sorted(ref["network_name"]))
        for g in ref["provider_groups"]:
            bill = g["tin"]
            org = "t" + str(bill["value"]).replace("-", "")
            by_biller = by_org.get(org, set()) if bill["type"] == "ein" else set()
            by_person = set()
            for npi in g["npi"]:
                by_person.update(by_npi.get(int(npi), ()))
            for idx in by_biller | by_person:
                t = data[idx]
                person = idx in by_person
                same = idx in by_biller
                category = (
                    "pair" if same and person else "alternate" if person else "biller"
                )
                match = norm(bill.get("business_name") or "") == norm(t["provider"])
                hits[gid][t["code"]].add((idx, category, labels, match))
    return hits, len(seen)


def review(data):
    guard(RAW.stat().st_size == 5900964, "Disclosure drift")
    header = {}
    stats = [Counter() for _ in data]
    places = [defaultdict(set) for _ in data]
    markers = [set() for _ in data]
    bulk = Counter()
    allowed = {
        "negotiated_type",
        "negotiated_rate",
        "setting",
        "expiration_date",
        "billing_class",
        "billing_code_modifier",
        "service_code",
        "additional_information",
    }
    with zstd.open(RAW, "rb") as file:
        reader = Fingerprint(file)
        events = ijson.parse(reader)
        hits, count = references(events, header, data)
        for code, gid, item, price, extra in scan(
            events, hits, {t["code"] for t in data}, header
        ):
            bulk["peer_terms"] += 1
            if (
                price["billing_class"] != "professional"
                or price.get("billing_code_modifier")
                or price["setting"] == "inpatient"
            ):
                bulk["other_scopes"] += 1
                continue
            amount = Decimal(str(price["negotiated_rate"])) * 100
            pos = set(price.get("service_code", []))
            constrained = (
                extra
                or bool(price.keys() - allowed)
                or bool(str(price.get("additional_information") or "").strip())
            )
            standard = (
                not constrained
                and item["billing_code_type"] == "CPT"
                and item["negotiation_arrangement"] == "ffs"
                and price["setting"] == "outpatient"
                and price["negotiated_type"] == "negotiated"
                and price["expiration_date"] in {"12/31/9999", "9999-12-31"}
            )
            for idx, category, labels, match in hits[gid][code]:
                t = data[idx]
                s = stats[idx]
                if category == "pair" and "Exchange MO" in labels:
                    for place in pos:
                        places[idx][place].add(amount)
                if "11" not in pos:
                    if not pos or "CSTM-00" in pos:
                        markers[idx].add("unspecified_pos")
                    continue
                s[category] += 1
                if not standard:
                    markers[idx].add(category + "_terms")
                if amount != t["cents"]:
                    markers[idx].add(category + "_conflict")
                if "Exchange MO" not in labels:
                    markers[idx].add("other_network")
                if category == "pair" and not match:
                    markers[idx].add("name_mismatch")
                if category == "pair" and gid == t["provider_group_id"]:
                    s["target_group"] += 1
                    if (
                        standard
                        and set(labels) == set(t["network_labels"])
                        and pos == set(t["original_places"].split(","))
                        and amount == t["cents"]
                    ):
                        s["matched"] += 1
        guard(
            reader.digest.hexdigest() == SHA
            and header.get("last_updated_on") == "2026-12-07",
            "Archive integrity",
        )
    result = []
    for i, t in enumerate(data):
        flags = markers[i]
        if stats[i]["matched"] != 1:
            flags.add("raw_target_mismatch")
        if stats[i]["alternate"]:
            flags.add("alternate_biller")
        if not t["accepting"]:
            flags.add("acceptance")
        if t["local_sites"] != 1:
            flags.add("multiple_local_sites")
        if t["sites"] != 1:
            flags.add("multiple_sites")
        if t["code"] not in {"99213", "99214"}:
            flags.add("service_or_age_review")
        scope = {k: len(v) for k, v in places[i].items()}
        result.append(
            {
                "index": i,
                "county": t["county"],
                "code": t["code"],
                "role": t["role"],
                "new_unit": not t["seen"],
                "flags": sorted(flags),
                "office_peer_counts": stats[i],
                "amount_counts": scope,
                "taxonomy": t["tax"],
                "locations": t["sites"],
                "local_locations": t["local_sites"],
            }
        )
    return {
        "header": header["last_updated_on"],
        "sha": SHA,
        "provider_groups": count,
        "peer_groups": len(hits),
        "terms": bulk,
        "rows": result,
        "credit": 0,
        "scope": "Per witness, 17 plans each. Prices cannot prove office delivery.",
    }


def summary(report):
    rows = report["rows"]
    cuts = {}
    for label, predicate in [
        ("exact", lambda r: r["office_peer_counts"]["matched"] == 1),
        (
            "no_amount_conflicts",
            lambda r: not any(f.endswith("_conflict") for f in r["flags"]),
        ),
        (
            "unambiguous_office",
            lambda r: (
                not (
                    set(r["flags"])
                    - {
                        "multiple_sites",
                        "multiple_local_sites",
                        "service_or_age_review",
                        "acceptance",
                    }
                )
            ),
        ),
        (
            "one_accepting_site",
            lambda r: not (set(r["flags"]) - {"service_or_age_review"}),
        ),
        ("office_visit", lambda r: not r["flags"]),
    ]:
        subset = [r for r in rows if predicate(r)]
        units = {(r["county"], r["code"]) for r in subset}
        new = {(r["county"], r["code"]) for r in subset if r["new_unit"]}
        cuts[label] = {
            "links": 17 * len(subset),
            "units": 17 * len(units),
            "incremental": 17 * len(new),
        }
    return {
        "cuts": cuts,
        "flags": Counter(f for r in rows for f in r["flags"]),
        "exact_pair_pos11": sum(r["amount_counts"].get("11") == 1 for r in rows),
        "distinct_rejected_pos": sum(
            any(k != "11" and v > 1 for k, v in r["amount_counts"].items())
            for r in rows
        ),
        "rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    }


def kz_review(q, data):
    """Hand-reviewed legal suffix for this billing entity only. No generic alias rule."""
    subset = [
        (i, t) for i, t in enumerate(data) if t["provider"] == "Kz Psychiatric Services"
    ]
    guard(len(subset) == 1, "KZ cohort")
    idx, t = subset[0]
    guard(
        idx == 13
        and t["county"] == "29099"
        and t["code"] == "99214"
        and t["role"] == "psychiatry"
        and t["cents"] == 13241
        and t["sites"] == t["local_sites"] == 1
        and t["accepting"]
        and not t["seen"]
        and t["provider_group_id"] == 894
        and "Exchange MO" in t["network_labels"],
        "KZ scope",
    )
    guard(
        q.execute("""select count(distinct plan_id),count(distinct npi),count(distinct org)
        from locations where provider='Kz Psychiatric Services' and code='99214' and street='7141 Metropolitan Blvd'
        and suite='Ste 103' and postal='63012' and city='BARNHART' and role='psychiatry'
        and accepting='accepting' and directory_date=date '2026-12-11'""").fetchall()
        == [(17, 1, 1)],
        "Street or participation mismatch",
    )
    panel = json.loads(verify(PANEL / "MO-sites.json", PIN).read_bytes())
    e = panel["evidence"]
    folder = Path(
        json.loads(
            verify(Path(e["folder"]) / "evidence.json", e["sha256"]).read_bytes()
        )["source"]
    )
    source = json.loads(
        verify(
            folder / "evidence.json",
            "80670322275162062ecfc346f66f4a6f2cf66f4bf28d460de3797e157555174d",
        ).read_bytes()
    )
    guard(source["inputs"]["digest"] == SHA, "MO source drift")
    for table in ("providers", "rate_providers", "rates"):
        name = table + ".parquet"
        q.read_parquet(str(verify(folder / name, source["hashes"][name]))).create_view(
            "kz_" + table
        )
    q.execute(
        """create temp table peers as select *,npi=? as subject from kz_providers
        where npi=? or 't'||replace(tin,'-','')=?""",
        [t["npi"], t["npi"], t["org"]],
    )
    legal = "KZ PSYCHIATRIC SERVICES LLC"
    guard(
        q.execute(
            """select count(distinct npi),count(distinct provider_group_id),
         bool_and(coalesce(upper(business_name)=? and tin_type='ein' and 't'||replace(tin,'-','')=?,false))
         from peers""",
            [legal, t["org"]],
        ).fetchall()
        == [(2, 25, True)],
        "Billing key or name conflict",
    )
    guard(
        q.execute(
            """select npi,tax from read_parquet(?) where kind='2' and state='MO' and county='29099'
        and postal='63012' and city='BARNHART' and upper(trim(organization))=?""",
            [str(REG), legal],
        ).fetchall()
        == [("1437850005", "363LP0808X")],
        "NPPES organization mismatch",
    )
    prices = q.execute("""select provider_group_id,rate_group_id,service_codes,round(100*negotiated_rate)::integer cents,
        count(distinct npi),bool_or(subject),bool_and(billing_class='professional' and billing_code_type='CPT'
        and setting='outpatient' and negotiation_arrangement='ffs' and negotiated_type='negotiated'
        and expiration_date='12/31/9999')
        from peers join kz_rate_providers using(provider_group_id) join kz_rates using(rate_group_id)
        where billing_code='99214' and modifiers='' group by all order by provider_group_id""").fetchall()
    guard(
        prices
        == [
            (423, 16104, "50,20", 13506, 2, True, True),
            (894, 16287, "11,50", 13241, 2, True, True),
        ],
        "Conflicting or changed terms",
    )
    return {
        "scope": "Group-only public metadata observed 2026-12-25. No archived HTML or independent tax identifier confirmation.",
        "review_index": idx,
        "group_npi": "1437850005",
        "legal_name": legal,
        "group_registry": "https://npiregistry.cms.hhs.gov/provider-view/1437850005",
        "site": "7141 Metropolitan Blvd, Suite 103, Barnhart, MO 63012",
        "practice": "https://www.kzpsychiatricservices.com/",
        "practice_evidence": "Adult psychiatric care with ongoing medication follow-up. Ambetter listed. No exact product, code or rate.",
        "contact": "https://www.kzpsychiatricservices.com/contact-us",
        "profile": "https://www.psychologytoday.com/us/psychiatrists/kz-psychiatric-services-barnhart-mo/1269963",
        "profile_evidence": "Group profile lists the same suite, in-person and online appointments and Ambetter.",
        "claim_caveat": "https://www.ambetterhealth.com/content/dam/centene/policies/payment-policies/MO.PP.057.pdf",
        "limits": "Standalone POS 11 only. POS 50 conflicts. Other settings, modifiers and combined preventative claims excluded. The organizational NPI is corroboration only and is not in the price group. No service utilization, future payment or patient cost assertion.",
        "plan_count": len(t["plans"]),
        "historical_cents": 13241,
        "date": "2026-12-07",
        "code": t["code"],
        "credit": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--kz-only",
        action="store_true",
        help="Recheck local practice and rate projections without reading the disclosure.",
    )
    args = parser.parse_args()
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(0):
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "120MB",
                "max_temp_directory_size": "0B",
                "temp_directory": "",
            }
        ) as q:
            data = targets(q)
            if args.kz_only:
                print(json.dumps(kz_review(q, data), indent=2))
                return
        output = review(data)
        output["summary"] = summary(output)
        print(json.dumps(output, sort_keys=True))
        guard(
            output["summary"]["cuts"]["exact"]["links"] == 1122, "Raw target mismatch"
        )


if __name__ == "__main__":
    main()
