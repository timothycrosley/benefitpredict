import pytest

from scripts.marketplace_uhc_rx_compare import compact_terms, compare

PARENTS = ["40220TX0080034", "70754TX0020010"]
TIER = "PREFERRED-BRAND"
RULE = ("Drug", TIER, "000")


def drug(rx="1", **kwargs):
    return {
        "drug_name": "Drug",
        "rxnorm_id": rx,
        "plans": [
            {
                "plan_id": p,
                "plan_id_type": "HIOS-PLAN-ID",
                "years": [2027],
                "drug_tier": TIER,
                "prior_authorization": False,
                "step_therapy": False,
                "quantity_limit": False,
                **kwargs,
            }
            for p in PARENTS
        ],
    }


def test_feed_difference_kinds():
    rows = [
        drug(),
        drug("2", quantity_limit=True),
        drug("3"),
        drug("4", drug_tier="MEDICAL-SERVICE-DRUGS"),
    ]
    before = {"1": RULE, "2": RULE, "5": RULE}
    audit = compare(iter(rows), PARENTS, before)
    counts = audit["counts"]
    assert counts["same"] == counts["different"] == counts["quantity_limit"] == 1
    assert counts["medical"] == counts["feed_only"] == counts["compact_only"] == 1
    assert audit["differences"]["different"]["2"]["feed"][-1] == "001"


@pytest.mark.parametrize("mode", ["missing", "duplicate", "conflict", "nonuniform"])
def test_no_majority_or_single_parent_precedence(mode):
    row = drug()
    links = row["plans"]
    if mode == "missing":
        links.pop()
    elif mode == "duplicate":
        links.append(links[0])
    elif mode == "conflict":
        links.append({**links[0], "quantity_limit": True})
    else:
        links[0]["step_therapy"] = True
    report = compare([row], PARENTS, {"1": RULE})
    assert report["counts"]["held"] == 1
    assert "same" not in report["counts"]
    assert report["differences"]["held"]["1"]["compact"] == RULE


@pytest.mark.parametrize(
    "bad",
    [
        {"plan_id": "12345CA0010001"},
        {"years": [2026]},
        {"years": [2027.0]},
        {"drug_tier": "New label"},
        {"prior_authorization": 1},
    ],
)
def test_invalid_scope_rejected(bad):
    with pytest.raises(ValueError):
        compare([drug(**bad)], PARENTS, {"1": RULE})


def test_compact_scope_and_duplicate_rxnorm():
    data = {
        "year": 2027,
        "sources": ["test"],
        "rules": [[TIER, "000"]],
        "rows": [["Drug", 0, "1"]],
    }
    assert compact_terms(data, "test") == {"1": RULE}
    for other in (
        {"year": 2026},
        {"sources": ["other"]},
        {"rows": data["rows"] * 2},
        {"rules": [[TIER, "0?0"]]},
    ):
        with pytest.raises(ValueError):
            compact_terms({**data, **other}, "test")


def test_cache_rejects_tamper(tmp_path, monkeypatch):
    from scripts import marketplace_uhc_rx_compare as audit

    path = tmp_path / "cache.json"
    path.write_bytes(b"{}")
    monkeypatch.setattr(audit, "REPORT", path)
    with pytest.raises(ValueError, match="cache drift"):
        audit.load(None)
