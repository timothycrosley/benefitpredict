"""Build local R2 candidates from public provider groups and the released WA Parquet.

Use an empty, ignored staging directory on the verified data volume. No uploads.
"""
import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def aggregate(db, keys, condition):
    # Keep the two actual endpoint records even when neither was sampled.
    # Log-price bins have fixed edges in cents so summaries share a scale.
    return db.execute(f"""
        select {keys}, count(*), min(price), median(price), max(price),
               histogram(floor(8*log10(price))::int),
               arg_min(id, price), arg_max(id, price), arg_min(id, hash(id), 32)
        from evidence where {condition} group by all
    """).fetchall()


def pack(values, witnesses):
    count, low, mid, high, bins, first, last, sample = values
    rows = [witnesses[i] for i in dict.fromkeys([first, last, *sample])]
    assert rows[0]['price'] == low and max(row['price'] for row in rows) == high
    assert sum(bins.values()) == count
    return dict(count=count, low=low, mid=mid, high=high, bins=bins, rows=rows)


def build(wa, stage):
    import duckdb

    stage.mkdir(parents=True, exist_ok=True)
    out = stage / 'US'
    out.mkdir()
    groups = stage / 'groups.ndjson'
    with groups.open('xb') as stream:
        subprocess.run(['node', ROOT / 'scripts/care_evidence.mjs'], stdout=stream, check=True)
    db = duckdb.connect(config={'threads': 4, 'memory_limit': '6GB', 'temp_directory': str(stage / 'scratch')})
    db.execute("set preserve_insertion_order=false")
    db.execute("create table counties(county varchar, fips varchar)")
    db.executemany("insert into counties values (?,?)", [
        (name.removesuffix(' County'), fips) for path, name, _, fips in
        (line.split('|') for line in (ROOT / 'site/zip-areas.txt').read_text().splitlines())
        if path.startswith('wa/')])
    for name in ['prices', 'providers', 'plans']:
        db.read_parquet(str(wa / (name + '.parquet'))).create_view(name)
    db.execute("""create table evidence as
      select row_number() over () as id, * from (
        select state, county, code, network, price, name, city, postal, kind
        from read_json(?, format='newline_delimited', columns={
          state:'VARCHAR',county:'VARCHAR',code:'VARCHAR',network:'VARCHAR',price:'BIGINT',
          name:'VARCHAR',city:'VARCHAR',postal:'VARCHAR',kind:'VARCHAR'})
        union all
        select 'WA', fips, code, network, unnest(cents), provider, city, '', 'negotiated'
        from prices join providers using(county,provider_id) join counties using(county)
        where basis='negotiated' and not regexp_matches(code,'^D[0-9]{4}')
      ) t where price>0""", [str(groups)])
    expected = db.execute("""select sum(len(cents)) from prices where basis='negotiated'
        and not regexp_matches(code,'^D[0-9]{4}')""").fetchone()[0]
    assert db.execute("select count(*) from evidence where state='WA'").fetchone()[0] == expected
    codes = json.loads((ROOT / 'site/us/prices/index.json').read_text())['codes']
    db.execute("create table searchable(code varchar)")
    db.executemany("insert into searchable values (?)", [(c,) for c in codes])
    outputs = {}
    for scope in ['state', "'US'"]:
        for service, condition in [("'all'", 'true'), ('code', 'code in (select code from searchable)')]:
            for kind, region, code, *stats in aggregate(db, 'kind, ' + scope + ', ' + service, condition):
                outputs.setdefault((code, kind), {})[region] = stats
    for scope in ['network', "'all'"]:
        for county, network, *stats in aggregate(db, 'county, ' + scope, "state='WA'"):
            outputs.setdefault((county + '/all', None), {})[network] = stats
    ids = {i for result in outputs.values() for stats in result.values()
           for i in [stats[-3], stats[-2], *stats[-1]]}
    db.execute("create table wanted as select unnest(?::BIGINT[]) as id", [list(ids)])
    records = db.execute("select * from evidence semi join wanted using(id)")
    fields = [col[0] for col in records.description][1:]
    witnesses = {i: dict(zip(fields, values)) for i, *values in records.fetchall()}
    files = {}
    for (key, kind), result in outputs.items():
        payload = {scope: pack(stats, witnesses) for scope, stats in result.items()}
        if 'US' in payload:
            us = payload['US']
            states = [v for k, v in payload.items() if k != 'US']
            assert sum(v['count'] for v in states) == us['count']
            assert min(v['low'] for v in states) == us['low']
            assert max(v['high'] for v in states) == us['high']
        else:
            payload['plans'] = {str(year) + '/' + plan: network for year, plan, network in
                db.execute('select year,plan_id,network from plans join counties using(county) where fips=?',
                           [key[:5]]).fetchall()}
        if kind:
            files.setdefault(key, {})[kind] = payload
        else:
            files[key] = payload
    for key, payload in files.items():
        target = out / (key + '.json')
        target.parent.mkdir(exist_ok=True)
        target.write_text(json.dumps(payload, separators=(',', ':'), allow_nan=False))
    print(len(files), 'objects', {k: v['US']['count'] for k, v in files['all'].items()})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('wa', type=Path)
    parser.add_argument('stage', type=Path)
    args = parser.parse_args()
    build(args.wa, args.stage)
