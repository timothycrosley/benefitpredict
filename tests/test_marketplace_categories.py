import hashlib
import json

import pytest

from benefitpredict import Dataset
from scripts.marketplace_categories import classify

PID = "29678NE1450001"
DETAIL = {
    "id": PID + "-01",
    "source": "https://example.org/sbc",
    "formulary": "https://example.org/rx",
}
ROW = {
    "plan_id": PID,
    "plan_id_type": "HIOS-PLAN-ID",
    "summary_url": DETAIL["source"],
    "years": [2027],
    "formulary_url": DETAIL["formulary"],
    "marketing_name": "Gold ON",
    "formulary": [{"drug_tier": "GENERIC"}, {"drug_tier": "PREVENTIVE"}],
    "last_updated_on": "2026-12-01",
}


@pytest.mark.parametrize(
    "patch",
    [
        {"plan_id": PID + "1"},
        {"plan_id_type": "EIN"},
        {"marketing_name": "Gold OFF"},
        {"marketing_name": "Silver ON"},
        {"years": [2026, 2027]},
        {"years": [2027.0]},
        {"summary_url": "https://example.org/other"},
        {"formulary_url": "https://example.org/other"},
        {"formulary": ROW["formulary"] * 2},
        {"last_updated_on": "2027-01-01"},
    ],
)
def test_reject_mismatched_categories(patch):
    assert isinstance(classify(PID, "Gold", DETAIL, [ROW | patch]), str)


def test_categories(tmp_path):
    assert isinstance(classify(PID, "Gold", DETAIL, [ROW, ROW]), str)
    assert isinstance(classify(PID, "Gold", DETAIL | {"id": PID + "-04"}, [ROW]), str)
    result = classify(
        PID,
        "Gold",
        DETAIL,
        [
            ROW,
            ROW
            | {
                "summary_url": "https://example.org/limited",
                "marketing_name": "Gold Limited",
            },
        ],
    )
    assert result["labels"] == ["GENERIC", "PREVENTIVE"]
    assert "tiers" not in result
    state = tmp_path / "NE"
    state.mkdir()
    f = state / "issuer-categories.json"
    f.write_text(
        json.dumps(
            {"plans": {PID: result | {"counties": ["31003"]}}, "scope": "labels"}
        )
    )
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {"issuer_categories": {"NE": hashlib.sha256(f.read_bytes()).hexdigest()}}
        )
    )
    ds = Dataset(state)
    assert (
        ds.pharmacy_categories(variant=PID + "-01", county="31003")["labels"]
        == result["labels"]
    )
    assert ds.pharmacy_categories(variant=PID + "-01", county="31001") is None
    assert ds.pharmacy_categories(variant=PID + "-04", county="31003") is None
    assert ds.pharmacy_design(variant=PID + "-01", county="31003") is None
    f.write_text("{}")
    with pytest.raises(ValueError, match="checksum"):
        ds.pharmacy_categories(variant=PID + "-01", county="31003")
