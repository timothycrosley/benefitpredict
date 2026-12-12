"""Unit tests for benefitpredict cost-sharing calculator and MRF streaming parser."""

from __future__ import annotations

import io
import json

from benefitpredict.catalog import resolve_items
from benefitpredict.models import NegotiatedRateRecord, ProcedureItem
from benefitpredict.mrf import extract_rates_from_stream
from benefitpredict.plans import calculate_line_cost, get_plan_cost_sharing, select_best_rate


def test_pre_deductible_bronze_9000() -> None:
    plan = get_plan_cost_sharing("87718WA2170004")
    item = ProcedureItem(code="A7030", name="Full face mask", typical_annual_qty=4)
    rate = NegotiatedRateRecord(
        carrier="regence",
        plan_id=plan.plan_id,
        network_name="Individual Connect",
        billing_code="A7030",
        billing_code_type="HCPCS",
        negotiated_rate=125.00,
    )
    line = calculate_line_cost(item, rate, plan, quantity=1, deductible_met=0.0)
    assert line.patient_cost == 125.00
    assert line.deductible_applied == 125.00
    assert line.plan_pays == 0.00


def test_post_deductible_and_oop_cap() -> None:
    plan = get_plan_cost_sharing("87718WA2170004")
    item = ProcedureItem(code="A7030", name="Full face mask", typical_annual_qty=4)
    rate = NegotiatedRateRecord(
        carrier="regence",
        plan_id=plan.plan_id,
        network_name="Individual Connect",
        billing_code="A7030",
        billing_code_type="HCPCS",
        negotiated_rate=100.00,
    )
    # Deductible already met -> 10% coinsurance
    line = calculate_line_cost(item, rate, plan, quantity=1, deductible_met=9000.0, oop_met=9000.0)
    assert line.patient_cost == 10.00
    assert line.plan_pays == 90.00

    # OOP max already met -> $0
    line_oop = calculate_line_cost(item, rate, plan, quantity=1, deductible_met=9000.0, oop_met=plan.oop_max_individual)
    assert line_oop.patient_cost == 0.00
    assert line_oop.plan_pays == 100.00


def test_streaming_mrf_parser() -> None:
    sample_mrf = {
        "reporting_entity_name": "Cambia Health Solutions",
        "last_updated_on": "2026-11-11",
        "version": "2.0.0",
        "provider_references": [
            {
                "provider_group_id": 42,
                "network_name": ["Washington Individual Connect Network"],
                "provider_groups": [
                    {
                        "tin": {"type": "ein", "value": "91-1234567", "business_name": "PERFORMANCE MODALITIES INC"},
                        "npi": [1942251426, 1164790770],
                    }
                ],
            },
            {
                "provider_group_id": 99,
                "network_name": ["Washington Individual Connect Network"],
                "provider_groups": [
                    {
                        "tin": {"type": "ein", "value": "91-9999999", "business_name": "OTHER DME"},
                        "npi": [9999999999],
                    }
                ],
            },
        ],
        "in_network": [
            {
                "billing_code_type": "CPT",
                "billing_code": "99213",
                "description": "Office visit",
                "negotiated_rates": [
                    {
                        "provider_references": [42, 99],
                        "negotiated_prices": [{"negotiated_rate": 150.0, "negotiated_type": "negotiated"}],
                    }
                ],
            },
            {
                "billing_code_type": "HCPCS",
                "billing_code": "A7030",
                "description": "CPAP full face mask",
                "negotiated_rates": [
                    {
                        "provider_references": [42],
                        "negotiated_prices": [
                            {
                                "negotiated_rate": 112.50,
                                "negotiated_type": "negotiated",
                                "billing_class": "professional",
                                "billing_code_modifier": ["NU"],
                                "service_code": ["12"],
                            }
                        ],
                    },
                    {
                        "provider_references": [99],
                        "negotiated_prices": [{"negotiated_rate": 999.00, "negotiated_type": "negotiated"}],
                    },
                ],
            },
        ],
    }

    stream = io.BytesIO(json.dumps(sample_mrf).encode("utf-8"))
    res = extract_rates_from_stream(
        stream,
        target_npis={"1942251426"},
        target_codes={"A7030", "A7038"},
        carrier="regence",
        plan_id="87718WA2170004",
    )
    assert 42 in res.matched_groups
    assert 99 not in res.matched_groups
    assert len(res.records) == 1
    assert res.records[0].billing_code == "A7030"
    assert res.records[0].negotiated_rate == 112.50
    assert res.records[0].billing_code_modifiers == ["NU"]
    assert res.records[0].last_updated_on == "2026-11-11"


def test_resolve_items_and_select_best_rate() -> None:
    items = resolve_items(bundle="cpap", codes=["99213"])
    codes = {i.code for i in items}
    assert "A7030" in codes
    assert "A4604" in codes
    assert "99213" in codes

    r1 = NegotiatedRateRecord(
        carrier="regence", plan_id="p", network_name="n", billing_code="A7030",
        billing_code_type="HCPCS", negotiated_rate=140.0, billing_code_modifiers=["RR"],
    )
    r2 = NegotiatedRateRecord(
        carrier="regence", plan_id="p", network_name="n", billing_code="A7030",
        billing_code_type="HCPCS", negotiated_rate=110.0, billing_code_modifiers=["NU"],
    )
    best = select_best_rate([r1, r2], preferred_modifier="NU")
    assert best is not None
    assert best.negotiated_rate == 110.0
