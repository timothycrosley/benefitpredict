"""An example list is never a statistical denominator."""
import duckdb

from scripts.care_ranges import aggregate_sql, pack


def test_extremes_survive_sampling_and_median_includes_every_rate():
    db = duckdb.connect()
    db.execute("""create table evidence as
        select i as id, 'WA' as state, i as price from range(1,1001) t(i)
        union all select 1001, 'TX', 90000000""")
    rows = {i: {'price': i} for i in range(1,1001)}
    rows[1001] = {'price': 90000000}
    states = {state: pack(stats, rows) for state, *stats in db.execute(aggregate_sql('state', 32)).fetchall()}
    assert states['WA']['count'] == 1000
    assert states['WA']['mid'] == 500.5
    assert len(states['WA']['rows']) <= 34
    assert {1,1000} <= {row['price'] for row in states['WA']['rows']}
    assert states['TX']['rows'] == [{'price': 90000000}]
    [(country, *stats)] = db.execute(aggregate_sql("'US'", 32)).fetchall()
    us = pack(stats, rows)
    assert country == 'US'
    assert us['mid'] == 501
    assert us['high'] == 90000000
    assert sum(us['bins'].values()) == 1001


def test_drug_facts_require_one_product_and_unit_and_ignore_descriptor_text():
    from scripts.care_labels import drug_facts

    rows = [
        ['J1234', 'unused descriptor', '', '', 'Example', '5 MG'],
        ['J1234', 'another descriptor', '', '', 'Example', '5 MG'],
        ['J2345', '', '', '', 'Example', '1 ML'],
        ['J2345', '', '', '', 'Other', '1 ML'],
        ['J3456', '', '', '', 'Example', '1 MG'],
        ['J3456', '', '', '', 'Example', '2 MG'],
        ['D1234', '', '', '', 'Excluded', '1 MG'],
        ['12345', '', '', '', 'Excluded', '1 MG'],
    ]
    assert drug_facts(rows) == {'J1234': ['Example', 'per 5 mg']}
