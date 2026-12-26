import pytest

from scripts.marketplace_or_individual import DATES, quote


def example():
    return [
        "63474OR0600009",
        *DATES,
        "40",
        "Tobacco User/Non-Tobacco User",
        "Rating Area 6",
        "781.39",
        "898.60",
        *([""] * 7),
        "63474",
        "Individual",
    ]


def test_full_schedule_preserves_separate_tobacco():
    assert quote(example()) == (("63474OR0600009", "6", "40"), (78139, 89860))


@pytest.mark.parametrize(
    "field,value",
    [
        (2, "2027-06-30"),
        (3, "65"),
        (4, "No Preference"),
        (6, "781.399"),
        (7, ""),
        (7, "700"),
        (8, "100"),
        (15, "00000"),
        (16, "Family"),
    ],
)
def test_no_inferred_or_ambiguous_rates(field, value):
    row = example()
    row[field] = value
    with pytest.raises(ValueError):
        quote(row)
