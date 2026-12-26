from copy import deepcopy

import pytest

from scripts import marketplace_uhc_pharmacy as pharmacy

PID = "40220TX0080034"
NPI = "1000000001"


@pytest.fixture
def row():
    return {
        "type": "FACILITY",
        "facility_type": ["PHARMACY"],
        "npi": NPI,
        "facility_name": "Example Drugs",
        "addresses": [
            {
                "address": "123 Main Street",
                "state": "TX",
                "city": "Example",
                "zip": "78901",
            }
        ],
        "plans": [
            {
                "plan_id": PID,
                "plan_id_type": "HIOS-PLAN-ID",
                "network_tier": "NETWORK",
                "years": [2027],
            }
        ],
        "last_updated_on": pharmacy.UPDATED,
    }


@pytest.mark.parametrize(
    "change",
    [
        {"network_tier": "PREFERRED"},
        {"years": [2026]},
        {"years": [2027.0]},
        {"plan_id": "unknown"},
        {"plan_id_type": "EIN"},
    ],
)
def test_exact_plan_scope(row, change):
    row["plans"][0].update(change)
    assert not pharmacy.project([row], {PID}, {"TX"})["sites"]


def test_conflicting_address_even_when_other_record_ineligible(row):
    duplicate = deepcopy(row)
    duplicate["npi"] = "1000000002"
    duplicate["last_updated_on"] = "2025-12-16"
    report = pharmacy.project([row, duplicate], {PID}, {"TX"})
    assert report["held"] == {"ambiguous site": 1, "date mismatch": 1}
    assert not report["sites"]


def test_network_alone_never_implies_retail(row):
    sites = pharmacy.project([row], {PID}, {"TX"})["sites"]
    retail = {"1000000001": [("TX", "Example", "78901", "EXAMPLE DRUGS")]}
    address = {NPI: [("TX", "123 Main St", "Example", "78901")]}
    assert len(sites) == 1
    assert pharmacy.screen(sites, {}, address)[0] == []
    assert pharmacy.screen(sites, retail, {})[0] == []
    assert pharmacy.screen(sites, retail, address)[0] == sites
    address[NPI].append(("TX", "123 Main St Unit 4", "Example", "78901"))
    assert pharmacy.screen(sites, retail, address)[0] == []


def test_name_mismatch_held(row):
    sites = pharmacy.project([row], {PID}, {"TX"})["sites"]
    assert pharmacy.screen(sites, {NPI: [("TX", "Example", "78901", "EXAMPLE")]}, {})[
        1
    ] == {"organization mismatch": 1}


def test_hash_before_decompression(tmp_path):
    cache = tmp_path / "cache.gz"
    cache.write_bytes(b"tamper")
    with pytest.raises(ValueError, match="cache drift"):
        pharmacy.read_cache(cache, "bad")
