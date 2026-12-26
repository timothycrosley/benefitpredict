import pytest

from scripts.marketplace_resume import arguments


def test_private_replay_keeps_order_and_scopes():
    args = arguments(
        {
            "score": "/s",
            "market_osi": "/osi",
            "nd_office": "/nd",
            "preliminary_areas": "/areas",
            "preliminary_rates": "/rates",
            "supplements": '["/first", "/second"]',
        },
        "/inv",
        "/build",
        "/ranges",
    )
    assert args == [
        "/s",
        "/inv",
        "/build",
        "--resume",
        "--billing-ranges",
        "/ranges",
        "--nd-office",
        "/nd",
        "--market",
        "osi",
        "/osi",
        "--handoff",
        "/areas",
        "/rates",
        "--supplements",
        "/first",
        "/second",
    ]
    with pytest.raises(ValueError):
        arguments(
            {"score": "/s", "premium_libraries": '["--public-pages"]'},
            "/inv",
            "/build",
            "/ranges",
        )
