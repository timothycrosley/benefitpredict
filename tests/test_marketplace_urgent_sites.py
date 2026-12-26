from scripts.marketplace_urgent_sites import review_one


def fixture():
    registry = [
        "TX",
        "48141",
        "79902",
        "EL PASO",
        "Example Urgent Care LLC",
        "261QU0200X",
    ]
    panel = {
        "network": "N",
        "catalog": {"48141": ["a", "b"]},
        "members": {"n": [[1, True, "Example Urgent Care, LLC", 1]]},
        "terms": {"1": [[2, "20", 60, "12/31/9999", "outpatient", ["Exchange TX"]]]},
    }
    item = {
        "npi": "n",
        "last_updated_on": "2026-12-11",
        "tiers": [["a", "PREFERRED"], ["b", "PREFERRED"]],
        "type": "FACILITY",
        "facility_name": "Example Urgent Care, LLC",
        "addresses": [
            {"state": "TX", "city": "El Paso", "zip": "79902", "address": "123 Main St"}
        ],
    }
    return registry, panel, [[1, 1, item]]


def test_unverified_even_with_preferred_single_site():
    reg, p, records = fixture()
    row = review_one("n", reg, p, records)
    assert row["status"] == "one facility with urgent care name" and row["credit"] == 0
    records[0][2]["addresses"].append(
        dict(records[0][2]["addresses"][0], address="999 Main St")
    )
    assert review_one("n", reg, p, records)["status"].startswith("multiple")
    records[0][2]["tiers"].append(["a", "OTHER"])
    assert not review_one("n", reg, p, records)["directory"]


def test_no_mixed_pos_alone_or_competing_rate():
    reg, p, records = fixture()
    p["terms"]["1"][0][1] = "11,20"
    assert not review_one("n", reg, p, records)
    p["terms"]["1"].append([3, "20", 80, "12/31/9999", "outpatient", ["Exchange TX"]])
    assert not review_one("n", reg, p, records)


def test_do_not_mix_billers():
    reg, p, records = fixture()
    p["members"]["n"].append([2, True, "Example Urgent Care, LLC", 1])
    assert not review_one("n", reg, p, records)


def test_reject_conditional_or_tier_ambiguity():
    import pytest

    from scripts.marketplace_urgent_sites import check_scope

    case = {
        "state": "TX",
        "npi": "1366074361",
        "status": "one facility with urgent care name",
        "plans": ["a"],
        "directory": [
            [
                1,
                1,
                {
                    "addresses": [
                        {
                            "address": "4321 N Mesa St",
                            "address_2": "Ste B",
                            "city": "El Paso",
                            "state": "TX",
                            "zip": "79902",
                        }
                    ],
                    "tiers": [["a", "PREFERRED"]],
                },
            ]
        ],
        "registry": ["TX", None, None, None, "Example"],
        "member_groups": [675],
        "cents": 6000,
    }
    raw = {
        "state": "TX",
        "npi": case["npi"],
        "code": "S9083",
        "source_items": 1,
        "memberships": {
            "675": [
                {
                    "business": "Example",
                    "typed_ein": True,
                    "extra_fields": [],
                    "billing_key": 1,
                    "labels": ["Exchange TX"],
                }
            ]
        },
        "terms": [
            {
                "group_id": 675,
                "system": "HCPCS",
                "arrangement": "ffs",
                "extra_fields": [],
                "prices": [
                    {
                        "billing_class": "professional",
                        "expiration_date": "12/31/9999",
                        "negotiated_type": "negotiated",
                        "service_code": ["20"],
                        "setting": "outpatient",
                        "negotiated_rate": "60.00",
                    }
                ],
            }
        ],
    }
    assert check_scope(case, raw)["coverage_credit"] == 0
    raw["terms"][0]["prices"][0]["additional_information"] = "conditional"
    with pytest.raises(ValueError, match="price or setting"):
        check_scope(case, raw)
    case["directory"][0][2]["tiers"].append(["a", "OTHER"])
    with pytest.raises(ValueError, match="Ambiguous tier"):
        check_scope(case, raw)
