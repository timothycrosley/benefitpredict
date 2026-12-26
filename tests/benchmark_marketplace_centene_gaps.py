"""Offline review of retained primary sites and professional peer terms. No credit."""

import json
import os
import tempfile
from pathlib import Path

import duckdb

from scripts.broad_roster import ROLES, wa
from scripts.marketplace_bcbstx_rates import codes
from scripts.marketplace_billing_bundle import _POS_LIST
from scripts.marketplace_rate_overlap import manifest
from scripts.marketplace_wellpoint_distance import PART
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

PINS = {
    "MS": (
        19,
        52,
        "68b18276ba635ed13c0c421345d68e3bd6e2fcb6ffa5a85d261f6919ecfcb159",
        "c93af9ca759f4da7b5e4b472d322c5ffe58b4e0507f5ca538b48836294a24a47",
    ),
    "NE": (
        17,
        54,
        "8b30a81a7f58c04e596e0ad432de05dccc9987f56c276483e7100158056ac9c8",
        "7ef03388faeed95a85ffba65cb18c4fad52f97bb404762e6d9fd465505f3e269",
    ),
}


def checked(path, pin):
    require(
        path.stat().st_size <= 8_000_000 and hashfile(path) == pin, "Changed projection"
    )
    return path


def panel(d, state, out):
    n, empty, pin, parent = PINS[state]
    info = manifest()["regional_reviews"][state]
    p = Path(info["folder"])
    meta = json.loads(checked(p / "evidence.json", info["sha256"]).read_bytes())
    src = Path(meta["source"])
    proof = json.loads(checked(src / "evidence.json", pin).read_bytes())
    directory = Path(meta["directory"])
    report = json.loads(
        checked(directory / "evidence.json", meta["directory_hash"]).read_bytes()
    )
    require(
        meta["network"] == info["network"]
        and proof["inputs"]["digest"] == meta["sha256"]
        and state == meta["state"],
        "Wrong panel",
    )
    for folder, pins, names in [
        (p, meta["files"], ["catalog", "evidence", "identity_map"]),
        (src, proof["hashes"], ["providers", "rates", "rate_providers"]),
        (directory, report["files"], ["addresses", "memberships"]),
        (PART / state, {"participation.parquet": parent}, ["participation"]),
    ]:
        for name in names:
            file = name + ".parquet"
            d.read_parquet(str(checked(folder / file, pins[file]))).create_view(name)
    q = d.execute
    labels = json.loads(
        checked(src / "groups.json", proof["hashes"]["groups.json"]).read_bytes()
    )
    q("create temp table named(gid bigint)")
    d.executemany(
        "insert into named values (?)",
        [(int(k),) for k, v in labels.items() if "Exchange " + state in v],
    )
    q(
        "create temp table gaps as from catalog anti join participation using(plan_id,county)"
    )
    require(
        q(
            "select count(*),count(distinct county),count(distinct plan_id) from gaps"
        ).fetchall()
        == [(n * empty, empty, n)],
        "Unexpected gaps",
    )
    q(
        """create temp table sites as
        with directory as (select distinct npi,city,postal,street,suite,accepting
          from addresses semi join (select plan_set from memberships semi join catalog using(plan_id)
           group by plan_set having count(distinct plan_id)=?) using(plan_set)
          where state=? and as_of=date '2026-12-11' and street<>'')
        select distinct a.*,r.county,r.tax from directory a join read_parquet(?) r using(npi,postal)
          semi join catalog using(county)
          where r.state=? and r.kind='1' and upper(trim(r.city))=a.city
          qualify count(distinct(street,suite)) over(partition by npi,a.city,postal)=1""",
        [n, state, str(REG / "registry.parquet"), state],
    )
    q("create temp table rules(code varchar,role varchar,prefix varchar)")
    d.executemany(
        "insert into rules values(?,?,?)",
        [
            (c, r, prefix)
            for c in codes()
            for r, m, places in wa.rules("CPT" if c.isdigit() else "HCPCS", c)
            if not m and "11" in places
            for prefix in ROLES[r]
        ],
    )
    q("""create temp table specialty as select distinct npi,county,postal,city,code,role,
      bool_or(not starts_with(token,'282N')) clinical from
      (select *,unnest(string_split(tax,' ')) token from sites)
      join rules on starts_with(token,prefix) group by all""")
    q("""create temp table active as
         select distinct e.plan_id,e.county,e.npi,e.code,e.role,e.provider_group_id gid,e.cents,
            i.provider,i.city,substr(i.org,2) bill,e.service_codes
          from evidence e join identity_map i using(county,provider_id)
          join participation t on t.plan_id=e.plan_id and t.county=e.county and t.code=e.code and t.provider=i.provider and
          t.city=i.city and t.role=e.role and t.cents=e.cents and t.source_sha=e.source_sha and e.service_codes=t.service_codes
          where list_contains(string_split(t.service_codes,','),'11') and e.city=i.city""")
    q(
        """create temp table focus as select npi,code from active union select npi,code from specialty semi join gaps using(county) where clinical"""
    )
    q("""create temp table person as select distinct npi,replace(tin,'-','') bill,provider_group_id gid,
        upper(trim(business_name)) business from providers semi join focus using(npi)
        where tin_type='ein' and regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}') and replace(tin,'-','')<>'000000000'""")
    q(
        """create temp table billfocus as select distinct bill,code from person join focus using(npi)"""
    )
    q("""create temp table organizations as select distinct provider_group_id gid,replace(tin,'-','') bill from providers
        where tin_type='ein' and replace(tin,'-','') in (select bill from person)""")
    q(
        """create temp table offers as
       select distinct provider_group_id gid,rate_group_id rid,billing_code code,negotiated_rate amount,service_codes places,mult,
        coalesce(regexp_full_match(service_codes,?) and list_contains(string_split(service_codes,','),'11')
         and setting='outpatient' and negotiation_arrangement='ffs' and negotiated_type='negotiated'
         and billing_code_type='CPT' and expiration_date='12/31/9999' and modifiers=''
         and isfinite(negotiated_rate) and negotiated_rate>=0.2 and abs(round(100*negotiated_rate)-100*negotiated_rate)<1e-7,false) valid
       from (select *,count(*) over(partition by rate_group_id) mult from rates)
        join rate_providers using(rate_group_id) semi join organizations on provider_group_id=gid
       where billing_class='professional' and coalesce(modifiers,'')='' and
         (not coalesce(regexp_full_match(service_codes,?),false) or list_contains(string_split(service_codes,','),'11'))""",
        [_POS_LIST, _POS_LIST],
    )
    q("""create temp table people as
          select npi,code,bool_and(valid) and count(distinct bill)=1 and count(distinct amount)=1 person_ok,
              count(distinct amount) npi_amounts,count(distinct bill) npi_bills
          from person join focus using(npi) join offers using(gid,code) group by all""")
    q("""create temp table bills as
          select bill,code,bool_and(valid) and count(distinct amount)=1 bill_ok,count(distinct amount) bill_amounts
          from organizations join offers using(gid) semi join billfocus using(bill,code) group by all""")
    q("""create temp table proposed as
       select distinct s.*,t.code,t.role,p.gid,p.bill,p.business,o.rid,o.mult,o.places,o.amount,
        b.bill_ok,u.person_ok,b.bill_amounts,u.npi_amounts,u.npi_bills
       from sites s semi join gaps using(county) join specialty t using(npi,county,postal,city)
       join person p using(npi) join offers o using(gid,code)
       semi join named using(gid) join bills b using(bill,code) join people u using(npi,code)
       where t.clinical and o.valid and p.business<>'' and s.accepting='accepting'""")

    q("""create temp table exact as
        select distinct npi,bill,code,gid,rid,places,round(amount*100)::bigint cents,mult from person join focus using(npi)
        join offers using(gid,code) semi join named using(gid) where valid""")
    q("""create temp table comparable as
         select npi,bill,code,count(distinct cents) comparable_amounts from exact group by all""")
    q("""create temp table competition as
          select distinct a.*,x.comparable_amounts,b.bill_ok,u.person_ok,b.bill_amounts,u.npi_amounts,u.npi_bills
          from active a join comparable x using(npi,bill,code) semi join exact using(gid,npi,bill,code,cents) join people u using(npi,code) join bills b using(bill,code)""")
    results = {
        "panel": str(p),
        "source": meta["sha256"],
        "empty_pairs": n * empty,
        "credit": 0,
        "limitations": "Projected terms only. Peer alerts include different sites and network labels. No raw validation or direct attribution.",
    }
    for tab in ("proposed", "competition", "exact"):
        path = out / (state + "-" + tab + ".parquet")
        q("copy " + tab + " to ? (format parquet,compression zstd)", [str(path)])
        results[tab] = hashfile(path)
    results["gap_funnel_counties_npis"] = {}
    for k, sql in {
        "sites": "sites semi join gaps using(county)",
        "role": "specialty semi join gaps using(county) where clinical",
        "named_panel": "specialty semi join gaps using(county) join person using(npi) semi join named using(gid) where clinical",
        "proposed": "proposed",
        "no_peer_warning": "proposed where person_ok and bill_ok",
    }.items():
        results["gap_funnel_counties_npis"][k] = q(
            "select count(distinct county),count(distinct npi) from " + sql
        ).fetchone()
    results["projected_gap_counties_codes"] = q(
        "select county,code,count(distinct npi),count(distinct bill) from proposed where person_ok and bill_ok group by all order by all"
    ).fetchall()
    for k, sql in {
        "total": "active",
        "screened": "competition",
        "same_npi_ein": "competition where comparable_amounts>1",
        "person_amount": "competition where npi_amounts>1",
        "bill_amount": "competition where bill_amounts>1",
        "multiple_bills": "competition where npi_bills>1",
        "any_warning": "competition where not (bill_ok and person_ok)",
    }.items():
        results[k + "_links_units_pairs"] = q(
            "select count(*),count(distinct(plan_id,county,code)),count(distinct(plan_id,county)) from "
            + sql
        ).fetchone()
    results["no_alternate_exact_witness"] = (
        q("""select count(*),count(distinct (plan_id,county)) from
      (select a.plan_id,a.county,a.code from active a left join competition c using(plan_id,county,code,npi,gid,bill,role,cents,city,provider,service_codes)
       group by all having bool_and(coalesce(c.comparable_amounts>1,false)))""").fetchone()
    )
    return results


def main():
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(5_000_000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="centene-gap-",
                dir=data_directory(root / "reports/national-coordination/integration"),
            )
        )
        results = {}
        for state in PINS:
            with duckdb.connect(
                config={
                    "threads": 1,
                    "memory_limit": "170MB",
                    "max_temp_directory_size": "0GB",
                    "preserve_insertion_order": False,
                }
            ) as d:
                results[state] = panel(d, state, out)
                print(
                    state,
                    {
                        k: v
                        for k, v in results[state].items()
                        if k != "projected_gap_counties_codes"
                    },
                    flush=True,
                )
        path = out / "audit.json"
        path.write_text(json.dumps(results, indent=2) + "\n")
        print(path, hashfile(path))


if __name__ == "__main__":
    main()


def rushville():
    """Review exact raw peers and independent practice locations, without admission."""
    import re
    from compression import zstd

    import ijson

    from scripts.marketplace_ambetter_ranges_tx import refs
    from scripts.marketplace_ga_alliant_oscar import Fingerprint

    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    sha = "3dc17a52fd44287a12796648f6811aeee9986d83f02f5207c3704fca411f9718"
    blue = "67f7977b117f701504e919397d84ded1f5c2f7151b82e2801c6879bee29e336f"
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
        origin = root / "reports/national-coordination/integration/centene-gap-qtcri0fa"
        projected = checked(
            origin / "NE-proposed.parquet",
            "2c0be85197309d2cc512e3de3016e326dbc6b259e1d859f8e3221a484fc0f100",
        )
        rows = d.execute(
            """select distinct npi,gid,bill,business,code,mult,places,round(amount*100)::int cents
        from read_parquet(?) where county='31161' and person_ok and bill_ok and role='mental'""",
            [str(projected)],
        ).fetchall()
        require(len(rows) == 2 and len({r[:4] for r in rows}) == 1, "NE lead drift")
        npi, gid, bill, business = rows[0][:4]
        source = root / "archive/blobs" / sha[:2] / (sha + ".json.zst")
        require(source.stat().st_size == 1982907, "File size changed")
        peers = {}
        seen = set()
        terms = []
        with zstd.open(source) as f:
            stream = Fingerprint(f)
            events = ijson.parse(stream)
            for j, a in enumerate(
                ijson.items(refs(events), "provider_references.item")
            ):
                group = a["provider_group_id"]
                require(type(group) is int and group not in seen, "Invalid group")
                seen.add(group)
                for k, b in enumerate(a["provider_groups"]):
                    tin = b["tin"]
                    same_person = npi in map(str, b["npi"])
                    same_bill = tin["value"].replace("-", "") == bill
                    if same_person or same_bill or group == gid:
                        peers.setdefault(group, []).append(
                            {
                                "ref": j,
                                "subgroup": k,
                                "person": same_person,
                                "billing": same_bill,
                                "tin_type": tin["type"],
                                "legal": tin.get("business_name"),
                                "labels": a["network_name"],
                                "persons": len(set(b["npi"])),
                            }
                        )
            for i, a in enumerate(ijson.items(events, "in_network.item")):
                if str(a["billing_code"]) not in {"90791", "90832"}:
                    continue
                for j, r in enumerate(a["negotiated_rates"]):
                    require(
                        "provider_references" in r
                        and set(r["provider_references"]) <= seen,
                        "Unresolved rates",
                    )
                    for g in sorted(peers.keys() & set(r["provider_references"])):
                        terms.append(
                            {
                                "item": i,
                                "rate": j,
                                "group": g,
                                "code": a["billing_code"],
                                "kind": a["billing_code_type"],
                                "arrangement": a["negotiation_arrangement"],
                                "other_fields": sorted(
                                    set(r)
                                    - {"provider_references", "negotiated_prices"}
                                ),
                                "prices": r["negotiated_prices"],
                            }
                        )
            require(stream.digest.hexdigest() == sha, "Decoded disclosure changed")
        require(terms and gid in peers, "Missing original")
        print("peers", peers, "terms", terms[:6], "count", len(terms), flush=True)
        directory = root / "raw/parity20/provider-b6b09589e8be6c2d"
        require(directory.stat().st_size == 25138795, "Directory size changed")
        locations = []
        with directory.open("rb") as f:
            stream = Fingerprint(f)
            for i, r in enumerate(ijson.items(stream, "item")):
                for a in r["addresses"]:
                    if "WESTERNNEBRASKABEHAVIORAL" in re.sub(
                        "[^A-Z]", "", r["group_name"].upper()
                    ) or (a["zip"][:5] == "69360" and "307" in a["address"]):
                        locations.append(
                            {
                                "row": i,
                                "organization": r["group_name"],
                                "npi": r["npi"],
                                "date": r["last_updated_on"],
                                "address": {k: v for k, v in a.items() if k != "phone"},
                            }
                        )
            require(stream.digest.hexdigest() == blue, "Changed directory")
        print(
            "locations",
            len(locations),
            [x for x in locations if x["address"]["zip"][:5] == "69360"][:4],
        )
        report = {
            "raw": sha,
            "directory": blue,
            "source": str(projected),
            "npi": npi,
            "business": business,
            "peers": peers,
            "terms": terms,
            "locations": locations,
            "credit": 0,
            "limitations": "Issuer directory is independent only for practice address. No proof of clinician billing or service capability.",
        }
        out = (
            Path(tempfile.mkdtemp(prefix="rushville-", dir=origin.parent))
            / "review.json"
        )
        out.write_text(json.dumps(report, indent=2, default=str) + "\n")
        print(out, hashfile(out))


def rushville_check():
    """Independently check the directory organization against the actual TiC subgroup."""
    from compression import zstd

    import ijson

    from scripts.marketplace_ambetter_ranges_tx import refs
    from scripts.marketplace_ga_alliant_oscar import Fingerprint

    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(100_000) as root:
        path = (
            root
            / "reports/national-coordination/integration/rushville-t2ut4y63/review.json"
        )
        digest = "f3e65b70563f6207adbb070496e6fa43ba541636a594cfd76aaff7889812a42d"
        data = json.loads(checked(path, digest).read_bytes())
        sha = data["raw"]
        group_npis = {
            a["npi"]
            for a in data["locations"]
            if a["organization"] == "WESTERN NEBRASKA BEHAVIORAL HEALTH"
            and a["address"]
            == {
                "address": "307 Conrad St",
                "address_2": " ",
                "city": "Rushville",
                "state": "NE",
                "zip": "69360",
            }
        }
        require(group_npis == {"1073892675"}, "Ambiguous practice directory")
        source = root / "archive/blobs" / sha[:2] / (sha + ".json.zst")
        require(source.stat().st_size == 1982907, "Size changed")
        seen = []
        with zstd.open(source) as f:
            stream = Fingerprint(f)
            events = ijson.parse(stream)
            for row in ijson.items(refs(events), "provider_references.item"):
                for k, record in enumerate(row["provider_groups"]):
                    ids = set(map(str, record["npi"]))
                    both = group_npis | {data["npi"]}
                    if ids & both:
                        require(
                            both <= ids
                            and record["tin"]["type"] == "ein"
                            and record["tin"]["business_name"].upper()
                            == data["business"]
                            and "Exchange NE" in row["network_name"],
                            "Divided provider group",
                        )
                        seen.append((row["provider_group_id"], k))
            for _ in events:
                pass
            require(
                stream.digest.hexdigest() == sha
                and sorted(seen) == [(g, 5) for g in [760, 788, 792, 800, 1215]],
                "Unverified organization",
            )
        rows = []
        for x in data["terms"]:
            require(
                x["kind"] == "CPT"
                and x["arrangement"] == "ffs"
                and not x["other_fields"],
                "Ambiguous terms",
            )
            for price in x["prices"]:
                require(
                    price["setting"] == "outpatient"
                    and price["billing_class"] == "professional"
                    and price["expiration_date"] == "12/31/9999"
                    and price["negotiated_type"] == "negotiated"
                    and not set(price)
                    - {
                        "setting",
                        "billing_class",
                        "expiration_date",
                        "negotiated_type",
                        "billing_code_modifier",
                        "service_code",
                        "negotiated_rate",
                    },
                    "Other conditions",
                )
                rows.append(
                    (
                        x["code"],
                        x["group"],
                        price["service_code"],
                        price.get("billing_code_modifier", []),
                        price["negotiated_rate"],
                    )
                )
        require(
            rows
            == [
                ("90791", 760, ["11", "10"], [], "127.14"),
                ("90791", 760, ["53"], [], "102.16"),
                ("90832", 760, ["11", "10"], [], "63.03"),
                ("90832", 800, ["02"], ["95"], "84.04"),
            ],
            "Conflicting terms",
        )
        result = {
            "source": str(path),
            "digest": digest,
            "clinical_npi": data["npi"],
            "practice_npi": next(iter(group_npis)),
            "same_subgroups_zero_based": seen,
            "raw_terms": rows,
            "credit": 0,
            "limits": "Independent group address corroborated. Additional location and co-located practice. Current service capability and site-specific clinician billing remain unproven.",
        }
        out = (
            Path(tempfile.mkdtemp(prefix="rushville-links-", dir=path.parent.parent))
            / "proof.json"
        )
        out.write_text(json.dumps(result, indent=2) + "\n")
        print(out, hashfile(out))


def dac_targets():
    """Prepare a small target list for another coordinated pass. Never read DAC here."""
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with (
        reservation(300_000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "80MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        base = root / "reports/national-coordination/integration/centene-gap-qtcri0fa"
        audit = json.loads(
            checked(
                base / "audit.json",
                "a62f4f92f84fd63258d4b503ee27e0b684c4b4d8bf0a924aa32c4376e7fcf73e",
            ).read_bytes()
        )
        proof = (
            root
            / "reports/national-coordination/integration/rushville-links-uppxvp2r/proof.json"
        )
        rush = json.loads(
            checked(
                proof,
                "c104bc73912201df81d7aab507746205e1342390b6000392b38ba9949252971f",
            ).read_bytes()
        )
        leads = {}
        for state in PINS:
            for table in ("proposed", "exact"):
                path = checked(base / f"{state}-{table}.parquet", audit[state][table])
                d.read_parquet(str(path)).create_view(table, replace=True)
            query = d.execute("""select distinct county,npi,street,suite,city,postal,business,role,code,gid,rid,places,mult,
                round(amount*100)::int cents,person_ok,bill_ok,npi_bills,npi_amounts,bill_amounts
              from proposed join (select npi,code,bill from exact group by all having count(distinct cents)=1) using(npi,code,bill)
              order by all""")
            columns = [c[0] for c in query.description]
            for record in query.fetchall():
                candidate = dict(zip(columns, record, strict=True))
                npi = candidate.pop("npi")
                target = leads.setdefault(
                    (npi, state),
                    {
                        "npi": npi,
                        "state": state,
                        "source": audit[state]["source"],
                        "holds": [],
                        "credit": 0,
                        "priority": 3,
                    },
                )
                if npi == rush["clinical_npi"] and candidate["county"] == "31161":
                    candidate["proof"] = str(proof)
                    candidate["practice_npi"] = rush["practice_npi"]
                    candidate["status"] = (
                        "raw POS 11 and 10 confirmed; verify clinician billing and setting"
                    )
                    target["priority"] = 1
                elif candidate["person_ok"] and candidate["bill_ok"]:
                    candidate["status"] = (
                        "projected office amount only; verify raw terms, age or service capability"
                    )
                    target["priority"] = min(target["priority"], 2)
                else:
                    candidate["status"] = (
                        "competing or ambiguous terms across billers or clinicians; diagnostic only"
                    )
                target["holds"].append(candidate)
        result = sorted(
            leads.values(), key=lambda t: (t["priority"], t["state"], t["npi"])
        )
        require(
            sum(t["priority"] == 1 for t in result) == 1
            and sum(t["priority"] <= 2 for t in result) == 12,
            "Unexpected scope",
        )
        out = (
            Path(tempfile.mkdtemp(prefix="centene-ne-ms-dac-targets-", dir=base.parent))
            / "targets.json"
        )
        out.write_text(json.dumps(result, indent=2) + "\n")
        print(
            out,
            hashfile(out),
            len(result),
            sum(len(t["holds"]) for t in result),
            [(s, sum(t["state"] == s for t in result)) for s in PINS],
        )


def check_dac(source, pin):
    """Compare only this team's held candidates to the hashed shared projection."""
    from scripts.marketplace_bcbstx_distance import name, street

    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(500_000) as root:
        base = root / "reports/national-coordination/integration"
        targets = json.loads(
            checked(
                base / "centene-ne-ms-dac-targets-5kflzee1/targets.json",
                "cd834a9974a535ef050d208c8d3f7585192abe60f2051cc135268523e27456f7",
            ).read_bytes()
        )
        data = json.loads(checked(Path(source), pin).read_bytes())
        fields = data["fields"]
        rows = [
            dict(zip(fields, r, strict=True)) if isinstance(r, list) else r
            for r in data["rows"]
        ]
        result = []
        for t in targets:
            retained = [r for r in rows if r["NPI"] == t["npi"]]
            hits = []
            for i, h in enumerate(t["holds"]):
                org = [
                    r
                    for r in retained
                    if name(r["Facility Name"]) == name(h["business"])
                ]
                sites = {
                    (
                        r["org_pac_id"],
                        r["adrs_id"],
                        r["State"],
                        street(r["City/Town"]),
                        r["ZIP Code"][:5],
                        street(r["adr_ln_1"]),
                        street(r["adr_ln_2"]),
                        r["ln_2_sprs"].strip(),
                    )
                    for r in org
                }
                matches = [
                    r
                    for r in org
                    if r["State"] == t["state"]
                    and street(r["City/Town"]) == street(h["city"])
                    and r["ZIP Code"][:5] == h["postal"]
                    and street(r["adr_ln_1"]) == street(h["street"])
                    and street(r["adr_ln_2"]) == street(h["suite"])
                    and not r["ln_2_sprs"].strip()
                    and r["org_pac_id"].strip()
                    and r["adrs_id"].strip()
                ]
                hits.append(
                    {
                        "hold_index": i,
                        "org_sites": len(sites),
                        "records": [r["csv_record"] for r in matches],
                        "unique_site": bool(matches) and len(sites) == 1,
                        "specialties": sorted({r["pri_spec"] for r in matches}),
                    }
                )
            result.append(
                {
                    "npi": t["npi"],
                    "priority": t["priority"],
                    "rows": len(retained),
                    "checks": hits,
                }
            )
            print(
                t["state"],
                t["priority"],
                len(retained),
                len(hits),
                sum(h["unique_site"] for h in hits),
                sorted({s for h in hits for s in h["specialties"]}),
            )
        out = (
            Path(tempfile.mkdtemp(prefix="centene-ne-ms-dac-review-", dir=base))
            / "matches.json"
        )
        out.write_text(
            json.dumps(
                {
                    "target_hash": "cd834a9974a535ef050d208c8d3f7585192abe60f2051cc135268523e27456f7",
                    "shared": str(source),
                    "digest": pin,
                    "results": result,
                    "credit": 0,
                },
                indent=2,
            )
            + "\n"
        )
        print(out, hashfile(out))


def rushville_dac():
    """Bridge one DAC display name via the independent exact practice NPI and address."""
    from scripts.marketplace_bcbstx_distance import DAC_SHA, street

    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(50_000) as root:
        base = root / "reports/national-coordination/integration"
        inputs = {
            "ga-ne-ms-dac-35fgf91i/ne-ms.json": "0a83b3b33289cecc3aaa9e98ae3a6374c84131763ff1adb21c765df010382776",
            "centene-ne-ms-dac-targets-5kflzee1/targets.json": "cd834a9974a535ef050d208c8d3f7585192abe60f2051cc135268523e27456f7",
            "rushville-links-uppxvp2r/proof.json": "c104bc73912201df81d7aab507746205e1342390b6000392b38ba9949252971f",
        }
        dac, targets, proof = [
            json.loads(checked(base / p, h).read_bytes()) for p, h in inputs.items()
        ]
        raw = json.loads(checked(Path(proof["source"]), proof["digest"]).read_bytes())
        require(
            dac["sha256"] == DAC_SHA
            and dac["pin"] == inputs["centene-ne-ms-dac-targets-5kflzee1/targets.json"],
            "DAC drift",
        )
        npi = proof["clinical_npi"]
        group = proof["practice_npi"]
        (row,) = [
            r
            for r in (dict(zip(dac["fields"], x, strict=True)) for x in dac["rows"])
            if r["NPI"] == npi
        ]
        (target,) = [t for t in targets if t["npi"] == npi]
        practice = row["Facility Name"]
        address = (
            row["State"],
            street(row["City/Town"]),
            row["ZIP Code"][:5],
            street(row["adr_ln_1"]),
            street(row["adr_ln_2"]),
        )
        require(
            address == ("NE", "RUSHVILLE", "69360", "307 CONRAD ST", "")
            and not row["ln_2_sprs"].strip()
            and row["adrs_id"].strip()
            and row["org_pac_id"].strip()
            and row["pri_spec"] == "MENTAL HEALTH COUNSELOR",
            "Suppressed or unexpected DAC location",
        )
        (blue,) = [
            r
            for r in raw["locations"]
            if r["npi"] == group
            and r["organization"] == practice
            and (
                r["address"]["state"],
                street(r["address"]["city"]),
                r["address"]["zip"],
                street(r["address"]["address"]),
                street(r["address"]["address_2"]),
            )
            == address
        ]
        require(
            blue["row"] == 440
            and raw["npi"] == npi
            and raw["business"] == practice + " PC"
            and raw["business"] == "WESTERN NEBRASKA BEHAVIORAL HEALTH PC",
            "Wrong practice",
        )
        for gid, index in proof["same_subgroups_zero_based"]:
            (peer,) = [p for p in raw["peers"][str(gid)] if p["subgroup"] == index]
            require(
                peer["person"]
                and peer["billing"]
                and peer["legal"].upper() == raw["business"]
                and peer["tin_type"] == "ein",
                "Wrong raw subgroup",
            )
        require(
            {r["code"] for r in target["holds"]} == {"90791", "90832"},
            "Missing office lead",
        )
        for r in target["holds"]:
            require(
                (
                    target["state"],
                    r["city"],
                    r["postal"],
                    street(r["street"]),
                    street(r["suite"]),
                )
                == address
                and r["business"] == raw["business"]
                and r["gid"] == 760
                and r["bill_ok"]
                and r["person_ok"]
                and r["county"] == "31161"
                and [r["code"], 760, ["11", "10"], [], f"{r['cents'] / 100:.2f}"]
                in proof["raw_terms"],
                "Changed office terms",
            )
        result = {
            "inputs": inputs,
            "dac": row,
            "independent_practice": blue,
            "terms": proof["raw_terms"],
            "holds": target["holds"],
            "credit": 0,
            "scope": "One dated clinician and practice location. PC suffix difference explicitly retained. Additional group location and unrelated co-located organization. No 2027 rate, individual plan price, utilization, or service capability asserted.",
        }
        out = Path(tempfile.mkdtemp(prefix="rushville-dac-", dir=base)) / "match.json"
        out.write_text(json.dumps(result, indent=2) + "\n")
        print(out, hashfile(out))


def rushville_plans():
    """No admission. Bind continuing medical designs only to a prior product schedule."""
    import hashlib
    import sqlite3
    from compression import zstd
    from contextlib import closing

    from scripts.marketplace_ne_plans import INPUTS, RAW, puf

    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with (
        reservation(500_000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "100MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        base = root / "reports/national-coordination/integration"
        dac = base / "rushville-dac-3db3b92q/match.json"
        pin = "a285a5f2074b336961927ede97ab129201ba42744ef94b9131db55c412128a92"
        match = json.loads(checked(dac, pin).read_bytes())
        sources = {str(dac): pin}
        for k in ("plan-attributes", "network", "service-area"):
            f = RAW / (k + "-puf.zip")
            checked(f, INPUTS[f])
            sources[str(f)] = INPUTS[f]
        (net,) = puf("network", issuer="13484")
        (area,) = puf("service-area", issuer="13484")
        require(
            net["NetworkName"] == "Premier"
            and area["CoverEntireState"] == "Yes"
            and not any(area[k] for k in ("County", "PartialCounty", "ZipCodes")),
            "Area drift",
        )
        plans = [
            r
            for r in puf("plan-attributes", issuer="13484")
            if r["PlanId"].endswith("-01")
        ]
        ids = {r["StandardComponentId"] for r in plans}
        require(len(ids) == len(plans) == 17, "Plan collision")
        f = RAW / "plan-ce4321371c255ac9"
        sources[str(f)] = (
            "d2aee40372c651dcf0b22db2f456e004b9364f00a1e0e47d08b9bdd4fbbe1ed8"
        )
        marketed = json.loads(checked(f, sources[str(f)]).read_bytes())
        info = manifest()["regional_reviews"]["NE"]
        folder = Path(info["folder"])
        sources[str(folder / "evidence.json")] = info["sha256"]
        meta = json.loads(
            checked(folder / "evidence.json", info["sha256"]).read_bytes()
        )
        sha = meta["sha256"]
        require(
            sha == "3dc17a52fd44287a12796648f6811aeee9986d83f02f5207c3704fca411f9718"
            and meta["network"] == "88e717897fad15b4059b",
            "Panel drift",
        )
        directory = Path(meta["directory"])
        sources[str(directory / "evidence.json")] = meta["directory_hash"]
        hdr = json.loads(
            checked(directory / "evidence.json", meta["directory_hash"]).read_bytes()
        )
        require(str(hdr["year"]) == "2027" and hdr["tier"] == "PREFERRED", "Tier drift")
        for table in ("catalog", "addresses", "memberships"):
            file = table + ".parquet"
            f = (folder if table == "catalog" else directory) / file
            sources[str(f)] = (meta if table == "catalog" else hdr)["files"][file]
            d.read_parquet(str(checked(f, sources[str(f)]))).create_view(table)
        (site,) = d.execute(
            "select state,city,postal,street,suite,accepting,as_of::varchar,plan_set,shard from addresses where npi=?",
            [match["dac"]["NPI"]],
        ).fetchall()
        require(
            site[:7]
            == (
                "NE",
                "RUSHVILLE",
                "69360",
                "307 Conrad St",
                "",
                "accepting",
                "2026-12-11",
            ),
            "Site changed",
        )
        membership = d.execute(
            "select plan_id from memberships where plan_set=?", [site[7]]
        ).fetchall()
        require(
            len(membership) == 17 and {p[0] for p in membership} == ids,
            "Unproven membership",
        )
        idx = meta["index"]
        f = root / "archive/blobs" / idx[:2] / (idx + ".json.zst")
        require(f.stat().st_size < 1_000_000, "Index cap")
        with zstd.open(f) as stream:
            blob = stream.read(5_000_001)
        require(hashlib.sha256(blob).hexdigest() == idx, "TOC changed")
        sources[str(f) + " decoded"] = idx
        toc = json.loads(blob)["reporting_structure"]
        snapshot = root / "staging/national-coverage/review-2x9q203f/inventory.sqlite"
        county = "31161"
        links = []
        rows = []
        with closing(
            sqlite3.connect(snapshot.as_uri() + "?mode=ro&immutable=1", uri=True)
        ) as db:
            db.execute("pragma temp_store=memory")
            db.execute("pragma cache_size=-4000")

            def query(sql, args):
                require(
                    all(
                        "SCAN " not in x[-1]
                        for x in db.execute("explain query plan " + sql, args)
                    ),
                    "Unindexed lookup",
                )
                return db.execute(sql, args).fetchall()

            require(
                not query(
                    "select network from market_conflict where network=?",
                    (meta["network"],),
                ),
                "Market conflict",
            )
            for r in plans:
                pid = r["StandardComponentId"]
                title = r["PlanMarketingName"]
                require(
                    r["PlanId"] == pid + "-01"
                    and r["HIOSProductId"] == pid[:10]
                    and r["NetworkId"] == net["NetworkId"]
                    and r["ServiceAreaId"] == area["ServiceAreaId"]
                    and r["QHPNonQHPTypeId"] == "Both"
                    and r["PlanType"] == "EPO"
                    and r["ChildOnlyOffering"] == "Allows Adult and Child-Only"
                    and r["PlanId"] in r["URLForSummaryofBenefitsCoverage"],
                    "Eligibility drift",
                )
                require(
                    d.execute(
                        "select name,network from catalog where plan_id=? and county=?",
                        [pid, county],
                    ).fetchall()
                    == [(title, meta["network"])],
                    "Panel mismatch",
                )
                (carrier,) = [x for x in marketed if x["plan_id"] == pid]
                require(
                    carrier["marketing_name"] == title
                    and carrier["plan_id_type"] == "HIOS-PLAN-ID"
                    and carrier["network"] == [{"network_tier": "PREFERRED"}]
                    and carrier["years"] in ([2027], [2026, 2027]),
                    "Issuer mismatch",
                )
                prior = 2026 in carrier["years"]
                require(
                    r["IsNewPlan"] == ("Existing" if prior else "New"), "Prior mismatch"
                )
                (route,) = [
                    (i, j)
                    for i, s in enumerate(toc)
                    for j, item in enumerate(s["reporting_plans"])
                    if item["plan_id"] == pid[:10]
                    and item["plan_name"] == "Ambetter NE " + title
                    and item["plan_market_type"] == "individual"
                    and item["plan_id_type"] == "hios"
                ]
                require(
                    [x["location"] for x in toc[route[0]]["in_network_files"]]
                    == [meta["url"]],
                    "Ambiguous product route",
                )
                key = (pid, county)
                require(
                    query(
                        "select network,name,canonical_plan,current_services from current_basket where state='NE' and plan=? and county=?",
                        key,
                    )
                    == [(meta["network"], "Premier", pid, 0)],
                    "Current listing changed",
                )
                require(
                    query(
                        "select basis from routes join source using(url) where plan=? and url=? and sha=? order by basis",
                        (pid, meta["url"], sha),
                    )
                    == [("index product",), ("network-name match",)],
                    "Wrong source",
                )
                alt = query(
                    "select network,code from alternative_review where state='NE' and plan=? and county=?",
                    key,
                )
                require(not alt, "Revisit overlapping alternatives")
                links.append(
                    {
                        "plan": pid,
                        "county": county,
                        "title": title,
                        "base": r["PlanId"],
                        "network": meta["network"],
                        "area": r["ServiceAreaId"],
                        "cms_network": r["NetworkId"],
                        "eligibility": r["ChildOnlyOffering"],
                        "market": r["QHPNonQHPTypeId"],
                        "metal": r["MetalLevel"],
                        "sbc": r["URLForSummaryofBenefitsCoverage"],
                        "type": r["PlanType"],
                        "tier": "PREFERRED",
                        "years": carrier["years"],
                        "toc_product": pid[:10],
                        "toc_structure_position": route,
                        "existing_alternative": alt,
                        "status": "historical product only"
                        if prior
                        else "hold new 2027 plan",
                    }
                )
                if prior:
                    for h in match["holds"]:
                        rows.append(
                            {
                                "plan": pid,
                                "county": county,
                                "network": meta["network"],
                                "source_sha": sha,
                                "code": h["code"],
                                "cents": h["cents"],
                                "places": h["places"],
                                "provider_group": h["gid"],
                                "rate_group": h["rid"],
                                "role": h["role"],
                                "credit": 0,
                            }
                        )
        require(
            len(rows) == len({(a["plan"], a["code"]) for a in rows}) == 32,
            "Unanticipated duplicate",
        )
        result = {
            "checkpoint": str(snapshot),
            "inputs": sources,
            "plans": links,
            "historical_products": rows,
            "network": net,
            "area": area,
            "site": site,
            "provider_shard_sha": hdr["sources"][
                "https://api.centene.com/ambetter/reference/"
                + site[8].removesuffix(".gz")
            ],
            "url": meta["url"],
            "as_of": "2026-12-02",
            "credit": 0,
            "limits": "Whole Nebraska service area in 2027, no partial ZIP list. 2027 individual -01 medical plans only. On and off market product identifier is not a variant-specific rate route. 2026 ID continuity does not prove equivalent designs, county availability, service delivery or 2027 rates. Sentinel expiration. No inferred site exclusivity, member liability or ancillary coverage.",
        }
        out = (
            Path(tempfile.mkdtemp(prefix="rushville-plans-", dir=base))
            / "supplement.json"
        )
        out.write_text(json.dumps(result, indent=2) + "\n")
        print(out, hashfile(out))
