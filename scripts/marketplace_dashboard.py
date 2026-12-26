"""Generate a private offline index from one finished national inventory checkpoint."""

import hashlib
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

from scripts.marketplace_coordination import BASE
from scripts.marketplace_discovery import DEST
from scripts.marketplace_premium_libraries import LIMITED, SUPPLEMENTS, packages
from scripts.national import STATES
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def sentara_lookup(db):
    """Attach one checked formulary to the exact issuer roster only."""
    from scripts.marketplace_va_sentara import LOG

    version = db.execute(
        "select version from imported where name='va_sentara'"
    ).fetchone()
    if not version:
        return None
    require(version == (LOG,), "Unrecognized Virginia formulary version")
    (audit_text,) = db.execute("select detail from sentara_audit").fetchone()
    require(
        hashlib.sha256(audit_text.encode()).hexdigest()
        == "0567e1c1f0816017347668991fe725b5c1bc23406850b0fa4b601dd95b1ee009",
        "Sentara plan or exclusion drift",
    )
    audit = json.loads(audit_text)
    rows = db.execute("""select rxnorm,drug_name,drug_tier,prior_authorization,step_therapy,quantity_limit
                      from sentara_drug order by rxnorm""").fetchall()
    require(
        hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()
        == "a8a69bcce31beaeac9afa7a445c0847f17a3e6d3083ed44ad17a179fc68aaa92",
        "Sentara tier or restriction drift",
    )
    roster = dict(
        db.execute(
            "select plan,count(distinct county) from official_supply where state='VA' and plan like '20507VA%' group by plan"
        )
    )
    require(
        roster == dict.fromkeys(audit["plan_ids"], 133)
        and len(rows) * len(roster) == audit["accepted_plan_drugs"],
        "Sentara plans not matched to county listings",
    )
    return {
        "plans": audit["plan_ids"],
        "drugs": sorted(rows, key=lambda item: item[1].casefold()),
        "held": sorted(audit["conflicts"]),
        "date": audit["retrieved"][:10],
        "source": audit["url"],
        "sha": audit["sha256"],
    }


def county_lookup(db, markets):
    """Compact offline index, keeping availability and evidence at listing grain."""
    names = {
        st: {}
        if st == "WA"
        else json.loads(Path(f"site/us/data/{st}.json").read_bytes())
        for st in markets
    }
    rmhp = {}
    if db.execute("select 1 from sqlite_master where name='co_rmhp_design'").fetchone():
        rmhp = {
            plan: json.loads(raw)
            for plan, raw in db.execute("select plan,terms from co_rmhp_design")
        }
        require(
            len(rmhp) == 38 and sum(len(x["counties"]) for x in rmhp.values()) == 608,
            "Incomplete RMHP review",
        )
        from scripts.marketplace_co_rmhp_rx import load as colorado_rx

        for pid, proof in colorado_rx(db).items():
            rmhp[pid]["rx"] = proof
    seen = set()
    designs = {}
    counties = {}
    for (
        st,
        county,
        pid,
        carrier,
        title,
        metal,
        scope,
        status,
        n,
        d,
        direct,
        negotiated,
        choice,
        area,
        oldest,
        newest,
        directory,
    ) in db.execute(
        """with evidence as (
            select state,county,plan,min(snapshot) oldest,max(snapshot) newest,max(directory_date) directory
            from (select state,county,plan,snapshot,directory_date from product_unit
                  union all select state,county,plan,snapshot,directory_date from verified_unit)
            group by state,county,plan
          )
          select b.state,b.county,canonical_plan,carrier,s.name,s.metal,
          case when s.plan is not null then b.prior end,s.zip_status,
          current_services,denominator,direct,direct_negotiated,three_negotiated_floor,
          b.area,coalesce(min(base_oldest,e.oldest),base_oldest,e.oldest),
          coalesce(max(base_newest,e.newest),base_newest,e.newest),e.directory
          from current_basket b left join official_supply s using(state,county,plan)
          left join evidence e using(state,county,plan)
          order by b.state,b.county,carrier,canonical_plan"""
    ):
        if pid in rmhp:
            r = rmhp[pid]
            require(
                st == "CO"
                and county in r["counties"]
                and r["contract"] == pid + "-01"
                and len(r["source_sha"]) == 64,
                "RMHP scope changed",
            )
            title, metal = r["name"], r["metal"]
            seen.add((pid, county))
        key = (pid, carrier, title, metal, scope, status)
        i = designs.setdefault(key, len(designs))
        name = names[st].get(county, [county])[0]
        entry = counties.setdefault(st, {}).setdefault(county, [name, []])
        entry[1].append(
            [i, n, d, direct, negotiated, choice, area, oldest, newest, directory]
        )
    for st, market in markets.items():
        rows = [r for _, group in counties.get(st, {}).values() for r in group]
        require(
            len(rows) == market["total"]
            and sum(r[1] > 0 for r in rows) == market["priced"],
            "County lookup mismatch",
        )
    require(
        len(seen) == sum(len(x["counties"]) for x in rmhp.values()),
        "Missing RMHP county",
    )
    benefits = {pid: {"rmhp": row} for pid, row in rmhp.items()}
    for plan, payload in db.execute(
        "select plan,terms from official_benefit where plan like '36239KY%' or plan like '88380VA%' or plan like '95185VA053%'"
    ):
        detail = json.loads(payload)
        require(
            plan == detail["plan"] and len(detail["source_sha"]) == 64,
            "Invalid benefit identity",
        )
        b = detail["benefits"]
        kaiser = plan.startswith("95185VA053")
        if kaiser:
            require(
                detail["contract"] == plan + "-01"
                and b["referral"]
                and b["cost_basis"]
                and b["drug_limitations"]
                and all(
                    b["services"][key]["in_network"]
                    and b["services"][key]["limitations"]
                    for key in ("primary", "specialist", "inpatient_facility")
                ),
                "Missing Kaiser SBC conditions",
            )
        benefits[plan] = {
            "deductible": b["deductible_cents"],
            "limit": b["oop_cents"],
            "drug": b["separate_drug_deductible_cents"],
            "before": None if kaiser else b["before_deductible"],
            "kaiser": {
                "referral": b["referral"],
                "costBasis": b["cost_basis"],
                "drugLimits": b["drug_limitations"],
                "scope": detail["scope"],
            }
            if kaiser
            else None,
            "contract": detail["contract"],
            "services": {
                k: b["services"][
                    "inpatient_facility" if kaiser and k == "hospital" else k
                ]
                for k in ("primary", "specialist", "hospital")
            },
        }
    return {"counties": counties, "plans": list(designs), "benefits": benefits}


def export_plan_benefits(out, data):
    """Keep issuer terms separate from coverage metrics and preliminary rates."""
    import duckdb

    designs = {
        pid: value["rmhp"] for pid, value in data["benefits"].items() if "rmhp" in value
    }
    if not designs:
        return {}
    expected = {
        (data["plans"][i][0], county)
        for county, (_, rows) in data["counties"]["CO"].items()
        for i, *_ in rows
        if data["plans"][i][0].startswith("97879CO")
    }
    records = []
    for pid, terms in designs.items():
        ded = terms["deductibles"]
        require(
            len(ded) == (2 if pid.startswith("97879CO035") else 1)
            and all(
                len(pair) == 2 and all(type(n) is int and n >= 0 for n in pair)
                for pair in [*ded, terms["limit"]]
            )
            and terms["contract"] == pid + "-01"
            and terms["source"] == f"https://www.uhc.com/ifp/sbc.{pid}-01.en.2027.pdf"
            and all(terms["services"][service] for service in ("primary", "specialist"))
            and terms["scope"],
            "Invalid RMHP terms",
        )
        for county in terms["counties"]:
            records.append(
                (
                    pid,
                    county,
                    terms["contract"],
                    terms["name"],
                    terms["metal"],
                    terms["network"],
                    ded[0] if len(ded) == 2 else None,
                    ded[-1],
                    terms["limit"],
                    terms["drug"],
                    terms["services"]["primary"],
                    terms["services"]["specialist"],
                    terms["scope"],
                    terms["source"],
                    terms["source_sha"],
                    terms["cms_control_sha"],
                    *[
                        terms.get("rx", {}).get(k)
                        for k in (
                            "tiers",
                            "drug_deductible_cents",
                            "exempt_tiers",
                            "supply",
                            "specialty",
                            "prior_authorization",
                            "outside_network",
                        )
                    ],
                )
            )
    require(
        len(records) == len(expected) > 0
        and {(p, c) for p, c, *_ in records} == expected,
        "RMHP county mismatch",
    )
    file = out / "CO" / "plan_benefits.parquet"
    with duckdb.connect(
        config={"threads": 1, "max_temp_directory_size": "0GB"}
    ) as writer:
        writer.execute(
            """create temp table designs as select
            'CO' as state, 2027 as year, unnest(?::varchar[]) plan_id,unnest(?::varchar[]) county,
            unnest(?::varchar[]) contract,unnest(?::varchar[]) plan_name,unnest(?::varchar[]) metal,
            unnest(?::varchar[]) network,unnest(?::bigint[][]) designated_deductible_cents,
            unnest(?::bigint[][]) network_deductible_cents,unnest(?::bigint[][]) oop_limit_cents,
            unnest(?::varchar[]) separate_drug_terms,unnest(?::varchar[]) primary_care,
            unnest(?::varchar[]) specialist,unnest(?::varchar[]) scope,
            'Office costs apply after any required deductible unless stated otherwise. No out-of-network coverage for these visits.' office_conditions,
            unnest(?::varchar[]) source_url,unnest(?::varchar[]) source_sha,unnest(?::varchar[]) cms_control_sha,
            unnest(?::varchar[][]) drug_tier_terms,unnest(?::bigint[][]) drug_deductible_cents,
            unnest(?::int[][]) drug_exempt_tiers,unnest(?::varchar[]) drug_supply,
            unnest(?::varchar[]) specialty_drugs,unnest(?::varchar[]) drug_prior_authorization,
            unnest(?::varchar[]) drug_outside_network""",
            [list(c) for c in zip(*records, strict=True)],
        )
        require(
            writer.execute("""select count(*)=count(distinct(plan_id,county)) and bool_and(
                regexp_full_match(county,'08[0-9]{3}') and regexp_full_match(plan_id,'97879CO[0-9]{7}')
                and regexp_full_match(source_sha,'[a-f0-9]{64}') and regexp_full_match(cms_control_sha,'[a-f0-9]{64}'))
                from designs""").fetchone()
            == (True,),
            "Invalid benefit export",
        )
        writer.execute(
            "copy (from designs order by plan_id,county) to ? (format parquet,compression zstd)",
            [str(file)],
        )
    return {"CO": hashfile(file)}


def export_formulary(out, data, state="VA"):
    """Export the dashboard cohort with ambiguous keys marked separately."""
    import duckdb

    if not data:
        return {}
    rows = [(*row, "listed") for row in data["drugs"]]
    rows.extend(
        (
            rx,
            None,
            None,
            None,
            None,
            None,
            "conflicting tiers" if state == "VA" else "conflicting quantity limits",
        )
        for rx in data["held"]
    )
    rows.extend(
        (rx, None, None, None, None, None, "medical benefit excluded")
        for rx in data.get("medical", [])
    )
    file = out / state / "formulary.parquet"
    with duckdb.connect(
        config={"threads": 1, "max_temp_directory_size": "0GB"}
    ) as writer:
        writer.execute(
            """create temporary table drugs as select
                unnest(?::varchar[]) rxnorm_id, unnest(?::varchar[]) drug_name,
                unnest(?::varchar[]) drug_tier, unnest(?::boolean[]) prior_authorization,
                unnest(?::boolean[]) step_therapy, unnest(?::boolean[]) quantity_limit,
                unnest(?::varchar[]) status""",
            [list(c) for c in zip(*rows, strict=True)],
        )
        require(
            writer.execute("""select count(*)=count(distinct rxnorm_id) and
                bool_and(regexp_full_match(rxnorm_id,'[1-9][0-9]*') and
                  (status in ('conflicting tiers','conflicting quantity limits','medical benefit excluded') or
                   (drug_name is not null and drug_tier is not null and
                    prior_authorization is not null and step_therapy is not null
                    and quantity_limit is not null))) from drugs""").fetchone()
            == (True,)
            and len(set(data["plans"])) == len(data["plans"]) > 0,
            "Ambiguous formulary export",
        )
        writer.execute(
            """copy (select ?::varchar as state, 2027 as year, plan_id, drugs.*,
                        ?::date as retrieved, ?::varchar as source, ?::varchar as source_sha
                      from (select unnest(?::varchar[]) plan_id) cross join drugs
                      order by plan_id, lower(drug_name), rxnorm_id)
                      to ? (format parquet, compression zstd)""",
            [
                state,
                data["date"],
                data["source"],
                data["sha"],
                data["plans"],
                str(file),
            ],
        )
    return {state: hashfile(file)}


def export_coverage(out, data):
    """Export the exact browser cohort, one private Parquet per state."""
    import duckdb

    from benefitpredict.dataset import _WA_FIPS

    columns = {
        "state": "varchar",
        "year": "integer",
        "county": "varchar",
        "county_name": "varchar",
        "plan_id": "varchar",
        "carrier": "varchar",
        "plan_name": "varchar",
        "metal": "varchar",
        "availability_evidence": "varchar",
        "zip_status": "varchar",
        "priced_services": "integer",
        "basket_size": "integer",
        "direct_services": "integer",
        "direct_negotiated": "integer",
        "three_biller_floor": "integer",
        "area": "varchar",
        "oldest_known_snapshot": "date",
        "newest_known_snapshot": "date",
        "latest_practice_directory": "date",
        "market_hold": "varchar",
        "market_index_sha": "varchar",
    }
    select = ", ".join(f"unnest(?::{kind}[]) as {key}" for key, kind in columns.items())
    result = {}
    with duckdb.connect(
        config={"threads": 1, "max_temp_directory_size": "0GB"}
    ) as writer:
        for state, locations in data["counties"].items():
            entries = []
            for county, (name, group) in locations.items():
                fips = _WA_FIPS[county] if state == "WA" else county
                for i, *metrics in group:
                    entries.append(
                        (state, 2027, fips, name, *data["plans"][i], *metrics,
                         *data.get("marketHolds",{}).get(data["plans"][i][0],(None,None)))
                    )
            file = data_directory(out / state) / "coverage.parquet"
            writer.execute(
                "create or replace temp table listings as select " + select,
                [list(c) for c in zip(*entries, strict=True)],
            )
            require(
                writer.execute("""select count(distinct (county,plan_id))=count(*) and
             bool_and(coalesce(regexp_full_match(county,'[0-9]{5}') and priced_services between 0 and basket_size
             and direct_services between 0 and priced_services and direct_negotiated between 0 and direct_services
             and coalesce(three_biller_floor,0) between 0 and priced_services,false)) from listings""").fetchone()
                == (True,),
                "Invalid coverage projection",
            )
            writer.execute(
                "copy (from listings order by county,plan_id) to ? (format parquet,compression zstd)",
                [str(file)],
            )
            result[state] = hashfile(file)
    return result


def build(prices):
    with (
        reservation(500_000_000) as root,
        sqlite3.connect(f"file:{DEST}/inventory.sqlite?mode=ro", uri=True) as db,
    ):
        db.execute("pragma temp_store=memory")
        stamp, inputs = db.execute(
            "select at,inputs from coverage_history order by at desc limit 1"
        ).fetchone()
        sources = json.loads(inputs)
        require(
            sources == dict(db.execute("select name,version from imported")),
            "Refresh incomplete",
        )
        score = json.loads((BASE / "integration/scorecard.json").read_bytes())
        progress = json.loads((DEST / "progress.json").read_bytes())
        require(
            stamp == progress["generated_at"]
            and score["current_basket"] == progress["current_basket"],
            "Wrong checkpoint",
        )
        out = Path(
            tempfile.mkdtemp(
                prefix="comparison-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        markets = {
            k: {
                "name": v,
                "plans": 0,
                "total": 0,
                "priced": 0,
                "direct": 0,
                "target": 0,
                "schedule": 0,
                "links": [],
            }
            for k, v in STATES.items()
        }
        require(len(markets) == 51, "Expected US plus DC")
        for (
            st,
            n,
            total,
            priced,
            direct,
            target,
        ) in db.execute("""select state,count(distinct canonical_plan),count(*),sum(current_services>0),sum(direct>0),sum(current_services*5>=denominator*4)
            from current_basket group by state"""):
            markets[st].update(
                plans=n, total=total, priced=priced, direct=direct, target=target
            )

        def add(folder, state, digest, label):
            m = folder / "manifest.json"
            require(hashfile(m) == digest, "Changed manifest")
            web = folder / "index.html"
            require(
                hashfile(web) == json.loads(m.read_bytes())["web"], "Changed preview"
            )
            markets[state]["links"].append([label, os.path.relpath(web, out)])

        for folder in json.loads(sources["premium_libraries"]):
            for child, st, n, digest in packages(Path(folder)):
                add(child, st, digest, "Compare premiums")
                markets[st]["schedule"] += n
        for folder in json.loads(sources.get("limited_libraries", "[]")):
            digest = hashfile(Path(folder) / "manifest.json")
            st, n, scope = LIMITED[digest]
            add(
                Path(folder),
                st,
                digest,
                "Preliminary rates · review only"
                if scope == "preliminary"
                else "Compare · " + scope,
            )
        for folder in json.loads(sources.get("supplements", "[]")):
            path = Path(folder)
            digest = hashfile(path / "manifest.json")
            state, n, kind = SUPPLEMENTS[digest]
            add(
                path,
                state,
                digest,
                "Age 21 benchmark only"
                if kind == "benchmark"
                else "Age 21 Gold minima · inferred plan"
                if kind == "minimum"
                else "Greensburg hospital cash charges · 2026"
                if kind == "cash" and state == "LA"
                else "Houston hospital cash charges · 2026"
                if kind == "cash"
                else f"Compare household premiums · {n:,} listings",
            )
        if sources.get("nd_office"):
            from scripts.marketplace_nd_office import MANIFEST

            add(
                Path(sources["nd_office"]),
                "ND",
                MANIFEST,
                "Inferred office rates · Preferred Blue PPO",
            )
        amounts = json.loads((prices / "manifest.json").read_bytes())
        web = prices / "index.html"
        require(
            hashfile(web) == amounts["sha256"]
            and hashfile(Path(sources["participation"]) / "manifest.json")
            == amounts["source_sha"],
            "Price browser changed",
        )
        require(
            sum(m["schedule"] for m in markets.values())
            == score["metrics"]["library_schedule"]["total"]
            and sum(m["total"] for m in markets.values())
            == score["current_basket"][0]["listings"],
            "Coverage discrepancy",
        )
        from scripts.marketplace_maine_hphc_choice import SHA as maine_proof
        from scripts.marketplace_maine_hphc_choice import review as maine_documents

        data = {
            "observations": score.get("observations"),
            "markets": markets,
            "maineDocuments": maine_documents(),
            "maineZero": [json.loads(r[0]) for r in db.execute("select payload from maine_zero order by variant")] if score.get("maine_zero") else [],
            "sentara": sentara_lookup(db),
            **county_lookup(db, markets),
            "at": score["as_of"],
            "price": os.path.relpath(web, out),
            "schedules": score["metrics"]["library_schedule"]["total"],
            "all": score["current_basket"][0],
            "areas": score["current_basket"][1:],
            "levels": score["listing_evidence"],
            "retrieval": score["sources"][0],
            "cloud": score["aws_usd"],
        }
        from scripts.marketplace_service_index import export_services

        data["illinoisRx"] = None
        if score.get("illinois_rx"):
            from scripts.marketplace_il_uhc_formulary import compact

            payload = compact(db)
            (stored,) = db.execute("select payload from illinois_formulary").fetchone()
            require(
                json.loads(stored) == json.loads(json.dumps(payload)),
                "Illinois formulary drift",
            )
            data["illinoisRx"] = payload
        holds={}
        if score.get("rate_review",{}).get("market_conflicts"):
            for plan,pin in db.execute("""select distinct plan_id,index_sha from rate_overlap_hold join market_conflict using(network)"""):
                holds[plan]=("The only matching rate file is labeled for group coverage. Individual plan prices remain unverified.",pin)
        for table,reason in [
            ("la_market_hold","The rate index lists this plan only under group coverage. Individual plans sharing the file cannot confirm this plan’s rates."),
            ("variant_market_hold","The individual rate link applies to an off-exchange variant. The index lists the marketplace variant under group coverage."),
            ("variant_only_hold","The rate link covers another plan variant. Prices for the standard marketplace variant remain unverified."),
        ]:
            if db.execute("select 1 from sqlite_master where name=?",(table,)).fetchone():
                for plan,pin in db.execute(f"select plan,index_sha from {table}"):
                    require(plan not in holds and len(pin)==64,"Market hold mismatch")
                    holds[plan]=(reason,pin)
        data["marketHolds"]=holds
        coverage = export_coverage(out, data)
        design_files = {}
        if score.get("acnext_rules"):
            from scripts.marketplace_acnext_rules import compact as tier_designs

            rules = tier_designs(db)
            require(
                {k: v for k, v in rules.items() if k != "plans"}
                == score["acnext_rules"],
                "Pharmacy design drift",
            )
            if score.get("hcsc_rules"):
                from scripts.marketplace_hcsc_rules import compact as hcsc

                extra = hcsc(db)
                require(
                    extra["summary"] == score["hcsc_rules"]["summary"],
                    "HCSC design drift",
                )
                require(
                    not rules["plans"].keys() & extra["plans"].keys(),
                    "Overlapping designs",
                )
                rules["plans"].update(extra["plans"])
            data["tierDesigns"] = rules["plans"]
            for state in sorted({pid[5:7] for pid in rules["plans"]}):
                family = extra if state in {"TX", "OK", "MT"} else rules
                path = out / state / "tier-designs.json"
                path.write_text(
                    json.dumps(
                        {
                            "plans": {
                                pid: r
                                for pid, r in rules["plans"].items()
                                if pid[5:7] == state
                            },
                            "scope": family["scope"],
                            "channels": family.get("channels", []),
                        },
                        sort_keys=True,
                    )
                )
                design_files[state] = hashfile(path)
        if score.get("maine_zero"):
            require({r["variant"]:r["sha256"] for r in data["maineZero"]} == score["maine_zero"]["documents"], "Maine variant drift")
        category_files = {}
        if score.get("pharmacy_categories"):
            from scripts.marketplace_categories import compact as categories

            cards = categories(db)
            require(cards["summary"] == score["pharmacy_categories"] == progress["pharmacy_categories"], "Category summary drift")
            require({json.loads(raw)["variant"]: json.loads(raw) for (raw,) in db.execute("select payload from pharmacy_categories")} == {r["variant"]: r for r in cards["plans"].values()}, "Category evidence drift")
            data["issuerCategories"] = cards["plans"]
            for state in cards["summary"]["by_state"]:
                path = out / state / "issuer-categories.json"
                path.write_text(json.dumps({"scope": cards["scope"],"plans": {p:r for p,r in cards["plans"].items() if p[5:7]==state}},sort_keys=True))
                category_files[state] = hashfile(path)
        pharmacy_files = {}
        data["retail"] = {}
        if score.get("optum_retail"):
            from scripts.marketplace_uhc_pharmacy import by_market
            from scripts.marketplace_uhc_pharmacy import load as optum

            require(optum(db) == score["optum_retail"], "Optum directory drift")
            data["retail"].update(by_market(db))
        if score.get("georgia_retail"):
            from scripts.marketplace_ga_retail import load as retail

            sites, report = retail(db)
            require(report == score["georgia_retail"], "Georgia pharmacy review drift")
            require("GA" not in data["retail"], "Overlapping Georgia directories")
            data["retail"]["GA"] = {"sites": sites, "report": report}
        for state, records in data["retail"].items():
            pharmacy_path = out / state / "retail.json"
            pharmacy_path.parent.mkdir(exist_ok=True)
            pharmacy_path.write_text(json.dumps(records, sort_keys=True))
            pharmacy_files[state] = hashfile(pharmacy_path)
        service_index = export_services(db, out, data)
        from scripts.marketplace_ambetter_distance import build as ambetter_panels
        from scripts.marketplace_ambetter_distance import merge_state
        from scripts.marketplace_in_distance import build as indiana_distances
        from scripts.marketplace_nd_distance import build as dakota_distances
        from scripts.marketplace_nh_distance import build as new_hampshire
        from scripts.marketplace_wellpoint_distance import build as wellpoint

        panels = ambetter_panels(inventory=db)
        distance_states = {}
        data["distance"] = {}
        service_index["zip_distance"] = {}
        for state, builder, count, query in [
            (
                "IN",
                indiana_distances,
                1742,
                "select county,plan,code from verified_unit where state='IN' and plan like '17575IN%' and basis='fee schedule'",
            ),
            (
                "ND",
                dakota_distances,
                564,
                "select county,plan,code from product_unit where state='ND' and plan like '37160ND241%' and basis='negotiated'",
            ),
            ("NH", lambda: new_hampshire(inventory=db), 1800, None),
            ("TX", lambda: wellpoint("TX"), 51135, None),
            ("FL", lambda: wellpoint("FL"), 31616, None),
        ]:
            distances = builder()
            supported = {
                (county, pid, code)
                for county, item in distances["counties"].items()
                for pid, codes in item["plans"].items()
                for code in codes
            }
            require(len(supported) == count, "Distance count mismatch")
            if state == "NH":
                require(len(distances["counties"]) == 7, "NH counties changed")
            elif query is None:
                issuer = {"FL": "44228", "TX": "47501"}[state]
                cohort = set(
                    db.execute(
                        """select county,plan,code from verified_unit where state=? and plan like ?
                    and basis='fee schedule' and billing_class='professional'
                    and sha=? and snapshot=? and directory_date=?""",
                        (
                            state,
                            issuer + state + "%",
                            distances["source_sha"],
                            distances["snapshot"],
                            distances["directory_date"],
                        ),
                    )
                )
                require(supported <= cohort, "Unsupported Wellpoint distance")
            else:
                require(supported == set(db.execute(query)), "Distance cohort mismatch")
            if state == "TX":
                from scripts.marketplace_bcbstx_distance import merge

                distances = merge(distances, inventory=db)
                require(distances["counts"]["units"] == 54734, "TX distance drift")
            if state in panels:
                distances = merge_state(state, distances, panels.pop(state))
            distance_states[state] = distances
        distance_states.update(panels)
        service_index["zip_reference_counts"] = {}
        for state, distances in sorted(distance_states.items()):
            service_index["zip_reference_counts"][state] = {
                "listings": sum(
                    len(area["plans"]) for area in distances["counties"].values()
                ),
                "units": sum(
                    len(service_map)
                    for area in distances["counties"].values()
                    for service_map in area["plans"].values()
                ),
            }
            path = out / state / "zip-distance.json"
            path.write_text(json.dumps(distances, separators=(",", ":")))
            # Keep individual plan maps in the library export. Share equal maps in the page.
            for item in distances["counties"].values():
                plans = item["plans"]
                common = next(iter(plans.values()))
                if all(codes == common for codes in plans.values()):
                    item["planIds"] = list(item.pop("plans"))
                    item["common"] = common
            data["distance"][state] = distances["counties"]
            service_index["zip_distance"][state] = hashfile(path)
        page = out / "index.html"
        page.write_text(
            Path(__file__)
            .with_suffix(".html")
            .read_text()
            .replace("COVERAGE_DATA", json.dumps(data).replace("<", r"\u003c"))
        )
        (out / "manifest.json").write_text(
            json.dumps(
                {
                    "private": True,
                    "coverage": coverage,
                    "retail": pharmacy_files,
                    "tier_designs": design_files,
                    "issuer_categories": category_files,
                    "service_index": service_index,
                    "maine_document_proof": maine_proof,
                    "plan_benefits": export_plan_benefits(out, data),
                    "formulary": export_formulary(out, data["sentara"])
                    | export_formulary(out, data["illinoisRx"], "IL"),
                    "checkpoint": stamp,
                    "inputs": sources,
                    "web": hashfile(page),
                },
                indent=2,
            )
        )
        print(page)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
