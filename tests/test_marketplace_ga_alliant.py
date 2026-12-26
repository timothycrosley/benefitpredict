from scripts.marketplace_ga_alliant import NAME, controls, indexed


def test_unique_plan_index():
    plan = {
        "plan_market_type": "individual",
        "plan_id_type": "HIOS",
        "plan_id": "83761GA004000201",
    }
    doc = {
        "reporting_structure": [
            {
                "in_network_files": [{"location": "index"}],
                "reporting_plans": [
                    plan,
                    {**plan, "plan_id": "83761GA004001702"},
                    {
                        **plan,
                        "plan_market_type": "group",
                        "plan_id": "83761GA004001801",
                    },
                ],
            }
        ]
    }
    assert indexed(doc, "index") == {"83761GA0040002"}


def test_tier_year():
    plan = {
        "years": [2027],
        "network_tier": "PREFERRED",
        "plan_id_type": "HIOS-PLAN-ID",
        "plan_id": "A",
    }
    row = {
        "type": "FACILITY",
        "facility_name": NAME,
        "facility_type": ["Hospital"],
        "last_updated_on": "2026-12-15",
        "addresses": [
            {
                "city": "Winder",
                "state": "GA",
                "zip": "30680",
                "address": "316 N Broad St",
            }
        ],
        "plans": [
            plan,
            {**plan, "years": [2026], "plan_id": "B"},
            {**plan, "network_tier": "OTHER", "plan_id": "C"},
        ],
    }
    assert controls(row) == {"A"}
