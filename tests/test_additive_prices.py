"""Offline pricing export contract with fabricated plan and directory records."""

import gzip
import json

import duckdb
import pytest

from scripts import additive_prices as prices


@pytest.fixture
def db():
    with duckdb.connect(config=prices.CFG) as d:
        d.execute("""create table original as select 'NH' as state,2027 as "year",
        '33001' as county,'11111NH0000002' as plan_id,'test1' as network,'99213' as code,
        'Clinic*1234' as provider,'Concord' as city,'negotiated' as basis,'primary' as role,
        '' as modifier,11000 as cents,date '2026-12-01' as snapshot,date '2026-12-04' as directory_date,
        repeat('a',64) as source_sha,'professional' as billing_class,'outpatient' as setting,
        'plan' as disclosure_level,null::date as expiration_date,null::varchar as service_codes""")
        d.execute("""create table service_index as select state,year,county,plan_id,network,code,
        source_sha as source_digests,'exact' as route,true as direct_match,false as inferred_product,
        true as direct_negotiated from original""")
        yield d


def test_all_terms_roundtrip(db, tmp_path):
    db.execute("""create temp table seed as select * from original; insert into original select * from seed
    union all select * replace(12000 as cents) from seed
    union all select * replace('11111NH0000001' as plan_id) from seed
    union all select * replace('11111NH0000003' as plan_id,'product' as disclosure_level,
        'fee schedule' as basis,date '9999-12-31' as expiration_date,'11, 22' as service_codes) from seed
    union all select * replace('11111NH0000003' as plan_id,'product' as disclosure_level,
        'Clinic *DNU' as provider) from seed""")
    db.execute("""create temp table ids as select * from service_index; insert into service_index select * replace('11111NH0000001' as plan_id) from ids
        union all select * replace('11111NH0000003' as plan_id,false as direct_match,
        true as inferred_product,'family' as route,false as direct_negotiated) from ids""")
    counts = prices.qualify(db, "NH", [])
    stat = prices.export(db, tmp_path, "NH", counts)
    assert stat["plan_rows"] == 3 and stat["plan_services"] == 2
    assert stat["product_rows"] == stat["held_label"] == stat["deduplicated"] == 1
    item = stat["counties"]["33001"]
    path = prices.checked(tmp_path / item["path"], item["sha256"])
    chunk = json.loads(gzip.decompress(path.read_bytes()))
    assert chunk["fields"] == prices.WEB
    assert item["groups"] == len(chunk["rows"]) == 3
    expanded = []
    for plans, *fields in chunk["rows"]:
        assert plans == sorted(set(plans))
        assert fields[2] == "Clinic"
        expanded.extend(
            (chunk["state"], chunk["year"], chunk["county"], plan, *fields)
            for plan in plans
        )
    assert len(expanded) == len(set(expanded)) == item["rows"] == 4
    persisted = db.read_parquet(
        prices.checked(tmp_path / stat["parquet"], stat["sha256"])
    )
    assert persisted.columns == prices.COLUMNS
    assert sorted(expanded) == sorted(
        tuple(str(v) if hasattr(v, "isoformat") else v for v in row)
        for row in persisted.fetchall()
    )
    assert any(row[-2:] == ("9999-12-31", "11, 22") for row in expanded)
    assert any(row[-2:] == (None, None) for row in expanded)


@pytest.mark.parametrize(
    "expr,error",
    [
        ("route='product'", "Ambiguous service"),
        ("inferred_product=true", "Ambiguous service"),
        ("direct_negotiated=false", "Unverified price"),
        ("source_digests=repeat('b',64)", "Unverified price"),
        ("source_digests=source_digests||','||repeat('b',64)", "Missing route"),
        ("county='33003'", "Unverified price"),
    ],
)
def test_direct_route_exactness(db, expr, error):
    db.execute("update service_index set " + expr)
    with pytest.raises(ValueError, match=error):
        prices.qualify(db, "NH", [])


@pytest.mark.parametrize(
    "expr,error",
    [
        ("provider='Clinic 0012345678'", "Unsafe display"),
        ("city='<script>'", "Unsafe display"),
        ("provider='DNU'", "Direct link lost"),
        ("modifier='25'", "Invalid price"),
        ("setting=NULL", "Invalid price"),
        ("expiration_date=date '2026-12-31'", "Invalid price"),
        ("directory_date=NULL", "Invalid price"),
        ("cents=0", "Invalid price"),
    ],
)
def test_unreviewed_input_rejected(db, expr, error):
    db.execute("update original set " + expr)
    with pytest.raises(ValueError, match=error):
        prices.qualify(db, "NH", [])
