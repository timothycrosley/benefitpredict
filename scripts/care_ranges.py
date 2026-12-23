"""Build local R2 candidates from released nationwide Parquet.

Use an empty, ignored staging directory on the verified data volume. No uploads.
"""
import argparse
import itertools
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def aggregate_sql(keys, size):
    # Keep the two actual endpoint records even when neither was sampled.
    # Log-price bins have fixed edges in cents so summaries share a scale.
    return f"""
        select {keys}, count(*) as n, min(price) as low, median(price) as mid,
               max(price) as high, histogram(floor(8*log10(price))::int) as bins,
               arg_min(id,price) as lo, arg_max(id,price) as hi, arg_min(id,hash(id),{size}) as sample
        from evidence group by all"""


def pack(values, witnesses):
    count, low, mid, high, bins, first, last, sample = values
    rows = [witnesses[i] for i in dict.fromkeys([first, last, *sample])]
    assert rows[0]['price'] == low and max(row['price'] for row in rows) == high
    assert sum(bins.values()) == count
    return dict(count=count, low=low, mid=mid, high=high, bins=bins, rows=rows)


def build(wa, release, stage):
    import duckdb

    # Never reuse summaries from a different release or include WA twice.
    markets = {p.parent.name for p in release.glob('*/prices.parquet')}
    if len(markets) != 50 or 'WA' in markets or any(
            {p.parent.name for p in release.glob('*/' + table + '.parquet')} != markets
            for table in ('plans', 'providers')):
        raise ValueError("Expected matching Parquet tables for 49 states and DC")
    stage.mkdir(parents=True, exist_ok=False)
    db = duckdb.connect(str(stage / 'scratch.db'), config={
        'threads': 10, 'memory_limit': '32GB', 'temp_directory': str(stage / 'temp')})
    db.execute("set preserve_insertion_order=false")
    db.execute("set enable_progress_bar=false")
    db.execute("create temp table counties(county varchar, fips varchar)")
    db.executemany("insert into counties values (?,?)", [
        (name.removesuffix(' County'), fips) for path, name, _, fips in
        (line.split('|') for line in (ROOT / 'site/zip-areas.txt').read_text().splitlines())
        if path.startswith('wa/')])
    for name in ['prices', 'providers', 'plans']:
        db.read_parquet(str(wa / (name + '.parquet'))).create_view('wa_' + name)
        db.read_parquet(str(release / '*' / (name + '.parquet')), filename=True).create_view(name)
    print('Reading prices')
    db.execute("""create table evidence as
      select row_number() over () as id, * from (
        select split_part(filename,'/',-2) as state, county, code, network, provider_id,
            unnest(cents) as price, case when basis='fee schedule' then 'fee'
            when basis='derived' then 'derived' when role='facility' then 'facility'
            else 'negotiated' end as kind,
            scope='provider scope unverified' or basis='fee schedule' as schedule
        from prices
        where basis in ('fee schedule','derived','negotiated')
        union all
        select 'WA', fips, code, network, provider_id, unnest(cents), 'negotiated', false
        from wa_prices join counties using(county) where basis='negotiated'
      ) t where price>0 and not regexp_matches(code,'^D[0-9]{4}')""")
    print(db.execute("select kind,count(*) from evidence group by kind").fetchall())
    for table, keys, size in [
            ('nation', 'kind', 32), ('states', 'kind,state', 32),
            ('services', 'kind,code', 32), ('regional', 'kind,code,state', 6),
            ('locality', 'kind,state,county', 24), ('markets', 'kind,state,county,network', 16)]:
        print(table)
        db.execute(f"create table {table} as " + aggregate_sql(keys, size))
    print('Selecting examples')
    ids = ' union all '.join(f'select unnest([lo,hi] || sample) as id from {table}'
        for table in ('nation','states','services','regional','locality','markets'))
    db.execute(f"""create table examples as
       select e.*, p.provider, p.city from
       (select * from evidence semi join ({ids}) using(id)) e join (
       select split_part(filename,'/',-2) as state, county, provider_id, provider, city from providers
       union all select 'WA', fips, provider_id, provider, city from wa_providers join counties using(county)
       ) p using(state,county,provider_id)""")
    export(db, stage)
    (stage / "stats.json").write_text(json.dumps(coverage(db)))
    db.close()


def coverage(db):
    # Count all downloadable codes, including WA amounts outside the explorer.
    db.execute("""create temp view published as
        select split_part(filename,'/',-2) as state,county,network,code from prices
        union all select 'WA',county,network,code from wa_prices""")
    codes = db.execute("select count(distinct code) from published").fetchone()[0]
    db.execute("create temp table places as select distinct state,county,network from published")
    counties = db.execute("select count(distinct (state,county)) from places").fetchone()[0]
    matches = db.execute("""select state, count(distinct plan_id) from (
        select split_part(filename,'/',-2) as state,county,network,plan_id from plans where year=2027
        union all select 'WA',county,network,plan_id from wa_plans where year=2027
        ) semi join places using(state,county,network) group by state""").fetchall()
    return dict(codes=codes, counties=counties, markets=sorted(s for s, _ in matches),
                linked=sum(n for _, n in matches))


def export(db, stage):
    out = stage / 'US'
    out.mkdir()

    def write(key, data):
        if not re.fullmatch(r'all|[A-Z0-9-]+|[0-9]{5}/all', key):
            raise ValueError(key)
        target = out / (key + '.json')
        target.parent.mkdir(exist_ok=True)
        target.write_text(json.dumps(data, separators=(',', ':'), allow_nan=False))

    def rows(sql):
        cursor = db.execute(sql)
        while batch := cursor.fetchmany(10000):
            yield from batch

    # Resolve names only for the retained examples, after computing statistics.
    witnesses = {}
    for i, state, county, code, network, price, kind, name, city, schedule in rows("""
        select id,state,county,code,network,price,kind,provider,city,schedule from examples"""):
        # A directory entry does not tie a network schedule to a service location.
        if schedule:
            name, city = ('Network fee schedule' if kind == 'fee' else 'Network price'), ''
        witnesses[i] = dict(state=state, county=county, code=code, network=network,
                            price=price, kind=kind, name=name, city=city)
        if schedule:
            witnesses[i]['schedule'] = True
    print(len(witnesses), 'examples')
    summaries = rows("""
        select 'all' as code,kind,'US' as state,* exclude(kind) from nation
        union all select 'all',kind,state,* exclude(kind,state) from states
        union all select code,kind,'US',* exclude(code,kind) from services
        union all select code,kind,state,* exclude(code,kind,state) from regional
        order by code""")
    codes = 0
    for code, group in itertools.groupby(summaries, lambda r: r[0]):
        data = {}
        for _, kind, state, *stats in group:
            data.setdefault(kind, {})[state] = pack(stats, witnesses)
        for regions in data.values():
            us = regions['US']
            states = [v for k, v in regions.items() if k != 'US']
            assert sum(v['count'] for v in states) == us['count']
            assert min(v['low'] for v in states) == us['low']
            assert max(v['high'] for v in states) == us['high']
        write(code, data)
        codes += code != 'all'
    print(codes, 'services')

    counties = {line.split('|')[3]: {'plans': {}} for line in
                (ROOT / 'site/zip-areas.txt').read_text().splitlines()}
    for county, year, plan, network, evidence in rows("""
        select county,year,plan_id,network,evidence from plans where network is not null
        union all select fips,year,plan_id,network,'' from wa_plans join counties using(county)"""):
        key = str(year) + '/' + plan
        counties.setdefault(county, {'plans': {}})['plans'][key] = [network, evidence]
    for county, kind, network, *stats in rows("""
        select county,kind,'all',* exclude(county,kind,state) from locality
        union all select county,kind,network,* exclude(county,kind,state,network) from markets"""):
        counties.setdefault(county, {'plans': {}}).setdefault(network, {})[kind] = pack(stats, witnesses)
    for county, data in counties.items():
        write(county + '/all', data)
    print(len(counties), 'counties')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    for option in ('wa', 'release', 'stage'):
        parser.add_argument('--' + option, required=True, type=Path)
    build(**vars(parser.parse_args()))
