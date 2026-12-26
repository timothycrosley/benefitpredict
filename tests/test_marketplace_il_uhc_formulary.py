import json
import sqlite3

import pytest

from scripts import marketplace_il_uhc_formulary as il

IDS = ["42529IL0070012", "42529IL0080001"]


def drug(rx="104", tier="PREFERRED-BRAND"):
    return {
        "rxnorm_id": rx,
        "drug_name": "Example 10 mg tablet",
        "plans": [
            {
                "plan_id": pid,
                "plan_id_type": "HIOS-PLAN-ID",
                "years": [2027],
                "drug_tier": tier,
                "prior_authorization": False,
                "step_therapy": True,
                "quantity_limit": False,
            }
            for pid in IDS
        ],
    }


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("plan_id_type", "HIOS-PRODUCT-ID"),
        ("plan_id", IDS[0] + "-04"),
        ("plan_id", "42529IL0070000"),
        ("years", [2026]),
        ("years", [2027.0]),
        ("years", [2026, 2027]),
        ("drug_tier", ""),
        ("drug_tier", "TIER_UNKNOWN"),
        ("step_therapy", None),
        ("prior_authorization", 1),
        ("quantity_limit", "true"),
    ],
)
def test_scope(key, value):
    row = drug()
    row["plans"][0][key] = value
    with pytest.raises(ValueError, match="Invalid HIOS"):
        il.filter_rows([row], IDS)


@pytest.mark.parametrize("rx", ["", None, "01234", "0", "1e3", 123])
def test_invalid_rx(rx):
    with pytest.raises(ValueError, match="RxNorm"):
        il.filter_rows([drug(rx)], IDS)


def test_incomplete_or_duplicate():
    with pytest.raises(ValueError, match="duplicate"):
        il.filter_rows([drug(), drug()], IDS)
    row = drug()
    row["plans"].pop()
    with pytest.raises(ValueError, match="Incomplete"):
        il.filter_rows([row], IDS)
    with pytest.raises(ValueError, match="name"):
        il.filter_rows([dict(drug(), drug_name=" ")], IDS)


def test_conflict_isolation():
    one = drug("1")
    one["plans"].append(dict(one["plans"][0], quantity_limit=True))
    two = drug("2")
    two["plans"][0]["drug_tier"] = "PREFERRED-GENERIC"
    drugs, audit = il.filter_rows([one, two, drug("3", il.MEDICAL), drug("4")], IDS)
    assert set(drugs) == {"4"}
    assert set(audit["conflicts"]) == {"1", "2"}
    assert audit["medical"] == ["3"]


def test_compact(monkeypatch):
    drugs, audit = il.filter_rows(
        [drug("3"), drug("1", "ZERO-COST-SHARE-PREVENTIVE")], IDS
    )
    audit.update(
        plans=IDS, year=2027, date=None, source=il.SOURCE, sha=il.SHA, scope=il.SCOPE
    )
    monkeypatch.setattr(il, "formulary", lambda db: (drugs, audit))
    out = il.compact(None)
    assert out["drugs"][0] == (
        "1",
        "Example 10 mg tablet",
        "ZERO-COST-SHARE-PREVENTIVE",
        False,
        True,
        False,
    )
    assert out["date"] is None and out["plans"] == IDS


def test_official_eligibility(monkeypatch):
    db = sqlite3.connect(":memory:")
    db.execute(
        "create table official_supply(state,county,plan,name,metal,sha,submission)"
    )
    db.execute("create table preliminary_plan(state,issuer,plan,detail)")
    rows = []
    for i in range(18):
        pid = f"42529IL007{i:04}"
        info = {
            "hios_id": pid,
            "issuer": "42529",
            "product": pid[:10],
            "state": "IL",
            "year": "2027",
            "exchange": "Both",
            "published": "Yes",
            "validation": "Issuer Validated",
            "network": "ILN011",
            "service_area": "ILS011",
            "effective": "2027-01-01",
            "expiration": "2027-12-31",
            "name": "Name",
            "metal": "Silver",
        }
        db.execute(
            "insert into preliminary_plan values('IL','42529',?,?)",
            (pid, json.dumps(info)),
        )
        rows.extend(
            (f"17{j:03}", pid, "Name", "Silver", "proof", "submission")
            for j in range(31)
        )
    db.executemany("insert into official_supply values('IL',?,?,?,?,?,?)", rows)
    with pytest.raises(ValueError, match="supply drift"):
        il.plans(db)
    from scripts.marketplace_oscar_ga_hold import signature

    monkeypatch.setattr(il, "SUPPLY", signature(rows))
    assert len(il.plans(db)) == 18
    db.execute("update preliminary_plan set detail=json_set(detail,'$.name','other')")
    with pytest.raises(ValueError, match="name or metal"):
        il.plans(db)
    db.execute("update preliminary_plan set detail=json_set(detail,'$.published','No')")
    with pytest.raises(ValueError, match="eligibility"):
        il.plans(db)
    db.close()
