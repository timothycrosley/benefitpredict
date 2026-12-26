from scripts.marketplace_oscar_tx_expand import (
    AZ_NAME,
    AZ_PLAN,
    EXCLUDED,
    title_matches,
)


def test_accent_needs_exact_plan_and_current_summary():
    names = {AZ_PLAN: AZ_NAME.replace("Vision", "Visión")}
    data = [
        {
            "plan_id": AZ_PLAN,
            "years": [2027],
            "summary_url": "https://www.hioscar.com/hx/sbc?state=az&year=2027&hios="
            + AZ_PLAN
            + "-01",
        }
    ]
    assert AZ_PLAN not in EXCLUDED
    assert title_matches("AZ018", AZ_PLAN, AZ_NAME, names, data)
    assert not title_matches("AZ018", AZ_PLAN, AZ_NAME, names, [])
    assert not title_matches(
        "AZ018", AZ_PLAN, AZ_NAME, names | {"other": AZ_NAME}, data
    )
    assert not title_matches("AZ018", AZ_PLAN, AZ_NAME + " Plus", names, data)
    assert not title_matches("FL066", AZ_PLAN, AZ_NAME, names, data)
