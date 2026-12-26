import pytest

from scripts.marketplace_ambetter_ranges import contains, valid, verify_raw


def test_face_parity_and_offset():
    row = {"RFROMHN": "499", "RTOHN": "317", "PARITYR": "O", "OFFSETR": "N"}
    assert contains(row, "R", 415)
    assert not contains(row, "R", 416)
    assert not contains(row, "R", 501)
    for attr in ({"OFFSETR": "Y"}, {"PARITYR": "E"}, {"RTOHN": "310"}, {"RFROMHN": ""}):
        with pytest.raises(ValueError):
            contains(row | attr, "R", 415)


def test_term_scope():
    term = {
        "billing_code_type": "CPT",
        "billing_code": "90791",
        "service_codes": "11",
        "negotiated_rate": 110.25,
        "billing_class": "professional",
        "setting": "outpatient",
        "multiplicity": 1,
        "negotiation_arrangement": "ffs",
        "negotiated_type": "negotiated",
        "tin_type": "ein",
        "expiration_date": "12/31/9999",
        "modifiers": "",
    }
    assert valid(term, "mental")
    assert not valid(term, "primary")
    for attr in (
        {"setting": "both"},
        {"negotiated_rate": 0},
        {"negotiated_type": "fee schedule"},
        {"service_codes": "02,11"},
        {"multiplicity": 2},
        {"tin_type": "npi"},
    ):
        assert not valid(term | attr, "mental")


def test_reject_raw_condition():
    panel = {"sha256": "source", "url": "retained"}
    price = {
        "service_code": ["11"],
        "setting": "outpatient",
        "billing_class": "professional",
        "expiration_date": "12/31/9999",
        "negotiated_rate": "10.50",
        "negotiated_type": "negotiated",
    }
    item = {
        "prices": [price],
        "price_fields": [sorted(price)],
        "arrangement": "ffs",
        "conditions": [False],
        "rate_fields": ["negotiated_prices", "provider_references"],
    }
    row = {"raw": [item], "single_bill": True, "group": 5, "labels": ["Exchange KY"]}
    source = panel | {"proof": {"32": row}, "header": {"last_updated_on": "2026-12-02"}}
    t = price | {
        "provider_group_id": 5,
        "labels": ["Exchange KY"],
        "negotiated_rate": 10.50,
    }
    assert verify_raw(source, panel, 32, t) == row
    item["conditions"] = [True]
    with pytest.raises(ValueError):
        verify_raw(source, panel, 32, t)


def test_rerun_counts_plan_code_once_and_distinguishes_new_ids(monkeypatch):
    import sqlite3

    from scripts import marketplace_ambetter_ranges as ranges

    db = sqlite3.connect(":memory:")
    db.executescript("""
       create table current_basket(state,plan,county,current_services,denominator);
       insert into current_basket values('GA','stable','13247',0,256),('GA','new','13247',2,256);
    """)
    rate = {
        "billing_code": "99397",
        "setting": "outpatient",
        "service_codes": "11",
        "billing_class": "professional",
        "negotiated_type": "negotiated",
        "expiration_date": "12/31/9999",
        "provider_group_id": 10,
        "rate_group_id": 2,
    }
    row = {
        "site": {"state": "GA", "npi": "1234"},
        "term": rate,
        "same_id": ["stable"],
        "new_id_hold": ["new"],
        "county": "13247",
        "panel": "Premier",
        "primary_index": 5,
        "pac": "a",
        "organization": 1,
        "role": "primary",
        "age_scope": "65+ only",
        "service_review": "age_check",
        "snapshot": "2026-12-02",
        "sha": "hash",
    }
    monkeypatch.setattr(
        ranges,
        "load",
        lambda *_: {
            "input": ranges.PIN,
            "hold": "test",
            "credit": 0,
            "rows": [
                row,
                row | {"primary_index": 6, "site": {"state": "GA", "npi": "5555"}},
            ],
        },
    )
    result = ranges.apply(db)
    assert result == ranges.apply(db)
    assert result["held"]["same_id"]["basket_units"] == 1
    assert result["held"]["new_id_hold"]["already_priced"] == 1
    assert db.execute(
        "select count(*),sum(credit) from held_site_review where age_scope='65+ only'"
    ).fetchone() == (4, 0)
