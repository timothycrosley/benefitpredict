"""An example list is never a statistical denominator."""
import duckdb

from scripts.care_ranges import aggregate, pack


def test_extremes_survive_sampling_and_median_includes_every_rate():
    db = duckdb.connect()
    db.execute("""create table evidence as
        select i as id, 'WA' as state, i as price from range(1,1001) t(i)
        union all select 1001, 'TX', 90000000""")
    rows = {i: {'price': i} for i in range(1,1001)}
    rows[1001] = {'price': 90000000}
    states = {state: pack(stats, rows) for state, *stats in aggregate(db, 'state', 'true')}
    assert states['WA']['count'] == 1000
    assert states['WA']['mid'] == 500.5
    assert len(states['WA']['rows']) <= 34
    assert {1,1000} <= {row['price'] for row in states['WA']['rows']}
    assert states['TX']['rows'] == [{'price': 90000000}]
    [(country, *stats)] = aggregate(db, "'US'", 'true')
    us = pack(stats, rows)
    assert country == 'US'
    assert us['mid'] == 501
    assert us['high'] == 90000000
    assert sum(us['bins'].values()) == 1001
