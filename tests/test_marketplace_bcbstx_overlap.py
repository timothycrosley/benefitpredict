import duckdb

from scripts.marketplace_bcbstx_overlap import conflicts, role_pos


def test_intersect_role_before_pos():
    assert role_pos(
        "99204", "specialist", "05,06,07,08,11,17,19,20,22,23,24,50,57,58,62,66,72,81"
    ) == ["11"]
    assert not role_pos("99204", "specialist", "05,06,07,08,19,22,23,24,57,58,62,66")
    assert not role_pos("99204", "primary", "11")


def test_multiple_rates_and_billers():
    with duckdb.connect(config={"threads": 1}) as db:
        db.execute("""
        create table needed as select 1 npi,2 bill,3 provider_group_id,'99204' code,12070 cents,'48201' county,['11'] scope;
        create table selected(npi int,bill int,provider_group_id int);
        insert into selected values (1,2,3),(1,2,4),(1,6,5),(7,2,6);
        create table links(provider_group_id int,rate_group_id int);
        insert into links values (3,10),(3,11),(4,12),(4,13),(5,14),(6,15);
        create table valid(rate_group_id int,code varchar,places varchar,other_cents int,expires date,kind varchar);
        insert into valid select i,'99204',if(i=11,'19,22','11,22'),if(i=10,12070,9000+i),date '2999-12-31','CPT' from range(10,16) t(i);
        """)
        conflicts(db)
        assert db.execute(
            "select other_rate,overlapping from overlap order by other_rate"
        ).fetchall() == [(12, ["11"]), (13, ["11"])]
