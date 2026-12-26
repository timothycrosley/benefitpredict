from decimal import Decimal

import pytest

from scripts.marketplace_kentucky import ages, approval, exhibit, link, model, stats


def sheets():
    shared = {
        "STATE": "KY",
        "ISSUER_ID": "36239",
        "COMPANY": "Example",
        "TEMPLATE_ID": "id",
        "EFF_DT": "01/01/2027",
        "LOAD_DT": "06/01/2026",
        "STATUS_DT": "stamp",
        "SUB_TRK_NUM": "id1",
    }
    return {
        1: [dict(shared, SERFF_TRK_NUM="test")],
        2: [
            dict(
                shared,
                PLAN_ID="36239KY1234567",
                PLAN_NAME="Test",
                EXCHANGE="Yes",
                PLAN_CAT="New",
                EFF_DT_PLAN="01/01/2027",
                CLBR_PLAN_ADJ_IDX_RT="$1,000.05",
                METAL="Gold",
            )
        ],
        3: [dict(shared, RATE_AREA_ID="Rating Area 7", R_AREA_FACT="1.1")],
    }


def test_model_and_legacy_area_key():
    s = sheets()
    del s[3][0]["SUB_TRK_NUM"]
    s[3][0]["LOAD_DT"] = "2026-06-01"
    p = link(s)["36239KY1234567"]
    assert model(p, "7") == 110006
    assert model(p, "7", Decimal(3)) == 330017
    with pytest.raises(KeyError):
        model(p, "8")


@pytest.mark.parametrize(
    "field,value",
    [
        ("SUB_TRK_NUM", "other"),
        ("LOAD_DT", "01/01/2026"),
        ("R_AREA_FACT", "0"),
        ("ISSUER_ID", "12345"),
    ],
)
def test_cross_filing_mismatch(field, value):
    s = sheets()
    s[3][0][field] = value
    with pytest.raises((ValueError, KeyError)):
        link(s)


@pytest.mark.parametrize("key", [1, 2, 3])
def test_duplicate_key(key):
    s = sheets()
    s[key].append(s[key][0])
    with pytest.raises(ValueError):
        link(s)


def test_excluded():
    s = sheets()
    s[2][0]["EXCHANGE"] = "No"
    assert link(s) == {}
    s[2][0].update(EXCHANGE="Yes", PLAN_CAT="Terminated")
    assert link(s) == {}


def test_network_identity_and_off_exchange():
    text = "36239KY1234567 On Bronze Pathway Transition HMO\n36239KY9999999 Off Gold Pathway HMO"
    assert exhibit(text) == {"36239KY1234567": ("Bronze", "Pathway Transition HMO")}
    with pytest.raises(ValueError):
        exhibit(text + "\n" + text)
    with pytest.raises(ValueError):
        ages(" 0-14  0.765  1.000")
    with pytest.raises(ValueError):
        approval("DOI Action: Proposed")


def test_signed_residuals():
    assert stats({("36239KY1234567", "7"): {"21": -1, "22": 0, "23": 3}})["36239"] == {
        "schedules": 1,
        "rows": 3,
        "exact": 1,
        "within_two_cents": 2,
        "max_absolute_error_cents": 3,
    }
