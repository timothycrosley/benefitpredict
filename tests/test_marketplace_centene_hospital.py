import io
import json

import pytest

from scripts.marketplace_centene_hospital import raw_conflicts


def sample(setting="outpatient", pos="21"):
    price = {
        "negotiated_type": "negotiated",
        "negotiated_rate": 999.01,
        "billing_class": "institutional",
        "setting": setting,
        "service_code": [pos],
    }
    group = {"provider_references": [8, 9], "negotiated_prices": [price]}
    row = {
        "billing_code_type": "MS-DRG",
        "billing_code": "807",
        "negotiated_rates": [group],
    }
    return io.BytesIO(json.dumps({"in_network": [row]}).encode())


def test_conflicting_setting():
    total, records = raw_conflicts(sample(), {8})
    assert total == 1
    assert records == {(8, "807", 99901): 1}


@pytest.mark.parametrize(
    "setting,pos", [("inpatient", "21"), ("both", "21"), ("outpatient", "22")]
)
def test_new_terms_require_reaudit(setting, pos):
    with pytest.raises(ValueError, match="fresh review"):
        raw_conflicts(sample(setting, pos), {8})
