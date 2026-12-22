"""Keep published estimates independent from incomplete input files."""

import gzip
import json
from unittest.mock import patch

import httpx
import pytest

from benefitpredict.warehouse import download_mrf
from scripts import national_massachusetts as ma


def test_benefits_stay_within_one_service_and_tier():
    headings = [
        ["A", "", "", "B"],
        ["Copay", "", "Coinsurance", "Coinsurance"],
        ["In Network (Tier 1)", "Out of Network", "In Network (Tier 1)", "In Network (Tier 1)"],
    ]
    assert ma.tier_one(headings, 0) == (0, 2)
    assert ma.copay(20, "25.00% Coinsurance after deductible") == "Copay $20, coinsurance 25% after deductible"
    assert ma.copay("", 0) == "0%"
    assert ma.copay("Not Applicable", "") is None
    headings[2][2] = "Out of Network"
    with pytest.raises(ValueError):
        ma.tier_one(headings, 0)
    with pytest.raises(ValueError):
        ma.copay("", 3)


def test_rate_replacement_requires_positive_evidence(tmp_path):
    url = "https://example.invalid/rates"
    dest = tmp_path / "rates.gz"
    dest.write_bytes(b"prior release")
    response = httpx.Response(200, request=httpx.Request("GET", url), content=gzip.compress(b""))
    with patch("benefitpredict.warehouse.httpx.Client") as client:
        stream = client.return_value.__enter__.return_value.stream.return_value
        stream.__enter__.return_value = response
        with pytest.raises(ValueError):
            download_mrf(url, dest, rate_file=True, force=True)
        assert dest.read_bytes() == b"prior release"
        assert list(tmp_path.iterdir()) == [dest]
        data = {"in_network": [{
            "billing_code_type": "CPT", "billing_code": "12345",
            "negotiated_rates": [{
                "provider_groups": [{"npi": [1234567890]}],
                "negotiated_prices": [{"negotiated_type": "negotiated", "negotiated_rate": 42}],
            }],
        }]}
        body = gzip.compress(json.dumps(data).encode())
        stream.__enter__.return_value = httpx.Response(200, request=httpx.Request("GET", url), content=body)
        assert download_mrf(url, dest, rate_file=True, force=True).read_bytes() == body
