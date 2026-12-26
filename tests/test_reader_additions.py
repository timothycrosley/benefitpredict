"""Exercise optional reader tables with synthetic offline downloads."""

import hashlib
import json
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

import duckdb
import pytest

import benefitpredict as bp
from benefitpredict import downloads

REV = "f" * 40
EXTRA = {
    "listings.parquet": """'C' carrier,'Name' as name,'Gold' metal,'{"zips":["01234"],"rates":{"1":[1100,null]}}' plan_json""",
    "supplement.parquet": """'age_schedule' kind,'{"age":21}' record_json""",
    "participation.parquet": """'n' network,'0001U' code,'Label' provider,'City' city,
'negotiated' basis,'lab' as role,'26' modifier,225 cents,date '2026-12-02' snapshot,date '2026-12-09' directory_date,
repeat('a',64) source_sha,'professional' billing_class,'outpatient' setting,disclosure_level,date '9999-12-31' expiration_date,'11,22' service_codes
from (values ('product'),('plan')) t(disclosure_level)""",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fixture(tmp_path):
    data = {name: b"baseline" for name in downloads._files("OH")}
    data["counties.json"] = json.dumps(
        {"counties": {"39021": ["Champaign County"]}}
    ).encode()
    with duckdb.connect(config={"threads": 1}) as d:
        for name, sql in EXTRA.items():
            p = tmp_path / name
            d.execute(
                f"copy (select 'OH' as state,2027 as year,'39021' county,'p' plan_id,{sql}) to ? (format parquet)",
                [str(p)],
            )
            data[name] = p.read_bytes()
    return data


def manifest(data, **changes):
    meta = {
        "state": "OH",
        "schema": 1,
        "sha256": {k: digest(v) for k, v in data.items() if k in EXTRA},
    }
    data["additions.json"] = json.dumps(meta | changes).encode()


def fetch(tmp_path, data):
    info = {
        "sha": REV,
        "siblings": [
            {
                "rfilename": "OH/" + name,
                "size": len(body),
                "lfs": {"sha256": digest(body)},
            }
            for name, body in data.items()
        ],
    }

    def get(url, timeout):
        if "/revision/" in url:
            return BytesIO(json.dumps(info).encode())
        name = url.split("/OH/")[1]
        assert name in (*downloads._files("OH"), "additions.json", *EXTRA)
        return BytesIO(data[name])

    with patch.object(downloads, "urlopen", side_effect=get):
        return bp.download("OH", revision=REV, cache_dir=tmp_path)


def test_old_release_and_optional_additions(tmp_path):
    data = fixture(tmp_path)
    market = fetch(tmp_path / "old", data)
    assert not list(market.additional_listings())
    assert not list(market.historical_prices())
    assert not list(market.additional_details())
    assert not (market.path / "listings.parquet").exists()
    data.pop("participation.parquet")
    manifest(data)
    market = fetch(tmp_path / "partial", data)
    assert len(list(market.additional_listings())) == 1
    assert not list(market.historical_prices())


def test_pricing_and_listing_scope(tmp_path):
    data = fixture(tmp_path)
    manifest(data)
    data["other.parquet"] = b"ignore"
    market = fetch(tmp_path, data)
    assert (market.path / "prices.parquet").read_bytes() == b"baseline"
    assert not (market.path / "other.parquet").exists()
    with patch.object(downloads, "urlopen", side_effect=AssertionError):
        assert bp.download("OH", revision=REV, cache_dir=tmp_path).path == market.path
        market = bp.load("OH", revision=REV, cache_dir=tmp_path)
        (plan,) = market.additional_listings("Champaign", year=2027, plan_id="p")
        assert plan["details"]["zips"] == ["01234"] and plan["details"]["rates"][
            "1"
        ] == [1100, None]
        assert not list(market.additional_listings("39021", year=2026))
        assert not list(market.additional_listings(plan_id="' OR true --"))
        (record,) = market.additional_details(
            "39021", year=2027, plan_id="p", kind="age_schedule"
        )
        assert record["record"] == {"age": 21}
        assert not list(market.additional_details(kind="x' OR true --"))
        observations = list(
            market.historical_prices("0001u", county="39021", year=2027, plan_id="p")
        )
        assert len(observations) == 2
        assert {r["evidence"] for r in observations} == {
            "direct plan",
            "inferred product",
        }
        for r in observations:
            assert r["usd"] == Decimal("2.25") and r["cents"] == 225
            assert r["modifier"] == "26" and r["service_codes"] == "11,22"
            assert (
                r["time_scope"] == "historical"
                and not r["patient_estimate"]
                and not r["participation_confirmed"]
            )
        assert not list(market.historical_prices("0001U", county="39023"))
        assert not list(market.historical_prices("0001U", year=2026))
        assert not list(market.historical_prices("0001U", plan_id="q"))
        assert not list(market.historical_prices("0002U"))
        (market.path / "participation.parquet").write_bytes(b"corrupt")
        with pytest.raises(ValueError, match="checksum"):
            list(market.historical_prices())


@pytest.mark.parametrize(
    "patches",
    [
        {"state": "MI"},
        {"schema": True},
        {"schema": 2},
        {"sha256": {"../bad": "b" * 64}},
        {"sha256": {"listings.parquet": "b" * 64}},
    ],
)
def test_unsafe_or_wrong_manifest_never_installs(tmp_path, patches):
    data = fixture(tmp_path)
    manifest(data, **patches)
    with pytest.raises(ValueError):
        fetch(tmp_path, data)
    assert not (tmp_path / REV / "OH").exists()
