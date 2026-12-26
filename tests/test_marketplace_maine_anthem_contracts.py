import pytest

from scripts.marketplace_maine_anthem_contracts import inspect_contract

TITLE = "Anthem HMO, Off MP Twin"
PID = "48396ME0710071"
BODY = f"{TITLE} HIOS Plan ID: {PID}-00 The Service Area for this plan includes the States of Maine, New Hampshire, Connecticut, Vermont, Massachusetts and Rhode Island. legal resident of Maine"


def test_off_marketplace_contract_scope():
    assert inspect_contract(BODY, TITLE, {PID}) == [PID + "-00"]
    for changed in (
        BODY.replace("-00", "-01"),
        BODY + " Counties: Aroostook",
        BODY.replace(PID, "48396ME0710081"),
    ):
        with pytest.raises(ValueError):
            inspect_contract(changed, TITLE, {PID})
