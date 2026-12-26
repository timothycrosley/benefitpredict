import pytest

from scripts.marketplace_office_history import terms

SCOPE = ("panel", "98940", "a", "b", "11")


def record(price, places, mods, group=1):
    return {
        "status": "active",
        "scope": list(SCOPE),
        "group": group,
        "type": "CPT",
        "version": "2022",
        "arrangement": "ffs",
        "item": 3,
        "rate": 2,
        "price": 0,
        "terms": {
            "negotiated_type": "negotiated",
            "service_code": places,
            "billing_code_modifier": mods,
            "billing_class": "professional",
            "setting": "outpatient",
            "expiration_date": "12/31/9999",
            "negotiated_rate": price,
        },
        "rate_extensions": [],
    }


def test_mixed_conditions():
    rows = [
        record("100.00", ["11", "22"], []),
        record("120.00", ["22"], []),
        record("92.00", ["11"], ["AT"]),
        record("95.00", ["11"], ["AT"], 2),
    ]
    assert [v["cents"] for v in terms(rows, SCOPE, 1, ())] == [10000]
    assert [v["cents"] for v in terms(rows, SCOPE, 1, ("AT",))] == [9200]
    assert [v["cents"] for v in terms(rows, SCOPE, 2, ("AT",))] == [9500]
    rows.append(record("98.00", ["11"], []))
    assert [v["cents"] for v in terms(rows, SCOPE, 1, ())] == [10000, 9800]
    assert rows[0]["terms"]["billing_code_modifier"] == []


@pytest.mark.parametrize("mods", [None, "AT", [None], ["a"], ["AT", ""]])
def test_invalid_modifiers(mods):
    with pytest.raises(ValueError):
        terms([record("100.00", ["11"], mods)], SCOPE, 1, ())


def test_never_upgrade_unknown_raw_type():
    w = record("100", ["11"], [])
    w["status"] = "unusable_amount"
    with pytest.raises(ValueError):
        terms([w], SCOPE, 1, ())
