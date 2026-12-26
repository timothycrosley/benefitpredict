import io
import json

import pytest

from scripts.marketplace_ambetter_ky import ENTITY, URL, indexed
from scripts.marketplace_ambetter_ky_directory import PRODUCTS, records, verified
from scripts.marketplace_ambetter_ky_shared import eligible


def record():
    return {
        "npi": "1000000001",
        "type": "INDIVIDUAL",
        "last_updated_on": "2026-12-11",
        "addresses": [
            {"state": "KY", "city": "Albany", "zip": "42602", "address": "1 MAIN ST"}
        ],
        "plans": [
            {
                "plan_id": k,
                "years": [2027],
                "network_tier": "PREFERRED",
                "plan_id_type": "HIOS-PLAN-ID",
            }
            for k in PRODUCTS["KY"]
        ],
    }


def test_complete_and_plan_specific_sets_are_separate():
    item = record()
    lookup = {("1000000001", "ALBANY", "42602", "1 MAIN ST", "2026-12-11"): "21053"}
    assert len(list(verified(item, lookup))) == 1
    item["plans"][0]["years"] = [2026]
    assert not list(verified(item, lookup))
    item["plans"][1]["network_tier"] = "OTHER"
    signatures = {}
    assert len(list(eligible(item, signatures))) == 1
    assert len(next(iter(signatures))) == 20


def test_outer_record_boundaries_and_corruption():
    raw = json.dumps([record(), record()], indent=1).encode()
    assert len(list(records(io.BytesIO(raw)))) == 2
    with pytest.raises(ValueError, match="Incomplete"):
        list(records(io.BytesIO(raw[:-1])))


def test_product_is_not_an_exact_id():
    p = {
        "plan_id": "72001KY002",
        "plan_market_type": "individual",
        "issuer_name": "Ambetter from Centene",
        "plan_name": "Ambetter KY Bronze",
        "plan_id_type": "hios",
    }
    row = {"reporting_plans": [p], "in_network_files": [{"location": URL}]}
    index = {
        "reporting_entity_name": ENTITY,
        "last_updated_on": "2026-12-03",
        "reporting_structure": [row],
    }
    assert indexed(index) == [("72001KY002", "Bronze")]
    row["in_network_files"].append({"location": "different"})
    with pytest.raises(ValueError, match="Mixed product"):
        indexed(index)


def test_network_exclusions_and_distinct_product_panels():
    from scripts.marketplace_ambetter_ky_expand import network_match

    assert network_match("NV", ["Exchange NV"])
    assert not network_match("NV", ["Exchange NV", "Exchange NV BBSP"])
    assert not network_match("PA", ["Exchange Solutions"])
    assert network_match("PA", ["Exchange PA", "Exchange Solutions"])
    assert network_match("GA-plus", ["Exchange Select Plus"])
    assert not network_match("GA-plus", ["Exchange GA", "Exchange Select Wellstar"])
    assert network_match("TX-value", ["Exchange Value"])
    assert not network_match("TX-value", ["Exchange TX"])


def test_conflicting_plan_and_partial_area_are_not_routes():
    from scripts.marketplace_ambetter_ky_expand import routes, url

    for panel, product in (("GA-premier", "70893GA0030076"), ("NV", "45142NV0010001")):
        state = panel[:2]
        p = {
            "plan_id": product[:10],
            "plan_market_type": "individual",
            "issuer_name": "Ambetter from Centene",
            "plan_name": "Ambetter " + state + " Bronze",
            "plan_id_type": "hios",
        }
        index = {
            "reporting_entity_name": ENTITY,
            "last_updated_on": "2026-12-03",
            "reporting_structure": [
                {"reporting_plans": [p], "in_network_files": [{"location": url(state)}]}
            ],
        }
        catalog = [(product, "Bronze", "001", None, "Premier")]
        areas = {
            (product, "001"): {
                "partial": "1",
                "prior_name": "Premier",
                "network": "NVN001",
                "level": "inferred product link",
            }
        }
        assert not list(
            routes(panel, index, {product: "Bronze"}, catalog, areas, {product: {}})
        )


def test_ambiguous_label_requires_complete_provider_group():
    from scripts.marketplace_ambetter_ky_expand import DUAL, network_match

    for state, labels in DUAL.items():
        assert network_match(state, labels)
        assert not network_match(state, labels[:1])
        assert not network_match(state, labels[1:])
        assert not network_match(state, [*labels, "Unknown"])


def test_site_delta_cannot_extend_an_already_supported_offering():
    import duckdb

    from scripts.marketplace_regional_product import site_delta

    with duckdb.connect(config={"threads": 1}) as d:
        d.execute("""create temp table prior as select 'TX' network,'p' plan_id,'01001' county,'A' code;
            create temp table matched as from prior union all select 'TX','p','01001','B'""")
        with pytest.raises(ValueError, match="Overlapping sites"):
            site_delta(d, "TX")


def test_secondary_address_normalization_preserves_suites():
    from scripts.marketplace_ambetter_ky_secondary import norm

    assert norm("  suite  23 ") == norm("Suite 23")
    assert norm("Suite 23") != norm("Suite 24")
    assert norm("1 MAIN ST") != norm("1 MAIN ST B")


def test_illinois_duplicated_design_names_keep_separate_plan_counties():
    from scripts.marketplace_ambetter_ky_expand import routes, url

    p = {
        "plan_id": "27833IL014",
        "plan_market_type": "individual",
        "issuer_name": "Ambetter from Centene",
        "plan_name": "Ambetter IL Everyday Gold Open",
        "plan_id_type": "hios",
    }
    index = {
        "reporting_entity_name": ENTITY,
        "last_updated_on": "2026-12-03",
        "reporting_structure": [
            {"reporting_plans": [p], "in_network_files": [{"location": url("IL")}]}
        ],
    }
    records = [
        ("27833IL0140019", "Everyday Gold Open", "17031", "ILN001", "Ambetter Open"),
        ("27833IL0140064", "Everyday Gold Open", "17001", "ILN001", "Ambetter Open"),
    ]
    plans = {r[0]: r[1] for r in records}
    actual = list(routes("IL", index, plans, records, {}))
    assert [(r[0], r[2]) for r in actual] == [(r[0], r[2]) for r in records]
