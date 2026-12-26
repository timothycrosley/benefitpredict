"""Adversarial office-price peers in an isolated typed disclosure."""

import duckdb
import pytest

from scripts import marketplace_billing_bundle as batch

pytest_plugins = ["test_marketplace_batch_safe"]


@pytest.mark.parametrize(
    ("billing", "pos", "modifier", "status", "expected"),
    [
        ("professional", "22", "", "other_pos", 1),
        ("professional", "02,20,22", "", "other_pos", 1),
        ("institutional", "11", "", "institutional", 1),
        ("professional", "11", "25", "modified", 1),
        ("professional", "22,11", "", "office", 0),
        ("professional", "11,22", "", "office", 0),
        ("professional", "CSTM-00", "", "unknown_scope", 0),
        ("professional", "11,CSTM-00", "", "unknown_scope", 0),
        ("professional", "22,", "", "unknown_scope", 0),
        ("professional", "22,28", "", "unknown_scope", 0),
        ("professional", "11", "00", "unknown_scope", 0),
        ("professional", "11", None, "unknown_scope", 0),
        ("both", "11", "", "unknown_scope", 0),
        ("professional", None, "", "unknown_scope", 0),
        ("professional", "", "", "unknown_scope", 0),
    ],
)
def test_sibling_at_another_group(sample, billing, pos, modifier, status, expected):
    db, sub, route, root = sample
    with duckdb.connect(
        config={"threads": 1, "max_temp_directory_size": "0GB"}
    ) as conn:
        path = str(sub / "rates.parquet")
        conn.execute("create table fixture as from read_parquet(?)", [path])
        # An unregistered clinician at the exact same biller. It must
        # participate in the veto even if it fails the roster join.
        conn.execute(
            """insert into fixture select * replace
            (3 as rate_group_id,99 as negotiated_rate,? as billing_class,
            ? as service_codes,? as modifiers) from fixture where billing_code='99213'""",
            [billing, pos, modifier],
        )
        conn.execute("copy fixture to ? (format parquet)", [path])
        n = batch._office_leads(
            conn,
            sub,
            "TX",
            "A",
            batch._exact_offerings(db, route),
            root / "services.parquet",
            ["99213"],
            root / "leads.parquet",
        )
        assert n == expected
        assert conn.execute(
            "select office_status from office_scope where rate_group_id=3"
        ).fetchone() == (status,)
        assert conn.execute("select count(*) from office_scope").fetchone() == (2,)
