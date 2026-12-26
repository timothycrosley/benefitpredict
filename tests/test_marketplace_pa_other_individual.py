import pytest

from scripts.marketplace_pa_other_individual import AGES, check_name, extract


def test_jefferson_clipped_name_requires_full_design():
    name = "Jefferson Health Plans + Balanced + Silver + HMO"
    assert check_name("hpp", name[2:], name)
    assert not check_name("hpp", name[2:].replace("Silver", "Gold"), name)
    assert not check_name("qcc", name[2:], name)


def test_split_age_cells_preserve_both_columns():
    header = "HIOS Issuer ID* 75729 Rate Effective Date* 1/1/2027 Rate Expiration Date* 12/31/2027 Rating Method* Age-Based Rates Plan ID* Rating Area ID* Tobacco* Age* Individual Rate* Individual Tobacco Rate*"
    key = ("75729PA0012630", "3")
    rows = [
        f"{key[0]} Rating Area 3 Tobacco User/Non-Tobacco User\n{age}\n400.10 440.01"
        for age in [*AGES[:-1], "64 and over"]
    ]

    def parse(lines):
        return extract("75729", 1, [header], ["\n".join(lines)], {key})[key]

    rates = parse(rows)
    assert rates["monthly_cents"] == [40010] * 51
    assert rates["tobacco_monthly_cents"] == [44001] * 51
    with pytest.raises(ValueError):
        parse(rows[1:])
    with pytest.raises(ValueError):
        parse(rows + [rows[-1]])


def test_lancaster_rates_do_not_define_service():
    from scripts.marketplace_pa_other_individual import (
        ADVANCE,
        STANDARD,
        lancaster_guard,
    )

    layout = [""] * 83
    entries = [({"id": pid}, "42071", "7", [], 83) for pid in STANDARD | ADVANCE]
    for pid in STANDARD | ADVANCE:
        scope = (
            "All (excluding Lancaster)"
            if pid in STANDARD
            else "Advance PPO Combined Lancaster"
        )
        summary = "PPO 6,7,9 All" if pid in STANDARD else "Advance PPO 7 Lancaster"
        layout[49] += f"On Exchange Existing {pid}01 {scope}\n"
        layout[81] += f"{pid} On/Off {summary}\n"
    assert lancaster_guard(layout, entries) == {("42071", pid) for pid in STANDARD}
    layout[49] = layout[49].replace("All (excluding Lancaster)", "All", 1)
    with pytest.raises(ValueError):
        lancaster_guard(layout, entries)
