import pytest

from scripts import marketplace_il_remaining as extra
from tests.test_marketplace_il_areas import ledger


def test_bluecare_no_kankakee():
    raw = "Compare BCBSIL's 2027 ACA Plans BlueCare Direct SM Cook, Dupage, Kane, Kankakee and Lake Counties"
    assert "17091" not in extra.direct_scope(raw)
    with pytest.raises(ValueError):
        extra.direct_scope(raw.replace("Lake", "Will"))


def test_oscar_needs_current_variant_and_network():
    p = "11574IL0010050"
    title = "Bronze Classic (Choice)"
    text = f'<h3>{title}</h3>On Exchange Summary of Benefits and Coverage (SBC)<a href="https://d3ul0st9g52g6o.cloudfront.net/2027/IL/sbc/2027_{p}01.pdf">'
    assert extra.oscar_title(p, "Bronze Classic", title, text) == title
    for t in (
        text.replace("01.pdf", "00.pdf"),
        text.replace("On Exchange", "Off Exchange"),
        text.replace("Choice", "Select"),
    ):
        with pytest.raises(ValueError):
            extra.oscar_title(p, "Bronze Classic", title, t)


def test_resume_and_denial_of_price_inheritance():
    db = ledger()
    db.executescript("""create table il_area_hold(plan,county,reason);
      insert into il_area_hold values('11574IL0010050','17031','pending'),('36096IL0810200','17031','other');""")
    rows = {
        ("11574IL0010050", "17031"): {
            "issuer_source": {"url": "https://example.org", "sha256": "abc"},
            "name": "Bronze Classic (Choice)",
            "filing": "file",
            "network_label": "Oscar Chicago Choice",
            "metal": "Expanded Bronze",
        }
    }
    for _ in range(2):
        extra.merge(db, rows, {"17031": 1})
    assert db.execute("select network,services,weight from offering").fetchall() == [
        (None, 0, 0)
    ]
    assert db.execute(
        "select premium_ready,standard_benefits from official_supply"
    ).fetchall() == [(0, 0)]
    assert db.execute("select count(*) from il_area_hold").fetchone() == (1,)
    db.execute("update offering set services=1")
    with pytest.raises(ValueError):
        extra.merge(db, rows, {"17031": 1})
