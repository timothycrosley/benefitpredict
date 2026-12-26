from pathlib import Path

import pytest

from scripts import marketplace_minnesota_blue as blue

SAMPLE = """$1,300 individual / $3,900 family
$20,000 individual / $40,000 family
$7,600 individual / $15,200 family"""


def test_family_deductible_not_always_twice_individual():
    assert blue.limits(SAMPLE) == ((1300, 3900), (7600, 15200))


@pytest.mark.parametrize(
    "wrong",
    [
        SAMPLE.replace("20,000", "22,000"),
        SAMPLE.replace("3,900", "2,700"),
        SAMPLE + SAMPLE,
    ],
)
def test_unexpected_limit_format(wrong):
    with pytest.raises(ValueError):
        blue.limits(wrong)


def test_no_cross_id_reuse(monkeypatch):
    data = "57129MN0540001-01\n01/01/2027 – 12/31/2027\nBlue Plus Minnesota Value Bronze HSA Plan 400 Coverage for: Individual/Family"
    monkeypatch.setattr(blue.subprocess, "check_output", lambda *a, **kw: data)
    with pytest.raises(ValueError, match="Wrong SBC"):
        blue.summary(Path("57129MN0540002.pdf"), "Blue Plus Minnesota Value Bronze")


def test_pinned_exchange_catalog():
    assert blue.DOCS.keys() == blue.HASHES.keys()
    assert len(blue.DOCS) == 20
    for name, link in blue.DOCS.items():
        if name != "formulary.pdf":
            assert "2027_" + Path(name).stem.lower() + "-01_sbc.pdf" in link.lower()
