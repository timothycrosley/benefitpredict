import duckdb

from scripts.marketplace_wellpoint_overlap import check


def test_hold_cross_group_with_biller_and_pos_only():
    db = duckdb.connect(config={"threads": 1})
    q = db.execute
    q(
        "create table support as select 'county' as county, 1 provider_id, 'x' as npi,'y' as billing_npi,1 provider_group_id,'99214' as code,'specialist' as role,18259 cents,'p' plan_id,'n' network"
    )
    q(
        "create table people as select 'county' as county,1 provider_id,'org' provider, 'city' as city"
    )
    q(
        "create table base as select county,plan_id,network,code,provider,city,role,cents,'digest' as source_sha from support join people using(county,provider_id)"
    )
    q(
        "create table providers as select * from (values (1,'x','y','npi'),(2,'x','z','npi'),(3,'x','y','npi'),(4,'x','y','npi'),(5,'x','y','npi'),(6,'x','y','npi')) p(provider_group_id,npi,tin,tin_type)"
    )
    q(
        "create table rate_providers as select provider_group_id,provider_group_id rate_group_id from providers"
    )
    q("""create table rates as select rate_group_id,'99214' billing_code,'CPT' billing_code_type,'professional' billing_class,'fee schedule' negotiated_type,
    case when rate_group_id=1 then 182.59 when rate_group_id=6 then 0.19 else 135.61 end negotiated_rate,
    case when rate_group_id=3 then '25' else '' end modifiers,
    case when rate_group_id=6 then 'both' else 'outpatient' end setting,
    'ffs' negotiation_arrangement,'9999-12-31' expiration_date,
    case when rate_group_id=4 then '10' when rate_group_id=1 then '11,10' else '11' end service_codes from rate_providers""")
    check(db, "digest")
    assert q("select other_group,other_cents from conflict order by 1").fetchall() == [
        (5, 13561),
        (6, 19),
    ]
    assert q("select * from rejected").fetchall() == q("select * from base").fetchall()
    db.close()
