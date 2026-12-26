import duckdb

from scripts.marketplace_ambetter_ranges_tx import conflict_table


def test_conflict_scope():
    with duckdb.connect(config={"threads": 1}) as db:
        db.execute("""create table orig as select 'n' npi,'b' bill,'99213' code,10 gid,9200 cents,['11'] needed,'outpatient' setting;
        create table tied as select 'n' npi,'b' bill,10 gid;
        create table raw_rates as select 10 gid,'99213' code,9200 cents,'11' places,'outpatient' setting,'negotiated' kind,'ffs' arrangement,'12/31/9999' expires,true exact,false conditions,1 multiplicity;
        insert into tied values ('n','b',11),('n','b',12),('n','other',13),('different','b',14),('n','b',15);
        """)
        db.execute("""insert into raw_rates
          select 11,code,8000,'22',setting,kind,arrangement,expires,exact,conditions,multiplicity from raw_rates where gid=10
          union all select 12,code,9200,places,setting,kind,arrangement,expires,exact,conditions,multiplicity from raw_rates where gid=10
          union all select 13,code,7300,places,setting,kind,arrangement,expires,exact,conditions,multiplicity from raw_rates where gid=10
          union all select 14,code,6900,places,setting,kind,arrangement,expires,exact,conditions,multiplicity from raw_rates where gid=10
          union all select 15,code,5500,places,setting,kind,arrangement,expires,exact,true,multiplicity from raw_rates where gid=10""")
        conflict_table(db)
        assert db.execute(
            "select original,same_bill_amounts,npi_amounts,same_bill_terms from audited"
        ).fetchone() == (1, 1, 2, 2)
        db.execute(
            "drop table alternatives; drop table audited; update raw_rates set places='11,22' where gid=11"
        )
        conflict_table(db)
        assert db.execute(
            "select same_bill_amounts,npi_amounts from audited"
        ).fetchone() == (2, 3)
