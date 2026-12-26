import sqlite3

import duckdb
import pytest

from scripts.marketplace_ambetter_choices import count_panel, credit


def test_scoped_counts():
    with duckdb.connect(config={"threads": 1}) as d:
        d.execute(
            "create table decisions(plan_id varchar,county varchar,provider varchar,city varchar,role varchar,code varchar,cents bigint,service_codes varchar,agrees boolean,org varchar,npi varchar)"
        )
        rows = [
            (
                "p",
                "01001",
                "name",
                "town",
                "primary",
                "99213",
                1000,
                "11",
                True,
                "t123456780",
                "1234567890",
            )
        ]
        for index, changes in enumerate(
            [
                {},
                {10: "1234567891"},
                {0: "other"},
                {1: "01003"},
                {4: "specialist"},
                {6: 0},
                {7: "22"},
                {8: False},
                {9: "not-ein"},
                {10: ""},
                {7: "22,11"},
                {2: "unsafe"},
                {2: "missing"},
            ],
            1,
        ):
            row = list(rows[0])
            row[9] = f"t{123456780 + index}"
            row[2] = str(index)
            for i, v in changes.items():
                row[i] = v
            rows.append(tuple(row))
        rows.append(rows[0][:-1] + ("1000000000",))
        rows.append(rows[1][:6] + (1100,) + rows[1][7:])
        d.executemany("insert into decisions values(?,?,?,?,?,?,?,?,?,?,?)", rows)
        d.execute("create table safe as from decisions where provider<>'unsafe'")
        d.execute("create table retained as from decisions where provider<>'missing'")
        results = count_panel(d)
        assert ("p", "01001", "99213", 3) in results


def test_requires_matching_unit_and_listing():
    db = sqlite3.connect(":memory:")
    db.executescript("""
    create table current_basket as select 'IA' state,'19001' county,'plan' plan,'n' network,1 current_services,0 three_negotiated_floor;
    create table listing_quality as select state,county,plan,0 choices from current_basket;
    create table rate_overlap_hold as select state,county,plan plan_id,network from current_basket;
    create table product_unit as select state,county,plan,network,'99213' code,'sha' sha,3 price_links,'negotiated' basis from current_basket;
    """)
    db.executescript("""
    insert into rate_overlap_hold values ('IA','19001','other','x');
    insert into product_unit values ('IA','19001','other','x','99213','other',3,'negotiated');
    """)
    panels = {"IA": {"digest": "sha", "network": "n"}}
    data = {"IA": {"units": 1, "supported": 1, "three": [("plan", "19001", "99213")]}}
    assert credit(db, data, panels) == credit(db, data, panels)
    assert db.execute(
        "select three_negotiated_floor,current_services from current_basket"
    ).fetchone() == (1, 1)
    db.execute(
        "insert into product_unit values ('IA','19001','plan','n','99213','other',3,'negotiated')"
    )
    with pytest.raises(ValueError, match="Unmatched product evidence"):
        credit(db, data, panels)
    db.execute("delete from product_unit where network='n' and sha='other'")
    db.execute("update product_unit set code='12345'")
    with pytest.raises(ValueError, match="Unmatched product evidence"):
        credit(db, data, panels)
