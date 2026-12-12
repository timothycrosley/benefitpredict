from datetime import date
from decimal import Decimal
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest


def source(name):
    spec = spec_from_file_location(name, Path(__file__).parents[1] / "scripts" / f"{name}.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prices, form = source("hospital_prices"), source("form_a")


def test_index_requires_exact_site_and_known_host():
    index = "location-name: Test\nmrf-url: https://test.org/file\nlocation-name: Other\nmrf-url: https://other.org"
    assert prices.resolve(index, "Test", "test.org") == "https://test.org/file"
    for location, host in [("Missing", "test.org"), ("Test", "wrong.org")]:
        with pytest.raises(ValueError):
            prices.resolve(index, location, host)


def test_hospital_rows_skip_unmatched_modifiers_percentages_and_professional_charges():
    code = dict(code="73721", type="HCPCS")
    payer = dict(payer_name="Test", plan_name="Sample Exchange", methodology="fee schedule",
                 standard_charge_dollar=Decimal("123.45"))
    charge = dict(setting="both", billing_class="facility", discounted_cash=100, gross_charge=1500)
    rate = dict(setting="outpatient", billing_class="facility",
                payers_information=[payer, dict(payer, plan_name="Other"), dict(payer, methodology="percentage")])
    record = dict(code_information=[code], standard_charges=[
        charge, dict(charge, discounted_cash=98), rate, dict(charge, setting="inpatient"),
        dict(rate, billing_class="professional"), dict(rate, modifier_code=["RT"])])
    rows = prices.extract([record, dict(record, code_information=[code, code])], {"73721"})
    assert [(r["kind"], r["setting"], r["cents"]) for r in rows["73721"]] == [
        ("cash", "both", [9800, 10000]), ("rate", "outpatient", [12345])]
    assert not prices.extract([record], {"99999"})


def test_form_a_joins_exact_issuer_network_and_active_organization_only():
    npi, org = "1111111111", "2222222222"
    def line(width, *fields):
        return "\t".join([*fields, *([""] * (width-len(fields)))]) + "\r\n"
    dates = ["01-01-2026", "12-31-2026"]
    rows = [line(10, "1", npi), line(13, "2", org), line(4, "3", "1", "Test", "123"),
            line(22, "4", "1", npi, org, "id", *dates), line(12, "5", "1", org, "id", *dates, "12-01-2026")]
    def run(lines, issuer="123", network="Test", month=11):
        return form.audit(lines, issuer, network, date(2026, month, 1), {npi})
    result = run(rows)
    assert result["localProviderOverlap"] == 1
    assert npi not in str(result)
    for options in (dict(issuer="456"), dict(network="test"), dict(month=12)):
        with pytest.raises(ValueError):
            run(rows, **options)
    with pytest.raises(ValueError):
        run(rows[1:])


def test_snapshot_guard_rejects_older_or_partial_price_files():
    import copy
    import json

    old = json.loads((prices.DATA / "hospital-prices.json").read_text())
    prices.validate(old, old)
    for updated in (dict(updated="2020-01-01"), dict(sites=[]), dict(rows={})):
        new = copy.deepcopy(old)
        new["hospitals"]["overlake"].update(updated)
        with pytest.raises(ValueError):
            prices.validate(old, new)


def test_hospital_download_limit_for_unknown_size(tmp_path):
    import httpx

    def handle(_):
        return httpx.Response(200, stream=httpx.ByteStream(b"large"))

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(ValueError, match="byte limit"):
            prices.download(client, "https://test.org/file", tmp_path / "test.json", 3)
