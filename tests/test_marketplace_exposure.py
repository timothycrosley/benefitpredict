import sqlite3

from scripts.marketplace_exposure import measure


def test_portals_denials_and_duplicate_routes_are_not_additive():
    with sqlite3.connect(":memory:") as db:
        db.executescript("""
          create table failure(url,reason,at);
          create table attempts(url,reason);
          create table classification(url,category);
          create table routes(plan,url);
          create table current_basket(state,plan,canonical_plan,county,current_services,weight);
          insert into failure values('a','unsupported format',null),('b','unsupported format',10),
              ('c','missing file','2026-12-24T23:15:00-08:00'),('d','timeout',null);
          insert into attempts values('a','access restriction');
          insert into classification values('b','portal');
          insert into routes values('p','a'),('p','a'),('p','b'),('p','c'),('q','b');
          insert into current_basket values('NV','p','p','32001',0,5),
              ('NV','p','split','32003',0,7),('NV','q','q','32001',2,8);
        """)
        result = measure(db)
        assert result["medical_union"] == {
            "plans": 1,
            "listings": 1,
            "empty": 1,
            "empty_proxy": 5,
        }
        rows = {row["category"]: row for row in result["categories"]}
        assert rows["portal"]["listings"] == 2
        assert rows["access restriction"]["latest_attempt_date_utc"] is None
        assert rows["missing file"]["latest_attempt_date_utc"] == "2026-12-25"
        assert rows["timeout"]["empty"] == 0
        assert rows["missing file"]["empty"] == 1
