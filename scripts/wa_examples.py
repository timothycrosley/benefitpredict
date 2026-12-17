from concurrent.futures import ThreadPoolExecutor

from scripts.wa_lookup_check import CASES, trace


def checks(work):
    def one(net):
        with connect_example() as db:

            def candidates(code, n):
                rows = {}
                for county, *rest in db.execute(
                    f"""select county,label,city,sys,typ,who,mode,cents,false from '{work}/keep.parquet' where net=? and code=? order by county,label,city""",
                    [n, code],
                ).fetchall():
                    rows.setdefault(county, []).append(rest)
                return rows

            return trace(net, work, candidates)

    def connect_example():
        import duckdb

        return duckdb.connect(
            config={"threads": 2, "memory_limit": "3GB", "temp_directory": ""}
        )

    with ThreadPoolExecutor(2) as pool:
        return dict(zip(CASES, pool.map(one, CASES)))
