"""Regression tests for WA hospital cash price extraction."""

from __future__ import annotations

import json

import httpx

from benefitpredict.regions.wa import cash_prices


def _mock_client(body: bytes, content_type: str) -> httpx.Client:
    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=body, headers={"content-type": content_type}))
    return httpx.Client(transport=transport)


def test_extract_csv_preserves_true_max_beyond_five_prices():
    lines = [
        "hospital_name,last_updated_on",
        "Test Hospital,2026-12-01",
        "code|1,code|1|type,modifiers,setting,billing_class,standard_charge|discounted_cash",
        *[f"73721,CPT,,outpatient,facility,{p:.2f}" for p in (10, 20, 30, 40, 50, 90)],
        "D0120,CDT,,outpatient,facility,55.00",  # CDT dental code must be excluded
    ]
    client = _mock_client(("\n".join(lines) + "\n").encode(), "text/csv")
    updated, cash = cash_prices._extract_csv(client, "https://example.test/mrf.csv")
    assert updated == "2026-12-01"
    assert cash == {"73721": [1000, 9000]}


def test_extract_json_preserves_true_max_beyond_five_prices():
    payload = {
        "hospital_name": "Test Hospital",
        "last_updated_on": "2026-09-30",
        "standard_charge_information": [
            {
                "code_information": [{"code": "73721", "type": "CPT"}],
                "standard_charges": [
                    {"billing_class": "facility", "discounted_cash": p}
                    for p in (10, 20, 30, 40, 50, 90)
                ],
            },
            {
                "code_information": [{"code": "D0120", "type": "CDT"}],
                "standard_charges": [{"billing_class": "facility", "discounted_cash": 55}],
            },
        ],
    }
    client = _mock_client(json.dumps(payload).encode(), "application/json")
    updated, cash = cash_prices._extract_json(client, "https://example.test/mrf.json")
    assert updated == "2026-09-30"
    assert cash == {"73721": [1000, 9000]}


def test_package_refuses_incomplete_hospital_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(cash_prices, "EXTRACTED_DIR", tmp_path)
    try:
        cash_prices.package()
    except RuntimeError as err:
        assert "Incomplete hospital cash cache" in str(err)
    else:
        raise AssertionError("package() must fail when expected hospitals are missing")


def test_package_refuses_empty_hospital_cash_map(tmp_path, monkeypatch):
    monkeypatch.setattr(cash_prices, "EXTRACTED_DIR", tmp_path)
    for h in cash_prices.HOSPITALS:
        (tmp_path / f"{h['id']}.json").write_text(json.dumps({**h, "updated": "2026-10-01", "source": "https://example.test", "cash": {}}))
    try:
        cash_prices.package()
    except RuntimeError as err:
        assert "Empty cash price map" in str(err)
    else:
        raise AssertionError("package() must fail when a hospital cache has zero prices")
