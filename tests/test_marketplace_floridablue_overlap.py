import duckdb
import pytest

from scripts.marketplace_floridablue_overlap import screen


@pytest.fixture
def panel():
    with duckdb.connect(config={"threads": 1}) as d:
        d.execute("""
        create table providers(npi varchar,provider_group_id int,tin varchar,tin_type varchar);
        create table published(county varchar,provider_id int,provider varchar,city varchar);
        create table supported(plan_id varchar,county varchar,provider_id int,npi varchar,code varchar,
           role varchar,provider_group_id int,rate_group_id int,cents int,service_codes varchar,setting varchar);
        create table rate_providers(provider_group_id int,rate_group_id int);
        create table rates(rate_group_id int,billing_code varchar,billing_code_type varchar,
           negotiated_rate double,service_codes varchar,setting varchar,expiration_date varchar,
           billing_class varchar,negotiated_type varchar,negotiation_arrangement varchar,modifiers varchar);
        insert into providers values ('1',1,'12-3456789','ein'),('2',2,'123456789','ein');
        insert into published values ('001',1,'Clinic','Town');
        insert into supported values ('A','001',1,'1','99213','office',1,11,8500,'CSTM-00','both');
        insert into rate_providers values(1,11),(2,12);
        insert into rates values (11,'99213','CPT',85,'CSTM-00','both','9999-12-31','professional','negotiated','ffs',''),
           (12,'99213','CPT',85,'11','outpatient','12/31/2027','professional','negotiated','ffs','');
        """)
        yield d


@pytest.mark.parametrize(
    "change",
    [
        "negotiated_rate=86",
        "negotiated_rate=NULL",
        "negotiated_rate=0",
        "expiration_date='invalid'",
    ],
)
def test_specific_pos_other_npi_same_ein(panel, change):
    assert screen(panel) == {"links": 1, "pairs": 1, "units": 1, "amounts": 1}
    panel.execute(f"update rates set {change} where rate_group_id=12")
    with pytest.raises(ValueError, match="Conflicting Florida billing"):
        screen(panel)


def test_duplicate_group_not_discarded(panel):
    panel.execute(
        "insert into rates select * replace(88 as negotiated_rate) from rates where rate_group_id=11"
    )
    with pytest.raises(ValueError, match="Conflicting Florida billing"):
        screen(panel)


@pytest.mark.parametrize(
    "condition",
    [
        "expiration_date='2026-12-31'",
        "modifiers='25'",
        "billing_class='institutional'",
        "setting='inpatient'",
    ],
)
def test_unrelated_terms(panel, condition):
    panel.execute(
        f"update rates set negotiated_rate=83,{condition} where rate_group_id=12"
    )
    assert screen(panel)["units"] == 1


def test_parent_group_and_source_required(panel):
    panel.execute("delete from rate_providers where provider_group_id=1")
    with pytest.raises(ValueError, match="Missing universal"):
        screen(panel)


def test_display_name_not_unique_billing(panel):
    panel.execute("""update providers set tin='123456780' where provider_group_id=2;
        insert into supported select * replace('2' as npi,2 as provider_group_id,12 as rate_group_id) from supported""")
    with pytest.raises(ValueError, match="Conflicting displayed"):
        screen(panel)
