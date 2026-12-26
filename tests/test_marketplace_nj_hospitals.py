import gzip
import json
import sqlite3
from pathlib import Path

import pytest

from scripts import marketplace_nj_hospitals as nj


def test_exact_legal_equivalence_only():
    assert nj.legal("DEBORAH HEART & LUNG CENTER") == nj.legal(
        "Deborah Heart and Lung Center"
    )
    assert nj.legal("SAINT CLARE S") == nj.legal("Saint Clare's LLC")
    assert nj.legal("Virtua Willingboro Hospital Inc.") == nj.legal(
        "Virtua Willingboro Hospital"
    )
    assert nj.legal("Beth Israel Medical Ctr") != nj.legal("Beth Israel Medical Center")
    assert nj.legal("Hospital at Rahway") != nj.legal("Hospital Rahway")


def test_exact_street():
    a = {
        "state": "NJ",
        "address": "218a Sunset Rd",
        "zip": "08046",
        "city": "Willingboro",
    }
    assert nj.address(a, "218A SUNSET RD", "WILLINGBORO", "08046")
    assert not nj.address(a, "218 SUNSET RD", "WILLINGBORO", "08046")
    assert not nj.address(a, "218A SUNSET RD", "WILLINGBORO", "08047")


def test_billing_npi_network_ein(monkeypatch, tmp_path):
    path = tmp_path / "test.gz"
    monkeypatch.setattr(nj, "RAW", path)
    groups = [
        {
            "network_name": [nj.NETWORK],
            "provider_group_id": k,
            "provider_groups": [
                {
                    "npi": [n],
                    "tin": {
                        "type": "ein",
                        "value": "123456789",
                        "business_name": "Hospital",
                    },
                }
            ],
        }
        for k, (n, _) in nj.GROUPS.items()
    ]

    def check(rows):
        path.write_bytes(
            gzip.compress(
                json.dumps({"provider_references": rows, "in_network": []}).encode()
            )
        )
        return nj.raw_groups()

    assert len(check(groups)) == 3
    with pytest.raises(ValueError):
        check(groups + [groups[0]])
    with pytest.raises(ValueError):
        check([groups[0] | {"network_name": ["other"]}, *groups[1:]])
    groups[0]["provider_groups"][0]["tin"]["type"] = "npi"
    with pytest.raises(ValueError):
        check(groups)


def test_product_only_and_dates():
    entity = "United-Healthcare-Insurance-Company"
    url = "https://example.org/_NJNETWORKEXGN_in-network-rates.json.gz"
    p = {
        "plan_id": nj.PRODUCT,
        "plan_name": "New-Jersey-Provider-Network",
        "issuer_name": entity,
        "plan_market_type": "individual",
        "plan_id_type": "HIOS",
    }
    index = {
        "last_updated_on": "2027-01-01",
        "reporting_entity_name": entity,
        "reporting_structure": [
            {"reporting_plans": [p], "in_network_files": [{"location": url}]}
        ],
    }
    nj.product_route(index, url)
    with pytest.raises(ValueError):
        nj.product_route(index | {"last_updated_on": "2026-01-01"}, url)
    p["plan_id"] += "0002"
    with pytest.raises(ValueError):
        nj.product_route(index, url)


def test_resume_private_only(monkeypatch):
    db = sqlite3.connect(":memory:")
    db.executescript(
        "create table imported(name primary key,version);create table source(url,sha,primary key(url,sha));"
    )
    nj.apply(db, None)

    def fixture(conn, path):
        assert path == Path("checked")
        return (
            [("c", "local", "id", "n", "code", 100, 1, "sha", "{}")],
            [("id", "c", "m", "code", "held")],
            [("url", "sha")],
        )

    monkeypatch.setattr(nj, "audit", fixture)
    nj.apply(db, "checked")
    nj.apply(db, None)
    for table in ("nj_hospital_evidence", "nj_hospital_held", "source"):
        assert db.execute("select count(*) from " + table).fetchone() == (1,)
