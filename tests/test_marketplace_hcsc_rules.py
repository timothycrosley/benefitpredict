from copy import deepcopy

import pytest

from scripts import marketplace_hcsc_rules as hc


def sample(labels=hc.FOUR):
    pid = "33602TX0460548"
    name = "Example HMO℠ - Gold"
    url = "https://www.bcbstx.com/tx/documents/individual/sbc/2027/base.pdf"
    design = {
        "id": pid + "-01",
        "source": url,
        "formulary": hc.PRIME + f"2027_TX_{len(labels)}T_HIM.pdf",
    }
    base = {
        "plan_id": pid,
        "plan_id_type": "HIOS-PLAN-ID",
        "years": [2027],
        "last_updated_on": hc.UPDATED,
        "summary_url": url,
        "marketing_name": "Example HMO - Gold",
        "formulary": [{"drug_tier": v, "mail_order": True} for v in labels],
    }
    other = dict(deepcopy(base), summary_url=url.replace("base", "variant"))
    return pid, name, design, [other, base], {url: [["a", "b"] for _ in labels]}


@pytest.mark.parametrize("labels", [hc.FOUR, hc.SIX])
def test_family(labels):
    result = hc.select(*sample(labels))
    assert result["labels"] == labels
    assert result["tiers"] == len(labels)
    assert result["variant"].endswith("-01")


@pytest.mark.parametrize(
    "field,value",
    [
        ("plan_id", "33602TX0460549"),
        ("years", [2026]),
        ("years", [2027.0]),
        ("plan_id_type", "EIN"),
        ("last_updated_on", "2025-10-01"),
        ("summary_url", "another"),
        ("marketing_name", "Example HMO - Silver"),
    ],
)
def test_reject_changed_anchor(field, value):
    args = sample()
    args[3][1][field] = value
    with pytest.raises(ValueError):
        hc.select(*args)


def test_competing_design():
    args = sample()
    args[3][0]["formulary"] = sample(hc.SIX)[3][0]["formulary"]
    with pytest.raises(ValueError, match="Conflicting"):
        hc.select(*args)


def test_duplicate_standard():
    args = sample()
    args[3][0]["summary_url"] = args[2]["source"]
    with pytest.raises(ValueError, match="SBC"):
        hc.select(*args)


@pytest.mark.parametrize(
    "case", ["mail", "missing", "duplicate", "retail", "variant", "formulary"]
)
def test_bad_terms(case):
    args = sample()
    design = args[2]
    terms = args[3][1]["formulary"]
    if case == "mail":
        terms[0]["mail_order"] = 1
    elif case == "missing":
        terms.pop()
    elif case == "duplicate":
        terms.append(terms[0])
    elif case == "retail":
        args[4][design["source"]].pop()
    elif case == "variant":
        design["id"] = args[0] + "-04"
    else:
        design["formulary"] = design["formulary"].replace("4T", "6T")
    with pytest.raises(ValueError):
        hc.select(*args)
