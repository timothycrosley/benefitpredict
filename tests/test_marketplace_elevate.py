import pytest

from scripts.marketplace_elevate import KEY, screen


def test_eligible_case_and_holds():
    prefix = "standard_charge|" + KEY + "|"
    r = {
        "billing_class": "facility",
        "setting": "inpatient",
        "code|1|type": "MS-DRG",
        "code|1": "871",
        prefix + "negotiated_dollar": "29372.54",
        prefix + "negotiated_percentage": "",
        prefix + "negotiated_algorithm": "",
        prefix + "methodology": "case rate",
        "count|" + KEY: "1 through 10",
        "additional_payer_notes|" + KEY: "",
    }
    assert screen(r) == "case with utilization"
    for k, v in [
        (prefix + "negotiated_algorithm", "per diem"),
        (prefix + "methodology", "other"),
        (prefix + "negotiated_percentage", "45"),
        ("additional_payer_notes|" + KEY, "conditional"),
        ("count|" + KEY, "0"),
        ("code|2", "123"),
        ("modifiers", "A"),
        ("setting", "outpatient"),
        (prefix + "negotiated_dollar", "1.123"),
    ]:
        assert screen({**r, k: v}) != "case with utilization"
    with pytest.raises(KeyError):
        screen(r, "Medica|Medicare Advantage")
