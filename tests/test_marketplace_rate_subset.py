"""The review must be a strict subtraction, including null-safe row identity."""

import duckdb
import pytest

from scripts.marketplace_rate_subset import subtract


@pytest.mark.parametrize("fault", ["", "duplicate", "changed", "direct"])
def test_review_blocklist(tmp_path, fault):
    with duckdb.connect(config={"threads": 1}) as d:
        d.execute("""create table links as select 'product' disclosure_level,
        'professional' billing_class,'negotiated' basis,'plan' plan_id,
        '00001' county,'99213' code,NULL::varchar modifier,unnest([101,102]) cents""")
        orig = tmp_path / "source.parquet"
        blocked = tmp_path / "hold.parquet"
        result = tmp_path / "result.parquet"
        d.table("links").write_parquet(str(orig))
        d.execute("create table bad as from links where cents=102")
        if fault == "direct":
            d.execute("update bad set disclosure_level='plan'")
        if fault == "duplicate":
            d.execute("insert into bad from bad")
        if fault == "changed":
            d.execute("update bad set cents=103")
        d.table("bad").write_parquet(str(blocked))
        if fault:
            with pytest.raises(ValueError):
                subtract(d, orig, [blocked], result)
        else:
            stats = subtract(d, orig, [blocked], result)
            assert stats[0]["services"] == stats[0]["price_links"] == 1
            assert d.read_parquet(str(result)).project("cents").fetchall() == [(101,)]
