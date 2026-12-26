import pytest

from scripts.marketplace_nd_office import locations, route


def test_locations_do_not_expand_year_or_identifier():
    row = {
        "type": "INDIVIDUAL",
        "npi": "1234567890",
        "last_updated_on": "2026-12-12",
        "plans": [
            {
                "plan_id": "37160ND2410014",
                "years": [2027],
                "plan_id_type": "HIOS-PLAN-ID",
                "network_tier": "IN-NETWORK",
            }
        ],
        "addresses": [
            {"city": "Fargo", "state": "ND", "zip": "58102-1111"},
            {"city": "Other", "state": "MN", "zip": "55001"},
        ],
    }
    ids = {"37160ND2410014"}
    assert list(locations(row, ids)) == [
        ("1234567890", "37160ND2410014", "FARGO", "58102", "IN-NETWORK", "2026-12-12")
    ]
    assert not list(locations(row, {"37160ND241"}))
    assert not list(locations({**row, "type": "FACILITY"}, ids))
    assert not list(locations({**row, "last_updated_on": "2027-01-01"}, ids))
    row["plans"][0]["years"] = [2026]
    assert not list(locations(row, ids))


def test_changed_nd_index(monkeypatch, tmp_path):
    from compression import zstd

    from scripts import marketplace_nd_office as nd

    monkeypatch.setattr(nd, "ROOT", tmp_path)
    digest = "0" * 64
    path = tmp_path / "archive/blobs/00" / (digest + ".json.zst")
    path.parent.mkdir(parents=True)
    path.write_bytes(zstd.compress(b"{}"))
    with pytest.raises(ValueError, match="December index changed"):
        route({"index": ["", digest]})
