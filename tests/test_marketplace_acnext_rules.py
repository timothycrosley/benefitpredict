import hashlib
import json

import pytest

from scripts import marketplace_acnext_rules as rules


def fixture(signature=True):
    pid = "17414NC0010007"
    family = "Signature" if signature else "Essential"
    name = f"Bronze {family} + No Referrals"
    sbc = f"https://example.org/2027/bronze-{family.lower()}-on.pdf"
    labels = rules.FOUR if signature else rules.SIX
    issuer = {
        "marketing_name": name,
        "summary_url": sbc,
        "formulary_url": "https://example.org/rx",
        "plan_id": pid,
        "plan_id_type": "HIOS-PLAN-ID",
        "years": [2026, 2027],
        "formulary": [
            {
                "drug_tier": label,
                "mail_order": mail,
                "cost_sharing": [{"pharmacy_type": channel}],
            }
            for label in sorted(labels)
            for mail, channel in rules.CHANNELS.items()
        ],
    }
    raw = json.dumps(
        {"id": pid + "-01", "source": sbc, "formulary": issuer["formulary_url"]}
    )
    design = [
        pid + "-01",
        hashlib.sha256(raw.encode()).hexdigest(),
        sbc,
        issuer["formulary_url"],
    ]
    return pid, issuer, design, raw, name


@pytest.mark.parametrize("signature", [True, False])
def test_exact_design(signature):
    p, r, d, b, n = fixture(signature)
    assert set(rules.standard(p, r, d, b, n.replace(" + ", "  +"))) == (
        rules.FOUR if signature else rules.SIX
    )


@pytest.mark.parametrize(
    "key,value",
    [
        ("plan_id_type", "EIN"),
        ("years", [2026]),
        ("years", [2027.0]),
        ("summary_url", "https://example.org/2026/signature-on.pdf"),
        ("formulary_url", "https://example.org/other"),
        ("marketing_name", "Bronze Signature + Referrals"),
        ("marketing_name", "Off-Marketplace Bronze Signature + No Referrals"),
    ],
)
def test_wrong_document(key, value):
    p, r, d, b, n = fixture()
    r[key] = value
    with pytest.raises(ValueError):
        rules.standard(p, r, d, b, n)


@pytest.mark.parametrize("index", [0, 1, 2, 3])
def test_incompatible_variant(index):
    p, r, d, b, n = fixture()
    d[index] = p + "-04"
    with pytest.raises(ValueError):
        rules.standard(p, r, d, b, n)


def test_family_mismatch():
    r = fixture()[1]
    r["formulary"] = fixture(False)[1]["formulary"]
    with pytest.raises(ValueError):
        rules.tier_labels(r)


@pytest.mark.parametrize(
    "case", ["missing", "duplicate", "numeric", "channel", "ambiguous"]
)
def test_channel_mismatch(case):
    r = fixture()[1]
    links = r["formulary"]
    if case == "missing":
        links.pop()
    elif case == "duplicate":
        links.append(links[0])
    elif case == "numeric":
        links[0]["mail_order"] = 0
    elif case == "channel":
        links[0]["cost_sharing"][0]["pharmacy_type"] = "3-MONTH-IN-MAIL"
    else:
        links[0]["cost_sharing"] *= 2
    with pytest.raises(ValueError):
        rules.tier_labels(r)
