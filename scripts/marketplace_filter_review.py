"""Keep observed contracts separate from eligible private comparisons."""

import json

from scripts.marketplace_admission_alternatives import review as inpatient
from scripts.marketplace_alternative_queue import bind as alternatives
from scripts.marketplace_az018_review import review as arizona
from scripts.marketplace_tx_taxonomy_hold import review as texas
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

CAMPUS = (
    ROOT / "reports/national-coordination/integration/az-ks-main-be7y9azf/review.json"
)
CAMPUS_PIN = "f4c62ed3caba2a458743949a853e55ed51babc5259e6f9f58e1f989fcb72e284"


def bind(db):
    require(hashfile(CAMPUS) == CAMPUS_PIN, "Hospital provenance")
    check = json.loads(CAMPUS.read_bytes())
    admission = inpatient(db)
    require(check["review"] == admission["sha"], "Unmatched enrollment")
    for st, s in check["sites"].items():
        require(
            s["main_singleton_acute"]
            and s["2025_maternity_screen"]
            and db.execute(
                "select distinct npi,ccn,group_id from admission_alternatives where state=?",
                (st,),
            ).fetchall()
            == [(s["npi"], s["ccn"], s["provider_group"])],
            "Enrollment mismatch",
        )
    az = arizona(db)
    tx = texas(db)
    db.execute("drop view if exists reviewed_product_unit")
    db.execute("""create view reviewed_product_unit as
      select p.state,p.county,p.plan,p.network,p.code,p.basis,p.sha,
      coalesce(h.remaining_links,p.price_links) price_links,p.snapshot,p.directory_date
      from product_unit p left join tx_taxonomy_hold h
      on p.state=h.state and p.county=h.county and p.plan=h.plan and p.network=h.network
        and p.code=h.code and p.sha=h.sha and p.basis='negotiated'
      where coalesce(h.remaining_links,p.price_links)>0""")
    return {
        "historical_alternatives": alternatives(db),
        "campus_pin": CAMPUS_PIN,
        "admission_alternatives": admission,
        "oscar_az": az,
        "tx_holds": tx,
        "verified_gains": 0,
        "private": True,
        "publication_ready": False,
    }


def refresh(db, supported):
    """Clear obsolete private projections even when the input panel version changes."""
    db.execute("savepoint filter_review")
    try:
        db.execute("drop view if exists reviewed_product_unit")
        for name in (
            "alternative_review",
            "admission_alternatives",
            "az018_review",
            "tx_taxonomy_hold",
        ):
            db.execute(f"drop table if exists {name}")
        result = bind(db) if supported else None
    except BaseException:
        db.execute("rollback to filter_review")
        db.execute("release filter_review")
        raise
    db.execute("release filter_review")
    return result
