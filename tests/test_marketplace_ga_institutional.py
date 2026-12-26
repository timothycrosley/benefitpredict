import pytest

from scripts.marketplace_ga_institutional import hold


def test_empty_offerings_preserve_mixed_position_and_prior_id_holds():
    assert (
        hold("83761", "exact prior index ID", "21,51,61")
        == "both settings with mixed POS"
    )
    assert hold("83761", "exact prior index ID", "21") == "both settings with POS 21"
    assert hold("83761", "hold absent index ID", "21,51,61") == "absent from index"
    with pytest.raises(ValueError, match="Unexpected admission"):
        hold("83761", "exact prior index ID", "22")


def test_no_agency_office_transfer():
    assert "service territory unverified" in hold("60224", "product only", "")
    with pytest.raises(ValueError, match="Unexpected agency"):
        hold("60224", "product only", "11")
