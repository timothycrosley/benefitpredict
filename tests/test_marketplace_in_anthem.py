import io
import json

import pytest

from scripts.marketplace_in_anthem import HIX, POS, groups


def sample(names, gid=1):
    return json.dumps(
        {
            "provider_group_id": gid,
            "network_name": names,
            "provider_groups": [{"npi": [1, 2], "tin": {"type": "npi", "value": "1"}}],
        }
    ).encode()


def test_panels_preserve_multiple_billers():
    stream = io.BytesIO(
        sample([HIX]) + b",\n" + sample([POS, HIX], 2) + b'],\n"in_network":[\n'
    )
    assert list(groups(stream)) == [
        (1, HIX, [("1", "1"), ("1", "2")], 1),
        (2, "mixed", [("1", "1"), ("1", "2")], 1),
    ]


@pytest.mark.parametrize(
    "data",
    [
        sample([POS]) + b",\n" + sample([HIX]) + b"],\n",
        sample(["Other"]) + b"],\n",
        sample([POS]) + b"],\n",
        b"",
    ],
)
def test_rejects_missing_or_conflicting_network(data):
    with pytest.raises(ValueError):
        list(groups(io.BytesIO(data)))
