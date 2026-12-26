import pytest

from scripts import marketplace_virginia as va


def test_limits():
    assert va.pair("$4,500 Individual / $9,000 Family") == (4500, 9000)
    assert va.pair("$4,500/$9,000") == (4500, 9000)
    assert va.pair("None/None") == (0, 0)
    with pytest.raises(ValueError):
        va.pair("$4,500 / pending")


def test_wrong_sbc(monkeypatch):
    monkeypatch.setattr(
        va,
        "pdf",
        lambda _: (
            "01/01/2027\n: KP MD Gold 0 Ded/150 RxDed/Vision Coverage for: Individual/Family | Plan Type: HMO"
        ),
    )
    with pytest.raises(ValueError, match="Wrong SBC"):
        va.summary(None, "KP VA Gold 0 Ded/500 RxDed/Vision")


@pytest.fixture
def example():
    name = "BlueChoice HMO Standard Silver 6000"
    return (
        {"10207VA0380015": {"name": name + " Med Ded 25 Dent Ded", "metal": "Silver"}},
        [[12345] * 51],
        {
            "plans": [{"network": "BlueChoice HMO", "name": name}],
            "bands": {"0": [12345] * 51},
        },
    )


def test_silver_hold(example):
    assert va.carefirst(*example)["10207VA0380015"]["monthly_cents"] is None
    example[2]["plans"][0]["column"] = 0
    with pytest.raises(ValueError, match="Silver rate hold"):
        va.carefirst(*example)


def test_duplicate(example):
    example[2]["plans"] *= 2
    with pytest.raises(ValueError, match="No unique"):
        va.carefirst(*example)


def test_disagreeing_age_bands(example):
    name = "BlueChoice HMO Young Adult 12000"
    filings = {
        "10207VA0380004": {
            "name": name + " Med Ded Virtual Connect Plus",
            "metal": "Catastrophic",
        }
    }
    example[2]["plans"][0].update(name=name, column=0)
    assert (
        va.carefirst(filings, *example[1:])["10207VA0380004"]["monthly_cents"]
        == [12345] * 51
    )
    example[1][0][48] += 1
    with pytest.raises(ValueError, match="Age band mismatch"):
        va.carefirst(filings, *example[1:])


def test_missing_partial_zips():
    with pytest.raises(ValueError, match="partial ZIPs"):
        va.kaiser_postal("\f" * 20 + "20135 22960 23117")


def test_cache_drift(tmp_path):
    path = tmp_path / "summary.pdf"
    path.write_bytes(b"wrong")
    with pytest.raises(ValueError, match="drift"):
        va.acquire(path, "ignored", "0" * 64)
