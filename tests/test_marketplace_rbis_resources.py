import pytest

from scripts.marketplace_rbis_resources import destination, formulary_status


@pytest.mark.parametrize(
    "pid,title,content",
    [
        ("72001KY0020002", "", "EFFECTIVE JANUARY 1, 2027 of Kentucky"),
        ("27833IL0140019", "", "EFFECTIVE JANUARY 1, 2027 AmbetterHealth.com/en/il"),
        ("75605NM0390072", "", "January 2027 bcbsnm.com"),
        ("36096IL0990196", "Support HSA", "January 2027 Support HSA"),
    ],
)
def test_dated_and_scoped(pid, title, content):
    assert formulary_status(pid, title, content).startswith("2027")
    for wrong in (
        content.replace("2027", "2026"),
        "January 2027",
        "EFFECTIVE JANUARY 1, 2027",
    ):
        with pytest.raises(ValueError):
            formulary_status(pid, title, wrong)


def test_do_not_use_placeholder_on_restriction():
    u = "https://example.org/dir"
    assert destination(
        "75605NM0390072",
        u,
        "provider directory",
        {u: {"reason": "access restriction"}},
        "Example",
    ) == (None, "access restriction")
