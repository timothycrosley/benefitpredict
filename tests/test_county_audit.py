import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
try:
    from scripts.audit_wa_counties import DATA, ISSUERS, MATRIX, ROOT, compare
finally:
    sys.path.pop(0)


def test_independent_review_matches_every_published_county():
    raw = (DATA / "filings.json").read_bytes()
    filings = json.loads(raw)
    audit = json.loads((DATA / "review.json").read_text())
    assert audit["year"] == filings["year"] == 2027
    assert audit["filingsSha256"] == hashlib.sha256(raw).hexdigest(), "Re-run scripts/audit_wa_counties.py"
    assert set(audit["documentsSha256"]) == {MATRIX, *(ROOT + filename for _, _, filename in ISSUERS.values())}
    assert len(audit["counties"]) == 39
    assert audit["counties"].keys() == filings["counties"].keys()
    # The Exchange certified 81 individual health plans from twelve carriers.
    plans = [p for rows in filings["counties"].values() for p in rows]
    assert len({p["id"] for p in plans}) == 81
    assert len({p["carrier"] for p in plans}) == 12
    for county, rows in filings["counties"].items():
        assert audit["counties"][county] == {
            "plans": len(rows), "carriers": len({row["carrier"] for row in rows}), "issues": []
        }, county


def test_county_audit_catches_equal_size_substitution_and_premium_change():
    areas = {"Clark": {"kaiser_nw"}}
    plan = {"carrier": "kaiser_nw", "metal": "Silver", "premiums": [120, 210]}
    expected = {"Clark": {"A": plan, "B": plan}}
    filings = {"year": 2027, "counties": {"Clark": [
        {**plan, "id": "A", "premiums": [120, 211]},
        {**plan, "id": "C", "carrier": "kaiser"},
    ]}}
    assert compare(filings, areas, expected)["Clark"]["issues"] == [
        "Unexpected kaiser in site", "Missing plan B", "Unexpected plan C", "A differs from schedule for premiums",
    ]


def test_missing_county_remains_visible_and_wrong_market_fails():
    areas = {"Clark": {"kaiser_nw"}}
    expected = {"Clark": {"A": {"carrier": "kaiser_nw"}}}
    filings = {"year": 2027, "counties": {}}
    assert "Missing plan A" in compare(filings, areas, expected)["Clark"]["issues"]
    with pytest.raises(ValueError, match="year or county"):
        compare({**filings, "year": 2026}, areas, expected)
