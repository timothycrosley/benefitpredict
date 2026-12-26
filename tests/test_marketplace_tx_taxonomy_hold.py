"""Absence of a flag preserves an otherwise supported service."""

import duckdb
import pytest

from scripts import marketplace_tx_taxonomy_hold as hold
from scripts.national_release import hashfile


@pytest.mark.parametrize("extra", [True, False])
def test_last_service(tmp_path, monkeypatch, extra):
    monkeypatch.setattr(hold, "AUDIT", tmp_path)
    network, digest = hold.bc.audit.PANELS["BAV"][-2:]
    path = tmp_path / "BAV-deltas.parquet"
    with duckdb.connect(config={"threads": 1}) as d:
        d.execute(
            """create table screen as select 'TX' state, '48253' county,
          'practice' provider, 'city' city, 'lab' as role,'plan' plan_id,unnest(?) as code,
          100 cents, '11' service_codes, date '2026-12-07' directory_date,
          date '2027-01-01' expiration_date, 'professional' billing_class, 2027 as year,
          'product' disclosure_level, 'negotiated' basis, date '2026-11-16' snapshot,
          ? network, ? source_sha""",
            [["A", "B"] if extra else ["A"], network, digest],
        )
        d.execute(
            f"copy (select {hold.bc.KEY} from screen where code='A') to ? (format parquet)",
            [str(path)],
        )
        expected, rows = hold._panel(
            d,
            "BAV",
            {
                "pins": {"deltas": hashfile(path)},
                "all_holds": [1, 1, 1, 1, 1, int(not extra)],
            },
        )
        assert len(expected) == 1 + int(extra)
        assert len(rows) == 1 and rows[0][3] == "A"
