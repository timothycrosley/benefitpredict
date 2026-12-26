import hashlib
import json
from decimal import Decimal

import duckdb
import pytest

from benefitpredict.dataset import Dataset
from scripts.marketplace_vt_family import TIERS, browser, four, title


def test_vt_tiers_match_all_dependent_counts():
    band = [100, 200, 193, 193, 193, 281, 281, 281]
    assert four(band) == [100, 200, 193, 281]
    for i in range(2, 8):
        other = band.copy()
        other[i] += 1
        with pytest.raises(ValueError):
            four(other)


def test_vt_title_keeps_design_and_number():
    assert (
        title("77566VT0040024", "[MVP VT Plus HDHP] Silver 2")
        == "MVP VT Plus Silver 2 HDHP"
    )
    assert title("13627VT0340002", "BCBSVT Platinum Plan") == "BCBSVT Platinum"
    with pytest.raises(ValueError):
        title("77566VT0040013", "[MVP Secure]")
    assert "Household" in browser({}) and "Age band" not in browser({})


def sample(tmp_path, state, duplicate=False):
    folder = tmp_path / state
    folder.mkdir()
    path = folder / "family.parquet"
    county = "50001" if state == "VT" else "36001"
    with duckdb.connect(config={"threads": 1}) as db:
        db.execute("""create table prices(state varchar,county varchar,year integer,plan_id varchar,
            tier varchar,monthly_cents integer)""")
        records = [
            (state, county, 2027, p, tier, v + i)
            for p, v in [("B", 20000), ("A", 12500)]
            for i, tier in enumerate(TIERS)
        ]
        db.executemany(
            "insert into prices values(?,?,?,?,?,?)",
            records + records[: int(duplicate)],
        )
        db.execute("copy prices to ? (format parquet)", [str(path)])
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    (tmp_path / "manifest.json").write_text(
        json.dumps({"family": {state: digest}, "tiers": list(TIERS)})
    )
    return Dataset(folder), county, path


@pytest.mark.parametrize("state", ["VT", "NY"])
def test_family_reader(tmp_path, state):
    ds, county, path = sample(tmp_path, state)
    for i, tier in enumerate(TIERS):
        rows = list(ds.family_premiums(county=county, year=2027, tier=tier))
        assert [r["plan_id"] for r in rows] == ["A", "B"]
        assert rows[0]["gross_usd"] == Decimal(12500 + i).scaleb(-2)
        assert rows[0]["gross_cents"] == 12500 + i
    assert not list(ds.family_premiums(county=county, year=2026, tier="couple"))
    assert not list(ds.family_premiums(county="99999", year=2027, tier="couple"))
    for c, y, t in [
        (county, 2027, "age40"),
        ("bad", 2027, "family"),
        (county, True, "parent"),
    ]:
        with pytest.raises(ValueError):
            list(ds.family_premiums(county=c, year=y, tier=t))
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        list(ds.family_premiums(county=county, year=2027, tier="family"))


def test_duplicate_household_rate(tmp_path):
    ds, county, _ = sample(tmp_path, "VT", True)
    with pytest.raises(ValueError, match="Duplicate"):
        list(ds.family_premiums(county=county, year=2027, tier="individual"))
