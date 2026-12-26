import pytest

from scripts.marketplace_massachusetts_rates import (
    RAW,
    approved,
    board_summary,
    workbook,
)


def test_summary_rejects_wrong_population():
    text = "Unsubsidized Non-Group Premium Changes after aging August 2026 $1,225 $975 $702 $649 $395 $727"
    assert board_summary(text)["Silver"] == 702
    with pytest.raises(ValueError):
        board_summary(text.replace("after aging", "before aging"))


@pytest.mark.skipif(
    not (RAW / "rates.html").exists(), reason="Private MA source unavailable"
)
def test_compare_published_and_proposed():
    page = (RAW / "rates.html").read_text()
    rows = list(workbook(RAW / "summary.bin"))
    result = approved(rows, page)
    assert result["Tufts Health Public Plans, Inc."]["reported_members"] == 160566
    with pytest.raises(ValueError):
        approved(rows, page.replace("<td>19.2%</td>", "<td>25.7%</td>"))
