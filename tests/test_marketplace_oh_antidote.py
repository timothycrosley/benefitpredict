from scripts.marketplace_oh_antidote import check_site, directory_plans


def test_site():
    prefix = b"last_updated_on,version,type_2_npi,location_name,hospital_address\n2026-07-14,3.0.0,123,Name,"
    assert check_site(prefix + b"Main") == ("123", "Name", "Main")
    assert check_site(prefix + b"Main|Other") is None
    assert check_site(prefix.replace(b"123", b"123|234") + b"Main") is None


def test_directory():
    site = ("Hospital", "3999 Richmond Road, Beachwood, OH 44122")
    plan = {
        "plan_id_type": "HIOS-PLAN-ID",
        "plan_id": "A",
        "years": [2027],
        "network_tier": "TIERONE",
    }
    row = {
        "facility_name": "Hospital",
        "last_updated_on": "2026-11-25",
        "addresses": [
            {
                "address": "3999 Richmond Rd",
                "city": "Beachwood",
                "state": "OH",
                "zip": "44122",
            }
        ],
        "plans": [plan],
    }
    assert directory_plans(row, site, "BEACHWOOD", "44122") == {"A"}
    assert not directory_plans(row, site, "BEACHWOOD", "44123")
    assert not directory_plans(
        row, ("Hospital", "Other, Beachwood, OH 44122"), "BEACHWOOD", "44122"
    )
    row["plans"].append({**plan, "network_tier": "TIERTWO"})
    assert not directory_plans(row, site, "BEACHWOOD", "44122")
    plan["years"] = [2026]
    assert not directory_plans(row, site, "BEACHWOOD", "44122")
