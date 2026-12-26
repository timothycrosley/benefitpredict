"""Offline contract for Dataset.service_evidence and its two checksums."""

import hashlib
import json
import socket

import duckdb
import pytest

from benefitpredict.dataset import Dataset


@pytest.fixture
def market(tmp_path, monkeypatch):
    def deny(*args, **kwargs):
        pytest.fail("Service reader attempted a network request")

    monkeypatch.setattr(socket, "getaddrinfo", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)
    folder = tmp_path / "AL"
    folder.mkdir()
    services = folder / "services.parquet"
    basket = tmp_path / "basket.parquet"
    with duckdb.connect(config={"threads": 1}) as d:
        d.execute(
            """copy (select * from (values
          ('AL','01001','P1','MS-DRG-788','facility',false,true),
          ('AL','01001','P1','99213','primary',true,false),
          ('AL','01001','P1','00000','unknown',false,false),
          ('AL','01003','P1','99213','other county',false,false),
          ('AL','01001','P2','99213','other plan',false,false),
          ('AZ','01001','P1','99213','other market',false,false)
        ) t(state,county,plan_id,code,"role",direct_negotiated,inferred_admission))
        to ? (format parquet)""",
            [str(services)],
        )
        d.execute(
            """copy (select * from (values
          ('99213','Doctor visits'),('MS-DRG-788','Hospital stays'),('71046','Imaging')
        ) t(code,category)) to ? (format parquet)""",
            [str(basket)],
        )
    index = {
        "markets": {"AL": hashlib.sha256(services.read_bytes()).hexdigest()},
        "codes": hashlib.sha256(basket.read_bytes()).hexdigest(),
    }
    (tmp_path / "manifest.json").write_text(json.dumps({"service_index": index}))
    return Dataset(folder)


def test_service_reader_filters_market_county_plan_and_orders_codes(market):
    rows = list(market.service_evidence(county="01001", plan_id="P1"))
    assert [
        (r["state"], r["county"], r["plan_id"], r["code"], r["category"]) for r in rows
    ] == [
        ("AL", "01001", "P1", "99213", "Doctor visits"),
        ("AL", "01001", "P1", "MS-DRG-788", "Hospital stays"),
    ]
    assert rows[0]["direct_negotiated"] and not rows[0]["inferred_admission"]
    assert rows[1]["inferred_admission"] and not rows[1]["direct_negotiated"]


def test_service_reader_preserves_supplied_role(market):
    # Optional source fields pass through. The reader should not infer a role.
    (row,) = market.service_evidence(county="01001", plan_id="P1", code="99213")
    assert row["role"] == "primary"
    assert row["category"] == "Doctor visits"


@pytest.mark.parametrize("code", ["71046", "00000", "99999", "' OR 1=1 --"])
def test_service_reader_missing_or_outside_basket(market, code):
    assert not list(market.service_evidence(county="01001", plan_id="P1", code=code))


@pytest.mark.parametrize(
    ("county", "plan"),
    [
        ("1001", "P1"),
        ("010001", "P1"),
        ("0100A", "P1"),
        ("０１００１", "P1"),
        ("01001", ""),
    ],
)
def test_service_reader_rejects_bad_keys(market, county, plan):
    with pytest.raises(ValueError, match="FIPS|plan"):
        list(market.service_evidence(county=county, plan_id=plan))


@pytest.mark.parametrize("file", ["AL/services.parquet", "basket.parquet"])
def test_service_reader_rechecks_both_files(market, file):
    assert list(market.service_evidence(county="01001", plan_id="P1"))
    (market.path.parent / file).write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="checksum"):
        list(market.service_evidence(county="01001", plan_id="P1"))
