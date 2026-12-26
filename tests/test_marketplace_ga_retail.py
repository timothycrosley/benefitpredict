from copy import deepcopy

import pytest

from scripts import marketplace_ga_retail as ga


def inputs():
    ids = ["60224GA0010002"]
    npi = "1212121212"
    item = {
        "type": "FACILITY",
        "facility_type": ["Community/Retail Pharmacy"],
        "facility_name": "Example Rx",
        "npi": npi,
        "last_updated_on": ga.DATE,
        "addresses": [
            {
                "state": "GA",
                "city": "Atlanta",
                "zip": "30312",
                "address": "123 Main Street",
            }
        ],
        "plans": [
            {
                "plan_id": ids[0],
                "plan_id_type": "HIOS-PLAN-ID",
                "years": [2026, 2027],
                "network_tier": "PREFERRED",
            }
        ],
    }
    return (
        [item],
        ids,
        [(npi, "2", "ATLANTA", "30312", ga.TAX, "EXAMPLE RX")],
        [(npi, "123 MAIN ST", "ATLANTA", "30312")],
        [("Example Rx", "123 MAIN ST", "ATLANTA", "30312", ids)],
    )


def test_exact():
    sites, report = ga.screen(*inputs())
    assert sites == {
        "1212121212": ("Example Rx", "123 Main Street", "Atlanta", "30312")
    }
    assert report["prior_street_plan_overlap"] == 1
    assert not report["coverage_credit"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("plan_id_type", "EIN"),
        ("years", [2026]),
        ("years", ["2027"]),
        ("network_tier", "NON-PREFERRED"),
        ("plan_id", "60224GA0010002-04"),
    ],
)
def test_scope(field, value):
    args = inputs()
    args[0][0]["plans"][0][field] = value
    assert not ga.screen(*args)[0]


@pytest.mark.parametrize(
    "field,value",
    [
        ("facility_type", ["Specialty Pharmacy"]),
        ("facility_type", ["Mail Order Pharmacy"]),
        ("facility_name", "Example Specialty"),
        ("last_updated_on", "2025-01-01"),
    ],
)
def test_site(field, value):
    args = inputs()
    args[0][0][field] = value
    assert not ga.screen(*args)[0]


def test_conflicting_addresses_and_tiers():
    args = inputs()
    args[3].append(("1212121212", "125 MAIN ST", "ATLANTA", "30312"))
    assert not ga.screen(*args)[0]
    args = inputs()
    plans = args[0][0]["plans"]
    plans.append(dict(plans[0], network_tier="NON-PREFERRED"))
    assert not ga.screen(*args)[0]
    args = inputs()
    args[0].append(dict(deepcopy(args[0][0]), npi="1111111111"))
    assert not ga.screen(*args)[0]


@pytest.mark.parametrize(
    "field,value",
    [
        (0, "1222222222"),
        (1, "1"),
        (2, "Savannah"),
        (3, "30313"),
        (4, "123"),
        (5, "Example"),
    ],
)
def test_registry(field, value):
    args = inputs()
    row = list(args[2][0])
    row[field] = value
    args[2][0] = tuple(row)
    assert not ga.screen(*args)[0]


def test_zip_or_name_alone_never_sufficient():
    args = inputs()
    args[3].clear()
    assert not ga.screen(*args)[0]
    args[3].append(("1212121212", "123 Main St", "ATLANTA", "30311"))
    assert not ga.screen(*args)[0]


def test_residual_scope():
    _, ids, _, _, prior = inputs()
    sites = {"1": prior[0][:4], "2": ("Other", "333 Other St", "Atlanta", "30312")}
    indexed = [("13121", prior[0])]
    missing = [("13121", (*prior[0][:4], []))]
    assert ga.residuals(sites, ids, indexed, set())["link_comparison"] == {
        "prior_address_link": 1,
        "unresolved_address": 1,
    }
    assert ga.residuals(sites, ids, missing, set()) == {
        "link_comparison": {
            "prior_address_outside_display_area": 1,
            "unresolved_address": 1,
        },
        "outside_display_sites": 1,
    }
    assert ga.residuals(sites, ids, missing, {(ids[0], "13121")})[
        "link_comparison"
    ] == {"prior_address_missing_link": 1, "unresolved_address": 1}


@pytest.mark.parametrize(
    "age,allowed", [(-1, False), (0, True), (13, True), (365, True), (366, False)]
)
def test_directory_age(age, allowed):
    from datetime import date, timedelta

    result = ga.directory_age(date.fromisoformat(ga.DATE) + timedelta(days=age))
    assert result["within_directory_window"] is allowed
    assert result["patient_age_limits"] is None
    assert result["accepting_new_patients"] is None


def test_cache_only(monkeypatch):
    import hashlib
    import json
    import sqlite3
    from io import BytesIO

    db = sqlite3.connect(":memory:")
    db.execute("create table canonical_offering(plan,county,state,issuer)")
    pid = "60224GA0010002"
    db.execute("insert into canonical_offering values(?,'13121','GA','60224')", (pid,))
    report = {
        "plans": [pid],
        "sha": ga.SHA,
        "registry_projection": ga.REG_PIN,
        "address_projection": ga.ADDRESS_PIN,
        "prior_projection": ga.PRIOR_PIN,
        "source": ga.URL,
        "updated": ga.DATE,
        "year": 2027,
        "tier": "PREFERRED",
        "coverage_credit": 0,
        "sites": 1,
    }
    sites = {"1212121212": ("Example Rx", "123 Main Street", "Atlanta", "30312")}
    payload = json.dumps(
        {"report": report, "listings": ga.listing_pin(db), "sites": sites}
    ).encode()

    class Fake:
        def open(self, mode):
            assert mode == "rb"
            return BytesIO(payload)

    monkeypatch.setattr(ga, "FILE", None)
    monkeypatch.setattr(ga, "CACHE", Fake())
    monkeypatch.setattr(ga, "ROSTER", ga.pin([(pid,)]))
    with pytest.raises(ValueError, match="cache drift"):
        ga.load(db)
    monkeypatch.setattr(ga, "CACHE_SHA", hashlib.sha256(payload).hexdigest())
    assert ga.load(db) == (sites, report)
    db.execute("update canonical_offering set county='13001'")
    with pytest.raises(ValueError, match="area drift"):
        ga.load(db)
    db.close()
