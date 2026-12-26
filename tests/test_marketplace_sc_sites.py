from scripts import marketplace_sc_sites as sc


def test_match_street_including_unit():
    a = {
        "state": "SC",
        "city": "Bluffton",
        "zip": "29910",
        "address": "6 Arley Way",
        "address_2": "STE 102",
    }
    site = {
        "city": "BLUFFTON",
        "postal": "29910",
        "street": "6 ARLEY WAY STE 102",
        "suite": "",
    }
    assert sc.exact(a, site)
    for field, value in [
        ("address_2", ""),
        ("address_2", "STE 103"),
        ("city", "Other"),
        ("zip", "29911"),
    ]:
        assert not sc.exact(a | {field: value}, site)


def test_unmodified_outpatient_only():
    p = {
        "setting": "outpatient",
        "negotiated_type": "negotiated",
        "billing_class": "institutional",
        "billing_code_modifier": [],
        "service_code": ["24"],
        "expiration_date": "9999-12-31",
        "negotiated_rate": 100,
    }
    assert sc.valid(p)
    for field, value in [
        ("billing_class", "professional"),
        ("billing_code_modifier", ["00"]),
        ("service_code", ["22", "24"]),
        ("setting", "inpatient"),
        ("expiration_date", "2026-12-20"),
        ("negotiated_rate", 0),
    ]:
        assert not sc.valid(p | {field: value})
    assert sc.compatible("HCPCS", "49505", "261QA1903X")
    assert not sc.compatible("HCPCS", "49505", "282N00000X")
    assert not sc.compatible("HCPCS", "45385", "261QA1903X")


def test_preferred_recent_facilities_only():
    p = {
        "plan_id": "p",
        "plan_id_type": "HIOS-PLAN-ID",
        "years": [2027],
        "network_tier": "PREFERRED",
    }
    x = {
        "npi": "n",
        "type": "FACILITY",
        "facility_name": "ASC",
        "facility_type": ["AMBULATORY SURGICAL CENTER"],
        "last_updated_on": "2026-12-01",
        "plans": [p],
        "addresses": [{"address": "X", "state": "SC", "city": "C", "zip": "29910"}],
    }
    sites = {"n": {"city": "C", "postal": "29910", "street": "X", "suite": ""}}

    def hits(row):
        return list(sc.memberships([row], sites, {"SCN001": {"p"}}))

    assert hits(x)
    for key, value in [
        ("plans", [p | {"network_tier": "NON-PREFERRED"}]),
        ("plans", [p | {"years": [2026]}]),
        ("last_updated_on", "2024-10-01"),
        ("type", "INDIVIDUAL"),
        ("facility_type", ["HOSPITAL"]),
    ]:
        assert not hits(x | {key: value})
