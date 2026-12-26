import json

from scripts.marketplace_il_premiums import PID, browser, candidates


def test_illinois_no_identity_by_price():
    gold = {
        "issuer": "54322",
        "county": "17007",
        "hios_id": PID,
        "initial_age21_cents": 49879,
    }
    other = dict(gold, hios_id="54322IL0099999", initial_age21_cents=70000)
    catalog = {r["hios_id"]: {"metal": "Gold"} for r in [gold, other]}
    assert candidates([gold], catalog)[("17007", "MercyCare", "Gold")] == gold
    assert not candidates([gold, other], catalog)


def test_illinois_minimum_inference():
    html = browser(
        [
            {
                "county": "17007",
                "county_name": "Boone",
                "area": "5",
                "name": "Gold",
                "carrier": "MercyCare",
                "monthly_cents": 49879,
            }
        ]
    )
    assert "Inferred plan" in html and "age.disabled=true" in html
    data, _, bands, url = json.loads(
        html.split("const [data,details,bands,url]=")[1].split(";\nconst")[0]
    )
    assert bands == ["21"] and url.endswith("#page=20")
    assert data["17007"][2][0][5:7] == [[49879], None]
