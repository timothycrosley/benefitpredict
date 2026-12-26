"""Synthetic, independently digested historical lookup fixtures."""

import hashlib
import json

import duckdb
import pytest

from benefitpredict.alternatives import historical_terms

SOURCE = "a" * 64
WITNESS = "b" * 64
QUERY = {"plan_id": "12345NE0010001", "county": "31001", "code": "90791", "pos": "11"}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def evidence(tmp_path, *, edit="", change=None):
    index = tmp_path / "index"
    terms = tmp_path / "terms"
    index.mkdir()
    terms.mkdir()
    panel = index / "NE.parquet"
    file = terms / (SOURCE + ".parquet")
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "100MB", "max_temp_directory_size": "0GB"}
    ) as d:
        d.execute("""create table anchor as select 'NE' panel,'route' network,
           repeat('a',64) source_sha, 15 provider_group_id, 70 rate_group_id,
           '12345NE0010001' plan_id,'31001' county,'90791' code,'11' pos,
           'mental' as role,'t777777777' org,'1000000000' npi,'11,10' original_places,
           11000::bigint cents, [11000,15000]::bigint[] raw_cents, 'retained catalog' review,
           ['Exchange NE','Secondary'] network_labels,
           date '2026-12-01' snapshot,date '2026-12-11' as_of,date '9999-12-31' expires,
           'multiple observed amounts' status,false shared_label,true different_prices,
           'product inference' plan_scope,'historical' time_scope,'unverified' service_site,
           false patient_estimate,true role_place,0 as "unknown",false displayable""")
        d.execute("""create table t as select a.panel,a.org,a.npi,a.code,a.pos,
           8 item,2 rate,v.price,v.gid provider_group_id,
           ['Private Billing Name'] business_names, ['Secondary','Exchange NE'] network_names,
           v.amount::bigint cents,['10','11'] places, a.expires expiry_day,'outpatient' setting,
           '2026' as version,'CPT' code_type,'professional' billing_class,'ffs' arrangement,
           'negotiated' basis,v.scope term_scope,v.modifiers::json mods,
           '{"private":"do not expose"}'::json terms
           from anchor a cross join (values
             (0,15,11000,'unmodified',null),
             (1,15,15000,'unmodified','[]'),
             (2,16,11000,'unmodified',null),
             (3,15,11900,'modifier-specific','["25","GC"]'),
             (4,15,99000,'unresolved','["25","GC"]'),
             (5,15,19999,'other setting',null),
             (6,15,99999,'prior expiry',null)
           ) v(price,gid,amount,scope,modifiers)""")
        if edit:
            d.execute(edit)
        d.execute("copy anchor to ? (format parquet)", [str(panel)])
        d.execute("copy t to ? (format parquet)", [str(file)])
    report = index / "report.json"
    report.write_text(
        json.dumps(
            {
                "NE": {
                    "network": "route",
                    "source": SOURCE,
                    "sha": digest(panel),
                    "url": "https://example.invalid/fixture",
                    "raw": WITNESS,
                }
            }
        )
    )
    contracts = terms / "report.json"
    manifest = {
        "index": digest(report),
        "sources": {SOURCE: {"witness": WITNESS, "sha": digest(file)}},
    }
    if change:
        change(manifest)
    contracts.write_text(json.dumps(manifest))
    return {
        "folder": index,
        "report_sha256": digest(report),
        "contracts": terms,
        "contracts_sha256": digest(contracts),
        **QUERY,
    }


def test_distinct_locator_and_anchor_only_inference(tmp_path):
    args = evidence(tmp_path)
    rows = historical_terms(**args)
    assert sorted(
        (r["provider_group_id"], r["price"], r["cents"], r["matches_anchor"])
        for r in rows
    ) == [(15, 0, 11000, True), (15, 1, 15000, False), (16, 2, 11000, False)]
    for row in rows:
        assert row["plan_scope"] == (
            "product inference" if row["matches_anchor"] else "unassigned peer term"
        )
        assert row["billing_reference"] == 1
        assert row["modifiers"] == ()
        assert row["source_sha"] == SOURCE and row["witness_sha256"] == WITNESS
        assert row["time_scope"] == "historical" and row["service_site"] == "unverified"
        assert (
            row["participation_confirmed"] is False and row["patient_estimate"] is False
        )
        assert {"org", "business_names", "terms", "mods"}.isdisjoint(row)
    assert all(
        secret not in repr(rows)
        for secret in ("777777777", "Private Billing Name", "do not expose")
    )


def test_ordered_modifiers_need_unmodified_evidence(tmp_path):
    args = evidence(tmp_path)
    (term,) = historical_terms(**args, modifiers=("25", "GC"))
    assert term["price"] == 3 and term["cents"] == 11900
    assert not term["matches_anchor"] and term["plan_scope"] == "unassigned peer term"
    assert term["modifiers"] == ("25", "GC")
    for mods in (("GC", "25"), ("25",), ("59",)):
        assert historical_terms(**args, modifiers=mods) == []
    for malformed in (["25"], ("255",), ("gc",), (None,)):
        with pytest.raises(ValueError):
            historical_terms(**args, modifiers=malformed)


@pytest.mark.parametrize(
    "edit",
    [
        "delete from t where term_scope='unmodified'",
        "update t set provider_group_id=99 where price=0",
        "update t set places=['11'] where price=0",
        "update t set network_names=['Secondary'] where price=0",
        "update t set expiry_day=date '2027-12-31' where price=0",
        "update t set setting='both' where price=0",
        "update t set cents=11111 where price=1",
        "update t set billing_class='institutional' where price=0",
        "update t set basis='percentage' where price=0",
        "update t set arrangement='bundle' where price=0",
        "update t set code_type='OTHER' where price=0",
        "insert into anchor select * replace ('11,20' as original_places) from anchor",
    ],
)
def test_no_substitute_anchor(tmp_path, edit):
    args = evidence(tmp_path, edit=edit)
    for mods in ((), ("25", "GC")):
        with pytest.raises(ValueError):
            historical_terms(**args, modifiers=mods)


@pytest.mark.parametrize(
    "change",
    [
        lambda m: m.update(index="f" * 64),
        lambda m: m["sources"].clear(),
        lambda m: m["sources"][SOURCE].update(witness="e" * 64),
        lambda m: m["sources"][SOURCE].update(sha="0" * 64),
    ],
)
def test_wrong_metadata_even_when_manifest_rehashed(tmp_path, change):
    with pytest.raises(ValueError):
        historical_terms(**evidence(tmp_path, change=change))


def test_no_anchor_no_results(tmp_path):
    args = evidence(tmp_path)
    for query in (
        {"county": "31003"},
        {"plan_id": "12345NE0010002"},
        {"code": "90832"},
        {"pos": "10"},
    ):
        assert historical_terms(**(args | query)) == []
    with pytest.raises(ValueError):
        historical_terms(**(args | {"contracts_sha256": "a" * 64}))


@pytest.mark.parametrize(
    "assignment",
    [
        "review='expanded or new plan'",
        "status='conditional'",
        '"unknown"=1',
        "role_place=false",
        "patient_estimate=true",
    ],
)
def test_nonqualifying_observations_never_supply_anchors(tmp_path, assignment):
    args = evidence(tmp_path, edit=f"update anchor set {assignment}")
    assert historical_terms(**args) == []
    assert historical_terms(**args, modifiers=("25", "GC")) == []


def test_distinct_billers_same_npi_not_coalesced(tmp_path):
    args = evidence(
        tmp_path,
        edit="""
    insert into anchor select * replace ('t888888888' as org) from anchor;
    insert into t select * replace ('t888888888' as org) from t;
    """,
    )
    rows = historical_terms(**args)
    assert sorted((r["billing_reference"], r["price"]) for r in rows) == [
        (b, p) for b in (1, 2) for p in (0, 1, 2)
    ]
    assert all(secret not in repr(rows) for secret in ("777777777", "888888888"))


def test_incorrect_unmodified_label_cannot_support_modified_lookup(tmp_path):
    args = evidence(tmp_path, edit="""update t set mods='["25"]'::json where price=0""")
    with pytest.raises(ValueError):
        historical_terms(**args, modifiers=("25", "GC"))
