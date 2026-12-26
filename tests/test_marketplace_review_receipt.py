import json

import pytest

from scripts.marketplace_review_receipt import append


def test_append_only(tmp_path):
    result = append(tmp_path, "one", {"n": 1})
    with pytest.raises(FileExistsError):
        append(tmp_path, "one", {"n": 2})
    assert json.loads(result.read_bytes()) == {"n": 1}
    assert list(tmp_path.iterdir()) == [result]


def test_report_declines_and_gains_at_same_scope():
    from scripts.marketplace_review_receipt import changes

    before = {
        "listings": 20,
        "plans": 4,
        "priced": 9,
        "direct_services": 78,
        "direct_negotiated": 2,
        "product_services": 15,
        "target": 8,
        "national_proxy_points": 1.8,
    }
    after = {**before, "priced": 6, "direct_services": 80}
    difference = changes({"basket": before}, {"basket": after})
    assert difference["priced"] == -3 and difference["direct_services"] == 2
    assert difference["plans"] == difference["direct_negotiated"] == 0


def test_exact_market_delta(tmp_path):
    import duckdb

    from scripts.marketplace_service_delta import compare
    from scripts.national_release import hashfile

    a, b = tmp_path / "old", tmp_path / "new"

    def write(folder, n, verified=False):
        p = folder / "LA" / "services.parquet"
        p.parent.mkdir(parents=True, exist_ok=True)
        with duckdb.connect() as db:
            db.execute(
                """copy (select '22001' county,'p' plan_id,i code,? direct_match,
                false inferred_product,false inferred_admission from range(?) t(i)) to ? (format parquet)""",
                [verified, n, str(p)],
            )
        (folder / "manifest.json").write_text(
            json.dumps(
                {"private": True, "service_index": {"markets": {"LA": hashfile(p)}}}
            )
        )

    write(a, 2)
    write(b, 1)
    key = {("LA", "p", "22001"): 1}
    assert compare(a, b, key)["excluded_historical_units"] == 1
    with pytest.raises(ValueError, match="Unexplained"):
        compare(a, b, {})
    with pytest.raises(ValueError, match="Added"):
        compare(b, a, {})
    write(a, 1, True)
    write(b, 0)
    with pytest.raises(ValueError, match="reviewed"):
        compare(a, b, key)
