import io
import json

import pytest

from scripts.marketplace_uhc_outpatient import count_settings


def test_held_inpatient_and_unstated_terms_remain_separate():
    inpatient = {
        "billing_class": "institutional",
        "setting": "inpatient",
        "negotiated_type": "negotiated",
    }
    outpatient = {**inpatient, "setting": "outpatient"}
    unknown = {"billing_class": "professional", "negotiated_type": "negotiated"}
    prices = [inpatient, inpatient, outpatient, unknown]
    data = {"in_network": [{"negotiated_rates": [{"negotiated_prices": prices}]}]}
    result = count_settings(io.BytesIO(json.dumps(data).encode()))
    assert {row["setting"]: row["rows"] for row in result} == {
        "inpatient": 2,
        "outpatient": 1,
        "unknown": 1,
    }


def test_missing_prices_fail_closed():
    with pytest.raises(ValueError, match="No prices"):
        count_settings(io.BytesIO(b'{"in_network":[]}'))


def test_hospital_prefix_label_is_held_and_omits_descriptors():
    from scripts.marketplace_uhc_hpt import identify

    data = b"hospital_name,last_updated_on,version\nFacility,2026-12-01,3.0\ndescription,payer_name,plan_name\nprivate,UnitedHealthcare,Exchange\n"
    info = identify(data)
    assert info["relevant"] == [["UnitedHealthcare", "Exchange"]]
    assert info["failure"] == "insufficient matching evidence"
    assert "private" not in str(info)


def test_hospital_schedule_exact_scope():
    from scripts.marketplace_uhc_memorial_verify import amount

    row = [""] * 27
    row[1:3] = ["99213", "HCPCS"]
    row[7:9] = ["facility", "outpatient"]
    row[16] = "10.00"
    row[23] = "fee schedule"
    row[26] = "APC"
    assert amount(row, {"99213"}) == 1000
    for i, value in [
        (2, "APC"),
        (3, "1234"),
        (7, "professional"),
        (8, "both"),
        (11, "26"),
        (16, "0"),
        (17, "40"),
        (18, "algorithm"),
    ]:
        bad = row.copy()
        bad[i] = value
        assert amount(bad, {"99213"}) is None
