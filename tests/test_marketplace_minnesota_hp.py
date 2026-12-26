import pytest

from scripts import marketplace_minnesota_hp as hp


def test_wrapped_limits():
    assert hp.limits("In-network: $2,700 Individual/\n$5,400 Family") == [2700, 5400]
    with pytest.raises(ValueError):
        hp.limits("Out-of-network: $2,700 Individual/ $5,400 Family")


def test_on_exchange_only():
    links = "".join(
        f'<a href="https://www.healthpartners.com/content/dam/plan/sbc/hp/2027/ie{n}.pdf">link</a>'
        for n in range(3)
    )
    row = (
        '<th scope="col"><b>HealthPartners&nbsp;Easy Compare Gold Rx Copay</b></th>'
        + links
        + "</tr>"
    )
    table = 'heading-text="Peak on-exchange plans"><tbody>' + row + "</tbody>"
    assert not hp.index(table.replace("on-exchange", "off-exchange"))
    assert not hp.index(table.replace("/2027/", "/2026/"))
    assert list(hp.index(table)) == [
        ("Peak", "HealthPartners Easy Compare Gold Rx Copay Peak")
    ]


def test_wrong_variant(monkeypatch):
    monkeypatch.setattr(
        hp.subprocess,
        "check_output",
        lambda *a, **kw: (
            "Coverage Period: 01/01/2027-12/31/2027\nHealthPartners:Peak $2,000 Gold  Coverage for: Family\n79888MN0300001-04"
        ),
    )
    with pytest.raises(ValueError, match="identity"):
        hp.sbc(None, "79888MN0300001", "Peak $2,000 Gold")


def test_dir_page_lookup():
    pages = [
        "HealthPartners Select Provider Directory 2027",
        "",
        "Select network providers . 5\nHospitals & outpatient surgery centers . 189",
        "",
    ] + [""] * 190
    pages[4] = "Saint Paul, MN 55101\nSaint Paul, MN 55101\nMadison, WI 53705"
    pages[188] = "Minneapolis, MN 55407"
    assert list(hp.provider_pages("Select", pages)) == [
        ("Select", "providers", "55101", 5),
        ("Select", "hospitals_and_surgery", "55407", 189),
    ]
    pages[0] = pages[0].replace("2027", "2026")
    with pytest.raises(ValueError, match="Unexpected directory"):
        list(hp.provider_pages("Select", pages))
