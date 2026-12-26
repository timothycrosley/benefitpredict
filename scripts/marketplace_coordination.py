"""Shared private backlog and deduplicated national integration scorecard."""

import json
from datetime import UTC, datetime

from scripts.marketplace_discovery import DEST, REVIEW
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

SHARED = ROOT / "reports/national-coordination"
BASE = DEST if REVIEW else SHARED


def save(name, obj):
    folder = data_directory(BASE / "integration")
    tmp = folder / (name + ".tmp")
    tmp.write_text(
        json.dumps(dict(as_of=datetime.now(UTC).isoformat(), **obj), indent=2)
    )
    tmp.replace(folder / (name + ".json"))


def save_progress(db, directory, result):
    """Only replace the completed report after scorecard validation succeeds."""
    running = result.get("running")
    target = directory / (
        "progress.running.json" if running else "progress.pending.json"
    )
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, indent=2))
    tmp.replace(target)
    if not running:
        publish_local(db, result)
        target.replace(directory / "progress.json")
        # A running report may remain from a previous batch. Replace it only
        # after both the history row and the completed file are durable.
        running_path = directory / "progress.running.json"
        if running_path.is_file():
            status = running_path.with_suffix(".tmp")
            status.write_text(
                json.dumps({"running": False, "generated_at": result["generated_at"]})
            )
            status.replace(running_path)


def validate_report(db, progress):
    """Prevent standalone or partial refreshes from replaying stale coverage."""
    require(
        not progress.get("running") and progress.get("current_basket"),
        "Incomplete progress",
    )
    basket = progress["current_basket"][0]
    expanded = progress["expanded"]
    current = db.execute("""select count(*),sum(current_services>0),sum(current_services-services),
        sum(direct),sum(direct_negotiated),sum(inferred_product) from current_basket""").fetchone()
    require(
        current
        == tuple(
            basket[k]
            for k in (
                "listings",
                "priced",
                "additional_units",
                "direct_services",
                "direct_negotiated",
                "product_services",
            )
        ),
        "Stale basket report",
    )
    require(
        basket["priced"] <= expanded["any_price_offerings"] <= basket["listings"]
        and expanded["any_price_plans"] <= expanded["plans"]
        and progress["any_price_including_inferred"]
        == {k: expanded["any_price_" + k] for k in ("plans", "offerings")},
        "Any-price cohort mismatch",
    )
    if "any_price_adjustment" in expanded:
        from scripts.marketplace_any_scope import apply

        checked = apply(db, dict(expanded))
        require(checked == expanded, "Stale any-price scope")
    elif db.execute(
        "select 1 from sqlite_master where name='rate_overlap_hold'"
    ).fetchone():
        raise ValueError("Missing rate hold adjustments")
    if db.execute(
        "select 1 from sqlite_master where name='coverage_history'"
    ).fetchone():
        latest = db.execute(
            "select at,inputs from coverage_history order by at desc limit 1"
        ).fetchone()
        if latest:
            require(progress["generated_at"] >= latest[0], "Older coverage report")
            if latest[0] == progress["generated_at"]:
                require(
                    json.loads(latest[1])
                    == dict(db.execute("select name,version from imported")),
                    "Checkpoint inputs changed",
                )


def credit(db):
    # Retain the first accepted owner. Repeated submissions add proof, never gain.
    db.execute("""insert or ignore into credited select metric,unit,'discovery' from current_units
             join contribution using(metric,unit) where team='discovery'""")
    db.execute(
        "insert or ignore into credited select metric,unit,'integration' from current_units"
    )


def milestones(db, progress, counts):
    """Append completed checkpoints. Rereading the same report is idempotent."""
    basket = progress["current_basket"][0]
    expanded = progress["expanded"]
    require(
        basket["listings"] == counts["2027_listing"]["total"] == expanded["offerings"]
        and basket["plans"] == expanded["plans"]
        and basket["priced"]
        + progress["remaining_after_admissions"][0]["without_any_basket_service"]
        == basket["listings"],
        "Scorecard cohorts disagree",
    )
    fields = {
        "listings": basket["listings"],
        "plans": basket["plans"],
        "any_price": expanded["any_price_offerings"],
        "basket_priced": basket["priced"],
        "direct_negotiated": basket["direct_negotiated"],
        "direct_services": basket["direct_services"],
        "inferred_products": basket["product_services"],
        "at_least_80_pct": basket["target"],
        "proxy_pct": basket["national_proxy_points"],
        "benefit_links": counts.get("official_benefit_link", {}).get("total", 0),
        "library_schedules": counts.get("library_schedule", {}).get("total", 0),
        "age_schedules": counts.get("official_age_schedule", {}).get("total", 0),
        "attempts": progress["active_sources"][0]["attempted"],
        "aws_usd": progress["aws_usd"],
    }
    if "any_price_adjustment" in expanded:
        adjustment = expanded["any_price_adjustment"]
        fields.update(
            any_price_unfiltered=expanded["any_price_unfiltered"]["offerings"],
            exgn_held=adjustment["held_exgn"]["offerings"],
            rate_overlap_held=adjustment["held_other"]["offerings"],
            new_reviewed=adjustment["new_reviewed"]["offerings"],
        )
    stamp = progress["generated_at"]
    db.execute(
        "create table if not exists coverage_history(at real primary key,metrics text,inputs text) without rowid"
    )
    db.execute(
        "insert or ignore into coverage_history values(?,?,?)",
        (
            stamp,
            json.dumps(fields, sort_keys=True),
            json.dumps(
                dict(db.execute("select name,version from imported")), sort_keys=True
            ),
        ),
    )
    prior = db.execute(
        "select at,metrics from coverage_history where at<? order by at desc limit 1",
        (stamp,),
    ).fetchone()
    stored = db.execute(
        "select metrics from coverage_history where at=?", (stamp,)
    ).fetchone()
    require(
        json.loads(stored[0]) == fields, "Checkpoint metrics changed at same timestamp"
    )
    db.commit()
    if not prior:
        return {"current": fields}
    before = json.loads(prior[1])
    delta = {
        k: round(value - before[k], 5) for k, value in fields.items() if k in before
    }
    return {
        "current": fields,
        "since_utc": datetime.fromtimestamp(prior[0], UTC).isoformat(),
        "elapsed_seconds": round(stamp - prior[0], 2),
        "net_change": delta,
    }


def receipts(db, ledger):
    """Index discovery reports for coordination without crediting claimed gains."""
    import hashlib

    from scripts.marketplace_discovery import clean

    db.execute("""create table if not exists discovery_receipt(
        digest primary key, topic, owner, reported, status, payload) without rowid""")
    db.execute("""create table if not exists discovery_endpoint(
        digest,url,primary key(digest,url)) without rowid""")
    incomplete = 0
    if ledger.is_file():
        with ledger.open("rb") as stream:
            for line in stream:
                if not line.endswith(b"\n"):
                    incomplete += 1
                    break
                try:
                    item = json.loads(line)
                    topic = str(item["id"])
                    when = datetime.fromisoformat(item["at"])
                    if when.tzinfo is None:
                        raise ValueError("Missing timezone")
                    urls = item.get("urls", [])
                    if not isinstance(urls, list):
                        raise TypeError("Invalid list")
                    safe = sorted(
                        {clean(url) for url in urls if isinstance(url, str)} - {""}
                    )
                except TypeError, ValueError, KeyError:
                    incomplete += 1
                    continue
                # Keep only coordination fields. The discovery ledger owns raw details.
                digest = hashlib.sha256(line.rstrip()).hexdigest()
                db.execute(
                    "insert or ignore into discovery_receipt values(?,?,?,?,?,?)",
                    (
                        digest,
                        topic,
                        str(item.get("owner", "discovery")),
                        when.timestamp(),
                        str(item.get("status", "review")),
                        json.dumps(safe),
                    ),
                )
                db.executemany(
                    "insert or ignore into discovery_endpoint values(?,?)",
                    [(digest, url) for url in safe],
                )
    events, topics = db.execute(
        "select count(*),count(distinct topic) from discovery_receipt"
    ).fetchone()
    endpoints = db.execute(
        "select count(distinct url) from discovery_endpoint"
    ).fetchone()[0]
    return {
        "events": events,
        "topics": topics,
        "reported_endpoints": endpoints,
        "incomplete": incomplete,
    }


def publish_local(db, progress):
    validate_report(db, progress)
    # Discovery owns its claims. Never copy self-reported counts into accepted totals.
    db.execute(
        """create table if not exists contribution(metric,unit,team,proof,primary key(metric,unit,team,proof)) without rowid"""
    )
    db.execute(
        """create table if not exists credited(metric,unit,team,primary key(metric,unit)) without rowid"""
    )
    db.execute("drop table if exists temp.current_units")
    db.execute(
        "create temp table current_units(metric,unit,primary key(metric,unit)) without rowid"
    )
    for key, sql in [
        ("identity_correction", "select plan||'/'||county from identity_change"),
        ("2027_listing", "select plan||'/'||county from offering"),
        (
            "official_benefit_link",
            "select plan||'/'||county from official_supply where standard_benefits",
        ),
        (
            "official_age_schedule",
            "select plan||'/'||county from official_supply where premium_ready",
        ),
        (
            "direct_negotiated",
            "select plan||'/'||county||'/'||code from verified_unit where basis='negotiated'",
        ),
        (
            "direct_fee",
            "select plan||'/'||county||'/'||code from verified_unit where basis='fee schedule'",
        ),
        ("product_inferred", "select plan||'/'||county||'/'||code from product_unit"),
        (
            "admission_inferred",
            "select plan||'/'||county||'/'||code from hospital_unit where basket",
        ),
        (
            "any_corroborated_service",
            "select plan||'/'||county||'/'||code from verified_unit union select plan||'/'||county||'/'||code from product_unit",
        ),
    ]:
        db.execute(
            "insert or ignore into current_units select ?,* from (" + sql + ")", (key,)
        )
    if db.execute(
        "select 1 from sqlite_master where name='preliminary_area'"
    ).fetchone():
        for metric, where in [
            ("preliminary_county", "1"),
            ("preliminary_schedule", "scheduled"),
        ]:
            db.execute(
                "insert or ignore into current_units select ?,plan||'/'||county from preliminary_area where "
                + where,
                (metric,),
            )
    if db.execute("select 1 from sqlite_master where name='plan_document'").fetchone():
        db.execute(
            "insert or ignore into current_units select 'document_binding',variant from plan_document"
        )
    db.execute(
        """insert or ignore into current_units select 'supplemental_inferred',s.plan||'/'||s.county from official_supply s join current_basket using(state,plan,county) where current_services>0 and network is not null"""
    )
    if db.execute("select 1 from sqlite_master where name='cdphp_review'").fetchone():
        db.execute(
            "insert into current_units select 'excluded_county',plan||'/'||county from cdphp_review where status='outside contract'"
        )
    if db.execute(
        "select 1 from sqlite_master where name='nj_hospital_evidence'"
    ).fetchone():
        db.execute("""insert or ignore into current_units select 'held_admission_review',
        hios_id||'/'||county||'/'||code from nj_hospital_evidence""")
        db.execute("""insert or ignore into contribution select 'held_admission_review',
        hios_id||'/'||county||'/'||code,'discovery',sha from nj_hospital_evidence""")
    if db.execute(
        "select 1 from sqlite_master where name='premium_library'"
    ).fetchone():
        db.execute(
            """insert or ignore into current_units select 'library_schedule',plan||'/'||county from premium_library"""
        )
        db.execute("""insert or ignore into contribution select 'library_schedule',plan||'/'||county,'discovery',manifest
            from premium_library where (state='PA' and substr(plan,1,5) in ('16481','33709','79962')) or (state='NJ' and substr(plan,1,5) in ('91762','91661','37777'))""")
        # Correct the earlier blanket PA attribution. Preserve the previous proofs for audit.
        db.execute("""update credited set team='integration' where metric='library_schedule'
          and team='discovery' and unit in (select plan||'/'||county from premium_library
          where state='PA' and substr(plan,1,5) not in ('16481','33709','79962'))""")
    if db.execute("select 1 from sqlite_master where name='library_design'").fetchone():
        db.execute("""insert or ignore into current_units select 'standard_design',plan||'/'||county
            from library_design join premium_library using(state,plan,manifest)""")
        for field in ("sbc", "formulary", "directory"):
            db.execute(
                f"insert or ignore into current_units select ?,variant from library_design where {field} is not null",
                (field + "_reference",),
            )
    if db.execute(
        "select 1 from sqlite_master where name='limited_library'"
    ).fetchone():
        db.execute(
            """insert or ignore into current_units select case when scope='preliminary' then 'preliminary_library' else 'limited_schedule' end,plan||'/'||county from limited_library"""
        )
    if db.execute(
        "select 1 from sqlite_master where name='county_exclusion'"
    ).fetchone():
        db.execute(
            "insert or ignore into current_units select 'excluded_county',plan||'/'||county from county_exclusion"
        )
    if db.execute(
        "select 1 from sqlite_master where name='family_schedule'"
    ).fetchone():
        db.execute(
            "insert or ignore into current_units select 'household_schedule',plan||'/'||county from family_schedule"
        )
        db.execute(
            "insert or ignore into contribution select 'household_schedule',plan||'/'||county,'discovery',manifest from family_schedule where state='VT'"
        )
        db.execute(
            "insert or ignore into current_units select 'hospital_cash_line',npi||'/'||asof||'/'||code||'/'||modifier||'/'||revenue||'/'||cdm from cash_charge"
        )
    if db.execute("select 1 from sqlite_master where name='age_anchor'").fetchone():
        db.execute(
            "insert or ignore into current_units select 'age21_'||kind,plan||'/'||county from age_anchor"
        )
    if progress.get("maine_zero"):
        db.execute("insert into current_units select 'maine_zero_document',variant from maine_zero")
        require(len(progress["maine_zero"]["documents"])==12 and progress["maine_zero"]["county_credits"]==0,"Maine geography hold")
    if progress.get("pharmacy_categories"):
        db.execute("insert into current_units select 'issuer_categories',variant from pharmacy_categories")
        require(db.execute("select count(*) from pharmacy_categories").fetchone()[0]==progress["pharmacy_categories"]["plans"],"Issuer category mismatch")
    if progress.get("hcsc_rules"):
        db.execute("insert into current_units select 'tier_design',variant from pharmacy_design")
        db.execute("insert or ignore into contribution select 'tier_design',variant,'discovery',? from pharmacy_design where issuer_group='acnext'",(progress["acnext_rules"]["member_pin"],))
        require(db.execute("select count(*) from pharmacy_design").fetchone()[0]==742,"Tier design mismatch")
    if progress.get("illinois_rx"):
        db.execute("""insert into current_units
             select 'illinois_undated_formulary',p.value||'/'||json_extract(d.value,'$[0]')
             from illinois_formulary a,json_each(a.payload,'$.plans') p,json_each(a.payload,'$.drugs') d
             join (select distinct canonical_plan from current_basket where state='IL') o on p.value=o.canonical_plan""")
        require(
            db.execute(
                "select count(*) from current_units where metric='illinois_undated_formulary'"
            ).fetchone()[0]
            == progress["illinois_rx"]["plan_drugs"],
            "Illinois plan-drug scope",
        )
    if db.execute("select 1 from sqlite_master where name='sentara_audit'").fetchone():
        db.execute("""insert or ignore into current_units
            select 'sentara_formulary',pid||'/'||rxnorm from sentara_drug cross join
            (select distinct plan pid from offering where state='VA' and plan like '20507VA%'
             intersect select value from sentara_audit a,json_each(a.detail,'$.plan_ids'))""")
    if db.execute("select 1 from sqlite_master where name='co_rmhp_design'").fetchone():
        db.execute("""insert or ignore into current_units select 'co_consumer_design',o.plan||'/'||county
                      from offering o join co_rmhp_design using(plan) where state='CO'""")
    credit(db)
    db.commit()
    counts = {}
    for metric, team, n in db.execute(
        "select metric,team,count(*) from current_units join credited using(metric,unit) group by metric,team"
    ):
        entry = counts.setdefault(
            metric, {"integration": 0, "discovery": 0, "total": 0}
        )
        entry[team] += n
        entry["total"] += n
    handoffs = receipts(db, SHARED / "discovery/handoffs.jsonl")
    from scripts.marketplace_portal_review import apply as review_portals

    with db:
        portals = review_portals(db)
        from scripts.marketplace_ambetter_ranges import apply as review_ranges

        held_sites = review_ranges(db)
    save(
        "scorecard",
        {
            "scope": "Current private candidate. Integration includes preexisting baseline. Metrics overlap. Each unit credited once per metric. Discovery handoffs require independent validation.",
            "metrics": counts,
            "milestone": milestones(db, progress, counts),
            "identity_corrections": progress.get("identity_corrections"),
            "definitions": {
                "any_price": "Includes inferred evidence. Excludes unresolved inpatient-only schedules and unreplaced overlapping rate evidence.",
                "any_price_unfiltered": "Earlier count before inpatient and overlapping rate holds. New reviewed admissions can fall outside this count.",
                "2027_listing": "Distinct plan and county in the private candidate. Includes independently corroborated issuer service areas. Confirm eligibility for a specific ZIP.",
                "official_age_schedule": "Complete supplemental age schedules only. Excludes the frozen catalog.",
                "official_benefit_link": "Supplemental county listings with a linked standard benefit design.",
                "held_admission_review": "Deduplicated NJ institutional evidence held outside priced coverage. No transfer from local IDs.",
                "preliminary_library": "Unconfirmed browser schedules for comparison and reconciliation only. Excluded from verified totals.",
                "limited_schedule": "Distinct plan and county pairs requiring a ZIP, ZIP prefix or with standard premiums only. Excludes complete county schedules.",
                "library_schedule": "Complete verified 51-band private Python and browser schedules including tobacco settings. Overlaps official_age_schedule.",
                "maine_zero_document": "2027 Harvard Pilgrim Maine AI/AN zero cost-sharing variant document only. No availability or eligibility claim.",
                "issuer_categories": "Standard variant linked to issuer drug categories. No drug, tier count or price credit.",
                "tier_design": "Verified 2027 pharmacy tier families for standard variants. No drug-level coverage or pricing credit.",
                "standard_design": "Federal standard -01 design with validated benefits and limits per plan-county. Can overlap other benefit metrics.",
                "sbc_reference": "Standard variants with an SBC URL. References do not establish live availability.",
                "directory_reference": "Standard variants with a directory URL. No participation inferred.",
                "co_consumer_design": "Existing Colorado listings with linked, individually reviewed consumer benefit summaries. Can overlap federal designs.",
                "illinois_undated_formulary": "Distinct Illinois 2027 parent plan and RxNorm pairs in an undated issuer file. No variant, active benefit or pharmacy price claim.",
                "sentara_formulary": "Current Virginia Sentara plan and RxNorm pairs with an unambiguous tier. Restrictions remain separate. No pharmacy price implied.",
                "formulary_reference": "Standard variants with a formulary URL. No drug coverage inferred.",
                "age21_benchmark": "Official single-age benchmark only.",
                "age21_minimum": "Official age-21 minimum with inferred plan identity, not a full schedule.",
                "household_schedule": "Four household tiers per plan and county, separate from age schedules.",
                "hospital_cash_line": "Dated facility cash charge by NPI, code, modifier, revenue code and local charge code. Excluded from insurance metrics.",
                "document_binding": "Variant-specific document associations in plan_document. Conditional designs retain their eligibility rules.",
                "any_corroborated_service": "Union of direct and product-inferred plan, county and service keys. Does not establish patient cost.",
                "supplemental_inferred": "Additional geographic listings with a local basket service through an inferred route.",
            },
            "unsupported_format_review": portals,
            "held_clinician_sites": held_sites,
            "rate_review": progress.get("rate_review"),
            "illinois_rx": progress.get("illinois_rx"),
            "georgia_retail": progress.get("georgia_retail"),
            "directory_review": progress.get("directory_review"),
            "uhc_rx_comparison": progress.get("uhc_rx_comparison"),
            "acnext_rules": progress.get("acnext_rules"),
            "hcsc_rules": progress.get("hcsc_rules"),
            "observations": progress.get("observations"),
            "filter_review": progress.get("filter_review"),
            "maine_zero": progress.get("maine_zero"),
            "pharmacy_categories": progress.get("pharmacy_categories"),
            "optum_retail": progress.get("optum_retail"),
            "medical_exposure": progress.get("medical_exposure"),
            "admissions_pending_review": progress.get(
                "admissions_pending_biller_review"
            ),
            "listing_evidence": dict(
                zip(
                    (
                        "direct_negotiated",
                        "direct_fee_only",
                        "other_basket_evidence",
                        "no_basket_price",
                    ),
                    db.execute("""select sum(direct_negotiated>0),sum(direct>0 and direct_negotiated=0),
                    sum(current_services>0 and direct=0),sum(current_services=0)
                    from current_basket""").fetchone(),
                )
            ),
            "failures": progress.get("failures"),
            "sources": progress.get("active_sources"),
            "preliminary_only": progress.get("preliminary_only"),
            "change_since_frozen_basket": {
                "listings": counts["2027_listing"]["total"] - 124887,
                "plans": progress["expanded"]["plans"] - 5384,
                "markets": progress["expanded"]["markets"] - 43,
            },
            "inpatient_reviews": progress.get("inpatient_reviews"),
            "unresolved": progress.get("unresolved"),
            "current_basket": progress.get("current_basket"),
            "expanded": progress.get("expanded"),
            "remaining": progress.get("remaining_after_admissions"),
            "history": progress.get("history"),
            "library_by_market": [
                list(row)
                for row in db.execute(
                    "select state,count(distinct plan),count(*) from premium_library group by state order by state"
                )
            ]
            if db.execute(
                "select 1 from sqlite_master where name='premium_library'"
            ).fetchone()
            else [],
            "last_batch": {
                k: progress.get(k)
                for k in ("tasks_per_second", "completed_attempts", "elapsed")
            },
            "discovery_receipts": handoffs,
            "aws_usd": progress["aws_usd"],
            "evidence_contributions": [
                list(r)
                for r in db.execute(
                    "select team,metric,count(distinct unit) from contribution join current_units using(metric,unit) group by team,metric"
                )
            ],
        },
    )
    save(
        "backlog",
        {
            "owners": {
                "integration": [
                    "DC CareFirst and Kaiser evidence, CT approvals, RI identity",
                    "NY household schedules, VT household tiers, MD partial ZIPs",
                    "FL 68398 inpatient billing and WI Quartz review",
                    "NM",
                    "MA",
                    "CT",
                    "MN",
                    "UHC hospital geography and TX outpatient",
                    "HCSC TX",
                    "IL HCSC continuity and Oscar and Celtic participation",
                    "UHC legal biller, service-specific location and inpatient terms",
                    "VA whole counties and area benchmark reconciliation",
                    "ND office participation and GA Oscar network scope",
                    "Additional clinician locations and OK CommunityCare verification",
                    "Florida Blue",
                    "Anthem rate panels",
                    "inventory, readers and validation",
                    "ME contract geography and HPHC eligibility",
                    "Centene clinician shards and PA NJ NV MI AR LA product linkage",
                    "KY SBC variants and PA Perry age schedules",
                ],
                "discovery": [
                    "IL VA KY ME source leads",
                    "NV BBSP",
                    "OH MedMutual",
                    "GA network scope",
                    "See discovery/backlog.json for current assignments",
                ],
            },
            "filing_gaps": progress["unlisted_markets"],
            "network_priorities": progress["next_actions"],
            "handoff": "Use discovery/ for immutable source URL and retrieval date, source digest, row keys, evidence path, limitations and failed attempts. Send path to integration.",
            "resource_limits": "SSD reservation with 400GB floor. Short locks. Coordinate bulk transfers and AWS centrally.",
        },
    )


if __name__ == "__main__":
    import sqlite3

    from scripts.marketplace_discovery import DEST
    from scripts.marketplace_resume import checkpoint

    with reservation(250000000), sqlite3.connect(DEST / "inventory.sqlite") as db:
        db.execute("pragma temp_store=memory")
        progress, _ = checkpoint(db, DEST)
        publish_local(db, progress)
