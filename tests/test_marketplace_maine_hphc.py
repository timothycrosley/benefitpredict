import pytest

from scripts.marketplace_maine_hphc import ON, docs, limited


def test_issuer_channel_is_scoped_by_section():
    def block(channel, doc):
        return f'<th class="label-cell">HMO - {channel}</th><tr id="plan-document-{doc}" data-package-ref="A"><td class="label-cell">Plan <strong>M</strong></td></tr><a href="/plan-document/{doc}/sbc?effective_date=2027-01-01">'

    roster = list(docs(block("Off EXCHANGE with dental", "4") + block(ON, "7")))
    assert [r["doc"] for r in roster if r["channel"] == ON] == ["7"]


def test_limited_member_family_pairs():
    row = {"name": "Choice Plus"}
    text = "Choice Plus 01/01/2027 12/31/2027 Indian provider Preferred Network: $3,000 member/ $6,000 family Standard Deductible: $5,000 member/ $10,000 family Standard Network: $8,000 member/ $16,000 family $8,000 member/ $16,000 family"
    result = limited(row, text)
    assert result["preferred"]["deductible_usd"] == [3000, 6000]
    assert result["standard"]["deductible_usd"] == [5000, 10000]
    with pytest.raises(ValueError):
        limited(row, text.replace("Preferred Network:", ""))
    with pytest.raises(ValueError):
        limited(row, text.replace("12/31/2027", "12/31/2026"))
