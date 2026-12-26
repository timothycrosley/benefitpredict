from scripts.marketplace_ga_alliant_oscar import project

ID = "58081GA0010005"


def listing():
    return {
        "npi": "1000000001",
        "type": "INDIVIDUAL",
        "last_updated_on": "2026-12-19",
        "accepting": "yes",
        "specialty": ["Optometrist"],
        "name": "masked",
        "addresses": [
            {"address": "5 Main", "state": "GA", "city": "CITY", "zip": "30000"},
            {"state": "FL"},
        ],
        "plans": [
            {
                "plan_id": ID,
                "plan_id_type": "HIOS-PLAN-ID",
                "network_tier": "PREFERRED",
                "years": [2027],
            }
        ],
    }


def test_site_projection():
    (result,) = project(listing(), {ID})
    assert result[2:7] == (ID, "30000", "CITY", "5 Main", "")
    assert "masked" not in str(result)
    assert not list(project(listing(), {"58081GA0010006"}))


def test_ambiguous_or_stale():
    r = listing()
    r["plans"].append(dict(r["plans"][0], network_tier="NON-PREFERRED"))
    assert not list(project(r, {ID}))
    r = listing()
    r["plans"][0]["years"] = [2026]
    assert not list(project(r, {ID}))
