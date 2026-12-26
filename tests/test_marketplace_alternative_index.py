"""Synthetic, offline coverage of the private held-rate census and joins."""

import duckdb
import pytest

from scripts.marketplace_alternative_index import reconcile
from scripts.marketplace_alternative_terms import targets


@pytest.fixture
def db():
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "96MB",
            "max_temp_directory_size": "0GB",
            "autoinstall_known_extensions": False,
            "autoload_known_extensions": False,
        }
    ) as d:
        d.execute("""
            create table observations(
                plan_id varchar, county varchar, code varchar, npi varchar, org varchar,
                pos varchar, cents bigint, amounts double[], displayable boolean);
            create table raw_scope(
                code varchar,npi varchar,org varchar,pos varchar,raw_cents bigint[],unknown bigint);
        """)
        yield d


def observe(
    d,
    *,
    plan="P1",
    county="01001",
    code="99213",
    npi="A",
    org="X",
    pos="11",
    cents=7512,
    amounts=(75.12,),
    displayable=False,
):
    d.execute(
        "insert into observations values (?,?,?,?,?,?,?,?,?)",
        [plan, county, code, npi, org, pos, cents, amounts, displayable],
    )


def raw(d, cents=(7512,), unknown=0, *, code="99213", npi="A", org="X", pos="11"):
    d.execute(
        "insert into raw_scope values (?,?,?,?,?,?)",
        [code, npi, org, pos, cents, unknown],
    )


def census(db, tmp_path):
    path = tmp_path / "observations.parquet"
    db.execute("copy observations to ? (format parquet)", [str(path)])
    return targets(db, path)


def test_empty_projection(db, tmp_path):
    observe(db, displayable=True)
    assert census(db, tmp_path) == []
    reconcile(db)
    assert db.execute("from joined").fetchall() == []


def test_target_is_one_representative_per_billing_scope(db, tmp_path):
    observe(db, cents=10000)
    observe(db, plan="P2", county="01003", cents=7000)
    observe(db, plan="P3", cents=7000)
    observe(db, org="Y", cents=9000)
    observe(db, npi="B", cents=6000)
    observe(db, pos="02", cents=5500)
    observe(db, code="99214", cents=8000)
    observe(db, cents=100, displayable=True)
    observe(db, code="99215", displayable=True)
    rows = census(db, tmp_path)
    assert rows == [
        {
            "code": code,
            "npi": npi,
            "org": org,
            "pos": pos,
            "cents": cents,
            "recovered": False,
        }
        for code, npi, org, pos, cents in [
            ("99213", "A", "X", "02", 5500),
            ("99213", "A", "X", "11", 7000),
            ("99213", "A", "Y", "11", 9000),
            ("99213", "B", "X", "11", 6000),
            ("99214", "A", "X", "11", 8000),
        ]
    ]


@pytest.mark.parametrize(
    ("cents", "unknown", "expected"),
    [
        (None, 0, "unmatched"),
        ([], 1, "unmatched"),
        ([7000], 0, "unmatched"),
        ([7000], 1, "unmatched"),
        ([7512], 1, "conditional"),
        ([7512], None, "conditional"),
        ([7512], -1, "conditional"),
        ([7512, 8900], 1, "conditional"),
        ([7512, 8900], 0, "projection discrepancy"),
        ([7512], 0, "billing identity only"),
    ],
)
def test_raw_state_precedence(db, cents, unknown, expected):
    observe(db)
    raw(db, cents, unknown)
    reconcile(db)
    assert db.execute("select status,raw_cents,unknown from joined").fetchall() == [
        (expected, cents, unknown)
    ]


@pytest.mark.parametrize(
    "amounts",
    [
        None,
        [],
        [None],
        [0],
        [-75.12],
        [75.124],
        [75.121],
        [75.12, None],
        [75.12, 75.12],
        [float("nan")],
        [float("inf")],
        [float("-inf")],
        [1e35],
    ],
)
def test_missing_inexact_or_malformed_projection_is_held(db, amounts):
    observe(db, amounts=amounts)
    raw(db)
    reconcile(db)
    assert db.execute("select status from joined").fetchall() == [
        ("projection discrepancy",)
    ]


@pytest.mark.parametrize(
    "change", [{"org": "Y"}, {"npi": "B"}, {"code": "99214"}, {"pos": "02"}]
)
def test_scope_mismatch_preserves_unmatched_observation(db, change):
    observe(db)
    raw(db, **change)
    reconcile(db)
    assert db.execute("select status,raw_cents from joined").fetchall() == [
        ("unmatched", None)
    ]


def test_representative_does_not_replace_other_listings_or_amounts(db, tmp_path):
    for plan, county, cents in [
        ("P1", "01001", 7512),
        ("P2", "01003", 8920),
        ("P3", "01003", 8000),
    ]:
        observe(db, plan=plan, county=county, cents=cents, amounts=[75.12, 89.20])
    observe(db, plan="P4", displayable=True)
    assert [r["cents"] for r in census(db, tmp_path)] == [7512]
    raw(db, [7512, 8920])
    reconcile(db)
    assert db.execute("""select plan_id, county, cents, status, raw_cents from joined
                       order by plan_id""").fetchall() == [
        ("P1", "01001", 7512, "multiple observed amounts", [7512, 8920]),
        ("P2", "01003", 8920, "multiple observed amounts", [7512, 8920]),
        ("P3", "01003", 8000, "unmatched", [7512, 8920]),
    ]


def test_each_biller_preserves_its_own_uncertainty(db):
    observe(db)
    observe(db, org="Y")
    raw(db, unknown=2)
    raw(db, org="Y")
    reconcile(db)
    assert db.execute("select org,status from joined order by org").fetchall() == [
        ("X", "conditional"),
        ("Y", "billing identity only"),
    ]


def test_duplicate_raw_keys_never_multiply_the_ledger(db):
    observe(db)
    raw(db)
    raw(db, unknown=1)
    with pytest.raises(ValueError, match="Scope multiplication"):
        reconcile(db)


def test_missing_anchor_amount_cannot_match_by_identity_alone(db):
    observe(db, cents=None)
    raw(db)
    reconcile(db)
    assert db.execute("select status from joined").fetchall() == [("unmatched",)]


def test_cross_listing_uncertainty_is_not_inherited_from_another_scope(db):
    observe(db, plan="P1", org="X", amounts=[75.12, 89.20])
    observe(db, plan="P1", org="Y", amounts=[75.12, 89.20])
    observe(db, plan="P2", org="X", pos="02")
    observe(db, plan="P2", org="X", npi="B")
    observe(db, plan="P2", org="X", code="99214")
    raw(db, [7512, 8920])
    raw(db, [7512], org="Y")
    raw(db, [7512], pos="02")
    raw(db, [7512], npi="B", unknown=2)
    reconcile(db)
    assert db.execute(
        "select plan_id,code,npi,org,pos,status from joined order by all"
    ).fetchall() == [
        ("P1", "99213", "A", "X", "11", "multiple observed amounts"),
        ("P1", "99213", "A", "Y", "11", "projection discrepancy"),
        ("P2", "99213", "A", "X", "02", "billing identity only"),
        ("P2", "99213", "B", "X", "11", "conditional"),
        ("P2", "99214", "A", "X", "11", "unmatched"),
    ]
