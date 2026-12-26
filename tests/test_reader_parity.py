"""Run pytest -q tests/test_reader_parity.py without Git history or production data.

This checks the lookup implementation and a synthetic join. Release validation
of actual records is separate, as is eligibility for patient cost estimates.
"""

import hashlib
from decimal import Decimal
from pathlib import Path

import duckdb

from benefitpredict import Dataset
from benefitpredict._inpatient import INPATIENT
from scripts.additive_reader_parity import PROJECT, compare, logic


def test_price_lookup_structure():
    # Verbatim Dataset method bodies from 38dd31fb671668850da3428f88954b95f0c2f999.
    # Parse both with the same interpreter because AST formats vary by version.
    fixture = Path(__file__).with_name("reader_lookup_38dd31fb6.txt")
    assert hashlib.sha256(fixture.read_text().encode()).hexdigest() == (
        "5031bbbf546bf20a0a1a9e60a6be7a8aa35a64cf0cdebd1ae419c005861854b6"
    )
    before = logic(fixture, current=False)
    after = logic(PROJECT / "src/benefitpredict/dataset.py", current=True)
    # logic verifies and removes only the scope annotation block and docstring.
    for name, body in before.items():
        assert after[name] == body, name


def test_lookup_keeps_names_amounts_and_duplicate_offerings(tmp_path):
    folder = tmp_path / "OH"
    folder.mkdir()
    (folder / "counties.json").write_text('{"counties":{"39021":["Champaign County"]}}')
    inpatient = min(INPATIENT)
    with duckdb.connect(config={"threads": 1}) as db:
        db.execute(
            """create table prices as
        select '39021' county, '0010U' code, 'net' network, 17 provider_id,
               'negotiated' as basis, [3500,3500] cents, sources
        from (values ([?]), ([?, 'other']), (['other'])) t(sources)""",
            [inpatient, inpatient],
        )
        db.execute("""create table providers as
        select '39021' county, 17 provider_id, 'Practice' as name""")
        db.execute("""create table plans as
        select '39021' county, 'net' network, 'P' plan_id, 2027 as year, 'Carrier' carrier,
        'Offer' as name, 'plan' evidence, 'C' as catalog, 1 as ordinal from range(2)""")
        for table in ("prices", "providers", "plans"):
            db.execute(
                f"copy {table} to ? (format parquet)",
                [str(folder / f"{table}.parquet")],
            )
    reader = Dataset(folder)
    rows = list(
        reader.prices(
            " 0010u ",
            county="Champaign",
            provider_id=17,
            network="net",
            basis="negotiated",
            year=2027,
            plan_id="P",
            evidence="plan",
        )
    )
    assert len(rows) == 6
    expected = []
    for sources, setting, billing in (
        ([inpatient], "inpatient", "institutional"),
        ([inpatient, "other"], "mixed inpatient evidence", None),
        (["other"], None, None),
    ):
        family = [r for r in rows if r["sources"] == sources]
        assert len(family) == 2 and family[0] == family[1]
        assert (family[0]["setting"], family[0]["billing_class"]) == (setting, billing)
        legacy = {
            "county": "39021",
            "code": "0010U",
            "network": "net",
            "provider_id": 17,
            "basis": "negotiated",
            "cents": [3500, 3500],
            "sources": sources,
            "name": "Practice",
            "plan_id": "P",
            "year": 2027,
            "carrier": "Carrier",
            "plan_name": "Offer",
            "evidence": "plan",
            "catalog": "C",
            "ordinal": 1,
            "state": "OH",
            "county_name": "Champaign County",
            "group_id": None,
            "coverage": None,
            "link": None,
            "scope": None,
            "offices": None,
            "referral_networks": None,
            "referral": None,
            "usd": (Decimal("35.00"), Decimal("35.00")),
        }
        expected.extend([legacy, legacy])
    assert compare(rows, prices=True) == compare(expected)
    assert not list(reader.prices("0010U", evidence="product"))
