import json

import duckdb
import pytest

from scripts.marketplace_billing_bundle import roster
from scripts.marketplace_billing_directory import match


@pytest.fixture
def db():
    with duckdb.connect() as conn:
        conn.execute("""create table registry as from (values
            ('1000000001','1','TX','48001','75001','Town',''),
            ('1000000002','2','TX','48001','75001','Town','Practice'),
            ('1000000003','1','TX','48001','75002','West',''),
            ('1000000004','1','TX','48003','75001','Town',''))
            t(npi,kind,state,county,postal,city,organization)""")
        conn.execute("""create table disclosed as from (values
            (1,'1000000001','1000000002','npi',''),
            (1,'1000000003','1000000002','npi',''),
            (1,'1000000004','1000000002','npi',''),
            (2,'1000000001','1000000002','ein',''),
            (3,'1000000001','1000000002','',''),
            (4,'1000000003','1000000002','npi',''),
            (5,'1000000001','1000000001','npi',''),
            (6,'1000000002','1000000002','npi',''))
            t(provider_group_id,npi,tin,tin_type,business_name)""")
        roster(conn, "TX")
        yield conn


def test_billing_npi_needs_explicit_type_and_local_clinician(db):
    assert db.execute(
        "select provider_group_id,npi from members order by npi"
    ).fetchall() == [(1, "1000000001"), (1, "1000000003")]


def test_only_current_participating_address_and_plan_year(db, tmp_path):
    plan = {
        "plan_id": "12345TX0010001",
        "plan_id_type": "HIOS-PLAN-ID",
        "years": [2027],
        "network_tier": "PARTICIPATING",
    }
    row = {
        "npi": "1000000001",
        "type": "INDIVIDUAL",
        "last_updated_on": "2026-12-17",
        "addresses": [{"state": "TX", "zip": "75001-0000", "city": "TOWN"}],
        "plans": [
            plan,
            dict(plan, plan_id="prior", years=[2026]),
            dict(plan, plan_id="other", network_tier="UNKNOWN"),
        ],
    }
    paths = []
    for i, r in enumerate(
        [
            row,
            dict(row, last_updated_on="2024-01-01"),
            dict(row, addresses=[{"state": "TX", "zip": "75002", "city": "Town"}]),
            dict(row, type="FACILITY"),
        ]
    ):
        path = tmp_path / f"{i}.json"
        path.write_text(json.dumps([r]))
        paths.append(str(path))
    match(db, paths)
    assert db.execute("select file,plan_id from listing").fetchall() == [
        ("0.json", plan["plan_id"])
    ]


def test_sample_networks_are_leads_only(tmp_path):
    import gzip

    from scripts.marketplace_billing_leads import sample

    path = tmp_path / "file.gz"
    assert sample(path)[0] == "missing file"
    path.write_bytes(b"invalid")
    assert sample(path)[0] == "unsupported format"
    row = {
        "network_name": ["One", "Two"],
        "tin": {"value": "1000000001", "type": "npi"},
    }
    path.write_bytes(gzip.compress(json.dumps(row).encode()))
    assert sample(path)[:3] == ("multiple networks", True, '["One", "Two"]')
    row["network_name"] = ["One"]
    row["tin"]["type"] = "ein"
    path.write_bytes(gzip.compress(json.dumps(row).encode()))
    assert sample(path)[0] == "no typed NPI in sample"
