"""Practice replay retains conditions independently of the display filter."""

import io
from decimal import Decimal

import pytest

from scripts.marketplace_practice_disclosures import events, observation


def price(**kw):
    return {
        "billing_class": "professional",
        "negotiated_type": "negotiated",
        "setting": "outpatient",
        "service_code": ["11", "22"],
        "negotiated_rate": Decimal("100.00"),
        "expiration_date": "12/31/9999",
        **kw,
    }


def view(p):
    return observation(
        p, {"billing_code_type": "CPT", "negotiation_arrangement": "ffs"}, {}
    )


def test_preserves_alternatives():
    rows = [
        price(),
        price(service_code=["22"], negotiated_rate=120),
        price(billing_code_modifier=["AT"], negotiated_rate=110),
        price(negotiated_rate=123),
    ]
    assert list(map(view, rows)) == [
        ("unmodified", 10000),
        ("other_setting", None),
        ("modified", 11000),
        ("unmodified", 12300),
    ]
    assert rows[2]["billing_code_modifier"] == ["AT"]


@pytest.mark.parametrize(
    "kw",
    [
        {"billing_code_modifier": None},
        {"billing_code_modifier": "AT"},
        {"negotiated_rate": "100.00"},
        {"service_code": None},
        {"additional_information": "condition"},
        {"expiration_date": None},
        {"expiration_date": "2025-01-01"},
    ],
)
def test_uncertainty(kw):
    assert view(price(**kw))[1] is None


def test_ordinals():
    rows = list(
        events(
            io.BytesIO(
                b'{"version":"x","provider_references":[{"a":[1,2]},{"b":3}],"in_network":[{"v":2.5},{"v":3}]}'
            )
        )
    )
    assert rows == [
        ("version", "x"),
        ("provider_references.item", {"a": [1, 2]}),
        ("provider_references.item", {"b": 3}),
        ("in_network.item", {"v": Decimal("2.5")}),
        ("in_network.item", {"v": 3}),
    ]


@pytest.mark.parametrize("multiple", [False, True])
def test_practice_lookup(tmp_path, multiple):
    import json

    import duckdb

    from benefitpredict.practice_history import historical_practices
    from scripts.national_release import hashfile

    files = {}
    with duckdb.connect(config={"threads": 1}) as d:
        d.execute(
            """create table result as select '12345OH0010010' plan_id,'39021' county,'98940' code,'n' network,'chiro' as role,'private' org,'CPT' as system, 1 provider_group_id,1200 cents,'exact' identity_status, 1 as reference,0 as member,1 item,0 rate,0 price,'v' as version"""
        )
        terms = price()
        terms["negotiated_rate"] = 12
        d.execute(
            """create table terms as select 'private' org,'CPT' as system, '98940' code,1 provider_group_id,['network'] labels,1200 cents,?::json terms, 1 as reference,0 as member,1 item,0 rate,0 price,'v' as version,'ffs' arrangement,true on_panel,'unmodified' status""",
            [json.dumps(terms)],
        )
        d.execute(
            """insert into terms select * replace (2 as provider_group_id, 1000 as cents,json_merge_patch(terms,'{"negotiated_rate":10}') as terms) from terms"""
        )
        d.execute(
            """insert into terms select * replace ('modified' as status, 3 as provider_group_id,json_merge_patch(terms,'{"billing_code_modifier":["AT"]}') as terms) from terms where provider_group_id=2"""
        )
        # Same group and amount alone do not identify the listing's raw term.
        d.execute(
            """insert into terms select * replace (1 as price, 1500 as cents,
            json_merge_patch(terms,'{"negotiated_rate":15}') as terms) from terms where provider_group_id=1"""
        )
        d.execute(
            """insert into terms select * replace (1 as member) from terms
            where provider_group_id=1 and price=0"""
        )
        d.execute(
            """insert into terms select * replace ('modified' as status,2 as price,
            json_merge_patch(terms,'{"billing_code_modifier":["AT"]}') as terms)
            from terms where provider_group_id=1 and price=0 and member=0"""
        )
        if multiple:
            d.execute(
                """insert into result select * replace (2 as provider_group_id,1000 as cents) from result"""
            )
            # A repeated anchor or repeated raw locator cannot multiply evidence.
            d.execute("insert into result select * from result")
            d.execute("insert into terms select * from terms")
        for table in ["result", "terms"]:
            path = tmp_path / ("OH-" + table + ".parquet")
            d.execute("copy " + table + " to ? (format parquet)", [str(path)])
            files[table] = hashfile(path)
    report = tmp_path / "report.json"
    report.write_text(
        json.dumps(
            {
                "panels": {
                    "OH": {"files": files, "date": "2026-12-02", "source": "a" * 64}
                }
            }
        )
    )

    args = {
        "report_sha256": hashfile(report),
        "plan_id": "12345OH0010010",
        "county": "39021",
        "code": "98940",
    }
    base = historical_practices(tmp_path, **args)
    assert sorted(r["cents"] for r in base) == [1000, 1200, 1200, 1500]
    assert sorted(r["cents"] for r in base if r["listing_witness"]) == (
        [1000, 1200] if multiple else [1200]
    )
    (witness,) = [
        r for r in base if r["listing_witness"] and r["provider_group_id"] == 1
    ]
    assert (witness["anchor_group"], witness["anchor_cents"]) == (
        (None, None) if multiple else (1, 1200)
    )
    assert witness["anchors"][0] == {
        "anchor_group": 1,
        "anchor_cents": 1200,
        "same_group": True,
        "listing_witness": True,
    }
    if multiple:
        assert witness["anchors"][1] == {
            "anchor_group": 2,
            "anchor_cents": 1000,
            "same_group": False,
            "listing_witness": False,
        }
        (second,) = [r for r in base if r["provider_group_id"] == 2]
        assert [a["listing_witness"] for a in second["anchors"]] == [False, True]
    assert all(
        not any(a["listing_witness"] for a in r["anchors"])
        for r in base
        if r["member"] or r["price"]
    )
    assert witness["plan_scope"] == "historical listing only"
    assert witness["cents"] == 1200 and witness["same_group"] and witness["member"] == 0
    assert all(
        r["plan_scope"] == "unassigned group term"
        for r in base
        if not r["listing_witness"]
    )
    assert not any(
        r["participation_confirmed"] or r["patient_estimate"] or "org" in r
        for r in base
    )
    at = historical_practices(tmp_path, modifiers=("AT",), **args)
    assert all(len(r["anchors"]) == (2 if multiple else 1) for r in base + at)
    assert all(
        r["modifiers"] == ("AT",)
        and not any(a["listing_witness"] for a in r["anchors"])
        for r in at
    )
    assert len(at) == 2 and {r["same_group"] for r in at} == {False, True}
    assert all(
        not r["listing_witness"] and r["plan_scope"] == "unassigned group term"
        for r in at
    )
    assert all(
        r["time_scope"] == "historical" and r["service_site"] == "unverified"
        for r in base + at
    )
    (tmp_path / "OH-terms.parquet").write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest"):
        historical_practices(tmp_path, **args)
