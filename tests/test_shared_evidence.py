"""Keep published estimates independent from incomplete input files."""

import gzip
import hashlib
import json
import re
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from benefitpredict.warehouse import download_mrf
from scripts import national_massachusetts as ma, wa_pages


def test_every_county_reaches_the_same_versioned_calculator():
    site = Path(__file__).resolve().parents[1] / "site"
    version = hashlib.sha256((site / "app/entry.js").read_bytes()).hexdigest()[:10]

    def modules(page):
        return re.findall(r'<script type="module" src="([^"]+)"', page)

    catalog = (site / "us/index.html").read_text()
    assert modules(catalog) == [f"../app/entry.js?v={version}"]
    assert 'data-source="catalog"' in catalog
    assert len(wa_pages.COUNTIES) == 39
    for county in wa_pages.COUNTIES:
        page = (site / "wa" / wa_pages.slug(county) / "index.html").read_text()
        assert modules(page) == [f"../../app/entry.js?v={version}"], county

    states = json.loads((site / "us/data/states.json").read_text())
    assert len(states) == 51 and "WA" in states
    for code in states.keys() - {"WA"}:
        counties = json.loads((site / f"us/data/{code}.json").read_text())
        found = []
        for path in (site / code.lower()).glob("*/index.html"):
            page = path.read_text()
            county = re.search(r'data-county="(\d{5})"', page)
            if not county:
                continue
            assert f'data-state="{code}"' in page and '<base href="/us/">' in page
            assert modules(page) == ["./area.js"], path
            assert path.stat().st_size < 2048, path
            found.append(county[1])
        assert sorted(found) == sorted(counties), code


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
