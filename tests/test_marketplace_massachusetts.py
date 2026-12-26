import pytest

from scripts.marketplace_massachusetts import geographies, validate


@pytest.fixture
def plan():
    row = [""] * 27
    row[:5] = [
        "59763MA0040014",
        "Standard High Bronze: Tufts Health Direct Bronze 3000",
        "59763MA004",
        "MAN001",
        "MAS001",
    ]
    row[8] = "Expanded Bronze"
    row[11] = "On the Exchange"
    row[25:] = ["2027-01-01", "2027-12-31"]
    return (
        row,
        [row[0] + "-01", row[1], row[8], "Standard Bronze On Exchange Plan"],
        "59763",
    )


def test_exchange_only(plan):
    assert validate(*plan) == "Bronze"
    plan[1][0] = "59763MA0040014-00"
    with pytest.raises(ValueError, match="Exchange evidence"):
        validate(*plan)


@pytest.mark.parametrize(
    ("field", "replacement"),
    [
        (0, "88806MA0090056"),
        (1, "Bronze"),
        (3, "MAN003"),
        (4, "MAS002"),
        (8, "Silver"),
        (11, "Off the Exchange"),
        (25, "2026-01-01"),
    ],
)
def test_rejected_mismatches(plan, field, replacement):
    plan[0][field] = replacement
    with pytest.raises(ValueError):
        validate(*plan)


def test_maps():
    areas = geographies("59763")
    assert len(areas) == 11
    assert not {"Berkshire", "Nantucket", "Dukes"}.intersection(areas)
    assert geographies("88806") == {
        "Middlesex": "partial",
        "Worcester": "partial",
        "Hampden": "Holland only",
    }
    assert not geographies("82569")
