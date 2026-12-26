import duckdb
import pytest

from scripts.marketplace_oscar_residual import choices, isolate


@pytest.fixture
def db():
    with duckdb.connect(config={"threads": 1}) as d:
        d.execute("""create table billing as select '01001' county,i provider_id,'Practice '||i provider,'City' city,'t'||(123456780+i) org from range(1,5) t(i);
          create table reviewed as select county,provider_id,'P' plan_id,'99213' code,'primary' as role,1200 cents,'11' service_codes,
           date '2028-01-01' expires,date '2026-12-01' as_of,substring(org,2) ein,true agrees from billing;
          create table panel as select county,plan_id,provider,city,code,role,cents,service_codes,expires expiration_date,as_of directory_date
             from reviewed join billing using(county,provider_id)""")
        yield d


def test_display_ambiguity_and_identity(db):
    db.execute("update billing set provider='Practice 1' where provider_id=2")
    db.execute("update panel set provider='Practice 1' where provider='Practice 2'")
    db.execute("update reviewed set ein='222222222' where provider_id=3")
    isolate(db)
    assert db.execute("select provider from retained").fetchall() == [("Practice 4",)]
    assert db.execute("select count(*) from rejected").fetchone() == (3,)


def test_rejection_and_floor(db):
    db.execute("update reviewed set agrees=false where provider_id=1")
    isolate(db)
    assert choices(db) == [("P", "01001", "99213")]


def test_no_custom_pos_credit(db):
    db.execute("update reviewed set service_codes='CSTM-00' where provider_id<3")
    db.execute(
        "update panel set service_codes='CSTM-00' where provider in ('Practice 1','Practice 2')"
    )
    isolate(db)
    assert not choices(db)


def test_unmatched_parent_rejected(db):
    db.execute("update panel set cents=1400 where provider='Practice 4'")
    with pytest.raises(ValueError, match="Unreproduced"):
        isolate(db)
