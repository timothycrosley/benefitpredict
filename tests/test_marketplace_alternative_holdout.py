"""Synthetic historical holdouts. No insurer records or patient estimates."""

import json

import duckdb
import pytest

from tests import benchmark_marketplace_alternative_holdout as h


def row(i, amount=1000, **changes):
    fields = {
        "county": f"{i:05}",
        "city": f"Town {i}",
        "provider": f"Practice {i}",
        "org": f"t{i:09}",
        "npi": str(i + 1000),
        "role": "primary",
        "code": "99213",
        "pos": "11",
        "lo": amount,
        "hi": amount,
        "single": True,
    }
    assert changes.keys() <= fields.keys()
    fields.update(changes)
    return tuple(fields.values())


def target(peers):
    result = [t for t in h.evaluate([row(0, 1234), *peers]) if t[2] == 1234]
    assert len(result) == 1
    return result[0][4:]


PEERS = [row(i) for i in range(1, 6)]


@pytest.mark.parametrize(
    "changed",
    [
        {"org": "t000000000"},
        {"npi": "1000"},
        {"provider": "PRACTICE. 0"},
        {"city": "TOWN-0"},
        {"county": "00000"},
        {"role": "specialist"},
        {"code": "99214"},
        {"pos": "22"},
        {"single": False, "hi": 2000},
    ],
)
def test_fifth_peer_must_be_independent_and_comparable(changed):
    assert target(PEERS) == (1000, True, True)
    assert target(PEERS[:4] + [row(5, **changed)]) == (None, False, False)


def test_transitive_identity_across_services():
    bridge = row(7, npi="1000", provider="Practice-5", code="99214")
    for peers in (PEERS + [bridge], [bridge] + PEERS):
        assert target(peers)[0] is None


@pytest.mark.parametrize("field", ["city", "county"])
@pytest.mark.parametrize("side", [0, 5])
def test_whole_component_geography_across_services(field, side):
    other = 5 - side
    alias = row(
        10,
        org=f"t{side:09}",
        code="99214",
        **{field: f"Town-{other}" if field == "city" else f"{other:05}"},
    )
    assert target(PEERS + [alias])[0] is None


def test_one_vote_per_component_and_deduplication():
    peers = [row(i, i * 100) for i in range(1, 6)]
    # The first donor has two distinct amounts, with median 600.
    peers += [row(6, 1100, org="t000000001"), row(7, 100, org="t000000001")]
    assert target(peers * 5)[0] == 400
    assert len(list(h.evaluate(peers * 5))) == len(peers)


@pytest.mark.parametrize(("outliers", "strong"), [(0, True), (1, True), (2, False)])
def test_consensus_uses_donors_only(outliers, strong):
    peers = [row(i, 1051 if i <= outliers else 1000) for i in range(1, 11)]
    assert target(peers) == (1000, strong, outliers == 0)


def test_interval_hit_does_not_count_toward_accuracy():
    result = h.score(list(h.evaluate([row(0, 900, single=False, hi=1100), *PEERS])))
    for arm in result.values():
        assert arm["single"] == 5
        assert (
            arm["multi"] == arm["predicted_multi"] == arm["within_observed_bounds"] == 1
        )
        assert arm["predicted_single"] == arm["exact"] == arm["within_10pct"] == 0
        assert arm["mae_usd"] is None


def test_consensus_abstention_and_units():
    key = ("primary", "99213", "11")
    results = h.score(
        [
            (key, True, 1000, 1000, 1100, True, False),
            (key, True, 500, 500, None, False, False),
            (key, False, 500, 700, 800, False, False),
        ]
    )
    first = results["all"]
    assert first["mae_usd"] == 1
    assert first["within_10pct"] == 1 and first["exact"] == 0
    assert first["predicted_multi"] == 1 and first["within_observed_bounds"] == 0
    assert results["90pct_within_5pct"]["predicted_multi"] == 0
    assert results["unanimous"]["predicted_single"] == 0
    assert all(v["single"] == 2 and v["multi"] == 1 for v in results.values())


def test_panel_exact_join_and_filters(tmp_path, monkeypatch):
    for name in ("BASE", "CONTROL", "INDEX"):
        monkeypatch.setattr(h, name, tmp_path)
    monkeypatch.setattr(
        h.wa,
        "rules",
        lambda system, code: [("primary", "", ["11"]), ("other", "25", ["11"])],
    )
    key = "MO"
    path = tmp_path / "MO-observations.parquet"
    alt = tmp_path / "MO.parquet"
    proof = tmp_path / "MO.json"
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "64MB", "max_temp_directory_size": "0GB"}
    ) as d:
        d.execute("""create table observations as select '12345' county,'City' city,'Clinic' provider,
        't000000001' org,'1001' npi,'primary' as role,'99213' code,'11' pos,1000 cents,true displayable,'plan1' plan_id""")
        for variant in [
            "'t000000002' as org",
            "'1002' as npi",
            "'99214' as code",
            "'22' as pos",
            "1001 as cents",
            "'other' as role",
            "false as displayable,'Hidden' as provider",
            "'' as city",
            "'plan2' as plan_id",
        ]:
            d.execute(
                f"insert into observations select * replace ({variant}) from observations limit 1"
            )
        d.execute("copy observations to ? (format parquet)", [str(path)])
        d.execute("""create table alternatives as select * exclude(cents,displayable) replace ('1003' as npi),
          [1200,900] raw_cents,'multiple observed amounts' as status,true role_place,date '2026-12-02' as snapshot,
          'continuing product' as review,0 as unknown,'source' source_sha,'network' network,'MO' panel
          from observations limit 1""")
        for number, variant in enumerate(
            [
                "false as role_place",
                "null as snapshot",
                "'expanded or new plan' as review",
                "'conditional' as status",
            ]
        ):
            d.execute(
                f"insert into alternatives select * replace ({variant}, 'bad{number}' as provider) from alternatives limit 1"
            )
        d.execute("copy alternatives to ? (format parquet)", [str(alt)])
        proof.write_text(
            json.dumps(
                [
                    {
                        "org": "t000000001",
                        "npi": n,
                        "code": "99213",
                        "pos": "11",
                        "cents": 1000,
                        "raw_scope": s,
                        "raw_cents": [1000],
                        "unknown": 0,
                    }
                    for n, s in [("1001", "unique"), ("1002", "conditional")]
                ]
            )
        )
        source = {
            "network": "network",
            "source": "source",
            "files": {path.name: h.hashfile(path)},
        }
        receipt = {"panels": {key: {"sha": h.hashfile(proof)}}}
        index = {"network": "network", "source": "source", "sha": h.hashfile(alt)}
        for field in ("network", "source"):
            with pytest.raises(ValueError, match="Different route"):
                h.panel(d, key, source, receipt, index | {field: "other"})
        with pytest.raises(ValueError, match="Peer drift"):
            h.panel(d, key, source, receipt, index | {"sha": "bad"})
        got = h.panel(d, key, source, receipt, index)
        assert sorted((r[4], *r[8:]) for r in got) == [
            ("1001", 1000, 1000, True),
            ("1003", 900, 1200, False),
        ]
