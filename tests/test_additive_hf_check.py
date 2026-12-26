"""Offline metadata fixtures for the additive HF publication gate."""

from copy import deepcopy

import pytest

from scripts import additive_hf_check as hf

REV = "e" * 40
FILES = {
    "AZ/additions.json": [42, "a" * 64, "b" * 40],
    "AZ/supplement.parquet": [300, "c" * 64, "d" * 40],
}


def test_candidate_receipt():
    receipt = hf.pinned(hf.RECEIPT, hf.RECEIPT_SHA)
    assert receipt["candidate_sha256"] == hf.CANDIDATE
    assert len(receipt["files"]) == 116
    assert sum(item[0] for item in receipt["files"].values()) == 23944210


@pytest.fixture
def candidate(monkeypatch):
    base = {
        "sha": hf.PARENT,
        "id": hf.REPO,
        "private": False,
        "siblings": [
            {"rfilename": "README.md", "size": 100, "blobId": "1" * 40},
            *[
                {"rfilename": f"data/{i}", "size": i, "blobId": "2" * 40}
                for i in range(359)
            ],
        ],
    }
    new = deepcopy(base)
    new["sha"] = REV
    new["siblings"][0]["blobId"] = "3" * 40
    new["siblings"] += [
        {"rfilename": "AZ/additions.json", "size": 42, "blobId": "b" * 40},
        {
            "rfilename": "AZ/supplement.parquet",
            "size": 300,
            "lfs": {"size": 300, "sha256": "c" * 64},
            "blobId": "f" * 40,
        },
    ]
    monkeypatch.setattr(hf, "metadata", {hf.PARENT: base, REV: new}.__getitem__)
    return new


def test_git_and_lfs(candidate):
    hf.check_remote(REV, FILES)


@pytest.mark.parametrize(
    "key,value",
    [
        ("sha", hf.PARENT),
        ("private", True),
        ("gated", "manual"),
        ("id", "example/rates"),
    ],
)
def test_wrong_release(candidate, key, value):
    candidate[key] = value
    with pytest.raises(ValueError):
        hf.check_remote(REV, FILES)


@pytest.mark.parametrize(
    "change",
    [
        lambda rows: rows.pop(),
        lambda rows: rows.pop(1),
        lambda rows: rows.append(rows[-1]),
        lambda rows: rows.append(dict(rows[-1], rfilename="extra")),
        lambda rows: rows[1].update(blobId="4" * 40),
        lambda rows: rows[-1]["lfs"].update(size=299),
        lambda rows: rows[-1]["lfs"].update(sha256="f" * 64),
        lambda rows: rows[-2].update(blobId="a" * 40),
        lambda rows: rows[-2].update(size=41),
    ],
)
def test_inventory_drift(candidate, change):
    change(candidate["siblings"])
    with pytest.raises(ValueError):
        hf.check_remote(REV, FILES)


@pytest.mark.parametrize("revision", [hf.PARENT, "main", "", REV + "/path"])
def test_invalid_sdk_pin_fails_before_request(monkeypatch, tmp_path, revision):
    source = tmp_path / "downloads.py"
    source.write_text(f'REVISION = "{revision}"\n_REPO = "{hf.REPO}"\n')
    monkeypatch.setattr(hf, "READER", source)
    monkeypatch.setattr(
        hf, "metadata", lambda *_: pytest.fail("unexpected HTTP request")
    )
    monkeypatch.setattr("sys.argv", ["test", "--published"])
    with pytest.raises(ValueError):
        hf.main()
