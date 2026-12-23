import duckdb

from scripts.national_coverage import coverage


def test_mixed_county_evidence_and_prior_year():
    with duckdb.connect() as db:
        db.execute("""create table plans as select * from (values
          (2026,'a','1','old','exact'),
          (2027,'a','1','a','network-name match'),
          (2027,'a','2','b','exact'),
          (2027,'a','3','b','exact'),
          (2027,'b','1','a','inferred county schedule'),
          (2027,'c','2','a','exact'),
          (2026,'c','1','old','exact')
        ) t(year,plan_id,county,network,evidence)""")
        db.execute("""create table prices as select * from (values
          ('1','old'),('1','a'),('1','a'),('2','b')
        ) t(county,network)""")
        assert coverage(db, {"a": 7, "b": 11, "c": 99}) == {
            "priced_2026": 2,
            "exact_2027": 1,
            "inferred_only_2027": 1,
            "county_plan_pairs_2027": 5,
            "priced_pairs_2027": 3,
            "exact_member_months": 7,
            "inferred_only_member_months": 11,
        }
