import gzip
import json
from decimal import Decimal

from scripts.marketplace_mt_office import IDS, amount, matches, verify


def test_exact_directory():
    entry = {
        "type": "INDIVIDUAL",
        "last_updated_on": "2026-09-14",
        "addresses": [{"state": "MT", "zip": "59715-0001", "city": "Bozeman"}],
        "plans": [
            {
                "plan_id_type": "HIOS-PLAN-ID",
                "plan_id": pid,
                "years": [2027],
                "network_tier": "PREFERRED",
            }
            for pid in IDS
        ],
    }
    assert matches(entry, "BOZEMAN", "59715")
    assert not matches(entry, "BOZEMAN", "59716")
    assert not matches(entry, "Elsewhere", "59715")
    entry["plans"].append({**entry["plans"][0], "network_tier": "OUT"})
    assert not matches(entry, "BOZEMAN", "59715")
    entry["plans"].pop()
    entry["plans"][0]["years"] = [2026]
    assert not matches(entry, "BOZEMAN", "59715")


PRICE = {
    "setting": "outpatient",
    "service_code": ["10", "11"],
    "billing_class": "professional",
    "negotiated_type": "negotiated",
    "expiration_date": "9999-12-31",
    "negotiated_rate": 100,
}


def test_office_terms():
    assert amount({**PRICE, "negotiated_rate": Decimal("40.41")}) == 4041
    for k, v in [
        ("setting", "inpatient"),
        ("service_code", ["10"]),
        ("negotiated_type", "percentage"),
        ("billing_class", "institutional"),
        ("billing_code_modifier", ["AF"]),
        ("additional_information", "conditional"),
        ("expiration_date", "2026-12-31"),
        ("negotiated_rate", Decimal("40.001")),
    ]:
        assert amount({**PRICE, k: v}) is None


def test_reference_isolation(tmp_path):
    n = "1000000001"
    doc = {
        "reporting_entity_name": "mountain-health-co-op",
        "last_updated_on": "2026-12-01",
        "provider_references": [
            {
                "provider_group_id": 1,
                "provider_groups": [
                    {"tin": {"value": n, "type": "npi"}, "npi": [int(n)]}
                ],
            }
        ],
        "in_network": [
            {
                "billing_code_type": "CPT",
                "billing_code": "99213",
                "negotiation_arrangement": "ffs",
                "negotiated_rates": [
                    {"provider_references": [1], "negotiated_prices": [PRICE]},
                    {
                        "provider_references": [2],
                        "negotiated_prices": [{**PRICE, "negotiated_rate": 200}],
                    },
                ],
            }
        ],
    }
    file = tmp_path / "x.gz"
    file.write_bytes(gzip.compress(json.dumps(doc).encode()))
    rules = {"99213": {"primary"}}
    assert verify(file, {n: ("30031", "207Q00000X")}, rules) == {
        (n, "30031", "99213", "primary"): {10000}
    }
    assert not verify(file, {n: ("30031", "999999999X")}, rules)
