import json

import pytest

from benefitpredict.regions.wa.king import pharmacies


@pytest.fixture
def source(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    (data / "plans.json").write_text(json.dumps({"2027": {"plans": [{"carrier": "ambetter", "id": "WA1"}]}}))
    (data / "zips.json").write_text('{"98101":[]}')
    payload = [{
        "facility_type": ["PHARMACY"], "facility_name": "Store", "npi": "1234567890",
        "last_updated_on": "2026-12-10",
        "addresses": [{"state": "WA", "zip": "98101", "city": "Seattle", "address": "10 Main St"}],
        "plans": [{"years": [2026, 2027], "plan_id": "WA1"}],
    }]

    def download(client, url, dest):
        if url == pharmacies.INDEX:
            dest.write_text(json.dumps({"provider_urls": ["https://api.centene.com/ambetter/reference/provider_facility_1.json"]}))
        elif "provider_facility_" in url:
            dest.write_text(json.dumps(payload))

    monkeypatch.setattr(pharmacies, "download", download)
    monkeypatch.setattr(pharmacies.chpw_pdf, "updated", lambda path: "2026-11-02")
    monkeypatch.setattr(pharmacies.chpw_pdf, "extract", lambda path: [
        ("STORE", "10 MAIN ST", "SEATTLE", "98101", 25, True, "2065550100")
    ])
    pharmacies.refresh(tmp_path)
    return data / "pharmacies.json"


def test_directory_refresh(source):
    snapshot = json.loads(source.read_text())
    assert snapshot["networks"] == [["2027:WA1"]]
    assert snapshot["updated"] == "2026-12-10"
    assert snapshot["chpwUpdated"] == {"2026": "2026-11-02", "2027": "2026-11-02"}
    store, = [s for s in snapshot["rows"] if s.get("npi")]
    assert store["page"] == 25 and store["ninety"] and store["network"] == 0


@pytest.mark.parametrize("failure", ["date", "missing", "count", "index", "download"])
def test_refresh_keeps_previous_directory(source, failure, monkeypatch):
    original = source.read_bytes()
    result = json.loads(original)

    def collect(*args):
        if failure == "date":
            result["updated"] = "2026-10-01"
        elif failure == "missing":
            result["chpwUpdated"]["2027"] = ""
        elif failure == "count":
            result["rows"] = []
        elif failure == "index":
            result["facilityFiles"] = 0
        else:
            raise OSError("interrupted transfer")
        return result

    monkeypatch.setattr(pharmacies, "collect", collect)
    with pytest.raises((ValueError, OSError)):
        pharmacies.refresh(source.parents[1])
    assert source.read_bytes() == original
