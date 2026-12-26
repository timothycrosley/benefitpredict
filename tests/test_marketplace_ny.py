import csv
from io import StringIO

import pytest

from scripts import marketplace_ny as ny
from scripts import marketplace_pnds as pnds

PID = "12345NY0010001"


def sample():
    header = [""] * 78
    header[16] = "Child-Only Plan"
    header[70:] = [f"Region {i} - 2027 Rate" for i in range(1, 9)]
    row = [""] * 78
    row[3:10] = ["Individual", PID + "01", "", "Silver", "On", "Standard", 26]
    row[16] = "Yes"
    row[19:22] = ["0038", "NYN005", "NYSoH Medical Network 1"]
    row[70:73] = [312.47, 0.0, "n/a"]
    return [[], header, row]


def parse(table):
    return list(
        ny.records(
            table,
            "Example",
            {PID: {"metal": "Silver", "name": "Sample", "submission": "sample"}},
        )
    )


def test_child_only_exhibit():
    table = sample()
    (p,) = parse(table)
    assert p["child_only"] and p["dependent_limit"] is None
    assert p["exhibit_monthly_cents"] == {"1": 31247}
    assert (p["pnds"], p["indicator"]) == ("0038", 1)
    table[2][16] = "No"
    assert parse(table)[0]["dependent_limit"] == 26
    table[2][70] = 0
    assert not parse(table)


@pytest.mark.parametrize("field,value", [(7, "Off"), (4, PID + "03")])
def test_out_of_scope(field, value):
    table = sample()
    table[2][field] = value
    assert not parse(table)


def test_stale_exhibit():
    table = sample()
    table[1][70] = "Region 1 - 2026 Rate"
    with pytest.raises(ValueError):
        parse(table)


def test_sensitivity_preserves_independent_benchmark():
    row = ny.scenario(
        "36005", [(94166, "a", 26), (98867, "b", 30), (105368, "c", 26)], 105273
    )
    assert row["all_second"] == 98867 and row["limit26_second"] == 105368
    assert row["limit26_delta"] == 95 and row["benchmark"] == 105273


def test_historical_indicator_and_quarter(tmp_path):
    text = (
        "PNDSID,NationalProviderID,CountyCode,ZipCode,State,QuarterYear,CommercialProviderIndicator,"
        "NYSOHMedicalNetwork1Indicator,NYSOHMedicalNetwork2Indicator,NYSOHMedicalNetwork3Indicator\n"
        "0038,1234567890,36001,12201,NY,Quarter 2 2026,1,0,1,0\n"
        "0038,1234567890,36001,12201,NY,Quarter 2 2026,1,0,0,0\n"
    )
    path = tmp_path / "output.csv"
    counts = pnds.extract(StringIO(text), "Providers", path)
    assert counts["rows"] == 2 and counts["positive_indicators"] == 1
    with path.open() as f:
        assert list(csv.reader(f))[1:] == [
            ["0038", "1234567890", "36001", "12201", "2"]
        ]
    with pytest.raises(ValueError):
        pnds.extract(
            StringIO(text.replace("2026", "2025")), "Providers", tmp_path / "wrong.csv"
        )


def test_network_reference_scope():
    import json
    from io import BytesIO

    from scripts.marketplace_excellus import provider_keys

    def refs(*groups):
        return BytesIO(
            json.dumps(
                {
                    "provider_references": [
                        {"provider_group_id": k, "network_name": v} for k, v in groups
                    ],
                    "in_network": [],
                }
            ).encode()
        )

    assert provider_keys(
        refs((1, ["commercial"]), (2, ["exchange", "commercial"])), "exchange"
    ) == [2]
    with pytest.raises(ValueError):
        provider_keys(refs((1, ["exchange"]), (1, ["commercial"])), "exchange")


@pytest.mark.parametrize(
    "kind,name,zip_code,keep",
    [
        ("2", "Practice", "12201", True),
        ("2", "Other", "12201", False),
        ("1", "Practice", "12201", False),
        ("2", "Practice", "12202", False),
    ],
)
def test_org_name_requires_full_local_agreement(kind, name, zip_code, keep):
    import duckdb

    from scripts.marketplace_ny_prices import verified_labels

    with duckdb.connect() as db:
        db.execute("""create table raw as select 'file' digest,'36001' county,'t123456789' org,
            'ALBANY' city,'No business name found' practice""")
        db.execute(
            """create table corroborated as select '36001' county,'12201' postal,unnest(['a','b']) npi,1 hit"""
        )
        db.execute(
            """create table members as select digest,county,org,city,'Practice' organization,
             '2' kind,'12201' postal,'a' npi from raw union all select digest,county,org,city,?,?,?,'b' from raw""",
            [name, kind, zip_code],
        )
        verified_labels(db)
        assert db.execute("select practice from raw").fetchall() == (
            [("Practice",)] if keep else []
        )
