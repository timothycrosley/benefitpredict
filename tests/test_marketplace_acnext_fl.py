import sqlite3

import pytest

from scripts import marketplace_acnext_fl as ac


def document(*terms):
    return {
        "in_network": [
            {
                "billing_code_type": kind,
                "negotiated_rates": [
                    {
                        "negotiated_prices": [
                            {"negotiated_type": basis, "negotiated_rate": amount}
                        ]
                    }
                ],
            }
            for kind, basis, amount in terms
        ]
    }


def test_residual_cannot_hide_new_service_amount():
    terms = [
        ("RC", "negotiated", 100),
        ("CPT", "per diem", 65),
        ("CPT", "negotiated", 0),
    ]
    assert ac.classify(document(*terms))["status"] == "no service crosswalk"
    for kind in ("MS-DRG", "CPT", "HCPCS"):
        assert (
            ac.classify(document(*terms, (kind, "negotiated", 0.1)))["status"]
            == "needs scope review"
        )
    assert ac.classify(document(*terms[1:]))["status"] == "no positive service price"
    assert (
        ac.classify(document(terms[1], ("CPT", "percentage", 40)))["status"]
        == "percentage or per diem only"
    )


def test_corrupt_source_is_only_contextual(monkeypatch):
    db = sqlite3.connect(":memory:")
    sha = next(iter(ac.MALFORMED))
    db.executescript(
        "create table attempts(url,sha,at); create table job(stage,key,status);create table repair(sha,decision);"
    )
    db.execute("insert into attempts values('url',?,1000)", (sha,))
    db.execute("insert into repair values(?,'no qualifying price')", (sha,))
    db.execute("pragma query_only=on")
    monkeypatch.setattr(ac, "read", lambda *args: b"[1,]")
    row = ac.review(db, sha, "url")
    assert row["verification_job"] is None and row["category"] == "unsupported format"
    assert (
        row["repair_review"] == "no qualifying price"
        and row["status"] == "invalid JSON"
    )
    db.close()


def test_held_scopes():
    assert "billing site" in ac.reason("S-FLEXSPEC0044-innetwork-1.json")
    assert "77049" in ac.reason("S-FLEXHOSP0019-innetwork-1.json")
    with pytest.raises(ValueError):
        ac.reason("S-UNKNOWN-innetwork-1.json")
