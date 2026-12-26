from collections import defaultdict

import pytest

from scripts import marketplace_illinois as il


def template():
    rows = [[] for _ in range(13)]
    rows[5:9] = [
        [None, value]
        for value in (42529.0, "1/1/2027", "12/31/2027", "Age-Based Rates")
    ]
    rows[11] = il.HEADER.copy()
    return rows + [
        [
            "42529IL0070017",
            "Rating Area 2",
            "Tobacco User/Non-Tobacco User",
            age,
            450.65999999999997,
            "500.01",
        ]
        for age in il.AGES
    ]


def test_schedule_rates_and_no_preference():
    rows = template()
    key = ("42529IL0070017", "2")
    assert il.schedules(rows)[key][21][:2] == (45066, 50001)
    for row in rows[13:]:
        row[2], row[5] = "No Preference", ""
    assert il.schedules(rows)[key][21] == (45066, None, "No Preference")


@pytest.mark.parametrize(
    "row,column,value",
    [
        (6, 1, "1/1/2026"),
        (13, 0, "42529IN0070017"),
        (13, 1, "Rating Area 14"),
        (13, 3, 15),
        (13, 4, 1.001),
        (13, 5, "0"),
    ],
)
def test_invalid_rates(row, column, value):
    rows = template()
    rows[row][column] = value
    with pytest.raises(ValueError):
        il.schedules(rows)


def test_missing_age():
    with pytest.raises(ValueError, match="Incomplete"):
        il.schedules(template()[:-1])


def test_benchmark_diagnostic_never_changes_gross_matches(monkeypatch):
    offers = {"a": 54504, "b": 55879}
    factors = {"a": "1.0012", "b": "1.0288"}
    assert il.diagnostic(54439, offers, factors) == [
        {"id": "a", "gross_cents": 54504, "non_ehb_factor": "1.0012"}
    ]
    assert il.diagnostic(54440, offers, factors) == []
    index = defaultdict(dict)
    index["United", "Silver", "2"] = offers
    monkeypatch.setattr(il.report, "table", lambda *_: {"17111": (54439, "United")})
    examples = list(il.compare(index, {"17111": "2"}, [""] * 20, {}))
    assert all(not x["exact_ids"] and x["status"] == "unmatched" for x in examples)
    offers.update({"c": 54439, "d": 54439})
    assert [x["status"] for x in il.compare(index, {"17111": "2"}, [""] * 20, {})] == [
        "unmatched",
        "multiple",
        "multiple",
        "unmatched",
    ]
