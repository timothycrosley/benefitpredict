"""Synthetic fixtures only. No private observations required."""

import hashlib
import json
import sqlite3
from contextlib import closing

import duckdb
import pytest

from benefitpredict.alternatives import historical_alternatives
from scripts.marketplace_alternative_coverage import compare


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_alternatives(tmp_path):
    p = tmp_path / "AL.parquet"
    with duckdb.connect(config={"threads": 1}) as d:
        d.execute(
            """copy (select 'AL' panel,'AL' state,'route' network,'digest' source_sha,
        14 provider_group_id,1 rate_group_id,'12345AL0010001' plan_id,'01001' county,'99213' code,
        pos,'primary' as role,org,'123' npi,'11,22' original_places,10000 cents,
        [10000,12000] raw_cents,'retained catalog' review,['Exchange'] network_labels,
        date '2026-11-01' snapshot,date '2026-12-01' as_of,date '9999-12-31' expires,
        'multiple observed amounts' status,true shared_label,false different_prices,
        'product inference' plan_scope,'historical' time_scope,'unverified' service_site,
        false patient_estimate,allowed role_place,0 as "unknown",false displayable
        from (values ('bill-A','11',true),('bill-B','11',true),('bill-C','22',true),('bill-D','11',false)) x(org,pos,allowed))
        to ? (format parquet)""",
            [str(p)],
        )
        d.read_parquet(str(p)).create_view("a")
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript("""
              create table current_basket as select 'AL' state,'01001' county,'12345AL0010001' plan,'route' network,0 current_services,0 inferred_product,0 services;
              create view product_unit as select *, '99213' code from current_basket where 0;
              create view reviewed_product_unit as select * from product_unit;
              create table observation_review as select * from product_unit;
              """)
            assert compare(d, db, ["route"])["missing_multiple"] == (1, 1, 1, 1)
            db.execute(
                "insert into observation_review select *,'99213' from current_basket"
            )
            assert compare(d, db, ["route"])["missing_multiple"] == (0, 0, 0, 0)
    manifest = tmp_path / "report.json"
    manifest.write_text(
        json.dumps(
            {
                "AL": {
                    "network": "route",
                    "source": "digest",
                    "url": "example",
                    "sha": digest(p),
                    "raw": "proof",
                }
            }
        )
    )
    args = {
        "folder": tmp_path,
        "plan_id": "12345AL0010001",
        "county": "01001",
        "code": "99213",
        "pos": "11",
        "report_sha256": digest(manifest),
    }
    rows = historical_alternatives(**args)
    assert [r["billing_reference"] for r in rows] == [1, 2]
    assert all(
        "org" not in r
        and r["observed_cents"] == [10000, 12000]
        and not r["patient_estimate"]
        for r in rows
    )
    assert not historical_alternatives(**(args | {"code": "99214"}))
    with pytest.raises(ValueError, match="explicit POS"):
        historical_alternatives(**(args | {"pos": "00"}))
    p.write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest"):
        historical_alternatives(**args)
