"""Pure synthetic replay fixtures. No candidate or SSD dependency."""

import json
from decimal import Decimal

import duckdb
import pytest

from scripts import marketplace_contract_scope as contracts
from scripts import marketplace_scoped_terms as scoped
from scripts.marketplace_pos_raw import eligible
from scripts.national_release import hashfile


@pytest.fixture
def db():
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "128MB", "max_temp_directory_size": "0GB"}
    ) as d:
        yield d


def event(gid=1, amount="10.01", panel="p", pos="11", extensions=(), **changes):
    terms = {
        "negotiated_type": "negotiated",
        "setting": "outpatient",
        "billing_class": "professional",
        "expiration_date": "12/31/2027",
        "service_code": ["11", "20"],
        "billing_code_modifier": [],
        "negotiated_rate": Decimal(amount),
    }
    terms.update(changes)
    status = eligible(
        terms,
        {"billing_code_type": "CPT", "negotiation_arrangement": "ffs"},
        pos,
        dict.fromkeys(extensions),
    )
    return {
        "scope": [panel, "99213", "1000000000", "t100000000", pos],
        "item": 0,
        "rate": 0,
        "price": 0,
        "group": gid,
        "type": "CPT",
        "version": "2026",
        "arrangement": "ffs",
        "terms": terms,
        "status": status,
        "rate_extensions": list(extensions),
    }


def extract(d, folder, events):
    raw = folder / "input.jsonl"
    raw.write_text("".join(json.dumps(row, default=str) + "\n" for row in events))
    output = folder / "terms.parquet"
    result = scoped.extract(d, raw, output)
    d.read_parquet(str(output)).create_view("t")
    return result


def anchors(d, folder, amounts, group=1):
    f = folder / "p.parquet"
    d.execute(
        """create table a as select 'p' panel,'99213' code,'11' pos,'1000000000' npi,'t100000000' org,
      ?::bigint provider_group_id,1001::bigint cents,?::bigint[] raw_cents,
      'plan' plan_id,'00001' county,'primary' role,true role_place,'continuing' review,
      'multiple observed amounts' status,['a','b'] network_labels,'20,11' original_places,
      date '2027-12-31' expires""",
        [group, amounts],
    )
    d.execute("copy a to ? (format parquet)", [str(f)])
    return {"sha": hashfile(f)}


@pytest.mark.parametrize(
    ("changes", "category"),
    [
        ({}, "unmodified"),
        ({"billing_code_modifier": ["25", "GC"]}, "modifier-specific"),
        (
            {"billing_code_modifier": ["25"], "additional_information": "condition"},
            "unresolved",
        ),
        ({"billing_code_modifier": ["25"], "sibling_condition": True}, "unresolved"),
        ({"billing_code_modifier": ["255"]}, "unresolved"),
        ({"billing_code_modifier": ["25", None]}, "unresolved"),
        (
            {"billing_code_modifier": ["25"], "negotiated_rate": Decimal("1.234")},
            "unresolved",
        ),
        ({"service_code": ["20"]}, "other setting"),
        ({"setting": "inpatient"}, "other setting"),
        ({"service_code": ["CSTM-00"]}, "unresolved"),
        ({"service_code": ["00"]}, "unresolved"),
        ({"service_code": []}, "unresolved"),
        ({"billing_class": "institutional"}, "other reimbursement"),
        ({"negotiated_type": "percentage"}, "other reimbursement"),
        ({"expiration_date": "2026-12-31"}, "prior expiry"),
        ({"expiration_date": "2027-01-01"}, "unmodified"),
        ({"expiration_date": "2027-02-30"}, "unresolved"),
        ({"negotiated_rate": "10.01"}, "unresolved"),
        ({"additional_information": "unresolved text"}, "unresolved"),
    ],
)
def test_classes(db, tmp_path, changes, category):
    assert extract(db, tmp_path, [event(**changes)]) == {category: 1}


@pytest.mark.parametrize(
    "changes",
    [
        {"billing_code_modifier": [25]},
        {"billing_code_modifier": ["25"], "service_code": [11]},
        {"billing_code_modifier": ["25"], "expiration_date": "2027-1-2"},
        {"service_code": [20]},
        {"billing_code_modifier": ["25"], "service_code": "11"},
    ],
)
def test_malformed_arrays(db, tmp_path, changes):
    assert extract(db, tmp_path, [event(**changes)]) == {"unresolved": 1}


def test_distinct_witnesses_and_conditions(db, tmp_path):
    rows = [
        event(amount="10.010"),
        event(extensions=["unmodeled"]),
        event(extensions=["unmodeled"], billing_code_modifier=["25"]),
    ]
    assert extract(db, tmp_path, rows) == {"unmodified": 1, "unresolved": 2}
    assert db.execute("""select panel,code,npi,org,pos,cents,places,expiry_day::varchar,provider_group_id,rate_extensions
      from t where term_scope='unmodified'""").fetchall() == [
        (
            "p",
            "99213",
            "1000000000",
            "t100000000",
            "11",
            1001,
            ["11", "20"],
            "2027-12-31",
            1,
            [],
        )
    ]
    assert db.execute(
        "select count(*) from t where list_contains(rate_extensions,'unmodeled')"
    ).fetchone() == (2,)


@pytest.mark.parametrize(
    "changes",
    [
        {"service_code": ["20"]},
        {"negotiated_rate": Decimal("1.234")},
        {"negotiated_rate": 0},
    ],
)
def test_inconsistent_active_evidence_rejected(db, tmp_path, changes):
    with pytest.raises(ValueError, match="Unmatched active terms"):
        extract(db, tmp_path, [event(**changes) | {"status": "active"}])


def assess(db, tmp_path, monkeypatch, amounts):
    pin = anchors(db, tmp_path, amounts)
    db.execute("drop table a")
    monkeypatch.setattr(scoped, "INDEX", tmp_path)
    return scoped.assess(db, "p", pin)


@pytest.mark.parametrize(
    ("alternative", "scope"),
    [
        (
            event(amount="12", service_code=["20", "11"], expiration_date="2027-12-31"),
            "same group and conditions",
        ),
        (event(amount="12", setting="both"), "same group, other conditions"),
        (event(amount="12", service_code=["11"]), "same group, other conditions"),
        (event(2, amount="12"), "across groups only"),
    ],
)
def test_group_vs_condition(db, tmp_path, monkeypatch, alternative, scope):
    extract(
        db,
        tmp_path,
        [
            event(),
            alternative,
            event(2, "25", panel="different"),
            event(3, "13", pos="20"),
        ],
    )
    assert assess(db, tmp_path, monkeypatch, [1001, 1200]) == [(scope, 1, 1, 1)]


def test_witness_but_no_active_amounts(db, tmp_path, monkeypatch):
    extract(db, tmp_path, [event(additional_information="limited")])
    assert assess(db, tmp_path, monkeypatch, []) == []


@pytest.mark.parametrize(
    ("witness", "amounts"), [(event(panel="different"), []), (event(), [2000])]
)
def test_missing_scope_or_drift_rejected(db, tmp_path, monkeypatch, witness, amounts):
    extract(db, tmp_path, [witness])
    with pytest.raises(ValueError, match="Alternative amount drift"):
        assess(db, tmp_path, monkeypatch, amounts)


def members(db, extra=()):
    db.execute(
        """create table members(provider_group_id bigint,npi varchar,org varchar,business_names varchar[],network_names varchar[])"""
    )
    for gid, name, network in [(1, "clinic", ["b", "a"]), *extra]:
        db.execute(
            "insert into members values(?,'1000000000','t100000000',?,?)",
            [gid, [name], network],
        )


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        ([(2, "clinic", ["a", "b"])], "same names and networks"),
        ([(2, "clinic", ["other"])], "network lists differ"),
        ([(2, "elsewhere", ["b", "a"])], "names differ"),
        ([(2, "elsewhere", ["a"])], "both differ"),
        (
            [(2, "clinic", ["other"]), (3, "elsewhere", ["a", "b"])],
            "separate name and network overlaps",
        ),
    ],
)
def test_rival_label_classification(db, tmp_path, extra, expected):
    extract(db, tmp_path, [event(), *[event(gid, "12") for gid, _, _ in extra]])
    members(db, extra)
    anchors(db, tmp_path, [1001, 1200])
    assert contracts.audit(db) == [("p", True, expected, 1, 1)]


def test_same_reference_rival_preserves_one_anchor(db, tmp_path):
    extract(
        db,
        tmp_path,
        [event(), event(), event(amount="12") | {"price": 1}, event(2, "12")],
    )
    members(db, [(2, "other", ["x"])])
    anchors(db, tmp_path, [1001, 1200])
    assert contracts.audit(db) == [("p", True, "same provider group", 1, 1)]
    assert db.execute("select count(*) from matched").fetchone() == (1,)
    assert db.execute("select count(*) from active").fetchone() == (4,)


@pytest.mark.parametrize(
    "bad",
    [
        "cents=3000",
        "network_labels=['a']",
        "original_places='11'",
        "expires=date '2028-01-01'",
        "provider_group_id=7",
    ],
)
def test_wrong_anchor(db, tmp_path, bad):
    extract(db, tmp_path, [event()])
    members(db)
    anchors(db, tmp_path, [1001])
    db.execute("update a set " + bad)
    assert contracts.audit(db) == [("p", False, "missing anchor", 1, 1)]


def test_unrelated_witnesses_cannot_count_as_rivals(db, tmp_path):
    extract(
        db,
        tmp_path,
        [
            event(),
            event(amount="17", panel="other"),
            event(amount="15", pos="20"),
            event(amount="19", billing_code_modifier=["25"]),
            event(amount="22", additional_information="conditional"),
        ],
    )
    members(db)
    anchors(db, tmp_path, [1001])
    db.execute(
        "insert into a select * replace('other' as plan_id,false as role_place) from a"
    )
    db.execute(
        "insert into a select * replace('added' as plan_id,'expanded or new plan' as review) from a"
    )
    assert contracts.audit(db) == [("p", True, "no competing amount", 1, 1)]


def roster_fixture(db, root, kind="ein", labels=None):
    source = root / "source"
    source.mkdir()
    providers = source / "providers.parquet"
    db.execute(
        """copy (select 1 provider_group_id,'1000000000' npi,'10-0000000' tin,
         ?::varchar tin_type,'clinic' business_name) to ? (format parquet)""",
        [kind, str(providers)],
    )
    groups = source / "groups.json"
    groups.write_text(json.dumps({"1": ["a", "b"]} if labels is None else labels))
    hashes = {path.name: hashfile(path) for path in [groups, providers]}
    (source / "evidence.json").write_text(
        json.dumps({"inputs": {"digest": "sample"}, "hashes": hashes})
    )
    evidence = root / "evidence.json"
    evidence.write_text(
        json.dumps(
            {"state": "NJ", "network": "named", "source": str(source), "sha256": "sample"}
        )
    )
    network = "17970:named:2027"
    return {
        "p": {
            "source": "sample",
            "network": network,
            "evidence": {"folder": str(root), "network": network, "sha256": hashfile(evidence)},
        }
    }


def test_synthetic_issuer_and_typed_group(db, tmp_path):
    extract(db, tmp_path, [event()])
    contracts.roster(db, "sample", roster_fixture(db, tmp_path))
    anchors(db, tmp_path, [1001])
    assert contracts.audit(db) == [("p", True, "no competing amount", 1, 1)]


@pytest.mark.parametrize("problem", ["npi", "no_label", "issuer", "tamper"])
def test_bad_group_rejected(db, tmp_path, problem):
    extract(db, tmp_path, [event()])
    meta = roster_fixture(
        db,
        tmp_path,
        kind="npi" if problem == "npi" else "ein",
        labels={} if problem == "no_label" else None,
    )
    if problem == "issuer":
        meta["p"]["network"] = "other"
    if problem == "tamper":
        (tmp_path / "source/groups.json").write_text("{}")
    with pytest.raises(ValueError):
        contracts.roster(db, "sample", meta)
