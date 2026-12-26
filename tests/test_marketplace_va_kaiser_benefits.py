import json

import pytest

from scripts import marketplace_va_kaiser_benefits as kp
from scripts import marketplace_va_remaining as va
from tests.test_marketplace_il_areas import ledger


def test_conditional_visit_amounts():
    terms = "First 3 visits: $55 / visit deductible does not apply. Additional visits: 35% coinsurance."
    kp.check_office(terms, "55", "35 Coinsurance after deductible")
    with pytest.raises(ValueError):
        kp.check_office(terms, "55", "Not Applicable")
    with pytest.raises(ValueError):
        kp.check_office(terms, "50", "35 Coinsurance after deductible")


def test_resume_with_issuer_design_and_no_premium():
    db = ledger()
    db.execute("create table official_resource(plan,kind,label,url,status)")
    pid, c = "95185VA0530014", "51013"
    r = {
        "carrier": "Kaiser",
        "name": "Gold",
        "metal": "Gold",
        "filing": "F",
        "issuer_source": {"url": "https://example.org", "sha256": "abc"},
        "preliminary_sha": "def",
    }
    pairs = {(pid, c): r}
    va.merge(db, pairs, {c: 1})
    kp.merge(
        db,
        {
            pid: {
                "plan": pid,
                "counties": [c],
                "contract": pid + "-01",
                "source": "https://example.org",
                "name": "Gold",
            }
        },
        "VA",
        "va_kaiser_benefits",
        "test",
    )
    va.merge(db, pairs, {c: 1})
    assert db.execute(
        "select standard_benefits,premium_ready from official_supply"
    ).fetchone() == (1, 0)
    db.execute(
        "update official_benefit set terms=?",
        (json.dumps({"plan": "wrong", "name": "Gold"}),),
    )
    with pytest.raises(ValueError):
        va.merge(db, pairs, {c: 1})
