from decimal import Decimal

import pytest

from scripts.marketplace_newmexico import AGES, check_band, check_sbc, source_column


def test_physical_page_positions():
    assert [source_column(0, i) for i in [2, 3, 9, 10]] == [3, 4, 10, 11]
    assert [source_column(2, i) for i in [2, 3, 9, 10]] == [1, 2, 5, 6]
    for col in (0, 1, 5, 8):
        with pytest.raises(ValueError):
            source_column(2, col)


def test_all_ages_compared_with_one_rounding():
    assert len(AGES) == 51 and AGES[7] == "21" and AGES[-1] == "64+"
    plan = {"base": Decimal(400), "area_factors": {"1": Decimal("1.05")}}
    amounts = [42000] * 51
    amounts[-1] += 2
    assert check_band(plan, "1", amounts, [1000] * 51)[-1] == -2
    amounts[-1] += 1
    with pytest.raises(ValueError):
        check_band(plan, "1", amounts, [1000] * 51)
    with pytest.raises(ValueError):
        check_band(plan, "1", amounts[:-1], [1000] * 51)


@pytest.mark.parametrize(
    "wrong",
    ["2027", "On-Exchange", "Limited Service Area", "57173NM0300002-01", "$7,000"],
)
def test_identity_and_benefit_guard(wrong):
    p = {
        "id": "57173NM0300002-01",
        "column": 0,
        "variant": "Base",
        "family": {"ded": [[3500, 7000]], "max": [[8000, 16000]]},
    }
    text = "01/01/2027 - 12/31/2027 On-Exchange Limited Service Area 57173NM0300002-01 Important Questions $3,500 $7,000 $8,000 $16,000 Premiums,"
    check_sbc(p, text)
    with pytest.raises(ValueError):
        check_sbc(p, text.replace(wrong, "wrong"))
